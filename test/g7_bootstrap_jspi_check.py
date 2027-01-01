#!/usr/bin/env python3
"""Mechanical check for muse 112959 section.

Re-derives the caller bootstrap line shapes from the transport
patch, recomputes the bootstrap line-number probe predictions in
docs/G7-BOOTSTRAP-LINE-PROBE.md, and asserts the JSPI mock-turn
checklist still covers the fixture on disk. Runs no engine and no
browser; claims no engine or turn result.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
fails = []
count = 0


def check(name, ok, detail=""):
    global count
    count += 1
    if not ok:
        fails.append("%s %s" % (name, detail))


patch = (ROOT / "patches/ococ194-sqlite-transport-extern.patch").read_text()
probe_doc = (ROOT / "docs/G7-BOOTSTRAP-LINE-PROBE.md").read_text()
checklist = (ROOT / "docs/JSPI-MOCK-TURN-CHECKLIST.md").read_text()
fixture = (ROOT / "docs/JSPI-FIXTURE-SSE.txt").read_text()

# --- bootstrap shapes re-derived from the patch ---
for frag in ['".bail on\\n.mode list\\n.headers off\\n"',
             '"PRAGMA journal_mode = WAL;\\n"',
             '"PRAGMA synchronous = NORMAL;\\n"',
             '"PRAGMA busy_timeout = 5000;\\n"',
             'cache_size_pragma ()',
             '"PRAGMA foreign_keys = ON;\\n"',
             'bootstrap_sql ~wal']:
    check("patch contains %s" % frag, frag in patch)
check("journal line conditional on wal",
      '(if wal then "PRAGMA journal_mode = WAL;\\n" else "")' in patch)

extern_lines = [".bail on", ".mode list", ".headers off",
                "PRAGMA synchronous = NORMAL;",
                "PRAGMA busy_timeout = 5000;",
                "PRAGMA cache_size = -N;",
                "PRAGMA foreign_keys = ON;"]
spawn_lines = extern_lines[:3] + ["PRAGMA journal_mode = WAL;"] \
    + extern_lines[3:]
check("extern bootstrap 7 lines", len(extern_lines) == 7)
check("spawn bootstrap 8 lines", len(spawn_lines) == 8)
dot = [l for l in extern_lines if l.startswith(".")]
pragma = [l for l in extern_lines if l.startswith("PRAGMA")]
check("3 dot + 4 pragma", len(dot) == 3 and len(pragma) == 4)

# --- probe predictions recomputed ---
p1 = {"H1": len(extern_lines) + 1, "H2": len(pragma) + 1, "H3": 1}
check("P1 predictions 8/5/1", p1 == {"H1": 8, "H2": 5, "H3": 1}, str(p1))
check("P1 predictions pairwise distinct", len(set(p1.values())) == 3)
check("P2 dot-only H1=4", len(dot) + 1 == 4)
check("P3 pragma-only H1=H2=5", len(pragma) + 1 == 5)
check("P4 cumulative=3", 2 + 1 == 3)
check("P5 blank/comment/multiline H1=5", 4 + 1 == 5)
check("P9 runtime H1=10", len(extern_lines) + 1 + 2 == 10)
check("spawn oracle line 9 shape", len(spawn_lines) + 1 == 9)

for needle in ["H1 predicts 8, H2 predicts 5", "line 9", "line 8",
               "P1 discriminator", "P7 respawn reset",
               "P8 first-connect", "Parity offset",
               "comment placeholder", "112881", "054bc18c",
               "serve+REST", "not claimed"]:
    check("probe doc names %r" % needle, needle in probe_doc)
for bad in ["every case 1..19 byte-verified", "serve+REST passing",
            "real LLM turn has run"]:
    check("probe doc avoids %r" % bad, bad not in probe_doc)

# --- fixture shape on disk ---
segments = re.split(r"^## ", fixture, flags=re.M)[1:]
check("fixture 4 segments", len(segments) == 4, str(len(segments)))
frames = 0
for i, seg in enumerate(segments):
    datas = [l[6:] for l in seg.splitlines() if l.startswith("data: ")]
    check("segment %d ends [DONE]" % i, datas and datas[-1] == "[DONE]")
    body = datas[:-1]
    frames += len(body)
    parsed = [json.loads(d) for d in body]
    finishes = [c.get("finish_reason") for p in parsed
                for c in p.get("choices", []) if c.get("finish_reason")]
    check("segment %d finish before DONE" % i, len(finishes) >= 1)
check("fixture JSON frames 19", frames == 19, str(frames))
check("fixture read tool", '"name": "read"' in fixture)
check("fixture shell negative", '"name": "shell"' in fixture)
check("fixture MOCK_TOOL_OK named", "MOCK_TOOL_OK" in fixture)

# --- checklist coverage ---
for needle in ["Segment A", "Segment B", "Segment C", "Segment D",
               "ocaml_sa_fetch_start", "ocaml_sa_fetch_read",
               "ocaml_sa_fetch_close", "ocaml_sa_u_sleep_ns",
               "api.callAsync", "call_mock_1", "mock-fixture.txt",
               "coalesces", "step boundary", "ask_mutex",
               "loud-unavailable", "not exercised",
               "Worker-death", "G7-BOOTSTRAP-LINE-PROBE.md",
               "no real", "not claimed"]:
    check("checklist names %r" % needle, needle in checklist)
check("checklist boxes present", checklist.count("- [ ]") >= 20,
      str(checklist.count("- [ ]")))

# --- placeholder design draft (muse 112970), not landed ---
design = (ROOT / "docs/G7-PLACEHOLDER-LINE-DESIGN.md").read_text()
placeholder = "-- journal_mode=WAL owned by host on extern transport\n"
check("placeholder 54 bytes one line",
      len(placeholder.encode()) == 54 and placeholder.count("\n") == 1)
check("placeholder semicolon/quote/backslash free",
      not any(c in placeholder for c in ";\"'\\"))
check("placeholder not landed in patch", placeholder.strip() not in patch)
check("patch still sends empty else branch",
      patch.count('(if wal then "PRAGMA journal_mode = WAL;\\n" else "")') == 2,
      str(patch.count('else "")')))
extern_script = (".bail on\n.mode list\n.headers off\n"
                 "PRAGMA synchronous = NORMAL;\n"
                 "PRAGMA busy_timeout = 5000;\n"
                 "PRAGMA cache_size = -2000;\n"
                 "PRAGMA foreign_keys = ON;\n")
spawn_script = extern_script.replace(
    "PRAGMA synchronous",
    "PRAGMA journal_mode = WAL;\nPRAGMA synchronous")
ph_script = extern_script.replace(
    "PRAGMA synchronous", placeholder + "PRAGMA synchronous")
err_line = "SELECT * FROM nope_probe;\n"
check("error line 26 bytes", len(err_line.encode()) == 26)
for name, script, nbytes, nlines in [
        ("P1 extern+error", extern_script + err_line, 169, 8),
        ("spawn+error", spawn_script + err_line, 196, 9),
        ("extern+placeholder+error", ph_script + err_line, 223, 9),
        ("extern no error", extern_script, 143, 7),
        ("extern+placeholder no error", ph_script, 197, 8),
        ("spawn no error", spawn_script, 170, 8)]:
    check("%s %d bytes %d lines" % (name, nbytes, nlines),
          len(script.encode()) == nbytes
          and script.count("\n") == nlines,
          "%d/%d" % (len(script.encode()), script.count("\n")))
check("placeholder is line 4 where spawn pragma sits",
      ph_script.splitlines()[3] == placeholder.strip()
      and spawn_script.splitlines()[3] == "PRAGMA journal_mode = WAL;")
check("following lines keep spawn numbers",
      ph_script.splitlines()[4:] == spawn_script.splitlines()[4:])
for needle in ["112970", "609254494cfd", "211e6272ee1f",
               "01401fc89a94", "line 8", "line 9", "Landing gate",
               "P5 line 5", "not landed", "bootstrap_sql ~wal",
               "serve+REST", "not claimed"]:
    check("design names %r" % needle, needle in design)
for bad in ["placeholder has landed", "serve+REST passing",
            "real LLM turn has run"]:
    check("design avoids %r" % bad, bad not in design)

# --- checklist vs xiaohuoche probe alignment (muse 112987) ---
align = (ROOT / "docs/JSPI-CHECKLIST-PROBE-ALIGNMENT.md").read_text()
rows = re.findall(r"^\| ([FABCDSKT]\d) \|[^|]+\| "
                  r"(PROVEN|PARTIAL|UNPROVEN|OUT-OF-SCOPE) \|",
                  align, flags=re.M)
check("alignment 33 rows", len(rows) == 33, str(len(rows)))
check("alignment ids unique", len({r[0] for r in rows}) == 33)
from collections import Counter
verdicts = Counter(v for _, v in rows)
check("alignment verdict counts 0/8/20/5",
      verdicts == Counter({"PARTIAL": 8, "UNPROVEN": 20,
                           "OUT-OF-SCOPE": 5}),
      str(dict(verdicts)))
check("alignment rows cover fixed + every checkbox",
      len(rows) == 4 + checklist.count("- [ ]"),
      "%d vs 4+%d" % (len(rows), checklist.count("- [ ]")))
for needle in ["112547", "ccdc8e8", "b94b65b",
               "options.jspi.externs", "api.mainAsync",
               "api.callAsync", "syncDelay", "50ms",
               "tickedDuringPark=true", "mainAsync=150",
               "coi=false", "sab=undefined", "551/0",
               "trying to suspend without promising",
               "SA_JSPI_UNAVAILABLE", "0 PROVEN",
               "re-entrant", "serve+REST is not"]:
    check("alignment names %r" % needle, needle in align)
for bad in ["mock turn works", "real LLM turn has run",
            "serve+REST passing"]:
    check("alignment avoids %r" % bad, bad not in align)
for needle in ["SA_JSPI_UNAVAILABLE", "syncDelay",
               "JSPI-CHECKLIST-PROBE-ALIGNMENT.md",
               "api.mainAsync"]:
    check("checklist now names %r" % needle, needle in checklist)


# --- synchronous-export re-entrancy probe design (muse 113003) ---
reent = (ROOT / "docs/JSPI-REENTRANT-EXPORT-PROBE.md").read_text()
for probe in ["R0 baseline", "R1 minimal mechanism",
              "R2 second admit", "R3 interrupt while parked",
              "R4 permission reply", "R5 unknown and settled",
              "R6 negative control", "R7 negative control",
              "R8 allocation and exception"]:
    check("reentrancy probe %r" % probe, probe in reent)
for needle in ["113003", "112547", "tickedDuringPark=true",
               "tick is not a re-entrant WASM export",
               "controlled deferred", "order log",
               "drain promise unsettled", "returns 42",
               "pair (42, 7)", "begin_drain",
               "wake_pending_inbox", "fetch_close abort",
               "single pending ask", "loud no-op",
               "trying to suspend without promising",
               "second promising entry", "drain token",
               "GC roots", "Gate R-mechanism", "Gate R-drain",
               "Gate R-ask", "before segment B",
               "serve+REST is not", "a real LLM turn has not run",
               "draft names are not coded against"]:
    check("reentrancy names %r" % needle, needle in reent)
for bad in ["real LLM turn has run", "serve+REST passing"]:
    check("reentrancy avoids %r" % bad, bad not in reent)
check("checklist cross-refs reentrancy probe",
      "JSPI-REENTRANT-EXPORT-PROBE.md" in checklist)
check("alignment cross-refs reentrancy probe",
      "JSPI-REENTRANT-EXPORT-PROBE.md" in align)
check("reentrancy gates map checklist items",
      all(s in reent for s in ["S1", "S2", "S3", "S4", "T2", "B2"]))

# --- sunny exact-byte readings + xiaohuoche naming (113032/113033) ---
for needle in ["113032", "be717476", "P1 line 8", "P5 line 5",
               "P6 line 2", "per-handle", "wal_exempt=0",
               "still owed", "still not landed"]:
    check("design names sunny %r" % needle, needle in design)
for needle in ["113033", "callAsync(\"main\")", "sa_fetch_start",
               "sa_time_sleep_ns", "ocaml_sa_permission_ask",
               "ocaml_sa_question_ask", "do not bind",
               "counts stay"]:
    check("alignment names %r" % needle, needle in align)
boundary = (ROOT / "docs/JSPI-TURN-BOUNDARY.md").read_text()
for needle in ["113033", "sa_fetch_start/read/close",
               "ocaml_sa_permission_ask", "sa_time_sleep_ns"]:
    check("boundary names %r" % needle, needle in boundary)
for needle in ["113033", "sa_time_sleep_ns",
               "ocaml_sa_permission_ask"]:
    check("checklist names %r" % needle, needle in checklist)
check("reentrancy entry confirmed, ask names confirmed",
      "113033" in reent and "ocaml_sa_permission_ask" in reent)

# --- entry/extern ruling table (muse 113037) ---
ruling = (ROOT / "docs/JSPI-ENTRY-EXTERN-RULING.md").read_text()
for needle in ["113037", "113033", "api.callAsync(name, ...args)",
               'callAsync("main")', "alias only",
               "ocaml_sa_fetch_start", "ocaml_sa_fetch_read",
               "ocaml_sa_fetch_close", "sa_time_sleep_ns",
               "sa_fetch_start / sa_fetch_read / sa_fetch_close",
               "do not bind", "ocaml_sa_u_sleep_ns",
               "wraps nothing", "sa_task_sleep_ns",
               "ocaml_sa_permission_ask", "ocaml_sa_question_ask",
               "113079", "confirmed name",
               "implementation owed", "options.jspi.externs",
               "jspi:true", "exactly these six",
               "0 PROVEN / 8 PARTIAL / 20 UNPROVEN / 5 OUT-OF-SCOPE",
               "serve+REST is not", "a real LLM turn has not run",
               "still not landed", "Cluster138 done (xiaohuoche 551bf33)"]:
    check("ruling names %r" % needle, needle in ruling)
for bad in ["real LLM turn has run", "serve+REST passing",
            "mock turn works"]:
    check("ruling avoids %r" % bad, bad not in ruling)
for needle in ["113113", "0e60842", "does not yet bind",
               "no headers block and no out slot",
               "no abort flag", "memKey=false",
               "name gate stays red", "not claimed green"]:
    check("ruling fetch-delivery %r" % needle, needle in ruling)
check("checklist cross-refs ruling table",
      "JSPI-ENTRY-EXTERN-RULING.md" in checklist)
check("alignment cross-refs ruling table",
      "JSPI-ENTRY-EXTERN-RULING.md" in align)
# canonical list is exactly the six imports, in order (113079)
canon = ruling.split("exactly these six",1)[1].split("## Extern",1)[0]
listed = [ln.strip("- ").strip() for ln in canon.splitlines()
          if ln.startswith("- ")]
check("ruling canonical externs exactly six in order",
      listed == ["ocaml_sa_fetch_start", "ocaml_sa_fetch_read",
                 "ocaml_sa_fetch_close", "sa_time_sleep_ns",
                 "ocaml_sa_permission_ask", "ocaml_sa_question_ask"],
      str(listed))
for doc_name, doc in [("checklist", checklist), ("alignment", align),
                      ("boundary", boundary), ("reentrancy", reent)]:
    check(doc_name + " ask names confirmed 113079",
          "113079" in doc and "ocaml_sa_permission_ask" in doc
          and "pending lion/muse" not in doc)

# --- ask extern frontend emission design (muse 113086) ---
ask = (ROOT / "docs/JSPI-ASK-EXTERN-EMIT-DESIGN.md").read_text()
for needle in ["113086", "113079", "Design only",
               "Nothing in\nthis draft is emitted yet",
               "ocaml_sa_permission_ask", "ocaml_sa_question_ask",
               "external permission_ask : string -> int array * string",
               "external question_ask : string -> int array * string",
               "ary 1", "call-kind list as ocaml_fetch_start",
               "@extern ocaml_sa_permission_ask(&req: ptr, req_len: u64, &ans: ptr, ans_cap: u64, mode: i64, &out: ptr) -> i64",
               "@extern ocaml_sa_question_ask(&req: ptr, req_len: u64, &ans: ptr, ans_cap: u64, mode: i64, &out: ptr) -> i64",
               "copy them before its first await",
               "collect (below; must not ask again",
               "never a silent approval",
               "status 1", "status 2", "status 3",
               "65536", "67108864",
               "ocaml_io_scratch", "ocaml_thr_release",
               "loud-absent", "DCE drops the family",
               "Cluster138\n   first",
               "0 PROVEN / 8 PARTIAL / 20 UNPROVEN / 5 OUT-OF-SCOPE",
               "serve+REST is not", "a real LLM turn has not run",
               "still not landed", "lion"]:
    check("ask design names %r" % needle, needle in ask)
for bad in ["real LLM turn has run", "serve+REST passing",
            "ask externs are emitted", "six bound externs are"]:
    check("ask design avoids %r" % bad, bad not in ask)
check("ruling cross-refs ask design",
      "JSPI-ASK-EXTERN-EMIT-DESIGN.md" in ruling)
# design must not claim emission in code yet: frontend still lacks ask externs
main_ml = (ROOT / "bin/main.ml").read_text()
check("ask not yet emitted in bin/main.ml",
      "@extern ocaml_sa_permission_ask" not in main_ml
      and "@extern ocaml_sa_question_ask" not in main_ml)

# --- ask mock-host probes A2-A5 (muse 113098) ---
for needle in ["113098", "test/jspi_ask_mock_host_probe.py",
               "50 checks, 0 failures", "65537-byte and",
               "200000-byte", "detail 111 verbatim",
               "second pending ask of the same",
               "negative control and failed A3",
               "mock-host\nprotocol shape only"]:
    check("ask design names probe %r" % needle, needle in ask)
import subprocess
probe_run = subprocess.run(
    [sys.executable, str(ROOT / "test/jspi_ask_mock_host_probe.py")],
    capture_output=True, text=True)
check("ask mock-host probe exit 0", probe_run.returncode == 0,
      probe_run.stdout + probe_run.stderr)
for line in ["A2 PASS", "A3 PASS", "A4 PASS", "A5 PASS",
             "50 checks, 0 failures"]:
    check("ask mock-host probe prints %r" % line,
          line in probe_run.stdout)


# --- xiaohuoche G7 delivery (113206) ---
conf = (ROOT / "docs/G7-SQLITE-EXTERN-CONFORMANCE.md").read_text()
for needle in ["113206", "f788fbc", "551bf33", "557/557",
               "19 cases / 32 checks", "wal_exempt file=0",
               "wal_exempt=1 is explicit", "ENOSYS loud",
               "busy_timeout pragma line 5000",
               "REAL integer", "cannot be\ninterrupted by the deadline check",
               "OPFS preload/flush are host api calls",
               "A real LLM turn has not run"]:
    check("g7 delivery names %r" % needle, needle in conf)

# --- fetch thin adapter (muse 113346) ---
ruling = (ROOT / "docs/JSPI-ENTRY-EXTERN-RULING.md").read_text()
for needle in ["113346", "fetch-transport.mjs", "makeFetchExterns",
               "29 checks, 0 failures",
               "green at the adapter level",
               "out[1] reads 0 = unreported",
               "113401", "sa_fetch_status",
               "37 checks, 0 failures"]:
    check("fetch adapter names %r" % needle, needle in ruling)
for needle in ["ruled in muse 113346",
               "the line surfaces, per real sqlite behavior",
               "registered drift, semantics unchanged",
               "registered known limitation"]:
    check("g7 residual ruling names %r" % needle, needle in conf)
adapter_run = subprocess.run(
    ["node", str(ROOT / "scripts/wasm-browser/fetch-transport.test.mjs")],
    capture_output=True, text=True)
check("fetch adapter probe exit 0", adapter_run.returncode == 0,
      adapter_run.stdout + adapter_run.stderr)
check("fetch adapter probe prints 37 checks",
      "37 checks, 0 failures" in adapter_run.stdout)

print("%d checks, %d failures" % (count, len(fails)))
for f in fails:
    print("FAIL", f)
sys.exit(1 if fails else 0)
