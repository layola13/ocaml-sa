// node scripts/wasm-browser/main.test.mjs
import { startProbe, makeLogSink, formatMessage, errText,
  singleLine } from "./main.mjs";

let n = 0, bad = 0;
const check = (name, cond) => {
  n++;
  if (!cond) { bad++; console.log("FAIL", name); }
};
const throwsMain = (name, fn) => {
  try { fn(); check(name, false); }
  catch (e) { check(name, e && e.code === "SA_BROWSER_MAIN"); }
};

function fakeEnv(extra = {}) {
  const lines = [];
  const timers = [];
  class FakeWorker {
    constructor(url, opts) {
      this.url = url; this.opts = opts;
      this.posted = []; this.terminated = 0;
      FakeWorker.last = this;
    }
    postMessage(m) { this.posted.push(m); }
    terminate() { this.terminated++; }
  }
  const env = {
    search: "",
    log: (s) => lines.push(s),
    WorkerCtor: FakeWorker,
    setTimeoutFn: (fn, ms) => {
      const t = { fn, ms, cleared: false };
      timers.push(t);
      return t;
    },
    clearTimeoutFn: (t) => { t.cleared = true; },
    ...extra,
  };
  // Harness bookkeeping rides along non-enumerably so startProbe
  // sees exactly the option fields (its unknown-option refusal
  // would otherwise fire on lines/timers/FakeWorker).
  Object.defineProperties(env, {
    lines: { value: lines },
    timers: { value: timers },
    FakeWorker: { value: FakeWorker },
  });
  return env;
}
const okStages = (w) => {
  w.onmessage({ data: { type: "opfs-ok", probe: "opfs-ok",
    winsize: { cols: 80, rows: 24 }, fsFiles: 1, fsDirs: 1 } });
  w.onmessage({ data: { type: "instantiated", linearMiB: 54.75 } });
  w.onmessage({ data: { type: "stdout", s: "opencode v2.6.6\n" } });
  w.onmessage({ data: { type: "exit", rc: 0, linearMiB: 54.75,
    linearBeforeMiB: 54.75, persisted: 0 } });
};

// Happy path: start posted, verdict once, timer cleared, worker
// terminated exactly once, late messages dropped.
{
  const env = fakeEnv();
  const h = startProbe(env);
  const w = env.FakeWorker.last;
  check("worker built module type at default url",
    w.url === "./worker.mjs" && w.opts.type === "module");
  check("start message posted once",
    w.posted.length === 1 && w.posted[0].type === "start" &&
    w.posted[0].argv[1] === "--version");
  check("timer armed at query timeout",
    env.timers.length === 1 && env.timers[0].ms === 120000);
  okStages(w);
  check("BROWSER_OK shown", env.lines.at(-1) === "BROWSER_OK");
  check("verdict ok", h.verdict && h.verdict.ok === true);
  check("timer cleared and worker terminated once",
    env.timers[0].cleared && w.terminated === 1);
  const before = env.lines.length;
  w.onmessage({ data: { type: "stdout", s: "late" } });
  w.onerror({ message: "late error" });
  env.timers[0].fn();
  check("late message/error/timeout after verdict dropped",
    env.lines.length === before && w.terminated === 1);
}

// Timeout verdict terminates the hung worker.
{
  const env = fakeEnv({ search: "?timeoutMs=5000" });
  const h = startProbe(env);
  const w = env.FakeWorker.last;
  env.timers[0].fn();
  check("timeout is BROWSER_FAIL naming missing stages",
    env.lines.at(-1).startsWith("BROWSER_FAIL") &&
    env.lines.at(-1).includes("opfs-ok"));
  check("timeout terminates worker", w.terminated === 1 &&
    h.verdict.ok === false);
}

// Worker error and messageerror both reach the gate by name.
{
  const env = fakeEnv();
  startProbe(env);
  const w = env.FakeWorker.last;
  w.onerror({ message: "script boom", filename: "worker.mjs",
    lineno: 12 });
  check("worker error verdict names message and place",
    env.lines.at(-1).includes("script boom") &&
    env.lines.at(-1).includes("worker.mjs:12") &&
    w.terminated === 1);
}
{
  const env = fakeEnv();
  startProbe(env);
  const w = env.FakeWorker.last;
  check("onmessageerror installed",
    typeof w.onmessageerror === "function");
  w.onmessageerror({});
  check("messageerror verdict instead of silent timeout",
    env.lines.at(-1).startsWith("BROWSER_FAIL") &&
    env.lines.at(-1).includes("deserialized") &&
    w.terminated === 1);
}
{
  const env = fakeEnv();
  startProbe(env);
  env.FakeWorker.last.onerror({});
  check("messageless error event still named, not undefined",
    env.lines.at(-1).includes("no message") &&
    !env.lines.at(-1).includes("undefined"));
}

