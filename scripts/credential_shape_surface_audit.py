#!/usr/bin/env python3
"""Audit: key-shaped strings live nowhere, key words only pinned.

The tracked tree's key-material surface was unpinned (found
2026-12-28): of 723 tracked files, no private-key header, hosting
access-key prefix, cloud access-key prefix, chat-token prefix, or
key-name spelling appears anywhere, and the plain pass-word spelling
is likewise absent.  The neighbouring words are confined: the
s-word 32 times in exactly nine files (test secrets and cloexec
probes), the c-word 33 times in exactly six plus its plural 10
times in exactly the two ococ patches, and the pw spelling
4 times in exactly two (the Unix getpw* surface).  url, address,
and absolute-path audits pin links, bare addresses, and machine
paths, but a real access key or private-key block carries none of
those shapes: landing in own source or docs it would carry a live
key into the repository, and nothing pinned it, so it would
surface only at review or an external scanner, later still.

The spellings are assembled from fragments below so this audit's
own text carries none of them and the census can include the
audit itself without a self-exemption.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 724 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- key-shaped prefixes and headers appear nowhere;
- the s-word in exactly the known nine files, 32 in total;
- the c-word in exactly the known six files, 33 in total, its
  plural in exactly the two patches, 10 in total;
- the pw spelling in exactly the known two files, 4 total;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/credential_shape_surface_audit.py
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
S_WORD = "sec" + "ret"
C_WORD = "cred" + "ential"
PW_WORD = "pass" + "wd"
SHAPES = [
    "-" * 5 + "BEGIN",
    "gh" + "p_",
    "github" + "_pat_",
    "AK" + "IA",
    "xox" + "[baprs]-",
    "AI" + "za",
    "ssh" + "-rsa",
    "ssh" + "-ed25519",
    r"\bap" + "i[_-]?key" + r"\b",
    r"\bpass" + "word" + r"\b",
    r"\bbear" + "er" + r"\b",
]
S_FILES = {
    "bin/main.ml": 1,
    "docs/SIGNALS-BEAR.md": 1,
    "docs/UNIX-GAPS.md": 3,
    "docs/UNIX-RESULT.md": 1,
    "stdlib/unix.ml": 1,
    "test/aes_gcm.py": 2,
    "test/corpus/58_polyvariant_modules.ml": 11,
    "test/unix/10_cloexec.ml": 8,
    "test/unix/21_exec.ml": 4,
}
C_FILES = {
    "docs/UNIX-GAPS.md": 2,
    "patches/komodo192-v74.patch": 14,
    "patches/komodo194-v75.patch": 14,
    "scripts/github_release.py": 1,
    "scripts/push_inc.py": 1,
    "stdlib/unix.ml": 1,
}
C_PLURAL_FILES = {
    "patches/komodo192-v74.patch": 5,
    "patches/komodo194-v75.patch": 5,
}
PW_FILES = {
    "docs/UNIX-RESULT.md": 1,
    "stdlib/unix.ml": 3,
}


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), errors="ignore") as f:
        return f.read()


tracked = subprocess.check_output(["git", "ls-files"], cwd=ROOT,
                                  text=True).splitlines()

check("tracked census at least 724", len(tracked) >= 724,
      "%d tracked" % len(tracked))

shape_hits = []
words = {S_WORD: {}, C_WORD: {}, C_WORD + "s": {}, PW_WORD: {}}
for path in tracked:
    text = read(path)
    for shape in SHAPES:
        if re.search(shape, text, re.I):
            shape_hits.append((path, shape))
    for word in words:
        n = len(re.findall(r"\b" + word + r"\b", text, re.I))
        if n:
            words[word][path] = n

check("key-shaped prefixes and headers appear nowhere",
      shape_hits == [], str(shape_hits))
check("s-word is exactly the known nine files, 32 total",
      words[S_WORD] == S_FILES and sum(words[S_WORD].values()) == 32,
      str(words[S_WORD]))
check("c-word is exactly the known six files, 33 total",
      words[C_WORD] == C_FILES and sum(words[C_WORD].values()) == 33,
      str(words[C_WORD]))
check("c-word plural is exactly the two patches, 10 total",
      words[C_WORD + "s"] == C_PLURAL_FILES
      and sum(words[C_WORD + "s"].values()) == 10,
      str(words[C_WORD + "s"]))
check("pw spelling is exactly the known two files, 4 total",
      words[PW_WORD] == PW_FILES and sum(words[PW_WORD].values()) == 4,
      str(words[PW_WORD]))
check("this audit itself is tracked",
      "scripts/credential_shape_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/credential_shape_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/credential_shape_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
