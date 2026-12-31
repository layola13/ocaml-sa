// node scripts/wasm-browser/gate.test.mjs
import { makeGate } from "./gate.mjs";

let n = 0, bad = 0;
const check = (name, cond) => {
  n++;
  if (!cond) { bad++; console.log("FAIL", name); }
};
const version = (opts = {}) =>
  makeGate({ expect: /opencode v[0-9]/, ...opts });
// Message shapes exactly as worker.mjs posts them.
const opfsOk = { type: "opfs-ok", probe: "opfs-ok",
  winsize: { cols: 80, rows: 24 }, fsFiles: 3, fsDirs: 2 };
const instantiated = { type: "instantiated", linearMiB: 54.75 };
const exitOk = { type: "exit", rc: 0, linearMiB: 56.5,
  linearBeforeMiB: 54.75, persisted: 2, protocolViolations: 0 };
const stages = (g) => { g.feed(opfsOk); g.feed(instantiated); return g; };
const full = (g, out = "opencode v2.6.6\n") => {
  stages(g);
  g.feed({ type: "stdout", s: out });
  return g.feed(exitOk);
};

check("full run is BROWSER_OK", full(version()).marker === "BROWSER_OK");
check("rc0 with empty stdout fails (the old false green)",
  full(version(), "").marker === "BROWSER_FAIL");
check("rc0 with wrong stdout fails",
  full(version(), "hello\n").ok === false);
check("missing opfs-ok fails", (() => {
  const g = version();
  const v = g.feed(exitOk);
  return !v.ok && v.reasons.join().includes("opfs-ok");
})());
check("missing instantiated fails", (() => {
  const g = version();
  g.feed(opfsOk);
  const v = g.feed(exitOk);
  return !v.ok && v.reasons.join().includes("instantiated");
})());
check("stdout before any stage fails, not banked as evidence", (() => {
  const g = version();
  const v = g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  return !v.ok && v.reasons.join().includes("stdout before instantiated") &&
    g.feed(opfsOk) === null && !g.state.verdict.ok;
})());
check("stdout after opfs-ok but before instantiated fails", (() => {
  const g = version();
  g.feed(opfsOk);
  const v = g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  return !v.ok && v.reasons.join().includes("stdout before instantiated");
})());
check("stderr before stages still allowed (violation warnings)", (() => {
  const g = version();
  g.feed({ type: "stderr", s: "[worker] protocol violation ignored\n" });
  return full(g).ok;
})());
check("nonzero rc fails even with banner", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  return !g.feed({ ...exitOk, rc: 1 }).ok;
})());
check("stdout split across posts still matches", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode " });
  g.feed({ type: "stdout", s: "v2.6.6\n" });
  return g.feed(exitOk).ok;
})());
check("stderr does not satisfy stdout expectation", (() => {
  const g = stages(version());
  g.feed({ type: "stderr", s: "opencode v2.6.6\n" });
  return !g.feed(exitOk).ok;
})());
check("worker error is immediate FAIL",
  version().feed({ type: "error", message: "boom", persisted: 0,
    flushError: null }).marker === "BROWSER_FAIL");
check("timeout before exit is FAIL naming missing stages", (() => {
  const v = version().timeout();
  return !v.ok && v.reasons.join().includes("opfs-ok");
})());
check("timeout after stages names only the wait", (() => {
  const v = stages(version()).timeout();
  return !v.ok && !v.reasons.join().includes("missing stage");
})());
check("verdict is final: late exit cannot flip a FAIL", (() => {
  const g = version();
  g.feed({ type: "error", message: "boom" });
  return g.feed(exitOk) === null && !g.state.verdict.ok;
})());
check("no-expect gate still requires stages and rc0", (() => {
  const g = stages(makeGate());
  return g.feed(exitOk).ok;
})());

