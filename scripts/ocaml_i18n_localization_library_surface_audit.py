#!/usr/bin/env python3
"""Audit: the OCaml i18n/localization library surface.

No earlier audit pinned the established OCaml
internationalization and localization library surface
(found 2026-12-29): gettext-style message catalogs,
locale data and plural rules, collation, transliteration
and charset conversion are how localized software is
written, and a user project written against one of them
has no step here. Census: all 443 tracked .ml name none
of the 126 i18n words below
(i18n/l10n/internationalization/localization/gettext/
ngettext/msgid/msgstr/cldr/icu/collation/
transliteration/camomile/shift_jis/gb18030/big5/
bcp47/multilingual etc.), quoted or bare; the ambiguous
words appear only exactly as censused -- locale/
setlocale only in C-locale strerror comments,
translation only CR translation in vendored Unix,
bidirectional only a pipe sense, uutf/uucp/grapheme(s)
only the vendored notty terminal stack, iconv only the
Printf internal conversion-spec name, bom only the
vendored Uchar constant, uppercase/lowercase/capitalize
only ASCII vendored stdlib case functions -- and no
tracked i18n-token path exists besides this audit.
The surface here is the vendored stdlib core plus the SA
extern host contract; locale data and translation
catalogs are the host side of the contract, deliberately.
That shape should change only deliberately, not drift in
unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent i18n-library names appear nowhere
  in any tracked .ml, quoted included;
- ambiguous word totals exactly as censused;
- no tracked i18n-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_i18n_localization_library_surface_audit.py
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

ZERO_WORDS = ['i18n', 'l10n', 'internationalization', 'internationalisation', 'localization', 'localisation', 'globalization', 'globalisation', 'gettext', 'ngettext', 'dgettext', 'dcgettext', 'bindtextdomain', 'bind_textdomain_codeset', 'textdomain', 'catgets', 'msgid', 'msgid_plural', 'msgstr', 'msgctxt', 'po_file', 'mo_file', 'translations', 'translator', 'translators', 'translate', 'translated', 'translating', 'pluralization', 'plural_rule', 'plural_rules', 'cldr', 'icu', 'unicode_collation', 'collation', 'collator', 'transliteration', 'romanization', 'pinyin', 'bidi', 'rtl', 'ltr', 'right_to_left', 'left_to_right', 'language_tag', 'locale_code', 'country_code', 'currency_format', 'date_format', 'number_format', 'message_catalog', 'message_bundle', 'resource_bundle', 'gettext_ocaml', 'camomile', 'uuseg', 'uunf', 'batText', 'text_encoding', 'encoding_conversion', 'recode', 'charset_conversion', 'codepage', 'shift_jis', 'gb2312', 'gb18030', 'big5', 'euc_jp', 'euc_kr', 'iso_8859', 'windows_1252', 'utf_8', 'utf_16', 'utf_32', 'byte_order_mark', 'word_break', 'line_break', 'sentence_break', 'case_folding', 'casefold', 'titlecase', 'decapitalize', 'uncapitalize_locale', 'normalize_nfc', 'normalize_nfd', 'nfc', 'nfd', 'nfkc', 'nfkd', 'canonical_equivalence', 'combining_mark', 'diacritic', 'diacritics', 'accent', 'accents', 'ligature', 'ligatures', 'emoji_sequence', 'zwj', 'variation_selector', 'regional_indicator', 'skin_tone_modifier', 'keycap_sequence', 'flag_sequence', 'locale_data', 'locale_info', 'language_code', 'script_code', 'region_code', 'variant_subtag', 'bcp47', 'bcp_47', 'rfc5646', 'langtag', 'multilingual', 'bilingual', 'monolingual', 'polyglot', 'lingua', 'franca', 'mother_tongue', 'native_language', 'foreign_language', 'second_language', 'esl', 'efl']
QUOTED_ZERO = ['"i18n"', '"gettext"', '"locale"', '"cldr"', '"camomile"', '"bcp47"']
WORD_TOTALS = {'grapheme_cluster': 2, 'locale': 2, 'setlocale': 1, 'translation': 1, 'bidirectional': 1, 'uutf': 7, 'uucp': 1, 'iconv': 96, 'bom': 1, 'grapheme': 2, 'graphemes': 2, 'uppercase': 7, 'lowercase': 12, 'capitalize': 7}
SELF = "scripts/ocaml_i18n_localization_library_surface_audit.py"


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
check("absent i18n-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent i18n-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"i18n|l10n|gettext|locale|localiz|internationaliz|translation|camomile|cldr", p.lower())
    and p != SELF)
check("no tracked i18n-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
