#!/usr/bin/env python3
"""Audit: the OCaml publishing-library surface.

The document audit pins PDF/EPUB/LaTeX file-format
shapes, the email audit pins mail shapes and the
marketing audit pins marketing shapes, but nothing
pinned the established OCaml publishing and editorial
library surface (found 2026-12-29): ISBN/ISSN
cataloguing, manuscripts and peer review, journals
and newspapers, bibliography and citation handling,
and bookstore or lending catalogues are how
publishing software is written, and a user project
written against one of them has no step here. Census:
all 443 tracked .ml name none of the 94 publishing
words below (publishing/publisher/isbn/issn/ebook/
manuscript/journal/newspaper/bibliography/citation/
footnote/bookstore/kindle/gutenberg/peer_review/
copyediting/proofreading etc.), quoted or bare;
books/author/printer/printers/printing/binding/
issue/issues appear only exactly as censused --
compiler pretty-printer and variable-binding senses,
not a publishing library -- and no tracked
publishing-token path exists besides this audit.
The surface here is the vendored stdlib core plus
the SA extern host contract; catalogues and editorial
providers are the host side of the contract,
deliberately. That shape should change only
deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent publishing-library names appear nowhere in
  any tracked .ml, quoted included;
- books/author/printer/printers/printing/binding/
  issue/issues totals exactly as censused;
- no tracked publishing-token path besides this
  audit;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_publishing_library_surface_audit.py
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

ZERO_WORDS = ['publishing', 'publisher', 'isbn', 'issn', 'ebook', 'ebooks', 'book', 'chapter', 'chapters', 'authors', 'editor', 'editors', 'manuscript', 'manuscripts', 'journal', 'journals', 'magazine', 'magazines', 'newspaper', 'newspapers', 'article', 'articles', 'bibliography', 'citation', 'citations', 'footnote', 'footnotes', 'endnote', 'endnotes', 'page_number', 'pagination', 'print_shop', 'hardcover', 'paperback', 'bookstore', 'bookshop', 'library_catalog', 'dewey', 'kindle', 'kobo', 'gutenberg', 'calibre', 'docbook', 'asciidoc', 'restructuredtext', 'cross_reference', 'table_of_contents', 'index_entry', 'glossary', 'preface', 'foreword', 'appendix', 'appendices', 'dedication', 'acknowledgements', 'colophon', 'imprint', 'edition', 'editions', 'volume', 'volumes', 'subscription', 'subscriptions', 'paywall', 'circulation', 'readership', 'press_release', 'newsroom', 'journalist', 'journalists', 'reporter', 'reporters', 'headline', 'headlines', 'byline', 'dateline', 'editorial', 'editorials', 'op_ed', 'columnist', 'columnists', 'cartoon', 'cartoons', 'comic', 'comics', 'manga', 'graphic_novel', 'audiobook', 'audiobooks', 'braille', 'large_print', 'peer_review', 'copyediting', 'proofreading']
QUOTED_ZERO = ['"publishing"', '"isbn"', '"manuscript"', '"journal"', '"newspaper"', '"bookstore"']
WORD_TOTALS = {'books': 1, 'author': 1, 'printer': 55, 'printers': 10, 'printing': 55, 'binding': 46, 'issue': 1, 'issues': 3}
SELF = "scripts/ocaml_publishing_library_surface_audit.py"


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
check("absent publishing-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent publishing-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"publishing|isbn|issn|manuscript|journal|newspaper|bookstore|peer_review", p.lower())
    and p != SELF)
check("no tracked publishing-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