// Worker -> main message validation: nothing is silently ignored or
// coerced into the evidence any more.
check("unknown message type fails loud, not ignored", (() => {
  const v = version().feed({ type: "progress" });
  return !v.ok && v.reasons.join().includes("unknown worker message");
})());
check("malformed message fails loud",
  !version().feed(null).ok && !version().feed({}).ok &&
  !version().feed("exit").ok);
check("opfs-ok with wrong probe string fails",
  !version().feed({ ...opfsOk, probe: "ok" }).ok);
check("opfs-ok with junk winsize fails",
  !version().feed({ ...opfsOk, winsize: { cols: 0, rows: 24 } }).ok);
check("opfs-ok with negative fsFiles fails",
  !version().feed({ ...opfsOk, fsFiles: -1 }).ok);
check("duplicate opfs-ok fails", (() => {
  const g = version();
  g.feed(opfsOk);
  return !g.feed(opfsOk).ok;
})());
check("instantiated before opfs-ok fails out of order",
  !version().feed(instantiated).ok);
check("instantiated without linearMiB fails", (() => {
  const g = version();
  g.feed(opfsOk);
  return !g.feed({ type: "instantiated" }).ok;
})());
check("instantiated with NaN linearMiB fails", (() => {
  const g = version();
  g.feed(opfsOk);
  return !g.feed({ type: "instantiated", linearMiB: NaN }).ok;
})());
check("duplicate instantiated fails", (() => {
  const g = stages(version());
  return !g.feed(instantiated).ok;
})());
check("stdout number payload refused, not coerced",
  !stages(version()).feed({ type: "stdout", s: 42 }).ok);
check("stdout object payload refused, not coerced",
  !stages(version()).feed({ type: "stdout",
    s: { toString: () => "opencode v9" } }).ok);
check("stderr missing payload refused",
  !stages(version()).feed({ type: "stderr" }).ok);
check("output over the cap fails", (() => {
  const g = stages(version({ maxOutputChars: 10 }));
  return !g.feed({ type: "stdout", s: "x".repeat(11) }).ok;
})());
check("output at the cap still passes", (() => {
  const g = stages(makeGate({ maxOutputChars: 5 }));
  g.feed({ type: "stdout", s: "12345" });
  return g.feed(exitOk).ok;
})());
check("error flushError surfaces in the verdict", (() => {
  const v = version().feed({ type: "error", message: "boom",
    persisted: 1, flushError: "OPFS quota" });
  return !v.ok && v.reasons.join().includes("OPFS quota");
})());
// Error text is bounded like guest output: a spewing throw used
// to embed raw into the verdict reasons and grow the page past
// every cap; head and original length stay on the record.
check("huge worker error message bounded in verdict", (() => {
  const v = version().feed({ type: "error",
    message: "boom " + "x".repeat(100000) });
  return !v.ok && v.reasons[0].length < 600 &&
    v.reasons[0].startsWith("worker error: boom ") &&
    v.reasons[0].includes("truncated 100005 chars");
})());
check("huge flushError bounded in verdict", (() => {
  const v = version().feed({ type: "error", message: "boom",
    persisted: 1, flushError: "quota " + "y".repeat(100000) });
  const r = v.reasons.find((s) => s.includes("flush"));
  return !v.ok && r && r.length < 600 &&
    r.includes("truncated 100006 chars");
})());
check("error with empty message still fails naming malformed",
  version().feed({ type: "error", message: "" }).reasons.join()
    .includes("malformed"));
check("exit without linearMiB fails (memory account required)", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  const { linearMiB, ...rest } = exitOk;
  return !g.feed(rest).ok;
})());
check("exit with shrinking memory fails", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  return !g.feed({ ...exitOk, linearMiB: 10 }).ok;
})());
check("exit linearBeforeMiB not reconciling with instantiated fails",
  (() => {
    const g = stages(version());
    g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
    return !g.feed({ ...exitOk, linearBeforeMiB: 1 }).ok;
  })());
