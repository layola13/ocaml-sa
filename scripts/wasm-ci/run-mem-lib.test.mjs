// run-mem-lib boundary: mode switches, guest GC knobs, argv,
// glue/host/api shapes, exit parsing, page accounting and the
// [result] evidence line all refuse loudly instead of silently
// measuring the wrong thing. Run: node run-mem-lib.test.mjs
import {
  parseFlagEnv, parseKbEnv, MAX_GC_KB, parseRunMemArgs,
  parseStreamProbeArgs, assertRegularFile, checkGlueModule,
  checkHostModule, checkHost, checkApi, linearBytes,
  countNonzeroPages, parseMainRc, parseThrownExit, thrownMessage,
  formatResultLine, DEFAULT_CAPABILITIES, singleLine, stageError,
  runStage, runStageSync, maxRssMiB, createLinePrefixer,
  checkStreamProbeOutput,
} from "./run-mem-lib.mjs";

let n = 0;
const ok = (cond, name) => { n++; if (!cond) throw new Error("FAIL " + name); };
const throwsCi = (fn, stage, name) => {
  let err = null;
  try { fn(); } catch (e) { err = e; }
  ok(err && err.code === "SA_WASM_CI" && err.stage === stage,
    name + " (got " + (err && err.message) + ")");
};

// Mode switches: =0 is off (the old truthiness bug), junk refuses.
ok(parseFlagEnv({}, "STREAM_PROBE") === false, "unset flag off");
ok(parseFlagEnv({ STREAM_PROBE: "0" }, "STREAM_PROBE") === false, "=0 off, not truthy");
ok(parseFlagEnv({ STREAM_PROBE: "1" }, "STREAM_PROBE") === true, "=1 on");
for (const v of ["true", "yes", "", " 1", "2", "-1"])
  throwsCi(() => parseFlagEnv({ MODULE_PROBE: v }, "MODULE_PROBE"), "env",
    "flag " + JSON.stringify(v) + " refuses");
throwsCi(() => parseFlagEnv(null, "X"), "env", "null env refuses");

// GC knobs: decimal KiB only, bounded, normalized.
ok(parseKbEnv({}, "GC_MAX_KB") === null, "unset knob null");
ok(parseKbEnv({ GC_MAX_KB: "16384" }, "GC_MAX_KB") === "16384", "knob passes");
ok(parseKbEnv({ GC_MAX_KB: "016384" }, "GC_MAX_KB") === "16384", "knob normalized");
ok(parseKbEnv({ GC_MAX_KB: String(MAX_GC_KB) }, "GC_MAX_KB") === String(MAX_GC_KB),
  "knob at cap passes");
for (const v of ["0", "-1", "1.5", " 16384", "16384 ", "16k", "1e6", "", "0x4000",
                 String(MAX_GC_KB + 1), "99999999999999999999"])
  throwsCi(() => parseKbEnv({ GC_HEAP_KB: v }, "GC_HEAP_KB"), "env",
    "knob " + JSON.stringify(v) + " refuses");

// argv shapes.
const a = parseRunMemArgs(["/tmp/b", "--version"]);
ok(a.dir === "/tmp/b" && a.guestArgs.length === 1, "run-mem args parse");
ok(parseRunMemArgs(["b", "serve", "--port", "0"]).guestArgs.length === 3,
  "multi guest args parse");
throwsCi(() => parseRunMemArgs([]), "args", "no args refuses");
throwsCi(() => parseRunMemArgs(["/tmp/b"]), "args", "no guest arg refuses");
throwsCi(() => parseRunMemArgs(["", "--version"]), "args", "empty dir refuses");
throwsCi(() => parseRunMemArgs(["b", ""]), "args", "empty guest arg refuses");
throwsCi(() => parseRunMemArgs(["b", "--ver\nsion"]), "args", "newline guest arg refuses");
throwsCi(() => parseRunMemArgs(["b", "--version\u2028x"]), "args",
  "U+2028 guest arg refuses (Python splitlines boundary)");
throwsCi(() => parseRunMemArgs(["b", "x inputMode=module"]), "args",
  "result-separator guest arg refuses");
throwsCi(() => parseRunMemArgs(["b", "--version", "inputMode=bytes"]), "args",
  "bare inputMode token guest arg refuses");
throwsCi(() => parseRunMemArgs(["b", "--x", "exit=0"]), "args",
  "bare exit token guest arg refuses");
ok(parseStreamProbeArgs(["x.wasm"]).file === "x.wasm", "stream-probe arg parses");
throwsCi(() => parseStreamProbeArgs([]), "args", "stream-probe no file refuses");
throwsCi(() => parseStreamProbeArgs(["a.wasm", "b.wasm"]), "args",
  "stream-probe extra arg refuses instead of ignored");

