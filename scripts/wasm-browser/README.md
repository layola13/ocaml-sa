# WASM browser host skeleton (2026-12-30, no-SAB ruling)

Server version first is proven (CI linear 54.75MiB, --version/--help exit0).
Browser line per user 2026-12-30 13:27, with the same-day ruling: no
SharedArrayBuffer. No crossOriginIsolated / COOP / COEP requirement.

Shape (pinned before parallel work):
- Main thread: page + terminal UI only. Sends argv, initial winsize and
  stdin bytes to the worker via postMessage; renders stdout/stderr posts.
- Worker: owns the wasm instance, OPFS sync access handles for the FS
  externs (FS 23 semantics table), compileStreaming +
  instantiateSaWasm(bytes|Module) glue entry (xiaohuoche cluster115,
  remote head 646edb76).
- stdin without SAB: main pre-posts input bytes, worker buffers them in a
  queue; the synchronous guest read drains the buffer and returns EOF
  (0 bytes) when empty. That is exact for --version/--help and batch
  runs. Interactive TUI input that must block mid-run cannot block on
  the main thread without SAB: it needs a guest poll/select shape or
  pre-queued input, stated as a limitation, never faked as blocking.
- winsize: passed at start, updates posted as messages and read by the
  guest on its next query; no synchronous roundtrip.
- HOME lives in OPFS so history/config persist across reloads.

Acceptance gates:
1. Starts in a plain page context: no COOP/COEP headers needed.
2. OPFS write/read roundtrip, survives reload.
3. ococ --version/--help in Chrome exit0 (BROWSER_OK).
4. Memory reported split: linear span / nonzero pages / browser RSS.

FS layer (browser-opfs-fs23-static, 2026-12-30): opfs-fs.mjs
implements the FS 23 extern surface (open/exists/stat/lstat/fstat,
dir entries snapshot, dup/dup2/fcntl/pipe, seek/truncate/sync,
rename/mkdir/rmdir/remove, canonicalize, cwd, winsize/isatty shapes)
with the semantics table's return conventions. OPFS traversal and
createSyncAccessHandle are async while guest externs are synchronous,
so the worker preloads the OPFS tree at start and keeps a sync handle
per existing file (writes go through synchronously); files/dirs
created during the run queue an async persist drained by flushAsync()
after main returns. Symlinks/hard links refuse loudly (ENOSYS, OPFS
has none), NONBLOCK open refuses EINVAL, O_PATH gives a metadata fd.
host.mjs takes opts.makeFs for this override; the server/CI path
passes none and is unchanged. Refusal messages format the refused
value through a never-throwing bounded describeValue
(browser-opfs-fs-refuse-value-format-funnel): bare JSON.stringify
on a BigInt/circular preload cap or winsize return (or a throwing
toJSON) used to escape raw with no SA_BROWSER_OPFS code, the same
shapes in an entry name, getSize() return or entry kind were
masked as a generic walk failure, a Symbol read as undefined (or
vanished from the winsize object), a huge name/key/kind entered
unbounded, and U+0085/U+2028/U+2029 entered raw forging log lines;
errText is likewise never-throwing, bounded and line-break-escaped.
Self-test with a fake OPFS tree:
node scripts/wasm-browser/opfs-fs.test.mjs (711 checks).

Sleep (2026-12-30, Cluster117 shape): guest poll-class sleeps are a
fixed 10ms and go through the glue syncDelay (cap 50ms, sleep.mjs);
whole second-class sleeps (Thread.delay, no-signal sleep/select)
throw SA_SYNC_DELAY_CAP before waiting — loud unsupported, never
silently truncated or chunked busy-wait. The shared host takes
opts.sleepMs for this; its server default now waits the full
request (the old silent 10s cap is removed). A malformed request
(NaN/undefined/non-number ms) or malformed glue (non-object,
array, or syncDelayMs present but not a function) refuses
SA_BROWSER_SLEEP instead of reading as a completed no-op or
silently degrading to busy-wait. Self-test:
node scripts/wasm-browser/sleep.test.mjs (24 checks). The validated
syncDelayMs is captured at construction
(browser-sleep-glue-capture-shape): re-reading it per call let a
post-construction mutation or deletion silently downgrade to the
local busy-wait, bypassing the construction shape check.

