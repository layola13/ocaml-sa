#!/usr/bin/env python3
"""Audit: the OCaml crypto-library surface.

The digest audit pins the vendored stdlib Digest
surface and the serialization/database audits pin
Yojson/Caqti, but nothing pinned the established
OCaml crypto library surface (found 2026-12-29):
mirage-crypto, digestif, nocrypto and x509 are how
most OCaml programs get hashes, ciphers and TLS,
and a user project written against one of them has
no step here.  Census: no tracked .ml names
mirage_crypto, Mirage_crypto, digestif, Digestif,
nocrypto, Nocrypto, x509, X509, tls, Tls, ssl, Ssl,
SSL, aes, AES, rsa, RSA, crypto, Crypto,
certificate or Certificate -- all zero, quoted or
bare; the words TLS, openssl, sha256, md5 and MD5
appear only in the frontend's own comments and
probes exactly as censused below -- TLS transport
is the sqrequest/host side of the SA extern
contract, not an OCaml TLS stack in the frontend --
and no tracked path carries a crypto-library token
besides this audit.  Hashing here is the vendored
stdlib Digest (MD5) surface plus the sa_md5 host
extern; anything stronger is the user program's own
code or a host extern, deliberately.  That shape
should change only deliberately, not drift in
unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent crypto-library names appear nowhere in
  any tracked .ml, quoted names included;
- the words TLS, openssl, sha256, md5 and MD5
  count exactly as censused;
- no crypto-library-token path besides this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_crypto_library_surface_audit.py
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

ZERO_WORDS = ["mirage_crypto", "Mirage_crypto",
              "digestif", "Digestif", "nocrypto",
              "Nocrypto", "x509", "X509", "tls",
              "Tls", "ssl", "Ssl", "SSL", "aes",
              "AES", "rsa", "RSA", "crypto",
              "Crypto", "certificate", "Certificate"]
QUOTED_ZERO = ['"mirage_crypto"', '"Mirage_crypto"',
               '"digestif"', '"Digestif"',
               '"nocrypto"', '"Nocrypto"',
               '"x509"', '"X509"']
WORD_COUNTS = {
    "TLS": {"bin/main.ml": 7,
            "test/threads/24_fork_threads.ml": 1},
    "openssl": {"test/unix/31_access_path.ml": 2},
    "sha256": {"bin/dce.ml": 3, "bin/main.ml": 2},
    "md5": {"bin/dce.ml": 1,
            "test/gc_pressure/runtime_helpers.ml": 1},
    "MD5": {"bin/dce.ml": 7, "bin/main.ml": 3,
            "test/corpus/77_random_digest.ml": 1},
}
SELF = "scripts/ocaml_crypto_library_surface_audit.py"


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
check("absent crypto-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent crypto-library names nowhere in tracked .ml",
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
    if re.search(r"mirage_crypto|digestif|nocrypto|x509|crypto_library", p.lower())
    and p != SELF)
check("no tracked crypto-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
