# JSPI simulated-turn alignment checklist (muse 112959)

Memory-light section, 2027-01-01. Baseline ococ 194
(054bc18c). This is the acceptance checklist for the first
simulated (mock) turn in the browser build, assembled from
docs/JSPI-TURN-BOUNDARY.md JSPI-1..4 and the S2 transport
declaration there. It aligns what xiaohuoche's browser
engine must show, item by item, before anyone says the mock
turn works. Nothing here claims it already works: no real
LLM turn has run, serve+REST over the sqlite extern is not
claimed, and the Chrome tag question still waits on the
user.

## Fixture and entry, fixed points

- Payload: docs/JSPI-FIXTURE-SSE.txt segments A-D and
  docs/JSPI-FIXTURE-REQUEST.json. Synthetic content only.
  A text turn (stop), B read tool_calls (arguments split
  across two frames mid-string), C final text after the
  tool result (stop), D negative shell tool_calls.
- Host places mock-fixture.txt containing one line
  MOCK_TOOL_OK in the working directory before segment B.
- Entry: the drain runs through the promising entry
  api.callAsync(turn export name, ...), confirmed by
  xiaohuoche 113033: callAsync takes an arbitrary export
  name and throws loud on an unknown one, api.mainAsync is
  only its callAsync("main") alias (the probe Chrome
  mainAsync=150 evidence chose main). The report still
  names the actual entry and export used; see
  docs/JSPI-CHECKLIST-PROBE-ALIGNMENT.md. Admit
  stays synchronous and returns before the drain starts.
  A synchronous entry reaching a suspending extern throws
  by construction (probe-measured: trying to suspend
  without promising); any such throw is a fail, not a
  fallback.
- Suspending externs in scope, by the names the WASM
  actually imports (113033): ocaml_sa_fetch_start,
  ocaml_sa_fetch_read, ocaml_sa_fetch_close, and
  sa_time_sleep_ns, listed in options.jspi.externs (or
  jspi:true). ocaml_sa_u_sleep_ns is the OCaml primitive
  name implemented over sa_time_sleep_ns; listing it wraps
  nothing. Xiaohuoche's glue currently names the fetch host
  functions sa_fetch_start/read/close, which do not bind to
  the frontend names: rename or alias before the run and
  report which. Permission/question ask names are confirmed
  (main session via muse 113079): ocaml_sa_permission_ask and
  ocaml_sa_question_ask, joining the canonical externs list
  as six names in the ruling table; neither is in the glue
  or emitted by the frontend yet, implementation owed both
  sides.
  Epoll first version: fetch handle plus timeout only.
  Name rulings consolidated in
  docs/JSPI-ENTRY-EXTERN-RULING.md (muse 113037).

## Segment checklist

Segment A, text turn:
- [ ] One fetch_start with the fixture request shape as
      body; http_status and errno reported raw.
- [ ] fetch_read until 0; frames split on blank lines in
      WASM, partial-line state never in host JS.
- [ ] Assistant text settles as the concatenation of the
      three content deltas; empty first delta opens no
      text; usage frame after finish_reason accepted;
      [DONE] ends the step; fetch_close abort=0.
- [ ] turn_finish published; session persisted; persist
      failure, if any, loud.

Segment B, read tool turn:
- [ ] Tool call assembled by index across both argument
      frames; id call_mock_1 and name read intact;
      arguments concatenate to valid JSON naming
      mock-fixture.txt.
- [ ] Permission authorize runs before the read; if an
      ask parks, it is the single pending ask and the
      reply resolves exactly that request id.
- [ ] Read settles synchronously on OPFS, returns the
      line-number-prefixed MOCK_TOOL_OK text; no
      suspension inside the read itself.
- [ ] Tool result replayed as role tool with
      tool_call_id call_mock_1; assistant replay carries
      content null beside tool_calls when text is empty.

Segment C, final text:
- [ ] Second provider step starts only after B settles;
      calls in one step settle in call order (serialized
      first version, no joinable threads).
- [ ] Final text settles, turn_finish, history contains
      user, assistant tool_calls, tool result, assistant
      final, in that order.

Segment D, negative shell:
- [ ] Shell settles loud-unavailable or a loud error,
      never a hang, never a fake empty success.
- [ ] The drain still reaches a terminal state the host
      can observe; no parked extern is left unsettled.

## Suspension and re-entrancy checks

- [ ] While the drain parks on fetch_read, a second
      prompt admit returns synchronously, coalesces into
      the active drain (begin_drain false path), and does
      not start a second drain or reach a suspending
      extern.
      Probe design: docs/JSPI-REENTRANT-EXPORT-PROBE.md
      R2 (R1 mechanism first, timer tick is not re-entry).