Gate harness (browser-gate-harness-static, 2026-12-30): gate.mjs is
the pure BROWSER_OK verdict — opfs-ok, instantiated, exit rc0 and stdout
matching the expected banner must all hold; error or timeout prints
BROWSER_FAIL with the missing stages named. index.html feeds worker
messages through it (120s default timeout, timeoutMs query override).
The worker flushes OPFS persist queue on the error path too, and the
exit message's linearMiB is read after main (linearBeforeMiB keeps
the pre-main snapshot). Self-test:
node scripts/wasm-browser/gate.test.mjs (80 checks).

Worker protocol (browser-worker-protocol-static, 2026-12-30):
protocol.mjs is the main-thread message boundary — every message
validated, idle/running/done state machine, one start per worker.
Unknown types, duplicate start, stdin/winsize after exit, junk
stdin (number/object, previously swallowed into zero bytes),
non-positive or non-integer winsize, and missing/empty
wasmUrl/glueUrl/hostUrl or malformed argv all throw
SA_BROWSER_PROTOCOL, which the worker posts as error (gate:
BROWSER_FAIL) instead of silently ignoring. A refused start leaves
the worker idle so a corrected start can run. The worker also
checks the wasm fetch response ok before compileStreaming, so a
404 names URL and status instead of a bare MIME error. Message
shapes are exact: unknown fields refuse by name (a typo'd stdinn
used to drop pre-queued input silently), start URLs follow the
query rule (relative/http/https, no whitespace or control), argv
refuses control characters, and the stdin queue is capped at
262144 bytes (over-cap posts refuse whole, nothing partially
queued; unreadStdin is exempt, those bytes were already admitted).
Winsize shapes are exact too: unknown inner fields (col for cols)
and array winsize refuse by name instead of silently keeping the
read size, and the exported DEFAULT_WINSIZE is frozen so no
importer can rewrite every new protocol's initial size. The start
winsize no longer aliases the protocol's internal size either:
mutating the returned start.winsize after handle used to rewrite
the internal size to unvalidated values with no winsize message;
the two now hold separate copies.
Self-test:
Array messages refuse at both message boundaries too
(browser-message-array-shape-loud): typeof [] is object, so an
array carrying type/data used to queue stdin in protocol.mjs and
an array carrying the opfs-ok fields used to set the gate's
opfsOk; main.mjs makeLogSink likewise accepted an array element.
All three now refuse (gate: BROWSER_FAIL malformed; protocol:
SA_BROWSER_PROTOCOL; main: SA_BROWSER_MAIN), good shapes
unchanged.
node scripts/wasm-browser/protocol.test.mjs (91 checks).

Probe query (browser-query-static, 2026-12-30): query.mjs is the
main-thread boundary mirroring protocol.mjs — index.html no longer
parses location.search inline. arg is allowlisted (--version/--help)
with the gate expectation derived from it, timeoutMs must be an
integer in 1000..600000 (negative armed an immediate false timeout,
huge values overflow the browser timer, junk silently defaulted),
wasm/glue/host must be non-empty relative/http(s) URLs, cols/rows go
through the protocol winsize rule, stdin is capped, and unknown or
duplicate parameters refuse instead of being ignored. Violations
throw SA_BROWSER_QUERY and the page prints BROWSER_FAIL. Self-test:
node scripts/wasm-browser/query.test.mjs (48 checks). The input
itself must be a string or URLSearchParams: a plain object or empty
array used to read as an empty query and silently run the default
probe, and a tuple array threw a bare TypeError with no code.
Refusal messages format the refused value through a bounded funnel
(browser-query-refuse-value-format-funnel): a huge unknown key, arg,
timeoutMs, URL or scheme used to enter unbounded, and a refused
value carrying U+0085/U+2028/U+2029 put that raw line-break
character into the message (JSON.stringify leaves all three
unescaped), forging a log line through the error path; the funnel
bounds at 500 chars and escapes the three as \uXXXX literals.

