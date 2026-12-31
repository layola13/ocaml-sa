// node scripts/wasm-browser/worker-run.test.mjs
import { makeWorkerRunner, installWorker, MAX_OUTPUT_CHUNK_CHARS,
  errText } from "./worker-run.mjs";
import { makeWorkerProtocol } from "./protocol.mjs";

let n = 0, bad = 0;
const check = (name, cond) => {
  n++;
  if (!cond) { bad++; console.log("FAIL", name); }
};
const throwsWorker = (name, fn) => {
  try { fn(); check(name, false); }
  catch (e) { check(name, e && e.code === "SA_BROWSER_WORKER"); }
};
const start = { type: "start", wasmUrl: "ococ.wasm",
  glueUrl: "glue.mjs", hostUrl: "host.mjs",
  argv: ["ococ", "--version"], terminal: false };

function fakeEnv(extra = {}) {
  const posted = [];
  const calls = { flush: 0, fetch: 0, makeFs: 0, runMain: 0 };
  const env = { posted, calls, opts: null, proto: makeWorkerProtocol() };
  const fs = {
    files: new Map([["/a", {}]]), dirs: new Set(["/", "/home"]),
    persistQueue: [],
    async preloadOpfs() {},
    async flushAsync() { calls.flush++; return 2; },
    externs() { return { sa_fd_write: () => 0n }; },
  };
  env.fs = fs;
  env.deps = {
    proto: env.proto,
    postMessage: (m) => posted.push(m),
    opfsRoot: async () => ({}),
    opfsProbe: async () => "opfs-ok",
    makeFs: () => { calls.makeFs++; return fs; },
    fetchWasmModule: async () => { calls.fetch++; return {}; },
    importModule: async () => ({}),
    glueEntry: () => async () => ({}),
    hostEntry: () => () => ({}),
    capabilitiesOf: () => ["cap_fs"],
    createHost: (makeHost, getApi, opts) => { env.opts = opts; return {}; },
    instantiateGuest: async () => ({}),
    linearMiB: () => 54.75,
    runMain: () => {
      calls.runMain++;
      env.opts.writeOut("opencode v2.6.6\n");
      return 0;
    },
    exitCodeFromError: () => null,
    makeBrowserSleep: () => () => {},
    ...extra,
  };
  env.runner = () => makeWorkerRunner(env.deps);
  return env;
}
const types = (env) => env.posted.map((m) => m.type).join(",");

// Happy path: stages in order, one exit terminal, flush once,
// stdin pre-posted is drained through the injected readStdin.
{
  const env = fakeEnv();
  const r = env.runner();
  await r.onmessage({ data: { type: "stdin", data: "hi" } });
  await r.onmessage({ data: start });
  check("stages then exit in order",
    types(env) === "opfs-ok,instantiated,stdout,exit");
  const exit = env.posted.at(-1);
  check("exit carries rc/persisted/violations",
    exit.rc === 0 && exit.persisted === 2 &&
    exit.protocolViolations === 0 && exit.linearMiB === 54.75);
  check("flush exactly once, proto done",
    env.calls.flush === 1 && env.proto.phase === "done");
  check("home mkdirs queued for persist",
    env.fs.persistQueue.length === 2 &&
    env.fs.persistQueue[1].path === "/home/ococ");
  check("pre-posted stdin readable via host opts",
    new TextDecoder().decode(env.opts.readStdin()) === "hi");
  check("terminal posted once", r.terminalPosted === true);
}

// Junk deps refuse before anything runs.
throwsWorker("missing postMessage dep refuses",
  () => makeWorkerRunner({}));
{
  const env = fakeEnv();
  delete env.deps.runMain;
  throwsWorker("missing runMain dep refuses by name",
    () => makeWorkerRunner(env.deps));
  const env2 = fakeEnv({ proto: { phase: "idle" } });
  throwsWorker("junk proto refuses", () => makeWorkerRunner(env2.deps));
}

