// Host/glue injection boundary, pure and node-testable.
//
// U+0085 (NEL) is named explicitly in the control classes below:
// JS \s covers U+2028/U+2029 but not NEL, while log consumers
// splitting with Python splitlines() break on all three, so a
// NEL inside a URL/argv/name could forge a fresh log line.
//
// contract.mjs validates that the glue/host modules export the entry
// functions; this module validates what crosses the boundary when
// those entries are actually called. Before this, worker.mjs passed
// makeOcamlSaHost(...) straight into instantiateSaWasm unchecked: a
// host factory returning null, an empty object, or a table with
// non-function externs surfaced deep inside glue instantiation (or
// at the first guest extern call) as a bare TypeError naming neither
// the host module nor the missing extern. The makeFs callback had
// the same shape in reverse: host.mjs Object.assigns whatever
// fs.externs(ctx) returns, so a junk return silently installed no
// FS externs at all and the guest ran against the in-memory stubs.
// And an instantiateSaWasm throw or junk api return was reported
// without naming the instantiate stage.
//
// Rules, all refusing with SA_BROWSER_HOST naming the stage and the
// offending piece, original error kept as cause:
// - opts fields are an exact whitelist (argv/env/terminal plus the
//   seven callbacks): an unknown field refuses by name, because a
//   typo like termianl/writeout otherwise passed straight through
//   to the factory and the host silently ran with its defaults.
//   Callbacks must be functions when present, argv an array of
//   strings, env an object of strings, terminal a boolean: a
//   malformed injection fails here, not inside the host at first
//   use (terminal was not checked at all, so "yes" was accepted).
// - makeFs is wrapped so its externs return is validated (non-empty
//   object, every value a function) before host.mjs assigns it.
// - the created host must be a non-empty object whose values are
//   extern functions (the one data field, _errno, must be numeric
//   when present) and must carry the core externs the guest cannot
//   start without; missing ones are named, all of them at once.
// - instantiate is awaited under its stage name and its api return
//   must be an object exposing instance.exports or a main function,
//   so a junk return refuses here instead of as a memory-read error.
// - validated containers are handed over as copies: opts was only
//   shallow-spread, so argv/env stayed aliased to the caller's
//   array/object and mutating them after createHost rewrote the
//   shape checkOpts had just approved inside the factory's opts;
//   capabilities likewise crossed into the awaited instantiate by
//   reference, mutable from either side while it ran.
// - refusal messages format the refused value through a
//   never-throwing bounded funnel: bare JSON.stringify on a
//   BigInt/circular argv/env/terminal/_errno/capabilities (or a
//   throwing toJSON) threw raw with no SA_BROWSER_HOST code and
//   masked the refusal, a Symbol read as null/{}/undefined, a
//   huge unknown-field key entered unbounded, and errText
//   leaked a hostile error's throwing message getter raw.
// Frozen: clearing a mutable export silently disarmed the
// core-extern gate in checkHost below.
export const CORE_HOST_EXTERNS = Object.freeze([
  "sys_exit", "sa_io_write_all", "sa_env_get", "sys_argc", "sys_argv",
  "mmap", "sa_last_errno", "sa_fd_write", "sa_time_sleep_ns",
]);

function refuse(message, cause) {
  const e = new Error("browser host/glue: " + message);
  e.code = "SA_BROWSER_HOST";
  if (cause !== undefined) e.cause = cause;
  throw e;
}

const isObject = (v) => !!v && typeof v === "object" && !Array.isArray(v);

const MAX_DIAG_CHARS = 500;
const boundChars = (s) => s.length > MAX_DIAG_CHARS
  ? s.slice(0, MAX_DIAG_CHARS) + "...[truncated " + s.length + " chars]"
  : s;

// A refused value as bounded diagnostic text. Never throws:
// bare JSON.stringify on a BigInt/circular argv/env/terminal/
// _errno/capabilities (itself or an element, or a throwing
// toJSON) used to escape as a raw TypeError with no
// SA_BROWSER_HOST code, masking the refusal it was formatting;
// a Symbol element read as null, a Symbol env value vanished
// into {}, a Symbol terminal/_errno read as "got undefined",
// and a huge unknown-field key entered the message unbounded.
// The replacer names nested BigInt/Symbol/function elements
// instead of throwing on the first and nulling the rest
// (browser-host-glue-refuse-value-format-funnel, same caliber
// as contract.mjs / main.mjs / fetch.mjs).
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

// Error text that never throws and is bounded: a hostile
// error's throwing message getter used to leak straight out of
// the refusal reporting it, with no SA_BROWSER_HOST code.
function errText(e) {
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
  return boundChars(s);
}

const OPT_CALLBACKS = ["writeOut", "writeErr", "readStdin",
  "unreadStdin", "winsize", "sleepMs", "makeFs"];
const OPT_FIELDS = ["argv", "env", "terminal", ...OPT_CALLBACKS];

function checkOpts(opts, where) {
  if (!isObject(opts))
    refuse(where + " opts must be an object, got " +
      (opts === null ? "null" : typeof opts));
  for (const k of Object.keys(opts))
    if (!OPT_FIELDS.includes(k))
      refuse(where + " opts has unknown field " +
        describeValue(k) + "; known fields are " +
        OPT_FIELDS.join(", "));
  for (const k of OPT_CALLBACKS)
    if (opts[k] !== undefined && typeof opts[k] !== "function")
      refuse(where + " opts." + k + " must be a function, got " +
        typeof opts[k]);
  if (opts.argv !== undefined &&
      (!Array.isArray(opts.argv) ||
       opts.argv.some((a) => typeof a !== "string")))
    refuse(where + " opts.argv must be an array of strings, got " +
      describeValue(opts.argv));
  if (opts.env !== undefined &&
      (!isObject(opts.env) ||
       Object.values(opts.env).some((v) => typeof v !== "string")))
    refuse(where + " opts.env must be an object of strings, got " +
      describeValue(opts.env));
  if (opts.terminal !== undefined &&
      typeof opts.terminal !== "boolean")
    refuse(where + " opts.terminal must be a boolean, got " +
      describeValue(opts.terminal));
}