Glue contract (browser-glue-contract-static, 2026-12-30):
contract.mjs pins the glue/host/api shapes the worker was trusting
blindly. The entry point is instance.exports.main, the shape the
server path proves; the old api.main-or-rc0 silently skipped the
guest entirely when only the instance shape existed and still
reported exit rc=0. Glue missing instantiateSaWasm or host missing
makeOcamlSaHost now refuses SA_BROWSER_CONTRACT naming the module
and export instead of a bare TypeError, a junk syncDelayMs refuses
instead of falling back, capabilities pass as the third
instantiateSaWasm argument mirroring the server default trio, linear
memory is re-read fresh (grow detaches the old buffer), and exit
codes must be integers whether they arrive as the main return
value, a thrown exitCode property, or the glue-wrapped message
tail (the wrap drops the property, server-proven). Capabilities
match the server rule too (browser-capabilities-parity-loud):
duplicate names refuse like run-mem-lib checkGlueModule, and a
blank or whitespace-padded name refuses instead of matching no
capability silently; instantiateGuest in host-glue.mjs applies
the same rule at its boundary. The glue argument itself must be a
module-shaped object (browser-capabilities-glue-shape-loud):
undefined/a string/a number/an array used to fall through to the
default trio, silently rewriting the guest capability surface.
The sibling boundaries hold the same shape rule
(browser-contract-module-shape-loud): glueEntry/hostEntry refuse
an array module even with the entry function hung on it, mainOf
refuses an array api or array instance.exports, and linearMiB
refuses a fractional byteLength instead of computing a memory
account from a fake buffer. The nested layers hold it too
(browser-contract-nested-shape-loud): an array instance or array
memory refuses even with exports/buffer hung on it, and the buffer
must be a real ArrayBuffer, so a plain object carrying only
byteLength no longer computes a memory account; instantiateGuest
refuses an array instance the same way. The exported
DEFAULT_CAPABILITIES is frozen (browser-exported-constants-frozen):
a mutable export let any importer push a capability that
capabilitiesOf({}) then handed the guest. Refusal messages
format the refused value through a never-throwing bounded
describeValue (browser-contract-refuse-value-format-funnel):
bare JSON.stringify on a BigInt/circular requiredCapabilities
(itself or an element, or a throwing toJSON) and on a circular
main return or thrown exitCode used to throw a raw TypeError
with no SA_BROWSER_CONTRACT code and mask the refusal, and a
Symbol read as got undefined (null nested in the caps array);
nested BigInt/Symbol/function elements are now named.
Self-test: node scripts/wasm-browser/contract.test.mjs (73 checks).

Gate messages (browser-gate-messages-static, 2026-12-30): the
worker-to-main direction is validated like every other boundary.
gate.mjs used to trust whatever the worker posted: unknown message
types were silently ignored, stdout/stderr payloads were
string-coerced into the banner check, opfs-ok/instantiated lit
their stages with no fields checked, and an exit with no
linearMiB/persisted, a non-integer rc, or memory readings that
shrink (wasm memory only grows) still read BROWSER_OK. Now every
message is checked against the shape worker.mjs actually posts —
probe string, winsize, fs counts, finite non-negative linearMiB
reconciling between instantiated and exit, integer rc, persisted
count — duplicates and out-of-order stages refuse, guest output is
capped (1M chars), makeGate options are exact too (a typo'd expct
refused instead of silently dropping the banner check), an OPFS flushError on the error path surfaces in
the verdict instead of vanishing, and index.html truncates its log
lines the same way. Self-test:
node scripts/wasm-browser/gate.test.mjs (80 checks).

