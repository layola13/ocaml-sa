# Frontend emission design: ask externs (muse 113086)

Memory-light section, 2027-01-01. Design only: this draft
specifies how the frontend will emit the two confirmed ask
names (main session via muse 113079,
docs/JSPI-ENTRY-EXTERN-RULING.md) so that the frontend and
xiaohuoche's glue can be coded against one shape. Nothing in
this draft is emitted yet: bin/main.ml declares no ask extern,
stdlib/unix.ml declares no ask external, and the glue binds
neither name. A build not importing the two names must keep
reporting that implementation gap, not claim six bound
externs. Alignment verdicts stay
0 PROVEN / 8 PARTIAL / 20 UNPROVEN / 5 OUT-OF-SCOPE,
re-entrancy while parked is unproven
(docs/JSPI-REENTRANT-EXPORT-PROBE.md), serve+REST is not
claimed, a real LLM turn has not run, and the placeholder
line is still not landed. Those are unchanged by this draft.

The shape deliberately copies the fetch trio, the one
suspending family the frontend already emits end to end
(stdlib/unix.ml externals, bin/main.ml primitive rows, SA
extern table, SA wrappers ocaml_fetch_start/read/close):
string bytes cross as block pointer plus length, a fixed
16-byte out slot carries the fixed-size part of the answer,
the extern returns an i64 status, the wrapper brackets the
call with ocaml_thr_release / ocaml_thr_acquire, and on a
host with no such exit a call is loud, never a fake success.
Where ask differs from fetch it is exactly one place: the
answer is variable-length and produced by a human, so it
cannot be re-asked if the buffer was too small. The collect
mode below exists for that and nothing else.

## OCaml surface (stdlib/unix.ml, to be added)

    external permission_ask : string -> int array * string
      = "ocaml_sa_permission_ask"
    external question_ask : string -> int array * string
      = "ocaml_sa_question_ask"

Same standing as fetch_start in unix.ml: raw externals, no
raising wrapper in the frontend, the caller (the ococ seam)
maps status to its own semantics. The answer pair mirrors
u_accept's int array * string shape: the array is
[| status; detail |], the string is the answer payload,
empty unless status is 0. Status values are the transport
enum below, detail is host-supplied (errno or host code)
and 0 when there is nothing to add. The frontend never
parses the request or the answer: both are opaque byte
strings, JSON by caller convention, and the request must
carry the request id the host keys its reply matching on
(docs/JSPI-TURN-BOUNDARY.md, host-side pending state). The
payload fields themselves are lion's ococ semantics; this
draft pins the envelope, not the fields.

Primitive rows in bin/main.ml, beside the fetch trio rows:
ocaml_sa_permission_ask and ocaml_sa_question_ask, each
ary 1, calling the SA wrapper ocaml_permission_ask /
ocaml_question_ask with the request block unchanged (the
fetch_start row shape; strings cross as blocks, nothing is
untagged because there is no int argument). The wrapper
names go in the same call-kind list as ocaml_fetch_start,
not the Raw list fetch_read/fetch_close sit in, because the
wrapper answers a heap pair block, not a raw int. Getting
this list wrong is the call_kinds defect the caller-alignment
doc already recorded once; the probe below checks it.

## SA extern signature (bin/main.ml extern table, to be added)

Both names, identical shape:

    @extern ocaml_sa_permission_ask(&req: ptr, req_len: u64, &ans: ptr, ans_cap: u64, mode: i64, &out: ptr) -> i64
    @extern ocaml_sa_question_ask(&req: ptr, req_len: u64, &ans: ptr, ans_cap: u64, mode: i64, &out: ptr) -> i64

- req / req_len: request payload bytes. In mode 0 the host
  must copy them before its first await: the pointer is an
  OCaml block, the drain parks, a re-entrant synchronous
  export may allocate and the block may move, so the pointer
  is only valid until the host suspends. This is the same
  implicit rule fetch_start already relies on for url /
  headers / body; for ask it is stated because the park is
  human-length, not network-length.
