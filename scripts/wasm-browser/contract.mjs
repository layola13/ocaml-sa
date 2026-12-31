// Glue/host/api contract boundary, pure and node-testable.
//
// U+0085 (NEL) is named explicitly in the control classes below:
// JS \s covers U+2028/U+2029 but not NEL, while log consumers
// splitting with Python splitlines() break on all three, so a
// NEL inside a URL/argv/name could forge a fresh log line.
//
// Before this, worker.mjs trusted every shape it was handed: glue
// missing instantiateSaWasm or host missing makeOcamlSaHost surfaced
// as a bare TypeError naming neither module nor export, and the
// entry point was api.main with a silent rc=0 when absent -- while
// the proven server path (scripts/wasm-ci/run-mem.mjs, CI rounds
// two to five) runs api.instance.exports.main(). If the glue only
// exports the instance shape, the browser guest never ran at all
// and still reported exit rc=0. The worker also omitted the third
// instantiateSaWasm argument (capabilities) the server passes, and
// a sys_exit throw wrapped by the glue loses its exitCode property
// (server-proven), so a clean guest exit read as a worker error.
//
// This module pins the contract: validated glue/host entries,
// capabilities mirroring the server default, main resolved from
// instance.exports.main (api.main accepted only as a validated
// function), memory read fresh each time (grow detaches the old
// buffer), and exit codes that must be integers -- from the return
// value, the exitCode property, or the glue-wrapped message tail.
// Any violation throws SA_BROWSER_CONTRACT naming the missing piece;
// nothing defaults to success.
// Frozen: a mutable export let any importer push a capability the
// guest then received from capabilitiesOf({}) with no refusal.
export const DEFAULT_CAPABILITIES = Object.freeze(
  ["cap_fs", "cap_net", "cap_host"]);

function refuse(message) {
  throw Object.assign(new Error("browser glue contract: " + message),
    { code: "SA_BROWSER_CONTRACT" });
}

const MAX_DIAG_CHARS = 500;
const boundChars = (s) => s.length > MAX_DIAG_CHARS
  ? s.slice(0, MAX_DIAG_CHARS) + "...[truncated " + s.length + " chars]"
  : s;

// A refused value as bounded diagnostic text. Never throws:
// bare JSON.stringify on a BigInt/circular requiredCapabilities
// (itself or an element, or a throwing toJSON) and on a circular
// main return / thrown exitCode used to escape as a raw
// TypeError with no SA_BROWSER_CONTRACT code, masking the
// refusal it was formatting; a Symbol read as "got undefined"
// (or null nested in the caps array). The replacer names nested
// BigInt/Symbol/function elements instead of throwing on the
// first and nulling the rest (browser-contract-refuse-value-
// format-funnel, same caliber as main.mjs / fetch.mjs).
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

function entry(mod, name, where) {
  // A module namespace is never an array: capabilitiesOf already
  // refuses an array glue, and an array with the entry function
  // hung on it is the same wrong shape reaching a sibling boundary.
  if (!mod || (typeof mod !== "object" && typeof mod !== "function") ||
      Array.isArray(mod))
    refuse(where + " module did not load as an object, got " +
      (mod === null ? "null" :
        Array.isArray(mod) ? "array" : typeof mod));
  if (typeof mod[name] !== "function")
    refuse(where + " module has no " + name + " function export, got " +
      typeof mod[name]);
  return mod[name];
}

// Returns the instantiate function. syncDelayMs is optional (frozen
// glue has none, sleep.mjs falls back), but present-and-not-a-function
// is a broken glue, not a fallback case.
export function glueEntry(mod, where = "glue") {
  const instantiate = entry(mod, "instantiateSaWasm", where);
  if (mod.syncDelayMs !== undefined &&
      typeof mod.syncDelayMs !== "function")
    refuse(where + ".syncDelayMs is present but not a function, got " +
      typeof mod.syncDelayMs);
  return instantiate;
}

export function hostEntry(mod, where = "host") {
  return entry(mod, "makeOcamlSaHost", where);
}

