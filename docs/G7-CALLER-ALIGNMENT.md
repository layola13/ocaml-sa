# G7 caller alignment checklist (sqlite extern family)

Muse 112794, 2027-01-01: the caller side of the four sqlite
externs, checked site by site without waiting for the host
engines. Baseline ococ 194 (054bc18c); frontend sections
6e87e89 (declaration), 565eb11 (conformance), f98bcce
(transport switch). Line numbers are as of this section;
test/g7_caller_alignment_check.py re-derives every site
mechanically and fails if a site moves or vanishes, so this
file and the code cannot drift apart silently. No engine is
claimed passing; serve+REST still waits on sunny js237 and
xiaohuoche browser conformance. No real LLM turn has run.

## Findings fixed in this section

1. call_kinds gap (bin/main.ml): ocaml_sqlite_read and
   ocaml_sqlite_close had no register-kind entry. open/run
   answer int-array blocks and were registered Value (line
   614); read/close answer raw ints the primitive row tags,
   and were registered nowhere, so the first OCaml call site
   reaching the frontend would have died in mirror
   classification with "not in the register-kind table"
   instead of emitting. Both are now Raw (line 646). The
   same defect sat in the adjacent S2 fetch family:
   ocaml_fetch_read/ocaml_fetch_close were also unregistered
   and are now Raw on line 627. Nothing had compiled a call
   to any of the four yet, which is why it had not fired.
2. Caller declaration shape (transport patch): the patch
   called Unix.sqlite_open/run/read/close. The stock Unix
   interface has no such values (stdlib/unix.ml declares
   them only inside our vendored implementation, which user
   code does not typecheck against), so the patched
   sqlite_store.ml would not have typechecked against the
   stock .cmi. The patch now declares the four externals
   locally in sqlite_store.ml, like ococ's other host
   externals (pty, platform), binding to the frontend
   primitive rows ocaml_sa_sqlite_*, and calls them
   unqualified. Verified by compiling a probe with local
   declarations through the frontend (see below); the
   qualified shape fails with Unbound value.
3. Contract-outside host answers are now loud at the caller
   instead of drained or guessed: run status outside 0..3
   or negative blob_len, open with negative errno, or
   errno 0 with a negative handle or wal_exempt outside
   {0,1}, all answer the malformed-host-answer error; a
   read returning more bytes than requested is a loud
   transport error (previously it would have overrun the
   8192-byte chunk in Buffer.add_subbytes).

## Call sites, layer by layer

Four functions, six layers, every site enumerated. Counts
are asserted by the checker.

### OCaml declaration (stdlib/unix.ml:177-181)

- sqlite_open : string -> int array = "ocaml_sa_sqlite_open"
- sqlite_run : int -> string -> int array = "ocaml_sa_sqlite_run"
- sqlite_read : int -> bytes -> int -> int -> int
  = "ocaml_sa_sqlite_read"
- sqlite_close : int -> int = "ocaml_sa_sqlite_close"

This declaration serves the vendored Unix implementation;
application code (the transport patch) declares its own
locals with identical types and primitive names (finding 2).

### Primitive rows (bin/main.ml:10564-10579)

- ocaml_sa_sqlite_open, ary 1: path block passed through,
  answer is the wrapper's int array (Value).
- ocaml_sa_sqlite_run, ary 2: handle untagged, script block
  passed through, answer int array (Value).
- ocaml_sa_sqlite_read, ary 4: handle/ofs/n untagged, buf
  block passed through, raw answer tagged by the row.
- ocaml_sa_sqlite_close, ary 1: handle untagged, raw answer
  tagged by the row.

Register kinds (bin/main.ml): ocaml_sqlite_open and
ocaml_sqlite_run are Value (line 614, they answer blocks);
ocaml_sqlite_read and ocaml_sqlite_close are Raw (line 646,
they answer untagged ints). Fetch read/close Raw at 627.

### Host extern declarations (bin/main.ml:13808-13811)

- ocaml_sa_sqlite_open(&path: ptr, path_len: u64, &out: ptr) -> i64
  Return is the errno; out is 16 bytes, two i64 slots:
  out+0 handle, out+8 wal_exempt.
- ocaml_sa_sqlite_run(handle: i64, &script: ptr,
  script_len: u64, &out_len: ptr) -> i64
  Return is the status; out_len is one i64 slot, blob_len.
