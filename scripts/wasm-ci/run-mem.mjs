// Memory-instrumented runner for ococ.wasm (CI probe).
// Usage: node --stack-size=16384 run-mem.mjs <dir-with-ococ.wasm> --version
// Guest env: profile defaults (v2 heap cap 16MiB) unless GC_MAX_KB /
// GC_HEAP_KB set. Reports linear span, non-zero 64KiB pages, Node
// peak RSS (maxrss) separately. sys_exit(0) throw = success.
import fs from "fs";
import path from "path";
import { execFileSync } from "child_process";
import { fileURLToPath, pathToFileURL } from "url";
import {
  parseRunMemArgs, parseFlagEnv, parseKbEnv, assertRegularFile,
  checkGlueModule, checkHostModule, checkHost, checkApi, linearBytes,
  countNonzeroPages, parseMainRc, parseThrownExit, thrownMessage,
  formatResultLine, singleLine, runStage, runStageSync, maxRssMiB,
  createLinePrefixer, checkStreamProbeOutput,
} from "./run-mem-lib.mjs";
// argv/env/input shapes are validated before anything is measured:
// a wrong mode switch or knob must refuse, not silently produce a
// reading under a different label (run-mem-lib.mjs).
let dir, guestArgs, streamProbe, moduleProbe, gcMaxKb, gcHeapKb;
try {
  ({ dir, guestArgs } = parseRunMemArgs(process.argv.slice(2)));
  streamProbe = parseFlagEnv(process.env, "STREAM_PROBE");
  moduleProbe = parseFlagEnv(process.env, "MODULE_PROBE");
  gcMaxKb = parseKbEnv(process.env, "GC_MAX_KB");
  gcHeapKb = parseKbEnv(process.env, "GC_HEAP_KB");
  assertRegularFile(fs.statSync, path.join(dir, "ococ.wasm"), "ococ.wasm");
  assertRegularFile(fs.statSync, path.join(dir, "ococ.wasm.glue.mjs"), "glue");
} catch (e) {
  console.error(thrownMessage(e));
  process.exit(2);
}
// Harness failures (imports, compile, instantiate) exit 2 naming
// the stage, distinct from the guest exiting nonzero (exit 1).
// thrownMessage, never e.message: a raw host-factory throw
// (string, null, throwing message getter, forged [result]
// line in the message) must print as one bounded line,
// not escape as a bare stack or read as undefined
// (wasm-ci-thrown-message-funnel).
const harnessFail = (e) => { console.error(thrownMessage(e)); process.exit(2); };
const stageSync = (stage, fn) => {
  try { return runStageSync(stage, fn); } catch (e) { harnessFail(e); }
};
const glue = await runStage("glue-import",
  () => import(pathToFileURL(path.join(dir, "ococ.wasm.glue.mjs")).href))
  .catch(harnessFail);
const capabilities = stageSync("glue", () => checkGlueModule(glue));
const hostModule = await runStage("host-import",
  () => import(new URL("./host.mjs", import.meta.url).href))
  .catch(harnessFail);
