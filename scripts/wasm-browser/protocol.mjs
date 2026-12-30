// Worker message protocol, pure and node-testable.
//
// Before this, worker.mjs handled messages inline and silently: an
// unknown type was ignored, a second start re-ran the whole guest
// (OPFS probe, second instance), winsize/argv/URLs went to the host
// unvalidated, and stdin posted as a number/object was swallowed by
// new Uint8Array(data) into zero bytes. Every one of those reads as
// a mysterious hang or false shape downstream instead of a loud
// refusal at the boundary. This module is the boundary: validate
// every message, run an idle -> running -> done state machine, and
// throw SA_BROWSER_PROTOCOL on any violation. The worker posts that
// as an error message, which the gate turns into BROWSER_FAIL.
//
// stdin semantics are unchanged (no SAB): bytes are pre-posted and
// queued, the synchronous guest read drains the queue, empty reads
// as EOF. Stdin/winsize may arrive before or during the run; after
// done they refuse loudly rather than vanish.
export const DEFAULT_WINSIZE = { cols: 80, rows: 24 };
const MAX_WINSIZE = 10000;

function refuse(message) {
  throw Object.assign(new Error("browser worker protocol: " + message),
    { code: "SA_BROWSER_PROTOCOL" });
}

export function validateWinsize(w, where = "winsize") {
  if (!w || typeof w !== "object") refuse(where + " must be an object");
  const out = {};
  for (const k of ["cols", "rows"]) {
    const v = w[k];
    if (!Number.isInteger(v) || v < 1 || v > MAX_WINSIZE)
      refuse(where + "." + k + " must be an integer in 1.." +
        MAX_WINSIZE + ", got " + JSON.stringify(v));
    out[k] = v;
  }
  return out;
}

// Exact stdin bytes or a loud refusal. Copies, so later mutation of
// the caller's buffer cannot rewrite queued input; views respect
// byteOffset/byteLength.
export function stdinBytes(data, where = "stdin") {
  if (typeof data === "string") return new TextEncoder().encode(data);
  if (data instanceof ArrayBuffer) return new Uint8Array(data.slice(0));
  if (ArrayBuffer.isView(data))
    return new Uint8Array(data.buffer, data.byteOffset, data.byteLength).slice();
  refuse(where + " must be a string, ArrayBuffer or typed-array view, got " +
    (data === null ? "null" : typeof data));
}

function urlField(msg, k) {
  const v = msg[k];
  if (typeof v !== "string" || v.length === 0)
    refuse("start." + k + " must be a non-empty string, got " +
      JSON.stringify(v));
  return v;
}

export function validateStart(msg) {
  let argv = ["ococ", "--version"];
  if (msg.argv !== undefined) {
    if (!Array.isArray(msg.argv) || msg.argv.length === 0 ||
        msg.argv.some((a) => typeof a !== "string") ||
        msg.argv[0].length === 0)
      refuse("start.argv must be a non-empty array of strings with a " +
        "non-empty argv[0], got " + JSON.stringify(msg.argv));
    argv = msg.argv.slice();
  }
  if (msg.terminal !== undefined && typeof msg.terminal !== "boolean")
    refuse("start.terminal must be a boolean, got " +
      JSON.stringify(msg.terminal));
  return {
    wasmUrl: urlField(msg, "wasmUrl"),
    glueUrl: urlField(msg, "glueUrl"),
    hostUrl: urlField(msg, "hostUrl"),
    argv,
    terminal: !!msg.terminal,
    winsize: msg.winsize === undefined ? null
      : validateWinsize(msg.winsize, "start.winsize"),
    stdin: msg.stdin === undefined ? null
      : stdinBytes(msg.stdin, "start.stdin"),
  };
}

export function makeWorkerProtocol() {
  let phase = "idle"; // idle -> running -> done, never back
  let queue = new Uint8Array(0);
  let size = { ...DEFAULT_WINSIZE };
  const append = (bytes) => {
    const next = new Uint8Array(queue.length + bytes.length);
    next.set(queue); next.set(bytes, queue.length);
    queue = next;
  };
  return {
    get phase() { return phase; },
    winsize: () => ({ ...size }),
    readStdin() {
      const out = queue;
      queue = new Uint8Array(0);
      return out; // empty = EOF, exact for batch runs; see README
    },
    unreadStdin(bytes) { // guest read less than queued: put back
      const back = stdinBytes(bytes, "unreadStdin");
      const next = new Uint8Array(back.length + queue.length);
      next.set(back); next.set(queue, back.length);
      queue = next;
    },
    // Returns {kind:"stdin"|"winsize"} for buffered updates, or
    // {kind:"start", start} exactly once. Throws on any violation;
    // a refused start leaves the phase idle so a corrected start
    // can still run.
    handle(msg) {
      if (!msg || typeof msg !== "object" || typeof msg.type !== "string")
        refuse("message must be an object with a string type");
      switch (msg.type) {
        case "stdin":
          if (phase === "done") refuse("stdin after exit; guest is gone");
          append(stdinBytes(msg.data));
          return { kind: "stdin" };
        case "winsize":
          if (phase === "done") refuse("winsize after exit; guest is gone");
          size = validateWinsize(msg.winsize);
          return { kind: "winsize", winsize: { ...size } };
        case "start": {
          if (phase !== "idle")
            refuse("duplicate start while " + phase +
              "; one guest per worker, reload for a new run");
          const start = validateStart(msg);
          if (start.winsize) size = start.winsize;
          if (start.stdin) append(start.stdin);
          phase = "running";
          return { kind: "start", start };
        }
        default:
          refuse("unknown message type " + JSON.stringify(msg.type));
      }
    },
    markDone() {
      if (phase !== "running")
        refuse("markDone while " + phase + "; internal worker bug");
      phase = "done";
    },
  };
}
