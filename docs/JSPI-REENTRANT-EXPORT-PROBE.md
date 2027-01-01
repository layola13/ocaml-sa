# JSPI synchronous-export re-entrancy probe design (muse 113003)

Memory-light section, 2027-01-01. Baseline ococ 194
(054bc18c), checklist at 13b8134. This designs the probe for
the largest unproven mechanism item in
docs/JSPI-CHECKLIST-PROBE-ALIGNMENT.md: while the drain stack
is parked on a suspending extern, can a synchronous export run
on the same instance, see and mutate the same globals, and
return, without touching a suspending extern or starting a
second drain? Xiaohuoche's probe (112547) proved a timer
ticks during a park (PF4, tickedDuringPark=true); a timer
tick is not a re-entrant WASM export, and nothing in 112547
shows one. This section runs no browser and claims no
result; xiaohuoche runs it and reports raw readings.
serve+REST is not claimed; a real LLM turn has not run.

## Why this is the gate before segment B

Segment B needs three re-entrant shapes at once: a second
admit coalescing into the parked drain (checklist S1), an
interrupt mark observed at the next step boundary (S2), and
a permission reply resolving the ask the drain is parked on
(B2/S3/S4), all reading the single instance of the globals
(T2: running/interrupted, wake_pending_inbox, runner inbox,
permission waiters and saved list). If synchronous exports
cannot run while a stack is parked, each shape needs a
different host-side redesign (host-queued admits, host-flag
interrupt, host-resolver replies) and the checklist items
change meaning. That must be known before B, not discovered
inside it. The probe therefore isolates mechanism first
(R1, synthetic, no ococ semantics), then the real drain
shapes (R2-R5), then negative controls (R6-R8).

## Roles, not draft names

Entry is confirmed (xiaohuoche 113033): api.callAsync takes
an arbitrary export name, api.mainAsync is only the
callAsync("main") alias. Extern binding is not yet aligned:
the frontend emits ocaml_sa_fetch_start/read/close and
sa_time_sleep_ns, the glue currently provides
sa_fetch_start/read/close, and the permission/question ask
extern names are confirmed (main session via muse 113079:
ocaml_sa_permission_ask / ocaml_sa_question_ask, canonical
list now six) but not yet implemented in glue or frontend.
This design therefore still names
roles: promising entry, park extern (one declared suspending
extern the host can hold unsettled and release on command),
sync export (any synchronous export called while parked).
The run report must name the actual entry and externs used;
draft names are not coded against.
A controlled deferred release is required: a timer race that
might settle the park before the sync export runs proves
nothing about re-entrancy.

## Order evidence, required for every probe

Wall clock alone is not evidence. Each probe logs a host-side
sequence with monotonic timestamps: promising entry start,
park extern invoked (host holds the deferred), sync export
enter, sync export return or throw, deferred release, park
extern settle, drain promise settle. Assertions are on
sequence order: sync export return strictly before release,
drain promise unsettled at sync export return, release
strictly after sync export return. Report also engine and
version, coi and sab readings (both must stay false and
undefined; no SAB, no COOP/COEP), and extern call counts
before and after the sync export.

## Probes

R0 baseline, no park. Call the sync export with no drain
running; it reads and increments a counter global. Expected:
returns the incremented value. Establishes the export and
the counter work at all, so an R1 failure is about the
park, not the export.

R1 minimal mechanism, synthetic. The promising entry sets a
live local (a list or string with a checksum the drain
verifies after resume), sets the counter global to 41, then
parks on the park extern. While parked, the host calls the
sync export, which increments the counter and returns it.
Expected readings: sync export returns 42 before release;
drain promise unsettled at that moment; host then releases
the park with token 7; the drain resumes, reads the counter
as 42 (the sync mutation is visible to the parked stack),
verifies its live local checksum unchanged, and settles
reporting the pair (42, 7). Two-way state identity is the
point: drain-written state read by the sync export, and
sync-written state read by the drain after resume.
Failure shapes, each named in the report, not rounded:
sync export throws; sync export does not return until after
release (queued, not re-entrant); sync export returns 41 or
the drain reads 41 (separate globals, a copy); drain local
checksum differs (parked stack or roots disturbed);
drain promise already settled before release.

