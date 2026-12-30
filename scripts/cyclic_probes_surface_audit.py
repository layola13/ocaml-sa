#!/usr/bin/env python3
"""Audit: the cyclic probes keep their roster and stock readings.

test/cyclic_probes holds four probes that do not belong in the
gate (gate_coverage_audit pins that decision and its marker).
They were written with no OCaml toolchain at hand and had never
run; on 2026-12-31 the stock 4.14.1 side was run and the readings
recorded at the end of test/cyclic_probes/README.md. Ours has not
been run against them, and the README says so -- this audit pins
that honesty along with the readings, so the recorded stock
behaviour cannot quietly rot or be upgraded into a two-sided
claim nobody measured.

Pinned, 2026-12-31:
- live roster is exactly the four probes, count 4;
- each probe is named in the README's probes list;
- the stock readings anchors are present: order prints plain n /
  cyclic xs / cyclic ys / discarded / done 1 42 1, shapes prints
  stock accepted all of these, copy_identity prints tail is xs
  true with closure returns xs false, nonterminating records
  timeout exit 124 and the 20 second capped compare run;
- the not-yet-run-against-ours honesty sentence is present;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/cyclic_probes_surface_audit.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]

EXPECTED_PROBES = ["copy_identity", "nonterminating", "order",
                   "shapes"]
EXPECTED_PROBE_COUNT = 4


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


live = sorted(f[:-3] for f in os.listdir(
    os.path.join(ROOT, "test", "cyclic_probes"))
    if f.endswith(".ml"))
check("live roster equals pin",
      live == EXPECTED_PROBES
      and len(live) == EXPECTED_PROBE_COUNT,
      "live %r" % (live,))

readme = read("test/cyclic_probes/README.md")
check("manual marker present",
      "do not belong in the gate" in readme)
for probe in EXPECTED_PROBES:
    check("README names %s.ml" % probe,
          ("`%s.ml`" % probe) in readme)

check("stock readings section present",
      "## Stock 4.14.1 readings, 2026-12-31" in readme)
check("order reading anchored",
      "plain n, cyclic xs," in readme
      and "cyclic ys, discarded, then done 1 42 1" in readme)
check("shapes reading anchored",
      '"stock accepted' in readme
      and "all five refused shapes are legal stock" in readme)
check("copy_identity reading anchored",
      '"tail is xs true, closure' in readme
      and "returns xs false" in readme)
check("nonterminating reading anchored",
      "timeout exit 124" in readme
      and "512 MiB address-space cap" in readme
      and "after 20 seconds" in readme)
check("ours-not-run honesty present",
      "Ours has not" in readme
      and "nothing below claims a two-sided match" in readme)

check("README scripts index lists this audit",
      "scripts/cyclic_probes_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/cyclic_probes_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