// Idle protocol violation: one terminal error, later start runs
// no guest and posts no second terminal.
{
  const env = fakeEnv();
  const r = env.runner();
  await r.onmessage({ data: { type: "bogus" } });
  check("idle violation is terminal error",
    types(env) === "error" &&
    env.posted[0].message.includes("protocol"));
  await r.onmessage({ data: start });
  check("start after terminal error runs no guest",
    env.calls.runMain === 0 && types(env) === "error");
}

// Violations while running do not kill the guest: counted, warned
// on stderr, carried on exit for the gate to fail.
{
  let release;
  const env = fakeEnv({
    fetchWasmModule: () => new Promise((res) => { release = res; }),
  });
  const r = env.runner();
  const running = r.onmessage({ data: start });
  await new Promise((res) => setTimeout(res, 0));
  await r.onmessage({ data: start }); // duplicate start
  await r.onmessage({ data: { type: "winsize",
    winsize: { cols: 0, rows: 24 } } }); // junk winsize
  r.onmessageerror({});
  release({});
  await running;
  const exit = env.posted.at(-1);
  check("guest completes despite running violations",
    exit.type === "exit" && exit.rc === 0 && env.calls.runMain === 1);
  check("violations counted on exit",
    exit.protocolViolations === 3 && r.violations === 3);
  check("violations warned on stderr, no error terminal",
    env.posted.filter((m) => m.type === "stderr").length === 3 &&
    !env.posted.some((m) => m.type === "error"));
}

// messageerror before start is terminal, not silence.
{
  const env = fakeEnv();
  const r = env.runner();
  r.onmessageerror({});
  check("idle messageerror is terminal error naming deserialize",
    types(env) === "error" &&
    env.posted[0].message.includes("deserialized"));
}

// Flush failure after clean exit: rc named, flush once, no exit.
{
  const env = fakeEnv();
  env.fs.flushAsync = async () => {
    env.calls.flush++;
    throw new Error("quota exceeded");
  };
  const r = env.runner();
  await r.onmessage({ data: start });
  const err = env.posted.at(-1);
  check("flush failure after exit names rc, no exit terminal",
    err.type === "error" && err.message.includes("rc=0") &&
    err.flushError.includes("quota") &&
    !env.posted.some((m) => m.type === "exit"));
  check("flush attempted exactly once", env.calls.flush === 1);
}

// Primary failure plus flush failure: both reported, flush once.
{
  const env = fakeEnv({
    fetchWasmModule: async () => { throw new Error("wasm 404"); },
  });
  env.fs.flushAsync = async () => {
    env.calls.flush++;
    throw new Error("flush boom");
  };
  const r = env.runner();
  await r.onmessage({ data: start });
  const err = env.posted.at(-1);
  check("primary and flush failures both surface",
    err.type === "error" && err.message.includes("wasm 404") &&
    err.flushError.includes("flush boom") && env.calls.flush === 1);
}

// Guest output boundary: non-string and oversize chunks refuse at
// the source instead of reaching the gate as junk evidence.
{
  const env = fakeEnv();
  env.deps.runMain = () => { env.opts.writeOut(42); return 0; };
  const r = env.runner();
  await r.onmessage({ data: start });
  const err = env.posted.at(-1);
  check("non-string writeOut refuses naming writeOut",
    err.type === "error" && err.message.includes("writeOut") &&
    env.calls.flush === 1);
}
{
  const env = fakeEnv();
  env.deps.runMain = () => {
    env.opts.writeErr("x".repeat(MAX_OUTPUT_CHUNK_CHARS + 1));
    return 0;
  };
  const r = env.runner();
  await r.onmessage({ data: start });
  check("oversize writeErr chunk refuses bounded",
    env.posted.at(-1).type === "error" &&
    env.posted.at(-1).message.includes("bounded"));
}

// sys_exit throw shape still yields rc via exitCodeFromError.
{
  const env = fakeEnv({
    runMain: () => { throw new Error("exit 3"); },
    exitCodeFromError: () => 3,
  });
  const r = env.runner();
  await r.onmessage({ data: start });
  check("thrown sys_exit becomes exit rc",
    env.posted.at(-1).type === "exit" && env.posted.at(-1).rc === 3);
}

