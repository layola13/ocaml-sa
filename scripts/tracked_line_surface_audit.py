#!/usr/bin/env python3
"""Audit: tracked lines stay clean (tabs, trailing space, length).

The tracked tree's line surface was unpinned (found 2026-12-28):
1084 tracked files, tabs in exactly two of them (one ococ patch,
one recorded probe output), trailing whitespace in exactly
fifteen (vendored data, both patches, recorded outputs, a ledger
and three sources), and lines over 240 bytes in exactly 105
files, 64 of them over 1000 -- mostly library census audits
carrying one-line word tables, the longest 175,789 bytes in
scripts/ocaml_demography_library_surface_audit.py.
tracked_text_surface_audit pins encodings and final newlines and
tracked_size_surface_audit pins bulk, but neither pins lines: an
editor inserting tabs into OCaml/Python sources, trailing-space
noise across a diff, or a minified blob pasted as one huge line
would surface only as review noise or a broken patch apply.

Pinned, 2026-12-28:
- tracked census at least the current 1084;
- tab bytes appear in exactly the current two files, so no
  .ml/.mli/.py/.sh/.yml/.c source carries a tab;
- trailing whitespace appears in exactly the current 15 files;
- lines over 240 bytes appear in exactly the current 105
  files, lines over 1000 bytes in exactly the current 64, and
  no line exceeds 262144 bytes;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_line_surface_audit.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BINARY = (".cmi", ".cmo")
TAB_FILES = {
    "patches/komodo194-v75.patch",
    "test/unix_probes/misc.out",
}
TRAILING_FILES = {
    "bin/main.ml",
    "libraries/notty/notty_uucp_data.ml",
    "patches/komodo192-v74.patch",
    "patches/komodo194-v75.patch",
    "test/corpus/43_float_basic.ml",
    "test/last-run.txt",
    "test/stdlib_sweep.py",
    "test/unix_probes/exec3.out",
    "test/unix_probes/fs.out",
    "test/unix_probes/gen.py",
    "test/unix_probes/misc.out",
    "test/unix_probes/net.out",
    "test/unix_probes/pgrp.out",
    "test/unix_probes/pipeproc.out",
    "test/unix_probes/pty.out",
}
LONG_FILES = {
    ".github/workflows/ococ-release.yml",
    "README.md",
    "bin/dce.ml",
    "bin/main.ml",
    "docs/SPAWN-TRANSFORM.md",
    "examples/hello_printf.ml",
    "examples/pipeline_cli.ml",
    "libraries/notty/notty_uucp_data.ml",
    "patches/komodo192-v74.patch",
    "patches/komodo194-v75.patch",
    "scripts/compile_sh_surface_audit.py",
    "scripts/ocaml_accessibility_library_surface_audit.py",
    "scripts/ocaml_agriculture_library_surface_audit.py",
    "scripts/ocaml_anthropology_library_surface_audit.py",
    "scripts/ocaml_archaeology_library_surface_audit.py",
    "scripts/ocaml_architecture_library_surface_audit.py",
    "scripts/ocaml_astronomy_space_library_surface_audit.py",
    "scripts/ocaml_biology_genomics_library_surface_audit.py",
    "scripts/ocaml_blockchain_library_surface_audit.py",
    "scripts/ocaml_chemistry_materials_library_surface_audit.py",
    "scripts/ocaml_construction_library_surface_audit.py",
    "scripts/ocaml_criminology_library_surface_audit.py",
    "scripts/ocaml_cybersecurity_library_surface_audit.py",
    "scripts/ocaml_demography_library_surface_audit.py",
    "scripts/ocaml_economics_library_surface_audit.py",
    "scripts/ocaml_education_library_surface_audit.py",
    "scripts/ocaml_electronics_embedded_library_surface_audit.py",
    "scripts/ocaml_energy_library_surface_audit.py",
    "scripts/ocaml_environment_library_surface_audit.py",
    "scripts/ocaml_fashion_apparel_library_surface_audit.py",
    "scripts/ocaml_finance_library_surface_audit.py",
    "scripts/ocaml_fisheries_aquaculture_library_surface_audit.py",
    "scripts/ocaml_food_restaurant_library_surface_audit.py",
    "scripts/ocaml_forestry_library_surface_audit.py",
    "scripts/ocaml_game_library_surface_audit.py",
    "scripts/ocaml_genealogy_library_surface_audit.py",
    "scripts/ocaml_geography_library_surface_audit.py",
    "scripts/ocaml_geology_library_surface_audit.py",
    "scripts/ocaml_geospatial_library_surface_audit.py",
    "scripts/ocaml_government_library_surface_audit.py",
    "scripts/ocaml_healthcare_library_surface_audit.py",
    "scripts/ocaml_heraldry_library_surface_audit.py",
    "scripts/ocaml_history_library_surface_audit.py",
    "scripts/ocaml_horology_library_surface_audit.py",
    "scripts/ocaml_hospitality_library_surface_audit.py",
    "scripts/ocaml_human_resources_recruitment_library_surface_audit.py",
    "scripts/ocaml_i18n_localization_library_surface_audit.py",
    "scripts/ocaml_insurance_library_surface_audit.py",
    "scripts/ocaml_legal_library_surface_audit.py",
    "scripts/ocaml_linguistics_library_surface_audit.py",
    "scripts/ocaml_logistics_supply_chain_library_surface_audit.py",
    "scripts/ocaml_manufacturing_library_surface_audit.py",
    "scripts/ocaml_marketing_library_surface_audit.py",
    "scripts/ocaml_mining_library_surface_audit.py",
    "scripts/ocaml_music_library_surface_audit.py",
    "scripts/ocaml_natural_language_library_surface_audit.py",
    "scripts/ocaml_nonprofit_charity_library_surface_audit.py",
    "scripts/ocaml_numismatics_library_surface_audit.py",
    "scripts/ocaml_observability_library_surface_audit.py",
    "scripts/ocaml_oceanography_library_surface_audit.py",
    "scripts/ocaml_philately_library_surface_audit.py",
    "scripts/ocaml_philosophy_library_surface_audit.py",
    "scripts/ocaml_photography_library_surface_audit.py",
    "scripts/ocaml_political_science_library_surface_audit.py",
    "scripts/ocaml_psychology_library_surface_audit.py",
    "scripts/ocaml_publishing_library_surface_audit.py",
    "scripts/ocaml_quantum_computing_library_surface_audit.py",
    "scripts/ocaml_real_estate_library_surface_audit.py",
    "scripts/ocaml_retail_library_surface_audit.py",
    "scripts/ocaml_robotics_library_surface_audit.py",
    "scripts/ocaml_scientific_library_surface_audit.py",
    "scripts/ocaml_sociology_library_surface_audit.py",
    "scripts/ocaml_sports_fitness_library_surface_audit.py",
    "scripts/ocaml_telecommunications_library_surface_audit.py",
    "scripts/ocaml_theatre_library_surface_audit.py",
    "scripts/ocaml_transportation_library_surface_audit.py",
    "scripts/ocaml_typography_library_surface_audit.py",
    "scripts/ocaml_veterinary_pet_care_library_surface_audit.py",
    "scripts/ocaml_vexillology_library_surface_audit.py",
    "scripts/ocaml_waste_recycling_library_surface_audit.py",
    "scripts/ocaml_weather_library_surface_audit.py",
    "scripts/setup_toolchain_sh_surface_audit.py",
    "scripts/wasm-ci/host.mjs",
    "scripts/wasm-ci/run-mem-lib.test.mjs",
    "scripts/wasm-ci/run-mem.mjs",
    "scripts/workflow_surface_audit.py",
    "test/corpus/102_wide_record_cases.ml",
    "test/corpus/57_polyvariant_patterns.ml",
    "test/corpus/78_fn_size.ml",
    "test/corpus/98_scale_edges.ml",
    "test/io/38_sys_argv_env.json",
    "test/io/47_copy_transform.json",
    "test/last-run.txt",
    "test/stdlib_sweep.py",
    "test/unix_probes/exec1.sa",
    "test/unix_probes/exec2.sa",
    "test/unix_probes/exec3.sa",
    "test/unix_probes/fs.out",
    "test/unix_probes/gen_gaps.py",
    "test/unix_probes/misc.out",
    "test/unix_probes/net.out",
    "test/unix_probes/pipeproc.out",
    "test/unix_probes/pty.sa",
    "test/unix_probes/sigpipe.out",
    "test/unix_probes/spawn2.out",
}
VERY_LONG_FILES = {
    "scripts/ocaml_accessibility_library_surface_audit.py",
    "scripts/ocaml_agriculture_library_surface_audit.py",
    "scripts/ocaml_anthropology_library_surface_audit.py",
    "scripts/ocaml_archaeology_library_surface_audit.py",
    "scripts/ocaml_architecture_library_surface_audit.py",
    "scripts/ocaml_astronomy_space_library_surface_audit.py",
    "scripts/ocaml_biology_genomics_library_surface_audit.py",
    "scripts/ocaml_chemistry_materials_library_surface_audit.py",
    "scripts/ocaml_construction_library_surface_audit.py",
    "scripts/ocaml_criminology_library_surface_audit.py",
    "scripts/ocaml_cybersecurity_library_surface_audit.py",
    "scripts/ocaml_demography_library_surface_audit.py",
    "scripts/ocaml_economics_library_surface_audit.py",
    "scripts/ocaml_education_library_surface_audit.py",
    "scripts/ocaml_electronics_embedded_library_surface_audit.py",
    "scripts/ocaml_energy_library_surface_audit.py",
    "scripts/ocaml_environment_library_surface_audit.py",
    "scripts/ocaml_fashion_apparel_library_surface_audit.py",
    "scripts/ocaml_fisheries_aquaculture_library_surface_audit.py",
    "scripts/ocaml_food_restaurant_library_surface_audit.py",
    "scripts/ocaml_forestry_library_surface_audit.py",
    "scripts/ocaml_genealogy_library_surface_audit.py",
    "scripts/ocaml_geography_library_surface_audit.py",
    "scripts/ocaml_geology_library_surface_audit.py",
    "scripts/ocaml_government_library_surface_audit.py",
    "scripts/ocaml_healthcare_library_surface_audit.py",
    "scripts/ocaml_heraldry_library_surface_audit.py",
    "scripts/ocaml_history_library_surface_audit.py",
    "scripts/ocaml_horology_library_surface_audit.py",
    "scripts/ocaml_hospitality_library_surface_audit.py",
    "scripts/ocaml_human_resources_recruitment_library_surface_audit.py",
    "scripts/ocaml_i18n_localization_library_surface_audit.py",
    "scripts/ocaml_legal_library_surface_audit.py",
    "scripts/ocaml_linguistics_library_surface_audit.py",
    "scripts/ocaml_logistics_supply_chain_library_surface_audit.py",
    "scripts/ocaml_manufacturing_library_surface_audit.py",
    "scripts/ocaml_marketing_library_surface_audit.py",
    "scripts/ocaml_mining_library_surface_audit.py",
    "scripts/ocaml_music_library_surface_audit.py",
    "scripts/ocaml_nonprofit_charity_library_surface_audit.py",
    "scripts/ocaml_numismatics_library_surface_audit.py",
    "scripts/ocaml_oceanography_library_surface_audit.py",
    "scripts/ocaml_philately_library_surface_audit.py",
    "scripts/ocaml_philosophy_library_surface_audit.py",
    "scripts/ocaml_photography_library_surface_audit.py",
    "scripts/ocaml_political_science_library_surface_audit.py",
    "scripts/ocaml_psychology_library_surface_audit.py",
    "scripts/ocaml_publishing_library_surface_audit.py",
    "scripts/ocaml_quantum_computing_library_surface_audit.py",
    "scripts/ocaml_retail_library_surface_audit.py",
    "scripts/ocaml_sociology_library_surface_audit.py",
    "scripts/ocaml_sports_fitness_library_surface_audit.py",
    "scripts/ocaml_telecommunications_library_surface_audit.py",
    "scripts/ocaml_theatre_library_surface_audit.py",
    "scripts/ocaml_transportation_library_surface_audit.py",
    "scripts/ocaml_typography_library_surface_audit.py",
    "scripts/ocaml_veterinary_pet_care_library_surface_audit.py",
    "scripts/ocaml_vexillology_library_surface_audit.py",
    "scripts/ocaml_waste_recycling_library_surface_audit.py",
    "scripts/ocaml_weather_library_surface_audit.py",
    "scripts/workflow_surface_audit.py",
    "test/corpus/102_wide_record_cases.ml",
    "test/corpus/98_scale_edges.ml",
    "test/io/47_copy_transform.json",
}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


tracked = subprocess.check_output(
    ["git", "ls-files"], cwd=ROOT, text=True).splitlines()
check("tracked census at least 1084 (%d)" % len(tracked),
      len(tracked) >= 1084)

tab_files = set()
trailing_files = set()
long_files = set()
very_long_files = set()
longest = 0
for rel in tracked:
    if rel.endswith(BINARY):
        continue
    with open(os.path.join(ROOT, rel), "rb") as fh:
        data = fh.read()
    if b"\t" in data:
        tab_files.add(rel)
    lines = data.split(b"\n")
    if any(line != line.rstrip(b" \t\r") for line in lines):
        trailing_files.add(rel)
    width = max((len(line) for line in lines), default=0)
    longest = max(longest, width)
    if width > 240:
        long_files.add(rel)
    if width > 1000:
        very_long_files.add(rel)

check("tab bytes in exactly the current two files",
      tab_files == TAB_FILES, "found %s" % sorted(tab_files))
check("trailing whitespace in exactly the current 15 files",
      trailing_files == TRAILING_FILES,
      "found %s" % sorted(trailing_files))
check("lines over 240 bytes in exactly the current 105 files",
      long_files == LONG_FILES, "found %s" % sorted(long_files))
check("lines over 1000 bytes in exactly the current 64",
      very_long_files == VERY_LONG_FILES,
      "found %s" % sorted(very_long_files))
check("no tracked line over 262144 bytes (longest %d)" % longest,
      longest <= 262144)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_line_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_line_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
