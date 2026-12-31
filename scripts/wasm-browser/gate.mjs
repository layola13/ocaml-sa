// BROWSER_OK gate logic, pure and node-testable.
//
// Before this, index.html lit BROWSER_OK on any exit with rc 0: empty
// stdout, a missing OPFS probe, or a guest that never instantiated
// could all read green. The gate now requires every stage in order
// of evidence, not arrival: opfs-ok seen, instantiated seen, exit
// rc 0, and stdout matching the caller's expectation (e.g. the
// version banner for --version). An error message or a timeout is
// a loud BROWSER_FAIL naming what is missing, never silence.
//
// Worker -> main messages are validated too (browser-gate-messages-
// static): protocol.mjs guards main -> worker, query.mjs the URL and
// contract.mjs glue/host, but the gate used to trust whatever the
// worker posted. An unknown message type was silently ignored,
// stdout/stderr payloads were string-coerced into the banner check
// (a number or object payload pollutes the evidence), opfs-ok and
// instantiated lit their stages with no fields checked, and an exit
// with no linearMiB/persisted, a non-integer rc, or memory readings
// that shrink (wasm memory only grows) still read BROWSER_OK. Every
// message shape is now checked against what worker.mjs actually
// posts; anything else is BROWSER_FAIL naming the field. The
// internal state crossed by reference too (browser-gate-state-
// alias-shape): makeGate returned the live state object, so a
// caller writing state.opfsOk/instantiated/stdout forged the
// stages and banner with no worker message at all and the next
// exit read BROWSER_OK, and mutating a returned verdict rewrote
// the recorded one. State and verdicts now cross as snapshots.
// Output is
// capped so a spewing guest cannot grow the page without bound.
// Stdout order is checked too: worker-run posts instantiated
// before runMain, so guest stdout can only arrive after it, but
// the gate used to accept stdout at any point -- a banner fed
// before the stages plus an rc0 exit with zero guest output read
// BROWSER_OK, the same false green the gate exists to refuse.
// Stderr stays unordered: protocol-violation warnings legitimately
// post before the stages and never satisfy the expectation.
// Message key sets are exact per type too: an exit carrying
// protocolViolation (one letter short) used to drop the violation
// count silently and read BROWSER_OK, and unknown keys on any
// message were ignored. The sets below are what worker-run.mjs
// actually posts; a future field must be added here deliberately.
import { validateWinsize } from "./protocol.mjs";

const DEFAULT_MAX_OUTPUT_CHARS = 1000000;

function badOptions(message) {
  throw Object.assign(new Error("browser gate: " + message),
    { code: "SA_BROWSER_GATE" });
}

const MESSAGE_KEYS = {
  "opfs-ok": ["type", "probe", "winsize", "fsFiles", "fsDirs"],
  "instantiated": ["type", "linearMiB"],
  "stdout": ["type", "s"],
  "stderr": ["type", "s"],
  "exit": ["type", "rc", "linearMiB", "linearBeforeMiB",
    "persisted", "protocolViolations"],
  "error": ["type", "message", "persisted", "flushError",
    "protocolViolations"],
};
const isCount = (v) => Number.isInteger(v) && v >= 0;
// Positive, not merely non-negative: contract.mjs refuses a
// byteLength <= 0 buffer, and a real wasm memory is at least one
// 64KiB page, so a 0 MiB reading is impossible evidence -- it used
// to reconcile with itself (0 before, 0 after) and read BROWSER_OK.
// Whole pages: byteLength is a multiple of 65536, so linearMiB is
// a multiple of 0.0625; a sub-page or fractional-page positive is
// as impossible as 0 (contract.mjs enforces it at the source).
const isMiB = (v) => typeof v === "number" && Number.isFinite(v) &&
  v >= 0.0625 && Number.isInteger(v * 16);
