// Chrome BROWSER_OK gate driver shapes (browser-ci-chrome-gate):
// argv refuses by name, the verdict is the first line-anchored
// marker (guest text inside JSON posts cannot forge one), and
// failure tails are bounded single lines. The live Chrome run
// itself is the probe workflow's job; this suite is node-only.
import { parseChromeGateArgs, verdictFromLog, logTail,
  runChromeGate, DEFAULT_TIMEOUT_MS } from "./ci-chrome.mjs";
import fs from "fs";
import os from "os";
import path from "path";

let n = 0, bad = 0;
const ok = (cond, name) => {
  n++;
  if (!cond) { bad++; console.error("FAIL " + name); }
};
const refuseCode = (fn) => {
  try { fn(); } catch (e) {
    return e && e.code === "SA_BROWSER_CI_CHROME";
  }
  return false;
};

const base = parseChromeGateArgs(
  ["--url", "http://127.0.0.1:8901/wasm-browser/index.html"]);
ok(base.chrome === "google-chrome", "default chrome binary");
ok(base.timeoutMs === DEFAULT_TIMEOUT_MS, "default timeout");
const full = parseChromeGateArgs(["--url", "https://x.test/p",
  "--chrome", "chromium", "--timeout-ms", "60000"]);
ok(full.chrome === "chromium" && full.timeoutMs === 60000,
  "explicit chrome and timeout");
ok(refuseCode(() => parseChromeGateArgs([])),
  "missing --url refuses, no guessed page");
ok(refuseCode(() => parseChromeGateArgs(
  ["--url", "file:///tmp/index.html"])),
  "file: url refuses (no OPFS secure context)");
ok(refuseCode(() => parseChromeGateArgs(["--url", "not a url"])),
  "non-URL refuses");
ok(refuseCode(() => parseChromeGateArgs(
  ["--url", "http://x.test/", "--url", "http://y.test/"])),
  "duplicate --url refuses");
ok(refuseCode(() => parseChromeGateArgs(
  ["--url", "http://x.test/", "--bogus", "1"])),
  "unknown argument refuses");
ok(refuseCode(() => parseChromeGateArgs(["--url"])),
  "missing value refuses");
ok(refuseCode(() => parseChromeGateArgs(
  ["--url", "http://x.test/", "--timeout-ms", "10"])),
  "timeout under floor refuses");
ok(refuseCode(() => parseChromeGateArgs(
  ["--url", "http://x.test/", "--timeout-ms", "99999999"])),
  "timeout over cap refuses");
ok(refuseCode(() => parseChromeGateArgs(
  ["--url", "http://x.test/", "--timeout-ms", "1e5"])),
  "non-decimal timeout refuses");
ok(refuseCode(() => parseChromeGateArgs("http://x.test/")),
  "non-array argv refuses");
const huge = "x".repeat(5000);
let hugeMsg = "";
try { parseChromeGateArgs(["--url", huge]); }
catch (e) { hugeMsg = e.message; }
ok(hugeMsg.length > 0 && hugeMsg.length < 700,
  "huge refused url stays bounded, got " + hugeMsg.length);

ok(verdictFromLog("boot\nBROWSER_OK\n")?.ok === true,
  "line-anchored BROWSER_OK is the verdict");
const fail = verdictFromLog("boot\nBROWSER_FAIL timeout\n");
ok(fail && fail.ok === false && fail.marker === "BROWSER_FAIL",
  "line-anchored BROWSER_FAIL is the verdict");
ok(verdictFromLog('{"stdout":"BROWSER_OK"}\n') === null,
  "marker inside a JSON post does not forge a verdict");
ok(verdictFromLog("xBROWSER_OK\n") === null,
  "marker not at line start is not a verdict");
ok(verdictFromLog("still running\n") === null,
  "no marker yet reads as still running");
ok(verdictFromLog(null) === null && verdictFromLog(42) === null,
  "non-string log reads as no verdict");
const first = verdictFromLog("BROWSER_FAIL a\nBROWSER_OK\n");
ok(first && first.ok === false, "first verdict wins");
ok(verdictFromLog("BROWSER_OKAY\n") === null,
  "BROWSER_OKAY is not BROWSER_OK");

ok(logTail("") === "(page log empty)", "empty log tail named");
ok(logTail(null) === "(page log empty)", "null log tail named");
const forged = logTail("a\nBROWSER_OK\r\nb\u2028c");
ok(!/[\r\u2028]/.test(forged), "tail carries no line breaks");
const longTail = logTail("y".repeat(10000));
ok(longTail.length <= 2003, "tail bounded, got " + longTail.length);
const manyLines = logTail(
  Array.from({ length: 100 }, (_, i) => "line" + i).join("\n"));
ok(manyLines.includes("line99") && !manyLines.includes("line0 "),
  "tail keeps the last lines");

// Live harness shapes with a fake chrome: a missing binary and an
// early exit must refuse with the SA_BROWSER_CI_CHROME code, and
// the early exit must carry its stderr reason (bounded, single
// line) -- that tail is the only diagnosis CI gets when Chrome
// cannot start (missing library, sandbox refusal).
let missingMsg = "", missingCode = "";
try {
  await runChromeGate({ url: "http://127.0.0.1:8901/",
    chrome: "/nonexistent/chrome-xyz", timeoutMs: 5000 });
} catch (e) { missingMsg = e.message; missingCode = e.code; }
ok(missingCode === "SA_BROWSER_CI_CHROME" &&
   missingMsg.includes("cannot launch"),
  "missing chrome refuses by name, got " + missingMsg);
const fakeDir = fs.mkdtempSync(path.join(os.tmpdir(), "ci-chrome-test-"));
try {
  const fake = path.join(fakeDir, "fake-chrome.sh");
  fs.writeFileSync(fake, "#!/bin/sh\n" +
    "printf '%s\\n' 'fake chrome: libnss3 missing' >&2\n" +
    "python3 -c \"import sys; sys.stderr.write('x' * 200000)\"\n" +
    "printf '%s\\n' 'fake chrome: giving up' >&2\n" +
    "exit 3\n");
  fs.chmodSync(fake, 0o755);
  let earlyMsg = "", earlyCode = "";
  try {
    await runChromeGate({ url: "http://127.0.0.1:8901/",
      chrome: fake, timeoutMs: 5000 });
  } catch (e) { earlyMsg = e.message; earlyCode = e.code; }
  ok(earlyCode === "SA_BROWSER_CI_CHROME" &&
     earlyMsg.includes("chrome exited rc=3"),
    "early-exit chrome refuses with rc, got " + earlyMsg);
  ok(earlyMsg.includes("fake chrome: giving up"),
    "early exit carries stderr reason, got " + earlyMsg);
  ok(earlyMsg.length < 2200 && !earlyMsg.includes("\n"),
    "early-exit message bounded single line, got " +
    earlyMsg.length);
} finally {
  fs.rmSync(fakeDir, { recursive: true, force: true });
}

console.log("ci-chrome.test " + (n - bad) + "/" + n);
if (bad) process.exit(1);
