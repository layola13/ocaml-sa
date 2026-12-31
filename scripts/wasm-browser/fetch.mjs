// Wasm fetch/compile and glue/host dynamic import, pure and
// node-testable (fetch, compileStreaming and the importer are
// injected; worker.mjs passes the real ones).
//
// Before this, worker.mjs trusted this boundary blindly: fetch was
// checked for resp.ok only, so a static server answering 200 with
// text/html (SPA fallback, wrong MIME mapping) fed an HTML page to
// compileStreaming and the failure named neither the URL nor the
// actual content type; a missing content-type failed the same
// cryptic way. Glue/host dynamic imports were bare await import():
// a 404, a syntax error or a CORS refusal surfaced as a raw error
// that did not say which of the three modules (wasm/glue/host) or
// which URL was broken. This module names the stage, the role and
// the URL on every failure, code SA_BROWSER_FETCH, original error
// kept as cause.
//
// No whole-buffer fallback: when compileStreaming is unavailable or
// the MIME type is wrong, buffering a ~100MB ococ.wasm whole would
// silently spend the memory this line exists to save (server peak
// lesson). Refuse loudly and let the serving setup be fixed.
//
// Shapes are exact at this boundary too (browser-fetch-shape-loud):
// query.mjs and protocol.mjs already refuse javascript:/data: and
// whitespace-padded URLs, but fetch.mjs itself accepted them, so a
// caller reaching it without those layers fed them straight to
// fetch/import. A typo'd deps field (compileStreamng) vanished and
// silently fell back to the globals, deps=null threw a raw TypeError
// with no code, a response with ok="yes" beside status 404 compiled
// anyway, headers.get throwing bubbled up unwrapped, and an import
// role containing a newline could forge log lines. All refuse here
// by name, SA_BROWSER_FETCH, before any fetch or import runs.
// Arrays refuse too (browser-fetch-array-shape-loud): typeof [] is
// "object", so an array carrying ok/status/headers passed as a
// response, an array passed as the compiled module, and an array
// passed as an import namespace, while contract/sleep/gate/
// protocol/worker-run all refuse arrays at their boundaries.
// The refusal messages themselves formatted the refused value
// with bare JSON.stringify, so a BigInt/circular url, deps or
// role (or a throwing toJSON, or resp.ok/status of those shapes)
// threw a raw TypeError with no SA_BROWSER_FETCH code and masked
// the refusal, and a Symbol read as "got undefined"; errText
// likewise leaked a hostile error's throwing message getter raw
// (browser-fetch-refuse-value-format-funnel). describeValue and
// errText below never throw and are bounded like every other
// diagnostic (same caliber as main.mjs / worker-run.mjs).

// U+0085 (NEL) is named explicitly in the control classes below:
// JS \s covers U+2028/U+2029 but not NEL, while log consumers
// splitting with Python splitlines() break on all three, so a
// NEL inside a URL/argv/name could forge a fresh log line.
function refuse(message, cause) {
  const e = new Error("browser fetch: " + message);
  e.code = "SA_BROWSER_FETCH";
  if (cause !== undefined) e.cause = cause;
  throw e;
}

const MAX_DIAG_CHARS = 500;
const boundChars = (s) => s.length > MAX_DIAG_CHARS
  ? s.slice(0, MAX_DIAG_CHARS) + "...[truncated " + s.length + " chars]"
  : s;

// A refused value as bounded diagnostic text. Never throws:
// bare JSON.stringify on a BigInt/circular url/deps/role (or a
// throwing toJSON) used to escape as a raw TypeError with no
// SA_BROWSER_FETCH code, masking the refusal it was formatting;
// a Symbol stringified to undefined and read as "got undefined".
function describeValue(v) {
  try {
    if (typeof v === "bigint")
      return boundChars(v.toString() + "n");
    const s = JSON.stringify(v);
    if (s !== undefined) return boundChars(s);
  } catch { /* fall through to the type name */ }
  return typeof v;
}

function needUrl(what, url) {
  if (typeof url !== "string" || url.length === 0)
    refuse(what + " URL must be a non-empty string, got " +
      describeValue(url));
  if (/[\s\x00-\x1f\x7f\u0085]/.test(url))
    refuse(what + " URL must not contain whitespace or control " +
      "characters, got " + describeValue(url));
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(url);
  if (scheme && !/^https?$/i.test(scheme[1]))
    refuse(what + " URL scheme " + describeValue(scheme[1]) +
      " refused; relative, http or https only");
}