const makeOcamlSaHost = stageSync("host", () => checkHostModule(hostModule));
const out = (s) => process.stdout.write(s + "\n");
console.log = () => {}; // host chatter off
const snap = (label) => stageSync("account", () => {
  const m = process.memoryUsage();
  const ru = process.resourceUsage();
  // Breakdown so resident RSS can be split into JS heap vs
  // external/arrayBuffers (linear memory + wasm Buffer live in
  // arrayBuffers) instead of one opaque rss number.
  out(`[mem] ${label} rss=${(m.rss/1048576).toFixed(1)}MiB maxrss=${maxRssMiB(ru, process.platform).toFixed(1)}MiB heapUsed=${(m.heapUsed/1048576).toFixed(1)}MiB external=${(m.external/1048576).toFixed(1)}MiB arrayBuffers=${(m.arrayBuffers/1048576).toFixed(1)}MiB`);
});
const origGrow = WebAssembly.Memory.prototype.grow;
let grows = 0;
WebAssembly.Memory.prototype.grow = function (pages) {
  const before = this.buffer.byteLength;
  const r = origGrow.call(this, pages);
  grows++;
  // Reporting must never turn a successful grow into a guest
  // exception (formatting, EPIPE): the grow already happened.
  try {
    out(`[grow] #${grows} +${(pages*65536/1048576).toFixed(2)}MiB ${(before/1048576).toFixed(2)} -> ${(this.buffer.byteLength/1048576).toFixed(2)}MiB`);
  } catch { /* evidence line lost, guest state intact */ }
  return r;
};
snap("start");
let streamProbeFailed = false;
if (streamProbe) {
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
    for (const line of checkStreamProbeOutput(text)) out(line);
  } catch (e) {
    // A requested measurement that did not happen is a failed run,
    // not a footnote: keep measuring the main path, but the final
    // exit below is nonzero even if the guest exits 0.
    streamProbeFailed = true;
    const tail = singleLine(String(e.stderr || e.message)).slice(-200);
    out(`[mem] stream compile FAILED rc=${e.status ?? "none"} ${tail}`);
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
let bytes = null, wasmModule = null;
if (moduleProbe) {
  // Stream/Response construction is harness work too: a sync
  // throw here (missing/throwing Response, unreadable path)
  // used to escape as a bare stack with exit 1, indistinguishable
  // from the guest exiting nonzero (red probe 2026-12-31).
  const resp = stageSync("compile-streaming", () => {
    const stream = fs.createReadStream(path.join(dir, "ococ.wasm"));
    return new Response(stream, { headers: { "Content-Type": "application/wasm" } });
  });
  wasmModule = await runStage("compile-streaming",
    () => WebAssembly.compileStreaming(resp)).catch(harnessFail);
  out(`[mem] wasm module compiled streaming (no whole-file Buffer)`);
  snap("after compileStreaming");
} else {
  bytes = stageSync("input-read",
    () => fs.readFileSync(path.join(dir, "ococ.wasm")));
  out(`[mem] wasm file ${(bytes.length/1048576).toFixed(1)}MiB`);
  snap("after readFile");
}
let api = null;
const env = { HOME: "/", TERM: "xterm" };
if (gcMaxKb !== null) env.OCAML_SA_GC_MAX_KB = gcMaxKb;
if (gcHeapKb !== null) env.OCAML_SA_GC_HEAP_KB = gcHeapKb;
out(`[mem] guest env GC_MAX_KB=${env.OCAML_SA_GC_MAX_KB ?? "(profile default)"} GC_HEAP_KB=${env.OCAML_SA_GC_HEAP_KB ?? "(default)"}`);
// Every guest line is prefixed, partial lines buffered: guest
// text must never begin a log line and forge [result]/[mem].
const guestOut = createLinePrefixer("[guest] ",
  (s) => process.stdout.write(s));
const guestErr = createLinePrefixer("[guest-err] ",
  (s) => process.stderr.write(s));
// The factory call itself is a harness stage: its raw throw
// used to reach harnessFail unwrapped, unnamed by any stage.
const host = stageSync("host", () => checkHost(makeOcamlSaHost(() => api, {
  argv: ["ococ", ...guestArgs], env,
  writeOut: (s) => guestOut.write(s),
  writeErr: (s) => guestErr.write(s),
})));
const t0 = Date.now();
api = await runStage("instantiate",
  () => glue.instantiateSaWasm(moduleProbe ? wasmModule : bytes, host, capabilities))
  .catch(harnessFail);
// Captured once (checkApi): run the validated main, never
// re-read api.instance.exports.main at call time.
const apiCap = stageSync("api", () => checkApi(api));
out(`[mem] instantiate ${Date.now()-t0}ms linear=${(apiCap.buffer.byteLength/1048576).toFixed(2)}MiB`);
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
let exitCode = null, mainRc, mainReturned = false;
try {
  mainRc = apiCap.main();
  mainReturned = true;
} catch (e) {
  // glue wraps host throw: "sa extern sys_exit threw: exit 0",
  // exitCode property lost in wrapping; parse it back. A throw
  // with no exit code stays null and fails the run below. A
  // malformed exitCode property is a harness failure (exit 2),
  // not a guest exit: parseThrownExit refuses it by name.
  exitCode = stageSync("main", () => parseThrownExit(e));
  out(`[mem] main threw ${thrownMessage(e)} exitCode=${exitCode} ms=${Date.now()-t0}`);
}
// Post-main accounting is harness work: a malformed main return,
// a memory shape that broke during main, or an unformattable
// result must exit 2 naming the stage with no [result] line --
// a bare stack here exits 1, indistinguishable from the guest
// exiting nonzero, and the workflow greps a missing [result]
// into readings.env as silence (entry.test.mjs pins this).
stageSync("guest-out", () => { guestOut.flush(); guestErr.flush(); });
if (mainReturned) {
  exitCode = stageSync("main", () => parseMainRc(mainRc));
  out(`[mem] main rc=${mainRc} ms=${Date.now()-t0}`);
}
const buf = stageSync("after-main", () => linearBytes(api, "after-main"));
out(`[mem] linear after=${(buf.length/1048576).toFixed(2)}MiB grows=${grows}`);
snap("after main");
const nzPages = stageSync("account", () => countNonzeroPages(buf));
out(`[mem] nonzero pages=${nzPages} (${(nzPages*65536/1048576).toFixed(2)}MiB) of ${buf.length/65536}`);
const mEnd = process.memoryUsage();
out(stageSync("result", () => formatResultLine({
  guestArgs, inputMode: moduleProbe ? "module" : "bytes", exit: exitCode,
  linearMiB: buf.length / 1048576, nonzeroMiB: nzPages * 65536 / 1048576,
  nodeMaxRssMiB: maxRssMiB(process.resourceUsage(), process.platform),
  rssAfterReleaseMiB, rssAfterMainMiB: mEnd.rss / 1048576,
  heapUsedMiB: mEnd.heapUsed / 1048576, externalMiB: mEnd.external / 1048576,
  arrayBuffersMiB: mEnd.arrayBuffers / 1048576, wallMs: Date.now() - t0,
})));
if (exitCode !== 0) process.exit(1);
if (streamProbeFailed) {
  out("[mem] stream probe FAILED above; requested measurement missing");
  process.exit(1);
}
