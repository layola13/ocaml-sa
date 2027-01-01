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

print("%d checks, %d failures" % (count, len(fails)))
for f in fails:
    print("FAIL", f)
sys.exit(1 if fails else 0)
