# JSPI entry and extern name ruling table (muse 113037, ask names confirmed 113079)

Memory-light section, 2027-01-01. This is the single ruling
table for the JSPI entry names and suspending extern names,
consolidating xiaohuoche's glue-source answers in 113033
(jspi worktree ccdc8e8, fetch surface uncommitted WIP there)
against the names the frontend actually declares and emits
(stdlib/unix.ml externals, bin/main.ml primitive rows and SA
extern table). It replaces guesswork in three places: which
entry the drain uses, which names go in options.jspi.externs,
and the ask names confirmed by the main session in 113079.
Naming only: it
closes no checklist item. Alignment verdicts stay
0 PROVEN / 8 PARTIAL / 20 UNPROVEN / 5 OUT-OF-SCOPE,
re-entrancy while parked is unproven
(docs/JSPI-REENTRANT-EXPORT-PROBE.md), serve+REST is not
claimed, and a real LLM turn has not run.

## Entry names

| name | ruling | status |
|---|---|---|
| api.callAsync(name, ...args) | the drain entry: WebAssembly.promising wrapper taking an arbitrary export name; unknown export throws loud (113033). The drain is invoked as api.callAsync(turn export name, ...) | resolved |
| api.mainAsync(...args) | alias only: exactly callAsync("main"). The probe Chrome evidence mainAsync=150 chose the main export; it is not a turn-entry requirement and the drain must not be coded against mainAsync unless the export really is main | resolved, alias |
| synchronous exports (admit, interrupt, permission/question reply, pending list) | stay synchronous, never reach a suspending extern; a sync entry reaching one throws trying to suspend without promising. Whether they may run while the drain is parked is the re-entrancy probe question, not settled here | shape resolved, re-entrancy unproven |

Every run report names the actual entry and export used;
"callAsync" alone without the export name is not a report.

## Canonical suspending extern list

options.jspi.externs lists the names the WASM actually
imports, exactly these six, no additions and no
substitutions (the two ask names confirmed by the main
session in 113079 joined the original four):

- ocaml_sa_fetch_start
- ocaml_sa_fetch_read
- ocaml_sa_fetch_close
- sa_time_sleep_ns
- ocaml_sa_permission_ask
- ocaml_sa_question_ask

The sanctioned alternative xiaohuoche named is jspi:true
wrapping everything. What is not sanctioned: an async host
function left unlisted and consumed as a synchronous value
(113033: unlisted, the Promise is not a sync value). The
ask names are confirmed (113079) and are in the six above;
implementation is still owed on both sides (frontend does
not emit them yet, glue does not bind them yet), so a build
that does not import them yet must report that gap rather
than claim six bound externs.

## Extern names, one by one

| name | ruling | status / who moves |
|---|---|---|
| ocaml_sa_fetch_start | canonical. Frontend SA extern: (&url: ptr, url_len: u64, &headers: ptr, headers_len: u64, &body: ptr, body_len: u64, &out: ptr) -> i64, parks until response headers; OCaml surface fetch_start in stdlib/unix.ml | declared and emitted by frontend; glue must bind under this name |
| ocaml_sa_fetch_read | canonical. SA extern: (handle: i64, &buf: ptr, cap: u64) -> i64, parks for the next body chunk, 0 at EOF, -errno on error/abort | declared and emitted; glue must bind under this name |
| ocaml_sa_fetch_close | canonical. SA extern: (handle: i64, abort: i64) -> i64; abort=1 cancels in-flight body (interrupt), abort=0 clean close | declared and emitted; glue must bind under this name |
| sa_fetch_start / sa_fetch_read / sa_fetch_close | not canonical: xiaohuoche's current glue names for the same three async host functions (113033). They do not bind to the frontend names, and listing them in options.jspi.externs wraps nothing because the WASM imports ocaml_sa_fetch_* | xiaohuoche renames or binds aliases under the frontend names before the mock turn, and the report says which; keeping sa_fetch_* as internal implementation names behind an alias is fine |
| sa_time_sleep_ns | canonical sleep import. SA extern: (ns: u64) -> i64 in bin/main.ml; the host wraps it suspending for long sleep and retry delay under the promising entry. Glue default is still the synchronous no-wall-clock model unless the caller supplies a suspending host (113033); short waits stay on the syncDelay 50ms boundary, never a Worker spin | resolved name; suspending supply is caller's |
| ocaml_sa_u_sleep_ns | not an import: the OCaml primitive name (u_sleep_ns in stdlib/unix.ml), implemented in SA over sa_time_sleep_ns. Listing it in options.jspi.externs wraps nothing | resolved, do not list |
| sa_task_sleep_ns | not the retry-delay path: a different glue declaration (113033). Do not substitute it for sa_time_sleep_ns and do not list it, unless emitted SA one day names it, which it currently does not | resolved, do not list |
| ocaml_sa_permission_ask | confirmed name (main session via muse 113079), komodo's proposal following the fetch trio prefix; separate extern from question ask (JSPI-2 items 2-3). No such extern in the glue yet and none emitted by the frontend yet | name resolved, both sides may code against it; implementation owed: frontend emit + glue bind |
| ocaml_sa_question_ask | confirmed name (113079), same standing as permission ask | name resolved, both sides may code against it; implementation owed: frontend emit + glue bind |

