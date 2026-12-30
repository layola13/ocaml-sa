#!/usr/bin/env python3
"""Audit: key-shaped strings live nowhere, key words only pinned.

The tracked tree's key-material surface was unpinned (found
2026-12-28): of 723 tracked files, no private-key header, hosting
access-key prefix, cloud access-key prefix, chat-token prefix, or
key-name spelling appears anywhere.  The neighbouring words are
confined (re-pinned 2026-12-31 after drift from later audits):
the s-word 41 times in exactly thirteen files (test fixtures,
cloexec probes, workflow token-name references, and vocabulary
censuses), the c-word 44 times in exactly twelve plus its plural
12 times in exactly four, the plain pass-word spelling 3 times in
exactly two (the cybersecurity vocabulary census and its README
mirror, naming the word as absent vocabulary, never a value),
and the pw spelling 4 times in exactly two (the Unix getpw*
surface).  url, address,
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
- the s-word in exactly the known thirteen files, 41 in total;
- the c-word in exactly the known twelve files, 44 in total, its
  plural in exactly the known four files, 12 in total;
- the plain pass-word spelling in exactly the known two files,
  3 in total;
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
PASS_WORD = "pass" + "word"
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
    r"\bbear" + "er" + r"\b",
]
S_FILES = {
    "README.md": 1,
    "bin/main.ml": 1,
    "docs/SIGNALS-BEAR.md": 1,
    "docs/UNIX-GAPS.md": 3,
    "docs/UNIX-RESULT.md": 1,
    "scripts/ocaml_cybersecurity_library_surface_audit.py": 2,
    "scripts/wasm-ci/host.test.mjs": 4,
    "scripts/workflow_surface_audit.py": 2,
    "stdlib/unix.ml": 1,
    "test/aes_gcm.py": 2,
    "test/corpus/58_polyvariant_modules.ml": 11,
    "test/unix/10_cloexec.ml": 8,
    "test/unix/21_exec.ml": 4,
}
C_FILES = {
    "README.md": 2,
    "docs/UNIX-GAPS.md": 2,
    "patches/komodo192-v74.patch": 14,
    "patches/komodo194-v75.patch": 14,
    "scripts/github_release.py": 1,
    "scripts/ocaml_cybersecurity_library_surface_audit.py": 2,
    "scripts/ocaml_human_resources_recruitment_library_surface_audit.py": 3,
    "scripts/ocaml_unix_surface_audit.py": 2,
    "scripts/process_control_contract_audit.py": 1,
    "scripts/push_inc.py": 1,
    "scripts/wasm-ci/host.mjs": 1,
    "stdlib/unix.ml": 1,
}
C_PLURAL_FILES = {
    "patches/komodo192-v74.patch": 5,
    "patches/komodo194-v75.patch": 5,
    "scripts/ocaml_human_resources_recruitment_library_surface_audit.py": 1,
    "scripts/ocaml_unix_surface_audit.py": 1,
}
PASS_FILES = {
    "README.md": 1,
    "scripts/ocaml_cybersecurity_library_surface_audit.py": 2,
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
words = {S_WORD: {}, C_WORD: {}, C_WORD + "s": {}, PW_WORD: {},
         PASS_WORD: {}}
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
check("s-word is exactly the known thirteen files, 41 total",
      words[S_WORD] == S_FILES and sum(words[S_WORD].values()) == 41,
      str(words[S_WORD]))
check("c-word is exactly the known twelve files, 44 total",
      words[C_WORD] == C_FILES and sum(words[C_WORD].values()) == 44,
      str(words[C_WORD]))
check("c-word plural is exactly the known four files, 12 total",
      words[C_WORD + "s"] == C_PLURAL_FILES
      and sum(words[C_WORD + "s"].values()) == 12,
      str(words[C_WORD + "s"]))
check("plain pass-word spelling is exactly the known two files, 3 total",
      words[PASS_WORD] == PASS_FILES
      and sum(words[PASS_WORD].values()) == 3,
      str(words[PASS_WORD]))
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
