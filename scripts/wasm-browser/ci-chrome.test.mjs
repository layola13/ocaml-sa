// Chrome BROWSER_OK gate driver shapes (browser-ci-chrome-gate):
// argv refuses by name, the verdict is the first line-anchored
// marker (guest text inside JSON posts cannot forge one), and
// failure tails are bounded single lines. The live Chrome run
// itself is the probe workflow's job; this suite is node-only.
import { parseChromeGateArgs, verdictFromLog, logTail,
  runChromeGate, DEFAULT_TIMEOUT_MS } from "./ci-chrome.mjs";
import crypto from "crypto";
import fs from "fs";
import http from "http";
import net from "net";
import os from "os";
import path from "path";
import zlib from "zlib";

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

// Real Chrome serves /json/list and the page websockets on
// the one debugging port, and dialableWsUrl now requires the
// ws port to equal that port (ci-chrome-ws-url-port). The
// fake CDP below keeps each block's separate ws service but
// presents the real shape: list bodies naming the ws
// service's port are rewritten to this server's port, and
// websocket upgrades arriving here are forwarded to the ws
// service. A target path ending /dead is destroyed on
// upgrade, the same-port shape of a target that died under
// the gate.
const cdpHttpServer = (wsPort, handler) => {
  const srv = http.createServer((req, res) => {
    const end = res.end.bind(res);
    res.end = (chunk, ...rest) => {
      if (typeof chunk === "string" && srv.address())
        chunk = chunk.split(":" + wsPort + "/")
          .join(":" + srv.address().port + "/");
      return end(chunk, ...rest);
    };
    handler(req, res);
  });
  srv.on("upgrade", (req, sock, head) => {
    if (req.url && req.url.endsWith("/dead")) {
      sock.destroy();
      return;
    }
    const up = net.connect(wsPort, "127.0.0.1", () => {
      let raw = req.method + " " + req.url +
        " HTTP/" + req.httpVersion + "\r\n";
      for (let i = 0; i < req.rawHeaders.length; i += 2)
        raw += req.rawHeaders[i] + ": " +
          req.rawHeaders[i + 1] + "\r\n";
      up.write(raw + "\r\n");
      if (head && head.length) up.write(head);
      sock.pipe(up);
      up.pipe(sock);
    });
    up.on("error", () => sock.destroy());
    sock.on("error", () => up.destroy());
  });
  return srv;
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

// A CDP port that accepts and then never answers must not hang
// the gate past its deadline: the fetch in pageTarget carried no
// timeout, so the loop-head deadline check never ran again and
// only the workflow timeout spoke (ci-chrome-cdp-fetch-deadline).
// The fake chrome writes DevToolsActivePort naming a stall
// server; the gate must refuse by name near timeoutMs, and a
// chrome that exits during the stall must be seen as exited,
// not waited out to the deadline.
{
  const sockets = new Set();
  const stall = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
  });
  await new Promise((r) => stall.listen(0, "127.0.0.1", r));
  process.env.STALL_PORT = String(stall.address().port);
  const stallDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-stall-"));
  try {
    const writePort = "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$STALL_PORT\" " +
      "> \"$d/DevToolsActivePort\"\n";
    const sleeper = path.join(stallDir, "fake-chrome-sleep.sh");
    fs.writeFileSync(sleeper, writePort + "sleep 30\n");
    fs.chmodSync(sleeper, 0o755);
    let t0 = Date.now(), stallMsg = "", stallCode = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: sleeper, timeoutMs: 2000 });
    } catch (e) { stallMsg = e.message; stallCode = e.code; }
    const stallMs = Date.now() - t0;
    ok(stallCode === "SA_BROWSER_CI_CHROME" &&
       stallMsg.includes("no page target"),
      "stalled CDP refuses by name, got " + stallMsg);
    ok(stallMs < 6000,
      "stalled CDP refuses near deadline, took " + stallMs + "ms");
    const exiter = path.join(stallDir, "fake-chrome-exit.sh");
    fs.writeFileSync(exiter, writePort +
      "printf '%s\\n' 'fake chrome: dying during stall' >&2\n" +
      "sleep 0.3\nexit 3\n");
    fs.chmodSync(exiter, 0o755);
    t0 = Date.now();
    let exitMsg = "", exitCode2 = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: exiter, timeoutMs: 30000 });
    } catch (e) { exitMsg = e.message; exitCode2 = e.code; }
    const exitMs = Date.now() - t0;
    ok(exitCode2 === "SA_BROWSER_CI_CHROME" &&
       exitMsg.includes("chrome exited rc=3"),
      "exit during CDP stall seen as exited, got " + exitMsg);
    ok(exitMs < 10000,
      "exit during stall not waited out, took " + exitMs + "ms");
  } finally {
    delete process.env.STALL_PORT;
    for (const s of sockets) s.destroy();
    stall.close();
    fs.rmSync(stallDir, { recursive: true, force: true });
  }
}

// Same shape one step later (ci-chrome-cdp-evaluate-attempt-cap):
// /json/list answers, but the page websocket accepts and never
// replies. One evaluate used to get the whole remaining deadline,
// so a chrome exit during the stall stayed unseen for the full
// timeout and the gate then rejected raw -- no code, no tails.
// The fake chrome's CDP HTTP server names a stall websocket; the
// gate must refuse by name near timeoutMs carrying the last
// evaluate error, and an exit during the stall must be seen.
{
  const sockets = new Set();
  const stall = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
  });
  await new Promise((r) => stall.listen(0, "127.0.0.1", r));
  const wsPort = stall.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const evalDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-eval-"));
  try {
    const writePort = "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\n";
    const sleeper = path.join(evalDir, "fake-chrome-sleep.sh");
    fs.writeFileSync(sleeper, writePort + "sleep 30\n");
    fs.chmodSync(sleeper, 0o755);
    let t0 = Date.now(), stallMsg = "", stallCode = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: sleeper, timeoutMs: 2000 });
    } catch (e) { stallMsg = e.message; stallCode = e.code; }
    const stallMs = Date.now() - t0;
    ok(stallCode === "SA_BROWSER_CI_CHROME" &&
       stallMsg.includes("no BROWSER_OK/BROWSER_FAIL") &&
       stallMsg.includes("last CDP evaluate error"),
      "stalled evaluate refuses by name with cause, got " +
      stallMsg);
    ok(stallMs < 6000,
      "stalled evaluate refuses near deadline, took " +
      stallMs + "ms");
    const exiter = path.join(evalDir, "fake-chrome-exit.sh");
    fs.writeFileSync(exiter, writePort +
      "printf '%s\\n' 'fake chrome: dying during eval' >&2\n" +
      "sleep 0.3\nexit 3\n");
    fs.chmodSync(exiter, 0o755);
    t0 = Date.now();
    let exitMsg = "", exitCode3 = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: exiter, timeoutMs: 30000 });
    } catch (e) { exitMsg = e.message; exitCode3 = e.code; }
    const exitMs = Date.now() - t0;
    ok(exitCode3 === "SA_BROWSER_CI_CHROME" &&
       exitMsg.includes("chrome exited rc=3") &&
       exitMsg.includes("dying during eval"),
      "exit during evaluate stall seen as exited, got " +
      exitMsg);
    ok(exitMs < 10000,
      "exit during evaluate stall not waited out, took " +
      exitMs + "ms");
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    stall.close();
    cdpHttp.close();
    fs.rmSync(evalDir, { recursive: true, force: true });
  }
}

// A chrome killed by a signal leaves exitCode null (only
// signalCode is set); the loops checked exitCode alone, so an
// OOM-killed chrome was invisible and the gate waited out the
// whole timeoutMs before blaming a missing port/target
// (ci-chrome-signal-death). Both stages must refuse by name,
// naming the signal, near the death -- not near the deadline.
{
  const sigDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-signal-"));
  try {
    const prePort = path.join(sigDir, "fake-chrome-oom.sh");
    fs.writeFileSync(prePort, "#!/bin/sh\n" +
      "printf '%s\\n' 'fake chrome: oom death incoming' >&2\n" +
      "sleep 0.3\nkill -9 $$\n");
    fs.chmodSync(prePort, 0o755);
    let t0 = Date.now(), sigMsg = "", sigCode = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: prePort, timeoutMs: 30000 });
    } catch (e) { sigMsg = e.message; sigCode = e.code; }
    const sigMs = Date.now() - t0;
    ok(sigCode === "SA_BROWSER_CI_CHROME" &&
       sigMsg.includes("chrome killed by signal SIGKILL") &&
       sigMsg.includes("oom death incoming"),
      "signal death before port refuses naming signal, got " +
      sigMsg);
    ok(sigMs < 10000,
      "signal death not waited out, took " + sigMs + "ms");
    const postPort = path.join(sigDir, "fake-chrome-oom2.sh");
    fs.writeFileSync(postPort, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '1\\n/devtools/browser/x\\n' " +
      "> \"$d/DevToolsActivePort\"\n" +
      "printf '%s\\n' 'fake chrome: oom after port' >&2\n" +
      "sleep 0.3\nkill -9 $$\n");
    fs.chmodSync(postPort, 0o755);
    t0 = Date.now();
    let sig2Msg = "", sig2Code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: postPort, timeoutMs: 30000 });
    } catch (e) { sig2Msg = e.message; sig2Code = e.code; }
    const sig2Ms = Date.now() - t0;
    ok(sig2Code === "SA_BROWSER_CI_CHROME" &&
       sig2Msg.includes("chrome killed by signal SIGKILL") &&
       sig2Msg.includes("before a page target") &&
       sig2Msg.includes("oom after port"),
      "signal death after port refuses naming signal, got " +
      sig2Msg);
    ok(sig2Ms < 10000,
      "signal death after port not waited out, took " +
      sig2Ms + "ms");
  } finally {
    fs.rmSync(sigDir, { recursive: true, force: true });
  }
}

// DevToolsActivePort shape (ci-chrome-port-file-shape): the old
// Number() check accepted 70000 (and 0x/1e4 spellings), fetch
// threw on the undialable port every round, the throw read as
// "CDP not answering", and a live chrome waited out the whole
// timeoutMs before a "no page target" misreport. An invalid
// non-empty port must refuse by name at once; an empty file is
// a write still in flight and must keep waiting.
{
  const portDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-port-"));
  try {
    const writePort = (name, body) => {
      const p = path.join(portDir, name);
      fs.writeFileSync(p, "#!/bin/sh\n" +
        "for a in \"$@\"; do case \"$a\" in " +
        "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
        body);
      fs.chmodSync(p, 0o755);
      return p;
    };
    for (const [name, portText] of [["range", "70000"],
        ["hex", "0x1f90"]]) {
      const fake = writePort("fake-" + name + ".sh",
        "printf '%s\\n/devtools/browser/x\\n' '" + portText +
        "' > \"$d/DevToolsActivePort\"\nsleep 30\n");
      const t0 = Date.now();
      let msg = "", code = "";
      try {
        await runChromeGate({ url: "http://127.0.0.1:8901/",
          chrome: fake, timeoutMs: 30000 });
      } catch (e) { msg = e.message; code = e.code; }
      const ms = Date.now() - t0;
      ok(code === "SA_BROWSER_CI_CHROME" &&
         msg.includes("invalid port") &&
         msg.includes(portText),
        "invalid port " + portText + " refuses by name, got " +
        msg);
      ok(ms < 10000,
        "invalid port " + portText + " not waited out, took " +
        ms + "ms");
    }
    const slow = writePort("fake-slow.sh",
      ": > \"$d/DevToolsActivePort\"\nsleep 0.3\n" +
      "printf '1\\n/devtools/browser/x\\n' " +
      "> \"$d/DevToolsActivePort\"\nsleep 0.3\nkill -9 $$\n");
    let slowMsg = "", slowCode = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: slow, timeoutMs: 30000 });
    } catch (e) { slowMsg = e.message; slowCode = e.code; }
    ok(slowCode === "SA_BROWSER_CI_CHROME" &&
       slowMsg.includes("chrome killed by signal SIGKILL") &&
       slowMsg.includes("before a page target"),
      "empty port file waits for the write, got " + slowMsg);
  } finally {
    fs.rmSync(portDir, { recursive: true, force: true });
  }
}

// A CDP frame that parses but is not an object (JSON null from
// a stale or wrong listener) used to throw on msg.id inside
// onmessage and crash the process with exit 1 -- reading as
// BROWSER_FAIL, not harness failure (ci-chrome-cdp-null-frame).
// It must be a named transport failure: retried until the
// deadline with the cause kept, and a later good reply on a
// fresh connection must still reach the verdict.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(mine > recoverAfter
        ? JSON.stringify({ id: 1, result: { result:
            { type: "string", value: "boot\nBROWSER_OK\n" } } })
        : "null");
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const nullDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-null-"));
  try {
    const fake = path.join(nullDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("non-object frame"),
      "null CDP frame refuses by name with cause, got " + msg);
    ok(ms < 6000,
      "null CDP frame refuses near deadline, took " + ms + "ms");
    connCount = 0;
    recoverAfter = 1;
    const verdict = await runChromeGate(
      { url: "http://127.0.0.1:8901/", chrome: fake,
        timeoutMs: 10000 });
    ok(verdict.ok === true && connCount >= 2,
      "good reply after a null frame reaches the verdict, " +
      "conns=" + connCount);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(nullDir, { recursive: true, force: true });
  }
}

