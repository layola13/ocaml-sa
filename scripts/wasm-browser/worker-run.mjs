// Worker run lifecycle, pure and node-testable.
//
// Every boundary around the worker was extracted and validated
// (protocol, query, contract, gate, fetch, opfs-probe, preload/flush,
// host-glue, main), but worker.mjs itself still ran the whole guest
// lifecycle inline in self.onmessage, trusting its own wiring:
// - a protocol violation while the guest was running (duplicate
//   start, junk winsize) was posted as a terminal error, so the main
//   thread gate reached BROWSER_FAIL and terminated the worker,
//   killing a healthy guest mid-run for a bad runtime input;
// - there was no onmessageerror, so a main-thread message that
//   failed to deserialize was silence;
// - writeOut/writeErr posted whatever the host handed them, so a
//   non-string payload reached the gate as malformed evidence and a
//   single huge chunk was cloned across the port unbounded;
// - a flushAsync failure after a clean guest exit fell into the
//   catch, which flushed a second time and then reported a bare
//   error with the guest rc lost; a linear-memory read failure
//   after main lost the rc the same way;
// - the opfs-ok/instantiated posts and the fs shape were trusted, so
//   junk there surfaced as a gate malformed-message FAIL naming
//   neither the stage nor the piece;
// - nothing stopped a second terminal message: an idle protocol
//   error left the protocol idle, so a later start could still run
//   the guest and post exit behind the error verdict.
//
// Rules, all refusing with SA_BROWSER_WORKER naming the stage, cause
// kept: injected deps are shape-checked before anything runs, with
// an exact field set (unknown dep names refuse, arrays refuse, and
// installWorker refuses a caller postMessage it would otherwise
// silently override with the scope's);
// exactly one terminal message (exit or error) is ever posted, and
// a terminal error before start aborts the worker (reload for a new
// run); protocol violations while running or after done never kill
// or resurrect the guest -- they are counted, posted as a stderr
// warning, carried on the exit message as protocolViolations, and
// the gate fails the verdict on a nonzero count once the guest has
// finished cleanly; flushAsync runs exactly once on every path and
// a flush failure after exit names the guest rc; guest output must
// be a string within one bounded chunk. A terminal postMessage
// failure itself propagates (the worker error event is the loud
// channel left) but is never retried into a second terminal.
export const MAX_OUTPUT_CHUNK_CHARS = 1000000;

function refuse(message, cause) {
  const e = new Error("browser worker: " + message);
  e.code = "SA_BROWSER_WORKER";
  if (cause !== undefined) e.cause = cause;
  throw e;
}

// Error text that never reads "undefined", never throws and is
// bounded: a throwing stack/message getter or toJSON/toString
// used to leak out of the failure reporter itself, and a spewing
// stack crossed postMessage whole (5M chars reproduced) into the
// error message the gate and page then had to bound downstream
// (browser-diagnostic-format-shape). 2000 keeps the stack head;
// the gate truncates its reason further.
const MAX_DIAG_CHARS = 500;
const boundDiag = (s) => s.length > MAX_DIAG_CHARS
  ? s.slice(0, MAX_DIAG_CHARS) + "...[truncated " + s.length + " chars]"
  : s;
