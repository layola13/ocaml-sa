#!/usr/bin/env python3
"""Audit: the OCaml psychology library surface.

No earlier audit pinned the established psychology
library surface (found 2026-12-29): cognitive and
experimental psychology, learning and conditioning,
memory and attention, perception and psychophysics,
developmental and social psychology, personality and
psychometrics, clinical and abnormal psychology,
health, organizational, forensic, educational and
positive psychology are how psychology software is
written, and a user project written against one of
them has no step here; the healthcare audit pins
medical care, the education audit pins education,
the human-resources audit pins recruitment and the
natural-language audit pins language, none pins the
mind and behavior themselves. Census: all 443 tracked
.ml name none of the 711 psychology words below, quoted
or bare; the ambiguous words appear only exactly as
censused -- behavior/behaviour/learning/memory/sleep/
stress and identity/status/values/category/decision/
language/power/reasoning/response/trust/validity/norm/
chunking only compiler, build and vendored senses --
and no tracked psychology-token path exists besides
this audit. The surface here is the vendored stdlib
core plus the SA extern host contract; psychology
tooling is the host side of the contract, deliberately.
That shape should change only deliberately, not drift
in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent psychology-library names appear nowhere in
  any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked psychology-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_psychology_library_surface_audit.py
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
ZERO_WORDS = ['abnormal_psychology', 'absolute_threshold', 'acceptance_commitment_therapy', 'achievement_test', 'acquiescence_bias', 'acute_stress', 'addiction', 'addiction_psychology', 'adherence', 'adherence_medication', 'adjustment_disorder', 'adverse_impact', 'advertising_psychology', 'affect', 'affect_valence', 'affective_priming', 'affective_science', 'aggression', 'aggression_psychology', 'agnosia', 'agoraphobia', 'agoraphobic', 'agreeableness', 'allostatic_load', 'altered_consciousness', 'altruism_prosocial', 'alzheimer_cognition', 'amnesia', 'amygdala_response', 'anchoring_bias', 'androgyny_scale', 'animal_cognition', 'anorexia_nervosa', 'antecedent_behavior_consequence', 'anterograde_amnesia', 'antidepressant', 'antipsychotic', 'antisaccade_task', 'antisocial_personality', 'anxiety', 'anxiety_disorder', 'anxiolytic', 'anxious_attachment', 'aphasia', 'applied_behavior_analysis', 'apraxia', 'aptitude', 'aptitude_test', 'arousal', 'arousal_level', 'art_therapy', 'asch_conformity', 'asperger_syndrome', 'assertiveness_training', 'assessment_center', 'attachment', 'attachment_theory', 'attention', 'attention_deficit', 'attention_restoration_theory', 'attention_span', 'attitude', 'attitude_change', 'attribution_style', 'auditory_perception', 'authoritarian_personality', 'autism_spectrum', 'automation_complacency', 'availability_heuristic', 'aversion_therapy', 'avoidance_behavior', 'avoidant_attachment', 'avoidant_personality', 'babbling_stage', 'basic_emotions', 'behavior_modification', 'behavioral_observation', 'behaviorism', 'behaviorist', 'behaviourism', 'behaviourist', 'between_subjects', 'bias', 'big_five', 'binding_problem', 'binge_eating', 'biodata_inventory', 'biofeedback_training', 'biopsychosocial_model', 'bipolar_disorder', 'body_image_distortion', 'borderline_personality', 'bottom_up_processing', 'bounded_rationality', 'brain_computer_psych', 'brain_lateralization', 'brand_attitude', 'broca_area', 'bulimia_nervosa', 'burnout', 'burnout_syndrome', 'bystander_effect', 'caregiver_burden', 'categorization_prototype', 'catharsis_hypothesis', 'causal_reasoning', 'cbt_therapy', 'change_blindness', 'character_strengths', 'circadian_rhythm', 'circumplex_model', 'classical_conditioning', 'classical_test_theory', 'claustrophobia', 'client_centered_therapy', 'climate', 'clinical_psychology', 'cognition', 'cognitive', 'cognitive_behavioral_therapy', 'cognitive_bias', 'cognitive_development', 'cognitive_dissonance', 'cognitive_load', 'cognitive_map', 'cognitive_neuroscience', 'cognitive_remediation', 'cognitive_screening', 'cognitivism', 'collectivism_individualism', 'color_perception', 'commitment', 'companionate_love', 'comparative_psychology', 'competency_evaluation', 'compliance_psych', 'complicated_grief', 'compulsion_ritual', 'concept', 'concept_formation', 'conditioned_response', 'conditioned_stimulus', 'conditioning', 'confirmation_bias', 'confirmatory_factor', 'conformity', 'confounding_variable', 'conjunction_search', 'conscientiousness', 'consciousness', 'conservation_task', 'construct_validity', 'consumer_psychology', 'content_validity', 'contingency_management', 'conventional_morality', 'conversion_disorder', 'coping', 'coping_strategy', 'corsi_block', 'cortisol_response', 'counseling_psychology', 'counterbalancing', 'counterfactual_thinking', 'couples_therapy', 'craving', 'craving_response', 'criminal_profiling', 'crisis_intervention', 'criterion_referenced', 'criterion_validity', 'critical_period_language', 'cronbach_alpha', 'crystallized_intelligence', 'crystallized_wisdom', 'cue_reactivity', 'cultural_psychology', 'cultural_syndrome', 'culture', 'decision_making', 'declarative_memory', 'deindividuation', 'delirium_assessment', 'demand_characteristics', 'dementia_assessment', 'dependent_personality', 'dependent_variable', 'depersonalization', 'depression', 'depressive', 'depth_perception', 'derealization', 'developmental_psychology', 'diagnostic_criteria', 'dialectical_behavior_therapy', 'difference_threshold', 'differential_item_functioning', 'diffusion_of_responsibility', 'digit_span', 'dispositional', 'dissociative_amnesia', 'dissociative_identity', 'divided_attention', 'door_in_the_face', 'dopamine_pathway', 'double_barreled_question', 'double_blind', 'downward_comparison', 'dream', 'dream_analysis', 'dsm_criteria', 'dual_task_paradigm', 'duration_estimation', 'dyslexia_assessment', 'eating_disorder', 'ebbinghaus', 'educational_psychology', 'einstellung_effect', 'ekman', 'elaboration_likelihood_model', 'elimination_disorder', 'emotion', 'emotion_focused_coping', 'emotion_regulation', 'emotional_intelligence', 'emotional_quotient', 'empathy', 'empathy_compassion', 'encopresis', 'enuresis', 'environmental_psychology', 'episodic_future_thinking', 'episodic_memory', 'ergonomics_psych', 'eriksen_flanker', 'erikson_stages', 'evolutionary_psychology', 'exemplar_theory', 'existential_therapy', 'expected_utility', 'experimental_psychology', 'experimenter_bias', 'explanatory_style', 'explicit_memory', 'exploratory_factor', 'exposure_therapy', 'extinction', 'extinction_burst', 'extraversion', 'extreme_responding', 'extrinsic_motivation', 'eyewitness_testimony', 'face_recognition', 'facial_expression', 'factitious_disorder', 'factor_analysis_psych', 'false_belief_task', 'false_confession', 'false_memory', 'family_therapy', 'feature_detection', 'feature_integration_theory', 'fechner_law', 'feeling_of_knowing', 'fight_or_flight', 'figure_ground', 'flanker_task', 'flooding_therapy', 'flow_state', 'fluid_intelligence', 'foot_in_the_door', 'forensic_psychology', 'forgetting_curve', 'framing_effect', 'frustration_aggression', 'functional_behavior_assessment', 'functional_fixedness', 'fundamental_attribution_error', 'fusiform_face_area', 'garden_path_sentence', 'gate_control_theory', 'gender_identity_psych', 'gender_roles', 'general_adaptation_syndrome', 'generalized_anxiety', 'generativity', 'geropsychology', 'gestalt', 'gestalt_psychology', 'gestalt_therapy', 'gifted_education', 'gist_extraction', 'go_no_go', 'goal_setting_psych', 'gratitude_intervention', 'grief', 'grief_bereavement', 'group_polarization', 'group_therapy', 'groupthink', 'guilt_shame', 'guttman_scale', 'harm_reduction', 'hawthorne_effect', 'health_psychology', 'hemispheric_specialization', 'heuristics_biases', 'hierarchy_of_needs', 'hippocampal_formation', 'histrionic_personality', 'holophrastic_stage', 'hope_theory', 'human_factors_psych', 'humanistic_psychology', 'hyperactivity_disorder', 'hypnosis', 'hypnosis_state', 'hypnotic_suggestion', 'identity_crisis', 'identity_formation', 'illness_behavior', 'illusion_of_transparency', 'imagery_rehearsal', 'imagination_inflation', 'implicit_association_test', 'implicit_bias', 'implicit_memory', 'inattentional_blindness', 'inclusive_fitness', 'incremental_validity', 'independent_variable', 'industrial_psychology', 'infant_directed_speech', 'influence', 'inhibition_control', 'insanity_defense', 'insight_learning', 'insight_problem', 'intellectual_disability', 'intelligence', 'intelligence_quotient', 'inter_rater_reliability', 'interrogative_suggestibility', 'intrinsic_motivation', 'introversion', 'iq_test', 'item_response_theory', 'item_wording', 'job_satisfaction', 'judgment', 'judgment_of_learning', 'judgment_of_recency', 'just_noticeable_difference', 'kirkpatrick_model', 'kohlberg_stages', 'language_acquisition', 'latent_learning', 'latent_trait', 'leadership', 'leadership_style', 'leading_question', 'learned_helplessness', 'learning_disability', 'lexical_access', 'lexical_decision', 'life_satisfaction', 'likert_anchor', 'likert_scale', 'limbic_system', 'lineup_identification', 'locus_of_control', 'logotherapy', 'long_term_memory', 'loss_aversion', 'lowball_technique', 'lucid_dreaming', 'major_depression', 'malingering_detection', 'manipulation_check', 'masked_priming', 'maslow_hierarchy', 'mate_selection', 'meaning_making', 'measurement_error', 'meditation', 'meditation_mindfulness', 'memory_consolidation', 'memory_encoding', 'memory_retrieval', 'memory_span', 'mental_imagery', 'mental_map', 'mental_representation', 'mental_rotation', 'mental_set', 'mental_simulation', 'mental_skills_training', 'metacognition', 'metamemory', 'microexpression', 'midlife_crisis', 'midpoint_responding', 'mild_cognitive_impairment', 'milgram_experiment', 'mini_mental_state', 'minnesota_multiphasic', 'mirror_self_recognition', 'misinformation_effect', 'mixing_cost', 'mmpi_inventory', 'mood', 'mood_stabilizer', 'moral', 'moral_development', 'moral_emotions', 'motherese', 'motion_perception', 'motivated_reasoning', 'motivation', 'motivational_interviewing', 'multiple_intelligences', 'n_back_task', 'narcissistic_personality', 'needs_assessment_psych', 'negative_priming', 'negative_reinforcement', 'neurocognitive', 'neurodevelopmental', 'neurofeedback', 'neuropsychological_testing', 'neuropsychology', 'neurosis', 'neurotic', 'neuroticism', 'neurotransmitter_serotonin', 'nocebo_effect', 'norm_referenced', 'norms', 'nrem_sleep', 'obedience', 'object_permanence', 'object_permanence_animal', 'object_recognition', 'observational_learning', 'obsession_intrusive', 'obsessive_compulsive', 'openness', 'operant_conditioning', 'operation_span', 'operational_definition', 'optimism_bias', 'order_effects', 'organizational_commitment', 'organizational_psychology', 'overregularization', 'pain_perception', 'panic_attack', 'panic_disorder', 'panic_symptoms', 'parent_training', 'parental_investment', 'passionate_love', 'pattern_recognition', 'pavlovian', 'peak_experience', 'perception', 'perceptual', 'perceptual_constancy', 'perceptual_set', 'performance_anxiety', 'personality', 'personality_disorder', 'personality_inventory', 'personality_trait', 'personality_traits', 'perspective_taking', 'persuasion', 'persuasion_central_route', 'pessimism_style', 'phantom_limb', 'phobia', 'phobias', 'phoneme_restoration', 'piagetian', 'place_attachment', 'placebo', 'placebo_analgesia', 'placebo_effect', 'play_therapy', 'political_psychology', 'pop_out_effect', 'positive_psychology', 'positive_reinforcement', 'post_traumatic_stress', 'postconventional', 'preconventional', 'prefrontal_cortex', 'prejudice', 'prejudice_discrimination', 'primacy_effect', 'priming', 'priming_effect', 'problem_focused_coping', 'problem_solving', 'procedural_memory', 'projective_test', 'prosopagnosia', 'prospect_theory', 'prototype', 'prototype_theory', 'psychiatrist', 'psychiatry', 'psychoactive_substance', 'psychoanalysis', 'psychoanalytic', 'psycholinguistics', 'psychological', 'psychological_assessment', 'psychological_refractory_period', 'psychologist', 'psychologists', 'psychology', 'psychology_of_aging', 'psychometric', 'psychometrics', 'psychopathology', 'psychopharmacology', 'psychophysics', 'psychosis', 'psychosocial_development', 'psychotherapist', 'psychotherapy', 'psychotic', 'ptsd', 'punishment', 'purchase_intention_psych', 'questionnaire_design', 'questionnaire_validity', 'random_assignment', 'rasch_model', 'raven_matrices', 'reading_span', 'reality_monitoring', 'rebound_effect', 'recency_effect', 'reciprocal_altruism', 'recovery_capital', 'reference_group', 'rehearsal', 'reinforcement', 'reinforcement_schedule', 'relapse_prevention', 'relapse_signature', 'relaxation_training', 'reliability', 'reliability_coefficient', 'rem_sleep', 'repeated_measures', 'repetition_priming', 'representativeness_heuristic', 'resilience', 'resilience_factor', 'response_bias', 'restorative_environment', 'retrograde_amnesia', 'rogerian', 'roles', 'romantic_attachment', 'rorschach_test', 'safety_behavior', 'safety_planning', 'satisfaction', 'satisficing', 'satisficing_survey', 'scaffolding_learning', 'scene_perception', 'schema', 'schizoid_personality', 'schizophrenia', 'schizophrenic', 'secure_attachment', 'selection_psychology', 'selective_attention', 'selective_mutism', 'self_actualization', 'self_concept', 'self_determination_theory', 'self_efficacy', 'self_esteem', 'self_harm_behavior', 'self_schema', 'self_serving_bias', 'semantic_differential', 'semantic_memory', 'semantic_priming', 'sensation_threshold', 'sensory_deprivation', 'sensory_memory', 'separation_anxiety', 'serial_position_effect', 'sexual_orientation_psych', 'shaping', 'shaping_chaining', 'short_term_memory', 'sick_role', 'signal_detection_theory', 'signal_detection_vigilance', 'simon_task', 'situation_awareness', 'situational_attribution', 'skinner_box', 'sleep_deprivation', 'sleep_psychology', 'sleep_stage', 'social_anxiety', 'social_comparison', 'social_desirability_bias', 'social_facilitation', 'social_learning', 'social_learning_aggression', 'social_loafing', 'social_psychology', 'social_skills_training', 'socioemotional_selectivity', 'somatic_symptom', 'source_monitoring', 'spatial_cognition', 'specific_phobia', 'speech', 'split_brain', 'sport_psychology', 'spotlight_effect', 'ssri_medication', 'standard_error_of_measurement', 'stanford_binet', 'stereotype', 'stereotype_threat', 'sternberg', 'stimulus', 'stimulus_response', 'stop_signal', 'stress_response', 'stroop_effect', 'stroop_task', 'structured_interview', 'subjective_wellbeing', 'subliminal_perception', 'subliminal_priming', 'substance_dependence', 'suggestibility', 'suicide_risk', 'sundowning', 'survey_psychology', 'sustained_attention', 'switch_cost', 'syntactic_parsing', 'system_justification', 'systematic_desensitization', 'task_switching', 'team_dynamics', 'telegraphic_speech', 'temperament', 'template_matching', 'temporal_order', 'test_retest_reliability', 'thematic_apperception_test', 'theory_of_mind', 'thought_suppression', 'thurstone_scale', 'tic_disorder', 'tightness_looseness', 'time_perception', 'tip_of_the_tongue', 'token_economy', 'tolerance', 'tolerance_withdrawal', 'top_down_processing', 'tourette_syndrome', 'training_evaluation', 'trait', 'transactional_leadership', 'transfer_of_training', 'transformational_leadership', 'trauma', 'trauma_response', 'triangular_theory_of_love', 'true_score', 'unconditional_positive_regard', 'unconditioned_stimulus', 'universal_grammar', 'upward_comparison', 'usability_psych', 'valence', 'validity_coefficient', 'viewpoint_invariance', 'vigilance_decrement', 'virtual_reality_exposure', 'visual_perception', 'visual_search', 'vygotskian', 'wayfinding_psych', 'weber_law', 'wechsler_scale', 'wernicke_area', 'withdrawal', 'within_subjects', 'word_superiority_effect', 'work_sample_test', 'working_memory', 'workload_assessment', 'zone_of_proximal_development']
QUOTED_ZERO = ['"psychology"', '"cognition"', '"psychotherapy"', '"psychometrics"', '"behaviorism"', '"psychoanalysis"']
WORD_TOTALS = {'behavior': 1, 'behaviour': 13, 'category': 6, 'chunking': 4, 'decision': 11, 'identity': 96, 'language': 8, 'learning': 2, 'memory': 30, 'norm': 1, 'power': 7, 'reasoning': 3, 'response': 2, 'sleep': 16, 'status': 96, 'stress': 1, 'trust': 6, 'validity': 2, 'values': 128}
SELF = "scripts/ocaml_psychology_library_surface_audit.py"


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
check("absent psychology-library names nowhere in tracked .ml",
      not zero_hits, str(zero_hits))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent psychology-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    check("word total %s exactly as censused" % word,
          tokens[word] == expected,
          "%d != %d" % (tokens[word], expected))
paths = sorted(
    p for p in tracked
    if re.search(r"psychology|psychometric|cognitive|behaviorism|psychoanalysis|psychotherapy", p.lower())
    and p != SELF)
check("no tracked psychology-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
