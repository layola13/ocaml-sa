// node scripts/wasm-browser/protocol.test.mjs
import { makeWorkerProtocol, validateStart, validateWinsize,
  stdinBytes, MAX_STDIN_QUEUE_BYTES,
  DEFAULT_WINSIZE } from "./protocol.mjs";

let n = 0, bad = 0;
const check = (name, cond) => {
  n++;
  if (!cond) { bad++; console.log("FAIL", name); }
};
const throws = (name, fn, code = "SA_BROWSER_PROTOCOL") => {
  try { fn(); check(name, false); }
  catch (e) { check(name, e && e.code === code); }
};
const start = (extra = {}) => ({ type: "start", wasmUrl: "./ococ.wasm",
  glueUrl: "./glue.mjs", hostUrl: "../wasm-ci/host.mjs", ...extra });
const text = (b) => new TextDecoder().decode(b);

// Happy path + defaults.
{
  const p = makeWorkerProtocol();
  check("starts idle, default winsize",
    p.phase === "idle" && p.winsize().cols === 80 && p.winsize().rows === 24);
  const a = p.handle(start());
  check("start accepted once, argv defaults to --version",
    a.kind === "start" && a.start.argv.join(" ") === "ococ --version" &&
    a.start.terminal === false && p.phase === "running");
  p.markDone();
  check("markDone lands done", p.phase === "done");
}
// Duplicate start refuses in both running and done (old code re-ran
// the whole guest).
{
  const p = makeWorkerProtocol();
  p.handle(start());
  throws("second start while running refuses", () => p.handle(start()));
  p.markDone();
  throws("second start after done refuses", () => p.handle(start()));
  throws("stdin after done refuses, not vanish",
    () => p.handle({ type: "stdin", data: "x" }));
  throws("winsize after done refuses",
    () => p.handle({ type: "winsize", winsize: { cols: 1, rows: 1 } }));
}
// Unknown / malformed messages refuse (old code silently ignored).
{
  const p = makeWorkerProtocol();
  throws("unknown type refuses", () => p.handle({ type: "bogus" }));
  throws("null message refuses", () => p.handle(null));
  throws("typeless message refuses", () => p.handle({}));
  check("refusals leave phase idle", p.phase === "idle");
}
// A refused start leaves idle: corrected start still runs.
{
  const p = makeWorkerProtocol();
  throws("start without glueUrl refuses",
    () => p.handle(start({ glueUrl: undefined })));
  throws("start with empty wasmUrl refuses",
    () => p.handle(start({ wasmUrl: "" })));
  throws("start with non-string hostUrl refuses",
    () => p.handle(start({ hostUrl: 42 })));
  check("still idle after refused starts", p.phase === "idle");
  check("corrected start runs", p.handle(start()).kind === "start");
}
// argv / terminal validation.
throws("argv empty refuses", () => validateStart(start({ argv: [] })));
throws("argv non-string member refuses",
  () => validateStart(start({ argv: ["ococ", 7] })));
throws("argv empty argv0 refuses",
  () => validateStart(start({ argv: ["", "--help"] })));
throws("terminal non-boolean refuses",
  () => validateStart(start({ terminal: "yes" })));
{
  const argv = ["ococ", "--help"];
  const s = validateStart(start({ argv, terminal: true }));
  argv.push("mutated");
  check("argv copied, terminal kept",
    s.argv.join(" ") === "ococ --help" && s.terminal === true);
}
// winsize validation table.
for (const [name, w] of [["zero cols", { cols: 0, rows: 24 }],
    ["negative rows", { cols: 80, rows: -1 }],
    ["float cols", { cols: 80.5, rows: 24 }],
    ["string cols", { cols: "80", rows: 24 }],
    ["missing rows", { cols: 80 }],
    ["huge cols", { cols: 10001, rows: 24 }],
    ["null winsize", null]])
  throws("winsize " + name + " refuses", () => validateWinsize(w));
check("winsize exact shape kept",
  JSON.stringify(validateWinsize({ cols: 120, rows: 40 })) ===
  JSON.stringify({ cols: 120, rows: 40 }));
