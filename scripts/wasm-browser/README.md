# WASM browser host skeleton (2026-12-30)

Server version first is proven (CI linear 54.75MiB, --version/--help exit0).
This is the browser line, scheduled 2026-12-30 by the user asking when.

Shape (pinned before parallel work):
- Main thread: page + terminal UI only. Checks crossOriginIsolated loudly;
  without COOP/COEP headers SharedArrayBuffer is unavailable and we refuse
  to start instead of silently degrading.
- Worker: owns the wasm instance (Atomics.wait is legal only here),
  OPFS sync access handles for the FS externs (FS 23 semantics table),
  compileStreaming + instantiateSaWasm(bytes|Module) glue entry
  (xiaohuoche cluster115, remote head 646edb76).
- SAB bridge: main<->worker synchronous request/response slots for stdin
  and terminal size; shape in sab-bridge.mjs, frozen names below.
- HOME lives in OPFS so history/config persist across reloads.

Frozen SAB slot layout (Int32Array over 64KiB SAB):
  [0] state: 0 idle, 1 request, 2 response
  [1] kind: 1 stdin-read, 2 winsize
  [2] payload byte length
  [16..] payload bytes

Acceptance gates:
1. crossOriginIsolated=true or loud refusal.
2. OPFS write/read roundtrip, survives reload.
3. ococ --version/--help in Chrome exit0 (BROWSER_OK).
4. Memory reported split: linear span / nonzero pages / browser RSS.

Not yet: real LLM turn, TUI rendering, net externs (no fake success).