// Shrinking linear memory refuses with rc kept in the message.
{
  let reads = 0;
  const env = fakeEnv({ linearMiB: () => (reads++ === 0 ? 60 : 50) });
  const r = env.runner();
  await r.onmessage({ data: start });
  const err = env.posted.at(-1);
  check("shrinking linearMiB refuses naming shrink and rc",
    err.type === "error" && err.message.includes("shrank") &&
    err.message.includes("rc=0"));
}

// Junk probe return refuses before fs creation; junk fs shape
// refuses before preload/flush.
{
  const env = fakeEnv({ opfsProbe: async () => "ok" });
  const r = env.runner();
  await r.onmessage({ data: start });
  check("junk probe string refuses, no fs built",
    env.posted.at(-1).type === "error" && env.calls.makeFs === 0);
}
{
  const env = fakeEnv({ makeFs: () => ({}) });
  const r = env.runner();
  await r.onmessage({ data: start });
  check("junk fs shape refuses naming the missing piece",
    env.posted.at(-1).type === "error" &&
    env.posted.at(-1).message.includes("fs.preloadOpfs"));
}

// Non-terminal post failure names its stage, guest never fetches,
// flush still runs once, error terminal still posted.
{
  const env = fakeEnv();
  env.deps.postMessage = (m) => {
    if (m.type === "opfs-ok") throw new Error("port closed");
    env.posted.push(m);
  };
  const r = env.runner();
  await r.onmessage({ data: start });
  const err = env.posted.at(-1);
  check("opfs-ok post failure names stage, no fetch, flush once",
    err.type === "error" && err.message.includes("opfs-ok") &&
    env.calls.fetch === 0 && env.calls.flush === 1);
}

// Terminal post failure propagates loud and is never retried.
{
  const env = fakeEnv();
  env.deps.postMessage = (m) => {
    if (m.type === "exit") throw new Error("port closed");
    env.posted.push(m);
  };
  const r = env.runner();
  let rejected = null;
  try { await r.onmessage({ data: start }); }
  catch (e) { rejected = e; }
  check("terminal post failure rejects SA_BROWSER_WORKER",
    rejected && rejected.code === "SA_BROWSER_WORKER" &&
    r.terminalPosted === true);
  await r.onmessage({ data: { type: "stdin", data: "x" } });
  check("no second terminal after failed terminal post",
    !env.posted.some((m) => m.type === "error"));
}

// installWorker binds scope postMessage and installs both handlers.
{
  const env = fakeEnv();
  const scope = {
    posted: [],
    postMessage(m) { this.posted.push(m); },
  };
  const { postMessage, ...rest } = env.deps;
  const r = installWorker(scope, rest);
  check("handlers installed on scope",
    typeof scope.onmessage === "function" &&
    typeof scope.onmessageerror === "function");
  await scope.onmessage({ data: start });
  check("scope receives exit through bound postMessage",
    scope.posted.at(-1).type === "exit" && r.terminalPosted === true);
}
// Exact deps: unknown fields and arrays refuse by name, and
// installWorker refuses a caller postMessage instead of silently
// overriding it with the scope's.
{
  const env = fakeEnv();
  throwsWorker("unknown dep field refuses",
    () => makeWorkerRunner({ ...env.deps, makeFss: () => {} }));
  throwsWorker("unrelated dep field refuses",
    () => makeWorkerRunner({ ...env.deps, timeoutMs: 5 }));
  const arr = [];
  Object.assign(arr, env.deps);
  throwsWorker("array deps refuse", () => makeWorkerRunner(arr));
  const scope = { postMessage() {} };
  throwsWorker("installWorker caller postMessage refuses",
    () => installWorker(scope, env.deps));
}
throwsWorker("junk scope refuses install",
  () => installWorker(null, {}));
throwsWorker("scope without postMessage refuses install",
  () => installWorker({}, {}));


