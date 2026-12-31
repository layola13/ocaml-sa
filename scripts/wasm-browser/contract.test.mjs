// node scripts/wasm-browser/contract.test.mjs
import { glueEntry, hostEntry, capabilitiesOf, mainOf, linearMiB,
  runMain, exitCodeFromError, DEFAULT_CAPABILITIES } from "./contract.mjs";

let n = 0, bad = 0;
const check = (name, cond) => {
  n++;
  if (!cond) { bad++; console.log("FAIL", name); }
};
const throws = (name, fn) => {
  try { fn(); check(name, false); }
  catch (e) { check(name, e && e.code === "SA_BROWSER_CONTRACT"); }
};
const mem = (bytes) => ({ buffer: new ArrayBuffer(bytes) });
const apiWith = (main, bytes = 1048576) =>
  ({ instance: { exports: { main, memory: mem(bytes) } } });

// Glue/host entries: missing export used to be a bare TypeError.
check("glue entry returned", typeof glueEntry(
  { instantiateSaWasm: () => {} }) === "function");
check("glue without syncDelayMs ok (frozen glue)",
  typeof glueEntry({ instantiateSaWasm: () => {} }) === "function");
check("glue with syncDelayMs ok", typeof glueEntry(
  { instantiateSaWasm: () => {}, syncDelayMs: () => {} }) === "function");
throws("glue missing instantiateSaWasm refuses",
  () => glueEntry({}));
throws("glue instantiateSaWasm not a function refuses",
  () => glueEntry({ instantiateSaWasm: 42 }));
throws("glue junk syncDelayMs refuses, no silent fallback",
  () => glueEntry({ instantiateSaWasm: () => {}, syncDelayMs: "x" }));
throws("glue null module refuses", () => glueEntry(null));
throws("array glue module refuses, entry hung on it or not",
  () => glueEntry(Object.assign([], { instantiateSaWasm: () => {} })));
check("host entry returned", typeof hostEntry(
  { makeOcamlSaHost: () => {} }) === "function");
throws("host missing makeOcamlSaHost refuses", () => hostEntry({}));
throws("host makeOcamlSaHost not a function refuses",
  () => hostEntry({ makeOcamlSaHost: null }));
throws("array host module refuses, entry hung on it or not",
  () => hostEntry(Object.assign([], { makeOcamlSaHost: () => {} })));

// Capabilities: server default trio, declared list honoured, junk refuses.
check("default capabilities mirror server",
  JSON.stringify(capabilitiesOf({})) ===
    JSON.stringify(DEFAULT_CAPABILITIES));
check("declared capabilities honoured",
  JSON.stringify(capabilitiesOf({ requiredCapabilities: ["cap_fs"] })) ===
    JSON.stringify(["cap_fs"]));
throws("empty capabilities refuse",
  () => capabilitiesOf({ requiredCapabilities: [] }));
throws("junk capability entry refuses",
  () => capabilitiesOf({ requiredCapabilities: ["cap_fs", 7] }));
throws("non-array capabilities refuse",
  () => capabilitiesOf({ requiredCapabilities: "cap_fs" }));
throws("duplicate capabilities refuse (server parity)",
  () => capabilitiesOf({ requiredCapabilities: ["cap_fs", "cap_fs"] }));
throws("blank capability name refuses",
  () => capabilitiesOf({ requiredCapabilities: [" "] }));
throws("whitespace-padded capability name refuses",
  () => capabilitiesOf({ requiredCapabilities: [" cap_fs "] }));
throws("NEL capability name refuses",
  () => capabilitiesOf({ requiredCapabilities: ["cap\u0085BROWSER_OK"] }));
// Glue shape itself: a wrong-shaped glue must not default the trio.
throws("undefined glue refuses, no default trio",
  () => capabilitiesOf(undefined));
throws("null glue refuses, no default trio",
  () => capabilitiesOf(null));
throws("string glue refuses, no default trio",
  () => capabilitiesOf("glue"));
