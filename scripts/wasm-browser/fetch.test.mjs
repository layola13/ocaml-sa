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

console.log("fetch.test: " + (n - bad) + "/" + n + " ok");
if (bad) process.exit(1);
