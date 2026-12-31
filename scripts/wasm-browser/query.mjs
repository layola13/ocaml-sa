// Probe-page query parsing, pure and node-testable.
//
// U+0085 (NEL) is named explicitly in the control classes below:
// JS \s covers U+2028/U+2029 but not NEL, while log consumers
// splitting with Python splitlines() break on all three, so a
// NEL inside a URL/argv/name could forge a fresh log line.
//
// Before this, index.html parsed location.search inline and silently:
// timeoutMs went through Number(q) || 120000, so a negative value
// armed an immediate false timeout, a huge value overflowed the
// browser timer back to ~1ms, and junk quietly became the default;
// any arg value still got judged against the --version banner, so a
// typo read as a guest failure; empty wasm/glue/host values silently
// fell back to defaults; an unknown parameter (a typo'd timeoutMs)
// was ignored outright. This module is the main-thread boundary,
// mirroring protocol.mjs on the worker side: every parameter is
// validated, violations throw SA_BROWSER_QUERY, and the page reports
// BROWSER_FAIL naming the bad parameter instead of running a probe
// the caller did not ask for.
//
// Refusal messages format the refused value through a bounded
// funnel (browser-query-refuse-value-format-funnel): bare
// JSON.stringify (and one bare concatenation) let a huge unknown
// key, arg, timeoutMs, URL or scheme enter the message unbounded
// (5000 chars in, 5101-char message out), and JSON.stringify
// leaves U+0085/U+2028/U+2029 unescaped, so a refused value
// carrying one put a raw line-break character into the refusal --
// exactly the log-line forgery the control classes above exist to
// prevent, re-entering through the error path. Values here are
// always strings, so the BigInt/circular masking the sibling
// funnels guard against cannot occur; unboundedness and the
// unescaped line breaks were the live defects.
import { validateWinsize, DEFAULT_WINSIZE } from "./protocol.mjs";

export const DEFAULT_TIMEOUT_MS = 120000;
const MIN_TIMEOUT_MS = 1000;
const MAX_TIMEOUT_MS = 600000; // setTimeout overflows past 2^31-1
const MAX_STDIN_CHARS = 65536;
const KNOWN = new Set(["arg", "timeoutMs", "wasm", "glue", "host",
  "cols", "rows", "stdin"]);
// The probe page exists to prove --version/--help in Chrome; the
// gate expectation is derived from the arg here so the two can never
// drift apart. Anything else refuses loudly instead of being judged
// against the wrong banner.
const ARGS = new Map([
  ["--version", /opencode v[0-9]/i],
  ["--help", /usage|opencode/i],
]);

function refuse(message) {
  throw Object.assign(new Error("browser probe query: " + message),
    { code: "SA_BROWSER_QUERY" });
}

const MAX_DIAG_CHARS = 500;
const boundChars = (s) => s.length > MAX_DIAG_CHARS
  ? s.slice(0, MAX_DIAG_CHARS) + "...[truncated " + s.length + " chars]"
  : s;

