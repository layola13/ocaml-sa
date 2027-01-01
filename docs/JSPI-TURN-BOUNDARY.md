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

## JSPI-2: blocking-call list per segment

Same baseline (ococ 194, 054bc18c). Rule: a call is listed as
suspending only if it can wait on something outside the WASM
instance (network, user, timer, subprocess). Pure state and
OPFS-sync-handle FS work stays synchronous; making it suspend
would widen the promising surface for nothing.

### Must suspend (host-async in the browser)

1. Provider SSE chunk wait. stream_turn_depth calls
   Runner_routing.stream, which reaches Provider_transport.
   Native shapes: pooled sqrequest host (pool_reader thread
   Unix.read on the host stdout, consumer parks in
   Platform.Process.select on entry.wake_r in
   send_stream_pooled) or one-off spawn (Unix.read out_r,
   Unix.waitpid). Browser shape: one suspending extern,
   next-chunk-or-eof, over fetch ReadableStream; the
   pool_reader thread and wake pipe do not exist. Interrupt
   is still only observed at step boundaries (JSPI-1), so
   this extern needs no async cancel for the first mock turn.
2. Permission ask. Permission.wait_reply parks on
   Condition.wait waiters_cond until resolve_pending
   broadcasts. Tool_loop.authorize_with_metadata holds
   ask_mutex across the ask, so asks are already serialized
   one at a time; the browser extern is ask-and-wait for
   exactly one pending request. A saved Always reply must be
   visible to the next call, same as native.
3. Question tool. execute_question calls the surface ask
   under question_mutex; same one-at-a-time suspending shape
   as permission, separate extern (answers, not a verdict).
   No ask channel settles Declined synchronously, unchanged.
4. Retry delay. Two sites: Session_runner.call_provider
   runner.sleep_ms (default Unix.sleepf) and the cli retry
   wait Thread.delay in stream_turn_depth, both after
   on_retry / Retry_scheduled is emitted. Browser extern:
   sleep-ms. The delay must stay interruptible only at the
   same points native checks; do not add cancel semantics.
5. Shell tool. Tool_bash.execute spawns a subprocess and
   polls: Unix.read on output, Unix.waitpid WNOHANG with
   Unix.sleepf 0.02 between polls, kill escalation sleeps.
   No subprocess exists in the browser; this is not a
   suspending extern to implement but a loud unavailable
   until a host shell exists. It must not degrade into a
   silent empty success.
6. Web tools. execute_webfetch goes through
   Http_engine.request (spawned curl/sqrequest, Unix.read,
   Unix.waitpid); websearch is a hosted handler. Browser
   shape: suspending fetch extern for webfetch; websearch
   handler is host-provided and must be declared suspending
   or absent, never assumed synchronous.
7. Hosted / plugin / MCP tool handlers (execute_hosted,
   subagent_handler, websearch_handler, wait_handler,
   execute_hook). Unknown blocking surface by construction:
   treat every hosted handler as suspending unless its
   registration proves otherwise. Subagent is the exception
   that proves the rule: run_child re-enters stream_turn
   itself, so it suspends at exactly the sites above, nested
   inside the parent drain; it must not get its own
   promising entry.
8. Wait tool. execute_wait calls wait_handler, which blocks
   until background jobs settle. Suspending extern, or loud
   unavailable when no handler (current native failure text
   already covers the absent case).

### Stays synchronous

- read / glob / grep / edit / write / patch / todowrite /
  skill: local FS and pure state. On OPFS sync handles in
  the Worker these complete without parking. Permission
  authorize before them still suspends per item 2.
- Admit/promote, history load/window, Turn.fold/complete,
  settle bookkeeping: pure state (JSPI-1 segments 1 and 6).
- persist_session: FS write; synchronous on OPFS, failure
  stays loud. But see the sqlite note below: if persist
  routes through Sqlite_store, that path spawns a subprocess
  (Unix.write/read on its pipes, writer thread, waitpid)
  and is not browser-viable as-is. That is the G7/no-spawn
  item, not a JSPI suspension site; do not paper over it by
  making persist suspend.

### Concurrency shapes that cannot cross as-is