Fetch/import (browser-fetch-static, 2026-12-30): fetch.mjs is the
wasm acquisition boundary. The worker used to check resp.ok only,
so a 200 text/html SPA-fallback page reached compileStreaming and
failed naming neither URL nor actual content type; glue/host bare
dynamic imports likewise did not say which trio member or URL was
broken. Now content-type must be application/wasm (parameters/case
tolerated) or the fetch refuses SA_BROWSER_FETCH naming the actual
type before the compiler sees it, HTTP/network/compile failures
name stage and URL with the original error as cause, glue/host
import failures name role and URL, and a missing compileStreaming
refuses instead of silently buffering the whole ~100MB wasm (the
memory this line exists to save). Shapes are exact here too
(browser-fetch-shape-loud): URLs follow the query/protocol rule
(relative/http/https, no whitespace/control) at this boundary as
well, unknown deps fields refuse by name instead of vanishing into
the globals fallback, ok/status must reconcile, a throwing
headers.get wraps with cause, and import roles refuse whitespace.
Arrays refuse at the three return boundaries too
(browser-fetch-array-shape-loud): typeof [] is object, so an array
carrying ok/status/headers passed as a response, an array as the
compiled module, and an array as an import namespace; all three now
refuse by name, function-shaped namespaces still return. Refusal
messages format the refused value through a never-throwing bounded
describeValue (browser-fetch-refuse-value-format-funnel): bare
JSON.stringify on a BigInt/circular url/deps/role or resp.ok/status
threw raw with no SA_BROWSER_FETCH code and masked the refusal, a
Symbol read as got undefined, and errText leaked a hostile error's
throwing message getter; all now refuse coded and bounded.
Self-test:
node scripts/wasm-browser/fetch.test.mjs (50 checks).

OPFS probe (browser-opfs-probe-static, 2026-12-30): opfs-probe.mjs
is the root-acquisition and roundtrip-probe boundary, extracted
from worker.mjs. navigator.storage, the root (including the
values() the FS preload walks), the probe file handle and both
sync handles are shape-checked, so a browser without OPFS fails
naming the stage (SA_BROWSER_OPFS, cause kept) instead of a bare
TypeError or a silent in-memory HOME. Sync handles close in
finally on every path — a leaked OPFS sync handle keeps the
file's exclusive lock for the worker's life and the preload
opening the same file would hit it — and the probe size must be
exactly 7 after truncate, after flush and before the read
allocation, so a truncate that did not take or a stale large
probe file cannot turn the probe into an arbitrary allocation.
Short write/read counts and roundtrip mismatch name the actual
values. Array shapes refuse at all four boundaries (storage, root,
file handle, sync handle): typeof [] is object, so an array
carrying the methods used to pass every check and run the probe
to opfs-ok. Refused sizes, write/read return counts, read-back
text and error text format through a never-throwing bounded
funnel (browser-opfs-probe-refuse-value-format-funnel,
2026-12-31): a BigInt/circular getSize() return or a Symbol
write return used to mask the specific refusal as a generic
probe failure, huge values entered unbounded, U+0085/U+2028/
U+2029 entered raw, and a throwing message getter escaped
with no code. Self-test:
node scripts/wasm-browser/opfs-probe.test.mjs (57 checks).

OPFS preload/flush (browser-opfs-fs-preload-flush-static,
2026-12-30): preloadOpfs is transactional — entry names/kinds and
handle shapes are checked (a slash or .. name cannot escape the
guest tree, unknown kinds refuse), getSize() must be a
non-negative integer within per-file (64MiB) and total (128MiB)
caps before anything is allocated by it, entry count and depth
are capped, and a failure closes every sync handle opened this
round and commits nothing (no half-loaded HOME, no leaked locks).
flushAsync dequeues an op only after it succeeds: a failure names
op and path (SA_BROWSER_OPFS, cause kept) and keeps the failed
and remaining ops queued for retry instead of the old splice-first
silent drop; write handles close in finally, short writes and
persisted-size mismatch refuse, remove tolerates only
NotFoundError, and queued ops with no preloaded root refuse
instead of reporting persisted. Self-test:
node scripts/wasm-browser/opfs-fs.test.mjs (711 checks).

