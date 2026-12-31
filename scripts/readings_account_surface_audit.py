#!/usr/bin/env python3
"""Audit: readings-account's accounting surface, line by line.

scripts/wasm-ci/readings-account.py (973 lines) is the probe
workflow's readings judge.  Its 89-check --self-test is wired
into ci.yml (readings_account_wiring_audit), but the self-test
only sees its fixture: red probe 2026-12-31 showed TOL widened
0.15 to 15.0, WASM_GZIP_BYTES/GLUE_BYTES dropped from
INT_SCALARS, and the TEST_WASM_RC bound widened 255 to 9999 all
leave the self-test green -- crossed-row tolerances and scalar
shape checks would silently stop refusing broken evidence.

Pinned, 2026-12-31:
- regex shapes (NUM1/NUM2 producer decimals, result/stream/snap/KV
  lines, snap heap/external/arrayBuffers captures);
- MARKERS, INT_SCALARS, SHA_SCALARS, RUN_RC_KEY, RUN_ORDER
  membership exactly;
- TOL 0.15, producer bounds, snap gap 2.0, nonzero slack 0.01;
- refusal lines for duplicate/unknown/out-of-order runs,
  dangling markers, missing companions, unexplained rc;
- delta formulas and wall_ratio shape;
- main exit codes 0/1/2 and usage line;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/readings_account_surface_audit.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


src = read("scripts/wasm-ci/readings-account.py")
lines = src.splitlines()


def has(text):
    return text in src


def line_is(text):
    return text in lines


check("shebang and imports exact",
      lines[0] == "#!/usr/bin/env python3"
      and "import math\nimport re\nimport sys\n" in src)
check("NUM decimal shape pinned",
      line_is('NUM1 = r"[0-9]+\\.[0-9]"')
      and line_is('NUM2 = r"[0-9]+\\.[0-9][0-9]"'))
check("result regex fields in order",
      has('r"^\\[result\\] guest=(?P<guest>.+?) '
          'inputMode=(?P<mode>\\S+) "')
      and has('r"wallMs=(?P<wall>[0-9]+)$")'))
check("stream and snap regexes pinned",
      has('r"^\\[mem\\] stream compile (?P<ms>[0-9]+)ms "')
      and has('STREAM_FAIL_RE = re.compile('
              'r"^\\[mem\\] stream compile FAILED\\b")')
      and has('r"^\\[mem\\] after release bytes '
              'rss=(?P<rss>" + NUM1 + r")MiB "')
      and has('r"heapUsed=(?P<heap>" + NUM1 + r")MiB "')
      and has('r"external=(?P<external>" + NUM1 + r")MiB "')
      and has('r"arrayBuffers=(?P<array_buffers>" + NUM1 '
              '+ r")MiB$")'))
check("KV regex pinned",
      line_is('KV_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)=(.*)$")'))
check("markers exact",
      line_is('MARKERS = ("LIFTOFF_ONLY", "MODULE_PROBE", '
              '"MODULE_LIFTOFF")'))
check("int scalars membership exact",
      has('"RUNNER_NPROC", "RUNNER_MEM_MIB", "SRC_ML_COUNT",')
      and has('"FRONTEND_WALL_S", "FRONTEND_MAX_RSS_KB", '
              '"SA_BYTES",')
      and has('"BACKEND_BUILD_WALL_S", "BACKEND_WALL_S", '
              '"BACKEND_MAX_RSS_KB",')
      and has('"WASM_BYTES", "WASM_GZIP_BYTES", "GLUE_BYTES",'))
check("sha scalars and full-sha shape",
      line_is('SHA_SCALARS = {"FRONTEND_SHA", "BACKEND_SHA", '
              '"OCOC_SHA"}')
      and has('r"[0-9a-f]{40}", val)'))
check("run rc keys exact",
      has('"version": "RUN_version_RC", "help": "RUN_help_RC",')
      and has('"liftoff": "RUN_liftoff_RC", '
              '"module": "RUN_module_RC",')
      and has('"module_liftoff": "RUN_module_liftoff_RC",'))
check("tolerance and producer bounds exact",
      line_is("TOL = 0.15")
      and line_is("MAX_READING_MIB = 16 * 1024 * 1024")
      and line_is("MAX_WALL_MS = 7 * 24 * 3600 * 1000"))
check("run order exact",
      has('RUN_ORDER = ("version", "help", "liftoff", "module",')
      and has('"module_liftoff")'))
check("marker classification refusals present",
      has('"more than one of LIFTOFF_ONLY/MODULE_PROBE/"')
      and has('"without a MODULE_PROBE marker; refusing to "')
      and has('f"duplicate run label {show(label)!r}: a second "')
      and has('f"unknown run label {show(label)!r} from "'))
check("order and completeness refusals present",
      has('f"run {label} after {order[-1]}; readings "')
      and has('"run before it; an earlier run row is "')
      and has('"no default --version result line; "')
      and has('f"run {label}: result line with no {rc_key}; "'))
check("crossed-row tolerances exact",
      has('if run["nonzero"] > run["linear"] + 0.01:')
      and has('if run["peak"] + TOL < run[field]:')
      and has('if run["external"] + TOL < '
              'run["array_buffers"]:')
      and has('> 2.0:')
      and has('if snap_peak > runs[last_label]["peak"] + TOL:'))
check("snap subfield refusals present",
      has('snap = {k: float(m.group(k)) for k in')
      and has('if snap_peak + TOL < snap_rss:')
      and has('if snap["external"] + TOL < snap["array_buffers"]:')
      and has('snap["heap"] <= 0:'))
check("scalar shape bounds exact",
      has("ascii_digits(val) and len(val) <= 15")
      and src.count("int(val) <= 255") == 2
      and has('or val == "no-exe")'))
check("scalar provenance shape refusals present",
      has('"FRONTEND_MAX_RSS_KB", "SA_BYTES", "BACKEND_MAX_RSS_KB",')
      and has("KNOWN_SCALARS = (INT_SCALARS | SHA_SCALARS | set(MARKERS)")
      and has('if key not in KNOWN_SCALARS:')
      and has('f"unknown scalar {key}={show(val)}; the workflow "')
      and has("if key in POSITIVE_SCALARS and int(val) == 0:")
      and has('if "TEST_WASM_RC" not in scalars:')
      and has('"version result with no TEST_WASM_RC; the workflow "')
      and has("EXPECTED_CHECKS = 89"))
check("dangling marker refusals present",
      has('"LIFTOFF_ONLY marker with no following "')
      and has('"MODULE_PROBE marker with no following "')
      and has('"MODULE_LIFTOFF marker with no following "'))
check("unexplained rc refusal present",
      has('if rc != 0 and "stream_failed" not in runs[label]:')
      and has('"failure is unexplained, readings not trusted")'))
check("delta formulas exact",
      has("mainGrowth={r['after_main'] - r['release']:+.1f}MiB ")
      and has("peakOverRelease={r['peak'] - r['release']:+.1f}MiB ")
      and has("delta={r['stream_peak'] - r['peak']:+.1f}MiB\")")
      and src.count("l['peak'] - d['peak']") == 1
      and src.count("mo['peak'] - d['peak']") == 1
      and src.count("c['peak'] - d['peak']") == 1)
check("wall ratio shape exact",
      has('if den_ms == 0:\n        return "n/a"')
      and has('return f"{num_ms / den_ms:.2f}x"'))
check("main exit shapes exact",
      has('if argv == ["--self-test"]:')
      and has('"usage: readings-account.py READINGS_ENV | '
              '--self-test",')
      and src.count("return 2") == 2
      and has("return 1\n    return 0")
      and line_is("    sys.exit(main(sys.argv[1:]))"))

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/readings_account_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/readings_account_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