R2 second admit while parked on fetch_read, real drain.
Drain parks waiting for a body chunk the host withholds.
Host admits a second prompt through the synchronous admit
export. Expected: admit returns synchronously before any
chunk is released; begin_drain takes the false path and the
prompt lands in wake_pending_inbox (report the observable
reading that shows it, naming the export or debug surface
used; if none exists that absence is itself a reported
gap); fetch_start count unchanged by the admit; no
suspending extern reached from admit. Host then releases
the chunk and the drain settles its step; report whether
the coalesced prompt is promoted by this drain or the next,
as observed, without claiming either in advance.

R3 interrupt while parked. Same fetch_read park. Host calls
the synchronous interrupt export. Expected: returns before
release, marks the session interrupted, does not by itself
settle the parked extern; on release of a chunk completing
the step, the drain takes no next provider step (no second
fetch_start) and reaches a terminal interrupted state;
fetch_close abort value recorded raw (abort=1 is the
checklist interrupt path for an in-flight body; report what
actually happened, in order).

R4 permission reply while parked on ask. Drain parks on the
ask extern with one pending request id. Host replies through
the synchronous reply export. Expected: reply returns while
the ask is still the single pending ask, resolves exactly
that request id, the drain resumes and the read proceeds;
an Always reply is in the saved list before the next
authorize in the same drain (report the second authorize
reading). This is the segment B shape; R4 passing is a B
precondition, not a B result.

R5 unknown and settled reply ids while parked. Before R4's
valid reply, reply to an unknown id; after it settles,
reply to the same id again. Expected: both are loud no-op
errors, pending ask table unchanged by the unknown reply,
drain still parked after the unknown reply and unaffected
by the settled-id reply. Silent drops fail S4.

R6 negative control, sync export reaching a suspending
extern. While parked as in R1, call a sync export variant
that deliberately calls the park extern. Expected: throws
trying to suspend without promising (the PF7 shape), and
the parked drain still resumes and settles correctly after
release. The throw is required; drain survival after the
throw is required for the gate, because a poisoned instance
would make every stray sync call fatal. If the instance
does not survive, report it as a named divergence.

R7 negative control, second promising entry while parked.
While parked as in R1, invoke the promising entry again
(title generation and subagent shapes, S7). Expected: no
second concurrent drain starts; the second invocation is
rejected loud or coalesced by drain token, and the first
drain settles normally. Report which, with the token
reading; silent concurrent drains fail.

R8 allocation and exception in the sync export. While
parked as in R1, the sync export allocates enough to force
collection pressure on the SA runtime and raises and catches
an exception inside the export before returning. Expected:
sync export returns its value, the exception does not
unwind the parked drain, drain local checksum and counter
readings as in R1. This probes GC roots on the parked stack
and exception isolation between stacks; a trap here is a
runtime finding, reported with the exact trap text.

Park-site coverage: R1/R6/R7/R8 park on one controlled
extern; R2/R3 park on fetch_read; R4/R5 park on ask. A
sleep_ns park (retry delay) is optional extra coverage, not
a gate, since the fixture does not exercise the retry leg.
SyncDelay boundary note: during a capped 50ms syncDelay the
event loop is blocked and no sync export can run; report
admit latency during syncDelay separately from park latency
so the two waits are never conflated (S9).

## Decision gates

- Gate R-mechanism: R0, R1, R6 pass in Node and in Chrome.
  Failure stops segment B work until the host-side redesign
  per shape is decided with muse; it does not get worked
  around by spinning or by chunking long waits.
- Gate R-drain: R2 and R3 pass on the real drain shape.
  This closes checklist S1, S2, and the T2 single-instance
  reading for admit and interrupt.
- Gate R-ask: R4 and R5 pass. This closes the mechanism
  half of B2, S3, and S4; segment B still has to show the
  tool loop itself.
- R7 and R8 are required readings before any claim beyond
  the mock turn (title, subagent, long sessions), and are
  reported with the mock turn even if not gating it.

## Reporting format

Per probe: park site and actual extern name, sync export
name, order log with sequence numbers, sync return value or
throw text verbatim, extern counts before and after, global
readings before and after (counter, inbox depth, pending
ask ids, interrupted set as applicable), drain settle value
or terminal state, verdict pass, fail, or not exercised
with the reason. "Re-entrancy works" may only be said when
R-mechanism, R-drain, and R-ask all pass; anything less is
reported as the gate reached. Mock readings are not a real
LLM turn claim.

## Mechanical check

test/g7_bootstrap_jspi_check.py asserts this design still
names probes R0-R8, the three gates, the order-evidence
sequence, and the checklist items each gate closes. It runs
no browser and claims no re-entrancy result.