// The externs table makeFs hands back for Object.assign into the
// host: non-empty, every value callable. A junk table would
// otherwise install nothing and leave the guest on stub externs.
export function checkExterns(table, where = "makeFs") {
  if (!isObject(table))
    refuse(where + " externs must be an object, got " +
      (table === null ? "null" : typeof table));
  const keys = Object.keys(table);
  if (keys.length === 0)
    refuse(where + " externs is empty; refusing to run the guest " +
      "against stub externs");
  const bad = keys.filter((k) => typeof table[k] !== "function");
  if (bad.length)
    refuse(where + " externs not functions: " + bad.join(", "));
  return table;
}

export function checkHost(host, where = "host") {
  if (!isObject(host))
    refuse(where + " makeOcamlSaHost must return a host object, got " +
      (host === null ? "null" : typeof host));
  const keys = Object.keys(host);
  if (keys.length === 0)
    refuse(where + " makeOcamlSaHost returned an empty host; " +
      "refusing to instantiate against no externs");
  const bad = keys.filter((k) => k !== "_errno" &&
    typeof host[k] !== "function");
  if (bad.length)
    refuse(where + " host entries not extern functions: " +
      bad.join(", "));
  if (host._errno !== undefined &&
      (typeof host._errno !== "number" ||
       !Number.isFinite(host._errno)))
    refuse(where + " host._errno must be a finite number, got " +
      describeValue(host._errno));
  const missing = CORE_HOST_EXTERNS.filter(
    (k) => typeof host[k] !== "function");
  if (missing.length)
    refuse(where + " host missing core externs: " +
      missing.join(", "));
  return host;
}

// Call the host factory under its stage name, with the worker's
// injected opts checked first and makeFs wrapped so the FS externs
// it returns are validated before the host assigns them.
export function createHost(makeHost, getApi, opts, where = "host") {
  if (typeof makeHost !== "function")
    refuse(where + " makeOcamlSaHost is not a function, got " +
      typeof makeHost);
  if (typeof getApi !== "function")
    refuse(where + " getApi must be a function, got " + typeof getApi);
  checkOpts(opts, where);
  const wrapped = { ...opts };
  // Copy the two nested containers checkOpts just validated, so
  // later mutation of the caller's argv/env cannot rewrite the
  // approved shape inside the opts the factory received.
  if (opts.argv !== undefined) wrapped.argv = [...opts.argv];
  if (opts.env !== undefined) wrapped.env = { ...opts.env };
  if (opts.makeFs !== undefined) {
    const makeFs = opts.makeFs;
    wrapped.makeFs = (ctx) => {
      let table;
      try { table = makeFs(ctx); }
      catch (e) {
        refuse(where + " makeFs externs failed: " + errText(e), e);
      }
      return checkExterns(table, where + " makeFs");
    };
  }
  let host;
  try { host = makeHost(getApi, wrapped); }
  catch (e) {
    if (e && e.code === "SA_BROWSER_HOST") throw e;
    refuse(where + " makeOcamlSaHost failed: " + errText(e), e);
  }
  return checkHost(host, where);
}

// Await glue instantiation under its stage name; the api return
// must expose instance.exports (server-proven shape) or a main
// function, checked here so a junk return names instantiate rather
// than surfacing later as a linear-memory read failure.
export async function instantiateGuest(instantiate, module, host,
    capabilities, where = "glue") {
  if (typeof instantiate !== "function")
    refuse(where + " instantiateSaWasm is not a function, got " +
      typeof instantiate);
  if (!isObject(module) && typeof module !== "function")
    refuse(where + " wasm module must be an object, got " +
      (module === null ? "null" : typeof module));
  checkHost(host, where + " instantiate host");
  if (!Array.isArray(capabilities) || capabilities.length === 0 ||
      capabilities.some((c) => typeof c !== "string" ||
        !/^[^\s\x00-\x1f\x7f\u0085]+$/.test(c)))
    refuse(where + " capabilities must be a non-empty array of " +
      "capability names without whitespace or control " +
      "characters, got " + describeValue(capabilities));
  if (new Set(capabilities).size !== capabilities.length)
    refuse(where + " capabilities has duplicates: " +
      capabilities.join(","));
  let api;
  // Hand over a copy: instantiate is awaited, and the caller's
  // array must not be mutable into (or out of) the validated list
  // while it runs.
  try { api = await instantiate(module, host, [...capabilities]); }
  catch (e) {
    refuse(where + " instantiateSaWasm failed: " + errText(e), e);
  }
  // An array instance with exports hung on it is the same wrong
  // shape contract.mjs exportsOf refuses; only a plain-object
  // instance exposes an exports table.
  const exports = api && isObject(api.instance)
    ? api.instance.exports : null;
  if (!isObject(api) ||
      (!isObject(exports) && typeof api.main !== "function"))
    refuse(where + " instantiateSaWasm returned no usable api: " +
      "instance.exports is " +
      (exports ? typeof exports : "unreachable") +
      " and api.main is " + (api ? typeof api.main : typeof api));
  return api;
}
