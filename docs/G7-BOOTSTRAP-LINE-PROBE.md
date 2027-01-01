# G7 bootstrap line-number probe design (muse 112959)

Memory-light section, 2027-01-01. Baseline ococ 194
(054bc18c), caller at 0a465e0. This designs the probe that
closes the one open byte question from sunny 112881: whether
caller-sent bootstrap/pragma lines count in the
session-cumulative error line number. It does not run either
engine; sunny (Node, js239) and xiaohuoche (browser) run it
and report raw readings. serve+REST and a real LLM turn are
still not claimed.

## What is already known

- Status 1 blobs read "Parse error near line N: ..." or
  "Runtime error near line N: ... (19)", N session-cumulative
  (sunny 112830, byte-verified 112881, cases 2 and 4..19).
- Case 16 error at line 1: no hidden internal bootstrap lines
  are counted before the first caller line.
- The conformance scripts never send the caller bootstrap, so
  112881 cannot answer whether caller-sent lines count.
- The caller never parses N; it strips empty lines and passes
  the text through. So this is a byte-identity question
  between engines and against spawn, not a correctness one.

## The caller scripts, exactly

Extern transport, pragmas-only connect (schema already
bootstrapped, patches/ococ194-sqlite-transport-extern.patch):
7 physical lines, each newline-terminated.

1. .bail on
2. .mode list
3. .headers off
4. PRAGMA synchronous = NORMAL;
5. PRAGMA busy_timeout = 5000;
6. PRAGMA cache_size = -N;   (tier-dependent N, always 1 line)
7. PRAGMA foreign_keys = ON;

Spawn transport inserts "PRAGMA journal_mode = WAL;" as
line 4, for 8 lines. First connect on either transport runs
bootstrap_sql instead: the same header and pragmas followed
by the full schema script, whose line count is not pinned
here, so no absolute prediction is made for first connect
(probe P8 measures it as a difference instead).

## Spawn oracle, measured locally

sqlite3 CLI 3.45.1 on this machine, fed the exact scripts
above plus one error line, 2027-01-01:

- spawn shape (8 lines) then SELECT * FROM nope_probe;
  answers "Parse error near line 9: no such table:
  nope_probe", rc 1.
- extern shape (7 lines) then the same error answers
  line 8, rc 1.
- blank line, comment line, and a two-line SELECT before
  the error: error at line 5. Blank and comment lines
  count; every physical line counts, dot-commands
  included.

So the CLI counts every caller-sent physical line. That is
the normative target (H1 below), and it exposes a parity
offset: even a perfect H1 extern engine answers line 8
where spawn answers line 9 for the same logical session,
because the journal_mode line is omitted on extern. See
"Parity offset" below; the probe must first establish which
hypothesis each engine implements before that is worth
fixing.

## Hypotheses

- H1 all-lines: every caller-sent physical line counts
  (dot, pragma, blank, comment), cumulative across runs on
  one handle, 1-based. CLI behaviour.
- H2 sql-only: dot-command lines do not count; pragma and
  SQL lines count, cumulative across runs.
- H3 bootstrap-excluded / per-run: the counter does not
  include the connect script, or resets each run, so the
  first error line of a later run is numbered within its
  own script. (112830's session-cumulative claim argues
  against per-run reset for ordinary runs; P4 tests it
  directly instead of trusting the claim.)

## Probes

Each probe: fresh handle, runs in order, error run is
exactly "SELECT * FROM nope_probe;\n" unless stated. Report
status, raw blob bytes, and handle fate after the error
(run answers -9, close answers 0 under death semantics).
Predictions are the N in "near line N".

P1 discriminator. Run 1: extern pragmas-only bootstrap
(7 lines above). Run 2: error line.
H1 predicts 8, H2 predicts 5 (4 pragmas + error), H3
predicts 1. All three distinct; this one reading
identifies the hypothesis.

P2 dot lines only. Run 1: the 3 dot lines. Run 2: error.
H1 predicts 4, H2 predicts 1, H3 predicts 1. Separates
dot counting from pragma counting if P1 lands on 5.

P3 pragmas only. Run 1: the 4 pragma lines. Run 2: error.
H1 and H2 predict 5, H3 predicts 1. Separates
bootstrap-exclusion from sql-only if P1 is ambiguous.

P4 cumulative across ordinary runs. Run 1:
"SELECT 1;\nSELECT 2;\n". Run 2: error.
Cumulative predicts 3, per-run reset predicts 1. No
bootstrap involved; tests the 112830 claim head-on.

P5 blank/comment/multi-line. Run 1:
"\n-- comment\nSELECT\n1;\n" (4 physical lines). Run 2:
error. H1 predicts 5. Any smaller number names which
line kinds the engine skips; report it, do not round it
to a hypothesis.

P6 unterminated final line. Run 1: "SELECT 1;" with no
trailing newline. Run 2: error. If the run boundary
implies a newline, error is line 2; if scripts concatenate
physically, the error shares line 1. Caller scripts are
newline-terminated today, so this is robustness, not a
gate; either answer is acceptable if both engines agree
and it is written down.

P7 respawn reset. After P1's error death, close, reopen
the same path, repeat P1. Counter reset per handle
predicts the same N as P1; a per-path or per-process
counter predicts a larger N. Caller respawns lazily after
every non-zero status, so this is the number users
actually see repeatedly.

P8 first-connect schema offset (serve level, no absolute
prediction). First real error after a first connect
(schema bootstrap) versus first error after a respawn
(pragmas-only, P1 shape): report both raw N values. The
difference is the schema script's counted lines under
whatever hypothesis P1 established. Do not predict it
from here; the schema line count is not pinned in this
repo.

P9 runtime error, same counter (optional). After the
7-line bootstrap, run
"CREATE TABLE p (a INTEGER PRIMARY KEY);\n" then
"INSERT INTO p VALUES (1);\nINSERT INTO p VALUES (1);\n"
as separate runs. H1 predicts the constraint error at
line 10 (7 + 1 + 2). Confirms parse and runtime errors
share one counter, as cases 5 and 13 suggest.

## Decision rule and reporting

- Both engines report P1..P7 raw (P8 at serve time, P9
  optional): exact scripts sent with byte counts, status,
  blob hex, N observed, wal_exempt, engine identity and
  version, handle fate. No summarised "matches" without
  the number.
- Acceptance: both engines observe the same N on every
  probe. H1 is the target because it matches the spawn
  oracle; if an engine lands on H2 or H3, that is a
  named divergence to fix engine-side, not a caller
  change, since the caller passes text through.
- If P5 or P6 surprises, the observed number stands as
  the reading; hypotheses get amended, readings do not.

## Parity offset (only if H1 confirmed)

Spawn answers 9, extern answers 8, same logical session,
solely because journal_mode is host-owned on extern and
its line is omitted. Options, in order of preference:
(a) caller sends a comment placeholder line where
journal_mode would sit on extern, keeping physical line
counts identical across transports — one-line patch,
honest in the script, no engine change; (b) accept and
document the 1-line offset in error text between
transports; (c) host counts a phantom line at open —
rejected, invisible state. Recommendation is (a), but it
is not landed in this section: it only makes sense once
both engines confirm H1, and it changes the caller script
sunny has already verified at 0a465e0, so it goes through
muse with the probe readings attached.

## Mechanical check

test/g7_bootstrap_jspi_check.py re-derives the 7-line
extern bootstrap and 8-line spawn shape from the patch,
recomputes every prediction above, and asserts the P1
predictions are pairwise distinct. It runs no engine and
claims no engine result.