- Tool_loop.execute_calls_with runs a step's calls on
  Thread.create per call and Thread.join, settling in call
  order, with decline timing deciding which siblings settle
  interrupted. JSPI suspension only unwinds to the promising
  entry of the calling stack; there are no joinable threads
  in the Worker. First mock turn: serialize calls in call
  order inside the one drain. Decline semantics must be
  rechecked under serialization (a decline stops later
  siblings from starting; native already-settled siblings
  keep outcomes, which serialization preserves trivially).
  Parallel tool calls are a later design, not a silent
  behavior change to claim now.
- Provider pool_reader thread and Sqlite_store writer
  thread: both are producer threads feeding a queue the
  turn parks on. In the browser the producer is the host
  (fetch reader / no-spawn store); the queue-plus-Condition
  shape collapses into the suspending externs above.
- Session_execution idle wait (Condition.wait) is outside
  the drain; whoever waits for idle in the browser waits on
  the promising entry's promise, not on a condition.

### Poll loops that must not become spins

Tool_bash WNOHANG-plus-sleepf and the pooled-transport
select loop are the two native poll shapes inside a turn.
Both are replaced by real suspension (items 1 and 5), not
by a busy retry in WASM: a spin would block the Worker event
loop and the host could never deliver the chunk or reply
being waited for. Same for permission/question: Condition
wait becomes suspension, never a check loop.

## JSPI-3: persistent state across segments

Same baseline (ococ 194, 054bc18c). The load-bearing fact:
JSPI suspension preserves the WASM stack and linear memory for
as long as the instance lives. Nothing inside one turn needs
serializing between segments. The real surface is (a) state
other entry points touch while the drain is suspended, (b)
state that must outlive the turn, and (c) what a Worker death
mid-turn may and may not resurrect.

### Stack-resident: no action, do not move to the host

- Turn.state (lib/turn.ml): entries, text/reasoning slots,
  tool index, tool_input_text buffers, usage, terminal. It is
  a local accumulator reduced per SSE event; suspension at
  chunk wait leaves it exactly where native leaves it.
- stream_turn_depth locals: step count, retry attempt, emit
  callback, settled tool results so far in the step.
- Partial SSE line splitting: keep it in WASM. The JSPI-2
  extern returns raw chunk bytes; if the host split lines,
  the partial-line buffer would become host state that must
  be keyed per stream and reconciled on error. Raw bytes in,
  parser state stack-resident, one less surface.

### Process-global: re-entered while the drain is suspended

While the drain parks, the host event loop runs and other
synchronous exports get called: admit a second prompt,
interrupt, permission reply, pending-ask list. Those exports
must never reach a suspending extern (JSPI-1 hard constraint)
and must see consistent globals:

- Session_execution.running / interrupted (lib/session_execution.ml):
  begin_drain false coalesces the new prompt; interrupt only
  marks the interrupted set, observed at step boundaries.
  The running value carries the owner Thread.id and claim_drain
  distinguishes Owned/Adopted/Reentry/Busy by thread identity.
  Thread ids do not exist in the Worker: owner must become a
  drain token minted at promising-entry start, and Reentry
  (subagent nested in the parent drain, JSPI-2 item 7) must
  be detected by token, not by thread.
- wake_pending_inbox (lib/cli.ml): session id to admitted
  inbox ids waiting for the active drain. Written by admit
  while suspended, drained by the wake path after settle.
  Single instance, no copy in host JS.
- Session_runner.inbox / active / next_seq: admitted items
  not yet promoted, per-session active flags, id sequence.
  Admission is idempotent by message id; that check reads
  inbox plus history, so both must be the same instance the
  suspended drain will promote from.
- Permission.waiters + waiter_seq + event_hook, and the
  store saved list (Allow-always approvals): the reply export
  resolves a waiter the suspended drain is parked on; an
  Always reply must be in saved before the next authorize
  call in the same drain reads it. pending_requests /
  for_session read the same table the ask registered in.
- Hooks registries (deleted/moved/settle hooks in
  session_execution, execute_hook in tool_loop): registered
  once, read on paths that can run while suspended; they are
  part of the instance, not re-registered per segment.

