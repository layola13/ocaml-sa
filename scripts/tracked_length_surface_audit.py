#!/usr/bin/env python3
"""Audit: tracked path lengths keep their known distribution.

The tracked tree's path-length surface was unpinned (found
2026-12-28): 1084 tracked paths run 7 to 66 chars -- at most 15
chars 43 files, 16-25 chars 246, 26-35 chars 456, 36-45 chars
232, and exactly 107 over 45 (the longest the 66-char human
resources recruitment library audit); at least 40 chars are
exactly 193, and at most 10 chars are exactly six root/bin
short names.  tracked_path only caps the longest path at 64 and
tracked_stem only pins stem lengths, so the whole-path long
tail is nobody's: audit names swelling further, or a deep
directory combined with a long name, would surface only at
review or on someone else's checkout -- behind the memory
gate, later still.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 1084 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- length-band floors: <=15 chars 43, 16-25 chars 246,
  26-35 chars 456, 36-45 chars 232;
- paths over 45 chars are exactly 107, and no path exceeds
  66 chars;
- paths of at least 40 chars are exactly the known 193;
- paths of at most 10 chars are exactly the known six, and
  the shortest path stays 7 chars (VERSION);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/tracked_length_surface_audit.py
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
LONG = [
    ".github/workflows/ococ-wasm-v2-probe.yml",
    "libraries/notty/notty_grapheme_cluster.ml",
    "libraries/notty/notty_grapheme_cluster.mli",
    "scripts/arity_lane_count_joint_contract_audit.py",
    "scripts/arity_return_joint_contract_audit.py",
    "scripts/bear_request_ledger_claim_audit.py",
    "scripts/boundary_pair_joint_contract_audit.py",
    "scripts/boundary_return_joint_contract_audit.py",
    "scripts/compile_default_output_claim_audit.py",
    "scripts/compile_perf_notty_ledger_claim_audit.py",
    "scripts/conflict_marker_surface_audit.py",
    "scripts/credential_shape_surface_audit.py",
    "scripts/extern_namespace_contract_audit.py",
    "scripts/extern_reference_contract_audit.py",
    "scripts/f64_count_i64_count_joint_contract_audit.py",
    "scripts/f64_count_ptr_count_joint_contract_audit.py",
    "scripts/f64_count_u64_count_joint_contract_audit.py",
    "scripts/f64_u64_ptr_three_lane_joint_contract_audit.py",
    "scripts/family_arity_joint_contract_audit.py",
    "scripts/family_first_param_joint_contract_audit.py",
    "scripts/family_lane_count_joint_contract_audit.py",
    "scripts/family_last_param_joint_contract_audit.py",
    "scripts/family_param_type_joint_contract_audit.py",
    "scripts/family_return_joint_contract_audit.py",
    "scripts/five_lane_joint_contract_audit.py",
    "scripts/fn_limit_linker_knob_claim_audit.py",
    "scripts/fork_spawn_pipe_close_contract_audit.py",
    "scripts/i32_count_f64_count_joint_contract_audit.py",
    "scripts/i32_count_i64_count_joint_contract_audit.py",
    "scripts/i32_count_ptr_count_joint_contract_audit.py",
    "scripts/i32_count_return_joint_contract_audit.py",
    "scripts/i32_count_u64_count_joint_contract_audit.py",
    "scripts/i32_f64_ptr_three_lane_joint_contract_audit.py",
    "scripts/i32_f64_u64_three_lane_joint_contract_audit.py",
    "scripts/i32_i64_f64_three_lane_joint_contract_audit.py",
    "scripts/i32_i64_ptr_three_lane_joint_contract_audit.py",
    "scripts/i32_i64_u64_three_lane_joint_contract_audit.py",
    "scripts/i32_u64_ptr_three_lane_joint_contract_audit.py",
    "scripts/i64_count_ptr_count_joint_contract_audit.py",
    "scripts/i64_count_return_joint_contract_audit.py",
    "scripts/i64_count_u64_count_joint_contract_audit.py",
    "scripts/i64_f64_ptr_three_lane_joint_contract_audit.py",
    "scripts/i64_u64_f64_three_lane_joint_contract_audit.py",
    "scripts/i64_u64_ptr_three_lane_joint_contract_audit.py",
    "scripts/lane_count_return_joint_contract_audit.py",
    "scripts/marshal_interop_surface_audit.py",
    "scripts/ocaml_accessibility_library_surface_audit.py",
    "scripts/ocaml_agriculture_library_surface_audit.py",
    "scripts/ocaml_anthropology_library_surface_audit.py",
    "scripts/ocaml_archaeology_library_surface_audit.py",
    "scripts/ocaml_architecture_library_surface_audit.py",
    "scripts/ocaml_astronomy_space_library_surface_audit.py",
    "scripts/ocaml_async_runtime_surface_audit.py",
    "scripts/ocaml_audio_library_surface_audit.py",
    "scripts/ocaml_backend_units_surface_audit.py",
    "scripts/ocaml_biology_genomics_library_surface_audit.py",
    "scripts/ocaml_blockchain_library_surface_audit.py",
    "scripts/ocaml_camlinternal_surface_audit.py",
    "scripts/ocaml_chemistry_materials_library_surface_audit.py",
    "scripts/ocaml_collection_surface_audit.py",
    "scripts/ocaml_compiler_libs_surface_audit.py",
    "scripts/ocaml_condition_surface_audit.py",
    "scripts/ocaml_construction_library_surface_audit.py",
    "scripts/ocaml_container_surface_audit.py",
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
    "scripts/ocaml_electronics_embedded_library_surface_audit.py",
    "scripts/ocaml_email_library_surface_audit.py",
    "scripts/ocaml_energy_library_surface_audit.py",
    "scripts/ocaml_environment_library_surface_audit.py",
    "scripts/ocaml_exception_surface_audit.py",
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
    "scripts/ocaml_gui_library_surface_audit.py",
    "scripts/ocaml_healthcare_library_surface_audit.py",
    "scripts/ocaml_heraldry_library_surface_audit.py",
    "scripts/ocaml_history_library_surface_audit.py",
    "scripts/ocaml_horology_library_surface_audit.py",
    "scripts/ocaml_hospitality_library_surface_audit.py",
    "scripts/ocaml_human_resources_recruitment_library_surface_audit.py",
    "scripts/ocaml_i18n_localization_library_surface_audit.py",
    "scripts/ocaml_image_library_surface_audit.py",
    "scripts/ocaml_insurance_library_surface_audit.py",
    "scripts/ocaml_js_target_surface_audit.py",
    "scripts/ocaml_legacy_pervasives_stream_surface_audit.py",
    "scripts/ocaml_legal_library_surface_audit.py",
    "scripts/ocaml_linguistics_library_surface_audit.py",
    "scripts/ocaml_logistics_supply_chain_library_surface_audit.py",
    "scripts/ocaml_machine_learning_library_surface_audit.py",
    "scripts/ocaml_manufacturing_library_surface_audit.py",
    "scripts/ocaml_marketing_library_surface_audit.py",
    "scripts/ocaml_mining_library_surface_audit.py",
    "scripts/ocaml_music_library_surface_audit.py",
    "scripts/ocaml_nativeint_surface_audit.py",
    "scripts/ocaml_natural_language_library_surface_audit.py",
    "scripts/ocaml_nonprofit_charity_library_surface_audit.py",
    "scripts/ocaml_notty_uutf_surface_audit.py",
    "scripts/ocaml_num_bigint_surface_audit.py",
    "scripts/ocaml_numismatics_library_surface_audit.py",
    "scripts/ocaml_observability_library_surface_audit.py",
    "scripts/ocaml_ocamlbuild_surface_audit.py",
    "scripts/ocaml_ocamllex_ocamlyacc_surface_audit.py",
    "scripts/ocaml_oceanography_library_surface_audit.py",
    "scripts/ocaml_opam_findlib_surface_audit.py",
    "scripts/ocaml_parsing_genlex_surface_audit.py",
    "scripts/ocaml_philately_library_surface_audit.py",
    "scripts/ocaml_philosophy_library_surface_audit.py",
    "scripts/ocaml_photography_library_surface_audit.py",
    "scripts/ocaml_platform_target_surface_audit.py",
    "scripts/ocaml_political_science_library_surface_audit.py",
    "scripts/ocaml_ppx_camlp4_surface_audit.py",
    "scripts/ocaml_psychology_library_surface_audit.py",
    "scripts/ocaml_publishing_library_surface_audit.py",
    "scripts/ocaml_quantum_computing_library_surface_audit.py",
    "scripts/ocaml_real_estate_library_surface_audit.py",
    "scripts/ocaml_retail_library_surface_audit.py",
    "scripts/ocaml_robotics_library_surface_audit.py",
    "scripts/ocaml_runtime_events_surface_audit.py",
    "scripts/ocaml_scientific_library_surface_audit.py",
    "scripts/ocaml_semaphore_surface_audit.py",
    "scripts/ocaml_serialization_library_surface_audit.py",
    "scripts/ocaml_sociology_library_surface_audit.py",
    "scripts/ocaml_spacetime_memprof_surface_audit.py",
    "scripts/ocaml_sports_fitness_library_surface_audit.py",
    "scripts/ocaml_telecommunications_library_surface_audit.py",
    "scripts/ocaml_test_framework_surface_audit.py",
    "scripts/ocaml_theatre_library_surface_audit.py",
    "scripts/ocaml_threadunix_surface_audit.py",
    "scripts/ocaml_toolchain_surface_audit.py",
    "scripts/ocaml_transportation_library_surface_audit.py",
    "scripts/ocaml_typography_library_surface_audit.py",
    "scripts/ocaml_veterinary_pet_care_library_surface_audit.py",
    "scripts/ocaml_vexillology_library_surface_audit.py",
    "scripts/ocaml_video_library_surface_audit.py",
    "scripts/ocaml_wasm_target_surface_audit.py",
    "scripts/ocaml_waste_recycling_library_surface_audit.py",
    "scripts/ocaml_weak_ephemeron_surface_audit.py",
    "scripts/ocaml_weather_library_surface_audit.py",
    "scripts/ocaml_web_framework_surface_audit.py",
    "scripts/param_alignment_contract_audit.py",
    "scripts/param_position_contract_audit.py",
    "scripts/process_control_contract_audit.py",
    "scripts/process_identity_contract_audit.py",
    "scripts/ptr_count_arity_joint_contract_audit.py",
    "scripts/ptr_count_return_joint_contract_audit.py",
    "scripts/readings_account_surface_audit.py",
    "scripts/readings_account_wiring_audit.py",
    "scripts/readme_feature_pointer_claim_audit.py",
    "scripts/runtime_plumbing_contract_audit.py",
    "scripts/setup_toolchain_sh_surface_audit.py",
    "scripts/shape_projection_surface_audit.py",
    "scripts/signature_shape_contract_audit.py",
    "scripts/signature_width_contract_audit.py",
    "scripts/snapshot_expected_surface_audit.py",
    "scripts/socket_materialize_contract_audit.py",
    "scripts/sockopt_nonblock_contract_audit.py",
    "scripts/subharness_roster_surface_audit.py",
    "scripts/threads_signals_ledger_claim_audit.py",
    "scripts/tracked_basename_surface_audit.py",
    "scripts/tracked_directory_surface_audit.py",
    "scripts/tracked_duplicate_surface_audit.py",
    "scripts/tracked_executable_surface_audit.py",
    "scripts/tracked_extension_surface_audit.py",
    "scripts/tracked_initial_surface_audit.py",
    "scripts/tracked_underscore_surface_audit.py",
    "scripts/tracked_uppercase_surface_audit.py",
    "scripts/type_cooccurrence_contract_audit.py",
    "scripts/type_return_joint_contract_audit.py",
    "scripts/type_transition_contract_audit.py",
    "scripts/u64_count_ptr_count_joint_contract_audit.py",
    "scripts/u64_count_return_joint_contract_audit.py",
    "scripts/wasm-browser/opfs-probe.test.mjs",
    "scripts/wasm-browser/worker-run.test.mjs",
    "scripts/wasm_browser_node_tests_audit.py",
    "test/threads/23_concurrent_spawn_stdio.ml",
]
SHORT = [".gitignore", "README.md", "VERSION", "bin/dce.ml",
         "bin/dune", "compile.sh"]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()
lens = [len(p) for p in tracked]


def band(lo, hi):
    return sum(lo <= n <= hi for n in lens)


check("tracked census at least 1084", len(tracked) >= 1084,
      "%d tracked" % len(tracked))
check("paths <=15 chars at least 43", band(0, 15) >= 43,
      "%d" % band(0, 15))
check("paths 16-25 chars at least 246", band(16, 25) >= 246,
      "%d" % band(16, 25))
check("paths 26-35 chars at least 456", band(26, 35) >= 456,
      "%d" % band(26, 35))
check("paths 36-45 chars at least 232", band(36, 45) >= 232,
      "%d" % band(36, 45))
check("paths over 45 chars are exactly 107",
      len([p for p in tracked if len(p) > 45]) == 107,
      "%d" % len([p for p in tracked if len(p) > 45]))
check("no path over 66 chars", max(lens) <= 66, "%d" % max(lens))
check("paths >=40 chars are exactly the known set",
      sorted(p for p in tracked if len(p) >= 40) == sorted(LONG),
      str(sorted(p for p in tracked if len(p) >= 40)))
check("paths <=10 chars are exactly the known six",
      sorted(p for p in tracked if len(p) <= 10) == sorted(SHORT),
      str(sorted(p for p in tracked if len(p) <= 10)))
check("shortest path stays 7 chars", min(lens) == 7,
      "%d" % min(lens))
check("this audit itself is tracked",
      "scripts/tracked_length_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/tracked_length_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/tracked_length_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
