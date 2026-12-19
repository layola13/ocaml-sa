#!/usr/bin/env python3
"""Read a Typedtree spawn census and print the numbers the review asks for.

The compiler writes one JSON record per Unix.fork call site when
OCAML_SA_SPAWN_CENSUS names a path (bin/spawn_plan.ml, rule v2).
scripts/spawn_census.py is the v1 source-text scan, which can count
a tree without compiling it; this one reads what the recognizer
that would actually emit the transform decided, plans included.

The output is the review table's three numbers -- hits, fallbacks,
and the reason distribution -- plus the two views that make the
distribution actionable: how many sites have exactly one reason,
since those are what a single relaxed rule would buy, and the
incremental three numbers against a previous census, which is what
R10 requires before a changed recognizer counts as reviewed. A
bigger hit total on its own is not a review.

A census run has to be a cold run. Units served from the unit cache
are not type-checked, so their call sites never reach the
recognizer, and a warm census would quietly count a subset of the
program. The script cannot tell a warm file from a small program,
so it prints the unit count it saw and leaves the cold part to the
person running it.
"""
import argparse
import collections
import json
import os
import sys


def load(path):
    sites = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            # A vendored unit can be checked in more than one
            # process. The site is the identity, and two records of
            # one site that disagree would be a recognizer bug worth
            # hearing about rather than averaging away.
            key = (r["file"], r["line"], r["col"])
            if key in sites and sites[key] != r:
                print("warning: site %s recorded twice, differently" % (key,),
                      file=sys.stderr)
            sites[key] = r
    return sorted(sites.values(), key=lambda r: (r["file"], r["line"], r["col"]))


def distribution(sites):
    c = collections.Counter()
    for s in sites:
        c.update(s["reasons"])
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("census")
    ap.add_argument("--previous", help="an earlier census, for R10's increments")
    ap.add_argument("--root", default="", help="strip this prefix from file names")
    ap.add_argument("--only", default="", help="keep sites whose file contains this")
    a = ap.parse_args()

    sites = load(a.census)
    if a.only:
        sites = [s for s in sites if a.only in s["file"]]
    rules = sorted({s["rule"] for s in sites})
    hits = [s for s in sites if s["hit"]]
    plans = [s for s in sites if s["plan"]]
    print("rule %s, transform enabled: %s"
          % (",".join(str(r) for r in rules),
             any(s["enabled"] for s in sites)))
    print("sites %d in %d units; hits %d; fallbacks %d; plans built %d"
          % (len(sites), len({s["unit"] for s in sites}), len(hits),
             len(sites) - len(hits), len(plans)))
    print()
    print("reason distribution (a site counts once per reason it has):")
    for reason, n in distribution(sites).most_common():
        only = sum(1 for s in sites if s["reasons"] == [reason])
        print("  %-24s %3d sites, %d of them for this reason alone"
              % (reason, n, only))
    print()
    print("sites:")
    for s in sites:
        name = s["file"]
        if a.root and name.startswith(a.root):
            name = name[len(a.root):].lstrip("/")
        plan = ""
        if s["plan"]:
            p = s["plan"]
            plan = " [%s stdio=%s close=%d cwd=%s setsid=%s flags=%d]" % (
                p["exec"]["kind"], "/".join(p["stdio"]), len(p["close"]),
                p["cwd"] or "-", p["setsid"], p["flags"])
        print("  %s:%d %s %s%s" % (
            name, s["line"], "HIT" if s["hit"] else "   ",
            ",".join(s["reasons"]) or "-", plan))
    if a.previous:
        old = load(a.previous)
        if a.only:
            old = [s for s in old if a.only in s["file"]]
        print()
        print("increment against %s:" % os.path.basename(a.previous))
        print("  hits %+d, fallbacks %+d"
              % (len(hits) - sum(1 for s in old if s["hit"]),
                 (len(sites) - len(hits)) - sum(1 for s in old if not s["hit"])))
        now, before = distribution(sites), distribution(old)
        for reason in sorted(set(now) | set(before)):
            if now[reason] != before[reason]:
                print("  %-24s %+d" % (reason, now[reason] - before[reason]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