- ans / ans_cap: answer buffer, the wrapper's io_scratch
  (non-heap, so no GC root question across the park). The
  host writes the answer bytes there before resolving the
  suspending call, never after.
- mode: 0 is ask (parks until the user replies), 1 is
  collect (below; must not ask again and must not park on
  the user). In mode 1 req is ignored and req_len is 0; the
  host must not read req, because the wrapper cannot promise
  the block address survived the park.
- out: 16-byte stack slot, out+0 is answer_len (status 0)
  or the needed length (status 1), out+8 is detail. The
  wrapper initialises both to 0 before the call, the
  fetch_start shape, so a host that writes nothing answers
  an empty payload with detail 0, visibly, not garbage.
- return: i64 transport status, the enum below. Not an
  errno: errno values are platform-shaped (WASI vs native)
  and protocol states must not collide with them, so errno
  travels in detail, status stays small and fixed.

Status enum, both externs:

| status | meaning | out+0 | out+8 |
|---|---|---|---|
| 0 | answered | answer_len, at most ans_cap | 0 |
| 1 | answer too big, retained host-side | needed length | 0 |
| 2 | host error | 0 | errno or host code |
| 3 | cancelled while parked | 0 | reason code, host-defined |

Status 1 is internal to the wrapper and never surfaces to
OCaml unless the collect call itself fails, in which case
that failure's status surfaces. Status 3 is reserved, not
invented semantics: interrupt is observed at step
boundaries (JSPI-1), so a host that cannot cancel an ask
simply never returns 3; a host that can must say so in its
report, and the caller decides what cancelled means. The
frontend never fabricates a verdict: a host with no ask
channel returns status 0 with a declined answer payload if
that is the caller's no-channel semantics (question tool,
JSPI-2 item 3), or status 2 loud; silently approving is
the one forbidden shape. Which of those two the seam wants
is lion's call, recorded as an open item below, not decided
here. An empty request (req_len 0 in mode 0) is a caller
bug and the host answers status 2 immediately; it must not
park on a request it cannot present.

## Why collect mode exists

The wrapper offers ans_cap 65536 first. A permission verdict
fits easily; a question answer is free text and might not.
If the answer exceeds the cap the host must not truncate it
(silent truncation of a user's answer is a wrong answer,
not a short one) and must not ask the user again. So on
status 1 the host retains the settled answer, keyed by
extern kind (permission and question are separate externs,
and asks of one kind are already serialized one at a time
by ask_mutex / question_mutex in the caller, JSPI-2 items
2-3, so at most one retained answer per kind can exist),
and the wrapper immediately re-calls the same extern in
mode 1 with ans_cap grown to the needed length. The host
copies the retained answer, drops it, and answers status 0.
A collect with nothing retained is status 2 loud, the same
loud-no-op shape as a reply to an unknown or settled id
(probe R5). Retained answers die with the turn: a host that
loses one settles the collect with status 2, never a hang
and never a re-ask. Needed lengths above 67108864 (64 MiB)
are not honoured: the wrapper answers status 2 with detail
EMSGSIZE-shaped host code 90 recorded raw, because an
answer that large is a host or caller bug, and growing
scratch to it would spend the memory budget this line is
trying to save. The 65536 initial cap and the 64 MiB ceiling
are this draft's numbers, open to muse/lion adjustment
before emission; the protocol does not depend on them.

## Wrapper algorithm (SA, to be added beside ocaml_fetch_start)

ocaml_permission_ask(req) and ocaml_question_ask(req),
identical bodies apart from the extern name:

1. n = ocaml_str_len(req); ans = ocaml_io_scratch(65536);
   out = stack_alloc 16, both slots stored 0.
2. thr_tok = ocaml_thr_release(); st = call extern
   (&req, n, &ans, 65536, 0, &out); ocaml_thr_acquire.
   This is the park. No heap pointer is dereferenced after
   it except through fresh allocation: req is not read
   again, ans is scratch, out is stack.
