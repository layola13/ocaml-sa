// node scripts/wasm-browser/host-glue.test.mjs
import { createHost, checkHost, checkExterns, instantiateGuest,
  CORE_HOST_EXTERNS } from "./host-glue.mjs";

let n = 0, bad = 0;
const check = (name, cond) => {
  n++;
  if (!cond) { bad++; console.log("FAIL", name); }
};
const throws = (name, fn) => {
  try { fn(); check(name, false); }
  catch (e) { check(name, e && e.code === "SA_BROWSER_HOST"); }
};
const rejects = async (name, promise) => {
  try { await promise; check(name, false); }
  catch (e) { check(name, e && e.code === "SA_BROWSER_HOST"); }
};
const coreHost = (extra = {}) => Object.assign(
  Object.fromEntries(CORE_HOST_EXTERNS.map((k) => [k, () => 0])),
  extra);
const goodOpts = () => ({
  argv: ["ococ", "--version"], env: { HOME: "/home/ococ" },
  writeOut: () => {}, writeErr: () => {}, readStdin: () => null,
  unreadStdin: () => {}, winsize: () => [80, 24],
  terminal: false, sleepMs: () => {},
});

// Happy path: factory receives getApi and opts, host passes through.
{
  let seen = null;
  const host = createHost((getApi, opts) => {
    seen = { getApi, opts };
    return coreHost({ sa_md5: () => 0n, _errno: 0 });
  }, () => null, goodOpts());
  check("createHost returns validated host",
    typeof host.sys_exit === "function" && host._errno === 0);
  check("factory got getApi and argv",
    typeof seen.getApi === "function" &&
    seen.opts.argv[1] === "--version");
}

// Injected opts are checked before the factory runs.
throws("non-function writeOut refuses before factory",
  () => createHost(() => coreHost(), () => null,
    { ...goodOpts(), writeOut: "x" }));
throws("junk argv refuses",
  () => createHost(() => coreHost(), () => null,
    { ...goodOpts(), argv: ["ococ", 7] }));
throws("junk env value refuses",
  () => createHost(() => coreHost(), () => null,
    { ...goodOpts(), env: { HOME: 42 } }));
throws("null opts refuses",
  () => createHost(() => coreHost(), () => null, null));
// Exact opts whitelist: a typo'd field used to pass straight
// through to the factory and the host ran with defaults; terminal
// was unchecked, so a string was accepted as the terminal flag.
throws("typo opts field refuses by name",
  () => createHost(() => coreHost(), () => null,
    { ...goodOpts(), termianl: true }));
throws("unknown opts field refuses",
  () => createHost(() => coreHost(), () => null,
    { ...goodOpts(), writeout: () => {} }));
throws("string terminal refuses",
  () => createHost(() => coreHost(), () => null,
    { ...goodOpts(), terminal: "yes" }));
check("terminal true passes",
  typeof createHost(() => coreHost(), () => null,
    { ...goodOpts(), terminal: true }).sys_exit === "function");
throws("non-function getApi refuses",
  () => createHost(() => coreHost(), null, goodOpts()));
throws("non-function factory refuses",
  () => createHost(null, () => null, goodOpts()));

// Factory failures name the stage and keep the cause.
{
  const boom = new Error("host boom");
  try {
    createHost(() => { throw boom; }, () => null, goodOpts(), "h.mjs");
    check("factory throw refuses", false);
  } catch (e) {
    check("factory throw refuses naming stage, cause kept",
      e.code === "SA_BROWSER_HOST" && e.cause === boom &&
      e.message.includes("h.mjs"));
  }
}

// Host return shape: null/empty/junk/missing-core all refuse, and
// missing core externs are named together.
throws("null host refuses",
  () => createHost(() => null, () => null, goodOpts()));
throws("empty host refuses",
  () => createHost(() => ({}), () => null, goodOpts()));
throws("array host refuses", () => checkHost([]));
throws("non-function extern refuses",
  () => checkHost(coreHost({ sa_md5: 42 })));
throws("junk _errno refuses",
  () => checkHost(coreHost({ _errno: "ENOENT" })));
{
  const partial = coreHost();
  delete partial.sys_exit;
  delete partial.mmap;
  try {
    checkHost(partial, "h.mjs");
    check("missing core externs refuse", false);
  } catch (e) {
    check("missing core externs named together",
      e.code === "SA_BROWSER_HOST" &&
      e.message.includes("sys_exit") && e.message.includes("mmap"));
  }
}
check("core-only host passes",
  checkHost(coreHost()).sys_argc() === 0);