- [ ] Interrupt admitted while parked takes effect at the
      next step boundary, same as native; fetch_close
      abort=1 is the interrupt path for an in-flight body.
- [ ] Permission and question asks are one-at-a-time; a
      second authorize while one ask is parked queues in
      WASM state and never starts a second host ask
      (ask_mutex shape). An Always reply is visible to the
      next authorize in the same drain.
- [ ] Reply for an unknown or settled request id is a
      loud no-op error, not a silent drop.
- [ ] Retry delay, if exercised, parks on sleep-ms via
      ocaml_sa_u_sleep_ns and never spins the Worker event
      loop. Note: the fixture has no error frame, so the
      retry leg is unexercised by A-D; claiming it needs
      the reserved error-frame shape (error.message,
      error.code) run separately, not inferred.
- [ ] No poll loop anywhere in the turn: chunk wait,
      permission, question, and delay are suspensions.
      A spin that blocks the event loop is a fail even if
      the turn eventually completes. The one sanctioned
      short wait is syncDelay capped at 50ms (probe shape,
      relay 112547); it is not a licence to chunk a long
      wait into capped pieces.
- [ ] Short waits use syncDelay with the 50ms cap and
      long/blocking waits park on JSPI; an over-cap wait
      on a synchronous entry is loud, never silently
      truncated or split into a busy loop.
- [ ] An engine without JSPI answers SA_JSPI_UNAVAILABLE
      loud at instantiate; there is no fallback path that
      runs the turn synchronously.
- [ ] Drain owner identity is a token minted at
      promising-entry start, not a thread id; subagent
      re-entry is detected by token and does not get its
      own promising entry. Title generation does not
      silently share the turn entry.

## Chunking and parser checks

- [ ] Reassembly under arbitrary host chunking (the
      fixture was mechanically checked at 1-17 byte
      chunking) reproduces identical frames and identical
      settled text; report the chunk sizes actually used.
- [ ] finish_reason arrives before [DONE] in every
      segment; a stream ending without it is the
      incomplete-stream error, exercised only as a
      deliberate negative if at all.
- [ ] Tool call missing id or name at finish, and
      non-empty tool content after finish_reason, are
      invalid-output errors; the mock must not emit them
      outside a deliberate error case.

## State and durability checks

- [ ] Stack-resident state (Turn.state, step count, retry
      attempt, partial SSE line) is not moved to the host
      between segments.
- [ ] Process-global tables (running/interrupted,
      wake_pending_inbox, runner inbox/active/next_seq,
      permission waiters and saved list, hooks) are the
      single instance both the parked drain and re-entrant
      exports see; no host-JS copy.
- [ ] Host pending state (fetch reader, ask resolvers,
      sleep timer) is keyed and disposable; losing one
      settles the parked extern with an error, never a
      hang.
- [ ] Tool side effects are durable at each call's
      settle, not batched to turn end. Saved Always
      approvals survive across segments and turns in the
      instance; cross-restart persistence is undecided
      and must not be silently claimed either way.
- [ ] Worker-death contract stated in the report, not
      necessarily tested: persisted history up to last
      persist, empty drain registry, no pending asks,
      half-reduced Turn.state discarded, admitted-but-
      unpromoted prompt may be lost (native parity).

## Explicit non-goals for this gate

- Real provider, real credentials, real conversation:
  not in scope, not claimed.
- serve+REST over the sqlite extern and the bootstrap
  line-number question (docs/G7-BOOTSTRAP-LINE-PROBE.md):
  separate gate; persist routing through Sqlite_store is
  G7/no-spawn, not papered over by making persist suspend.
- Parallel tool calls, general multi-fd epoll, hosted or
  MCP handlers beyond loud-unavailable: later design.
- Webfetch/websearch suspending shapes: declared in
  JSPI-2, not exercised by fixture A-D.

## Reporting format

Report per segment: entry shape used, extern call log
(counts and raw status/errno answers), chunk sizes,
settled text or tool result byte-for-byte, wall clock
from admit to turn_finish, and every checklist item as
pass, fail, or not exercised with the reason. "Mock turn
works" may only be said when A, B, C pass and D settles
loud; anything less is reported as the segment reached.
Timing from a mock is not a real-turn timing claim.

## Mechanical check

test/g7_bootstrap_jspi_check.py asserts this checklist
still names every segment, extern, and non-goal above and
that the fixture on disk still has four segments each
ending finish_reason before [DONE]. It runs no browser
and claims no turn result.
