// Chrome BROWSER_OK gate driver for CI (browser-ci-chrome-gate,
// 2026-12-31): the browser proof cannot run on the dev machine
// (no Chrome, MemAvailable far under the build gate), so it runs
// in the ococ-wasm-v2-probe workflow beside the Node readings.
// Dependency-free CDP: launch headless Chrome with
// --remote-debugging-port=0, read DevToolsActivePort from the
// user-data-dir, attach to the page target over the global
// WebSocket (Node 24), and poll the #log element until main.mjs
// emits its one verdict line. Exit 0 only on BROWSER_OK, 1 on
// BROWSER_FAIL, 2 on harness failure (no Chrome, CDP broke,
// timeout) -- the run-mem.mjs caliber, so a missing browser can
// never read as a guest failure or, worse, as silence.
import { spawn } from "child_process";
import fs from "fs";
import os from "os";
import path from "path";
import { fileURLToPath } from "url";

const MAX_DESCRIBE_CHARS = 500;
const MAX_LIST_BODY_BYTES = 1048576;
const MAX_FRAME_CHARS = 16777216;
const LINE_BREAKS_RE = /[\u0000-\u001f\u007f\u0085\u2028\u2029]+/g;

function refuse(message) {
  throw Object.assign(new Error("ci-chrome: " + message),
    { code: "SA_BROWSER_CI_CHROME" });
}

