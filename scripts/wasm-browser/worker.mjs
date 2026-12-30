// Browser worker: owns the wasm instance and OPFS sync handles.
// No SAB (user ruling 2026-12-30): stdin bytes are pre-posted by the
// main thread and buffered here; an empty buffer reads as EOF.
// Glue entry shape pinned with xiaohuoche cluster115 (646edb76):
// instantiateSaWasm(bytes|WebAssembly.Module, host).
//
// Thin wiring only: the run lifecycle lives in worker-run.mjs
// (validated deps, exactly one terminal message, flush exactly
// once, running protocol violations counted onto the exit account
// instead of killing the guest), and every stage it calls is its
// own validated boundary (protocol, opfs-probe, opfs-fs preload/
// flush, fetch, contract, host-glue, sleep).
import { BrowserFs } from "./opfs-fs.mjs";
import { makeBrowserSleep } from "./sleep.mjs";
import { makeWorkerProtocol } from "./protocol.mjs";
import { glueEntry, hostEntry, capabilitiesOf, linearMiB, runMain,
  exitCodeFromError } from "./contract.mjs";
import { fetchWasmModule, importModule } from "./fetch.mjs";
import { createHost, instantiateGuest } from "./host-glue.mjs";
import { opfsRoot, opfsProbe } from "./opfs-probe.mjs";
import { installWorker } from "./worker-run.mjs";

installWorker(self, {
  proto: makeWorkerProtocol(),
  opfsRoot,
  opfsProbe,
  makeFs: () => new BrowserFs(),
  fetchWasmModule,
  importModule,
  glueEntry,
  hostEntry,
  capabilitiesOf,
  createHost,
  instantiateGuest,
  linearMiB,
  runMain,
  exitCodeFromError,
  makeBrowserSleep,
});
