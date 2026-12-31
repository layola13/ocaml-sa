// OPFS root acquisition and roundtrip probe, pure and
// node-testable (storage/root are injected; worker.mjs passes the
// real navigator.storage).
//
// Before this, both lived inline in worker.mjs trusting the
// boundary blindly: navigator.storage and the root shape were
// unchecked, so a browser without OPFS (or a root missing the
// values() the FS preload walks) failed as a bare TypeError naming
// no stage. Worse, the probe sync handles were closed only on the
// happy path: OPFS sync access handles hold an exclusive lock, so
// a write/flush/read throw leaked the lock for the worker's whole
// life and the FS preload opening the same file would hit the leaked
// handle. And the read side allocated new Uint8Array(getSize())
// unchecked: a truncate that did not take, or a stale large probe
// file, turned the 7-byte probe into an arbitrary allocation.
// Here every shape is checked, every failure names its stage with
// code SA_BROWSER_OPFS and the original error as cause, handles
// close in finally, and the size must be exactly the probe length
// before anything is allocated.

function refuse(message, cause) {
  const e = new Error("browser opfs: " + message);
  e.code = "SA_BROWSER_OPFS";
  if (cause !== undefined) e.cause = cause;
  throw e;
}

const errText = (e) => String(e && e.message || e);

export const PROBE_NAME = ".ococ-opfs-probe";
export const PROBE_TEXT = "opfs-ok";
const PROBE_BYTES = new TextEncoder().encode(PROBE_TEXT);

function needRoot(root, what) {
  if (Array.isArray(root))
    refuse(what + " returned an array, not a directory handle");
  if (!root || typeof root !== "object")
    refuse(what + " returned no directory handle object");
  // getFileHandle is the probe's need; values() is what the FS
  // preload walks next, checked here so a root missing it fails
  // naming OPFS instead of as a bare TypeError inside preload.
  for (const m of ["getFileHandle", "values"])
    if (typeof root[m] !== "function")
      refuse(what + " directory handle has no " + m +
        "(); OPFS directory shape not as expected");
  return root;
}

// Acquire the OPFS root from a StorageManager-shaped object
// (navigator.storage in the worker). Explicit null refuses; only
// an omitted argument falls back to the worker global.
export async function opfsRoot(storage) {
  const store = storage === undefined
    ? (globalThis.navigator && globalThis.navigator.storage)
    : storage;
  if (Array.isArray(store))
    refuse("navigator.storage is an array, not a StorageManager; " +
      "refusing in-memory HOME");
  if (!store || typeof store !== "object")
    refuse("navigator.storage unavailable; refusing in-memory HOME");
  if (typeof store.getDirectory !== "function")
    refuse("navigator.storage has no getDirectory(); OPFS " +
      "unavailable in this browser, refusing in-memory HOME");
  let root;
  try { root = await store.getDirectory(); }
  catch (e) {
    refuse("navigator.storage.getDirectory() failed: " +
      errText(e), e);
  }
  return needRoot(root, "getDirectory()");
}

function needSyncHandle(ah, stage) {
  if (Array.isArray(ah))
    refuse(stage + ": createSyncAccessHandle returned an array, " +
      "not a sync access handle");
  if (!ah || typeof ah !== "object")
    refuse(stage + ": createSyncAccessHandle returned no handle");
  for (const m of ["truncate", "write", "read", "flush",
      "getSize", "close"])
    if (typeof ah[m] !== "function")
      refuse(stage + ": sync access handle has no " + m + "()");
  return ah;
}

// Run fn with a fresh sync handle, closing it whatever happens: a
// leaked handle keeps the file's exclusive lock. A close failure
// surfaces only when fn itself succeeded; the original failure is
// the one worth reporting.
async function withSyncHandle(fh, stage, fn) {
  let ah;
  try { ah = await fh.createSyncAccessHandle(); }
  catch (e) {
    refuse(stage + ": createSyncAccessHandle failed: " +
      errText(e), e);
  }
  needSyncHandle(ah, stage);
  let result, failure = null;
  try { result = fn(ah); }
  catch (e) { failure = e; }
  try { ah.close(); }
  catch (e) { if (!failure) failure = e; }
  if (failure) {
    if (failure.code === "SA_BROWSER_OPFS") throw failure;
    refuse(stage + " failed: " + errText(failure), failure);
  }
  return result;
}

function needSize(ah, stage, want) {
  const size = ah.getSize();
  if (size !== want)
    refuse(stage + ": probe file size is " + JSON.stringify(size) +
      ", expected exactly " + want + "; refusing to allocate or " +
      "trust a probe whose truncate/write did not take");
}

// Write/read roundtrip probe: gate 2 of README.md. Returns the
// probe text the gate expects. The file stays in OPFS (the FS
// preload counts it, as before); only the handles are released.
export async function opfsProbe(root) {
  needRoot(root, "opfsProbe root");
  let fh;
  try { fh = await root.getFileHandle(PROBE_NAME, { create: true }); }
  catch (e) {
    refuse("getFileHandle(" + PROBE_NAME + ") failed: " +
      errText(e), e);
  }
  if (Array.isArray(fh))
    refuse("getFileHandle(" + PROBE_NAME + ") returned an array, " +
      "not a file handle with createSyncAccessHandle()");
  if (!fh || typeof fh !== "object" ||
      typeof fh.createSyncAccessHandle !== "function")
    refuse("getFileHandle(" + PROBE_NAME + ") returned no file " +
      "handle with createSyncAccessHandle()");
  await withSyncHandle(fh, "probe write", (ah) => {
    ah.truncate(0);
    needSize(ah, "probe write after truncate", 0);
    const written = ah.write(PROBE_BYTES, { at: 0 });
    // Spec write() returns the byte count; undefined is tolerated
    // (some fakes), a different count is a short write.
    if (written !== undefined && written !== PROBE_BYTES.length)
      refuse("probe write: short write, " + written + " of " +
        PROBE_BYTES.length + " bytes");
    ah.flush();
    needSize(ah, "probe write after flush", PROBE_BYTES.length);
  });
  const got = await withSyncHandle(fh, "probe read", (ah) => {
    // Size first: never allocate by an unchecked getSize().
    needSize(ah, "probe read", PROBE_BYTES.length);
    const buf = new Uint8Array(PROBE_BYTES.length);
    const read = ah.read(buf, { at: 0 });
    if (read !== undefined && read !== PROBE_BYTES.length)
      refuse("probe read: short read, " + read + " of " +
        PROBE_BYTES.length + " bytes");
    return new TextDecoder().decode(buf);
  });
  if (got !== PROBE_TEXT)
    refuse("probe roundtrip mismatch: wrote " +
      JSON.stringify(PROBE_TEXT) + ", read back " +
      JSON.stringify(got.slice(0, 64)) + " (" + got.length +
      " chars)");
  return got;
}