// Same never-throwing bounded funnel as the sibling modules: a
// refused argv value must not mask the refusal it formats.
function describeValue(v) {
  try {
    if (typeof v === "bigint") {
      const t = v.toString() + "n";
      return t.length > MAX_DESCRIBE_CHARS
        ? t.slice(0, MAX_DESCRIBE_CHARS) +
          "...[truncated " + t.length + " chars]"
        : t;
    }
    const s = JSON.stringify(v, (_k, val) =>
      typeof val === "bigint" ? val.toString() + "n" :
      typeof val === "symbol" || typeof val === "function"
        ? typeof val : val);
    if (s !== undefined) {
      const t = s.replace(/[\u0085\u2028\u2029]/g,
        (c) => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"));
      return t.length > MAX_DESCRIBE_CHARS
        ? t.slice(0, MAX_DESCRIBE_CHARS) +
          "...[truncated " + t.length + " chars]"
        : t;
    }
  } catch { /* fall through to the type name */ }
  return typeof v;
}

export const DEFAULT_TIMEOUT_MS = 300000;
const MIN_TIMEOUT_MS = 1000;
const MAX_TIMEOUT_MS = 900000;

// argv after the script name: --url is required and must be an
// http(s) URL (the staging server); --chrome names the binary
// (default google-chrome, what ubuntu-24.04 runners carry);
// --timeout-ms bounds the whole wait and must cover the probe's
// own 120s default timeout plus compileStreaming of the wasm.
export function parseChromeGateArgs(argv) {
  if (!Array.isArray(argv))
    refuse("argv must be an array, got " + describeValue(argv));
  const out = { url: null, chrome: "google-chrome",
    timeoutMs: DEFAULT_TIMEOUT_MS };
  const seen = new Set();
  for (let i = 0; i < argv.length; i++) {
    const flag = argv[i];
    if (flag !== "--url" && flag !== "--chrome" &&
        flag !== "--timeout-ms")
      refuse("unknown argument " + describeValue(flag) +
        "; known: --url, --chrome, --timeout-ms");
    if (seen.has(flag))
      refuse("duplicate argument " + flag +
        "; first-wins would hide the second value");
    seen.add(flag);
    const value = argv[++i];
    if (typeof value !== "string" || value.length === 0)
      refuse(flag + " needs a non-empty value, got " +
        describeValue(value));
    if (flag === "--url") out.url = value;
    else if (flag === "--chrome") out.chrome = value;
    else {
      if (!/^[0-9]+$/.test(value))
        refuse("--timeout-ms must be a decimal count, got " +
          describeValue(value));
      const n = Number(value);
      if (!Number.isSafeInteger(n) || n < MIN_TIMEOUT_MS ||
          n > MAX_TIMEOUT_MS)
        refuse("--timeout-ms " + describeValue(value) +
          " is outside " + MIN_TIMEOUT_MS + ".." + MAX_TIMEOUT_MS);
      out.timeoutMs = n;
    }
  }
  if (out.url === null)
    refuse("--url is required; refusing to guess the probe page");
  let parsed;
  try { parsed = new URL(out.url); }
  catch { refuse("--url is not a URL: " + describeValue(out.url)); }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:")
    refuse("--url must be http(s), got " +
      describeValue(parsed.protocol) +
      "; OPFS needs a secure context and file: has none");
  return out;
}

// The verdict is the first line-anchored BROWSER_OK/BROWSER_FAIL
// in the page log: main.mjs emits exactly one, single-lined, and
// worker posts reach the log JSON-escaped, so guest text cannot
// forge a line-start marker. Anything else is still running.
export function verdictFromLog(text) {
  if (typeof text !== "string") return null;
  const m = text.match(/^BROWSER_(OK|FAIL)\b.*$/m);
  if (!m) return null;
  return { ok: m[1] === "OK", marker: "BROWSER_" + m[1],
    line: m[0].replace(LINE_BREAKS_RE, " ").slice(0, 1000) };
}

// Bounded single-line tail for failure reports: the page log is
// guest-influenced text and must not flood or forge CI lines.
export function logTail(text, maxChars = 2000) {
  if (typeof text !== "string" || text.length === 0)
    return "(page log empty)";
  const lines = text.split("\n")
    .map((l) => l.replace(LINE_BREAKS_RE, " ").trim())
    .filter((l) => l.length > 0);
  const tail = lines.slice(-20).join(" | ");
  return tail.length > maxChars
    ? "..." + tail.slice(tail.length - maxChars) : tail;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// exitCode is set before stderr drains; refusing on exit alone
// races the pipe and drops the very reason Chrome printed.
// Wait for close (stdio drained), capped so an already-closed
// child cannot stall the refusal.
async function drainStderr(child) {
  if (child.stderr && child.stderr.readableEnded) return;
  await Promise.race([
    new Promise((r) => child.once("close", r)), sleep(500)]);
}

// A chrome killed by a signal (the CI OOM killer's SIGKILL is
// the live shape) leaves exitCode null and sets only
// signalCode; checking exitCode alone made every loop below
// blind to that death, so the gate waited out the whole
// timeoutMs and then blamed a missing port/target/verdict
// (red probe 2026-12-31: SIGKILL at 0.3s, refusal at the 8s
// deadline as "CDP port never appeared").
function childDeath(child) {
  if (child.exitCode !== null)
    return "chrome exited rc=" + child.exitCode;
  if (child.signalCode)
    return "chrome killed by signal " + child.signalCode;
  return null;
}

async function waitForPort(userDataDir, child, deadline, chromeErr) {
  const portFile = path.join(userDataDir, "DevToolsActivePort");
  let lastTorn = null;
  while (Date.now() < deadline) {
    const death = childDeath(child);
    if (death) {
      await drainStderr(child);
      refuse(death +
        " before CDP came up; chrome stderr tail: " +
        logTail(chromeErr()));
    }
    let content = null;
    try { content = fs.readFileSync(portFile, "utf8"); }
    catch { /* not written yet */ }
    if (content !== null && content.length > 0) {
      // Strict shape, not Number(): Number("70000") passed the
      // old safe-integer check, pageTarget's fetch then threw
      // on the out-of-range port every round, the throw was
      // swallowed as "CDP not answering", and a live chrome
      // waited out the whole timeoutMs before the gate blamed
      // a missing page target (red probe 2026-12-31: port
      // 70000, refusal at the 8s deadline). Number() also
      // accepts 0x/1e4/+123 spellings Chrome never writes.
      // A torn write is not safe to judge, though: Chrome's
      // file is port, newline, ws path, so a poll that catches
      // the write mid-flight reads a digit prefix of the real
      // port with no newline yet ("46" of 46177) -- a valid
      // in-range port, just the wrong one. Returning it sent
      // pageTarget to dial the prefix port until the deadline
      // and refuse "no page target on CDP port 46", never
      // re-reading the completed file (red probe 2027-01-01).
      // No newline means not written yet: keep waiting, and
      // name the torn content if the deadline passes on it.
      if (!content.includes("\n")) {
        lastTorn = content;
        await sleep(100);
        continue;
      }
      const [port] = content.split("\n");
      const n = /^[0-9]+$/.test(port) ? Number(port) : NaN;
      if (n >= 1 && n <= 65535) return n;
      refuse("chrome DevToolsActivePort has invalid port " +
        describeValue(port) +
        "; refusing to wait out the deadline on a port no " +
        "fetch can dial; chrome stderr tail: " +
        logTail(chromeErr()));
    }
    await sleep(100);
  }
  refuse("chrome CDP port never appeared in " + userDataDir +
    (lastTorn !== null
      ? "; DevToolsActivePort held only the unterminated " +
        describeValue(lastTorn)
      : "") +
    "; chrome stderr tail: " + logTail(chromeErr()));
}

// A page target is only dialable with a ws debugger URL
// on a loopback host. pageTarget used to accept any string,
// so a stale or wrong listener (or a target list caught
// mid-update) naming "" or an http: URL as
// webSocketDebuggerUrl made new WebSocket throw synchronously
// in cdpEvaluate: the gate refused at once with a bare
// "TypeError: Invalid URL", never tried a later good target
// in the same list, and never named the bad value (red probe
// 2027-01-01: empty url first, good target second, refusal at
// 181ms after one /json/list hit). Protocol alone was not
// enough either: real Chrome always names a loopback host,
// so a wrong listener listing a non-loopback host (0.0.0.0
// dials this machine on Linux, a LAN address dials some
// other service) had the gate dial it and take its
// BROWSER_OK as the verdict -- the redirect hole through
// another door (ci-chrome-ws-url-host). Loopback alone was
// still not enough: real Chrome serves the page websocket
// on the debugging port itself, so a wrong listener listing
// 127.0.0.1 on some other local service's port handed the
// gate that service's BROWSER_OK the same way (red probe
// 2027-01-01: list on the CDP port naming a ws service on a
// different port reached the verdict in 109ms). The ws port
// must equal the DevToolsActivePort port; a URL with no
// explicit port means the scheme default. Host and port
// were still not the whole shape: real Chrome never names
// userinfo or a fragment, a fragment makes the WebSocket
// constructor throw synchronously, and userinfo makes the
// gate present attacker-chosen credentials to whatever
// listens on the CDP port. A fragment entry passed every
// check above, so it was picked over a later good target,
// the constructor refusal read as transport, the refresh
// kept preferring the same undialable entry, and the gate
// refused at the deadline with the good target never
// dialed (red probe 2027-01-01: fragment first, good
// second, refusal at 3107ms, good hits 0). The scheme was
// still one step loose: wss: passed, but the debugging port
// is plain HTTP and real Chrome only ever names ws:, so a
// wss entry ahead of a good target made the gate open a TLS
// handshake against the plain port, read the failure as
// transport, keep preferring the same entry on every
// refresh, and refuse at the deadline with the good target
// never dialed (red probe 2027-01-01: wss first, good
// second, refusal at 3002ms, good hits 0). Only ws: is
// dialable. The path was still unchecked: real Chrome names
// a page target /devtools/page/<id> with no query, so a
// wrong listener listing a browser-target path or a
// query-carrying page path as a page target was picked over
// a later good target, failed as transport, kept being
// preferred on refresh, and refused at the deadline with
// the good target never dialed (red probe 2027-01-01:
// browser-path and query entries first, good third, refusal
// at 3000ms, good hits 0). Bad entries land in the same named
// lastBadWsUrl refusal, the named service is never dialed,
// and a later well-formed list still recovers the gate. A
// non-string value was still skipped unrecorded, so a list
// naming nothing else refused unnamed (red probe 2027-01-01:
// webSocketDebuggerUrl 12345); bad entries are now recorded
// whatever their type. The URL alone was still not the whole
// entry: real Chrome's target id is the /devtools/page/<id>
// suffix verbatim, so an entry naming one id and dialing
// another (or carrying a non-string id) is a shape real
// Chrome never sends, and on a real debugging port that
// path names no target -- picked ahead of a good target, it
// failed as transport, the refresh kept preferring it, and
// the gate refused at the deadline with the good target
// never dialed (red probe 2027-01-01: id real-id dialing
// /devtools/page/other first, good third, verdict taken
// from the mismatched entry, ci-chrome.test 141/144).
// dialableWsUrl therefore returns the path suffix, and a
// present id that does not equal it lands in the
// malformed-target refusal instead. An absent id is not
// judged: the URL already names the target, and nothing
// contradicts it.
function dialableWsUrl(v, port) {
  if (typeof v !== "string" || v.length === 0) return false;
  try {
    const u = new URL(v);
    if (u.protocol !== "ws:")
      return false;
    if (u.username !== "" || u.password !== "" ||
        u.hash !== "" || u.search !== "")
      return false;
    const m = u.pathname.match(/^\/devtools\/page\/([^/]+)$/);
    if (!m)
      return false;
    if (u.hostname !== "127.0.0.1" &&
        u.hostname !== "localhost" &&
        u.hostname !== "[::1]")
      return false;
    const wsPort = u.port === "" ? 80 : Number(u.port);
    return wsPort === port ? m[1] : false;
  } catch { return false; }
}

async function pageTarget(port, deadline, child, chromeErr,
    preferWsUrl = null, pageUrl = null) {
  let lastBadWsUrl = null;
  let hasBadWsUrl = false;
  let lastMalformedTarget = null;
  let hasMalformedTarget = false;
  let lastListCause = null;
  while (Date.now() < deadline) {
    const death = childDeath(child);
    if (death) {
      await drainStderr(child);
      refuse(death +
        " before a page target; chrome stderr tail: " +
        logTail(chromeErr()));
    }
    try {
      // Per-attempt cap, not just the deadline: a CDP port that
      // accepts the connection and then never answers (wedged
      // Chrome, a stale port file naming some other listener)
      // used to hang this await forever -- the deadline check
      // at the loop head never ran again, the gate produced no
      // harness-failure line, and only the workflow timeout
      // spoke (red probe 2026-12-31: timeoutMs=2000 still hung
      // past 8s). The signal also bounds res.json(), so a body
      // that stalls mid-stream aborts the same way. Aborting
      // one attempt is not a refusal: the loop rechecks the
      // child exit and the deadline, then retries, so a slow
      // but live CDP still gets its page target.
      const attemptMs = Math.max(1,
        Math.min(2000, deadline - Date.now()));
      // redirect manual, not fetch's follow default: real CDP
      // answers /json/list directly with 200 and never
      // redirects, so a 302 is a wrong listener handing the
      // gate to some other service -- whose target list was
      // then dialed as if the CDP port itself had named it
      // (red probe 2027-01-01: 302 to a second listener
      // carrying a good list reached the verdict in 1183ms).
      // Manual makes the 3xx land in the non-2xx branch
      // below, named as the last /json/list cause.
      const res = await fetch("http://127.0.0.1:" + port + "/json/list",
        { signal: AbortSignal.timeout(attemptMs),
          redirect: "manual" });
      // A wrong listener on the port (stale port file, some
      // other service) answers /json/list with an HTTP error,
      // a non-JSON body, or a JSON error object -- all of
      // which used to land in the catch below or the
      // non-array fall-through, indistinguishable from a CDP
      // still coming up, so the deadline refusal said only
      // "no page target" and CI could not tell a dead Chrome
      // from a port that was never CDP (red probe 2027-01-01:
      // 404 text and 200 object both refused unnamed; a 500
      // carrying an array body was even accepted as a target
      // list and dialed). Name the last such cause in the
      // refusal, and never take targets from a non-2xx reply.
      // A well-formed array clears the cause: the list is
      // settling, not wrong.
      // The content-type was still unjudged: real Chrome's
      // DevTools HTTP handler answers /json/list as
      // application/json (with a charset parameter), so a 200
      // carrying a JSON array body under text/html is a wrong
      // listener on the port -- yet its target list was dialed
      // as if CDP itself had named it (red probe 2027-01-01:
      // text/html bad list first, application/json good list
      // second, badHits=1 goodHits=0, ci-chrome.test
      // 159/162). Name it as the last cause like the non-2xx
      // reply, never take targets from it, and let a later
      // application/json reply recover the gate. The charset
      // parameter was still unjudged one step past the media
      // type: real Chrome's charset is utf-8 and the body
      // below is decoded as utf8 whatever the header claims,
      // so application/json; charset=iso-8859-1 is the same
      // wrong listener with a closer disguise -- its target
      // list was dialed as if CDP itself had named it (red
      // probe 2027-01-01: iso-8859-1 bad list first, utf-8
      // good list second, badHits=1 goodHits=0,
      // ci-chrome.test 162/165). A present charset other
      // than utf-8 is named as the last cause like the
      // media type, its body cancelled undialed, and a
      // later utf-8 reply still recovers the gate. An
      // absent charset is not judged; other parameters
      // after the semicolon are not judged. The
      // content-encoding was still unjudged past the
      // content-type: real Chrome's DevTools HTTP handler
      // answers /json/list unencoded, and fetch
      // transparently decompresses a gzip body while
      // keeping the header, so application/json under
      // content-encoding gzip is the same wrong listener
      // one header over -- its target list was dialed as
      // if CDP itself had named it (red probe 2027-01-01:
      // gzip bad list first, unencoded good list second,
      // badHits=1 goodHits=0, ci-chrome.test 165/168). A
      // present content-encoding other than identity is
      // named as the last cause like the charset, its
      // body cancelled undialed, and a later unencoded
      // reply still recovers the gate. An absent
      // content-encoding is not judged.
      const listEncoding =
        (res.headers.get("content-encoding") || "")
          .trim().toLowerCase();
      const listCtypeParts =
        (res.headers.get("content-type") || "").split(";");
      const listCtype =
        listCtypeParts[0].trim().toLowerCase();
      let listBadCharset = null;
      for (const param of listCtypeParts.slice(1)) {
        const m = param.trim()
          .match(/^charset\s*=\s*(.+)$/i);
        if (!m) continue;
        const charset = m[1].trim()
          .replace(/^"(.*)"$/, "$1").toLowerCase();
        if (charset !== "utf-8") {
          listBadCharset = charset;
          break;
        }
      }
      if (!res.ok) {
        lastListCause = "HTTP " + res.status;
        try { await res.body?.cancel(); } catch { /* named */ }
      } else if (listCtype !== "application/json") {
        lastListCause = "content-type " +
          (listCtype || "missing");
        try { await res.body?.cancel(); } catch { /* named */ }
      } else if (listBadCharset !== null) {
        lastListCause = "content-type charset " +
          listBadCharset.slice(0, 100);
        try { await res.body?.cancel(); } catch { /* named */ }
      } else if (listEncoding !== "" &&
          listEncoding !== "identity") {
        lastListCause = "content-encoding " +
          listEncoding.slice(0, 100);
        try { await res.body?.cancel(); } catch { /* named */ }
      } else {
        let targets = null;
        try {
          // Capped streaming read, not res.json(): the attempt
          // signal bounds time, not size, and a wrong listener
          // on loopback can pour hundreds of MB of valid JSON
          // inside 2s, all of it landing in memory before the
          // parse (red probe 2027-01-01: a 16MiB list body was
          // swallowed whole, RSS up 58.8MiB, good target at the
          // tail dialed as if nothing were wrong). A real
          // target list is a few KB; past the cap the reply is
          // a wrong listener, named and cancelled, and a later
          // well-formed poll still recovers the gate.
          const chunks = [];
          let total = 0;
          if (res.body) {
            const reader = res.body.getReader();
            for (;;) {
              const { done, value } = await reader.read();
              if (done) break;
              total += value.length;
              if (total > MAX_LIST_BODY_BYTES) {
                try { await reader.cancel(); }
                catch { /* named below */ }
                break;
              }
              chunks.push(value);
            }
          }
          if (total > MAX_LIST_BODY_BYTES) {
            lastListCause = "oversized body over " +
              MAX_LIST_BODY_BYTES + " bytes";
          } else {
            targets = JSON.parse(
              Buffer.concat(chunks).toString("utf8"));
          }
        } catch (e) {
          // A body that stalls past the attempt cap aborts
          // here too; that is a stall, not a wrong listener,
          // so it keeps the outer catch's unnamed retry.
          if (e && (e.name === "TimeoutError" ||
              e.name === "AbortError")) throw e;
          lastListCause = "non-JSON body";
        }
        if (Array.isArray(targets)) {
          lastListCause = null;
          let firstDialable = null;
          let probeDialable = null;
          let preferDialable = null;
          for (const t of targets) {
            // An entry that is not a target object at all
            // (null, a bare number or string, an object
            // whose type is not a string) used to be skipped
            // unrecorded, so a list naming nothing else
            // refused as a bare "no page target" and CI could
            // not tell a wrong listener from a page still
            // coming up (red probe 2027-01-01: entries null,
            // 12345, "page", {type: 777}, refusal unnamed).
            // Real Chrome entries are objects carrying a type
            // string; other types (browser, worker) are
            // legitimate and stay unnamed. Record the
            // malformed shape with its value, like the bad
            // webSocketDebuggerUrl entries below.
            if (!t || typeof t !== "object" ||
                Array.isArray(t) ||
                typeof t.type !== "string") {
              lastMalformedTarget = t;
              hasMalformedTarget = true;
              continue;
            }
            if (t.type !== "page") continue;
            const wsTargetId =
              dialableWsUrl(t.webSocketDebuggerUrl, port);
            // A present id contradicting the ws path suffix
            // is a malformed entry, not a dialable target
            // (see dialableWsUrl above): record it like the
            // other malformed shapes and keep looking.
            if (wsTargetId && "id" in t && t.id !== wsTargetId) {
              lastMalformedTarget = t;
              hasMalformedTarget = true;
              continue;
            }
            // The url field is the same shape one field
            // over: real Chrome always reports the page
            // url as a string, so a present non-string url
            // (a number, null) is a shape real Chrome
            // never sends, yet it was judged by the ws url
            // alone -- picked ahead of a good target while
            // the probe page was not yet listed, it handed
            // the gate that entry's log as the verdict,
            // good target never dialed (red probe
            // 2027-01-01: url 12345 first, good third,
            // verdict taken from the bad entry,
            // ci-chrome.test 144/147). Record it as
            // malformed and keep looking; an absent url
            // is not judged, like an absent id.
            if (wsTargetId && "url" in t &&
                typeof t.url !== "string") {
              lastMalformedTarget = t;
              hasMalformedTarget = true;
              continue;
            }
            // The title field is the same shape one field
            // over: real Chrome always reports the page
            // title as a string, so a present non-string
            // title (a number, null) is a shape real
            // Chrome never sends, yet it was judged by the
            // ws url alone -- picked ahead of a good
            // target while the probe page was not yet
            // listed, it handed the gate that entry's log
            // as the verdict, good target never dialed
            // (red probe 2027-01-01: title 12345 first,
            // good third, badHits=1 goodHits=0,
            // ci-chrome.test 147/150). Record it as
            // malformed and keep looking; an absent title
            // is not judged, like an absent url.
            if (wsTargetId && "title" in t &&
                typeof t.title !== "string") {
              lastMalformedTarget = t;
              hasMalformedTarget = true;
              continue;
            }
            // The description field is the same shape one
            // field over: real Chrome always reports the
            // page description as a string (often empty),
            // so a present non-string description (a
            // number, null) is a shape real Chrome never
            // sends, yet it was judged by the ws url
            // alone -- picked ahead of a good target while
            // the probe page was not yet listed, it handed
            // the gate that entry's log as the verdict,
            // good target never dialed (red probe
            // 2027-01-01: description 12345 first, good
            // third, badHits=1 goodHits=0, ci-chrome.test
            // 150/153). Record it as malformed and keep
            // looking; an absent description is not
            // judged, like an absent title.
            if (wsTargetId && "description" in t &&
                typeof t.description !== "string") {
              lastMalformedTarget = t;
              hasMalformedTarget = true;
              continue;
            }
            // The devtoolsFrontendUrl field is the same
            // shape one field over: real Chrome always
            // reports the page devtoolsFrontendUrl as a
            // string, so a present non-string
            // devtoolsFrontendUrl (a number, null) is a
            // shape real Chrome never sends, yet it was
            // judged by the ws url alone -- picked ahead
            // of a good target while the probe page was
            // not yet listed, it handed the gate that
            // entry's log as the verdict, good target
            // never dialed (red probe 2027-01-01:
            // devtoolsFrontendUrl 12345 first, good third,
            // badHits=1 goodHits=0, ci-chrome.test
            // 153/156). Record it as malformed and keep
            // looking; an absent devtoolsFrontendUrl is
            // not judged, like an absent description.
            if (wsTargetId && "devtoolsFrontendUrl" in t &&
                typeof t.devtoolsFrontendUrl !== "string") {
              lastMalformedTarget = t;
              hasMalformedTarget = true;
              continue;
            }
            // The faviconUrl field is the same shape one
            // field over, and the last of the fields real
            // Chrome's /json/list page entries carry: it
            // reports the page faviconUrl as a string when
            // it reports it at all, so a present non-string
            // faviconUrl (a number, null) is a shape real
            // Chrome never sends, yet it was judged by the
            // ws url alone -- picked ahead of a good target
            // while the probe page was not yet listed, it
            // handed the gate that entry's log as the
            // verdict, good target never dialed (red probe
            // 2027-01-01: faviconUrl 12345 first, good
            // third, badHits=1 goodHits=0, ci-chrome.test
            // 156/159). Record it as malformed and keep
            // looking; an absent faviconUrl is not judged,
            // like an absent devtoolsFrontendUrl.
            if (wsTargetId && "faviconUrl" in t &&
                typeof t.faviconUrl !== "string") {
              lastMalformedTarget = t;
              hasMalformedTarget = true;
              continue;
            }
            if (wsTargetId) {
              // The launched probe page wins over an earlier
              // other page: taking the first dialable page
              // whatever it was let a list naming some other
              // page first (a restored tab, a wrong
              // listener's list) hand the gate that page's
              // log as the verdict (red probe 2027-01-01:
              // wrong page first, probe page second, verdict
              // BROWSER_FAIL from the wrong page). Compared
              // normalized, since Chrome reports the URL it
              // navigated to. No exact match is not a
              // refusal -- a redirect or a page still
              // navigating reports another url -- so the
              // first dialable page stays the fallback.
              if (probeDialable === null && pageUrl !== null &&
                  typeof t.url === "string") {
                try {
                  if (new URL(t.url).href === pageUrl)
                    probeDialable = t;
                } catch { /* unparseable url: not the probe */ }
              }
              // On a refresh the current target wins while it
              // is still listed: a transport failure can be a
              // busy page main thread, and switching to some
              // other listed page (a blank tab answers evaluate
              // with an empty log, no transport error) would
              // strand the gate polling the wrong page. Only
              // a current target gone from the list is dead.
              // But the current target is only the fallback the
              // gate settled for: when the first list named
              // some other page alone (the probe page still
              // navigating, not yet listed) and a refresh list
              // finally names the probe page too, returning
              // the current target on sight kept polling the
              // wrong page and took its log as the verdict,
              // probe page never dialed (red probe
              // 2027-01-01: wrong page first alone, transport
              // failure, refresh naming both, BROWSER_FAIL
              // from the wrong page at 662ms, probe hits 0).
              // So record it and keep scanning: the probe page
              // outranks it, it outranks any other page.
              if (t.webSocketDebuggerUrl === preferWsUrl)
                preferDialable = t;
              if (firstDialable === null) firstDialable = t;
              continue;
            }
            // Skip the bad entry, keep looking in this list
            // and in later polls: the list may still settle.
            // Record it whatever its type: a non-string value
            // (a number, null, missing) used to be skipped
            // unrecorded, so a list naming nothing else
            // refused as a bare "no page target" with the
            // wrong listener never named (red probe
            // 2027-01-01: webSocketDebuggerUrl 12345, refusal
            // unnamed). hasBadWsUrl carries the null/missing
            // shapes the value alone cannot distinguish from
            // no bad entry seen.
            lastBadWsUrl = t.webSocketDebuggerUrl;
            hasBadWsUrl = true;
          }
          if (probeDialable !== null) return probeDialable;
          if (preferDialable !== null) return preferDialable;
          if (firstDialable !== null) return firstDialable;
        } else if (targets !== null) {
          lastListCause = "non-array JSON " +
            describeValue(targets);
        }
      }
    } catch { /* CDP not answering yet */ }
    await sleep(100);
  }
  refuse("no page target on CDP port " + port +
    (lastListCause !== null
      ? "; last /json/list reply was " + lastListCause
      : "") +
    (hasBadWsUrl
      ? "; last page target had invalid " +
        "webSocketDebuggerUrl " + describeValue(lastBadWsUrl)
      : "") +
    (hasMalformedTarget
      ? "; last /json/list reply carried a malformed " +
        "target entry " + describeValue(lastMalformedTarget)
      : "") +
    "; chrome stderr tail: " + logTail(chromeErr()));
}

// One evaluate attempt. Transport failures (timeout, websocket
// error/close) are tagged cdpTransport so the caller can retry
// them until the deadline; a well-formed page-side throw is
// definitive and carries no tag.
function cdpEvaluate(wsUrl, expression, timeoutMs) {
  return new Promise((resolve, reject) => {
    let settled = false;
    const done = (fn, v) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      fn(v);
    };
    const transport = (message) =>
      done(reject, Object.assign(new Error(message),
        { cdpTransport: true }));
    const timer = setTimeout(() => {
      // Settle before closing: close() fires onerror/onclose,
      // which must not overwrite the timeout as the reason.
      transport("CDP evaluate timed out after " + timeoutMs + "ms");
      try { ws && ws.close(); } catch { /* verdict stands */ }
    }, timeoutMs);
    // Construction can still throw synchronously (a URL shape
    // pageTarget accepted but this runtime rejects); that is a
    // transport failure to retry by name, not a bare TypeError
    // refusing the whole gate on the first attempt.
    let ws = null;
    try { ws = new WebSocket(wsUrl); }
    catch {
      transport("CDP websocket constructor refused " +
        describeValue(wsUrl));
      return;
    }
    ws.onopen = () => {
      try {
        ws.send(JSON.stringify({ id: 1,
          method: "Runtime.evaluate",
          params: { expression, returnByValue: true } }));
      } catch { transport("CDP websocket send failed"); }
    };
    ws.onmessage = (ev) => {
      // CDP frames are JSON text, always. An unparseable frame
      // (or a binary one, whose data is a Blob) is a wrong or
      // wedged listener, not a reply still in flight: it used
      // to return silently, so the attempt burned its whole
      // 2s cap, every retry met the same frame, and the gate
      // finally refused as "CDP evaluate timed out" with the
      // real cause never named (red probe 2027-01-01: one
      // connection in a 2000ms gate, recovery after a bad
      // frame took 2613ms). Name it as transport, retry on a
      // fresh connection like the other bad-frame shapes.
      // An oversized frame is a wrong or wedged listener,
      // not a page log: main.mjs caps the log at 2000 lines
      // of 2000 chars, so a real evaluate reply is a few MB
      // at the very most, yet a frame of any size used to be
      // parsed and judged whole -- a second full copy in
      // memory on every retry, and the verdict itself taken
      // from the oversized frame (red probe 2027-01-01: a
      // 17MiB frame carrying BROWSER_OK accepted on one
      // connection). The /json/list body is capped for the
      // same reason; past the cap here the frame is named
      // as transport before the parse and retried on a
      // fresh connection like the other bad-frame shapes.
      if (typeof ev.data === "string" &&
          ev.data.length > MAX_FRAME_CHARS) {
        transport("CDP evaluate got an oversized frame: " +
          ev.data.length + " chars, cap " + MAX_FRAME_CHARS);
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      let msg;
      try {
        if (typeof ev.data !== "string") throw new Error("binary");
        msg = JSON.parse(ev.data);
      } catch {
        transport("CDP evaluate got an unparseable frame: " +
          (typeof ev.data === "string"
            ? describeValue(ev.data)
            : typeof ev.data));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      // A frame that parses but is not an object (JSON null is
      // the live shape from a stale or wrong listener) used to
      // throw on msg.id inside this handler, crashing the
      // process with exit 1 -- which reads as BROWSER_FAIL, not
      // harness failure (red probe 2026-12-31: one null frame,
      // bare TypeError, no refusal line). It is a transport
      // failure like a stall: name it, let the caller retry
      // until the deadline, and keep the cause for the refusal.
      // An array slipped past that check -- typeof [] is
      // "object" and its id is undefined, so it read as an
      // event shape and was ignored: the attempt burned its
      // whole 2s cap, recovery took 2612ms, and a listener
      // that always answers an array refused as a bare
      // evaluate timeout (red probe 2027-01-01). An array is
      // not a reply object either.
      if (!msg || typeof msg !== "object" ||
          Array.isArray(msg)) {
        transport("CDP evaluate got a non-object frame: " +
          describeValue(msg));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      // A reply carrying some other id is not this request's
      // reply, and no other request is ever in flight on this
      // connection: it is a wrong or wedged listener answering
      // a question nobody asked. It used to return silently,
      // so the attempt burned its whole 2s cap, a good reply
      // on the next connection arrived only after 2589ms, and
      // a listener that always answers the wrong id refused
      // as a bare "CDP evaluate timed out" with the cause
      // never named (red probe 2027-01-01: id 2 first, id 1
      // second). Name it as transport and retry on a fresh
      // connection, like the other bad-frame shapes. A frame
      // with no id at all is an event shape, not a reply --
      // but only when it carries a method string, the one
      // id-less shape real Chrome sends. A frame with
      // neither (an empty object, a non-string method, a
      // bare params object) used to be ignored exactly like
      // an event: the attempt burned its whole 2s cap, a
      // good reply on the next connection arrived only
      // after 2613ms, and a listener that always answers
      // id-less refused as a bare evaluate timeout with the
      // cause never named (red probe 2027-01-01). Name it
      // as transport and retry on a fresh connection; a
      // real event is still ignored, the reply may follow.
      if (msg.id !== undefined && msg.id !== 1) {
        transport("CDP evaluate got a reply for id " +
          describeValue(msg.id) + ", not the request id 1");
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      if (msg.id !== 1) {
        if (typeof msg.method === "string" &&
            msg.method.length > 0) {
          // An event carrying reply fields is the mirror
          // contradiction: result and error name a reply,
          // which carries an id, but a frame with method
          // plus either (even a falsy result) used to be
          // ignored exactly like a real event, so the
          // attempt burned its whole 2s cap and a listener
          // that always answers that shape refused as a
          // bare evaluate timeout (red probe 2027-01-01:
          // method plus result, conns=1 in a 2000ms gate).
          // Real Chrome events carry method and params
          // only, never result or error, so presence is
          // judged here like event fields on a reply; a
          // real event stays ignored, the reply may follow.
          if ("result" in msg || "error" in msg) {
            transport("CDP evaluate event carried reply " +
              "fields: " + describeValue(msg));
            try { ws.close(); } catch { /* verdict stands */ }
            return;
          }
          // The params field itself can be malformed: an
          // event whose params is not an object (null, a
          // bare string, an array) used to be ignored
          // exactly like a real event, so the attempt
          // burned its whole 2s cap and a listener that
          // always answers that shape refused as a bare
          // evaluate timeout (red probe 2027-01-01:
          // params null, conns=1 in a 2000ms gate). CDP
          // event params is an object when present at
          // all, so a present non-object is judged here;
          // a real event, params object or no params,
          // stays ignored and the reply may follow.
          if ("params" in msg &&
              (!msg.params ||
               typeof msg.params !== "object" ||
               Array.isArray(msg.params))) {
            transport("CDP evaluate event carried " +
              "malformed params: " + describeValue(msg));
            try { ws.close(); } catch { /* verdict stands */ }
            return;
          }
          return;
        }
        transport("CDP evaluate got a frame with neither " +
          "a reply id nor an event method: " +
          describeValue(msg));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      // The mirror shape: a reply carrying event fields.
      // method and params name an event, which carries no
      // id; a frame with id 1 plus either (even a falsy
      // method) beside a good result used to be judged by
      // id and result alone and take the verdict from a
      // self-contradictory frame (red probe 2027-01-01:
      // method beside a string result carrying the
      // verdict, accepted on one connection). Real Chrome
      // replies carry id plus result or error, never
      // method or params, so presence is judged here like
      // the falsy error fields below; a real id-less event
      // above stays ignored and the reply may follow it.
      if ("method" in msg || "params" in msg) {
        transport("CDP evaluate reply carried event fields: " +
          describeValue(msg));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      // The same contradiction in the session field: this
      // gate dials the page target directly and never
      // attaches a flattened session, so a reply carrying
      // a sessionId (even a falsy one) names another
      // session's traffic, yet it used to be judged by id
      // and result alone and take the verdict (red probe
      // 2027-01-01: sessionId beside a string result
      // carrying the verdict, accepted on one connection).
      // Real Chrome replies on this connection carry id
      // plus result or error, never a sessionId, so
      // presence is judged here like the event fields
      // above; an id-less event carrying one stays ignored.
      if ("sessionId" in msg) {
        transport("CDP evaluate reply carried a sessionId: " +
          describeValue(msg));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      // A CDP protocol error frame (id plus error, no result --
      // "Inspected target navigated or closed" while the page
      // is still navigating is the live shape) used to fall
      // through to the definitive branch below as "page
      // evaluate returned undefined": the gate refused at once,
      // dropped the error code/message, and never retried a
      // race that clears on the next attempt (red probe
      // 2027-01-01: error frame first, good reply second,
      // refusal at 648ms after one connection). It is a
      // transport failure like a stall: name it, retry until
      // the deadline, keep the cause for the refusal.
      // Presence, not truthiness: a frame carrying error
      // with a falsy value (null, false) beside a good
      // result used to sail past this check and take the
      // verdict from a self-contradictory frame (red probe
      // 2027-01-01: error null beside a string result
      // carrying the verdict, accepted on one connection).
      // Real Chrome omits error on success -- it replaces
      // result -- so a present error is judged whatever
      // its value.
      if ("error" in msg) {
        // The error value itself can be malformed: a wrong
        // listener answering a bare string (or an array, or
        // an object with no message) used to report
        // "protocol error undefined: undefined" -- the retry
        // happened but the cause it sent was dropped, so CI
        // could not tell what refused the evaluate (red
        // probe 2027-01-01: error "target went away" refused
        // unnamed). Real Chrome's error is an object carrying
        // a numeric code and a message string; anything else
        // is named malformed with the value carried.
        const err = msg.error;
        if (!err || typeof err !== "object" ||
            Array.isArray(err) ||
            typeof err.code !== "number" ||
            typeof err.message !== "string" ||
            err.message.length === 0)
          transport("CDP evaluate malformed protocol error: " +
            describeValue(err));
        else
          transport("CDP evaluate protocol error " +
            describeValue(err.code) + ": " +
            describeValue(err.message));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      // A reply with neither error nor a result object is
      // not a CDP reply at all -- real Chrome always carries
      // one or the other -- so it is a wrong or wedged
      // listener, not the page answering. It used to fall
      // through to the definitive branch as "page evaluate
      // returned undefined": the gate refused at once and a
      // good reply on the next connection was never tried
      // (red probe 2027-01-01: result-less frame first, good
      // reply second, refusal at 61ms after one connection).
      // Name it as transport and retry like the other
      // bad-frame shapes. A result object whose inner result
      // is missing is the same shape one level down.
      // exceptionDetails does not exempt the inner result:
      // a well-formed exceptionDetails with no inner result
      // object beside it (missing, null, an array, a bare
      // string) still took the definitive branch below as
      // "page evaluate threw", so the gate refused at once
      // and a good reply on the next connection was never
      // tried (red probe 2027-01-01: exceptionDetails with
      // text alone first, good reply second, refusal after
      // one connection). Real Chrome's exception reply
      // always carries the inner result object too. The
      // malformed-exceptionDetails check runs first so that
      // shape keeps its own name; an array inner result
      // without exceptionDetails keeps the non-string name
      // below, so the array is only a no-result shape when
      // exceptionDetails would otherwise make it definitive.
      const result = msg.result && msg.result.result;
      // Presence, not truthiness, same as error above: a
      // falsy exceptionDetails (null, the empty string)
      // beside a good string result used to sail past
      // every check below and take the verdict (red probe
      // 2027-01-01). Real Chrome omits exceptionDetails
      // unless the evaluate threw, so a present one is
      // judged whatever its value.
      const hasExc = !!(msg.result &&
        typeof msg.result === "object" &&
        "exceptionDetails" in msg.result);
      const exc = hasExc
        ? msg.result.exceptionDetails : undefined;
      // Any truthy exceptionDetails used to take the
      // definitive branch below as "page evaluate threw:
      // undefined", so a wrong or wedged listener answering
      // an empty object (or a bare string) refused the gate
      // at once and a good reply on the next connection was
      // never tried (red probe 2027-01-01:
      // exceptionDetails {} first, good reply second,
      // refusal at 108ms after one connection). Real
      // Chrome's exceptionDetails is an object carrying a
      // text string; anything else is a bad frame, named
      // as transport and retried like the other shapes. A
      // well-formed one, with its inner result, stays
      // definitive.
      if (hasExc && (!exc || typeof exc !== "object" ||
          Array.isArray(exc) ||
          typeof exc.text !== "string" ||
          exc.text.length === 0)) {
        transport("CDP evaluate reply carried malformed " +
          "exceptionDetails: " + describeValue(exc));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      if (!msg.result || typeof msg.result !== "object" ||
          !result || typeof result !== "object" ||
          (hasExc && Array.isArray(result))) {
        transport("CDP evaluate reply carried no result: " +
          describeValue(msg.result));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      // exceptionDetails beside an inner result that is not
      // the error object is the same contradiction one field
      // over: a string result (even one carrying the
      // verdict), a type undefined or number result, still
      // took the definitive branch below as "page evaluate
      // threw", so the gate refused at once and a good reply
      // on the next connection was never tried (red probe
      // 2027-01-01: exceptionDetails with text beside a
      // string result first, good reply second, refusal
      // after one connection). Real Chrome's exception reply
      // always carries an inner result of type object; only
      // that pair stays definitive, anything else is named
      // as transport and retried like the other shapes.
      if (hasExc && result.type !== "object") {
        transport("CDP evaluate reply carried " +
          "exceptionDetails with a non-object result: " +
          describeValue(result));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      // A string result carrying an objectId is the same
      // contradiction inside the RemoteObject: objectId
      // names a heap object, which a string primitive never
      // is, yet a frame claiming both beside a
      // verdict-carrying value used to be judged by type
      // and value alone and take the verdict (red probe
      // 2027-01-01: string result with objectId "obj-1",
      // null and "" shapes, accepted on one connection).
      // Real Chrome's RemoteObject for a string carries
      // type and value only, so presence is judged here
      // like the sessionId on the reply; an exception
      // reply whose inner result is type object with an
      // objectId stays definitive below.
      if (result.type === "string" && "objectId" in result) {
        transport("CDP evaluate reply carried a string " +
          "result with an objectId: " +
          describeValue(result));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      // A string result carrying a subtype is the same
      // contradiction one field over: subtype refines an
      // object type (error, array, null, ...), which a
      // string primitive never is, yet a frame claiming
      // both beside a verdict-carrying value used to be
      // judged by type and value alone and take the
      // verdict (red probe 2027-01-01: string result with
      // subtype "error", null and "" shapes, accepted on
      // one connection, ci-chrome.test 172/174). Real
      // Chrome's RemoteObject for a string carries type
      // and value only, so presence is judged here like
      // the objectId above; an exception reply whose
      // inner result is type object with subtype "error"
      // stays definitive below.
      if (result.type === "string" && "subtype" in result) {
        transport("CDP evaluate reply carried a string " +
          "result with a subtype: " +
          describeValue(result));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      // A string result carrying a className is the same
      // contradiction one field over: className names the
      // object class (constructor) and is specified for
      // object type values only, which a string primitive
      // never is, yet a frame claiming both beside a
      // verdict-carrying value used to be judged by type
      // and value alone and take the verdict (red probe
      // 2027-01-01: string result with className "String",
      // null and "" shapes, accepted on one connection,
      // ci-chrome.test 175/177). Real Chrome's RemoteObject
      // for a string carries type and value only, so
      // presence is judged here like the subtype above; an
      // exception reply whose inner result is type object
      // with className "Error" stays definitive below.
      if (result.type === "string" && "className" in result) {
        transport("CDP evaluate reply carried a string " +
          "result with a className: " +
          describeValue(result));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      if (hasExc)
        done(reject, new Error("page evaluate threw: " +
          describeValue(msg.result.exceptionDetails.text)));
      // The expression always returns a string
      // (textContent ?? ''), so a reply whose inner result
      // is not a string result -- type "undefined", an
      // array, a string value under another type -- is not
      // the page answering. It used to take the definitive
      // branch as "page evaluate returned undefined": the
      // gate refused at once and a good reply on the next
      // connection was never tried (red probe 2027-01-01:
      // type undefined first, good reply second, refusal
      // after one connection). Name it as transport and
      // retry like the other bad-frame shapes.
      else if (Array.isArray(result) ||
               result.type !== "string" ||
               typeof result.value !== "string") {
        transport("CDP evaluate reply carried a non-string " +
          "result: " + describeValue(result));
        try { ws.close(); } catch { /* verdict stands */ }
        return;
      }
      else
        done(resolve, result.value);
      try { ws.close(); } catch { /* verdict stands */ }
    };
    ws.onerror = () => transport("CDP websocket error");
    // A clean close with no reply fires neither onmessage nor
    // onerror; without this the attempt rides out its timer.
    ws.onclose = () =>
      transport("CDP websocket closed before a reply");
  });
}

export async function runChromeGate({ url, chrome, timeoutMs }) {
  const deadline = Date.now() + timeoutMs;
  const userDataDir = fs.mkdtempSync(
    path.join(os.tmpdir(), "ci-chrome-"));
  // detached puts Chrome in its own process group so the
  // finally below can kill the whole tree: Chrome's zygote and
  // renderer children outlive a SIGKILL aimed only at the main
  // process, orphaned but still holding the stderr pipe and
  // the user-data-dir (red probe 2027-01-01: fake chrome
  // spawned a sleep child and exited rc=3; the gate refused
  // correctly and the grandchild was still alive afterwards,
  // its grip on the pipe also forcing drainStderr to burn its
  // whole 500ms cap). Orphans left on a CI runner keep the
  // pipe open past the gate and can drag later steps.
  const child = spawn(chrome, [
    "--headless=new", "--no-sandbox", "--disable-gpu",
    "--disable-dev-shm-usage", "--no-first-run",
    "--remote-debugging-port=0",
    "--user-data-dir=" + userDataDir, url,
  ], { stdio: ["ignore", "ignore", "pipe"], detached: true });
  let chromeErr = "";
  child.stderr.on("data", (d) => {
    // Rolling tail: stopping at the cap would keep the first
    // 4000 chars and drop the final reason Chrome printed.
    chromeErr = (chromeErr + String(d)).slice(-4000);
  });
  const spawnError = new Promise((_, reject) =>
    child.once("error", (e) => reject(Object.assign(
      new Error("ci-chrome: cannot launch " +
        describeValue(chrome) + ": " + e.message),
      { code: "SA_BROWSER_CI_CHROME" }))));
  try {
    const port = await Promise.race([
      waitForPort(userDataDir, child, deadline, () => chromeErr),
      spawnError]);
    let probeHref = null;
    try { probeHref = new URL(url).href; } catch { /* no match */ }
    let page = await pageTarget(port, deadline, child,
      () => chromeErr, null, probeHref);
    let lastLog = "";
    let lastTransportError = "";
    let lastRefreshError = "";
    while (Date.now() < deadline) {
      const death = childDeath(child);
      if (death) {
        await drainStderr(child);
        refuse(death +
          " before a verdict; page log tail: " + logTail(lastLog) +
          "; chrome stderr tail: " + logTail(chromeErr));
      }
      let attemptMs = 2000;
      try {
        // Per-attempt cap, same shape as pageTarget: one
        // evaluate used to get the whole remaining deadline
        // (plus a 1000ms floor past it), so a websocket that
        // accepts and never answers hid a chrome exit for the
        // full timeout and then rejected raw, with no code and
        // no tails (red probe 2026-12-31: exit at 0.3s unseen
        // past 20s at timeoutMs=30000). Capping the attempt
        // lets the loop recheck exit and deadline; a page main
        // thread busy compiling just answers a later attempt.
        attemptMs = Math.max(1,
          Math.min(2000, deadline - Date.now()));
        lastLog = await cdpEvaluate(page.webSocketDebuggerUrl,
          "document.getElementById('log')?.textContent ?? ''",
          attemptMs);
        lastTransportError = "";
        lastRefreshError = "";
      } catch (e) {
        if (!e || !e.cdpTransport)
          refuse(String(e && e.message || e) +
            "; page log tail: " + logTail(lastLog) +
            "; chrome stderr tail: " + logTail(chromeErr));
        // A timeout on an attempt the deadline truncated
        // below the normal cap is not evidence about the
        // cause: the final attempt can get 1ms, time out
        // before any frame could arrive, and overwrite the
        // named cause every full attempt reported, so the
        // refusal blamed a 1ms timeout instead of the bad
        // frame (observed 2027-01-01 under load: error,
        // wrong-id and result-less frames all refused as
        // "timed out after 1ms"). Keep the named cause; a
        // truncated timeout only stands when nothing fuller
        // preceded it.
        if (!(attemptMs < 2000 && lastTransportError &&
              /timed out/.test(e.message)))
          lastTransportError = e.message;
        // The page target can die under the gate (closed or
        // replaced while navigating): Chrome then lists a new
        // page target, but the gate used to retry the dead
        // webSocketDebuggerUrl until the deadline and refuse
        // as a bare evaluate error, never re-reading the list
        // (red probe 2027-01-01: dead target first, live one
        // listed from 800ms, refusal at the 6000ms deadline
        // after exactly one /json/list hit). Re-discover on
        // transport failure, briefly: the current target is
        // kept while still listed (pageTarget preferWsUrl),
        // a list with no page yet is not a refusal -- keep
        // the old target and let the loop recheck death and
        // deadline -- and the refresh cause rides the final
        // refusal so an empty list is named, not silent.
        if (Date.now() < deadline) {
          try {
            page = await pageTarget(port,
              Math.min(deadline, Date.now() + 600), child,
              () => chromeErr, page.webSocketDebuggerUrl,
              probeHref);
            lastRefreshError = "";
          } catch (re) {
            lastRefreshError = String(re && re.message || re)
              .replace(/^ci-chrome: /, "")
              .split("; chrome stderr tail:")[0];
          }
        }
      }
      const verdict = verdictFromLog(lastLog);
      if (verdict) return { ...verdict, log: lastLog };
      await sleep(Math.max(0,
        Math.min(500, deadline - Date.now())));
    }
    refuse("no BROWSER_OK/BROWSER_FAIL within " + timeoutMs +
      "ms" + (lastTransportError
        ? "; last CDP evaluate error: " + lastTransportError
        : "") +
      (lastRefreshError
        ? "; last page-target refresh: " + lastRefreshError
        : "") +
      "; page log tail: " + logTail(lastLog) +
      "; chrome stderr tail: " + logTail(chromeErr));
  } finally {
    // Kill the group, not just the leader: the leader may
    // already be dead while its children still hold the pipe
    // and the profile dir, and the group id outlives it as
    // long as any member does. ESRCH (group already empty)
    // and a spawn that never got a pid both fall back to the
    // plain child kill.
    let groupKilled = false;
    if (typeof child.pid === "number") {
      try {
        process.kill(-child.pid, "SIGKILL");
        groupKilled = true;
      } catch { /* group already gone */ }
    }
    if (!groupKilled)
      try { child.kill("SIGKILL"); } catch { /* already gone */ }
    try {
      fs.rmSync(userDataDir, { recursive: true, force: true });
    } catch { /* temp dir cleanup never masks the verdict */ }
  }
}

const isMain = process.argv[1] &&
  fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);
if (isMain) {
  let args;
  try { args = parseChromeGateArgs(process.argv.slice(2)); }
  catch (e) { console.error(e.message); process.exit(2); }
  const t0 = Date.now();
  try {
    const verdict = await runChromeGate(args);
    console.log("[chrome] " + verdict.line + " wallMs=" +
      (Date.now() - t0));
    if (!verdict.ok)
      console.error("[chrome] page log tail: " +
        logTail(verdict.log));
    process.exit(verdict.ok ? 0 : 1);
  } catch (e) {
    console.error("[chrome] harness failure: " +
      String(e && e.message || e).replace(LINE_BREAKS_RE, " "));
    process.exit(2);
  }
}