// Input files via injected stat.
const statOk = () => ({ isFile: () => true, size: 42 });
ok(assertRegularFile(statOk, "ococ.wasm", "wasm") === 42, "regular file size");
throwsCi(() => assertRegularFile(() => { throw new Error("ENOENT"); }, "x", "wasm"),
  "input", "missing file refuses naming label");
throwsCi(() => assertRegularFile(() => ({ isFile: () => false, size: 1 }), "x", "glue"),
  "input", "directory refuses");
throwsCi(() => assertRegularFile(() => ({ isFile: () => true, size: 0 }), "x", "glue"),
  "input", "empty file refuses");

// Glue/host shapes.
const caps = checkGlueModule({ instantiateSaWasm: () => {} });
ok(JSON.stringify(caps) === JSON.stringify(DEFAULT_CAPABILITIES),
  "absent caps use defaults");
ok(checkGlueModule({ instantiateSaWasm: () => {}, requiredCapabilities: ["cap_fs"] })
  .length === 1, "declared caps pass");
ok(Object.isFrozen(DEFAULT_CAPABILITIES), "DEFAULT_CAPABILITIES frozen");
let capsThrew = false;
try { DEFAULT_CAPABILITIES.push("cap_evil"); } catch { capsThrew = true; }
ok(capsThrew, "pushing a capability onto the defaults throws");
ok(JSON.stringify(checkGlueModule({ instantiateSaWasm: () => {} }))
  === JSON.stringify(["cap_fs", "cap_net", "cap_host"]),
  "default caps unchanged after mutation attempt");
throwsCi(() => checkGlueModule({}), "glue", "glue without instantiate refuses");
throwsCi(() => checkGlueModule(null), "glue", "null glue refuses");
throwsCi(() => checkGlueModule({ instantiateSaWasm: () => {}, requiredCapabilities: [] }),
  "glue", "empty caps refuse, no silent defaults");
throwsCi(() => checkGlueModule({ instantiateSaWasm: () => {}, requiredCapabilities: "cap_fs" }),
  "glue", "string caps refuse");
throwsCi(() => checkGlueModule({ instantiateSaWasm: () => {},
  requiredCapabilities: ["cap_fs", "cap_fs"] }), "glue", "duplicate caps refuse");
ok(typeof checkHostModule({ makeOcamlSaHost: () => ({}) }) === "function",
  "host module passes");
throwsCi(() => checkHostModule({}), "host", "host module without factory refuses");
// checkHost exact like the browser host-glue copy: values are
// extern functions (_errno numeric when present) and the core
// externs are all there. A string sys_exit, a lone extern, or a
// string _errno used to pass and fail unnamed inside glue.
const coreHost = () => ({
  sys_exit: () => {}, sa_io_write_all: () => {}, sa_env_get: () => {},
  sys_argc: () => {}, sys_argv: () => {}, mmap: () => {},
  sa_last_errno: () => {}, sa_fd_write: () => {},
  sa_time_sleep_ns: () => {},
});
ok(checkHost(coreHost()).sys_exit !== undefined, "host table passes");
ok(checkHost({ ...coreHost(), _errno: 9 })._errno === 9,
  "numeric _errno passes");
throwsCi(() => checkHost({ ...coreHost(), sys_exit: "yes" }), "host",
  "non-function extern refuses");
throwsCi(() => checkHost({ ...coreHost(), extra_junk: 1 }), "host",
  "non-function extra entry refuses");
throwsCi(() => checkHost({ sys_exit: () => {} }), "host",
  "missing core externs refuse");
throwsCi(() => checkHost({ ...coreHost(), _errno: "9" }), "host",
  "string _errno refuses");
throwsCi(() => checkHost({}), "host", "empty host table refuses");
throwsCi(() => checkHost(null), "host", "null host refuses");

// api / linear memory.
const mem = new WebAssembly.Memory({ initial: 2 });
const api = { instance: { exports: { memory: mem, main: () => 0 } } };
ok(checkApi(api).main() === 0, "api passes");
ok(linearBytes(api).length === 131072, "linear bytes length");
throwsCi(() => checkApi({}), "api", "api without instance refuses");
throwsCi(() => checkApi({ instance: { exports: { main: () => 0 } } }), "api",
  "api without memory refuses");
throwsCi(() => checkApi({ instance: { exports: { memory: mem } } }), "api",
  "api without main refuses");
