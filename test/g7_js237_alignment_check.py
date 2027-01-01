#!/usr/bin/env python3
"""G7 js237 conformance alignment check (muse 112839).

Asserts the alignment record, the conformance vectors, and
the caller checklist state the same js237 readings, so the
three documents cannot drift apart silently:

- alignment doc names the evidence (95781dad, 19/19,
  node v24.22.1, wal_exempt 0) and its byte-level limit
- every conformance case 1..19 has an alignment row
- the four amended readings (case 12 execution-order
  concatenation, case 13 death semantics run -9 / close 0,
  case 16 leading-whitespace status 1 + case-insensitive,
  case 18 SIGKILL deadline death) appear in the alignment
  doc and in the vectors, and the superseded vector
  wordings are gone
- caller checklist carries the same readings and keeps
  the bootstrap-line counting question open
- no document claims serve+REST or a real LLM turn

Static only: no engine is run here. Exit 0 iff all pass.
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def flat(text):
    return re.sub(r"\s+", " ", text)


ALIGN_RAW = read("docs/G7-JS237-CONFORMANCE-ALIGNMENT.md")
VECTORS_RAW = read("docs/G7-SQLITE-EXTERN-CONFORMANCE.md")
CALLER_RAW = read("docs/G7-CALLER-ALIGNMENT.md")
ALIGN = flat(ALIGN_RAW)
VECTORS = flat(VECTORS_RAW)
CALLER = flat(CALLER_RAW)

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name
          + ((" :: " + detail) if detail and not cond else ""))
    if not cond:
        failures.append(name)


# --- evidence and limits ---------------------------------------------
for needle in ["95781dad", "19/19", "v24.22.1",
               "wal_exempt observed 0", "112830", "112839",
               "not per-case blob bytes",
               "not independently byte-verified",
               "no real LLM turn has run"]:
    check("align evidence: " + needle, needle in ALIGN)

# --- all 19 cases have a row ------------------------------------------
for n in range(1, 20):
    check("align row case %d" % n,
          re.search(r"^\| %d " % n, ALIGN_RAW, re.M) is not None)
    check("vector case %d" % n,
          re.search(r"^%d\. " % n, VECTORS_RAW, re.M) is not None)

# --- amended readings present in both docs -----------------------------
READINGS = [
    ("case12 execution order", "execution order"),
    ("case13 death", "death semantics"),
    ("case13 run -9", "answers -9"),
    ("case13 close 0", "close answers 0"),
    ("case16 status 1", "parse error status 1"),
    ("case16 case-insensitive", "case-insensitive"),
    ("case18 SIGKILL", "SIGKILL"),
    ("session-cumulative lines", "session-cumulative"),
    ("host WAL", "host WAL"),
    ("0600", "0600"),
]
for name, needle in READINGS:
    check("align reading: " + name, needle in ALIGN)
    check("vector reading: " + name,
          needle in VECTORS or name in ("host WAL", "0600"))

# --- superseded wordings gone ------------------------------------------
for stale in ["connection still usable",
              "next run on the same handle works",
              "no engine has run these yet",
              "define and document if multiple"]:
    check("stale gone: " + stale, stale not in VECTORS)

# --- caller checklist consistent ---------------------------------------
for needle in ["session-cumulative", "execution order",
               "parse error status 1", "case-insensitive",
               "SIGKILL", "bootstrap/pragma lines"]:
    check("caller reading: " + needle.replace("\n", " "),
          needle in CALLER)

# --- byte caliber (muse 112904 audit) ----------------------------------
# Cases 1 and 3 exported no blob drain; the docs must say
# so and must not claim all of 1..19 byte-verified.
for needle in ["Cases 1 and 3 exported no blob drain",
               "cases 2 and 4..19 are byte-verified",
               "neither is byte-verified"]:
    check("align byte caliber: " + needle, needle in ALIGN)
check("caller byte caliber: no drain cases named",
      "cases 1 and 3 exported no blob drain" in CALLER)
for name, doc in [("align", ALIGN), ("caller", CALLER),
                  ("vectors", VECTORS)]:
    check(name + " no 1..19 byte-verified overclaim",
          "every case 1..19 is byte-verified" not in doc)

# --- no overclaim -------------------------------------------------------
for name, doc in [("align", ALIGN), ("vectors", VECTORS)]:
    check(name + " no serve+REST pass claim",
          "serve+REST is still not claimed passing" in doc
          or "serve+REST is not claimed passing" in doc)

print()
if failures:
    print("%d FAILURES" % len(failures))
    sys.exit(1)
print("ALL PASS")
