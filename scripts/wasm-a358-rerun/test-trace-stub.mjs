// Lightweight stub run of trace-version.mjs (no ococ.wasm, no build):
// fake glue/host exercise the failure modes fixed in
// wasm-trace-runner-audit. Usage: node test-trace-stub.mjs
import { execFileSync } from "child_process";
import fs from "fs";
import os from "os";
import path from "path";
import { fileURLToPath } from "url";

const here = path.dirname(fileURLToPath(import.meta.url));
let fails = 0;
const check = (name, cond) => {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails++;
};

function scenario(glueSrc, hostSrc) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "trace-stub-"));
  fs.writeFileSync(path.join(dir, "ococ.wasm"), Buffer.from([0, 97, 115, 109]));
  fs.writeFileSync(path.join(dir, "ococ.wasm.glue.mjs"), glueSrc);
  fs.writeFileSync(path.join(dir, "host.mjs"), hostSrc);
  const out = execFileSync("node",
    [path.join(here, "trace-version.mjs"), dir], { encoding: "utf8" });
  const line = out.split("\n").filter((l) => l.startsWith("[trace-summary] ")).pop();
  if (!line) throw new Error("no trace-summary in output:\n" + out);
  return JSON.parse(line.slice("[trace-summary] ".length));
}

// A: host lacks mprotect, mmap args/result are BigInt, one mmap throws
// (guest catches it), main returns BigInt 0n, writeOut gets bytes.
const a = scenario(`
export async function instantiateSaWasm(bytes, host) {
  host.mmap(0n, 4096n, 3);
  return { instance: { exports: {
    memory: new WebAssembly.Memory({ initial: 1 }),
    sa_heap_ptr: { value: 12345n },
    main: () => {
      try { host.mmap(0n, 999n, 3); } catch (e) { /* guest handles */ }
      return 0n;
    },
  } } };
}`, `
export function makeOcamlSaHost(getApi, opts) {
  opts.writeOut(new TextEncoder().encode("opencode v2.6.6\\n"));
  return { mmap: (addr, len, prot) => {
    if (len === 999n) throw new Error("stub mmap refused");
    return 4096n;
  } };
}`);
check("A missing mprotect hook reported", JSON.stringify(a.missing_hooks) === '["mprotect"]');
check("A BigInt exit_code normalized to 0", a.exit_code === 0);
check("A BigInt heap_ptr normalized", a.heap_ptr === 12345);
check("A byte writeOut decoded", a.guest_out.includes("opencode v2.6.6"));
check("A mmap error recorded, not lost",
  a.mmap_calls.length === 2 && a.mmap_calls[1].error === "stub mmap refused");
check("A BigInt mmap len normalized", a.mmap_calls[0].len === 4096);

// B: instantiate throws; summary must still be emitted with the error.
const b = scenario(`
export async function instantiateSaWasm() { throw new Error("boom-inst"); }`, `
export function makeOcamlSaHost() {
  return { mmap: () => 0, mprotect: () => 0 };
}`);
check("B instantiate error in summary", b.instantiate_error === "boom-inst");
check("B no guest ran", b.exit_code === null && b.instantiate_bytes === null);

console.log(`trace-stub: ${fails ? "FAIL" : "PASS"} (${8 - fails}/8)`);
process.exit(fails ? 1 : 0);