OPFS extern boundary (browser-opfs-fs-extern-static, 2026-12-30):
the extern surface itself is validated the same way. Dup/dup2/
F_DUPFD_CLOEXEC are true aliases of one open description (shared
offset; close-on-exec is per-descriptor and really stored, dup2
flags exactly 0 or O_CLOEXEC, flagless self-dup succeeds, cloexec
self-dup judges the descriptor). Only exactly 0/1/2 are stdio -- a
negative fd answers EBADF, closing a stdio fd sticks, and a dup2
onto a stdio number really redirects it. Access mode is enforced
(write-only does not read, read-only does not truncate), seek
whence and truncate/write sizes are validated (growth capped at
256MiB, EFBIG), guest buffers outside linear memory answer EFAULT
instead of trapping, and unknown open/pipe flag bits plus
O_SYNC/O_DSYNC (durability the queued persist cannot promise)
refuse EINVAL while O_CLOEXEC is stored. Empty/NUL paths name
nothing (ENOENT family, not the cwd), a file parent is ENOTDIR,
directory mode/mtime are stored so stat/chmod/access agree, and
access judges R/W/X against owner bits. Rename is data-safe:
self-rename queues nothing (it previously queued a write then a
remove of the same path), renaming into the own subtree or across
file/dir kinds refuses, a renamed file's sync handle is closed
and its bytes queued at the new path instead of written through
to the path the queued remove deletes, and the cwd follows a
renamed ancestor (removing the cwd refuses). /dev/urandom is
actually openable (its read branch was unreachable) and fills in
65536-byte getRandomValues chunks. Self-test:
node scripts/wasm-browser/opfs-fs.test.mjs (711 checks).

Host/glue injection (browser-host-glue-static, 2026-12-30):
host-glue.mjs validates what crosses the boundary when the entry
functions contract.mjs checked are actually called. The opts the
worker injects are shape-checked before the host factory runs,
with an exact field whitelist (argv/env/terminal plus the seven
callbacks) so a typo like termianl refuses by name instead of
passing through to host defaults, and terminal must be a boolean;
makeFs is wrapped so the FS externs table is
validated (non-empty, every value a function) before host.mjs
Object.assigns it — a junk table previously installed nothing and
left the guest on stub externs silently. The created host must be
a non-empty object of extern functions (only _errno may be data,
and it must be numeric) carrying the core externs (sys_exit,
sa_io_write_all, sa_env_get, sys_argc/sys_argv, mmap,
sa_last_errno, sa_fd_write, sa_time_sleep_ns), with missing ones
named together. instantiateSaWasm is awaited under its stage name
and a junk api return (no instance.exports, no main) refuses
there instead of surfacing as a linear-memory read error. All
refusals are SA_BROWSER_HOST with the original error as cause.
CORE_HOST_EXTERNS is frozen the same way: clearing a mutable
export silently disarmed the core-extern gate. Validated
containers cross as copies (browser-host-opts-alias-shape):
argv/env were only shallow-spread into the factory opts, so
mutating the caller's array/object after createHost rewrote the
approved shape, and capabilities crossed into the awaited
instantiate by reference.
Refusal messages format the refused value through a
never-throwing bounded funnel
(browser-host-glue-refuse-value-format-funnel): bare
JSON.stringify on a BigInt/circular argv/env/terminal/_errno/
capabilities (or a throwing toJSON) threw raw with no
SA_BROWSER_HOST code and masked the refusal, a Symbol read as
null/{}/undefined, a huge unknown-field key entered unbounded,
and errText leaked a hostile error's throwing message getter.
Self-test: node scripts/wasm-browser/host-glue.test.mjs (65
checks); the real scripts/wasm-ci/host.mjs passes createHost
(130 externs).

