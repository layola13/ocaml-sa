// node scripts/wasm-browser/opfs-probe.test.mjs
import { opfsRoot, opfsProbe, PROBE_NAME } from "./opfs-probe.mjs";

let n = 0, bad = 0;
const check = (name, cond) => {
  n++;
  if (!cond) { bad++; console.log("FAIL", name); }
};
const rejects = async (name, fn, part) => {
  try { await fn(); check(name, false); }
  catch (e) {
    check(name, e && e.code === "SA_BROWSER_OPFS" &&
      (!part || String(e.message).includes(part)));
  }
};

// Fake OPFS file: sync handles over a shared cell, close counted,
// individual operations can be made to throw or lie.
function fakeFile(over = {}) {
  const cell = { data: new Uint8Array(0), closes: 0, handles: 0 };
  const fh = { kind: "file", name: PROBE_NAME, cell,
    async createSyncAccessHandle() {
      cell.handles++;
      if (over.createThrows) throw over.createThrows;
      return {
        getSize: over.getSize || (() => cell.data.length),
        read(buf, { at }) {
          if (over.readThrows) throw over.readThrows;
          buf.set(cell.data.subarray(at, at + buf.length));
          return over.readReturns;
        },
        write(buf, { at }) {
          if (over.writeThrows) throw over.writeThrows;
          const need = at + buf.length;
          if (need > cell.data.length) {
            const nf = new Uint8Array(need);
            nf.set(cell.data); cell.data = nf;
          }
          cell.data.set(buf, at);
          return over.writeReturns;
        },
        truncate(len) {
          if (over.truncateNoop) return;
          const nf = new Uint8Array(len);
          nf.set(cell.data.subarray(0, len)); cell.data = nf;
        },
        flush() { if (over.flushThrows) throw over.flushThrows; },
        close() {
          cell.closes++;
          if (over.closeThrows) throw over.closeThrows;
        },
      };
    } };
  return fh;
}
const fakeRoot = (fh) => ({
  kind: "directory",
  async *values() { yield fh; },
  async getFileHandle(name, opts) {
    if (name !== PROBE_NAME || !opts || opts.create !== true)
      throw new Error("unexpected getFileHandle " + name);
    return fh;
  },
});

// Happy path: roundtrip text, both handles closed, bytes on disk.
{
  const fh = fakeFile();
  check("happy path returns probe text",
    await opfsProbe(fakeRoot(fh)) === "opfs-ok");
  check("both sync handles closed", fh.cell.closes === 2 &&
    fh.cell.handles === 2);
  check("probe bytes landed",
    new TextDecoder().decode(fh.cell.data) === "opfs-ok");
}
// Stale larger probe file is truncated back to exactly 7.
{
  const fh = fakeFile();
  fh.cell.data = new TextEncoder().encode("stale-stale-stale");
  check("stale probe file roundtrips",
    await opfsProbe(fakeRoot(fh)) === "opfs-ok" &&
    fh.cell.data.length === 7);
}
// Handle closes on every failure path: a leaked OPFS sync handle
// keeps the exclusive lock for the worker's life.
for (const [label, over] of [
  ["write throws", { writeThrows: new Error("disk full") }],
  ["flush throws", { flushThrows: new Error("flush boom") }],
  ["read throws", { readThrows: new Error("read boom") }],
]) {
  const fh = fakeFile(over);
  await rejects(label + " refuses naming stage",
    () => opfsProbe(fakeRoot(fh)), "probe");
  check(label + ": handle still closed",
    fh.cell.closes === fh.cell.handles && fh.cell.closes >= 1);
}
// Close failure surfaces when nothing else failed; the original
// failure wins when both fail.
{
  const fh = fakeFile({ closeThrows: new Error("close boom") });
  await rejects("close throw surfaces",
    () => opfsProbe(fakeRoot(fh)), "close boom");
  const both = fakeFile({ writeThrows: new Error("write boom"),
    closeThrows: new Error("close boom") });
  try {
    await opfsProbe(fakeRoot(both));
    check("write+close throw refuses", false);
  } catch (e) {
    check("original failure wins over close failure",
      e.code === "SA_BROWSER_OPFS" &&
      e.message.includes("write boom") &&
      both.cell.closes === 1);
  }
}
// Size lies refuse before allocation/trust.
{
  const fh = fakeFile({ truncateNoop: true });
  fh.cell.data = new Uint8Array(1000000);
  await rejects("truncate not taking refuses naming size",
    () => opfsProbe(fakeRoot(fh)), "1000000");
  check("truncate lie: handle closed", fh.cell.closes === 1);
}
await rejects("short write refuses",
  () => opfsProbe(fakeRoot(fakeFile({ writeReturns: 3 }))),
  "short write");