throwsCi(() => linearBytes({ instance: { exports: {
  memory: { buffer: new ArrayBuffer(1000) }, main: () => 0 } } }), "api",
  "non-page-multiple linear refuses");
// Captured once (wasm-ci-entry-sync-throw-funnel): a main getter
// handing the validator () => 0 and a later reader () => 3 must
// not change which function runs; checkApi captures the value.
{
  let accesses = 0;
  const exports = { memory: mem };
  Object.defineProperty(exports, "main", {
    get() { accesses++; return accesses === 1 ? () => 0 : () => 3; } });
  const cap = checkApi({ instance: { exports } });
  ok(cap.main() === 0 && accesses === 1,
    "checkApi captures main once, got accesses=" + accesses);
  const bad = {};
  Object.defineProperty(bad, "instance", {
    get() { throw new Error("instance getter boom"); } });
  throwsCi(() => checkApi(bad), "api",
    "throwing instance getter refuses coded, not raw");
  let bufAccesses = 0;
  const memory = {};
  Object.defineProperty(memory, "buffer", {
    get() { bufAccesses++;
      if (bufAccesses > 1) throw new Error("buffer getter boom");
      return new ArrayBuffer(65536); } });
  const cap2 = checkApi({ instance: { exports:
    { memory, main: () => 0 } } });
  ok(cap2.buffer.byteLength === 65536 && bufAccesses === 1,
    "checkApi captures buffer once, got accesses=" + bufAccesses);
}

// Nonzero pages: exact count, tail byte counts, junk refuses.
const buf = new Uint8Array(3 * 65536);
ok(countNonzeroPages(buf) === 0, "zero buffer 0 pages");
buf[0] = 1; buf[65536 + 65535] = 1; buf[2 * 65536 + 8] = 1;
ok(countNonzeroPages(buf) === 3, "three touched pages counted");
buf.fill(0); buf[65536] = 1;
ok(countNonzeroPages(buf) === 1, "one touched page counted");
throwsCi(() => countNonzeroPages(new Uint8Array(100)), "account",
  "short buffer refuses");
throwsCi(() => countNonzeroPages([0, 1]), "account", "plain array refuses");

// Exit parsing.
ok(parseMainRc(0) === 0 && parseMainRc(3n) === 3 && parseMainRc(-1) === -1,
  "main rc parses");
throwsCi(() => parseMainRc("0"), "main", "string rc refuses, no NaN line");
throwsCi(() => parseMainRc(undefined), "main", "undefined rc refuses");
throwsCi(() => parseMainRc(1.5), "main", "fractional rc refuses");
throwsCi(() => parseMainRc(2n ** 40n), "main", "huge BigInt rc refuses");
ok(parseThrownExit(Object.assign(new Error("x"), { exitCode: 0 })) === 0,
  "exitCode property parses");
ok(parseThrownExit(new Error("sa extern sys_exit threw: exit 0")) === 0,
  "wrapped exit message parses");
ok(parseThrownExit(new Error("exit -2")) === -2, "negative wrapped exit parses");
ok(parseThrownExit(new Error("boom")) === null, "no exit code is null, not 0");
ok(parseThrownExit("string throw") === null, "string throw is null");
throwsCi(() => parseThrownExit(Object.assign(new Error("x"), { exitCode: "0" })),
  "main", "string exitCode refuses");
ok(thrownMessage(new Error("boom")) === "boom", "error message kept");
ok(thrownMessage(undefined) === "undefined", "undefined throw named");

// [result] line: exact shape readings-account.py parses.
const line = formatResultLine({
  guestArgs: ["--version"], inputMode: "module", exit: 0,
  // nonzeroMiB raw is nzPages * 0.0625 (14.125); the line's
  // toFixed(2) rendering is what reads 14.13.
  linearMiB: 54.75, nonzeroMiB: 14.125, nodeMaxRssMiB: 416.2,
  rssAfterReleaseMiB: 320.2, rssAfterMainMiB: 330.0, heapUsedMiB: 20.0,
  externalMiB: 60.0, arrayBuffersMiB: 55.0, wallMs: 1608,
});
ok(line === "[result] guest=--version inputMode=module exit=0 linearMiB=54.75 " +
  "nonzeroMiB=14.13 nodeMaxRssMiB=416.2 rssAfterReleaseMiB=320.2 " +
  "rssAfterMainMiB=330.0 heapUsedMiB=20.0 externalMiB=60.0 " +
  "arrayBuffersMiB=55.0 wallMs=1608", "result line exact: " + line);