// makeFs externs are validated before the host assigns them: the
// wrapper runs inside the factory, so a junk table fails creation
// instead of silently leaving stub FS externs in place.
{
  const host = createHost((getApi, opts) => {
    const h = coreHost();
    Object.assign(h, opts.makeFs({}));
    return h;
  }, () => null, { ...goodOpts(),
    makeFs: () => ({ sa_stat: () => 0, sa_md5: () => 0n }) });
  check("valid makeFs externs installed",
    typeof host.sa_stat === "function");
}
throws("empty makeFs externs refuse creation",
  () => createHost((getApi, opts) => {
    const h = coreHost();
    Object.assign(h, opts.makeFs({}));
    return h;
  }, () => null, { ...goodOpts(), makeFs: () => ({}) }));
throws("junk makeFs extern refuses creation",
  () => checkExterns({ sa_stat: "stat" }));
throws("null makeFs externs refuse", () => checkExterns(null));
{
  const boom = new Error("fs boom");
  try {
    createHost((getApi, opts) => {
      opts.makeFs({});
      return coreHost();
    }, () => null, { ...goodOpts(),
      makeFs: () => { throw boom; } });
    check("makeFs throw refuses", false);
  } catch (e) {
    check("makeFs throw refuses with cause, not double-wrapped",
      e.code === "SA_BROWSER_HOST" && e.cause === boom);
  }
}

// Instantiate: stage named, cause kept, junk api refuses here.
{
  const api = { instance: { exports: { main: () => 0 } } };
  const got = await instantiateGuest(
    async (module, host, caps) => {
      check("instantiate got module/host/caps",
        module.tag === "mod" && caps[0] === "cap_fs" &&
        typeof host.sys_exit === "function");
      return api;
    }, { tag: "mod" }, coreHost(), ["cap_fs"]);
  check("instantiate returns api", got === api);
  const gotMain = await instantiateGuest(
    async () => ({ main: () => 0 }), {}, coreHost(), ["cap_fs"]);
  check("api.main-only shape accepted",
    typeof gotMain.main === "function");
}
await rejects("instantiate throw refuses naming stage",
  instantiateGuest(async () => { throw new Error("link boom"); },
    {}, coreHost(), ["cap_fs"]));
await rejects("null api refuses",
  instantiateGuest(async () => null, {}, coreHost(), ["cap_fs"]));
await rejects("api without exports or main refuses",
  instantiateGuest(async () => ({}), {}, coreHost(), ["cap_fs"]));
await rejects("array instance refuses, exports hung on it not read",
  instantiateGuest(async () => {
    const inst = [];
    inst.exports = { main: () => 0 };
    return { instance: inst };
  }, {}, coreHost(), ["cap_fs"]));
await rejects("junk capabilities refuse before instantiate",
  instantiateGuest(async () => ({ main: () => 0 }),
    {}, coreHost(), []));
await rejects("duplicate capabilities refuse before instantiate",
  instantiateGuest(async () => ({ main: () => 0 }),
    {}, coreHost(), ["cap_fs", "cap_fs"]));
await rejects("blank capability name refuses before instantiate",
  instantiateGuest(async () => ({ main: () => 0 }),
    {}, coreHost(), ["cap_fs", " "]));
await rejects("NEL capability name refuses before instantiate",
  instantiateGuest(async () => ({ main: () => 0 }),
    {}, coreHost(), ["cap\u0085BROWSER_OK"]));
await rejects("junk host refuses before instantiate",
  instantiateGuest(async () => ({ main: () => 0 }),
    {}, { sys_exit: () => {} }, ["cap_fs"]));
await rejects("null module refuses",
  instantiateGuest(async () => ({ main: () => 0 }),
    null, coreHost(), ["cap_fs"]));
await rejects("non-function instantiate refuses",
  instantiateGuest(null, {}, coreHost(), ["cap_fs"]));

// Validated containers cross as copies: mutating the caller's
// argv/env after createHost must not rewrite the approved shape
// inside the factory's opts, and the capabilities list must not
// be mutable into or out of instantiate while it is awaited.
{
  const argv = ["ococ", "--version"];
  const env = { HOME: "/home/ococ" };
  let seen = null;
  createHost((getApi, opts) => { seen = opts; return coreHost(); },
    () => null, { ...goodOpts(), argv, env });
  argv[0] = "MUTATED"; argv.push("--evil"); env.HOME = "MUTATED";
  check("factory argv is a copy of the validated argv",
    seen.argv.length === 2 && seen.argv[0] === "ococ");
  check("factory env is a copy of the validated env",
    seen.env.HOME === "/home/ococ");
}
{
  const caps = ["cap_fs"];
  let seen = null;
  const pending = instantiateGuest(async (mod, host, got) => {
    seen = got;
    await new Promise((r) => setTimeout(r, 1));
    got.push("cap_evil");
    return { main: () => 0 };
  }, {}, coreHost(), caps);
  caps[0] = "MUTATED";
  await pending;
  check("capabilities cross as a copy both ways",
    seen[0] === "cap_fs" && caps.length === 1 &&
    caps[0] === "MUTATED");
}

