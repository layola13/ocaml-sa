#!/usr/bin/env python3
"""Account a CI probe readings.env without hand-copying numbers.

Why this exists: readings.env carries one [result] line per Node run
(--version, --help, the liftoff-only --version contrast, and the
MODULE_PROBE streaming-instantiate --version run, and the combined
module+liftoff run), and the liftoff/module/combined lines all have
the same guest=--version as the default run; only the preceding
LIFTOFF_ONLY=1 / MODULE_PROBE=1 / MODULE_LIFTOFF=1 markers (plus
inputMode=module on the module lines) tell them apart. The combined
run is the server-recipe candidate: both peak cuts stacked. Hand accounting
across rounds (2026-12-30 round 3: release 179.3MiB, peak 347.5MiB in
main, after-main 259.3MiB) is exactly where rows get crossed. This
parser classifies each run by marker order, refuses ambiguous or
missing rows loudly, and prints the deltas the memory work is judged
on: main-phase growth over the release point, peak over the release
point, liftoff-vs-default peak/resident/wall deltas (the tier-up
price), module-vs-default deltas (what streaming instantiate saves
over the whole-file Buffer path), combined-vs-default/module/liftoff
deltas (whether the two cuts stack, and the wall price), and
stream-compile child peak vs parent peak.

Usage: readings-account.py READINGS_ENV
       readings-account.py --self-test
"""
import math
import re
import sys

# Producer readings are toFixed decimals with a fixed digit
# count per field (linear/nonzero 2, the rest 1); a loose
# [\d.]+ class also matches 1.2.3, which used to crash float()
# with a bare traceback instead of a named refusal, and a plain
# decimal class still accounts shapes the producer never emits
# (linearMiB=55, nodeMaxRssMiB=347.55).
NUM1 = r"[0-9]+\.[0-9]"
NUM2 = r"[0-9]+\.[0-9][0-9]"
RESULT_RE = re.compile(
    r"^\[result\] guest=(?P<guest>.+?) inputMode=(?P<mode>\S+) "
    r"exit=(?P<exit>-?[0-9]+|null) linearMiB=(?P<linear>" + NUM2 + r") "
    r"nonzeroMiB=(?P<nonzero>" + NUM2 + r") "
    r"nodeMaxRssMiB=(?P<peak>" + NUM1 + r") "
    r"rssAfterReleaseMiB=(?P<release>" + NUM1 + r") "
    r"rssAfterMainMiB=(?P<after_main>" + NUM1 + r") "
    r"heapUsedMiB=(?P<heap>" + NUM1 + r") "
    r"externalMiB=(?P<external>" + NUM1 + r") "
    r"arrayBuffersMiB=(?P<array_buffers>" + NUM1 + r") "
    r"wallMs=(?P<wall>[0-9]+)$")
STREAM_RE = re.compile(
    r"^\[mem\] stream compile (?P<ms>[0-9]+)ms "
    r"maxrss=(?P<peak>" + NUM1 + r")MiB rss=(?P<rss>" + NUM1 + r")MiB"
    r"(?: \(child, isolated\))?$")
STREAM_FAIL_RE = re.compile(r"^\[mem\] stream compile FAILED\b")
RELEASE_SNAP_RE = re.compile(
    r"^\[mem\] after release bytes rss=(?P<rss>" + NUM1 + r")MiB "
    r"maxrss=(?P<peak>" + NUM1 + r")MiB "
    r"heapUsed=(?P<heap>" + NUM1 + r")MiB "
    r"external=(?P<external>" + NUM1 + r")MiB "
    r"arrayBuffers=(?P<array_buffers>" + NUM1 + r")MiB$")
# Whole 64KiB pages printed at 2 decimals: a page is 0.0625MiB,
# so the hundredths part of a page-exact reading is one of
# these (14.125MiB prints 14.13). Anything else (54.76, 14.14)
# is a fractional page the producer refuses to emit.
PAGE_HUNDREDTHS = {0, 6, 13, 19, 25, 31, 38, 44,
                   50, 56, 63, 69, 75, 81, 88, 94}
KV_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)=(.*)$")
MARKERS = ("LIFTOFF_ONLY", "MODULE_PROBE", "MODULE_LIFTOFF")
# Scalars the workflow emits as plain non-negative integers; anything
# else (empty from a failed awk, a crossed row) is broken evidence,
# not a number to print as-is.
INT_SCALARS = {
    "RUNNER_NPROC", "RUNNER_MEM_MIB", "SRC_ML_COUNT",
    "FRONTEND_WALL_S", "FRONTEND_MAX_RSS_KB", "SA_BYTES",
    "BACKEND_BUILD_WALL_S", "BACKEND_WALL_S", "BACKEND_MAX_RSS_KB",
    "WASM_BYTES", "WASM_GZIP_BYTES", "GLUE_BYTES",
}
# Provenance SHAs the workflow pins (frontend HEAD, backend and
# ococ env pins): a crossed or truncated row must not print as
# provenance. All three are full git SHAs.
SHA_SCALARS = {"FRONTEND_SHA", "BACKEND_SHA", "OCOC_SHA"}
# Size/count/rss scalars cannot be 0 beside a --version run that
# already executed the wasm they measure; a 0 is a crossed or
# failed stat row, not a reading. Wall seconds may legitimately
# round to 0 and stay allowed.
POSITIVE_SCALARS = {
    "RUNNER_NPROC", "RUNNER_MEM_MIB", "SRC_ML_COUNT",
    "FRONTEND_MAX_RSS_KB", "SA_BYTES", "BACKEND_MAX_RSS_KB",
    "WASM_BYTES", "WASM_GZIP_BYTES", "GLUE_BYTES",
}
RUN_RC_KEY = {
    "version": "RUN_version_RC", "help": "RUN_help_RC",
    "liftoff": "RUN_liftoff_RC", "module": "RUN_module_RC",
    "module_liftoff": "RUN_module_liftoff_RC",
}
# Every scalar key the workflow emits. Anything else is a crossed
# or invented row; printing it as provenance would bless evidence
# no step produced (red probe: BANANA=1 and RUN_banana_RC=1 both
# accounted rc0).
# Chrome gate rows (2026-12-31 round seven): the workflow emits
# BROWSER_CHROME_RC then, per guest, BROWSER_<name>_RC followed by
# the grepped [chrome] verdict line. Round seven proved BROWSER_OK
# for both guests yet the run went red here because these keys
# were unknown; they are workflow rows, validated like RUN rc.
BROWSER_RC_KEYS = ("BROWSER_CHROME_RC", "BROWSER_version_RC",
                   "BROWSER_help_RC")
CHROME_RE = re.compile(
    r"^\[chrome\] BROWSER_(OK|FAIL)(?: .*?)? wallMs=(\d+)$")
KNOWN_SCALARS = (INT_SCALARS | SHA_SCALARS | set(MARKERS)
                 | {"TEST_WASM_RC"} | set(RUN_RC_KEY.values())
                 | set(BROWSER_RC_KEYS))
