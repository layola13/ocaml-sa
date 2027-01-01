// Probe for the fetch thin adapter (muse 113346): xiaohuoche
// sa_fetch_* transport bound under the canonical frontend names
// ocaml_sa_fetch_start/read/close, shape translated (headers blob
// in, out slot [handle, http_status], abort flag, JS throws become
// errno / -errno, never a throw across into SA for transport
// failures). Run: node scripts/wasm-browser/fetch-transport.test.mjs
import assert from "node:assert/strict";
import { makeFetchExterns, FETCH_EXTERN_NAMES }
  from "./fetch-transport.mjs";

let checks = 0;
const eq = (got, want, what) => {
  checks++;
  assert.deepEqual(got, want, what);
};

// Fake guest memory + fake xiaohuoche-shaped transport.
function fixture(transport) {
  const buf = new ArrayBuffer(65536);
  const mem = new Uint8Array(buf);
  const enc = new TextEncoder();
  const put = (ptr, s) => { mem.set(enc.encode(s), ptr); return s.length; };
  const out = () => {
    const dv = new DataView(buf);
    return [dv.getBigInt64(40000, true), dv.getBigInt64(40008, true)];
  };
  const externs = makeFetchExterns({ memory: () => buf, transport });
  return { buf, mem, put, out, externs };
}

const okTransport = () => {
  const calls = [];
  return {
    calls,
    // arity 5: accepts the parsed headers object
    sa_fetch_start: async (url, urlLen, body, bodyLen, headers) => {
      calls.push(["start", url, urlLen, body, bodyLen, headers]);
      return 7n;
    },
    sa_fetch_read: async (h, buf, cap) => {
      calls.push(["read", h, buf, cap]);
      return 0n;
    },
    sa_fetch_close: async (h) => { calls.push(["close", h]); return 0n; },
    // xiaohuoche 113401 shape: synchronous, BigInt handle in,
    // BigInt(http_status) out, throws SA_FETCH_BAD_HANDLE for an
    // unknown (or already-closed) handle.
    sa_fetch_status: (h) => { calls.push(["status", h]); return 200n; },
  };
};

// Name gate: exactly the canonical three, all functions.
{
  const t = okTransport();
  const { externs } = fixture(t);
  eq([...FETCH_EXTERN_NAMES].sort(),
     ["ocaml_sa_fetch_close", "ocaml_sa_fetch_read",
      "ocaml_sa_fetch_start"], "canonical name list");
  eq(Object.keys(externs)
       .filter((k) => typeof externs[k] === "function").sort(),
     [...FETCH_EXTERN_NAMES].sort(),
     "extern table function keys are the canonical names");
  for (const k of FETCH_EXTERN_NAMES)
    eq(typeof externs[k], "function", k + " is a function");
}

// Start success: headers blob parsed and forwarded, out slot
// [handle, http_status], errno 0. Success http_status comes from
// the transport's synchronous sa_fetch_status(handle) taken right
// after start, before any close can delete the handle (113401).
{
  const t = okTransport();
  const f = fixture(t);
  const un = f.put(1000, "https://example.invalid/v1");
  const hn = f.put(2000, "content-type: application/json\nx-test: 1\n");
  const bn = f.put(3000, "{}");
  const rc = await f.externs.ocaml_sa_fetch_start(
    1000n, BigInt(un), 2000n, BigInt(hn), 3000n, BigInt(bn), 40000n);
  eq(rc, 0n, "start errno 0");
  eq(f.out(), [7n, 200n], "out [handle, http_status from status]");
  eq(t.calls.filter((c) => c[0] === "status"),
     [["status", 7n]], "sa_fetch_status called once with handle");
  eq(t.calls[0][5], { "content-type": "application/json",
                      "x-test": "1" }, "headers forwarded parsed");
  eq(t.calls[0].slice(1, 5), [1000n, BigInt(un), 3000n, BigInt(bn)],
     "url/body ptr+len forwarded verbatim");
}

// Success http_status fallbacks read 0 = unreported (never a
// fake 200) and keep the live handle: transport without
// sa_fetch_status (older shape), status lookup throwing
// SA_FETCH_BAD_HANDLE, or an implausible status value. The throw
// is kept on lastError for host diagnosis, not crossed into SA.
{
  let t = okTransport();
  delete t.sa_fetch_status;
  let f = fixture(t);
  eq(await f.externs.ocaml_sa_fetch_start(
       1000n, 4n, 2000n, 0n, 3000n, 0n, 40000n), 0n,
     "no sa_fetch_status: start ok");
  eq(f.out(), [7n, 0n], "no sa_fetch_status: status unreported=0");

  t = okTransport();
  const bad = new Error("SA_FETCH_BAD_HANDLE");
  bad.code = "SA_FETCH_BAD_HANDLE";
  t.sa_fetch_status = () => { throw bad; };
  f = fixture(t);
  eq(await f.externs.ocaml_sa_fetch_start(
       1000n, 4n, 2000n, 0n, 3000n, 0n, 40000n), 0n,
     "status throw: start still ok, handle kept");
  eq(f.out(), [7n, 0n], "status throw: status unreported=0");
  eq(f.externs.lastError, bad, "status throw kept on lastError");

  t = okTransport();
  t.sa_fetch_status = () => 9999n;
  f = fixture(t);
  eq(await f.externs.ocaml_sa_fetch_start(
       1000n, 4n, 2000n, 0n, 3000n, 0n, 40000n), 0n,
     "implausible status: start ok");
  eq(f.out(), [7n, 0n], "implausible status not forwarded");
}