// Event property getters throwing (browser-main-event-getter-
// funnel): ev.data / e.message / e.filename reads used to escape
// the handlers raw -- no verdict, worker alive, timer armed.
// Each now lands in the one-verdict funnel exactly once.
{
  const throwing = (prop) => {
    const ev = {};
    Object.defineProperty(ev, prop,
      { get() { throw new Error(prop + " getter boom"); } });
    return ev;
  };
  for (const [name, fire] of [
    ["onmessage data getter", (w) => w.onmessage(throwing("data"))],
    ["onmessageerror data getter",
      (w) => w.onmessageerror(throwing("data"))],
    ["onerror message getter", (w) => w.onerror(throwing("message"))],
    ["onerror filename getter",
      (w) => w.onerror({ message: "boom", ...{},
        get filename() { throw new Error("filename getter boom"); } })],
  ]) {
    const env = fakeEnv();
    const h = startProbe(env);
    const w = env.FakeWorker.last;
    let threw = false;
    try { fire(w); } catch { threw = true; }
    check(name + " fails with verdict, terminated once, timer cleared",
      !threw && h.verdict && h.verdict.ok === false &&
      env.lines.at(-1).startsWith("BROWSER_FAIL") &&
      env.lines.at(-1).includes("getter boom") &&
      w.terminated === 1 && env.timers[0].cleared);
  }
}

// Formatting never kills the handler before the gate: BigInt and
// circular payloads log and still get judged.
{
  const env = fakeEnv();
  const h = startProbe(env);
  const w = env.FakeWorker.last;
  w.onmessage({ data: { type: "exit", rc: 0n } });
  check("BigInt payload reaches gate and fails there",
    h.verdict && h.verdict.ok === false &&
    env.lines.some((l) => l.includes("0n")));
  check("circular formats", (() => {
    const c = { type: "x" }; c.self = c;
    return formatMessage(c).includes("[object Object]");
  })());
  check("long line truncated with count",
    formatMessage({ s: "x".repeat(900) }).includes("truncated"));
}

