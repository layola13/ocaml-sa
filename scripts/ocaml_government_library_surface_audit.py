#!/usr/bin/env python3
"""Audit: the OCaml government/public-sector library surface.

The legal audit pins law shapes and the education audit
pins school shapes, but nothing pinned the established
OCaml government and public-sector library surface
(found 2026-12-29): elections and voter registration,
municipal and civil-service administration, citizen
records and public benefits are how civic software is
written, and a user project written against one of them
has no step here. Census: all 443 tracked .ml name none
of the 115 government words below
(government/municipal/mayor/election/voter/ballot/
referendum/democracy/ministry/civil_service/citizen/
passport/treasury/police/firefighter/embassy/fema
etc.), quoted or bare; candidate/candidates/census/
policy/public/service/authority appear only exactly as
censused -- compiler candidates, code censuses, GC
policy and service/authority senses in comments and
identifiers, not a government library -- and no tracked
government-token path exists besides this audit (the
spawn_census scripts are compiler censuses). The
surface here is the vendored stdlib core plus the SA
extern host contract; civic data and providers are the
host side of the contract, deliberately. That shape
should change only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent government-library names appear nowhere
  in any tracked .ml, quoted included;
- candidate/candidates/census/policy/public/service/
  authority totals exactly as censused;
- no tracked government-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_government_library_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]
STDLIB_ML = [
    "stdlib/arg.ml", "stdlib/array.ml", "stdlib/atomic.ml",
    "stdlib/bool.ml", "stdlib/buffer.ml", "stdlib/bytes.ml",
    "stdlib/camlinternalAtomic.ml", "stdlib/camlinternalFormat.ml", "stdlib/camlinternalFormatBasics.ml",
    "stdlib/char.ml", "stdlib/condition.ml", "stdlib/ephemeron.ml",
    "stdlib/event.ml", "stdlib/filename.ml", "stdlib/format.ml",
    "stdlib/fun.ml", "stdlib/hashtbl.ml", "stdlib/in_channel.ml",
    "stdlib/int.ml", "stdlib/list.ml", "stdlib/map.ml",
    "stdlib/marshal.ml", "stdlib/mutex.ml", "stdlib/obj.ml",
    "stdlib/option.ml", "stdlib/out_channel.ml", "stdlib/printexc.ml",
    "stdlib/printf.ml", "stdlib/queue.ml", "stdlib/random.ml",
    "stdlib/result.ml", "stdlib/scanf.ml", "stdlib/semaphore.ml",
    "stdlib/seq.ml", "stdlib/set.ml", "stdlib/stack.ml",
    "stdlib/string.ml", "stdlib/thread.ml", "stdlib/uchar.ml",
    "stdlib/unix.ml", "stdlib/weak.ml",
]

ZERO_WORDS = ['government', 'governmental', 'municipality', 'municipal', 'mayor', 'governor', 'senator', 'congressman', 'parliamentarian', 'election', 'elections', 'voter', 'voters', 'voting', 'ballot', 'ballots', 'referendum', 'campaign', 'campaigns', 'democracy', 'democratic', 'republic', 'republican', 'democrat', 'democrats', 'ministry', 'ministries', 'bureaucracy', 'bureaucrat', 'civil_service', 'public_sector', 'public_service', 'citizen', 'citizens', 'citizenship', 'passport', 'passports', 'treasury', 'irs', 'customs_border', 'police', 'policeman', 'sheriff', 'firefighter', 'firefighters', 'ambulance', 'paramedic', 'voting_machine', 'polling_station', 'electoral', 'constituency', 'constituencies', 'lobby', 'lobbyist', 'lobbying', 'politician', 'politicians', 'policy_maker', 'policymaker', 'welfare', 'social_security', 'pension', 'pensions', 'unemployment_benefit', 'food_stamps', 'medicare', 'medicaid', 'veterans_affairs', 'public_works', 'infrastructure_grant', 'zoning_board', 'city_council', 'town_hall', 'county_clerk', 'registrar_of_voters', 'birth_certificate', 'death_certificate', 'marriage_license', 'drivers_license', 'vehicle_registration', 'voter_registration', 'absentee_ballot', 'early_voting', 'gerrymandering', 'filibuster', 'impeachment', 'inauguration', 'cabinet_secretary', 'prime_minister', 'head_of_state', 'diplomatic', 'diplomat', 'diplomats', 'embassy', 'embassies', 'consulate', 'consulates', 'foreign_affairs', 'homeland_security', 'border_patrol', 'national_guard', 'military_base', 'public_school', 'school_board', 'library_card', 'public_library', 'post_office', 'postal_service', 'dmv', 'fbi', 'cia', 'nsa', 'dea', 'atf', 'fema']
QUOTED_ZERO = ['"government"', '"election"', '"voter"', '"ballot"', '"municipal"', '"citizen"']
WORD_TOTALS = {'candidate': 22, 'candidates': 12, 'census': 33, 'policy': 5, 'public': 9, 'service': 8, 'authority': 3}
SELF = "scripts/ocaml_government_library_surface_audit.py"


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
stdlib_ml = sorted(p for p in tracked
                   if p.startswith("stdlib/")
                   and p.endswith(".ml"))
check("vendored stdlib .ml set exactly as censused",
      stdlib_ml == STDLIB_ML, str(stdlib_ml))
all_ml = [p for p in tracked if p.endswith(".ml")]
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for word in ZERO_WORDS:
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + word] += n
check("absent government-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent government-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"government|municipal|election|voter|ballot|citizen|passport", p.lower())
    and p != SELF)
check("no tracked government-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
