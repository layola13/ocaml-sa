#!/usr/bin/env python3
"""Audit: tracked stems keep their known word-count shape.

The tracked tree's stem word-count surface was unpinned (found
2026-12-28): 1084 tracked files split by underscore-separated
words in the basename stem (basename minus final extension) into
1 word 249, 2 words 156, 3 words 253, 4 words 273, exactly 99
five-word, 31 six-word, 13 seven-word and 10 eight-word stems
-- five words or more is exactly 153 files, nearly all of
them scripts audits.
tracked_underscore pins underscore totals and directories and
tracked_stem pins stem character length, but neither pins how
many words a stem carries: audit names quietly growing a fifth
or sixth word, or a long-word fixture landing unreviewed, would
surface only in review -- behind the memory gate, later still.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 1084 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- word-count floors: 1 word at least 249, 2 words at least 156,
  3 words at least 253, 4 words at least 273;
- five-, six-, seven- and eight-word stems are exactly the
  known 99/31/13/10, no stem over eight words, and no stem
  carries an empty word;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_token_surface_audit.py
"""
import collections
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
FIVE = [
    "scripts/arity_return_joint_contract_audit.py",
    "scripts/bear_request_ledger_claim_audit.py",
    "scripts/boundary_pair_joint_contract_audit.py",
    "scripts/boundary_return_joint_contract_audit.py",
    "scripts/compile_default_output_claim_audit.py",
    "scripts/env_argv_exit_contract_audit.py",
    "scripts/family_arity_joint_contract_audit.py",
    "scripts/family_return_joint_contract_audit.py",
    "scripts/five_lane_joint_contract_audit.py",
    "scripts/gc_runtime_knob_claim_audit.py",
    "scripts/ocaml_accessibility_library_surface_audit.py",
    "scripts/ocaml_agriculture_library_surface_audit.py",
    "scripts/ocaml_anthropology_library_surface_audit.py",
    "scripts/ocaml_archaeology_library_surface_audit.py",
    "scripts/ocaml_architecture_library_surface_audit.py",
    "scripts/ocaml_async_runtime_surface_audit.py",
    "scripts/ocaml_audio_library_surface_audit.py",
    "scripts/ocaml_backend_units_surface_audit.py",
    "scripts/ocaml_blockchain_library_surface_audit.py",
    "scripts/ocaml_compiler_libs_surface_audit.py",
    "scripts/ocaml_construction_library_surface_audit.py",
    "scripts/ocaml_coverage_tooling_surface_audit.py",
    "scripts/ocaml_criminology_library_surface_audit.py",
    "scripts/ocaml_crypto_library_surface_audit.py",
    "scripts/ocaml_cybersecurity_library_surface_audit.py",
    "scripts/ocaml_database_library_surface_audit.py",
    "scripts/ocaml_demography_library_surface_audit.py",
    "scripts/ocaml_document_library_surface_audit.py",
    "scripts/ocaml_domain_effect_surface_audit.py",
    "scripts/ocaml_economics_library_surface_audit.py",
    "scripts/ocaml_editor_tooling_surface_audit.py",
    "scripts/ocaml_education_library_surface_audit.py",
    "scripts/ocaml_email_library_surface_audit.py",
    "scripts/ocaml_energy_library_surface_audit.py",
    "scripts/ocaml_environment_library_surface_audit.py",
    "scripts/ocaml_finance_library_surface_audit.py",
    "scripts/ocaml_forestry_library_surface_audit.py",
    "scripts/ocaml_game_library_surface_audit.py",
    "scripts/ocaml_genealogy_library_surface_audit.py",
    "scripts/ocaml_geography_library_surface_audit.py",
    "scripts/ocaml_geology_library_surface_audit.py",
    "scripts/ocaml_geospatial_library_surface_audit.py",
    "scripts/ocaml_government_library_surface_audit.py",
    "scripts/ocaml_gui_library_surface_audit.py",
    "scripts/ocaml_healthcare_library_surface_audit.py",
    "scripts/ocaml_heraldry_library_surface_audit.py",
    "scripts/ocaml_history_library_surface_audit.py",
    "scripts/ocaml_horology_library_surface_audit.py",
    "scripts/ocaml_hospitality_library_surface_audit.py",
    "scripts/ocaml_image_library_surface_audit.py",
    "scripts/ocaml_insurance_library_surface_audit.py",
    "scripts/ocaml_js_target_surface_audit.py",
    "scripts/ocaml_legal_library_surface_audit.py",
    "scripts/ocaml_linguistics_library_surface_audit.py",
    "scripts/ocaml_manufacturing_library_surface_audit.py",
    "scripts/ocaml_marketing_library_surface_audit.py",
    "scripts/ocaml_mining_library_surface_audit.py",
    "scripts/ocaml_music_library_surface_audit.py",
    "scripts/ocaml_net_time_surface_audit.py",
    "scripts/ocaml_notty_uutf_surface_audit.py",
    "scripts/ocaml_num_bigint_surface_audit.py",
    "scripts/ocaml_numismatics_library_surface_audit.py",
    "scripts/ocaml_observability_library_surface_audit.py",
    "scripts/ocaml_ocamllex_ocamlyacc_surface_audit.py",
    "scripts/ocaml_oceanography_library_surface_audit.py",
    "scripts/ocaml_opam_findlib_surface_audit.py",
    "scripts/ocaml_parsing_genlex_surface_audit.py",
    "scripts/ocaml_philately_library_surface_audit.py",
    "scripts/ocaml_philosophy_library_surface_audit.py",
    "scripts/ocaml_photography_library_surface_audit.py",
    "scripts/ocaml_platform_target_surface_audit.py",
    "scripts/ocaml_ppx_camlp4_surface_audit.py",
    "scripts/ocaml_psychology_library_surface_audit.py",
    "scripts/ocaml_publishing_library_surface_audit.py",
    "scripts/ocaml_retail_library_surface_audit.py",
    "scripts/ocaml_robotics_library_surface_audit.py",
    "scripts/ocaml_runtime_events_surface_audit.py",
    "scripts/ocaml_scientific_library_surface_audit.py",
    "scripts/ocaml_serialization_library_surface_audit.py",
    "scripts/ocaml_sociology_library_surface_audit.py",
    "scripts/ocaml_spacetime_memprof_surface_audit.py",
    "scripts/ocaml_telecommunications_library_surface_audit.py",
    "scripts/ocaml_test_framework_surface_audit.py",
    "scripts/ocaml_theatre_library_surface_audit.py",
    "scripts/ocaml_transportation_library_surface_audit.py",
    "scripts/ocaml_typography_library_surface_audit.py",
    "scripts/ocaml_vexillology_library_surface_audit.py",
    "scripts/ocaml_video_library_surface_audit.py",
    "scripts/ocaml_wasm_target_surface_audit.py",
    "scripts/ocaml_weak_ephemeron_surface_audit.py",
    "scripts/ocaml_weather_library_surface_audit.py",
    "scripts/ocaml_web_framework_surface_audit.py",
    "scripts/readme_feature_pointer_claim_audit.py",
    "scripts/setup_toolchain_sh_surface_audit.py",
    "scripts/threads_signals_ledger_claim_audit.py",
    "scripts/type_return_joint_contract_audit.py",
    "scripts/wasm_browser_node_tests_audit.py",
    "scripts/wasm_ci_node_tests_audit.py",
    "test/corpus/71_int_char_bool_fun.ml",
]
SIX = [
    "scripts/arity_lane_count_joint_contract_audit.py",
    "scripts/compile_perf_notty_ledger_claim_audit.py",
    "scripts/family_first_param_joint_contract_audit.py",
    "scripts/family_lane_count_joint_contract_audit.py",
    "scripts/family_last_param_joint_contract_audit.py",
    "scripts/family_param_type_joint_contract_audit.py",
    "scripts/fn_limit_linker_knob_claim_audit.py",
    "scripts/fork_spawn_pipe_close_contract_audit.py",
    "scripts/i32_count_return_joint_contract_audit.py",
    "scripts/i64_count_return_joint_contract_audit.py",
    "scripts/lane_count_return_joint_contract_audit.py",
    "scripts/ocaml_astronomy_space_library_surface_audit.py",
    "scripts/ocaml_biology_genomics_library_surface_audit.py",
    "scripts/ocaml_chemistry_materials_library_surface_audit.py",
    "scripts/ocaml_electronics_embedded_library_surface_audit.py",
    "scripts/ocaml_fashion_apparel_library_surface_audit.py",
    "scripts/ocaml_fisheries_aquaculture_library_surface_audit.py",
    "scripts/ocaml_food_restaurant_library_surface_audit.py",
    "scripts/ocaml_i18n_localization_library_surface_audit.py",
    "scripts/ocaml_legacy_pervasives_stream_surface_audit.py",
    "scripts/ocaml_machine_learning_library_surface_audit.py",
    "scripts/ocaml_natural_language_library_surface_audit.py",
    "scripts/ocaml_nonprofit_charity_library_surface_audit.py",
    "scripts/ocaml_political_science_library_surface_audit.py",
    "scripts/ocaml_quantum_computing_library_surface_audit.py",
    "scripts/ocaml_real_estate_library_surface_audit.py",
    "scripts/ocaml_sports_fitness_library_surface_audit.py",
    "scripts/ocaml_waste_recycling_library_surface_audit.py",
    "scripts/ptr_count_arity_joint_contract_audit.py",
    "scripts/ptr_count_return_joint_contract_audit.py",
    "scripts/u64_count_return_joint_contract_audit.py",
]
SEVEN = [
    "scripts/f64_count_i64_count_joint_contract_audit.py",
    "scripts/f64_count_ptr_count_joint_contract_audit.py",
    "scripts/f64_count_u64_count_joint_contract_audit.py",
    "scripts/i32_count_f64_count_joint_contract_audit.py",
    "scripts/i32_count_i64_count_joint_contract_audit.py",
    "scripts/i32_count_ptr_count_joint_contract_audit.py",
    "scripts/i32_count_u64_count_joint_contract_audit.py",
    "scripts/i64_count_ptr_count_joint_contract_audit.py",
    "scripts/i64_count_u64_count_joint_contract_audit.py",
    "scripts/ocaml_human_resources_recruitment_library_surface_audit.py",
    "scripts/ocaml_logistics_supply_chain_library_surface_audit.py",
    "scripts/ocaml_veterinary_pet_care_library_surface_audit.py",
    "scripts/u64_count_ptr_count_joint_contract_audit.py",
]
EIGHT = [
    "scripts/f64_u64_ptr_three_lane_joint_contract_audit.py",
    "scripts/i32_f64_ptr_three_lane_joint_contract_audit.py",
    "scripts/i32_f64_u64_three_lane_joint_contract_audit.py",
    "scripts/i32_i64_f64_three_lane_joint_contract_audit.py",
    "scripts/i32_i64_ptr_three_lane_joint_contract_audit.py",
    "scripts/i32_i64_u64_three_lane_joint_contract_audit.py",
    "scripts/i32_u64_ptr_three_lane_joint_contract_audit.py",
    "scripts/i64_f64_ptr_three_lane_joint_contract_audit.py",
    "scripts/i64_u64_f64_three_lane_joint_contract_audit.py",
    "scripts/i64_u64_ptr_three_lane_joint_contract_audit.py",
]
FLOORS = {1: 249, 2: 156, 3: 253, 4: 273}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