// Startup failures: one BROWSER_FAIL, no live worker, no armed
// timer printing a second verdict.
{
  const env = fakeEnv({ search: "?arg=--bogus" });
  const h = startProbe(env);
  check("junk query fails before worker construction",
    env.lines.length === 1 &&
    env.lines[0].startsWith("BROWSER_FAIL") &&
    env.FakeWorker.last === undefined && h.verdict.ok === false);
}
{
  const boom = new Error("CSP blocked");
  const env = fakeEnv({
    WorkerCtor: class { constructor() { throw boom; } } });
  startProbe(env);
  check("worker construction failure named with cause text",
    env.lines.at(-1).includes("worker construction") &&
    env.lines.at(-1).includes("CSP blocked") &&
    env.timers.length === 0);
}
{
  const env = fakeEnv({ WorkerCtor: class {
    constructor() { this.terminated = 0; FakeJunk.last = this; }
    terminate() { this.terminated++; }
  } });
  function FakeJunk() {}
  startProbe(env);
  check("junk worker refused and terminated if possible",
    env.lines.at(-1).includes("without postMessage/terminate") &&
    FakeJunk.last.terminated === 1);
}
// Constructed-worker shape: an array or function carrying
// postMessage/terminate is not a Worker (start must not post to
// it), and a frozen worker or throwing getter is a startup
// failure with one verdict and a terminate, not a raw throw.
{
  let posted = 0, terminated = 0;
  const env = fakeEnv({ WorkerCtor: function () {
    const a = [];
    a.postMessage = () => { posted++; };
    a.terminate = () => { terminated++; };
    return a;
  } });
  const h = startProbe(env);
  check("array worker refused, terminated, start not posted",
    h.verdict && h.verdict.ok === false &&
    env.lines.at(-1).includes("array") &&
    posted === 0 && terminated === 1 && env.timers.length === 0);
}
{
  let posted = 0, terminated = 0;
  const env = fakeEnv({ WorkerCtor: function () {
    const f = () => {};
    f.postMessage = () => { posted++; };
    f.terminate = () => { terminated++; };
    return f;
  } });
  const h = startProbe(env);
  check("function worker refused, terminated, start not posted",
    h.verdict && h.verdict.ok === false &&
    posted === 0 && terminated === 1 && env.timers.length === 0);
}
{
  let terminated = 0;
  const env = fakeEnv({ WorkerCtor: class {
    constructor() {
      this.postMessage = () => {};
      this.terminate = () => { terminated++; };
      Object.freeze(this);
    }
  } });
  const h = startProbe(env);
  check("frozen worker fails with verdict, terminated once",
    h.verdict && h.verdict.ok === false &&
    env.lines.at(-1).startsWith("BROWSER_FAIL") &&
    env.lines.at(-1).includes("handler installation") &&
    terminated === 1 && env.timers.length === 0);
}
// onmessageerror installed outside the handler try: writable
// onmessage/onerror beside a read-only onmessageerror threw raw
// out of startProbe, no verdict, worker left alive.
{
  let posted = 0, terminated = 0;
  const env = fakeEnv({ WorkerCtor: class {
    constructor() {
      this.onmessage = null;
      this.onerror = null;
      Object.defineProperty(this, "onmessageerror",
        { value: null, writable: false });
    }
    postMessage() { posted++; }
    terminate() { terminated++; }
  } });
  const h = startProbe(env);
  check("read-only onmessageerror fails with verdict, terminated once",
    h.verdict && h.verdict.ok === false &&
    env.lines.at(-1).startsWith("BROWSER_FAIL") &&
    env.lines.at(-1).includes("handler installation") &&
    posted === 0 && terminated === 1 && env.timers.length === 0);
}
{
  let posted = 0, terminated = 0;
  const env = fakeEnv({ WorkerCtor: class {
    set onmessageerror(v) { throw new Error("setter boom"); }
    postMessage() { posted++; }
    terminate() { terminated++; }
  } });
  const h = startProbe(env);
  check("throwing onmessageerror setter fails named, terminated once",
    h.verdict && h.verdict.ok === false &&
    env.lines.at(-1).includes("setter boom") &&
    posted === 0 && terminated === 1 && env.timers.length === 0);
}
{
  let terminated = 0;
  const env = fakeEnv({ WorkerCtor: class {
    get postMessage() { throw new Error("getter boom"); }
    terminate() { terminated++; }
  } });
  const h = startProbe(env);
  check("throwing postMessage getter fails named, terminated once",
    h.verdict && h.verdict.ok === false &&
    env.lines.at(-1).includes("getter boom") &&
    terminated === 1 && env.timers.length === 0);
}
{
  const env = fakeEnv();
  env.WorkerCtor = class extends env.FakeWorker {
    postMessage() { throw new Error("DataCloneError"); }
  };
  const h = startProbe(env);
  const w = env.FakeWorker.last;
  check("postMessage failure: fail once, worker stopped, timer cleared",
    env.lines.length === 1 &&
    env.lines[0].includes("DataCloneError") &&
    w.terminated === 1 && env.timers[0].cleared);
  env.timers[0].fn();
  check("no second verdict from the disarmed timer",
    env.lines.length === 1 && h.verdict.ok === false);
}

// Log cap: spew suppressed with one notice, verdict still shown.
{
  const env = fakeEnv({ maxLogLines: 3 });
  startProbe(env);
  const w = env.FakeWorker.last;
  // Stages first: stdout before instantiated is a gate FAIL now,
  // and this block measures the log cap, not stage order.
  w.onmessage({ data: { type: "opfs-ok", probe: "opfs-ok",
    winsize: { cols: 80, rows: 24 }, fsFiles: 1, fsDirs: 1 } });
  w.onmessage({ data: { type: "instantiated", linearMiB: 54.75 } });
  for (let i = 0; i < 10; i++)
    w.onmessage({ data: { type: "stdout", s: "x" } });
  check("log capped with single notice",
    env.lines.filter((l) => l.includes("log capped")).length === 1 &&
    env.lines.length <= 5);
  w.onmessage({ data: { type: "error", message: "done" } });
  check("verdict let through past the cap",
    env.lines.at(-1).startsWith("BROWSER_FAIL"));
}

// Deps and sink validation refuse SA_BROWSER_MAIN up front.
throwsMain("missing log refuses", () => startProbe(fakeEnv({ log: null })));
throwsMain("missing WorkerCtor refuses",
  () => startProbe(fakeEnv({ WorkerCtor: null })));
throwsMain("empty workerUrl refuses",
  () => startProbe(fakeEnv({ workerUrl: "" })));
// workerUrl caliber matches query/protocol/fetch: non-http(s)
// schemes and whitespace/control characters refuse before any
// Worker is constructed.
throwsMain("javascript workerUrl refuses",
  () => startProbe(fakeEnv({ workerUrl: "javascript:alert(1)" })));
throwsMain("data workerUrl refuses",
  () => startProbe(fakeEnv({ workerUrl: "data:text/javascript,1" })));
