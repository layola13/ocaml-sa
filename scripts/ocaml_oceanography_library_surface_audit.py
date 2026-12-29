#!/usr/bin/env python3
"""Audit: the OCaml oceanography and marine-science library surface.

No earlier audit pinned the established oceanography
and marine-science library surface (found 2026-12-29):
physical, chemical, biological and geological
oceanography, bathymetry and hydrographic survey,
tides, waves and ocean currents, thermohaline
circulation, plankton and the biological pump, sea
ice and ice shelves, hydrothermal vents and cold
seeps are how marine-science software is written,
and a user project written against one of them has
no step here; the fisheries audit pins fisheries and
aquaculture, the weather audit pins weather and the
geospatial audit pins geospatial data, none pins the
ocean itself. Census: all 443 tracked .ml name none
of the 772 oceanography words below, quoted or bare;
the ambiguous words appear only exactly as censused
-- channel/current/depth/front/lens/ring/surface/
wave/bottom/delta only compiler, build and vendored
senses -- and no tracked oceanography-token path
exists besides this audit. The surface here is the
vendored stdlib core plus the SA extern host
contract; oceanography tooling is the host side of
the contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent oceanography-library names appear nowhere
  in any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked oceanography-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_oceanography_library_surface_audit.py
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
ZERO_WORDS = ['abyssal', 'abyssal_circulation', 'abyssal_fan', 'abyssal_plain', 'abyssal_zone', 'abyssopelagic', 'accretionary_prism', 'accretionary_wedge', 'acoustic_doppler_current_profiler', 'adcp', 'agulhas_current', 'algal_bloom', 'alkalinity', 'alpha_ridge', 'altimeter', 'altimetry', 'ammonium', 'amphidromic', 'amphidromic_point', 'amundsen_basin', 'amundsen_sea', 'anaerobic_oxidation_of_methane', 'anoxic', 'antarctic', 'antarctic_bottom_water', 'antarctic_circumpolar_current', 'antarctic_intermediate_water', 'antarctic_ocean', 'antarctic_polar_front', 'aphotic', 'aphotic_zone', 'apparent_oxygen_utilization', 'arabian_sea', 'arctic', 'arctic_halocline', 'arctic_ocean', 'argo_float', 'argo_floats', 'atlantic', 'atlantic_meridional_overturning', 'atlantic_ocean', 'atlantic_water_layer', 'atmospheric_deposition', 'atoll', 'atolls', 'authigenic', 'authigenic_mineral', 'autonomous_underwater_vehicle', 'back_arc', 'back_arc_basin', 'baltic_sea', 'barents_sea', 'baroclinic', 'barotropic', 'barrier_reef', 'basin', 'basins', 'bathymetric', 'bathymetry', 'bathymetry_chart', 'bathypelagic', 'bathyscaphe', 'bay', 'bay_of_bengal', 'bays', 'beach_erosion', 'beach_profile', 'beaufort_gyre', 'beaufort_sea', 'benthic', 'benthic_flux', 'benthic_respiration', 'benthos', 'bering_sea', 'beta_effect', 'beta_plane', 'bioirrigation', 'biological_oceanography', 'biological_pump', 'bioturbation', 'bivalve', 'bivalves', 'black_smoker', 'black_smokers', 'bottom_water', 'boundary_current', 'boundary_mixing', 'boussinesq_approximation', 'box_core', 'brash_ice', 'breaker_zone', 'brine_fraction', 'brine_plume', 'brine_rejection', 'brunt_vaisala', 'bulk_flux', 'bulk_formula', 'buoy', 'buoyancy_driven_circulation', 'buoyancy_frequency', 'buoys', 'cabbeling', 'calcareous_ooze', 'canada_basin', 'canyon_mixing', 'carbon_sequestration', 'carbonate_mound', 'carbonate_mounds', 'carbonate_pump', 'caribbean', 'caribbean_sea', 'cascading', 'cascading_water', 'centrifugal_instability', 'chart_datum', 'chemical_oceanography', 'chemosynthesis', 'chemosynthetic', 'chlorophyll_a', 'chukchi_sea', 'circalittoral', 'circumpolar_current', 'clam_bed', 'clam_beds', 'coastal', 'coastal_erosion', 'coastal_kelvin_wave', 'coastal_ocean', 'coastal_polynya', 'coastal_upwelling', 'coccolithophore', 'coccolithophores', 'cold_core_ring', 'cold_seep', 'cold_seeps', 'cold_water_coral', 'continental_rise', 'continental_shelf', 'continental_slope', 'contourite', 'contourites', 'convection_deep_convection', 'convergence_divergence', 'convergence_zone', 'copepod', 'copepods', 'coral', 'coral_mound', 'coral_reef', 'coral_reefs', 'coral_sea', 'coriolis', 'cotidal', 'cotidal_line', 'countercurrent', 'coupled_model', 'cross_shelf_exchange', 'ctd', 'ctd_cast', 'current_meter', 'currents', 'dart_buoy', 'data_assimilation', 'davis_strait_denmark_strait', 'deep_circulation', 'deep_current', 'deep_ocean', 'deep_water_coral', 'deep_water_formation', 'deltas', 'denitrification', 'dense_shelf_water', 'dense_water_overflow', 'deoxygenation', 'depth_sounding', 'destratification', 'diagenesis', 'diapycnal', 'diatom', 'diatoms', 'diazotroph', 'diazotrophs', 'dinoflagellate', 'dinoflagellates', 'dissolved_inorganic_carbon', 'dissolved_oxygen', 'divergence_zone', 'double_diffusion', 'downwelling', 'drift_ice', 'drifter', 'drifters', 'dust_deposition', 'dysphotic', 'early_diagenesis', 'earth_system_model', 'east_china_sea', 'eastern_boundary_current', 'ebb_tide', 'echo_sounder', 'echosounder', 'eddies', 'eddy', 'eddy_diffusivity', 'eddy_eddies', 'eddy_kinetic_energy', 'ekman', 'ekman_pumping', 'ekman_spiral', 'ekman_suction', 'ekman_transport', 'el_nino', 'enso', 'epicontinental_sea', 'epipelagic', 'equatorial_current', 'equatorial_kelvin_wave', 'estuaries', 'estuary', 'euphotic', 'euphotic_zone', 'eurasian_basin', 'eutrophication', 'evaporation_minus_precipitation', 'export_production', 'f_plane', 'faroe_bank_channel', 'fast_ice', 'fathom', 'fathom_line', 'fathoms', 'fecal_pellet', 'fecal_pellets', 'ferromanganese_crust', 'fjord', 'fjord_circulation', 'fjords', 'flaw_lead', 'flood_tide', 'fluorometer', 'foraminifera', 'forearc', 'forearc_basin', 'fracture_zone', 'fram_strait_export', 'frazil_ice', 'free_surface', 'freshwater_flux', 'fringing_reef', 'frontal_zone', 'frontogenesis', 'frontolysis', 'fronts', 'gakkel_ridge', 'gas_hydrate', 'geological_oceanography', 'geostrophic', 'geostrophic_current', 'glacial_isostatic_adjustment', 'glacier', 'glaciers', 'glider', 'gliders', 'gotm', 'gravitational_instability', 'gravity_core', 'grease_ice', 'greenland_scotland_ridge', 'greenland_sea', 'grounding_line', 'grounding_zone', 'gulf', 'gulf_stream', 'gulfs', 'guyot', 'guyots', 'gyre', 'gyre_circulation', 'gyres', 'hadal', 'hadal_zone', 'halocline', 'halosteric', 'harbor', 'harbors', 'harbour', 'harbours', 'harmful_algal_bloom', 'hemipelagic', 'high_nutrient_low_chlorophyll', 'high_tide', 'hnlc', 'holmboe_instability', 'hotspot', 'hotspots', 'hycom', 'hydrographer', 'hydrographic', 'hydrography', 'hydrophone', 'hydrophones', 'hydrostatic_approximation', 'hydrothermal_fauna', 'hydrothermal_vent', 'hydrothermal_vents', 'hypoxia', 'hypoxic', 'ice', 'ice_drift', 'ice_export', 'ice_import', 'ice_lead', 'ice_leads', 'ice_shelf', 'ice_shelves', 'ice_tongue', 'iceberg', 'iceberg_calving', 'icebergs', 'iceland_scotland_overflow', 'iceland_sea', 'indian', 'indian_ocean', 'inertial_current', 'inertial_oscillation', 'infralittoral', 'inland_sea', 'inlet', 'inlets', 'intermediate_water', 'internal_tide', 'internal_tide_mixing', 'internal_wave', 'internal_waves', 'intertidal', 'intertidal_zone', 'iron_fertilization', 'iron_limitation', 'island_arc', 'island_arcs', 'isopycnal', 'isopycnal_coordinate', 'isopycnal_mixing', 'jan_mayen_fracture_zone', 'k_profile_parameterization', 'kelp', 'kelp_forest', 'kelp_forests', 'kelvin_helmholtz_instability', 'kelvin_wave', 'kelvin_waves', 'knipovich_ridge', 'krill', 'kuroshio', 'la_nina', 'labrador_sea', 'lagoon', 'lagoons', 'landfast_ice', 'langmuir_circulation', 'large_igneous_province', 'latent_heat_flux', 'latent_heat_polynya', 'lead_line', 'lenses', 'littoral', 'littoral_zone', 'lomonosov_ridge', 'longshore_current', 'longshore_drift', 'low_tide', 'makarov_basin', 'manganese_nodule', 'manganese_nodules', 'mangrove', 'mangrove_forest', 'mangroves', 'mantle_plume', 'marginal_sea', 'marginal_seas', 'marine', 'marine_biology', 'marine_chemistry', 'marine_geology', 'marine_heatwave', 'marine_heatwaves', 'marine_sediment', 'marine_snow', 'marine_terminating_glacier', 'mean_sea_level', 'meander', 'meanders', 'meddies', 'meddy', 'mediolittoral', 'mediterranean', 'mediterranean_sea', 'meltwater_plume', 'mendeleev_ridge', 'meridional_overturning', 'mesopelagic', 'mesoscale_eddies', 'mesoscale_eddy', 'meteoric_water', 'methane_hydrate', 'methane_hydrates', 'methanogenesis', 'methanotrophic', 'microstructure_mixing', 'mid_ocean_ridge', 'midocean', 'mitgcm', 'mixed_layer', 'mixed_layer_depth', 'mixed_layer_front', 'mode_splitting', 'mode_water', 'mohns_ridge', 'mom6', 'mooring', 'moorings', 'mudflat', 'mudflats', 'multibeam', 'mussel_bed', 'mussel_beds', 'nansen_basin', 'nares_strait', 'nautical_chart', 'nautical_charts', 'neap_tide', 'nekton', 'nemo_model', 'neodymium_isotope', 'net_heat_flux', 'net_primary_production', 'neuston', 'nilas', 'niskin_bottle', 'niskin_bottles', 'nitrate', 'nitrates', 'nitrification', 'nitrite', 'nitrogen_fixation', 'north_atlantic_deep_water', 'north_atlantic_oscillation', 'norwegian_sea', 'ocean', 'ocean_acidification', 'ocean_basin', 'ocean_basins', 'ocean_current', 'ocean_currents', 'ocean_deoxygenation', 'ocean_floor', 'ocean_forecast', 'ocean_front', 'ocean_fronts', 'ocean_heat_content', 'ocean_jet', 'ocean_jets', 'ocean_model', 'ocean_modeling', 'ocean_modelling', 'ocean_mooring', 'ocean_reanalysis', 'ocean_trench', 'ocean_warming', 'oceanic_crust', 'oceanic_plateau', 'oceanographer', 'oceanographers', 'oceanographic', 'oceanography', 'oceanology', 'oceans', 'omega_equation', 'ooze', 'oozes', 'open_ocean', 'operational_oceanography', 'ophiolite', 'ophiolites', 'overflows', 'overturning_circulation', 'oxygen_isotope_ocean', 'oxygen_minimum_zone', 'pacific', 'pacific_decadal_oscillation', 'pacific_ocean', 'pacific_water_layer', 'pack_ice', 'pancake_ice', 'particle_flux', 'pelagic', 'pelagic_sediment', 'phosphate', 'phosphates', 'physical_oceanography', 'phytal', 'phytal_zone', 'phytodetritus', 'phytoplankton', 'pinnacle_reef', 'piston_core', 'planetary_vorticity', 'plankton', 'plume_front', 'polar_front', 'polymetallic_nodule', 'polynya', 'polynyas', 'pore_water', 'porewater', 'potential_vorticity', 'preformed_nutrients', 'primary_production', 'primitive_equations', 'profiling_float', 'pycnocline', 'q_vector', 'radiocarbon_age', 'radiolaria', 'recirculation', 'recirculation_gyre', 'red_sea', 'red_tide', 'redox_boundary', 'redoxcline', 'reef', 'reefs', 'relative_vorticity', 'remineralization', 'remotely_operated_vehicle', 'restratification', 'reynolds_stress', 'ridge', 'ridged_ice', 'ridges', 'rift_valley', 'rigid_lid', 'rings', 'rip_current', 'rip_currents', 'river_plume', 'river_water_fraction', 'rogue_wave', 'roms_model', 'rosette_sampler', 'ross_sea', 'rossby_wave', 'rossby_waves', 'runoff_river_discharge', 'salinities', 'salinity', 'salinometer', 'salt_fingering', 'salt_marsh', 'salt_marshes', 'sandbar', 'sandbars', 'sandflat', 'sandflats', 'sargasso_sea', 'satellite_altimetry', 'sea', 'sea_ice', 'sea_ice_extent', 'sea_ice_meltwater', 'sea_ice_production', 'sea_ice_thickness', 'sea_level', 'sea_level_rise', 'sea_of_japan', 'sea_of_okhotsk', 'sea_surface_height', 'sea_surface_salinity', 'sea_surface_temperature', 'seabed', 'seafloor', 'seagrass', 'seagrass_meadow', 'seagrasses', 'seamount', 'seamount_chain', 'seamount_fauna', 'seamounts', 'seas', 'secchi', 'secchi_depth', 'secchi_disk', 'sediment', 'sediment_core', 'sediment_cores', 'sediment_trap', 'sediment_traps', 'sediments', 'seep_fauna', 'seiche', 'seiches', 'sensible_heat_flux', 'separated_current', 'shallow_circulation', 'shallow_overturning_cell', 'shallow_water_equations', 'shear_instability', 'shelf', 'shelf_break', 'shelf_break_front', 'shelf_circulation', 'shelf_sea', 'shelf_seas', 'shelf_slope_exchange', 'shelf_water', 'shoal', 'shoals', 'shoreline', 'shoreline_change', 'siboglinid', 'side_scan_sonar', 'sigma_coordinate', 'significant_wave_height', 'silicate', 'silicates', 'siliceous_ooze', 'sill', 'sill_depth', 'sills', 'slope', 'slope_current', 'slope_water', 'solubility_pump', 'sonar_array', 'sounding', 'soundings', 'south_china_sea', 'southern_ocean', 'southern_oscillation', 'split_explicit', 'sponge_ground', 'sponge_grounds', 'spreading_center', 'spreading_ridge', 'spring_tide', 'steric', 'steric_height', 'stokes_drift', 'storm_surge', 'storm_surges', 'strait', 'straits', 'stratification', 'stratified', 'stretching_vorticity', 'subantarctic_front', 'subantarctic_mode_water', 'subarctic_front', 'subduction_zone', 'subglacial_discharge', 'sublittoral', 'submarine_canyon', 'submarine_canyons', 'submarine_fan', 'submarine_landslide', 'submarine_volcano', 'submersible', 'submersibles', 'submesoscale', 'submesoscale_front', 'subpolar_gyre', 'subtidal', 'subtidal_zone', 'subtropical_cell', 'subtropical_front', 'subtropical_gyre', 'sulfate_reduction', 'supralittoral', 'supratidal', 'surf_zone', 'surface_current', 'surface_drifter', 'sverdrup', 'sverdrup_transport', 'swell', 'swells', 'symbiont', 'symbionts', 'symmetric_instability', 'tasman_sea', 'temperature_salinity_diagram', 'terrain_following_coordinate', 'thermobaricity', 'thermocline', 'thermohaline', 'thermohaline_circulation', 'thermosalinograph', 'thermosteric', 'theta_s_diagram', 'thiotrophic', 'tidal', 'tidal_bore', 'tidal_current', 'tidal_currents', 'tidal_flat', 'tidal_flats', 'tidal_mixing', 'tidal_range', 'tide', 'tide_gauge', 'tide_table', 'tides', 'tidewater_glacier', 'topographic_steering', 'total_alkalinity', 'transform_fault', 'transmissometer', 'transpolar_drift', 'trench', 'trenches', 'trichodesmium', 'tropical_cell', 'tsunami', 'tsunami_buoy', 'tsunami_warning', 'tsunamis', 'tube_worm', 'tube_worms', 'turbidimeter', 'turbidite', 'turbidites', 'turbidity_current', 'turbidity_currents', 'turbulent_closure', 'turbulent_mixing', 'undercurrent', 'undertow', 'underwater_glider', 'upwelling', 'vent_fauna', 'ventilation_age', 'vertical_velocity', 'vestimentiferan', 'vibrocore', 'vortex', 'vortices', 'vorticity', 'warm_core_ring', 'water', 'water_mass', 'water_masses', 'waters', 'wave_buoy', 'wave_height', 'wave_period', 'wave_runup', 'wave_setup', 'wave_spectrum', 'waves', 'weather_buoy', 'weddell_sea', 'western_boundary_current', 'whale_fall', 'whale_falls', 'white_smoker', 'wind_driven_circulation', 'wind_stress', 'wind_stress_curl', 'wood_fall', 'wyville_thomson_ridge', 'z_coordinate', 'zooplankton']
QUOTED_ZERO = ['"oceanography"', '"bathymetry"', '"thermocline"', '"upwelling"', '"tsunami"', '"phytoplankton"']
WORD_TOTALS = {'bottom': 14, 'channel': 183, 'channels': 36, 'current': 104, 'delta': 4, 'depth': 33, 'depths': 2, 'front': 13, 'lens': 15, 'ring': 23, 'surface': 26, 'wave': 1}
SELF = "scripts/ocaml_oceanography_library_surface_audit.py"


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
check("absent oceanography-library names nowhere in tracked .ml",
      not zero_hits, str(zero_hits))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent oceanography-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    check("word total %s exactly as censused" % word,
          tokens[word] == expected,
          "%d != %d" % (tokens[word], expected))
paths = sorted(
    p for p in tracked
    if re.search(r"oceanography|bathymetry|thermocline|upwelling|tsunami|phytoplankton|hydrothermal_vent", p.lower())
    and p != SELF)
check("no tracked oceanography-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