const RESULT_RE = /^\[result\] guest=(.+?) inputMode=(\S+) exit=(\S+) linearMiB=([\d.]+) nonzeroMiB=([\d.]+) nodeMaxRssMiB=([\d.]+) rssAfterReleaseMiB=([\d.]+) rssAfterMainMiB=([\d.]+) heapUsedMiB=([\d.]+) externalMiB=([\d.]+) arrayBuffersMiB=([\d.]+) wallMs=(\d+)$/;
ok(RESULT_RE.test(line), "result line matches accountant regex");
const base = { guestArgs: ["--help"], inputMode: "bytes", exit: null,
  linearMiB: 1, nonzeroMiB: 1, nodeMaxRssMiB: 1, rssAfterReleaseMiB: 1,
  rssAfterMainMiB: 1, heapUsedMiB: 1, externalMiB: 1, arrayBuffersMiB: 1,
  wallMs: 1 };
ok(formatResultLine(base).includes("exit=null"), "null exit renders null");
throwsCi(() => formatResultLine({ ...base, linearMiB: NaN }), "result",
  "NaN reading refuses");
throwsCi(() => formatResultLine({ ...base, nodeMaxRssMiB: Infinity }), "result",
  "Infinity reading refuses");
throwsCi(() => formatResultLine({ ...base, heapUsedMiB: -1 }), "result",
  "negative reading refuses");
throwsCi(() => formatResultLine({ ...base, inputMode: "stream" }), "result",
  "unknown inputMode refuses");
throwsCi(() => formatResultLine({ ...base, wallMs: 1.5 }), "result",
  "fractional wallMs refuses");
throwsCi(() => formatResultLine({ ...base, exit: "0" }), "result",
  "string exit refuses");
throwsCi(() => formatResultLine({ ...base, linearMiB: 1e21 }), "result",
  "exponent-notation-scale reading refuses");
throwsCi(() => formatResultLine({ ...base, wallMs: 8 * 24 * 3600 * 1000 }),
  "result", "wallMs beyond producer bound refuses");
// Impossible zero readings refuse (browser gate/worker-run already
// do): linear memory is at least one page, a running Node process
// has nonzero RSS/heap. nonzero/external/arrayBuffers may be 0.
for (const k of ["linearMiB", "nodeMaxRssMiB", "rssAfterReleaseMiB",
                 "rssAfterMainMiB", "heapUsedMiB"])
  throwsCi(() => formatResultLine({ ...base, [k]: 0 }), "result",
    "zero " + k + " refuses");
ok(formatResultLine({ ...base, nonzeroMiB: 0, externalMiB: 0,
  arrayBuffersMiB: 0 }).includes("nonzeroMiB=0.00"),
  "legitimate zero readings still pass");
// Printed zero: a positive live reading under half the last
// printed digit prints 0.0, which the accountant refuses as a
// zero reading; the producer refuses it first. A reading that
// prints 0.1 passes, and sub-digit external still prints its
// legitimate 0.0.
throwsCi(() => formatResultLine({ ...base, heapUsedMiB: 0.04 }),
  "result", "heapUsedMiB printing zero refuses");
throwsCi(() => formatResultLine({ ...base, nodeMaxRssMiB: 0.04,
  rssAfterReleaseMiB: 0.03, rssAfterMainMiB: 0.03 }),
  "result", "nodeMaxRssMiB printing zero refuses");
throwsCi(() => formatResultLine({ ...base, rssAfterReleaseMiB: 0.04 }),
  "result", "rssAfterReleaseMiB printing zero refuses");
ok(formatResultLine({ ...base, heapUsedMiB: 0.06, externalMiB: 0.04,
  arrayBuffersMiB: 0 }).includes("heapUsedMiB=0.1"),
  "smallest printing-positive reading still passes");
// Whole pages, as on the browser side: fractional-page or sub-page
// linear, fractional-page nonzero, and nonzero larger than linear
// itself are impossible accounts.
throwsCi(() => formatResultLine({ ...base, linearMiB: 54.76,
  nonzeroMiB: 14.125 }), "result", "fractional-page linearMiB refuses");
throwsCi(() => formatResultLine({ ...base, linearMiB: 0.03,
  nonzeroMiB: 0 }), "result", "sub-page linearMiB refuses");
throwsCi(() => formatResultLine({ ...base, linearMiB: 54.75,
  nonzeroMiB: 14.13 }), "result", "fractional-page nonzeroMiB refuses");
throwsCi(() => formatResultLine({ ...base, linearMiB: 54.75,
  nonzeroMiB: 60 }), "result", "nonzeroMiB above linearMiB refuses");
