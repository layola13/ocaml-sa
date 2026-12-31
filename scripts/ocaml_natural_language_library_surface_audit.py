#!/usr/bin/env python3
"""Audit: the OCaml natural-language-library surface.

The machine-learning audit pins the Owl/Torch absence
and the document audit pins the PDF/office absence,
but nothing pinned the established OCaml
natural-language library surface (found 2026-12-29):
nltk/spacy/transformers/tokenizer bindings are how
OCaml programs handle text corpora, embeddings and
language models, and a user project written against
one of them has no step here.
Census: all 443 tracked .ml name none of the
natural-language library words below (nltk/spacy/
transformers/bert/gpt/llm/tokenizer/stemming/
lemmatization/sentiment/word2vec/glove/embeddings/
chatbot/linguistics/morphology/pragmatics/phonetics/
nlp/summarization/ocr/tesseract/whisper/lexicon/
stopwords/tfidf etc.), quoted or bare;
syntax/semantics/translation/vocab appear only
exactly as censused -- language-semantics and test
word senses, not a natural-language library -- and
no tracked path carries a natural-language-library
token besides this audit.
The surface here is the vendored stdlib string core
plus arrays over the SA extern host contract;
language-model kernels are the host side of the
contract, deliberately.
That shape should change only deliberately, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent natural-language-library names appear
  nowhere in any tracked .ml, quoted names included;
- the words syntax/semantics/translation/vocab count
  exactly as censused;
- no tracked natural-language-library-token path
  besides this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_natural_language_library_surface_audit.py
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

ZERO_WORDS = ['nltk', 'NLTK', 'spacy', 'SpaCy', 'transformers', 'Transformers', 'bert', 'BERT', 'gpt', 'GPT', 'llm', 'LLM', 'tokenizer', 'Tokenizer', 'tokenizers', 'stemming', 'Stemming', 'lemmatization', 'Lemmatization', 'sentiment', 'Sentiment', 'word2vec', 'Word2vec', 'glove', 'GloVe', 'embeddings', 'Embeddings', 'embedding', 'Embedding', 'chatbot', 'Chatbot', 'linguistics', 'Linguistics', 'morphology', 'Morphology', 'pragmatics', 'Pragmatics', 'phonetics', 'Phonetics', 'phonology', 'Phonology', 'nlp', 'NLP', 'summarization', 'Summarization', 'ocr', 'OCR', 'tesseract', 'Tesseract', 'whisper', 'Whisper', 'lexicon', 'Lexicon', 'stopwords', 'Stopwords', 'tfidf', 'TFIDF']
QUOTED_ZERO = ['"nltk"', '"spacy"', '"transformers"', '"tokenizer"', '"word2vec"', '"chatbot"']
WORD_COUNTS = {'syntax': {'bin/main.ml': 5, 'stdlib/camlinternalFormat.ml': 3, 'stdlib/camlinternalFormatBasics.ml': 1, 'stdlib/filename.ml': 1, 'test/io/24_command_codes.ml': 1, 'test/io/33_command_shell_stderr.ml': 1}, 'semantics': {'bin/dce.ml': 1, 'bin/main.ml': 14, 'bin/spawn_plan.ml': 1, 'stdlib/camlinternalFormat.ml': 1, 'stdlib/format.ml': 2, 'stdlib/scanf.ml': 2, 'stdlib/unix.ml': 4, 'test/corpus/62_lazy_compare.ml': 1, 'test/corpus/84_marshal.ml': 1, 'test/cyclic_probes/nonterminating.ml': 1}, 'translation': {'stdlib/unix.ml': 1}, 'vocab': {'test/corpus/75_map_set.ml': 1}}
SELF = "scripts/ocaml_natural_language_library_surface_audit.py"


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
check("absent natural-language-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent natural-language-library names nowhere in tracked .ml",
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
paths = sorted(
    p for p in tracked
    if re.search(r"nltk|spacy|tokenizer|linguistic|chatbot|word2vec|natural_language", p.lower())
    and p not in (SELF,
        "scripts/ocaml_linguistics_library_surface_audit.py"))
check("no tracked natural-language-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
