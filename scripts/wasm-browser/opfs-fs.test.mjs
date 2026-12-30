// Self-test for opfs-fs.mjs with a fake OPFS tree. Run:
//   node scripts/wasm-browser/opfs-fs.test.mjs
import { BrowserFs, normalizePath } from "./opfs-fs.mjs";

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

console.log("opfs-fs self-test: " + (checks - fails) + "/" + checks + " checks passed");
if (fails) process.exit(1);