Mutex rule: native code locks short mutexes around these
tables (session_execution mutex, waiters_mutex). In one
thread a mutex held across a suspension deadlocks the
re-entrant export. Audit result for the first mock turn:
session_execution and waiters mutexes are released before any
park; the one lock held across a park is ask_mutex across
the permission ask (JSPI-2 item 2), which is exactly the
serialization that keeps one pending ask at a time. In the
browser that becomes: a second authorize while one ask is
parked must queue inside WASM state, never try to start a
second host ask. Same shape for question_mutex.

### Host-side pending state: keyed, minimal, disposable

- Fetch reader for the provider stream, one per active
  provider step; EOF/error settles the parked extern once.
- Ask resolver per request id (permission and question are
  separate externs, JSPI-2 items 2-3); a reply for an unknown
  or settled id is a loud no-op error, not a silent drop.
- Sleep timer for retry delay.
None of these is a source of truth: if the host loses one,
the parked extern must settle with an error the drain can
surface, never hang. The WASM tables above stay authoritative
for what is pending.

### Durable: must outlive the turn

- Session history via persist_session: OPFS-backed in the
  browser; the sqlite_store subprocess shape is G7/no-spawn,
  unchanged by JSPI. A failed persist stays loud (JSPI-1
  segment 6).
- Tool side effects already settled (write/edit/patch files,
  todowrite state): durable at settle time of each call, not
  batched to turn end, same as native.
- Saved Allow-always approvals live in the in-memory store
  in 194; they must survive across segments and turns in the
  instance. Whether they persist across Worker restarts is a
  product decision not made here; do not silently promote
  them to durable or silently drop them per turn.

### Worker death mid-turn: recovery contract

The stack does not survive. Recovery is: persisted history
up to the last successful persist, empty drain registry, no
pending asks, no host readers. A half-reduced Turn.state is
discarded, never reconstructed. Two admitted-but-unpromoted
risks to close before claiming robustness (not blockers for
the first mock turn): runner.inbox and wake_pending_inbox
are in-memory, so a prompt admitted while a drain was
suspended and not yet promoted is lost on Worker death
unless admission persists it; native has the same shape
across process death, so parity is acceptable for the mock
turn, but it must be stated, not discovered.

Next: JSPI-4 desensitized mock SSE fixture reconciled to 194,
then G7/no-spawn.

## S2 transport declaration (xiaohuoche final shape)

Declared 2027-01-01 in the frontend declaration table
(stdlib/unix.ml externals, bin/main.ml primitive rows and SA
runtime wrappers). The host implements three suspending imports;
the ocaml_sa_ prefix is our declaration, the host binds them as
WebAssembly.Suspending functions.

| extern | shape | parks until |
|---|---|---|
| ocaml_sa_fetch_start | (url, headers_blob, body) -> [\| handle; http_status; errno \|] | response headers |
| ocaml_sa_fetch_read | (handle, buf, ofs, n) -> bytes / 0 EOF / -errno | next body chunk |
| ocaml_sa_fetch_close | (handle, abort) -> errno | release; abort=1 cancels in-flight body |

Headers cross as one blob of "name: value\n" lines; the body is
the request JSON. The handle is fd-shaped. Native hosts have no
such exit: a call there is loud, never a fake success, and DCE
drops the wrappers from programs that never mention them.

Entry: the drain is invoked through api.callAsync, the
WebAssembly.promising entry (xiaohuoche 113033: callAsync takes
an arbitrary export name, api.mainAsync is only the
callAsync("main") alias). Nothing on a synchronous entry may
reach a suspending extern; JSPI throws by construction.

Name binding (113033): the glue currently provides
sa_fetch_start/read/close while the frontend emits the
ocaml_sa_fetch_* externs above; the two name sets do not bind
to each other, so one side renames or the glue aliases under
the frontend names before the mock turn. The
options.jspi.externs list is the imported names, canonical
six (ask names confirmed by the main session via muse
113079): ocaml_sa_fetch_start/read/close, sa_time_sleep_ns,
ocaml_sa_permission_ask, ocaml_sa_question_ask. The ask
externs do not exist in the glue yet and are not emitted by
the frontend yet; names are settled, implementation owed
both sides.