def stem(path):
    base = os.path.basename(path)
    return base.rsplit(".", 1)[0] if "." in base[1:] else base


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()
words = {p: stem(p).split("_") for p in tracked}
bands = collections.Counter(len(w) for w in words.values())

check("tracked census at least 1084", len(tracked) >= 1084,
      "%d tracked" % len(tracked))
for n in sorted(FLOORS):
    check("%d-word stems at least %d" % (n, FLOORS[n]),
          bands[n] >= FLOORS[n], "%d" % bands[n])
check("five-word stems are exactly the known 99",
      sorted(p for p in tracked if len(words[p]) == 5) == sorted(FIVE),
      str(sorted(p for p in tracked if len(words[p]) == 5)))
check("six-word stems are exactly the known 31",
      sorted(p for p in tracked if len(words[p]) == 6) == sorted(SIX),
      str(sorted(p for p in tracked if len(words[p]) == 6)))
check("seven-word stems are exactly the known 13",
      sorted(p for p in tracked if len(words[p]) == 7) == sorted(SEVEN),
      str(sorted(p for p in tracked if len(words[p]) == 7)))
check("eight-word stems are exactly the known 10",
      sorted(p for p in tracked if len(words[p]) == 8) == sorted(EIGHT),
      str(sorted(p for p in tracked if len(words[p]) == 8)))
check("no stem over eight words", max(bands) <= 8, "%d" % max(bands))
check("no stem carries an empty word",
      all(all(w) for w in words.values()))
check("this audit itself is tracked",
      "scripts/tracked_token_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_token_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_token_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
