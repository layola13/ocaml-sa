// Browser worker: owns the wasm instance and OPFS sync handles.
// Glue entry shape pinned with xiaohuoche cluster115 (646edb76):
// instantiateSaWasm(bytes|WebAssembly.Module, host).
import { assertCrossOriginIsolated, sabRequest, KIND_STDIN } from "./sab-bridge.mjs";

assertCrossOriginIsolated();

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
  const { sab, wasmUrl, argv } = ev.data;
  try {
    const root = await opfsRoot();
    const probe = await opfsProbe(root);
    self.postMessage({ type: "opfs-ok", probe });
    // Streaming compile: no whole-file Buffer residency (server peak lesson).
    const module = await WebAssembly.compileStreaming(fetch(wasmUrl));
    const glue = await import(ev.data.glueUrl);
    const { makeOcamlSaHost } = await import(ev.data.hostUrl);
    let api = null;
    const host = makeOcamlSaHost(() => api, {
      argv: argv || ["ococ", "--version"],
      env: { HOME: "/home/ococ" },
      writeOut: (s) => self.postMessage({ type: "stdout", s }),
      writeErr: (s) => self.postMessage({ type: "stderr", s }),
      readStdin: () => sabRequest(sab, KIND_STDIN),
    });
    api = await glue.instantiateSaWasm(module, host);
    const linearMiB = api.instance.exports.memory.buffer.byteLength / 1048576;
    self.postMessage({ type: "instantiated", linearMiB });
    const rc = api.main ? api.main() : 0;
    self.postMessage({ type: "exit", rc, linearMiB });
  } catch (e) {
    self.postMessage({ type: "error", message: String(e && e.stack || e) });
  }
};