// Exported core list is frozen: clearing it must not disarm the
// core-extern gate.
check("CORE_HOST_EXTERNS frozen", Object.isFrozen(CORE_HOST_EXTERNS));
{
  let threw = false;
  try { CORE_HOST_EXTERNS.length = 0; } catch { threw = true; }
  check("clearing core list throws and gate still refuses junk host",
    threw && CORE_HOST_EXTERNS.length > 0);
}
throws("junk host still refused after clear attempt",
  () => checkHost({ only: () => 0 }));

// Refusal messages format the refused value through a
// never-throwing bounded funnel: bare JSON.stringify on a
// BigInt/circular argv/env/terminal/_errno/capabilities (itself
// or an element, or a throwing toJSON) used to escape raw with
// no SA_BROWSER_HOST code and mask the refusal; a Symbol read
// as null/{}/undefined, a huge unknown-field key entered
// unbounded, and errText leaked a throwing message getter.
{
  const circ = {}; circ.self = circ;
  const evilToJSON = { toJSON() { throw new Error("toJSON boom"); } };
  const getterBoom = () => {
    const e = {};
    Object.defineProperty(e, "message",
      { get() { throw new Error("getter boom"); } });
    return e;
  };
  throws("argv BigInt element refuses with code",
    () => createHost(() => coreHost(), () => null,
      { argv: ["ococ", 7n] }));
  throws("argv circular element refuses with code",
    () => createHost(() => coreHost(), () => null,
      { argv: ["ococ", circ] }));
  throws("argv throwing toJSON element refuses with code",
    () => createHost(() => coreHost(), () => null,
      { argv: ["ococ", evilToJSON] }));
  throws("argv Symbol element refuses with code",
    () => createHost(() => coreHost(), () => null,
      { argv: ["ococ", Symbol("s")] }));
  throws("env BigInt value refuses with code",
    () => createHost(() => coreHost(), () => null,
      { env: { HOME: 7n } }));
  throws("env circular value refuses with code",
    () => createHost(() => coreHost(), () => null,
      { env: { HOME: circ } }));
  throws("env Symbol value refuses with code",
    () => createHost(() => coreHost(), () => null,
      { env: { HOME: Symbol("s") } }));
  throws("terminal BigInt refuses with code",
    () => createHost(() => coreHost(), () => null,
      { terminal: 1n }));
  throws("terminal circular refuses with code",
    () => createHost(() => coreHost(), () => null,
      { terminal: circ }));
  throws("terminal Symbol refuses with code",
    () => createHost(() => coreHost(), () => null,
      { terminal: Symbol("s") }));
  throws("_errno BigInt refuses with code",
    () => checkHost(coreHost({ _errno: 7n })));
  throws("_errno circular refuses with code",
    () => checkHost(coreHost({ _errno: circ })));
  throws("_errno Symbol refuses with code",
    () => checkHost(coreHost({ _errno: Symbol("s") })));
  await rejects("capabilities BigInt element refuses with code",
    instantiateGuest(async () => ({ main: () => 0 }),
      {}, coreHost(), ["cap_fs", 7n]));
  await rejects("capabilities circular element refuses with code",
    instantiateGuest(async () => ({ main: () => 0 }),
      {}, coreHost(), ["cap_fs", circ]));
  await rejects("capabilities Symbol element refuses with code",
    instantiateGuest(async () => ({ main: () => 0 }),
      {}, coreHost(), ["cap_fs", Symbol("s")]));
  await rejects("capabilities throwing toJSON element refuses",
    instantiateGuest(async () => ({ main: () => 0 }),
      {}, coreHost(), ["cap_fs", evilToJSON]));
  try {
    createHost(() => coreHost(), () => null,
      { ["x".repeat(5000)]: 1 });
    check("huge unknown field key refuses bounded", false);
  } catch (e) {
    check("huge unknown field key refuses bounded",
      e.code === "SA_BROWSER_HOST" && e.message.length < 800 &&
      e.message.includes("truncated"));
  }
  throws("factory throwing message getter refuses with code",
    () => createHost(() => { throw getterBoom(); },
      () => null, goodOpts()));
  await rejects("instantiate throwing message getter refuses",
    instantiateGuest(async () => { throw getterBoom(); },
      {}, coreHost(), ["cap_fs"]));
}

console.log(bad ? `host-glue.test FAIL ${bad}/${n}` :
  `host-glue.test ok ${n}/${n}`);
process.exit(bad ? 1 : 0);
