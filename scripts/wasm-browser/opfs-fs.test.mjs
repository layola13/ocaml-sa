// Self-test for opfs-fs.mjs with a fake OPFS tree. Run:
//   node scripts/wasm-browser/opfs-fs.test.mjs
import { readFileSync } from "node:fs";
import { BrowserFs, normalizePath } from "./opfs-fs.mjs";
import { makeOcamlSaHost } from "../wasm-ci/host.mjs";

let checks = 0, fails = 0;
const ok = (cond, name) => { checks++; if (!cond) { fails++; console.log("FAIL", name); } };
const eq = (a, b, name) => ok(a === b, name + " got=" + a + " want=" + b);

// Fake OPFS: nested Maps; sync handle over a shared Uint8Array cell.
function fakeFile(bytes) {
  const cell = { data: bytes.slice() };
  return { kind: "file", name: "", cell,
    async createSyncAccessHandle() {
      return { getSize: () => cell.data.length,
        read(buf, { at }) { buf.set(cell.data.subarray(at, at + buf.length)); },
        write(buf, { at }) {
          const need = at + buf.length;
          if (need > cell.data.length) {
            const nf = new Uint8Array(need); nf.set(cell.data); cell.data = nf;
          }
          cell.data.set(buf, at);
        },
        truncate(n) { const nf = new Uint8Array(n);
          nf.set(cell.data.subarray(0, n)); cell.data = nf; },
        flush() {}, close() {} };
    } };
}
function fakeDir(entries = {}) {
  const map = new Map(Object.entries(entries));
  for (const [n, e] of map) e.name = n;
  return { kind: "directory", name: "", map,
    async *values() { yield* map.values(); },
    async getDirectoryHandle(name, { create } = {}) {
      if (!map.has(name)) {
        if (!create) throw new Error("NotFound");
        const d = fakeDir(); d.name = name; map.set(name, d);
      }
      return map.get(name);
    },
    async getFileHandle(name, { create } = {}) {
      if (!map.has(name)) {
        if (!create) throw new Error("NotFound");
        const f = fakeFile(new Uint8Array(0)); f.name = name; map.set(name, f);
      }
      return map.get(name);
    },
    async removeEntry(name) { map.delete(name); } };
}

const enc = new TextEncoder(), dec = new TextDecoder();
const root = fakeDir({ home: fakeDir({ ococ: fakeDir({
  "history.txt": fakeFile(enc.encode("old-history")),
}) }) });

const fs = new BrowserFs();
await fs.preloadOpfs(root);

// Fake guest memory + ctx, mirroring host.mjs shapes.
const memBuf = new ArrayBuffer(1 << 20);
let bump = 1024, errno = 0, stdout = "", stdin = enc.encode("hello-stdin");
const ctx = {
  mem: () => new Uint8Array(memBuf),
  readStr: (p, l) => dec.decode(new Uint8Array(memBuf).slice(Number(p), Number(p) + Number(l))),
  readBytes: (p, l) => new Uint8Array(memBuf).slice(Number(p), Number(p) + Number(l)),
  allocDesc: (s) => { const b = enc.encode(s); const ptr = bump; bump += 16 + b.length + 8;
    new DataView(memBuf).setBigInt64(ptr, BigInt(b.length), true);
    new Uint8Array(memBuf).set(b, ptr + 16); return BigInt(ptr); },
  setErrno: (e) => { errno = e; },
  writeOut: (s) => { stdout += s; }, writeErr: () => {},
  readStdin: () => { const o = stdin; stdin = new Uint8Array(0); return o; },
  unreadStdin: (b) => { const n = new Uint8Array(b.length + stdin.length);
    n.set(b); n.set(stdin, b.length); stdin = n; },
  winsize: () => ({ cols: 123, rows: 41 }), terminal: true,
};
const h = fs.externs(ctx);
const put = (s) => { const b = enc.encode(s); const p = bump; bump += b.length + 8;
  new Uint8Array(memBuf).set(b, p); return [p, b.length]; };
const slot = () => { const p = bump; bump += 16; return p; };
const readSlot = (p) => new DataView(memBuf).getBigInt64(p, true);

// normalize + exists (0 = exists)
eq(normalizePath("../x", "/home/ococ"), "/home/x", "normalize ..");
eq(h.sa_std_fs_exists(...put("/home/ococ/history.txt")), 0n, "exists file");
eq(h.sa_std_fs_exists(...put("/home/ococ/nope")), 1n, "exists missing nonzero");

// open preloaded file, read, write-through to OPFS handle
let out = slot();
eq(h.sa_std_fs_open_options(...put("/home/ococ/history.txt"), 3, 0, 0, out), 0n, "open rw");
const fd = Number(readSlot(out)) - 1000000;
ok(fd >= 10, "handle encoding fd+1000000");
let buf = slot(); bump += 64;
eq(h.sa_fd_read(fd, buf, 4), 4n, "read 4");
eq(dec.decode(new Uint8Array(memBuf).slice(buf, buf + 4)), "old-", "read bytes");
eq(h.sa_std_fs_file_seek(fd, 0, 0, slot()), 0n, "seek set 0");
const wb = put("NEW!"); eq(h.sa_fd_write(fd, wb[0], wb[1]), 4n, "write 4");
const histCell = root.map.get("home").map.get("ococ").map.get("history.txt").cell;
eq(dec.decode(histCell.data), "NEW!history", "write-through OPFS sync handle");
eq(h.sa_fd_close(fd), 0n, "close");

// create new file -> queued persist, flushAsync lands it in OPFS
out = slot();
eq(h.sa_std_fs_open_options(...put("/home/ococ/new.txt"), 2 | 4, 0o666, 0, out), 0n, "create");
const fd2 = Number(readSlot(out)) - 1000000;
const wb2 = put("fresh"); h.sa_fd_write(fd2, wb2[0], wb2[1]); h.sa_fd_close(fd2);
ok(!root.map.get("home").map.get("ococ").map.has("new.txt"), "new file not yet persisted");
const persisted = await fs.flushAsync();
ok(persisted >= 1, "flushAsync count");
eq(dec.decode(root.map.get("home").map.get("ococ").map.get("new.txt").cell.data),
  "fresh", "new file persisted after flush");

// open missing without create -> status nonzero + ENOENT
errno = 0;
ok(h.sa_std_fs_open_options(...put("/nope.txt"), 1, 0, 0, slot()) !== 0n, "open missing status");
eq(errno, 2, "open missing errno ENOENT");
// NONBLOCK refused loudly EINVAL; O_PATH metadata fd; O_DIRECTORY on file ENOTDIR
errno = 0;
ok(h.sa_std_fs_open_options(...put("/home/ococ/new.txt"), 1, 0, 2048, slot()) !== 0n, "NONBLOCK refused");
eq(errno, 22, "NONBLOCK errno EINVAL");
out = slot();
eq(h.sa_std_fs_open_options(...put("/home/ococ/new.txt"), 0, 0, 2097152, out), 0n, "O_PATH open");
errno = 0;
ok(h.sa_std_fs_open_options(...put("/home/ococ/new.txt"), 0, 0, 2097152 | 65536, slot()) !== 0n,
  "O_PATH|O_DIRECTORY on file refused");