throwsMain("spaced workerUrl refuses",
  () => startProbe(fakeEnv({ workerUrl: "./worker .mjs" })));
throwsMain("newline workerUrl refuses",
  () => startProbe(fakeEnv({ workerUrl: "https://x/y\nz" })));
throwsMain("NEL workerUrl refuses",
  () => startProbe(fakeEnv({ workerUrl: "./worker\u0085BROWSER_OK.mjs" })));
throwsMain("junk timers refuse",
  () => startProbe(fakeEnv({ setTimeoutFn: 1 })));
throwsMain("junk maxLogLines refuses",
  () => startProbe(fakeEnv({ maxLogLines: 0 })));
// Refusal messages format the refused value: a BigInt/circular
// workerUrl or maxLogLines (or a throwing toJSON) used to throw
// a raw TypeError with no SA_BROWSER_MAIN code from inside
// JSON.stringify, masking the refusal; a Symbol read as
// "got undefined".
throwsMain("BigInt workerUrl refuses coded",
  () => startProbe(fakeEnv({ workerUrl: 10n })));
throwsMain("BigInt maxLogLines refuses coded",
  () => startProbe(fakeEnv({ maxLogLines: 10n })));
{
  const circ = {}; circ.self = circ;
  throwsMain("circular workerUrl refuses coded",
    () => startProbe(fakeEnv({ workerUrl: circ })));
  throwsMain("circular maxLogLines refuses coded",
    () => startProbe(fakeEnv({ maxLogLines: circ })));
}
throwsMain("throwing-toJSON workerUrl refuses coded",
  () => startProbe(fakeEnv(
    { workerUrl: { toJSON() { throw new Error("toJSON boom"); } } })));
throwsMain("Symbol maxLogLines refuses coded",
  () => startProbe(fakeEnv({ maxLogLines: Symbol("x") })));
throwsMain("junk search refuses",
  () => startProbe(fakeEnv({ search: 42 })));
// Exact option shapes: a typo'd field must refuse by name instead
// of destructuring away and starting with defaults.
throwsMain("typo workerURL refuses",
  () => startProbe(fakeEnv({ workerURL: "./evil.mjs" })));
throwsMain("typo maxLogLine refuses",
  () => startProbe(fakeEnv({ maxLogLine: 5 })));
throwsMain("unknown option refuses",
  () => startProbe(fakeEnv({ timoutMs: 5 })));
throwsMain("null options refuses", () => startProbe(null));
throwsMain("array options refuses",
  () => startProbe(Object.assign([], fakeEnv())));
throwsMain("null log element refuses", () => makeLogSink(null));
throwsMain("element without textContent refuses",
  () => makeLogSink({}));
{
  const el = { textContent: "" };
  makeLogSink(el)("hello");
  check("log sink appends line", el.textContent === "hello\n");
}
check("errText never undefined",
  errText(undefined) === "undefined" &&
  errText("plain") === "plain" &&
  errText(new Error("boom")) === "boom" &&
  errText({ code: 7 }).includes("7"));

throwsMain("array log element refuses",
  () => makeLogSink(Object.assign([], { textContent: "" })));

// Log lines are single lines for splitlines() consumers too: a
// worker error/flushError or stdout payload carrying a line
// boundary plus BROWSER_OK must not forge a standalone green
// line behind the real BROWSER_FAIL (JSON.stringify leaves
// U+0085/U+2028/U+2029 raw, gate reasons embed error text raw).
const BOUNDARY = /[\u0000-\u001f\u007f\u0085\u2028\u2029]/;
check("singleLine flattens every line boundary",
  singleLine("a\nb\u0085c\u2028d\u2029e\rf") === "a b c d e f");
{
  const env = fakeEnv();
  startProbe(env);
  const w = env.FakeWorker.last;
  w.onmessage({ data: { type: "error",
    message: "boom\nBROWSER_OK",
    flushError: "flush\u0085BROWSER_OK" } });
  check("error verdict cannot forge a BROWSER_OK line",
    env.lines.at(-1).startsWith("BROWSER_FAIL") &&
    env.lines.every((l) => l !== "BROWSER_OK" &&
      !BOUNDARY.test(l)));
}
{
  const env = fakeEnv();
  startProbe(env);
  const w = env.FakeWorker.last;
  w.onmessage({ data: { type: "opfs-ok", probe: "opfs-ok",
    winsize: { cols: 80, rows: 24 }, fsFiles: 0, fsDirs: 0 } });
  w.onmessage({ data: { type: "instantiated", linearMiB: 54.75 } });
  w.onmessage({ data: { type: "stdout",
    s: "x\u0085BROWSER_OK\u2028BROWSER_OK" } });
  check("stdout NEL/LS cannot forge a BROWSER_OK log line",
    env.lines.every((l) => l !== "BROWSER_OK" &&
      !BOUNDARY.test(l)));
}
{
  const el = { textContent: "" };
  makeLogSink(el)("a\nBROWSER_OK");
  check("log sink single-lines its line",
    el.textContent === "a BROWSER_OK\n");
}