// Third instantiateSaWasm argument, mirroring run-mem.mjs: the
// glue's own requiredCapabilities when declared, else the server
// default trio. A declared-but-malformed list refuses instead of
// silently widening or narrowing what the guest may use: the server
// checkGlueModule already refuses duplicates, and a blank or
// whitespace-padded name matches no capability the glue knows, so
// both shapes refuse here too instead of reaching instantiate.
// The glue itself must be a module-shaped object too: passing
// undefined/a string/a number/an array used to fall through to the
// default trio, silently rewriting the guest's capability surface
// when the caller handed over the wrong thing entirely.
export function capabilitiesOf(glue, where = "glue") {
  if (!glue || (typeof glue !== "object" &&
        typeof glue !== "function") || Array.isArray(glue))
    refuse(where + " module did not load as an object, got " +
      (glue === null ? "null" :
        Array.isArray(glue) ? "array" : typeof glue) +
      "; refusing to default the capability surface");
  const caps = glue.requiredCapabilities;
  if (caps === undefined) return [...DEFAULT_CAPABILITIES];
  if (!Array.isArray(caps) || caps.length === 0 ||
      caps.some((c) => typeof c !== "string" ||
        !/^[^\s\x00-\x1f\x7f\u0085]+$/.test(c)))
    refuse(where + ".requiredCapabilities must be a non-empty array " +
      "of capability names without whitespace or control " +
      "characters, got " + describeValue(caps));
  if (new Set(caps).size !== caps.length)
    refuse(where + ".requiredCapabilities has duplicates: " +
      caps.join(","));
  return [...caps];
}

function exportsOf(api) {
  const inst = api && api.instance;
  // instance and instance.exports are plain objects in every real
  // glue; an array with exports/main hung on it is a wrong shape,
  // not an instance or an exports table (instantiateGuest in
  // host-glue.mjs refuses it the same way).
  if (!inst || typeof inst !== "object" || Array.isArray(inst))
    return null;
  const ex = inst.exports;
  return ex && typeof ex === "object" && !Array.isArray(ex) ? ex : null;
}

// The guest entry point. instance.exports.main is the shape the
// server path proves; api.main is accepted only if it is actually a
// function. Neither present refuses -- never a fabricated rc=0.
export function mainOf(api) {
  if (!api || typeof api !== "object" || Array.isArray(api))
    refuse("instantiateSaWasm returned no api object, got " +
      (api === null ? "null" :
        Array.isArray(api) ? "array" : typeof api));
  const ex = exportsOf(api);
  if (ex && typeof ex.main === "function") return ex.main;
  if (typeof api.main === "function") return api.main;
  refuse("api has no entry point: instance.exports.main is " +
    (ex ? typeof ex.main : "unreachable (no instance.exports)") +
    " and api.main is " + typeof api.main);
}

// Linear memory size, read fresh on every call: memory.grow
// detaches the previous buffer, so a cached byteLength would
// under-report the post-main account.
export function linearMiB(api) {
  const ex = exportsOf(api);
  const mem = ex && ex.memory;
  const buf = mem && typeof mem === "object" && !Array.isArray(mem)
    ? mem.buffer : null;
  // The buffer must be a real ArrayBuffer (or SharedArrayBuffer):
  // an array or plain object with byteLength hung on it used to
  // compute a memory account from a fake shape, fractional or not.
  const isBuffer = buf instanceof ArrayBuffer ||
    (typeof SharedArrayBuffer !== "undefined" &&
     buf instanceof SharedArrayBuffer);
  if (!isBuffer || buf.byteLength <= 0)
    refuse("api.instance.exports.memory.buffer is not a readable " +
      "non-empty buffer, got " +
      (buf ? String(buf.byteLength) : typeof buf));
  // Whole pages only: wasm memory grows in 64KiB pages, so a
  // 100-byte or 65537-byte buffer is a fake shape or the wrong
  // object, and its fraction-of-a-page account is bogus evidence.
  if (buf.byteLength % 65536 !== 0)
    refuse("api.instance.exports.memory.buffer byteLength " +
      buf.byteLength + " is not a whole number of 64KiB wasm " +
      "pages; refusing a fractional-page memory account");
  return buf.byteLength / 1048576;
}

function exitInt(v, where) {
  const n = typeof v === "bigint" ? Number(v) : v;
  if (typeof n !== "number" || !Number.isInteger(n) ||
      n < -2147483648 || n > 2147483647)
    refuse(where + " must be an integer exit code, got " +
      describeValue(v));
  return n;
}

// Run the guest main and return its integer exit code. A main that
// returns undefined/NaN/a float/a string has not reported an exit
// code; that refuses instead of becoming rc=undefined downstream.
export function runMain(api) {
  return exitInt(mainOf(api)(), "main() return value");
}

// Exit code carried by a thrown sys_exit, or null when the throw is
// a genuine error the caller must rethrow. The glue wraps host
// throws and drops the exitCode property, leaving the message tail
// "... exit N" (server-proven in run-mem.mjs); both shapes parse,
// but a present-and-junk exitCode refuses rather than guessing.
export function exitCodeFromError(e) {
  if (e && e.exitCode !== undefined)
    return exitInt(e.exitCode, "thrown exitCode");
  const m = e && typeof e.message === "string" &&
    /(?:^|\s)exit (-?\d+)\s*$/.exec(e.message);
  return m ? exitInt(Number(m[1]), "wrapped exit code") : null;
}