await rejects("short read refuses",
  () => opfsProbe(fakeRoot(fakeFile({ readReturns: 3 }))),
  "short read");
{
  // Read-side size is checked before allocating by it: a getSize
  // that balloons after the write must refuse, not allocate.
  let calls = 0;
  const fh = fakeFile({ getSize: () =>
    (++calls <= 2 ? (calls === 1 ? 0 : 7) : 1 << 30) });
  await rejects("ballooning read size refuses before allocation",
    () => opfsProbe(fakeRoot(fh)), String(1 << 30));
  check("ballooning size: handles closed", fh.cell.closes === 2);
}
// Content mismatch reports what came back.
{
  const fh = fakeFile();
  const root = fakeRoot(fh);
  const orig = fh.createSyncAccessHandle.bind(fh);
  let first = true;
  fh.createSyncAccessHandle = async () => {
    const ah = await orig();
    if (first) { first = false; return ah; }
    return { ...ah, read(buf) {
      buf.set(new TextEncoder().encode("opfs-no")); return 7; } };
  };
  await rejects("roundtrip mismatch names actual content",
    () => opfsProbe(root), "opfs-no");
}
// Shape failures name the stage, cause kept.
await rejects("probe root null refuses",
  () => opfsProbe(null), "no directory handle");
await rejects("probe root without values refuses",
  () => opfsProbe({ getFileHandle: async () => fakeFile() }),
  "values");
{
  const boom = new Error("not allowed");
  try {
    await opfsProbe({ async *values() {},
      getFileHandle: async () => { throw boom; } });
    check("getFileHandle throw refuses", false);
  } catch (e) {
    check("getFileHandle throw names file, keeps cause",
      e.code === "SA_BROWSER_OPFS" && e.cause === boom &&
      e.message.includes(PROBE_NAME));
  }
}
await rejects("file handle without sync handles refuses",
  () => opfsProbe({ async *values() {},
    getFileHandle: async () => ({ kind: "file" }) }),
  "createSyncAccessHandle");
{
  const boom = new Error("locked");
  const fh = fakeFile({ createThrows: boom });
  try {
    await opfsProbe(fakeRoot(fh));
    check("createSyncAccessHandle throw refuses", false);
  } catch (e) {
    check("createSyncAccessHandle throw keeps cause",
      e.code === "SA_BROWSER_OPFS" && e.cause === boom &&
      e.message.includes("locked"));
  }
}
await rejects("sync handle missing methods refuses",
  () => opfsProbe({ async *values() {},
    getFileHandle: async () => ({
      createSyncAccessHandle: async () => ({ close() {} }) }) }),
  "no truncate");

// opfsRoot: storage shape, rejection, root shape.
{
  const root = fakeRoot(fakeFile());
  check("opfsRoot returns validated root",
    await opfsRoot({ getDirectory: async () => root }) === root);
}
await rejects("null storage refuses, no in-memory HOME",
  () => opfsRoot(null), "refusing in-memory HOME");
await rejects("storage without getDirectory refuses",
  () => opfsRoot({}), "getDirectory");
{
  const boom = new Error("denied");
  try {
    await opfsRoot({ getDirectory: async () => { throw boom; } });
    check("getDirectory throw refuses", false);
  } catch (e) {
    check("getDirectory throw keeps cause",
      e.code === "SA_BROWSER_OPFS" && e.cause === boom &&
      e.message.includes("denied"));
  }
}
await rejects("getDirectory returning nothing refuses",
  () => opfsRoot({ getDirectory: async () => undefined }),
  "no directory handle");
await rejects("root without values refuses at acquisition",
  () => opfsRoot({ getDirectory: async () => ({
    getFileHandle: async () => fakeFile() }) }), "values");

// Array shapes refuse at all four boundaries: typeof [] is object,
// so an array carrying the methods used to pass as storage, root,
// file handle and sync handle alike (opfsProbe([]) ran to opfs-ok).
{
  const root = [];
  root.getFileHandle = async () => fakeFile();
  root.values = async function* () {};
  await rejects("array root refuses",
    () => opfsProbe(root), "array");
  const store = [];
  store.getDirectory = async () => fakeRoot(fakeFile());
  await rejects("array storage refuses",
    () => opfsRoot(store), "array");
  await rejects("array root from getDirectory refuses",
    () => opfsRoot({ getDirectory: async () => root }), "array");
  const fh = [];
  fh.createSyncAccessHandle = async () => ({});
  await rejects("array file handle refuses",
    () => opfsProbe({ async *values() {},
      getFileHandle: async () => fh }), "array");
  const ah = [];
  for (const m of ["truncate", "write", "read", "flush",
      "getSize", "close"]) ah[m] = () => 0;
  await rejects("array sync handle refuses",
    () => opfsProbe({ async *values() {},
      getFileHandle: async () => ({
        createSyncAccessHandle: async () => ah }) }), "array");
}