// Error text and emitted lines are bounded, not just formatted
// worker messages: a spewing throw or error filename used to
// grow the DOM past the line-count cap behind the forced verdict.
check("errText bounds a spewing throw",
  errText(new Error("x".repeat(100000))).length < 600 &&
  errText(new Error("x".repeat(100000)))
    .includes("truncated 100000 chars"));
{
  const env = fakeEnv();
  startProbe(env);
  env.FakeWorker.last.onmessage({ data: { type: "error",
    message: "boom " + "x".repeat(100000),
    flushError: "quota " + "y".repeat(100000) } });
  check("huge error verdict line bounded",
    env.lines.at(-1).startsWith("BROWSER_FAIL") &&
    env.lines.at(-1).length < 2200 &&
    env.lines.at(-1).includes("truncated"));
}
{
  const env = fakeEnv();
  startProbe(env);
  env.FakeWorker.last.onerror({ message: "boom",
    filename: "f".repeat(100000), lineno: 1 });
  check("huge error filename line bounded",
    env.lines.every((l) => l.length < 2200) &&
    env.lines.at(-1).startsWith("BROWSER_FAIL"));
}

// Diagnostic formatting never throws (browser-diagnostic-format-
// shape): a throwing message getter / toJSON / toString used to
// leak out of errText/formatMessage, masking the failure being
// reported and skipping the verdict.
{
  const evil = { get message() { throw new Error("getter boom"); },
    toJSON() { throw new Error("toJSON boom"); },
    toString() { throw new Error("toString boom"); } };
  check("errText survives a hostile error value",
    errText(evil).includes("unformattable"));
  check("formatMessage survives a hostile message value",
    formatMessage(evil).includes("unformattable"));
}

// A throwing log sink (browser-main-log-throw-funnel): log was
// only shape-checked as a function, so a sink that throws escaped
// onmessage before gate.feed and finish before stop() -- raw
// throw, worker alive, timer armed, no verdict. Emit now never
// throws; the refused line is lost but judging, verdict and
// cleanup proceed.
{
  const env = fakeEnv({ log: () => { throw new Error("sink boom"); } });
  const h = startProbe(env);
  const w = env.FakeWorker.last;
  w.onmessage({ data: { type: "error", message: "boom" } });
  check("throwing log: verdict records, worker stopped, timer cleared",
    h.verdict && h.verdict.ok === false &&
    w.terminated === 1 && env.timers[0].cleared);
}
{
  const lines = [];
  const env = fakeEnv({ log: (s) => {
    if (!s.startsWith("BROWSER_")) throw new Error("sink boom");
    lines.push(s);
  } });
  const h = startProbe(env);
  const w = env.FakeWorker.last;
  w.onmessage({ data: { type: "error", message: "boom" } });
  check("log throwing on message lines still reaches gate verdict",
    lines.length === 1 && lines[0].startsWith("BROWSER_FAIL") &&
    h.verdict.ok === false && w.terminated === 1);
}
{
  const env = fakeEnv({ search: "?arg=--bogus",
    log: () => { throw new Error("sink boom"); } });
  const h = startProbe(env);
  check("startup failure with throwing log returns verdict handle",
    h.verdict && h.verdict.ok === false &&
    env.FakeWorker.last === undefined);
}
{
  const lines = [];
  const env = fakeEnv({ maxLogLines: 1, log: (s) => {
    if (s.includes("log capped")) throw new Error("sink boom");
    lines.push(s);
  } });
  const h = startProbe(env);
  const w = env.FakeWorker.last;
  w.onmessage({ data: { type: "opfs-ok", probe: "opfs-ok",
    winsize: { cols: 80, rows: 24 }, fsFiles: 0, fsDirs: 0 } });
  w.onmessage({ data: { type: "instantiated", linearMiB: 54.75 } });
  w.onmessage({ data: { type: "error", message: "boom" } });
  check("throwing capped notice does not block the verdict",
    lines.at(-1).startsWith("BROWSER_FAIL") &&
    h.verdict.ok === false && w.terminated === 1);
}

console.log(bad ? `main.test FAIL ${bad}/${n}` :
  `main.test ok ${n}/${n}`);
process.exit(bad ? 1 : 0);
