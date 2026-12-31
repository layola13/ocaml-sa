// Browser sleep split (komodo 108383 / xiaohuoche Cluster117 shape):
// 10ms poll-class sleeps go through syncDelay (default cap 50ms);
// whole second-class sleeps refuse loudly, never silently truncate.
import { makeBrowserSleep, BROWSER_SLEEP_MAX_MS } from "./sleep.mjs";
import { makeOcamlSaHost } from "../wasm-ci/host.mjs";

let n = 0;
const ok = (cond, name) => { n++; if (!cond) throw new Error("FAIL " + name); };

ok(BROWSER_SLEEP_MAX_MS === 50, "cap is 50ms");

// Glue present: poll-class delegates to glue syncDelayMs.
const seen = [];
const withGlue = makeBrowserSleep({ syncDelayMs: (ms) => { seen.push(ms); return { method: "glue" }; } });
ok(withGlue(10).method === "glue" && seen[0] === 10, "10ms poll via glue");
ok(withGlue(0).method === "none" && seen.length === 1, "0ms is none, no glue call");

// Whole sleep: loud cap error before waiting, carries requested/max.
let err = null;
try { withGlue(5000); } catch (e) { err = e; }
ok(err && err.code === "SA_SYNC_DELAY_CAP" && err.requestedMs === 5000 && err.maxMs === 50,
  "5000ms throws SA_SYNC_DELAY_CAP");
ok(seen.length === 1, "cap error thrown before any wait");

// Frozen glue without syncDelayMs: busy-wait fallback, still capped.
const noGlue = makeBrowserSleep({});
const t0 = performance.now();
const r = noGlue(5);
ok(r.method === "busy-wait" && performance.now() - t0 >= 4, "fallback busy-waits ~5ms");
err = null;
try { noGlue(51); } catch (e) { err = e; }
ok(err && err.code === "SA_SYNC_DELAY_CAP", "fallback also capped at 50ms");

// Malformed requests refuse by name, never read as a done sleep:
// NaN/undefined used to return method "none", a string was
// misreported as over-cap.
const shapeThrows = (fn) => {
  try { fn(); } catch (e) { return e && e.code === "SA_BROWSER_SLEEP"; }
  return false;
};
ok(shapeThrows(() => noGlue(NaN)), "NaN ms refuses, not none");
ok(shapeThrows(() => noGlue(undefined)), "undefined ms refuses, not none");
ok(shapeThrows(() => noGlue("10")), "string ms refuses by shape, not cap");
ok(noGlue(-5).method === "none", "negative ms stays none (expired poll)");
err = null;
try { noGlue(Infinity); } catch (e) { err = e; }
ok(err && err.code === "SA_SYNC_DELAY_CAP", "Infinity ms is cap, not shape");

// Malformed glue refuses at construction, no silent busy-wait
// downgrade (contract.mjs refuses it upstream; this boundary
// must not depend on the caller having gone through contract).
ok(shapeThrows(() => makeBrowserSleep({ syncDelayMs: 123 })),
  "non-function syncDelayMs refuses, no silent fallback");
ok(shapeThrows(() => makeBrowserSleep(null)), "null glue refuses");
ok(shapeThrows(() => makeBrowserSleep("glue")), "string glue refuses");
// Array glue used to slip typeof "object": [] busy-waited and an
// array carrying syncDelayMs delegated, unlike every sibling
// boundary. Function-shaped glue stays accepted.
ok(shapeThrows(() => makeBrowserSleep([])),
  "array glue refuses, no silent busy-wait");
const arrGlue = []; arrGlue.syncDelayMs = () => ({ method: "glue" });
ok(shapeThrows(() => makeBrowserSleep(arrGlue)),
  "array glue with syncDelayMs still refuses");
const fnGlue = () => {};
fnGlue.syncDelayMs = () => ({ method: "glue" });
ok(makeBrowserSleep(fnGlue)(10).method === "glue",
  "function-shaped glue still delegates");

// The validated syncDelayMs is captured at construction: mutating
// or deleting glue.syncDelayMs afterwards used to silently
// downgrade to busy-wait, bypassing the construction shape check.
const mutGlue = { syncDelayMs: (ms) => ({ method: "glue", ms }) };
const mutSleep = makeBrowserSleep(mutGlue);
mutGlue.syncDelayMs = 123;
ok(mutSleep(10).method === "glue",
  "syncDelayMs mutated to non-function still uses captured glue");
delete mutGlue.syncDelayMs;
ok(mutSleep(10).method === "glue",
  "syncDelayMs deleted still uses captured glue");
mutGlue.syncDelayMs = () => ({ method: "replacement" });
ok(mutSleep(10).method === "glue",
  "syncDelayMs replaced still uses captured glue, not the swap");

// Host: opts.sleepMs override receives the full request (no 10s
// silent truncation, no SharedArrayBuffer on the browser path).
const hostSeen = [];
const host = makeOcamlSaHost(() => { throw new Error("getApi must not be called"); },
  { sleepMs: (ms) => hostSeen.push(ms) });
ok(host.sa_time_sleep_ns(10_000_000n) === 0n && hostSeen[0] === 10, "host 10ms via override");
ok(host.sa_time_sleep_ns(60_000_000_000n) === 0n && hostSeen[1] === 60000,
  "host passes 60s whole, no silent 10s cap");
ok(host.sa_time_sleep_ns(0n) === 0n && hostSeen.length === 2, "host 0ns no-op");

console.log("sleep.test " + n + "/" + n + " PASS");
