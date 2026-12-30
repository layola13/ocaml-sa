// Browser worker: owns the wasm instance and OPFS sync handles.
// No SAB (user ruling 2026-12-30): stdin bytes are pre-posted by the
// main thread and buffered here; an empty buffer reads as EOF.
// Glue entry shape pinned with xiaohuoche cluster115 (646edb76):
// instantiateSaWasm(bytes|WebAssembly.Module, host).
import { BrowserFs } from "./opfs-fs.mjs";
import { makeBrowserSleep } from "./sleep.mjs";

let stdinBuf = new Uint8Array(0);
let winsize = { cols: 80, rows: 24 };

function pushStdin(data) {
  const bytes = typeof data === "string"
    ? new TextEncoder().encode(data) : new Uint8Array(data);
  const next = new Uint8Array(stdinBuf.length + bytes.length);
  next.set(stdinBuf); next.set(bytes, stdinBuf.length);
  stdinBuf = next;
}

function readStdin() {
  const out = stdinBuf;
  stdinBuf = new Uint8Array(0);
  return out; // empty = EOF, exact for batch runs; see README limitation
}
function unreadStdin(bytes) { // guest read less than queued: put back
  const next = new Uint8Array(bytes.length + stdinBuf.length);
  next.set(bytes); next.set(stdinBuf, bytes.length);
  stdinBuf = next;
}

async function opfsRoot() {
  if (!navigator.storage || !navigator.storage.getDirectory) {
    throw new Error("OPFS unavailable in this browser; refusing in-memory HOME");
  }
  return navigator.storage.getDirectory();
}

// OPFS roundtrip probe: gate 2 of README.md.
async function opfsProbe(root) {
  const fh = await root.getFileHandle(".ococ-opfs-probe", { create: true });
  const ah = await fh.createSyncAccessHandle();
  const data = new TextEncoder().encode("opfs-ok");
  ah.truncate(0); ah.write(data, { at: 0 }); ah.flush(); ah.close();
  const ah2 = await fh.createSyncAccessHandle();
  const buf = new Uint8Array(ah2.getSize());
  ah2.read(buf, { at: 0 }); ah2.close();
  const got = new TextDecoder().decode(buf);
  if (got !== "opfs-ok") throw new Error("OPFS roundtrip mismatch: " + got);
  return got;
}

self.onmessage = async (ev) => {
  const msg = ev.data || {};
  if (msg.type === "stdin") { pushStdin(msg.data); return; }
  if (msg.type === "winsize") { winsize = msg.winsize; return; }
  if (msg.type !== "start") return;
  const { wasmUrl, argv } = msg;
  if (msg.winsize) winsize = msg.winsize;
  if (msg.stdin) pushStdin(msg.stdin);
  let fs = null;
  try {
    const root = await opfsRoot();
    const probe = await opfsProbe(root);
    // FS 23 layer: preload OPFS tree (async) so guest externs can be
    // synchronous; new files persist via flushAsync after main.
    fs = new BrowserFs();
    await fs.preloadOpfs(root);
    fs.persistQueue.push({ kind: "mkdir", path: "/home" },
      { kind: "mkdir", path: "/home/ococ" });
    self.postMessage({ type: "opfs-ok", probe, winsize,
      fsFiles: fs.files.size, fsDirs: fs.dirs.size });
    // Streaming compile: no whole-file Buffer residency (server peak lesson).
    const module = await WebAssembly.compileStreaming(fetch(wasmUrl));
    const glue = await import(msg.glueUrl);
    const { makeOcamlSaHost } = await import(msg.hostUrl);
    let api = null;
    const host = makeOcamlSaHost(() => api, {
      argv: argv || ["ococ", "--version"],
      env: { HOME: "/home/ococ" },
      writeOut: (s) => self.postMessage({ type: "stdout", s }),
      writeErr: (s) => self.postMessage({ type: "stderr", s }),
      readStdin, unreadStdin,
      winsize: () => winsize,
      terminal: !!msg.terminal,
      makeFs: (ctx) => fs.externs(ctx),
      // 10ms poll sleeps via glue syncDelay (cap 50ms); whole
      // second-class sleeps throw SA_SYNC_DELAY_CAP, never fake.
      sleepMs: makeBrowserSleep(glue),
    });
    api = await glue.instantiateSaWasm(module, host);
    const linear = () =>
      api.instance.exports.memory.buffer.byteLength / 1048576;
    const linearBeforeMiB = linear();
    self.postMessage({ type: "instantiated", linearMiB: linearBeforeMiB });
    let rc = 0;
    try { rc = api.main ? api.main() : 0; }
    catch (e) { if (e && e.exitCode !== undefined) rc = e.exitCode; else throw e; }
    const persisted = await fs.flushAsync();
    // linearMiB is read after main: memory grown during the run is
    // part of the account, not the pre-main snapshot.
    self.postMessage({ type: "exit", rc, linearMiB: linear(),
      linearBeforeMiB, persisted });
  } catch (e) {
    // Files created before the failure still persist: flush first,
    // then report. A flush failure is reported, never swallowed.
    let persisted = 0, flushError = null;
    if (fs) {
      try { persisted = await fs.flushAsync(); }
      catch (fe) { flushError = String(fe && fe.stack || fe); }
    }
    self.postMessage({ type: "error",
      message: String(e && e.stack || e), persisted, flushError });
  }
};