ok(formatResultLine({ ...base, linearMiB: 0.0625, nonzeroMiB: 0.0625 })
  .includes("linearMiB=0.06"), "one whole page still passes");
// Peak order: a current RSS above the process peak, or
// arrayBuffers above its external superset, is impossible.
throwsCi(() => formatResultLine({ ...base, nodeMaxRssMiB: 416.2,
  rssAfterReleaseMiB: 500, rssAfterMainMiB: 330 }), "result",
  "rssAfterReleaseMiB above peak refuses");
throwsCi(() => formatResultLine({ ...base, nodeMaxRssMiB: 416.2,
  rssAfterReleaseMiB: 320.2, rssAfterMainMiB: 500 }), "result",
  "rssAfterMainMiB above peak refuses");
throwsCi(() => formatResultLine({ ...base, externalMiB: 60,
  arrayBuffersMiB: 70 }), "result",
  "arrayBuffersMiB above externalMiB refuses");

// Body boundary: forged evidence lines, stage naming, maxRSS
// units, guest prefixing, stream-probe child output.
ok(singleLine("a\n[result] guest=x\rb") === "a [result] guest=x b",
  "singleLine breaks forged lines");
ok(thrownMessage(new Error("boom\n[result] guest=--version")) ===
  "boom [result] guest=--version", "thrown message single-lined");
// Python splitlines() also breaks on U+0085/U+2028/U+2029: those
// boundaries must not survive single-lining, or the accountant
// reads the text after them as a fresh unprefixed evidence line.
ok(singleLine("a\u0085b\u2028[result] guest=x\u2029c") ===
  "a b [result] guest=x c", "singleLine breaks unicode line boundaries");
ok(thrownMessage(new Error("boom\u2028[result] guest=--version")) ===
  "boom [result] guest=--version", "thrown U+2028 single-lined");
{
  let err = null;
  try { parseFlagEnv({ STREAM_PROBE: "1\u2028[result] guest=x" }, "STREAM_PROBE"); }
  catch (e) { err = e; }
  ok(err && !/[\u0085\u2028\u2029]/.test(err.message),
    "ciFail message carries no unicode line boundary");
}
ok(stageError("instantiate", new Error("bad\nline")).message ===
  "SA_WASM_CI instantiate: bad line", "stage error names stage, one line");
const ciErr = stageError("glue", Object.assign(new Error("x"),
  { code: "SA_WASM_CI", stage: "glue" }));
ok(ciErr.stage === "glue", "already-staged error passes through");
throwsCi(() => runStageSync("input-read", () => { throw new Error("EIO"); }),
  "input-read", "sync stage wraps failure");
ok(runStageSync("x", () => 7) === 7, "sync stage passes value");
let asyncErr = null;
try { await runStage("compile-streaming", async () => { throw new Error("no"); }); }
catch (e) { asyncErr = e; }
ok(asyncErr && asyncErr.stage === "compile-streaming", "async stage wraps failure");
ok(await runStage("x", async () => 9) === 9, "async stage passes value");

// Thrown-value funnel (wasm-ci-thrown-message-funnel): reading
// message/exitCode/code off a thrown value can itself throw, and
// String() throws on a null-prototype object -- both used to
// escape raw with no SA_WASM_CI code, masking the failure being
// classified; a 5000-char message entered the log unbounded.
const getterThrow = (prop, extra = {}) => {
  const o = { ...extra };
  Object.defineProperty(o, prop, { get() { throw new Error("getter boom"); } });
  return o;
};
ok(thrownMessage(getterThrow("message")) === "[object Object]",
  "throwing message getter does not escape thrownMessage");
ok(thrownMessage(Object.create(null)) === "(unreadable object throw)",
  "null-prototype throw named, String() escape closed");
ok(thrownMessage({ toString() { throw new Error("ts boom"); } }) ===
  "(unreadable object throw)", "throwing toString does not escape");
ok(thrownMessage(Symbol("x")) === "Symbol(x)", "symbol throw named");
ok(thrownMessage(new Error("x".repeat(5000))).length === 525 &&
  thrownMessage(new Error("x".repeat(5000))).includes("[truncated 5000 chars]"),
  "huge thrown message bounded with truncation note");
throwsCi(() => parseThrownExit(getterThrow("exitCode")), "main",
  "throwing exitCode getter refuses by name");
throwsCi(() => parseThrownExit(getterThrow("message")), "main",
  "throwing message getter refuses by name in exit parse");
ok(parseThrownExit(getterThrow("message", { exitCode: 0 })) === 0,
  "exitCode wins without touching a throwing message getter");