eq(errno, 20, "O_DIRECTORY errno ENOTDIR");
// EXCL+CREAT on existing -> EEXIST
errno = 0;
ok(h.sa_std_fs_open_options(...put("/home/ococ/new.txt"), 2, 0o666, 64 | 128, slot()) !== 0n, "EXCL refused");
eq(errno, 17, "EXCL errno EEXIST");

// stat 144B layout + stable ino
const st = bump; bump += 200;
eq(h.sa_stat(...put("/home/ococ/new.txt"), st), 0, "stat ok");
const dv = new DataView(memBuf);
eq(dv.getInt32(st + 24, true) & 0o170000, 0o100000, "stat S_IFREG");
eq(Number(dv.getBigInt64(st + 48, true)), 5, "stat size");
const ino1 = dv.getBigInt64(st + 8, true);
h.sa_stat(...put("/home/ococ/new.txt"), st);
eq(dv.getBigInt64(st + 8, true), ino1, "stat ino stable");
eq(h.sa_stat(...put("/missing"), st), -2, "stat missing -ENOENT i32");

// dir entries snapshot
out = slot();
eq(h.sa_std_fs_read_dir_entries(...put("/home/ococ"), 1000000n, out), 0n, "read_dir");
const n = Number(h.sa_fs_dir_entries_len(1n));
ok(n >= 2, "dir entries count " + n);
const names = [];
for (let i = 0; i < n; i++) {
  const np = slot(), nl = slot(), nk = slot();
  eq(h.sa_fs_dir_entries_entry(1n, i, np, nl, nk), 0n, "entry " + i);
  names.push(dec.decode(new Uint8Array(memBuf)
    .slice(Number(readSlot(np)), Number(readSlot(np)) + Number(readSlot(nl)))));
}
ok(names.includes("history.txt") && names.includes("new.txt"), "dir names " + names);

// mkdir/rmdir/remove/rename + errors
eq(h.sa_fs_create_dir_mode(...put("/home/ococ/sub"), 0o755), 0n, "mkdir");
errno = 0; ok(h.sa_fs_create_dir_mode(...put("/home/ococ/sub"), 0o755) !== 0n, "mkdir EEXIST status");
eq(errno, 17, "mkdir errno EEXIST");
eq(h.sa_fs_rename(...put("/home/ococ/new.txt"), ...put("/home/ococ/sub/moved.txt")), 0n, "rename");
eq(h.sa_std_fs_exists(...put("/home/ococ/sub/moved.txt")), 0n, "renamed exists");
errno = 0; ok(h.sa_fs_remove_dir(...put("/home/ococ/sub"), ) !== 0n, "rmdir nonempty refused");
eq(errno, 39, "rmdir errno ENOTEMPTY");

// pipe direction + EOF shape, dup, fcntl loud
const pipeOut = slot();
eq(h.sa_pipe(pipeOut, 0), 0, "pipe");
const rfd = dv.getInt32(pipeOut, true), wfd = dv.getInt32(pipeOut + 4, true);
const pb = put("ping"); eq(h.sa_fd_write(wfd, pb[0], pb[1]), 4n, "pipe write");
buf = slot(); bump += 64;
eq(h.sa_fd_read(rfd, buf, 16), 4n, "pipe read");
eq(dec.decode(new Uint8Array(memBuf).slice(buf, buf + 4)), "ping", "pipe bytes");
errno = 0; eq(h.sa_fd_write(rfd, pb[0], pb[1]), -1n, "write read-end EBADF");
eq(errno, 9, "pipe errno EBADF");
eq(h.sa_fcntl(rfd, 2, 0n), 0, "fcntl F_SETFD");
eq(h.sa_fcntl(rfd, 999, 0n), -22, "fcntl unknown -EINVAL loud");

// stdin queue + unread remainder, winsize/isatty shapes
buf = slot(); bump += 64;
eq(h.sa_fd_read(0, buf, 5), 5n, "stdin read 5");
eq(dec.decode(new Uint8Array(memBuf).slice(buf, buf + 5)), "hello", "stdin bytes");
eq(h.sa_fd_read(0, buf, 64), 6n, "stdin remainder after unread");
eq(h.sa_fd_read(0, buf, 64), 0n, "stdin empty EOF");
// readStdin return exact: junk shapes refuse by name (they used
// to crash unnamed or as BigInt(NaN)), and the pair is required
// together so a remainder past cap is never silently dropped.
for (const [name, ret] of [["null", null], ["string", "abc"],
    ["array", [65, 66]], ["arraybuffer", new ArrayBuffer(3)],
    ["number", 42]]) {
  const bad = new BrowserFs().externs({ ...ctx,
    readStdin: () => ret, unreadStdin: () => {} });
  let err = null;
  try { bad.sa_fd_read(0, buf, 64); } catch (e) { err = e; }
  ok(err instanceof TypeError
    && /readStdin must return a Uint8Array/.test(err.message),
    "stdin junk return refuses " + name);
}
for (const [name, over] of [["readStdin alone",
    { readStdin: () => new Uint8Array(0), unreadStdin: undefined }],
  ["unreadStdin alone",
    { readStdin: undefined, unreadStdin: () => {} }],
  ["readStdin not function",
    { readStdin: "x", unreadStdin: () => {} }]]) {
  let err = null;
  try { new BrowserFs().externs({ ...ctx, ...over }); }
  catch (e) { err = e; }
  ok(err instanceof TypeError
    && /supplied together/.test(err.message),
    "stdin pair exact " + name);
}
// ctx exact: malformed ctx refuses at construction by name (it
// used to crash unnamed, or silently fall back: string umask to
// 0o022, string terminal to truthy isatty). Optional callbacks
// may be undefined (host.mjs passes them so); good shape passes.
for (const [name, badCtx, re] of [
    ["null", null, /ctx must be an object, got null/],
    ["array", [], /ctx must be an object, got array/],
    ["missing mem", { ...ctx, mem: undefined }, /not functions: mem/],
    ["mem string", { ...ctx, mem: "x" }, /not functions: mem/],
    ["missing writeOut", { ...ctx, writeOut: undefined },
      /not functions: writeOut/],
    ["sleepMs string", { ...ctx, sleepMs: "x" },
      /not functions: sleepMs/],
    ["winsize number", { ...ctx, winsize: 42 },
      /not functions: winsize/],
    ["umask string", { ...ctx, umask: "022" },
      /not functions: umask/],
    ["terminal string", { ...ctx, terminal: "yes" },
      /ctx\.terminal must be a boolean/],
    ["unknown key", { ...ctx, writeout: () => {} },
      /ctx unknown keys: writeout/]]) {
  let err = null;
  try { new BrowserFs().externs(badCtx); } catch (e) { err = e; }
  ok(err instanceof TypeError && re.test(err.message),
    "ctx exact " + name);
}
eq(Object.keys(new BrowserFs().externs({ ...ctx,
  readStdin: undefined, unreadStdin: undefined,
  sleepMs: undefined, winsize: undefined, umask: undefined,
  terminal: undefined })).length, 39, "ctx optional undefined passes");