// Array shapes refuse at every remaining boundary
// (browser-worker-run-array-shape-loud): typeof [] is object, so
// an array carrying the needed fields/methods used to pass as
// proto, fs, fs.files/dirs, start, action and scope alike.
{
  const env = fakeEnv();
  const proto = [];
  for (const k of ["handle", "markDone", "winsize", "readStdin",
    "unreadStdin"]) proto[k] = () => {};
  proto.phase = "idle";
  throwsWorker("array proto refuses",
    () => makeWorkerRunner({ ...env.deps, proto }));
}
for (const [name, makeFs] of [
  ["array fs", () => {
    const fs = [];
    Object.assign(fs, { files: new Map(), dirs: new Set(["/"]),
      persistQueue: [], preloadOpfs: async () => {},
      flushAsync: async () => 0, externs: () => ({}) });
    return fs;
  }],
  ["array fs.files", () => {
    const files = []; files.size = 0;
    return { files, dirs: new Set(["/"]), persistQueue: [],
      preloadOpfs: async () => {}, flushAsync: async () => 0,
      externs: () => ({}) };
  }],
  ["array fs.dirs", () => {
    const dirs = []; dirs.size = 1;
    return { files: new Map(), dirs, persistQueue: [],
      preloadOpfs: async () => {}, flushAsync: async () => 0,
      externs: () => ({}) };
  }],
]) {
  const env = fakeEnv({ makeFs });
  const r = env.runner();
  await r.onmessage({ data: start });
  check(name + " refuses as terminal error, no guest",
    types(env) === "error" && env.calls.runMain === 0 &&
    env.posted[0].message.includes("array"));
}
{
  // Array start/action arrive through a junk proto.handle.
  const junkProto = (action) => ({
    handle: () => action, markDone: () => {},
    winsize: () => ({ cols: 80, rows: 24 }),
    readStdin: () => new Uint8Array(), unreadStdin: () => {},
    phase: "idle",
  });
  const arrStart = [];
  Object.assign(arrStart, { wasmUrl: "a.wasm", glueUrl: "g.mjs",
    hostUrl: "h.mjs", argv: ["ococ"], terminal: false });
  const env = fakeEnv({ proto: junkProto({ kind: "start",
    start: arrStart }) });
  const r = env.runner();
  await r.onmessage({ data: start });
  check("array start refuses as terminal error, no guest",
    types(env) === "error" && env.calls.runMain === 0 &&
    env.posted[0].message.includes("array"));
  const arrAction = []; arrAction.kind = "stdin";
  const env2 = fakeEnv({ proto: junkProto(arrAction) });
  const r2 = env2.runner();
  await r2.onmessage({ data: start });
  check("array action refuses as terminal error",
    types(env2) === "error" &&
    env2.posted[0].message.includes("junk action"));
}
{
  const env = fakeEnv();
  const scope = []; scope.postMessage = () => {};
  const { postMessage, ...rest } = env.deps;
  throwsWorker("array scope refuses install",
    () => installWorker(scope, rest));
}

{
  // A linearMiB dep returning 0 is an impossible reading (real
  // memory is at least one page; contract.mjs refuses byteLength
  // <= 0): terminal error naming positive, guest never runs.
  const env = fakeEnv({ linearMiB: () => 0 });
  const r = env.runner();
  await r.onmessage({ data: start });
  check("zero linearMiB refuses as terminal error, no guest",
    types(env) === "opfs-ok,error" && env.calls.runMain === 0 &&
    env.posted.at(-1).message.includes("positive"));
}

for (const badMiB of [0.03, 54.76]) {
  // Sub-page and fractional-page readings are as impossible as 0:
  // terminal error naming whole-page, guest never runs.
  const env = fakeEnv({ linearMiB: () => badMiB });
  const r = env.runner();
  await r.onmessage({ data: start });
  check("non-whole-page linearMiB " + badMiB + " refuses, no guest",
    types(env) === "opfs-ok,error" && env.calls.runMain === 0 &&
    env.posted.at(-1).message.includes("whole-page"));
}

