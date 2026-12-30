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
