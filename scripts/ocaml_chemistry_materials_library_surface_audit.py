#!/usr/bin/env python3
"""Audit: the OCaml chemistry/materials-library surface.

The scientific audit pins GSL/BLAS/FFTW numerics, the
biology-genomics audit pins FASTA/alignment and the
healthcare audit pins FHIR/HL7, but nothing pinned the
established OCaml chemistry/materials library surface
(found 2026-12-29): molecular structure handling,
SMILES/InChI, crystallography, polymers and medicinal
chemistry are how cheminformatics software is written,
and a user project written against one of them has no
step here. Census: all 443 tracked .ml name none of
the chemistry/materials words below (chemistry/
molecule/periodic/covalent/catalyst/reagent/benzene/
ethanol/polymer/titration/chromatography/spectroscopy/
crystallography/alloy/pharmaceutical/toxicology/
hydrocarbon/ester/ketone/peptide/ligand/rdkit/smiles/
inchi etc.), quoted or bare; atom/atoms/atomic/
element/elements/lead/xyz appear only exactly as
censused -- immediate values and the reader atom table,
collection elements, a lead body fragment and test
placeholder strings, not a chemistry library -- and no
tracked path carries a chemistry/materials token
besides this audit. The surface here is the vendored
stdlib core plus the SA extern host contract; molecular
and materials data is the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent chemistry-materials-library names appear
  nowhere in any tracked .ml, quoted included;
- atom/atoms/atomic/element/elements/lead/xyz totals
  exactly as censused;
- no tracked chemistry-materials-token path besides
  this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_chemistry_materials_library_surface_audit.py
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

ZERO_WORDS = ['chemistry', 'chemical', 'chemicals', 'molecule', 'molecules', 'molecular', 'electron', 'electrons', 'proton', 'protons', 'neutron', 'neutrons', 'isotope', 'isotopes', 'periodic', 'valence', 'covalent', 'ionic', 'oxidation', 'reduction', 'acid', 'acids', 'alkaline', 'catalyst', 'catalysts', 'reagent', 'reagents', 'synthesis', 'synthesized', 'compound', 'compounds', 'hydrogen', 'helium', 'lithium', 'boron', 'carbon', 'nitrogen', 'oxygen', 'fluorine', 'neon', 'sodium', 'magnesium', 'aluminium', 'aluminum', 'silicon', 'phosphorus', 'sulfur', 'chlorine', 'potassium', 'calcium', 'iron', 'copper', 'zinc', 'silver', 'gold', 'mercury', 'uranium', 'benzene', 'toluene', 'ethanol', 'methanol', 'acetone', 'polymer', 'polymers', 'monomer', 'monomers', 'plastic', 'plastics', 'titration', 'chromatography', 'spectroscopy', 'spectrometer', 'nmr', 'mass_spectrometry', 'crystallography', 'crystal', 'crystals', 'lattice', 'lattices', 'alloy', 'alloys', 'metallurgy', 'corrosion', 'oxidation_state', 'stoichiometry', 'molar', 'molarity', 'solubility', 'precipitate', 'precipitates', 'emulsion', 'emulsions', 'surfactant', 'surfactants', 'detergent', 'detergents', 'pharmaceutical', 'pharmaceuticals', 'drug', 'drugs', 'dosage', 'dosages', 'toxicology', 'toxicological', 'hazardous', 'flammable', 'corrosive', 'explosive', 'explosives', 'oxidizer', 'oxidizers', 'peroxide', 'peroxides', 'cyanide', 'cyanides', 'asbestos', 'formaldehyde', 'benzene_ring', 'aromatic', 'aliphatic', 'hydrocarbon', 'hydrocarbons', 'alkane', 'alkanes', 'alkene', 'alkenes', 'alkyne', 'alkynes', 'ester', 'esters', 'ether', 'ethers', 'ketone', 'ketones', 'aldehyde', 'aldehydes', 'amine', 'amines', 'amide', 'amides', 'peptide', 'peptides', 'enzyme', 'enzymes', 'substrate', 'substrates', 'ligand', 'ligands', 'receptor', 'receptors', 'binding_affinity', 'docking', 'cheminformatics', 'rdkit', 'openbabel', 'pubchem', 'chembl', 'smiles', 'inchi', 'molfile', 'sdf', 'pdb', 'mmcif']
QUOTED_ZERO = ['"chemistry"', '"molecule"', '"benzene"', '"smiles"', '"rdkit"', '"polymer"']
WORD_TOTALS = {'atom': 8, 'atoms': 10, 'atomic': 13, 'element': 39, 'elements': 48, 'lead': 3, 'xyz': 12}
SELF = "scripts/ocaml_chemistry_materials_library_surface_audit.py"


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
check("absent chemistry-materials-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent chemistry-materials-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"chem|molecul|crystal|polymer|pharma", p.lower())
    and p != SELF)
check("no tracked chemistry-materials-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
