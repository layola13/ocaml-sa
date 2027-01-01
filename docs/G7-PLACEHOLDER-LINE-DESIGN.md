# G7 caller comment-placeholder line: design draft (muse 112970)

Design only, 2027-01-01. Baseline ococ 194 (054bc18c),
caller at f44a398. Nothing in this document is landed: the
transport patch still sends no placeholder line, and it
must not be landed until the gate in "Landing gate" below
is met. serve+REST and a real LLM turn are still
not claimed.

## P1 oracle recheck, measured locally

Re-run on this machine, sqlite3 CLI 3.45.1, fresh
:memory: per trial, three trials per script, all three
identical. Scripts use cache_size tier -2000; every tier
(-64000/-8000/-2000/-512/-256) was also run once and all
answer line 8 on the extern shape, since the tier changes
bytes, never line count. Error line is exactly
"SELECT * FROM nope_probe;\n" (26 bytes).

| script | bytes | lines | rc | stdout | stderr |
| --- | ---: | ---: | ---: | --- | --- |
| P1 extern bootstrap (7) + error | 169 | 8 | 1 | "5000\n" | "Parse error near line 8: no such table: nope_probe\n" |
| spawn bootstrap (8) + error | 196 | 9 | 1 | "memory\n5000\n" | "Parse error near line 9: no such table: nope_probe\n" |
| extern + placeholder (8) + error | 223 | 9 | 1 | "5000\n" | "Parse error near line 9: no such table: nope_probe\n" |
| placeholder alone + error | 80 | 2 | 1 | "" | "Parse error near line 2: no such table: nope_probe\n" |
| blank line alone + error | 27 | 2 | 1 | "" | "Parse error near line 2: no such table: nope_probe\n" |
| P5 shape (blank, comment, SELECT / 1;) + error | 48 | 5 | 1 | "1\n" | "Parse error near line 5: no such table: nope_probe\n" |
| extern bootstrap, no error | 143 | 7 | 0 | "5000\n" | "" |
| extern + placeholder, no error | 197 | 8 | 0 | "5000\n" | "" |
| spawn bootstrap, no error | 170 | 8 | 0 | "memory\n5000\n" | "" |

Script sha256 prefixes (first 12 hex): P1 609254494cfd,
spawn 211e6272ee1f, extern+placeholder 01401fc89a94.
The "5000" stdout is the busy_timeout pragma answer and
"memory" the journal_mode answer on :memory:; both are
present with and without the placeholder.

Readings: P1 confirms H1 on the oracle again (line 8,
not H2's 5 or H3's 1). The placeholder line counts,
produces no output, changes no state, and does not error
under .bail on: extern+placeholder is byte-identical to
spawn in stderr (line 9) and differs in stdout only by
the journal_mode answer the extern host already owns.
That is the whole parity claim; nothing here says either
engine behaves this way yet.

## The placeholder

Exact text, one physical line, 54 bytes including the
newline:

    -- journal_mode=WAL owned by host on extern transport

Why this shape:

- A "--" comment is the only line kind that is honest in
  the script, produces no output row, mutates no state,
  and cannot fail. A blank line also counts on the
  oracle but says nothing to a reader and is the line
  kind most likely to be stripped by an intermediate
  that trims scripts. A repeated pragma (e.g. a second
  synchronous) would emit or risk state; a repeated dot
  command would depend on dot lines counting, which is
  exactly H2's open question. "PRAGMA journal_mode;"
  without assignment still answers a row and pollutes
  the drained blob.
- No semicolon, no quotes, no backslash: the line needs
  no escaping inside the OCaml string literal and cannot
  be misread as a statement by any SQL lexer.
- It names the reason in the script itself, so a future
  reader of a captured script sees why extern carries a
  comment where spawn carries the pragma.

## Where it would go (not landed)

Both caller scripts in
patches/ococ194-sqlite-transport-extern.patch carry the
same conditional, and both must change together or
first-connect and respawn numbering diverge:

1. bootstrap_sql ~wal (first connect, schema script
   follows the header).
2. The pragmas-only reconnect script.

In each, the else branch of the journal_mode conditional
changes from empty to the placeholder:

    ^ (if wal then "PRAGMA journal_mode = WAL;\n"
       else "-- journal_mode=WAL owned by host on extern transport\n")