throws("number glue refuses, no default trio",
  () => capabilitiesOf(123));
throws("array glue refuses, no default trio",
  () => capabilitiesOf([]));

// Main resolution: instance.exports.main is the proven shape; the old
// api.main-or-rc0 silently skipped the guest when only exports exist.
check("exports.main resolved",
  runMain(apiWith(() => 0)) === 0);
check("exports.main preferred over api.main",
  runMain({ main: () => 9,
    instance: { exports: { main: () => 3, memory: mem(8) } } }) === 3);
check("api.main accepted when validated function",
  runMain({ main: () => 5 }) === 5);
throws("no entry point refuses, never rc=0",
  () => runMain({ instance: { exports: { memory: mem(8) } } }));
throws("api.main junk refuses", () => runMain({ main: "main" }));
throws("null api refuses", () => runMain(null));
throws("exports.main junk with no api.main refuses",
  () => mainOf(apiWith(42)));
throws("array api refuses, main hung on it or not",
  () => runMain(Object.assign([], { main: () => 7 })));
throws("array instance.exports refuses, main hung on it or not",
  () => runMain({ instance: { exports:
    Object.assign([], { main: () => 9 }) } }));

// Return value must be an integer exit code.
check("nonzero rc passes through", runMain(apiWith(() => 2)) === 2);
check("bigint rc converts", runMain(apiWith(() => 0n)) === 0);
throws("undefined return refuses", () => runMain(apiWith(() => {})));
throws("NaN return refuses", () => runMain(apiWith(() => NaN)));
throws("float return refuses", () => runMain(apiWith(() => 0.5)));
throws("string return refuses", () => runMain(apiWith(() => "0")));

// Linear memory read fresh; missing/empty buffer refuses.
check("linearMiB reads buffer", linearMiB(apiWith(() => 0, 2097152)) === 2);
{
  const api = apiWith(() => 0, 1048576);
  const before = linearMiB(api);
  api.instance.exports.memory = mem(3145728); // grow swaps the buffer
  check("linearMiB re-reads after grow", before === 1 && linearMiB(api) === 3);
}
throws("missing memory refuses",
  () => linearMiB({ instance: { exports: { main: () => 0 } } }));
throws("empty buffer refuses", () => linearMiB(apiWith(() => 0, 0)));
// Whole pages only: a sub-page or fractional-page buffer is a
// fake shape; one exact page is the smallest real reading.
throws("100-byte buffer refuses, no fractional-page account",
  () => linearMiB(apiWith(() => 0, 100)));
throws("65537-byte buffer refuses, not a whole page count",
  () => linearMiB(apiWith(() => 0, 65537)));
check("one-page buffer reads 0.0625MiB",
  linearMiB(apiWith(() => 0, 65536)) === 0.0625);
throws("no instance refuses", () => linearMiB({ main: () => 0 }));
throws("fractional byteLength refuses, no fake memory account",
  () => linearMiB({ instance: { exports: { main: () => 0,
    memory: { buffer: { byteLength: 1048576.5 } } } } }));
// Nested shapes: array instance/memory and fake buffers refuse.
throws("array instance refuses, exports hung on it not read", () => {
  const inst = [];
  inst.exports = { main: () => 7, memory: mem(1048576) };
  mainOf({ instance: inst });
});
throws("array memory refuses", () => {
  const m = [];
  m.buffer = new ArrayBuffer(1048576);
  linearMiB({ instance: { exports: { main: () => 0, memory: m } } });
});
throws("array buffer with byteLength hung on it refuses", () => {
  const buf = [];
  buf.byteLength = 2097152;
  linearMiB({ instance: { exports: { main: () => 0,
    memory: { buffer: buf } } } });
});
throws("plain fake buffer refuses, no account from byteLength alone",
  () => linearMiB({ instance: { exports: { main: () => 0,
    memory: { buffer: { byteLength: 1048576 } } } } }));

