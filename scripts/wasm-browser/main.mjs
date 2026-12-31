// Main-thread probe wiring, pure and node-testable.
//
// U+0085 (NEL) is named explicitly in the control classes below:
// JS \s covers U+2028/U+2029 but not NEL, while log consumers
// splitting with Python splitlines() break on all three, so a
// NEL inside a URL/argv/name could forge a fresh log line.
//
// query.mjs validates the URL, protocol.mjs main -> worker, gate.mjs
// worker -> main evidence, but index.html itself still trusted its
// own wiring: getElementById("log") was dereferenced per line, so a
// missing element threw inside the catch that was reporting the
// first failure and masked it; JSON.stringify(ev.data) ran before
// gate.feed, so a BigInt or circular payload killed the handler
// before the gate ever saw the message and only the timeout spoke;
// there was no onmessageerror, so a deserialization failure was
// silence until timeout; a verdict (or timeout, or worker error)
// never terminated the worker, so a hung or spewing guest kept
// running and late messages kept growing the DOM after BROWSER_OK /
// BROWSER_FAIL; postMessage(start) throwing left the timer armed
// and the worker alive behind a printed failure, and the timer
// later printed a second verdict; a non-Error throw printed
// "refused: undefined"; log lines were truncated per line but
// unbounded in count.
//
// Rules, all refusing with SA_BROWSER_MAIN naming the stage, cause
// kept: workerUrl is relative/http/https with no whitespace or
// control characters, the same caliber query/protocol/fetch apply
// to their URLs (a javascript:/data:/padded workerUrl used to be
// handed straight to the Worker constructor); options are exact
// (a typo'd workerURL/maxLogLine used to
// destructure away and start with defaults); injected deps (log
// sink, Worker constructor, timers) are
// shape-checked before anything starts; message formatting never
// throws; exactly one verdict is shown, the timer is cleared and
// the worker terminated exactly once on every terminal path
// (verdict, timeout, worker error, messageerror, startup failure);
// late messages after the verdict are dropped, not logged; the log
// is capped in lines with the verdict always let through. The
// constructed worker is shape-checked too: an array or function
// carrying postMessage/terminate used to be accepted as a Worker
// and posted the start, and a frozen worker (or a throwing
// postMessage getter) threw raw out of startProbe with no verdict
// and no terminate -- both now land in the one-verdict funnel.
// onmessageerror was installed after that funnel's try, so a
// worker with writable onmessage/onerror but a read-only (or
// throwing-setter) onmessageerror still threw raw the same way,
// worker left alive behind no verdict
// (browser-main-messageerror-install-funnel). The log sink itself
// was only shape-checked as a function: a log that throws (a
// frozen/read-only log element behind makeLogSink, a DOM sink
// failing mid-run) escaped raw from onmessage before gate.feed,
// and from finish before stop(), so no verdict was recorded as
// shown, the worker stayed alive and the timer stayed armed
// behind the throw; a startup failure with a throwing log threw
// out of startProbe instead of returning the verdict handle
// (browser-main-log-throw-funnel). Emit now never throws: the
// line is lost if the sink refuses it (there is no second sink),
// but the gate still judges, the verdict still records on the
// handle, and cleanup still runs exactly once. The event
// handlers read ev.data / e.message / e.filename outside any
// funnel, so an event whose data/message/filename getter throws
// escaped raw the same way -- no verdict, worker alive, timer
// armed (browser-main-event-getter-funnel); those reads now land
// in the one-verdict funnel too. The refusal messages themselves
// formatted the refused value with bare JSON.stringify, so a
// BigInt/circular workerUrl or maxLogLines (or a throwing toJSON)
// threw a raw TypeError with no SA_BROWSER_MAIN code and masked
// the refusal, and a Symbol read as "got undefined"
// (browser-main-refuse-value-format-funnel); describeValue below
// never throws and is bounded like every other diagnostic.
import { makeGate } from "./gate.mjs";
import { parseProbeQuery } from "./query.mjs";

