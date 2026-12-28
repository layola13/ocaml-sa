// Alloc/reserve trace for ococ.wasm --version (wasm-v1 build).
// Usage: node trace-version.mjs <evidence-dir-with-ococ.wasm-glue-host>
// Logs every host mmap/mprotect (host.mjs [cnt] only shows first 5)
// and every linear-memory grow, then one [trace-summary] JSON line
// for rerun_c87ad32b.py classify_trace. Caliber is pinned to the v1
// runner: GC_MAX_KB=65536, GC_HEAP_KB=8192, HOME=/, argv ococ --version.
//
// Failure-mode rules (wasm-trace-runner-audit, 2026-12-28): a missing
// host hook, a throwing mmap/mprotect/grow, and a throwing instantiate
// must all leave evidence in the summary instead of silently vanishing
// or crashing the summary serialization (e.g. BigInt exit_code).
import fs from "fs";
import path from "path";
import { pathToFileURL } from "url";

const dir = process.argv[2];
if (!dir) { console.error("usage: trace-version.mjs <evidence-dir>"); process.exit(2); }
const glue = await import(pathToFileURL(path.join(dir, "ococ.wasm.glue.mjs")));
const { makeOcamlSaHost } = await import(pathToFileURL(path.join(dir, "host.mjs")));

// JSON-safe number: BigInt and non-finite values must not crash
// JSON.stringify of the summary; unknown shapes become null.
const toNum = (v) => {
  if (typeof v === "bigint") {
    return v <= BigInt(Number.MAX_SAFE_INTEGER) &&
      v >= BigInt(Number.MIN_SAFE_INTEGER) ? Number(v) : null;
  }
  return typeof v === "number" && Number.isFinite(v) ? v : null;
};
const decoder = new TextDecoder();
const toText = (s) => {
  if (typeof s === "string") return s;
  if (s instanceof Uint8Array) return decoder.decode(s);
  return String(s);
};

let api = null;
let guestOut = "", guestErr = "", guestOutTruncated = false;
const host = makeOcamlSaHost(() => api, {
  argv: ["ococ", "--version"],
  env: { OCAML_SA_GC_MAX_KB: "65536", OCAML_SA_GC_HEAP_KB: "8192", HOME: "/", TERM: "xterm" },
  writeOut: (s) => {
    guestOut += toText(s);
    if (guestOut.length > 65536) {
      guestOut = guestOut.slice(0, 65536);
      guestOutTruncated = true;
    }
  },
  writeErr: (s) => { guestErr = (guestErr + toText(s)).slice(-8192); },
});

const byteLength = () => {
  try { return api ? api.instance.exports.memory.buffer.byteLength : null; }
  catch { return null; }
};
const heapPtr = () => {
  try { return toNum(api?.instance.exports.sa_heap_ptr?.value) ?? -1; }
  catch { return -1; }
};
const mmapCalls = [];
const missingHooks = [];
let mprotectCalls = 0;
for (const name of ["mmap", "mprotect"]) {
  const orig = host[name];
  if (!orig) { missingHooks.push(name); continue; }
  host[name] = (...a) => {
    const before = byteLength();
    let r, error = null, thrown = null;
    try { r = orig(...a); }
    catch (e) { thrown = e; error = String(e && e.message || e); }
    const rec = {
      fn: name,
      addr: toNum(a[0]), len: toNum(a[1]), prot: toNum(a[2]),
      result: error === null ? String(r) : null,
      error,
      byte_length_before: before,
      byte_length_after: byteLength(),
      heap_ptr_after: api ? heapPtr() : null,
    };
    if (name === "mmap") mmapCalls.push(rec); else mprotectCalls++;
    console.log("[trace] " + JSON.stringify(rec));
    if (thrown !== null) throw thrown;
    return r;
  };
}

let grows = 0, growFailures = 0;
const origGrow = WebAssembly.Memory.prototype.grow;
WebAssembly.Memory.prototype.grow = function (pages) {
  const before = this.buffer.byteLength;
  let r;
  try { r = origGrow.call(this, pages); }
  catch (e) {
    growFailures++;
    console.log(`[grow-failed] +${pages} pages from ${before}B: ${e && e.message || e}`);
    throw e;
  }
  grows++;
  console.log(`[grow] #${grows} +${pages * 65536}B ${before} -> ${this.buffer.byteLength}`);
  return r;
};

const t0 = Date.now();
let instantiateBytes = null, instantiateError = null;
try {
  api = await glue.instantiateSaWasm(
    fs.readFileSync(path.join(dir, "ococ.wasm")), host,
    glue.requiredCapabilities || ["cap_fs", "cap_net", "cap_host"]);
  instantiateBytes = byteLength();
} catch (e) {
  instantiateError = String(e && e.message || e);
}
let exitCode = null, threw = null;
if (api && instantiateError === null) {
  try {
    exitCode = toNum(api.instance.exports.main());
  } catch (e) {
    threw = String(e && e.message || e);
    exitCode = toNum(e && e.exitCode);
  }
}
console.log("[trace-summary] " + JSON.stringify({
  instantiate_bytes: instantiateBytes,
  instantiate_error: instantiateError,
  final_bytes: byteLength(),
  heap_ptr: heapPtr(),
  grows,
  grow_failures: growFailures,
  mmap_calls: mmapCalls,
  mprotect_calls: mprotectCalls,
  missing_hooks: missingHooks,
  guest_out: guestOut,
  guest_out_truncated: guestOutTruncated,
  guest_err_tail: guestErr.slice(-500),
  exit_code: exitCode,
  threw,
  wall_ms: Date.now() - t0,
}));
