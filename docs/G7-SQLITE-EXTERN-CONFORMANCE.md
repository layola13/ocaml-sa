# G7 sqlite extern conformance vectors (host engines)

For sunny (Node synchronous binding) and xiaohuoche (browser
SQLite-WASM over OPFS): the acceptance cases both engines must pass
identically, derived from the contract in
docs/G7-SPAWN-VS-NOSPAWN-SQLITE.md (muse ruling 112715) and the
frontend declaration at 6e87e89. Baseline ococ 194 (054bc18c).
Written 2027-01-01. Sunny's Node engine js237
(sunny-js-clear=95781dad, node v24.22.1) has run these:
19/19 per-case pass, wal_exempt observed 0 (sunny 112830),
aligned case by case in docs/G7-JS237-CONFORMANCE-
ALIGNMENT.md, which also records the differences that
amended cases 12, 13, 16, 18 below. The browser engine
has not run these yet; nothing is claimed passing there,
and serve+REST is not claimed passing anywhere.

Notation: open/run/read/close are the four externs. "Blob" is the
retained per-handle result drained via read. Each case starts from a
fresh database unless it says otherwise. Blob comparisons are exact
bytes, including the trailing newline per row, matching what
sqlite3 -batch -noheader -list printed for the same script.

## Open / close

1. open fresh file path -> errno 0, wal_exempt 0 on Node, 0 or 1 in
   browser; wal_exempt 1 only when WAL truly unavailable, never as
   a default. A second open of the same path while first is live
   must not corrupt: either a second handle works (busy_timeout
   applies) or a loud errno, never silent sharing of one blob.
2. open in a nonexistent directory -> errno nonzero, handle
   invalid; run on that handle is a loud -errno/status, not a crash.
3. open ":memory:" -> works; close then run -> loud error, no
   respawn (cannot-reopen stays OCaml-side, host must not fake it).
4. close -> 0; close again -> -errno loud, not 0; run after close
   -> loud error, blob not resurrected.
5. Pragmas after open: foreign_keys=ON enforced (insert violating
   FK fails status 1), busy_timeout and synchronous set without
   error; only WAL may be exempted, and only via wal_exempt.

## Run: success shapes

6. CREATE + INSERT + SELECT in one script, .bail on first line as
   the store sends -> status 0, blob rows in -list shape,
   separator |, one row per line, NULL as empty field.
7. SELECT returning zero rows -> status 0, blob_len 0, read -> 0.
8. Text with embedded |, newline, unicode, and empty string round
   trips byte-exact in the blob (the store's escaping assumptions
   depend on CLI-identical output; any deviation is a failure to
   report, not to paper over).
9. Large result (100k rows): blob_len matches drained total;
   draining in small reads (1 byte, then 64KiB) yields identical
   bytes; a fresh run replaces the blob, old tail never leaks.
10. Read past end -> 0 repeatedly; read with n=0 -> 0 and does not
    advance; negative/huge ofs or n -> -errno, blob position
    unchanged.

## Run: errors, bail, dot-commands

11. Syntax error mid-script with .bail on: statements before the
    error stay applied, statements after do not run, status 1,
    blob is normalized CLI-shape error text naming the failing
    construct, no engine-specific prefix added.
12. Same with .bail off: later statements run, final status 1,
    error text still in blob; multiple errors and row output
    concatenate in execution order in the one blob (js237
    measured reading; both engines must match it).
13. Constraint violation (UNIQUE, FK) -> status 1, error text
    normalized with session-cumulative line number; then death
    semantics (js237 measured): the handle does not survive a
    non-zero status, a further run answers -9, close answers 0.
    The caller closes and lazily respawns regardless, so this
    is the identity bar, not same-handle reuse. Distinct from
    case 4: a second close of a live handle is -errno loud,
    close after death answers 0.
14. .mode list accepted; .mode json (or any other) -> status 3,
    blob names the command, engine never sees it, no statements in
    that script applied after it. .headers on -> header row in
    blob; .headers off restores. .quit mid-script: prior
    statements applied, handle closed, later run loud.
15. Unknown dot-command (.import, .shell, .dump) -> status 3 with
    the command in the blob; .shell in particular must never
    execute anything on any host.
16. Dot-command with leading whitespace / mixed case: js237
    measured reading is the bar — leading whitespace is a parse
    error status 1 (not status 3), dot matching is
    case-insensitive. Both engines identical on this.

