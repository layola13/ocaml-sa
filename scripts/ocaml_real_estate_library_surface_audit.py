#!/usr/bin/env python3
"""Audit: the OCaml real-estate-library surface.

The finance audit pins trading/accounting, the
hospitality audit pins hotel/travel booking and
the legal audit pins contracts/statutes, but
nothing pinned the established OCaml real-estate /
rental library surface (found 2026-12-29):
listings, MLS feeds, landlords, tenants, leases
and Zillow-style valuation are how property
software is written, and a user project written
against one of them has no step here. Census:
all 443 tracked .ml name none of the real-estate
library words below (real_estate/realtor/zillow/
redfin/trulia/mls/listings/landlord/tenant/
lease/renting/rental/rent/apartment/condo/
condominium/townhouse/duplex/foreclosure/escrow/
appraisal/broker/brokerage/housing/homeowner/
cap_rate/square_feet/sqft/bedroom/bathroom/
eviction/sublease/sublet/hoa/deed/title_insurance/
closing_costs/down_payment/property_tax/rent_roll/
occupancy_rate/lease_term/security_deposit etc.),
quoted or bare; listing/property/properties
appear only exactly as censused -- compiler
listing and attribute senses, not a real-estate
library -- and no tracked path carries a
real-estate token besides this audit. The surface
here is the vendored stdlib core plus the SA
extern host contract; property/rental data is
the host side of the contract, deliberately.
That shape should change only deliberately, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent real-estate-library names appear nowhere
  in any tracked .ml, quoted included;
- listing/property/properties totals exactly as
  censused;
- no tracked real-estate-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_real_estate_library_surface_audit.py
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

ZERO_WORDS = ['real_estate', 'realestate', 'realtor', 'Realtor', 'zillow', 'Zillow', 'redfin', 'Redfin', 'trulia', 'Trulia', 'mls', 'MLS', 'listings', 'landlord', 'Landlord', 'tenant', 'Tenant', 'tenants', 'lease', 'Lease', 'leases', 'renting', 'rental', 'rentals', 'rent', 'Rent', 'apartment', 'Apartment', 'apartments', 'condo', 'Condos', 'condominium', 'townhouse', 'duplex', 'foreclosure', 'Foreclosure', 'escrow', 'Escrow', 'appraisal', 'Appraisal', 'broker', 'Broker', 'brokers', 'brokerage', 'Property', 'housing', 'Housing', 'homeowner', 'Homeowner', 'homeowners', 'mortgage_rate', 'cap_rate', 'square_feet', 'sqft', 'bedroom', 'bedrooms', 'bathroom', 'bathrooms', 'zoning_rate', 'eviction', 'Eviction', 'sublease', 'sublet', 'HOA', 'hoa', 'deed', 'Deed', 'title_insurance', 'closing_costs', 'down_payment', 'property_tax', 'landlord_tenant', 'rent_roll', 'occupancy_rate', 'lease_term', 'security_deposit']
QUOTED_ZERO = ['"real_estate"', '"zillow"', '"landlord"', '"tenant"', '"lease"', '"apartment"']
WORD_TOTALS = {'listing': 5, 'property': 14, 'properties': 1}
SELF = "scripts/ocaml_real_estate_library_surface_audit.py"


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
check("absent real-estate-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent real-estate-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"real_estate|realestate|realtor|zillow|landlord|tenant|apartment", p.lower())
    and p != SELF)
check("no tracked real-estate-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