const ws = slot();
eq(h.sa_term_winsize(1000001n, ws), 0n, "winsize status");
eq(dv.getUint16(ws, true), 41, "winsize row u16@0");
eq(dv.getUint16(ws + 2, true), 123, "winsize col u16@2");
const flag = slot();
h.sa_std_fd_is_terminal(1000001n, flag);
eq(readSlot(flag), 1n, "isatty flag");

// canonicalize descriptor, symlink loud ENOSYS, cwd
out = slot();
eq(h.sa_std_fs_canonicalize(...put("sub/../sub"), out), 0n, "canonicalize relative");
const desc = Number(readSlot(out));
eq(dec.decode(new Uint8Array(memBuf).slice(desc + 16,
  desc + 16 + Number(dv.getBigInt64(desc, true)))), "/home/ococ/sub", "canonicalize desc+16");
errno = 0; ok(h.sa_fs_symlink(...put("/a"), 2, ...put("/b")) !== 0n, "symlink refused");
eq(errno, 38, "symlink errno ENOSYS");
eq(h.sa_env_set_current_dir(...put("/home/ococ/sub")), 0n, "chdir");
eq(h.sa_env_set_current_dir(...put("/missing")), 2n, "chdir missing errno value");

// --- preload/flushAsync hardening (browser-opfs-fs-preload-flush) ---
const rejects = async (fn, name, needle) => {
  let err = null;
  try { await fn(); } catch (e) { err = e; }
  ok(err && err.code === "SA_BROWSER_OPFS" &&
    (!needle || err.message.includes(needle)),
    name + (err ? " err=" + err.message : " no throw"));
  return err;
};
// Tracked file: counts closes, can lie about size / short-read.
function trackedFile(bytes, tweak = {}) {
  const f = fakeFile(bytes);
  f.closes = 0;
  const orig = f.createSyncAccessHandle.bind(f);
  f.createSyncAccessHandle = async () => {
    const ah = await orig();
    const close = ah.close.bind(ah);
    ah.close = () => { f.closes++; close(); };
    if (tweak.size !== undefined) ah.getSize = () => tweak.size;
    if (tweak.shortRead) { const r = ah.read.bind(ah);
      ah.read = (buf, o) => { r(buf, o); return buf.length - 1; }; }
    if (tweak.shortWrite) ah.write = () => 0;
    if (tweak.writeThrows) ah.write = () => { throw new Error("disk on fire"); };
    return ah;
  };
  return f;
}
// Oversized file refused before allocation, handle closed, no commit.
{
  const big = trackedFile(enc.encode("12345678"));
  const fs2 = new BrowserFs();
  await rejects(() => fs2.preloadOpfs(
    fakeDir({ home: fakeDir({ ococ: fakeDir({ "big.bin": big }) }) }),
    { maxFileBytes: 4 }), "preload oversized refused", "big.bin");
  eq(big.closes, 1, "preload oversized handle closed");
  ok(!fs2.files.has("/home/ococ/big.bin"), "preload oversized not committed");
  ok(!fs2.opfsRoot, "preload failure leaves no opfsRoot");
}
// Lying getSize (negative / fractional) refused, not allocated by.
for (const bad of [-1, 1.5, NaN]) {
  const f = trackedFile(enc.encode("x"), { size: bad });
  const fs2 = new BrowserFs();
  await rejects(() => fs2.preloadOpfs(fakeDir({ "a.txt": f })),
    "preload getSize " + bad + " refused", "getSize");
  eq(f.closes, 1, "preload getSize " + bad + " handle closed");
}
// Short read refused; earlier good file's handle also closed and
// nothing committed (transactional, no half-loaded HOME).
{
  const good = trackedFile(enc.encode("good"));
  const bad = trackedFile(enc.encode("bad!"), { shortRead: true });
  const fs2 = new BrowserFs();
  await rejects(() => fs2.preloadOpfs(fakeDir({
    home: fakeDir({ ococ: fakeDir({ "good.txt": good, "bad.txt": bad }) }) })),
    "preload short read refused", "short read");
  eq(good.closes, 1, "preload rollback closes earlier handle");
  eq(bad.closes, 1, "preload rollback closes failing handle");
  ok(!fs2.files.has("/home/ococ/good.txt"), "preload rollback commits nothing");
}
// Escaping / unknown-kind entries refused by name.
{
  const fs2 = new BrowserFs();
  const evil = fakeDir({}); evil.map.set("..", fakeFile(enc.encode("x")));
  evil.map.get("..").name = "..";
  await rejects(() => fs2.preloadOpfs(evil),
    "preload dotdot name refused", "invalid entry name");
  const weird = fakeDir({}); const w = { kind: "symlink", name: "ln" };
  weird.map.set("ln", w);
  await rejects(() => fs2.preloadOpfs(weird),
    "preload unknown kind refused", "unknown entry kind");
  await rejects(() => fs2.preloadOpfs({}),
    "preload root without values refused", "values()");
}
// Array shapes refused by name at every handle boundary (typeof []
// is "object", so a method-carrying array passed as root, entry,
// sync handle and flush file handle alike).
{
  const arrRoot = []; arrRoot.values = async function* () {};
  await rejects(() => new BrowserFs().preloadOpfs(arrRoot),
    "preload array root refused", "array");
  const arrEntry = []; arrEntry.name = "a.txt"; arrEntry.kind = "file";
  arrEntry.createSyncAccessHandle = async () => ({});
  const entryRoot = { values: async function* () { yield arrEntry; } };
  await rejects(() => new BrowserFs().preloadOpfs(entryRoot),
    "preload array entry refused", "array");
  const arrAh = [];
  Object.assign(arrAh, { truncate() {}, write() { return 0; },
    read() { return 0; }, flush() {}, getSize() { return 0; },
    close() {} });
  const ahFile = { kind: "file", name: "a.txt",
    createSyncAccessHandle: async () => arrAh };
  await rejects(() => new BrowserFs().preloadOpfs(
    { values: async function* () { yield ahFile; } }),
    "preload array sync handle refused", "array");
  const fsArr = new BrowserFs();
  const arrFh = []; arrFh.createSyncAccessHandle = async () => arrAh;
  fsArr.opfsRoot = { getFileHandle: async () => arrFh };
  fsArr.persistQueue.push({ kind: "write", path: "/x.txt",
    data: enc.encode("A") });
  await rejects(() => fsArr.flushAsync(),
    "flush array file handle refused", "array");
  eq(fsArr.persistQueue.length, 1,
    "flush array refusal keeps op queued");
}
// Total cap across files.
{
  const fs2 = new BrowserFs();
  await rejects(() => fs2.preloadOpfs(fakeDir({
    "a.bin": trackedFile(enc.encode("1234")),
    "b.bin": trackedFile(enc.encode("5678")) }),
    { maxFileBytes: 100, maxTotalBytes: 6 }),
    "preload total cap refused", "total");
}
// flushAsync: failure keeps failed+remaining ops queued, write
// handle closed even when write throws; retry after fix drains.
{
  const fs3 = new BrowserFs();
  const target = trackedFile(new Uint8Array(0), { writeThrows: true });
  const root3 = fakeDir({ home: fakeDir({ ococ: fakeDir({ "x.txt": target }) }) });
  fs3.opfsRoot = root3;
  fs3.persistQueue.push(
    { kind: "write", path: "/home/ococ/x.txt", data: enc.encode("data") },
    { kind: "mkdir", path: "/home/ococ/after" });
  await rejects(() => fs3.flushAsync(),
    "flush write failure named", "/home/ococ/x.txt");
  eq(target.closes, 1, "flush failing write handle closed");
  eq(fs3.persistQueue.length, 2, "flush failure keeps ops queued");
  // Fix the target: swap in a healthy file handle, retry drains both.
  root3.map.get("home").map.get("ococ").map.set("x.txt",
    fakeFile(new Uint8Array(0)));
  root3.map.get("home").map.get("ococ").map.get("x.txt").name = "x.txt";
  eq(await fs3.flushAsync(), 2, "flush retry drains queue");
  eq(dec.decode(root3.map.get("home").map.get("ococ")
    .map.get("x.txt").cell.data), "data", "flush retry persisted bytes");
  ok(root3.map.get("home").map.get("ococ").map.has("after"),
    "flush retry persisted later mkdir");
}
// flushAsync short write refused and queued.
{
  const fs4 = new BrowserFs();
  const target = trackedFile(new Uint8Array(0), { shortWrite: true });
  fs4.opfsRoot = fakeDir({ "y.txt": target });
  fs4.persistQueue.push({ kind: "write", path: "/y.txt",
    data: enc.encode("data") });
  await rejects(() => fs4.flushAsync(), "flush short write refused",
    "short write");
  eq(target.closes, 1, "flush short write handle closed");
  eq(fs4.persistQueue.length, 1, "flush short write stays queued");
}
// remove: NotFoundError tolerated, other errors loud + queued.
{
  const fs5 = new BrowserFs();
  const root5 = fakeDir({});
  root5.removeEntry = async () => {
    const e = new Error("gone"); e.name = "NotFoundError"; throw e; };
  fs5.opfsRoot = root5;
  fs5.persistQueue.push({ kind: "remove", path: "/gone.txt" });
  eq(await fs5.flushAsync(), 1, "flush remove already-gone ok");
  root5.removeEntry = async () => { throw new Error("locked"); };
  fs5.persistQueue.push({ kind: "remove", path: "/stuck.txt" });
  await rejects(() => fs5.flushAsync(), "flush remove locked refused",
    "locked");
  eq(fs5.persistQueue.length, 1, "flush remove failure stays queued");
}
// No root + queued ops refuses instead of reporting persisted;
// no root + empty queue is a clean 0.
{
  const fs6 = new BrowserFs();
  eq(await fs6.flushAsync(), 0, "flush no root empty queue 0");
  fs6.persistQueue.push({ kind: "mkdir", path: "/x" });
  await rejects(() => fs6.flushAsync(), "flush no root queued refused",
    "no OPFS root");
}