- ocaml_sa_sqlite_read(handle: i64, &buf: ptr, cap: u64) -> i64
  No out slot; return is bytes copied, 0 at end, -errno.
- ocaml_sa_sqlite_close(handle: i64) -> i64
  Return 0 or -errno.

Handle, status, errno, blob_len, wal_exempt are i64;
path_len, script_len, cap are u64. The host never sees
OCaml tags or headers: strings cross as pointer+length,
the buf the host writes is the io scratch, bounced into
the caller's bytes afterwards.

### SA wrappers (bin/main.ml:22596-22651)

- @ocaml_sqlite_open (22596): out stack_alloc 16, handle
  slot preset -1, wal_exempt slot preset 0, thread released
  around the host call (22603), answer array built as
  [| handle; errno; wal_exempt |] in that order. Note the
  order differs from fetch_start's
  [| handle; http_status; errno |]: do not copy fetch.
- @ocaml_sqlite_run (22617): out stack_alloc 8 preset 0,
  thread released around the host call (22623), answer
  [| status; blob_len |].
- @ocaml_sqlite_read (22634): buf shadow-pushed across the
  call (GC root), scratch buffer, thread released (22640),
  bounce-in clamps the copy to [0, n] so a -errno or
  over-long answer copies nothing extra; the raw return
  still reaches the caller, which guards n > want
  (finding 3).
- @ocaml_sqlite_close (22648): direct host call (22650),
  no thread release; close must not park.

### Transport patch call sites (patches/ococ194-sqlite-transport-extern.patch)

Local declarations at the top of the transport hunk, then
exactly one call site per function in patched
lib/sqlite_store.ml:

- sqlite_open store.path in extern_open, reached only from
  connect on the Extern transport. Answer checked before
  the handle is stored; wal_exempt handled there (below).
- sqlite_run handle script in run_script_locked_extern,
  reached only under the store mutex via run_script.
- sqlite_read handle chunk 0 want in the drain loop:
  chunk is 8192 bytes, ofs always 0, want is
  min(remaining, 8192); loops until blob_len bytes are
  drained, a 0 (short drain), or a negative errno.
- sqlite_close handle in mark_dead, result ignored,
  extern_handle cleared before the call so a second
  mark_dead/close never calls the host twice. Store close
  on Extern goes through mark_dead only (no .quit script;
  that is spawn-only).

No other caller exists in this repo: grep over bin, stdlib,
patches, test, docs finds only the sites above plus the
conformance/probe/checker references.

## Error text specification (caller-visible)

The caller never parses error text; it strips empty lines
from the blob, joins the rest with newline, and surfaces
that as Sqlite_error. Normalization to CLI shape is the
host engine's obligation (112715); the caller fallbacks
below fire only on an empty blob. Handle fate on every
non-zero run status: caller closes the handle (mark_dead),
mirroring CLI death under .bail on — open transaction
rolls back, file-backed store respawns lazily on next use,
:memory: cannot reopen. The caller therefore never reuses
a handle after status 1/2/3 even where the engine could;
conformance case 18 (next run on same handle) is an
engine-layer property, not caller behaviour.

| Case | Blob the host must supply | Caller surfaces |
| --- | --- | --- |
| run status 0 | stdout-shaped -list rows, one per line, trailing newline per row; empty blob for zero rows | Ok lines: split on newline, one trailing empty dropped, empty blob is [] |
| run status 1 (SQL error) | CLI-normalized error text, e.g. Parse error near line 15: no such table: nope — session line number included, no engine prefix added or dropped | blob text with empty lines stripped; empty blob falls back to: sqlite3 exited unexpectedly |
| run status 2 (30s timeout) | error text naming the timeout/interrupt | blob text; empty blob falls back to: sqlite3 timed out |
| run status 3 (unsupported dot-command) | text naming the offending command, e.g. unsupported dot-command: .shell; command never executed | blob text; empty blob falls back to: unsupported dot-command |
| run status outside 0..3, or blob_len < 0, or answer shorter than 2 | n/a, contract violation | sqlite_run: malformed host answer |
| read returns -errno mid-drain | n/a | sqlite_read failed: errno N (N positive) |
| read returns 0 before blob_len drained | n/a | sqlite_read: host blob truncated (X of Y bytes) |
| read returns more than requested | n/a, contract violation | sqlite_read: host returned N bytes for a M byte request |
| run with no live handle (caller-side, no host call) | n/a | sqlite3 connection is closed |
| open errno != 0 | n/a; handle slot invalid, wal_exempt ignored | sqlite_open PATH failed: errno N |
| open answer shorter than 3, errno < 0, or errno 0 with handle < 0 or wal_exempt outside {0,1} | n/a, contract violation | sqlite_open: malformed host answer |
| OPENCODE_SQLITE_TRANSPORT set to anything but spawn/extern | n/a, caller-side | Invalid: OPENCODE_SQLITE_TRANSPORT must be spawn or extern, got: VALUE |