# toFixed(1) rounding on both sides of a comparison.
TOL = 0.15
# The workflow emits runs in exactly this order (version/help loop
# with STREAM_PROBE, then liftoff, module, module+liftoff). A
# partial readings.env from a failed step may stop early, but it
# may not skip, reorder, or invent a run: help missing while
# liftoff is present means rows were crossed or lost, not that
# the help run was optional.
RUN_ORDER = ("version", "help", "liftoff", "module",
             "module_liftoff")
# Producer bounds mirrored from run-mem-lib.mjs: readings beyond
# these are not measurements this harness can emit (a 400-digit
# decimal parses to float inf and would print inf deltas).
MAX_READING_MIB = 16 * 1024 * 1024
MAX_WALL_MS = 7 * 24 * 3600 * 1000


class AccountError(Exception):
    pass


def show(value):
    """Bounded, single-line echo of untrusted evidence text.

    Refusals quote the offending guest/mode/scalar/line; quoting it
    raw let a 200k-char value flood the log (400k for a giant guest
    quoted twice) and let ESC/NUL bytes reach the terminal. Escape
    control and line-separator characters, cap the length, and say
    how much was cut.
    """
    text = str(value)
    out = []
    for ch in text[:120]:
        code = ord(ch)
        if code < 0x20 or 0x7f <= code <= 0xa0 or \
                code in (0x2028, 0x2029):
            out.append(f"\\x{code:02x}" if code <= 0xff
                       else f"\\u{code:04x}")
        else:
            out.append(ch)
    if len(text) > 120:
        out.append(f"...[{len(text)} chars total]")
    return "".join(out)


def ascii_digits(val):
    # str.isdigit() accepts superscripts (int() then raises a bare
    # ValueError) and non-ASCII decimal digits (int() parses them);
    # the workflow only ever emits ASCII.
    return val.isascii() and val.isdigit()