// --- extern boundary hardening (browser-opfs-fs-extern-static) ---
{
  const fsx = new BrowserFs();
  const x = fsx.externs(ctx);
  const open = (p, fl = 3, mode = 0, cu = 0) => {
    const o = slot();
    const rc = x.sa_std_fs_open_options(...put(p), fl, mode, cu, o);
    return [rc, Number(readSlot(o)) - 1000000];
  };
  // Empty / NUL paths name nothing, not the cwd.
  eq(x.sa_std_fs_exists(...put("")), 1n, "exists empty path nonzero");
  eq(x.sa_std_fs_exists(...put("/home/ococ\0x")), 1n, "exists NUL path nonzero");
  errno = 0; ok(x.sa_std_fs_canonicalize(...put(""), slot()) !== 0n,
    "canonicalize empty refused");
  eq(errno, 2, "canonicalize empty errno ENOENT");
  // Negative fd is not stdio.
  eq(x.sa_fstat(-1, st), -9, "fstat negative fd -EBADF");
  errno = 0; eq(x.sa_fd_close(-1), -1n, "close negative fd refused");
  eq(errno, 9, "close negative errno EBADF");
  errno = 0; ok(x.sa_std_fd_dup_raw(-1, slot()) !== 0n, "dup negative refused");
  eq(x.sa_fcntl(-1, 2, 0n), -9, "fcntl negative fd -EBADF");
  eq(x.sa_dup2(-1, 40, 0), -9, "dup2 negative src -EBADF");
  eq(x.sa_dup2(1, -1, 0), -9, "dup2 negative dst -EBADF");
  eq(x.sa_dup2(1, 41, 999), -22, "dup2 junk flags -EINVAL");
  // Create + write, then dup shares the offset (true alias).
  let [rc, wfd2] = open("/home/ococ/alias.txt", 3 | 4, 0o644);
  eq(rc, 0n, "alias create");
  const ab = put("0123456789");
  eq(x.sa_fd_write(wfd2, ab[0], ab[1]), 10n, "alias write");
  eq(x.sa_std_fs_file_seek(wfd2, 0, 2, slot()), 0n, "alias seek 2");
  const dout = slot();
  eq(x.sa_std_fd_dup_raw(wfd2, dout), 0n, "dup_raw ok");
  const dfd = Number(readSlot(dout)) - 1000000;
  buf = slot(); bump += 64;
  eq(x.sa_fd_read(dfd, buf, 3), 3n, "dup read 3");
  eq(dec.decode(new Uint8Array(memBuf).slice(buf, buf + 3)), "234",
    "dup read at shared offset");
  const posOut = slot();
  eq(x.sa_std_fs_file_seek(wfd2, 1, 0, posOut), 0n, "seek cur query");
  eq(readSlot(posOut), 5n, "original offset moved by dup read");
  // cloexec is really stored: F_SETFD/F_GETFD, dup2 flags, F_DUPFD_CLOEXEC.
  eq(x.sa_fcntl(wfd2, 1, 0n), 0, "F_GETFD clear by default");
  eq(x.sa_fcntl(wfd2, 2, 1n), 0, "F_SETFD set");
  eq(x.sa_fcntl(wfd2, 1, 0n), 1, "F_GETFD reads back set");
  eq(x.sa_fcntl(wfd2, 2, 7n), -22, "F_SETFD junk arg -EINVAL");
  const cfd = x.sa_fcntl(wfd2, 1030, 0n);
  ok(cfd >= 3 && cfd !== wfd2, "F_DUPFD_CLOEXEC new fd " + cfd);
  eq(x.sa_fcntl(cfd, 1, 0n), 1, "F_DUPFD_CLOEXEC flag set");
  eq(x.sa_dup2(wfd2, 42, 0), 42, "dup2 flagless");
  eq(x.sa_fcntl(42, 1, 0n), 0, "dup2 flagless clears cloexec");
  eq(x.sa_dup2(42, 42, 524288), 42, "dup2 self cloexec");
  eq(x.sa_fcntl(42, 1, 0n), 1, "dup2 self cloexec set in place");
  eq(x.sa_dup2(9999, 9999, 524288), -9, "dup2 self cloexec bad fd -EBADF");
  // Access mode is real.
  const [, wo] = open("/home/ococ/alias.txt", 2);
  errno = 0; buf = slot(); bump += 64;
  eq(x.sa_fd_read(wo, buf, 4), -1n, "read write-only refused");
  eq(errno, 9, "read write-only errno EBADF");
  const [, ro] = open("/home/ococ/alias.txt", 1);
  errno = 0; eq(x.sa_fd_write(ro, ab[0], 1), -1n, "write read-only refused");
  errno = 0; ok(x.sa_fs_file_truncate(ro, 0) !== 0n, "truncate read-only refused");
  eq(errno, 9, "truncate read-only errno EBADF");
  // Seek whence / truncate size validation.
  errno = 0; ok(x.sa_std_fs_file_seek(ro, 99, 0, slot()) !== 0n,
    "seek junk whence refused");
  eq(errno, 22, "seek junk whence errno EINVAL");
  errno = 0; ok(x.sa_fs_file_truncate(wfd2, -1) !== 0n,
    "truncate negative refused");
  eq(errno, 22, "truncate negative errno EINVAL");
  errno = 0; ok(x.sa_fs_file_truncate(wfd2, 300 * 1024 * 1024) !== 0n,
    "truncate over cap refused");
  eq(errno, 27, "truncate over cap errno EFBIG");
  // Buffer range / cap validation answers EFAULT/EINVAL, no trap.
  errno = 0; eq(x.sa_fd_read(ro, memBuf.byteLength - 2, 64), -1n,
    "read past memory refused");
  eq(errno, 14, "read past memory errno EFAULT");
  errno = 0; eq(x.sa_fd_read(ro, buf, -1), -1n, "read negative cap refused");
  eq(errno, 22, "read negative cap errno EINVAL");
  // Open flag validation: unknown bits and SYNC refuse loudly.
  errno = 0; ok(open("/home/ococ/alias.txt", 1, 0, 1 << 20)[0] !== 0n,
    "open unknown custom bit refused");
  eq(errno, 22, "open unknown custom errno EINVAL");
  errno = 0; ok(open("/home/ococ/alias.txt", 1, 0, 1052672)[0] !== 0n,
    "open O_SYNC refused");
  eq(errno, 22, "open O_SYNC errno EINVAL");
  const [, cxfd] = open("/home/ococ/alias.txt", 1, 0, 524288);
  eq(x.sa_fcntl(cxfd, 1, 0n), 1, "open O_CLOEXEC stored");
  // /dev/urandom is openable and chunked past the 65536 cap.
  eq(x.sa_std_fs_exists(...put("/dev/urandom")), 0n, "urandom exists");
  eq(x.sa_stat(...put("/dev/urandom"), st), 0, "urandom stat");
  eq(dv.getInt32(st + 24, true) & 0o170000, 0o020000, "urandom S_IFCHR");
  const [, ufd] = open("/dev/urandom", 1);
  buf = bump; bump += 70000;
  eq(x.sa_fd_read(ufd, buf, 70000), 70000n, "urandom read 70000 chunked");
  ok(new Uint8Array(memBuf).slice(buf, buf + 70000).some((b) => b !== 0),
    "urandom bytes nonzero somewhere");
  // Directory mode/mtime are stored, access judges owner bits.
  eq(x.sa_fs_create_dir_mode(...put("/home/ococ/priv"), 0o700), 0n,
    "mkdir mode 700");
  eq(x.sa_stat(...put("/home/ococ/priv"), st), 0, "stat priv dir");
  eq(dv.getInt32(st + 24, true) & 0o7777, 0o700, "dir mode stored");
  eq(x.sa_chmod(...put("/home/ococ/priv"), 0o500), 0, "chmod dir");
  eq(x.sa_access(...put("/home/ococ/priv"), 2), -13, "access W on 500 -EACCES");
  eq(x.sa_access(...put("/home/ococ/priv"), 4), 0, "access R on 500 ok");
  eq(x.sa_access(...put("/home/ococ/priv"), 99), -22, "access junk mode -EINVAL");
  eq(x.sa_fs_set_times_ms(...put("/home/ococ/priv"), 0, 1700000000000), 0n,
    "set_times dir");
  eq(x.sa_stat(...put("/home/ococ/priv"), st), 0, "stat priv again");
  eq(Number(dv.getBigInt64(st + 88, true)), 1700000000, "dir mtime stored");
  errno = 0; ok(x.sa_fs_set_times_ms(...put("/home/ococ/priv"), 0, -5) !== 0n,
    "set_times negative refused");
  eq(errno, 22, "set_times negative errno EINVAL");
  // Parent-is-file is ENOTDIR, not ENOENT.
  errno = 0; ok(x.sa_fs_create_dir_mode(...put("/home/ococ/alias.txt/sub"),
    0o755) !== 0n, "mkdir under file refused");
  eq(errno, 20, "mkdir under file errno ENOTDIR");
  // Rename: self no-op (no queued delete), into own subtree,
  // file onto dir, dir onto file, cwd follows a renamed ancestor.
  const q0 = fsx.persistQueue.length;
  eq(x.sa_fs_rename(...put("/home/ococ/alias.txt"),
    ...put("/home/ococ/alias.txt")), 0n, "rename self ok");
  eq(fsx.persistQueue.length, q0, "rename self queues nothing");
  eq(x.sa_std_fs_exists(...put("/home/ococ/alias.txt")), 0n,
    "rename self file still exists");
  errno = 0; ok(x.sa_fs_rename(...put("/home/ococ/priv"),
    ...put("/home/ococ/priv/inner")) !== 0n, "rename into own subtree refused");
  eq(errno, 22, "rename subtree errno EINVAL");
  errno = 0; ok(x.sa_fs_rename(...put("/home/ococ/alias.txt"),
    ...put("/home/ococ/priv")) !== 0n, "rename file onto dir refused");
  eq(errno, 21, "rename file onto dir errno EISDIR");
  errno = 0; ok(x.sa_fs_rename(...put("/home/ococ/priv"),
    ...put("/home/ococ/alias.txt")) !== 0n, "rename dir onto file refused");
  eq(errno, 20, "rename dir onto file errno ENOTDIR");
  eq(x.sa_env_set_current_dir(...put("/home/ococ/priv")), 0n, "chdir priv");
  errno = 0; ok(x.sa_fs_remove_dir(...put("/home/ococ/priv")) !== 0n,
    "rmdir cwd refused");
  eq(x.sa_fs_rename(...put("/home/ococ/priv"),
    ...put("/home/ococ/priv2")), 0n, "rename cwd ancestor");
  const cwdDesc = Number(x.sa_env_current_dir());
  eq(dec.decode(new Uint8Array(memBuf).slice(cwdDesc + 16,
    cwdDesc + 16 + Number(dv.getBigInt64(cwdDesc, true)))),
    "/home/ococ/priv2", "cwd follows rename");
  // read_dir negative cap, pipe flags.
  errno = 0; ok(x.sa_std_fs_read_dir_entries(...put("/home/ococ"), -1n,
    slot()) !== 0n, "read_dir negative cap refused");
  eq(errno, 22, "read_dir negative cap errno EINVAL");
  eq(x.sa_pipe(slot(), 2048), -22, "pipe NONBLOCK -EINVAL");
  eq(x.sa_pipe(slot(), 999), -22, "pipe junk flags -EINVAL");
  // Preload cap validation: NaN cap refuses instead of disabling.
  await rejects(() => new BrowserFs().preloadOpfs(fakeDir({}),
    { maxFileBytes: NaN }), "preload NaN cap refused", "maxFileBytes");
  // Typo'd cap names refuse by name instead of silently keeping the
  // large default bound; unrelated fields are not read either.
  await rejects(() => new BrowserFs().preloadOpfs(fakeDir({}),
    { maxFileByte: 4 }), "preload typo cap refused", "maxFileByte");
  await rejects(() => new BrowserFs().preloadOpfs(fakeDir({}),
    { maxTotalByte: 4 }), "preload typo total cap refused",
    "maxTotalByte");
  await rejects(() => new BrowserFs().preloadOpfs(fakeDir({}),
    { timeoutMs: 5 }), "preload unknown opts field refused",
    "timeoutMs");
}
// Stdio close / dup2-onto-stdio on a fresh fs (stdout capture shared).
{
  const fsy = new BrowserFs();
  const y = fsy.externs(ctx);
  const o = slot();
  eq(y.sa_std_fs_open_options(...put("/home/ococ/redir.txt"), 2 | 4,
    0o644, 0, o), 0n, "redir create");
  const rfd2 = Number(readSlot(o)) - 1000000;
  eq(y.sa_dup2(rfd2, 1, 0), 1, "dup2 file onto stdout");
  const mb = put("to-file");
  eq(y.sa_fd_write(1, mb[0], mb[1]), 7n, "write fd1 after dup2");
  eq(dec.decode(fsy.files.get("/home/ococ/redir.txt").data), "to-file",
    "fd1 write landed in file, not stdout");
  eq(y.sa_fd_close(2), 0n, "close stderr");
  errno = 0; eq(y.sa_fd_write(2, mb[0], 1), -1n, "write closed stderr refused");
  eq(errno, 9, "write closed stderr errno EBADF");
  errno = 0; eq(y.sa_fd_close(2), -1n, "double close stderr refused");
  const dout = slot();
  eq(y.sa_std_fd_dup_raw(0, dout), 0n, "dup stdin");
  const sfd = Number(readSlot(dout)) - 1000000;
  const flag = slot();
  y.sa_std_fd_is_terminal(BigInt(sfd + 1000000), flag);
  eq(readSlot(flag), 1n, "duped stdin still terminal-shaped");
}

