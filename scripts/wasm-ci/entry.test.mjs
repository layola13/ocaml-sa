// CI entry wiring (wasm-ci-entry-wiring-static, 2026-12-30):
// run-mem.mjs and stream-probe.mjs are the evidence producers the
// probe workflow runs, but only their shared lib was tested --
// the entry bodies themselves (exit-code contract, stream-probe
// child spawn, module-probe branch, workflow invocation shape)
// were pinned by nothing.  A malformed main return used to die
// as a bare stack with exit 1 and no [result] line, indistinguish-
// able from the guest exiting nonzero.  This pins the wiring
// statically and runs both entries end to end against a fake
// glue: guest exit 0/3, wrapped sys_exit throw, plain throw,
// malformed main return and thrown exitCode (harness exit 2,
// named stage, no forged [result]), memory shape breaking after
// main, bad mode env, STREAM_PROBE child and MODULE_PROBE branch.
import fs from "fs";
import os from "os";
import path from "path";
import { spawnSync } from "child_process";
import { fileURLToPath } from "url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(here, "..", "..");
let n = 0;
const ok = (cond, name) => { n++; if (!cond) throw new Error("FAIL " + name); };

const read = (f) => fs.readFileSync(path.join(here, f), "utf8");
const runMem = read("run-mem.mjs");
const streamProbe = read("stream-probe.mjs");
const workflow = fs.readFileSync(
  path.join(root, ".github/workflows/ococ-wasm-v2-probe.yml"), "utf8");

// Every named import from the shared lib exists on the real
// module; default imports are node builtins only.
const lib = await import("./run-mem-lib.mjs");
for (const [src, label] of [[runMem, "run-mem.mjs"],
                            [streamProbe, "stream-probe.mjs"]]) {
  const m = src.match(/import\s*\{([^}]*)\}\s*from\s*"\.\/run-mem-lib\.mjs"/);
  ok(m, label + " imports from run-mem-lib.mjs");
  const names = m[1].split(",").map((s) => s.trim()).filter(Boolean);
  ok(names.length > 0, label + " names its lib imports");
  for (const name of names)
    ok(name in lib && lib[name] !== undefined,
      label + " imports " + name + " and run-mem-lib exports it");
  const defaults = [...src.matchAll(/import\s+([A-Za-z_$][\w$]*)\s+from\s*"([^"]+)"/g)];
  for (const [, , from] of defaults)
    ok(["fs", "path", "child_process", "url"].includes(from),
      label + " default import " + from + " is a node builtin");
  ok(!/import\s*\*/.test(src), label + " has no namespace import");
}

// The env contract run-mem reads is exactly the four knobs the
// workflow and readings-account know about.
const envNames = [...runMem.matchAll(/parse(?:Flag|Kb)Env\(process\.env, "([A-Z_]+)"\)/g)]
  .map((m) => m[1]).sort();
ok(JSON.stringify(envNames) ===
   JSON.stringify(["GC_HEAP_KB", "GC_MAX_KB", "MODULE_PROBE", "STREAM_PROBE"]),
  "run-mem reads exactly the four env knobs, got " + envNames.join(","));

// Workflow invocation shape: four run-mem runs (version/help loop,
// liftoff, module, module+liftoff), each timeout-bounded with the
// stack and gc flags the readings assume; STREAM_PROBE only on
// the loop, MODULE_PROBE env prefix on exactly the two module
// runs (the echo markers are separate lines).
const invocations = workflow.split("\n")
  .filter((l) => l.includes("scripts/wasm-ci/run-mem.mjs"));
ok(invocations.length === 4,
  "workflow runs run-mem exactly 4 times, got " + invocations.length);
const runLines = workflow.split("\n")
  .filter((l) => /timeout 300 node --stack-size=16384 --expose-gc/.test(l));
ok(runLines.length === 4,
  "every run-mem run is timeout 300 node --stack-size --expose-gc, got " +
  runLines.length);
ok((workflow.match(/STREAM_PROBE=1 timeout/g) || []).length === 1,
  "STREAM_PROBE=1 prefixes exactly the version/help loop");