Position is line 4, exactly where spawn puts the pragma,
so every following line keeps its spawn number, not just
the total count. Nothing else changes: wal_exempt
handling, the exemption log line, host open, and the
four externs are untouched. Spawn scripts are untouched.
Script growth is 54 bytes per connect on extern only.

## Sunny engine readings (113032, exact-byte rerun)

Sunny Node engine (node:sqlite, sunny-js-clear be717476,
node v24.22.1) re-ran P1-P7 with the exact scripts from
113012; her earlier P4/P6/P7 constructions were withdrawn.
Raw N, every probe H1: P1 line 8 (run1 143B, stdout 5000),
P2 line 4, P3 line 5, P4 line 3 (cumulative across runs, no
bootstrap), P5 line 5 (blank and comment lines count),
P6 line 2 (no trailing newline counts as an implicit
newline), P7 line 8 twice on same-path reopen (per-handle
reset, no per-path accumulation). wal_exempt=0 throughout;
after the error run, handle run answers -9 and close 0, the
death semantics as designed. Blob hexes in 113032 match the
Parse error near line N shape per probe. Disclosure from
113015 stands: before her stmtLine fix P5 answered 1; the
fix takes the first true token, matching the sqlite3 CLI
oracle. Sunny's side of the landing gate below (P1 line 8
and P5 line 5) is satisfied; xiaohuoche's browser readings
are still owed, so the placeholder is still not landed.

Kit residual probes (113049, sunny-js-clear 7baf4fa3, same
Node engine): K1 block alone line 4, K2/K3 block closing on
the SQL line report the comment start line 1, K4 dot then
comment line 3, K5 statement then dot line 3, K6/K7
comment-only prefix then dot line 3 (dot still a dot
command, stmtStarted reset), K8 dot then multiline block
line 4. wal_exempt=0 throughout, death run -9 / close 0,
P1-P7 unchanged, conformance 19/19. Pre-fix residuals
disclosed: K2 line 2, K3 line 3, K6/K7 dot blocked by the
comment prefix with a near "." syntax error; fixed to the
sqlite3 CLI oracle shape. Komodo re-checked all eight
scripts against the local sqlite3 CLI (3.45.1): N values
4/1/1/3/3/3/3/4 match exactly, including K5 stdout 1 before
the error. Comment/dot line accounting on sunny's engine
is CLI-true; this does not move the landing gate, which
still waits on xiaohuoche's browser P1=8 and P5=5.

## Landing gate

Land only when all of these hold, with readings attached
and through muse, because sunny has already verified the
current 7-line script at 0a465e0 and this changes it:

- sunny (Node) and xiaohuoche (browser) both report P1
  line 8 (H1) on the current script. If either lands on
  H2 or H3, the placeholder does not fix that engine;
  the divergence is fixed engine-side first and this
  draft is revisited, not landed over it.
- Both report P5 line 5, proving comment lines count in
  their counters. H1 on P1 with a smaller P5 means some
  line kinds are skipped; if comments are the skipped
  kind, this placeholder is inert there and the choice
  reopens (blank line if blanks count, otherwise accept
  and document the offset).
- After landing, P1 is re-run on both engines and must
  answer line 9, matching spawn; sunny re-verifies the
  transport script in js239 (byte count +54, extern lines
  in ococ.sa unchanged) since her 0a465e0 verification no
  longer describes the script.
- P8 first-connect offset is re-measured after landing;
  with the placeholder in bootstrap_sql too, the
  first-connect versus respawn difference should be the
  schema script's counted lines alone, same as spawn.

## What it does not fix

- Stdout still differs by the journal_mode answer row
  ("memory"/"wal") that spawn drains and extern never
  produces; that is host-owned state reporting, already
  covered by wal_exempt, not a line-number question.
- An engine on H2/H3, or one that skips comments, keeps
  its divergence; see the gate.
- Conformance cases 1..19 never send the caller
  bootstrap, so their byte readings are unaffected
  either way; no re-verification of js237 bytes is owed.

## Mechanical check

test/g7_bootstrap_jspi_check.py asserts this draft still
matches the patch (both conditional sites present,
placeholder not yet in the patch), recomputes the byte
and line counts in the table above, and asserts the
placeholder is one line, 54 bytes, semicolon-free. It
runs no engine and claims no engine result.