// pageTarget accepted any string webSocketDebuggerUrl, so a
// bad entry (empty, http:) ahead of a good page target made
// new WebSocket throw synchronously and the gate refused at
// once with a bare "TypeError: Invalid URL", never trying the
// good target (ci-chrome-cdp-ws-url-shape). Bad entries must
// be skipped, and a list with only bad entries must refuse
// near the deadline naming the last bad url.
{
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  let onlyBad = false;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    const good = { type: "page", webSocketDebuggerUrl:
      "ws://127.0.0.1:" + wsPort + "/devtools/page/x" };
    res.end(JSON.stringify(onlyBad
      ? [{ type: "page", webSocketDebuggerUrl: "" },
         { type: "page",
           webSocketDebuggerUrl: "http://127.0.0.1:9/nope" }]
      : [{ type: "page", webSocketDebuggerUrl: "" },
         { type: "page",
           webSocketDebuggerUrl: "http://127.0.0.1:9/nope" },
         good]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const wsDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-wsurl-"));
  try {
    const fake = path.join(wsDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    const verdict = await runChromeGate(
      { url: "http://127.0.0.1:8901/", chrome: fake,
        timeoutMs: 10000 });
    ok(verdict.ok === true,
      "bad ws urls ahead of a good target are skipped");
    onlyBad = true;
    const t0 = Date.now();
    let msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("invalid webSocketDebuggerUrl") &&
       msg.includes("http://127.0.0.1:9/nope"),
      "only-bad ws urls refuse naming the bad url, got " + msg);
    ok(ms >= 1500 && ms < 6000,
      "only-bad ws urls refuse near deadline, took " + ms +
      "ms");
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(wsDir, { recursive: true, force: true });
  }
}

// cdpEvaluate ignored msg.error, so a CDP protocol error frame
// ("Inspected target navigated or closed" while the page is
// still navigating) fell through as "page evaluate returned
// undefined": immediate definitive refusal, code/message
// dropped, no retry (ci-chrome-cdp-error-frame). It must be a
// named transport failure: retried until the deadline with the
// cause kept, and a later good reply must still reach the
// verdict.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(mine > recoverAfter
        ? JSON.stringify({ id: 1, result: { result:
            { type: "string", value: "boot\nBROWSER_OK\n" } } })
        : JSON.stringify({ id: 1, error: { code: -32000,
            message: "Inspected target navigated or closed" } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const errDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-errframe-"));
  try {
    const fake = path.join(errDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("protocol error") &&
       msg.includes("navigated or closed"),
      "CDP error frame refuses by name with cause, got " + msg);
    ok(ms >= 1500 && ms < 6000,
      "CDP error frame refuses near deadline, took " + ms +
      "ms");
    connCount = 0;
    recoverAfter = 1;
    const verdict = await runChromeGate(
      { url: "http://127.0.0.1:8901/", chrome: fake,
        timeoutMs: 10000 });
    ok(verdict.ok === true && connCount >= 2,
      "good reply after a CDP error frame reaches the " +
      "verdict, conns=" + connCount);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(errDir, { recursive: true, force: true });
  }
}

// waitForPort judged a torn DevToolsActivePort write as the
// port itself: Chrome's file is port/newline/path, so a poll
// mid-write reads a digit prefix ("46" of 46177, no newline)
// -- in range, just wrong -- and pageTarget then dialed the
// prefix port until the deadline, never re-reading the
// completed file (ci-chrome-cdp-port-torn-write). No newline
// must read as not-written-yet; content that never terminates
// must refuse near the deadline naming what it held.
{
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const tornDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-torn-"));
  try {
    const fakeHead = "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n";
    const torn = path.join(tornDir, "fake-torn.sh");
    fs.writeFileSync(torn, fakeHead +
      "printf '%s' \"$(printf '%s' \"$CDP_PORT\" | cut -c1-2)\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 0.6\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(torn, 0o755);
    const verdict = await runChromeGate(
      { url: "http://127.0.0.1:8901/", chrome: torn,
        timeoutMs: 10000 });
    ok(verdict.ok === true,
      "torn port prefix waits for the completed file");
    const stuck = path.join(tornDir, "fake-stuck.sh");
    fs.writeFileSync(stuck, fakeHead +
      "printf '46' > \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(stuck, 0o755);
    const t0 = Date.now();
    let msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: stuck, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("unterminated") && msg.includes("46"),
      "unterminated port file refuses naming it, got " + msg);
    ok(ms >= 1500 && ms < 6000,
      "unterminated port file refuses near deadline, took " +
      ms + "ms");
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(tornDir, { recursive: true, force: true });
  }
}

// The finally used to SIGKILL only the chrome leader, so its
// children (zygote/renderer in a real Chrome, a sleep here)
// survived as orphans holding the stderr pipe and the
// user-data-dir (ci-chrome-orphan-children). Both shapes must
// leave no grandchild behind: chrome exits early leaving one,
// and chrome stays alive until the gate deadline with one.
{
  const orphanDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-orphan-"));
  const pidFile = path.join(orphanDir, "child.pid");
  process.env.CHILD_PID_FILE = pidFile;
  const grandchildAlive = async () => {
    const pid = Number(fs.readFileSync(pidFile, "utf8").trim());
    for (let i = 0; i < 40; i++) {
      let state = null;
      try {
        state = fs.readFileSync("/proc/" + pid + "/stat", "utf8")
          .split(") ")[1].split(" ")[0];
      } catch { return false; }
      if (state === "Z" || state === "X") return false;
      await new Promise((r) => setTimeout(r, 50));
    }
    try { process.kill(pid, "SIGKILL"); } catch { /* gone */ }
    return true;
  };
  try {
    const exiter = path.join(orphanDir, "fake-orphan-exit.sh");
    fs.writeFileSync(exiter, "#!/bin/sh\nsleep 30 &\n" +
      "echo $! > \"$CHILD_PID_FILE\"\nexit 3\n");
    fs.chmodSync(exiter, 0o755);
    let msg = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: exiter, timeoutMs: 5000 });
    } catch (e) { msg = e.message; }
    ok(msg.includes("chrome exited rc=3") &&
       !(await grandchildAlive()),
      "early-exit chrome leaves no orphan, got " + msg);
    const sleeper = path.join(orphanDir, "fake-orphan-sleep.sh");
    fs.writeFileSync(sleeper, "#!/bin/sh\nsleep 30 &\n" +
      "echo $! > \"$CHILD_PID_FILE\"\nsleep 30\n");
    fs.chmodSync(sleeper, 0o755);
    msg = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: sleeper, timeoutMs: 2000 });
    } catch (e) { msg = e.message; }
    ok(msg.includes("CDP port never appeared") &&
       !(await grandchildAlive()),
      "deadline-killed chrome leaves no orphan, got " + msg);
  } finally {
    delete process.env.CHILD_PID_FILE;
    fs.rmSync(orphanDir, { recursive: true, force: true });
  }
}

// cdpEvaluate swallowed JSON.parse failures, so an unparseable
// frame (wrong listener, binary Blob frame) burned the whole
// per-attempt cap and the gate refused as "CDP evaluate timed
// out", cause never named (ci-chrome-cdp-unparseable-frame).
// It must be a named transport failure: retried on fresh
// connections until the deadline with the cause kept, and a
// later good reply must still reach the verdict promptly.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(mine > recoverAfter
        ? JSON.stringify({ id: 1, result: { result:
            { type: "string", value: "boot\nBROWSER_OK\n" } } })
        : "not json{{{");
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const badDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-unparseable-"));
  try {
    const fake = path.join(badDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("unparseable frame") &&
       !msg.includes("timed out"),
      "unparseable CDP frame refuses by name with cause, got " +
      msg);
    ok(ms >= 1500 && ms < 6000 && connCount >= 2,
      "unparseable frame retried near deadline, took " + ms +
      "ms conns=" + connCount);
    connCount = 0;
    recoverAfter = 1;
    t0 = Date.now();
    const verdict = await runChromeGate(
      { url: "http://127.0.0.1:8901/", chrome: fake,
        timeoutMs: 10000 });
    const recoverMs = Date.now() - t0;
    ok(verdict.ok === true && connCount >= 2 &&
       recoverMs < 2000,
      "good reply after an unparseable frame reaches the " +
      "verdict promptly, conns=" + connCount +
      " took " + recoverMs + "ms");
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(badDir, { recursive: true, force: true });
  }
}

// pageTarget swallowed every /json/list failure shape, so a
// wrong listener on the port (HTTP error, non-JSON body, JSON
// error object) read exactly like a CDP still coming up and
// the deadline refusal named no cause; a 500 carrying an
// array body was even accepted as a target list and dialed
// (ci-chrome-json-list-cause). The last such cause must ride
// the refusal, and targets never come from a non-2xx reply.
{
  const listDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-json-list-"));
  const fake = path.join(listDir, "fake-chrome.sh");
  fs.writeFileSync(fake, "#!/bin/sh\n" +
    "for a in \"$@\"; do case \"$a\" in " +
    "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
    "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
    "> \"$d/DevToolsActivePort\"\nsleep 30\n");
  fs.chmodSync(fake, 0o755);
  const probeList = async (handler) => {
    const srv = http.createServer(handler);
    await new Promise((r) => srv.listen(0, "127.0.0.1", r));
    process.env.CDP_PORT = String(srv.address().port);
    let msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    srv.close();
    return { msg, code };
  };
  try {
    const notFound = await probeList((req, res) => {
      res.statusCode = 404; res.end("not found here");
    });
    ok(notFound.code === "SA_BROWSER_CI_CHROME" &&
       notFound.msg.includes("no page target") &&
       notFound.msg.includes("last /json/list reply was HTTP 404"),
      "404 /json/list refuses naming the status, got " +
      notFound.msg);
    const objectBody = await probeList((req, res) => {
      res.setHeader("content-type", "application/json");
      res.end(JSON.stringify({ error: "nope" }));
    });
    ok(objectBody.msg.includes("non-array JSON") &&
       objectBody.msg.includes("nope"),
      "object /json/list refuses naming the body, got " +
      objectBody.msg);
    const errorArray = await probeList((req, res) => {
      res.statusCode = 500;
      res.setHeader("content-type", "application/json");
      res.end(JSON.stringify([{ type: "page",
        webSocketDebuggerUrl: "ws://127.0.0.1:1/x" }]));
    });
    ok(errorArray.msg.includes("no page target") &&
       errorArray.msg.includes("HTTP 500"),
      "500 array body is not a target list, got " +
      errorArray.msg);
  } finally {
    delete process.env.CDP_PORT;
    fs.rmSync(listDir, { recursive: true, force: true });
  }
}

// runChromeGate picked its page target once, before the
// verdict loop, so a target that died under the gate (closed
// or replaced while navigating) was retried on its dead
// webSocketDebuggerUrl until the deadline while Chrome listed
// a live replacement the gate never looked at
// (ci-chrome-target-rediscovery). A transport failure must
// re-discover: a replacement target reaches the verdict, a
// list with no page yet is not itself a refusal, and a list
// that stays empty is named in the deadline refusal.
{
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const dead = [{ type: "page", webSocketDebuggerUrl:
    "ws://127.0.0.1:" + wsPort + "/devtools/page/dead" }];
  const live = [{ type: "page", webSocketDebuggerUrl:
    "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }];
  let phase = () => dead;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify(phase()));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const reDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-redisc-"));
  try {
    const fake = path.join(reDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    const t0 = Date.now();
    phase = () => {
      const el = Date.now() - t0;
      return el < 700 ? dead : el < 1400 ? [] : live;
    };
    let verdict = null, verdictMsg = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 8000 });
    } catch (e) { verdictMsg = e.message; }
    const ms = Date.now() - t0;
    ok(verdict && verdict.ok === true && ms < 6000,
      "dead target replaced via re-discovery reaches the " +
      "verdict, took " + ms + "ms " + verdictMsg);
    const t1 = Date.now();
    phase = () => Date.now() - t1 < 700 ? dead : [];
    let msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 3000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms2 = Date.now() - t1;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last page-target refresh") &&
       msg.includes("no page target") && ms2 >= 2500 &&
       ms2 < 6000,
      "list staying empty refuses near deadline naming the " +
      "refresh, took " + ms2 + "ms got " + msg);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(reDir, { recursive: true, force: true });
  }
}

