// Worker message protocol, pure and node-testable.
//
// U+0085 (NEL) is named explicitly in the control classes below:
// JS \s covers U+2028/U+2029 but not NEL, while log consumers
// splitting with Python splitlines() break on all three, so a
// NEL inside a URL/argv/name could forge a fresh log line.
//
// Before this, worker.mjs handled messages inline and silently: an
// unknown type was ignored, a second start re-ran the whole guest
// (OPFS probe, second instance), winsize/argv/URLs went to the host
// unvalidated, and stdin posted as a number/object was swallowed by
// new Uint8Array(data) into zero bytes. Every one of those reads as
// a mysterious hang or false shape downstream instead of a loud
// refusal at the boundary. This module is the boundary: validate
// every message, run an idle -> running -> done state machine, and
// throw SA_BROWSER_PROTOCOL on any violation. The worker posts that
// as an error message, which the gate turns into BROWSER_FAIL.
//
// stdin semantics are unchanged (no SAB): bytes are pre-posted and
// queued, the synchronous guest read drains the queue, empty reads
// as EOF. Stdin/winsize may arrive before or during the run; after
// done they refuse loudly rather than vanish.
//
// Message shapes are exact (browser-protocol-start-shape-loud): an
// unknown field refuses by name instead of vanishing (a typo'd
// stdinn used to drop the pre-queued input silently), the three
// start URLs follow the query.mjs rule (no whitespace/control, only
// relative/http/https schemes -- a javascript: glue URL or a padded
// wasm URL used to pass when a message reached the worker without
// going through the query parser), argv refuses control characters,
// and the stdin queue is capped: query.mjs caps its stdin parameter
// but the queue itself accepted megabytes of pre-posted input on a
// line whose whole point is memory. The cap is 4x the query char
// cap so any query-legal stdin (UTF-8 expands) still fits.
// unreadStdin is exempt: those bytes were already admitted once.
//
// Winsize shapes are exact too (browser-winsize-exact-loud):
// validateWinsize is the one rule query/protocol/gate share, but it
// only read cols/rows -- an unknown field (col for cols) vanished
// silently and an array with cols/rows hung on it passed. And the
// exported DEFAULT_WINSIZE was a mutable object: any importer
// writing .cols rewrote every new protocol's initial size with no
// error anywhere. Unknown fields and arrays refuse by name; the
// default is frozen. The start winsize crossed by reference too
// (browser-protocol-start-winsize-alias-shape): handle stored the
// validated object as the internal size and returned that same
// object in start.winsize, so mutating the returned object after
// the call rewrote the protocol's size to unvalidated values
// (999999x-5) with no winsize message. Internal size and the
// returned start now hold separate copies.
//
// Refusal messages format the refused value through a
// never-throwing bounded funnel
// (browser-protocol-refuse-value-format-funnel): bare
// JSON.stringify on a BigInt/circular winsize col, URL, argv
// element or terminal (or a throwing toJSON) threw raw with no
// SA_BROWSER_PROTOCOL code and masked the refusal, a Symbol read
// as got undefined (null nested in argv), and a huge unknown-field
// key, URL, scheme, argv or message type entered unbounded.
export const DEFAULT_WINSIZE = Object.freeze({ cols: 80, rows: 24 });
const MAX_WINSIZE = 10000;
export const MAX_STDIN_QUEUE_BYTES = 262144;
const START_FIELDS = new Set(["type", "wasmUrl", "glueUrl", "hostUrl",
  "argv", "terminal", "winsize", "stdin"]);

function refuse(message) {
  throw Object.assign(new Error("browser worker protocol: " + message),
    { code: "SA_BROWSER_PROTOCOL" });
}

const MAX_DIAG_CHARS = 500;
const boundChars = (s) => s.length > MAX_DIAG_CHARS
  ? s.slice(0, MAX_DIAG_CHARS) + "...[truncated " + s.length + " chars]"
  : s;

// A refused value as bounded diagnostic text. Never throws:
// bare JSON.stringify on a BigInt/circular winsize col, URL, argv
// element or terminal (itself or nested, or a throwing toJSON)
// used to escape as a raw TypeError with no SA_BROWSER_PROTOCOL
// code, masking the refusal it was formatting; a Symbol read as
// "got undefined", a Symbol argv element as null, and a huge
// unknown-field key, URL, scheme, argv or message type entered
// the message unbounded. The replacer names nested
// BigInt/Symbol/function elements instead of throwing on the
// first and nulling the rest (same caliber as contract.mjs /
// host-glue.mjs).
function describeValue(v) {
  try {
    if (typeof v === "bigint")
      return boundChars(v.toString() + "n");
    const s = JSON.stringify(v, (_k, val) =>
      typeof val === "bigint" ? val.toString() + "n" :
      typeof val === "symbol" || typeof val === "function"
        ? typeof val : val);
    if (s !== undefined) return boundChars(s);
  } catch { /* fall through to the type name */ }
  return typeof v;
}

export function validateWinsize(w, where = "winsize") {
  if (!w || typeof w !== "object" || Array.isArray(w))
    refuse(where + " must be an object, got " +
      (w === null ? "null" : Array.isArray(w) ? "array" : typeof w));
  for (const k of Object.keys(w))
    if (k !== "cols" && k !== "rows")
      refuse(where + " has unknown field " + describeValue(k) +
        "; known: cols, rows (a typo would otherwise vanish " +
        "silently and the size would not be what was asked)");
  const out = {};
  for (const k of ["cols", "rows"]) {
    const v = w[k];
    if (!Number.isInteger(v) || v < 1 || v > MAX_WINSIZE)
      refuse(where + "." + k + " must be an integer in 1.." +
        MAX_WINSIZE + ", got " + describeValue(v));
    out[k] = v;
  }
  return out;
}