Other blocking surfaces the probe parks on (stdin, pty,
net, http-send in the alignment doc) have no names in this
table because neither side has declared suspending extern
names for them in the turn path; they enter the canonical
list only when a name is declared on both sides, never by
analogy with the fetch trio.

## Pre-run name check (mock turn gate)

Before segment A, the run report shows, verbatim:

1. entry used and export name (api.callAsync plus the turn
   export name, or the exact alternative actually used);
2. the options.jspi.externs list as passed, or jspi:true;
3. rename or alias: how sa_fetch_* became bound under
   ocaml_sa_fetch_*, or that it did not, which is a fail
   before the run starts, not a mid-turn surprise;
4. the WASM import names for the fetch trio, sleep and
   the two ask externs, matching the canonical six above
   (a build not yet importing the ask names reports that
   implementation gap explicitly); sa_fetch_* or
   ocaml_sa_u_sleep_ns appearing in the externs list is a
   name fail, reported as such, not worked around;
5. coi/sab readings, as before.

A name fail stops the run at the gate. It is not evidence
about JSPI, the fixture, or the turn, and must not be
reported as a turn failure.

## Fetch delivery 113113 does not yet bind (name + shape)

Xiaohuoche delivered a fetch section in 113113 (JSPI
worktree local 0e60842, parent ccdc8e8, not pushed):
sa_fetch_start(url, url_len, body, body_len) -> i64 handle,
sa_fetch_read(h, buf, cap) -> i64 bytes / 0 EOF suspending,
sa_fetch_close(h) -> i64 abort, host-side apiKey/headers
injection via options.fetchTransport (key not in WASM
memory, Chrome memKey=false), loud SA_FETCH_FAILED /
SA_FETCH_HTTP / SA_FETCH_BAD_HANDLE / SA_FETCH_UNAVAILABLE,
Node fixture segment A byte-exact and Chrome 159
BROWSER_OK total=147 want=147. That proves his transport
shape on his side; it does not bind to the frontend, for
two independent reasons:

1. Names are still sa_fetch_*, not the canonical
   ocaml_sa_fetch_* the WASM imports. A pure rename or
   alias under the frontend names is still owed, exactly
   as the pre-run name check above requires; his closing
   line that the frontend can align S2 to sa_fetch_* does
   not change the canonical list, which is fixed by the
   names already declared and emitted.
2. Shapes differ, so an alias alone is not enough:
   his start takes no headers block and no out slot
   (frontend: url + headers + body + out, parking until
   response headers, status/detail in out); his close
   takes no abort flag (frontend: abort 1 cancels,
   abort 0 clean close); his failures throw named JS
   errors (frontend read expects -errno, start expects
   status in out). Host-side apiKey injection is welcome
   and compatible, but the adapter must still accept the
   frontend headers block (or explicitly ignore it by
   ruling) and translate throw shapes into the out/-errno
   convention, never let a JS throw cross into SA as an
   unhandled trap shape.