export const MAX_LOG_LINES = 2000;
const MAX_LINE_CHARS = 500;
// The emit funnel bounds every line, not just formatted worker
// messages: a verdict reason, an error filename or a startup
// failure carrying unbounded text used to grow the DOM past the
// line-count cap (the verdict is forced through it). 2000 leaves
// room for the gate's two bounded error reasons plus the marker.
const MAX_EMIT_CHARS = 2000;
const boundChars = (s, max) => s.length > max
  ? s.slice(0, max) + "...[truncated " + s.length + " chars]"
  : s;

function refuse(message, cause) {
  const e = new Error("browser main: " + message);
  e.code = "SA_BROWSER_MAIN";
  if (cause !== undefined) e.cause = cause;
  throw e;
}

// A refused option value as bounded diagnostic text. Never
// throws: bare JSON.stringify on a BigInt/circular workerUrl or
// maxLogLines (or a throwing toJSON) used to escape startProbe
// as a raw TypeError with no SA_BROWSER_MAIN code, masking the
// refusal it was formatting; a Symbol stringified to undefined
// and read as "got undefined".
function describeValue(v) {
  try {
    if (typeof v === "bigint")
      return boundChars(v.toString() + "n", MAX_LINE_CHARS);
    const s = JSON.stringify(v);
    if (s !== undefined) return boundChars(s, MAX_LINE_CHARS);
  } catch { /* fall through to the type name */ }
  return typeof v;
}

// One log line means one line for every consumer: gate reasons
// embed the worker's error/flushError text raw and formatMessage's
// JSON.stringify leaves U+0085/U+2028/U+2029 unescaped, so a
// message carrying a line boundary plus BROWSER_OK used to forge
// a standalone green line behind the real BROWSER_FAIL for any
// splitlines() reader. Every emitted line is single-lined here,
// at the emit funnel, the DOM sink and index.html's fallback.
const LINE_BOUNDARY_RE = /[\u0000-\u001f\u007f\u0085\u2028\u2029]+/g;
export function singleLine(s) {
  return String(s).replace(LINE_BOUNDARY_RE, " ");
}

// Error text that never reads "undefined": worker error events and
// non-Error throws both land here. Bounded like every other log
// text: failStart/onerror reasons and index.html's fallback embed
// this raw, so a spewing throw must not grow the page unbounded.
// Never throws either: a throwing message getter, toJSON or
// toString on the value being reported used to leak straight out
// of the handler that was reporting it, masking the failure and
// skipping the verdict (browser-diagnostic-format-shape).
export function errText(e) {
  let s;
  try {
    if (e && typeof e.message === "string" && e.message) s = e.message;
    else if (typeof e === "string" && e) s = e;
    else if (e === null || e === undefined) s = String(e);
    else s = JSON.stringify(e) ?? String(e);
  } catch {
    try { s = String(e); }
    catch { s = "[unformattable " + typeof e + " error]"; }
  }
  return boundChars(s, MAX_LINE_CHARS);
}

// Log sink over a DOM-ish element. A missing or wrong-shaped element
// refuses here, once, instead of throwing per line inside the
// failure reporter and masking the original error.
export function makeLogSink(element) {
  if (!element || typeof element !== "object" ||
      Array.isArray(element) ||
      typeof element.textContent !== "string")
    refuse("log element must be an object with string textContent, got " +
      (element === null ? "null" : typeof element));
  return (line) => {
    element.textContent += singleLine(line) + "\n";
  };
}

// One worker message as one bounded log line. Never throws: BigInt
// and circular payloads format instead of killing the handler
// before gate.feed.
export function formatMessage(data) {
  let line;
  try {
    line = JSON.stringify(data,
      (k, v) => (typeof v === "bigint" ? v.toString() + "n" : v));
  } catch {
    line = undefined;
  }
  if (line === undefined) {
    // String(data) can throw too (throwing toString/Symbol
    // .toPrimitive): the fallback must not break the never-throws
    // promise the onmessage handler relies on.
    try { line = String(data); }
    catch { line = "[unformattable " + typeof data + " message]"; }
  }
  return boundChars(line, MAX_LINE_CHARS);
}