check("exit with fractional rc fails", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  return !g.feed({ ...exitOk, rc: 0.5 }).ok;
})());
check("exit with string rc fails", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  return !g.feed({ ...exitOk, rc: "0" }).ok;
})());
check("exit without persisted fails", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  const { persisted, ...rest } = exitOk;
  return !g.feed(rest).ok;
})());
check("state carries the reconciled readings", (() => {
  const g = version();
  full(g);
  return g.state.linearMiB === 56.5 && g.state.persisted === 2 &&
    g.state.opfs.fsFiles === 3;
})());
check("global-flag expect does not drift between gates", (() => {
  const expect = /opencode v[0-9]/g;
  const a = stages(makeGate({ expect }));
  a.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  const b = stages(makeGate({ expect }));
  b.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  return a.feed(exitOk).ok && b.feed(exitOk).ok;
})());
check("junk expect option throws SA_BROWSER_GATE", (() => {
  try { makeGate({ expect: "opencode" }); return false; }
  catch (e) { return e.code === "SA_BROWSER_GATE"; }
})());
check("junk maxOutputChars throws SA_BROWSER_GATE", (() => {
  try { makeGate({ maxOutputChars: 0 }); return false; }
  catch (e) { return e.code === "SA_BROWSER_GATE"; }
})());
check("typo'd expect option refuses instead of dropping the banner check", (() => {
  try { makeGate({ expct: /opencode/ }); return false; }
  catch (e) {
    return e.code === "SA_BROWSER_GATE" &&
      e.message.includes("expct");
  }
})());
check("typo'd maxOutputChars option refuses instead of the 1M default", (() => {
  try { makeGate({ maxOutputChar: 5 }); return false; }
  catch (e) { return e.code === "SA_BROWSER_GATE"; }
})());
check("null options throw SA_BROWSER_GATE, not a raw TypeError", (() => {
  try { makeGate(null); return false; }
  catch (e) { return e.code === "SA_BROWSER_GATE"; }
})());
check("array options throw SA_BROWSER_GATE", (() => {
  try { makeGate([]); return false; }
  catch (e) { return e.code === "SA_BROWSER_GATE"; }
})());

check("exit after protocol violations fails the verdict", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  const v = g.feed({ ...exitOk, protocolViolations: 2 });
  return !v.ok && v.reasons.join().includes("protocol violation");
})());
check("exit with junk protocolViolations fails", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  return !g.feed({ ...exitOk, protocolViolations: "0" }).ok;
})());
check("exit without protocolViolations still passes (old shape)", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  const { protocolViolations, ...rest } = exitOk;
  return g.feed(rest).ok;
})());

// Array message refuses: typeof [] is object, so an array carrying
// type/probe/winsize/fsFiles/fsDirs used to set opfsOk.
check("array opfs-ok message fails, opfsOk stays false", (() => {
  const g = version();
  const m = Object.assign([], opfsOk);
  const v = g.feed(m);
  return v !== null && !v.ok && v.marker === "BROWSER_FAIL" &&
    g.state.opfsOk === false &&
    v.reasons.join().includes("malformed");
})());

// Exact key sets per message type: a typo'd field must not vanish.
check("exit with typo'd protocolViolation fails, count not dropped", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  const { protocolViolations, ...rest } = exitOk;
  const v = g.feed({ ...rest, protocolViolation: 3 });
  return !v.ok && v.reasons.join().includes("protocolViolation");
})());
check("unknown key on opfs-ok fails naming it", (() => {
  const v = version().feed({ ...opfsOk, evil: 1 });
  return !v.ok && v.reasons.join().includes("evil");
})());
check("unknown key on instantiated fails naming it", (() => {
  const g = version();
  g.feed(opfsOk);
  const v = g.feed({ ...instantiated, evil: 1 });
  return !v.ok && v.reasons.join().includes("evil");
})());
check("unknown key on stdout fails naming it",
  !stages(version()).feed({ type: "stdout", s: "x", evil: 1 }).ok);
