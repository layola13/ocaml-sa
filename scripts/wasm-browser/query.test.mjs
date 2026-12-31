// node scripts/wasm-browser/query.test.mjs
import { parseProbeQuery, DEFAULT_TIMEOUT_MS } from "./query.mjs";

let n = 0, bad = 0;
const check = (name, cond) => {
  n++;
  if (!cond) { bad++; console.log("FAIL", name); }
};
const throws = (name, fn) => {
  try { fn(); check(name, false); }
  catch (e) { check(name, e && e.code === "SA_BROWSER_QUERY"); }
};

// Defaults identical to the old inline parsing.
{
  const p = parseProbeQuery("");
  check("defaults: --version, 120s, 80x24, default URLs",
    p.arg === "--version" && p.timeoutMs === DEFAULT_TIMEOUT_MS &&
    p.winsize.cols === 80 && p.winsize.rows === 24 &&
    p.wasmUrl === "./ococ.wasm" && p.glueUrl === "./glue.mjs" &&
    p.hostUrl === "../wasm-ci/host.mjs" && p.stdin === "");
  check("start message shape matches worker protocol",
    p.start.type === "start" && p.start.argv.join(" ") === "ococ --version" &&
    p.start.wasmUrl === p.wasmUrl && p.start.stdin === "");
  check("version expect matches banner, not usage text",
    p.expect.test("opencode v2.6.6") && !p.expect.test("usage: ococ"));
  const h = parseProbeQuery("?arg=--help");
  check("--help expect derived from arg",
    h.arg === "--help" && h.expect.test("Usage: ococ [options]") &&
    h.start.argv[1] === "--help");
  check("URLSearchParams input accepted",
    parseProbeQuery(new URLSearchParams("arg=--help")).arg === "--help");
}
// arg: unknown values used to run and fail against the wrong banner.
throws("arg typo refuses", () => parseProbeQuery("arg=--versoin"));
throws("arg empty refuses, no silent default",
  () => parseProbeQuery("arg="));
throws("arg arbitrary flag refuses",
  () => parseProbeQuery("arg=--serve"));
// timeoutMs: negative armed an immediate false timeout, huge values
// overflow the browser timer, junk silently became the default.
check("timeoutMs in range accepted",
  parseProbeQuery("timeoutMs=5000").timeoutMs === 5000);
throws("timeoutMs negative refuses",
  () => parseProbeQuery("timeoutMs=-5"));
throws("timeoutMs zero refuses", () => parseProbeQuery("timeoutMs=0"));
throws("timeoutMs junk refuses, no silent default",
  () => parseProbeQuery("timeoutMs=abc"));
throws("timeoutMs float refuses",
  () => parseProbeQuery("timeoutMs=1.5"));
throws("timeoutMs overflow refuses",
  () => parseProbeQuery("timeoutMs=99999999999"));
throws("timeoutMs empty refuses", () => parseProbeQuery("timeoutMs="));
// URLs: empty silently fell back; dangerous schemes reach dynamic
// import / fetch on the main thread's say-so.
check("relative and https URLs accepted",
  parseProbeQuery("wasm=../x.wasm&glue=https://example.com/g.mjs")
    .glueUrl === "https://example.com/g.mjs");
throws("wasm empty refuses, no silent default",
  () => parseProbeQuery("wasm="));
throws("glue javascript: scheme refuses",
  () => parseProbeQuery("glue=" + encodeURIComponent("javascript:alert(1)")));
throws("host data: scheme refuses",
  () => parseProbeQuery("host=" + encodeURIComponent("data:text/javascript,x")));
throws("wasm whitespace refuses",
  () => parseProbeQuery("wasm=" + encodeURIComponent("./a b.wasm")));
throws("wasm NEL refuses",
  () => parseProbeQuery("wasm=" +
    encodeURIComponent("./a\u0085BROWSER_OK.wasm")));
// winsize via query, validated by the same protocol rule.
check("cols/rows accepted",
  parseProbeQuery("cols=120&rows=40").winsize.cols === 120);
check("cols alone keeps default rows",
  parseProbeQuery("cols=100").winsize.rows === 24);
throws("cols zero refuses", () => parseProbeQuery("cols=0"));
throws("rows junk refuses", () => parseProbeQuery("rows=tall"));
// stdin cap and parameter hygiene.
check("stdin passed through",
  parseProbeQuery("stdin=hello").stdin === "hello");
