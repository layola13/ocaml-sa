// OPFS-backed synchronous FS for the browser worker (FS 23 semantics,
// wasm-fs-extern-semantics-20261227.md). OPFS directory traversal and
// createSyncAccessHandle are async, guest externs are synchronous, so:
//   - preloadOpfs() walks OPFS once at worker start, loads file bytes
//     and keeps a sync access handle per existing file; writes to
//     those files go through the handle synchronously (real persist).
//   - Files/dirs created during the run live in memory and queue an
//     async persist op; flushAsync() drains the queue after the guest
//     main returns (the guest blocks the worker event loop, so no
//     async OPFS call can complete mid-run). Stated, not faked.
// Return conventions per the semantics table: status family i64
// (0 ok, nonzero + sa_last_errno), negated-errno family i32,
// fd value-or-negative i64, exists 0=yes. Handles out = fd+1000000.

const E = { ENOENT: 2, EIO: 5, EBADF: 9, EACCES: 13, EFAULT: 14,
  EEXIST: 17, ENOTDIR: 20, EISDIR: 21, EINVAL: 22, EFBIG: 27,
  ESPIPE: 29, ENOSYS: 38, ENOTEMPTY: 39 };
// sa_std open flag bits (not Linux O_*): 1 read, 2 write, 4 create,
// 8 truncate, 16 append. custom_flags are real Linux bits.
const CUSTOM = { O_CREAT: 64, O_EXCL: 128, O_NOCTTY: 256,
  O_TRUNC: 512, O_APPEND: 1024, O_NONBLOCK: 2048, O_DSYNC: 4096,
  O_DIRECTORY: 65536, O_CLOEXEC: 524288, O_SYNC: 1052672,
  O_PATH: 2097152 };
const CUSTOM_KNOWN = Object.values(CUSTOM)
  .reduce((a, b) => a | b, 0);
// In-memory files: an unchecked truncate/write size is an arbitrary
// allocation in the worker. Cap growth loudly (EFBIG), never OOM.
export const MAX_FILE_BYTES = 256 * 1024 * 1024;
const MAX_FD = 1048576;

// Preload loads every OPFS file into worker memory, so an unchecked
// getSize() (stale huge file, lying handle) is an arbitrary
// allocation, and a pathological tree is unbounded work. Caps are
// checked before allocating; exceeding one refuses loudly naming
// the path, never truncates silently.
export const MAX_PRELOAD_FILE_BYTES = 64 * 1024 * 1024;
export const MAX_PRELOAD_TOTAL_BYTES = 128 * 1024 * 1024;
export const MAX_PRELOAD_ENTRIES = 10000;
export const MAX_PRELOAD_DEPTH = 32;

function refuse(message, cause) {
  const e = new Error("browser opfs-fs: " + message);
  e.code = "SA_BROWSER_OPFS";
  if (cause !== undefined) e.cause = cause;
  throw e;
}
const MAX_DIAG_CHARS = 500;
const boundChars = (s) => s.length > MAX_DIAG_CHARS
  ? s.slice(0, MAX_DIAG_CHARS) + "...[truncated " + s.length + " chars]"
  : s;
