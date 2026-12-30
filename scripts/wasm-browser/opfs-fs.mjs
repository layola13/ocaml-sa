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

const E = { ENOENT: 2, EIO: 5, EBADF: 9, EEXIST: 17, ENOTDIR: 20,
  EISDIR: 21, EINVAL: 22, ENOSYS: 38, ENOTEMPTY: 39 };
// sa_std open flag bits (not Linux O_*): 1 read, 2 write, 4 create,
// 8 truncate, 16 append. custom_flags are real Linux bits.
const CUSTOM = { O_CREAT: 64, O_EXCL: 128, O_TRUNC: 512, O_APPEND: 1024,
  O_NONBLOCK: 2048, O_DIRECTORY: 65536, O_PATH: 2097152 };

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
const errText = (e) => String(e && e.message || e);

function needSyncHandle(ah, stage) {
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
    refuse(stage + ": invalid entry name " + JSON.stringify(name));
  return name;
}
function needSizeValue(size, stage) {
  if (!Number.isSafeInteger(size) || size < 0)
    refuse(stage + ": getSize() returned " + JSON.stringify(size) +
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
    if (!root || typeof root !== "object" ||
        typeof root.values !== "function")
      refuse("preload root has no values(); OPFS directory shape " +
        "not as expected");
    const maxFile = opts.maxFileBytes ?? MAX_PRELOAD_FILE_BYTES;
    const maxTotal = opts.maxTotalBytes ?? MAX_PRELOAD_TOTAL_BYTES;
    const maxEntries = opts.maxEntries ?? MAX_PRELOAD_ENTRIES;
    const maxDepth = opts.maxDepth ?? MAX_PRELOAD_DEPTH;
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
            JSON.stringify(entry.kind) +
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
  // writeErr, readStdin, winsize, terminal} supplied by host.mjs.
  externs(ctx) {
    const { readStr, readBytes, allocDesc, setErrno } = ctx;
    const fail = (e) => { setErrno(e); return 1n; };       // status
    const nfail = (e) => -e;                               // neg-errno i32
    const dv = () => new DataView(ctx.mem().buffer);
    const path = (ptr, len) => normalizePath(readStr(ptr, len), this.cwd);
    const statInto = (p, out) => {
      const isDir = this.dirs.has(p), f = this.files.get(p);
      if (!isDir && !f) return nfail(E.ENOENT);
      const o = Number(out), view = dv();
      for (let i = 0; i < 144; i += 8) view.setBigInt64(o + i, 0n, true);
      view.setBigInt64(o + 0, 1n, true);                    // dev
      view.setBigInt64(o + 8, BigInt(this.ino(p)), true);   // ino stable
      view.setBigInt64(o + 16, isDir ? 2n : 1n, true);      // nlink
      view.setInt32(o + 24, isDir ? 0o040755 : f.mode, true);
      view.setInt32(o + 28, 1000, true); view.setInt32(o + 32, 1000, true);
      const size = f ? f.data.length : 4096;
      view.setBigInt64(o + 48, BigInt(size), true);
      view.setBigInt64(o + 56, 4096n, true);
      view.setBigInt64(o + 64, BigInt(Math.ceil(size / 512)), true);
      const t = BigInt(Math.floor((f ? f.mtime : Date.now()) / 1000));
      view.setBigInt64(o + 72, t, true);
      view.setBigInt64(o + 88, t, true);
      view.setBigInt64(o + 104, t, true);
      return 0;
    };
    const allocFd = (entry) => {
      const fd = this.nextFd++; this.fds.set(fd, entry); return fd;
    };
    const host = {
      sa_std_fs_exists: (ptr, len) => {
        const p = path(ptr, len);
        return (this.dirs.has(p) || this.files.has(p)) ? 0n : 1n;
      },
      sa_fs_create_dir_mode: (ptr, len) => {
        const p = path(ptr, len);
        if (this.dirs.has(p) || this.files.has(p)) return fail(E.EEXIST);
        if (!this.dirs.has(parentOf(p))) return fail(E.ENOENT);
        this.dirs.add(p); this.#queuePersist({ kind: "mkdir", path: p });
        return 0n;
      },
      sa_fs_remove_dir: (ptr, len) => {
        const p = path(ptr, len);
        if (!this.dirs.has(p)) return fail(E.ENOENT);
        for (const d of this.dirs) if (d !== p && parentOf(d) === p)
          return fail(E.ENOTEMPTY);
        for (const f of this.files.keys()) if (parentOf(f) === p)
          return fail(E.ENOTEMPTY);
        this.dirs.delete(p);
        this.#queuePersist({ kind: "remove", path: p });
        return 0n;
      },
      sa_std_fs_remove: (ptr, len) => {
        const p = path(ptr, len);
        if (this.dirs.has(p)) return fail(E.EISDIR);
        const f = this.files.get(p);
        if (!f) return fail(E.ENOENT);
        if (f.handle) { f.handle.close(); f.handle = null; }
        this.files.delete(p);
        this.#queuePersist({ kind: "remove", path: p });
        return 0n;
      },
      sa_fs_rename: (fp, fl, tp, tl) => {
        const from = path(fp, fl), to = path(tp, tl);
        if (!this.dirs.has(parentOf(to))) return fail(E.ENOENT);
        if (this.files.has(from)) {
          const f = this.files.get(from);
          this.files.delete(from); this.files.set(to, f);
          this.#writeThrough(f, to);
          this.#queuePersist({ kind: "remove", path: from });
          return 0n;
        }
        if (this.dirs.has(from)) {
          for (const d of [...this.dirs])
            if (d === from || d.startsWith(from + "/")) {
              this.dirs.delete(d); this.dirs.add(to + d.slice(from.length));
            }
          for (const [fp2, f] of [...this.files])
            if (fp2.startsWith(from + "/")) {
              this.files.delete(fp2);
              const np = to + fp2.slice(from.length);
              this.files.set(np, f); this.#writeThrough(f, np);
            }
          this.#queuePersist({ kind: "mkdir", path: to });
          this.#queuePersist({ kind: "remove", path: from, recursive: true });
          return 0n;
        }
        return fail(E.ENOENT);
      },
      sa_fs_set_times_ms: (ptr, len, _ams, mms) => {
        const f = this.files.get(path(ptr, len));
        if (!f) return fail(E.ENOENT);
        f.mtime = Number(mms); return 0n;
      },
      sa_std_fs_canonicalize: (ptr, len, outHandle) => {
        const p = path(ptr, len);
        if (!this.dirs.has(p) && !this.files.has(p)) return fail(E.ENOENT);
        dv().setBigInt64(Number(outHandle), allocDesc(p), true);
        return 0n;
      },
      // No symlinks in OPFS: loud ENOSYS/EINVAL, never fake success.
      sa_fs_symlink: () => fail(E.ENOSYS),
      sa_fs_hard_link: () => fail(E.ENOSYS),
      sa_std_fs_read_link: (ptr, len) => {
        const p = path(ptr, len);
        return (this.dirs.has(p) || this.files.has(p))
          ? fail(E.EINVAL) : fail(E.ENOENT);
      },
      sa_std_fs_read_dir_entries: (ptr, len, maxEntries, outHandle) => {
        const p = path(ptr, len);
        if (this.files.has(p)) return fail(E.ENOTDIR);
        if (!this.dirs.has(p)) return fail(E.ENOENT);
        const names = [];
        for (const d of this.dirs)
          if (d !== p && parentOf(d) === p) names.push({ name: baseOf(d), kind: 4 });
        for (const f of this.files.keys())
          if (parentOf(f) === p) names.push({ name: baseOf(f), kind: 8 });
        this.snapshot = names.slice(0, Number(maxEntries));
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
        const f = this.fds.get(Number(fd));
        if (Number(fd) <= 2) return statInto("/dev/std" + fd, out) === 0
          ? 0 : (() => { // stdio: char device shape
              const o = Number(out), view = dv();
              for (let i = 0; i < 144; i += 8)
                view.setBigInt64(o + i, 0n, true);
              view.setBigInt64(o + 8, BigInt(3 + Number(fd)), true);
              view.setBigInt64(o + 16, 1n, true);
              view.setInt32(o + 24, 0o020666, true);
              return 0; })();
        if (!f) return nfail(E.EBADF);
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
      sa_access: (ptr, len) => {
        const p = path(ptr, len);
        return (this.dirs.has(p) || this.files.has(p)) ? 0 : nfail(E.ENOENT);
      },
      sa_chmod: (ptr, len, mode) => {
        const p = path(ptr, len), f = this.files.get(p);
        if (!f && !this.dirs.has(p)) return nfail(E.ENOENT);
        if (f) f.mode = 0o100000 | (Number(mode) & 0o7777);
        return 0;
      },
      sa_fchmod: (fd, mode) => {
        const f = this.fds.get(Number(fd));
        if (!f) return nfail(E.EBADF);
        const file = this.files.get(f.path);
        if (file) file.mode = 0o100000 | (Number(mode) & 0o7777);
        return 0;
      },
      sa_std_fs_open_options: (ptr, len, flags, createMode, custom, outHandle) => {
        const p = path(ptr, len), fl = Number(flags), cu = Number(custom);
        // NONBLOCK on a regular file would change read behavior we
        // cannot honor synchronously: refuse loudly (status+errno).
        if (cu & CUSTOM.O_NONBLOCK) return fail(E.EINVAL);
        const wantCreate = (fl & 4) || (cu & CUSTOM.O_CREAT);
        const isDir = this.dirs.has(p);
        let f = this.files.get(p);
        if ((cu & CUSTOM.O_PATH)) {
          if (!f && !isDir) return fail(E.ENOENT);
          if ((cu & CUSTOM.O_DIRECTORY) && !isDir) return fail(E.ENOTDIR);
          const fd = allocFd({ path: p, pos: 0, dir: isDir, pathOnly: true });
          dv().setBigInt64(Number(outHandle), BigInt(fd + 1000000), true);
          return 0n;
        }
        if (isDir) {
          if (fl & 2) return fail(E.EISDIR); // write-open a directory
          const fd = allocFd({ path: p, pos: 0, dir: true });
          dv().setBigInt64(Number(outHandle), BigInt(fd + 1000000), true);
          return 0n;
        }
        if ((cu & CUSTOM.O_DIRECTORY) && f) return fail(E.ENOTDIR);
        if (!f) {
          if (!wantCreate) return fail(E.ENOENT);
          if (!this.dirs.has(parentOf(p))) return fail(E.ENOENT);
          f = this.#file(new Uint8Array(0));
          if (Number(createMode))
            f.mode = 0o100000 | (Number(createMode) & 0o7777);
          this.files.set(p, f);
          this.#queuePersist({ kind: "write", path: p, data: new Uint8Array(0) });
        } else if (wantCreate && (cu & CUSTOM.O_EXCL)) {
          return fail(E.EEXIST);
        }
        if ((fl & 8) || (cu & CUSTOM.O_TRUNC)) {
          f.data = new Uint8Array(0); this.#writeThrough(f, p);
        }
        const append = !!((fl & 16) || (cu & CUSTOM.O_APPEND));
        const fd = allocFd({ path: p, pos: append ? f.data.length : 0,
          dir: false, append, readable: !(fl & 2) || !!(fl & 1),
          writable: !!(fl & 2) });
        dv().setBigInt64(Number(outHandle), BigInt(fd + 1000000), true);
        return 0n;
      },
      sa_fd_read: (fd, buf, cap) => {
        fd = Number(fd); cap = Number(cap);
        if (fd === 0) {
          const data = ctx.readStdin ? ctx.readStdin() : new Uint8Array(0);
          const n = Math.min(cap, data.length);
          if (n > 0) ctx.mem().set(data.subarray(0, n), Number(buf));
          if (data.length > n && ctx.unreadStdin)
            ctx.unreadStdin(data.subarray(n));
          return BigInt(n); // 0 = EOF (empty queue, no SAB)
        }
        const f = this.fds.get(fd);
        if (!f || f.pathOnly || f.dir) { setErrno(E.EBADF); return -1n; }
        if (f.pipe) {
          if (f.pipeEnd !== "read") { setErrno(E.EBADF); return -1n; }
          const n = Math.min(cap, f.pipe.buf.length);
          if (n > 0) ctx.mem().set(f.pipe.buf.subarray(0, n), Number(buf));
          f.pipe.buf = f.pipe.buf.slice(n);
          return BigInt(n); // 0 when drained (EOF shape; see README)
        }
        if (f.path === "/dev/urandom") {
          const data = new Uint8Array(cap);
          globalThis.crypto.getRandomValues(data);
          ctx.mem().set(data, Number(buf)); return BigInt(cap);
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
        const data = readBytes(buf, len);
        if (fd === 1) { ctx.writeOut(new TextDecoder().decode(data)); return BigInt(len); }
        if (fd === 2) { ctx.writeErr(new TextDecoder().decode(data)); return BigInt(len); }
        const f = this.fds.get(fd);
        if (!f || f.pathOnly || f.dir || !f.writable && !f.pipe) {
          setErrno(E.EBADF); return -1n;
        }
        if (f.pipe) {
          if (f.pipeEnd !== "write") { setErrno(E.EBADF); return -1n; }
          const nb = new Uint8Array(f.pipe.buf.length + data.length);
          nb.set(f.pipe.buf); nb.set(data, f.pipe.buf.length);
          f.pipe.buf = nb; return BigInt(len);
        }
        const file = this.files.get(f.path);
        if (!file) { setErrno(E.EBADF); return -1n; }
        if (f.append) f.pos = file.data.length;
        const need = f.pos + data.length;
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
        if (fd <= 2) return 0n;
        if (!this.fds.delete(fd)) { setErrno(E.EBADF); return -1n; }
        return 0n;
      },
      sa_std_fs_file_seek: (fd, whence, off, outPos) => {
        const f = this.fds.get(Number(fd));
        if (!f || f.dir || f.pipe) return fail(E.EBADF);
        const file = this.files.get(f.path);
        const base = Number(whence) === 0 ? 0
          : Number(whence) === 1 ? f.pos : (file ? file.data.length : 0);
        const pos = base + Number(off);
        if (pos < 0) return fail(E.EINVAL);
        f.pos = pos;
        dv().setBigInt64(Number(outPos), BigInt(pos), true);
        return 0n;
      },
      sa_fs_file_truncate: (fd, newSize) => {
        const f = this.fds.get(Number(fd));
        const file = f && this.files.get(f.path);
        if (!file) return fail(E.EBADF);
        const nf = new Uint8Array(Number(newSize));
        nf.set(file.data.subarray(0, nf.length));
        file.data = nf; this.#writeThrough(file, f.path);
        return 0n;
      },
      sa_fs_file_sync: (fd) => {
        const f = this.fds.get(Number(fd));
        const file = f && this.files.get(f.path);
        if (file && file.handle) file.handle.flush();
        return f ? 0n : fail(E.EBADF);
      },
      sa_std_fd_dup_raw: (fd, outHandle) => {
        fd = Number(fd);
        const src = fd <= 2 ? { stdio: fd } : this.fds.get(fd);
        if (!src) return fail(E.EBADF);
        const nfd = allocFd({ ...src });
        dv().setBigInt64(Number(outHandle), BigInt(nfd + 1000000), true);
        return 0n;
      },
      sa_dup2: (oldfd, newfd, flags) => {
        oldfd = Number(oldfd); newfd = Number(newfd);
        const src = oldfd <= 2 ? { stdio: oldfd } : this.fds.get(oldfd);
        if (oldfd === newfd && Number(flags) === 0) return newfd;
        if (!src) return nfail(E.EBADF);
        this.fds.set(newfd, { ...src });
        if (newfd >= this.nextFd) this.nextFd = newfd + 1;
        return newfd;
      },
      sa_fcntl: (fd, cmd, _arg) => {
        fd = Number(fd);
        if (fd > 2 && !this.fds.has(fd)) return nfail(E.EBADF);
        if (Number(cmd) === 2) return 0;              // F_SETFD cloexec
        if (Number(cmd) === 1) return 0;              // F_GETFD
        if (Number(cmd) === 1030) {                   // F_DUPFD_CLOEXEC
          const src = fd <= 2 ? { stdio: fd } : this.fds.get(fd);
          return allocFd({ ...src });
        }
        return nfail(E.EINVAL); // loud, not fake success
      },
      sa_pipe: (out, _flags) => {
        const pipe = { buf: new Uint8Array(0), id: this.nextFd };
        const r = allocFd({ pipe, pipeEnd: "read", readable: true });
        const w = allocFd({ pipe, pipeEnd: "write", writable: true });
        const view = dv();
        view.setInt32(Number(out), r, true);
        view.setInt32(Number(out) + 4, w, true);
        return 0;
      },
      sa_env_current_dir: () => allocDesc(this.cwd),
      sa_env_set_current_dir: (ptr, len) => {
        const p = path(ptr, len);
        if (this.files.has(p)) { setErrno(E.ENOTDIR); return BigInt(E.ENOTDIR); }
        if (!this.dirs.has(p)) { setErrno(E.ENOENT); return BigInt(E.ENOENT); }
        this.cwd = p; return 0n;
      },
      sa_std_fd_is_terminal: (handle, outFlag) => {
        const fd = Number(handle) - 1000000;
        dv().setBigInt64(Number(outFlag),
          ctx.terminal && fd >= 0 && fd <= 2 ? 1n : 0n, true);
        return 0n;
      },
      sa_term_winsize: (handle, out) => {
        const fd = Number(handle) - 1000000;
        if (!ctx.terminal || fd < 0 || fd > 2) return 8n; // probed pipe shape
        const view = dv(), ws = ctx.winsize ? ctx.winsize() : { cols: 80, rows: 24 };
        view.setUint16(Number(out), ws.rows, true);
        view.setUint16(Number(out) + 2, ws.cols, true);
        return 0n;
      },
      sa_ioctl: () => -25n, // -ENOTTY, honest for non-terminal requests
    };
    return host;
  }
}
