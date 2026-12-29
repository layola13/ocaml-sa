#!/usr/bin/env python3
"""Audit: the OCaml genealogy library surface.

No earlier audit pinned the established genealogy
library surface (found 2026-12-29): pedigree and
descendant charts, vital and census records, GEDCOM
exchange, record linkage and DNA ancestry are how
family-history software is written, and a user project
written against one of them has no step here; the
publishing audit pins the publishing surface, the
government audit pins the government surface, the
nonprofit audit pins the charity surface, the legal
audit already pins marriage/divorce single words
(avoided here) and the biology audit already pins
ancestry/ancestors (avoided here), none pins the
genealogy surface. Census: all 443 tracked .ml name
none of the 131 genealogy words below, quoted or bare;
the ambiguous words appear only exactly as censused --
grandparent/grandchild/inheritance/twin/father/parent/
child/children only compiler, process and vendored
senses -- and no tracked genealogy-token path exists
besides this audit. The surface here is the vendored
stdlib core plus the SA extern host contract;
genealogy tooling is the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent genealogy-library names appear nowhere
  in any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked genealogy-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_genealogy_library_surface_audit.py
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

ZERO_WORDS = ['genealogist', 'family_tree', 'kinship', 'lineage', 'heredity', 'clan', 'tribe', 'surname', 'maiden_name', 'obituary', 'cemetery', 'gravestone', 'marriage_certificate', 'census_record', 'parish_register', 'gedcom', 'familysearch', 'myheritage', 'findagrave', 'dna_ancestry', 'haplogroup', 'cousin', 'nephew', 'niece', 'spouse', 'widow', 'widower', 'orphan', 'probate_record', 'heir', 'heirloom', 'bloodline', 'progeny', 'offspring', 'forebear', 'matrilineal', 'patrilineal', 'consanguinity', 'stepfather', 'stepmother', 'half_sibling', 'baptism', 'christening', 'burial', 'funeral', 'memorial', 'epitaph', 'tombstone', 'mausoleum', 'catacomb', 'crypt', 'grave', 'tomb', 'ancestor', 'descendant', 'descendants', 'twins', 'triplet', 'stillborn', 'adoption_record', 'will_testament', 'in_law', 'affinity', 'mitochondrial', 'y_chromosome', 'autosomal', 'dna_test', 'family_history', 'oral_history', 'archive_record', 'vital_record', 'birth_record', 'death_record', 'marriage_record', 'divorce_record', 'naturalization', 'passenger_list', 'immigration_record', 'military_record', 'land_deed', 'tax_record', 'church_record', 'cemetery_record', 'newspaper_archive', 'city_directory', 'school_record', 'employment_record', 'court_record', 'probate_will', 'estate_inventory', 'guardianship', 'indenture', 'apprenticeship', 'slave_schedule', 'plantation_record', 'tribal_roll', 'dawes_roll', 'surname_origin', 'given_name', 'middle_name', 'nickname_alias', 'name_variant', 'soundex', 'metaphone', 'record_linkage', 'entity_resolution', 'family_group_sheet', 'pedigree_chart', 'descendant_chart', 'ahnentafel', 'fan_chart', 'hourglass_chart', 'kinship_calculator', 'relationship_calculator', 'cousin_removed', 'great_grandparent', 'great_grandchild', 'second_cousin', 'first_cousin', 'aunt', 'uncle', 'brother', 'sister', 'mother', 'husband', 'wife', 'wedding', 'remarriage', 'betrothal', 'dowry', 'bride']
QUOTED_ZERO = ['"gedcom"', '"kinship"', '"surname"', '"obituary"', '"ahnentafel"', '"haplogroup"']
WORD_TOTALS = {'grandparent': 1, 'grandchild': 8, 'inheritance': 1, 'twin': 2, 'father': 6, 'parent': 185, 'child': 234, 'children': 34}
SELF = "scripts/ocaml_genealogy_library_surface_audit.py"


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
check("absent genealogy-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent genealogy-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"genealogy|gedcom|kinship|family_tree|ahnentafel|haplogroup", p.lower())
    and p != SELF)
check("no tracked genealogy-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
