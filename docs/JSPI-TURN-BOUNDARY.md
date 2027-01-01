# JSPI turn boundary (komodo to xiaohuoche)

Baseline: ococ 194, tag v2.6.6-0.1.194, commit 054bc18c.
SA release baseline stays v0.1.88. A real LLM turn has not run in
the browser build; this note is the frontend half of making one
possible, not a claim that it works.

Hard constraint from the JSPI probe (2027-01-01): suspension only
unwinds to the WebAssembly.promising entry. A synchronous entry
that calls a suspending extern throws. So the turn entry below
must be invoked through a promising-shaped entry; nothing on the
synchronous serve/TUI call path may reach a suspending extern
outside that entry.

## JSPI-1: turn entry and segmentation points

### Entry points in ococ 194

1. Serve path: an admitted prompt wakes the session through
   wake_session / wake_session_ids in lib/cli.ml (wake registry
   comment at the SessionExecution.wake section). One drain per
   session at a time, process-global, guarded by
   Session_execution.begin_drain in lib/session_execution.ml.
   A prompt admitted while a drain is active coalesces into that
   drain via wake_pending_inbox; it does not start a second one.
   The drain itself runs on a fresh Thread.create beside the
   caller, so the HTTP handler returns before the turn runs.
2. TUI / run path: stream_turn in lib/cli.ml is called directly
   on the calling thread (also used for child sessions and the
   resumed-session path). Same turn body, no wake thread.
3. The turn body is stream_turn / stream_turn_depth in
   lib/cli.ml, emitting Turn events through an emit callback
   (Server_events.turn_publisher on the serve path). Session
   runner state (admit, promote, retry policy) lives in
   lib/session_runner.ml; drain there promotes admitted inbox
   items into history before the step loop.

Browser consequence: the Thread.create in wake_session_ids has
no direct equivalent in the single-threaded Worker. The drain
body must become the promising entry invocation itself: admit
stays synchronous and returns, then the host starts the drain
through the promising entry. Coalescing (begin_drain false ->
queue into wake_pending_inbox) must keep working when a second
prompt is admitted while the first drain is suspended.

### Segmentation points (where the turn may park)

In order within one drain:

1. Admit/promote: inbox items promoted into session history
   (Session_runner.drain). Pure state, no parking needed.
2. Provider step: one model request, response streamed as SSE
   and reduced incrementally (lib/turn.ml reduce over events,
   Turn.fold at settle). Parking point: waiting for the next
   SSE chunk. This is the main JSPI suspension site.
3. Tool execution between steps: tool calls from a finished
   step run before the next provider step (lib/tool_loop.ml).
   Parking points: subprocess/pty waits and any tool that
   blocks on the host. (Per-tool list is JSPI-2.)
4. Permission ask: stream_turn takes an ask callback; on the
   serve path it is Permission.wait_reply, which blocks until
   the user replies. Parking point: the ask wait. In the
   browser this must suspend, not spin.
5. Retry delay: provider errors schedule a retry with delay
   (Session_runner retry policy, on_retry callback surfaces
   attempt/delay_ms). Parking point: the delay sleep.
6. Settle: Turn.complete over folded events, assistant message
   appended, session persisted, turn_finish published. Pure
   state plus FS writes; FS is OPFS sync handles in the Worker,
   no parking expected, but a failed persist must stay loud.

Interrupt is observed at step boundaries
(Session_execution.interrupt marks the drain; the drain checks
the flag between steps), so a suspended drain does not need
async cancellation for correctness of the first mock turn;
interrupt during a long SSE wait only takes effect at the next
step boundary, same as native.

### What JSPI-1 does not cover

- JSPI-2: the blocking-call list per segment (exact externs).
- JSPI-3: persistent state that must survive across segments.
- JSPI-4: desensitized mock SSE fixture reconciled to 194.
- Title generation runs on its own Thread.create beside the
  first turn (maybe_generate_title in lib/cli.ml); in the
  browser it is a second concurrent drain shape and is out of
  scope for the first mock turn. It must not silently share
  the turn's promising entry.
