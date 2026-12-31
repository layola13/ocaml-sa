// Validated boundary for the CI memory-evidence producers
// (run-mem.mjs, stream-probe.mjs). Their output lines are parsed by
// readings-account.py and judged as memory readings, so a silently
// wrong measurement mode is worse than a crash: STREAM_PROBE=0 /
// MODULE_PROBE=0 used to be truthy in JS and would run (and label)
// a different mode than the operator asked for, GC_MAX_KB garbage
// went straight into the guest env, and glue/host/api shapes were
// bare-trusted until a TypeError deep in instantiate. Everything
// crossing into the measurement is checked here first and refuses
// loudly with SA_WASM_CI naming the stage; nothing falls back to a
// different mode, a default knob, or a guessed reading.

// Line boundaries as the accountant sees them: readings-account.py
// splits the log with Python splitlines(), which also breaks on
// U+0085 (NEL), U+2028 and U+2029, not just CR/LF. A producer-side
// class covering only C0 controls let those three through in guest
// output, thrown messages and guest args, where the accountant
// then read the text after them as a fresh, unprefixed log line --
// a forged [result]/[mem] evidence line. Every boundary check and
// single-lining below uses this full class.
const LINE_BREAK_RE = /[\u0000-\u001f\u007f\u0085\u2028\u2029]/;
const LINE_BREAKS_RE = /[\u0000-\u001f\u007f\u0085\u2028\u2029]+/g;

export function ciFail(stage, message, cause) {
  // Messages embed operator/guest strings (env values, paths, host
  // keys) and are printed into the same log the accountant parses;
  // a line boundary inside one would forge an evidence line, so
  // the message itself is single-lined here, once.
  const e = new Error("SA_WASM_CI " + stage + ": " +
    String(message).replace(LINE_BREAKS_RE, " "));
  e.code = "SA_WASM_CI";
  e.stage = stage;
  if (cause !== undefined) e.cause = cause;
  return e;
}