// Error text that never throws and is bounded: a hostile
// error's throwing message getter / toJSON / toString used to
// leak straight out of the refusal reporting it, with no code.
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

// Fetch url and streaming-compile it. deps: { fetch,
// compileStreaming } defaulting to the worker globals.
export async function fetchWasmModule(url, deps = {}) {
  needUrl("wasm", url);
  if (!deps || typeof deps !== "object" || Array.isArray(deps))
    refuse("deps must be an object, got " + describeValue(deps));
  for (const k of Object.keys(deps))
    if (k !== "fetch" && k !== "compileStreaming")
      refuse("deps has unknown field " + describeValue(k) +
        "; known: fetch, compileStreaming (a typo would otherwise " +
        "vanish and silently fall back to the globals)");
  // Key presence, not nullishness: an explicitly injected null is
  // "unavailable" and must refuse below, not fall back to globals.
  const doFetch = "fetch" in deps ? deps.fetch : globalThis.fetch;
  const compileStreaming = "compileStreaming" in deps
    ? deps.compileStreaming
    : (globalThis.WebAssembly && globalThis.WebAssembly.compileStreaming);
  if (typeof doFetch !== "function")
    refuse("no fetch available for wasm " + url);
  if (typeof compileStreaming !== "function")
    refuse("WebAssembly.compileStreaming unavailable for wasm " + url +
      "; refusing whole-buffer fallback (memory), fix the browser/" +
      "serving setup instead");
  let resp;
  try { resp = await doFetch(url); }
  catch (e) { refuse("fetch of wasm " + url + " failed: " + errText(e), e); }
  if (!resp || typeof resp !== "object" || Array.isArray(resp))
    refuse("fetch of wasm " + url + " returned " +
      (Array.isArray(resp) ? "an array, not a response object"
        : "no response object"));
  if (typeof resp.ok !== "boolean" ||
      !Number.isInteger(resp.status) ||
      resp.status < 100 || resp.status > 599)
    refuse("fetch of wasm " + url + " returned a malformed response: " +
      "ok=" + describeValue(resp.ok) + " status=" +
      describeValue(resp.status));
  if (!resp.ok)
    refuse("wasm fetch failed: HTTP " + resp.status + " for " + url);
  if (resp.status < 200 || resp.status > 299)
    refuse("fetch of wasm " + url + " claims ok beside HTTP " +
      resp.status + "; response shape does not reconcile");
  let ctype = null;
  if (resp.headers && typeof resp.headers.get === "function") {
    try { ctype = resp.headers.get("content-type"); }
    catch (e) {
      refuse("reading content-type of wasm " + url + " failed: " +
        errText(e), e);
    }
  }
  const mime = typeof ctype === "string"
    ? ctype.split(";")[0].trim().toLowerCase() : "";
  if (mime !== "application/wasm")
    refuse("wasm " + url + " served as " +
      (ctype ? describeValue(ctype) : "no content-type") +
      ", compileStreaming requires application/wasm; an HTML " +
      "fallback page or wrong MIME mapping is the usual cause, " +
      "refusing to feed it to the compiler");
  let mod;
  try { mod = await compileStreaming(resp); }
  catch (e) {
    refuse("compileStreaming of wasm " + url + " failed: " +
      errText(e), e);
  }
  if (!mod || typeof mod !== "object" || Array.isArray(mod))
    refuse("compileStreaming of wasm " + url + " returned " +
      (Array.isArray(mod) ? "an array, not a module object"
        : "no module object"));
  return mod;
}

// Dynamic-import a glue/host module, naming role and URL on failure
// so a broken trio member is identifiable from the error alone.
export async function importModule(role, url,
    importer = (u) => import(u)) {
  if (typeof role !== "string" || role.length === 0 ||
      /[\s\x00-\x1f\x7f\u0085]/.test(role))
    refuse("import role must be a non-empty string without " +
      "whitespace or control characters, got " +
      describeValue(role));
  needUrl(role, url);
  if (typeof importer !== "function")
    refuse("no importer available for " + role + " " + url);
  let ns;
  try { ns = await importer(url); }
  catch (e) {
    refuse("import of " + role + " " + url + " failed: " +
      errText(e), e);
  }
  if (!ns || Array.isArray(ns) ||
      (typeof ns !== "object" && typeof ns !== "function"))
    refuse("import of " + role + " " + url + " returned " +
      (Array.isArray(ns) ? "an array, not a module namespace"
        : "no module namespace"));
  return ns;
}
