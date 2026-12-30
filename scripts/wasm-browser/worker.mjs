// Browser worker: owns the wasm instance and OPFS sync handles.
// No SAB (user ruling 2026-12-30): stdin bytes are pre-posted by the
// main thread and buffered here; an empty buffer reads as EOF.
// Glue entry shape pinned with xiaohuoche cluster115 (646edb76):
// instantiateSaWasm(bytes|WebAssembly.Module, host).
import { BrowserFs } from "./opfs-fs.mjs";
import { makeBrowserSleep } from "./sleep.mjs";
import { makeWorkerProtocol } from "./protocol.mjs";
import { glueEntry, hostEntry, capabilitiesOf, linearMiB, runMain,
  exitCodeFromError } from "./contract.mjs";

// All main-thread messages go through the protocol boundary
// (protocol.mjs): validated, one start per worker, violations throw
// SA_BROWSER_PROTOCOL and are posted as error, never silently
// ignored. It also owns the stdin queue and current winsize.
const proto = makeWorkerProtocol();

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
  let action;
  try { action = proto.handle(ev.data); }
  catch (e) {
    self.postMessage({ type: "error",
      message: String(e && e.stack || e), persisted: 0, flushError: null });
    return;
  }
  if (action.kind !== "start") return; // stdin/winsize buffered
  const start = action.start;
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
    self.postMessage({ type: "opfs-ok", probe, winsize: proto.winsize(),
      fsFiles: fs.files.size, fsDirs: fs.dirs.size });
    // Streaming compile: no whole-file Buffer residency (server peak
    // lesson). A 404 page fed to compileStreaming fails as a MIME
    // error that names neither URL nor status: check ok first.
    const resp = await fetch(start.wasmUrl);
    if (!resp.ok) throw new Error("wasm fetch failed: HTTP " +
      resp.status + " for " + start.wasmUrl);
    const module = await WebAssembly.compileStreaming(resp);
    // Glue/host shapes validated at the boundary (contract.mjs): a
    // missing export names the module instead of a bare TypeError.
    const glue = await import(start.glueUrl);
    const instantiate = glueEntry(glue, start.glueUrl);
    const makeOcamlSaHost = hostEntry(await import(start.hostUrl),
      start.hostUrl);
    let api = null;
    const host = makeOcamlSaHost(() => api, {
      argv: start.argv,
      env: { HOME: "/home/ococ" },
      writeOut: (s) => self.postMessage({ type: "stdout", s }),
      writeErr: (s) => self.postMessage({ type: "stderr", s }),
      readStdin: () => proto.readStdin(),
      unreadStdin: (b) => proto.unreadStdin(b),
      winsize: () => proto.winsize(),
      terminal: start.terminal,
      makeFs: (ctx) => fs.externs(ctx),
      // 10ms poll sleeps via glue syncDelay (cap 50ms); whole
      // second-class sleeps throw SA_SYNC_DELAY_CAP, never fake.
      sleepMs: makeBrowserSleep(glue),
    });
    // Capabilities third argument mirrors the server path; omitting
    // it left the browser guest with whatever the glue defaults to.
    api = await instantiate(module, host, capabilitiesOf(glue, start.glueUrl));
    const linear = () => linearMiB(api);
    const linearBeforeMiB = linear();
    self.postMessage({ type: "instantiated", linearMiB: linearBeforeMiB });
    // Entry point is instance.exports.main (server-proven shape);
    // the old api.main-or-0 silently skipped the guest and still
    // reported rc=0. A sys_exit throw may arrive glue-wrapped with
    // only the message tail left; contract.mjs parses both shapes.
    let rc;
    try { rc = runMain(api); }
    catch (e) {
      const code = exitCodeFromError(e);
      if (code === null) throw e;
      rc = code;
    }
    const persisted = await fs.flushAsync();
    proto.markDone(); // later stdin/winsize/start refuse loudly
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
    proto.markDone();
    self.postMessage({ type: "error",
      message: String(e && e.stack || e), persisted, flushError });
  }
};
