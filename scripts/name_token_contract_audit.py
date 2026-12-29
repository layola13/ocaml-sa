#!/usr/bin/env python3
"""Audit: the extern name-token vocabulary census.

A host implementer registering the 150 @extern exits
(sunny's JS host, xiaohuoche's WASM host) reads the
names as a vocabulary: family words to group by, verb
words to dispatch on, prefixes to match. The whole
vocabulary, sa_ prefix excluded, is:

- 402 token occurrences over 172 distinct tokens;
  118 tokens occur in exactly one exit, so most of
  the vocabulary identifies nothing beyond its single
  exit, and the 54 shared tokens carry the other
  284 occurrences.
- The head is all structure, no verbs: std 32,
  fs 21, math 20, net 16, unix 14, pty 11, thr 10,
  term 9, process 8. The commonest verb-like tokens
  are set and dir at 7 each; grouping by token
  groups by layer and family, never by operation.
- No name repeats a token internally, so token
  presence in a name is a set, and a host counting
  occurrences per name never double-counts.
- Exactly two names are a token-prefix of another:
  sa_std_process_spawn inside
  sa_std_process_spawn_command_ext, and
  sa_std_net_socket_setsockopt inside
  sa_std_net_socket_setsockopt_int. A registry or
  router matching by name prefix, or truncating at
  a fixed token count, aliases exactly these pairs;
  matching must be whole-name.
- Only four family-position tokens also appear in a
  later position (fd, fs, net, unix): a token's
  position is otherwise fixed, so a host parsing
  positionally must still not assume a family word
  seen later is a family.

The full name is the only registration key; the
vocabulary is documentation. This audit pins the
token distribution, the head, the prefix pairs and
the position-crossing set so a new exit coining a
token, reusing one across positions, or extending
an existing name is a visible decision.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 402 token
  occurrences excluding sa, 172 distinct tokens,
  118 singleton tokens, 54 shared tokens covering
  284 occurrences;
- token frequency distribution 1:118 2:20 3:10 4:9
  5:1 6:3 7:2 8:1 9:1 10:1 11:1 14:1 16:1 20:1
  21:1 32:1, head std:32 fs:21 math:20 net:16
  unix:14 pty:11 thr:10 term:9 process:8;
- no name repeats a token; the two prefix pairs
  pinned exact;
- family-position tokens also appearing later are
  exactly fd, fs, net, unix;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/name_token_contract_audit.py
"""

import collections
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]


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


main_ml = read_text("bin/main.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

decls = re.findall(
    r"^@extern (sa_[a-z0-9_]+)\(([^)]*)\)\s*->\s*([a-z0-9]+)",
    main_ml, re.M)
check("150 extern declarations", len(decls) == 150, str(len(decls)))

names = [n for n, p, r in decls]
token_lists = [n.split("_")[1:] for n in names]

occurrences = sum(len(t) for t in token_lists)
presence = collections.Counter()
for toks in token_lists:
    presence.update(set(toks))

check("402 token occurrences, 172 distinct tokens",
      occurrences == 402 and len(presence) == 172,
      "%d occ, %d distinct" % (occurrences, len(presence)))
check("118 singleton tokens, 54 shared covering 284",
      sum(1 for v in presence.values() if v == 1) == 118
      and sum(1 for v in presence.values() if v > 1) == 54
      and sum(v for v in presence.values() if v > 1) == 284,
      str(collections.Counter(presence.values())))

freq = collections.Counter(presence.values())
check("token frequency distribution pinned",
      dict(freq) == {1: 118, 2: 20, 3: 10, 4: 9, 5: 1, 6: 3,
                     7: 2, 8: 1, 9: 1, 10: 1, 11: 1, 14: 1,
                     16: 1, 20: 1, 21: 1, 32: 1},
      str(sorted(freq.items())))
check("token head std:32 fs:21 math:20 net:16 unix:14",
      presence["std"] == 32 and presence["fs"] == 21
      and presence["math"] == 20 and presence["net"] == 16
      and presence["unix"] == 14 and presence["pty"] == 11
      and presence["thr"] == 10 and presence["term"] == 9
      and presence["process"] == 8,
      str(presence.most_common(9)))

check("no name repeats a token",
      all(len(t) == len(set(t)) for t in token_lists),
      str([n for n, t in zip(names, token_lists)
           if len(t) != len(set(t))]))

prefix_pairs = sorted((a, b) for a in names for b in names
                      if b.startswith(a + "_"))
check("exactly two name-prefix pairs pinned",
      prefix_pairs == [
          ("sa_std_net_socket_setsockopt",
           "sa_std_net_socket_setsockopt_int"),
          ("sa_std_process_spawn",
           "sa_std_process_spawn_command_ext")],
      str(prefix_pairs))

family_pos = set(t[0] for t in token_lists)
later = set()
for toks in token_lists:
    later.update(toks[1:])
check("family tokens also appearing later: fd fs net unix",
      sorted(family_pos & later) == ["fd", "fs", "net", "unix"],
      str(sorted(family_pos & later)))

check("README index lists name token audit",
      "scripts/name_token_contract_audit.py" in readme)
check("ci.yml runs name token audit",
      "python3 scripts/name_token_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