3. If st is 1: needed = load out+0; if needed exceeds the
   ceiling, finish as status 2 (above). Else ans =
   ocaml_io_scratch(needed), out slots re-zeroed,
   thr_release, call extern (&ans, 0, &ans, needed, 1,
   &out) with req_len 0 so the host reads no request bytes,
   thr_acquire. The collect call is under the same
   promising entry (api.callAsync) as the ask; it is listed
   in options.jspi.externs by virtue of being the same
   import name, no seventh name appears.
4. If st is 0: answer_len = load out+0, clamped to the cap
   actually offered, the ocaml_io_bounce_in rule, so a host
   that over-reports cannot turn into a heap overwrite. An
   answer_len above the cap on status 0 is additionally
   reported as status 2, not silently clamped into a
   truncated answer: clamp protects memory, the status
   tells the truth.
5. Allocate the answer bytes (ocaml_bytes_alloc answer_len,
   or 0 on any non-zero status), copy from scratch with
   ocaml_copy_bytes, root it on the GC shadow frame, then
   allocate the [| status; detail |] array and the pair,
   the ocaml_u_accept ending shape. Detail is load out+8
   on status 2/3, else 0.
6. Return the pair. No exception is raised in the wrapper
   for any status; raising, if wanted, is the caller's.

Serialization is the caller's, already true in ococ
(ask_mutex / question_mutex held across the ask). The
frontend adds no lock of its own. A second mode-0 ask of
the same kind reaching the host while one is parked is
therefore a caller bug, and the host answers it status 2
loud rather than queueing it silently host-side: queueing
belongs inside WASM state (JSPI-3 mutex rule), never in a
second host ask.

## Host contract (xiaohuoche glue, for the binding section)

- Bind under the frontend names ocaml_sa_permission_ask /
  ocaml_sa_question_ask; both already sit in the canonical
  six in options.jspi.externs (113079), so binding them
  changes no list. Report rename-vs-alias as with fetch.
- Copy req before the first await; write ans and out before
  resolving; settle exactly once.
- Reply matching by the request id inside the payload;
  unknown or settled id replies are loud no-op errors and
  leave the pending ask untouched (probe R5).
- An Always permission reply must be visible to the next
  authorize in the same drain (JSPI-2 item 2); that ordering
  is caller state, but the host must not resolve the ask
  before the reply export has recorded it (probe R4).
- Retain an oversize answer only until collect or turn end;
  collect with nothing retained is status 2; a second
  pending ask of the same kind is status 2.
- No ask channel: declined payload or status 2, per the
  seam's ruling; never a silent approval, never a hang.
- A lost resolver settles status 2 with detail, never a
  hang (JSPI-3 host-side pending state).

## Other backends and absence

Native hosts have no such exit: the externs are loud-absent
exactly like the fetch trio, and DCE drops the family when
unreferenced, so a program that never asks imports neither
name and pays nothing. The names are target-neutral: the C
and JS lines, if they implement an ask channel, bind the
same two names with the same signature and status enum, so
the frontend emission does not fork per backend. A
synchronous entry reaching either extern throws trying to
suspend without promising, by JSPI construction; that throw
is required behaviour (probe R6), not a defect to soften.

## Emission steps, in order, when this draft is approved

1. stdlib/unix.ml: the two externals with the comment block
   in the fetch_start style (suspending, promising entry
   only, loud-absent native, status enum summary).
2. bin/main.ml: two primitive rows beside the fetch trio;
   wrapper names in the ocaml_fetch_start call-kind list.
3. bin/main.ml: two @extern declarations beside the fetch
   trio in the extern table; two SA wrappers beside
   ocaml_fetch_start following the algorithm above.
4. test/g7_bootstrap_jspi_check.py: needles for the emitted
   shapes (extern signatures verbatim, mode and status
   constants, collect path) replacing this draft's needles.
5. Probe program declaring both externals locally and
   calling both, compiled through the frontend: the .sa
   must contain both @extern declarations, both wrappers,
   and both call sites. A second probe calling neither must
   contain neither import (DCE check).
6. Report with commit number, local only unless muse rules
   otherwise; sync xiaohuoche for the glue binding against
   the host contract above. Order unchanged: Cluster138
   first on her side, re-entrancy gates before segment B.

