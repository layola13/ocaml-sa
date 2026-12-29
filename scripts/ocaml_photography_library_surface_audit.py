#!/usr/bin/env python3
"""Audit: the OCaml photography library surface.

No earlier audit pinned the established photography
library surface (found 2026-12-29): camera control,
EXIF metadata, lenses, exposure, RAW development and
studio lighting are how photography software is written,
and a user project written against one of them has no
step here; the image audit pins the image-processing
surface, the video audit pins the video surface (camera
single word there, avoided here) and the astronomy audit
pins photometry, none pins the photography surface.
Census: all 443 tracked .ml name none of the 148
photography words below, quoted or bare; the ambiguous
words appear only exactly as censused -- lens only the
lengths plural, image/images/frame/frames/capture/shot/
prime/raw/print/prints/hdr/ghost only compiler and
vendored senses -- and no tracked photography-token path
exists besides this audit. The surface here is the
vendored stdlib core plus the SA extern host contract;
photography tooling is the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent photography-library names appear nowhere
  in any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked photography-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_photography_library_surface_audit.py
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

ZERO_WORDS = ['photography', 'photographer', 'photograph', 'aperture', 'shutter', 'exif', 'raw_photo', 'dslr', 'mirrorless', 'tripod', 'monopod', 'gimbal', 'flash_speedlight', 'strobe', 'softbox', 'reflector_diffuser', 'light_meter', 'exposure_compensation', 'iso_sensitivity', 'focal_length', 'depth_of_field', 'bokeh', 'vignetting', 'chromatic_aberration', 'lens_distortion', 'perspective_correction', 'white_balance', 'color_temperature', 'raw_converter', 'demosaic', 'bayer_filter', 'sensor_crop', 'full_frame', 'aps_c', 'medium_format', 'large_format', 'film_grain', 'darkroom', 'enlarger', 'developer_fixing', 'contact_sheet', 'proof_print', 'gallery_print', 'archival_print', 'matte_paper', 'glossy_paper', 'canvas_print', 'metal_print', 'acrylic_print', 'photo_album', 'photo_book', 'wedding_photography', 'portrait_photography', 'landscape_photography', 'street_photography', 'macro_photography', 'astrophotography_timelapse', 'timelapse_photography', 'focus_stacking', 'exposure_bracketing', 'hdr_merging', 'panorama_stitching', 'focus_peaking', 'zebra_stripes', 'histogram_display', 'rule_of_thirds', 'golden_hour', 'blue_hour', 'long_exposure', 'neutral_density', 'nd_filter', 'polarizing_filter', 'uv_filter', 'lens_hood', 'lens_cap', 'camera_bag', 'memory_card', 'cfexpress', 'sd_card', 'xqd_card', 'capture_one', 'lightroom', 'photoshop_raw', 'darktable', 'rawtherapee', 'gphoto', 'libgphoto2', 'ptp_mtp', 'usb_tethering', 'remote_shutter', 'intervalometer', 'bulb_mode', 'manual_focus', 'autofocus_phase', 'contrast_detect', 'eye_af', 'subject_tracking', 'burst_mode', 'continuous_shooting', 'silent_shutter', 'electronic_shutter', 'mechanical_shutter', 'rolling_shutter', 'global_shutter', 'dynamic_range', 'highlight_recovery', 'shadow_lifting', 'tone_curve', 's_curve', 'split_toning', 'color_grading', 'lut_profile', 'film_simulation', 'grain_simulation', 'halation', 'bloom_effect', 'lens_flare', 'ghosting_flare', 'sunstar', 'diffraction_spikes', 'star_trail', 'milky_way_photography', 'northern_lights_photo', 'drone_photography', 'aerial_photography', 'underwater_photography', 'housing_dome', 'strobe_underwater', 'macro_lens', 'telephoto_lens', 'wide_angle_lens', 'fisheye_lens', 'tilt_shift_lens', 'prime_lens', 'zoom_lens', 'kit_lens', 'pancake_lens', 'vintage_lens', 'manual_lens', 'lens_adapter', 'mount_adapter', 'ef_mount', 'rf_mount', 'e_mount', 'z_mount', 'x_mount', 'm43_mount', 'l_mount']
QUOTED_ZERO = ['"photography"', '"exif"', '"aperture"', '"bokeh"', '"darkroom"', '"tripod"']
WORD_TOTALS = {'lens': 15, 'image': 19, 'images': 1, 'frame': 224, 'frames': 44, 'capture': 35, 'shot': 2, 'prime': 12, 'raw': 169, 'print': 44, 'prints': 69, 'hdr': 152, 'ghost': 8}
SELF = "scripts/ocaml_photography_library_surface_audit.py"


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
check("absent photography-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent photography-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"photography|photographer|exif|aperture|bokeh|darkroom|tripod", p.lower())
    and p != SELF)
check("no tracked photography-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