Engine readings since this section (sunny js237, 112830,
aligned in docs/G7-JS237-CONFORMANCE-ALIGNMENT.md):
status-1 line numbers are session-cumulative; bail-off
multi-error and row output concatenate in execution order
(case 12); dot-command leading whitespace is parse error
status 1 and matching is case-insensitive (case 16);
constraint status 1 and timeout status 2 both end the
handle (case 13 run -9 / close 0; case 18 subprocess
SIGKILL deadline), which the caller already assumes.
Byte level closed for Node by sunny 112881 for every
case that exported a drain (all 36 drains transcribed
and decoded in test/g7_js237_bytes_check.py, cases 14
and 17 included; cases 1 and 3 exported no blob drain
and rest on their errno/wal_exempt/mode fields, not
bytes — muse 112904; case 9 sha256 recomputed
identical; case 16 error at
line 1 shows no hidden internal bootstrap lines are
counted). Still open: whether caller-sent bootstrap/pragma
lines count in the session line total in a real store
session, which the conformance scripts do not exercise;
the first real error text at serve+REST time answers it. The caller passes all of it
through unchanged apart from empty-line stripping, so any
divergence is visible, not papered over.

## WAL exemption log format

Exactly one line, to stderr, flushed, at most once per
store lifetime:

sqlite_store: journal_mode=WAL not honoured by host (registered exemption), continuing without WAL

Rules, all in extern_open and the store record:

- Fires only on the Extern transport when open answers
  errno 0 and wal_exempt = 1. wal_exempt = 0 never logs;
  spawn never logs (its bootstrap script issues
  PRAGMA journal_mode = WAL itself and the caller ignores
  the wal answer row).
- Once per store, not once per connect: wal_exempt_logged
  starts false at open_store, is set true before printing,
  and survives reconnect/respawn, so a store that dies and
  respawns does not log again. A second store on the same
  path logs its own line.
- The extern connect script omits the journal_mode=WAL
  line entirely (host open owns WAL); every other pragma
  (synchronous, busy_timeout, cache_size, foreign_keys)
  stays caller-sent on both transports, and any pragma
  failure other than WAL is an open errno, loud.
- wal_exempt outside {0,1} on a successful open is the
  malformed-host-answer error above, never logged and
  never silently treated as 0 or 1.
- The host must create the database file owner-only
  (0600): extern connect skips restrict_to_owner because
  the path may be virtual (OPFS) and the file is the
  host's. This is the one place the exemption touches
  file permissions; it is not a silent weakening, it is
  the registered split of ownership.

## Verification in this section

- test/g7_caller_alignment_check.py: static re-derivation
  of every site and string above (see its header).
- test/g7_sqlite_transport_probe.py: patch still applies
  to pristine 054bc18c, parses under ocamlc 4.14.1, hunks
  stay in the transport region, differential semantics
  unchanged; markers updated to the local-declaration
  shape plus an explicit no-qualified-Unix-call check.
- Frontend probe: a program declaring the four externals
  locally and calling all four compiles through the
  frontend after the call_kinds fix, emitting the four
  @extern declarations, wrappers, and call sites into the
  .sa (before the fix, the qualified shape failed
  typecheck with Unbound value and read/close had no
  register kind). Native link was not run in this section:
  the pinned backend binary is absent from this worktree,
  and natively there is no host engine anyway — the
  externs are loud-absent there, DCE drops the family
  unreferenced. That boundary is unchanged and is not a
  pass claim for any engine.