// Empty/NUL paths name nothing: no planting a "" entry through
// mkdir/open-create/rename-to, and every reader answers ENOENT.
{
  const fsz = new BrowserFs();
  const z = fsz.externs(ctx);
  for (const bad of ["", "/tmp/x\0y"]) {
    errno = 0; ok(z.sa_fs_create_dir_mode(...put(bad), 0o755) !== 0n,
      "mkdir empty/NUL refused");
    eq(errno, 2, "mkdir empty/NUL errno ENOENT");
    errno = 0; ok(z.sa_std_fs_open_options(...put(bad), 2 | 4, 0o666, 0,
      slot()) !== 0n, "open-create empty/NUL refused");
    eq(errno, 2, "open-create empty/NUL errno ENOENT");
  }
  ok(!fsz.dirs.has("") && !fsz.files.has(""), "no empty entry planted");
  eq(z.sa_std_fs_open_options(...put("/tmp/keep.txt"), 2 | 4, 0o666, 0,
    slot()), 0n, "create keep.txt");
  errno = 0; ok(z.sa_fs_rename(...put("/tmp/keep.txt"), ...put("")) !== 0n,
    "rename to empty refused");
  eq(errno, 2, "rename to empty errno ENOENT");
  ok(fsz.files.has("/tmp/keep.txt") && !fsz.files.has(""),
    "rename to empty kept source");
  eq(z.sa_std_fs_exists(...put("")), 1n, "exists empty nonzero");
  errno = 0; eq(z.sa_stat(...put(""), slot()), -2, "stat empty -ENOENT");
  errno = 0; eq(z.sa_access(...put(""), 0), -2, "access empty -ENOENT");
  errno = 0; ok(z.sa_env_set_current_dir(...put("")) !== 0n,
    "chdir empty refused");
  eq(fsz.cwd, "/home/ococ", "chdir empty left cwd");
  errno = 0; ok(z.sa_std_fs_canonicalize(...put(""), slot()) !== 0n,
    "canonicalize empty refused");
  errno = 0; ok(z.sa_std_fs_read_dir_entries(...put(""), 10n, slot()) !== 0n,
    "read_dir empty refused");
  // Root is not removable or renamable.
  errno = 0; ok(z.sa_fs_remove_dir(...put("/")) !== 0n, "rmdir root refused");
  eq(errno, 22, "rmdir root errno EINVAL");
  errno = 0; ok(z.sa_fs_rename(...put("/"), ...put("/tmp/root")) !== 0n,
    "rename root refused");
  eq(errno, 22, "rename root errno EINVAL");
  ok(fsz.dirs.has("/") && !fsz.dirs.has("/tmp/root"), "root intact");
}