const START_PROBE_OPTIONS = ["search", "log", "WorkerCtor",
  "workerUrl", "setTimeoutFn", "clearTimeoutFn", "maxLogLines"];

export function startProbe(options = {}) {
  // Exact option shapes: a typo'd field (workerURL, maxLogLine)
  // used to destructure away silently, so the probe started with
  // the default worker URL / log cap instead of the caller's;
  // null threw a raw TypeError with no code, an array was accepted.
  if (!options || typeof options !== "object" ||
      Array.isArray(options))
    refuse("options must be an object, got " +
      (options === null ? "null" : typeof options));
  for (const k of Object.keys(options))
    if (!START_PROBE_OPTIONS.includes(k))
      refuse("unknown option " + describeValue(k) +
        "; known options are " + START_PROBE_OPTIONS.join(", "));
  const { search = "", log, WorkerCtor,
    workerUrl = "./worker.mjs",
    setTimeoutFn = setTimeout, clearTimeoutFn = clearTimeout,
    maxLogLines = MAX_LOG_LINES } = options;
  if (typeof log !== "function")
    refuse("log must be a function, got " + typeof log);
  if (typeof WorkerCtor !== "function")
    refuse("Worker constructor must be a function, got " +
      typeof WorkerCtor);
  if (typeof workerUrl !== "string" || workerUrl.length === 0)
    refuse("workerUrl must be a non-empty string, got " +
      describeValue(workerUrl));
  if (/[\s\x00-\x1f\x7f\u0085]/.test(workerUrl))
    refuse("workerUrl must not contain whitespace or control " +
      "characters, got " + describeValue(workerUrl));
  const workerScheme = /^([a-z][a-z0-9+.-]*):/i.exec(workerUrl);
  if (workerScheme && !/^https?$/i.test(workerScheme[1]))
    refuse("workerUrl scheme " + describeValue(workerScheme[1]) +
      " refused; relative, http or https only");
  if (typeof setTimeoutFn !== "function" ||
      typeof clearTimeoutFn !== "function")
    refuse("timer functions must be functions");
  if (!Number.isInteger(maxLogLines) || maxLogLines < 1)
    refuse("maxLogLines must be a positive integer, got " +
      describeValue(maxLogLines));
  if (typeof search !== "string" &&
      !(search instanceof URLSearchParams))
    refuse("search must be a string, got " + typeof search);

  let lines = 0, capped = false;
  // Emit never throws: log is only shape-checked as a function,
  // and a throwing sink used to escape onmessage before
  // gate.feed and finish before stop(), leaving the worker alive
  // and the timer armed behind a raw throw with no verdict
  // shown. A refused line is lost (no second sink exists), but
  // judging, verdict recording and cleanup proceed regardless.
  const emit = (line, force = false) => {
    if (!force && lines >= maxLogLines) {
      if (!capped) {
        capped = true;
        try {
          log("...[log capped at " + maxLogLines +
            " lines; further worker messages suppressed]");
        } catch { /* sink refused the notice; cap stands */ }
      }
      return;
    }
    lines++;
    try { log(boundChars(singleLine(line), MAX_EMIT_CHARS)); }
    catch { /* sink refused the line; verdict/cleanup stand */ }
  };

  let worker = null, timer = null, verdict = null, stopped = false;
  const stop = () => {
    if (stopped) return;
    stopped = true;
    if (timer !== null) {
      try { clearTimeoutFn(timer); } catch { /* verdict stands */ }
      timer = null;
    }
    if (worker) {
      const w = worker;
      worker = null;
      try { w.terminate(); }
      catch (e) { emit("worker terminate failed: " + errText(e), true); }
    }
  };
  // Exactly one verdict reaches the page; every terminal path
  // funnels here so timer/worker cleanup cannot be skipped.
  const finish = (v) => {
    if (verdict || !v) return verdict;
    verdict = v;
    const reasons = Array.isArray(v.reasons) ? v.reasons : [];
    emit(v.marker + (reasons.length ? " " + reasons.join("; ") : ""),
      true);
    stop();
    return verdict;
  };
  const failStart = (stage, e) => {
    finish({ ok: false, marker: "BROWSER_FAIL",
      reasons: [stage + " refused: " + errText(e)] });
    return handle;
  };

  const handle = {
    get verdict() { return verdict; },
    get worker() { return worker; },
    stop,
  };

  let probe, gate;
  try {
    probe = parseProbeQuery(search);
    gate = makeGate({ expect: probe.expect });
  } catch (e) {
    return failStart("probe setup", e);
  }

  try {
    worker = new WorkerCtor(workerUrl, { type: "module" });
  } catch (e) {
    return failStart("worker construction (" + workerUrl + ")", e);
  }
  try {
    if (!worker || typeof worker !== "object" ||
        Array.isArray(worker) ||
        typeof worker.postMessage !== "function" ||
        typeof worker.terminate !== "function") {
      const junk = worker;
      let terminable = false;
      try {
        terminable = !!junk && typeof junk.terminate === "function";
      } catch { /* a throwing terminate getter: nothing to stop */ }
      if (!terminable) worker = null;
      return failStart("worker construction (" + workerUrl + ")",
        new Error("constructor returned " +
          (junk === null ? "null"
            : Array.isArray(junk) ? "array" : typeof junk) +
          " without postMessage/terminate"));
    }
  } catch (e) {
    // A throwing postMessage/terminate getter is a construction
    // failure like any other: one verdict, terminate attempted by
    // stop(), no start posted, no timer armed.
    return failStart("worker construction (" + workerUrl + ")", e);
  }

  const feed = (msg) => {
    if (verdict) return; // late message after verdict: dropped
    let v;
    try { v = gate.feed(msg); }
    catch (e) {
      finish({ ok: false, marker: "BROWSER_FAIL",
        reasons: ["gate refused worker message: " + errText(e)] });
      return;
    }
    if (v) finish(v);
  };

  try {
    worker.onmessage = (ev) => {
      if (verdict) return;
      let data;
      try { data = ev && ev.data; }
      catch (e) {
        finish({ ok: false, marker: "BROWSER_FAIL",
          reasons: ["worker message event refused: " + errText(e)] });
        return;
      }
      emit(formatMessage(data));
      feed(data);
    };
    worker.onerror = (e) => {
      if (verdict) return;
      let message;
      try {
        const where = e && e.filename
          ? " at " + e.filename + ":" + (e.lineno ?? "?") : "";
        message = errText(e && e.message ? e :
          "worker error event with no message") + where;
      } catch (err) {
        message = "worker error event refused: " + errText(err);
      }
      emit("worker error: " + message);
      feed({ type: "error", message });
    };
    // A message that fails to deserialize never reaches
    // onmessage; without this it was silence until the timeout
    // verdict. Installed inside this try: a read-only or
    // throwing-setter onmessageerror beside writable
    // onmessage/onerror used to throw raw out of startProbe
    // with no verdict and no terminate.
    worker.onmessageerror = (e) => {
      if (verdict) return;
      let message;
      try {
        message = "worker message could not be deserialized" +
          (e && e.data !== undefined ? ": " + formatMessage(e.data) : "");
      } catch (err) {
        message = "worker messageerror event refused: " + errText(err);
      }
      emit("worker messageerror: " + message);
      feed({ type: "error", message });
    };
  } catch (e) {
    // A frozen worker refuses the handler assignments; that is
    // a startup failure with a verdict and a terminate, not a
    // raw TypeError escaping startProbe.
    return failStart("worker handler installation", e);
  }

  try {
    timer = setTimeoutFn(() => finish(gate.timeout()), probe.timeoutMs);
  } catch (e) {
    return failStart("timeout arming", e);
  }
  try {
    worker.postMessage(probe.start);
  } catch (e) {
    // No armed timer or live worker behind the printed failure,
    // and no second verdict from the timer later.
    return failStart("worker start postMessage", e);
  }
  return handle;
}
