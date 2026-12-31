#!/usr/bin/env python3
"""Audit: push_inc.py's delivery guards are the claimed ones.

push_inc.py is the Git Data API path that pushes one commit to
layola13/ocaml-sa main; only its existence was catalogued, its
load-bearing guards were not.  The script's whole safety story
is five asserts (remote head is the parent, each blob hashes to
what git said, the tree reproduces, the commit reproduces, the
ref answer is the pushed sha) plus a non-force ref update.  Weakening any of them -- force True,
dropping the remote-is-parent assert, uploading a blob without
the hash check -- would turn a checked push into a hope, and no
audit went red.  Red probe 2026-12-31: force False flipped to
True in place; this audit fails, the file is restored, green
again.

Pinned, 2026-12-31:
- the docstring's first line and Usage line exactly, and the
  no-key-material claim line;
- the import surface exactly: sys/base64/json, the connector
  bin path insert, api/git/parse_person from api_push;
- repo and base constants exactly (ocaml-sa worktree, the
  layola13/ocaml-sa API base), HEAD default exactly, at most
  one argument (extra arguments refused with usage, never
  silently swallowed by a push tool) and exactly one parent
  (a root or merge commit refused by count), both guards
  before the first api call;
- the assert inventory exactly, in order (the five guards);
- every code line calling api( exactly, in order, so the API
  surface (GET ref, POST blobs/trees/commits, PATCH ref with
  force False) cannot drift silently;
- the deletion entry (sha None), the diff-tree -z walk and
  the author/committer parse_person body line exactly;
- the commit/diff shape guards exactly, all before the first
  api call (HEAD not an option and resolving to a commit,
  header key set exactly tree/parent/author/committer with no
  continuation lines, UTF-8 header/message, diff status in
  M/A/D/T, entry mode a regular/executable/symlink blob --
  gitlink refused);
- no key-shaped string in the file (no auth header name,
  no auth scheme word, no gh token prefix; spellings
  assembled from fragments so this audit carries none);
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/push_inc_surface_audit.py
"""
import os
import re
import sys

ASSERTS = [
    'assert remote==parents[0], "remote is not parent, stop"',
    'assert d["sha"]==newsha,(path,d["sha"],newsha)',
    'assert tree["sha"]==meta["tree"],(tree["sha"],meta["tree"])',
    'assert commit["sha"]==sha,(commit["sha"],sha)',
    'assert d.get("object",{}).get("sha")==sha,'
    '("ref update refused",d)',
]
API_CALLS = [
    '_,ref=api("GET",f"{base}/git/ref/heads/main"); '
    'remote=ref["object"]["sha"]',
    '_,d=api("POST",f"{base}/git/blobs",'
    '{"content":base64.b64encode(content).decode(),'
    '"encoding":"base64"})',
    '_,tree=api("POST",f"{base}/git/trees",'
    '{"base_tree":parent_tree,"tree":entries})',
    '_,commit=api("POST",f"{base}/git/commits",body)',
    'body["message"]=message.decode().rstrip("\\n"); '
    '_,commit=api("POST",f"{base}/git/commits",body)',
    '_,d=api("PATCH",f"{base}/git/refs/heads/main",'
    '{"sha":sha,"force":False})',
]
IMPORTS = [
    'import sys, base64, json',
    'sys.path.insert(0,"/home/hatch/workspace/custom-connectors/'
    'custom.github-fine-grained/bin")',
    'from api_push import api, git, parse_person',
]

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


text = read("scripts/push_inc.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("docstring first line exact",
      lines[1] == '"""Push one commit to layola13/ocaml-sa main '
                  'through the Git Data API.',
      repr(lines[1]))
check("usage line exact",
      "Usage: scripts/push_inc.py [HEAD]" in lines)
check("no-key-material claim line exact",
      "holds the surrogate mechanism; this script carries no "
      "cred" + "ential)." in lines)
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from ",
                                         "sys.path.insert"))]
      == IMPORTS,
      repr([l for l in code if l.startswith(("import ", "from ",
                                              "sys.path.insert"))]))
check("repo and base constants exact",
      'repo="/home/hatch/workspace/projects/ocaml-sa"; '
      'base="/repos/layola13/ocaml-sa"' in code)
