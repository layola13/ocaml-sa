#!/usr/bin/env python3
"""Audit: the OCaml nonprofit/charity library surface.

No earlier audit pinned the established OCaml nonprofit
and charity library surface (found 2026-12-29):
donations and donor management, fundraising and
crowdfunding, volunteers, foundations and grantmaking,
food banks and shelters are how civic-sector software is
written, and a user project written against one of them
has no step here. Census: all 443 tracked .ml name none
of the 144 nonprofit words below
(nonprofit/charity/philanthropy/donation/donor/
fundraiser/crowdfunding/volunteer/ngo/foundation/
endowment/beneficiary/humanitarian/food_bank/shelter/
homeless/orphanage etc.), quoted or bare; grant/grants/
trust appear only exactly as censused -- compiler and
vendored senses, not a nonprofit library -- and no
tracked nonprofit-token path exists besides this audit.
The surface here is the vendored stdlib core plus the SA
extern host contract; donor data and payment providers
are the host side of the contract, deliberately. That
shape should change only deliberately, not drift in
unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent nonprofit-library names appear nowhere
  in any tracked .ml, quoted included;
- grant/grants/trust totals exactly as censused;
- no tracked nonprofit-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_nonprofit_charity_library_surface_audit.py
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

ZERO_WORDS = ['nonprofit', 'nonprofits', 'charity', 'charities', 'charitable', 'philanthropy', 'philanthropist', 'philanthropists', 'donation', 'donations', 'donor', 'donors', 'donate', 'donating', 'fundraiser', 'fundraisers', 'fundraising', 'crowdfunding', 'volunteer', 'volunteers', 'volunteering', 'ngo', 'ngos', 'foundation', 'foundations', 'grantmaker', 'grantmaking', 'endowment', 'endowments', 'beneficiary', 'beneficiaries', 'humanitarian', 'relief_effort', 'food_bank', 'food_pantry', 'soup_kitchen', 'shelter', 'shelters', 'homeless', 'homelessness', 'orphanage', 'orphanages', 'adoption', 'foster_care', 'blood_drive', 'blood_donation', 'organ_donation', 'missionary', 'missionaries', 'church', 'churches', 'mosque', 'mosques', 'synagogue', 'synagogues', 'temple', 'temples', 'parish', 'parishes', 'diocese', 'clergy', 'pastor', 'pastors', 'priest', 'priests', 'rabbi', 'rabbis', 'imam', 'imams', 'monk', 'monks', 'nun', 'nuns', 'charity_gala', 'gala', 'galas', 'auction', 'auctions', 'silent_auction', 'raffle', 'raffles', 'bake_sale', 'car_wash_drive', 'toy_drive', 'coat_drive', 'disaster_relief', 'red_cross', 'salvation_army', 'goodwill', 'united_way', 'habitat_for_humanity', 'doctors_without_borders', 'oxfam', 'unicef', 'amnesty', 'greenpeace', 'wwf', 'sponsor_child', 'child_sponsorship', 'microloan', 'microfinance', 'kiva', 'gofundme', 'patreon', 'kickstarter', 'indiegogo', 'donorbox', 'classy', 'raisely', 'fundraising_platform', 'grant_application', 'grant_proposal', 'grant_report', 'impact_report', 'social_enterprise', 'social_entrepreneur', 'b_corp', 'benefit_corporation', 'cooperative', 'cooperatives', 'mutual_aid', 'community_foundation', 'donor_advised_fund', 'planned_giving', 'bequest', 'bequests', 'legacy_giving', 'annual_giving', 'capital_campaign', 'major_gift', 'major_donor', 'donor_retention', 'donor_acquisition', 'volunteer_management', 'volunteer_hours', 'board_of_directors', 'trustee', 'trustees', 'fiduciary', 'stewardship', 'outreach', 'ministry_outreach', 'food_insecurity', 'housing_insecurity']
QUOTED_ZERO = ['"nonprofit"', '"charity"', '"donation"', '"donor"', '"volunteer"', '"foundation"']
WORD_TOTALS = {'grant': 1, 'grants': 1, 'trust': 6}
SELF = "scripts/ocaml_nonprofit_charity_library_surface_audit.py"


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
check("absent nonprofit-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent nonprofit-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"nonprofit|charity|philanthropy|donation|donor|fundrais|volunteer", p.lower())
    and p != SELF)
check("no tracked nonprofit-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
