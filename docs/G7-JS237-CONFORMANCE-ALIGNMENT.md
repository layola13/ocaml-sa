# G7 js237 conformance alignment (sunny Node engine)

Muse 112839, 2027-01-01: align the 19 conformance vectors in
docs/G7-SQLITE-EXTERN-CONFORMANCE.md case by case against
sunny's measured js237 result, record every difference on
disk, local commit only. Caller side is docs/G7-CALLER-
ALIGNMENT.md at 8c8c005. Baseline ococ 194 (054bc18c).

## Evidence and its limits

Sunny 112830 reports: sunny-js-clear=95781dad, conformance
19/19 per-case pass, node v24.22.1, wal_exempt observed 0,
log js237-audit/conformance.log (on sunny's side, not in
this repo). Three alignment points landed: host WAL, 0600
file creation, non-zero death does not keep the handle
alive. Error blobs carry session-cumulative line numbers
(example given: Parse error near line 6). Drift readings:
bail-off multiple errors and row output concatenate in
execution order; dot-command with leading whitespace is a
parse error status 1, dot matching is case-insensitive;
case 13 is reported under death semantics (constraint
status 1, then run answers -9, close answers 0).
Architecture: Node subprocess engine with a SIGKILL
deadline, because a worker cannot be interrupted (measured
on sunny's side).

Limit, stated plainly: 112830 carries per-case pass/fail
and the drift readings above, not per-case blob bytes.
Cases with no drift note below therefore rest on sunny's
19/19 claim; they are not independently byte-verified in
this section, and nothing here re-runs the engine.
serve+REST is still not claimed passing by either side,
and no real LLM turn has run.

## Per-case alignment

| Case | Vector | js237 measured (112830) | Verdict |
| --- | --- | --- | --- |
| 1 open fresh / second open | errno 0, wal_exempt 0 on Node, no silent blob sharing | pass; wal_exempt observed 0, host WAL, file created 0600 | aligned |
| 2 open in nonexistent directory | loud errno, run on bad handle loud, no crash | pass, no drift note | aligned on claim |
| 3 :memory: open, close, run | works; after close loud, no fake respawn | pass, no drift note | aligned on claim |
| 4 close, close again, run after close | 0, then -errno loud, blob not resurrected | pass; close-after-death answers 0 in case 13 reading, which is the death path, not a second live close | aligned, see case 13 |
| 5 pragmas after open | foreign_keys enforced, busy_timeout/synchronous set, only WAL exemptible via wal_exempt | pass; host WAL with wal_exempt 0, caller sends no journal_mode line on extern | aligned |
| 6 CREATE+INSERT+SELECT, .bail on | status 0, -list blob, NULL empty field | pass, no drift note | aligned on claim |
| 7 zero rows | status 0, blob_len 0, read 0 | pass, no drift note | aligned on claim |
| 8 embedded separator/newline/unicode/empty | byte-exact blob or report deviation | pass, no deviation reported | aligned on claim; known drift risk, bytes not in 112830 |
| 9 large result, small reads, blob replaced | blob_len matches drained total, old tail never leaks | pass, no drift note | aligned on claim |
| 10 read past end / n=0 / bad ofs or n | 0 repeatedly, n=0 no advance, -errno loud | pass, no drift note | aligned on claim |
| 11 syntax error, .bail on | prior statements applied, later not, status 1, CLI-shape error text | pass; error text carries session-cumulative line number | aligned, line-number rule now pinned (below) |
| 12 syntax error, .bail off | later statements run, final status 1, define multi-error concatenation | multiple errors and row output concatenate in execution order | drift risk resolved; vector amended to this reading |
| 13 constraint violation | status 1, normalized text, connection still usable next run | death semantics: constraint status 1, then run -9, close 0 | DIFFERENCE: handle does not survive; vector amended (below) |
| 14 .mode list / other, .headers, .quit | list accepted, other status 3 naming command, headers row toggles, .quit closes | pass, no drift note | aligned on claim |
| 15 unknown dot-command | status 3 naming command, .shell never executes | pass, no drift note | aligned on claim |
| 16 dot leading whitespace / mixed case | match CLI or status 3, both engines identical, record which | leading whitespace is parse error status 1; matching case-insensitive | drift risk resolved for Node; vector amended, browser must match status 1 here, not 3 |
| 17 transactions / rollback / close mid-transaction | rollback removes row, error does not auto-commit, close rolls back | pass, no drift note | aligned on claim |
| 18 timeout over 30s | status 2, error text, thread unwedged, next run on same handle works | pass under subprocess SIGKILL deadline; worker interrupt measured impossible | DIFFERENCE in mechanism: a SIGKILLed subprocess cannot keep the handle; vector amended to death semantics (below) |
| 19 two handles interleaved | blobs independent | pass, no drift note | aligned on claim |

## Differences and what changed because of them

1. Case 13 death semantics (measured, not inferred).
   The vector said the connection stays usable after a
   constraint violation. js237: status 1, subsequent run
   answers -9, close answers 0. This matches the caller
   already: any non-zero run status closes the handle,
   rolls back, and lazily respawns a file-backed store
   (docs/G7-CALLER-ALIGNMENT.md), so caller-visible
   behaviour is unchanged. The vector now states death
   semantics; xiaohuoche's browser engine must match
   run-after-death and close-after-death answers, or
   report the divergence with bytes. Note close-after-
   death answering 0 differs from case 4's second live
   close answering -errno; the two paths are distinct
   and both are now written down.
2. Case 18 timeout mechanism (architecture measured;
   handle fate follows from it). The vector asked for
   the next run on the same handle to work. js237 kills
   the engine subprocess at the deadline (SIGKILL)
   because a worker cannot be interrupted, so the
   handle cannot survive a status 2. Caller already
   closes on any non-zero status and respawns lazily,
   so this is caller-invisible. The vector now requires
   status 2 within a bounded margin, no wedged thread,
   and death semantics after timeout, instead of
   same-handle reuse. Whether the browser engine can
   interrupt and keep its handle is its own reading to
   report; the caller does not depend on it either way.
3. Case 12 concatenation defined. Bail-off: errors and
   row output interleave in execution order in one
   blob. The caller passes the blob through with empty
   lines stripped, so ordering is visible to the user
   exactly as produced. Vector amended from "define
   and document" to this rule.
4. Case 16 dot-command shape defined for Node.
   Leading whitespace before a dot-command is a parse
   error, status 1 (not status 3), and dot matching is
   case-insensitive, so an upper-case spelling is
   recognised as the command, not passed to the engine
   as SQL. Caller treats status 1 as death like any
   non-zero. Browser engine must match status 1 for
   the leading-whitespace form to be identical.
5. Error line numbers are session-cumulative. Status 1
   blobs name the line within the session, counting
   across runs (sunny's example: Parse error near
   line 6), not within the single script. The caller
   never parses this; it strips empty lines and passes
   the text through. Still open at byte level: whether
   bootstrap/pragma lines the caller sends on connect
   count in the session total is not stated in 112830,
   so xiaohuoche must report its counting origin with
   bytes before the two engines can be called byte-
   identical on error text.
6. WAL and permissions confirmed on Node: host owns
   WAL, wal_exempt observed 0, database file created
   0600 by the host. Caller side already skips
   restrict_to_owner and sends no journal_mode line on
   the extern transport, and logs the exemption line
   only on wal_exempt 1, so no caller change follows.

## What remains open

- Per-case blob bytes arrived in sunny 112881 and are
  byte-verified below for every case that exported a
  drain; cases 1 and 3 exported no blob drain, so they
  rest on their pass/errno/wal_exempt/mode fields, not
  on bytes (audit correction, muse 112904). The
  remaining byte question is
  only whether caller-sent bootstrap/pragma lines count
  in the session line total in a real store session
  (the conformance scripts do not send the caller
  bootstrap, so 112881 cannot answer it).
- xiaohuoche browser engine: same 19 cases, with
  wal_exempt observed, and the amended cases 12, 13,
  16, 18 as the identity bar.
- serve+REST over the extern transport: not run yet on
  either side; transport switch is landed caller-side
  (f98bcce, caller fixes at 8c8c005, unpushed), engine
  is landed sunny-side (95781dad). Neither side claims
  it passing, and no real LLM turn has run.

## Byte-level verification (sunny 112881)

Sunny re-ran the export (conformance-export.mjs, 19/19
PASS, node v24.22.1, SA_SQLITE_DEADLINE_MS=800 test
deadline) and sent every drain as len+hex (case 9 large
blob as len+sha256+head/tail 64B, truncation disclosed).
Verified here independently, not taken on claim:
test/g7_js237_bytes_check.py transcribes all 36 drains,
asserts every len matches its hex, decodes every drained
case except 9 against an explicit expectation (cases 14
and 17 included; an earlier revision checked those two
by len only, caught by muse 112904), records cases 1
and 3 as exported with no blob drain, and
recomputes case 9 from first principles (rows 1..100000,
one per line): len 588895, sha256
b2bc7d3f8b652d2ec96865b68ad8f80e22cca174abe1aed7889e242a747d590f,
head/tail 64B identical to the export, both drain caps
(65536 and 1) reporting the same blob, fresh run after
it answering only "fresh\n" (no old tail).

Decoded readings that matter caller-side:

- Case 6 blob "1|x\n|\n": NULL is the empty field,
  exactly the -list shape the caller splits on.
- Case 8 blob bytes 61 7c 62 7c 6c 31 0a 6c 32 7c 68
  c3 a9 6c 6c 6f 7c 0a ("a|b|l1\nl2|héllo|\n" in UTF-8):
  embedded separator, embedded newline, unicode and
  trailing empty field all byte-exact, no escaping
  added by the engine. The named drift risk is closed
  for Node; browser must produce these same bytes.
- Case 12 blob is the execution-order concatenation
  byte for byte: "Parse error near line 2: no such
  table: nope1\nmid\nParse error near line 4: no such
  table: nope2\nend\n" (100 bytes).
- Error text shapes, now on record: parse errors read
  "Parse error near line N: ...", runtime/constraint
  errors read "Runtime error near line N: ... (19)"
  with the sqlite result code in parentheses (case 5
  FK line 7, case 13 UNIQUE line 3). Status 3 reads
  "Error: unsupported dot-command: .mode" (likewise
  .import/.shell/.dump). Status 2 reads "Error: sqlite
  script timed out after 800 ms" under the test
  deadline; the shipped 30s deadline will name its own
  value in the same shape. The caller strips empty
  lines and passes all of this through unchanged, so
  no caller change follows; these exact shapes are the
  identity bar for the browser engine.
- Line-number origin evidence: case 16's leading-space
  dot error is "near line 1", so the engine counts no
  hidden internal bootstrap lines before the first
  user line. Whether caller-sent bootstrap/pragma
  lines (sent as a real run on connect) increment the
  session total is still not answered by these bytes,
  because the conformance scripts do not send the
  caller bootstrap; it stays open for serve+REST time,
  where the first real error text will show it.
- Case 14 drains decode to "", "Error: unsupported
  dot-command: .mode\n", "a\n7\n" (headers on) and
  "'pre'\npre\n" (10 bytes, .quit leg); case 17 drains
  decode to "", "", "0\n", "", "0\n" (rollback and
  close-uncommitted both leave count 0). Both are now
  asserted byte for byte, not len only. Case 19
  partial read cap=2 answers "A1" then drain "\n",
  second handle "B2\n": blobs independent at byte
  level, partial-read position per handle.

Caliber, corrected per muse 112904: cases 2 and 4..19
are byte-verified for the Node engine from the exported
drains, except the interiors of the case 9 blob
(sha256-pinned instead). Cases 1 and 3 exported no blob
drain in 112881 — case 1 rests on errno0, wal_exempt0
and mode0600, case 3 on errno nonzero, handle -1 and
run loud — so neither is byte-verified here, and any
earlier "every case 1..19 byte-verified" wording was
overstated. The caller-bootstrap counting question
above also remains open. serve+REST is still not
claimed passing, and no real LLM turn has run.
