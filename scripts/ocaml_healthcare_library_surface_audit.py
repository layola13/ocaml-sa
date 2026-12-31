#!/usr/bin/env python3
"""Audit: the OCaml healthcare-library surface.

The scientific audit pins the GSL/Lacaml absence,
the finance audit pins trading/accounting, and the
observability audit pins Prometheus-style telemetry,
but nothing pinned the established OCaml healthcare
library surface (found 2026-12-29): FHIR/HL7/DICOM
interchange, EHR/EMR records, clinical diagnosis,
pharmacy, genomics and epidemiology are how health
software is written, and a user project written
against one of them has no step here. Census: all
443 tracked .ml name none of the healthcare library
words below (fhir/hl7/dicom/medical/patient/
diagnosis/clinical/hospital/pharmacy/vaccine/
disease/genome/ehr/snomed/hipaa/radiology/
healthcare etc.), quoted or bare;
diagnostic/pressure appear only exactly as censused
-- compiler-diagnostic and GC/register-pressure
senses, not a healthcare library -- and no tracked
path carries a healthcare-library token besides
this audit. The surface here is the vendored stdlib
core plus the SA extern host contract; health data
is the host side of the contract, deliberately.
That shape should change only deliberately, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent healthcare-library names appear nowhere
  in any tracked .ml, quoted included;
- diagnostic/pressure totals exactly as censused;
- no tracked healthcare-library-token path besides
  this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_healthcare_library_surface_audit.py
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

ZERO_WORDS = ['fhir', 'FHIR', 'hl7', 'HL7', 'dicom', 'DICOM', 'medical', 'Medical', 'patient', 'Patient', 'patients', 'diagnosis', 'Diagnosis', 'clinical', 'Clinical', 'hospital', 'Hospital', 'doctor', 'Doctor', 'nurse', 'clinic', 'Clinic', 'pharmacy', 'Pharmacy', 'drug', 'Drug', 'drugs', 'vaccine', 'Vaccine', 'disease', 'Disease', 'symptom', 'Symptom', 'therapy', 'Therapy', 'surgery', 'Surgery', 'cancer', 'Cancer', 'tumor', 'Tumor', 'genome', 'Genome', 'genomics', 'proteomics', 'bioinformatics', 'ehr', 'EHR', 'emr', 'EMR', 'icd', 'ICD', 'snomed', 'loinc', 'hipaa', 'HIPAA', 'radiology', 'Radiology', 'mri', 'MRI', 'ultrasound', 'cardiology', 'neurology', 'oncology', 'psychiatry', 'pediatrics', 'dentistry', 'nursing', 'healthcare', 'health', 'Health', 'wellness', 'fitness', 'nutrition', 'diet', 'calorie', 'blood', 'heart', 'diabetes', 'asthma', 'allergy', 'infection', 'virus', 'bacteria', 'antibiotic', 'prescription', 'dosage', 'bmi', 'mortality', 'morbidity', 'epidemiology', 'pandemic', 'covid']
QUOTED_ZERO = ['"fhir"', '"hl7"', '"dicom"', '"medical"', '"patient"', '"healthcare"']
WORD_TOTALS = {'diagnostic': 15, 'pressure': 21}
SELF = "scripts/ocaml_healthcare_library_surface_audit.py"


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
check("absent healthcare-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent healthcare-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"fhir|hl7|dicom|medical|patient|clinical|hospital|health|pharmacy|genom", p.lower())
    and p not in (SELF,
        "scripts/ocaml_biology_genomics_library_surface_audit.py",
        "scripts/ocaml_hospitality_library_surface_audit.py"))
check("no tracked healthcare-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