// A refused value as bounded diagnostic text. Never throws, and
// U+0085/U+2028/U+2029 come out as \uXXXX literals:
// JSON.stringify leaves those three unescaped, so a refused key,
// arg or URL carrying one used to put a raw line-break character
// into the refusal message, forging a fresh log line for
// splitlines()-style consumers; a huge value entered unbounded
// (same caliber as protocol.mjs, plus the line-break escaping
// this module's own header promises).
function describeValue(v) {
  try {
    if (typeof v === "bigint")
      return boundChars(v.toString() + "n");
    const s = JSON.stringify(v, (_k, val) =>
      typeof val === "bigint" ? val.toString() + "n" :
      typeof val === "symbol" || typeof val === "function"
        ? typeof val : val);
    if (s !== undefined)
      return boundChars(s.replace(/[\u0085\u2028\u2029]/g,
        (c) => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0")));
  } catch { /* fall through to the type name */ }
  return typeof v;
}

function intField(q, k, fallback, min, max) {
  const v = q.get(k);
  if (v === null) return fallback;
  if (!/^[0-9]+$/.test(v))
    refuse(k + " must be a decimal integer, got " + describeValue(v));
  const n = Number(v);
  if (n < min || n > max)
    refuse(k + " must be in " + min + ".." + max + ", got " +
      describeValue(v));
  return n;
}

function urlField(q, k, fallback) {
  const v = q.get(k);
  if (v === null) return fallback;
  if (v.length === 0)
    refuse(k + " must be a non-empty URL, got empty string");
  if (/[\s\x00-\x1f\x7f\u0085]/.test(v))
    refuse(k + " must not contain whitespace or control characters, got " +
      describeValue(v));
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(v);
  if (scheme && !/^https?$/i.test(scheme[1]))
    refuse(k + " scheme " + describeValue(scheme[1]) +
      " refused; relative, http or https only");
  return v;
}

// search: a query string (with or without "?") or URLSearchParams.
// Anything else refuses by shape: URLSearchParams itself would take
// a plain object or empty array as an empty iterable and silently
// run the default probe, a tuple array would throw a bare TypeError
// with no code, and null/numbers would be misreported as an unknown
// parameter named after the value. Returns everything index.html
// needs, including the start message for the worker, so the page
// itself holds no parsing logic.
export function parseProbeQuery(search = "") {
  if (typeof search !== "string" &&
      !(search instanceof URLSearchParams))
    refuse("search must be a query string or URLSearchParams, got " +
      (search === null ? "null"
        : Array.isArray(search) ? "array" : typeof search) +
      "; refusing to run the default probe on a malformed input");
  const q = search instanceof URLSearchParams
    ? search : new URLSearchParams(search);
  for (const k of q.keys()) {
    if (!KNOWN.has(k))
      refuse("unknown parameter " + describeValue(k) +
        "; known: " + [...KNOWN].join(", "));
    if (q.getAll(k).length > 1)
      refuse("duplicate parameter " + describeValue(k) +
        "; first-wins would hide the second value");
  }
  const arg = q.get("arg") ?? "--version";
  if (!ARGS.has(arg))
    refuse("arg must be one of " + [...ARGS.keys()].join(", ") +
      ", got " + describeValue(arg));
  const stdin = q.get("stdin") ?? "";
  if (stdin.length > MAX_STDIN_CHARS)
    refuse("stdin is " + stdin.length + " chars, cap is " +
      MAX_STDIN_CHARS + "; pre-queued input is for batch probes");
  const winsize = validateWinsize({
    cols: intField(q, "cols", DEFAULT_WINSIZE.cols, 1, 10000),
    rows: intField(q, "rows", DEFAULT_WINSIZE.rows, 1, 10000),
  }, "query winsize");
  const out = {
    arg,
    expect: ARGS.get(arg),
    timeoutMs: intField(q, "timeoutMs", DEFAULT_TIMEOUT_MS,
      MIN_TIMEOUT_MS, MAX_TIMEOUT_MS),
    wasmUrl: urlField(q, "wasm", "./ococ.wasm"),
    glueUrl: urlField(q, "glue", "./glue.mjs"),
    hostUrl: urlField(q, "host", "../wasm-ci/host.mjs"),
    argv: ["ococ", arg],
    winsize,
    stdin,
  };
  // start crosses to the worker as its own message, so it holds
  // copies: sharing argv/winsize with out let a post-parse write
  // to either side rewrite the validated probe (argv --help ->
  // --version beside the --help expectation, winsize cols past
  // the validated cap) with no refusal.
  out.start = { type: "start", wasmUrl: out.wasmUrl,
    glueUrl: out.glueUrl, hostUrl: out.hostUrl, argv: [...out.argv],
    winsize: { ...out.winsize }, stdin: out.stdin };
  return out;
}
