# G7 sqlite extern conformance vectors (host engines)

For sunny (Node synchronous binding) and xiaohuoche (browser
SQLite-WASM over OPFS): the acceptance cases both engines must pass
identically, derived from the contract in
docs/G7-SPAWN-VS-NOSPAWN-SQLITE.md (muse ruling 112715) and the
frontend declaration at 6e87e89. Baseline ococ 194 (054bc18c).
Written 2027-01-01; no engine has run these yet, nothing here is
claimed passing.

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
    error text still in blob (define and document if multiple
    errors concatenate; both engines must match).
13. Constraint violation (UNIQUE, FK) -> status 1, error text
    normalized; connection still usable for the next run.
14. .mode list accepted; .mode json (or any other) -> status 3,
    blob names the command, engine never sees it, no statements in
    that script applied after it. .headers on -> header row in
    blob; .headers off restores. .quit mid-script: prior
    statements applied, handle closed, later run loud.
15. Unknown dot-command (.import, .shell, .dump) -> status 3 with
    the command in the blob; .shell in particular must never
    execute anything on any host.
16. Dot-command with leading whitespace / mixed case: match CLI
    behaviour or status 3, but both engines identical; record
    which.

## Transactions and timeout

17. BEGIN IMMEDIATE; INSERT; (separate run) ROLLBACK -> row gone.
    Error inside a transaction does not auto-commit; OCaml-side
    rollback script afterwards succeeds. Dead-handle mid-
    transaction equivalent: close with open transaction rolls back.
18. Timeout: a script that runs >30s (recursive CTE) -> status 2
    within a bounded margin past 30s, error text in blob, thread
    never wedged, next run on the same handle works and sees
    pre-script state for uncommitted work. For CI, engines may
    expose a test-only shorter deadline, but the shipped default
    is 30s and the status-2 path must be the same code.
19. Two handles interleaved runs: blobs independent, draining one
    never advances the other.

## Reporting

Each engine reports per-case pass/fail with the actual blob bytes
on failure, host and engine version, and wal_exempt observed.
Cases 8, 12, 16 are the known drift risks: if CLI-identical output
is impossible on an engine, say so with bytes; the store side then
decides, silently diverging is the one unacceptable outcome.
