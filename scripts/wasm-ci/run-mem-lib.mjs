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

export function ciFail(stage, message, cause) {
  const e = new Error("SA_WASM_CI " + stage + ": " + message);
  e.code = "SA_WASM_CI";
  e.stage = stage;
  if (cause !== undefined) e.cause = cause;
  return e;
}

const isObj = (v) => v !== null && (typeof v === "object" || typeof v === "function");

// Env mode switches: only "1" (on), "0" (off) or unset (off).
// Anything else ("true", "yes", "", " 1") is an operator error that
// must not silently pick a measurement mode.
export function parseFlagEnv(env, name) {
  if (!isObj(env)) throw ciFail("env", "env must be an object");
  const v = env[name];
  if (v === undefined || v === "0") return false;
  if (v === "1") return true;
  throw ciFail("env", name + "=" + JSON.stringify(v) +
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
    throw ciFail("env", name + "=" + JSON.stringify(v) +
      " is not a decimal KiB count");
  const n = Number(v);
  if (!Number.isSafeInteger(n) || n <= 0 || n > MAX_GC_KB)
    throw ciFail("env", name + "=" + v + " KiB is outside 1.." + MAX_GC_KB);
  return String(n);
}

function checkGuestArg(a) {
  if (typeof a !== "string" || a.length === 0)
    throw ciFail("args", "guest arguments must be non-empty strings");
  // The [result] line is one line and readings-account.py splits it
  // on " inputMode="; a guest arg carrying either would forge or
  // break the evidence line.
  if (/[\u0000-\u001f\u007f]/.test(a) || a.includes(" inputMode="))
    throw ciFail("args", "guest argument " + JSON.stringify(a) +
      " contains a control character or the result-line separator");
  return a;
}

// run-mem argv after the script name: DIR GUEST_ARG...
export function parseRunMemArgs(argv) {
  if (!Array.isArray(argv) || argv.length < 2)
    throw ciFail("args", "usage: run-mem.mjs DIR GUEST_ARG... (e.g. --version)");
  const [dir, ...guestArgs] = argv;
  if (typeof dir !== "string" || dir.length === 0 || /[\u0000-\u001f\u007f]/.test(dir))
    throw ciFail("args", "DIR must be a non-empty path string");
  return { dir, guestArgs: guestArgs.map(checkGuestArg) };
}

// stream-probe argv: exactly one FILE.wasm. Extra args used to be
// silently ignored, which can measure the wrong file.
export function parseStreamProbeArgs(argv) {
  if (!Array.isArray(argv) || argv.length !== 1)
    throw ciFail("args", "usage: stream-probe.mjs FILE.wasm (exactly one file)");
  const [file] = argv;
  if (typeof file !== "string" || file.length === 0 || /[\u0000-\u001f\u007f]/.test(file))
    throw ciFail("args", "FILE.wasm must be a non-empty path string");
  return { file };
}

// statFn is fs.statSync-shaped; injected so tests need no disk.
export function assertRegularFile(statFn, filePath, label) {
  let st;
  try { st = statFn(filePath); }
  catch (e) { throw ciFail("input", label + " not readable: " + filePath, e); }
  if (!st || typeof st.isFile !== "function" || !st.isFile())
    throw ciFail("input", label + " is not a regular file: " + filePath);
  if (!(st.size > 0))
    throw ciFail("input", label + " is empty: " + filePath);
  return st.size;
}

export const DEFAULT_CAPABILITIES = ["cap_fs", "cap_net", "cap_host"];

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
export function checkHost(host) {
  if (!isObj(host) || Object.keys(host).length === 0)
    throw ciFail("host", "makeOcamlSaHost returned no extern table");
  return host;
}

function checkExports(api, stage) {
  const exports = isObj(api) && isObj(api.instance) ? api.instance.exports : null;
  if (!isObj(exports))
    throw ciFail(stage, "instantiate returned no instance.exports");
  if (!isObj(exports.memory) || !(exports.memory.buffer instanceof ArrayBuffer))
    throw ciFail(stage, "instance.exports.memory.buffer is not an ArrayBuffer");
  if (typeof exports.main !== "function")
    throw ciFail(stage, "instance.exports.main is not a function");
  return exports;
}

// Linear memory as bytes, re-read after main because grow detaches
// the old buffer. Length must be whole 64KiB pages; anything else
// means the memory object is not the guest linear memory and page
// accounting on it would be fiction.
export function linearBytes(api, stage = "api") {
  const { memory } = checkExports(api, stage);
  const buf = new Uint8Array(memory.buffer);
  if (buf.length === 0 || buf.length % 65536 !== 0)
    throw ciFail(stage, "linear memory length " + buf.length +
      " is not a positive multiple of 65536");
  return buf;
}

export function checkApi(api) {
  const exports = checkExports(api, "api");
  linearBytes(api, "api");
  return exports;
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

// sys_exit throw shape: exitCode property, or the glue-wrapped
// "... exit N" message (property lost in wrapping). Returns null
// when the throw carries no exit code at all; the caller reports
// that as a failed run, never as exit 0.
export function parseThrownExit(e) {
  if (isObj(e) && e.exitCode !== undefined) {
    if (typeof e.exitCode === "bigint") return parseMainRc(e.exitCode);
    return checkExitInt(e.exitCode, "main");
  }
  const msg = isObj(e) && typeof e.message === "string" ? e.message : null;
  if (msg !== null) {
    const m = /(?:^|\s)exit (-?[0-9]+)\s*$/.exec(msg);
    if (m) return checkExitInt(Number(m[1]), "main");
  }
  return null;
}

export function thrownMessage(e) {
  // Single line: callers embed this in a [mem] line, and a message
  // with an embedded newline/CR could forge an evidence line.
  const raw = isObj(e) && typeof e.message === "string" && e.message.length > 0
    ? e.message : String(e);
  const s = raw.replace(/[\u0000-\u001f\u007f]+/g, " ").trim();
  return s.length > 0 ? s : "(empty throw)";
}

const RESULT_FIELDS = [
  ["linearMiB", 2], ["nonzeroMiB", 2], ["nodeMaxRssMiB", 1],
  ["rssAfterReleaseMiB", 1], ["rssAfterMainMiB", 1], ["heapUsedMiB", 1],
  ["externalMiB", 1], ["arrayBuffersMiB", 1],
];

// The one evidence line readings-account.py parses. Every numeric
// field must be finite and non-negative; a NaN/Infinity reading
// refuses here instead of emitting an unparseable or forged line.
export function formatResultLine(f) {
  if (!isObj(f)) throw ciFail("result", "result fields must be an object");
  if (!Array.isArray(f.guestArgs) || f.guestArgs.length === 0)
    throw ciFail("result", "result needs guestArgs");
  const guest = f.guestArgs.map(checkGuestArg).join(" ");
  if (f.inputMode !== "bytes" && f.inputMode !== "module")
    throw ciFail("result", "inputMode must be bytes|module, got " + String(f.inputMode));
  const exit = f.exit === null ? "null" : String(checkExitInt(f.exit, "result"));
  const parts = ["[result] guest=" + guest, "inputMode=" + f.inputMode, "exit=" + exit];
  for (const [name, digits] of RESULT_FIELDS) {
    const v = f[name];
    if (typeof v !== "number" || !Number.isFinite(v) || v < 0)
      throw ciFail("result", name + "=" + String(v) + " is not a finite reading");
    parts.push(name + "=" + v.toFixed(digits));
  }
  if (!Number.isInteger(f.wallMs) || f.wallMs < 0)
    throw ciFail("result", "wallMs=" + String(f.wallMs) + " is not a non-negative integer");
  parts.push("wallMs=" + f.wallMs);
  return parts.join(" ");
}

// One physical line, always: a message carrying newlines (or a
// bare CR, which Python's universal-newline reading also splits
// on) could forge a [result]/[mem] evidence line in the log the
// accountant parses. Control characters become spaces.
export function singleLine(s) {
  return String(s).replace(/[\u0000-\u001f\u007f]+/g, " ").trim();
}

// Stage wrapper for the harness's own steps (imports, compile,
// instantiate): failures refuse naming the stage, so the caller
// can exit 2 (harness broke) instead of a bare stack whose exit
// code is indistinguishable from the guest exiting nonzero.
export function stageError(stage, e) {
  if (isObj(e) && e.code === "SA_WASM_CI") return e;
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
  if (typeof v !== "number" || !Number.isFinite(v) || v < 0)
    throw ciFail("account", "maxRSS=" + String(v) + " is not a finite reading");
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
      /[\u0000-\u001f\u007f]/.test(prefix))
    throw ciFail("guest-out", "line prefix must be a plain string");
  if (typeof write !== "function")
    throw ciFail("guest-out", "line prefixer needs a write function");
  let pending = "";
  const emit = (line) => write(prefix + line + "\n");
  return {
    write(chunk) {
      if (typeof chunk !== "string")
        throw ciFail("guest-out", "guest output chunk is not a string");
      pending += chunk.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, " ");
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
  const compile = /^\[mem\] stream compile \d+ms maxrss=[\d.]+MiB rss=[\d.]+MiB \(child, isolated\)$/;
  const release = /^\[mem\] stream release rss=[\d.]+MiB maxrss=[\d.]+MiB \(child, isolated\)$/;
  if (lines.length !== 2 || !compile.test(lines[0]) || !release.test(lines[1]))
    throw ciFail("stream-probe",
      "child output is not its two [mem] lines: " + singleLine(text).slice(0, 200));
  return lines;
}