// Exact stdin bytes or a loud refusal. Copies, so later mutation of
// the caller's buffer cannot rewrite queued input; views respect
// byteOffset/byteLength.
export function stdinBytes(data, where = "stdin") {
  if (typeof data === "string") return new TextEncoder().encode(data);
  if (data instanceof ArrayBuffer) return new Uint8Array(data.slice(0));
  if (ArrayBuffer.isView(data))
    return new Uint8Array(data.buffer, data.byteOffset, data.byteLength).slice();
  refuse(where + " must be a string, ArrayBuffer or typed-array view, got " +
    (data === null ? "null" : typeof data));
}

function urlField(msg, k) {
  const v = msg[k];
  if (typeof v !== "string" || v.length === 0)
    refuse("start." + k + " must be a non-empty string, got " +
      describeValue(v));
  if (/[\s\x00-\x1f\x7f\u0085]/.test(v))
    refuse("start." + k + " must not contain whitespace or control " +
      "characters, got " + describeValue(v));
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(v);
  if (scheme && !/^https?$/i.test(scheme[1]))
    refuse("start." + k + " scheme " + describeValue(scheme[1]) +
      " refused; relative, http or https only");
  return v;
}

function exactFields(msg, known, where) {
  for (const k of Object.keys(msg))
    if (!known.has(k))
      refuse(where + " has unknown field " + describeValue(k) +
        "; known: " + [...known].join(", ") +
        " (a typo would otherwise vanish silently)");
}

export function validateStart(msg) {
  exactFields(msg, START_FIELDS, "start");
  let argv = ["ococ", "--version"];
  if (msg.argv !== undefined) {
    if (!Array.isArray(msg.argv) || msg.argv.length === 0 ||
        msg.argv.some((a) => typeof a !== "string") ||
        msg.argv[0].length === 0)
      refuse("start.argv must be a non-empty array of strings with a " +
        "non-empty argv[0], got " + describeValue(msg.argv));
    if (msg.argv.some((a) => /[\x00-\x1f\x7f\u0085\u2028\u2029]/.test(a)))
      refuse("start.argv must not contain control characters, got " +
        describeValue(msg.argv));
    argv = msg.argv.slice();
  }
  if (msg.terminal !== undefined && typeof msg.terminal !== "boolean")
    refuse("start.terminal must be a boolean, got " +
      describeValue(msg.terminal));
  return {
    wasmUrl: urlField(msg, "wasmUrl"),
    glueUrl: urlField(msg, "glueUrl"),
    hostUrl: urlField(msg, "hostUrl"),
    argv,
    terminal: !!msg.terminal,
    winsize: msg.winsize === undefined ? null
      : validateWinsize(msg.winsize, "start.winsize"),
    stdin: msg.stdin === undefined ? null
      : stdinBytes(msg.stdin, "start.stdin"),
  };
}

export function makeWorkerProtocol() {
  let phase = "idle"; // idle -> running -> done, never back
  let queue = new Uint8Array(0);
  let size = { ...DEFAULT_WINSIZE };
  const append = (bytes) => {
    if (queue.length + bytes.length > MAX_STDIN_QUEUE_BYTES)
      refuse("stdin queue would reach " +
        (queue.length + bytes.length) + " bytes, cap is " +
        MAX_STDIN_QUEUE_BYTES +
        "; pre-queued input is for batch probes, refusing the " +
        "whole post (nothing partially queued)");
    const next = new Uint8Array(queue.length + bytes.length);
    next.set(queue); next.set(bytes, queue.length);
    queue = next;
  };
  return {
    get phase() { return phase; },
    winsize: () => ({ ...size }),
    readStdin() {
      const out = queue;
      queue = new Uint8Array(0);
      return out; // empty = EOF, exact for batch runs; see README
    },
    unreadStdin(bytes) { // guest read less than queued: put back
      const back = stdinBytes(bytes, "unreadStdin");
      const next = new Uint8Array(back.length + queue.length);
      next.set(back); next.set(queue, back.length);
      queue = next;
    },
    // Returns {kind:"stdin"|"winsize"} for buffered updates, or
    // {kind:"start", start} exactly once. Throws on any violation;
    // a refused start leaves the phase idle so a corrected start
    // can still run.
    handle(msg) {
      // typeof [] is object: an array carrying type/data used to
      // queue stdin like a real main-thread message.
      if (!msg || typeof msg !== "object" || Array.isArray(msg) ||
          typeof msg.type !== "string")
        refuse("message must be an object with a string type");
      switch (msg.type) {
        case "stdin":
          if (phase === "done") refuse("stdin after exit; guest is gone");
          exactFields(msg, new Set(["type", "data"]), "stdin");
          append(stdinBytes(msg.data));
          return { kind: "stdin" };
        case "winsize":
          if (phase === "done") refuse("winsize after exit; guest is gone");
          exactFields(msg, new Set(["type", "winsize"]), "winsize");
          size = validateWinsize(msg.winsize);
          return { kind: "winsize", winsize: { ...size } };
        case "start": {
          if (phase !== "idle")
            refuse("duplicate start while " + phase +
              "; one guest per worker, reload for a new run");
          const start = validateStart(msg);
          // Append before applying winsize: a cap refusal must
          // leave phase, queue and winsize all untouched.
          if (start.stdin) append(start.stdin);
          // Copy: start.winsize goes back to the caller, and the
          // internal size must not alias a caller-held object.
          if (start.winsize) size = { ...start.winsize };
          phase = "running";
          return { kind: "start", start };
        }
        default:
          refuse("unknown message type " + describeValue(msg.type));
      }
    },
    markDone() {
      if (phase !== "running")
        refuse("markDone while " + phase + "; internal worker bug");
      phase = "done";
    },
  };
}
