# JSPI checklist vs xiaohuoche probe alignment (muse 112987)

2027-01-01. This table aligns every item of
docs/JSPI-MOCK-TURN-CHECKLIST.md against xiaohuoche's JSPI
probe as reported in relay 112547 (local commit ccdc8e8 on
worktree ocaml-sci-sa-wasm-jspi, base b94b65b, not pushed,
frozen/integrated lines untouched; evidence file on
xiaohuoche's machine, not re-run here). Baseline ococ 194
(054bc18c). No real LLM turn yet; serve+REST is not
claimed. The probe predates the JSPI-1..4 deliveries and the
fixture, so most checklist items are expected to be
unproven by it; this table says exactly which, and where
the checklist and the probe shape disagree.

## Probe facts (112547, verbatim substance)

- PF1 Selective wrapping: at instantiate,
  options.jspi.externs lists the blocking extern names;
  only those are wrapped as Suspending.
- PF2 Promising entry: api.mainAsync() / api.callAsync()
  run through WebAssembly.promising. Xiaohuoche's note:
  the turn entry must go through mainAsync.
- PF3 Wait split: short waits still use syncDelay with a
  50ms cap; long/blocking waits (stdin/pty read, net, http
  synchronous send, long sleep) park on JSPI. No SAB.
- PF4 Node: parked 120ms with tickedDuringPark=true, i.e.
  the event loop kept ticking while the WASM stack was
  parked.
- PF5 Chrome 159: BROWSER_OK, mainAsync=150, coi=false,
  sab=undefined.
- PF6 test_wasm 551/0 on the probe line.
- PF7 Measured: a synchronous entry calling a suspending
  extern throws "trying to suspend without promising".
- PF8 An engine without JSPI fails loud with
  SA_JSPI_UNAVAILABLE; no fallback.

What the probe proves is the mechanism: selective
Suspending wrapping, a promising entry that completes in
Node and in Chrome without COOP/COEP or SAB, parking that
does not block the event loop (PF4), the sync-entry throw
(PF7), and the loud no-JSPI answer (PF8). It does not run
the fixture, a fetch, a tool call, a permission ask, or a
re-entrant export while parked. Headline: zero of the 33
checklist rows below are fully proven by the probe; the
PARTIAL rows are where the mechanism evidence carries part
of the item.

## Item-by-item table

Verdicts: PROVEN (probe evidence closes the item),
PARTIAL (mechanism evidence carries part; the turn-level
behaviour is still to show), UNPROVEN (in scope for the
mock turn, no probe evidence), OUT-OF-SCOPE (not a probe
question at all; fixture, parser, durability, or product
decisions).

| id | checklist item | verdict | probe basis |
|---|---|---|---|
| F1 | fixture A-D payload fixed | OUT-OF-SCOPE | fixture delivered after probe (112685) |
| F2 | mock-fixture.txt MOCK_TOOL_OK placed | OUT-OF-SCOPE | host setup, after probe |
| F3 | drain via promising entry, admit sync, sync entry never reaches suspending extern | PARTIAL | PF2/PF5 entry completes in Chrome; PF7 sync throw measured; admit-returns-first and drain-as-entry not shown; entry name split below |
| F4 | suspending externs fetch_start/read/close + sleep_ns | PARTIAL | PF1 selective wrapping proven; PF3 blocking list is stdin/pty, net, http sync send, long sleep; the exact fetch trio names are not in 112547 |
| A1 | one fetch_start, raw http_status/errno | UNPROVEN | http sync send parks (PF3) is analogous, not the fetch_start shape |
| A2 | fetch_read to 0, blank-line split in WASM | UNPROVEN | no fetch_read, no SSE in probe |
| A3 | text settle, usage frame, DONE, close abort=0 | UNPROVEN | parser behaviour, no probe evidence |
| A4 | turn_finish, persist, loud persist failure | UNPROVEN | no turn, no persist in probe |
| B1 | tool call assembled by index, arguments valid | UNPROVEN | no tool_calls in probe |
| B2 | authorize before read, single pending ask | UNPROVEN | permission ask not in PF3 blocking list |
| B3 | read settles sync on OPFS, no suspension | OUT-OF-SCOPE | OPFS sync path is the browser build, not the JSPI probe |
| B4 | role tool replay, content null beside tool_calls | UNPROVEN | wire shape, no probe evidence |
| C1 | second step after B, calls serialized in order | UNPROVEN | probe parks one wait; multi-call order not shown |
| C2 | final text, history order | UNPROVEN | no turn in probe |
| D1 | shell loud-unavailable, never hang/fake success | UNPROVEN | PF8 loud shape is instantiate-time, not tool settle |
| D2 | drain terminal, no unsettled parked extern | PARTIAL | PF4/PF5 parked waits settle and entry returns; D-segment drain not run |
| S1 | second admit while parked coalesces, no second drain | UNPROVEN | PF4 timer ticking is not a re-entrant WASM export while parked; this is the largest unproven mechanism item |
| S2 | interrupt at step boundary, fetch_close abort=1 | UNPROVEN | no interrupt, no fetch_close in probe |
| S3 | asks one-at-a-time, second queues in WASM, Always visible | UNPROVEN | ask extern not named in PF3 |
| S4 | unknown/settled reply id loud | UNPROVEN | no ask in probe |
| S5 | retry delay parks on sleep_ns, never spins; retry leg not exercised by fixture | PARTIAL | PF3 long sleep parks; retry leg itself unexercised, cap boundary below |
| S6 | no poll loop anywhere in the turn | PARTIAL | PF4 tickedDuringPark proves park does not block the loop in Node; turn-wide absence of spin not shown |
| S7 | drain token identity, subagent re-entry, title not sharing entry | UNPROVEN | no drain registry in probe |
| S8 | engine without JSPI: SA_JSPI_UNAVAILABLE loud, no fallback | PARTIAL | PF8 states the shape; checklist item added by this section, engine matrix still to show in the mock-turn run |
| S9 | short waits syncDelay cap 50ms, long waits park, over-cap on sync entry loud | PARTIAL | PF3 states the split; checklist item added by this section, boundary readings still to show |
| K1 | chunking invariance, chunk sizes reported | UNPROVEN | no chunked body in probe |
| K2 | finish_reason before DONE, incomplete-stream error | UNPROVEN | parser, no probe evidence |
| K3 | missing id/name and post-finish content are invalid-output | UNPROVEN | parser, no probe evidence |
| T1 | stack state not moved to host between segments | PARTIAL | PF4/PF5 park-and-resume preserves the stack for one wait; Turn.state across segments not shown |
| T2 | global tables single instance, no host copy | UNPROVEN | re-entrancy not exercised (see S1) |
| T3 | host pending disposable, loss settles extern with error | UNPROVEN | PF8 is instantiate-time; mid-park loss not shown |
| T4 | tool side effects durable at settle, Always survives turns | OUT-OF-SCOPE | durability/product decision, not probe |
| T5 | worker-death contract stated | OUT-OF-SCOPE | contract statement, not probe |

Counts: 33 rows, 0 PROVEN, 8 PARTIAL, 20 UNPROVEN,
5 OUT-OF-SCOPE. PF6 test_wasm 551/0 is backend-suite
evidence for the probe line; it does not close any
checklist row and is not counted above.

## Divergences the table exposes

1. Entry name. The checklist and the S2 declaration say
   the drain is invoked through api.callAsync; the probe
   Chrome evidence is api.mainAsync=150 (PF5) and
   xiaohuoche's note says the turn entry must go through
   mainAsync (PF2). Whether mainAsync wraps only the main
   export and callAsync takes an arbitrary export (the
   drain), and which one the mock turn actually uses, is
   unresolved in the relay record. The checklist now flags
   this; the mock-turn report must name the entry used.
   Draft API names are not coded against until xiaohuoche
   confirms.
2. Extern set. PF1 wraps whatever names
   options.jspi.externs lists, and PF3 names the blocking
   surface as stdin/pty read, net, http synchronous send,
   long sleep. The checklist's four names
   (ocaml_sa_fetch_start/read/close, ocaml_sa_u_sleep_ns)
   are the S2 frontend declaration; 112547 does not list
   them, and http synchronous send is not the
   start/read/close split. Xiaohuoche to confirm the
   probe extern list contains the fetch trio and sleep_ns
   under those names, or give the mapping. Permission and
   question ask externs (B2/S3) are likewise unnamed in
   PF3; stdin/pty read does not cover a host UI reply.
3. Checklist gaps, now added. PF8 SA_JSPI_UNAVAILABLE
   and the PF3 short-wait split (syncDelay cap 50ms vs
   JSPI park) were probe facts with no checklist item;
   S8/S9 above are the new items. S6 "no poll loop" is
   qualified by S9: a capped short syncDelay is the
   sanctioned short wait, not a spin.
4. Re-entrancy is the open mechanism question. PF4 shows
   a timer ticking during a park; S1/T2 need a synchronous
   WASM export (admit, interrupt, permission reply)
   executing while the drain stack is parked, seeing the
   same globals. Nothing in 112547 shows that. It is the
   first thing the mock-turn run should demonstrate
   explicitly, before segment B. Probe design:
   docs/JSPI-REENTRANT-EXPORT-PROBE.md (muse 113003),
   R1 synthetic mechanism, R2/R3 drain admit/interrupt,
   R4/R5 ask reply, R6-R8 negative controls.

## Resolution addendum (xiaohuoche 113033, glue source checked)

Divergence 1 is resolved: both entry names exist.
api.callAsync(name, ...args) takes an arbitrary export name
and throws loud on an unknown export; api.mainAsync(...args)
is only the callAsync("main") alias. The drain uses
api.callAsync with the turn export name, as S2 already says;
the Chrome mainAsync=150 evidence was the probe choosing
main, not a different entry requirement.

Divergence 2 is narrowed to an exact name mismatch, not a
shape mismatch. The frontend declares and emits SA externs
ocaml_sa_fetch_start, ocaml_sa_fetch_read and
ocaml_sa_fetch_close (stdlib/unix.ml, bin/main.ml extern
table); xiaohuoche's glue currently provides the async host
functions as sa_fetch_start, sa_fetch_read and
sa_fetch_close. Those do not bind to each other by name:
before the mock turn, one side renames or the glue binds
aliases under the frontend names, and the report names which.
The canonical suspending-import list for
options.jspi.externs is the names the WASM actually imports:
ocaml_sa_fetch_start, ocaml_sa_fetch_read,
ocaml_sa_fetch_close, and sa_time_sleep_ns. Sleep needs the
same care: ocaml_sa_u_sleep_ns is the OCaml primitive name,
implemented in SA over the sa_time_sleep_ns extern, so
sa_time_sleep_ns is the import to wrap (glue also has
sa_task_sleep_ns; that is a different declaration and is not
the retry-delay path unless the emitted SA says so). Listing
ocaml_sa_u_sleep_ns in options.jspi.externs would wrap
nothing. Unlisted async host functions must not be consumed
as synchronous values; jspi:true wrapping everything is the
other sanctioned shape xiaohuoche named.

Permission and question ask externs do not exist in the glue
yet. Their names are now confirmed (main session via muse
113079): ocaml_sa_permission_ask and ocaml_sa_question_ask,
separate externs per JSPI-2 items 2-3, joining the canonical
options.jspi.externs list as six names in the ruling table;
both sides may code against the names, implementation still
owed (frontend emit, glue bind). Naming resolution changes
no verdict above: counts stay
0 PROVEN / 8 PARTIAL / 20 UNPROVEN / 5 OUT-OF-SCOPE, and
re-entrancy while parked remains unproven.

Consolidated name rulings: docs/JSPI-ENTRY-EXTERN-RULING.md
(muse 113037); where a name differs, that table wins.

## Mechanical check

test/g7_bootstrap_jspi_check.py parses the table above,
asserts 33 rows with the counts stated, every checklist
checkbox accounted for, and the divergence names present.
It runs no browser and claims no turn result.