// U+0085/U+2028/U+2029 as \uXXXX literals: JSON.stringify
// leaves those three unescaped, so a refused name, key, kind or
// error message carrying one used to put a raw line-break
// character into the refusal, forging a fresh log line for
// splitlines()-style consumers (query.mjs caliber).
const escapeLineBreaks = (s) => s.replace(/[\u0085\u2028\u2029]/g,
  (c) => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"));

// A refused value as bounded diagnostic text. Never throws:
// bare JSON.stringify on a BigInt/circular preload cap or
// winsize return (or a throwing toJSON) used to escape raw
// with no SA_BROWSER_OPFS code, masking the refusal it was
// formatting; the same shape in an entry name, getSize()
// return or entry kind was swallowed by the preload walk's
// outer catch into a generic walk failure; a Symbol read as
// "undefined" (or vanished from the winsize object), and a
// huge name/key/kind entered the message unbounded. The
// replacer names nested BigInt/Symbol/function values instead
// of throwing on the first and dropping the rest
// (browser-opfs-fs-refuse-value-format-funnel, same caliber
// as query.mjs / protocol.mjs / host-glue.mjs).
function describeValue(v) {
  try {
    if (typeof v === "bigint")
      return boundChars(v.toString() + "n");
    const s = JSON.stringify(v, (_k, val) =>
      typeof val === "bigint" ? val.toString() + "n" :
      typeof val === "symbol" || typeof val === "function"
        ? typeof val : val);
    if (s !== undefined) return boundChars(escapeLineBreaks(s));
  } catch { /* fall through to the type name */ }
  return typeof v;
}

// Error text that never throws and is bounded: a hostile
// error's throwing message getter used to leak out of the
// refusal reporting it (masked as a generic walk failure),
// and a huge or line-break-carrying message entered raw.
function errText(e) {
  let s;
  try {
    if (e && typeof e.message === "string" && e.message) s = e.message;
    else if (typeof e === "string" && e) s = e;
    else if (e === null || e === undefined) s = String(e);
    else s = JSON.stringify(e) ?? String(e);
  } catch {
    try { s = String(e); }
    catch { s = "[unformattable " + typeof e + " error]"; }
  }
  return boundChars(escapeLineBreaks(s));
}

function needSyncHandle(ah, stage) {
  // typeof [] is "object": an array carrying the six methods is
  // not a sync access handle (opfs-probe refuses arrays at the
  // same boundary; keep the two faces one caliber).
  if (Array.isArray(ah))
    refuse(stage + ": createSyncAccessHandle returned an array, " +
      "not a sync access handle");
  if (!ah || typeof ah !== "object")
    refuse(stage + ": createSyncAccessHandle returned no handle");
  for (const m of ["truncate", "write", "read", "flush",
      "getSize", "close"])
    if (typeof ah[m] !== "function")
      refuse(stage + ": sync access handle has no " + m + "()");
  return ah;
}
// A guest path segment from OPFS (or a queued persist op) must be a
// single name: a slash, "." or ".." would escape the guest tree the
// path claims to be inside.
function needSegment(name, stage) {
  if (typeof name !== "string" || name === "" || name === "." ||
      name === ".." || name.includes("/") || name.includes("\0"))
    refuse(stage + ": invalid entry name " + describeValue(name));
  return name;
}
function needSizeValue(size, stage) {
  if (!Number.isSafeInteger(size) || size < 0)
    refuse(stage + ": getSize() returned " + describeValue(size) +
      ", not a non-negative integer; refusing to allocate by it");
  return size;
}

export function normalizePath(p, cwd = "/") {
  if (!p.startsWith("/")) p = cwd.replace(/\/$/, "") + "/" + p;
  const parts = [];
  for (const seg of p.split("/")) {
    if (seg === "" || seg === ".") continue;
    if (seg === "..") parts.pop(); else parts.push(seg);
  }
  return "/" + parts.join("/");
}
const parentOf = (p) => p.slice(0, p.lastIndexOf("/")) || "/";
const baseOf = (p) => p.slice(p.lastIndexOf("/") + 1);

export class BrowserFs {
  constructor() {
    this.dirs = new Set(["/", "/tmp", "/proc", "/etc", "/dev",
      "/home", "/home/ococ"]);
    const enc = new TextEncoder();
    this.files = new Map([ // path -> {data, mtime, mode, handle|null}
      ["/proc/self/environ", this.#file(new Uint8Array(0))],
      ["/proc/sys/kernel/ostype", this.#file(enc.encode("Linux\n"))],
      ["/proc/sys/kernel/osrelease", this.#file(enc.encode("6.0.0-wasm\n"))],
      ["/etc/localtime", this.#file(new Uint8Array(0))],
      ["/proc/meminfo", this.#file(enc.encode(
        "MemTotal:       1048576 kB\nMemAvailable:    524288 kB\n"))],
    ]);
    this.dirs.add("/proc/self"); this.dirs.add("/proc/sys");
    this.dirs.add("/proc/sys/kernel");
    this.fds = new Map(); this.nextFd = 10;
    // Per-descriptor close-on-exec (dup2/fcntl contract: the flag is
    // per-fd while the open description -- offset included -- is
    // shared by every alias). stdio descriptions are shared objects
    // too, so dup(1) really aliases stdout; closing a stdio fd is
    // recorded, not silently resurrected by the next write.
    this.cloexec = new Set(); this.stdioClosed = new Set();
    this.stdioDesc = [0, 1, 2].map((n) => ({ stdio: n, pos: 0,
      readable: n === 0, writable: n !== 0 }));
    this.dirModes = new Map(); this.dirMtimes = new Map();
    this.cwd = "/home/ococ";
    this.snapshot = []; this.persistQueue = [];
    this.inoSeq = 100; this.inos = new Map();
  }
  #file(data, handle = null) {
    return { data, mtime: Date.now(), mode: 0o100644, handle };
  }
  ino(p) {
    if (!this.inos.has(p)) this.inos.set(p, this.inoSeq++);
    return this.inos.get(p);
  }
  // Async OPFS preload: guest path = "/" + OPFS relative path, so
  // OPFS home/ococ/... is guest HOME. Existing files get sync
  // handles for synchronous write-through. Transactional: the walk
  // collects into pending maps and commits only on full success; a
  // failure closes every handle opened this round (a leaked sync
  // handle keeps the file's exclusive lock) and leaves dirs/files/
  // opfsRoot exactly as before, never a half-loaded HOME.
  async preloadOpfs(root, opts = {}) {
    if (Array.isArray(root))
      refuse("preload root is an array, not an OPFS directory handle");
    if (!root || typeof root !== "object" ||
        typeof root.values !== "function")
      refuse("preload root has no values(); OPFS directory shape " +
        "not as expected");
    if (!opts || typeof opts !== "object" || Array.isArray(opts))
      refuse("preload opts is not an object");
    // Exact fields: a typo'd cap name (maxFileByte) would otherwise
    // fall back to the large default bound while the caller believes
    // the preload memory bound was tightened.
    for (const k of Object.keys(opts))
      if (!["maxFileBytes", "maxTotalBytes", "maxEntries",
          "maxDepth"].includes(k))
        refuse("preload opts has unknown field " + describeValue(k) +
          "; only maxFileBytes/maxTotalBytes/maxEntries/maxDepth " +
          "are read");
    // A NaN/negative cap compares false against every size and
    // would silently disable the bound it names: refuse it.
    const cap = (name, dflt) => {
      const v = opts[name] ?? dflt;
      if (!Number.isSafeInteger(v) || v < 0)
        refuse("preload opts." + name + " is " + describeValue(v) +
          ", not a non-negative integer cap");
      return v;
    };
    const maxFile = cap("maxFileBytes", MAX_PRELOAD_FILE_BYTES);
    const maxTotal = cap("maxTotalBytes", MAX_PRELOAD_TOTAL_BYTES);
    const maxEntries = cap("maxEntries", MAX_PRELOAD_ENTRIES);
    const maxDepth = cap("maxDepth", MAX_PRELOAD_DEPTH);
    const pendingDirs = new Set(), pendingFiles = new Map();
    let entries = 0, total = 0;
    const walk = async (dir, prefix, depth) => {
      if (depth > maxDepth)
        refuse("preload " + (prefix || "/") + ": depth exceeds " +
          maxDepth + "; refusing unbounded tree walk");
      for await (const entry of dir.values()) {
        if (++entries > maxEntries)
          refuse("preload: more than " + maxEntries +
            " entries; refusing unbounded tree walk");
        if (Array.isArray(entry))
          refuse("preload " + (prefix || "/") +
            ": entry is an array, not a handle object");
        if (!entry || typeof entry !== "object")
          refuse("preload " + (prefix || "/") +
            ": entry is not a handle object");
        const name = needSegment(entry.name,
          "preload " + (prefix || "/"));
        const p = prefix + "/" + name;
        if (pendingDirs.has(p) || pendingFiles.has(p) ||
            this.files.has(p) && entry.kind === "directory" ||
            this.dirs.has(p) && entry.kind === "file" && p !== "/")
          refuse("preload " + p + ": duplicate or colliding entry");
        if (entry.kind === "directory") {
          if (typeof entry.values !== "function")
            refuse("preload " + p + ": directory handle has no values()");
          pendingDirs.add(p); await walk(entry, p, depth + 1);
        } else if (entry.kind === "file") {
          if (typeof entry.createSyncAccessHandle !== "function")
            refuse("preload " + p +
              ": file handle has no createSyncAccessHandle()");
          let handle;
          try { handle = await entry.createSyncAccessHandle(); }
          catch (e) {
            refuse("preload " + p + ": createSyncAccessHandle " +
              "failed: " + errText(e), e);
          }
          needSyncHandle(handle, "preload " + p);
          // Register before reading so the failure path closes it.
          pendingFiles.set(p, this.#file(new Uint8Array(0), handle));
          const size = needSizeValue(handle.getSize(),
            "preload " + p);
          if (size > maxFile)
            refuse("preload " + p + ": file is " + size +
              " bytes, over the " + maxFile +
              "-byte preload cap; refusing to load it into memory");
          total += size;
          if (total > maxTotal)
            refuse("preload " + p + ": total preloaded bytes " +
              "exceed the " + maxTotal + "-byte cap");
          const data = new Uint8Array(size);
          let read;
          try { read = handle.read(data, { at: 0 }); }
          catch (e) {
            refuse("preload " + p + ": read failed: " +
              errText(e), e);
          }
          if (read !== undefined && read !== size)
            refuse("preload " + p + ": short read, " + read +
              " of " + size + " bytes");
          pendingFiles.get(p).data = data;
        } else {
          refuse("preload " + p + ": unknown entry kind " +
            describeValue(entry.kind) +
            "; refusing to guess file or directory");
        }
      }
    };
    try { await walk(root, "", 0); }
    catch (e) {
      for (const f of pendingFiles.values())
        try { f.handle.close(); } catch { /* original error wins */ }
      if (e && e.code === "SA_BROWSER_OPFS") throw e;
      refuse("preload walk failed: " + errText(e), e);
    }
    for (const d of pendingDirs) this.dirs.add(d);
    for (const [p, f] of pendingFiles) {
      const old = this.files.get(p);
      if (old && old.handle && old.handle !== f.handle)
        try { old.handle.close(); } catch { /* replaced below */ }
      this.files.set(p, f);
    }
    this.opfsRoot = root;
  }
  #queuePersist(op) { this.persistQueue.push(op); }
  // Drain queued persist ops. An op leaves the queue only after it
  // succeeds: a failure names the op and path, keeps the failed and
  // remaining ops queued for retry, and throws -- the old shape
  // spliced the whole queue first, so one failure silently dropped
  // every later persist. Returns the count persisted this call.
  async flushAsync() {
    if (!this.opfsRoot) {
      if (this.persistQueue.length === 0) return 0;
      refuse("flushAsync: " + this.persistQueue.length +
        " persist op(s) queued but no OPFS root was preloaded; " +
        "refusing to report them persisted");
    }
    if (this.flushing)
      refuse("flushAsync: already in progress; concurrent drains " +
        "would double-apply persist ops");
    this.flushing = true;
    let done = 0;
    try {
      while (this.persistQueue.length > 0) {
        const op = this.persistQueue[0];
        await this.#flushOne(op);
        this.persistQueue.shift();
        done++;
      }
    } finally { this.flushing = false; }
    return done;
  }
  async #flushOne(op) {
    const stage = "flushAsync " + op.kind + " " + op.path;
    if (!["mkdir", "write", "remove"].includes(op.kind))
      refuse(stage + ": unknown persist op kind");
    const segs = String(op.path).split("/").filter(Boolean)
      .map((s) => needSegment(s, stage));
    if (segs.length === 0) refuse(stage + ": empty path");
    let dir = this.opfsRoot;
    try {
      for (const s of segs.slice(0, -1)) {
        if (typeof dir.getDirectoryHandle !== "function")
          refuse(stage + ": directory handle has no getDirectoryHandle()");
        dir = await dir.getDirectoryHandle(s, { create: true });
      }
    } catch (e) {
      if (e && e.code === "SA_BROWSER_OPFS") throw e;
      refuse(stage + ": resolving parent directory failed: " +
        errText(e), e);
    }
    const name = segs[segs.length - 1];
    if (op.kind === "mkdir") {
      try { await dir.getDirectoryHandle(name, { create: true }); }
      catch (e) { refuse(stage + " failed: " + errText(e), e); }
    } else if (op.kind === "write") {
      if (!(op.data instanceof Uint8Array))
        refuse(stage + ": queued data is not a Uint8Array");
      let fh;
      try { fh = await dir.getFileHandle(name, { create: true }); }
      catch (e) { refuse(stage + " failed: " + errText(e), e); }
      if (Array.isArray(fh))
        refuse(stage + ": getFileHandle returned an array, " +
          "not a file handle");
      if (!fh || typeof fh.createSyncAccessHandle !== "function")
        refuse(stage + ": getFileHandle returned no file handle " +
          "with createSyncAccessHandle()");
      let ah;
      try { ah = await fh.createSyncAccessHandle(); }
      catch (e) {
        refuse(stage + ": createSyncAccessHandle failed: " +
          errText(e), e);
      }
      needSyncHandle(ah, stage);
      let failure = null;
      try {
        ah.truncate(0);
        if (needSizeValue(ah.getSize(), stage) !== 0)
          refuse(stage + ": truncate(0) did not take, size is " +
            ah.getSize());
        const written = ah.write(op.data, { at: 0 });
        if (written !== undefined && written !== op.data.length)
          refuse(stage + ": short write, " + written + " of " +
            op.data.length + " bytes");
        ah.flush();
        const size = needSizeValue(ah.getSize(), stage);
        if (size !== op.data.length)
          refuse(stage + ": persisted size is " + size +
            ", expected " + op.data.length);
      } catch (e) { failure = e; }
      try { ah.close(); }
      catch (e) { if (!failure) failure = e; }
      if (failure) {
        if (failure.code === "SA_BROWSER_OPFS") throw failure;
        refuse(stage + " failed: " + errText(failure), failure);
      }
    } else { // remove
      if (typeof dir.removeEntry !== "function")
        refuse(stage + ": directory handle has no removeEntry()");
      try {
        await dir.removeEntry(name, { recursive: !!op.recursive });
      } catch (e) {
        // Already gone is the desired end state; anything else
        // (lock, quota, permission) must not pass as persisted.
        if (e && e.name === "NotFoundError") return;
        refuse(stage + " failed: " + errText(e), e);
      }
    }
  }
  #writeThrough(f, path) {
    if (f.handle) {
      f.handle.truncate(0);
      const written = f.handle.write(f.data, { at: 0 });
      if (written !== undefined && written !== f.data.length)
        refuse("write-through " + path + ": short write, " +
          written + " of " + f.data.length + " bytes");
      f.handle.flush();
    } else this.#queuePersist({ kind: "write", path, data: f.data.slice() });
    f.mtime = Date.now();
  }

  // ctx: {mem, readStr, readBytes, allocDesc, setErrno, writeOut,
  // writeErr, readStdin, unreadStdin, sleepMs, winsize,
  // terminal, umask} supplied by
  // host.mjs. umask is a getter for the guest's current mask
  // (sa_umask lives in host.mjs); creations here consume it the
  // same way the in-memory face does, or the browser guest's
  // umask would answer but shape nothing.
  externs(ctx) {
    // Ctx exact: this overlay replaces the FS externs wholesale,
    // so a malformed ctx is the only gate left. Unchecked, null
    // crashed unnamed in destructuring, an array/missing/string
    // callback was accepted to fail unnamed at first guest call,
    // a string umask silently fell back to 0o022 (the caller's
    // mask shaping nothing, no error), and a string terminal
    // answered isatty by truthiness. host.mjs passes exactly the
    // keys below, optional ones possibly undefined.
    if (!ctx || typeof ctx !== "object" || Array.isArray(ctx))
      throw new TypeError("opfs-fs externs: ctx must be an object, got " +
        (ctx === null ? "null" : Array.isArray(ctx) ? "array"
          : typeof ctx));
    const CTX_REQUIRED = ["mem", "readStr", "readBytes", "allocDesc",
      "setErrno", "writeOut", "writeErr"];
    const CTX_OPTIONAL = ["readStdin", "unreadStdin", "sleepMs",
      "winsize", "umask"];
    // readStdin/unreadStdin types are the pair check below.
    const ctxBad = CTX_REQUIRED.filter((k) => typeof ctx[k] !== "function")
      .concat(CTX_OPTIONAL.filter((k) => k !== "readStdin"
        && k !== "unreadStdin" && ctx[k] !== undefined
        && typeof ctx[k] !== "function"));
    if (ctxBad.length)
      throw new TypeError("opfs-fs externs: ctx callbacks not " +
        "functions: " + ctxBad.join(", "));
    if (ctx.terminal !== undefined && typeof ctx.terminal !== "boolean")
      throw new TypeError("opfs-fs externs: ctx.terminal must be a " +
        "boolean, got " + typeof ctx.terminal);
    const ctxUnknown = Object.keys(ctx).filter((k) =>
      !CTX_REQUIRED.includes(k) && !CTX_OPTIONAL.includes(k)
      && k !== "terminal");
    if (ctxUnknown.length)
      throw new TypeError("opfs-fs externs: ctx unknown keys: " +
        ctxUnknown.join(", "));
    const { readStr, readBytes, allocDesc, setErrno } = ctx;
    const fail = (e) => { setErrno(e); return 1n; };       // status
    const nfail = (e) => -e;                               // neg-errno i32
    const dv = () => new DataView(ctx.mem().buffer);
    // Stdin pair exact (host.mjs's own face already is): this
    // overlay replaces sa_fd_read/epoll, so its chunk shape is
    // the only gate left. An unchecked return crashed unnamed
    // (null/string/array) or as BigInt(NaN) (ArrayBuffer/number,
    // length undefined), and readStdin without unreadStdin
    // silently dropped every byte past cap -- and the whole
    // queue on an epoll peek. Real callers pair the two.
    if ((ctx.readStdin === undefined) !== (ctx.unreadStdin === undefined)
        || (ctx.readStdin !== undefined
          && (typeof ctx.readStdin !== "function"
            || typeof ctx.unreadStdin !== "function")))
      throw new TypeError("opfs-fs externs: ctx.readStdin and " +
        "ctx.unreadStdin must be supplied together as functions");
    const stdinChunk = () => {
      if (!ctx.readStdin) return new Uint8Array(0);
      const data = ctx.readStdin();
      if (!(data instanceof Uint8Array))
        throw new TypeError("opfs-fs externs: ctx.readStdin must " +
          "return a Uint8Array, got " +
          (data === null ? "null" : Array.isArray(data) ? "array"
            : typeof data));
      return data;
    };
    // Empty and NUL-bearing paths name nothing (unix.ml refuses
    // them with ENOENT before the exit; a host that normalized ""
    // to the cwd would answer exists/canonicalize for a path the
    // guest never named). "" is in no map, so every extern below
    // answers its family's ENOENT shape for it.
    const path = (ptr, len) => {
      const s = readStr(ptr, len);
      if (typeof s !== "string" || s === "" || s.includes("\0"))
        return "";
      return normalizePath(s, this.cwd);
    };
    const umaskOf = () => typeof ctx.umask === "function"
      ? ctx.umask() & 0o777 : 0o022;
    const isUrandom = (p) => p === "/dev/urandom";
    const existsPath = (p) => this.dirs.has(p) || this.files.has(p) ||
      isUrandom(p);
    // Parent must be a directory: a file parent is ENOTDIR, a
    // missing one ENOENT -- conflating them misleads guest retries.
    // The empty path (empty/NUL guest path, see path() above) has
    // no parent: parentOf("") falls back to "/", which let mkdir,
    // open-create and rename-to plant a "" entry that exists,
    // stat and chdir then answered for. It names nothing: ENOENT.
    const parentErr = (p) => {
      if (p === "") return E.ENOENT;
      const par = parentOf(p);
      if (this.dirs.has(par)) return 0;
      return this.files.has(par) || isUrandom(par) ? E.ENOTDIR : E.ENOENT;
    };
    const statInto = (p, out) => {
      const isDir = this.dirs.has(p), f = this.files.get(p);
      if (!isDir && !f && !isUrandom(p)) return nfail(E.ENOENT);
      const o = Number(out), view = dv();
      for (let i = 0; i < 144; i += 8) view.setBigInt64(o + i, 0n, true);
      view.setBigInt64(o + 0, 1n, true);                    // dev
      view.setBigInt64(o + 8, BigInt(this.ino(p)), true);   // ino stable
      view.setBigInt64(o + 16, isDir ? 2n : 1n, true);      // nlink
      view.setInt32(o + 24, isDir
        ? 0o040000 | (this.dirModes.get(p) ?? 0o755)
        : f ? f.mode : 0o020666, true);
      view.setInt32(o + 28, 1000, true); view.setInt32(o + 32, 1000, true);
      const size = f ? f.data.length : isDir ? 4096 : 0;
      view.setBigInt64(o + 48, BigInt(size), true);
      view.setBigInt64(o + 56, 4096n, true);
      view.setBigInt64(o + 64, BigInt(Math.ceil(size / 512)), true);
      const mtime = f ? f.mtime
        : this.dirMtimes.get(p) ?? Date.now();
      const t = BigInt(Math.floor(mtime / 1000));
      view.setBigInt64(o + 72, t, true);
      view.setBigInt64(o + 88, t, true);
      view.setBigInt64(o + 104, t, true);
      return 0;
    };
    const allocFd = (entry) => {
      const fd = this.nextFd++; this.fds.set(fd, entry);
      this.cloexec.delete(fd); return fd;
    };
    // Resolve a bare fd to its open description, or null. Only
    // exactly 0/1/2 are stdio: a negative fd previously fell into
    // the fd<=2 branches and fstat/close/dup answered success for
    // a descriptor that does not exist. A dup2 target in the map
    // wins over the stdio default for that number.
    const descFor = (fd) => {
      if (!Number.isSafeInteger(fd) || fd < 0 || fd > MAX_FD)
        return null;
      if (this.fds.has(fd)) return this.fds.get(fd);
      if (fd <= 2 && !this.stdioClosed.has(fd))
        return this.stdioDesc[fd];
      return null;
    };
    // Guest buffer range must lie inside linear memory; otherwise
    // mem.set throws into the guest as a trap instead of EFAULT.
    const bufOk = (buf, len) => {
      const b = Number(buf);
      return Number.isSafeInteger(b) && b >= 0 &&
        b + len <= ctx.mem().length;
    };
    const host = {
      sa_std_fs_exists: (ptr, len) =>
        existsPath(path(ptr, len)) ? 0n : 1n,
      sa_fs_create_dir_mode: (ptr, len, mode) => {
        const p = path(ptr, len);
        if (existsPath(p)) return fail(E.EEXIST);
        const pe = parentErr(p); if (pe) return fail(pe);
        this.dirs.add(p);
        // The mode argument is real: store it so stat/chmod/access
        // agree instead of every directory reporting 0755.
        this.dirModes.set(p,
          (Number(mode) ? Number(mode) & 0o7777 : 0o777)
            & ~umaskOf());
        this.dirMtimes.set(p, Date.now());
        this.#queuePersist({ kind: "mkdir", path: p });
        return 0n;
      },
      sa_fs_remove_dir: (ptr, len) => {
        const p = path(ptr, len);
        if (this.files.has(p) || isUrandom(p)) return fail(E.ENOTDIR);
        if (!this.dirs.has(p)) return fail(E.ENOENT);
        // Removing the cwd (or an ancestor) would leave relative
        // paths resolving inside a directory that no longer
        // exists; refuse loudly instead of dangling the cwd.
        if (p === "/" || this.cwd === p ||
            this.cwd.startsWith(p + "/"))
          return fail(E.EINVAL);
        for (const d of this.dirs) if (d !== p && parentOf(d) === p)
          return fail(E.ENOTEMPTY);
        for (const f of this.files.keys()) if (parentOf(f) === p)
          return fail(E.ENOTEMPTY);
        this.dirs.delete(p); this.dirModes.delete(p);
        this.dirMtimes.delete(p); this.inos.delete(p);
        this.#queuePersist({ kind: "remove", path: p });
        return 0n;
      },
      sa_std_fs_remove: (ptr, len) => {
        const p = path(ptr, len);
        if (this.dirs.has(p)) return fail(E.EISDIR);
        const f = this.files.get(p);
        if (!f) return fail(isUrandom(p) ? E.EINVAL : E.ENOENT);
        if (f.handle) { f.handle.close(); f.handle = null; }
        this.files.delete(p); this.inos.delete(p);
        this.#queuePersist({ kind: "remove", path: p });
        return 0n;
      },
      sa_fs_rename: (fp, fl, tp, tl) => {
        const from = path(fp, fl), to = path(tp, tl);
        const srcFile = this.files.get(from);
        const srcDir = this.dirs.has(from);
        if (!srcFile && !srcDir)
          return fail(isUrandom(from) ? E.EINVAL : E.ENOENT);
        // Self-rename is a no-op success; the old shape queued a
        // write then a remove of the same path, deleting the file
        // at flush time. Renaming a directory into its own subtree
        // likewise queued a recursive remove over the result.
        if (from === to) return 0n;
        // Renaming the root renamed "/" alone (children do not
        // start with "//"), leaving every other path parentless.
        if (srcDir && from === "/") return fail(E.EINVAL);
        if (srcDir && to.startsWith(from + "/")) return fail(E.EINVAL);
        const pe = parentErr(to); if (pe) return fail(pe);
        const dstFile = this.files.get(to), dstDir = this.dirs.has(to);
        if (srcFile && (dstDir || isUrandom(to))) return fail(E.EISDIR);
        if (srcDir && (dstFile || isUrandom(to))) return fail(E.ENOTDIR);
        if (srcDir && dstDir) {
          for (const d of this.dirs)
            if (d !== to && parentOf(d) === to) return fail(E.ENOTEMPTY);
          for (const f of this.files.keys())
            if (parentOf(f) === to) return fail(E.ENOTEMPTY);
          this.dirs.delete(to); this.dirModes.delete(to);
          this.dirMtimes.delete(to); this.inos.delete(to);
        }
        if (dstFile && dstFile !== srcFile && dstFile.handle) {
          dstFile.handle.close(); dstFile.handle = null;
        }
        // A sync handle is bound to the old OPFS path: writing
        // through it after a rename persists to the path the
        // queued remove then deletes. Close it and queue a real
        // write at the new path; later writes queue like any
        // created file until flushAsync.
        const moveFile = (f, np) => {
          if (f.handle) { f.handle.close(); f.handle = null; }
          this.#queuePersist({ kind: "write", path: np,
            data: f.data.slice() });
          f.mtime = Date.now();
        };
        const moveMeta = (a, b) => {
          if (this.inos.has(a)) {
            this.inos.set(b, this.inos.get(a)); this.inos.delete(a);
          }
          if (this.dirModes.has(a)) {
            this.dirModes.set(b, this.dirModes.get(a));
            this.dirModes.delete(a);
          }
          if (this.dirMtimes.has(a)) {
            this.dirMtimes.set(b, this.dirMtimes.get(a));
            this.dirMtimes.delete(a);
          }
        };
        if (srcFile) {
          this.files.delete(from); this.files.set(to, srcFile);
          moveMeta(from, to); moveFile(srcFile, to);
          this.#queuePersist({ kind: "remove", path: from });
          return 0n;
        }
        for (const d of [...this.dirs])
          if (d === from || d.startsWith(from + "/")) {
            const np = to + d.slice(from.length);
            this.dirs.delete(d); this.dirs.add(np); moveMeta(d, np);
            this.#queuePersist({ kind: "mkdir", path: np });
          }
        for (const [fp2, f] of [...this.files])
          if (fp2.startsWith(from + "/")) {
            const np = to + fp2.slice(from.length);
            this.files.delete(fp2); this.files.set(np, f);
            moveMeta(fp2, np); moveFile(f, np);
          }
        if (this.cwd === from || this.cwd.startsWith(from + "/"))
          this.cwd = to + this.cwd.slice(from.length);
        this.#queuePersist({ kind: "remove", path: from, recursive: true });
        return 0n;
      },
      sa_fs_set_times_ms: (ptr, len, _ams, mms) => {
        const p = path(ptr, len), ms = Number(mms);
        // An unchecked mtime (NaN/Infinity/huge) later makes stat
        // throw converting it to BigInt; refuse it at the door.
        if (!Number.isSafeInteger(ms) || ms < 0 ||
            ms > 253402300799999)
          return fail(E.EINVAL);
        const f = this.files.get(p);
        if (f) { f.mtime = ms; return 0n; }
        if (this.dirs.has(p)) { this.dirMtimes.set(p, ms); return 0n; }
        return fail(isUrandom(p) ? E.EINVAL : E.ENOENT);
      },
      sa_std_fs_canonicalize: (ptr, len, outHandle) => {
        const p = path(ptr, len);
        if (!existsPath(p)) return fail(E.ENOENT);
        dv().setBigInt64(Number(outHandle), allocDesc(p), true);
        return 0n;
      },
      // No symlinks in OPFS: loud ENOSYS/EINVAL, never fake success.
      sa_fs_symlink: () => fail(E.ENOSYS),
      sa_fs_hard_link: () => fail(E.ENOSYS),
      sa_std_fs_read_link: (ptr, len) =>
        existsPath(path(ptr, len)) ? fail(E.EINVAL) : fail(E.ENOENT),
      sa_std_fs_read_dir_entries: (ptr, len, maxEntries, outHandle) => {
        const p = path(ptr, len), max = Number(maxEntries);
        // slice(0, -1) silently drops entries from the end; a
        // negative cap is a caller bug, not a shorter listing.
        if (!Number.isSafeInteger(max) || max < 0)
          return fail(E.EINVAL);
        if (this.files.has(p) || isUrandom(p)) return fail(E.ENOTDIR);
        if (!this.dirs.has(p)) return fail(E.ENOENT);
        const names = [];
        for (const d of this.dirs)
          if (d !== p && parentOf(d) === p) names.push({ name: baseOf(d), kind: 4 });
        for (const f of this.files.keys())
          if (parentOf(f) === p) names.push({ name: baseOf(f), kind: 8 });
        if (p === "/dev") names.push({ name: "urandom", kind: 2 });
        this.snapshot = names.slice(0, max);
        dv().setBigInt64(Number(outHandle), 1n, true); // opaque snapshot id
        return 0n;
      },
      sa_fs_dir_entries_len: () => BigInt(this.snapshot.length),
      sa_fs_dir_entries_entry: (_h, index, outPtr, outLen, outKind) => {
        const e = this.snapshot[Number(index)];
        if (!e) return fail(E.EINVAL);
        const desc = allocDesc(e.name); // bytes at desc+16
        const view = dv();
        view.setBigInt64(Number(outPtr), desc + 16n, true);
        view.setBigInt64(Number(outLen),
          BigInt(new TextEncoder().encode(e.name).length), true);
        view.setBigInt64(Number(outKind), BigInt(e.kind), true);
        return 0n;
      },
      sa_stat: (ptr, len, out) => statInto(path(ptr, len), out),
      sa_lstat: (ptr, len, out) => statInto(path(ptr, len), out),
      sa_fstat: (fd, out) => {
        const f = descFor(Number(fd));
        if (!f) return nfail(E.EBADF);
        if (f.stdio !== undefined) { // stdio: char device shape
          const o = Number(out), view = dv();
          for (let i = 0; i < 144; i += 8)
            view.setBigInt64(o + i, 0n, true);
          view.setBigInt64(o + 8, BigInt(3 + f.stdio), true);
          view.setBigInt64(o + 16, 1n, true);
          view.setInt32(o + 24, 0o020666, true);
          return 0;
        }
        if (f.pipe) {
          const o = Number(out), view = dv();
          for (let i = 0; i < 144; i += 8) view.setBigInt64(o + i, 0n, true);
          view.setBigInt64(o + 8, BigInt(this.ino("pipe" + f.pipe.id)), true);
          view.setBigInt64(o + 16, 1n, true);
          view.setInt32(o + 24, 0o010644, true);
          view.setBigInt64(o + 48, BigInt(f.pipe.buf.length), true);
          return 0;
        }
        return statInto(f.path, out);
      },
      sa_access: (ptr, len, mode) => {
        const p = path(ptr, len), m = Number(mode ?? 0);
        if (!Number.isSafeInteger(m) || m < 0 || m > 7)
          return nfail(E.EINVAL);
        if (!existsPath(p)) return nfail(E.ENOENT);
        // The mode argument is real: F_OK is existence, R/W/X are
        // judged against the stored owner bits (uid 1000 owns
        // everything here), not answered 0 for every path.
        const perm = this.dirs.has(p)
          ? (this.dirModes.get(p) ?? 0o755)
          : this.files.has(p) ? this.files.get(p).mode & 0o7777 : 0o666;
        if ((m & 4) && !(perm & 0o400)) return nfail(E.EACCES);
        if ((m & 2) && !(perm & 0o200)) return nfail(E.EACCES);
        if ((m & 1) && !(perm & 0o100)) return nfail(E.EACCES);
        return 0;
      },
      sa_chmod: (ptr, len, mode) => {
        const p = path(ptr, len), f = this.files.get(p);
        if (isUrandom(p)) return nfail(E.EINVAL);
        if (!f && !this.dirs.has(p)) return nfail(E.ENOENT);
        if (f) f.mode = 0o100000 | (Number(mode) & 0o7777);
        else this.dirModes.set(p, Number(mode) & 0o7777);
        return 0;
      },
      sa_fchmod: (fd, mode) => {
        const f = descFor(Number(fd));
        if (!f || f.pathOnly) return nfail(E.EBADF);
        if (f.stdio !== undefined || f.pipe || f.dev)
          return nfail(E.EINVAL);
        if (f.dir) {
          this.dirModes.set(f.path, Number(mode) & 0o7777);
          return 0;
        }
        const file = this.files.get(f.path);
        if (!file) return nfail(E.EBADF);
        file.mode = 0o100000 | (Number(mode) & 0o7777);
        return 0;
      },
      sa_std_fs_open_options: (ptr, len, flags, createMode, custom, outHandle) => {
        const p = path(ptr, len), fl = Number(flags), cu = Number(custom);
        // Unknown flag bits are refused, not silently dropped: a
        // bit this host does not know is a semantic it cannot
        // honor. NONBLOCK would change read behavior we cannot
        // honor synchronously, and SYNC/DSYNC promise durability
        // the queued persist cannot give a created file before
        // flushAsync -- all refuse loudly (status+errno).
        // NOCTTY is honored by construction (no controlling
        // terminal is ever acquired) and CLOEXEC is really stored.
        if (!Number.isSafeInteger(fl) || fl < 0 || (fl & ~31) ||
            !Number.isSafeInteger(cu) || cu < 0 || (cu & ~CUSTOM_KNOWN))
          return fail(E.EINVAL);
        if (cu & CUSTOM.O_NONBLOCK) return fail(E.EINVAL);
        if (cu & (CUSTOM.O_SYNC | CUSTOM.O_DSYNC)) return fail(E.EINVAL);
        const wantCreate = (fl & 4) || (cu & CUSTOM.O_CREAT);
        const isDir = this.dirs.has(p);
        let f = this.files.get(p);
        const finish = (desc) => {
          const fd = allocFd(desc);
          if (cu & CUSTOM.O_CLOEXEC) this.cloexec.add(fd);
          dv().setBigInt64(Number(outHandle), BigInt(fd + 1000000), true);
          return 0n;
        };
        if ((cu & CUSTOM.O_PATH)) {
          if (!existsPath(p)) return fail(E.ENOENT);
          if ((cu & CUSTOM.O_DIRECTORY) && !isDir) return fail(E.ENOTDIR);
          return finish({ path: p, pos: 0, dir: isDir, pathOnly: true });
        }
        if (isUrandom(p)) {
          // The read branch for this path existed but no open
          // could reach it (the path was in no map), so the
          // guest's entropy source answered ENOENT.
          if (cu & CUSTOM.O_DIRECTORY) return fail(E.ENOTDIR);
          if (wantCreate && (cu & CUSTOM.O_EXCL)) return fail(E.EEXIST);
          return finish({ path: p, pos: 0, dev: "urandom",
            readable: !(fl & 2) || !!(fl & 1), writable: !!(fl & 2) });
        }
        if (isDir) {
          if (wantCreate && (cu & CUSTOM.O_EXCL)) return fail(E.EEXIST);
          if ((fl & 2) || (fl & 8) || (cu & CUSTOM.O_TRUNC))
            return fail(E.EISDIR); // write/truncate-open a directory
          return finish({ path: p, pos: 0, dir: true,
            readable: true, writable: false });
        }
        if ((cu & CUSTOM.O_DIRECTORY) && f) return fail(E.ENOTDIR);
        if (!f) {
          if (!wantCreate) return fail(E.ENOENT);
          const pe = parentErr(p); if (pe) return fail(pe);
          f = this.#file(new Uint8Array(0));
          f.mode = 0o100000 |
            ((Number(createMode) ? Number(createMode) & 0o7777 : 0o666)
              & ~umaskOf());
          this.files.set(p, f);
          this.#queuePersist({ kind: "write", path: p, data: new Uint8Array(0) });
        } else if (wantCreate && (cu & CUSTOM.O_EXCL)) {
          return fail(E.EEXIST);
        }
        if ((fl & 8) || (cu & CUSTOM.O_TRUNC)) {
          f.data = new Uint8Array(0); this.#writeThrough(f, p);
        }
        const append = !!((fl & 16) || (cu & CUSTOM.O_APPEND));
        return finish({ path: p, pos: append ? f.data.length : 0,
          dir: false, append, readable: !(fl & 2) || !!(fl & 1),
          writable: !!(fl & 2) });
      },
      sa_fd_read: (fd, buf, cap) => {
        fd = Number(fd); cap = Number(cap);
        const f = descFor(fd);
        if (!f || f.pathOnly || f.dir) { setErrno(E.EBADF); return -1n; }
        if (!Number.isSafeInteger(cap) || cap < 0) {
          setErrno(E.EINVAL); return -1n;
        }
        if (!bufOk(buf, cap)) { setErrno(E.EFAULT); return -1n; }
        if (f.stdio !== undefined) {
          if (f.stdio !== 0) { setErrno(E.EBADF); return -1n; }
          const data = stdinChunk();
          const n = Math.min(cap, data.length);
          if (n > 0) ctx.mem().set(data.subarray(0, n), Number(buf));
          if (data.length > n) ctx.unreadStdin(data.subarray(n));
          return BigInt(n); // 0 = EOF (empty queue, no SAB)
        }
        if (f.pipe) {
          if (f.pipeEnd !== "read") { setErrno(E.EBADF); return -1n; }
          const n = Math.min(cap, f.pipe.buf.length);
          if (n > 0) ctx.mem().set(f.pipe.buf.subarray(0, n), Number(buf));
          f.pipe.buf = f.pipe.buf.slice(n);
          return BigInt(n); // 0 when drained (EOF shape; see README)
        }
        // Access mode is real: a write-only description does not
        // read, whatever path it names.
        if (!f.readable) { setErrno(E.EBADF); return -1n; }
        if (f.dev === "urandom") {
          // getRandomValues refuses views over 65536 bytes; fill
          // the guest buffer in chunks instead of throwing.
          const mem = ctx.mem(), base = Number(buf);
          for (let off = 0; off < cap; off += 65536)
            globalThis.crypto.getRandomValues(mem.subarray(
              base + off, base + Math.min(cap, off + 65536)));
          return BigInt(cap);
        }
        const file = this.files.get(f.path);
        if (!file) { setErrno(E.EBADF); return -1n; }
        const n = Math.min(cap, Math.max(0, file.data.length - f.pos));
        if (n > 0) ctx.mem().set(file.data.subarray(f.pos, f.pos + n),
          Number(buf));
        f.pos += n; return BigInt(n);
      },
      sa_fd_write: (fd, buf, len) => {
        fd = Number(fd); len = Number(len);
        const f = descFor(fd);
        if (!f || f.pathOnly || f.dir) { setErrno(E.EBADF); return -1n; }
        if (!Number.isSafeInteger(len) || len < 0) {
          setErrno(E.EINVAL); return -1n;
        }
        if (!bufOk(buf, len)) { setErrno(E.EFAULT); return -1n; }
        const data = readBytes(buf, len);
        if (f.stdio !== undefined) {
          if (f.stdio === 1) ctx.writeOut(new TextDecoder().decode(data));
          else if (f.stdio === 2) ctx.writeErr(new TextDecoder().decode(data));
          else { setErrno(E.EBADF); return -1n; }
          return BigInt(len);
        }
        if (f.pipe) {
          if (f.pipeEnd !== "write") { setErrno(E.EBADF); return -1n; }
          const nb = new Uint8Array(f.pipe.buf.length + data.length);
          nb.set(f.pipe.buf); nb.set(data, f.pipe.buf.length);
          f.pipe.buf = nb; return BigInt(len);
        }
        if (!f.writable) { setErrno(E.EBADF); return -1n; }
        if (f.dev === "urandom") return BigInt(len); // discarded
        const file = this.files.get(f.path);
        if (!file) { setErrno(E.EBADF); return -1n; }
        if (f.append) f.pos = file.data.length;
        const need = f.pos + data.length;
        if (need > MAX_FILE_BYTES) { setErrno(E.EFBIG); return -1n; }
        if (need > file.data.length) {
          const nf = new Uint8Array(need);
          nf.set(file.data); file.data = nf;
        }
        file.data.set(data, f.pos); f.pos = need;
        this.#writeThrough(file, f.path);
        return BigInt(len);
      },
      sa_fd_close: (fd) => {
        fd = Number(fd);
        if (this.fds.delete(fd)) { this.cloexec.delete(fd); return 0n; }
        if (Number.isSafeInteger(fd) && fd >= 0 && fd <= 2 &&
            !this.stdioClosed.has(fd)) {
          this.stdioClosed.add(fd); this.cloexec.delete(fd);
          return 0n;
        }
        setErrno(E.EBADF); return -1n;
      },
      sa_std_fs_file_seek: (fd, whence, off, outPos) => {
        const f = descFor(Number(fd));
        if (!f || f.pathOnly || f.dir) return fail(E.EBADF);
        if (f.pipe || f.stdio !== undefined || f.dev)
          return fail(E.ESPIPE);
        const file = this.files.get(f.path);
        if (!file) return fail(E.EBADF);
        // An unknown whence was silently treated as SEEK_END.
        const w = Number(whence), o = Number(off);
        if (w !== 0 && w !== 1 && w !== 2) return fail(E.EINVAL);
        if (!Number.isSafeInteger(o)) return fail(E.EINVAL);
        const base = w === 0 ? 0 : w === 1 ? f.pos : file.data.length;
        const pos = base + o;
        if (!Number.isSafeInteger(pos) || pos < 0)
          return fail(E.EINVAL);
        f.pos = pos;
        dv().setBigInt64(Number(outPos), BigInt(pos), true);
        return 0n;
      },
      sa_fs_file_truncate: (fd, newSize) => {
        const f = descFor(Number(fd));
        if (!f || f.pathOnly || f.dir || f.pipe ||
            f.stdio !== undefined || f.dev)
          return fail(E.EBADF);
        if (!f.writable) return fail(E.EBADF);
        const file = this.files.get(f.path);
        if (!file) return fail(E.EBADF);
        const size = Number(newSize);
        if (!Number.isSafeInteger(size) || size < 0)
          return fail(E.EINVAL);
        if (size > MAX_FILE_BYTES) return fail(E.EFBIG);
        const nf = new Uint8Array(size);
        nf.set(file.data.subarray(0, nf.length));
        file.data = nf; this.#writeThrough(file, f.path);
        return 0n;
      },
      sa_fs_file_sync: (fd) => {
        const f = descFor(Number(fd));
        if (!f || f.pathOnly || f.stdio !== undefined)
          return fail(E.EBADF);
        if (f.pipe || f.dev) return fail(E.EINVAL);
        const file = this.files.get(f.path);
        if (file && file.handle) file.handle.flush();
        return 0n;
      },
      // Dup is a true alias of the same open description (shared
      // offset), per the dup2/fcntl contract -- the old spread
      // copy split the offset between the two descriptors.
      sa_std_fd_dup_raw: (fd, outHandle) => {
        const src = descFor(Number(fd));
        if (!src) return fail(E.EBADF);
        const nfd = allocFd(src);
        dv().setBigInt64(Number(outHandle), BigInt(nfd + 1000000), true);
        return 0n;
      },
      sa_dup2: (oldfd, newfd, flags) => {
        oldfd = Number(oldfd); newfd = Number(newfd);
        const fl = Number(flags);
        if (fl !== 0 && fl !== CUSTOM.O_CLOEXEC)
          return nfail(E.EINVAL);
        if (!Number.isSafeInteger(newfd) || newfd < 0 ||
            newfd > MAX_FD)
          return nfail(E.EBADF);
        if (oldfd === newfd) {
          // Flagless self-dup succeeds even for a bad descriptor
          // (the frontend never calls it; stock edge). Naming
          // cloexec judges the descriptor and sets/clears the
          // flag in place.
          if (fl === 0) return newfd;
          if (!descFor(oldfd)) return nfail(E.EBADF);
          this.cloexec.add(newfd);
          return newfd;
        }
        const src = descFor(oldfd);
        if (!src) return nfail(E.EBADF);
        this.fds.set(newfd, src);
        this.stdioClosed.delete(newfd);
        if (fl === CUSTOM.O_CLOEXEC) this.cloexec.add(newfd);
        else this.cloexec.delete(newfd);
        if (newfd >= this.nextFd) this.nextFd = newfd + 1;
        return newfd;
      },
      sa_fcntl: (fd, cmd, arg) => {
        fd = Number(fd);
        const src = descFor(fd);
        if (!src) return nfail(E.EBADF);
        const c = Number(cmd), a = Number(arg);
        if (c === 2) {                                // F_SETFD
          if (a !== 0 && a !== 1) return nfail(E.EINVAL);
          if (a) this.cloexec.add(fd); else this.cloexec.delete(fd);
          return 0;
        }
        if (c === 1) return this.cloexec.has(fd) ? 1 : 0; // F_GETFD
        if (c === 1030) {                   // F_DUPFD_CLOEXEC
          if (!Number.isSafeInteger(a) || a < 0 || a > MAX_FD)
            return nfail(E.EINVAL);
          let nfd = a;
          while (this.fds.has(nfd) ||
              (nfd <= 2 && !this.stdioClosed.has(nfd))) nfd++;
          if (nfd > MAX_FD) return nfail(E.EINVAL);
          this.fds.set(nfd, src);
          this.stdioClosed.delete(nfd);
          this.cloexec.add(nfd);
          if (nfd >= this.nextFd) this.nextFd = nfd + 1;
          return nfd;
        }
        return nfail(E.EINVAL); // loud, not fake success
      },
      sa_pipe: (out, flags) => {
        const fl = Number(flags ?? 0);
        // NONBLOCK pipe reads cannot be honored synchronously;
        // unknown bits likewise refuse instead of being dropped.
        if (fl & CUSTOM.O_NONBLOCK) return nfail(E.EINVAL);
        if (fl & ~CUSTOM.O_CLOEXEC) return nfail(E.EINVAL);
        const pipe = { buf: new Uint8Array(0), id: this.nextFd };
        const r = allocFd({ pipe, pipeEnd: "read",
          readable: true, writable: false });
        const w = allocFd({ pipe, pipeEnd: "write",
          readable: false, writable: true });
        if (fl & CUSTOM.O_CLOEXEC) {
          this.cloexec.add(r); this.cloexec.add(w);
        }
        const view = dv();
        view.setInt32(Number(out), r, true);
        view.setInt32(Number(out) + 4, w, true);
        return 0;
      },
      sa_env_current_dir: () => allocDesc(this.cwd),
      sa_env_set_current_dir: (ptr, len) => {
        const p = path(ptr, len);
        if (this.files.has(p) || isUrandom(p)) {
          setErrno(E.ENOTDIR); return BigInt(E.ENOTDIR);
        }
        if (!this.dirs.has(p)) { setErrno(E.ENOENT); return BigInt(E.ENOENT); }
        this.cwd = p; return 0n;
      },
      sa_std_fd_is_terminal: (handle, outFlag) => {
        const f = descFor(Number(handle) - 1000000);
        dv().setBigInt64(Number(outFlag),
          ctx.terminal && f && f.stdio !== undefined ? 1n : 0n, true);
        return 0n;
      },
      sa_term_winsize: (handle, out) => {
        const f = descFor(Number(handle) - 1000000);
        if (!ctx.terminal || !f || f.stdio === undefined)
          return 8n; // probed pipe shape
        const ws = ctx.winsize ? ctx.winsize() : { cols: 80, rows: 24 };
        if (!ws || !Number.isSafeInteger(ws.cols) ||
            !Number.isSafeInteger(ws.rows) ||
            ws.cols < 1 || ws.cols > 65535 ||
            ws.rows < 1 || ws.rows > 65535)
          refuse("winsize() returned " + describeValue(ws) +
            "; refusing to wrap it into u16 fields");
        const view = dv();
        view.setUint16(Number(out), ws.rows, true);
        view.setUint16(Number(out) + 2, ws.cols, true);
        return 0n;
      },
      sa_ioctl: () => -25n, // -ENOTTY, honest for non-terminal requests
      // epoll, mirroring host.mjs: Unix.select routes through
      // sa_term_epoll_*, which was an ENOSYS stub on both faces.
      // Compressed statuses: 0 ok, 2 bad descriptor, 6 refused
      // (regular file, directory, O_PATH -- stock select counts
      // those ready at once), 1 other invalid, errno mirrored.
      // The instance is a real fd (handle fd+1000000); level-
      // triggered; HUP/ERR always reported. Wait slices through
      // ctx.sleepMs (browser syncDelay) when supplied.
      sa_term_epoll_create: (flags, outHandle) => {
        const fl = Number(flags);
        if (fl !== 0 && fl !== 524288) { setErrno(E.EINVAL); return 1n; }
        if (!bufOk(outHandle, 8)) { setErrno(E.EFAULT); return 1n; }
        const fd = allocFd({ epoll: new Map(),
          readable: false, writable: false });
        if (fl === 524288) this.cloexec.add(fd);
        dv().setBigInt64(Number(outHandle),
          BigInt(fd + 1000000), true);
        return 0n;
      },
      sa_term_epoll_ctl: (epoll, op, target, events, data) => {
        const e = descFor(Number(epoll) - 1000000);
        if (!e || !e.epoll) { setErrno(E.EBADF); return 2n; }
        const o = Number(op), tfd = Number(target) - 1000000;
        if (o !== 1 && o !== 2 && o !== 3) {
          setErrno(E.EINVAL); return 1n;
        }
        if (o === 2) { // DEL: events ignored
          if (!e.epoll.delete(tfd)) { setErrno(E.ENOENT); return 1n; }
          return 0n;
        }
        const f = descFor(tfd);
        if (!f) { setErrno(E.EBADF); return 2n; }
        if (f.epoll) { setErrno(40); return 1n; } // ELOOP
        if (f.dir || f.pathOnly || (f.path && !f.dev)) {
          setErrno(1); return 6n; // EPERM refused set
        }
        if (o === 1 && e.epoll.has(tfd)) {
          setErrno(E.EEXIST); return 1n;
        }
        if (o === 3 && !e.epoll.has(tfd)) {
          setErrno(E.ENOENT); return 1n;
        }
        e.epoll.set(tfd, { events: Number(events) >>> 0,
          data: BigInt(data) });
        return 0n;
      },
      sa_term_epoll_wait: (epoll, eventsPtr, maxEvents,
          timeoutMs, outCount) => {
        const e = descFor(Number(epoll) - 1000000);
        if (!e || !e.epoll) { setErrno(E.EBADF); return 2n; }
        const mx = Number(maxEvents), tms = Number(timeoutMs);
        if (!Number.isSafeInteger(mx) || mx < 1 || mx > 1048576) {
          setErrno(E.EINVAL); return 1n;
        }
        if (!Number.isSafeInteger(tms) || tms < -1) {
          setErrno(E.EINVAL); return 1n;
        }
        if (!bufOk(eventsPtr, mx * 16) || !bufOk(outCount, 8)) {
          setErrno(E.EFAULT); return 1n;
        }
        const readyMask = (tfd, want) => {
          const f = descFor(tfd);
          if (!f) return 8; // ERR: closed under the instance
          let m = 0;
          if (f.pipe) {
            let peer = false;
            for (const d of this.fds.values())
              if (d.pipe === f.pipe && d.pipeEnd !== f.pipeEnd)
                peer = true;
            if (f.pipeEnd === "read") {
              if (f.pipe.buf.length > 0) m |= 1;
              if (!peer) m |= 16;
            } else {
              if (f.pipe.buf.length < MAX_FILE_BYTES) m |= 4;
              if (!peer) m |= 8;
            }
          } else if (f.stdio === 0) {
            // Peek without consuming: pull the queue and put it
            // straight back. Empty queue reads EOF here, and
            // EOF is readable (IN|HUP).
            const data = stdinChunk();
            if (data.length) ctx.unreadStdin(data);
            m |= data.length > 0 ? 1 : 17;
          } else if (f.stdio !== undefined) {
            m |= 4;
          } else if (f.dev === "urandom") {
            if (f.readable) m |= 1;
            if (f.writable) m |= 4;
          }
          return m & (want | 8 | 16);
        };
        const deadline = tms < 0 ? Infinity : Date.now() + tms;
        for (;;) {
          const ready = [];
          for (const [tfd, reg] of e.epoll) {
            const m = readyMask(tfd, reg.events);
            if (m) ready.push([m, reg.data]);
            if (ready.length >= mx) break;
          }
          if (ready.length || Date.now() >= deadline) {
            const view = dv();
            ready.forEach(([m, data], i) => {
              const o = Number(eventsPtr) + i * 16;
              view.setInt32(o, m, true);
              view.setInt32(o + 4, 0, true);
              view.setBigInt64(o + 8, data, true);
            });
            view.setBigInt64(Number(outCount),
              BigInt(ready.length), true);
            return 0n;
          }
          const slice = Math.min(10, deadline - Date.now());
          if (ctx.sleepMs) ctx.sleepMs(slice);
          // No sleep hook: re-check until the deadline; the
          // guest is synchronous and nothing else can run, so
          // only the feeder/pipe state above can change.
        }
      },
      sa_term_epoll_close: (epoll) => {
        const fd = Number(epoll) - 1000000;
        const e = descFor(fd);
        if (!e || !e.epoll) { setErrno(E.EBADF); return 2n; }
        this.fds.delete(fd); this.cloexec.delete(fd);
        return 0n;
      },
    };
    return host;
  }
}