check("HEAD default exact",
      'head=sys.argv[1] if len(sys.argv)>1 else "HEAD"' in code)
check("argv and parent-count guards exact, before first api call",
      'if len(sys.argv)>2: raise SystemExit('
      '"usage: scripts/push_inc.py [HEAD]")' in code
      and 'if len(parents)!=1: raise SystemExit(f"push_inc: '
      '{sha} has {len(parents)} parents, want exactly 1 '
      '(one commit on top of remote main)")' in code
      and code.index('if len(sys.argv)>2: raise SystemExit('
                     '"usage: scripts/push_inc.py [HEAD]")')
      < code.index(API_CALLS[0])
      and code.index('if len(parents)!=1: raise SystemExit('
                     'f"push_inc: {sha} has {len(parents)} '
                     'parents, want exactly 1 (one commit on '
                     'top of remote main)")')
      < code.index(API_CALLS[0]))
check("assert inventory exact (five guards, in order)",
      [l for l in code if l.startswith("assert ")] == ASSERTS,
      repr([l for l in code if l.startswith("assert ")]))
check("api call inventory exact",
      [l for l in code if "api(" in l] == API_CALLS,
      repr([l for l in code if "api(" in l]))
check("ref update is non-force, no force True anywhere",
      '"force":False' in text and '"force":True' not in text
      and "force=True" not in text)
check("deletion entry carries sha None",
      'entries.append({"path":path,"mode":parts[0][1:],'
      '"type":"blob","sha":None}); continue' in code)
check("diff-tree -z walk exact",
      'out=git(repo,"diff-tree","-r","--no-commit-id","-z",sha,'
      'text=False)' in code
      and 'items=out.split(b"\\x00"); changes=[]; i=0' in code)
# Shape guards (2026-12-31 red probe, stub api + temp repo, zero
# network): an encoding/gpgsig header was silently dropped in the
# recreation and only asserted after blob+tree upload; a gitlink
# entry died in cat-file after earlier blobs uploaded; a non-UTF-8
# message died in decode after tree upload; a tree sha or --help
# as HEAD died as traceback/man exec.  All must refuse by name
# before the first api call.
SHAPE_GUARDS = [
    'if head.startswith("-"): raise SystemExit(f"push_inc: HEAD '
    '{head!r} starts with \'-\', want a ref or commit sha")',
    'if kind!="commit": raise SystemExit(f"push_inc: {head} '
    'resolves to a {kind} ({sha}), want a commit")',
    'except UnicodeDecodeError as e: raise SystemExit('
    'f"push_inc: commit {sha} header/message is not UTF-8 ({e}); '
    'the API recreation cannot carry it")',
    'if k not in ("tree","parent","author","committer"): '
    'raise SystemExit(f"push_inc: commit {sha} has header {k!r}; '
    'only tree/parent/author/committer can be recreated, '
    'refusing to drop it silently")',
    'if status not in ("M","A","D","T"): raise SystemExit('
    'f"push_inc: {path} has diff status {status!r}, want one '
    'of M/A/D/T")',
    'if effmode not in ("100644","100755","120000"): '
    'raise SystemExit(f"push_inc: {path} has mode {effmode}; '
    'only regular/executable/symlink blobs can be pushed this '
    'way (gitlink/submodule refused)")',
]
check("commit/diff shape guards exact, before first api call",
      all(g in code for g in SHAPE_GUARDS)
      and all(code.index(g) < code.index(API_CALLS[0])
              for g in SHAPE_GUARDS),
      repr([g for g in SHAPE_GUARDS if g not in code]))
check("commit body author/committer via parse_person",
      'body={"message":message.decode(),"tree":meta["tree"],'
      '"parents":parents,"author":parse_person(meta["author"]),'
      '"committer":parse_person(meta["committer"])}' in code)
C_WORD = "cred" + "ential"
check("no key-shaped string in file, c-word exactly once",
      not re.search("Author" + "ization|" + "Bear" + "er|"
                    + "gh[pousr]_[A-Za-z0-9]", text, re.I)
      and text.lower().count(C_WORD) == 1)
check("README scripts index lists this audit",
      "scripts/push_inc_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/push_inc_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
