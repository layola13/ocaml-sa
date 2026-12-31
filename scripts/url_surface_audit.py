#!/usr/bin/env python3
"""Audit: outbound links live only in the pinned files and hosts.

The tracked tree's link surface was unpinned (found 2026-12-28):
of 1084 tracked files, a scheme-bearing link appears in exactly
15 -- README and the three workflows (github.com clone and
release links), scripts/setup-toolchain.sh (the ubuntu archive
mirror), scripts/github_release.py (a templated host), audits
pinning those workflow/toolchain lines verbatim, a wasm-browser
query test fixture naming example.com, and the literature links
inside vendored libraries/notty and libraries/uutf plus upstream
stdlib bytes and filename.  The literal hosts are exactly twenty,
plain (unencrypted) links sit only in the vendored docs, upstream
filename, the toolchain mirror and the audit pinning it, and the git-at, ssh, ftp and websocket
spellings appear nowhere.  The network reach of this tree is a
drawn boundary: a fresh link landing in own source or CI widens
the outbound surface, and nothing pinned it, so it would surface
only at review, or at a real build behind the memory gate, later
still.

The scheme spellings are assembled from fragments below so this
audit's own text carries none of them and the census can include
the audit itself without a self-exemption.

Pinned, 2026-12-28 (counts include this audit itself):
- tracked census at least 1084 (index paths, so an untracked
  scratch file cannot pad or trip the counts);
- scheme-bearing files are exactly the known 15, with exact
  per-file occurrence counts;
- literal hosts are exactly the known twenty, and github.com
  is named exactly twenty times;
- plain links appear in exactly the known six files;
- the git-at, ssh, ftp and websocket spellings appear nowhere;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/url_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
SEP = ":" + "/" * 2
PLAIN = "ht" + "tp"
SECURE = PLAIN + "s"
SCHEME = re.compile(r"\b(%s|%s)%s" % (SECURE, PLAIN, re.escape(SEP)))
HOST = re.compile(r"\b(?:%s|%s)%s([A-Za-z0-9.-]+)"
                  % (SECURE, PLAIN, re.escape(SEP)))
EXPECTED = {
    ".github/workflows/ci.yml": 1,
    ".github/workflows/ococ-release.yml": 2,
    ".github/workflows/ococ-wasm-v2-probe.yml": 2,
    "README.md": 8,
    "libraries/notty/notty.mli": 12,
    "libraries/notty/notty_grapheme_cluster.ml": 3,
    "libraries/uutf/uutf.mli": 20,
    "scripts/github_release.py": 1,
    "scripts/release_tools_surface_audit.py": 1,
    "scripts/setup-toolchain.sh": 3,
    "scripts/setup_toolchain_sh_surface_audit.py": 3,
    "scripts/wasm-browser/query.test.mjs": 2,
    "scripts/workflow_surface_audit.py": 7,
    "stdlib/bytes.ml": 1,
    "stdlib/filename.ml": 6,
}
PLAIN_FILES = {
    "libraries/notty/notty.mli",
    "libraries/notty/notty_grapheme_cluster.ml",
    "libraries/uutf/uutf.mli",
    "scripts/setup-toolchain.sh",
    "scripts/setup_toolchain_sh_surface_audit.py",
    "stdlib/filename.ml",
}
HOSTS = {
    "azure.archive.ubuntu.com",
    "blogs.msdn.microsoft.com",
    "caml.inria.fr",
    "docs.microsoft.com",
    "erratique.ch",
    "example.com",
    "gist.github.com",
    "github.com",
    "hsivonen.fi",
    "invisible-island.net",
    "pubs.opengroup.org",
    "ss64.com",
    "stackoverflow.com",
    "tools.ietf.org",
    "unicode.org",
    "upload.wikimedia.org",
    "www.ecma-international.org",
    "www.iana.org",
    "www.ietf.org",
    "www.unicode.org",
}
OTHER = ["git" + "@", "ss" + "h" + SEP, "ft" + "p" + SEP,
         "ws" + SEP, "wss" + SEP]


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

check("tracked census at least 1084", len(tracked) >= 1084,
      "%d tracked" % len(tracked))

found = {}
plain = set()
hosts = collections.Counter()
other = []
for path in tracked:
    text = read(path)
    n = len(SCHEME.findall(text))
    if n:
        found[path] = n
    if re.search(r"\b%s%s" % (PLAIN, re.escape(SEP)), text):
        plain.add(path)
    hosts.update(HOST.findall(text))
    for spelling in OTHER:
        if spelling in text:
            other.append((path, spelling))

check("scheme-bearing files are exactly the known 15",
      found == EXPECTED, str(found))
check("literal hosts are exactly the known twenty",
      set(hosts) == HOSTS, str(sorted(hosts)))
check("github.com is named exactly twenty times",
      hosts["github.com"] == 20, str(hosts["github.com"]))
check("plain links appear in exactly the known six files",
      plain == PLAIN_FILES, str(sorted(plain)))
check("git-at, ssh, ftp and websocket spellings appear nowhere",
      other == [], str(other))
check("this audit itself is tracked",
      "scripts/url_surface_audit.py" in tracked)

readme = read("README.md")
ci = read(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/url_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/url_surface_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