// umask shapes creations on this face too: the mask arrives via
// ctx.umask (host.mjs owns sa_umask), mkdir/open-create consume
// it exactly like the in-memory face.
{
  let mask = 0o077;
  const fsu = new BrowserFs();
  const u = fsu.externs({ ...ctx, umask: () => mask });
  const modeOf = (path) => {
    const st = bump; bump += 200;
    eq(u.sa_stat(...put(path), st), 0, "stat " + path);
    return new DataView(memBuf).getInt32(st + 24, true) & 0o7777;
  };
  eq(u.sa_fs_create_dir_mode(...put("/tmp/masked-dir"), 0o777), 0n,
    "opfs mkdir under umask 077");
  eq(modeOf("/tmp/masked-dir"), 0o700, "opfs mkdir masked to 700");
  eq(u.sa_std_fs_open_options(...put("/tmp/masked.txt"), 2 | 4, 0o666, 0,
    slot()), 0n, "opfs create under umask 077");
  eq(modeOf("/tmp/masked.txt"), 0o600, "opfs create masked to 600");
  mask = 0;
  eq(u.sa_fs_create_dir_mode(...put("/tmp/open-dir"), 0o777), 0n,
    "opfs mkdir under umask 0");
  eq(modeOf("/tmp/open-dir"), 0o777, "opfs mkdir unmasked at umask 0");
}