So the owed piece is a thin adapter bound as
ocaml_sa_fetch_start/read/close over his sa_fetch_*
implementation, or a frontend change ruled by muse/lion;
until one lands, the name gate stays red and no mock turn
counts as bound. His full test_wasm was killed under
parallel load three times (373/444/329 ok, 0 FAIL) and is
not claimed green; Cluster138 rerun4 was still running in
113114. Evidence path he cited is on his machine, not
readable here, so the readings above are his report, not
komodo-verified.

## Fetch thin adapter landed (muse 113346)

Cluster138 done (xiaohuoche 551bf33) and G7 landed (f788fbc),
so muse 113346 dispatched the adapter to komodo. It lives at
scripts/wasm-browser/fetch-transport.mjs:
makeFetchExterns({ memory, transport }) returns exactly the
canonical ocaml_sa_fetch_start/read/close as async functions
bound over an injected sa_fetch_* transport, translating shape:
the headers blob is parsed and forwarded as a fifth argument
object to sa_fetch_start (a transport that cannot take it,
arity < 5 as in the current xiaohuoche shape, refuses a
non-empty blob with ENOSYS rather than dropping it; empty blob
works over either), out[0]=handle / out[1]=http_status,
close validates abort in {0,1} and releases via sa_fetch_close
either way, and transport throws never cross into SA:
SA_FETCH_HTTP lands its status in out[1] with handle -1 and
errno EIO, SA_FETCH_FAILED -> EIO, SA_FETCH_UNAVAILABLE ->
ENOSYS, SA_FETCH_BAD_HANDLE -> EBADF (negated on read/close).
Probe first, red then green: fetch-transport.test.mjs failed
with module-not-found before the adapter existed and passes
29 checks, 0 failures after, including the name gate (function
keys of the extern table are exactly the canonical three).

Name gate status: green at the adapter level in this repo.
Not yet proven: xiaohuoche's glue importing this adapter (or
an equivalent binding) in his tree and a mock turn running
through it; that integration reading is still owed and no
turn counts as bound until it lands.

Success http_status wired (xiaohuoche 113401, glue head
45f5e70): api.fetchTransport() returns the four-name object
{sa_fetch_start, sa_fetch_read, sa_fetch_close,
sa_fetch_status}, directly usable as the adapter transport;
sa_fetch_status(handle) is synchronous, BigInt handle in,
BigInt(http_status) out, throwing SA_FETCH_BAD_HANDLE for an
unknown handle, and close deletes the handle, so the adapter
reads status immediately after a successful start into
out[1]. Probe first red (out [7, 0] against expected
[7, 200]) then green: fetch-transport.test.mjs now
37 checks, 0 failures. Fallbacks keep the live handle and
out[1] reads 0 = unreported, not a claim of 200: transport
without sa_fetch_status, a throwing lookup (kept on
lastError), or an implausible status value.

## What remains open

- Fetch binding: adapter landed komodo-side (113346 section
  above) and success http_status wired via sa_fetch_status
  (113401); remaining is xiaohuoche glue importing it
  (api.fetchTransport() as transport) and the mock-turn
  integration reading, plus his full test_wasm run.
- Ask names: confirmed 113079, in the canonical six;
  implementation owed on both sides (frontend emit, glue
  bind) before any ask path can park. Frontend emission
  design draft (muse 113086): docs/JSPI-ASK-EXTERN-EMIT-DESIGN.md,
  design only, nothing emitted yet.
- Re-entrancy while parked: unproven, probe design in
  docs/JSPI-REENTRANT-EXPORT-PROBE.md, gates before
  segment B.
- Placeholder line: sunny side satisfied (P1=8, P5=5,
  be717476), xiaohuoche browser readings still owed,
  placeholder still not landed. Unrelated to names, listed
  so this table is not read as closing it.

Cross-refs: docs/JSPI-MOCK-TURN-CHECKLIST.md (fixture and
entry fixed points), docs/JSPI-CHECKLIST-PROBE-ALIGNMENT.md
(resolution addendum), docs/JSPI-TURN-BOUNDARY.md (S2
transport declaration). Where those docs and this table
differ on a name, this table wins and the other doc is
fixed in the same commit that notices.