// stdin queue semantics: order, drain=EOF, unread prepends.
{
  const p = makeWorkerProtocol();
  p.handle({ type: "stdin", data: "ab" });
  p.handle(start({ stdin: "cd" })); // start stdin queues after earlier
  p.handle({ type: "stdin", data: new TextEncoder().encode("ef") });
  check("queue drains in post order", text(p.readStdin()) === "abcdef");
  check("drained queue reads EOF (empty)", p.readStdin().length === 0);
  p.handle({ type: "stdin", data: "gh" });
  p.unreadStdin(new TextEncoder().encode("AB"));
  check("unread prepends before queued", text(p.readStdin()) === "ABgh");
}
// stdin byte shapes: view offset respected, copies isolated, junk loud.
{
  const buf = new Uint8Array([0, 104, 105, 0]); // "hi" at offset 1
  const view = new Uint8Array(buf.buffer, 1, 2);
  const got = stdinBytes(view);
  buf[1] = 88;
  check("view offset respected and copied", text(got) === "hi");
  check("ArrayBuffer accepted",
    text(stdinBytes(new TextEncoder().encode("ok").buffer)) === "ok");
  check("empty string is empty stdin, not an error",
    stdinBytes("").length === 0);
  for (const [name, data] of [["number", 5], ["object", {}],
      ["null", null], ["undefined", undefined], ["boolean", true]])
    throws("stdin " + name + " refuses (was silent zero bytes)",
      () => stdinBytes(data));
  const p = makeWorkerProtocol();
  throws("start.stdin junk refuses",
    () => p.handle(start({ stdin: 5 })));
  check("junk start.stdin leaves idle", p.phase === "idle");
}
// winsize updates before/during run; winsize() hands out a copy.
{
  const p = makeWorkerProtocol();
  p.handle({ type: "winsize", winsize: { cols: 100, rows: 30 } });
  p.handle(start({ winsize: { cols: 90, rows: 25 } }));
  check("start winsize wins over earlier post",
    p.winsize().cols === 90 && p.winsize().rows === 25);
  p.handle({ type: "winsize", winsize: { cols: 110, rows: 35 } });
  const w = p.winsize(); w.cols = 1;
  check("mid-run winsize applies, copy isolated",
    p.winsize().cols === 110 && p.winsize().rows === 35);
}
// Exact message shapes: unknown fields refuse by name instead of
// vanishing (a typo'd stdinn dropped pre-queued input silently),
// URLs follow the query rule, argv refuses control characters.
throws("start unknown field refuses",
  () => validateStart(start({ stdinn: "hello" })));
throws("start javascript: glueUrl refuses",
  () => validateStart(start({ glueUrl: "javascript:alert(1)" })));
throws("start padded wasmUrl refuses",
  () => validateStart(start({ wasmUrl: " ./ococ.wasm " })));
throws("start data: hostUrl refuses",
  () => validateStart(start({ hostUrl: "data:text/javascript,x" })));
check("https URL accepted",
  validateStart(start({ wasmUrl: "https://example.invalid/o.wasm" }))
    .wasmUrl.startsWith("https://"));
throws("argv control character refuses",
  () => validateStart(start({ argv: ["ococ", "--ver\u0000sion"] })));
// U+0085/U+2028 are line boundaries to splitlines() log consumers
// but JS \s misses U+0085 and the argv class had no \s at all.
throws("argv NEL refuses",
  () => validateStart(start({ argv: ["ococ", "--version\u0085BROWSER_OK"] })));
throws("argv U+2028 refuses",
  () => validateStart(start({ argv: ["ococ", "--version\u2028BROWSER_OK"] })));
throws("start NEL wasmUrl refuses",
  () => validateStart(start({ wasmUrl: "./a\u0085BROWSER_OK.wasm" })));
{
  const p = makeWorkerProtocol();
  throws("stdin unknown field refuses",
    () => p.handle({ type: "stdin", data: "a", extra: 1 }));
  throws("winsize unknown field refuses",
    () => p.handle({ type: "winsize",
      winsize: { cols: 80, rows: 24 }, extra: 1 }));
  check("refused posts queued nothing", p.readStdin().length === 0);
}
// Stdin queue cap: over-cap post refuses whole, queue untouched;
// exactly-at-cap fits; a refused start leaves phase and winsize.
{
  const p = makeWorkerProtocol();
  p.handle({ type: "stdin", data: "x".repeat(MAX_STDIN_QUEUE_BYTES) });
  throws("one byte over cap refuses",
    () => p.handle({ type: "stdin", data: "y" }));
  check("at-cap queue intact after refusal",
    p.readStdin().length === MAX_STDIN_QUEUE_BYTES);
  const q = makeWorkerProtocol();
  throws("oversize start.stdin refuses",
    () => q.handle(start({ stdin: "x".repeat(MAX_STDIN_QUEUE_BYTES + 1),
      winsize: { cols: 111, rows: 33 } })));
  check("oversize start leaves idle, winsize and queue untouched",
    q.phase === "idle" && q.winsize().cols === 80 &&
    q.readStdin().length === 0);
  check("corrected start still runs", q.handle(start()).kind === "start");
}

// Winsize exactness: unknown inner field (col for cols) and array
// shape refuse instead of silently keeping the read size; the
// exported default is frozen so no importer can rewrite every new
// protocol's initial size.
throws("winsize unknown inner field refuses",
  () => validateWinsize({ cols: 80, rows: 24, col: 120 }));
{
  const a = []; a.cols = 80; a.rows = 24;
  throws("array winsize refuses", () => validateWinsize(a));
  const p = makeWorkerProtocol();
  throws("winsize message unknown inner field refuses",
    () => p.handle({ type: "winsize",
      winsize: { cols: 80, rows: 24, col: 120 } }));
  check("refused winsize left size untouched",
    p.winsize().cols === 80 && p.winsize().rows === 24);
}
check("DEFAULT_WINSIZE frozen at 80x24",
  Object.isFrozen(DEFAULT_WINSIZE) &&
  DEFAULT_WINSIZE.cols === 80 && DEFAULT_WINSIZE.rows === 24);
{
  let threw = false;
  try { DEFAULT_WINSIZE.cols = 999; } catch { threw = true; }
  check("mutating DEFAULT_WINSIZE throws, default intact",
    threw && makeWorkerProtocol().winsize().cols === 80);
}