// sys_exit throws: property shape, glue-wrapped message shape, junk.
check("exitCode property parsed",
  exitCodeFromError(Object.assign(new Error("exit 0"), { exitCode: 0 })) === 0);
check("wrapped message tail parsed (glue drops the property)",
  exitCodeFromError(new Error("sa extern sys_exit threw: exit 3")) === 3);
check("genuine error returns null for rethrow",
  exitCodeFromError(new Error("boom")) === null);
check("exit word mid-message is not an exit",
  exitCodeFromError(new Error("exit early please")) === null);
throws("junk exitCode property refuses instead of rc=NaN",
  () => exitCodeFromError(
    Object.assign(new Error("exit x"), { exitCode: NaN })));
throws("float exitCode property refuses",
  () => exitCodeFromError(
    Object.assign(new Error("exit"), { exitCode: 1.5 })));

// Exported default is frozen: pushing a capability must not widen
// what capabilitiesOf({}) hands the guest.
check("DEFAULT_CAPABILITIES frozen", Object.isFrozen(DEFAULT_CAPABILITIES));
{
  let threw = false;
  try { DEFAULT_CAPABILITIES.push("cap_evil"); } catch { threw = true; }
  check("pushing a capability throws and default trio unchanged",
    threw && JSON.stringify(capabilitiesOf({})) ===
      JSON.stringify(["cap_fs", "cap_net", "cap_host"]));
}

// Refusal messages format the refused value
// (browser-contract-refuse-value-format-funnel): bare
// JSON.stringify on a BigInt/circular requiredCapabilities
// (itself or an element, or a throwing toJSON) and on a
// circular main return / thrown exitCode used to throw a raw
// TypeError with no SA_BROWSER_CONTRACT code, masking the
// refusal; a Symbol read as "got undefined" (null nested).
{
  const throwsMsg = (name, fn, needle) => {
    try { fn(); check(name, false); }
    catch (e) {
      check(name, e && e.code === "SA_BROWSER_CONTRACT" &&
        e.message.includes(needle));
    }
  };
  const circ = {}; circ.self = circ;
  const badToJson = { toJSON() { throw new Error("toJSON boom"); } };
  throwsMsg("BigInt capability element refuses coded, named",
    () => capabilitiesOf({ requiredCapabilities: [10n] }), "10n");
  throwsMsg("circular capability element refuses coded",
    () => capabilitiesOf({ requiredCapabilities: [circ] }), "object");
  throwsMsg("throwing-toJSON capability element refuses coded",
    () => capabilitiesOf({ requiredCapabilities: [badToJson] }),
    "object");
  throwsMsg("Symbol capability element refuses coded, not null",
    () => capabilitiesOf({ requiredCapabilities: [Symbol("x")] }),
    "symbol");
  throwsMsg("BigInt requiredCapabilities refuses coded, named",
    () => capabilitiesOf({ requiredCapabilities: 10n }), "10n");
  throwsMsg("circular requiredCapabilities refuses coded",
    () => capabilitiesOf({ requiredCapabilities: circ }), "object");
  throwsMsg("spewing capability name bounded in refusal",
    () => capabilitiesOf(
      { requiredCapabilities: [" " + "x".repeat(100000)] }),
    "truncated 100005 chars");
  throwsMsg("circular main return refuses coded",
    () => runMain(apiWith(() => circ)), "object");
  throwsMsg("Symbol main return refuses coded, not undefined",
    () => runMain(apiWith(() => Symbol("x"))), "symbol");
  throwsMsg("throwing-toJSON main return refuses coded",
    () => runMain(apiWith(() => badToJson)), "object");
  throwsMsg("circular thrown exitCode refuses coded",
    () => exitCodeFromError({ exitCode: circ }), "object");
}

console.log(bad ? `contract.test FAIL ${bad}/${n}` :
  `contract.test ok ${n}/${n}`);
process.exit(bad ? 1 : 0);