// U+0085/U+2028/U+2029 as \uXXXX literals: JSON.stringify
// leaves those three unescaped, so a refused dep key, phase,
// probe/winsize/rc/flush return or error text carrying one used
// to put a raw line-break character into the refusal, forging a
// fresh log line for splitlines()-style consumers (query.mjs
// caliber).
const escapeLineBreaks = (s) => s.replace(/[\u0085\u2028\u2029]/g,
  (c) => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"));

// A refused value as bounded diagnostic text. Never throws:
// bare JSON.stringify on a BigInt/circular proto.phase, start
// field, opfsProbe/protoWinsize/linearMiB/rc/flushAsync return
// or junk action.kind (or a throwing toJSON) used to escape raw
// with no SA_BROWSER_WORKER code -- out of the constructor, out
// of onmessage, or masked as a generic guest/flush failure --
// a Symbol read as "undefined", and a huge value entered the
// message unbounded (5000 chars in, 7037-char message out for a
// string rc). The rc was also concatenated bare into the error
// account, so a Symbol rc threw there instead. The replacer
// names nested BigInt/Symbol/function values instead of
// throwing on the first and dropping the rest
// (browser-worker-run-refuse-value-format-funnel, same caliber
// as opfs-probe.mjs / query.mjs).
function describeValue(v) {
  try {
    if (typeof v === "bigint")
      return boundDiag(v.toString() + "n");
    const s = JSON.stringify(v, (_k, val) =>
      typeof val === "bigint" ? val.toString() + "n" :
      typeof val === "symbol" || typeof val === "function"
        ? typeof val : val);
    if (s !== undefined) return boundDiag(escapeLineBreaks(s));
  } catch { /* fall through to the type name */ }
  return typeof v;
}

const MAX_ERROR_CHARS = 2000;
export function errText(e) {
  let s;
  try {
    if (e && typeof e.stack === "string" && e.stack) s = e.stack;
    else if (e && typeof e.message === "string" && e.message)
      s = e.message;
    else if (typeof e === "string" && e) s = e;
    else if (e === null || e === undefined) s = String(e);
    else s = JSON.stringify(e) ?? String(e);
  } catch {
    try { s = String(e); }
    catch { s = "[unformattable " + typeof e + " error]"; }
  }
  s = escapeLineBreaks(s);
  return s.length > MAX_ERROR_CHARS
    ? s.slice(0, MAX_ERROR_CHARS) +
      "...[truncated " + s.length + " chars]"
    : s;
}

const DEP_FNS = ["postMessage", "opfsRoot", "opfsProbe", "makeFs",
  "fetchWasmModule", "importModule", "glueEntry", "hostEntry",
  "capabilitiesOf", "createHost", "instantiateGuest", "linearMiB",
  "runMain", "exitCodeFromError", "makeBrowserSleep"];
const PROTO_FNS = ["handle", "markDone", "winsize", "readStdin",
  "unreadStdin"];

function checkDeps(deps) {
  if (!deps || typeof deps !== "object" || Array.isArray(deps))
    refuse("deps must be an object, got " +
      (deps === null ? "null" : Array.isArray(deps) ? "array"
        : typeof deps));
  // Exact field set: an unknown dep (makeFss, timeoutMs) used to
  // be silently ignored, so a typo'd wiring looked installed.
  for (const k of Object.keys(deps))
    if (k !== "proto" && !DEP_FNS.includes(k))
      refuse("deps has unknown field " + describeValue(k) +
        "; known deps are proto and " + DEP_FNS.join(", "));
  for (const k of DEP_FNS)
    if (typeof deps[k] !== "function")
      refuse("deps." + k + " must be a function, got " + typeof deps[k]);
  const proto = deps.proto;
  // typeof [] is object: an array carrying the protocol methods
  // and phase is the same wrong shape deps itself refuses.
  if (!proto || typeof proto !== "object" || Array.isArray(proto))
    refuse("deps.proto must be a protocol object, got " +
      (proto === null ? "null" : Array.isArray(proto) ? "array"
        : typeof proto));
  for (const k of PROTO_FNS)
    if (typeof proto[k] !== "function")
      refuse("deps.proto." + k + " must be a function, got " +
        typeof proto[k]);
  if (!["idle", "running", "done"].includes(proto.phase))
    refuse("deps.proto.phase must be idle/running/done, got " +
      describeValue(proto.phase));
}

function checkFs(fs) {
  if (!fs || typeof fs !== "object" || Array.isArray(fs))
    refuse("makeFs() must return an fs object, got " +
      (fs === null ? "null" : Array.isArray(fs) ? "array"
        : typeof fs));
  for (const k of ["preloadOpfs", "flushAsync", "externs"])
    if (typeof fs[k] !== "function")
      refuse("fs." + k + " must be a function, got " + typeof fs[k]);
  for (const k of ["files", "dirs"])
    if (!fs[k] || typeof fs[k] !== "object" || Array.isArray(fs[k]) ||
        !Number.isInteger(fs[k].size) || fs[k].size < 0)
      refuse("fs." + k + " must be a map/set with non-negative " +
        "integer size, got " +
        (Array.isArray(fs[k]) ? "array" : typeof fs[k]));
  if (!Array.isArray(fs.persistQueue))
    refuse("fs.persistQueue must be an array, got " +
      typeof fs.persistQueue);
}

function checkStart(start) {
  if (!start || typeof start !== "object" || Array.isArray(start))
    refuse("start must be an object, got " +
      (start === null ? "null" : Array.isArray(start) ? "array"
        : typeof start));
  for (const k of ["wasmUrl", "glueUrl", "hostUrl"])
    if (typeof start[k] !== "string" || start[k].length === 0)
      refuse("start." + k + " must be a non-empty string, got " +
        describeValue(start[k]));
  if (!Array.isArray(start.argv) || start.argv.length === 0 ||
      start.argv.some((a) => typeof a !== "string"))
    refuse("start.argv must be a non-empty array of strings");
  if (typeof start.terminal !== "boolean")
    refuse("start.terminal must be a boolean, got " +
      describeValue(start.terminal));
}

// Positive like gate.mjs: contract.mjs refuses byteLength <= 0
// and a real memory is at least one 64KiB page, so a linearMiB
// dep returning 0 is a broken reading, not a stage to post.
// Whole pages: byteLength is a multiple of 65536, so linearMiB is
// a multiple of 0.0625; a sub-page or fractional-page positive is
// as impossible as 0 (contract.mjs enforces it at the source).
const isMiB = (v) => typeof v === "number" && Number.isFinite(v) &&
  v >= 0.0625 && Number.isInteger(v * 16);
function checkMiB(v, where) {
  if (!isMiB(v))
    refuse(where + " linearMiB must be a finite positive " +
      "whole-page number (multiple of 0.0625MiB), got " +
      describeValue(v));
  return v;
}

export function makeWorkerRunner(deps = {}) {
  checkDeps(deps);
  const proto = deps.proto;
  // Capture the validated functions once: re-reading deps.* per
  // call let a post-construction mutation swap or delete a dep
  // behind the shape check (deps.postMessage = null after
  // construction made the terminal error itself fail to post, and
  // a swapped opfsRoot ran instead of the validated one), the same
  // capture shape sleep.mjs closed for glue.syncDelayMs. Proto
  // methods bind to proto; phase stays a live getter read.
  const { postMessage, opfsRoot, opfsProbe, makeFs,
    fetchWasmModule, importModule, glueEntry, hostEntry,
    capabilitiesOf, createHost, instantiateGuest,
    linearMiB: depLinearMiB,
    runMain, exitCodeFromError, makeBrowserSleep } = deps;
  const protoHandle = proto.handle.bind(proto);
  const protoMarkDone = proto.markDone.bind(proto);
  const protoWinsize = proto.winsize.bind(proto);
  const protoReadStdin = proto.readStdin.bind(proto);
  const protoUnreadStdin = proto.unreadStdin.bind(proto);
  let violations = 0;
  let terminalPosted = false;
  let aborted = false; // terminal error before start: no guest, ever

  const post = (msg, stage) => {
    try { postMessage(msg); }
    catch (e) { refuse(stage + " postMessage failed: " + errText(e), e); }
  };
  // Exactly one terminal message; a failure to post it propagates
  // (worker error event) and is never retried.
  const postTerminal = (msg) => {
    if (terminalPosted) return false;
    terminalPosted = true;
    try { postMessage(msg); }
    catch (e) {
      refuse("terminal " + msg.type + " postMessage failed: " +
        errText(e), e);
    }
    return true;
  };
  // A violation that must not kill a running guest (or resurrect a
  // finished one): count it, warn on stderr, let the exit account
  // carry the count to the gate. Never throws -- a broken port here
  // must not become an unhandled rejection that kills the guest.
  const noteViolation = (what, e) => {
    violations++;
    try {
      postMessage({ type: "stderr",
        s: "[worker] protocol violation ignored (" + what + "): " +
          errText(e) + "\n" });
    } catch { /* count stands; exit carries it */ }
  };
  const output = (kind, label) => (s) => {
    if (typeof s !== "string")
      refuse(label + " must be called with a string, got " +
        (s === null ? "null" : typeof s) +
        "; refusing to post junk as guest output evidence");
    if (s.length > MAX_OUTPUT_CHUNK_CHARS)
      refuse(label + " chunk of " + s.length + " chars exceeds " +
        MAX_OUTPUT_CHUNK_CHARS + "; probe output is bounded");
    post({ type: kind, s }, kind);
  };

  async function run(start) {
    let fs = null, rc = null, primary = null;
    let linearBeforeMiB = null, linearMiB = null;
    try {
      checkStart(start);
      const root = await opfsRoot();
      const probe = await opfsProbe(root);
      if (probe !== "opfs-ok")
        refuse("opfsProbe must return the roundtrip string " +
          "\"opfs-ok\", got " + describeValue(probe));
      const candidate = makeFs();
      checkFs(candidate);
      fs = candidate;
      // FS 23 layer: preload OPFS tree (async) so guest externs can
      // be synchronous; new files persist via flushAsync after main.
      await fs.preloadOpfs(root);
      checkFs(fs);
      fs.persistQueue.push({ kind: "mkdir", path: "/home" },
        { kind: "mkdir", path: "/home/ococ" });
      const winsize = protoWinsize();
      if (!winsize || !Number.isInteger(winsize.cols) ||
          !Number.isInteger(winsize.rows))
        refuse("protoWinsize() must return integer cols/rows, got " +
          describeValue(winsize));
      post({ type: "opfs-ok", probe, winsize,
        fsFiles: fs.files.size, fsDirs: fs.dirs.size }, "opfs-ok");
      // Streaming compile (fetch.mjs): no whole-file residency.
      const module = await fetchWasmModule(start.wasmUrl);
      const glue = await importModule("glue", start.glueUrl);
      const instantiate = glueEntry(glue, start.glueUrl);
      if (typeof instantiate !== "function")
        refuse("glueEntry must return the instantiate function, got " +
          typeof instantiate);
      const makeHost = hostEntry(
        await importModule("host", start.hostUrl), start.hostUrl);
      if (typeof makeHost !== "function")
        refuse("hostEntry must return the host factory, got " +
          typeof makeHost);
      let api = null;
      const host = createHost(makeHost, () => api, {
        argv: start.argv,
        env: { HOME: "/home/ococ" },
        writeOut: output("stdout", "writeOut"),
        writeErr: output("stderr", "writeErr"),
        readStdin: () => protoReadStdin(),
        unreadStdin: (b) => protoUnreadStdin(b),
        winsize: () => protoWinsize(),
        terminal: start.terminal,
        makeFs: (ctx) => fs.externs(ctx),
        // 10ms poll sleeps via glue syncDelay (cap 50ms); whole
        // second-class sleeps throw SA_SYNC_DELAY_CAP, never fake.
        sleepMs: makeBrowserSleep(glue),
      }, start.hostUrl);
      // Capabilities third argument mirrors the server path.
      api = await instantiateGuest(instantiate, module, host,
        capabilitiesOf(glue, start.glueUrl), start.glueUrl);
      linearBeforeMiB = checkMiB(depLinearMiB(api), "instantiated");
      post({ type: "instantiated", linearMiB: linearBeforeMiB },
        "instantiated");
      // Entry point is instance.exports.main (contract.mjs); a
      // sys_exit throw may arrive glue-wrapped, exitCodeFromError
      // parses both shapes.
      try { rc = runMain(api); }
      catch (e) {
        const code = exitCodeFromError(e);
        if (code === null) throw e;
        rc = code;
      }
      if (!Number.isInteger(rc))
        refuse("guest exit code must be an integer, got " +
          describeValue(rc));
      // linearMiB is read after main: memory grown during the run
      // is part of the account, and it only ever grows.
      linearMiB = checkMiB(depLinearMiB(api), "exit");
      if (linearMiB < linearBeforeMiB)
        refuse("linearMiB shrank from " + linearBeforeMiB + " to " +
          linearMiB + "; wasm memory only grows, readings are bogus");
    } catch (e) {
      primary = e;
    }
    // Flush exactly once on every path: files created before a
    // failure still persist, and a flush failure is reported with
    // the guest rc instead of triggering a second drain.
    let persisted = 0, flushError = null;
    if (fs) {
      try {
        persisted = await fs.flushAsync();
        if (!Number.isInteger(persisted) || persisted < 0)
          refuse("flushAsync must return a non-negative integer " +
            "count, got " + describeValue(persisted));
      } catch (fe) {
        flushError = errText(fe);
        persisted = 0;
      }
    }
    let doneError = null;
    try {
      if (proto.phase === "running") protoMarkDone();
    } catch (e) { doneError = e; }
    if (!primary && !flushError && !doneError) {
      postTerminal({ type: "exit", rc, linearMiB, linearBeforeMiB,
        persisted, protocolViolations: violations });
      return;
    }
    const parts = [];
    if (primary)
      parts.push(errText(primary) +
        (rc !== null ? " (guest rc=" + describeValue(rc) + ")" : ""));
    else if (flushError)
      parts.push("guest exited rc=" + rc +
        " but OPFS flush failed");
    if (doneError)
      parts.push("markDone failed: " + errText(doneError));
    postTerminal({ type: "error", message: parts.join("; "),
      persisted, flushError, protocolViolations: violations });
  }

  const violationBeforeStart = (what, e) => {
    if (aborted || terminalPosted || proto.phase !== "idle") {
      noteViolation(what, e);
      return;
    }
    aborted = true;
    postTerminal({ type: "error",
      message: what + ": " + errText(e), persisted: 0,
      flushError: null, protocolViolations: violations });
  };

  return {
    get violations() { return violations; },
    get terminalPosted() { return terminalPosted; },
    async onmessage(ev) {
      let data;
      try { data = ev && ev.data; }
      catch (e) { violationBeforeStart("message event", e); return; }
      if (aborted) { violations++; return; }
      let action;
      try { action = protoHandle(data); }
      catch (e) { violationBeforeStart("protocol", e); return; }
      if (!action || typeof action !== "object" ||
          Array.isArray(action) ||
          !["start", "stdin", "winsize"].includes(action.kind)) {
        violationBeforeStart("protocol",
          new Error("proto.handle returned junk action " +
            describeValue(action && action.kind)));
        return;
      }
      if (action.kind !== "start") return; // stdin/winsize buffered
      await run(action.start);
    },
    // A message that fails to deserialize never reaches onmessage;
    // without this it was silence. Before start it is terminal,
    // during the run it is a counted violation like any other.
    onmessageerror(ev) {
      const e = new Error("worker message could not be deserialized" +
        (ev && ev.data !== undefined ? ": " + describeValue(ev.data) : ""));
      violationBeforeStart("messageerror", e);
    },
  };
}

// Install on a worker scope: postMessage bound to the scope,
// handlers assigned and verified, so a junk scope refuses here
// instead of leaving a worker that never answers.
export function installWorker(scope, deps = {}) {
  if (!scope || typeof scope !== "object" || Array.isArray(scope) ||
      typeof scope.postMessage !== "function")
    refuse("worker scope must be an object with postMessage, got " +
      (scope === null ? "null" : Array.isArray(scope) ? "array"
        : typeof scope));
  // postMessage is bound to the scope here; a caller-supplied one
  // used to be silently overridden, so refuse it by name instead.
  if (deps && typeof deps === "object" && "postMessage" in deps)
    refuse("installWorker deps must not carry postMessage; it is " +
      "bound to the worker scope");
  const runner = makeWorkerRunner({
    ...deps,
    postMessage: (msg) => scope.postMessage(msg),
  });
  try {
    scope.onmessage = (ev) => runner.onmessage(ev);
    scope.onmessageerror = (ev) => runner.onmessageerror(ev);
  } catch (e) {
    refuse("installing worker handlers failed: " + errText(e), e);
  }
  if (typeof scope.onmessage !== "function" ||
      typeof scope.onmessageerror !== "function")
    refuse("worker scope did not retain onmessage/onmessageerror");
  return runner;
}