Sleep: ocaml_sa_u_sleep_ns stays the single sleep declaration
at the OCaml primitive level, implemented in SA over the
sa_time_sleep_ns extern, which is the import the host wraps
suspending (asyncDelay) under the promising entry; on a
synchronous entry it must not spin the Worker event loop.
Retry delay (JSPI-2 item 4) rides this same extern.

Epoll first version: ocaml_sa_u_epoll accepts a fetch handle in
its fd set alongside the timeout. Readiness for a fetch handle
means a chunk, EOF, or an error is available to fetch_read
without parking; the timeout is the asyncDelay race. Other fd
kinds keep their existing answers (regular files ready at once,
unknown fds loud). A select over only a fetch handle plus
timeout is the S2 shape the provider step needs; general
multi-fd readiness is later work, not claimed here.

Fixture: docs/JSPI-FIXTURE-SSE.txt (three synthetic SSE segments)
and docs/JSPI-FIXTURE-REQUEST.json (desensitized request shape)
are the S2 test payload. Mapping: one fetch_start per segment
with the request shape as body, then fetch_read until 0,
splitting frames on blank lines; segment B tool_calls and
segment C tool-result close the loop. fetch_close(abort=0)
after [DONE]; abort=1 is the interrupt path.

## JSPI-4: desensitized mock SSE fixture (reconciled to 194)

Files: docs/JSPI-FIXTURE-SSE.txt (segments A-D) and
docs/JSPI-FIXTURE-REQUEST.json (request shape). All content is
synthetic; no system prompt, credential, or real conversation
text is included. Reconciled read-only against ococ 194
(054bc18c) lib/provider_openai.ml and lib/tool_wire.ml.

Request side (what the drain sends, what the mock must accept):
POST to base + /chat/completions (provider_openai path),
stream true, and stream_options.include_usage true when
stream_usage is on, so a usage frame may arrive after the
finish frame with choices empty. Messages: system then user;
the tool round replays assistant with content null when text
is empty beside tool_calls (id, type function, function name
and arguments as a JSON string), then a role tool message
carrying tool_call_id and the tool output text. The tools
list in the fixture names the 194 model-facing set (edit,
glob, grep, question, read, shell, skill, subagent, webfetch,
websearch, write, execute, patch, todowrite); descriptions
and schemas are placeholders, not wire copies.

Response side (what the 194 parser requires):
- Frames are data: lines separated by blank lines; the host
  may chunk bytes arbitrarily, line splitting stays in WASM
  (JSPI-3). [DONE] ends the step.
- A finish_reason must arrive before [DONE]; the parser
  defaults require_finish_reason true and errors
  incomplete-stream otherwise. Segment D therefore carries
  finish_reason tool_calls even though it is a negative case.
- Empty delta.content is ignored; text opens on first
  non-empty content. Tool call deltas key by index: first
  frame carries id, type, function.name and an arguments
  prefix, later frames append arguments text; the fixture
  splits the read arguments across two frames mid-string.
  A tool call still missing id or name at finish is an
  invalid-output error, and non-empty tool content after
  the finish reason is likewise an error, so the mock must
  not emit either shape except as a deliberate error case.
- An error object frame (error.message, error.code) is the
  provider-error shape; not in the fixture, reserved for the
  retry-delay case (JSPI-2 item 4).

Segments: A text turn (stop), B read tool_calls turn (host
places mock-fixture.txt with one line MOCK_TOOL_OK in the
working directory; read settles synchronously on OPFS and
returns the line-number-prefixed text), C final text turn
after the tool result (stop), D negative shell tool_calls
turn: shell is loud-unavailable in the browser (JSPI-2), so
D must settle as an unavailable tool result or a loud error,
never hang and never fake success. B deliberately uses read,
not shell, so the first mock turn can close the loop.

Mechanical check 2027-01-01: 4 segments, 19 JSON frames all
parse, every segment has finish_reason before [DONE], tool
arguments concatenate to valid JSON, and reassembly under
random 1-17 byte host chunking reproduces the exact frames.
This validates the fixture shape only; a real LLM turn has
still not run in the browser build.

All four JSPI items are now delivered. Next: G7/no-spawn.
