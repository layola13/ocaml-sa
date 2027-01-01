# G7: host spawn semantics vs spawn-free sqlite (decision note)

Baseline: ococ 194 (tag v2.6.6-0.1.194, commit 054bc18c), read-only
source check 2027-01-01. This note is the promised first G7 step: the
two routes priced against the actual 194 code, for sunny/muse to rule.
No code changed, no route silently chosen. Note the name collision:
the spawn-transform gate G7 in docs/SPAWN-TRANSFORM.md (muse unlock
ruling for the fork-to-spawn frontend transform) is a different G7;
this one is sunny's serve+REST blocker (sqlite subprocess fork ENOSYS
on the JS line, same shape in the browser).

## The actual seam in 194

lib/sqlite_store.ml is 3,745 lines, 33 tables. Everything above the
transport is typed CRUD building SQL text; 25 files under lib/bin
reference Sqlite_store, and the low-level exec/query/query_one/exists
escape hatches have 100 call sites inside the module's own surface.
The transport is exactly one place:

- spawn (line 169): two cloexec pipes, Platform.Process.spawn of
  sqlite3 -batch -noheader -list <path>, stdin from one pipe,
  stdout+stderr merged into the other, exec failure written onto the
  output pipe so the first script reports it.
- run_script_locked (line 215): appends a sentinel SELECT with a
  hex-encoded unique marker, pumps both pipes nonblocking under
  Platform.Process.select with a 30s deadline, collects lines until
  the sentinel row. .bail on means a SQL error kills the CLI, so EOF
  before the sentinel is the error signal and the merged stderr text
  is the error message. Timeout kills the child.
- run_script (line 334): mutex around the above; scripts serialize.
- Lifecycle: file-backed store respawns lazily after death
  (ensure_open), :memory: cannot reopen and says so; schema bootstrap
  only on first connect (a respawn must not resurrect dropped
  tables); pragmas journal_mode=WAL, synchronous=NORMAL,
  busy_timeout=5000, foreign_keys=ON; close sends .quit.
  in_transaction is tracked in OCaml, BEGIN IMMEDIATE/COMMIT are
  ordinary scripts; a dead connection rolls back.

So the whole subprocess dependency funnels through one synchronous
function shape: run one script, return output lines or an error
string, serialized by a mutex the OCaml side already holds. That is
what makes route B narrow.

## Route A: host spawn semantics (general)

Give the JS/WASM host a spawn extern family: spawn(prog, argv, env,
cwd, stdio pipes) -> pid, plus wait/kill/exit-status and pipe fd
integration with select/epoll. On Node this is child_process; it
would unblock not just sqlite but shell tool, MCP stdio servers,
formatter, ripgrep — every Platform.Process.spawn caller (28 call
sites in lib at 194).

Costs and limits:

- Browser: impossible, full stop. No subprocess exists in a Worker.
  Route A does nothing for the browser line, which is the stated
  end shape; sqlite there still needs route B or nothing.
- Semantics surface is large and easy to get silently wrong: PATH
  lookup and shebang fallback (the R1 issue in SPAWN-TRANSFORM.md),
  exit-vs-signal status encoding, pipe close/EOF ordering, zombie
  reaping, kill escalation, env/cwd inheritance, fd numbering
  colliding with the host fd table. Each backend (JS, WASM-Node)
  would implement it separately and drift.
- Security posture changes: a general spawn extern is arbitrary
  program execution granted to generated code; the sqlite-only
  extern below is not.
- It does not remove the fork question on the frontend: ococ calls
  Platform.Process.spawn, but other fork shapes remain ENOSYS; the
  spawn transform gates (docs/SPAWN-TRANSFORM.md) still govern
  whether fork sites may be rewritten onto spawn.

Verdict: route A is eventually needed for shell/MCP-class tools on
Node-hosted backends, as its own gated design. As the unblock for
serve+REST it is the widest possible answer to the narrowest
possible question, and it leaves the browser exactly as stuck.

## Route B: spawn-free sqlite (narrow extern at run_script)

Replace only the transport: one host extern with the run_script
shape, e.g. ocaml_sa_sqlite_run(handle, script) -> lines | error,
plus open(path) -> handle and close(handle). The OCaml side keeps
mutex, sentinel logic can drop (host returns complete lines), typed
CRUD, schema, transactions-as-scripts, saved_messages cache — all
unchanged. Host implements with a real SQLite engine: Node-side a
synchronous binding, browser-side SQLite-WASM over OPFS sync access
handles in the Worker (synchronous, matching run_script; candidate
shape, not yet spiked by us — do not read as proven).

What must be preserved or explicitly re-ruled:

1. Real SQLite file format. The DB holds sessions, credentials,
   projects; a JSON/OCaml reimplementation (route B2) would break
   format compatibility with native ococ sharing the same HOME and
   is rejected here. Engine swap, not format swap.
2. Dot-commands: scripts contain .bail on, .mode list, .headers off,
   .quit. Host extern must consume/strip them with equivalent
   effect: bail-on-error becomes stop-at-first-error + error return;
   .quit becomes close. They must not reach the engine as SQL.
3. Error text: today the message is the CLI's stderr verbatim.
   Engine error strings differ in wording. Callers match on error
   constructors, but some text reaches users/logs. Needs a ruling:
   accept engine text, or normalize at the extern boundary.
4. WAL on OPFS: journal_mode=WAL may not be available or meaningful
   on OPFS sync handles; synchronous=NORMAL durability story
   changes. Pragma failures must be loud or explicitly waived per
   host, never silently ignored.
5. Death/respawn semantics collapse: no child to die; an engine
   error mid-transaction must roll back and clear in_transaction
   exactly as mark_dead does today. :memory: keeps its
   cannot-reopen error.
