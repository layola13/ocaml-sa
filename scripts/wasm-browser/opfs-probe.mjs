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

const MAX_DIAG_CHARS = 500;
const boundChars = (s) => s.length > MAX_DIAG_CHARS
  ? s.slice(0, MAX_DIAG_CHARS) + "...[truncated " + s.length + " chars]"
  : s;
// U+0085/U+2028/U+2029 as \uXXXX literals: JSON.stringify
// leaves those three unescaped, so a refused size, write/read
// return, read-back text or error message carrying one used to
// put a raw line-break character into the refusal, forging a
// fresh log line for splitlines()-style consumers (query.mjs
// caliber).
const escapeLineBreaks = (s) => s.replace(/[\u0085\u2028\u2029]/g,
  (c) => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"));

// A refused value as bounded diagnostic text. Never throws:
// bare JSON.stringify on a BigInt/circular getSize() return
// (or a throwing toJSON) used to be swallowed by
// withSyncHandle's outer catch into a generic "probe write
// failed", masking the size refusal it was formatting; a
// Symbol size read as "undefined", and a huge size string
// entered the message unbounded. The write/read return counts
// were concatenated bare, so a Symbol or throwing-toString
// return masked the short-write/read refusal the same way, a
// BigInt 7n read as the misleading "7 of 7 bytes", and a huge
// or line-break-carrying return entered raw. The replacer
// names nested BigInt/Symbol/function values instead of
// throwing on the first and dropping the rest
// (browser-opfs-probe-refuse-value-format-funnel, same caliber
// as opfs-fs.mjs / query.mjs).
function describeValue(v) {
  try {
    if (typeof v === "bigint")
      return boundChars(v.toString() + "n");
    const s = JSON.stringify(v, (_k, val) =>
      typeof val === "bigint" ? val.toString() + "n" :
      typeof val === "symbol" || typeof val === "function"
        ? typeof val : val);
    if (s !== undefined) return boundChars(escapeLineBreaks(s));
  } catch { /* fall through to the type name */ }
  return typeof v;
}

// Error text that never throws and is bounded: a hostile
// error's throwing message getter used to leak out of the
// refusal reporting it with no SA_BROWSER_OPFS code, and a
// huge or line-break-carrying message entered raw.
function errText(e) {
  let s;
  try {
    if (e && typeof e.message === "string" && e.message) s = e.message;
    else if (typeof e === "string" && e) s = e;
    else if (e === null || e === undefined) s = String(e);
    else s = JSON.stringify(e) ?? String(e);
  } catch {
    try { s = String(e); }
    catch { s = "[unformattable " + typeof e + " error]"; }
  }
  return boundChars(escapeLineBreaks(s));
}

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
    refuse(stage + ": probe file size is " + describeValue(size) +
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
      refuse("probe write: short write, " + describeValue(written) + " of " +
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
      refuse("probe read: short read, " + describeValue(read) + " of " +
        PROBE_BYTES.length + " bytes");
    return new TextDecoder().decode(buf);
  });
  if (got !== PROBE_TEXT)
    refuse("probe roundtrip mismatch: wrote " +
      describeValue(PROBE_TEXT) + ", read back " +
      describeValue(got.slice(0, 64)) + " (" + got.length +
      " chars)");
  return got;
}