def parse(text):
    scalars = {}
    runs = {}          # label -> dict of floats
    order = []
    browser = []       # (guest, ok, wall_ms) in workflow order
    liftoff_pending = False
    module_pending = False
    module_liftoff_pending = False
    last_label = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = RESULT_RE.match(line)
        if m:
            guest = m.group("guest")
            mode = m.group("mode")
            if mode not in ("bytes", "module"):
                raise AccountError(
                    f"unknown inputMode={show(mode)} for guest={show(guest)}; "
                    "run-mem.mjs only emits bytes|module")
            if (liftoff_pending + module_pending
                    + module_liftoff_pending) > 1:
                raise AccountError(
                    "more than one of LIFTOFF_ONLY/MODULE_PROBE/"
                    "MODULE_LIFTOFF markers pending; readings "
                    "order is broken")
            if liftoff_pending:
                if guest != "--version" or mode != "bytes":
                    raise AccountError(
                        f"LIFTOFF_ONLY marker before guest={show(guest)} "
                        f"inputMode={show(mode)}, expected --version bytes; "
                        "readings order is broken")
                label = "liftoff"
                liftoff_pending = False
            elif module_liftoff_pending:
                if guest != "--version" or mode != "module":
                    raise AccountError(
                        f"MODULE_LIFTOFF marker before guest={show(guest)} "
                        f"inputMode={show(mode)}, expected --version module; "
                        "readings order is broken")
                label = "module_liftoff"
                module_liftoff_pending = False
            elif module_pending:
                if guest != "--version" or mode != "module":
                    raise AccountError(
                        f"MODULE_PROBE marker before guest={show(guest)} "
                        f"inputMode={show(mode)}, expected --version module; "
                        "readings order is broken")
                label = "module"
                module_pending = False
            elif mode == "module":
                raise AccountError(
                    f"inputMode=module result for guest={show(guest)} "
                    "without a MODULE_PROBE marker; refusing to "
                    "guess which run it is (module or combined)")
            else:
                label = guest.lstrip("-").replace(" ", "_")
            if label in runs:
                raise AccountError(
                    f"duplicate run label {show(label)!r}: a second "
                    f"guest={show(guest)} result without a LIFTOFF_ONLY/"
                    "MODULE_PROBE/MODULE_LIFTOFF marker is "
                    "ambiguous, refusing "
                    "to guess")
            if label not in RUN_ORDER:
                raise AccountError(
                    f"unknown run label {show(label)!r} from "
                    f"guest={show(guest)}; the workflow only runs "
                    "--version/--help plus the marked contrasts, "
                    "refusing to account an invented run")
            if order and RUN_ORDER.index(label) < \
                    RUN_ORDER.index(order[-1]):
                raise AccountError(
                    f"run {label} after {order[-1]}; readings "
                    "order is broken (workflow order is " +
                    "/".join(RUN_ORDER) + ")")
            if order and RUN_ORDER.index(label) > \
                    RUN_ORDER.index(order[-1]) + 1:
                raise AccountError(
                    f"run {label} with no {RUN_ORDER[RUN_ORDER.index(order[-1]) + 1]} "
                    "run before it; an earlier run row is "
                    "missing while a later one is present, "
                    "rows crossed or lost")
            run = {k: float(m.group(k)) for k in
                   ("linear", "nonzero", "peak", "release",
                    "after_main", "heap", "external", "array_buffers")}
            for field, val in run.items():
                if not math.isfinite(val) or val > MAX_READING_MIB:
                    raise AccountError(
                        f"run {label}: {field} reading is not "
                        f"finite within {MAX_READING_MIB}MiB; "
                        "not a measurement this harness emits")
            if len(m.group("wall")) > 10 or \
                    int(m.group("wall")) > MAX_WALL_MS:
                raise AccountError(
                    f"run {label}: wallMs={show(m.group('wall'))} "
                    "outside producer bound; broken evidence")
            run["wall_ms"] = int(m.group("wall"))
            run["mode"] = m.group("mode")
            run["exit"] = m.group("exit")
            if run["exit"] != "0":
                raise AccountError(
                    f"run {label}: guest exit={show(run['exit'])}; "
                    "readings from a failed guest are not "
                    "comparable memory evidence")
            # One page prints 0.06; below that is not a live
            # linear memory, and a fractional-page fraction is
            # a reading the producer refuses to emit.
            if run["linear"] < 0.06:
                raise AccountError(
                    f"run {label}: linearMiB={run['linear']} "
                    "is not a live linear memory")
            for field in ("linear", "nonzero"):
                if int(round(run[field] * 100)) % 100 \
                        not in PAGE_HUNDREDTHS:
                    raise AccountError(
                        f"run {label}: {field}MiB={run[field]} "
                        "is not a whole number of 64KiB wasm "
                        "pages; rows crossed?")
            # A live Node process has nonzero peak/current RSS
            # and heap; the producer refuses exact zeros and a
            # printed 0.0 is under 0.05MiB, no such process.
            # nonzero/external/arrayBuffers may legitimately
            # read zero and stay allowed.
            for field in ("peak", "release", "after_main",
                          "heap"):
                if run[field] <= 0:
                    raise AccountError(
                        f"run {label}: {field} reading "
                        f"{run[field]}MiB is not a live process "
                        "reading; rows crossed?")
            if run["nonzero"] > run["linear"] + 0.01:
                raise AccountError(
                    f"run {label}: nonzeroMiB={run['nonzero']} "
                    f"exceeds linearMiB={run['linear']}; rows "
                    "crossed?")
            for field in ("release", "after_main"):
                if run["peak"] + TOL < run[field]:
                    raise AccountError(
                        f"run {label}: nodeMaxRssMiB={run['peak']} "
                        f"below {field}={run[field]}; a peak cannot "
                        "sit under a later rss reading, rows crossed?")
            if run["external"] + TOL < run["array_buffers"]:
                raise AccountError(
                    f"run {label}: externalMiB={run['external']} "
                    f"below arrayBuffersMiB={run['array_buffers']}; "
                    "Node external includes array buffers, rows "
                    "crossed?")
            runs[label] = run
            order.append(label)
            last_label = label
            continue
        if line.startswith("[chrome]"):
            m = CHROME_RE.match(line)
            if not m or len(m.group(2)) > 10 or \
                    int(m.group(2)) > MAX_WALL_MS:
                raise AccountError(
                    f"unparseable chrome verdict line: {show(line)}")
            guest = ("version", "help")[len(browser)] \
                if len(browser) < 2 else None
            if guest is None:
                raise AccountError(
                    "third chrome verdict line; the workflow runs "
                    "only --version and --help in Chrome")
            rc_key = f"BROWSER_{guest}_RC"
            if rc_key not in scalars:
                raise AccountError(
                    f"chrome verdict for {guest} with no {rc_key}; "
                    "evidence row incomplete")
            rc = int(scalars[rc_key])
            ok = m.group(1) == "OK"
            if ok != (rc == 0) or (not ok and rc != 1):
                raise AccountError(
                    f"chrome verdict BROWSER_{m.group(1)} for "
                    f"{guest} beside {rc_key}={rc}; ci-chrome "
                    "exits 0 only on BROWSER_OK and 1 on "
                    "BROWSER_FAIL, rows crossed")
            browser.append((guest, ok, int(m.group(2))))
            continue
        if line.startswith("[result]"):
            raise AccountError(f"unparseable result line: {show(line)}")
        m = STREAM_RE.match(line)
        if m:
            if last_label is None:
                raise AccountError("stream compile line before any "
                                   "result line; cannot attribute it")
            if last_label not in ("version", "help"):
                raise AccountError(
                    f"stream compile line attached to {last_label}; "
                    "STREAM_PROBE only runs on the version/help "
                    "loop, rows crossed")
            if "stream_peak" in runs[last_label]:
                raise AccountError(
                    f"second stream compile line for {last_label}")
            if "stream_failed" in runs[last_label]:
                raise AccountError(
                    f"{last_label}: stream compile success after a "
                    "FAILED line; contradictory evidence")
            stream_peak = float(m.group("peak"))
            stream_rss = float(m.group("rss"))
            if not (math.isfinite(stream_peak)
                    and math.isfinite(stream_rss)) or \
                    stream_peak > MAX_READING_MIB or \
                    stream_rss > MAX_READING_MIB or \
                    len(m.group("ms")) > 10 or \
                    int(m.group("ms")) > MAX_WALL_MS:
                raise AccountError(
                    f"{last_label}: stream compile reading "
                    "outside producer bounds; broken evidence")
            if stream_peak <= 0 or stream_rss <= 0:
                raise AccountError(
                    f"{last_label}: stream compile maxrss="
                    f"{stream_peak}MiB rss={stream_rss}MiB; a "
                    "live child process reading cannot be zero")
            if stream_peak + TOL < stream_rss:
                raise AccountError(
                    f"{last_label}: stream maxrss={stream_peak}MiB "
                    f"below rss={stream_rss}MiB; rows crossed?")
            runs[last_label]["stream_peak"] = stream_peak
            runs[last_label]["stream_ms"] = int(m.group("ms"))
            continue
        if STREAM_FAIL_RE.match(line):
            if last_label is None:
                raise AccountError("stream compile FAILED before any "
                                   "result line; cannot attribute it")
            if last_label not in ("version", "help"):
                raise AccountError(
                    f"stream compile FAILED attached to "
                    f"{last_label}; STREAM_PROBE only runs on "
                    "the version/help loop, rows crossed")
            if "stream_peak" in runs[last_label]:
                raise AccountError(
                    f"{last_label}: stream compile FAILED after a "
                    "success line; the failure must not hide behind "
                    "the earlier peak")
            if "stream_failed" in runs[last_label]:
                raise AccountError(
                    f"second stream compile FAILED line for "
                    f"{last_label}")
            runs[last_label]["stream_failed"] = show(line)
            continue
        m = RELEASE_SNAP_RE.match(line)
        if m:
            if last_label is None:
                raise AccountError("after-release snap before any "
                                   "result line; cannot attribute it")
            if "release_snap_rss" in runs[last_label]:
                raise AccountError(
                    f"second after-release snap for {last_label}; "
                    "refusing to let the later row win silently")
            snap = {k: float(m.group(k)) for k in
                    ("rss", "peak", "heap", "external",
                     "array_buffers")}
            snap_rss = snap["rss"]
            snap_peak = snap["peak"]
            # Every snap subfield is a producer reading, not
            # decoration: heap/external/arrayBuffers used to be
            # shape-checked only, so a 400-digit heapUsed (float
            # inf), heapUsed=0.0, and arrayBuffers above its
            # external superset all accounted, while the result
            # line already refuses those shapes.
            for field, val in snap.items():
                if not math.isfinite(val) or \
                        val > MAX_READING_MIB:
                    raise AccountError(
                        f"{last_label}: after-release snap "
                        f"{field} reading outside producer "
                        "bounds; broken evidence")
            if snap_rss <= 0 or snap_peak <= 0 or \
                    snap["heap"] <= 0:
                raise AccountError(
                    f"{last_label}: after-release snap rss={snap_rss} "
                    f"maxrss={snap_peak}MiB "
                    f"heapUsed={snap['heap']}MiB; a live process "
                    "reading cannot be zero")
            # Same peak/subset order as the result line: snap
            # rss is sampled in the process whose monotonic peak
            # is snap maxrss, and arrayBuffers sits inside
            # external in the same memoryUsage snapshot.
            # Legitimate zero external/arrayBuffers stay allowed.
            if snap_peak + TOL < snap_rss:
                raise AccountError(
                    f"{last_label}: after-release snap "
                    f"maxrss={snap_peak}MiB below rss={snap_rss}MiB; "
                    "a peak cannot sit under a current rss "
                    "reading, rows crossed?")
            if snap["external"] + TOL < snap["array_buffers"]:
                raise AccountError(
                    f"{last_label}: after-release snap "
                    f"external={snap['external']}MiB below "
                    f"arrayBuffers={snap['array_buffers']}MiB; "
                    "Node external includes array buffers, rows "
                    "crossed?")
            # Snap is taken just before rssAfterReleaseMiB is read in
            # the same process; a wide gap means rows are crossed.
            if abs(snap_rss - runs[last_label]["release"]) > 2.0:
                raise AccountError(
                    f"{last_label}: after-release snap rss={snap_rss} "
                    f"vs result rssAfterReleaseMiB="
                    f"{runs[last_label]['release']}; rows crossed?")
            # maxrss only grows within the process, and the result
            # line is read after the snap.
            if snap_peak > runs[last_label]["peak"] + TOL:
                raise AccountError(
                    f"{last_label}: after-release snap "
                    f"maxrss={snap_peak}MiB above result "
                    f"nodeMaxRssMiB={runs[last_label]['peak']}MiB; "
                    "rows crossed?")
            runs[last_label]["release_snap_rss"] = snap_rss
            continue
        if line.startswith(("[mem] stream compile",
                            "[mem] after release")):
            raise AccountError(
                f"unparseable evidence line: {show(line)}")
        m = KV_RE.match(line)
        if m:
            key, val = m.group(1), m.group(2)
            if key in scalars:
                raise AccountError(
                    f"duplicate scalar {key}={show(val)} (first "
                    f"{show(scalars[key])}); refusing to let the later "
                    "row win silently")
            if key not in KNOWN_SCALARS:
                raise AccountError(
                    f"unknown scalar {key}={show(val)}; the workflow "
                    "never emits it, refusing to print an "
                    "invented row as provenance")
            if key in MARKERS and val != "1":
                raise AccountError(
                    f"marker {key}={show(val)}; the workflow only emits "
                    f"{key}=1 before its run, anything else is "
                    "broken readings order")
            if key in INT_SCALARS and not (
                    ascii_digits(val) and len(val) <= 15):
                raise AccountError(
                    f"scalar {key}={show(val)!r} is not a non-negative "
                    "integer; broken evidence, not a reading")
            if key in POSITIVE_SCALARS and int(val) == 0:
                raise AccountError(
                    f"scalar {key}=0; a size/count/rss row "
                    "cannot be zero beside a run that executed "
                    "what it measures, broken evidence")
            if key in SHA_SCALARS and not re.fullmatch(
                    r"[0-9a-f]{40}", val):
                raise AccountError(
                    f"scalar {key}={show(val)!r} is not a full git SHA; "
                    "provenance row broken")
            if key == "TEST_WASM_RC" and not (
                    (ascii_digits(val) and len(val) <= 10 and int(val) <= 255)
                    or val == "no-exe"):
                raise AccountError(
                    f"TEST_WASM_RC={show(val)!r}; expected an exit code "
                    "or no-exe")
            if (key.startswith("RUN_") or key in BROWSER_RC_KEYS) \
                    and key.endswith("_RC") \
                    and not (ascii_digits(val) and len(val) <= 10 and int(val) <= 255):
                raise AccountError(
                    f"{key}={show(val)!r} is not an exit code")
            if key == "LIFTOFF_ONLY" and val == "1":
                if liftoff_pending:
                    raise AccountError("two LIFTOFF_ONLY markers in a "
                                       "row; readings order is broken")
                liftoff_pending = True
            if key == "MODULE_PROBE" and val == "1":
                if module_pending:
                    raise AccountError("two MODULE_PROBE markers in a "
                                       "row; readings order is broken")
                module_pending = True
            if key == "MODULE_LIFTOFF" and val == "1":
                if module_liftoff_pending:
                    raise AccountError(
                        "two MODULE_LIFTOFF markers in a row; "
                        "readings order is broken")
                module_liftoff_pending = True
            scalars[key] = val
            continue
        # Other lines (guest output etc.) are not accounting input.
    if liftoff_pending:
        raise AccountError("LIFTOFF_ONLY marker with no following "
                           "result line; liftoff run missing")
    if module_pending:
        raise AccountError("MODULE_PROBE marker with no following "
                           "result line; module run missing")
    if module_liftoff_pending:
        raise AccountError("MODULE_LIFTOFF marker with no following "
                           "result line; combined run missing")
    if "version" not in runs:
        raise AccountError("no default --version result line; "
                           "nothing to account")
    # The workflow writes TEST_WASM_RC (pass, fail, or no-exe)
    # before any Node run; a version result without it means the
    # row was lost, and accounting would silently treat the
    # backend suite status as verified (nonzero warns, missing
    # used to say nothing).
    if "TEST_WASM_RC" not in scalars:
        raise AccountError(
            "version result with no TEST_WASM_RC; the workflow "
            "writes it before the runs, evidence row lost")
    for label in order:
        # A present result row implies the workflow also wrote
        # its RUN_*_RC and grepped its after-release snap (and,
        # on the version/help loop, its stream compile line or
        # FAILED line) from the same log. Missing companions
        # mean the grep missed or rows were lost; accounting
        # the result alone would silently bless partial
        # evidence. Partial readings from a failed step stop
        # before the result row, so they are unaffected.
        if "release_snap_rss" not in runs[label]:
            raise AccountError(
                f"run {label}: result line with no after-release "
                "snap; evidence row incomplete")
        if label in ("version", "help") and \
                "stream_peak" not in runs[label] and \
                "stream_failed" not in runs[label]:
            raise AccountError(
                f"run {label}: no stream compile line; "
                "STREAM_PROBE runs on the version/help loop, "
                "evidence row incomplete")
        rc_key = RUN_RC_KEY[label]
        if rc_key not in scalars:
            raise AccountError(
                f"run {label}: result line with no {rc_key}; "
                "evidence row incomplete")
        rc = int(scalars[rc_key])
        # run-mem exits 1 when the requested stream probe failed
        # even though the guest itself exited 0; that failure is
        # already on the record as stream_failed. Any other
        # nonzero process rc beside exit=0 is unexplained.
        if rc != 0 and "stream_failed" not in runs[label]:
            raise AccountError(
                f"run {label}: {rc_key}={rc} but guest exit=0 "
                "with no stream compile FAILED line; the process "
                "failure is unexplained, readings not trusted")
    # Browser gate order: a guest rc row implies Chrome itself
    # started (rc 0) and any earlier guest passed, because the
    # workflow exits on the first nonzero; a verdict line is
    # grepped after each guest rc, so rc 0/1 without its verdict
    # is lost evidence (rc 2 harness failure emits no verdict).
    if "BROWSER_version_RC" in scalars:
        if scalars.get("BROWSER_CHROME_RC") != "0":
            raise AccountError(
                "browser --version ran with no BROWSER_CHROME_RC=0; "
                "evidence row incomplete")
    if "BROWSER_help_RC" in scalars:
        if scalars.get("BROWSER_version_RC") != "0" or \
                not browser or browser[0][0] != "version":
            raise AccountError(
                "browser --help ran without a passed browser "
                "--version verdict; evidence row incomplete")
    for guest in ("version", "help"):
        rc = scalars.get(f"BROWSER_{guest}_RC")
        if rc in ("0", "1") and \
                guest not in [g for g, _, _ in browser]:
            raise AccountError(
                f"BROWSER_{guest}_RC={rc} with no chrome verdict "
                "line; evidence row incomplete")
    return scalars, runs, order, browser


