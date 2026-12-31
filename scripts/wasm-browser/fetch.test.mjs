// node scripts/wasm-browser/fetch.test.mjs
import { fetchWasmModule, importModule } from "./fetch.mjs";

let n = 0, bad = 0;
const check = (name, cond) => {
  n++;
  if (!cond) { bad++; console.log("FAIL", name); }
};
const rejects = async (name, fn, part) => {
  try { await fn(); check(name, false); }
  catch (e) {
    check(name, e && e.code === "SA_BROWSER_FETCH" &&
      (!part || String(e.message).includes(part)));
  }
};
const resp = (over = {}) => ({
  ok: true, status: 200,
  headers: { get: (k) => k === "content-type"
    ? "application/wasm" : null },
  ...over,
});
const fakeModule = { fake: "module" };
const okDeps = {
  fetch: async () => resp(),
  compileStreaming: async () => fakeModule,
};

// Happy path: streaming compile, module passed through untouched.
check("happy path returns compiled module",
  await fetchWasmModule("./ococ.wasm", okDeps) === fakeModule);
check("content-type parameters and case accepted",
  await fetchWasmModule("./ococ.wasm", {
    fetch: async () => resp({ headers: { get: () =>
      "Application/Wasm; charset=binary" } }),
    compileStreaming: async () => fakeModule,
  }) === fakeModule);
{
  let fetched = null, compiled = null;
  const r = resp();
  await fetchWasmModule("./x.wasm", {
    fetch: async (u) => { fetched = u; return r; },
    compileStreaming: async (arg) => { compiled = arg; return fakeModule; },
  });
  check("fetch gets the URL, compile gets the response itself",
    fetched === "./x.wasm" && compiled === r);
}
// URL shape.
await rejects("empty wasm URL refuses",
  () => fetchWasmModule("", okDeps), "non-empty");
await rejects("non-string wasm URL refuses",
  () => fetchWasmModule(42, okDeps), "non-empty");
// URL scheme/whitespace: same rule as query/protocol, enforced here
// too so reaching fetch.mjs directly cannot bypass it.
await rejects("javascript: wasm URL refuses",
  () => fetchWasmModule("javascript:alert(1)", okDeps), "scheme");
await rejects("padded wasm URL refuses",
  () => fetchWasmModule(" ./ococ.wasm ", okDeps), "whitespace");
await rejects("NEL wasm URL refuses",
  () => fetchWasmModule("./a\u0085BROWSER_OK.wasm", okDeps), "whitespace");
check("https wasm URL accepted",
  await fetchWasmModule("https://example.invalid/ococ.wasm", okDeps)
    === fakeModule);
// deps shape: a typo must not vanish into the globals fallback.
await rejects("typo'd deps field refuses by name",
  () => fetchWasmModule("./ococ.wasm",
    { ...okDeps, compileStreamng: null }), "compileStreamng");
await rejects("null deps refuses with code, not raw TypeError",
  () => fetchWasmModule("./ococ.wasm", null), "deps must be an object");
// No streaming: refuse, never silently buffer the whole file.
await rejects("missing compileStreaming refuses, no buffer fallback",
  () => fetchWasmModule("./ococ.wasm",
    { fetch: okDeps.fetch, compileStreaming: null }),
  "compileStreaming unavailable");
await rejects("missing fetch refuses",
  () => fetchWasmModule("./ococ.wasm",
    { fetch: null, compileStreaming: okDeps.compileStreaming }),
  "no fetch");
// Fetch failures name the URL and keep the cause.
{
  const boom = new Error("network down");
  try {
    await fetchWasmModule("./ococ.wasm", {
      fetch: async () => { throw boom; },
      compileStreaming: okDeps.compileStreaming,
    });
    check("fetch throw refuses", false);
  } catch (e) {
    check("fetch throw names URL, keeps cause",
      e.code === "SA_BROWSER_FETCH" && e.cause === boom &&
      e.message.includes("./ococ.wasm") &&
      e.message.includes("network down"));
  }
}
await rejects("HTTP 404 names status and URL",
  () => fetchWasmModule("./gone.wasm", {
    fetch: async () => resp({ ok: false, status: 404 }),
    compileStreaming: okDeps.compileStreaming,
  }), "HTTP 404");
