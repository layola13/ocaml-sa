#!/usr/bin/env python3
"""Audit: the OCaml typography library surface.

No earlier audit pinned the established typography
library surface (found 2026-12-29): typefaces and
font families, kerning and ligatures, glyph metrics
and OpenType tables, shaping/hinting engines and
variable-font axes are how text-rendering software
is written, and a user project written against one
of them has no step here; the publishing audit pins
publishing, the document audit pins documents and
the image audit pins images, none pins type. Census:
all 443 tracked .ml name none of the 568 typography
words below, quoted or bare; the ambiguous words
appear only exactly as censused -- grapheme only
notty senses, text/type/line/word only compiler and
vendored senses, mark only GC and compiler senses,
the rest only compiler, build and vendored senses --
and no tracked typography-token path exists besides
this audit. The surface here is the vendored stdlib
core plus the SA extern host contract; typography
tooling is the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent typography-library names appear nowhere in
  any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked typography-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_typography_library_surface_audit.py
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
ZERO_WORDS = ['Agate', 'Arial', 'Baskerville', 'Berthold', 'Blackletter', 'Bodoni', 'Braille', 'Calligraphy', 'Caslon', 'Cicero', 'Comic', 'Compositor', 'Courier', 'Diacritic', 'Didot', 'Dingbats', 'Emoji', 'Fleurons', 'FontForge', 'Fraktur', 'FreeType', 'Frutiger', 'Futura', 'Garamond', 'Georgia', 'Glyph', 'Grapheme', 'HarfBuzz', 'Helvetica', 'Hyphenation', 'Impact', 'Imposition', 'Incunabula', 'Justification', 'Kerning', 'Lato', 'Letterpress', 'Ligature', 'Linotype', 'Lucida', 'Monotype', 'Montserrat', 'Myriad', 'Noto', 'OpenType', 'Optima', 'Palatino', 'Papyrus', 'Pica', 'Poppins', 'Raleway', 'Roboto', 'Rubrication', 'Segoe', 'Tahoma', 'TrueType', 'Twemoji', 'Typeface', 'Typekit', 'Typesetting', 'Typography', 'Uncial', 'Verdana', 'Versal', 'accent', 'accent_mark', 'accents', 'adobe_fonts', 'advance_width', 'agate_line', 'aleph_symbol', 'all_small_caps', 'alphabetic_baseline', 'anchor_point', 'angle', 'angles', 'apostrophe', 'apostrophes', 'apple_color_emoji', 'apply_function', 'arabic_indic_digits', 'arial_font', 'arrows_block', 'ascender', 'asterisk', 'autohinter', 'axes', 'axis', 'backslash', 'backslashes', 'bars', 'baseline_grid', 'baseline_shift', 'baselines', 'baskerville', 'berthold', 'bidi_algorithm', 'bidirectional_text', 'black_type', 'blackletter', 'block_display', 'bodoni', 'body_scale', 'body_type', 'bold_type', 'book_antiqua', 'bootstrap_icons', 'brace', 'braille_cell', 'braille_patterns', 'breve', 'breves', 'brush_script', 'bullet', 'button_label_scale', 'bytecode_interpreter', 'calligraphy', 'cap_height', 'caption', 'caption_scale', 'captions', 'carolingian_minuscule', 'caron', 'carons', 'caslon', 'cedilla', 'cedillas', 'centered_text', 'century_schoolbook', 'characters_per_line', 'check_font', 'cicero', 'circumflex', 'circumflexes', 'cleartype', 'cmap_table', 'column_grid', 'combining_diacritic', 'combining_mark', 'combining_marks_block', 'comic_sans', 'commercial_type', 'compatibility_ideograph', 'complex_text_layout', 'composing_stick', 'compositor', 'condensed_type', 'contextual_alternates', 'contextual_ligatures', 'contracted_braille', 'copyright_sign', 'courier_new', 'crisp_edges', 'cursive_attachment', 'custom_axis', 'dagger', 'degree_sign', 'descender', 'devanagari_digits', 'diacritic', 'diacritics', 'diaeresis', 'didone', 'didot', 'dingbat_block', 'dingbat_font', 'dingbats', 'discretionary_ligatures', 'display_scale', 'display_type', 'division_slash', 'document_fonts', 'dots', 'double_prime', 'drop_cap', 'eight_dot_braille', 'em_dash', 'em_space', 'em_square', 'embedded_font', 'emboldening', 'emoji_font', 'en_dash', 'en_space', 'enclosed_alphanumerics', 'estimated_sign', 'extended_type', 'fallback_display', 'fallback_font', 'faux_bold', 'faux_italic', 'feather_icons', 'feature_tag', 'features', 'figure', 'figure_dash', 'figure_space', 'figures', 'fleurons', 'flush_left', 'flush_right', 'folio_number', 'folio_page', 'font', 'font_awesome', 'font_cache', 'font_config', 'font_designer', 'font_display', 'font_face', 'font_face_set', 'font_fallback', 'font_family', 'font_feature_settings', 'font_file', 'font_foundry', 'font_hinting', 'font_library', 'font_loading', 'font_matching', 'font_metrics', 'font_size', 'font_smoothing', 'font_status', 'font_stretch', 'font_style', 'font_subsetting', 'font_table', 'font_variant', 'font_variation_settings', 'font_weight', 'fontforge', 'fontlab', 'fonts', 'fraction_denominator', 'fraction_numerator', 'fraction_slash', 'fractions', 'fraktur', 'freetype', 'frere_jones', 'frutiger_font', 'fullwidth_digits', 'fullwidth_forms', 'futura_font', 'galley_proof', 'garamond', 'gathering', 'geometric_precision', 'geometric_sans', 'georgia_font', 'gill_sans', 'glyf_table', 'glyph', 'glyph_advance', 'glyph_id', 'glyph_index', 'glyph_outline', 'glyphs', 'glyphs_app', 'google_fonts', 'gpos_table', 'grade', 'grade_axis', 'grade_one_braille', 'grade_two_braille', 'grades', 'grayscale_antialiasing', 'grids', 'grotesque', 'gsub_table', 'guillemet', 'guillemets', 'gutter_width', 'hair_space', 'halfwidth_forms', 'halfwidth_katakana', 'hanging_baseline', 'harfbuzz', 'head_table', 'heading', 'heading_scale', 'headings', 'headline_type', 'helvetica', 'heroicons', 'hhea_table', 'high_quality_rendering', 'hinting', 'historical_forms', 'hmtx_table', 'hoefler_cooper', 'hook', 'hooks', 'horn', 'horns', 'humanist_minuscule', 'humanist_sans', 'hyphen_minus', 'hyphenation', 'hyphenation_pattern', 'hyphenation_zone', 'icon_font', 'ideographic_baseline', 'impact_font', 'imposition', 'incunabula', 'initial_cap', 'insular_hand', 'inter_font', 'invisible_plus', 'invisible_separator', 'invisible_times', 'ionicons', 'ipa_extensions', 'italic_type', 'italicized', 'justification', 'justified_text', 'kern_pair', 'kern_table', 'kern_table_gsub', 'kerning', 'klim_type', 'label_scale', 'ladder_hyphens', 'language_tag', 'languages', 'lato_font', 'lcd_filter', 'leading_tracking', 'left_side_bearing', 'letter_spacing', 'lettering', 'letterlike_symbols', 'letterpress', 'ligature', 'ligatures', 'light_type', 'line_breaking', 'line_height', 'lining_figures', 'linotype', 'load_font', 'loading_status', 'loadingdone', 'loadingerror', 'low_quality_rendering', 'lower_case', 'lucas_de_groot', 'lucida_grande', 'lucide_icons', 'macron', 'macrons', 'margin_width', 'mark_attachment', 'material_icons', 'mathematical_operators', 'mathematical_operators_block', 'maxp_table', 'measure_width', 'medium_quality_rendering', 'micro_sign', 'mille', 'minus_sign', 'miscellaneous_symbols', 'modifier_tone_letters', 'modular_scale', 'mono', 'monospace_font', 'monotype', 'montserrat', 'movable_type', 'music_braille', 'myriad_font', 'narrow_no_break_space', 'nemeth_code', 'neo_grotesque', 'neue_haas', 'non_breaking_space', 'normalization_form', 'noto_color_emoji', 'noto_sans', 'noto_serif', 'number_forms', 'oblique', 'oblique_type', 'octicons', 'ogonek', 'ogoneks', 'ohm_sign', 'oldstyle_figures', 'open_sans', 'opentype', 'opentype_features', 'optical', 'optical_size_axis', 'optima_font', 'optimize_legibility', 'optional_display', 'ordinal', 'ordinal_suffix', 'ordinals', 'ornaments', 'orphan_control', 'os2_table', 'overline_scale', 'page_numbering', 'page_proof', 'palatino', 'papyrus_font', 'parenthesis', 'permille', 'petite_caps', 'phonetic_extensions', 'phonogram_sign', 'pica', 'pied_type', 'pilcrow', 'pixelated_rendering', 'point_size', 'poppins_font', 'positioning_table', 'post_table', 'precomposed', 'press_proof', 'prime_symbol', 'proportional_figures', 'proportional_font', 'proportional_to', 'punctuation_space', 'quire', 'quotation', 'ragged_left', 'ragged_right', 'raised_cap', 'raleway_font', 'ready_font', 'recto', 'registered_axis', 'registered_sign', 'right_side_bearing', 'rings', 'river_rag', 'roboto_font', 'roman', 'roman_type', 'rubrication', 'running_foot', 'running_head', 'sans', 'sans_serif', 'scientific_inferiors', 'script_tag', 'segoe_ui', 'segoe_ui_emoji', 'serif', 'service_mark', 'set_minus', 'shaping_engine', 'side_bearing', 'signature_sheet', 'six_dot_braille', 'slab_serif', 'slant', 'slant_axis', 'slants', 'slashed_zero', 'small_caps', 'smooth_rendering', 'soft_hyphen', 'sound_recording_copyright', 'source_sans', 'spacing_modifier_letters', 'specimen_book', 'stacked_hyphens', 'standard_ligatures', 'stem_darkening', 'strikethrough', 'stroke', 'strokes', 'styles', 'stylistic_alternates', 'subpixel_antialiasing', 'subpixel_rendering', 'subscript', 'subset_font', 'substitution_table', 'superscript', 'superscript_subscript', 'superscripts_subscripts', 'swap_display', 'swash_capitals', 'symbol_font', 'synthetic_bold', 'synthetic_oblique', 'system_font', 'tabular_figures', 'tahoma_font', 'text_appearance', 'text_justification', 'text_layout', 'text_measure', 'text_rendering', 'text_segmentation', 'text_shaping', 'text_style', 'text_type', 'thin_space', 'thin_type', 'tilde', 'tildes', 'times_new_roman', 'titles', 'titling_capitals', 'trademark_sign', 'triple_prime', 'truetype', 'truetype_hinting', 'twemoji', 'type_case', 'type_designer', 'type_foundry', 'type_hierarchy', 'type_ramp', 'type_scale', 'type_sort', 'type_specimen', 'typeface', 'typefaces', 'typekit', 'typesetting', 'typographer', 'typographic', 'typography', 'umlaut', 'umlauts', 'uncial', 'uncontracted_braille', 'underlined', 'unicase', 'unicode_bidi', 'units_per_em', 'unloaded_status', 'upper_case', 'urw_fontbureau', 'variable_font', 'variation', 'variation_axis', 'variations', 'verdana_font', 'versal', 'versals', 'verso', 'web_font', 'weight_axis', 'weights', 'widow_control', 'widows_orphans', 'width_axis', 'woff', 'woff2', 'word_joiner', 'word_spacing', 'words_per_line', 'x_height', 'zero_width_joiner', 'zero_width_non_joiner']
QUOTED_ZERO = ['"typography"', '"typeface"', '"kerning"', '"ligature"', '"opentype"', '"harfbuzz"']
WORD_TOTALS = {'bar': 1, 'baseline': 2, 'body': 292, 'bold': 5, 'braces': 1, 'bracket': 2, 'brackets': 2, 'break': 42, 'breaks': 23, 'cap': 230, 'caps': 29, 'column': 6, 'columns': 1, 'cross': 23, 'crosses': 13, 'dash': 5, 'dashes': 1, 'decomposed': 1, 'display': 38, 'dot': 16, 'ellipsis': 1, 'feature': 1, 'fraction': 4, 'grapheme': 2, 'grapheme_cluster': 2, 'grid': 5, 'height': 44, 'heights': 5, 'italic': 5, 'label': 344, 'labels': 35, 'language': 8, 'large': 41, 'letter': 9, 'letters': 8, 'line': 617, 'lines': 308, 'margin': 38, 'margins': 1, 'mark': 209, 'marks': 19, 'name_table': 1, 'number': 161, 'numbers': 65, 'page': 18, 'pages': 29, 'paragraph': 2, 'parentheses': 3, 'per': 232, 'percent': 2, 'percentage': 1, 'pipe': 158, 'pipes': 15, 'point': 85, 'points': 30, 'quote': 20, 'quotes': 6, 'ring': 23, 'scale': 72, 'scales': 1, 'script': 22, 'scripts': 8, 'section': 111, 'sign': 67, 'signs': 4, 'size': 384, 'sizes': 20, 'slash': 3, 'slashes': 2, 'small': 164, 'sorts': 6, 'space': 87, 'spaces': 22, 'style': 6, 'symbol': 2, 'symbols': 2, 'text': 579, 'title': 6, 'type': 808, 'types': 36, 'weight': 6, 'width': 476, 'widths': 8, 'word': 249, 'words': 308}
SELF = "scripts/ocaml_typography_library_surface_audit.py"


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
check("absent typography-library names nowhere in tracked .ml",
      not zero_hits, str(zero_hits))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent typography-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    check("word total %s exactly as censused" % word,
          tokens[word] == expected,
          "%d != %d" % (tokens[word], expected))
paths = sorted(
    p for p in tracked
    if re.search(r"typography|tourbillon|escapement|chronometer|wristwatch|mainspring", p.lower())
    and p != SELF)
check("no tracked typography-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
