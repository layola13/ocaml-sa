// Child-process streaming-compile peak probe for run-mem.mjs.
// Runs in its own process so the parent's maxrss stays clean:
// compiling streaming and then discarding in the parent, followed
// by the Buffer instantiate path, stacks two compilations into one
// maxrss and contaminates the peak comparison. Here maxrss covers
// Node startup + compileStreaming of the same file only (no
// whole-file Buffer resident), which is the streaming lower bound
// until the glue grows a Module branch for full streaming
// instantiate. Usage: node --expose-gc stream-probe.mjs FILE.wasm
import fs from "fs";
import { parseStreamProbeArgs, assertRegularFile, runStage, runStageSync, maxRssMiB, thrownMessage } from "./run-mem-lib.mjs";
let file;
try {
  ({ file } = parseStreamProbeArgs(process.argv.slice(2)));
  assertRegularFile(fs.statSync, file, "wasm file");
} catch (e) {
  console.error(thrownMessage(e));
  process.exit(2);
}
const t0 = Date.now();
// Stream/Response construction inside the stage too: a sync
// throw here used to escape as a bare stack exit 1, which the
// parent reads as a failed probe with no stage named.
let resp;
try {
  resp = runStageSync("compile-streaming", () => {
    const stream = fs.createReadStream(file);
    return new Response(stream, { headers: { "Content-Type": "application/wasm" } });
  });
} catch (e) {
  console.error(thrownMessage(e));
  process.exit(2);
}
// Compile failure names its stage and exits 2 (harness), so the
// parent can tell a broken probe from a measured one.
let mod = await runStage("compile-streaming",
  () => WebAssembly.compileStreaming(resp)).catch((e) => {
    console.error(thrownMessage(e));
    process.exit(2);
  });
const rss = () => (process.memoryUsage().rss / 1048576).toFixed(1);
// Accounting failures (unknown maxRSS units) are harness exit 2
// naming the stage, never a bare stack the parent reads as a
// measured probe.
try {
  runStageSync("account", () => {
    // Sample rss before the peak (as the release line already
    // does) so rss <= maxrss holds by construction for the
    // parent's peak-order check.
    const rssNow = rss();
    const peak = maxRssMiB(process.resourceUsage(), process.platform).toFixed(1);
    console.log(`[mem] stream compile ${Date.now() - t0}ms maxrss=${peak}MiB rss=${rssNow}MiB (child, isolated)`);
  });
  mod = null;
  if (global.gc) { global.gc(); global.gc(); }
  runStageSync("account", () => {
    console.log(`[mem] stream release rss=${rss()}MiB maxrss=${maxRssMiB(process.resourceUsage(), process.platform).toFixed(1)}MiB (child, isolated)`);
  });
} catch (e) {
  console.error(thrownMessage(e));
  process.exit(2);
}