// epoll on the browser face, mirroring host.mjs: compressed
// statuses, stdin peek without consuming, pipe readiness/HUP.
{
  const fse = new BrowserFs();
  let queue = enc.encode("queued");
  const e = fse.externs({ ...ctx,
    readStdin: () => { const o = queue; queue = new Uint8Array(0);
      return o; },
    unreadStdin: (b) => { const n = new Uint8Array(
      b.length + queue.length); n.set(b); n.set(queue, b.length);
      queue = n; },
    sleepMs: (ms) => { const end = Date.now() + ms;
      while (Date.now() < end) {} } });
  const dv = () => new DataView(memBuf);
  eq(e.sa_term_epoll_create(999, slot()), 1n, "opfs epoll bad flags");
  const epSlot = slot();
  eq(e.sa_term_epoll_create(524288, epSlot), 0n, "opfs epoll create");
  const ep = readSlot(epSlot);
  ok(ep > 1000000n, "opfs epoll handle fd+1000000");
  eq(e.sa_term_epoll_ctl(ep, 1, 1000099, 1, 0), 2n,
    "opfs ctl bad target 2");
  eq(e.sa_std_fs_open_options(...put("/tmp/ep-opfs.txt"), 2 | 4,
    0o644, 0, slot()), 0n, "opfs epoll open file");
  // The open above consumed a slot; reopen read-only for handle.
  const fileSlot = slot();
  eq(e.sa_std_fs_open_options(...put("/tmp/ep-opfs.txt"), 1,
    0o644, 0, fileSlot), 0n, "opfs epoll reopen file");
  eq(e.sa_term_epoll_ctl(ep, 1, readSlot(fileSlot), 1, 0), 6n,
    "opfs ctl regular file refused 6");
  eq(e.sa_term_epoll_ctl(ep, 1, 1000000, 1, 7), 0n, "opfs ctl stdin");
  eq(e.sa_term_epoll_ctl(ep, 1, 1000001, 4, 8), 0n, "opfs ctl stdout");
  const ev = bump; bump += 64; const cnt = slot();
  eq(e.sa_term_epoll_wait(ep, ev, 4, 0, cnt), 0n, "opfs wait ready");
  eq(readSlot(cnt), 2n, "opfs wait count 2");
  eq(dv().getInt32(ev, true), 1, "opfs stdin mask IN");
  eq(dv().getBigInt64(ev + 8, true), 7n, "opfs stdin data");
  eq(dv().getInt32(ev + 16, true), 4, "opfs stdout mask OUT");
  eq(dec.decode(queue), "queued", "opfs epoll peek kept stdin queued");
  // Pipe timeout, IN, HUP after writer close.
  const pipeSlot = slot();
  eq(e.sa_pipe(pipeSlot, 0), 0, "opfs epoll pipe");
  const rfd = dv().getInt32(pipeSlot, true);
  const wfd = dv().getInt32(pipeSlot + 4, true);
  eq(e.sa_term_epoll_ctl(ep, 1, rfd + 1000000, 1, 9), 0n,
    "opfs ctl pipe read");
  eq(e.sa_term_epoll_ctl(ep, 2, 1000000, 0, 0), 0n, "opfs del stdin");
  eq(e.sa_term_epoll_ctl(ep, 2, 1000001, 0, 0), 0n, "opfs del stdout");
  const t0 = Date.now();
  eq(e.sa_term_epoll_wait(ep, ev, 4, 40, cnt), 0n, "opfs wait timeout");
  eq(readSlot(cnt), 0n, "opfs timeout count 0");
  ok(Date.now() - t0 >= 30, "opfs wait really waited");
  eq(e.sa_fd_write(wfd, ...put("z")), 1n, "opfs pipe write");
  eq(e.sa_term_epoll_wait(ep, ev, 4, 0, cnt), 0n, "opfs wait pipe IN");
  eq(dv().getInt32(ev, true), 1, "opfs pipe mask IN");
  eq(e.sa_fd_read(rfd, ev, 1), 1n, "opfs drain pipe");
  eq(e.sa_fd_close(wfd), 0n, "opfs close pipe writer");
  eq(e.sa_term_epoll_wait(ep, ev, 4, 0, cnt), 0n, "opfs wait HUP");
  eq(dv().getInt32(ev, true), 16, "opfs pipe mask HUP");
  eq(e.sa_term_epoll_close(ep), 0n, "opfs epoll close");
  eq(e.sa_term_epoll_close(ep), 2n, "opfs epoll reclose 2");
}

// Declaration-coverage audit for the browser combination (CI host
// plus this FS overlay, the exact table worker-run instantiates):
// every @extern declared in bin/main.ml must be present -- a
// missing import fails instantiation with LinkError before any
// loud ENOSYS stub can run, which is how thirteen declared exits
// stayed absent until the stub-shape audit. The overlay must not
// carry dead names the frontend never declares, and each overlay
// exit must answer in its declared return family (i32 number,
// i64/u64 bigint) even on a zero-arg refusal path, or the guest
// traps on a type mismatch instead of reading an errno.
{
  const src = readFileSync(new URL("../../bin/main.ml",
    import.meta.url), "utf8");
  const decls = new Map();
  for (const m of src.matchAll(
      /^@extern\s+([A-Za-z_]\w*)\([^)]*\)\s*->\s*(\w+)/gm))
    decls.set(m[1], m[2]);
  ok(decls.size > 100, "decl audit parsed main.ml externs " +
    decls.size);
  const memory = new WebAssembly.Memory({ initial: 64 });
  const api = () => ({ instance: { exports: { memory,
    sa_heap_ptr: { value: 65536 } } } });
  let overlay = null;
  const host = makeOcamlSaHost(api, { argv: ["ococ"], env: {},
    writeOut: () => {}, writeErr: () => {},
    makeFs: (ctx) => { overlay = new BrowserFs().externs(ctx);
      return overlay; } });
  for (const name of decls.keys())
    eq(typeof host[name], "function",
      "browser host covers declared " + name);
  for (const name of Object.keys(host))
    ok(name === "_errno" || decls.has(name),
      "browser host no undeclared " + name);
  for (const name of Object.keys(overlay)) {
    ok(decls.has(name), "opfs overlay no dead name " + name);
    const ret = decls.get(name);
    const r = overlay[name](0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n);
    eq(typeof r, ret === "i32" ? "number" : "bigint",
      "opfs overlay return family " + name + " " + ret);
  }
}