## Acceptance probes for the emitted shape

- A1 emission: probe above, both names in .sa with the
  exact signature; unreferenced probe imports neither.
- A2 small answer: mock host answers within cap; OCaml
  sees status 0 and the exact answer bytes, host asked once.
- A3 oversize answer: mock host answers over 65536 bytes;
  collect path returns the exact bytes, host ask count
  stays 1, no truncation, no re-ask.
- A4 host error: status 2 detail preserved verbatim, answer
  empty, no fabricated verdict.
- A5 loud shapes: collect with nothing retained, second
  pending ask of the same kind, empty request: all status 2,
  pending state unchanged.
- A6 park behaviour: probes R4/R5 park on the real ask
  extern (reply resolves exactly that id, Always visible to
  next authorize, unknown/settled replies loud no-ops).
- A7 GC pressure while parked (probe R8 shape): allocation
  from a re-entrant export during the park, answer bytes
  intact after resume, request copy rule honoured.

A2-A5 need only a mock host and can run before the real
glue binding; A6-A7 are the re-entrancy gates and keep
their existing standing. None of A1-A7 is a mock-turn or
real-LLM-turn claim.

## Mock-host probe results A2-A5 (muse 113098)

test/jspi_ask_mock_host_probe.py models the host contract
and the wrapper algorithm above in plain Python (host call
shape mirrors the extern, out slots i64, mode 0 ask /
mode 1 collect, status 0/1/2 with 3 reserved) and runs
A2-A5 against it: 50 checks, 0 failures, 2027-01-01.
A2: both kinds small answer status 0 exact bytes, asked
once, no collect; a cap-exact 65536-byte answer fits
without collect; the host's request copy is unaffected by
later mutation of the caller's buffer. A3: 65537-byte and
200000-byte answers return status 1, collect returns the
exact bytes (sha256 compared), ask count stays 1, collect
count 1, retained answer dropped, a second collect is
status 2. A4: host error status 2 with detail 111 verbatim,
answer empty, no collect, nothing retained or pending, and
the host answers the next ask normally. A5: collect with
nothing retained, empty request (never presented, ask
count untouched), and a second pending ask of the same
kind (threaded park; status 2, pending state unchanged,
the other kind proceeds meanwhile, the parked ask then
settles with its own answer) are all loud status 2. Two
wrapper guards ride along: needed above the 67108864
ceiling answers status 2 detail 90 without collecting, and
an over-reported answer_len on status 0 is status 2, not
a silently truncated answer. A truncation mutation of the
collect path was run as a negative control and failed A3
as required. Mock detail codes (EINVAL 22, EBUSY 16) are
the mock's errno-shaped choices; only detail preservation
is pinned by this draft. This proves the mock-host
protocol shape only: A1 emission, A6/A7 park behaviour,
glue binding, serve+REST and a real LLM turn remain
unproven and unclaimed, and the frontend still emits
neither name.

## Open items, not decided by this draft

- Payload fields for both requests and answers: lion's
  ococ semantics. The envelope requires a request id in the
  request; everything else is the seam's.
- No-channel mapping (declined payload vs status 2) per
  kind: lion/muse ruling before the seam codes against it.
- Initial cap 65536 and ceiling 64 MiB: this draft's
  numbers, adjustable before emission without protocol
  change.
- Cancelled (status 3) reason codes and whether any host
  offers cancellation at all: host report, caller mapping.
- Whether the seam wants a raising OCaml wrapper above the
  raw externals: caller-side, frontend stays raw like fetch.

Cross-refs: docs/JSPI-ENTRY-EXTERN-RULING.md (names, the
canonical six), docs/JSPI-TURN-BOUNDARY.md (JSPI-2 items
2-3, JSPI-3 pending state and mutex rule),
docs/JSPI-REENTRANT-EXPORT-PROBE.md (R4/R5/R6/R8),
docs/JSPI-MOCK-TURN-CHECKLIST.md (name gate). Where this
draft and the ruling table differ on a name, the ruling
table wins and this draft is fixed in the same commit that
notices.