Main thread (browser-index-main-static, 2026-12-30): main.mjs is
the index.html wiring boundary, extracted from the page. The log
element is shape-checked once (a missing element used to throw
inside the catch reporting the first failure and mask it), worker
message formatting never throws (a BigInt/circular payload used to
kill onmessage before gate.feed, leaving only the timeout),
onmessageerror is installed (deserialization failure was silence
until timeout), exactly one verdict is shown with the timer
cleared and the worker terminated on every terminal path (verdict,
timeout, worker error, startup failure — a hung guest no longer
keeps running behind BROWSER_FAIL, and a failed start postMessage
leaves no armed timer to print a second verdict), late messages
after the verdict are dropped, the log is capped in lines with the
verdict always let through, and non-Error throws no longer print
"refused: undefined". index.html is now thin wiring supplying the
real DOM/Worker/timers, with a body-text fallback if even the log
element is missing. Self-test:
node scripts/wasm-browser/main.test.mjs (73 checks). Every log
line is single-lined at the emit funnel, the DOM sink and
index.html's fallback (browser-log-line-forge-shape): gate
reasons embed worker error/flushError text raw and
formatMessage's JSON.stringify leaves U+0085/U+2028/U+2029
unescaped, so a boundary plus BROWSER_OK inside either used to
forge a standalone green line behind the real BROWSER_FAIL for
splitlines() readers. Error text is bounded too
(browser-error-text-bound-shape): gate error/flushError reasons,
errText and every emitted line truncate with the original length
noted, so a spewing throw cannot grow the page past the log cap
behind the forced verdict. Diagnostic formatting never throws
either (browser-diagnostic-format-shape): a throwing message/stack
getter, toJSON or toString, or a circular/BigInt field in a worker
message used to leak out of main/gate/worker-run errText and
formatMessage, masking the failure being reported instead of
producing the verdict; worker-run errText is bounded at 2000 chars
so a spewing stack no longer crosses postMessage whole. startProbe
options are exact too (browser-main-options-loud): a typo'd
workerURL/maxLogLine used to destructure away and start with the
default worker URL / log cap, null threw a raw TypeError and an
array was accepted; unknown fields now refuse by name with
SA_BROWSER_MAIN. workerUrl itself is held to the query/protocol/
fetch URL caliber (browser-main-worker-url-loud): relative, http
or https only, no whitespace or control characters; a
javascript:/data:/padded workerUrl used to reach the Worker
constructor unchecked. The constructed worker is shape-checked
too (wasm-browser-main-worker-shape): an array or function
carrying postMessage/terminate used to be accepted as a Worker
and posted the start, and a frozen worker or a throwing
postMessage getter threw raw out of startProbe with no verdict
and no terminate; both now get one BROWSER_FAIL, one terminate,
no start post and no armed timer. onmessageerror is installed
inside the same handler funnel
(browser-main-messageerror-install-funnel): it sat after the try,
so a worker with writable onmessage/onerror but a read-only or
throwing-setter onmessageerror still threw raw out of startProbe
with no verdict and the worker left alive. The log sink is held
the same way (browser-main-log-throw-funnel): log was only
shape-checked as a function, so a throwing sink escaped onmessage
before gate.feed and finish before stop(), worker alive and timer
armed behind a raw throw, and a startup failure with a throwing
log threw out of startProbe instead of returning the verdict
handle; emit now never throws — a refused line is lost (no second
sink), but judging, verdict recording and cleanup proceed. Event
property reads are funneled the same way
(browser-main-event-getter-funnel): ev.data and e.message/filename
were read outside any try, so a throwing getter escaped the
handler raw with no verdict, the worker alive and the timer armed;
each handler now lands such a read in the one-verdict funnel.