def wall_ratio(num_ms, den_ms):
    # wallMs=0 is a legal producer reading (sub-ms clock); the
    # ratio is undefined there, not a crash.
    if den_ms == 0:
        return "n/a"
    return f"{num_ms / den_ms:.2f}x"


def account(text):
    scalars, runs, order, browser = parse(text)
    out = []
    # Every scalar on the record, in file order: provenance
    # (FRONTEND_SHA, runner shape, frontend/backend walls) used to
    # be dropped silently, leaving deltas with no stated origin.
    for key, val in scalars.items():
        if key in MARKERS:
            continue
        out.append(f"{key}={val}")
    test_rc = scalars.get("TEST_WASM_RC")
    if test_rc is not None and test_rc != "0":
        out.append(
            f"WARNING TEST_WASM_RC={test_rc}: backend test suite "
            "did not pass; memory deltas below are from an "
            "unverified backend build")
    for label in order:
        r = runs[label]
        out.append(
            f"run {label}: mode={r['mode']} exit={r['exit']} "
            f"linear={r['linear']:.2f}MiB nonzero={r['nonzero']:.2f}MiB "
            f"peak={r['peak']:.1f}MiB release={r['release']:.1f}MiB "
            f"afterMain={r['after_main']:.1f}MiB "
            f"mainGrowth={r['after_main'] - r['release']:+.1f}MiB "
            f"peakOverRelease={r['peak'] - r['release']:+.1f}MiB "
            f"heap={r['heap']:.1f}MiB external={r['external']:.1f}MiB "
            f"arrayBuffers={r['array_buffers']:.1f}MiB "
            f"wall={r['wall_ms']}ms")
        if "stream_peak" in r:
            out.append(
                f"  stream compile child peak={r['stream_peak']:.1f}MiB "
                f"({r['stream_ms']}ms) vs parent peak "
                f"{r['peak']:.1f}MiB "
                f"delta={r['stream_peak'] - r['peak']:+.1f}MiB")
        elif "stream_failed" in r:
            out.append(f"  stream compile FAILED: {r['stream_failed']}")
    if "liftoff" in runs:
        d, l = runs["version"], runs["liftoff"]
        out.append(
            f"liftoff vs default --version: "
            f"peak {l['peak'] - d['peak']:+.1f}MiB "
            f"afterMain {l['after_main'] - d['after_main']:+.1f}MiB "
            f"release {l['release'] - d['release']:+.1f}MiB "
            f"wall {l['wall_ms'] - d['wall_ms']:+d}ms "
            f"({wall_ratio(l['wall_ms'], d['wall_ms'])}) "
            "-- negative peak/afterMain is the tier-up share, "
            "wall ratio is its price")
    if "module" in runs:
        d, mo = runs["version"], runs["module"]
        out.append(
            f"module vs default --version: "
            f"peak {mo['peak'] - d['peak']:+.1f}MiB "
            f"afterMain {mo['after_main'] - d['after_main']:+.1f}MiB "
            f"release {mo['release'] - d['release']:+.1f}MiB "
            f"wall {mo['wall_ms'] - d['wall_ms']:+d}ms "
            f"({wall_ratio(mo['wall_ms'], d['wall_ms'])}) "
            "-- negative peak/release is what streaming instantiate "
            "saves over the whole-file Buffer path")
    if "module_liftoff" in runs:
        d, c = runs["version"], runs["module_liftoff"]
        out.append(
            f"module+liftoff vs default --version: "
            f"peak {c['peak'] - d['peak']:+.1f}MiB "
            f"afterMain {c['after_main'] - d['after_main']:+.1f}MiB "
            f"release {c['release'] - d['release']:+.1f}MiB "
            f"wall {c['wall_ms'] - d['wall_ms']:+d}ms "
            f"({wall_ratio(c['wall_ms'], d['wall_ms'])}) "
            "-- both cuts stacked, the server-recipe candidate")
        for other, what in (("module", "tier-up share under "
                             "streaming instantiate"),
                            ("liftoff", "streaming saving under "
                             "liftoff-only")):
            if other in runs:
                o = runs[other]
                out.append(
                    f"module+liftoff vs {other}: "
                    f"peak {c['peak'] - o['peak']:+.1f}MiB "
                    f"afterMain {c['after_main'] - o['after_main']:+.1f}MiB "
                    f"release {c['release'] - o['release']:+.1f}MiB "
                    f"wall {c['wall_ms'] - o['wall_ms']:+d}ms "
                    f"({wall_ratio(c['wall_ms'], o['wall_ms'])}) "
                    f"-- {what}")
    for guest, ok, wall_ms in browser:
        out.append(
            f"browser {guest}: BROWSER_{'OK' if ok else 'FAIL'} "
            f"wall={wall_ms}ms")
    return "\n".join(out) + "\n"