ok(stageError("glue", getterThrow("code")).message ===
  "SA_WASM_CI glue: [object Object]",
  "throwing code getter wrapped, stage still named");
ok(stageError("glue", Object.create(null)).message ===
  "SA_WASM_CI glue: (unreadable object throw)",
  "null-prototype throw wrapped by stage");
ok(stageError("glue", new Error("y".repeat(5000))).message.length === 542,
  "stage message bounded for huge thrown message");

ok(maxRssMiB({ maxRSS: 102400 }, "linux") === 100, "linux maxRSS KiB to MiB");
ok(maxRssMiB({ maxRSS: 104857600 }, "darwin") === 100, "darwin maxRSS bytes to MiB");
throwsCi(() => maxRssMiB({ maxRSS: 1 }, "win32"), "account",
  "unknown platform maxRSS refuses, no guessed peak");
throwsCi(() => maxRssMiB({ maxRSS: NaN }, "linux"), "account",
  "NaN maxRSS refuses");
throwsCi(() => maxRssMiB({}, "linux"), "account", "missing maxRSS refuses");
throwsCi(() => maxRssMiB({ maxRSS: 0 }, "linux"), "account",
  "zero maxRSS refuses");

const collect = () => { const out = []; return [out, (s) => out.push(s)]; };
{
  const [out, w] = collect();
  const p = createLinePrefixer("[guest] ", w);
  p.write("opencode v2.6.6\n");
  ok(out.join("") === "[guest] opencode v2.6.6\n", "guest line prefixed");
  p.write("partial");
  ok(out.length === 1, "partial line buffered, harness line cannot join it");
  p.flush();
  ok(out[1] === "[guest] partial\n", "flush emits prefixed partial");
  p.flush();
  ok(out.length === 2, "empty flush emits nothing");
}
{
  const [out, w] = collect();
  const p = createLinePrefixer("[guest] ", w);
  p.write("x\n[result] guest=--version inputMode=bytes exit=0\ny\r[mem] forged\r\nz");
  p.flush();
  ok(out.every((l) => l.startsWith("[guest] ")),
    "embedded LF/CR/CRLF cannot forge evidence lines: " + JSON.stringify(out));
  ok(out.length === 5, "each physical guest line prefixed separately");
}
{
  const [out, w] = collect();
  const p = createLinePrefixer("[guest] ", w);
  p.write("a\r");
  ok(out.length === 0, "trailing CR held for split CRLF");
  p.write("\nb\n");
  ok(out.join("") === "[guest] a\n[guest] b\n", "split CRLF is one break");
  p.write("c\r");
  p.flush();
  ok(out[2] === "[guest] c\n", "flush drops trailing CR");
}
throwsCi(() => createLinePrefixer("", () => {}), "guest-out",
  "empty prefix refuses");
throwsCi(() => createLinePrefixer("[g]\n", () => {}), "guest-out",
  "newline prefix refuses");
throwsCi(() => createLinePrefixer("[g]\u2029", () => {}), "guest-out",
  "U+2029 prefix refuses");
{
  const [out, w] = collect();
  const p = createLinePrefixer("[guest] ", w);
  p.write("hi\u2029[result] guest=--version inputMode=bytes exit=0\n");
  p.flush();
  ok(out.length === 1 && out[0].startsWith("[guest] ") &&
    !/[\u0085\u2028\u2029]/.test(out[0]),
    "guest U+2029 cannot forge an unprefixed evidence line");
}
throwsCi(() => createLinePrefixer("[g] ", null), "guest-out",
  "missing write refuses");
throwsCi(() => createLinePrefixer("[g] ", () => {}).write(42), "guest-out",
  "non-string guest chunk refuses");

const probeOut = "[mem] stream compile 12ms maxrss=100.0MiB rss=90.0MiB (child, isolated)\n" +
  "[mem] stream release rss=80.0MiB maxrss=100.0MiB (child, isolated)\n";
ok(checkStreamProbeOutput(probeOut).length === 2, "stream child output passes");
throwsCi(() => checkStreamProbeOutput(""), "stream-probe",
  "empty child output refuses");
throwsCi(() => checkStreamProbeOutput(probeOut.split("\n")[0]), "stream-probe",
  "missing release line refuses");
throwsCi(() => checkStreamProbeOutput(probeOut + "[result] guest=x\n"),
  "stream-probe", "extra forged line in child output refuses");
throwsCi(() => checkStreamProbeOutput("hello\nworld\n"), "stream-probe",
  "junk child output refuses");
