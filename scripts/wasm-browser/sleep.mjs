// Browser sleep policy, shape agreed with xiaohuoche Cluster117
// (komodo 108383, accepted 108388): guest poll-class sleeps are a
// fixed 10ms and go through the glue syncDelay (default cap 50ms);
// whole second-class sleeps (Thread.delay, no-signal sleep/select)
// refuse loudly with SA_SYNC_DELAY_CAP before waiting. Never
// silently truncate, never chunk busy-wait to fake a long sleep,
// never touch SharedArrayBuffer (no SAB per user ruling 2026-12-30).
//
// The request and the glue are validated at this boundary too:
// a NaN/undefined/non-number ms used to fall into the ms<=0 arm
// and return method "none", so a malformed request read as a
// completed no-op sleep, and a non-function syncDelayMs (or a
// non-object glue) silently degraded to the local busy-wait even
// though contract.mjs refuses that glue shape upstream -- a
// caller bypassing contract got a silent downgrade instead of a
// named refusal. An array glue slipped the same way (typeof []
// is "object"): makeBrowserSleep([]) busy-waited, and an array
// carrying syncDelayMs delegated, while every sibling boundary
// (contract/fetch/gate/main/protocol/worker-run) refuses arrays.
// Shape violations throw SA_BROWSER_SLEEP; the cap itself stays
// SA_SYNC_DELAY_CAP. The validated syncDelayMs is captured at
// construction: re-reading glue.syncDelayMs per call let a
// post-construction mutation (assign 123, delete the property)
// silently downgrade to the local busy-wait, bypassing the very
// shape check construction just ran.
export const BROWSER_SLEEP_MAX_MS = 50;

function refuse(message) {
  throw Object.assign(new Error("browser sleep: " + message),
    { code: "SA_BROWSER_SLEEP", maxMs: BROWSER_SLEEP_MAX_MS });
}

export function makeBrowserSleep(glue = {}) {
  if (glue === null || Array.isArray(glue) ||
      (typeof glue !== "object" && typeof glue !== "function"))
    refuse("glue must be an object, got " +
      (glue === null ? "null"
        : Array.isArray(glue) ? "array" : typeof glue));
  const syncDelayMs = glue.syncDelayMs;
  if (syncDelayMs !== undefined &&
      typeof syncDelayMs !== "function")
    refuse("glue.syncDelayMs is present but not a function, got " +
      typeof syncDelayMs + "; refusing silent busy-wait fallback");
  return (ms) => {
    if (typeof ms !== "number" || Number.isNaN(ms))
      refuse("requested ms must be a number, got " +
        (typeof ms === "number" ? "NaN" : typeof ms));
    if (!(ms > 0)) return { requestedMs: ms, waitedMs: 0, maxMs: BROWSER_SLEEP_MAX_MS, method: "none" };
    if (!Number.isFinite(ms) || ms > BROWSER_SLEEP_MAX_MS) {
      throw Object.assign(
        new Error("browser sleep " + ms + "ms exceeds sync cap " +
          BROWSER_SLEEP_MAX_MS + "ms; whole sleeps are unsupported without SAB"),
        { code: "SA_SYNC_DELAY_CAP", requestedMs: ms, maxMs: BROWSER_SLEEP_MAX_MS });
    }
    if (typeof syncDelayMs === "function") return syncDelayMs(ms);
    // Frozen glue (remote 3ff6aaa7) has no syncDelayMs yet: same
    // capped busy-wait shape locally so the browser path still runs.
    const t0 = performance.now();
    while (performance.now() - t0 < ms) { /* capped at 50ms above */ }
    return { requestedMs: ms, waitedMs: performance.now() - t0, maxMs: BROWSER_SLEEP_MAX_MS, method: "busy-wait" };
  };
}
