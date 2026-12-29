#!/usr/bin/env python3
"""Audit: the OCaml accessibility library surface.

No earlier audit pinned the established accessibility
library surface (found 2026-12-29): screen readers,
braille translation, WCAG/ARIA conformance, captions
and speech synthesis/recognition are how accessible
software is written, and a user project written
against one of them has no step here; the gui audit
pins window toolkits and publishing pins braille as
a book format only. Census: all 443 tracked .ml name
none of the 99 accessibility words below
(accessibility/a11y/screen_reader/braille/wcag/aria/
assistive/voiceover/talkback/caption/subtitle/
sign_language/speech_to_text/text_to_speech/espeak/
whisper/liblouis/universal_design/reduced_motion/
contrast_ratio etc.), quoted or bare; the ambiguous
words appear only exactly as censused -- blink/mouse
only the vendored notty terminal stack, cursor/
outline/semantic/visible/hidden only compiler and
vendored senses, voice only one vendored Unix hit --
and no tracked accessibility-token path exists
besides this audit. The surface here is the vendored
stdlib core plus the SA extern host contract;
assistive technology is the host side of the
contract, deliberately. That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent accessibility-library names appear nowhere
  in any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked accessibility-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_accessibility_library_surface_audit.py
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

ZERO_WORDS = ['accessibility', 'accessible', 'a11y', 'screen_reader', 'screenreader', 'braille', 'wcag', 'aria', 'assistive', 'at_spi', 'atk', 'orca', 'jaws', 'nvda', 'voiceover', 'talkback', 'magnifier', 'high_contrast', 'color_blind', 'colorblind', 'colour_blind', 'dyslexia', 'caption', 'captions', 'subtitle', 'subtitles', 'audio_description', 'sign_language', 'hearing_aid', 'deaf', 'blind', 'blindness', 'low_vision', 'visually_impaired', 'motor_impairment', 'keyboard_navigation', 'focus_indicator', 'skip_link', 'alt_text', 'alternative_text', 'semantic_html', 'landmark_role', 'live_region', 'aria_label', 'aria_role', 'aria_live', 'aria_hidden', 'tabindex', 'focus_trap', 'roving_tabindex', 'switch_control', 'eye_tracking', 'voice_control', 'dictation', 'speech_to_text', 'text_to_speech', 'tts', 'stt', 'espeak', 'festival', 'flite', 'piper', 'whisper', 'vosk', 'deepspeech', 'liblouis', 'brltty', 'daisy', 'epub_accessibility', 'pdf_ua', 'section_508', 'ada_compliance', 'en_301_549', 'universal_design', 'inclusive_design', 'neurodivergent', 'autism', 'adhd', 'cognitive_impairment', 'seizure', 'epilepsy', 'photosensitive', 'reduced_motion', 'prefers_reduced_motion', 'contrast_ratio', 'luminance_ratio', 'focus_visible', 'outline_none', 'keyboard_trap', 'zoom_text', 'large_text', 'scalable_text', 'reflow', 'target_size', 'touch_target', 'gesture_alternative', 'timeout_extension', 'flashing_content', 'blinking']
QUOTED_ZERO = ['"accessibility"', '"a11y"', '"braille"', '"wcag"', '"aria"', '"screen_reader"']
WORD_TOTALS = {'blink': 1, 'cursor': 26, 'hidden': 24, 'mouse': 14, 'outline': 20, 'semantic': 7, 'visible': 10, 'voice': 1}
SELF = "scripts/ocaml_accessibility_library_surface_audit.py"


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
check("absent accessibility-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent accessibility-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"accessib|a11y|braille|wcag|screen.?reader|assistive", p.lower())
    and p != SELF)
check("no tracked accessibility-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
