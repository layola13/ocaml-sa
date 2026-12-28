// Alloc/reserve trace for ococ.wasm --version (wasm-v1 build).
// Usage: node trace-version.mjs <evidence-dir-with-ococ.wasm-glue-host>
// Logs every host mmap/mprotect (host.mjs [cnt] only shows first 5)
// and every linear-memory grow, then one [trace-summary] JSON line
// for rerun_a35817d3.py classify_trace. Caliber is pinned to the v1
// runner: GC_MAX_KB=65536, GC_HEAP_KB=8192, HOME=/, argv ococ --version.
import fs from "fs";
import path from "path";
import { pathToFileURL } from "url";

const dir = process.argv[2];
if (!dir) { console.error("usage: trace-version.mjs <evidence-dir>"); process.exit(2); }
const glue = await import(pathToFileURL(path.join(dir, "ococ.wasm.glue.mjs")));
const { makeOcamlSaHost } = await import(pathToFileURL(path.join(dir, "host.mjs")));

let api = null;
let guestOut = "", guestErr = "";
const host = makeOcamlSaHost(() => api, {
  argv: ["ococ", "--version"],
  env: { OCAML_SA_GC_MAX_KB: "65536", OCAML_SA_GC_HEAP_KB: "8192", HOME: "/", TERM: "xterm" },
  writeOut: (s) => { guestOut += s; },
  writeErr: (s) => { guestErr += s; },
});

const byteLength = () => api.instance.exports.memory.buffer.byteLength;
const mmapCalls = [];
for (const name of ["mmap", "mprotect"]) {
  const orig = host[name];
  if (!orig) continue;
  host[name] = (...a) => {
    const before = api ? byteLength() : null;
    const r = orig(...a);
    const rec = {
      fn: name,
      addr: Number(a[0]), len: Number(a[1]), prot: Number(a[2]),
      result: String(r),
      byte_length_before: before,
      byte_length_after: api ? byteLength() : null,
      heap_ptr_after: api ? Number(api.instance.exports.sa_heap_ptr?.value ?? -1) : null,
    };
    if (name === "mmap") mmapCalls.push(rec);
    console.log("[trace] " + JSON.stringify(rec));
    return r;
  };
}

let grows = 0;
const origGrow = WebAssembly.Memory.prototype.grow;
WebAssembly.Memory.prototype.grow = function (pages) {
  const before = this.buffer.byteLength;
  const r = origGrow.call(this, pages);
  grows++;
  console.log(`[grow] #${grows} +${pages * 65536}B ${before} -> ${this.buffer.byteLength}`);
  return r;
};

const t0 = Date.now();
api = await glue.instantiateSaWasm(
  fs.readFileSync(path.join(dir, "ococ.wasm")), host,
  glue.requiredCapabilities || ["cap_fs", "cap_net", "cap_host"]);
const instantiateBytes = byteLength();
let exitCode = null, threw = null;
try {
  exitCode = api.instance.exports.main();
} catch (e) {
  threw = String(e && e.message || e);
  exitCode = e && e.exitCode !== undefined ? e.exitCode : null;
}
console.log("[trace-summary] " + JSON.stringify({
  instantiate_bytes: instantiateBytes,
  final_bytes: byteLength(),
  heap_ptr: Number(api.instance.exports.sa_heap_ptr?.value ?? -1),
  grows,
  mmap_calls: mmapCalls,
  guest_out: guestOut,
  guest_err_tail: guestErr.slice(-500),
  exit_code: exitCode,
  threw,
  wall_ms: Date.now() - t0,
}));
