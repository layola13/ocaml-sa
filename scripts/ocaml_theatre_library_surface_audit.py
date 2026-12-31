#!/usr/bin/env python3
"""Audit: the OCaml theatre and performing-arts library surface.

No earlier audit pinned the established theatre and
performing-arts library surface (found 2026-12-29):
playwriting and dramaturgy, stagecraft and lighting
plots, choreography and dance notation, puppetry,
magic and circus arts, casting, box office and
performance rights are how live-performance software
is written, and a user project written against one
of them has no step here; the music audit pins music,
the video audit pins video and the game audit pins
games, none pins the stage. Census: all 443 tracked
.ml name none of the 649 theatre words below, quoted
or bare; the ambiguous words appear only exactly as
censused -- trampoline/blocking/aside only compiler
senses, stage/act/set/mask only compiler, build and
vendored senses, the rest only compiler, build and
vendored senses -- and no tracked theatre-token path
exists besides this audit. The surface here is the
vendored stdlib core plus the SA extern host
contract; theatre tooling is the host side of the
contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent theatre-library names appear nowhere in
  any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked theatre-token path besides this audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_theatre_library_surface_audit.py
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
ZERO_WORDS = ['acrobat', 'acrobatics', 'acrobats', 'act_one', 'act_two', 'acting_coach', 'acting_resume', 'acting_school', 'actor', 'actors', 'actors_equity', 'actress', 'actresses', 'adagio', 'aerial_dance', 'aerial_hoop', 'aerial_silks', 'allegro', 'amateur_rights', 'anagnorisis', 'antagonist', 'applause', 'apron_stage', 'arabesque', 'arabesques', 'arena_stage', 'artaud', 'artistic_director', 'arts_council', 'arts_funding', 'asides', 'attitude_position', 'audiences', 'audition', 'audition_monologue', 'audition_song', 'auditions', 'b_boying', 'backstage', 'ball_change', 'ballet', 'ballet_barre', 'ballet_master', 'ballet_mistress', 'ballet_slippers', 'ballroom_dance', 'barn_doors', 'barre', 'barre_work', 'battens', 'battle', 'battles', 'benesh_notation', 'black_box_theatre', 'blackout', 'blackouts', 'border_curtain', 'border_lights', 'box_office', 'box_office_manager', 'breakdancing', 'breaking_the_fourth_wall', 'brecht', 'brechtian', 'broadway', 'buck_and_wing', 'bunraku', 'bunraku_puppet', 'burlesque', 'callback_audition', 'card_trick', 'card_tricks', 'cast', 'cast_list', 'casting_call', 'casting_director', 'casts', 'catharsis', 'cha_cha_cha', 'character_actor', 'charleston_dance', 'childrens_theatre', 'choreographer', 'choreographers', 'choreographic', 'choreographing', 'choreography', 'chorus', 'chorus_girl', 'chorus_line', 'close_up_magic', 'closing_night', 'clown_clown', 'clowning', 'color_gel', 'comedies', 'comedy_of_manners', 'commedia', 'commedia_dell_arte', 'community_theatre', 'comp_ticket', 'companies', 'company', 'complimentary_ticket', 'concession_ticket', 'conductor_musical', 'conservatoire', 'contact_improvisation', 'contemporary_dance', 'contortion', 'contortionist', 'corps_de_ballet', 'coryphee', 'costume', 'costume_designer', 'costume_shop', 'costumes', 'council', 'councils', 'cramp_roll', 'crew', 'crews', 'critic', 'criticism', 'critics', 'critics_choice', 'crossfade', 'crossfade_lighting', 'cue', 'cue_light', 'cue_sheet', 'cue_to_cue', 'cues', 'cups_and_balls', 'curtain', 'curtain_call', 'curtain_calls', 'curtains', 'cyc_wall', 'cyclorama', 'dance_battle', 'dance_belt', 'dance_captain', 'dance_class', 'dance_company', 'dance_competition', 'dance_crew', 'dance_critic', 'dance_criticism', 'dance_festival', 'dance_floor', 'dance_history', 'dance_notation', 'dance_recital', 'dance_school', 'dance_student', 'dance_studio', 'dance_teacher', 'dance_therapy', 'dance_troupe', 'dancer', 'dancers', 'dances', 'degage', 'degages', 'demi_pointe', 'demi_soloist', 'deus_ex_machina', 'deuteragonist', 'developpe', 'developpes', 'devil_sticks', 'devised_theatre', 'diabolo', 'dialect_coach', 'dialogue_scene', 'dimmer_board', 'director', 'directors', 'downstage', 'drama', 'drama_school', 'drama_studio', 'drama_teacher', 'dramas', 'dramatis_personae', 'dramaturg', 'dramaturgy', 'dress_rehearsal', 'dresser', 'dressers', 'edinburgh_fringe', 'education_officer', 'eleven_o_clock_number', 'ellipsoidal_reflector', 'en_pointe', 'enchainement', 'encore', 'encores', 'ensemble_cast', 'entr_acte', 'entr_acte_music', 'epaulement', 'epic_theatre', 'equity', 'equity_actor', 'equity_card', 'escapologist', 'escapology', 'etoile', 'evening_performance', 'executive_director', 'fade', 'fade_to_black', 'fades', 'farce', 'farces', 'festival', 'festivals', 'fight_call', 'fight_choreography', 'fight_director', 'fire_curtain', 'fire_eating', 'fire_spinning', 'first_night', 'five_star_review', 'flamenco', 'flamenco_dancer', 'flap_step', 'floors', 'fly_gallery', 'fly_loft', 'followspot', 'followspots', 'fondu', 'fondus', 'footlight', 'footlights', 'force_card', 'forestage', 'forum_theatre', 'fouette', 'fouettes', 'fourth_wall', 'foxtrot', 'frappe', 'frappes', 'fresnel', 'fresnels', 'fringe', 'fringe_contract', 'fringe_festival', 'front_of_house', 'front_of_house_manager', 'funding', 'gauze_curtain', 'gel_frame', 'ghost_light', 'ghost_lights', 'ghosts', 'glow', 'glow_tape', 'gobo', 'gobos', 'grand_allegro', 'grand_drape', 'grand_illusion', 'grand_rights', 'grant_funding', 'greek_chorus', 'gridiron', 'grotowski', 'group_booking', 'gymnastics_floor', 'hamartia', 'hand_balancing', 'hand_puppet', 'headshot', 'headshots', 'heroine', 'hip_hop_dance', 'house_curtain', 'house_dance', 'house_lights', 'houselights', 'houses', 'i_want_song', 'illusionist', 'illusionists', 'immersive_theatre', 'improvisational_dance', 'incidental_music', 'ingenue', 'intermission', 'intermissions', 'interval_act', 'intimacy_coordinator', 'irish_dance', 'jazz_dance', 'jive_dance', 'juggler', 'jugglers', 'juggling_balls', 'juggling_clubs', 'krumping', 'labanotation', 'larval_mask', 'latin_dance', 'leading_role', 'leg_warmers', 'legs_and_borders', 'leotard', 'leotards', 'levitation_trick', 'librettist', 'libretto', 'librettos', 'licensing', 'licensing_house', 'light_plot', 'lighting', 'lighting_board', 'lighting_designer', 'lights', 'lindy_hop', 'linking_rings', 'literary_manager', 'lotteries', 'lottery', 'lottery_funding', 'magic_trick', 'magic_tricks', 'magician', 'magicians', 'makeup', 'makeup_designer', 'manager', 'managers', 'marionette', 'marionettes', 'marked_cards', 'marley_floor', 'mask_work', 'matinee', 'matinees', 'mechanical_rights', 'meisner', 'melodrama', 'mentalism', 'mentalist', 'method_acting', 'mime_artist', 'mime_artists', 'misdirection', 'modern_dance', 'monologue', 'monologues', 'movement_therapy', 'musical', 'musical_director', 'musical_number', 'musical_theatre', 'musicals', 'neutral_mask', 'non_equity', 'notation_laban', 'off_broadway', 'off_off_broadway', 'office', 'offices', 'open_call', 'opening_night', 'opera', 'operas', 'orchestra_pit', 'outreach_programme', 'ovation', 'overture', 'panto', 'pantomime', 'parlour_magic', 'paso_doble', 'patron', 'patron_patron', 'patrons', 'patter', 'patter_song', 'payment', 'payments', 'penche', 'performance_rights', 'performance_studies', 'performances', 'peripeteia', 'petit_allegro', 'physical_theatre', 'pirouette', 'pirouettes', 'pit_band', 'pit_orchestra', 'playback_theatre', 'playbill', 'playbills', 'plays', 'playwright', 'playwrights', 'playwriting', 'plie', 'plies', 'poi_spinning', 'pointe', 'pointe_shoes', 'pointe_work', 'poor_theatre', 'popping_locking', 'port_de_bras', 'practical', 'practical_light', 'practicals', 'premier_danseur', 'press_night', 'preview', 'preview_performance', 'previews', 'prima_ballerina', 'principal_cast', 'principal_dancer', 'production_number', 'professional_rights', 'profit_share', 'programme_notes', 'promenade_theatre', 'prompt_book', 'prompt_box', 'prompt_corner', 'prop_master', 'property_master', 'props', 'props_table', 'proscenium', 'prosceniums', 'protagonist', 'puppeteer', 'puppeteers', 'puppetry', 'quick_change', 'quick_changes', 'quickstep', 'rating', 'ratings', 'red_nose', 'rehearsal', 'rehearsal_skirt', 'rehearsals', 'releve', 'releves', 'rep_company', 'repertory_theatre', 'reprise', 'reprises', 'resident_dramaturg', 'reviews', 'revue', 'revues', 'rod_puppet', 'role', 'roles', 'rond_de_jambe', 'royalties', 'royalty', 'royalty_payment', 'rumba_dance', 'safety_curtain', 'salsa_dance', 'samba_dance', 'sawing_in_half', 'scene', 'scene_change', 'scene_changes', 'scene_painter', 'scene_shop', 'scenes', 'scenic_artist', 'scenic_designer', 'school', 'schools', 'screenplay', 'screenplays', 'scrim', 'scrims', 'scriptwriter', 'season', 'season_ticket', 'seasons', 'set_builder', 'set_designer', 'shadow_puppet', 'shadow_puppetry', 'show_tune', 'show_tunes', 'showgirl', 'showgirls', 'shuffle_step', 'site_specific_theatre', 'slackline', 'sleight_of_hand', 'slow_waltz', 'small_rights', 'soft_shoe', 'soliloquies', 'soliloquy', 'soloist', 'somatic_practice', 'soubrette', 'sound_designer', 'spike', 'spike_mark', 'spike_marks', 'spike_tape', 'spikes', 'sponsor', 'sponsor_sponsorship', 'sponsors', 'spotlight', 'spotlights', 'sprung_floor', 'stacked_deck', 'stage_direction', 'stage_directions', 'stage_left', 'stage_magic', 'stage_right', 'stagecraft', 'stagehand', 'stagehands', 'standby', 'standing_ovation', 'stanislavski', 'star_rating', 'step_dancing', 'street_dance', 'strip_lights', 'student', 'students', 'studio', 'studios', 'subscription', 'subscription_season', 'subscriptions', 'supporting_role', 'swing_cast', 'swing_dance', 'sword_swallowing', 'sync_rights', 'tab_curtain', 'tango_dance', 'tap_dance', 'tap_shoes', 'teacher', 'teachers', 'teasers', 'tech_rehearsal', 'technical_rehearsal', 'tendu', 'tendus', 'theater', 'theaters', 'theatre', 'theatre_company', 'theatre_critic', 'theatre_criticism', 'theatre_director', 'theatre_education', 'theatre_history', 'theatre_of_cruelty', 'theatre_patron', 'theatre_producer', 'theatre_review', 'theatre_reviews', 'theatre_royalty', 'theatre_studies', 'theatre_subscription', 'theatres', 'theatrical', 'therapy', 'thrust_stage', 'thumb_tip', 'ticket', 'ticket_office', 'tickets', 'tightrope', 'tightrope_walker', 'time_step', 'tormentors', 'tour', 'touring', 'touring_company', 'tragedies', 'tragedy', 'tragicomedies', 'tragicomedy', 'trampolinist', 'trapeze', 'trapeze_artist', 'traveller_curtain', 'tritagonist', 'troupe', 'troupes', 'tumbling', 'turned_out', 'turnout', 'tutu', 'tutus', 'underscoring', 'understudies', 'understudy', 'unicycle', 'unicyclist', 'upstage', 'usher', 'usherette', 'ushers', 'vanishing_lady', 'vaudeville', 'ventriloquism', 'ventriloquist', 'verbatim_theatre', 'verfremdungseffekt', 'viennese_waltz', 'villain', 'vocal_coach', 'vocal_director', 'voguing', 'waacking', 'wardrobe_supervisor', 'wayang', 'wayang_kulit', 'west_end', 'wig', 'wig_master', 'wigs', 'will_call', 'wing', 'wings', 'wings_and_toes', 'wings_of_stage', 'working_lights', 'youth_theatre']
QUOTED_ZERO = ['"theatre"', '"dramaturgy"', '"proscenium"', '"choreography"', '"playbill"', '"understudy"']
WORD_TOTALS = {'act': 32, 'acts': 2, 'aside': 2, 'audience': 1, 'blocking': 39, 'class': 30, 'classes': 4, 'closing': 22, 'comedy': 1, 'dance': 2, 'floor': 15, 'ghost': 8, 'grant': 1, 'grants': 1, 'group': 109, 'groups': 27, 'history': 10, 'house': 1, 'interval': 29, 'intervals': 2, 'licence': 18, 'license': 1, 'light': 2, 'mask': 93, 'masks': 10, 'opening': 12, 'performance': 2, 'play': 1, 'producer': 10, 'producers': 9, 'prompt': 3, 'prompts': 1, 'prop': 2, 'review': 1, 'rights': 40, 'set': 395, 'sets': 42, 'sound': 2, 'sounds': 2, 'stage': 18, 'stages': 12, 'trampoline': 52}
SELF = "scripts/ocaml_theatre_library_surface_audit.py"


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
check("absent theatre-library names nowhere in tracked .ml",
      not zero_hits, str(zero_hits))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent theatre-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    check("word total %s exactly as censused" % word,
          tokens[word] == expected,
          "%d != %d" % (tokens[word], expected))
paths = sorted(
    p for p in tracked
    if re.search(r"theatre|dramaturgy|proscenium|choreography|playbill|understudy|puppetry", p.lower())
    and p != SELF)
check("no tracked theatre-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