// Refused values format through a never-throwing bounded
// funnel (browser-opfs-probe-refuse-value-format-funnel): a
// BigInt/circular/throwing-toJSON getSize() return used to be
// masked as a generic "probe write failed", a Symbol size read
// as "undefined", a Symbol/throwing-toString write/read return
// masked the short-write/read refusal, a BigInt return read as
// "7 of 7 bytes", huge values entered unbounded (5000 chars in,
// 5049-5156-char messages out), U+0085/U+2028/U+2029 entered raw
// forging log lines, and a throwing message getter escaped the
// refusal with no SA_BROWSER_OPFS code.
{
  const circ = {}; circ.self = circ;
  const getterErr = {};
  Object.defineProperty(getterErr, "message",
    { get() { throw new Error("getter boom"); } });
  const clean = async (name, fn, part) => {
    try { await fn(); check(name, false); }
    catch (e) {
      const m = String(e && e.message);
      check(name, e && e.code === "SA_BROWSER_OPFS" &&
        m.includes(part) && m.length < 700 &&
        !/[\u0085\u2028\u2029]/.test(m));
    }
  };
  for (const [label, size, part] of [
    ["size BigInt", 7n, "probe file size is 7n"],
    ["size circular", circ, "probe file size is object"],
    ["size throwing toJSON",
      { toJSON() { throw new Error("toJSON boom"); } },
      "probe file size is object"],
    ["size Symbol", Symbol("s"), "probe file size is \"symbol\""],
    ["size huge string", "x".repeat(5000), "truncated"],
    ["size NEL string", "a\u0085b", "\\u0085"],
  ])
    await clean(label + " refuses cleanly",
      () => opfsProbe(fakeRoot(fakeFile({ getSize: () => size }))),
      part);
  for (const [label, w, part] of [
    ["written Symbol", Symbol("w"), "short write, \"symbol\" of"],
    ["written BigInt", 7n, "short write, 7n of"],
    ["written circular", circ, "short write, object of"],
    ["written throwing toString",
      { toString() { throw new Error("toString boom"); } },
      "short write,"],
    ["written huge string", "y".repeat(5000), "truncated"],
    ["written U+2028 string", "a\u2028b", "\\u2028"],
  ])
    await clean(label + " refuses cleanly",
      () => opfsProbe(fakeRoot(fakeFile({ writeReturns: w }))),
      part);
  for (const [label, r, part] of [
    ["read Symbol", Symbol("r"), "short read, \"symbol\" of"],
    ["read huge string", "z".repeat(5000), "truncated"],
    ["read U+2029 string", "a\u2029b", "\\u2029"],
  ])
    await clean(label + " refuses cleanly",
      () => opfsProbe(fakeRoot(fakeFile({ readReturns: r }))),
      part);
  {
    // Read-back content carrying U+2028 (3 UTF-8 bytes) must not
    // put the raw line separator into the mismatch refusal.
    const fh = fakeFile();
    const orig = fh.createSyncAccessHandle.bind(fh);
    let first = true;
    fh.createSyncAccessHandle = async () => {
      const ah = await orig();
      if (first) { first = false; return ah; }
      return { ...ah, read(buf) {
        buf.set(new Uint8Array(
          [0xe2, 0x80, 0xa8, 0x61, 0x62, 0x63, 0x64]));
        return 7; } };
    };
    await clean("mismatch U+2028 content refuses cleanly",
      () => opfsProbe(fakeRoot(fh)), "\\u2028");
  }
  await clean("getDirectory throwing message getter refuses",
    () => opfsRoot({ getDirectory: async () => {
      throw getterErr; } }), "getDirectory() failed");
  await clean("getDirectory huge message bounded",
    () => opfsRoot({ getDirectory: async () => {
      throw new Error("h".repeat(5000)); } }), "truncated");
  await clean("getDirectory NEL message escaped",
    () => opfsRoot({ getDirectory: async () => {
      throw new Error("a\u0085b"); } }), "\\u0085");
  await clean("getFileHandle throwing message getter refuses",
    () => opfsProbe({ async *values() {},
      getFileHandle: async () => { throw getterErr; } }),
    "failed");
  await clean("createSyncAccessHandle U+2028 message escaped",
    () => opfsProbe(fakeRoot(fakeFile(
      { createThrows: new Error("a\u2028b") }))), "\\u2028");
}

console.log("opfs-probe.test: " + (n - bad) + "/" + n + " ok");
if (bad) process.exit(1);