// Refuse-value format funnel (browser-opfs-fs-refuse-value-
// format-funnel): refusal messages used to format the refused
// entry name, getSize() return, preload opts key/cap, entry
// kind and winsize return with bare JSON.stringify, and error
// text with bare String(e.message). BigInt/circular/throwing-
// toJSON caps and winsize returns escaped raw with no
// SA_BROWSER_OPFS code; the same shapes in name/size/kind were
// masked as a generic walk failure; Symbols read as undefined
// (or vanished from winsize); huge values entered unbounded;
// U+0085/U+2028/U+2029 entered raw and forged log lines; a
// throwing message getter masked the failure it reported.
// Every shape below must refuse coded, bounded, single-line.
{
  const circ = {}; circ.self = circ;
  const throwJson = { toJSON() { throw new Error("toJSON boom"); } };
  const dirOf = (entries) => ({ kind: "directory", name: "",
    async *values() { yield* entries; } });
  const fileEntry = (name, handleFn, kind = "file") =>
    ({ kind, name, createSyncAccessHandle: handleFn });
  const goodHandle = (size) => async () => ({ truncate() {},
    write() {}, read() { return size; }, flush() {},
    getSize: () => size, close() {} });
  const refuseCase = async (label, fn, needle) => {
    let e = null;
    try { await fn(); } catch (err) { e = err; }
    ok(e && e.code === "SA_BROWSER_OPFS" &&
      e.message.length < 700 &&
      !/[\u0085\u2028\u2029]/.test(e.message) &&
      e.message.includes(needle),
      "opfs funnel " + label + " got=" +
        (e ? (e.code || "no-code") + " len=" + e.message.length +
          " " + e.message.slice(0, 90) : "no throw"));
  };
  const fresh = () => new BrowserFs();
  await refuseCase("opts huge key",
    () => fresh().preloadOpfs(dirOf([]), { ["x".repeat(5000)]: 1 }),
    "truncated");
  await refuseCase("opts NEL key",
    () => fresh().preloadOpfs(dirOf([]), { ["a\u0085b"]: 1 }),
    "\\u0085");
  for (const [label, v, needle] of [
      ["cap BigInt", 10n, "10n"], ["cap circular", circ, "object"],
      ["cap Symbol", Symbol("s"), '"symbol"'],
      ["cap throwing toJSON", throwJson, "object"],
      ["cap huge string", "y".repeat(5000), "truncated"],
      ["cap U+2028 string", "a\u2028b", "\\u2028"]])
    await refuseCase(label,
      () => fresh().preloadOpfs(dirOf([]), { maxFileBytes: v }),
      needle);
  for (const [label, name, needle] of [
      ["name BigInt", 10n, "10n"],
      ["name Symbol", Symbol("s"), '"symbol"'],
      ["name circular", circ, "invalid entry name object"],
      ["name huge slash", "z".repeat(5000) + "/x", "truncated"],
      ["name NEL slash", "a\u0085/x", "\\u0085"]])
    await refuseCase(label, () => fresh().preloadOpfs(
      dirOf([fileEntry(name, goodHandle(0))])), needle);
  for (const [label, size, needle] of [
      ["size BigInt", 10n, "10n"],
      ["size Symbol", Symbol("s"), '"symbol"'],
      ["size circular", circ, "getSize() returned object"],
      ["size throwing toJSON", throwJson, "getSize() returned object"],
      ["size huge string", "y".repeat(5000), "truncated"]])
    await refuseCase(label, () => fresh().preloadOpfs(
      dirOf([fileEntry("f.txt", goodHandle(size))])), needle);
  for (const [label, kind, needle] of [
      ["kind BigInt", 10n, "10n"],
      ["kind Symbol", Symbol("s"), '"symbol"'],
      ["kind huge", "k".repeat(5000), "truncated"],
      ["kind U+2029", "a\u2029b", "\\u2029"]])
    await refuseCase(label, () => fresh().preloadOpfs(
      dirOf([fileEntry("f.txt", goodHandle(0), kind)])), needle);
  const evilErr = {};
  Object.defineProperty(evilErr, "message",
    { get() { throw new Error("getter boom"); } });
  await refuseCase("error throwing message getter",
    () => fresh().preloadOpfs(dirOf([fileEntry("f.txt",
      async () => { throw evilErr; })])),
    "createSyncAccessHandle failed");
  await refuseCase("error huge message",
    () => fresh().preloadOpfs(dirOf([fileEntry("f.txt",
      async () => { throw new Error("e".repeat(5000)); })])),
    "truncated");
  await refuseCase("error NEL message",
    () => fresh().preloadOpfs(dirOf([fileEntry("f.txt",
      async () => { throw new Error("a\u0085BROWSER_OK"); })])),
    "\\u0085");
  const winsizeCase = (ws) => () => {
    const mem = new ArrayBuffer(4096);
    const h = fresh().externs({
      mem: () => new Uint8Array(mem), readStr: () => "",
      readBytes: () => new Uint8Array(0), allocDesc: () => 0n,
      setErrno: () => {}, writeOut: () => {}, writeErr: () => {},
      readStdin: () => new Uint8Array(0), unreadStdin: () => {},
      terminal: true, winsize: () => ws });
    h.sa_term_winsize(1000001, 64);
  };
  const circWs = { cols: 0, rows: 24 }; circWs.self = circWs;
  for (const [label, ws, needle] of [
      ["winsize BigInt cols", { cols: 10n, rows: 24 }, '"10n"'],
      ["winsize circular", circWs, "object"],
      ["winsize Symbol cols", { cols: Symbol("s"), rows: 24 },
        '"symbol"'],
      ["winsize huge cols", { cols: "c".repeat(5000), rows: 24 },
        "truncated"],
      ["winsize NEL cols", { cols: "a\u0085b", rows: 24 },
        "\\u0085"],
      ["winsize throwing toJSON",
        { cols: 0, rows: 24, toJSON() { throw new Error("tj"); } },
        "object"]])
    await refuseCase(label, winsizeCase(ws), needle);
}

console.log("opfs-fs self-test: " + (checks - fails) + "/" + checks + " checks passed");
if (fails) process.exit(1);