Worker run (browser-worker-run-static, 2026-12-30): worker-run.mjs
is the guest lifecycle boundary, extracted from worker.mjs (now
thin wiring supplying the real deps). Injected deps and the proto
shape are checked before anything runs, deps with an exact
field set (worker-run-deps-exact: unknown dep names and arrays
refuse, installWorker refuses a caller postMessage it would
otherwise silently override with the scope's); exactly one terminal
message (exit or error) is ever posted, and a terminal error
before start aborts the worker so a later start cannot run a guest
behind the error verdict. Protocol violations while the guest is
running (duplicate start, junk winsize) or after done no longer
post a terminal error that makes the main thread terminate a
healthy guest mid-run: they are counted, warned on stderr, carried
on the exit message as protocolViolations, and the gate fails the
verdict on a nonzero count once the evidence is complete.
onmessageerror is installed (idle: terminal; running: counted).
writeOut/writeErr must be strings within one bounded chunk
(1,000,000 chars) instead of posting junk or an unbounded clone to
the gate. flushAsync runs exactly once on every path; a flush
failure after a clean exit names the guest rc instead of draining
a second time and losing it, and a post-main linear-memory failure
or shrink keeps the rc in the message. The probe string, fs shape
and stage post failures refuse naming their stage
(SA_BROWSER_WORKER). Self-test:
Array shapes refuse at the remaining worker-run boundaries too
(browser-worker-run-array-shape-loud): typeof [] is object, so an
array carrying the needed fields/methods used to pass as proto,
makeFs's fs, fs.files/dirs, start, the proto.handle action and
the installWorker scope; all six now refuse by name with
SA_BROWSER_WORKER, good shapes unchanged. Validated deps and
proto methods are captured at construction
(browser-worker-run-deps-capture): re-reading deps.* per call let
a post-construction mutation swap or delete a dep behind the
shape check -- deps.postMessage = null made the terminal error
itself fail to post, a swapped opfsRoot ran unvalidated; calls
now use only the captures (proto phase stays a live getter).
node scripts/wasm-browser/worker-run.test.mjs (75 checks); gate
65/65 with the protocolViolations verdict checks.

Entry wiring (wasm-browser-entry-wiring-static, 2026-12-30):
index.html and worker.mjs were the only untested glue -- a renamed
export or a dropped installWorker dep would surface only in
Chrome, with BROWSER_OK still pending. entry.test.mjs pins the
wiring statically: every named import in both entry files exists
on the real target module, no default/namespace imports, no
SharedArrayBuffer, the deps keys worker.mjs hands installWorker
exactly match worker-run's DEP_FNS minus the scope-bound
postMessage plus proto, index.html supplies startProbe exactly
search/log/WorkerCtor with a visible BROWSER_FAIL fallback, and
every self-test count claimed above equals the count that test
actually runs (four had drifted: opfs-fs 63, gate 14/40, preload
95 against a real 193/43/193). Self-test:
node scripts/wasm-browser/entry.test.mjs (its own count pinned
in-file at 89; it runs the other suites to read their counts).

Chrome gate in CI (browser-ci-chrome-gate, 2026-12-31): the dev
machine has no Chrome and its memory is far under the build gate,
so BROWSER_OK is verified in the ococ-wasm-v2-probe workflow,
which stages this directory plus ococ.wasm, glue.mjs and
../wasm-ci/host.mjs behind a plain static server (no COOP/COEP)
and runs --version and --help in headless Chrome. ci-chrome.mjs
is the dependency-free CDP driver: it polls the page log for the
one verdict line and exits 0 only on BROWSER_OK (1 on
BROWSER_FAIL, 2 when Chrome/CDP/timeout breaks the harness, so a
missing browser never reads as a guest result). Self-test:
node scripts/wasm-browser/ci-chrome.test.mjs (68 checks).

Not yet: real LLM turn, TUI rendering, blocking interactive stdin,
net externs (no fake success), Chrome BROWSER_OK run (wired into
the probe workflow above; first green round still owed).