await rejects("fetch returning nothing refuses",
  () => fetchWasmModule("./ococ.wasm", {
    fetch: async () => undefined,
    compileStreaming: okDeps.compileStreaming,
  }), "no response");
// Response shape must reconcile: ok is boolean, status an HTTP code,
// and ok=true beside a non-2xx status is bogus evidence.
await rejects("string ok beside 404 refuses",
  () => fetchWasmModule("./ococ.wasm", {
    fetch: async () => resp({ ok: "yes", status: 404 }),
    compileStreaming: okDeps.compileStreaming,
  }), "malformed response");
await rejects("ok true beside HTTP 404 refuses",
  () => fetchWasmModule("./ococ.wasm", {
    fetch: async () => resp({ ok: true, status: 404 }),
    compileStreaming: okDeps.compileStreaming,
  }), "does not reconcile");
{
  const boom = new Error("hdr boom");
  try {
    await fetchWasmModule("./ococ.wasm", {
      fetch: async () => resp({ headers: { get: () => { throw boom; } } }),
      compileStreaming: okDeps.compileStreaming,
    });
    check("headers.get throw refuses", false);
  } catch (e) {
    check("headers.get throw wrapped with code and cause",
      e.code === "SA_BROWSER_FETCH" && e.cause === boom &&
      e.message.includes("content-type"));
  }
}
// MIME: the HTML-fallback page must not reach the compiler.
{
  let compiled = false;
  await rejects("text/html 200 refuses naming actual type",
    () => fetchWasmModule("./ococ.wasm", {
      fetch: async () => resp({ headers: { get: () => "text/html" } }),
      compileStreaming: async () => { compiled = true; return fakeModule; },
    }), "text/html");
  check("compiler never saw the HTML page", compiled === false);
}
await rejects("missing content-type refuses",
  () => fetchWasmModule("./ococ.wasm", {
    fetch: async () => resp({ headers: { get: () => null } }),
    compileStreaming: okDeps.compileStreaming,
  }), "no content-type");
await rejects("response without headers refuses",
  () => fetchWasmModule("./ococ.wasm", {
    fetch: async () => ({ ok: true, status: 200 }),
    compileStreaming: okDeps.compileStreaming,
  }), "no content-type");
// Compile failures name the stage.
{
  const boom = new Error("bad magic");
  try {
    await fetchWasmModule("./ococ.wasm", {
      fetch: okDeps.fetch,
      compileStreaming: async () => { throw boom; },
    });
    check("compile throw refuses", false);
  } catch (e) {
    check("compile throw names stage and URL, keeps cause",
      e.code === "SA_BROWSER_FETCH" && e.cause === boom &&
      e.message.includes("compileStreaming") &&
      e.message.includes("bad magic"));
  }
}
await rejects("compile returning nothing refuses",
  () => fetchWasmModule("./ococ.wasm", {
    fetch: okDeps.fetch, compileStreaming: async () => null,
  }), "no module");

// importModule: role + URL named, cause kept.
const ns = { instantiateSaWasm: () => {} };
check("import happy path returns namespace",
  await importModule("glue", "./glue.mjs", async () => ns) === ns);
{
  const boom = new SyntaxError("unexpected token");
  try {
    await importModule("host", "../wasm-ci/host.mjs",
      async () => { throw boom; });
    check("import throw refuses", false);
  } catch (e) {
    check("import throw names role and URL, keeps cause",
      e.code === "SA_BROWSER_FETCH" && e.cause === boom &&
      e.message.includes("host") &&
      e.message.includes("../wasm-ci/host.mjs") &&
      e.message.includes("unexpected token"));
  }
}
await rejects("import returning nothing refuses",
  () => importModule("glue", "./glue.mjs", async () => undefined),
  "no module namespace");
await rejects("empty import URL refuses",
  () => importModule("glue", "", async () => ns), "non-empty");
await rejects("empty role refuses",
  () => importModule("", "./glue.mjs", async () => ns), "role");
await rejects("missing importer refuses",
  () => importModule("glue", "./glue.mjs", null), "no importer");
await rejects("data: import URL refuses",
  () => importModule("glue", "data:text/javascript,export{}",
    async () => ns), "scheme");