// A refused value as bounded diagnostic text. Never throws:
// bare JSON.stringify on a BigInt/circular/throwing-toJSON env
// value or host._errno used to escape raw with no SA_WASM_CI
// code, masking the refusal it was formatting; a Symbol read as
// "undefined", and a huge env value, guest arg or digit string
// entered the message unbounded (5000 chars in, 5068-char
// message out). ciFail already single-lines U+0085/U+2028/
// U+2029, so the escape here is belt and braces for any future
// caller that prints the text elsewhere. The replacer names
// nested BigInt/Symbol/function values instead of throwing on
// the first and dropping the rest
// (wasm-ci-refuse-value-format-funnel, same caliber as
// wasm-browser/worker-run.mjs).
const MAX_DESCRIBE_CHARS = 500;
function describeValue(v) {
  try {
    if (typeof v === "bigint") {
      const t = v.toString() + "n";
      return t.length > MAX_DESCRIBE_CHARS
        ? t.slice(0, MAX_DESCRIBE_CHARS) +
          "...[truncated " + t.length + " chars]"
        : t;
    }
    const s = JSON.stringify(v, (_k, val) =>
      typeof val === "bigint" ? val.toString() + "n" :
      typeof val === "symbol" || typeof val === "function"
        ? typeof val : val);
    if (s !== undefined) {
      const t = s.replace(/[\u0085\u2028\u2029]/g,
        (c) => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"));
      return t.length > MAX_DESCRIBE_CHARS
        ? t.slice(0, MAX_DESCRIBE_CHARS) +
          "...[truncated " + t.length + " chars]"
        : t;
    }
  } catch { /* fall through to the type name */ }
  return typeof v;
}

// Arrays are not objects here: typeof [] is "object", so an array
// carrying the right fields used to pass as env, glue/host module,
// host table, api/instance/exports/memory, result fields,
// resourceUsage, or a thrown exitCode, while the wasm-browser
// side refuses array shapes everywhere.
const isObj = (v) => v !== null && !Array.isArray(v) &&
  (typeof v === "object" || typeof v === "function");

// Env mode switches: only "1" (on), "0" (off) or unset (off).
// Anything else ("true", "yes", "", " 1") is an operator error that
// must not silently pick a measurement mode.
export function parseFlagEnv(env, name) {
  if (!isObj(env)) throw ciFail("env", "env must be an object");
  const v = env[name];
  if (v === undefined || v === "0") return false;
  if (v === "1") return true;
  throw ciFail("env", name + "=" + describeValue(v) +
    " is not a mode switch; use " + name + "=1, " + name + "=0, or unset it");
}

// Guest GC knobs in KiB: decimal positive integer, bounded so a
// typo (extra zeros, bytes instead of KiB) refuses instead of
// asking the guest for an absurd heap. Returns the normalized
// decimal string for the guest env, or null when unset.
export const MAX_GC_KB = 16 * 1024 * 1024; // 16 GiB in KiB
export function parseKbEnv(env, name) {
  if (!isObj(env)) throw ciFail("env", "env must be an object");
  const v = env[name];
  if (v === undefined) return null;
  if (typeof v !== "string" || !/^[0-9]+$/.test(v))
    throw ciFail("env", name + "=" + describeValue(v) +
      " is not a decimal KiB count");
  const n = Number(v);
  if (!Number.isSafeInteger(n) || n <= 0 || n > MAX_GC_KB)
    throw ciFail("env", name + "=" + describeValue(v) +
      " KiB is outside 1.." + MAX_GC_KB);
  return String(n);
}

function checkGuestArg(a) {
  if (typeof a !== "string" || a.length === 0)
    throw ciFail("args", "guest arguments must be non-empty strings");
  // The [result] line is one line and readings-account.py splits it
  // on " inputMode="; a guest arg carrying either would forge or
  // break the evidence line.
  if (LINE_BREAK_RE.test(a) ||
      /(^| )(inputMode|exit)=/.test(a))
    throw ciFail("args", "guest argument " + describeValue(a) +
      " contains a control character or a result-line field token");
  return a;
}

// run-mem argv after the script name: DIR GUEST_ARG...
export function parseRunMemArgs(argv) {
  if (!Array.isArray(argv) || argv.length < 2)
    throw ciFail("args", "usage: run-mem.mjs DIR GUEST_ARG... (e.g. --version)");
  const [dir, ...guestArgs] = argv;
  if (typeof dir !== "string" || dir.length === 0 || LINE_BREAK_RE.test(dir))
    throw ciFail("args", "DIR must be a non-empty path string");
  return { dir, guestArgs: guestArgs.map(checkGuestArg) };
}

// stream-probe argv: exactly one FILE.wasm. Extra args used to be
// silently ignored, which can measure the wrong file.
export function parseStreamProbeArgs(argv) {
  if (!Array.isArray(argv) || argv.length !== 1)
    throw ciFail("args", "usage: stream-probe.mjs FILE.wasm (exactly one file)");
  const [file] = argv;
  if (typeof file !== "string" || file.length === 0 || LINE_BREAK_RE.test(file))
    throw ciFail("args", "FILE.wasm must be a non-empty path string");
  return { file };
}

// statFn is fs.statSync-shaped; injected so tests need no disk.
export function assertRegularFile(statFn, filePath, label) {
  let st;
  try { st = statFn(filePath); }
  catch (e) { throw ciFail("input", label + " not readable: " + filePath, e); }
  if (!st || Array.isArray(st) || typeof st.isFile !== "function" || !st.isFile())
    throw ciFail("input", label + " is not a regular file: " + filePath);
  if (!(st.size > 0))
    throw ciFail("input", label + " is empty: " + filePath);
  return st.size;
}

// Frozen: a mutable export let any importer push a capability the
// glue never declared (checkGlueModule then hands it to the guest)
// or clear the defaults to zero caps silently; the wasm-browser
// contract copy is frozen the same way.
export const DEFAULT_CAPABILITIES = Object.freeze(
  ["cap_fs", "cap_net", "cap_host"]);

// Glue module shape + the capabilities list handed to instantiate.
// A present-but-malformed requiredCapabilities must not degrade to
// the defaults silently: the guest would run with other caps than
// the glue declared.
export function checkGlueModule(glue) {
  if (!isObj(glue) || typeof glue.instantiateSaWasm !== "function")
    throw ciFail("glue", "glue module has no instantiateSaWasm function");
  const caps = glue.requiredCapabilities;
  if (caps === undefined) return [...DEFAULT_CAPABILITIES];
  if (!Array.isArray(caps) || caps.length === 0 ||
      caps.some((c) => typeof c !== "string" || c.length === 0))
    throw ciFail("glue", "requiredCapabilities must be a non-empty array of strings");
  if (new Set(caps).size !== caps.length)
    throw ciFail("glue", "requiredCapabilities has duplicates: " + caps.join(","));
  return [...caps];
}

export function checkHostModule(mod) {
  if (!isObj(mod) || typeof mod.makeOcamlSaHost !== "function")
    throw ciFail("host", "host module has no makeOcamlSaHost function");
  return mod.makeOcamlSaHost;
}

// The created host is injected into instantiate; a non-object here
// would fail inside glue without naming the host as the culprit.
// Same exact shape the browser host-glue checkHost already
// enforces: every value an extern function (the one data field,
// _errno, numeric when present) and the core externs the guest
// cannot start without all present, named when missing. This copy
// used to check non-empty only, so a table with sys_exit as a
// string, a single extern, or a string _errno passed here and
// failed deep inside glue instantiation unnamed.
const CORE_HOST_EXTERNS = [
  "sys_exit", "sa_io_write_all", "sa_env_get", "sys_argc", "sys_argv",
  "mmap", "sa_last_errno", "sa_fd_write", "sa_time_sleep_ns",
];
export function checkHost(host) {
  if (!isObj(host) || Object.keys(host).length === 0)
    throw ciFail("host", "makeOcamlSaHost returned no extern table");
  const bad = Object.keys(host).filter((k) => k !== "_errno" &&
    typeof host[k] !== "function");
  if (bad.length)
    throw ciFail("host", "host entries not extern functions: " +
      bad.join(", "));
  if (host._errno !== undefined &&
      (typeof host._errno !== "number" ||
       !Number.isFinite(host._errno)))
    throw ciFail("host", "host._errno must be a finite number, got " +
      describeValue(host._errno));
  const missing = CORE_HOST_EXTERNS.filter(
    (k) => typeof host[k] !== "function");
  if (missing.length)
    throw ciFail("host", "host missing core externs: " +
      missing.join(", "));
  return host;
}

// Capture instance/exports/memory/buffer/main exactly once.
// Re-reading them at call time (the old checkApi-then-
// api.instance.exports.main() shape) let a getter hand the
// validator one main and the caller another -- red probe
// 2026-12-31: validated main returned 0, second access
// returned 3, and the [result] line reported exit=3 for a
// guest that never ran that function. A throwing getter on
// any of these reads likewise escaped raw with no SA_WASM_CI
// stage name. The captured shape is frozen; linearBytes
// re-captures per call because grow detaches the buffer.
function checkExports(api, stage) {
  try {
    const instance = isObj(api) ? api.instance : null;
    const exports = isObj(instance) ? instance.exports : null;
    if (!isObj(exports))
      throw ciFail(stage, "instantiate returned no instance.exports");
    const memory = exports.memory;
    const buffer = isObj(memory) ? memory.buffer : null;
    if (!(buffer instanceof ArrayBuffer))
      throw ciFail(stage, "instance.exports.memory.buffer is not an ArrayBuffer");
    const main = exports.main;
    if (typeof main !== "function")
      throw ciFail(stage, "instance.exports.main is not a function");
    return Object.freeze({ exports, memory, buffer, main });
  } catch (e) {
    if (isObj(e)) {
      const code = readProp(e, "code");
      if (code.ok && code.value === "SA_WASM_CI") throw e;
    }
    throw ciFail(stage, "instance.exports unreadable: " +
      thrownMessage(e), e);
  }
}

function pageBytes(buffer, stage) {
  const buf = new Uint8Array(buffer);
  if (buf.length === 0 || buf.length % 65536 !== 0)
    throw ciFail(stage, "linear memory length " + buf.length +
      " is not a positive multiple of 65536");
  return buf;
}

// Linear memory as bytes, re-read after main because grow detaches
// the old buffer. Length must be whole 64KiB pages; anything else
// means the memory object is not the guest linear memory and page
// accounting on it would be fiction.
export function linearBytes(api, stage = "api") {
  return pageBytes(checkExports(api, stage).buffer, stage);
}

// Returns the frozen captured { exports, memory, buffer, main }:
// callers must run the captured main, never re-read
// api.instance.exports.main.
export function checkApi(api) {
  const cap = checkExports(api, "api");
  pageBytes(cap.buffer, "api");
  return cap;
}

export function countNonzeroPages(buf) {
  if (!(buf instanceof Uint8Array))
    throw ciFail("account", "nonzero-page count needs a Uint8Array");
  if (buf.length === 0 || buf.length % 65536 !== 0)
    throw ciFail("account", "buffer length " + buf.length +
      " is not a positive multiple of 65536");
  let nz = 0;
  for (let p = 0; p < buf.length / 65536; p++) {
    const off = p * 65536;
    for (let i = 0; i < 65536; i += 8) {
      if (buf[off + i] || buf[off + i + 1] || buf[off + i + 2] || buf[off + i + 3] ||
          buf[off + i + 4] || buf[off + i + 5] || buf[off + i + 6] || buf[off + i + 7]) {
        nz++;
        break;
      }
    }
  }
  return nz;
}

function checkExitInt(n, stage) {
  if (!Number.isInteger(n) || n < -2147483648 || n > 2147483647)
    throw ciFail(stage, "exit code " + String(n) + " is not an int32");
  return n;
}

// main() return value: number or BigInt integer, nothing else.
// Number(rc) on an object/string used to produce NaN and a
// [result] exit=NaN line the accountant then choked on far away.
export function parseMainRc(rc) {
  if (typeof rc === "bigint") {
    if (rc < -2147483648n || rc > 2147483647n)
      throw ciFail("main", "main returned out-of-int32 BigInt " + rc);
    return Number(rc);
  }
  if (typeof rc !== "number")
    throw ciFail("main", "main returned non-numeric " + typeof rc);
  return checkExitInt(rc, "main");
}

// Reading a property off a thrown value can itself throw (a
// hostile or broken getter on message/exitCode/code): the read
// must not escape raw with no SA_WASM_CI code and mask the
// failure it was classifying (wasm-ci-thrown-message-funnel).
// Returns { ok, value }; ok=false means the getter threw.
function readProp(e, name) {
  try { return { ok: true, value: e[name] }; }
  catch { return { ok: false, value: undefined }; }
}

// sys_exit throw shape: exitCode property, or the glue-wrapped
// "... exit N" message (property lost in wrapping). Returns null
// when the throw carries no exit code at all; the caller reports
// that as a failed run, never as exit 0. An unreadable
// exitCode/message getter is a malformed throw shape and
// refuses by name (harness exit 2), never a raw getter escape.
export function parseThrownExit(e) {
  if (isObj(e)) {
    const ec = readProp(e, "exitCode");
    if (!ec.ok)
      throw ciFail("main", "thrown exitCode is unreadable (getter threw)");
    if (ec.value !== undefined) {
      if (typeof ec.value === "bigint") return parseMainRc(ec.value);
      return checkExitInt(ec.value, "main");
    }
    const msg = readProp(e, "message");
    if (!msg.ok)
      throw ciFail("main", "thrown message is unreadable (getter threw)");
    if (typeof msg.value === "string") {
      const m = /(?:^|\s)exit (-?[0-9]+)\s*$/.exec(msg.value);
      if (m) return checkExitInt(Number(m[1]), "main");
    }
  }
  return null;
}

export function thrownMessage(e) {
  // Never throws, bounded, single line: callers embed this in a
  // [mem] line and print it as the harness refusal, so a throwing
  // message getter, a null-prototype object (String() throws), a
  // throwing toString, or a 5000-char message must not escape
  // raw, forge an evidence line, or flood the log unbounded
  // (wasm-ci-thrown-message-funnel, describeValue caliber).
  let raw = null;
  if (isObj(e)) {
    const msg = readProp(e, "message");
    if (msg.ok && typeof msg.value === "string" && msg.value.length > 0)
      raw = msg.value;
  }
  if (raw === null) {
    try { raw = String(e); } catch { raw = null; }
  }
  if (raw === null) raw = "(unreadable " + typeof e + " throw)";
  const s = raw.replace(LINE_BREAKS_RE, " ").trim();
  if (s.length === 0) return "(empty throw)";
  return s.length > MAX_DESCRIBE_CHARS
    ? s.slice(0, MAX_DESCRIBE_CHARS) +
      "...[truncated " + s.length + " chars]"
    : s;
}

// Third element: the reading cannot be zero. A wasm linear
// memory is at least one 64KiB page and a running Node process
// has nonzero RSS/heap, so 0 there is forged or broken evidence
// (the browser gate/worker-run boundaries already refuse it);
// nonzero/external/arrayBuffers can legitimately read 0.
const RESULT_FIELDS = [
  ["linearMiB", 2, true], ["nonzeroMiB", 2], ["nodeMaxRssMiB", 1, true],
  ["rssAfterReleaseMiB", 1, true], ["rssAfterMainMiB", 1, true],
  ["heapUsedMiB", 1, true],
  ["externalMiB", 1], ["arrayBuffersMiB", 1],
];

// The one evidence line readings-account.py parses. Every numeric
// field must be finite and non-negative; a NaN/Infinity reading
// refuses here instead of emitting an unparseable or forged line.
// Readings are also bounded well under the 1e21 where toFixed
// switches to exponent notation (1e+21), which the accountant's
// decimal grammar cannot parse: 16 TiB in MiB is beyond any
// linear memory or RSS this harness can legitimately report.
export const MAX_READING_MIB = 16 * 1024 * 1024;
export const MAX_WALL_MS = 7 * 24 * 3600 * 1000;
export function formatResultLine(f) {
  if (!isObj(f)) throw ciFail("result", "result fields must be an object");
  if (!Array.isArray(f.guestArgs) || f.guestArgs.length === 0)
    throw ciFail("result", "result needs guestArgs");
  const guest = f.guestArgs.map(checkGuestArg).join(" ");
  if (f.inputMode !== "bytes" && f.inputMode !== "module")
    throw ciFail("result", "inputMode must be bytes|module, got " + String(f.inputMode));
  const exit = f.exit === null ? "null" : String(checkExitInt(f.exit, "result"));
  const parts = ["[result] guest=" + guest, "inputMode=" + f.inputMode, "exit=" + exit];
  for (const [name, digits, positive] of RESULT_FIELDS) {
    const v = f[name];
    if (typeof v !== "number" || !Number.isFinite(v) || v < 0 ||
        (positive && v === 0) || v > MAX_READING_MIB)
      throw ciFail("result", name + "=" + String(v) +
        " is not a finite " + (positive ? "positive " : "") +
        "reading within " + (positive ? "(0.." : "0..") +
        MAX_READING_MIB + "MiB");
    // Printed shape: a positive reading under half the last
    // printed digit (heapUsedMiB=0.04 at one decimal) prints as
    // 0.0, which readings-account.py refuses as a zero live
    // reading; the producer gate must refuse it here instead of
    // emitting evidence the accountant rejects downstream.
    if (positive && Number(v.toFixed(digits)) === 0)
      throw ciFail("result", name + "=" + String(v) +
        " prints as zero at " + digits + " decimals; a live " +
        "reading that small is not evidence");
    parts.push(name + "=" + v.toFixed(digits));
  }
  // Whole pages, as on the browser side (contract/gate/worker-run):
  // linear memory grows in 64KiB pages, so linearMiB is a multiple
  // of 0.0625 and at least one page; nonzeroMiB counts whole pages
  // inside it (nzPages * 0.0625, 0 legitimately), so a fractional
  // page or a nonzero account larger than linear itself is forged
  // or broken evidence, not a reading.
  if (f.linearMiB < 0.0625 || !Number.isInteger(f.linearMiB * 16))
    throw ciFail("result", "linearMiB=" + String(f.linearMiB) +
      " is not a whole number of 64KiB wasm pages");
  if (!Number.isInteger(f.nonzeroMiB * 16))
    throw ciFail("result", "nonzeroMiB=" + String(f.nonzeroMiB) +
      " is not a whole number of 64KiB wasm pages");
  if (f.nonzeroMiB > f.linearMiB)
    throw ciFail("result", "nonzeroMiB=" + String(f.nonzeroMiB) +
      " exceeds linearMiB=" + String(f.linearMiB) +
      "; nonzero pages are a subset of linear memory");
  // Peak order, same subset shape: nodeMaxRssMiB is the process
  // peak sampled after both current-RSS readings, so a current
  // reading above the peak is impossible; arrayBuffers is a
  // subset of external in the same memoryUsage snapshot.
  for (const k of ["rssAfterReleaseMiB", "rssAfterMainMiB"])
    if (f[k] > f.nodeMaxRssMiB)
      throw ciFail("result", k + "=" + String(f[k]) +
        " exceeds nodeMaxRssMiB=" + String(f.nodeMaxRssMiB) +
        "; a current RSS cannot exceed the process peak");
  if (f.arrayBuffersMiB > f.externalMiB)
    throw ciFail("result", "arrayBuffersMiB=" +
      String(f.arrayBuffersMiB) + " exceeds externalMiB=" +
      String(f.externalMiB) +
      "; arrayBuffers is a subset of external");
  if (!Number.isInteger(f.wallMs) || f.wallMs < 0 || f.wallMs > MAX_WALL_MS)
    throw ciFail("result", "wallMs=" + String(f.wallMs) +
      " is not an integer within 0.." + MAX_WALL_MS);
  parts.push("wallMs=" + f.wallMs);
  return parts.join(" ");
}

// One physical line, always: a message carrying a line boundary
// (CR/LF, or the U+0085/U+2028/U+2029 boundaries Python's
// splitlines also splits on) could forge a [result]/[mem]
// evidence line in the log the accountant parses. Boundaries
// become spaces.
export function singleLine(s) {
  return String(s).replace(LINE_BREAKS_RE, " ").trim();
}

// Stage wrapper for the harness's own steps (imports, compile,
// instantiate): failures refuse naming the stage, so the caller
// can exit 2 (harness broke) instead of a bare stack whose exit
// code is indistinguishable from the guest exiting nonzero.
export function stageError(stage, e) {
  // code read through readProp: a throwing code getter used to
  // escape raw here, before the stage could name itself.
  if (isObj(e)) {
    const code = readProp(e, "code");
    if (code.ok && code.value === "SA_WASM_CI") return e;
  }
  return ciFail(stage, singleLine(thrownMessage(e)) || "(no message)", e);
}
export async function runStage(stage, fn) {
  try { return await fn(); }
  catch (e) { throw stageError(stage, e); }
}
export function runStageSync(stage, fn) {
  try { return fn(); }
  catch (e) { throw stageError(stage, e); }
}

// process.resourceUsage().maxRSS units are platform-defined:
// KiB on Linux, bytes on macOS. Dividing by 1024 everywhere
// reports a 1024x-too-large peak on macOS; an unknown platform
// refuses rather than publishing a guessed reading.
export function maxRssMiB(resourceUsage, platform) {
  const v = isObj(resourceUsage) ? resourceUsage.maxRSS : undefined;
  if (typeof v !== "number" || !Number.isFinite(v) || v <= 0)
    throw ciFail("account", "maxRSS=" + String(v) +
      " is not a finite positive reading");
  if (platform === "linux") return v / 1024;
  if (platform === "darwin") return v / 1048576;
  throw ciFail("account", "maxRSS units unknown on platform " +
    String(platform) + "; refusing to guess the peak reading");
}

// Guest output line prefixer. Prefixing only the chunk start (the
// old writeOut) lets guest text after an embedded newline or CR
// begin a fresh log line and forge [result]/[mem] evidence.
// Every physical line gets the prefix; a trailing partial line is
// buffered until its newline or flush(), so harness lines never
// concatenate onto guest text. CR and CRLF both end a line.
export function createLinePrefixer(prefix, write) {
  if (typeof prefix !== "string" || prefix.length === 0 ||
      LINE_BREAK_RE.test(prefix))
    throw ciFail("guest-out", "line prefix must be a plain string");
  if (typeof write !== "function")
    throw ciFail("guest-out", "line prefixer needs a write function");
  let pending = "";
  const emit = (line) => write(prefix + line + "\n");
  return {
    write(chunk) {
      if (typeof chunk !== "string")
        throw ciFail("guest-out", "guest output chunk is not a string");
      pending += chunk.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\u0085\u2028\u2029]/g, " ");
      for (;;) {
        const m = /\r\n|\r|\n/.exec(pending);
        if (!m) break;
        // A trailing CR may be half of a CRLF split across chunks.
        if (m[0] === "\r" && m.index === pending.length - 1) break;
        emit(pending.slice(0, m.index));
        pending = pending.slice(m.index + m[0].length);
      }
    },
    flush() {
      if (pending.length === 0) return;
      emit(pending.replace(/\r$/, ""));
      pending = "";
    },
  };
}

