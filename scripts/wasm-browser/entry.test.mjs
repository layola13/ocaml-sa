// Browser entry wiring (wasm-browser-entry-wiring-static,
// 2026-12-30): index.html and worker.mjs are the only untested
// glue left -- a renamed export or a dropped installWorker dep
// would surface only in Chrome, and BROWSER_OK is still pending,
// so a fully green local suite could not see it.  This pins the
// wiring statically: every named import in the two entry files
// exists on the real target module, the deps object worker.mjs
// hands installWorker carries exactly the keys worker-run.mjs
// requires (DEP_FNS minus the scope-bound postMessage, plus
// proto), index.html supplies startProbe its three deps and a
// visible BROWSER_FAIL fallback, and every self-test count the
// README claims equals the count that test actually runs (the
// README had drifted: opfs-fs 63, gate 14/40, preload 95 against
// a real 193/43/193, with nothing to catch the next drift).
import fs from "fs";
import path from "path";
import { execFileSync } from "child_process";
import { fileURLToPath } from "url";

const here = path.dirname(fileURLToPath(import.meta.url));
let n = 0;
const ok = (cond, name) => { n++; if (!cond) throw new Error("FAIL " + name); };

const read = (f) => fs.readFileSync(path.join(here, f), "utf8");
const html = read("index.html");
const worker = read("worker.mjs");
const readme = read("README.md");

// Named imports of an entry source: [{names, from}].
function namedImports(src, label) {
  const out = [];
  const re = /import\s*\{([^}]*)\}\s*from\s*"\.\/([a-z0-9-]+\.mjs)"/g;
  let m;
  while ((m = re.exec(src)) !== null) {
    const names = m[1].split(",").map((s) => s.trim()).filter(Boolean);
    ok(names.length > 0, label + " import from " + m[2] + " names something");
    out.push({ names, from: m[2] });
  }
  ok(out.length > 0, label + " has named imports to pin");
  return out;
}

for (const [src, label] of [[html, "index.html"], [worker, "worker.mjs"]]) {
  for (const { names, from } of namedImports(src, label)) {
    const mod = await import("./" + from);
    for (const name of names)
      ok(name in mod && mod[name] !== undefined,
        label + " imports " + name + " and " + from + " exports it");
  }
}

// No default or namespace imports hiding unpinned surface, and no
// SAB creeping back into either entry (user ruling 2026-12-30).
for (const [src, label] of [[html, "index.html"], [worker, "worker.mjs"]]) {
  ok(!/import\s+[A-Za-z_$][\w$]*\s+from/.test(src),
    label + " has no default import");
  ok(!/import\s*\*/.test(src), label + " has no namespace import");
  ok(!src.includes("SharedArrayBuffer"),
    label + " does not use SharedArrayBuffer");
}

// worker.mjs deps keys == worker-run DEP_FNS - postMessage + proto,
// parsed from both sources so either side drifting goes red.
function stringList(src, label) {
  const names = [...src.matchAll(/"([A-Za-z]+)"/g)].map((m) => m[1]);
  ok(names.length > 0, label + " parsed a non-empty list");
  return names;
}
const depFnsSrc = read("worker-run.mjs")
  .match(/const DEP_FNS = \[([\s\S]*?)\];/);
ok(depFnsSrc, "worker-run.mjs declares DEP_FNS");
const depFns = stringList(depFnsSrc[1], "DEP_FNS");
const install = worker.match(/installWorker\(self,\s*\{([\s\S]*?)\}\);/);
ok(install, "worker.mjs calls installWorker(self, {...})");
const depKeys = [...install[1].matchAll(/^\s{2}([A-Za-z]+)[:,]/gm)]
  .map((m) => m[1]);
const wantKeys = depFns.filter((k) => k !== "postMessage").concat("proto");
ok(JSON.stringify([...depKeys].sort()) === JSON.stringify([...wantKeys].sort()),
  "worker.mjs deps keys exactly match DEP_FNS-postMessage+proto, got " +
  depKeys.join(","));
ok(/makeFs:\s*\(\)\s*=>\s*new BrowserFs\(\)/.test(worker),
  "worker.mjs makeFs constructs BrowserFs");
ok(/proto:\s*makeWorkerProtocol\(\)/.test(worker),
  "worker.mjs proto is a fresh makeWorkerProtocol()");

// index.html supplies startProbe exactly search/log/WorkerCtor,
// the log element it reads exists, and a startup failure still
// lands visibly as BROWSER_FAIL instead of a blank page.
const start = html.match(/startProbe\(\{([\s\S]*?)\}\);/);
ok(start, "index.html calls startProbe({...})");
const startKeys = [...start[1].matchAll(/^\s{4}([A-Za-z]+):/gm)]
  .map((m) => m[1]);
ok(JSON.stringify(startKeys) === JSON.stringify(["search", "log", "WorkerCtor"]),
  "index.html startProbe deps are search/log/WorkerCtor, got " +
  startKeys.join(","));
ok(html.includes('<pre id="log">'), "index.html has the log element");
ok(html.includes('getElementById("log")'),
  "index.html reads the log element by the same id");
ok(html.includes("BROWSER_FAIL refused:"),
  "index.html startup failure prints BROWSER_FAIL");
ok(html.includes('type="module"'), "index.html script is a module");

// README self-test counts: every claimed count equals the real
// N/N of running that test, and every test file is claimed.
const claims = [...readme.matchAll(
  /node scripts\/wasm-browser\/([a-z0-9-]+\.test\.mjs) \((\d+)\s*checks\)/g)];
ok(claims.length > 0, "README claims self-test counts");
const ran = new Map();
function realCount(file) {
  if (!ran.has(file)) {
    const out = execFileSync(process.execPath,
      [path.join(here, file)], { encoding: "utf8" });
    const m = [...out.matchAll(/(\d+)\/(\d+)/g)].pop();
    ok(m && m[1] === m[2], file + " reports a clean N/N, tail: " +
      out.trim().split("\n").pop());
    ran.set(file, Number(m[1]));
  }
  return ran.get(file);
}
for (const [, file, claimed] of claims)
  ok(Number(claimed) === realCount(file),
    "README count for " + file + " is " + claimed +
    ", real " + realCount(file));
const testFiles = fs.readdirSync(here)
  .filter((f) => f.endsWith(".test.mjs") && f !== "entry.test.mjs")
  .sort();
for (const f of testFiles)
  ok(claims.some((c) => c[1] === f), "README claims a count for " + f);

// Count pinned: this suite pins the other eleven counts via
// the README, but its own n/n summary let a deleted check
// shrink silently (red probe 2026-12-31: 85 -> 84, exit 0).
const EXPECTED_CHECKS = 85;
if (n !== EXPECTED_CHECKS)
  throw new Error("check count " + n + " != EXPECTED_CHECKS "
    + EXPECTED_CHECKS);
console.log("entry.test ok " + n + "/" + n);