// Diagnostic formatting never throws and is bounded
// (browser-diagnostic-format-shape): a throwing stack getter used
// to leak out of the failure reporter, and a spewing stack crossed
// postMessage whole into the error message.
check("errText survives a hostile error value", (() => {
  const evil = { get stack() { throw new Error("getter boom"); },
    toJSON() { throw new Error("toJSON boom"); },
    toString() { throw new Error("toString boom"); } };
  return errText(evil).includes("unformattable");
})());
check("errText bounds a spewing stack",
  errText(Object.assign(new Error("x"),
    { stack: "y".repeat(100000) })).length < 2100 &&
  errText(Object.assign(new Error("x"),
    { stack: "y".repeat(100000) }))
    .includes("truncated 100000 chars"));

// Deps/proto capture (browser-worker-run-deps-capture): validated
// functions are captured at construction, so mutating deps or
// proto methods afterwards cannot swap or delete what runs --
// before, deps.postMessage = null made the terminal error itself
// fail to post and a swapped opfsRoot ran unvalidated.
{
  const env = fakeEnv();
  const r = env.runner();
  env.deps.postMessage = null;
  env.deps.opfsRoot = async () => { throw new Error("swapped"); };
  delete env.deps.runMain;
  await r.onmessage({ data: start });
  check("deps mutated after construction do not swap what runs",
    types(env) === "opfs-ok,instantiated,stdout,exit" &&
    env.calls.runMain === 1);
}
{
  const env = fakeEnv();
  const r = env.runner();
  env.proto.handle = () => { throw new Error("swapped handle"); };
  await r.onmessage({ data: start });
  check("proto.handle swapped after construction is not used",
    types(env).endsWith(",exit") && env.calls.runMain === 1);
}
{
  const env = fakeEnv();
  const r = env.runner();
  env.deps.postMessage = () => { throw new Error("swapped post"); };
  await r.onmessage({ data: { type: "bogus" } });
  check("terminal error still posts through captured postMessage",
    types(env) === "error" && r.terminalPosted === true);
}


