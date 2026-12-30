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

function refuse(message, cause) {
  const e = new Error("browser fetch: " + message);
  e.code = "SA_BROWSER_FETCH";
  if (cause !== undefined) e.cause = cause;
  throw e;
}

function needUrl(what, url) {
  if (typeof url !== "string" || url.length === 0)
    refuse(what + " URL must be a non-empty string, got " +
      JSON.stringify(url));
}

const errText = (e) => String(e && e.message || e);

// Fetch url and streaming-compile it. deps: { fetch,
// compileStreaming } defaulting to the worker globals.
export async function fetchWasmModule(url, deps = {}) {
  needUrl("wasm", url);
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
  if (!resp || typeof resp !== "object")
    refuse("fetch of wasm " + url + " returned no response object");
  if (!resp.ok)
    refuse("wasm fetch failed: HTTP " + resp.status + " for " + url);
  const ctype = resp.headers && typeof resp.headers.get === "function"
    ? resp.headers.get("content-type") : null;
  const mime = typeof ctype === "string"
    ? ctype.split(";")[0].trim().toLowerCase() : "";
  if (mime !== "application/wasm")
    refuse("wasm " + url + " served as " +
      (ctype ? JSON.stringify(ctype) : "no content-type") +
      ", compileStreaming requires application/wasm; an HTML " +
      "fallback page or wrong MIME mapping is the usual cause, " +
      "refusing to feed it to the compiler");
  let mod;
  try { mod = await compileStreaming(resp); }
  catch (e) {
    refuse("compileStreaming of wasm " + url + " failed: " +
      errText(e), e);
  }
  if (!mod || typeof mod !== "object")
    refuse("compileStreaming of wasm " + url +
      " returned no module object");
  return mod;
}

// Dynamic-import a glue/host module, naming role and URL on failure
// so a broken trio member is identifiable from the error alone.
export async function importModule(role, url,
    importer = (u) => import(u)) {
  if (typeof role !== "string" || role.length === 0)
    refuse("import role must be a non-empty string, got " +
      JSON.stringify(role));
  needUrl(role, url);
  if (typeof importer !== "function")
    refuse("no importer available for " + role + " " + url);
  let ns;
  try { ns = await importer(url); }
  catch (e) {
    refuse("import of " + role + " " + url + " failed: " +
      errText(e), e);
  }
  if (!ns || (typeof ns !== "object" && typeof ns !== "function"))
    refuse("import of " + role + " " + url +
      " returned no module namespace");
  return ns;
}
