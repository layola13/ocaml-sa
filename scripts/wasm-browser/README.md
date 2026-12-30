# WASM browser host skeleton (2026-12-30, no-SAB ruling)

Server version first is proven (CI linear 54.75MiB, --version/--help exit0).
Browser line per user 2026-12-30 13:27, with the same-day ruling: no
SharedArrayBuffer. No crossOriginIsolated / COOP / COEP requirement.

Shape (pinned before parallel work):
- Main thread: page + terminal UI only. Sends argv, initial winsize and
  stdin bytes to the worker via postMessage; renders stdout/stderr posts.
- Worker: owns the wasm instance, OPFS sync access handles for the FS
  externs (FS 23 semantics table), compileStreaming +
  instantiateSaWasm(bytes|Module) glue entry (xiaohuoche cluster115,
  remote head 646edb76).
- stdin without SAB: main pre-posts input bytes, worker buffers them in a
  queue; the synchronous guest read drains the buffer and returns EOF
  (0 bytes) when empty. That is exact for --version/--help and batch
  runs. Interactive TUI input that must block mid-run cannot block on
  the main thread without SAB: it needs a guest poll/select shape or
  pre-queued input, stated as a limitation, never faked as blocking.
- winsize: passed at start, updates posted as messages and read by the
  guest on its next query; no synchronous roundtrip.
- HOME lives in OPFS so history/config persist across reloads.

Acceptance gates:
1. Starts in a plain page context: no COOP/COEP headers needed.
2. OPFS write/read roundtrip, survives reload.
3. ococ --version/--help in Chrome exit0 (BROWSER_OK).
4. Memory reported split: linear span / nonzero pages / browser RSS.

Not yet: real LLM turn, TUI rendering, blocking interactive stdin,
net externs (no fake success).