throws("stdin over cap refuses",
  () => parseProbeQuery("stdin=" + "x".repeat(65537)));
throws("unknown parameter refuses (typo would be ignored)",
  () => parseProbeQuery("timoutMs=5000"));
throws("duplicate parameter refuses",
  () => parseProbeQuery("arg=--help&arg=--version"));

// Input shape: only a string or URLSearchParams. A plain object or
// empty array used to read as an empty query and silently run the
// default probe; a tuple array threw a bare TypeError with no code;
// null/numbers were misreported as unknown parameters.
throws("object search refuses, no silent default probe",
  () => parseProbeQuery({}));
throws("empty array search refuses, no silent default probe",
  () => parseProbeQuery([]));
throws("tuple array search refuses with code, not bare TypeError",
  () => parseProbeQuery([["arg", "--help"]]));
throws("null search refuses by shape", () => parseProbeQuery(null));
throws("number search refuses by shape", () => parseProbeQuery(123));
throws("boolean search refuses by shape", () => parseProbeQuery(true));
check("omitted search still defaults",
  parseProbeQuery().arg === "--version");

// out and start hold separate argv/winsize copies: mutating one
// side after parse must not rewrite the validated probe the other
// side carries (argv --help -> --version beside the --help
// expectation read BROWSER_OK off the version banner).
{
  const p = parseProbeQuery("arg=--help&cols=100&rows=40");
  p.argv[1] = "--version";
  p.winsize.cols = 999999;
  check("mutating out does not rewrite start",
    p.start.argv[1] === "--help" && p.start.winsize.cols === 100 &&
    p.start.winsize.rows === 40);
  const q = parseProbeQuery("");
  q.start.argv[1] = "--help";
  q.start.winsize.rows = -5;
  check("mutating start does not rewrite out",
    q.argv[1] === "--version" && q.winsize.rows === 24);
  check("start argv/winsize are copies, not aliases",
    p.argv !== p.start.argv && p.winsize !== p.start.winsize);
}

// Refusal formatting funnel: a huge refused key/arg/timeoutMs/URL/
// scheme used to enter the message unbounded (5000 chars in,
// 5101-char message out), and JSON.stringify left U+0085/U+2028/
// U+2029 raw in the message, forging a log line for splitlines()
// consumers -- the header's own threat, through the error path.
{
  const refusal = (fn) => {
    try { fn(); } catch (e) { return e; }
    return null;
  };
  const huge = "x".repeat(5000);
  const bounded = (name, fn) => {
    const e = refusal(fn);
    check(name, e && e.code === "SA_BROWSER_QUERY" &&
      e.message.length < 700 && e.message.includes("[truncated"));
  };
  bounded("huge unknown key refusal is bounded",
    () => parseProbeQuery(huge + "=1"));
  bounded("huge arg refusal is bounded",
    () => parseProbeQuery("arg=" + huge));
  bounded("huge non-digit timeoutMs refusal is bounded",
    () => parseProbeQuery("timeoutMs=" + huge));
  bounded("huge out-of-range timeoutMs refusal is bounded",
    () => parseProbeQuery("timeoutMs=" + "9".repeat(5000)));
  bounded("huge whitespace URL refusal is bounded",
    () => parseProbeQuery("wasm=" + huge + "%20b"));
  bounded("huge scheme refusal is bounded",
    () => parseProbeQuery("wasm=" + "a".repeat(5000) + ":x"));
  const escaped = (name, fn, raw, literal) => {
    const e = refusal(fn);
    check(name, e && e.code === "SA_BROWSER_QUERY" &&
      !e.message.includes(raw) && e.message.includes(literal));
  };
  escaped("NEL in refused URL is escaped, no raw line break",
    () => parseProbeQuery("wasm=a%C2%85b"), "\u0085", "\\u0085");
  escaped("U+2028 in refused arg is escaped, no raw line break",
    () => parseProbeQuery("arg=a%E2%80%A8b"), "\u2028", "\\u2028");
  escaped("NEL in unknown key is escaped, no raw line break",
    () => parseProbeQuery("a%C2%85b=1"), "\u0085", "\\u0085");
}

console.log("query.test: " + (n - bad) + "/" + n + " ok");
if (bad) process.exit(1);