// markDone misuse is loud, not a silent phase jump.
throws("markDone while idle refuses", () => makeWorkerProtocol().markDone());

// Array message refuses: typeof [] is object, so an array carrying
// type/data used to queue stdin like a real message.
{
  const p = makeWorkerProtocol();
  throws("array stdin message refuses",
    () => p.handle(Object.assign([], { type: "stdin", data: "hi" })));
  check("refused array stdin queued nothing",
    p.readStdin().length === 0 && p.phase === "idle");
}

// Start winsize must not alias the internal size: mutating the
// returned start.winsize after handle used to rewrite the
// protocol's size to unvalidated values with no winsize message,
// and a later winsize message must not rewrite the returned start.
{
  const p = makeWorkerProtocol();
  const r = p.handle(start({ winsize: { cols: 100, rows: 40 } }));
  r.start.winsize.cols = 999999;
  r.start.winsize.rows = -5;
  check("mutating returned start.winsize leaves protocol size intact",
    p.winsize().cols === 100 && p.winsize().rows === 40);
  p.handle({ type: "winsize", winsize: { cols: 120, rows: 50 } });
  check("winsize message does not rewrite returned start.winsize",
    r.start.winsize.cols === 999999 && p.winsize().cols === 120);
}

// Refusal messages format the refused value through a
// never-throwing bounded funnel
// (browser-protocol-refuse-value-format-funnel): bare
// JSON.stringify on a BigInt/circular winsize col, URL, argv
// element or terminal (or a throwing toJSON) used to throw raw
// with no SA_BROWSER_PROTOCOL code and mask the refusal, a Symbol
// read as got undefined (null nested in argv), and a huge
// unknown-field key, URL, scheme, argv or message type entered
// the message unbounded.
{
  const circ = {}; circ.self = circ;
  const evil = { toJSON() { throw new Error("toJSON boom"); } };
  const huge = "x".repeat(5000);
  const refuses = (fn) => {
    try { fn(); return null; }
    catch (e) {
      return e && e.code === "SA_BROWSER_PROTOCOL" ? e.message : null;
    }
  };
  const coded = (name, fn) => check(name, refuses(fn) !== null);
  const bounded = (name, fn) => {
    const m = refuses(fn);
    check(name, m !== null && m.length < 1000);
  };
  coded("winsize cols BigInt refuses coded",
    () => validateWinsize({ cols: 10n, rows: 24 }));
  coded("winsize cols circular refuses coded",
    () => validateWinsize({ cols: circ, rows: 24 }));
  coded("winsize cols throwing toJSON refuses coded",
    () => validateWinsize({ cols: evil, rows: 24 }));
  coded("winsize cols Symbol refuses coded, named not undefined",
    () => validateWinsize({ cols: Symbol("c"), rows: 24 }));
  bounded("winsize huge unknown key refuses bounded",
    () => validateWinsize({ cols: 80, rows: 24, [huge]: 1 }));
  coded("url BigInt refuses coded",
    () => validateStart(start({ wasmUrl: 10n })));
  coded("url circular refuses coded",
    () => validateStart(start({ wasmUrl: circ })));
  coded("url Symbol refuses coded, named not undefined",
    () => validateStart(start({ wasmUrl: Symbol("u") })));
  bounded("url huge whitespace string refuses bounded",
    () => validateStart(start({ wasmUrl: "a b" + huge })));
  bounded("url huge scheme refuses bounded",
    () => validateStart(start({ wasmUrl: huge + ":x" })));
  bounded("start huge unknown key refuses bounded",
    () => validateStart(start({ [huge]: 1 })));
  coded("argv BigInt element refuses coded",
    () => validateStart(start({ argv: ["ococ", 10n] })));
  coded("argv circular element refuses coded",
    () => validateStart(start({ argv: ["ococ", circ] })));
  check("argv Symbol element named, not null", (() => {
    const m = refuses(() =>
      validateStart(start({ argv: ["ococ", Symbol("a")] })));
    return m !== null && m.includes('"symbol"') && !m.includes("null");
  })());
  bounded("argv huge control string refuses bounded",
    () => validateStart(start({ argv: ["ococ", "\x01" + huge] })));
  coded("terminal BigInt refuses coded",
    () => validateStart(start({ terminal: 1n })));
  coded("terminal circular refuses coded",
    () => validateStart(start({ terminal: circ })));
  coded("terminal Symbol refuses coded, named not undefined",
    () => validateStart(start({ terminal: Symbol("t") })));
  bounded("unknown type huge refuses bounded",
    () => makeWorkerProtocol().handle({ type: huge }));
}

console.log(n - bad + "/" + n + " protocol checks passed");
if (bad) process.exit(1);