6. 30s timeout: a synchronous engine call cannot be preempted from
   the same thread. Native kills the child; host route needs either
   an engine progress-handler interrupt or an accepted no-timeout
   ruling with the risk stated (a pathological query wedges the
   Worker/serve loop).
7. restrict_to_owner and path rules (cli_path dash prefix) stay
   OCaml-side; OPFS path mapping is host-side and must not let the
   DB escape the origin sandbox.

## Recommendation

Route B first, scoped to the run_script seam, one declaration in
the frontend table like the S2 fetch trio, native hosts loud-absent
(DCE drops it). It unblocks sunny serve+REST and the browser store
with the same contract, keeps the DB format, and grants no general
execution. Route A stays a later, separate design for shell/MCP on
Node hosts, behind the existing spawn-transform gates; it must not
block serve.

## Ruling and contract (muse 112715, 2027-01-01)

Ruled: route B first, route A a separate later gate that does not
block serve. The four open points are settled as: error text
normalized to the current CLI shape; WAL-on-OPFS exemption
explicitly registered, not silent; the synchronous 30s timeout is
a loud error, never a hang; dot-commands consumed by the host
minimal surface. The frontend declaration landed with this ruling
(stdlib/unix.ml externs, primitive rows, SA wrappers in
bin/main.ml, same shape as the S2 fetch trio); the host engine
(Node synchronous binding, browser SQLite-WASM over OPFS sync
handles) is sunny/xiaohuoche side and is not claimed working.
Native hosts have no such exit: a call is loud, DCE drops the
family unreferenced.

Contract, exact shapes:

- ocaml_sa_sqlite_open(path) -> [| handle; errno; wal_exempt |].
  wal_exempt is 1 exactly when journal_mode=WAL could not be
  honoured on this host (the registered OPFS exemption); the
  caller logs it once at open. Every other pragma failure
  (synchronous, busy_timeout, foreign_keys) is an open errno,
  loud. :memory: keeps its cannot-reopen error OCaml-side.
- ocaml_sa_sqlite_run(handle, script) -> [| status; blob_len |].
  status 0 ok; 1 SQL error; 2 the 30s timeout fired — the host
  must interrupt the synchronous engine call (progress handler
  or equivalent) and answer status 2 with error text, never
  wedge the thread; 3 unsupported dot-command. The result blob
  stays host-side per handle: on success the stdout-shaped
  output lines (-list separator, one row per line, exactly what
  the CLI printed), on failure the error text normalized to the
  CLI shape the store already surfaces (the merged-stderr text,
  e.g. the parse/runtime error line, no engine-specific prefix
  added or dropped silently). Retaining the blob host-side is
  load-bearing: draining a large result must never re-run the
  script.
- ocaml_sa_sqlite_read(handle, buf, ofs, n) -> bytes copied,
  0 at blob end, -errno. Drains the retained blob in order;
  a fresh run replaces it.
- ocaml_sa_sqlite_close(handle) -> 0 or -errno. Equivalent to
  the .quit the store sends today; a run after close is a loud
  -errno, not a respawn (respawn policy stays OCaml-side).

Dot-command minimal surface, consumed by the host and never
passed to the engine: .bail on/off (stop at first error vs
continue, matching CLI), .mode list (the only mode the store
uses; any other mode is status 3), .headers off/on, .quit
(close semantics after the script's prior statements). Any other
dot-command is status 3 with the offending command in the error
blob. Bail-on is the store's shape: first SQL error stops the
script, status 1, statements already applied stay applied
exactly as with the CLI dying mid-script; transaction rollback
on error stays OCaml-side as today.

Transport swap (muse 112758, not waiting for engines):
patches/ococ194-sqlite-transport-extern.patch against pristine 194
lib/sqlite_store.ml, hunks confined to the transport region.
Caller selects transport by ?transport on open_store, overridden by
OPENCODE_SQLITE_TRANSPORT=spawn|extern (invalid value is a loud
Invalid error); default stays spawn because native hosts have no
extern exit, JS/browser packaging sets extern explicitly, spawn is
the retained fallback. Extern connect omits the journal_mode=WAL
script line (host open owns it and reports wal_exempt; caller logs
the exemption once per store) and skips restrict_to_owner (host
owns the file: OPFS sandbox, or engine-created file which the host
must create owner-only). On any non-zero run status the caller
closes the handle, mirroring CLI death under .bail on: transaction
rolls back, file-backed respawns lazily, :memory: cannot reopen.
Caller alignment (muse 112794): the patch declares the four
externals locally in sqlite_store.ml (the stock Unix interface
has no such values; a qualified call would not typecheck) and
guards contract-outside host answers loudly; every call site,
the error-text table, and the WAL log format are enumerated in
docs/G7-CALLER-ALIGNMENT.md and re-derived by
test/g7_caller_alignment_check.py.
Differential probe test/g7_sqlite_transport_probe.py: patch
applies to 054bc18c and parses; spawn CLI vs contract simulator
over a real engine agree byte for byte on Ok lines (insert/query
with NULL, embedded separator, unicode; error respawn; transaction
rollback; 20000-row drain), both error on bad SQL (CLI text carries
a session line number, e.g. Parse error near line 15: ...; engine
normalization to that shape is host-side), .shell rejected loud
and not executed, wal_exempt logged once, :memory: cannot reopen
on either. Connect pragma answer rows differ by design (spawn
answers the wal row, extern does not; caller ignores them). The
simulator is not sunny's Node engine or xiaohuoche's browser
engine; serve+REST stays blocked until an engine passes
conformance. Still open: the host engines themselves and route A.
No real LLM turn has run in the browser.