throwsCi(() => checkStreamProbeOutput(
  "[mem] stream compile 5ms maxrss=1.2.3MiB rss=.MiB (child, isolated)\n" +
  "[mem] stream release rss=1.0MiB maxrss=2.0MiB (child, isolated)"),
  "stream-probe", "malformed decimal child reading refuses");
throwsCi(() => checkStreamProbeOutput(
  "[mem] stream compile 5ms maxrss=0.0MiB rss=0.0MiB (child, isolated)\n" +
  "[mem] stream release rss=0.0MiB maxrss=0.0MiB (child, isolated)"),
  "stream-probe", "zero child maxrss/rss refuses");
// Producer shape: the child prints toFixed(1) readings and the
// accountant only parses that shape, so integer or extra-decimal
// child readings refuse here instead of passing this gate and
// failing accounting.
throwsCi(() => checkStreamProbeOutput(
  probeOut.replace("maxrss=100.0MiB", "maxrss=100MiB")),
  "stream-probe", "integer child maxrss refuses");
throwsCi(() => checkStreamProbeOutput(
  probeOut.replace("rss=90.0MiB", "rss=90.555MiB")),
  "stream-probe", "three-decimal child rss refuses");
throwsCi(() => checkStreamProbeOutput(
  probeOut.replace("release rss=80.0MiB", "release rss=80MiB")),
  "stream-probe", "integer child release rss refuses");
throwsCi(() => checkStreamProbeOutput(
  "[mem] stream compile 5ms maxrss=" + "9".repeat(400) +
  "MiB rss=1.0MiB (child, isolated)\n" +
  "[mem] stream release rss=1.0MiB maxrss=2.0MiB (child, isolated)"),
  "stream-probe", "non-finite-scale child reading refuses");
// Peak order: current rss above its line's maxrss, or a release
// peak below the compile peak, cannot come from a real child.
throwsCi(() => checkStreamProbeOutput(
  "[mem] stream compile 5ms maxrss=416.2MiB rss=500.0MiB (child, isolated)\n" +
  "[mem] stream release rss=320.2MiB maxrss=416.2MiB (child, isolated)"),
  "stream-probe", "compile rss above maxrss refuses");
throwsCi(() => checkStreamProbeOutput(
  "[mem] stream compile 5ms maxrss=416.2MiB rss=400.0MiB (child, isolated)\n" +
  "[mem] stream release rss=500.0MiB maxrss=416.2MiB (child, isolated)"),
  "stream-probe", "release rss above maxrss refuses");
throwsCi(() => checkStreamProbeOutput(
  "[mem] stream compile 5ms maxrss=416.2MiB rss=400.0MiB (child, isolated)\n" +
  "[mem] stream release rss=320.2MiB maxrss=300.0MiB (child, isolated)"),
  "stream-probe", "release maxrss below compile maxrss refuses");


// Array shapes refuse everywhere: typeof [] is "object", so an
// array carrying the right fields used to pass as env, glue/host
// module, host table, api/instance/exports/memory, result fields,
// resourceUsage, stat, or a thrown exitCode (red probe 2026-12-31:
// all 13 accepted). Good shapes above are unchanged.
const arr = (props) => Object.assign([], props);
throwsCi(() => parseFlagEnv(arr({ STREAM_PROBE: "1" }), "STREAM_PROBE"),
  "env", "array env refuses (flag)");
throwsCi(() => parseKbEnv(arr({ GC_MAX_KB: "1024" }), "GC_MAX_KB"),
  "env", "array env refuses (knob)");
throwsCi(() => checkGlueModule(arr({ instantiateSaWasm: () => {} })),
  "glue", "array glue module refuses");
throwsCi(() => checkHostModule(arr({ makeOcamlSaHost: () => ({}) })),
  "host", "array host module refuses");
throwsCi(() => checkHost(arr({ sys_exit: () => {} })),
  "host", "array host table refuses");
throwsCi(() => checkApi(arr(api)), "api", "array api refuses");
throwsCi(() => checkApi({ instance: arr(api.instance) }), "api",
  "array instance refuses");
throwsCi(() => checkApi({ instance: { exports: arr(api.instance.exports) } }),
  "api", "array exports refuses");
throwsCi(() => checkApi({ instance: { exports: {
  memory: arr({ buffer: new ArrayBuffer(65536) }), main: () => 0 } } }),
  "api", "array memory refuses");
throwsCi(() => formatResultLine(arr(base)), "result",
  "array result fields refuse");
throwsCi(() => maxRssMiB(arr({ maxRSS: 1024 }), "linux"), "account",
  "array resourceUsage refuses");
ok(parseThrownExit(arr({ exitCode: 0 })) === null,
  "array thrown exitCode is null, not exit 0");