// The stream-probe child's stdout is evidence too: it must carry
// exactly its two [mem] lines. Empty output, a missing release
// line, or any other line (above all a forged [result]) means
// the requested streaming measurement did not happen.
export function checkStreamProbeOutput(text) {
  if (typeof text !== "string" || text.trim().length === 0)
    throw ciFail("stream-probe", "child produced no output");
  const lines = text.trim().split(/\r\n|\r|\n/);
  // Producer shape, same as readings-account.py NUM1: the child
  // prints every reading toFixed(1), so an integer (maxrss=210)
  // or a three-decimal reading (rss=200.555) is a shape no run
  // emits; a loose decimal class accepted both here and the
  // accountant refused them downstream, two gates disagreeing
  // on the same evidence.
  const num = "\\d+\\.\\d";
  const compile = new RegExp("^\\[mem\\] stream compile (\\d+)ms maxrss=(" +
    num + ")MiB rss=(" + num + ")MiB \\(child, isolated\\)$");
  const release = new RegExp("^\\[mem\\] stream release rss=(" + num +
    ")MiB maxrss=(" + num + ")MiB \\(child, isolated\\)$");
  const cm = lines.length === 2 ? compile.exec(lines[0]) : null;
  const rm = lines.length === 2 ? release.exec(lines[1]) : null;
  // Peak order: maxrss is the monotonic process peak, so each
  // line's current rss sits at or under its maxrss and the
  // release peak cannot fall below the compile peak. The child
  // samples rss before maxrss on both lines, so a real run
  // satisfies this by construction.
  const peakOrder = cm && rm &&
    Number(cm[3]) <= Number(cm[2]) && Number(rm[1]) <= Number(rm[2]) &&
    Number(rm[2]) >= Number(cm[2]);
  if (!cm || !rm || !peakOrder ||
      [cm[2], cm[3], rm[1], rm[2]].some(
        (v) => !(Number(v) > 0 && Number(v) <= MAX_READING_MIB)) ||
      !(Number(cm[1]) <= MAX_WALL_MS))
    throw ciFail("stream-probe",
      "child output is not its two [mem] lines: " + singleLine(text).slice(0, 200));
  return lines;
}
