// SAB synchronous bridge, shared by main thread and worker.
// Layout frozen in README.md. Worker blocks in Atomics.wait;
// main thread fulfils the request and notifies.
export const SAB_BYTES = 65536;
export const SLOT_STATE = 0, SLOT_KIND = 1, SLOT_LEN = 2, PAYLOAD_OFF = 64;
export const KIND_STDIN = 1, KIND_WINSIZE = 2;

export function assertCrossOriginIsolated() {
  if (typeof crossOriginIsolated === "undefined" || !crossOriginIsolated ||
      typeof SharedArrayBuffer === "undefined") {
    throw new Error(
      "crossOriginIsolated is false: serve with COOP same-origin and " +
      "COEP require-corp headers; refusing to start without SAB");
  }
}

export function makeSab() {
  assertCrossOriginIsolated();
  return new SharedArrayBuffer(SAB_BYTES);
}

// Worker side: synchronous request, blocks until main responds.
export function sabRequest(sab, kind) {
  const i32 = new Int32Array(sab);
  Atomics.store(i32, SLOT_KIND, kind);
  Atomics.store(i32, SLOT_STATE, 1);
  Atomics.notify(i32, SLOT_STATE);
  while (Atomics.load(i32, SLOT_STATE) !== 2) {
    Atomics.wait(i32, SLOT_STATE, 1, 1000);
  }
  const len = Atomics.load(i32, SLOT_LEN);
  const payload = new Uint8Array(sab, PAYLOAD_OFF, len).slice();
  Atomics.store(i32, SLOT_STATE, 0);
  Atomics.notify(i32, SLOT_STATE);
  return payload;
}

// Main side: poll for requests, fulfil via handler(kind) -> Uint8Array.
export function sabServe(sab, handler) {
  const i32 = new Int32Array(sab);
  const tick = () => {
    if (Atomics.load(i32, SLOT_STATE) === 1) {
      const kind = Atomics.load(i32, SLOT_KIND);
      const payload = handler(kind) || new Uint8Array(0);
      new Uint8Array(sab, PAYLOAD_OFF, payload.length).set(payload);
      Atomics.store(i32, SLOT_LEN, payload.length);
      Atomics.store(i32, SLOT_STATE, 2);
      Atomics.notify(i32, SLOT_STATE);
    }
    setTimeout(tick, 4);
  };
  tick();
}