FIXTURE = """\
WASM_BYTES=100479659
WASM_GZIP_BYTES=13991709
BACKEND_WALL_S=809
TEST_WASM_RC=0
RUN_version_RC=0
[result] guest=--version inputMode=bytes exit=0 linearMiB=54.75 nonzeroMiB=14.13 nodeMaxRssMiB=347.5 rssAfterReleaseMiB=179.3 rssAfterMainMiB=259.3 heapUsedMiB=20.0 externalMiB=60.0 arrayBuffersMiB=55.0 wallMs=2114
[mem] stream compile 900ms maxrss=210.0MiB rss=200.0MiB (child, isolated)
[mem] after release bytes rss=179.1MiB maxrss=300.0MiB heapUsed=18.0MiB external=58.0MiB arrayBuffers=55.0MiB
RUN_help_RC=0
[result] guest=--help inputMode=bytes exit=0 linearMiB=54.75 nonzeroMiB=14.13 nodeMaxRssMiB=340.0 rssAfterReleaseMiB=178.0 rssAfterMainMiB=250.0 heapUsedMiB=19.0 externalMiB=59.0 arrayBuffersMiB=55.0 wallMs=2228
[mem] stream compile 880ms maxrss=208.0MiB rss=198.0MiB (child, isolated)
[mem] after release bytes rss=178.2MiB maxrss=295.0MiB heapUsed=17.0MiB external=57.0MiB arrayBuffers=55.0MiB
LIFTOFF_ONLY=1
RUN_liftoff_RC=0
[result] guest=--version inputMode=bytes exit=0 linearMiB=54.75 nonzeroMiB=14.13 nodeMaxRssMiB=260.0 rssAfterReleaseMiB=150.0 rssAfterMainMiB=190.0 heapUsedMiB=20.0 externalMiB=60.0 arrayBuffersMiB=55.0 wallMs=4230
[mem] after release bytes rss=150.1MiB maxrss=240.0MiB heapUsed=18.0MiB external=58.0MiB arrayBuffers=55.0MiB
MODULE_PROBE=1
RUN_module_RC=0
[result] guest=--version inputMode=module exit=0 linearMiB=54.75 nonzeroMiB=14.13 nodeMaxRssMiB=240.0 rssAfterReleaseMiB=80.0 rssAfterMainMiB=160.0 heapUsedMiB=20.0 externalMiB=60.0 arrayBuffersMiB=0.1 wallMs=2600
[mem] after release bytes rss=80.1MiB maxrss=230.0MiB heapUsed=18.0MiB external=58.0MiB arrayBuffers=0.1MiB
MODULE_LIFTOFF=1
RUN_module_liftoff_RC=0
[result] guest=--version inputMode=module exit=0 linearMiB=54.75 nonzeroMiB=14.13 nodeMaxRssMiB=235.0 rssAfterReleaseMiB=79.0 rssAfterMainMiB=155.0 heapUsedMiB=20.0 externalMiB=40.0 arrayBuffersMiB=0.1 wallMs=5200
[mem] after release bytes rss=79.1MiB maxrss=225.0MiB heapUsed=18.0MiB external=38.0MiB arrayBuffers=0.1MiB
"""


