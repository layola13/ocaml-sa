#!/usr/bin/env python3
"""Audit: the OCaml geology and earth-science library surface.

No earlier audit pinned the established geology and
earth-science library surface (found 2026-12-29):
plate tectonics and structural geology, seismology
and earthquake hazard, volcanology, stratigraphy
and sedimentology, petrology and mineralogy,
paleontology and geochronology, glaciology and
geomorphology, hydrogeology and geophysics are how
earth-science software is written, and a user
project written against one of them has no step
here; the geospatial audit pins geospatial data,
the oceanography audit pins the ocean, the weather
audit pins weather and the environment audit pins
the environment, none pins the solid earth itself.
Census: all 443 tracked .ml name none of the 987
geology words below, quoted or bare; the ambiguous
words appear only exactly as censused --
magnitude/fault/fold/stock/regression/compaction/
matrix and channel/current/depth/surface/wave/
bottom/front/lens/ring/delta only compiler, build
and vendored senses -- and no tracked geology-token
path exists besides this audit. The surface here is
the vendored stdlib core plus the SA extern host
contract; geology tooling is the host side of the
contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent geology-library names appear nowhere in
  any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked geology-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_geology_library_surface_audit.py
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
STDLIB_ML = ['stdlib/arg.ml', 'stdlib/array.ml', 'stdlib/atomic.ml', 'stdlib/bool.ml', 'stdlib/buffer.ml', 'stdlib/bytes.ml', 'stdlib/camlinternalAtomic.ml', 'stdlib/camlinternalFormat.ml', 'stdlib/camlinternalFormatBasics.ml', 'stdlib/char.ml', 'stdlib/condition.ml', 'stdlib/ephemeron.ml', 'stdlib/event.ml', 'stdlib/filename.ml', 'stdlib/format.ml', 'stdlib/fun.ml', 'stdlib/hashtbl.ml', 'stdlib/in_channel.ml', 'stdlib/int.ml', 'stdlib/list.ml', 'stdlib/map.ml', 'stdlib/marshal.ml', 'stdlib/mutex.ml', 'stdlib/obj.ml', 'stdlib/option.ml', 'stdlib/out_channel.ml', 'stdlib/printexc.ml', 'stdlib/printf.ml', 'stdlib/queue.ml', 'stdlib/random.ml', 'stdlib/result.ml', 'stdlib/scanf.ml', 'stdlib/semaphore.ml', 'stdlib/seq.ml', 'stdlib/set.ml', 'stdlib/stack.ml', 'stdlib/string.ml', 'stdlib/thread.ml', 'stdlib/uchar.ml', 'stdlib/unix.ml', 'stdlib/weak.ml']
ZERO_WORDS = ['aa_lava', 'ablation_zone', 'abyssal_clay', 'accretionary_orogen', 'accretionary_prism', 'accretionary_wedge', 'accumulation_zone', 'aftershock', 'aftershocks', 'agate', 'agate_nodule', 'aggradation', 'airy_isostasy', 'alluvial_deposit', 'alluvial_fan', 'amber_inclusion', 'ammonite', 'ammonites', 'amphibole', 'amphibolite', 'amphibolite_facies', 'andesite', 'anglesite', 'angular_unconformity', 'anhydrite', 'anorthosite', 'anthracite', 'anthropocene', 'anticline', 'anticline_trap', 'apatite', 'aplite', 'aquiclude', 'aquifer', 'aquifers', 'aquitard', 'aragonite', 'archean', 'arete', 'argon_argon', 'arkose', 'artesian_well', 'ash_cloud', 'ash_fall', 'asthenosphere', 'augite', 'authigenesis', 'authigenic', 'axial_plane', 'azurite', 'back_arc', 'back_bulge', 'badlands', 'bafflestone', 'bajada', 'ball_and_pillow', 'barchan', 'barite', 'basalt', 'basaltic_lava', 'base_surge', 'basin', 'basin_effect', 'batholith', 'bauxite', 'bauxite_profile', 'bedding', 'belemnite', 'benioff_zone', 'bergschrund', 'beryl', 'bindstone', 'bioclast', 'biostratigraphy', 'biotite', 'bituminous_coal', 'bivalve', 'bivalves', 'black_shale', 'blastoid', 'block_and_ash_flow', 'blocky_cement', 'blueschist', 'blueschist_facies', 'borehole', 'borehole_geophysics', 'boreholes', 'boudin', 'boudinage', 'boundstone', 'box_fold', 'brachiopod', 'brachiopods', 'breccia', 'bryozoan', 'bryozoans', 'burial_history', 'butte', 'calcareous_ooze', 'calcite', 'calcrete', 'caldera', 'calderas', 'caliper_log', 'cambrian', 'canyon', 'cap_rock', 'carbon_dating', 'carbon_dioxide_emission', 'carbonatite', 'carboniferous', 'carbonization', 'case_hardening', 'cassiterite', 'cataclasite', 'cave_carbonate', 'celestite', 'cement', 'cementation', 'cenozoic', 'cerussite', 'chalcedony', 'chalcopyrite', 'chalk', 'channel_belt', 'characteristic_earthquake', 'charnockite', 'chemical_weathering', 'chemostratigraphy', 'chert', 'chevron_fold', 'chromite', 'chronostratigraphy', 'chrysocolla', 'cinnabar', 'cirque', 'cirque_glacier', 'clastic_dike', 'claystone', 'cleavage', 'cleavage_plane', 'coal', 'coccolith', 'coccolithophore', 'collisional_orogen', 'columbia', 'columnar_jointing', 'concordia', 'concretion', 'concretions', 'cone_of_depression', 'confined_aquifer', 'conglomerate', 'contact_metamorphism', 'continental_crust', 'continental_drift', 'continental_rift', 'contourite', 'contourites', 'convergent_boundary', 'convolute_bedding', 'coprolite', 'coral_fossil', 'core_logging', 'core_sample', 'corundum', 'cosmogenic_nuclide', 'crater', 'craters', 'craton', 'cratons', 'crenulation_cleavage', 'cretaceous', 'crevasse', 'crevasse_channel', 'crevasse_splay', 'crevasses', 'crinoid', 'crinoids', 'cross_bedding', 'cross_stratification', 'crust', 'crustal_thickness', 'crystal', 'crystalline', 'crystals', 'cyclostratigraphy', 'dacite', 'darcy_law', 'daughter_isotope', 'debris_avalanche', 'debris_flow', 'decay_constant', 'decollement', 'decompaction', 'deep_focus_earthquake', 'deep_water_fan', 'deflation_hollow', 'delta_plain', 'dendrochronology', 'density_log', 'desert_varnish', 'desiccation_crack', 'detachment_fault', 'devonian', 'dewatering_structure', 'diagenesis', 'diapir', 'diapirism', 'diatom_ooze', 'diatomite', 'dike', 'dikes', 'dinosaur', 'dinosaurs', 'diorite', 'dip', 'dip_angle', 'dip_slip_fault', 'disconformity', 'discordia', 'dissolution_recrystallization', 'divergent_boundary', 'doline', 'dolomite', 'dolomitization', 'dolostone', 'dome_basin', 'drawdown', 'drumlin', 'drusy_cement', 'dune_field', 'dunham_classification', 'dunite', 'duricrust', 'dynamic_metamorphism', 'dynamic_topography', 'earthflow', 'earthquake', 'earthquake_scarp', 'earthquakes', 'echinoderm', 'eclogite', 'eclogite_facies', 'effusive_eruption', 'elastic_thickness', 'electromagnetic_survey', 'eluvial_deposit', 'eocene', 'epeirogeny', 'epicenter', 'epicentre', 'episodic_tremor_and_slip', 'epithermal', 'equilibrium_line', 'eruption', 'eruption_column', 'eruption_plume', 'eruptions', 'esker', 'eustasy', 'eustatic', 'evaporite', 'exfoliation', 'exotic_terrane', 'explosive_eruption', 'extraclast', 'fault_breccia', 'fault_gouge', 'fault_line', 'fault_plane', 'fault_scarp', 'fault_trap', 'fault_trench', 'fault_zone', 'feldspar', 'ferricrete', 'ferromanganese_crust', 'firn', 'firn_line', 'fission_track', 'fjord', 'flame_structure', 'flat_slab', 'flexural_isostasy', 'flexural_rigidity', 'flint', 'floatstone', 'flood_basalt', 'flooding_surface', 'floodplain', 'fluorite', 'flute_cast', 'fluvial_channel', 'fold_axis', 'fold_hinge', 'fold_limb', 'folded_strata', 'foliation', 'folk_classification', 'foraminifer', 'foraminifera', 'foraminiferal_ooze', 'forearc', 'forebulge', 'foreland_basin', 'foreland_flexure', 'foreshock', 'foreshocks', 'fossil', 'fossilization', 'fossilized', 'fossils', 'fracture', 'fracture_line', 'fracture_zone', 'fractures', 'framestone', 'frost_wedging', 'fumarole', 'fumaroles', 'gabbro', 'galena', 'gamma_ray_log', 'garnet', 'gastropod', 'gastropods', 'geochemistry', 'geochronology', 'geode', 'geodes', 'geological', 'geologist', 'geologists', 'geology', 'geomagnetic_reversal', 'geomorphology', 'geophysical_survey', 'geophysics', 'geothermal', 'geothermal_energy', 'geothermal_field', 'geothermal_gradient', 'geyser', 'geysers', 'glacial_advance', 'glacial_cycle', 'glacial_erratic', 'glacial_maximum', 'glacial_period', 'glacial_retreat', 'glacier', 'glaciers', 'glaciologist', 'glaciology', 'glauconite', 'gneiss', 'gneissic_banding', 'goethite', 'gondwana', 'gorge', 'graben', 'graded_bedding', 'grain', 'grains', 'grainstone', 'granite', 'granite_greenstone', 'granodiorite', 'granulite', 'granulite_facies', 'gravimeter', 'gravity_survey', 'greensand', 'greenschist', 'greenschist_facies', 'greenstone_belt', 'greywacke', 'groove_cast', 'ground_failure', 'ground_moraine', 'ground_motion', 'ground_penetrating_radar', 'groundwater', 'groundwater_flow', 'groundwater_recharge', 'growth_fault', 'guide_fossil', 'gully', 'gypsum', 'hadean', 'half_life', 'halite', 'hanging_valley', 'harzburgite', 'hawaiian_eruption', 'heat_flow', 'heat_flux', 'hematite', 'hemipelagic', 'highstand', 'hinterland', 'holocene', 'hominid_fossil', 'honeycomb_weathering', 'horizon_a', 'horizon_b', 'horizon_c', 'horizon_o', 'horn_valley', 'hornblende', 'hornfels', 'horst', 'hot_spot', 'hot_spring', 'hot_springs', 'hydraulic_conductivity', 'hydrocarbon', 'hydrocarbons', 'hydrogeologist', 'hydrogeology', 'hydrothermal_alteration', 'hypocenter', 'hypocentre', 'hypothermal', 'ice_age', 'ice_cap', 'ice_core', 'ice_sheet', 'icefield', 'ichnofossil', 'ichthyosaur', 'igneous_rock', 'ignimbrite', 'ilmenite', 'incised_valley', 'index_fossil', 'induced_polarization', 'inselberg', 'insolation', 'interglacial', 'intermediate_focus_earthquake', 'interplate_earthquake', 'interstadial', 'intraclast', 'intraplate_earthquake', 'island_arc', 'isochron', 'isoclinal_fold', 'isopachous_cement', 'isostasy', 'isostatic_compensation', 'isostatic_rebound', 'isotope_isochron', 'jasper', 'jasperoid', 'joint', 'joint_set', 'joints', 'jurassic', 'kame', 'karst', 'karst_spring', 'kerogen', 'kettle', 'kimberlite', 'kink_band', 'laccolith', 'lahar', 'lahar_flow', 'lahar_hazard', 'lamprophyre', 'landslide', 'landslide_hazard', 'landslides', 'lapilli', 'lapis_lazuli', 'large_igneous_province', 'lateral_moraine', 'lateral_spread', 'lateral_spreading', 'laterite', 'lateritic_profile', 'laurasia', 'lava', 'lava_channel', 'lava_delta', 'lava_flow', 'lava_fountain', 'lava_tube', 'lead_lead', 'levee', 'lherzolite', 'lignite', 'limestone', 'limonite', 'lineation', 'liquefaction', 'liquefaction_potential', 'listric_fault', 'lithification', 'lithoclast', 'lithosphere', 'lithospheric_thickness', 'lithostratigraphy', 'load_cast', 'loess', 'longitudinal_dune', 'low_frequency_earthquake', 'lowstand', 'lutetium_hafnium', 'magma', 'magma_chamber', 'magmatic', 'magmatism', 'magnesite', 'magnetic_anomaly', 'magnetic_stripe', 'magnetic_survey', 'magnetite', 'magnetometer', 'magnetostratigraphy', 'malachite', 'mammal_fossil', 'manganese_nodule', 'mantle', 'mantle_convection', 'mantle_downwelling', 'mantle_plume', 'mantle_upwelling', 'marble', 'marine_regression', 'marine_transgression', 'marl', 'meander', 'mechanical_weathering', 'medial_moraine', 'megathrust_earthquake', 'megathrust_fault', 'melange', 'meniscus_cement', 'mesa', 'mesosphere', 'mesothermal', 'mesozoic', 'metamorphic_rock', 'metasomatic', 'metasomatism', 'mica', 'micrite', 'microspar', 'mid_ocean_ridge', 'migmatite', 'milankovitch_cycle', 'mine_subsidence', 'mineral', 'mineralogy', 'minerals', 'miocene', 'mobile_belt', 'moho', 'mohorovicic_discontinuity', 'moment_magnitude', 'monazite', 'monocline', 'monzonite', 'moraine', 'mosasaur', 'mud_crack', 'mud_cracks', 'mud_pot', 'mud_volcano', 'mudflow', 'mudstone', 'mudstone_limestone', 'mullion', 'muscovite', 'mylonite', 'mylonitic', 'natural_levee', 'neogene', 'neomorphic_spar', 'neomorphism', 'nepheline_syenite', 'neptunian_dike', 'neutron_log', 'nodule', 'nodules', 'nonconformity', 'nonvolcanic_tremor', 'norite', 'normal_fault', 'nuna', 'nuée_ardente', 'obsidian', 'oceanic_crust', 'oil_shale', 'oil_source_rock', 'oligocene', 'olivine', 'oncoid', 'onion_skin_weathering', 'ooid', 'ooids', 'opal', 'ophiolite', 'ophiolites', 'optically_stimulated_luminescence', 'orbital_forcing', 'ordovician', 'ornithischian', 'orogen', 'orogenic_belt', 'orogeny', 'orthoclase', 'outwash_plain', 'oxbow_lake', 'packstone', 'pahoehoe', 'paleocene', 'paleogene', 'paleomagnetism', 'paleontologist', 'paleontology', 'paleoseismologist', 'paleoseismology', 'paleozoic', 'pangaea', 'parabolic_dune', 'parent_isotope', 'peak_ground_acceleration', 'peat', 'pediment', 'pegmatite', 'pelagic_sediment', 'peloid', 'peloids', 'pencil_structure', 'pendant_cement', 'perched_aquifer', 'peridotite', 'peripheral_bulge', 'permeability', 'permian', 'permineralization', 'petrified_wood', 'petrography', 'petroleum', 'petrology', 'phanerozoic', 'phonolite', 'phosphorite', 'phreatic_eruption', 'phreatomagmatic', 'phyllite', 'physical_weathering', 'piedmont_glacier', 'pillow_lava', 'pisoid', 'pisoids', 'pitch', 'placer_deposit', 'placer_gold', 'plagioclase', 'planar_cross_bedding', 'plate_tectonics', 'plateau', 'pleistocene', 'plesiosaur', 'plinian', 'pliocene', 'plunge', 'plunging_fold', 'pluton', 'plutons', 'point_bar', 'polarity_chron', 'polje', 'pore', 'pores', 'porosity', 'porphyry_copper', 'porphyry_deposit', 'potassium_argon', 'potentiometric_surface', 'pratt_isostasy', 'precambrian', 'prehnite_pumpellyite', 'pressure_solution', 'probabilistic_seismic_hazard', 'progradation', 'proterozoic', 'pseudospar', 'pterosaur', 'pumice', 'pumping_test', 'pyrite', 'pyritization', 'pyroclast', 'pyroclastic', 'pyroclastic_flow', 'pyroclastic_surge', 'pyroxene', 'pyroxenite', 'quartz', 'quartzite', 'quaternary', 'radiocarbon', 'radiocarbon_dating', 'radiogenic_heat', 'radiolaria', 'radiolarian', 'radiolarian_ooze', 'radiometric_dating', 'rain_print', 'rake', 'ravine', 'ravinement_surface', 'recumbent_fold', 'recurrence_interval', 'regional_metamorphism', 'regolith', 'remanent_magnetization', 'reservoir_rock', 'resistivity_log', 'resistivity_survey', 'response_spectrum', 'retrogradation', 'reverse_fault', 'reversing_dune', 'rhenium_osmium', 'rhodochrosite', 'rhyolite', 'rhyolitic_ash', 'richter', 'ridge_push', 'rift_valley', 'ripple_mark', 'ripple_marks', 'river_terrace', 'roche_moutonnee', 'rock', 'rock_cycle', 'rock_topple', 'rock_varnish', 'rockfall', 'rockslide', 'rodding', 'rodinia', 'rotational_slump', 'rubidium_strontium', 'rudstone', 'rutile', 'salt_dome', 'samarium_neodymium', 'sand_boil', 'sand_dune', 'sand_volcano', 'sandstone', 'saprolite', 'sauropod', 'scheelite', 'schist', 'schistosity', 'scoria', 'sea_level_change', 'seafloor_spreading', 'sediment_core', 'sedimentary_rock', 'seif_dune', 'seismic', 'seismic_gap', 'seismic_hazard', 'seismic_reflection', 'seismic_refraction', 'seismic_survey', 'seismicity', 'seismite', 'seismites', 'seismogram', 'seismograph', 'seismologist', 'seismologists', 'seismology', 'seismometer', 'seismotectonic', 'septarian_nodule', 'sequence_boundary', 'sequence_stratigraphy', 'serac', 'seracs', 'serpentinite', 'serpentinization', 'shale', 'shale_diapir', 'shallow_focus_earthquake', 'shear_band', 'shear_zone', 'shield_platform', 'shoreline_migration', 'shrinkage_crack', 'siderite', 'sideritization', 'silcrete', 'siliceous_ooze', 'silicification', 'silicified_wood', 'sill', 'sills', 'siltstone', 'silurian', 'sinkhole', 'site_amplification', 'skarn', 'skarn_deposit', 'slab_breakoff', 'slab_pull', 'slab_rollback', 'slab_window', 'slate', 'slickenside', 'slickensides', 'slip_per_event', 'slip_rate', 'slow_slip_event', 'slug_test', 'slump', 'slump_fold', 'smithsonite', 'snowline', 'soil_profile', 'sole_mark', 'solfatara', 'sonic_log', 'source_rock', 'sparite', 'sparry_calcite', 'specific_retention', 'specific_yield', 'speleothem', 'sphalerite', 'spheroidal_weathering', 'spontaneous_potential', 'spreading_center', 'spring_line', 'stable_platform', 'stadial', 'stalactite', 'stalagmite', 'star_dune', 'steep_slab', 'storativity', 'strata', 'stratigraphic', 'stratigraphic_trap', 'stratigraphy', 'stratum', 'striations', 'strike', 'strike_and_dip', 'strike_direction', 'strike_slip_fault', 'stromatolite', 'stromatolite_dome', 'stromatolites', 'strombolian', 'strontianite', 'structural_basin', 'structural_dome', 'structural_geology', 'stylolite', 'stylolites', 'subducting', 'subduction', 'subduction_angle', 'subduction_earthquake', 'submarine_fan', 'subplinian', 'subsidence', 'subsidence_sinkhole', 'sulfur_dioxide_emission', 'supercontinent', 'supercontinents', 'surging_glacier', 'surtseyan', 'suspect_terrane', 'suture_zone', 'syenite', 'syncline', 'syneresis_crack', 'syntaxial_overgrowth', 'systems_tract', 'tafoni', 'tar_sand', 'tectonic', 'tectonics', 'tepee_structure', 'tephra', 'terminal_moraine', 'terrane', 'terranes', 'tertiary', 'thermal_maturity', 'thermoluminescence', 'theropod', 'thick_skinned', 'thin_skinned', 'thrombolite', 'thrust_fault', 'thunder_egg', 'tidewater_glacier', 'till', 'tonalite', 'tool_mark', 'topaz', 'topple', 'tourmaline', 'trace_fossil', 'trachyte', 'transform_boundary', 'transgression', 'transgressive_systems_tract', 'translational_slide', 'transmissivity', 'transverse_dune', 'trap_rock', 'travertine', 'travertine_spring', 'travertine_terrace', 'tree_ring', 'tremor_tremor', 'trench_log', 'trench_suction', 'trend', 'triassic', 'trilobite', 'trilobites', 'troctolite', 'trough_cross_bedding', 'tsunami_deposit', 'tsunami_earthquake', 'tufa', 'tufa_dam', 'turbidite', 'turbidite_fan', 'turbidites', 'turquoise', 'u_shaped_valley', 'ultraplinian', 'unconfined_aquifer', 'unconformities', 'unconformity', 'uplift', 'uranium_lead', 'uvala', 'v_shaped_valley', 'valley_glacier', 'varve', 'varves', 'vein_deposit', 'ventifact', 'very_low_frequency_earthquake', 'vitrinite_reflectance', 'volcanic_arc', 'volcanic_ash', 'volcanic_bomb', 'volcanic_gas', 'volcanic_hazard', 'volcanic_neck', 'volcano', 'volcanoes', 'volcanologist', 'volcanology', 'vulcanian', 'wackestone', 'wadati_benioff_zone', 'water_table', 'weathering', 'welded_tuff', 'well_log', 'well_logging', 'wilson_cycle', 'witherite', 'wolframite', 'yardang', 'zeolite_facies', 'zircon']
QUOTED_ZERO = ['"geology"', '"seismology"', '"volcanology"', '"stratigraphy"', '"paleontology"', '"plate_tectonics"']
WORD_TOTALS = {'bottom': 14, 'channel': 183, 'compaction': 10, 'current': 104, 'delta': 4, 'depth': 33, 'fault': 2, 'faults': 2, 'fold': 80, 'folding': 2, 'folds': 12, 'front': 13, 'lens': 15, 'magnitude': 8, 'matrix': 15, 'regression': 1, 'ring': 23, 'stock': 451, 'surface': 26, 'wave': 1}
SELF = "scripts/ocaml_geology_library_surface_audit.py"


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
# Token census: every pinned word is [a-z0-9_]+, so a token
# count is exactly the word-boundary count, in one pass.
tokens = collections.Counter()
for p in all_ml:
    tokens.update(re.findall(r"[A-Za-z0-9_]+", texts[p]))
zero_hits = {w: tokens[w] for w in ZERO_WORDS if tokens[w]}
check("absent geology-library names nowhere in tracked .ml",
      not zero_hits, str(zero_hits))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent geology-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    check("word total %s exactly as censused" % word,
          tokens[word] == expected,
          "%d != %d" % (tokens[word], expected))
paths = sorted(
    p for p in tracked
    if re.search(r"geology|seismology|volcanology|stratigraphy|paleontology|plate_tectonics|earthquake", p.lower())
    and p != SELF)
check("no tracked geology-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