// Refuse-value format funnel (browser-worker-run-refuse-value-
// format-funnel): refusal messages formatted the unknown dep key,
// proto.phase, start fields, opfsProbe/protoWinsize/linearMiB/rc/
// flushAsync returns and junk action.kind with bare
// JSON.stringify, the rc bare-concatenated into the error
// account, onmessageerror data bare String(), and errText left
// U+0085/U+2028/U+2029 raw -- a BigInt/circular/throwing-toJSON
// value escaped with no SA_BROWSER_WORKER code (constructor,
// onmessage) or masked as a generic guest/flush failure, a
// Symbol read as undefined (and a Symbol rc threw concatenating),
// a huge value entered unbounded, and a line-break character
// forged a log line.
{
  const circ = {}; circ.self = circ;
  const thrower = { toJSON() { throw new Error("toJSON boom"); } };
  const junkProto = (phase) => ({ handle() {}, markDone() {},
    winsize() {}, readStdin() {}, unreadStdin() {}, phase });
  for (const [nm, v, want] of [["bigint", 7n, "7n"],
      ["circular", circ, "object"], ["throwing toJSON", thrower, "object"],
      ["symbol", Symbol("s"), '"symbol"']]) {
    const env = fakeEnv({ proto: junkProto(v) });
    let msg = "";
    try { makeWorkerRunner(env.deps); } catch (e) {
      msg = e.code === "SA_BROWSER_WORKER" ? e.message : "NO-CODE";
    }
    check("proto.phase " + nm + " refuses coded naming the value",
      msg.includes("deps.proto.phase") && msg.includes(want));
  }
  {
    const env = fakeEnv({ proto: junkProto("x".repeat(5000)) });
    let msg = "";
    try { makeWorkerRunner(env.deps); } catch (e) { msg = e.message; }
    check("proto.phase huge value bounded",
      msg.length < 700 && msg.includes("truncated"));
  }
  {
    const env = fakeEnv();
    env.deps["x".repeat(5000)] = 1;
    let msg = "";
    try { makeWorkerRunner(env.deps); } catch (e) { msg = e.message; }
    check("unknown dep huge key bounded",
      msg.includes("unknown field") && msg.length < 900);
    const env2 = fakeEnv();
    env2.deps["a\u2028b"] = 1;
    let msg2 = "";
    try { makeWorkerRunner(env2.deps); } catch (e) { msg2 = e.message; }
    check("unknown dep U+2028 key escaped, no raw line break",
      !msg2.includes("\u2028") && msg2.includes("\\u2028"));
  }
  const runMsg = async (extra, mutate) => {
    const env = fakeEnv(extra);
    if (mutate) mutate(env);
    const r = env.runner();
    await r.onmessage({ data: start });
    const last = env.posted.at(-1);
    return (last && (last.message || "")) + " " +
      (last && (last.flushError || ""));
  };
  for (const [nm, v, want] of [["bigint", 7n, "7n"],
      ["circular", circ, "object"], ["symbol", Symbol("p"), '"symbol"']]) {
    const m = await runMsg({ opfsProbe: async () => v });
    check("opfsProbe " + nm + " return refuses naming the value",
      m.includes("opfsProbe must return") && m.includes(want));
  }
  check("opfsProbe huge return bounded",
    (await runMsg({ opfsProbe: async () => "x".repeat(5000) }))
      .length < 1200);
  const probeLb = await runMsg({ opfsProbe: async () => "a\u2028b" });
  check("opfsProbe U+2028 return escaped",
    !probeLb.includes("\u2028") && probeLb.includes("\\u2028"));
  check("linearMiB bigint return refuses naming the value",
    (await runMsg({ linearMiB: () => 7n }))
      .includes("linearMiB") && (await runMsg({ linearMiB: () => 7n }))
      .includes("7n"));
  check("linearMiB symbol return named, not undefined",
    (await runMsg({ linearMiB: () => Symbol("m") }))
      .includes('"symbol"'));
  check("rc bigint refuses naming the value",
    (await runMsg({ runMain: () => 7n })).includes("7n"));
  check("rc symbol refuses coded instead of throwing on concat",
    (await runMsg({ runMain: () => Symbol("r") }))
      .includes("guest exit code"));
  check("rc huge string bounded",
    (await runMsg({ runMain: () => "x".repeat(5000) })).length < 2200);
  check("flushAsync bigint return refuses naming the value",
    (await runMsg({}, (env) => {
      env.fs.flushAsync = async () => 7n; })).includes("7n"));
  check("flushAsync symbol return named, not undefined",
    (await runMsg({}, (env) => {
      env.fs.flushAsync = async () => Symbol("f"); }))
      .includes('"symbol"'));
  {
    const env = fakeEnv();
    env.deps.proto = { handle: () => ({ kind: 7n }), markDone() {},
      winsize: () => ({ cols: 80, rows: 24 }),
      readStdin: () => new Uint8Array(), unreadStdin() {},
      phase: "idle" };
    const r = env.runner();
    await r.onmessage({ data: start });
    check("junk action.kind bigint is terminal error naming it",
      types(env) === "error" &&
      env.posted[0].message.includes("junk action 7n"));
  }
  for (const [nm, v] of [["symbol", Symbol("d")],
      ["throwing toString", { toString() { throw new Error("ts"); } }],
      ["huge", "x".repeat(5000)], ["U+2028", "a\u2028b"]]) {
    const env = fakeEnv();
    const r = env.runner();
    r.onmessageerror({ data: v });
    const m = env.posted.at(-1).message;
    check("onmessageerror " + nm + " data bounded/escaped terminal",
      types(env) === "error" && m.length < 900 &&
      !m.includes("\u2028"));
  }
  check("errText escapes U+2028/U+0085/U+2029",
    !/[\u0085\u2028\u2029]/.test(errText(new Error("a\u2028b\u0085c\u2029d"))) &&
    errText(new Error("a\u2028b")).includes("\\u2028"));
}

console.log(`worker-run.test ${n - bad}/${n}`);
if (bad) process.exit(1);
