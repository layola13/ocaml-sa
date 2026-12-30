// Browser sleep policy, shape agreed with xiaohuoche Cluster117
// (komodo 108383, accepted 108388): guest poll-class sleeps are a
// fixed 10ms and go through the glue syncDelay (default cap 50ms);
// whole second-class sleeps (Thread.delay, no-signal sleep/select)
// refuse loudly with SA_SYNC_DELAY_CAP before waiting. Never
// silently truncate, never chunk busy-wait to fake a long sleep,
// never touch SharedArrayBuffer (no SAB per user ruling 2026-12-30).
export const BROWSER_SLEEP_MAX_MS = 50;

export function makeBrowserSleep(glue = {}) {
  return (ms) => {
    if (!(ms > 0)) return { requestedMs: ms, waitedMs: 0, maxMs: BROWSER_SLEEP_MAX_MS, method: "none" };
    if (!Number.isFinite(ms) || ms > BROWSER_SLEEP_MAX_MS) {
      throw Object.assign(
        new Error("browser sleep " + ms + "ms exceeds sync cap " +
          BROWSER_SLEEP_MAX_MS + "ms; whole sleeps are unsupported without SAB"),
        { code: "SA_SYNC_DELAY_CAP", requestedMs: ms, maxMs: BROWSER_SLEEP_MAX_MS });
    }
    if (glue && typeof glue.syncDelayMs === "function") return glue.syncDelayMs(ms);
    // Frozen glue (remote 3ff6aaa7) has no syncDelayMs yet: same
    // capped busy-wait shape locally so the browser path still runs.
    const t0 = performance.now();
    while (performance.now() - t0 < ms) { /* capped at 50ms above */ }
    return { requestedMs: ms, waitedMs: performance.now() - t0, maxMs: BROWSER_SLEEP_MAX_MS, method: "busy-wait" };
  };
}
