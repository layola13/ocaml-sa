// Memory-instrumented runner for ococ.wasm (CI probe).
// Usage: node --stack-size=16384 run-mem.mjs <dir-with-ococ.wasm> --version
// Guest env: profile defaults (v2 heap cap 16MiB) unless GC_MAX_KB /
// GC_HEAP_KB set. Reports linear span, non-zero 64KiB pages, Node
// peak RSS (maxrss) separately. sys_exit(0) throw = success.
import fs from "fs";
import path from "path";
import { execFileSync } from "child_process";
import { fileURLToPath, pathToFileURL } from "url";
const dir = process.argv[2];
const guestArgs = process.argv.slice(3);
if (!dir || guestArgs.length === 0) { console.error("usage: run-mem.mjs DIR --version"); process.exit(2); }
const glue = await import(pathToFileURL(path.join(dir, "ococ.wasm.glue.mjs")).href);
const { makeOcamlSaHost } = await import(new URL("./host.mjs", import.meta.url).href);
const out = (s) => process.stdout.write(s + "\n");
console.log = () => {}; // host chatter off
const snap = (label) => {
  const m = process.memoryUsage();
  const ru = process.resourceUsage();
  // Breakdown so resident RSS can be split into JS heap vs
  // external/arrayBuffers (linear memory + wasm Buffer live in
  // arrayBuffers) instead of one opaque rss number.
  out(`[mem] ${label} rss=${(m.rss/1048576).toFixed(1)}MiB maxrss=${(ru.maxRSS/1024).toFixed(1)}MiB heapUsed=${(m.heapUsed/1048576).toFixed(1)}MiB external=${(m.external/1048576).toFixed(1)}MiB arrayBuffers=${(m.arrayBuffers/1048576).toFixed(1)}MiB`);
};
const origGrow = WebAssembly.Memory.prototype.grow;
let grows = 0;
WebAssembly.Memory.prototype.grow = function (pages) {
  const before = this.buffer.byteLength;
  const r = origGrow.call(this, pages);
  grows++;
  out(`[grow] #${grows} +${(pages*65536/1048576).toFixed(2)}MiB ${(before/1048576).toFixed(2)} -> ${(this.buffer.byteLength/1048576).toFixed(2)}MiB`);
  return r;
};
snap("start");
if (process.env.STREAM_PROBE) {
  // Peak-cut evidence for the glue interface ask: compile the same
  // file via compileStreaming (no whole-file Buffer resident).
  // This measures the streaming compile peak only, isolated from
  // the instantiate path below; MODULE_PROBE measures the full
  // streaming instantiate once the glue Module branch lands.
  // It runs in a child process: doing it in-process then
  // discarding stacks two
  // compilations into this process's maxrss and contaminates the
  // Buffer-path peak it is meant to be compared against.
  const child = fileURLToPath(new URL("./stream-probe.mjs", import.meta.url));
  try {
    const text = execFileSync(process.execPath,
      ["--expose-gc", child, path.join(dir, "ococ.wasm")],
      { encoding: "utf8", timeout: 600000, stdio: ["ignore", "pipe", "pipe"] });
    for (const line of text.trim().split("\n")) out(line);
  } catch (e) {
    const tail = String(e.stderr || e.message).trim().split("\n").slice(-1)[0];
    out(`[mem] stream compile FAILED rc=${e.status} ${tail}`);
  }
  snap("after stream probe (child)");
}
// MODULE_PROBE (default off): compileStreaming to a Module and pass
// it straight into instantiateSaWasm, never reading the whole file
// into a Buffer, so maxrss covers the full streaming instantiate
// peak. Glue shape agreed with xiaohuoche 2026-12-30 (relay
// 107776): first argument accepts bytes | WebAssembly.Module, no
// options.module. Default stays off until that glue branch lands
// (it is on xiaohuoche's local integrated line, not in CI glue
// yet); enabling it against bytes-only glue fails loud in
// instantiate, which is the intended signal, not a silent fallback
// to the Buffer path.
const moduleProbe = !!process.env.MODULE_PROBE;
let bytes = null, wasmModule = null;
if (moduleProbe) {
  const stream = fs.createReadStream(path.join(dir, "ococ.wasm"));
  const resp = new Response(stream, { headers: { "Content-Type": "application/wasm" } });
  wasmModule = await WebAssembly.compileStreaming(resp);
  out(`[mem] wasm module compiled streaming (no whole-file Buffer)`);
  snap("after compileStreaming");
} else {
  bytes = fs.readFileSync(path.join(dir, "ococ.wasm"));
  out(`[mem] wasm file ${(bytes.length/1048576).toFixed(1)}MiB`);
  snap("after readFile");
}
let api = null;
const env = { HOME: "/", TERM: "xterm" };
if (process.env.GC_MAX_KB) env.OCAML_SA_GC_MAX_KB = process.env.GC_MAX_KB;
if (process.env.GC_HEAP_KB) env.OCAML_SA_GC_HEAP_KB = process.env.GC_HEAP_KB;
out(`[mem] guest env GC_MAX_KB=${env.OCAML_SA_GC_MAX_KB ?? "(profile default)"} GC_HEAP_KB=${env.OCAML_SA_GC_HEAP_KB ?? "(default)"}`);
const host = makeOcamlSaHost(() => api, {
  argv: ["ococ", ...guestArgs], env,
  writeOut: (s) => process.stdout.write("[guest] " + s),
  writeErr: (s) => process.stderr.write("[guest-err] " + s),
});
const t0 = Date.now();
api = await glue.instantiateSaWasm(moduleProbe ? wasmModule : bytes, host, glue.requiredCapabilities || ["cap_fs","cap_net","cap_host"]);
out(`[mem] instantiate ${Date.now()-t0}ms linear=${(api.instance.exports.memory.buffer.byteLength/1048576).toFixed(2)}MiB`);
snap("after instantiate");
// The wasm file Buffer (~100MiB) is dead weight once instantiated:
// null alone does not drop RSS, an explicit gc returns it (measured
// locally 2026-12-30: held 162.0 -> nulled 162.0 -> gc 62.7MiB).
// This cuts resident RSS after startup, not the compile peak;
// peak needs streaming compile in the glue (backend interface).
bytes = null;
wasmModule = null; // instance keeps the compiled code alive
if (global.gc) { global.gc(); global.gc(); }
snap("after release bytes");
const rssAfterReleaseMiB = process.memoryUsage().rss / 1048576;
let exitCode = null, threw = null;
try {
  const rc = api.instance.exports.main();
  exitCode = Number(rc);
  out(`[mem] main rc=${rc} ms=${Date.now()-t0}`);
} catch (e) {
  threw = e;
  // glue wraps host throw: "sa extern sys_exit threw: exit 0",
  // exitCode property lost in wrapping; parse it back.
  exitCode = e.exitCode ?? (/(?:^|\s)exit (-?\d+)\s*$/.exec(e.message)?.[1] !== undefined
    ? Number(/(?:^|\s)exit (-?\d+)\s*$/.exec(e.message)[1]) : null);
  out(`[mem] main threw ${e.message} exitCode=${e.exitCode} ms=${Date.now()-t0}`);
}
const buf = new Uint8Array(api.instance.exports.memory.buffer);
out(`[mem] linear after=${(buf.length/1048576).toFixed(2)}MiB grows=${grows}`);
snap("after main");
let nzPages = 0;
for (let p = 0; p < buf.length / 65536; p++) {
  const off = p * 65536;
  for (let i = 0; i < 65536; i += 8) {
    if (buf[off+i] || buf[off+i+1] || buf[off+i+2] || buf[off+i+3] ||
        buf[off+i+4] || buf[off+i+5] || buf[off+i+6] || buf[off+i+7]) { nzPages++; break; }
  }
}
out(`[mem] nonzero pages=${nzPages} (${(nzPages*65536/1048576).toFixed(2)}MiB) of ${buf.length/65536}`);
const mEnd = process.memoryUsage();
out(`[result] guest=${guestArgs.join(" ")} inputMode=${moduleProbe ? "module" : "bytes"} exit=${exitCode} linearMiB=${(buf.length/1048576).toFixed(2)} nonzeroMiB=${(nzPages*65536/1048576).toFixed(2)} nodeMaxRssMiB=${(process.resourceUsage().maxRSS/1024).toFixed(1)} rssAfterReleaseMiB=${rssAfterReleaseMiB.toFixed(1)} rssAfterMainMiB=${(mEnd.rss/1048576).toFixed(1)} heapUsedMiB=${(mEnd.heapUsed/1048576).toFixed(1)} externalMiB=${(mEnd.external/1048576).toFixed(1)} arrayBuffersMiB=${(mEnd.arrayBuffers/1048576).toFixed(1)} wallMs=${Date.now()-t0}`);
if (exitCode !== 0) process.exit(1);
