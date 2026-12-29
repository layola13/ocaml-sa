#!/usr/bin/env python3
"""Audit: the OCaml legal-library surface.

The finance audit pins trading/accounting, the
healthcare audit pins FHIR/HL7 and the education
audit pins LMS/SCORM, but nothing pinned the
established OCaml legal / compliance library
surface (found 2026-12-29): courts/statutes,
litigation, regulation/compliance (GDPR/HIPAA),
patent/trademark, jurisdiction/arbitration and
legal research (Lexis/Westlaw) are how legal
software is written, and a user project written
against one of them has no step here. Census: all
443 tracked .ml name none of the legal library
words below (law/lawyer/attorney/court/jury/
statute/regulation/compliance/litigation/
plaintiff/defendant/liability/tort/patent/
trademark/gdpr/privacy/jurisdiction/arbitration/
lawsuit/testimony/constitution/legislation/
treaty/notary/probate/custody/divorce/
immigration/criminal/felony/sanctions/antitrust/
bankruptcy/mortgage/tenant/zoning/ordinance/
fiduciary/shareholder/disclosure/docusign/lexis/
westlaw etc.), quoted or bare; legal/Legal/judge/
contract/clauses/copyright/Copyright/license/
License/verdict/witness/evidence/will/civil
appear only exactly as censused -- compiler
legality, interface-contract, vendored licence
header and English senses, not a legal library --
and no tracked path carries a legal-library token
besides this audit. The surface here is the
vendored stdlib core plus the SA extern host
contract; legal data is the host side of the
contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent legal-library names appear nowhere in
  any tracked .ml, quoted included;
- legal/Legal/judge/contract/clauses/copyright/
  Copyright/license/License/verdict/witness/
  evidence/will/civil totals exactly as censused;
- no tracked legal-library-token path besides
  this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_legal_library_surface_audit.py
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

ZERO_WORDS = ['law', 'Law', 'lawyer', 'Lawyer', 'attorney', 'Attorney', 'court', 'Court', 'Judge', 'jury', 'Jury', 'statute', 'Statute', 'regulation', 'Regulation', 'compliance', 'Compliance', 'litigation', 'Litigation', 'plaintiff', 'Plaintiff', 'defendant', 'Defendant', 'Contract', 'contracts', 'clause', 'Clause', 'liability', 'Liability', 'negligence', 'tort', 'Tort', 'Patent', 'patent', 'Trademark', 'trademark', 'licensing', 'gdpr', 'GDPR', 'hipaa', 'ccpa', 'privacy', 'Privacy', 'consent', 'Consent', 'jurisdiction', 'Jurisdiction', 'arbitration', 'Arbitration', 'lawsuit', 'Lawsuit', 'Verdict', 'testimony', 'Testimony', 'Witness', 'constitution', 'Constitution', 'amendment', 'Amendment', 'legislation', 'Legislation', 'parliament', 'Parliament', 'senate', 'Senate', 'congress', 'Congress', 'treaty', 'Treaty', 'treaties', 'notary', 'Notary', 'deed', 'Deed', 'testament', 'probate', 'Probate', 'custody', 'Custody', 'divorce', 'Divorce', 'marriage', 'Marriage', 'immigration', 'Immigration', 'visa', 'Visa', 'asylum', 'Asylum', 'refugee', 'Refugee', 'criminal', 'Criminal', 'Civil', 'penal', 'Penal', 'felony', 'Felony', 'misdemeanor', 'sanction', 'Sanction', 'sanctions', 'embargo', 'Embargo', 'antitrust', 'Antitrust', 'bankruptcy', 'Bankruptcy', 'insolvency', 'foreclosure', 'Foreclosure', 'mortgage', 'Mortgage', 'lease', 'Lease', 'tenant', 'Tenant', 'landlord', 'Landlord', 'eviction', 'Eviction', 'zoning', 'Zoning', 'permit', 'Permit', 'permits', 'ordinance', 'Ordinance', 'bylaws', 'charter', 'Charter', 'governance', 'Governance', 'fiduciary', 'Fiduciary', 'shareholder', 'Shareholder', 'shareholders', 'director', 'Directors', 'boardroom', 'proxy', 'Proxy', 'disclosure', 'Disclosure', 'audit_trail', 'esignature', 'docusign', 'lexis', 'westlaw', 'casetext', 'legaltech', 'courtroom', 'docket', 'Docket', 'subpoena', 'Subpoena', 'injunction', 'Injunction', 'affidavit', 'Affidavit', 'deposition', 'Deposition', 'interrogatory', 'habeas', 'mandamus', 'certiorari', 'tortfeasor', 'plaintiff_id', 'case_law', 'caselaw']
QUOTED_ZERO = ['"law"', '"court"', '"statute"', '"compliance"', '"litigation"', '"gdpr"']
WORD_TOTALS = {'legal': 16, 'Legal': 1, 'judge': 3, 'contract': 20, 'clauses': 2, 'copyright': 1, 'Copyright': 41, 'license': 1, 'License': 36, 'verdict': 9, 'witness': 8, 'evidence': 13, 'will': 45, 'civil': 1}
SELF = "scripts/ocaml_legal_library_surface_audit.py"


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
check("absent legal-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent legal-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"lawyer|attorney|court|statute|regulation|compliance|litigation|plaintiff|defendant|jurisdiction|arbitration|lawsuit|gdpr|lexis|westlaw|legal", p.lower())
    and p != SELF)
check("no tracked legal-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
