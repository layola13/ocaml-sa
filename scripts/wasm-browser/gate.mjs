// BROWSER_OK gate logic, pure and node-testable.
//
// Before this, index.html lit BROWSER_OK on any exit with rc 0: empty
// stdout, a missing OPFS probe, or a guest that never instantiated
// could all read green. The gate now requires every stage in order
// of evidence, not arrival: opfs-ok seen, instantiated seen, exit
// rc 0, and stdout matching the caller's expectation (e.g. the
// version banner for --version). An error message or a timeout is
// a loud BROWSER_FAIL naming what is missing, never silence.
export function makeGate({ expect = null } = {}) {
  const state = {
    opfsOk: false, instantiated: false, stdout: "", stderr: "",
    verdict: null,
  };
  const fail = (reasons) => {
    state.verdict = { ok: false, marker: "BROWSER_FAIL", reasons };
    return state.verdict;
  };
  const missing = () => {
    const m = [];
    if (!state.opfsOk) m.push("opfs-ok");
    if (!state.instantiated) m.push("instantiated");
    return m;
  };
  return {
    state,
    feed(msg) {
      if (state.verdict || !msg || typeof msg.type !== "string") return null;
      switch (msg.type) {
        case "opfs-ok": state.opfsOk = true; return null;
        case "instantiated": state.instantiated = true; return null;
        case "stdout": state.stdout += msg.s || ""; return null;
        case "stderr": state.stderr += msg.s || ""; return null;
        case "error":
          return fail(["worker error: " + (msg.message || "unknown")]);
        case "exit": {
          const reasons = missing().map((s) => "missing stage: " + s);
          if (msg.rc !== 0) reasons.push("exit rc=" + msg.rc);
          if (expect && !expect.test(state.stdout))
            reasons.push("stdout did not match " + expect +
              " (got " + JSON.stringify(state.stdout.slice(0, 120)) + ")");
          if (reasons.length) return fail(reasons);
          state.verdict = { ok: true, marker: "BROWSER_OK", reasons: [] };
          return state.verdict;
        }
        default: return null;
      }
    },
    timeout() {
      if (state.verdict) return null;
      const m = missing();
      return fail(["timeout waiting for exit" +
        (m.length ? "; missing stage: " + m.join(", ") : "")]);
    },
  };
}