def self_test():
    checks = 0

    def expect(cond, what):
        nonlocal checks
        checks += 1
        if not cond:
            raise AssertionError(f"self-test failed: {what}")

    text = account(FIXTURE)
    expect("run version:" in text and "mainGrowth=+80.0MiB" in text,
           "version main growth 259.3-179.3=80.0")
    expect("peakOverRelease=+168.2MiB" in text,
           "version peak over release 347.5-179.3=168.2")
    expect("run liftoff:" in text, "liftoff classified by marker")
    expect("liftoff vs default --version: peak -87.5MiB" in text,
           "liftoff peak delta 260.0-347.5=-87.5")
    expect("afterMain -69.3MiB" in text, "liftoff afterMain delta")
    expect("wall +2116ms (2.00x)" in text, "liftoff wall delta/ratio")
    expect("stream compile child peak=210.0MiB" in text
           and "delta=-137.5MiB" in text, "stream child vs parent")
    expect("run module:" in text and "mode=module" in text,
           "module classified by marker")
    expect("module vs default --version: peak -107.5MiB" in text,
           "module peak delta 240.0-347.5=-107.5")
    expect("release -99.3MiB" in text,
           "module release delta 80.0-179.3=-99.3")
    expect("wall +486ms (1.23x)" in text, "module wall delta/ratio")
    expect("run module_liftoff:" in text,
           "combined classified by marker")
    expect("module+liftoff vs default --version: peak -112.5MiB"
           in text, "combined peak delta 235.0-347.5=-112.5")
    expect("module+liftoff vs module: peak -5.0MiB" in text,
           "combined vs module peak 235.0-240.0=-5.0")
    expect("wall +2600ms (2.00x)" in text,
           "combined vs module wall 5200-2600")
    expect("module+liftoff vs liftoff: peak -25.0MiB" in text,
           "combined vs liftoff peak 235.0-260.0=-25.0")

    def expect_error(bad, what):
        nonlocal checks
        checks += 1
        try:
            account(bad)
        except AccountError:
            return
        raise AssertionError(f"self-test failed: {what} not refused")

    dup = FIXTURE.replace("LIFTOFF_ONLY=1\n", "")
    expect_error(dup, "duplicate --version without marker")
    expect_error("WASM_BYTES=1\n", "missing version run")
    expect_error(FIXTURE + "LIFTOFF_ONLY=1\n",
                 "dangling liftoff marker")
    crossed = FIXTURE.replace("rss=179.1MiB", "rss=90.0MiB")
    expect_error(crossed, "crossed release snap")
    broken = FIXTURE.replace("nodeMaxRssMiB=347.5", "nodeMaxRssMiB=x")
    expect_error(broken, "unparseable result line")
    expect_error(FIXTURE.replace("MODULE_PROBE=1\n", ""),
                 "module result without marker")
    expect_error(FIXTURE + "MODULE_PROBE=1\n",
                 "dangling module marker")
    expect_error(FIXTURE.replace("inputMode=module",
                                 "inputMode=bytes"),
                 "module marker before bytes result")
    expect_error(FIXTURE.replace("inputMode=module",
                                 "inputMode=stream"),
                 "unknown inputMode")
    expect_error(FIXTURE + "MODULE_LIFTOFF=1\n",
                 "dangling module_liftoff marker")
    # Combined marker before a bytes result: flip only the last
    # (combined) result row back to bytes.
    head, _, tail = FIXTURE.rpartition("inputMode=module")
    expect_error(head + "inputMode=bytes" + tail,
                 "module_liftoff marker before bytes result")
    expect_error(FIXTURE.replace("MODULE_LIFTOFF=1\n",
                                 "MODULE_LIFTOFF=1\n"
                                 "MODULE_PROBE=1\n"),
                 "two markers pending before combined result")
    # Boundary audit: failed guests, crossed rows and broken
    # scalars refuse by name instead of accounting silently.
    expect_error(FIXTURE.replace(
        "guest=--version inputMode=bytes exit=0",
        "guest=--version inputMode=bytes exit=1", 1),
        "guest exit=1")
    expect_error(FIXTURE.replace("exit=0", "exit=null", 1),
                 "guest exit=null")
    expect_error(FIXTURE.replace("exit=0", "exit=banana", 1),
                 "guest exit=banana")
    expect_error(FIXTURE.replace("RUN_version_RC=0",
                                 "RUN_version_RC=1"),
                 "RUN_version_RC=1 beside exit=0 unexplained")
    expect_error(FIXTURE + "WASM_BYTES=1\n",
                 "duplicate scalar, later row must not win")
    expect_error(FIXTURE.replace("WASM_BYTES=100479659",
                                 "WASM_BYTES=abc"),
                 "non-integer WASM_BYTES")
    expect_error(FIXTURE.replace("linearMiB=54.75",
                                 "linearMiB=1.2.3", 1),
                 "malformed decimal 1.2.3")
    expect_error(FIXTURE.replace("nonzeroMiB=14.13",
                                 "nonzeroMiB=99.99", 1),
                 "nonzero exceeds linear")
    expect_error(FIXTURE.replace("nodeMaxRssMiB=347.5",
                                 "nodeMaxRssMiB=100.0"),
                 "peak below release/afterMain")
    expect_error(FIXTURE.replace(
        "rss=179.1MiB maxrss=300.0MiB",
        "rss=179.1MiB maxrss=999.0MiB"),
        "snap maxrss above result peak")
    snap_line = ("[mem] after release bytes rss=179.1MiB "
                 "maxrss=300.0MiB heapUsed=18.0MiB "
                 "external=58.0MiB arrayBuffers=55.0MiB\n")
    expect_error(FIXTURE.replace(snap_line, snap_line + snap_line),
                 "duplicate after-release snap")
    expect_error(FIXTURE.replace(
        "[mem] after release bytes rss=179.1MiB",
        "[mem] stream compile FAILED rc=1 x\n"
        "[mem] after release bytes rss=179.1MiB"),
        "stream FAILED after success must not hide")
    expect_error(FIXTURE.replace("maxrss=210.0MiB",
                                 "maxrss=xMiB"),
                 "malformed stream compile line")
    expect_error(FIXTURE.replace("rss=179.1MiB", "rss=xMiB"),
                 "malformed after-release snap line")
    expect_error(FIXTURE.replace("LIFTOFF_ONLY=1",
                                 "LIFTOFF_ONLY=0"),
                 "marker value other than 1")
    expect_error(FIXTURE.replace("TEST_WASM_RC=0",
                                 "TEST_WASM_RC=banana"),
                 "TEST_WASM_RC shape")
    warned = account(FIXTURE.replace("TEST_WASM_RC=0",
                                     "TEST_WASM_RC=no-exe"))
    expect("WARNING TEST_WASM_RC=no-exe" in warned,
           "backend suite failure warned, not silent")
    sha = "a" * 40
    prov = account(f"FRONTEND_SHA={sha}\nBACKEND_SHA={sha}\n"
                   f"OCOC_SHA={sha}\nSA_BYTES=5\n" + FIXTURE)
    expect(f"FRONTEND_SHA={sha}" in prov
           and f"BACKEND_SHA={sha}" in prov
           and f"OCOC_SHA={sha}" in prov and "SA_BYTES=5" in prov,
           "provenance scalars printed, not dropped")
    expect_error("FRONTEND_SHA=banana\n" + FIXTURE,
                 "non-SHA FRONTEND_SHA provenance")
    expect_error("BACKEND_SHA=" + "a" * 39 + "\n" + FIXTURE,
                 "truncated BACKEND_SHA provenance")
    expect_error("OCOC_SHA=" + "A" * 40 + "\n" + FIXTURE,
                 "uppercase OCOC_SHA is not the pinned shape")
    zero_wall = account(FIXTURE.replace("wallMs=2114", "wallMs=0"))
    expect("(n/a)" in zero_wall, "wallMs=0 ratio is n/a, not crash")
    # Stream probe failure legitimately makes the process rc 1
    # beside guest exit=0; that shape must still account, with the
    # failure on the record.
    stream_fail = FIXTURE.replace(
        "[mem] stream compile 900ms maxrss=210.0MiB "
        "rss=200.0MiB (child, isolated)",
        "[mem] stream compile FAILED rc=1 boom").replace(
        "RUN_version_RC=0", "RUN_version_RC=1")
    expect("stream compile FAILED" in account(stream_fail),
           "stream FAILED with RUN rc=1 accounts loudly")
    # Completeness/order audit: a present later run with an
    # earlier row missing, an invented guest, a result without
    # its RC/snap/stream companions, a stream line on a marked
    # contrast run, and non-finite-scale readings all refuse
    # instead of accounting partial or crossed evidence.
    help_rows = [l for l in FIXTURE.splitlines()
                 if "guest=--help" not in l
                 and "RUN_help_RC" not in l
                 and "rss=178.2" not in l
                 and "maxrss=208.0" not in l]
    expect_error("\n".join(help_rows),
                 "help row missing while liftoff present")
    expect_error(FIXTURE.replace("guest=--help", "guest=--banana"),
                 "unknown guest run")
    expect_error(FIXTURE.replace("RUN_help_RC=0\n", ""),
                 "result with no RUN_help_RC")
    expect_error(FIXTURE.replace(
        "[mem] after release bytes rss=178.2MiB maxrss=295.0MiB "
        "heapUsed=17.0MiB external=57.0MiB "
        "arrayBuffers=55.0MiB\n", ""),
        "result with no after-release snap")
    expect_error(FIXTURE.replace(
        "[mem] stream compile 880ms maxrss=208.0MiB "
        "rss=198.0MiB (child, isolated)\n", ""),
        "help result with no stream compile line")
    liftoff_lines = FIXTURE.splitlines()
    liftoff_idx = [i for i, l in enumerate(liftoff_lines)
                   if "guest=--version" in l][1]
    liftoff_lines.insert(
        liftoff_idx + 1,
        "[mem] stream compile 1ms maxrss=1.0MiB rss=1.0MiB "
        "(child, isolated)")
    expect_error("\n".join(liftoff_lines),
                 "stream compile attached to liftoff run")
    expect_error(FIXTURE.replace("linearMiB=54.75",
                                 "linearMiB=" + "9" * 400, 1),
                 "non-finite-scale linear reading")
    expect_error(FIXTURE.replace("wallMs=2114",
                                 "wallMs=" + "9" * 40),
                 "wallMs outside producer bound")
    expect_error(FIXTURE.replace("RUN_help_RC=0",
                                 "RUN_help_RC=999"),
                 "RUN rc outside exit-code range")
    swapped = FIXTURE.splitlines()
    v_idx = next(i for i, l in enumerate(swapped)
                 if "guest=--version" in l)
    h_idx = next(i for i, l in enumerate(swapped)
                 if "guest=--help" in l)
    swapped[v_idx], swapped[h_idx] = swapped[h_idx], swapped[v_idx]
    expect_error("\n".join(swapped),
                 "help result before version result")
    # Scalar provenance shape: unknown keys, zero size/count
    # rows, and a lost TEST_WASM_RC refuse instead of accounting
    # as provenance; a zero wall-second row still accounts.
    expect_error("BANANA=1\n" + FIXTURE,
                 "unknown scalar printed as provenance")
    expect_error("RUN_banana_RC=1\n" + FIXTURE,
                 "invented RUN rc scalar")
    # Chrome gate rows account (round seven shape); crossed or
    # verdict-less rows refuse.
    browser_ok = (FIXTURE + "BROWSER_CHROME_RC=0\n"
                  "BROWSER_version_RC=0\n"
                  "[chrome] BROWSER_OK wallMs=9159\n"
                  "BROWSER_help_RC=0\n"
                  "[chrome] BROWSER_OK wallMs=2271\n")
    expect("browser version: BROWSER_OK wall=9159ms"
           in account(browser_ok)
           and "browser help: BROWSER_OK wall=2271ms"
           in account(browser_ok),
           "chrome BROWSER_OK rows account")
    expect_error(browser_ok.replace("BROWSER_version_RC=0",
                                     "BROWSER_version_RC=1"),
                 "BROWSER_OK beside rc 1")
    expect_error(browser_ok.replace(
        "[chrome] BROWSER_OK wallMs=2271\n", ""),
        "browser help rc without verdict")
    expect_error(browser_ok.replace("BROWSER_CHROME_RC=0\n", ""),
                 "browser guest without chrome rc")
    expect_error(browser_ok + "[chrome] BROWSER_OK wallMs=1\n",
                 "third chrome verdict")
    expect_error(FIXTURE.replace("WASM_BYTES=100479659",
                                 "WASM_BYTES=0"),
                 "zero WASM_BYTES beside a version run")
    expect_error("RUNNER_NPROC=0\n" + FIXTURE,
                 "zero RUNNER_NPROC")
    expect_error(FIXTURE.replace("TEST_WASM_RC=0\n", ""),
                 "TEST_WASM_RC row lost")
    expect("FRONTEND_WALL_S=0" in account(
        "FRONTEND_WALL_S=0\n" + FIXTURE),
        "zero wall seconds still account")
    # Producer-shape mirror: the producer refuses zero live
    # readings and fractional pages and prints fixed decimals;
    # accounting those shapes anyway would bless evidence no
    # run emitted. Legal zeros still account.
    expect_error(FIXTURE.replace("nodeMaxRssMiB=347.5",
                                 "nodeMaxRssMiB=0.0")
                 .replace("rssAfterReleaseMiB=179.3",
                          "rssAfterReleaseMiB=0.0")
                 .replace("rssAfterMainMiB=259.3",
                          "rssAfterMainMiB=0.0")
                 .replace("heapUsedMiB=20.0", "heapUsedMiB=0.0", 1)
                 .replace("rss=179.1MiB maxrss=300.0MiB",
                          "rss=0.0MiB maxrss=0.0MiB"),
                 "zero peak/release/afterMain/heap readings")
    expect_error(FIXTURE.replace("linearMiB=54.75",
                                 "linearMiB=54.76", 1),
                 "fractional-page linearMiB")
    expect_error(FIXTURE.replace("nonzeroMiB=14.13",
                                 "nonzeroMiB=14.14", 1),
                 "fractional-page nonzeroMiB")
    expect_error(FIXTURE.replace("linearMiB=54.75",
                                 "linearMiB=0.03", 1)
                 .replace("nonzeroMiB=14.13",
                          "nonzeroMiB=0.00", 1),
                 "sub-page linearMiB")
    expect_error(FIXTURE.replace("maxrss=210.0MiB rss=200.0MiB",
                                 "maxrss=0.0MiB rss=0.0MiB"),
                 "zero stream compile peak/rss")
    expect_error(FIXTURE.replace("rss=179.1MiB maxrss=300.0MiB",
                                 "rss=0.0MiB maxrss=0.0MiB"),
                 "zero after-release snap")
    expect_error(FIXTURE.replace("nodeMaxRssMiB=347.5",
                                 "nodeMaxRssMiB=347.55"),
                 "three-decimal peak the producer never prints")
    expect_error(FIXTURE.replace("linearMiB=54.75",
                                 "linearMiB=55", 1),
                 "integer linearMiB the producer never prints")
    expect("nonzero=0.00MiB" in account(FIXTURE.replace(
        "nonzeroMiB=14.13", "nonzeroMiB=0.00", 1)),
        "legitimate zero nonzero still accounts")
    # Snap subfields mirror the result line: heap/external/
    # arrayBuffers were shape-checked only, so impossible snap
    # accounts passed while the result line refused them.
    expect_error(FIXTURE.replace(
        "rss=179.1MiB maxrss=300.0MiB",
        "rss=179.1MiB maxrss=100.0MiB"),
        "snap rss above snap maxrss peak")
    expect_error(FIXTURE.replace("heapUsed=18.0MiB",
                                 "heapUsed=0.0MiB", 1),
                 "zero snap heapUsed")
    expect_error(FIXTURE.replace(
        "external=58.0MiB arrayBuffers=55.0MiB",
        "external=1.0MiB arrayBuffers=55.0MiB", 1),
        "snap arrayBuffers above external")
    expect_error(FIXTURE.replace(
        "heapUsed=18.0MiB",
        "heapUsed=" + "9" * 400 + ".0MiB", 1),
        "snap heapUsed outside producer bounds")
    expect("run version:" in account(FIXTURE.replace(
        "external=58.0MiB arrayBuffers=55.0MiB",
        "external=0.0MiB arrayBuffers=0.0MiB", 1)),
        "legitimate zero snap external/arrayBuffers account")
    # Refuse-value funnel: non-ASCII digits are not producer
    # shape (superscripts crashed int() bare, Arabic-Indic digits
    # accounted), and refusal echoes are bounded and escaped
    # instead of flooding the log or reaching the terminal raw.
    expect_error(FIXTURE.replace("WASM_BYTES=100479659",
                                 "WASM_BYTES=\u00b2\u00b2"),
                 "superscript WASM_BYTES")
    expect_error(FIXTURE.replace("BACKEND_WALL_S=809",
                                 "BACKEND_WALL_S=\u0661\u0662\u0663"),
                 "Arabic-Indic BACKEND_WALL_S")
    expect_error(FIXTURE.replace("TEST_WASM_RC=0",
                                 "TEST_WASM_RC=\u00b2"),
                 "superscript TEST_WASM_RC")
    expect_error(FIXTURE.replace("linearMiB=54.75",
                                 "linearMiB=\u0665\u0664.\u0667\u0665", 1),
                 "Arabic-Indic linearMiB")
    try:
        account(FIXTURE + "[result] " + "x" * 200000 + "\n")
        giant_msg = ""
    except AccountError as e:
        giant_msg = str(e)
    expect(0 < len(giant_msg) < 300 and "chars total" in giant_msg,
           "giant unparseable line echo bounded")
    try:
        account(FIXTURE + "[result] \x1b[31mRED\x00\n")
        esc_msg = ""
    except AccountError as e:
        esc_msg = str(e)
    expect("\x1b" not in esc_msg and "\\x1b" in esc_msg
           and "\x00" not in esc_msg,
           "ESC/NUL escaped in refusal echo")
    giant_failed = account(FIXTURE.replace(
        "[mem] stream compile 900ms maxrss=210.0MiB "
        "rss=200.0MiB (child, isolated)",
        "[mem] stream compile FAILED " + "q" * 200000).replace(
        "RUN_version_RC=0", "RUN_version_RC=1"))
    expect(len(giant_failed) < 3000
           and "chars total" in giant_failed,
           "giant stream FAILED tail bounded in account")
    try:
        account(FIXTURE.replace("guest=--help",
                                "guest=" + "g" * 200000))
        guest_msg = ""
    except AccountError as e:
        guest_msg = str(e)
    expect(0 < len(guest_msg) < 600,
           "giant guest echo bounded in both quotes")
    # Count pinned: the summary alone let a deleted expect
    # shrink silently (red probe 2026-12-31: 61 -> 60, exit 0).
    EXPECTED_CHECKS = 94
    if checks != EXPECTED_CHECKS:
        raise AssertionError(
            f"self-test check count {checks} != {EXPECTED_CHECKS}")
    print(f"readings-account self-test: {checks} checks, 0 failures")
    return 0


def main(argv):
    if argv == ["--self-test"]:
        return self_test()
    if len(argv) != 1:
        print("usage: readings-account.py READINGS_ENV | --self-test",
              file=sys.stderr)
        return 2
    try:
        with open(argv[0], encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        print(f"readings-account: cannot read {show(argv[0])}: {show(e)}",
              file=sys.stderr)
        return 2
    try:
        sys.stdout.write(account(text))
    except AccountError as e:
        print(f"readings-account: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