await rejects("role with newline refuses",
  () => importModule("glue\nFAKE-OK", "./glue.mjs", async () => ns),
  "role");
await rejects("role with NEL refuses",
  () => importModule("glue\u0085BROWSER_OK", "./glue.mjs",
    async () => ns), "role");

// Arrays refuse at all three return boundaries: typeof [] is
// "object", so an array carrying ok/status/headers used to pass as
// a response, an array as the compiled module, and an array as an
// import namespace (browser-fetch-array-shape-loud).
{
  const arrResp = [];
  arrResp.ok = true; arrResp.status = 200;
  arrResp.headers = { get: () => "application/wasm" };
  let compiled = false;
  await rejects("array response refuses before compile",
    () => fetchWasmModule("./ococ.wasm", {
      fetch: async () => arrResp,
      compileStreaming: async () => { compiled = true; return {}; },
    }), "an array, not a response object");
  check("array response never reaches compileStreaming", !compiled);
}
await rejects("array compiled module refuses",
  () => fetchWasmModule("./ococ.wasm", {
    fetch: okDeps.fetch, compileStreaming: async () => [],
  }), "an array, not a module object");
await rejects("array import namespace refuses",
  () => importModule("glue", "./glue.mjs", async () => []),
  "an array, not a module namespace");
{
  const fnNs = () => {};
  check("function-shaped namespace still returns",
    await importModule("glue", "./glue.mjs", async () => fnNs) === fnNs);
}


// Refusal messages format the refused value
// (browser-fetch-refuse-value-format-funnel): bare
// JSON.stringify on a BigInt/circular url/deps/role (or a
// throwing toJSON, or resp.ok/status of those shapes) used to
// throw a raw TypeError with no SA_BROWSER_FETCH code, masking
// the refusal; a Symbol read as "got undefined"; a hostile
// error's throwing message getter leaked raw out of errText.
{
  const circ = {}; circ.self = circ;
  await rejects("BigInt wasm URL refuses coded",
    () => fetchWasmModule(10n, okDeps), "10n");
  await rejects("circular wasm URL refuses coded",
    () => fetchWasmModule(circ, okDeps), "object");
  await rejects("throwing-toJSON wasm URL refuses coded",
    () => fetchWasmModule(
      { toJSON() { throw new Error("toJSON boom"); } }, okDeps),
    "object");
  await rejects("Symbol wasm URL refuses coded, not undefined",
    () => fetchWasmModule(Symbol("x"), okDeps), "symbol");
  await rejects("BigInt deps refuses coded",
    () => fetchWasmModule("./ococ.wasm", 10n), "10n");
  await rejects("BigInt import role refuses coded",
    () => importModule(10n, "./glue.mjs", async () => ns), "10n");
  await rejects("circular import role refuses coded",
    () => importModule(circ, "./glue.mjs", async () => ns), "object");
  await rejects("BigInt ok / circular status refuses coded",
    () => fetchWasmModule("./ococ.wasm", {
      fetch: async () => resp({ ok: 10n, status: circ }),
      compileStreaming: okDeps.compileStreaming,
    }), "malformed response");
  await rejects("BigInt content-type refuses coded",
    () => fetchWasmModule("./ococ.wasm", {
      fetch: async () => resp({ headers: { get: () => 10n } }),
      compileStreaming: okDeps.compileStreaming,
    }), "10n");
  const hostile = {
    get message() { throw new Error("msg getter boom"); },
    toJSON() { throw new Error("toJSON boom"); },
    toString() { throw new Error("toString boom"); },
  };
  await rejects("hostile fetch error refuses coded, unformattable",
    () => fetchWasmModule("./ococ.wasm", {
      fetch: async () => { throw hostile; },
      compileStreaming: okDeps.compileStreaming,
    }), "unformattable");
  await rejects("spewing fetch error bounded in refusal",
    () => fetchWasmModule("./ococ.wasm", {
      fetch: async () => { throw new Error("x".repeat(100000)); },
      compileStreaming: okDeps.compileStreaming,
    }), "truncated 100000 chars");
}

console.log("fetch.test: " + (n - bad) + "/" + n + " ok");
if (bad) process.exit(1);