ok((workflow.match(/MODULE_PROBE=1 timeout/g) || []).length === 2,
  "MODULE_PROBE=1 prefixes exactly the two module runs");

// Workflow <-> readings-account shape pin: every KEY= the
// workflow echoes into readings.env is one readings-account
// validates (INT_SCALARS / SHA_SCALARS / TEST_WASM_RC / RUN_*_RC
// / markers), and no validated key is missing from the workflow.
// A renamed or invented key on either side breaks this, not a
// CI round. RUN_${name}_RC expands to version/help in the loop.
const echoKeys = new Set(
  [...workflow.matchAll(/echo "([A-Z][A-Za-z0-9_]*)=/g)].map((m) => m[1]));
echoKeys.delete("RUN_"); // RUN_${name}_RC template, expanded below
echoKeys.delete("BROWSER_"); // BROWSER_${name}_RC template, expanded below
echoKeys.delete("ACCOUNT_RC"); // appended to account.txt, not readings
for (const k of ["RUN_version_RC", "RUN_help_RC",
                 "BROWSER_version_RC", "BROWSER_help_RC"]) echoKeys.add(k);
const readingsKeys = [
  "RUNNER_NPROC", "RUNNER_MEM_MIB", "FRONTEND_SHA", "BACKEND_SHA",
  "OCOC_SHA", "BACKEND_BUILD_WALL_S", "TEST_WASM_RC",
  "SRC_ML_COUNT", "FRONTEND_WALL_S", "FRONTEND_MAX_RSS_KB",
  "SA_BYTES", "BACKEND_WALL_S", "BACKEND_MAX_RSS_KB", "WASM_BYTES",
  "WASM_GZIP_BYTES", "GLUE_BYTES", "RUN_version_RC", "RUN_help_RC",
  "LIFTOFF_ONLY", "RUN_liftoff_RC", "MODULE_PROBE", "RUN_module_RC",
  "MODULE_LIFTOFF", "RUN_module_liftoff_RC",
  "BROWSER_CHROME_RC", "BROWSER_version_RC", "BROWSER_help_RC",
];
ok(JSON.stringify([...echoKeys].sort()) ===
   JSON.stringify([...readingsKeys].sort()),
  "workflow readings.env keys match readings-account shape, got " +
  [...echoKeys].sort().join(","));
// Evidence greps feeding readings.env are line-anchored: guest
// output is [guest]-prefixed, so an unanchored phrase grep would
// haul a guest line containing the phrase into the evidence file.
const evidenceGreps = workflow.split("\n")
  .filter((l) => l.includes("grep") && l.includes('>> "$B/readings.env"'));
ok(evidenceGreps.length === 10,
  "ten evidence greps feed readings.env, got " + evidenceGreps.length);
for (const l of evidenceGreps)
  ok(/grep "\^\\\[(result|mem|chrome)\\\]/.test(l),
    "evidence grep is anchored: " + l.trim());

// The stream-probe child spawn keeps --expose-gc and a timeout:
// without the timeout a hung compile hangs the whole probe step
// with no evidence line at all.
ok(runMem.includes('"--expose-gc", child'), "stream-probe child gets --expose-gc");
ok(/timeout: 600000/.test(runMem), "stream-probe child spawn is timeout-bounded");

// Behavioural runs against a fake glue in a temp dir.
const EMPTY_WASM = Buffer.from([0x00, 0x61, 0x73, 0x6d, 0x01, 0x00, 0x00, 0x00]);
function runEntry(mainBody, { env = {}, wasm = EMPTY_WASM, guest = ["--version"],
                              glueHead = "" } = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "wasm-ci-entry-"));
  try {
    fs.writeFileSync(path.join(dir, "ococ.wasm"), wasm);
    fs.writeFileSync(path.join(dir, "ococ.wasm.glue.mjs"),
      glueHead +
      "export async function instantiateSaWasm(input, host, caps) {\n" +
      "  const memory = { buffer: new ArrayBuffer(65536) };\n" +
      "  const main = () => { " + mainBody + " };\n" +
      "  return { instance: { exports: { memory, main } } };\n" +
      "}\n");
    const r = spawnSync(process.execPath,
      [path.join(here, "run-mem.mjs"), dir, ...guest],
      { encoding: "utf8", env: { ...process.env, ...env }, timeout: 60000 });
    return r;
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}
const resultLine = (r) => (r.stdout.match(/^\[result\] .*$/m) || [null])[0];

let r = runEntry("return 0;");
ok(r.status === 0, "guest exit 0 -> rc 0, got " + r.status + " " + r.stderr);
ok(resultLine(r) && resultLine(r).includes("exit=0") &&
   resultLine(r).includes("inputMode=bytes"),
  "guest exit 0 emits [result] exit=0 inputMode=bytes");

r = runEntry("return 3;");
ok(r.status === 1, "guest exit 3 -> rc 1, got " + r.status);
ok(resultLine(r) && resultLine(r).includes("exit=3"),
  "guest exit 3 still emits its [result] line");

r = runEntry('throw new Error("sa extern sys_exit threw: exit 0");');
ok(r.status === 0, "wrapped sys_exit 0 throw -> rc 0, got " + r.status);
ok(resultLine(r) && resultLine(r).includes("exit=0"),
  "wrapped sys_exit 0 emits [result] exit=0");

r = runEntry('throw new Error("boom");');
ok(r.status === 1, "plain main throw -> rc 1, got " + r.status);
ok(resultLine(r) && resultLine(r).includes("exit=null"),
  "plain main throw emits [result] exit=null, never exit=0");

// Thrown-value funnel (wasm-ci-thrown-message-funnel): the
// [mem] main-threw line formats the throw through thrownMessage;
// a throwing message getter beside a valid exitCode used to
// escape raw there (bare stack, exit 1) even though the guest
// exited 0, and a null-prototype throw broke String() the same
// way. Both now report and still emit their [result] line.
r = runEntry("const e = { exitCode: 0 }; " +
  "Object.defineProperty(e, 'message', " +
  "{ get() { throw new Error('getter boom'); } }); throw e;");
ok(r.status === 0, "exitCode 0 + throwing message getter -> rc 0, got " +
  r.status + " " + r.stderr);
ok(resultLine(r) && resultLine(r).includes("exit=0"),
  "exitCode 0 + throwing message getter emits [result] exit=0");
ok(!/\n\s+at /.test(r.stderr),
  "throwing message getter is not a bare stack");

r = runEntry("throw Object.create(null);");
ok(r.status === 1, "null-prototype main throw -> rc 1, got " + r.status);
ok(resultLine(r) && resultLine(r).includes("exit=null"),
  "null-prototype main throw emits [result] exit=null");
ok(r.stdout.includes("(unreadable object throw)"),
  "null-prototype main throw named in the [mem] line");

// Glue instantiate throwing a bare string carrying a forged
// [result] line: harness exit 2 naming the stage, the forged
// text never begins a stderr line, no bare stack.
{
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "wasm-ci-entry-"));
  try {
    fs.writeFileSync(path.join(dir, "ococ.wasm"), EMPTY_WASM);
    fs.writeFileSync(path.join(dir, "ococ.wasm.glue.mjs"),
      "export async function instantiateSaWasm() {\n" +
      "  throw 'boom\\n[result] guest=--version exit=0';\n}\n");
    const rr = spawnSync(process.execPath,
      [path.join(here, "run-mem.mjs"), dir, "--version"],
      { encoding: "utf8", timeout: 60000 });
    ok(rr.status === 2, "glue string throw -> rc 2, got " + rr.status);
    ok(rr.stderr.includes("SA_WASM_CI instantiate"),
      "glue string throw names the instantiate stage: " + rr.stderr.trim());
    ok(!/^\[result\]/m.test(rr.stderr),
      "forged [result] never begins a stderr line");
    ok(!/\n\s+at /.test(rr.stderr), "glue string throw is not a bare stack");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

// Malformed main return: harness failure, exit 2 naming the
// stage, no [result] line, no bare stack (the red probe).
r = runEntry('return "banana";');
ok(r.status === 2, "malformed main return -> rc 2, got " + r.status);
ok(r.stderr.includes("SA_WASM_CI main"),
  "malformed main return names the main stage: " + r.stderr.trim());
ok(resultLine(r) === null, "malformed main return emits no [result]");
ok(!/\n\s+at /.test(r.stderr), "malformed main return is not a bare stack");

r = runEntry("const e = new Error('x'); e.exitCode = 2147483648; throw e;");
ok(r.status === 2, "out-of-int32 thrown exitCode -> rc 2, got " + r.status);
ok(resultLine(r) === null, "out-of-int32 thrown exitCode emits no [result]");
ok(!/\n\s+at /.test(r.stderr), "out-of-int32 thrown exitCode is not a bare stack");

// Memory shape breaking after main (grow detaching into a
// non-page buffer) is harness failure, not a reading.
r = runEntry("memory.buffer = new ArrayBuffer(100); return 0;");
ok(r.status === 2, "non-page memory after main -> rc 2, got " + r.status);
ok(resultLine(r) === null, "non-page memory after main emits no [result]");
ok(!/\n\s+at /.test(r.stderr), "non-page memory after main is not a bare stack");

r = runEntry("return 0;", { env: { STREAM_PROBE: "yes" } });
ok(r.status === 2, "STREAM_PROBE=yes refuses rc 2, got " + r.status);
r = runEntry("return 0;", { env: { GC_MAX_KB: "abc" } });
ok(r.status === 2, "GC_MAX_KB=abc refuses rc 2, got " + r.status);
r = runEntry("return 0;", { env: { GC_MAX_KB: "16384" } });
ok(r.status === 0 && r.stdout.includes("GC_MAX_KB=16384"),
  "GC_MAX_KB=16384 reaches the guest env line");

// STREAM_PROBE end to end: child compiles the same file, its two
// [mem] lines land in the parent log, guest still runs.
r = runEntry("return 0;", { env: { STREAM_PROBE: "1" } });
ok(r.status === 0, "STREAM_PROBE=1 run rc 0, got " + r.status + " " + r.stderr);
ok(/\[mem\] stream compile \d+ms/.test(r.stdout) &&
   /\[mem\] stream release/.test(r.stdout),
  "STREAM_PROBE=1 emits the child stream lines");

// MODULE_PROBE branch: glue receives a WebAssembly.Module, never
// the whole-file Buffer, and the result line labels inputMode.
r = runEntry("return 0;", { env: { MODULE_PROBE: "1" },
  glueHead: "" });
ok(r.status === 0, "MODULE_PROBE=1 run rc 0, got " + r.status + " " + r.stderr);
ok(resultLine(r) && resultLine(r).includes("inputMode=module"),
  "MODULE_PROBE=1 labels inputMode=module");
// (shape asserted via a glue that refuses non-Module input)
{
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "wasm-ci-entry-"));
  try {
    fs.writeFileSync(path.join(dir, "ococ.wasm"), EMPTY_WASM);
    fs.writeFileSync(path.join(dir, "ococ.wasm.glue.mjs"),
      "export async function instantiateSaWasm(input, host, caps) {\n" +
      "  if (!(input instanceof WebAssembly.Module))\n" +
      "    throw new Error('expected Module, got ' + typeof input);\n" +
      "  return { instance: { exports: {\n" +
      "    memory: { buffer: new ArrayBuffer(65536) }, main: () => 0 } } };\n" +
      "}\n");
    const rr = spawnSync(process.execPath,
      [path.join(here, "run-mem.mjs"), dir, "--version"],
      { encoding: "utf8",
        env: { ...process.env, MODULE_PROBE: "1" }, timeout: 60000 });
    ok(rr.status === 0,
      "MODULE_PROBE hands glue a WebAssembly.Module, rc " + rr.status +
      " " + rr.stderr.trim());
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

// Entry sync-throw funnel (wasm-ci-entry-sync-throw-funnel):
// a throwing instance getter lost its stage name, a main getter
// could hand the validator () => 0 and the caller () => 3, and
// a sync Response throw in the MODULE_PROBE branch escaped as
// a bare stack exit 1 (guest-nonzero shape). All three now
// refuse/run through the named stage with the captured main.
function runGlue(glue, env = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "wasm-ci-entry-"));
  try {
    fs.writeFileSync(path.join(dir, "ococ.wasm"), EMPTY_WASM);
    fs.writeFileSync(path.join(dir, "ococ.wasm.glue.mjs"), glue);
    return spawnSync(process.execPath,
      [path.join(here, "run-mem.mjs"), dir, "--version"],
      { encoding: "utf8", env: { ...process.env, ...env },
        timeout: 60000 });
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}
r = runGlue("export async function instantiateSaWasm() {" +
  " const o = {}; Object.defineProperty(o, 'instance'," +
  " { get() { throw new Error('instance getter boom'); } });" +
  " return o; }");
ok(r.status === 2, "instance getter throw -> rc 2, got " + r.status);
ok(r.stderr.includes("SA_WASM_CI api"),
  "instance getter throw names the api stage: " + r.stderr.trim());
ok(!/\n\s+at /.test(r.stderr), "instance getter throw is not a bare stack");
r = runGlue("export async function instantiateSaWasm() {" +
  " let n = 0; const exports =" +
  " { memory: { buffer: new ArrayBuffer(65536) } };" +
  " Object.defineProperty(exports, 'main'," +
  " { get() { n++; return n === 1 ? () => 0 : () => 3; } });" +
  " return { instance: { exports } }; }");
ok(r.status === 0, "main second-access shape -> rc 0, got " + r.status);
ok(resultLine(r) && resultLine(r).includes("exit=0"),
  "validated main is the one that runs, exit=0");
r = runGlue("globalThis.Response = class {" +
  " constructor() { throw new Error('response boom'); } };\n" +
  "export async function instantiateSaWasm() { return" +
  " { instance: { exports: { memory:" +
  " { buffer: new ArrayBuffer(65536) }, main: () => 0 } } }; }",
  { MODULE_PROBE: "1" });
ok(r.status === 2, "Response sync throw -> rc 2, got " + r.status);
ok(r.stderr.includes("SA_WASM_CI compile-streaming"),
  "Response sync throw names its stage: " + r.stderr.trim());
ok(resultLine(r) === null, "Response sync throw emits no [result]");
ok(!/\n\s+at /.test(r.stderr), "Response sync throw is not a bare stack");
// stream-probe carries the same construction wrap (no glue to
// inject a throwing Response through, so pin it statically).
ok(streamProbe.includes('runStageSync("compile-streaming"'),
  "stream-probe wraps stream/Response construction in its stage");

// stream-probe entry itself: valid module, invalid bytes, argv.
function runProbe(args, wasm) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "wasm-ci-probe-"));
  try {
    const file = path.join(dir, "x.wasm");
    if (wasm) fs.writeFileSync(file, wasm);
    return spawnSync(process.execPath,
      [path.join(here, "stream-probe.mjs"),
       ...args.map((a) => (a === "FILE" ? file : a))],
      { encoding: "utf8", timeout: 60000 });
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
}
r = runProbe(["FILE"], EMPTY_WASM);
ok(r.status === 0, "stream-probe valid module rc 0, got " + r.status);
ok(lib.checkStreamProbeOutput(r.stdout).length === 2,
  "stream-probe output is exactly its two [mem] lines");
r = runProbe(["FILE"], Buffer.from("not wasm at all"));
ok(r.status === 2, "stream-probe invalid wasm rc 2, got " + r.status);
ok(r.stderr.includes("compile-streaming"),
  "stream-probe invalid wasm names its stage");
ok(!/\n\s+at /.test(r.stderr), "stream-probe invalid wasm is not a bare stack");
r = runProbe([], null);
ok(r.status === 2, "stream-probe no file rc 2, got " + r.status);
r = runProbe(["FILE", "extra"], EMPTY_WASM);
ok(r.status === 2, "stream-probe extra arg rc 2, got " + r.status);


// Count pinned: a deleted check must fail loudly, not shrink
// the n/n summary silently (red probe 2026-12-31: entry
// 85 -> 84 still exited 0; the browser tests pin counts
// via README, these three had no pin anywhere).
const EXPECTED_CHECKS = 107;
if (n !== EXPECTED_CHECKS)
  throw new Error("check count " + n + " != EXPECTED_CHECKS "
    + EXPECTED_CHECKS);
console.log("entry.test ok " + n + "/" + n);