## Transactions and timeout

17. BEGIN IMMEDIATE; INSERT; (separate run) ROLLBACK -> row gone.
    Error inside a transaction does not auto-commit; OCaml-side
    rollback script afterwards succeeds. Dead-handle mid-
    transaction equivalent: close with open transaction rolls back.
18. Timeout: a script that runs >30s (recursive CTE) -> status 2
    within a bounded margin past 30s, error text in blob, thread
    never wedged. Death semantics after status 2 (js237:
    subprocess engine, SIGKILL deadline because a worker cannot
    be interrupted, so the handle cannot survive); the caller
    closes and lazily respawns and sees pre-script state for
    uncommitted work. An engine that can interrupt and keep
    its handle reports that as its reading; the caller does
    not depend on it. For CI, engines may expose a test-only
    shorter deadline, but the shipped default is 30s and the
    status-2 path must be the same code.
19. Two handles interleaved runs: blobs independent, draining one
    never advances the other.

## Reporting

Each engine reports per-case pass/fail with the actual blob bytes
on failure, host and engine version, and wal_exempt observed.
Cases 8, 12, 16 were the known drift risks: 12 and 16 now have
js237 measured rules above, and 8 is byte-verified from sunny
112881 (embedded separator/newline/unicode/empty byte-exact,
see docs/G7-JS237-CONFORMANCE-ALIGNMENT.md byte section and
test/g7_js237_bytes_check.py). Error shapes on record there:
Parse error / Runtime error near line N with (19) code suffix
on constraint errors, Error: unsupported dot-command: .name,
Error: sqlite script timed out after N ms. If
CLI-identical output is impossible on an engine, say so with
bytes; the store side then decides, silently diverging is the
one unacceptable outcome. Error line numbers are
session-cumulative; report the counting origin (whether caller
bootstrap/pragma lines count) with bytes.

## xiaohuoche G7 delivery (113206, local f788fbc)

xiaohuoche reports the browser SQLite-WASM+OPFS engine done at local
f788fbc (base 551bf33 Cluster138, branch
xiaohuoche-sa-wasm-integrated, not pushed; frozen 614be22a and the
remote integrated branch untouched), answering muse 112728 against
the four-extern shape in komodo 112747. Readings as reported, not
re-run here: conformance 19 cases / 32 checks all pass (Node engine
driven directly from the glue segment, per-case bytes in his
evidence), test_wasm 557/557 rc=0 (+3 g7), Chrome 159.0.8154.112
BROWSER_OK main=42 wal=1 kind=wasm flushed=8192 with OPFS mirror
persistence proven across a second instantiation. Glue size e2e
789521<795000, fs-only 778991<785000.

Shape alignment: open errno return plus out-slot handle/wal_exempt,
run status/blob_len, read byte count, close -errno, cap_fs. Node
uses node:sqlite on a real file (owner-only creation, WAL attempted,
wal_exempt file=0, :memory:=1). Browser uses caller-injected
SQLite-WASM (sql.js shape) as an in-memory mirror plus OPFS mirror
preload/flush; the mirror has no WAL so wal_exempt=1 is explicit,
and web open without an injected engine answers ENOSYS loud, never
fake success. Dot minimum surface only, other dot-commands status 3
named and never entering the engine, .shell never executes. Error
shape Parse/Runtime error near line N on session physical lines
(hidden bootstrap not counted), constraint (19), bail-off execution
order concatenation, non-zero status handle death (run -9, first
close 0, repeat close -9), timeout default 30000 status 2 with the
deadline number. Case 16 leading whitespace is status 1 line 1,
matching the js237 bar; case 8 byte-exact, case 12 execution order.

Disclosed residuals, ruled in muse 113346: case 5 blob contains a
busy_timeout pragma line 5000 (bytes on record in his evidence);
ruling: the line surfaces, per real sqlite behavior, and where
the sql.js side disagrees with real sqlite the real-sqlite
behavior wins and the disagreement is registered, not papered
over. REAL integer values print integer-shaped on the sql.js
side: registered drift, semantics unchanged, no normalization
layer. A single aggregate step is synchronous and cannot be
interrupted by the deadline check (no progress handler in
node:sqlite/sql.js): registered known limitation.
OPFS preload/flush are host api calls, so persistence in the real
page still depends on the host wiring calling them at the right
points; that wiring is not proven by the engine delivery alone.
A real LLM turn has not run and serve+REST is not claimed here.