// The /json/list attempt signal bounds time, not size: a wrong
// listener on loopback can pour a huge valid-JSON body inside
// the attempt cap and res.json() landed all of it in memory
// before parsing (ci-chrome-json-list-oversize). An oversized
// reply must be cancelled and named in the refusal, and a
// later well-formed reply must still recover the gate.
{
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const oversized = JSON.stringify([{ type: "other",
    pad: "x".repeat(2 * 1024 * 1024) }, { type: "page",
    webSocketDebuggerUrl:
      "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  const good = JSON.stringify([{ type: "page",
    webSocketDebuggerUrl:
      "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let hits = 0, recoverAfter = Infinity;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    hits++;
    res.setHeader("content-type", "application/json");
    res.end(hits > recoverAfter ? good : oversized);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const overDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-oversize-"));
  try {
    const fake = path.join(overDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("oversized body") && ms < 6000,
      "oversized /json/list refuses naming the size, took " +
      ms + "ms got " + msg);
    hits = 0;
    recoverAfter = 1;
    t0 = Date.now();
    const verdict = await runChromeGate(
      { url: "http://127.0.0.1:8901/", chrome: fake,
        timeoutMs: 10000 });
    const recoverMs = Date.now() - t0;
    ok(verdict.ok === true && hits >= 2 && recoverMs < 4000,
      "good list after an oversized one reaches the " +
      "verdict, hits=" + hits + " took " + recoverMs + "ms");
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(overDir, { recursive: true, force: true });
  }
}

// fetch follows redirects by default, and real CDP never
// redirects /json/list, so a wrong listener answering 302
// handed the gate to another service whose target list was
// dialed as if the CDP port itself had named it
// (ci-chrome-json-list-redirect). A redirect must refuse by
// name without the second service ever being hit, and a
// later direct well-formed reply must still recover.
{
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const good = JSON.stringify([{ type: "page",
    webSocketDebuggerUrl:
      "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let goodHits = 0;
  const goodSrv = http.createServer((req, res) => {
    goodHits++;
    res.setHeader("content-type", "application/json");
    res.end(good);
  });
  await new Promise((r) => goodSrv.listen(0, "127.0.0.1", r));
  let hits = 0, recoverAfter = Infinity;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    hits++;
    if (hits > recoverAfter) {
      res.setHeader("content-type", "application/json");
      res.end(good);
      return;
    }
    res.statusCode = 302;
    res.setHeader("location", "http://127.0.0.1:" +
      goodSrv.address().port + "/json/list");
    res.end();
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const redirDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-redirect-"));
  try {
    const fake = path.join(redirDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("last /json/list reply was HTTP 302") &&
       goodHits === 0 && ms < 6000,
      "redirected /json/list refuses naming 302, second " +
      "service unhit, took " + ms + "ms got " + msg);
    hits = 0;
    goodHits = 0;
    recoverAfter = 1;
    t0 = Date.now();
    const verdict = await runChromeGate(
      { url: "http://127.0.0.1:8901/", chrome: fake,
        timeoutMs: 10000 });
    const recoverMs = Date.now() - t0;
    ok(verdict.ok === true && hits >= 2 && goodHits === 0 &&
       recoverMs < 4000,
      "direct list after a redirect reaches the verdict, " +
      "hits=" + hits + " took " + recoverMs + "ms");
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    goodSrv.close();
    cdpHttp.close();
    fs.rmSync(redirDir, { recursive: true, force: true });
  }
}

// dialableWsUrl checked only the ws/wss protocol, not the
// host, and real Chrome always names a loopback host in
// webSocketDebuggerUrl, so a wrong listener listing a
// non-loopback host (0.0.0.0 dials this machine on Linux, a
// LAN address dials some other service) had the gate dial it
// and take its BROWSER_OK as the verdict -- the redirect
// hole through another door (ci-chrome-ws-url-host). A
// non-loopback host must refuse by name without the ws
// service ever being hit, and a later loopback list must
// still recover.
{
  const sockets = new Set();
  let wsHits = 0;
  const wsSrv = net.createServer((s) => {
    wsHits++;
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const badHost = JSON.stringify([{ type: "page",
    webSocketDebuggerUrl:
      "ws://0.0.0.0:" + wsPort + "/devtools/page/evil" }]);
  const good = JSON.stringify([{ type: "page",
    webSocketDebuggerUrl:
      "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let hits = 0, recoverAfter = Infinity;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    hits++;
    res.setHeader("content-type", "application/json");
    res.end(hits > recoverAfter ? good : badHost);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const hostDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-ws-host-"));
  try {
    const fake = path.join(hostDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("invalid webSocketDebuggerUrl") &&
       msg.includes("0.0.0.0") &&
       wsHits === 0 && ms < 6000,
      "non-loopback ws host refuses naming the url, ws " +
      "service unhit, took " + ms + "ms got " + msg);
    hits = 0;
    recoverAfter = 1;
    t0 = Date.now();
    const verdict = await runChromeGate(
      { url: "http://127.0.0.1:8901/", chrome: fake,
        timeoutMs: 10000 });
    const recoverMs = Date.now() - t0;
    ok(verdict.ok === true && hits >= 2 &&
       recoverMs < 4000,
      "loopback list after a non-loopback host reaches " +
      "the verdict, hits=" + hits + " took " +
      recoverMs + "ms");
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(hostDir, { recursive: true, force: true });
  }
}

// Loopback alone was not enough: real Chrome serves the
// page websocket on the debugging port itself, so a wrong
// listener listing 127.0.0.1 on another local service's port
// had the gate dial that service and take its BROWSER_OK as
// the verdict (ci-chrome-ws-url-port, red probe 2027-01-01:
// verdict in 109ms). A ws port other than the
// DevToolsActivePort port must refuse by name without the
// named service ever being hit, and a later same-port list
// must still recover.
{
  const sockets = new Set();
  const verdictWs = (onHit) => net.createServer((s) => {
    onHit();
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  let wsHits = 0, evilHits = 0;
  const wsSrv = verdictWs(() => wsHits++);
  const evilSrv = verdictWs(() => evilHits++);
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  await new Promise((r) => evilSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const evilPort = evilSrv.address().port;
  const badPort = JSON.stringify([{ type: "page",
    webSocketDebuggerUrl:
      "ws://127.0.0.1:" + evilPort + "/devtools/page/evil" }]);
  const good = JSON.stringify([{ type: "page",
    webSocketDebuggerUrl:
      "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let hits = 0, recoverAfter = Infinity;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    hits++;
    res.setHeader("content-type", "application/json");
    res.end(hits > recoverAfter ? good : badPort);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const portDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-ws-port-"));
  try {
    const fake = path.join(portDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("invalid webSocketDebuggerUrl") &&
       msg.includes(":" + evilPort + "/") &&
       evilHits === 0 && wsHits === 0 && ms < 6000,
      "wrong-port ws url refuses naming the url, named " +
      "service unhit, took " + ms + "ms got " + msg);
    hits = 0;
    recoverAfter = 1;
    t0 = Date.now();
    const verdict = await runChromeGate(
      { url: "http://127.0.0.1:8901/", chrome: fake,
        timeoutMs: 10000 });
    const recoverMs = Date.now() - t0;
    ok(verdict.ok === true && hits >= 2 && evilHits === 0 &&
       recoverMs < 4000,
      "same-port list after a wrong-port url reaches the " +
      "verdict, hits=" + hits + " took " + recoverMs + "ms");
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    evilSrv.close();
    cdpHttp.close();
    fs.rmSync(portDir, { recursive: true, force: true });
  }
}

// The gate launches Chrome on one probe URL, but pageTarget
// took the first dialable page in the list whatever page it
// was: a list naming some other page first (a restored tab, a
// wrong listener's list) had the gate poll that page and take
// its log as the verdict (ci-chrome-page-url). A target whose
// url is the launched probe URL must win over an earlier
// other page, the other page must never be dialed, and a list
// with no exact-url target (redirect, still navigating) must
// still fall back to the first dialable page, not refuse.
{
  const sockets = new Set();
  let wrongHits = 0, goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const wrong = text.includes("/devtools/page/wrong");
      if (wrong) wrongHits++; else goodHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: wrong
            ? "boot\nBROWSER_FAIL wrong page\n"
            : "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const probeUrl = "http://127.0.0.1:8901/probe";
  const both = JSON.stringify([
    { type: "page", url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/wrong" },
    { type: "page", url: probeUrl,
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  const noExact = JSON.stringify([
    { type: "page", url: "http://127.0.0.1:8901/redirected",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let listBody = both;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(listBody);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const pageDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-page-url-"));
  try {
    const fake = path.join(pageDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    const verdict = await runChromeGate({ url: probeUrl,
      chrome: fake, timeoutMs: 10000 });
    ok(verdict.ok === true && wrongHits === 0 && goodHits >= 1,
      "probe-url target wins over an earlier other page, " +
      "wrongHits=" + wrongHits + " goodHits=" + goodHits);
    listBody = noExact;
    const wrongBefore = wrongHits;
    const fallback = await runChromeGate({ url: probeUrl,
      chrome: fake, timeoutMs: 10000 });
    ok(fallback.ok === true && wrongHits === wrongBefore,
      "no exact-url target still falls back to the first " +
      "dialable page, wrongHits=" + wrongHits);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(pageDir, { recursive: true, force: true });
  }
}

// dialableWsUrl checked protocol, loopback host and port,
// but not the rest of the shape: real Chrome never names
// userinfo or a fragment in webSocketDebuggerUrl, a fragment
// makes the WebSocket constructor throw synchronously, and
// userinfo makes the gate present attacker-chosen
// credentials to whatever listens on the CDP port. A
// fragment entry ahead of a good target was picked, the
// constructor refusal read as transport, the refresh kept
// preferring the same undialable entry, and the gate refused
// at the deadline with the good target never dialed
// (ci-chrome-ws-url-fragment, red probe 2027-01-01: refusal
// at 3107ms, good hits 0). Such entries must be skipped for
// a later good target in the same list, and a list holding
// only one must refuse by name without dialing it.
{
  const sockets = new Set();
  let badHits = 0, goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      if (text.includes("/devtools/page/good")) goodHits++;
      else badHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const mixed = JSON.stringify([
    { type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad#frag" },
    { type: "page",
      webSocketDebuggerUrl:
        "ws://user:pass@127.0.0.1:" + wsPort +
        "/devtools/page/userinfo" },
    { type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  const onlyBad = JSON.stringify([
    { type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad#frag" }]);
  let listBody = mixed;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(listBody);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const fragDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-ws-fragment-"));
  try {
    const fake = path.join(fragDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let verdict = null;
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch { /* counted below */ }
    ok(verdict && verdict.ok === true &&
       badHits === 0 && goodHits >= 1,
      "fragment/userinfo ws urls skipped for the good " +
      "target, badHits=" + badHits + " goodHits=" + goodHits);
    listBody = onlyBad;
    let msg = "", code = "";
    const t0 = Date.now();
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("invalid webSocketDebuggerUrl") &&
       msg.includes("#frag") && badHits === 0 && ms < 6000,
      "fragment-only ws url refuses naming the url, " +
      "unhit, took " + ms + "ms got " + msg);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(fragDir, { recursive: true, force: true });
  }
}

// On a refresh the current target won on sight while still
// listed, even over the probe page: when the first list named
// some other page alone (the probe page still navigating, not
// yet listed) the gate settled for that page, and when a
// transport failure triggered a refresh whose list finally
// named the probe page too, the current target was returned
// before the probe page was ever considered -- the gate kept
// polling the wrong page and took its log as the verdict
// (ci-chrome-refresh-probe, red probe 2027-01-01: wrong page
// alone first, refresh naming both, BROWSER_FAIL from the
// wrong page at 662ms, probe hits 0). The probe page must
// outrank the current target on refresh, and the current
// target must still outrank any other page when no probe
// page is listed.
{
  const sockets = new Set();
  let wrongHits = 0, goodHits = 0, otherHits = 0;
  let wrongVerdict = "boot\nBROWSER_FAIL wrong page\n";
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const wrong = text.includes("/devtools/page/wrong");
      const other = text.includes("/devtools/page/other");
      if (wrong) wrongHits++;
      else if (other) otherHits++;
      else goodHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      // First hit on the settled-for page dies as transport,
      // forcing the refresh this block is about.
      if (wrong && wrongHits === 1) { s.destroy(); return; }
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: wrong ? wrongVerdict
            : other ? "boot\nBROWSER_FAIL other page\n"
            : "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const probeUrl = "http://127.0.0.1:8901/probe";
  const wrongEntry = { type: "page",
    url: "http://127.0.0.1:8901/other",
    webSocketDebuggerUrl:
      "ws://127.0.0.1:" + wsPort + "/devtools/page/wrong" };
  const wrongOnly = JSON.stringify([wrongEntry]);
  const withProbe = JSON.stringify([wrongEntry,
    { type: "page", url: probeUrl,
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  const withOther = JSON.stringify([wrongEntry,
    { type: "page", url: "http://127.0.0.1:8901/other2",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/other" }]);
  let hits = 0, refreshBody = withProbe;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    hits++;
    res.setHeader("content-type", "application/json");
    res.end(hits === 1 ? wrongOnly : refreshBody);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const refreshDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-refresh-probe-"));
  try {
    const fake = path.join(refreshDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    const verdict = await runChromeGate({ url: probeUrl,
      chrome: fake, timeoutMs: 10000 });
    ok(verdict.ok === true && goodHits >= 1 &&
       wrongHits === 1 && hits >= 2,
      "refresh upgrades to the probe page over the " +
      "settled-for page, wrongHits=" + wrongHits +
      " goodHits=" + goodHits + " listHits=" + hits);
    wrongHits = 0;
    hits = 0;
    refreshBody = withOther;
    wrongVerdict = "boot\nBROWSER_OK\n";
    const kept = await runChromeGate({ url: probeUrl,
      chrome: fake, timeoutMs: 10000 });
    ok(kept.ok === true && otherHits === 0 && wrongHits === 2,
      "refresh with no probe page keeps the current " +
      "target over another page, wrongHits=" + wrongHits +
      " otherHits=" + otherHits);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(refreshDir, { recursive: true, force: true });
  }
}

// A CDP reply carrying some other id is not this request's
// reply -- no other request is ever in flight on the
// connection -- but it used to be ignored silently, so the
// attempt burned its whole 2s cap before a fresh connection
// could recover, and a listener that always answers the
// wrong id refused as a bare evaluate timeout
// (ci-chrome-cdp-wrong-id-frame). It must be a named
// transport failure: retried until the deadline with the
// cause kept, and a later good reply must reach the verdict
// without burning the cap.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: mine > recoverAfter ? 1 : 2, result: { result:
            { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const wrongIdDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-wrong-id-"));
  try {
    const fake = path.join(wrongIdDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("reply for id 2, not the request id 1"),
      "wrong-id CDP frame refuses by name with cause, got " +
      msg);
    ok(ms < 6000,
      "wrong-id CDP frame refuses near deadline, took " + ms +
      "ms");
    connCount = 0;
    recoverAfter = 1;
    t0 = Date.now();
    const verdict = await runChromeGate(
      { url: "http://127.0.0.1:8901/", chrome: fake,
        timeoutMs: 10000 });
    const recoverMs = Date.now() - t0;
    ok(verdict.ok === true && connCount >= 2 &&
       recoverMs < 2000,
      "good reply after a wrong-id frame reaches the " +
      "verdict without burning the attempt cap, conns=" +
      connCount + " took " + recoverMs + "ms");
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(wrongIdDir, { recursive: true, force: true });
  }
}

// dialableWsUrl accepted wss:, but the debugging port is
// plain HTTP and real Chrome only ever names ws: in
// webSocketDebuggerUrl. A wss entry ahead of a good target
// was picked, the gate opened a TLS handshake against the
// plain port, the failure read as transport, the refresh
// kept preferring the same entry, and the gate refused at
// the deadline with the good target never dialed
// (ci-chrome-ws-url-scheme, red probe 2027-01-01: wss
// first, good second, refusal at 3002ms, good hits 0).
// Such entries must be skipped for a later good target in
// the same list, and a list holding only one must refuse
// by name.
{
  const sockets = new Set();
  let goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      if (text.includes("/devtools/page/good")) goodHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const mixed = JSON.stringify([
    { type: "page",
      webSocketDebuggerUrl:
        "wss://127.0.0.1:" + wsPort + "/devtools/page/bad" },
    { type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  const onlyBad = JSON.stringify([
    { type: "page",
      webSocketDebuggerUrl:
        "wss://127.0.0.1:" + wsPort + "/devtools/page/bad" }]);
  let listBody = mixed;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(listBody);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const schemeDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-ws-scheme-"));
  try {
    const fake = path.join(schemeDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let verdict = null;
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch { /* counted below */ }
    ok(verdict && verdict.ok === true && goodHits >= 1,
      "wss ws url skipped for the good target, " +
      "goodHits=" + goodHits);
    listBody = onlyBad;
    let msg = "", code = "";
    const t0 = Date.now();
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("invalid webSocketDebuggerUrl") &&
       msg.includes("wss://") && ms < 6000,
      "wss-only ws url refuses naming the url, " +
      "took " + ms + "ms got " + msg);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(schemeDir, { recursive: true, force: true });
  }
}

// dialableWsUrl checked scheme, loopback host, port,
// userinfo and fragment, but not the path: real Chrome names
// a page target ws://host:port/devtools/page/<id> with no
// query. A wrong listener listing a browser-target path
// (/devtools/browser/<id>) or a query-carrying page path as
// a page target was picked over a later good target, the
// handshake/evaluate failed as transport, the refresh kept
// preferring the same entry, and the gate refused at the
// deadline with the good target never dialed
// (ci-chrome-ws-url-path). Such entries must be skipped for
// a later good target in the same list, and a list holding
// only one must refuse by name.
{
  const sockets = new Set();
  let goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      if (text.includes("/devtools/browser/bad") ||
          text.includes("/devtools/page/bad?x=1")) {
        s.destroy();
        return;
      }
      if (text.includes("/devtools/page/good")) goodHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const mixed = JSON.stringify([
    { type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/browser/bad" },
    { type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad?x=1" },
    { type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  const onlyBad = JSON.stringify([
    { type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/browser/bad" }]);
  let listBody = mixed;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(listBody);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const pathDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-ws-path-"));
  try {
    const fake = path.join(pathDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let verdict = null;
    const tMixed = Date.now();
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 3000 });
    } catch { /* counted below */ }
    const mixedMs = Date.now() - tMixed;
    ok(verdict && verdict.ok === true && goodHits >= 1,
      "browser-path/query ws urls skipped for the good " +
      "target, goodHits=" + goodHits + " took " + mixedMs + "ms");
    listBody = onlyBad;
    let msg = "", code = "";
    const t0 = Date.now();
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("invalid webSocketDebuggerUrl") &&
       msg.includes("/devtools/browser/bad") && ms < 6000,
      "browser-path-only ws url refuses naming the url, " +
      "took " + ms + "ms got " + msg);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(pathDir, { recursive: true, force: true });
  }
}

// A CDP reply carrying neither error nor a result object is
// not a reply real Chrome sends -- it always carries one or
// the other -- but it used to fall through to the definitive
// branch as "page evaluate returned undefined", so the gate
// refused at once and a good reply on the next connection
// was never tried (ci-chrome-cdp-no-result-frame). It must
// be a named transport failure: retried until the deadline
// with the cause kept, and a later good reply must reach
// the verdict.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        mine > recoverAfter
          ? { id: 1, result: { result:
              { type: "string", value: "boot\nBROWSER_OK\n" } } }
          : { id: 1 }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const noResultDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-no-result-"));
  try {
    const fake = path.join(noResultDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("reply carried no result") &&
       connCount >= 2,
      "result-less CDP frame refuses by name with cause " +
      "after retries, conns=" + connCount + " got " + msg);
    ok(ms < 6000,
      "result-less CDP frame refuses near deadline, took " +
      ms + "ms");
    connCount = 0;
    recoverAfter = 1;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true && connCount >= 2 &&
       recoverMs < 2000,
      "good reply after a result-less frame reaches the " +
      "verdict, conns=" + connCount + " took " +
      recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(noResultDir, { recursive: true, force: true });
  }
}

// A CDP frame that parses to a JSON array is not an object
// reply either, but typeof [] is "object" and msg.id is
// undefined, so it slipped past the non-object check into
// the event-shape ignore: the attempt burned its whole 2s
// cap, a good reply on the next connection arrived only
// after the cap plus refresh, and a listener that always
// answers an array refused as a bare evaluate timeout with
// the cause never named (ci-chrome-cdp-array-frame). It
// must be a named transport failure like the other
// bad-frame shapes.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        mine > recoverAfter
          ? { id: 1, result: { result:
              { type: "string", value: "boot\nBROWSER_OK\n" } } }
          : [1, 2]));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const arrayDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-array-"));
  try {
    const fake = path.join(arrayDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("non-object frame") &&
       connCount >= 2,
      "array CDP frame refuses by name with cause " +
      "after retries, conns=" + connCount + " got " + msg);
    ok(ms < 6000,
      "array CDP frame refuses near deadline, took " +
      ms + "ms");
    connCount = 0;
    recoverAfter = 1;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true && connCount >= 2 &&
       recoverMs < 2000,
      "good reply after an array frame reaches the " +
      "verdict, conns=" + connCount + " took " +
      recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(arrayDir, { recursive: true, force: true });
  }
}

// A reply whose exceptionDetails is not the object-with-text
// real Chrome sends is not a page throw either, but any
// truthy exceptionDetails used to take the definitive branch
// as "page evaluate threw: undefined": the gate refused at
// once and a good reply on the next connection was never
// tried (ci-chrome-cdp-malformed-exception-details). It must
// be a named transport failure like the other bad-frame
// shapes, while a well-formed exceptionDetails (object with
// a text string) stays a definitive page throw.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  let wellFormed = false;
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        mine > recoverAfter
          ? { id: 1, result: { result:
              { type: "string", value: "boot\nBROWSER_OK\n" } } }
          : wellFormed
            ? { id: 1, result: { result:
                  { type: "object", subtype: "error" },
                exceptionDetails: { text: "Uncaught" } } }
            : { id: 1, result: { exceptionDetails: {} } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const excDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-exc-"));
  try {
    const fake = path.join(excDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("malformed exceptionDetails") &&
       connCount >= 2,
      "malformed exceptionDetails refuses by name with " +
      "cause after retries, conns=" + connCount +
      " got " + msg);
    ok(ms < 6000,
      "malformed exceptionDetails refuses near deadline, " +
      "took " + ms + "ms");
    connCount = 0;
    recoverAfter = 1;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true && connCount >= 2 &&
       recoverMs < 2000,
      "good reply after malformed exceptionDetails " +
      "reaches the verdict, conns=" + connCount + " took " +
      recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    recoverAfter = Infinity;
    wellFormed = true;
    t0 = Date.now(); msg = ""; code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 10000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("page evaluate threw") &&
       msg.includes("Uncaught") && connCount === 1 &&
       Date.now() - t0 < 2000,
      "well-formed exceptionDetails stays a definitive " +
      "page throw, conns=" + connCount + " got " + msg);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(excDir, { recursive: true, force: true });
  }
}

// A reply whose inner result is not the string result the
// evaluate expression always returns (textContent ?? '') is
// not the page answering either, but a non-string result
// used to take the definitive branch as "page evaluate
// returned undefined": the gate refused at once and a good
// reply on the next connection was never tried
// (ci-chrome-cdp-non-string-result). It must be a named
// transport failure like the other bad-frame shapes.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        mine > recoverAfter
          ? { id: 1, result: { result:
              { type: "string", value: "boot\nBROWSER_OK\n" } } }
          : { id: 1, result: { result:
              { type: "undefined" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const nsDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-ns-"));
  try {
    const fake = path.join(nsDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("non-string result") &&
       connCount >= 2,
      "non-string CDP result refuses by name with cause " +
      "after retries, conns=" + connCount + " got " + msg);
    ok(ms < 6000,
      "non-string CDP result refuses near deadline, took " +
      ms + "ms");
    connCount = 0;
    recoverAfter = 1;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true && connCount >= 2 &&
       recoverMs < 2000,
      "good reply after a non-string result reaches the " +
      "verdict, conns=" + connCount + " took " +
      recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(nsDir, { recursive: true, force: true });
  }
}

// A protocol error frame whose error is not the
// code/message object real Chrome sends (a bare string is
// the wrong-listener shape) used to report "protocol error
// undefined: undefined": the retry happened, but the actual
// cause the listener sent was dropped, so CI could not tell
// what refused the evaluate (ci-chrome-cdp-malformed-error).
// It must be named as a malformed protocol error carrying
// the value, while a well-formed code/message error keeps
// its existing named transport refusal.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  let wellFormed = false;
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        mine > recoverAfter
          ? { id: 1, result: { result:
              { type: "string", value: "boot\nBROWSER_OK\n" } } }
          : wellFormed
            ? { id: 1, error: { code: -32000,
                message: "Inspected target navigated" } }
            : { id: 1, error: "target went away" }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const errDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-err-"));
  try {
    const fake = path.join(errDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("malformed protocol error") &&
       msg.includes("target went away") &&
       connCount >= 2,
      "malformed protocol error refuses by name carrying " +
      "the sent value, conns=" + connCount + " got " + msg);
    ok(ms < 6000,
      "malformed protocol error refuses near deadline, " +
      "took " + ms + "ms");
    connCount = 0;
    recoverAfter = 1;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true && connCount >= 2 &&
       recoverMs < 2000,
      "good reply after a malformed protocol error " +
      "reaches the verdict, conns=" + connCount + " took " +
      recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    recoverAfter = Infinity;
    wellFormed = true;
    t0 = Date.now(); msg = ""; code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("protocol error") &&
       msg.includes("-32000") &&
       msg.includes("Inspected target navigated") &&
       !msg.includes("malformed") && connCount >= 2,
      "well-formed protocol error keeps its code/message " +
      "transport refusal, conns=" + connCount +
      " got " + msg);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(errDir, { recursive: true, force: true });
  }
}

// A page target whose webSocketDebuggerUrl is not a string at
// all (a number, null, or missing -- the wrong-listener shape)
// was skipped without being recorded: only string values
// landed in lastBadWsUrl, so a list naming nothing else
// refused at the deadline as a bare "no page target" and CI
// could not tell a wrong listener from a page still coming
// up (ci-chrome-ws-url-non-string). It must be named with its
// value like the other bad shapes, and a later well-formed
// list must still recover the gate.
{
  let connCount = 0;
  let listHits = 0;
  let recoverAfterList = Infinity;
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
            { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    listHits++;
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify(listHits > recoverAfterList
      ? [{ type: "page", webSocketDebuggerUrl:
            "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]
      : [{ type: "page" },
         { type: "page", webSocketDebuggerUrl: null },
         { type: "page", webSocketDebuggerUrl: 12345 }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const nswDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-nsw-"));
  try {
    const fake = path.join(nswDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("invalid webSocketDebuggerUrl") &&
       msg.includes("12345") && connCount === 0,
      "non-string webSocketDebuggerUrl refuses by name " +
      "carrying the value, conns=" + connCount +
      " got " + msg);
    ok(ms < 6000,
      "non-string webSocketDebuggerUrl refuses near " +
      "deadline, took " + ms + "ms");
    connCount = 0;
    listHits = 0;
    recoverAfterList = 2;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true && connCount >= 1 &&
       recoverMs < 2000,
      "good list after non-string webSocketDebuggerUrl " +
      "entries reaches the verdict, conns=" + connCount +
      " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(nswDir, { recursive: true, force: true });
  }
}

// A /json/list entry that is not a target object at all (null,
// a bare number or string, an object whose type is not a
// string -- the wrong-listener shape) was skipped without
// being recorded: the loop only looked at t.type, so a list
// naming nothing else refused at the deadline as a bare
// "no page target", indistinguishable from a page still
// coming up (ci-chrome-malformed-target-entry). Real Chrome
// entries are objects carrying a type string; other types
// (browser, worker) are legitimate and stay unnamed. A
// malformed entry must be named with its value, and a later
// well-formed list must still recover the gate.
{
  let connCount = 0;
  let listHits = 0;
  let recoverAfterList = Infinity;
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
            { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    listHits++;
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify(listHits > recoverAfterList
      ? [{ type: "page", webSocketDebuggerUrl:
            "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]
      : [{ type: "browser" }, null, 12345, "page",
         { type: 777 }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const mteDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-mte-"));
  try {
    const fake = path.join(mteDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("malformed target entry") &&
       msg.includes("777") && connCount === 0,
      "malformed target entry refuses by name carrying " +
      "the value, conns=" + connCount + " got " + msg);
    ok(ms < 6000,
      "malformed target entry refuses near deadline, " +
      "took " + ms + "ms");
    connCount = 0;
    listHits = 0;
    recoverAfterList = 2;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true && connCount >= 1 &&
       recoverMs < 2000,
      "good list after malformed target entries reaches " +
      "the verdict, conns=" + connCount + " took " +
      recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(mteDir, { recursive: true, force: true });
  }
}

// A CDP frame with no id is only an event shape when it
// carries a method string -- that is the one id-less shape
// real Chrome sends. A frame with neither (an empty object,
// a non-string method, a bare params object: the wrong or
// wedged listener shape) was ignored exactly like an event,
// so the attempt burned its whole 2s cap before a fresh
// connection could recover, and a listener that always
// answers id-less refused as a bare evaluate timeout with
// the cause never named (ci-chrome-cdp-idless-frame). It
// must be a named transport failure, retried like the other
// bad-frame shapes, while a real event frame ahead of the
// good reply on the same connection is still ignored.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  const badFrames = [{}, { method: 777 }, { params: {} }];
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const send = (obj) => {
        const payload = Buffer.from(JSON.stringify(obj));
        s.write(Buffer.concat(
          [Buffer.from([0x81, payload.length]), payload]));
      };
      if (mine > recoverAfter) {
        send({ method: "Runtime.consoleAPICalled",
          params: {} });
        send({ id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } });
      } else {
        send(badFrames[(mine - 1) % badFrames.length]);
      }
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const idlessDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-idless-"));
  try {
    const fake = path.join(idlessDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("neither a reply id nor an event method"),
      "id-less non-event CDP frame refuses by name with " +
      "cause, got " + msg);
    ok(ms < 6000,
      "id-less non-event CDP frame refuses near deadline, " +
      "took " + ms + "ms");
    connCount = 0;
    recoverAfter = 1;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true && connCount >= 2 &&
       recoverMs < 2000,
      "good reply after an id-less non-event frame (with " +
      "a real event ahead of it) reaches the verdict " +
      "without burning the attempt cap, conns=" +
      connCount + " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(idlessDir, { recursive: true, force: true });
  }
}

// A well-formed exceptionDetails exempted the reply from
// the inner-result check altogether, so a frame carrying
// exceptionDetails with a text string but no inner result
// object at all (missing, null, an array, a bare string:
// the wrong or wedged listener shape) still took the
// definitive branch as "page evaluate threw": the gate
// refused at once and a good reply on the next connection
// was never tried (ci-chrome-cdp-exception-without-result).
// Real Chrome's exception reply always carries the inner
// result object beside exceptionDetails; without it the
// frame is a named transport failure, retried like the
// other bad-frame shapes, while the well-formed pair stays
// a definitive page throw.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  let wellFormed = false;
  const badFrames = [
    { id: 1, result: { exceptionDetails: { text: "Uncaught" } } },
    { id: 1, result: { result: null,
      exceptionDetails: { text: "Uncaught" } } },
    { id: 1, result: { result: [],
      exceptionDetails: { text: "Uncaught" } } },
    { id: 1, result: { result: "boom",
      exceptionDetails: { text: "Uncaught" } } },
  ];
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        mine > recoverAfter
          ? { id: 1, result: { result:
              { type: "string", value: "boot\nBROWSER_OK\n" } } }
          : wellFormed
            ? { id: 1, result: { result:
                  { type: "object", subtype: "error" },
                exceptionDetails: { text: "Uncaught" } } }
            : badFrames[(mine - 1) % badFrames.length]));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const excNoResDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-exc-no-result-"));
  try {
    const fake = path.join(excNoResDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("reply carried no result") &&
       connCount >= 2 && Date.now() - t0 < 6000,
      "exceptionDetails without an inner result object " +
      "refuses by name after retries, conns=" + connCount +
      " got " + msg);
    connCount = 0;
    recoverAfter = 1;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true && connCount >= 2 &&
       recoverMs < 2000,
      "good reply after exceptionDetails without an inner " +
      "result reaches the verdict, conns=" + connCount +
      " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    recoverAfter = Infinity;
    wellFormed = true;
    t0 = Date.now(); msg = ""; code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 10000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("page evaluate threw") &&
       msg.includes("Uncaught") && connCount === 1 &&
       Date.now() - t0 < 2000,
      "exceptionDetails with its inner result object stays " +
      "a definitive page throw, conns=" + connCount +
      " got " + msg);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(excNoResDir, { recursive: true, force: true });
  }
}

// A well-formed exceptionDetails also exempted the reply
// from the inner result's type: a frame carrying
// exceptionDetails with a text string beside an inner
// result that is not the error object real Chrome sends
// (a string result, even one carrying the verdict, or a
// type undefined/number result: the wrong or wedged
// listener shape) still took the definitive branch as
// "page evaluate threw": the gate refused at once and a
// good reply on the next connection was never tried
// (ci-chrome-cdp-exception-non-object-result). Real
// Chrome's exception reply carries an inner result of
// type object beside exceptionDetails; anything else is
// a named transport failure, retried like the other
// bad-frame shapes, while the well-formed pair stays a
// definitive page throw.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  let wellFormed = false;
  const badFrames = [
    { id: 1, result: { result:
        { type: "string", value: "boot\nBROWSER_OK\n" },
      exceptionDetails: { text: "Uncaught" } } },
    { id: 1, result: { result: { type: "undefined" },
      exceptionDetails: { text: "Uncaught" } } },
    { id: 1, result: { result: { type: "number", value: 42 },
      exceptionDetails: { text: "Uncaught" } } },
  ];
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        mine > recoverAfter
          ? { id: 1, result: { result:
              { type: "string", value: "boot\nBROWSER_OK\n" } } }
          : wellFormed
            ? { id: 1, result: { result:
                  { type: "object", subtype: "error" },
                exceptionDetails: { text: "Uncaught" } } }
            : badFrames[(mine - 1) % badFrames.length]));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const excTypeDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-exc-non-object-"));
  try {
    const fake = path.join(excTypeDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("exceptionDetails with a non-object result") &&
       connCount >= 2 && Date.now() - t0 < 6000,
      "exceptionDetails with a non-object inner result " +
      "refuses by name after retries, conns=" + connCount +
      " got " + msg);
    connCount = 0;
    recoverAfter = 1;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true && connCount >= 2 &&
       recoverMs < 2000,
      "good reply after exceptionDetails with a non-object " +
      "inner result reaches the verdict, conns=" + connCount +
      " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    recoverAfter = Infinity;
    wellFormed = true;
    t0 = Date.now(); msg = ""; code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 10000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("page evaluate threw") &&
       msg.includes("Uncaught") && connCount === 1 &&
       Date.now() - t0 < 2000,
      "exceptionDetails with an object inner result stays " +
      "a definitive page throw, conns=" + connCount +
      " got " + msg);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(excTypeDir, { recursive: true, force: true });
  }
}

// The error and exceptionDetails checks were truthiness
// checks, so a frame carrying either field with a falsy
// value (error null or false, exceptionDetails null or
// the empty string) beside a good string result sailed
// past both and took the verdict from a self-contradictory
// frame (ci-chrome-cdp-falsy-error-fields). Real Chrome
// omits both fields on a success reply -- error replaces
// result, exceptionDetails only rides an exception -- so
// presence is the shape to judge: a present-but-falsy
// field is malformed, named as transport and retried like
// the other bad-frame shapes, while a well-formed
// exceptionDetails pair stays a definitive page throw.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  let wellFormed = false;
  const goodResult = { result:
    { type: "string", value: "boot\nBROWSER_OK\n" } };
  const badFrames = [
    { id: 1, error: null, result: goodResult },
    { id: 1, error: false, result: goodResult },
    { id: 1, result: { ...goodResult,
      exceptionDetails: null } },
    { id: 1, result: { ...goodResult,
      exceptionDetails: "" } },
  ];
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        mine > recoverAfter
          ? { id: 1, result: goodResult }
          : wellFormed
            ? { id: 1, result: { result:
                  { type: "object", subtype: "error" },
                exceptionDetails: { text: "Uncaught" } } }
            : badFrames[(mine - 1) % badFrames.length]));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const falsyDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-falsy-error-"));
  try {
    const fake = path.join(falsyDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       (msg.includes("malformed protocol error") ||
        msg.includes("malformed exceptionDetails")) &&
       connCount >= 2 && Date.now() - t0 < 6000,
      "falsy error/exceptionDetails beside a good result " +
      "refuses by name after retries, conns=" + connCount +
      " got " + msg);
    connCount = 0;
    recoverAfter = badFrames.length;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true &&
       connCount > badFrames.length && recoverMs < 6000,
      "good reply after every falsy error-field shape " +
      "reaches the verdict, conns=" + connCount +
      " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    recoverAfter = Infinity;
    wellFormed = true;
    t0 = Date.now(); msg = ""; code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 10000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("page evaluate threw") &&
       msg.includes("Uncaught") && connCount === 1 &&
       Date.now() - t0 < 2000,
      "well-formed exceptionDetails stays a definitive " +
      "page throw, conns=" + connCount + " got " + msg);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(falsyDir, { recursive: true, force: true });
  }
}

// A reply frame carrying event fields was judged only by
// its id and result, so a frame with id 1 plus a method
// (or params, or a falsy method) beside a good string
// result took the verdict from a self-contradictory frame
// (ci-chrome-cdp-reply-with-event-fields). Real Chrome
// replies carry id plus result or error, never method or
// params -- those name an event, which carries no id --
// so presence on a reply is judged like the falsy error
// fields above: named as transport and retried, while a
// real id-less event before the reply stays ignored.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  let eventFirst = false;
  const goodResult = { result:
    { type: "string", value: "boot\nBROWSER_OK\n" } };
  const badFrames = [
    { id: 1, method: "Runtime.consoleAPICalled",
      result: goodResult },
    { id: 1, method: null, result: goodResult },
    { id: 1, params: {}, result: goodResult },
  ];
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const frame = (obj) => {
        const payload = Buffer.from(JSON.stringify(obj));
        return Buffer.concat(
          [Buffer.from([0x81, payload.length]), payload]);
      };
      if (eventFirst) {
        s.write(Buffer.concat([
          frame({ method: "Runtime.consoleAPICalled",
            params: {} }),
          frame({ id: 1, result: goodResult })]));
        return;
      }
      s.write(frame(mine > recoverAfter
        ? { id: 1, result: goodResult }
        : badFrames[(mine - 1) % badFrames.length]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const eventDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-reply-event-"));
  try {
    const fake = path.join(eventDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("reply carried event fields") &&
       connCount >= 2 && Date.now() - t0 < 6000,
      "reply carrying method/params beside a good result " +
      "refuses by name after retries, conns=" + connCount +
      " got " + msg);
    connCount = 0;
    recoverAfter = badFrames.length;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true &&
       connCount > badFrames.length && recoverMs < 6000,
      "good reply after every event-field shape reaches " +
      "the verdict, conns=" + connCount +
      " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    eventFirst = true;
    t0 = Date.now();
    verdict = null; recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && connCount === 1 &&
       Date.now() - t0 < 6000,
      "id-less event before the reply stays ignored, " +
      "conns=" + connCount +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(eventDir, { recursive: true, force: true });
  }
}

// A reply frame carrying a sessionId was judged only by
// its id and result, so a frame with id 1 plus a sessionId
// (or a falsy one) beside a good string result took the
// verdict from a frame naming another session
// (ci-chrome-cdp-reply-with-session-id). This gate never
// attaches a flattened session -- it dials the page target
// directly -- so real Chrome replies on this connection
// carry id plus result or error, never a sessionId; that
// field names a different session's traffic. Presence on
// a reply is judged like the event fields above: named
// as transport and retried, while an id-less event
// carrying a sessionId stays ignored like any event.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  let eventFirst = false;
  const goodResult = { result:
    { type: "string", value: "boot\nBROWSER_OK\n" } };
  const badFrames = [
    { id: 1, sessionId: "OTHERSESSION", result: goodResult },
    { id: 1, sessionId: null, result: goodResult },
  ];
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const frame = (obj) => {
        const payload = Buffer.from(JSON.stringify(obj));
        return Buffer.concat(
          [Buffer.from([0x81, payload.length]), payload]);
      };
      if (eventFirst) {
        s.write(Buffer.concat([
          frame({ method: "Runtime.consoleAPICalled",
            params: {}, sessionId: "OTHERSESSION" }),
          frame({ id: 1, result: goodResult })]));
        return;
      }
      s.write(frame(mine > recoverAfter
        ? { id: 1, result: goodResult }
        : badFrames[(mine - 1) % badFrames.length]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const sessionDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-reply-session-"));
  try {
    const fake = path.join(sessionDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("reply carried a sessionId") &&
       connCount >= 2 && Date.now() - t0 < 6000,
      "reply carrying a sessionId beside a good result " +
      "refuses by name after retries, conns=" + connCount +
      " got " + msg);
    connCount = 0;
    recoverAfter = badFrames.length;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true &&
       connCount > badFrames.length && recoverMs < 6000,
      "good reply after every sessionId shape reaches " +
      "the verdict, conns=" + connCount +
      " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    eventFirst = true;
    t0 = Date.now();
    verdict = null; recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && connCount === 1 &&
       Date.now() - t0 < 6000,
      "id-less event carrying a sessionId stays ignored, " +
      "conns=" + connCount +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(sessionDir, { recursive: true, force: true });
  }
}

// An oversized CDP frame was parsed and judged whole, so a
// wrong or wedged listener could pour an unbounded frame into
// memory on every retry -- and even take the verdict from it
// (ci-chrome-cdp-oversized-frame). The /json/list body is
// already capped for the same reason; the evaluate reply is a
// page log, a few KB in practice, so a frame past a generous
// cap is a wrong listener: named as transport and retried on
// a fresh connection, while a large-but-plausible log under
// the cap still reaches the verdict on one connection.
{
  let connCount = 0;
  let mode = "oversized";
  const oversizedResult = { result: { type: "string",
    value: "x".repeat(17 * 1024 * 1024) + "\nBROWSER_OK\n" } };
  const largeResult = { result: { type: "string",
    value: "y".repeat(1024 * 1024) + "\nBROWSER_OK\n" } };
  const goodResult = { result:
    { type: "string", value: "boot\nBROWSER_OK\n" } };
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const frame = (obj) => {
        const payload = Buffer.from(JSON.stringify(obj));
        let header;
        if (payload.length < 126) {
          header = Buffer.from([0x81, payload.length]);
        } else if (payload.length < 65536) {
          header = Buffer.alloc(4);
          header[0] = 0x81; header[1] = 126;
          header.writeUInt16BE(payload.length, 2);
        } else {
          header = Buffer.alloc(10);
          header[0] = 0x81; header[1] = 127;
          header.writeBigUInt64BE(BigInt(payload.length), 2);
        }
        return Buffer.concat([header, payload]);
      };
      if (mode === "large") {
        s.write(frame({ id: 1, result: largeResult }));
        return;
      }
      s.write(frame(mode === "recover" && mine > 1
        ? { id: 1, result: goodResult }
        : { id: 1, result: oversizedResult }));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const bigDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-oversized-frame-"));
  try {
    const fake = path.join(bigDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("oversized frame") &&
       connCount >= 2 && Date.now() - t0 < 6000,
      "oversized frame carrying the verdict refuses by " +
      "name after retries, conns=" + connCount +
      " got " + msg.slice(0, 300));
    connCount = 0;
    mode = "recover";
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true && connCount === 2 &&
       recoverMs < 6000,
      "good reply after an oversized frame reaches the " +
      "verdict, conns=" + connCount +
      " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    mode = "large";
    t0 = Date.now();
    verdict = null; recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && connCount === 1 &&
       Date.now() - t0 < 6000,
      "large log under the cap reaches the verdict on " +
      "one connection, conns=" + connCount +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(bigDir, { recursive: true, force: true });
  }
}

// An id-less frame carrying a method string was ignored as
// an event whatever else it carried, so a frame with method
// plus reply fields (result, even falsy, or error) -- a
// self-contradictory shape real Chrome never sends, events
// carry method and params only -- burned the whole attempt
// cap on every retry and refused as a bare evaluate timeout
// (ci-chrome-cdp-event-with-reply-fields). Presence of reply
// fields on an event is judged like event fields on a
// reply: named as transport and retried, while a real event
// ahead of the reply stays ignored.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  let eventFirst = false;
  const goodResult = { result:
    { type: "string", value: "boot\nBROWSER_OK\n" } };
  const badFrames = [
    { method: "Runtime.consoleAPICalled", params: {},
      result: goodResult },
    { method: "Runtime.consoleAPICalled", params: {},
      result: null },
    { method: "Runtime.consoleAPICalled", params: {},
      error: { code: -32000, message: "target went away" } },
  ];
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const frame = (obj) => {
        const payload = Buffer.from(JSON.stringify(obj));
        return Buffer.concat(
          [Buffer.from([0x81, payload.length]), payload]);
      };
      if (eventFirst) {
        s.write(Buffer.concat([
          frame({ method: "Runtime.consoleAPICalled",
            params: {} }),
          frame({ id: 1, result: goodResult })]));
        return;
      }
      s.write(frame(mine > recoverAfter
        ? { id: 1, result: goodResult }
        : badFrames[(mine - 1) % badFrames.length]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const eventReplyDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-event-reply-"));
  try {
    const fake = path.join(eventReplyDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("event carried reply fields") &&
       connCount >= 2 && Date.now() - t0 < 6000,
      "event carrying reply fields refuses by name " +
      "after retries, conns=" + connCount +
      " got " + msg);
    connCount = 0;
    recoverAfter = badFrames.length;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true &&
       connCount > badFrames.length && recoverMs < 6000,
      "good reply after every event-reply shape reaches " +
      "the verdict, conns=" + connCount +
      " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    eventFirst = true;
    t0 = Date.now();
    verdict = null; recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && connCount === 1 &&
       Date.now() - t0 < 6000,
      "real id-less event before the reply stays " +
      "ignored, conns=" + connCount +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(eventReplyDir, { recursive: true, force: true });
  }
}

// An id-less frame with a method string was ignored as an
// event whatever its params carried, so an event whose
// params is not an object (null, a bare string, an array)
// -- a shape real Chrome never sends, CDP event params is
// an object when present at all -- burned the whole attempt
// cap on every retry and refused as a bare evaluate timeout
// (ci-chrome-cdp-event-malformed-params). Malformed params
// on an event is named as transport and retried, while a
// real event (params object, or no params at all) ahead of
// the reply stays ignored.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  let eventFirst = false;
  const goodResult = { result:
    { type: "string", value: "boot\nBROWSER_OK\n" } };
  const badFrames = [
    { method: "Runtime.consoleAPICalled", params: null },
    { method: "Runtime.consoleAPICalled", params: "x" },
    { method: "Runtime.consoleAPICalled", params: [] },
  ];
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const frame = (obj) => {
        const payload = Buffer.from(JSON.stringify(obj));
        return Buffer.concat(
          [Buffer.from([0x81, payload.length]), payload]);
      };
      if (eventFirst) {
        s.write(Buffer.concat([
          frame({ method: "Runtime.consoleAPICalled" }),
          frame({ id: 1, result: goodResult })]));
        return;
      }
      s.write(frame(mine > recoverAfter
        ? { id: 1, result: goodResult }
        : badFrames[(mine - 1) % badFrames.length]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const eventParamsDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-event-params-"));
  try {
    const fake = path.join(eventParamsDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("event carried malformed params") &&
       connCount >= 2 && Date.now() - t0 < 6000,
      "event carrying malformed params refuses by name " +
      "after retries, conns=" + connCount +
      " got " + msg);
    connCount = 0;
    recoverAfter = badFrames.length;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true &&
       connCount > badFrames.length && recoverMs < 6000,
      "good reply after every malformed-params shape " +
      "reaches the verdict, conns=" + connCount +
      " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    eventFirst = true;
    t0 = Date.now();
    verdict = null; recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && connCount === 1 &&
       Date.now() - t0 < 6000,
      "real id-less event with no params before the " +
      "reply stays ignored, conns=" + connCount +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(eventParamsDir, { recursive: true, force: true });
  }
}

// A page target whose id contradicts its own
// webSocketDebuggerUrl was judged by the URL alone: real
// Chrome's target id is the /devtools/page/<id> suffix
// verbatim, so an entry naming one id and dialing another
// (or carrying a non-string id) is a shape real Chrome
// never sends, and on a real debugging port that path
// names no target -- picked ahead of a good target, it
// failed as transport, the refresh kept preferring it,
// and the gate refused at the deadline with the good
// target never dialed (ci-chrome-target-id-mismatch).
// Such entries are malformed target entries, skipped for
// a later good target in the same list; a list holding
// only one refuses naming it, and a later well-formed
// list still recovers the gate.
{
  const sockets = new Set();
  let badHits = 0, goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      if (text.includes("/devtools/page/good")) goodHits++;
      else badHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const mixed = JSON.stringify([
    { type: "page", id: "real-id",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/other" },
    { type: "page", id: 12345,
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/num" },
    { type: "page", id: "good",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  const onlyBad = JSON.stringify([
    { type: "page", id: "real-id",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/other" }]);
  const onlyGood = JSON.stringify([
    { type: "page", id: "good",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let listBody = mixed;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(listBody);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const idDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-target-id-"));
  try {
    const fake = path.join(idDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let verdict = null;
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch { /* counted below */ }
    ok(verdict && verdict.ok === true &&
       badHits === 0 && goodHits >= 1,
      "id-mismatched targets skipped for the good " +
      "target, badHits=" + badHits + " goodHits=" + goodHits);
    listBody = onlyBad;
    let msg = "", code = "";
    const t0 = Date.now();
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("malformed target entry") &&
       msg.includes("real-id") && badHits === 0 && ms < 6000,
      "id-mismatch-only target refuses naming the entry, " +
      "unhit, took " + ms + "ms got " + msg);
    listBody = onlyGood;
    verdict = null;
    let recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && badHits === 0,
      "well-formed list after the mismatch reaches the " +
      "verdict, badHits=" + badHits +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(idDir, { recursive: true, force: true });
  }
}

// A page target whose url is not a string was judged by
// its webSocketDebuggerUrl alone: real Chrome always
// reports the page url as a string, so an entry carrying
// a numeric or null url is a shape real Chrome never
// sends -- picked ahead of a good target (the probe page
// not yet listed, so the first dialable page is the
// fallback) it handed the gate that entry's log as the
// verdict, good target never dialed
// (ci-chrome-target-url-non-string). Such entries are
// malformed target entries, skipped for a later good
// target in the same list; a list holding only one
// refuses naming it, and a later well-formed list still
// recovers the gate. An absent url is not judged, like
// an absent id.
{
  const sockets = new Set();
  let badHits = 0, goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      if (text.includes("/devtools/page/good")) goodHits++;
      else badHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const mixed = JSON.stringify([
    { type: "page", id: "bad1", url: 12345,
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" },
    { type: "page", id: "bad2", url: null,
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad2" },
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  const onlyBad = JSON.stringify([
    { type: "page", id: "bad1", url: 12345,
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" }]);
  const onlyGood = JSON.stringify([
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let listBody = mixed;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(listBody);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const urlDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-target-url-"));
  try {
    const fake = path.join(urlDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let verdict = null;
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch { /* counted below */ }
    ok(verdict && verdict.ok === true &&
       badHits === 0 && goodHits >= 1,
      "non-string-url targets skipped for the good " +
      "target, badHits=" + badHits + " goodHits=" + goodHits);
    listBody = onlyBad;
    let msg = "", code = "";
    const t0 = Date.now();
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("malformed target entry") &&
       msg.includes("12345") && badHits === 0 && ms < 6000,
      "non-string-url-only target refuses naming the " +
      "entry, unhit, took " + ms + "ms got " + msg);
    listBody = onlyGood;
    verdict = null;
    let recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && badHits === 0,
      "well-formed list after the non-string url reaches " +
      "the verdict, badHits=" + badHits +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(urlDir, { recursive: true, force: true });
  }
}

// A page target whose title is not a string is the same
// shape one field over from the url check above: real
// Chrome always reports the page title as a string, so an
// entry carrying a numeric or null title is a shape real
// Chrome never sends, yet it was judged by its
// webSocketDebuggerUrl alone -- picked ahead of a good
// target while the probe page was not yet listed, it
// handed the gate that entry's log as the verdict, good
// target never dialed (ci-chrome-target-title-non-string).
// Such entries are malformed target entries, skipped for a
// later good target in the same list; a list holding only
// one refuses naming it, and a later well-formed list
// still recovers the gate. An absent title is not judged,
// like an absent url.
{
  const sockets = new Set();
  let badHits = 0, goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      if (text.includes("/devtools/page/good")) goodHits++;
      else badHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const mixed = JSON.stringify([
    { type: "page", id: "bad1", title: 12345,
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" },
    { type: "page", id: "bad2", title: null,
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad2" },
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  const onlyBad = JSON.stringify([
    { type: "page", id: "bad1", title: 12345,
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" }]);
  const onlyGood = JSON.stringify([
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let listBody = mixed;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(listBody);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const titleDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-target-title-"));
  try {
    const fake = path.join(titleDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let verdict = null;
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch { /* counted below */ }
    ok(verdict && verdict.ok === true &&
       badHits === 0 && goodHits >= 1,
      "non-string-title targets skipped for the good " +
      "target, badHits=" + badHits + " goodHits=" + goodHits);
    listBody = onlyBad;
    let msg = "", code = "";
    const t0 = Date.now();
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("malformed target entry") &&
       msg.includes("12345") && badHits === 0 && ms < 6000,
      "non-string-title-only target refuses naming the " +
      "entry, unhit, took " + ms + "ms got " + msg);
    listBody = onlyGood;
    verdict = null;
    let recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && badHits === 0,
      "well-formed list after the non-string title reaches " +
      "the verdict, badHits=" + badHits +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(titleDir, { recursive: true, force: true });
  }
}

// A page target whose description is not a string is the same
// shape one field over from the url check above: real
// Chrome always reports the page description as a string, so an
// entry carrying a numeric or null description is a shape real
// Chrome never sends, yet it was judged by its
// webSocketDebuggerUrl alone -- picked ahead of a good
// target while the probe page was not yet listed, it
// handed the gate that entry's log as the verdict, good
// target never dialed (ci-chrome-target-description-non-string).
// Such entries are malformed target entries, skipped for a
// later good target in the same list; a list holding only
// one refuses naming it, and a later well-formed list
// still recovers the gate. An absent description is not judged,
// like an absent url.
{
  const sockets = new Set();
  let badHits = 0, goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      if (text.includes("/devtools/page/good")) goodHits++;
      else badHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const mixed = JSON.stringify([
    { type: "page", id: "bad1", description: 12345,
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" },
    { type: "page", id: "bad2", description: null,
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad2" },
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  const onlyBad = JSON.stringify([
    { type: "page", id: "bad1", description: 12345,
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" }]);
  const onlyGood = JSON.stringify([
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let listBody = mixed;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(listBody);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const descriptionDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-target-description-"));
  try {
    const fake = path.join(descriptionDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let verdict = null;
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch { /* counted below */ }
    ok(verdict && verdict.ok === true &&
       badHits === 0 && goodHits >= 1,
      "non-string-description targets skipped for the good " +
      "target, badHits=" + badHits + " goodHits=" + goodHits);
    listBody = onlyBad;
    let msg = "", code = "";
    const t0 = Date.now();
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("malformed target entry") &&
       msg.includes("12345") && badHits === 0 && ms < 6000,
      "non-string-description-only target refuses naming the " +
      "entry, unhit, took " + ms + "ms got " + msg);
    listBody = onlyGood;
    verdict = null;
    let recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && badHits === 0,
      "well-formed list after the non-string description reaches " +
      "the verdict, badHits=" + badHits +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(descriptionDir, { recursive: true, force: true });
  }
}

// A page target whose devtoolsFrontendUrl is not a string is the same
// shape one field over from the url check above: real
// Chrome always reports the page devtoolsFrontendUrl as a string, so an
// entry carrying a numeric or null devtoolsFrontendUrl is a shape real
// Chrome never sends, yet it was judged by its
// webSocketDebuggerUrl alone -- picked ahead of a good
// target while the probe page was not yet listed, it
// handed the gate that entry's log as the verdict, good
// target never dialed (ci-chrome-target-devtools-frontend-url-non-string).
// Such entries are malformed target entries, skipped for a
// later good target in the same list; a list holding only
// one refuses naming it, and a later well-formed list
// still recovers the gate. An absent devtoolsFrontendUrl is not judged,
// like an absent description.
{
  const sockets = new Set();
  let badHits = 0, goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      if (text.includes("/devtools/page/good")) goodHits++;
      else badHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const mixed = JSON.stringify([
    { type: "page", id: "bad1", devtoolsFrontendUrl: 12345,
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" },
    { type: "page", id: "bad2", devtoolsFrontendUrl: null,
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad2" },
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  const onlyBad = JSON.stringify([
    { type: "page", id: "bad1", devtoolsFrontendUrl: 12345,
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" }]);
  const onlyGood = JSON.stringify([
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let listBody = mixed;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(listBody);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const frontendDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-target-frontend-"));
  try {
    const fake = path.join(frontendDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let verdict = null;
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch { /* counted below */ }
    ok(verdict && verdict.ok === true &&
       badHits === 0 && goodHits >= 1,
      "non-string-devtoolsFrontendUrl targets skipped for the good " +
      "target, badHits=" + badHits + " goodHits=" + goodHits);
    listBody = onlyBad;
    let msg = "", code = "";
    const t0 = Date.now();
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("malformed target entry") &&
       msg.includes("12345") && badHits === 0 && ms < 6000,
      "non-string-devtoolsFrontendUrl-only target refuses naming the " +
      "entry, unhit, took " + ms + "ms got " + msg);
    listBody = onlyGood;
    verdict = null;
    let recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && badHits === 0,
      "well-formed list after the non-string devtoolsFrontendUrl reaches " +
      "the verdict, badHits=" + badHits +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(frontendDir, { recursive: true, force: true });
  }
}

// A page target whose faviconUrl is not a string is the same
// shape one field over from the devtoolsFrontendUrl check above:
// real Chrome reports the page faviconUrl as a string when it
// reports it at all, so an entry carrying a numeric or null
// faviconUrl is a shape real Chrome never sends, yet it was
// judged by its webSocketDebuggerUrl alone -- picked ahead of a
// good target while the probe page was not yet listed, it
// handed the gate that entry's log as the verdict, good target
// never dialed (ci-chrome-target-favicon-url-non-string).
// Such entries are malformed target entries, skipped for a
// later good target in the same list; a list holding only one
// refuses naming it, and a later well-formed list still
// recovers the gate. An absent faviconUrl is not judged, like
// an absent devtoolsFrontendUrl -- it is the last of the
// fields real Chrome's /json/list page entries carry.
{
  const sockets = new Set();
  let badHits = 0, goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      if (text.includes("/devtools/page/good")) goodHits++;
      else badHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const mixed = JSON.stringify([
    { type: "page", id: "bad1", faviconUrl: 12345,
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" },
    { type: "page", id: "bad2", faviconUrl: null,
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad2" },
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  const onlyBad = JSON.stringify([
    { type: "page", id: "bad1", faviconUrl: 12345,
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" }]);
  const onlyGood = JSON.stringify([
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let listBody = mixed;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(listBody);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const faviconDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-target-favicon-"));
  try {
    const fake = path.join(faviconDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let verdict = null;
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch { /* counted below */ }
    ok(verdict && verdict.ok === true &&
       badHits === 0 && goodHits >= 1,
      "non-string-faviconUrl targets skipped for the good " +
      "target, badHits=" + badHits + " goodHits=" + goodHits);
    listBody = onlyBad;
    let msg = "", code = "";
    const t0 = Date.now();
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("malformed target entry") &&
       msg.includes("12345") && badHits === 0 && ms < 6000,
      "non-string-faviconUrl-only target refuses naming the " +
      "entry, unhit, took " + ms + "ms got " + msg);
    listBody = onlyGood;
    verdict = null;
    let recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && badHits === 0,
      "well-formed list after the non-string faviconUrl reaches " +
      "the verdict, badHits=" + badHits +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(faviconDir, { recursive: true, force: true });
  }
}

// The /json/list reply's content-type was never judged: real
// Chrome's DevTools HTTP handler answers application/json
// (with a charset parameter), so a 200 carrying a JSON array
// body under text/html is a wrong listener on the port, yet
// its target list was dialed as if CDP itself had named it
// (ci-chrome-json-list-content-type). Such a reply is named
// as the last /json/list cause and its targets never dialed;
// a later application/json reply still recovers the gate.
{
  const sockets = new Set();
  let badHits = 0, goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      if (text.includes("/devtools/page/good")) goodHits++;
      else badHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const badList = JSON.stringify([
    { type: "page", id: "bad1",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" }]);
  const goodList = JSON.stringify([
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let mode = "mixed", listHits = 0;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    listHits++;
    if (mode === "onlyBad" ||
        (mode === "mixed" && listHits === 1)) {
      res.setHeader("content-type", "text/html; charset=utf-8");
      res.end(badList);
      return;
    }
    res.setHeader("content-type",
      "application/json; charset=UTF-8");
    res.end(goodList);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const ctypeDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-list-ctype-"));
  try {
    const fake = path.join(ctypeDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let verdict = null;
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch { /* counted below */ }
    ok(verdict && verdict.ok === true &&
       badHits === 0 && goodHits >= 1,
      "text/html /json/list targets never dialed, later " +
      "application/json list reaches the verdict, badHits=" +
      badHits + " goodHits=" + goodHits);
    mode = "onlyBad";
    let msg = "", code = "";
    const t0 = Date.now();
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("last /json/list reply was " +
         "content-type text/html") &&
       badHits === 0 && ms < 6000,
      "text/html-only /json/list refuses naming the " +
      "content-type, unhit, took " + ms + "ms got " + msg);
    mode = "onlyGood";
    verdict = null;
    let recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && badHits === 0,
      "application/json list after the text/html one reaches " +
      "the verdict, badHits=" + badHits +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(ctypeDir, { recursive: true, force: true });
  }
}


// The charset parameter was still unjudged one step past the
// media type: real Chrome answers application/json with a
// utf-8 charset, and this gate decodes the body as utf8
// whatever the header claims, so a 200 carrying a JSON array
// under application/json; charset=iso-8859-1 is a wrong
// listener whose target list was dialed as if CDP itself had
// named it (ci-chrome-json-list-charset). A present charset
// other than utf-8 is named as the last /json/list cause and
// its targets never dialed; a later utf-8 reply still
// recovers the gate. An absent charset is not judged.
{
  const sockets = new Set();
  let badHits = 0, goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      if (text.includes("/devtools/page/good")) goodHits++;
      else badHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const badList = JSON.stringify([
    { type: "page", id: "bad1",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" }]);
  const goodList = JSON.stringify([
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let mode = "mixed", listHits = 0;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    listHits++;
    if (mode === "onlyBad" ||
        (mode === "mixed" && listHits === 1)) {
      res.setHeader("content-type",
        "application/json; charset=iso-8859-1");
      res.end(badList);
      return;
    }
    res.setHeader("content-type",
      "application/json; charset=UTF-8");
    res.end(goodList);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const charsetDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-list-charset-"));
  try {
    const fake = path.join(charsetDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let verdict = null;
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch { /* counted below */ }
    ok(verdict && verdict.ok === true &&
       badHits === 0 && goodHits >= 1,
      "iso-8859-1 charset /json/list targets never dialed, " +
      "later utf-8 list reaches the verdict, badHits=" +
      badHits + " goodHits=" + goodHits);
    mode = "onlyBad";
    let msg = "", code = "";
    const t0 = Date.now();
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("last /json/list reply was " +
         "content-type charset iso-8859-1") &&
       badHits === 0 && ms < 6000,
      "iso-8859-1-only /json/list refuses naming the " +
      "charset, unhit, took " + ms + "ms got " + msg);
    mode = "onlyGood";
    verdict = null;
    let recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && badHits === 0,
      "utf-8 list after the iso-8859-1 one reaches " +
      "the verdict, badHits=" + badHits +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(charsetDir, { recursive: true, force: true });
  }
}


// The content-encoding was still unjudged past the
// content-type: real Chrome's DevTools HTTP handler answers
// /json/list unencoded, and fetch transparently decompresses
// a gzip body while keeping the header, so a 200 carrying a
// gzipped JSON array under content-encoding gzip is a wrong
// listener whose target list was dialed as if CDP itself had
// named it (ci-chrome-json-list-content-encoding). A present
// content-encoding other than identity is named as the last
// /json/list cause and its targets never dialed; a later
// unencoded reply still recovers the gate. An absent
// content-encoding is not judged.
{
  const sockets = new Set();
  let badHits = 0, goodHits = 0;
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const text = buf.toString("latin1");
      const m = text.match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      if (text.includes("/devtools/page/good")) goodHits++;
      else badHits++;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const payload = Buffer.from(JSON.stringify(
        { id: 1, result: { result:
          { type: "string", value: "boot\nBROWSER_OK\n" } } }));
      s.write(Buffer.concat(
        [Buffer.from([0x81, payload.length]), payload]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const badList = JSON.stringify([
    { type: "page", id: "bad1",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/bad1" }]);
  const goodList = JSON.stringify([
    { type: "page", id: "good",
      url: "http://127.0.0.1:8901/other",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/good" }]);
  let mode = "mixed", listHits = 0;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    listHits++;
    if (mode === "onlyBad" ||
        (mode === "mixed" && listHits === 1)) {
      res.setHeader("content-type",
        "application/json; charset=UTF-8");
      res.setHeader("content-encoding", "gzip");
      // The gzipped body cannot ride the string rewrite
      // above, so name this server's own port directly,
      // the shape a real same-port list carries.
      res.end(zlib.gzipSync(badList.split(":" + wsPort + "/")
        .join(":" + req.socket.localPort + "/")));
      return;
    }
    res.setHeader("content-type",
      "application/json; charset=UTF-8");
    res.end(goodList);
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const encodingDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-list-encoding-"));
  try {
    const fake = path.join(encodingDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let verdict = null;
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch { /* counted below */ }
    ok(verdict && verdict.ok === true &&
       badHits === 0 && goodHits >= 1,
      "gzip content-encoding /json/list targets never " +
      "dialed, later unencoded list reaches the verdict, " +
      "badHits=" +
      badHits + " goodHits=" + goodHits);
    mode = "onlyBad";
    let msg = "", code = "";
    const t0 = Date.now();
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    const ms = Date.now() - t0;
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("no page target") &&
       msg.includes("last /json/list reply was " +
         "content-encoding gzip") &&
       badHits === 0 && ms < 6000,
      "gzip-only /json/list refuses naming the " +
      "content-encoding, unhit, took " + ms + "ms got " +
      msg);
    mode = "onlyGood";
    verdict = null;
    let recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 6000 });
    } catch (e) { recoverErr = e.message; }
    ok(verdict && verdict.ok === true && badHits === 0,
      "unencoded list after the gzip one reaches " +
      "the verdict, badHits=" + badHits +
      (recoverErr ? " err=" + recoverErr : ""));
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(encodingDir, { recursive: true, force: true });
  }
}

// A string result carrying an objectId was judged only by
// its type and value, so a frame whose inner result claims
// both a string primitive and an object identity beside a
// verdict-carrying value took the verdict from a
// self-contradictory frame (ci-chrome-cdp-string-result-
// object-id). Real Chrome's RemoteObject for a string
// carries type and value only; objectId names a heap
// object, which a string result never is. Presence beside
// a string result is judged like the sessionId on a reply:
// named as transport and retried, while an exception reply
// whose inner result is type object with an objectId stays
// a definitive page throw.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  let exceptionFirst = false;
  const goodResult = { result:
    { type: "string", value: "boot\nBROWSER_OK\n" } };
  const badFrames = [
    { id: 1, result: { result: { type: "string",
      value: "boot\nBROWSER_OK\n", objectId: "obj-1" } } },
    { id: 1, result: { result: { type: "string",
      value: "boot\nBROWSER_OK\n", objectId: null } } },
    { id: 1, result: { result: { type: "string",
      value: "boot\nBROWSER_OK\n", objectId: "" } } },
  ];
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const frame = (obj) => {
        const payload = Buffer.from(JSON.stringify(obj));
        return Buffer.concat(
          [Buffer.from([0x81, payload.length]), payload]);
      };
      if (exceptionFirst) {
        s.write(frame({ id: 1, result: {
          result: { type: "object", objectId: "obj-1" },
          exceptionDetails: { text: "Uncaught" } } }));
        return;
      }
      s.write(frame(mine > recoverAfter
        ? { id: 1, result: goodResult }
        : badFrames[(mine - 1) % badFrames.length]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const objectIdDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-string-object-id-"));
  try {
    const fake = path.join(objectIdDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("string result with an objectId") &&
       connCount >= 2 && Date.now() - t0 < 6000,
      "string result carrying an objectId refuses by " +
      "name after retries, conns=" + connCount +
      " got " + msg);
    connCount = 0;
    recoverAfter = badFrames.length;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true &&
       connCount > badFrames.length && recoverMs < 6000,
      "good reply after every string-objectId shape " +
      "reaches the verdict, conns=" + connCount +
      " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    exceptionFirst = true;
    t0 = Date.now();
    msg = ""; code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 10000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("page evaluate threw") &&
       connCount === 1 && Date.now() - t0 < 6000,
      "exception reply with an object result carrying " +
      "an objectId stays a definitive page throw, " +
      "conns=" + connCount + " got " + msg);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(objectIdDir, { recursive: true, force: true });
  }
}

// A string result carrying a subtype was judged only by
// its type and value, so a frame whose inner result claims
// both a string primitive and a subtype beside a
// verdict-carrying value took the verdict from a
// self-contradictory frame (ci-chrome-cdp-string-result-
// subtype). Real Chrome's RemoteObject for a string
// carries type and value only; subtype names an object
// refinement, which a string result never carries. Presence beside
// a string result is judged like the sessionId on a reply:
// named as transport and retried, while an exception reply
// whose inner result is type object with a subtype stays
// a definitive page throw.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  let exceptionFirst = false;
  const goodResult = { result:
    { type: "string", value: "boot\nBROWSER_OK\n" } };
  const badFrames = [
    { id: 1, result: { result: { type: "string",
      value: "boot\nBROWSER_OK\n", subtype: "error" } } },
    { id: 1, result: { result: { type: "string",
      value: "boot\nBROWSER_OK\n", subtype: null } } },
    { id: 1, result: { result: { type: "string",
      value: "boot\nBROWSER_OK\n", subtype: "" } } },
  ];
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const frame = (obj) => {
        const payload = Buffer.from(JSON.stringify(obj));
        return Buffer.concat(
          [Buffer.from([0x81, payload.length]), payload]);
      };
      if (exceptionFirst) {
        s.write(frame({ id: 1, result: {
          result: { type: "object", subtype: "error" },
          exceptionDetails: { text: "Uncaught" } } }));
        return;
      }
      s.write(frame(mine > recoverAfter
        ? { id: 1, result: goodResult }
        : badFrames[(mine - 1) % badFrames.length]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const subtypeDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-string-subtype-"));
  try {
    const fake = path.join(subtypeDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("string result with a subtype") &&
       connCount >= 2 && Date.now() - t0 < 6000,
      "string result carrying a subtype refuses by " +
      "name after retries, conns=" + connCount +
      " got " + msg);
    connCount = 0;
    recoverAfter = badFrames.length;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true &&
       connCount > badFrames.length && recoverMs < 6000,
      "good reply after every string-subtype shape " +
      "reaches the verdict, conns=" + connCount +
      " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    exceptionFirst = true;
    t0 = Date.now();
    msg = ""; code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 10000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("page evaluate threw") &&
       connCount === 1 && Date.now() - t0 < 6000,
      "exception reply with an object result carrying " +
      "a subtype stays a definitive page throw, " +
      "conns=" + connCount + " got " + msg);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(subtypeDir, { recursive: true, force: true });
  }
}

// A string result carrying a className was judged only by
// its type and value, so a frame whose inner result claims
// both a string primitive and a className beside a
// verdict-carrying value took the verdict from a
// self-contradictory frame (ci-chrome-cdp-string-result-
// classname). Real Chrome's RemoteObject for a string
// carries type and value only; className names the
// object class (constructor) and is specified for object
// type values only, which a string result never carries. Presence beside
// a string result is judged like the sessionId on a reply:
// named as transport and retried, while an exception reply
// whose inner result is type object with a className stays
// a definitive page throw.
{
  let connCount = 0;
  let recoverAfter = Infinity;
  let exceptionFirst = false;
  const goodResult = { result:
    { type: "string", value: "boot\nBROWSER_OK\n" } };
  const badFrames = [
    { id: 1, result: { result: { type: "string",
      value: "boot\nBROWSER_OK\n", className: "String" } } },
    { id: 1, result: { result: { type: "string",
      value: "boot\nBROWSER_OK\n", className: null } } },
    { id: 1, result: { result: { type: "string",
      value: "boot\nBROWSER_OK\n", className: "" } } },
  ];
  const sockets = new Set();
  const wsSrv = net.createServer((s) => {
    sockets.add(s);
    s.on("error", () => {});
    s.on("close", () => sockets.delete(s));
    connCount++;
    const mine = connCount;
    let buf = Buffer.alloc(0), done = false;
    s.on("data", (d) => {
      if (done) return;
      buf = Buffer.concat([buf, d]);
      const m = buf.toString("latin1")
        .match(/Sec-WebSocket-Key: (.+)\r\n/i);
      if (!m) return;
      done = true;
      const accept = crypto.createHash("sha1")
        .update(m[1].trim() +
          "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")
        .digest("base64");
      s.write("HTTP/1.1 101 Switching Protocols\r\n" +
        "Upgrade: websocket\r\nConnection: Upgrade\r\n" +
        "Sec-WebSocket-Accept: " + accept + "\r\n\r\n");
      const frame = (obj) => {
        const payload = Buffer.from(JSON.stringify(obj));
        return Buffer.concat(
          [Buffer.from([0x81, payload.length]), payload]);
      };
      if (exceptionFirst) {
        s.write(frame({ id: 1, result: {
          result: { type: "object", className: "Error" },
          exceptionDetails: { text: "Uncaught" } } }));
        return;
      }
      s.write(frame(mine > recoverAfter
        ? { id: 1, result: goodResult }
        : badFrames[(mine - 1) % badFrames.length]));
    });
  });
  await new Promise((r) => wsSrv.listen(0, "127.0.0.1", r));
  const wsPort = wsSrv.address().port;
  const cdpHttp = cdpHttpServer(wsPort, (req, res) => {
    res.setHeader("content-type", "application/json");
    res.end(JSON.stringify([{ type: "page",
      webSocketDebuggerUrl:
        "ws://127.0.0.1:" + wsPort + "/devtools/page/x" }]));
  });
  await new Promise((r) => cdpHttp.listen(0, "127.0.0.1", r));
  process.env.CDP_PORT = String(cdpHttp.address().port);
  const classNameDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-string-classname-"));
  try {
    const fake = path.join(classNameDir, "fake-chrome.sh");
    fs.writeFileSync(fake, "#!/bin/sh\n" +
      "for a in \"$@\"; do case \"$a\" in " +
      "--user-data-dir=*) d=${a#--user-data-dir=};; esac; done\n" +
      "printf '%s\\n/devtools/browser/x\\n' \"$CDP_PORT\" " +
      "> \"$d/DevToolsActivePort\"\nsleep 30\n");
    fs.chmodSync(fake, 0o755);
    let t0 = Date.now(), msg = "", code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 2000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("last CDP evaluate error") &&
       msg.includes("string result with a className") &&
       connCount >= 2 && Date.now() - t0 < 6000,
      "string result carrying a className refuses by " +
      "name after retries, conns=" + connCount +
      " got " + msg);
    connCount = 0;
    recoverAfter = badFrames.length;
    t0 = Date.now();
    let verdict = null, recoverErr = "";
    try {
      verdict = await runChromeGate(
        { url: "http://127.0.0.1:8901/", chrome: fake,
          timeoutMs: 10000 });
    } catch (e) { recoverErr = e.message; }
    const recoverMs = Date.now() - t0;
    ok(verdict && verdict.ok === true &&
       connCount > badFrames.length && recoverMs < 6000,
      "good reply after every string-className shape " +
      "reaches the verdict, conns=" + connCount +
      " took " + recoverMs + "ms" +
      (recoverErr ? " err=" + recoverErr : ""));
    connCount = 0;
    exceptionFirst = true;
    t0 = Date.now();
    msg = ""; code = "";
    try {
      await runChromeGate({ url: "http://127.0.0.1:8901/",
        chrome: fake, timeoutMs: 10000 });
    } catch (e) { msg = e.message; code = e.code; }
    ok(code === "SA_BROWSER_CI_CHROME" &&
       msg.includes("page evaluate threw") &&
       connCount === 1 && Date.now() - t0 < 6000,
      "exception reply with an object result carrying " +
      "a className stays a definitive page throw, " +
      "conns=" + connCount + " got " + msg);
  } finally {
    delete process.env.CDP_PORT;
    for (const s of sockets) s.destroy();
    wsSrv.close();
    cdpHttp.close();
    fs.rmSync(classNameDir, { recursive: true, force: true });
  }
}

console.log("ci-chrome.test " + (n - bad) + "/" + n);
if (bad) process.exit(1);
