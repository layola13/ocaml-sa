#!/usr/bin/env python3
"""Audit: the OCaml veterinary/pet-care library surface.

No earlier audit pinned the established veterinary and
pet-care library surface (found 2026-12-29): companion
animal clinics, shelters, grooming/boarding, working
dogs and pet nutrition are how veterinary software is
written, and a user project written against one of them
has no step here; the agriculture audit pins the farm
surface (livestock/cattle/animal/horse single words
there, avoided here), the healthcare audit pins the
human-medicine surface (clinic/clinical there, avoided
here), the fisheries_aquaculture audit pins the
aquatic surface and the biology_genomics audit pins
the biology surface, none pins the veterinary/pet-care
surface. Census: all 443 tracked .ml name none of the
370 veterinary/pet-care words below (veterinary/
veterinarian/vet_clinic/animal_hospital/pet_care/
companion_animal/puppy/kitten/canine/feline/equine/
bovine/porcine/rabbit/hamster/ferret/parrot/kennel/
cattery/boarding/grooming/pet_sitter/dog_walker/
leash/muzzle/litter_box/spay/neuter/microchip/rabies/
distemper/parvovirus/heartworm/flea/deworming/
dermatitis/otitis/gingivitis/periodontal/anesthesia/
sedation/euthanasia/necropsy/biopsy/radiograph/
cruciate/hip_dysplasia/pyometra/dystocia/whelping/
foaling/calving/foal/calf/lamb/piglet/alpaca/llama/
donkey/pony/stallion/mare/gelding/bull/heifer/
sow/boar/ewe/ram/hoof_trimming/farrier/horseshoe/
saddle/bridle/wellness_exam/vaccination_record/
bloodwork/urinalysis/fecal_exam/heart_murmur/
echocardiogram/oxygen_therapy/fluid_therapy/
iv_catheter/wound_care/bandaging/splint/
weight_management/body_condition_score/senior_pet/
hospice_pet/pain_management/separation_anxiety/
breed_standard/pedigree/kennel_club/dog_show/
show_jumping/dressage/rodeo/sled_dog/mushing/
search_rescue_dog/detection_dog/herding_dog/
guard_dog/police_dog/wildlife_rehabilitation/
radio_collar/gps_collar/registry_pet/lost_pet/
pet_insurance/pet_license/rabies_tag/
health_certificate/animal_transport/horse_trailer/
pet_carrier/travel_crate/positive_reinforcement/
shock_collar/retractable_leash/treat_pouch/poop_bag/
automatic_feeder/water_fountain/pet_camera/
gps_tracker/pet_door/underground_fence/puzzle_feeder/
snuffle_mat/slow_feeder/heat_lamp/uvb_light/
basking_spot/dental_chew/rawhide/kibble/wet_food/
raw_diet/prescription_diet/renal_diet/puppy_food/
kitten_food/food_allergy/allergy_testing etc.),
quoted or bare; the ambiguous words appear only
exactly as censused -- dog/cat only example strings
and String.cat concatenation, harness only the test
harness, fetch only the cache fetch, treat only the
verb, kid/doe/buck/bone only generated and vendored
names, stable only the adjective, rescue only a
comment verb, weight only subtree/function weight,
tracking only vendored comments, door/gate/node only
compiler doors, size gates and AST nodes,
behavior/pain only comments, colon only vendored
sense -- and no tracked veterinary-token path exists
besides this audit. The surface here is the vendored
stdlib core plus the SA extern host contract;
veterinary tooling is the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent veterinary-library names appear nowhere in
  any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked veterinary-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_veterinary_pet_care_library_surface_audit.py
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

ZERO_WORDS = ['veterinary', 'veterinarian', 'vet_clinic', 'animal_hospital', 'pet_care', 'petcare', 'companion_animal', 'puppy', 'kitten', 'canine', 'feline', 'equine', 'bovine', 'porcine', 'ovine', 'caprine', 'avian', 'reptile', 'amphibian', 'rabbit', 'hamster', 'guinea_pig', 'ferret', 'gerbil', 'chinchilla', 'hedgehog', 'parrot', 'budgerigar', 'canary', 'goldfish', 'terrarium', 'vivarium', 'kennel', 'cattery', 'boarding', 'doggy_daycare', 'grooming', 'groomer', 'pet_sitter', 'pet_sitting', 'dog_walker', 'dog_walking', 'leash', 'muzzle', 'litter_box', 'cat_tree', 'scratching_post', 'chew_toy', 'ball_launcher', 'clicker_training', 'obedience', 'agility_course', 'flyball', 'dock_diving', 'herding_trial', 'lure_coursing', 'scent_work', 'therapy_dog', 'service_dog', 'guide_dog', 'hearing_dog', 'seizure_alert', 'emotional_support_animal', 'foster_home', 'spay', 'neuter', 'castration', 'ovariohysterectomy', 'microchip', 'microchipping', 'rabies', 'distemper', 'parvovirus', 'leptospirosis', 'bordetella', 'kennel_cough', 'feline_leukemia', 'panleukopenia', 'heartworm', 'flea', 'tick_prevention', 'deworming', 'anthelmintic', 'ectoparasite', 'endoparasite', 'mange', 'ringworm', 'dermatitis', 'otitis', 'conjunctivitis', 'gingivitis', 'periodontal', 'dental_scaling', 'tartar', 'anesthesia', 'anaesthesia', 'sedation', 'analgesia', 'euthanasia', 'cremation', 'necropsy', 'biopsy', 'cytology', 'histopathology', 'radiograph', 'endoscopy', 'arthroscopy', 'laparoscopy', 'cruciate', 'luxating_patella', 'hip_dysplasia', 'elbow_dysplasia', 'intervertebral_disc', 'diabetes_mellitus', 'hyperthyroidism', 'hypothyroidism', 'renal_failure', 'hepatic_lipidosis', 'pancreatitis', 'gastritis', 'enteritis', 'colitis', 'megacolon', 'urinary_obstruction', 'cystitis', 'urolithiasis', 'pyometra', 'mastitis', 'dystocia', 'whelping', 'queening', 'foaling', 'calving', 'lambing', 'kidding', 'farrowing', 'brooding', 'pullet', 'hen', 'rooster', 'duckling', 'gosling', 'foal', 'calf', 'lamb', 'piglet', 'alpaca', 'donkey', 'mule', 'pony', 'stallion', 'mare', 'gelding', 'bull', 'heifer', 'steer', 'sow', 'boar', 'gilt', 'ewe', 'ram', 'nanny', 'billy', 'feedlot', 'hoof_trimming', 'farrier', 'horseshoe', 'saddle', 'bridle', 'stirrup', 'girth', 'biosecurity', 'isolation_ward', 'wellness_exam', 'vaccination_record', 'vaccine_booster', 'titer_test', 'bloodwork', 'urinalysis', 'fecal_exam', 'fecal_flotation', 'skin_scraping', 'ear_swab', 'eye_exam', 'schirmer', 'tonometry', 'heart_murmur', 'echocardiogram', 'pulse_oximetry', 'capnography', 'oxygen_therapy', 'fluid_therapy', 'iv_catheter', 'urinary_catheter', 'feeding_tube', 'esophagostomy', 'nasogastric_tube', 'wound_care', 'bandaging', 'splint', 'hydrotherapy', 'laser_therapy', 'acupuncture_vet', 'chiropractic_vet', 'weight_management', 'obesity_pet', 'body_condition_score', 'senior_pet', 'geriatric_pet', 'hospice_pet', 'palliative_care', 'pain_management', 'pain_score', 'behavior_consult', 'separation_anxiety', 'noise_phobia', 'aggression_dog', 'resource_guarding', 'litter_box_aversion', 'barking_control', 'house_training', 'crate_training', 'socialization_puppy', 'temperament_test', 'breed_standard', 'pedigree', 'studbook', 'kennel_club', 'dog_show', 'cat_show', 'conformation_show', 'show_jumping', 'dressage', 'eventing_horse', 'endurance_ride', 'rodeo', 'barrel_racing', 'reining', 'sled_dog', 'mushing', 'skijoring', 'canicross', 'bikejoring', 'weight_pulling', 'dog_sport', 'disc_dog', 'trick_training', 'nosework', 'tracking_dog', 'search_rescue_dog', 'detection_dog', 'narcotics_dog', 'explosives_dog', 'cadaver_dog', 'avalanche_dog', 'water_rescue_dog', 'livestock_guardian', 'herding_dog', 'guard_dog', 'protection_dog', 'police_dog', 'military_working_dog', 'customs_dog', 'quarantine_dog', 'conservation_dog', 'wildlife_rehabilitation', 'wildlife_rescue', 'orphaned_wildlife', 'soft_release', 'hard_release', 'radio_collar', 'gps_collar', 'ear_tagging', 'freeze_branding', 'registry_pet', 'lost_pet', 'found_pet', 'pet_insurance', 'pet_license', 'dog_license', 'rabies_tag', 'health_certificate', 'certificate_veterinary_inspection', 'animal_transport', 'horse_trailer', 'pet_carrier', 'airline_pet', 'cargo_pet', 'in_cabin_pet', 'travel_crate', 'desensitization', 'counterconditioning', 'positive_reinforcement', 'reward_based', 'shock_collar', 'prong_collar', 'choke_chain', 'head_halter', 'front_clip_harness', 'retractable_leash', 'long_line', 'treat_pouch', 'poop_bag', 'litter_scoop', 'automatic_feeder', 'water_fountain', 'pet_camera', 'gps_tracker', 'smart_collar', 'pet_door', 'dog_door', 'cat_door', 'fence_invisible', 'underground_fence', 'pet_gate', 'ramp_pet', 'stairs_pet', 'bed_pet', 'enrichment_pet', 'puzzle_feeder', 'snuffle_mat', 'lick_mat', 'slow_feeder', 'elevated_bowl', 'aquarium_filter', 'terrarium_light', 'heat_lamp', 'uvb_light', 'basking_spot', 'hide_box', 'humidity_hide', 'misting_system', 'calcium_powder', 'probiotic_pet', 'joint_supplement', 'glucosamine', 'chondroitin', 'dental_chew', 'rawhide', 'bully_stick', 'antler_chew', 'freeze_dried_treat', 'training_treat', 'kibble', 'wet_food', 'raw_diet', 'homemade_diet', 'prescription_diet', 'therapeutic_diet', 'hypoallergenic_diet', 'renal_diet', 'hepatic_diet', 'urinary_diet', 'weight_loss_diet', 'puppy_food', 'kitten_food', 'senior_food', 'large_breed_food', 'grain_free_food', 'novel_protein', 'elimination_diet', 'food_trial', 'adverse_food_reaction', 'atopic_dermatitis', 'food_allergy', 'environmental_allergy', 'immunotherapy_allergy', 'allergy_testing', 'intradermal_test', 'serum_allergy']
QUOTED_ZERO = ['"veterinary"', '"kennel"', '"grooming"', '"rabies"', '"spay"', '"kibble"']
WORD_TOTALS = {'dog': 7, 'cat': 54, 'harness': 29, 'fetch': 6, 'treat': 3, 'kid': 14, 'doe': 8, 'buck': 4, 'stable': 3, 'rescue': 1, 'weight': 6, 'tracking': 2, 'door': 5, 'gate': 21, 'behavior': 1, 'pain': 1, 'bone': 9, 'colon': 2, 'node': 134}
SELF = "scripts/ocaml_veterinary_pet_care_library_surface_audit.py"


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
check("absent veterinary-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent veterinary-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"veterinary|veterinarian|kennel|grooming|rabies|kibble|pet_care", p.lower())
    and p != SELF)
check("no tracked veterinary-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
