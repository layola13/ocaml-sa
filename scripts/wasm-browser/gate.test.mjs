// node scripts/wasm-browser/gate.test.mjs
import { makeGate } from "./gate.mjs";

let n = 0, bad = 0;
const check = (name, cond) => {
  n++;
  if (!cond) { bad++; console.log("FAIL", name); }
};
const version = () => makeGate({ expect: /opencode v[0-9]/ });
const full = (g, out = "opencode v2.6.6\n") => {
  g.feed({ type: "opfs-ok" });
  g.feed({ type: "instantiated" });
  g.feed({ type: "stdout", s: out });
  return g.feed({ type: "exit", rc: 0 });
};

check("full run is BROWSER_OK", full(version()).marker === "BROWSER_OK");
check("rc0 with empty stdout fails (the old false green)",
  full(version(), "").marker === "BROWSER_FAIL");
check("rc0 with wrong stdout fails",
  full(version(), "hello\n").ok === false);
check("missing opfs-ok fails", (() => {
  const g = version();
  g.feed({ type: "instantiated" });
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  const v = g.feed({ type: "exit", rc: 0 });
  return !v.ok && v.reasons.join().includes("opfs-ok");
})());
check("missing instantiated fails", (() => {
  const g = version();
  g.feed({ type: "opfs-ok" });
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  return !g.feed({ type: "exit", rc: 0 }).ok;
})());
check("nonzero rc fails even with banner", (() => {
  const g = version();
  g.feed({ type: "opfs-ok" }); g.feed({ type: "instantiated" });
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  return !g.feed({ type: "exit", rc: 1 }).ok;
})());
check("stdout split across posts still matches", (() => {
  const g = version();
  g.feed({ type: "opfs-ok" }); g.feed({ type: "instantiated" });
  g.feed({ type: "stdout", s: "opencode " });
  g.feed({ type: "stdout", s: "v2.6.6\n" });
  return g.feed({ type: "exit", rc: 0 }).ok;
})());
check("stderr does not satisfy stdout expectation", (() => {
  const g = version();
  g.feed({ type: "opfs-ok" }); g.feed({ type: "instantiated" });
  g.feed({ type: "stderr", s: "opencode v2.6.6\n" });
  return !g.feed({ type: "exit", rc: 0 }).ok;
})());
check("worker error is immediate FAIL",
  version().feed({ type: "error", message: "boom" }).marker ===
    "BROWSER_FAIL");
check("timeout before exit is FAIL naming missing stages", (() => {
  const v = version().timeout();
  return !v.ok && v.reasons.join().includes("opfs-ok");
})());
check("timeout after stages names only the wait", (() => {
  const g = version();
  g.feed({ type: "opfs-ok" }); g.feed({ type: "instantiated" });
  const v = g.timeout();
  return !v.ok && !v.reasons.join().includes("missing stage");
})());
check("verdict is final: late exit cannot flip a FAIL", (() => {
  const g = version();
  g.feed({ type: "error", message: "boom" });
  return g.feed({ type: "exit", rc: 0 }) === null && !g.state.verdict.ok;
})());
check("no-expect gate still requires stages and rc0", (() => {
  const g = makeGate();
  g.feed({ type: "opfs-ok" }); g.feed({ type: "instantiated" });
  return g.feed({ type: "exit", rc: 0 }).ok;
})());
check("unknown messages ignored, no verdict", (() => {
  const g = version();
  return g.feed({ type: "progress" }) === null && g.state.verdict === null;
})());

console.log(`gate.test ${n - bad}/${n}`);
if (bad) process.exit(1);