check("unknown key on stderr fails naming it",
  !stages(version()).feed({ type: "stderr", s: "x", evil: 1 }).ok);
check("unknown key on exit fails naming it", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  const v = g.feed({ ...exitOk, evil: 1 });
  return !v.ok && v.reasons.join().includes("evil");
})());
check("unknown key on error fails naming it", (() => {
  const v = version().feed({ type: "error", message: "boom",
    persisted: 0, flushError: null, protocolViolations: 0, evil: 1 });
  return !v.ok && v.reasons.join().includes("evil");
})());
check("error with junk protocolViolations names the field", (() => {
  const v = version().feed({ type: "error", message: "boom",
    persisted: 0, flushError: null, protocolViolations: "many" });
  return !v.ok &&
    v.reasons.join().includes("error.protocolViolations");
})());
check("error with full worker-run shape still just fails on message", (() => {
  const v = version().feed({ type: "error", message: "boom",
    persisted: 0, flushError: null, protocolViolations: 2 });
  return !v.ok && v.reasons.length === 1 &&
    v.reasons[0].includes("boom");
})());

check("instantiated with zero linearMiB fails naming positive", (() => {
  const g = version();
  g.feed(opfsOk);
  const v = g.feed({ type: "instantiated", linearMiB: 0 });
  return !v.ok && v.reasons.join().includes("positive");
})());
check("exit with zero memory readings fails, not reconciled green", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  const v = g.feed({ ...exitOk, linearMiB: 0, linearBeforeMiB: 0 });
  return !v.ok && v.reasons.join().includes("positive");
})());
check("one-page memory reading still passes", (() => {
  const g = version();
  g.feed(opfsOk);
  g.feed({ type: "instantiated", linearMiB: 0.0625 });
  g.feed({ type: "stdout", s: "opencode v2.6.6\n" });
  return g.feed({ ...exitOk, linearMiB: 0.0625,
    linearBeforeMiB: 0.0625 }).ok;
})());

check("instantiated with sub-page linearMiB fails naming whole-page", (() => {
  const g = version();
  g.feed(opfsOk);
  const v = g.feed({ type: "instantiated", linearMiB: 0.03 });
  return !v.ok && v.reasons.join().includes("whole-page");
})());
check("instantiated with fractional-page linearMiB fails", (() => {
  const g = version();
  g.feed(opfsOk);
  const v = g.feed({ type: "instantiated", linearMiB: 54.76 });
  return !v.ok && v.reasons.join().includes("whole-page");
})());

// Diagnostic formatting never throws (browser-diagnostic-format-
// shape): circular and BigInt fields are structured-cloneable, so
// they can really arrive; show() used to throw out of feed instead
// of producing the BROWSER_FAIL verdict naming the field.
check("circular malformed message fails, not throws", (() => {
  const circ = { type: 42 }; circ.self = circ;
  const v = version().feed(circ);
  return v && !v.ok && v.reasons.join().includes("malformed");
})());
check("BigInt exit rc fails naming rc, not throws", (() => {
  const v = version().feed({ type: "exit", rc: 10n,
    linearMiB: 54.75, linearBeforeMiB: 54.75, persisted: 0 });
  return v && !v.ok && v.reasons.join().includes("exit.rc");
})());

// State/verdict alias (browser-gate-state-alias-shape): the live
// state object used to cross by reference, so writing the stage
// flags and stdout forged BROWSER_OK with no worker message, and
// mutating a returned verdict rewrote the recorded one.
check("mutating the state snapshot does not forge stages", (() => {
  const g = version();
  const s = g.state;
  s.opfsOk = true; s.instantiated = true;
  s.stdout = "opencode v2.6.6\n"; s.linearBeforeMiB = 54.75;
  const v = g.feed(exitOk);
  return !v.ok && v.reasons.join().includes("missing stage");
})());
check("mutating a returned verdict does not rewrite the record",
  (() => {
    const g = version();
    const v = g.feed({ type: "bogus" });
    v.ok = true; v.marker = "BROWSER_OK"; v.reasons.length = 0;
    const recorded = g.state.verdict;
    return !recorded.ok && recorded.marker === "BROWSER_FAIL" &&
      recorded.reasons.length === 1 && g.timeout() === null;
  })());
