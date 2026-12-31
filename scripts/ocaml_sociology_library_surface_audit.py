#!/usr/bin/env python3
"""Audit: the OCaml sociology library surface.

No earlier audit pinned the established sociology
library surface (found 2026-12-29): social theory and
stratification, institutions and socialization, family
and kinship, race/ethnicity and migration, urban and
rural sociology, organizations and economic sociology,
political sociology and social movements, culture and
religion, health, education, law and criminology, and
the ethnographic, survey, demographic and network
methods are how sociology software is written, and a
user project written against one of them has no step
here; the psychology audit pins mind and behavior,
the human-resources audit pins recruitment, the
government audit pins the state apparatus and the
nonprofit audit pins charity, none pins society and
its structures themselves. Census: all 443 tracked
.ml name none of the 821 sociology words below, quoted
or bare; the ambiguous words appear only exactly as
censused -- state/field/group/work/identity/values/
status/custom/family/structure/class/census/generation/
rights/change/language/power/trust/race/migration/
population/policy/age/sample/death/birth/authority/
capital/network/norm only compiler, build and vendored
senses -- and no tracked sociology-token path exists
besides this audit. The surface here is the vendored
stdlib core plus the SA extern host contract; sociology
tooling is the host side of the contract, deliberately.
That shape should change only deliberately, not drift
in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent sociology-library names appear nowhere in
  any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked sociology-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_sociology_library_surface_audit.py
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
ZERO_WORDS = ['absolute_poverty', 'acculturation', 'achieved_status', 'actor_network_theory', 'adoption_curves', 'adoption_sociology', 'adulthood', 'age_structure', 'ageing', 'agencies', 'agency', 'agent_based_modeling_sociology', 'aging', 'aging_society', 'agrarian_society', 'algorithmic_bias_sociology', 'alienation_labor', 'ancestor_worship', 'animism', 'anomie_durkheim', 'anthropological', 'anthropologist', 'anthropologists', 'anthropology', 'anticipatory_grief_sociology', 'anticipatory_socialization', 'archival_research_sociology', 'aristocracy', 'art_worlds_becker', 'ascribed_status', 'assimilation', 'associational_life', 'asylum_seekers_sociology', 'asylums_goffman', 'atomistic_fallacy', 'authorities', 'authority_types', 'autopoiesis_social', 'baby_boomers', 'balanced_reciprocity', 'bereavement_sociology', 'berger_luckmann', 'big_data_sociology', 'bilateral_descent', 'biopower', 'birth_rates', 'births', 'blocked_opportunities', 'body_sociology', 'bonding_capital', 'bourdieu_practice', 'bourgeoisie', 'bowling_alone_putnam', 'brain_drain', 'brain_gain', 'brand_communities', 'breaching_experiments', 'bridging_capital', 'broken_windows_theory', 'bureaucracy_weber', 'capitals', 'care_chains', 'care_ethics_sociology', 'case_study_method', 'caste_system', 'census_sociology', 'censuses', 'chain_migration', 'charismatic_authority', 'chiefdoms', 'child_abuse_sociology', 'child_labor_sociology', 'child_welfare_sociology', 'childhood', 'circular_migration', 'citizen', 'citizens', 'citizenship_studies', 'civic_engagement', 'civic_nationalism', 'civic_norms', 'civil_disobedience_sociology', 'civil_military_relations', 'civil_religion', 'civil_society', 'clan_systems', 'class_conflict', 'class_consciousness', 'class_structure', 'clientelism', 'climate_justice_sociology', 'code_switching', 'cohabitation', 'cohort', 'cohort_analysis', 'cohorts', 'collaborative_consumption', 'collective_action', 'collective_behavior', 'collective_consciousness', 'collective_efficacy', 'collective_violence', 'colonialism', 'colorblind_racism', 'commensality', 'commodification', 'communitas', 'communities', 'community', 'comparative_historical_sociology', 'compositional_effects', 'computational_sociology', 'concentrated_poverty', 'conflict', 'conflict_theory', 'conformity_pressure', 'construction_of_reality', 'consumer_culture', 'consumer_society', 'consumption_sociology', 'content_analysis_sociology', 'contentious_politics', 'contextual_effects', 'conversation_analysis', 'core_periphery', 'corporate_crime', 'corruption_perception', 'counterculture', 'coup_detat_sociology', 'credential_closure', 'credentialism', 'crime_rates', 'crimes', 'criminologist', 'criminology', 'crip_theory', 'crisis_of_legitimacy', 'critical_race_theory', 'critical_theory', 'cross_sectional_studies', 'cultural', 'cultural_capital', 'cultural_capital_bourdieu', 'cultural_reproduction', 'cultural_sociology', 'culture', 'cultures', 'cumulative_advantage', 'customary_law', 'customs', 'death_rates', 'death_studies', 'deaths', 'decolonial_theory', 'democracies', 'democracy', 'democratic_elitism', 'demographer', 'demographic_demography', 'demographic_transition', 'demography', 'dependency_care', 'dependency_ratio', 'dependency_theory', 'descent_groups', 'desegregation', 'deskilling', 'developments', 'deviance', 'deviance_subcultures', 'deviant_behavior', 'diaspora', 'diasporas', 'diffusion_of_innovations_sociology', 'digital_divide', 'digital_inequality', 'digital_sociology', 'diglossia', 'disability_studies_sociology', 'disaster_sociology', 'disciplinary_society', 'discourse', 'discourse_analysis_sociology', 'discourses', 'disenchantment', 'division_of_labor', 'divorce', 'divorce_rates', 'divorces', 'domestic_violence_sociology', 'domestic_workers_sociology', 'domestication_technology', 'downward_mobility', 'dramaturgical_analysis', 'dysfunctions', 'early_adopters_sociology', 'ecological_fallacy', 'ecological_modernization', 'economic_sociology', 'education', 'educational_attainment', 'educations', 'egalitarianism', 'elder_abuse_sociology', 'elder_care_sociology', 'electoral_sociology', 'elite', 'elite_theory', 'elites', 'embeddedness_granovetter', 'embodiment_theory', 'emigration', 'emotion_work', 'emotional_labor', 'emphasized_femininity', 'enculturation', 'endogamy', 'environmental_justice', 'environmental_sociology', 'equilibrium_theory', 'equity_theory_sociology', 'estate_system', 'ethnic', 'ethnic_groups', 'ethnic_identity', 'ethnic_violence', 'ethnicity', 'ethnographer', 'ethnographic', 'ethnography', 'ethnologist', 'ethnology', 'ethnomethodology', 'ethnonationalism', 'event_history_analysis', 'everyday_life_sociology', 'exchange_mobility', 'exchange_theory', 'exogamy', 'expectation_states', 'exponential_random_graph_models', 'extended_family', 'extremism_sociology', 'face_work', 'false_consciousness', 'family_context', 'family_sociology', 'feeling_rules', 'feminist_theory', 'fertility', 'fertility_rates', 'fetishism_of_commodities', 'feudal_society', 'field_notes', 'field_theory_bourdieu', 'fieldwork', 'fieldwork_ethnography', 'fiscal_sociology', 'focus_groups_sociology', 'folk_culture', 'folkways', 'foodways', 'forced_labor_sociology', 'forced_migration', 'formal_control', 'formal_social_control', 'foster_care_sociology', 'framing_processes', 'frankfurt_school', 'friendship_networks', 'functionalism_sociology', 'fundamentalism', 'funeral_practices', 'game_theory_sociology', 'garfinkel_ethnomethodology', 'garment_workers_sociology', 'geertz_thick_description', 'gender', 'gender_inequality', 'gender_roles', 'genders', 'generalized_reciprocity', 'generalized_reciprocity_norms', 'generalized_trust', 'generation_x', 'generation_z', 'generational_cohorts', 'genocide_studies_sociology', 'gentrification', 'giddens_structuration', 'gift_exchange', 'gig_economy_sociology', 'gig_platforms', 'gini_coefficient', 'global_care_chains', 'globalisation', 'globalization', 'glocalization', 'goffman_total_institutions', 'governmentality_foucault', 'grounded_theory', 'group_cohesion', 'group_dynamics', 'groupthink_sociology', 'habermas_communicative_action', 'habits', 'habitus', 'happiness_studies', 'hate_crimes_sociology', 'health', 'health_inequalities', 'hegemonic_masculinity', 'hegemony_gramsci', 'heteronormativity', 'heterophily', 'hidden_curriculum', 'high_culture', 'historical_sociology', 'hochschild_emotion', 'homelessness', 'homophily', 'horizontal_mobility', 'horticultural_society', 'hospice_sociology', 'hospital', 'hospitals', 'household', 'household_economy', 'households', 'housing', 'housing_sociology', 'housings', 'human_development_index', 'human_rights_sociology', 'human_trafficking_sociology', 'hunter_gatherer', 'ideology_critique', 'illness_behavior_sociology', 'imagined_communities', 'immigration_studies', 'imperialism_sociology', 'impression_management', 'in_groups', 'income_inequality', 'indigenous_studies_sociology', 'industrial_society', 'inequalities', 'inequality', 'inequality_studies', 'informal_control', 'informal_economy', 'informal_institutions_sociology', 'informal_settlements', 'informal_social_control', 'information_society', 'institution', 'institutional_isomorphism', 'institutional_racism', 'institutional_theory', 'institutionalization_sociology', 'institutions', 'interdependency_sociology', 'interest_groups_sociology', 'intergenerational_mobility', 'intersectionality', 'interview', 'interview_studies', 'interviews', 'intimate_partner_violence', 'intragenerational_mobility', 'iron_cage', 'kinship', 'kinship_systems', 'kula_ring', 'labeling_theory', 'labor', 'labor_sociology', 'labour', 'laggards_adoption', 'language_ideologies', 'language_sociology', 'languages', 'latent_functions', 'law', 'laws', 'lebenswelt', 'legal_pluralism', 'legal_rational_authority', 'legitimation', 'leisure_studies', 'life_course', 'life_course_theory', 'life_expectancy', 'life_satisfaction_sociology', 'lifeworld', 'liminality', 'linguistic_capital', 'linking_capital', 'lobbying_sociology', 'log_linear_models_sociology', 'loneliness_studies', 'long_term_care_sociology', 'longitudinal_studies', 'low_culture', 'macrosociology', 'mad_studies', 'manifest_functions', 'markets_sociology', 'marriage', 'marriage_alliance', 'marriage_patterns', 'marriages', 'marxist_sociology', 'mass_culture', 'mass_incarceration', 'mass_media_effects', 'mass_society', 'master_status', 'matriarchy', 'matrilineal', 'matthew_effect_sociology', 'means_testing', 'mechanical_solidarity', 'media_sociology', 'medical_sociology', 'megacities', 'meritocracy_sociology', 'meso_level_analysis', 'metabolic_rift', 'methodological_holism', 'methodological_individualism', 'microsociology', 'middle_class', 'midwifery_sociology', 'migration_networks', 'migration_studies', 'migrations', 'military_sociology', 'millennials', 'mobilities', 'mobility', 'mobility_tables', 'modern', 'modern_slavery_sociology', 'modernity', 'modernization', 'modernization_theory', 'money_sociology', 'monogamy', 'mores', 'mortality', 'mortality_rates', 'movement', 'movements', 'multiculturalism', 'multilevel_analysis_sociology', 'music_sociology', 'nation', 'nation_state', 'national_identity', 'nationalism', 'nations', 'native_studies_sociology', 'neighborhood', 'neighborhood_context', 'neighborhood_effects', 'neighborhoods', 'neo_marxism', 'neopatrimonialism', 'network_society', 'networks', 'new_institutionalism', 'nonviolent_resistance', 'norm_enforcement', 'norms', 'nuclear_family', 'obedience_authority', 'occupation', 'occupational_closure', 'occupational_prestige', 'occupations', 'oligarchy_iron_law', 'opportunity_structures', 'organic_solidarity', 'organisation', 'organisations', 'organization', 'organizational_fields', 'organizational_sociology', 'organizations', 'organized_crime', 'orientalism_said', 'orphanhood_sociology', 'out_groups', 'palliative_care_sociology', 'panel_studies', 'panopticon', 'paradigm_shifts', 'participant_observation', 'party_systems_sociology', 'pastoral_society', 'patriarchy', 'patrilineal', 'patronage_networks', 'peace', 'peaces', 'peasantry', 'peer_effects_sociology', 'peer_groups', 'peer_pressure_sociology', 'penology', 'phenomenological_sociology', 'platform_sociology', 'police', 'policies', 'policing', 'policing_sociology', 'political', 'political_opportunity', 'political_participation', 'political_sociology', 'politics', 'polyandry', 'polygamy', 'popular_culture', 'population_decline', 'population_growth', 'population_pyramid', 'population_studies', 'populations', 'postcolonial_theory', 'postindustrial_society', 'postmodern', 'potlatch', 'poverty', 'poverty_line', 'poverty_studies', 'power_elite_mills', 'power_relations', 'practice_theory', 'practices', 'precarious_work', 'presentation_of_self', 'primary_groups', 'primary_socialization', 'prison', 'prison_sociology', 'prisons', 'private_sphere', 'profession', 'professionalization', 'professions', 'proletariat', 'protest', 'protest_cycles', 'protest_movements', 'protests', 'public_sphere', 'push_pull_factors', 'qualitative_research_sociology', 'quality_of_life_studies', 'quantitative_sociology', 'queer_theory', 'questionnaire_surveys', 'race_relations', 'racial_identity', 'racial_inequality', 'radicalization_sociology', 'rational_choice_theory_sociology', 'rationalization_weber', 'reading_publics', 'recidivism', 'reciprocity', 'redlining', 'reference_group_theory', 'reference_groups', 'reform', 'reforms', 'refugee_studies', 'reification', 'relative_deprivation', 'relative_poverty', 'religion', 'religions', 'religious_affiliation', 'religious_practice', 'remittances_sociology', 'repertoire_of_contention', 'reproductive_sociology', 'residential_segregation', 'reskilling', 'resocialization', 'resource_mobilization', 'restorative_justice_sociology', 'return_migration', 'revolution', 'revolution_studies', 'revolution_theory', 'revolutions', 'rising_expectations', 'risk_perception_sociology', 'risk_society', 'rites_of_passage', 'ritual', 'ritual_theory', 'rituals', 'role', 'role_conflict', 'role_exit', 'role_set', 'role_strain', 'roles', 'rural', 'rural_sociology', 'rural_urban_divide', 'sacred_profane', 'school', 'school_context', 'school_segregation', 'schools', 'schutz_phenomenology', 'scientific_community', 'secondary_data_analysis', 'secondary_groups', 'secondary_socialization', 'secularization', 'secularization_theory', 'segregation', 'semiperiphery', 'sequence_analysis_sociology', 'ses_index', 'settler_colonialism', 'sexual_violence_sociology', 'shamanism', 'sharing_economy_sociology', 'sick_role_parsons', 'slavery_studies', 'slums', 'small_world_networks', 'social', 'social_action', 'social_assistance', 'social_capital', 'social_class', 'social_classes', 'social_cohesion', 'social_constructionism', 'social_control', 'social_determinants_of_health', 'social_disorganization', 'social_disorganization_theory', 'social_exchange_theory', 'social_facts', 'social_indicators', 'social_influence', 'social_institution', 'social_institutions', 'social_insurance', 'social_interaction', 'social_isolation_sociology', 'social_mobility', 'social_movement_theory', 'social_movements', 'social_movements_outcomes', 'social_network_analysis', 'social_network_methods', 'social_networks', 'social_norms', 'social_order', 'social_origin', 'social_policy', 'social_pressure', 'social_progress_index', 'social_reproduction', 'social_roles', 'social_sanctions', 'social_security_sociology', 'social_statistics_sociology', 'social_status', 'social_stratification', 'social_structure', 'social_structures', 'social_support_networks', 'social_theory', 'social_trust', 'social_welfare', 'socialization_agents', 'societies', 'society', 'socioeconomic_status', 'sociolinguistics', 'sociological', 'sociologically', 'sociologist', 'sociologists', 'sociology', 'sociology_of_aging', 'sociology_of_algorithms', 'sociology_of_art', 'sociology_of_birth', 'sociology_of_body', 'sociology_of_care', 'sociology_of_childhood', 'sociology_of_corruption', 'sociology_of_culture', 'sociology_of_death', 'sociology_of_democracy', 'sociology_of_disability', 'sociology_of_education', 'sociology_of_elites', 'sociology_of_emotions', 'sociology_of_food', 'sociology_of_friendship', 'sociology_of_gender', 'sociology_of_health', 'sociology_of_housing', 'sociology_of_innovation', 'sociology_of_knowledge', 'sociology_of_language', 'sociology_of_law', 'sociology_of_leisure', 'sociology_of_literature', 'sociology_of_media', 'sociology_of_migration', 'sociology_of_money', 'sociology_of_music', 'sociology_of_organizations', 'sociology_of_professions', 'sociology_of_punishment', 'sociology_of_race', 'sociology_of_religion', 'sociology_of_risk', 'sociology_of_science', 'sociology_of_sexuality', 'sociology_of_sport', 'sociology_of_technology', 'sociology_of_violence', 'sociology_of_work', 'speech_community', 'sport_sociology', 'state_capacity', 'state_formation', 'statelessness', 'status_attainment', 'status_characteristics_theory', 'status_crystallization', 'status_inconsistency', 'status_set', 'step_migration', 'stigma', 'stigmatization', 'stochastic_actor_oriented_models', 'street_crime', 'strong_ties', 'structural_functionalism', 'structural_holes', 'structural_mobility', 'structuration_theory', 'subaltern_studies', 'subcultures', 'subjective_wellbeing_sociology', 'suburbanization', 'surveillance_studies', 'survey_methodology_sociology', 'surveys', 'survival_analysis_sociology', 'sweatshops', 'symbolic_capital', 'symbolic_interactionism', 'systemic_racism', 'systems_theory_luhmann', 'taboos', 'tax_sociology', 'terrorism_studies_sociology', 'thick_description', 'total_institutions', 'totemism', 'tourism_sociology', 'tracking_education', 'tradition', 'traditional', 'traditional_authority', 'traditions', 'transnational_families', 'transnationalism', 'treadmill_of_production', 'tribal_societies', 'trust_radius', 'underclass', 'universal_basic_income', 'unpaid_care_work', 'upper_class', 'upward_mobility', 'urban', 'urban_sociology', 'urban_sprawl', 'urbanization', 'victimology', 'violence', 'violences', 'voluntary_associations', 'voting_behavior', 'war', 'war_sociology', 'wars', 'weak_tie_strength', 'weak_ties', 'wealth_inequality', 'welfare', 'welfare_regimes', 'welfare_state', 'white_collar_crime', 'whiteness_studies', 'widowhood_sociology', 'workfare_conditionality', 'working_class', 'working_poor', 'world_systems_theory', 'youth', 'youth_culture', 'youth_subcultures']
QUOTED_ZERO = ['"sociology"', '"anthropology"', '"ethnography"', '"demography"', '"kinship"', '"socialization"']
WORD_TOTALS = {'age': 12, 'authority': 3, 'birth': 5, 'capital': 1, 'census': 33, 'change': 28, 'class': 30, 'custom': 67, 'death': 8, 'family': 40, 'field': 187, 'generation': 51, 'group': 109, 'identity': 96, 'language': 8, 'migration': 9, 'network': 1, 'norm': 1, 'policy': 5, 'population': 7, 'power': 7, 'race': 16, 'rights': 40, 'sample': 12, 'state': 591, 'status': 96, 'structure': 55, 'trust': 6, 'values': 128, 'work': 96}
SELF = "scripts/ocaml_sociology_library_surface_audit.py"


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
check("absent sociology-library names nowhere in tracked .ml",
      not zero_hits, str(zero_hits))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent sociology-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    check("word total %s exactly as censused" % word,
          tokens[word] == expected,
          "%d != %d" % (tokens[word], expected))
paths = sorted(
    p for p in tracked
    if re.search(r"sociology|sociologist|anthropology|ethnography|demography|kinship", p.lower())
    and p not in (SELF,
        "scripts/ocaml_anthropology_library_surface_audit.py",
        "scripts/ocaml_demography_library_surface_audit.py"))
check("no tracked sociology-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