// JSON.stringify leaves U+0085/U+2028/U+2029 unescaped, so a
// refused key, error text or stdout head carrying one forged a
// fresh log line for splitlines()-style consumers behind the real
// BROWSER_FAIL (worker-run.mjs caliber). Escape them as literals
// everywhere a reason embeds outside text.
const escapeLineBreaks = (s) => s.replace(/[\u0085\u2028\u2029]/g,
  (c) => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"));
// Diagnostic formatting must never throw: a circular message or a
// BigInt field (both structured-cloneable, so both can really
// arrive) used to make JSON.stringify throw out of feed instead
// of producing the BROWSER_FAIL verdict naming the field, and a
// throwing toJSON/toString did the same. Strings are cut before
// stringifying so a spewing field is not copied whole to be
// sliced to 80 chars; nested strings and arrays are cut in the
// replacer for the same reason (a 2M-element rc array used to
// stringify whole, ~0.8s, to be sliced to 80), and nested
// Symbol/function values are named instead of silently dropped.
const show = (v) => {
  let s;
  try {
    s = JSON.stringify(typeof v === "string" ? v.slice(0, 80) : v,
      (k, x) => (typeof x === "bigint" ? x.toString() + "n"
        : typeof x === "symbol" || typeof x === "function"
          ? typeof x
          : typeof x === "string" && x.length > 80
            ? x.slice(0, 80) + "...[truncated " + x.length + " chars]"
            : Array.isArray(x) && x.length > 32
              ? [...x.slice(0, 32),
                 "...[truncated " + x.length + " items]"]
              : x));
  } catch { s = undefined; }
  if (s === undefined) {
    try { s = String(v); }
    catch { return "[unformattable " + typeof v + "]"; }
  }
  return escapeLineBreaks(s).slice(0, 80);
};
// Error text is bounded like guest output: message/flushError used
// to embed raw into the verdict reasons, so a spewing throw (a
// 5M-char message) grew the page unbounded behind the forced
// verdict line, past every output/log cap. The head and the
// original length stay on the record.
const MAX_ERROR_CHARS = 500;
const bounded = (s) => {
  const e = escapeLineBreaks(s);
  return e.length > MAX_ERROR_CHARS
    ? e.slice(0, MAX_ERROR_CHARS) +
      "...[truncated " + s.length + " chars]"
    : e;
};

export function makeGate(options = {}) {
  // Exact option shapes: a typo'd field (expct for expect) used to
  // destructure away silently, dropping the banner check so
  // BROWSER_OK lit on any stdout; null threw a raw TypeError.
  if (!options || typeof options !== "object" ||
      Array.isArray(options))
    badOptions("options must be an object, got " + show(options));
  for (const k of Object.keys(options))
    if (k !== "expect" && k !== "maxOutputChars")
      badOptions("unknown option " + show(k) +
        "; known options are expect and maxOutputChars");
  const { expect = null,
    maxOutputChars = DEFAULT_MAX_OUTPUT_CHARS } = options;
  if (expect !== null && !(expect instanceof RegExp))
    badOptions("expect must be a RegExp or null, got " + show(expect));
  if (!Number.isInteger(maxOutputChars) || maxOutputChars < 1)
    badOptions("maxOutputChars must be a positive integer, got " +
      show(maxOutputChars));
  const state = {
    opfsOk: false, instantiated: false, stdout: "", stderr: "",
    opfs: null, linearBeforeMiB: null, linearMiB: null,
    persisted: null, verdict: null,
  };
  let outputChars = 0;
  // Snapshots, not the live objects: see the header note.
  const verdictCopy = () => state.verdict && {
    ...state.verdict, reasons: state.verdict.reasons.slice(),
  };
  const fail = (reasons) => {
    state.verdict = { ok: false, marker: "BROWSER_FAIL", reasons };
    return verdictCopy();
  };
  const missing = () => {
    const m = [];
    if (!state.opfsOk) m.push("opfs-ok");
    if (!state.instantiated) m.push("instantiated");
    return m;
  };
  return {
    get state() {
      return {
        ...state,
        opfs: state.opfs && {
          ...state.opfs, winsize: { ...state.opfs.winsize },
        },
        verdict: verdictCopy(),
      };
    },
    feed(msg) {
      if (state.verdict) return null;
      // typeof [] is object: an array carrying type/probe/winsize
      // used to set opfsOk like a real worker message.
      if (!msg || typeof msg !== "object" || Array.isArray(msg) ||
          typeof msg.type !== "string")
        return fail(["malformed worker message: " + show(msg)]);
      const knownKeys = MESSAGE_KEYS[msg.type];
      if (knownKeys) {
        const unknown = Object.keys(msg)
          .filter((k) => !knownKeys.includes(k));
        if (unknown.length)
          return fail([msg.type + " message with unknown key(s) " +
            unknown.map(show).join(", ") + "; known keys are " +
            knownKeys.join(", ") +
            "; refusing to ignore a possibly typo'd field"]);
      }
      switch (msg.type) {
        case "opfs-ok": {
          if (state.opfsOk)
            return fail(["duplicate opfs-ok; one guest per worker"]);
          if (msg.probe !== "opfs-ok")
            return fail(["opfs-ok.probe must be the roundtrip string, got " +
              show(msg.probe)]);
          let winsize;
          try { winsize = validateWinsize(msg.winsize, "opfs-ok.winsize"); }
          catch (e) { return fail([e.message]); }
          for (const k of ["fsFiles", "fsDirs"])
            if (!isCount(msg[k]))
              return fail(["opfs-ok." + k +
                " must be a non-negative integer, got " + show(msg[k])]);
          state.opfsOk = true;
          state.opfs = { winsize, fsFiles: msg.fsFiles, fsDirs: msg.fsDirs };
          return null;
        }
        case "instantiated": {
          if (state.instantiated)
            return fail(["duplicate instantiated; one guest per worker"]);
          if (!state.opfsOk)
            return fail(["instantiated before opfs-ok; stages out of order"]);
          if (!isMiB(msg.linearMiB))
            return fail(["instantiated.linearMiB must be a finite " +
              "positive whole-page number " +
              "(multiple of 0.0625MiB), got " + show(msg.linearMiB)]);
          state.instantiated = true;
          state.linearBeforeMiB = msg.linearMiB;
          return null;
        }
        case "stdout":
        case "stderr": {
          if (msg.type === "stdout" && !state.instantiated)
            return fail(["stdout before instantiated; guest output " +
              "cannot precede the instance, refusing it as evidence"]);
          if (typeof msg.s !== "string")
            return fail([msg.type + ".s must be a string, got " +
              show(msg.s) + "; refusing to coerce it into the evidence"]);
          outputChars += msg.s.length;
          if (outputChars > maxOutputChars)
            return fail(["guest output exceeded " + maxOutputChars +
              " chars on " + msg.type + "; probe output is bounded"]);
          state[msg.type] += msg.s;
          return null;
        }
        case "error": {
          const reasons = [];
          if (typeof msg.message !== "string" || msg.message.length === 0)
            reasons.push("worker error with malformed message: " +
              show(msg.message));
          else reasons.push("worker error: " + bounded(msg.message));
          if (msg.persisted !== undefined && !isCount(msg.persisted))
            reasons.push("error.persisted must be a non-negative " +
              "integer, got " + show(msg.persisted));
          else if (msg.persisted !== undefined)
            state.persisted = msg.persisted;
          if (msg.protocolViolations !== undefined &&
              !isCount(msg.protocolViolations))
            reasons.push("error.protocolViolations must be a " +
              "non-negative integer, got " +
              show(msg.protocolViolations));
          // The worker flushes OPFS on the error path and posts a
          // flush failure here; it used to vanish from the verdict.
          if (msg.flushError !== undefined && msg.flushError !== null) {
            if (typeof msg.flushError !== "string" ||
                msg.flushError.length === 0)
              reasons.push("error.flushError malformed: " +
                show(msg.flushError));
            else reasons.push("OPFS flush also failed: " +
              bounded(msg.flushError));
          }
          return fail(reasons);
        }
        case "exit": {
          const reasons = missing().map((s) => "missing stage: " + s);
          if (!Number.isInteger(msg.rc))
            reasons.push("exit.rc must be an integer, got " + show(msg.rc));
          else if (msg.rc !== 0) reasons.push("exit rc=" + msg.rc);
          for (const k of ["linearMiB", "linearBeforeMiB"])
            if (!isMiB(msg[k]))
              reasons.push("exit." + k + " must be a finite " +
                "positive whole-page number " +
              "(multiple of 0.0625MiB), got " + show(msg[k]));
          if (isMiB(msg.linearMiB) && isMiB(msg.linearBeforeMiB) &&
              msg.linearMiB < msg.linearBeforeMiB)
            reasons.push("exit.linearMiB " + msg.linearMiB +
              " < linearBeforeMiB " + msg.linearBeforeMiB +
              "; wasm memory only grows, readings are bogus");
          if (state.instantiated && isMiB(msg.linearBeforeMiB) &&
              msg.linearBeforeMiB !== state.linearBeforeMiB)
            reasons.push("exit.linearBeforeMiB " + msg.linearBeforeMiB +
              " != instantiated.linearMiB " + state.linearBeforeMiB +
              "; memory account does not reconcile");
          if (!isCount(msg.persisted))
            reasons.push("exit.persisted must be a non-negative " +
              "integer, got " + show(msg.persisted));
          // Protocol violations during the run no longer kill the
          // guest mid-flight (worker-run.mjs counts and warns);
          // they land here instead, so a clean exit behind a
          // duplicate start or junk winsize still fails the
          // verdict once the evidence is complete.
          if (msg.protocolViolations !== undefined &&
              !isCount(msg.protocolViolations))
            reasons.push("exit.protocolViolations must be a " +
              "non-negative integer, got " +
              show(msg.protocolViolations));
          else if (msg.protocolViolations > 0)
            reasons.push("exit after " + msg.protocolViolations +
              " protocol violation(s) during the run");
          if (expect) {
            expect.lastIndex = 0; // a /g expectation must not drift
            if (!expect.test(state.stdout))
              reasons.push("stdout did not match " +
                escapeLineBreaks(String(expect)) +
                " (got " + escapeLineBreaks(
                  JSON.stringify(state.stdout.slice(0, 120))) + ")");
          }
          if (reasons.length) return fail(reasons);
          state.linearMiB = msg.linearMiB;
          state.persisted = msg.persisted;
          state.verdict = { ok: true, marker: "BROWSER_OK", reasons: [] };
          return verdictCopy();
        }
        default:
          return fail(["unknown worker message type " + show(msg.type) +
            "; refusing to ignore it"]);
      }
    },
    timeout() {
      if (state.verdict) return null;
      const m = missing();
      return fail(["timeout waiting for exit" +
        (m.length ? "; missing stage: " + m.join(", ") : "")]);
    },
  };
}
