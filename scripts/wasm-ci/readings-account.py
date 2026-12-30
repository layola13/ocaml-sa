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
import re
import sys

RESULT_RE = re.compile(
    r"^\[result\] guest=(?P<guest>.+?) inputMode=(?P<mode>\S+) "
    r"exit=(?P<exit>\S+) linearMiB=(?P<linear>[\d.]+) "
    r"nonzeroMiB=(?P<nonzero>[\d.]+) nodeMaxRssMiB=(?P<peak>[\d.]+) "
    r"rssAfterReleaseMiB=(?P<release>[\d.]+) "
    r"rssAfterMainMiB=(?P<after_main>[\d.]+) "
    r"heapUsedMiB=(?P<heap>[\d.]+) externalMiB=(?P<external>[\d.]+) "
    r"arrayBuffersMiB=(?P<array_buffers>[\d.]+) wallMs=(?P<wall>\d+)$")
STREAM_RE = re.compile(
    r"^\[mem\] stream compile (?P<ms>\d+)ms "
    r"maxrss=(?P<peak>[\d.]+)MiB rss=(?P<rss>[\d.]+)MiB")
STREAM_FAIL_RE = re.compile(r"^\[mem\] stream compile FAILED")
RELEASE_SNAP_RE = re.compile(
    r"^\[mem\] after release bytes rss=(?P<rss>[\d.]+)MiB "
    r"maxrss=(?P<peak>[\d.]+)MiB")
KV_RE = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")


class AccountError(Exception):
    pass


def parse(text):
    scalars = {}
    runs = {}          # label -> dict of floats
    order = []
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
                    f"unknown inputMode={mode} for guest={guest}; "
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
                        f"LIFTOFF_ONLY marker before guest={guest} "
                        f"inputMode={mode}, expected --version bytes; "
                        "readings order is broken")
                label = "liftoff"
                liftoff_pending = False
            elif module_liftoff_pending:
                if guest != "--version" or mode != "module":
                    raise AccountError(
                        f"MODULE_LIFTOFF marker before guest={guest} "
                        f"inputMode={mode}, expected --version module; "
                        "readings order is broken")
                label = "module_liftoff"
                module_liftoff_pending = False
            elif module_pending:
                if guest != "--version" or mode != "module":
                    raise AccountError(
                        f"MODULE_PROBE marker before guest={guest} "
                        f"inputMode={mode}, expected --version module; "
                        "readings order is broken")
                label = "module"
                module_pending = False
            elif mode == "module":
                raise AccountError(
                    f"inputMode=module result for guest={guest} "
                    "without a MODULE_PROBE marker; refusing to "
                    "guess which run it is (module or combined)")
            else:
                label = guest.lstrip("-").replace(" ", "_")
            if label in runs:
                raise AccountError(
                    f"duplicate run label {label!r}: a second "
                    f"guest={guest} result without a LIFTOFF_ONLY/"
                    "MODULE_PROBE/MODULE_LIFTOFF marker is "
                    "ambiguous, refusing "
                    "to guess")
            run = {k: float(m.group(k)) for k in
                   ("linear", "nonzero", "peak", "release",
                    "after_main", "heap", "external", "array_buffers")}
            run["wall_ms"] = int(m.group("wall"))
            run["mode"] = m.group("mode")
            run["exit"] = m.group("exit")
            runs[label] = run
            order.append(label)
            last_label = label
            continue
        if line.startswith("[result]"):
            raise AccountError(f"unparseable result line: {line}")
        m = STREAM_RE.match(line)
        if m:
            if last_label is None:
                raise AccountError("stream compile line before any "
                                   "result line; cannot attribute it")
            if "stream_peak" in runs[last_label]:
                raise AccountError(
                    f"second stream compile line for {last_label}")
            runs[last_label]["stream_peak"] = float(m.group("peak"))
            runs[last_label]["stream_ms"] = int(m.group("ms"))
            continue
        if STREAM_FAIL_RE.match(line):
            if last_label is None:
                raise AccountError("stream compile FAILED before any "
                                   "result line; cannot attribute it")
            runs[last_label]["stream_failed"] = line
            continue
        m = RELEASE_SNAP_RE.match(line)
        if m:
            if last_label is None:
                raise AccountError("after-release snap before any "
                                   "result line; cannot attribute it")
            snap_rss = float(m.group("rss"))
            # Snap is taken just before rssAfterReleaseMiB is read in
            # the same process; a wide gap means rows are crossed.
            if abs(snap_rss - runs[last_label]["release"]) > 2.0:
                raise AccountError(
                    f"{last_label}: after-release snap rss={snap_rss} "
                    f"vs result rssAfterReleaseMiB="
                    f"{runs[last_label]['release']}; rows crossed?")
            runs[last_label]["release_snap_rss"] = snap_rss
            continue
        m = KV_RE.match(line)
        if m:
            key, val = m.group(1), m.group(2)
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
    return scalars, runs, order


def account(text):
    scalars, runs, order = parse(text)
    out = []
    for key in ("WASM_BYTES", "WASM_GZIP_BYTES", "BACKEND_WALL_S",
                "BACKEND_MAX_RSS_KB", "TEST_WASM_RC"):
        if key in scalars:
            out.append(f"{key}={scalars[key]}")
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
            f"({l['wall_ms'] / d['wall_ms']:.2f}x) "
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
            f"({mo['wall_ms'] / d['wall_ms']:.2f}x) "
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
            f"({c['wall_ms'] / d['wall_ms']:.2f}x) "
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
                    f"({c['wall_ms'] / o['wall_ms']:.2f}x) "
                    f"-- {what}")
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
[mem] after release bytes rss=178.2MiB maxrss=295.0MiB heapUsed=17.0MiB external=57.0MiB arrayBuffers=55.0MiB
LIFTOFF_ONLY=1
RUN_liftoff_RC=0
[result] guest=--version inputMode=bytes exit=0 linearMiB=54.75 nonzeroMiB=14.13 nodeMaxRssMiB=260.0 rssAfterReleaseMiB=150.0 rssAfterMainMiB=190.0 heapUsedMiB=20.0 externalMiB=40.0 arrayBuffersMiB=55.0 wallMs=4230
[mem] after release bytes rss=150.1MiB maxrss=240.0MiB heapUsed=18.0MiB external=38.0MiB arrayBuffers=55.0MiB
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
    print(f"readings-account self-test: {checks} checks, 0 failures")
    return 0


def main(argv):
    if argv == ["--self-test"]:
        return self_test()
    if len(argv) != 1:
        print("usage: readings-account.py READINGS_ENV | --self-test",
              file=sys.stderr)
        return 2
    with open(argv[0], encoding="utf-8") as f:
        text = f.read()
    try:
        sys.stdout.write(account(text))
    except AccountError as e:
        print(f"readings-account: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
