#!/usr/bin/env python3
"""Audit: the OCaml document-library surface.

The gui/image/audio/video/machine-learning audits pin
those library absences, but nothing pinned the
established OCaml document-library surface (found
2026-12-29): camlpdf and PDF/office-document tooling
are how OCaml programs read and write documents, and
a user project written against one of them has no
step here.
Census: no tracked .ml names pdf, Pdf, PDF, camlpdf,
Camlpdf, epub, Epub, docx, Docx, xlsx, Xlsx, pptx,
odt, rtf, Rtf, latex, LaTeX, tex, TeX, typst, Typst,
markdown, Markdown, document, Document, spreadsheet,
Spreadsheet, excel, Excel, powerpoint, PowerPoint,
libreoffice, pandoc, Pandoc, mupdf, poppler,
ghostscript, djvu, mobi, chm, xps, postscript,
PostScript, typeset, typesetting, font, Font, glyph,
Glyph, cairo, Cairo, harfbuzz, freetype, pango or
Pango -- all zero, quoted or bare; the words word,
Word, printer, printing and Printing appear only
exactly as censused below -- machine-word and Format
printing senses, not documents -- no tracked document
file exists, and no tracked path carries a
document-library token besides this audit.
The text surface here is vendored String/Bytes/Buffer
plus Format/Printf and SA extern host calls; document
formats and rendering are the host side of the
contract, deliberately.
That shape should change only deliberately, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent document-library names appear nowhere in
  any tracked .ml, quoted names included;
- the words word/Word/printer/printing/Printing count
  exactly as censused;
- no tracked document file, and no document-library-
  token path besides this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_document_library_surface_audit.py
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

ZERO_WORDS = ["pdf", "Pdf", "PDF", "camlpdf",
              "Camlpdf", "epub", "Epub", "docx",
              "Docx", "xlsx", "Xlsx", "pptx", "odt",
              "rtf", "Rtf", "latex", "LaTeX", "tex",
              "TeX", "typst", "Typst", "markdown",
              "Markdown", "document", "Document",
              "spreadsheet", "Spreadsheet", "excel",
              "Excel", "powerpoint", "PowerPoint",
              "libreoffice", "pandoc", "Pandoc",
              "mupdf", "poppler", "ghostscript",
              "djvu", "mobi", "chm", "xps",
              "postscript", "PostScript", "typeset",
              "typesetting", "font", "Font", "glyph",
              "Glyph", "cairo", "Cairo", "harfbuzz",
              "freetype", "pango", "Pango"]
QUOTED_ZERO = ['"pdf"', '"camlpdf"', '"epub"',
               '"docx"', '"xlsx"', '"markdown"',
               '"document"', '"pandoc"']
WORD_COUNTS = {'Printing': {'bin/dce.ml': 2,
              'stdlib/camlinternalFormat.ml': 1,
              'stdlib/format.ml': 3,
              'stdlib/unix.ml': 1},
 'Word': {'bin/dce.ml': 1,
          'bin/main.ml': 3,
          'test/corpus/56_polyvariant_rows.ml': 4},
 'printer': {'bin/dce.ml': 4,
             'bin/main.ml': 15,
             'examples/marshal.ml': 1,
             'examples/printexc.ml': 1,
             'stdlib/camlinternalFormatBasics.ml': 3,
             'stdlib/format.ml': 23,
             'stdlib/unix.ml': 1,
             'test/corpus/114_json_print_chain.ml': 1,
             'test/corpus/80_printf.ml': 1,
             'test/corpus/81_format.ml': 1,
             'test/corpus/99_printexc.ml': 2,
             'test/uncaught/u26_printexc_escaped.ml': 2},
 'printing': {'bin/dce.ml': 2,
              'bin/main.ml': 5,
              'examples/printexc.ml': 1,
              'stdlib/camlinternalFormat.ml': 13,
              'stdlib/camlinternalFormatBasics.ml': 1,
              'stdlib/format.ml': 27,
              'test/corpus/114_json_print_chain.ml': 1,
              'test/corpus/99_printexc.ml': 1,
              'test/io/36_sys_filesystem.ml': 1,
              'test/io/39_sys_constants.ml': 1,
              'test/io/51_close_std_streams.ml': 2},
 'word': {'bin/dce.ml': 14,
          'bin/main.ml': 190,
          'examples/file_io.ml': 2,
          'examples/marshal.ml': 2,
          'examples/strings.ml': 1,
          'examples/sys_info.ml': 1,
          'stdlib/arg.ml': 5,
          'stdlib/format.ml': 1,
          'stdlib/mutex.ml': 1,
          'stdlib/unix.ml': 5,
          'test/corpus/106_fast_float_printf.ml': 1,
          'test/corpus/11_typed.ml': 1,
          'test/corpus/50_labels_basic.ml': 1,
          'test/corpus/55_polyvariant_basic.ml': 1,
          'test/corpus/66_recmodules.ml': 2,
          'test/corpus/75_map_set.ml': 4,
          'test/corpus/76_hashtbl.ml': 3,
          'test/corpus/88_direct_prims.ml': 1,
          'test/corpus/90_cyclic_shapes.ml': 5,
          'test/corpus/92_cyclic_compare_hash.ml': 4,
          'test/corpus/97_sized_of_string.ml': 1,
          'test/io/39_sys_constants.ml': 1,
          'test/io/53_scanf_stdin.ml': 1,
          'test/threads/24_fork_threads.ml': 1}}
SELF = "scripts/ocaml_document_library_surface_audit.py"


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
check("absent document-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent document-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_COUNTS.items()):
    counts = {}
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            counts[p] = n
    check("word count %s exactly as censused" % word,
          counts == expected, str(counts))
document_files = sorted(
    p for p in tracked
    if re.search(r"\.(pdf|epub|docx|xlsx|pptx|odt|rtf|tex|djvu|mobi|chm|xps)$", p.lower()))
check("no tracked document file", not document_files,
      str(document_files))
paths = sorted(
    p for p in tracked
    if re.search(r"camlpdf|pdf|epub|docx|xlsx|document_library|pandoc", p.lower())
    and p != SELF)
check("no tracked document-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
