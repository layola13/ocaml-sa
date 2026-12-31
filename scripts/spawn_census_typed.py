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


def _is_int(v):
    return type(v) is int


def _check_record(path, lineno, r):
    # The producer (bin/spawn_plan.ml site_to_json) emits one fixed
    # shape. Anything else is a torn or crossed census file, and
    # counting it anyway lies in the review numbers: a string
    # reasons field used to count per character, and hit=true
    # beside reasons double-counted a site the producer calls a
    # fallback (hit is reasons=[] and a plan, there). Refuse by
    # file and line instead of traceback or silent miscount.
    def bad(what):
        raise SystemExit("%s:%d: census record %s; refusing to count "
                         "a record the producer cannot emit"
                         % (path, lineno, what))
    if not isinstance(r, dict):
        bad("is not an object")
    for field, ok in (("rule", _is_int), ("enabled", lambda v: type(v) is bool),
                      ("unit", lambda v: isinstance(v, str)),
                      ("file", lambda v: isinstance(v, str)),
                      ("line", _is_int), ("col", _is_int),
                      ("hit", lambda v: type(v) is bool)):
        if field not in r or not ok(r[field]):
            bad("has no valid %s" % field)
    if r["line"] < 1 or r["col"] < 0:
        bad("has line/col outside the source it names")
    if not isinstance(r.get("reasons"), list) \
            or not all(isinstance(x, str) for x in r["reasons"]):
        bad("has reasons that is not a list of strings")
    # The producer deduplicates reasons as it collects them, so a
    # repeated reason is a torn record; counting it would make one
    # site read as two in the distribution the review trusts.
    if len(set(r["reasons"])) != len(r["reasons"]):
        bad("repeats a reason")
    plan = r.get("plan", "missing")
    if plan is not None:
        if not isinstance(plan, dict):
            bad("has plan that is neither null nor an object")
        if not isinstance(plan.get("stdio"), list) \
                or not all(isinstance(x, str) for x in plan["stdio"]):
            bad("has plan.stdio that is not a list of strings")
        if not isinstance(plan.get("close"), list) \
                or not all(isinstance(x, str) for x in plan["close"]):
            bad("has plan.close that is not a list of strings")
        if plan.get("cwd") is not None \
                and not isinstance(plan.get("cwd"), str):
            bad("has plan.cwd that is neither null nor a string")
        if type(plan.get("setsid")) is not bool:
            bad("has no valid plan.setsid")
        if not _is_int(plan.get("flags")):
            bad("has no valid plan.flags")
        # plan.exec is null when the child has no exec yet; that
        # is a producer shape, not corruption.
        exe = plan.get("exec", "missing")
        if exe is not None and not (isinstance(exe, dict)
                                    and isinstance(exe.get("kind"), str)):
            bad("has plan.exec that is neither null nor an object "
                "with a kind")
    # The producer defines hit as exactly (no reasons and a plan),
    # so the converse is corruption too: hit=false beside empty
    # reasons and a plan counts as a fallback no reason explains,
    # and the distribution silently loses the site.
    if r["hit"] != (not r["reasons"] and plan is not None):
        bad("claims hit with reasons or without a plan, or denies "
            "a hit its reasons and plan make")


def load(path):
    sites = {}
    try:
        f = open(path)
    except OSError as e:
        raise SystemExit("%s: cannot read census (%s); refusing to "
                         "report numbers for a file that is not there"
                         % (path, e.strerror or e))
    with f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError as e:
                raise SystemExit("%s:%d: census line is not JSON (%s); "
                                 "a torn line would count as a call "
                                 "site that does not exist"
                                 % (path, lineno, e))
            _check_record(path, lineno, r)
            # A vendored unit can be checked in more than one
            # process. The site is the identity, and two records of
            # one site that disagree would be a recognizer bug worth
            # hearing about rather than averaging away.
            key = (r["file"], r["line"], r["col"])
            if key in sites and sites[key] != r:
                print("warning: site %s recorded twice, differently" % (key,),
                      file=sys.stderr)
            sites[key] = r
    if not sites:
        # An empty file is indistinguishable from a warm or torn
        # run that never reached the recognizer; reporting 0 sites
        # would read as a clean program in the review table.
        raise SystemExit("%s: census has no records; an empty file "
                         "cannot tell a fork-free program from a run "
                         "that never reached the recognizer" % path)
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
                p["exec"]["kind"] if p["exec"] else "-",
                "/".join(p["stdio"]), len(p["close"]),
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