// Headers present but transport cannot take them (arity 4, the
// current xiaohuoche shape): loud ENOSYS, never silently dropped.
{
  const t = okTransport();
  t.sa_fetch_start = async (url, urlLen, body, bodyLen) => 7n;
  const f = fixture(t);
  const hn = f.put(2000, "x-test: 1\n");
  const rc = await f.externs.ocaml_sa_fetch_start(
    1000n, 4n, 2000n, BigInt(hn), 3000n, 0n, 40000n);
  eq(rc, 38n, "headers with arity-4 transport -> ENOSYS");
  eq(f.out(), [-1n, 0n], "out handle -1 on refusal");
  // Empty headers blob still works over arity-4 transport.
  const rc2 = await f.externs.ocaml_sa_fetch_start(
    1000n, 4n, 2000n, 0n, 3000n, 0n, 40000n);
  eq(rc2, 0n, "empty headers over arity-4 transport ok");
}

// Malformed header line: EINVAL, transport not called.
{
  const t = okTransport();
  const f = fixture(t);
  const hn = f.put(2000, "not-a-header\n");
  const rc = await f.externs.ocaml_sa_fetch_start(
    1000n, 4n, 2000n, BigInt(hn), 3000n, 0n, 40000n);
  eq(rc, 22n, "malformed header line -> EINVAL");
  eq(t.calls.length, 0, "transport untouched on EINVAL");
}

// Transport throws translate, never propagate: HTTP status lands
// in out[1] with handle -1 and EIO; FAILED -> EIO; UNAVAILABLE
// -> ENOSYS.
{
  const mk = (err) => ({
    sa_fetch_start: async (u, ul, b, bl, h) => { throw err; },
    sa_fetch_read: async () => 0n,
    sa_fetch_close: async () => 0n,
  });
  const http = new Error("SA_FETCH_HTTP 503");
  http.code = "SA_FETCH_HTTP"; http.status = 503;
  let f = fixture(mk(http));
  eq(await f.externs.ocaml_sa_fetch_start(
       1000n, 4n, 2000n, 0n, 3000n, 0n, 40000n), 5n, "HTTP -> EIO");
  eq(f.out(), [-1n, 503n], "HTTP status in out[1]");
  const failed = new Error("SA_FETCH_FAILED cors");
  failed.code = "SA_FETCH_FAILED";
  f = fixture(mk(failed));
  eq(await f.externs.ocaml_sa_fetch_start(
       1000n, 4n, 2000n, 0n, 3000n, 0n, 40000n), 5n, "FAILED -> EIO");
  eq(f.out(), [-1n, 0n], "FAILED out");
  const un = new Error("SA_FETCH_UNAVAILABLE");
  un.code = "SA_FETCH_UNAVAILABLE";
  f = fixture(mk(un));
  eq(await f.externs.ocaml_sa_fetch_start(
       1000n, 4n, 2000n, 0n, 3000n, 0n, 40000n), 38n,
     "UNAVAILABLE -> ENOSYS");
}

// Read: bytes / 0 EOF pass through; BAD_HANDLE -> -EBADF;
// FAILED -> -EIO; over-cap answer -> -EIO (host bug, loud in
// errno, no silent truncation claim).
{
  const seq = [5n, 0n];
  const t = {
    sa_fetch_start: async (u, ul, b, bl, h) => 7n,
    sa_fetch_read: async () => seq.shift(),
    sa_fetch_close: async () => 0n,
  };
  const f = fixture(t);
  eq(await f.externs.ocaml_sa_fetch_read(7n, 5000n, 16n), 5n,
     "read bytes");
  eq(await f.externs.ocaml_sa_fetch_read(7n, 5000n, 16n), 0n,
     "read EOF");
  const bad = new Error("SA_FETCH_BAD_HANDLE");
  bad.code = "SA_FETCH_BAD_HANDLE";
  t.sa_fetch_read = async () => { throw bad; };
  eq(await f.externs.ocaml_sa_fetch_read(99n, 5000n, 16n), -9n,
     "read bad handle -> -EBADF");
  t.sa_fetch_read = async () => 999n;
  eq(await f.externs.ocaml_sa_fetch_read(7n, 5000n, 16n), -5n,
     "read over cap -> -EIO");
}

// Close: abort flag validated, both values release via
// sa_fetch_close; bad handle -> -EBADF; bad abort -> -EINVAL
// without touching transport.
{
  const t = okTransport();
  const f = fixture(t);
  eq(await f.externs.ocaml_sa_fetch_close(7n, 1n), 0n, "close abort=1");
  eq(await f.externs.ocaml_sa_fetch_close(7n, 0n), 0n, "close abort=0");
  eq(t.calls.filter((c) => c[0] === "close").length, 2,
     "both closes reached transport");
  eq(await f.externs.ocaml_sa_fetch_close(7n, 2n), -22n,
     "abort=2 -> -EINVAL");
  const bad = new Error("SA_FETCH_BAD_HANDLE");
  bad.code = "SA_FETCH_BAD_HANDLE";
  t.sa_fetch_close = async () => { throw bad; };
  eq(await f.externs.ocaml_sa_fetch_close(99n, 0n), -9n,
     "close bad handle -> -EBADF");
}

// Out-of-range guest pointers are a host/guest bug: throw loud
// RangeError like host.mjs checkRange, not a fake errno.
{
  const t = okTransport();
  const f = fixture(t);
  let threw = null;
  try {
    await f.externs.ocaml_sa_fetch_start(
      999999n, 4n, 2000n, 0n, 3000n, 0n, 40000n);
  } catch (e) { threw = e; }
  eq(threw instanceof RangeError, true, "out-of-range url throws");
}

console.log(checks + " checks, 0 failures");