throwsCi(() => assertRegularFile(
  () => arr({ isFile: () => true, size: 10 }), "x", "wasm"),
  "input", "array stat refuses");
ok(stageError("glue", arr({ code: "SA_WASM_CI", stage: "glue" })).stage === "glue"
  && stageError("glue", arr({ code: "SA_WASM_CI", stage: "glue" })) !== undefined
  && stageError("x", arr({ code: "SA_WASM_CI", stage: "glue" })).stage === "x",
  "array staged-error shape does not pass through unwrapped");


// Refuse-value format funnel (wasm-ci-refuse-value-format-
// funnel): refusal messages used to format the refused env
// value, guest arg and host._errno with bare JSON.stringify
// (the KiB range refusal bare-concatenated), so a BigInt,
// circular or throwing-toJSON value escaped raw with no
// SA_WASM_CI code, a Symbol read as undefined, and a huge
// value entered unbounded. Every shape must refuse coded,
// named and bounded now.
{
  const circ = {}; circ.self = circ;
  const badJson = { toJSON() { throw new Error("toJSON boom"); } };
  const huge = "x".repeat(5000);
  const grab = (fn) => { try { fn(); } catch (e) { return e; } return null; };
  const coded = (e, stage) => !!e && e.code === "SA_WASM_CI" &&
    e.stage === stage;
  let e;
  e = grab(() => parseFlagEnv({ F: 10n }, "F"));
  ok(coded(e, "env") && e.message.includes("F=10n"), "flag BigInt coded+named");
  e = grab(() => parseFlagEnv({ F: circ }, "F"));
  ok(coded(e, "env"), "flag circular coded");
  e = grab(() => parseFlagEnv({ F: badJson }, "F"));
  ok(coded(e, "env"), "flag throwing toJSON coded");
  e = grab(() => parseFlagEnv({ F: Symbol("s") }, "F"));
  ok(coded(e, "env") && e.message.includes("symbol") &&
    !e.message.includes("undefined"), "flag Symbol named");
  e = grab(() => parseFlagEnv({ F: huge }, "F"));
  ok(coded(e, "env") && e.message.length < 700, "flag huge bounded");
  e = grab(() => parseFlagEnv({ F: "a\u2028b" }, "F"));
  ok(coded(e, "env") && !e.message.includes("\u2028") &&
    e.message.includes("\\u2028"), "flag U+2028 escaped");
  e = grab(() => parseKbEnv({ K: 10n }, "K"));
  ok(coded(e, "env") && e.message.includes("K=10n"), "kb BigInt coded+named");
  e = grab(() => parseKbEnv({ K: circ }, "K"));
  ok(coded(e, "env"), "kb circular coded");
  e = grab(() => parseKbEnv({ K: Symbol("s") }, "K"));
  ok(coded(e, "env") && e.message.includes("symbol"), "kb Symbol named");
  e = grab(() => parseKbEnv({ K: "9".repeat(5000) }, "K"));
  ok(coded(e, "env") && e.message.length < 700, "kb huge digits bounded");
  e = grab(() => parseRunMemArgs(["dir", huge + "\u0001"]));
  ok(coded(e, "args") && e.message.length < 700, "guest arg huge bounded");
  e = grab(() => checkHost({ _errno: 10n, sys_exit() {} }));
  ok(coded(e, "host") && e.message.includes("got 10n"), "errno BigInt coded+named");
  e = grab(() => checkHost({ _errno: circ, sys_exit() {} }));
  ok(coded(e, "host"), "errno circular coded");
  e = grab(() => checkHost({ _errno: badJson, sys_exit() {} }));
  ok(coded(e, "host"), "errno throwing toJSON coded");
  e = grab(() => checkHost({ _errno: Symbol("s"), sys_exit() {} }));
  ok(coded(e, "host") && e.message.includes("symbol") &&
    !e.message.includes("undefined"), "errno Symbol named");
  e = grab(() => checkHost({ _errno: huge, sys_exit() {} }));
  ok(coded(e, "host") && e.message.length < 700, "errno huge bounded");
}

// Count pinned: a deleted check must fail loudly, not shrink
// the n/n summary silently (red probe 2026-12-31: entry
// 85 -> 84 still exited 0; the browser tests pin counts
// via README, these three had no pin anywhere).
const EXPECTED_CHECKS = 206;
if (n !== EXPECTED_CHECKS)
  throw new Error("check count " + n + " != EXPECTED_CHECKS "
    + EXPECTED_CHECKS);
console.log("run-mem-lib.test " + n + "/" + n + " PASS");