check("state snapshot nested objects are copies", (() => {
  const g = version();
  full(g);
  const s = g.state;
  s.opfs.winsize.cols = 999999; s.opfs.fsFiles = 0;
  s.verdict.reasons.push("forged");
  const fresh = g.state;
  return fresh.opfs.winsize.cols === 80 &&
    fresh.opfs.fsFiles === 3 && fresh.verdict.reasons.length === 0;
})());

// Refuse-value format funnel: reasons used to embed U+0085/
// U+2028/U+2029 raw (unknown keys and field values via show(),
// error/flushError text via bounded(), the stdout head via bare
// JSON.stringify), forging log lines behind the real BROWSER_FAIL;
// nested Symbol/function values were silently dropped by
// JSON.stringify, and a huge nested string/array stringified
// whole to be sliced to 80 chars.
const LS = "\u2028", PS = "\u2029", NEL = "\u0085";
const noRawBreaks = (v) => v.reasons.every((r) =>
  !r.includes(LS) && !r.includes(PS) && !r.includes(NEL));
check("unknown key line-break escaped, not forged", (() => {
  const v = makeGate().feed({ type: "stdout", s: "x",
    ["a" + LS + "BROWSER_OK forged"]: 1 });
  return !v.ok && noRawBreaks(v) &&
    v.reasons[0].includes("\\u2028");
})());
check("unknown type line-break escaped", (() => {
  const v = makeGate().feed({ type: "bogus" + PS + "forged" });
  return !v.ok && noRawBreaks(v) && v.reasons[0].includes("\\u2029");
})());
check("error and flushError line-breaks escaped", (() => {
  const v = makeGate().feed({ type: "error",
    message: "boom" + LS + "forged" + PS + "x" + NEL + "y",
    flushError: "flush" + LS + "forged2" });
  return !v.ok && noRawBreaks(v) &&
    v.reasons[0].includes("\\u2028") &&
    v.reasons[0].includes("\\u2029") &&
    v.reasons[0].includes("\\u0085");
})());
check("stdout mismatch head line-break escaped", (() => {
  const g = stages(version());
  g.feed({ type: "stdout", s: "junk" + LS + "BROWSER_OK forged" });
  const v = g.feed(exitOk);
  return !v.ok && noRawBreaks(v) &&
    v.reasons.join(" ").includes("\\u2028");
})());
check("nested symbol/function/bigint named, not dropped", (() => {
  const v = makeGate().feed({ type: "exit",
    rc: { a: Symbol("s"), b: () => 1, c: 7n } });
  const r = v.reasons.find((x) => x.includes("exit.rc"));
  return r.includes('"a":"symbol"') && r.includes('"b":"function"') &&
    r.includes('"c":"7n"');
})());
check("huge nested string bounded in reason", (() => {
  const v = makeGate().feed({ type: { big: "x".repeat(5000000) } });
  return !v.ok && v.reasons[0].length < 200;
})());
check("huge array field bounded in reason", (() => {
  const v = makeGate().feed({ type: "exit",
    rc: Array(2000000).fill(123456) });
  const r = v.reasons.find((x) => x.includes("exit.rc"));
  return !v.ok && r.length < 200;
})());
check("symbol rc named in reason", (() => {
  const v = makeGate().feed({ type: "exit", rc: Symbol("s") });
  return v.reasons.some((r) => r.includes('got "symbol"'));
})());

console.log(`gate.test ${n - bad}/${n}`);
if (bad) process.exit(1);
