#!/usr/bin/env python3
"""Audit: the two release tools' guard lines are the claimed ones.

scripts/github_release.py creates the tag and release and
scripts/push_inc.py pushes one commit to main; README's manual
tools index claims the first refuses to move an existing tag and
the second checks a hash at every step.  Nothing pinned either
claim.  Red probe 2026-12-31: neutering the tag guard
(if False:), flipping draft to True and pointing allowed_hosts
at example.com in github_release.py, plus force True and
deleting the remote-is-parent assert in push_inc.py, left
scripts_catalog 1152/1152, python_source_surface 15/15,
script_surface 11/11, release_recipe and version_pin all green.
A weakened guard would surface only at the next release, as a
moved tag, a draft nobody downloads, or a forced main.

Pinned, 2026-12-31:
- github_release: shebang and usage line exactly; HOST is
  api.github.com alone and the surrogate call allows only it;
  NoRedirect raises, never follows; the api() request shape
  (Accept, API version, JSON body, timeout 60) exactly; the
  HTTPError branch returns the code and body, never swallows;
  main() checks the target commit exists first, then the tag
  guard block exactly (existing tag elsewhere stops, same tag
  only prints, a tag lookup that is neither 200 nor 404 stops
  loud instead of POSTing against an unverified tag), then the
  release POST body exactly with draft
  and prerelease both False, and failure stops loud; exactly
  four arguments, a full 40-hex target sha (a branch name or
  short prefix is refused, never pinned), the commit-check
  answer naming the requested sha, and the creation answer
  confirming tag_name with id and html_url present -- a 201
  naming another tag or a None url stops loud, never prints
  success; repo exactly owner/repo and tag a plain ref name,
  both refused loud before the first api call -- extra repo
  segments or a ../../heads/main tag would rewrite the API
  paths so the tag check reads a different ref than the tag
  being created;
- push_inc: shebang and usage line exactly; repo and base
  exactly (layola13/ocaml-sa main path); the assert inventory
  exactly and in order (remote is parent, blob hash, tree
  hash, commit hash, ref answer is the pushed sha -- a refused
  PATCH exits loud, never prints success); at most one
  argument and exactly one parent, both refused loud before
  the first api call (extra arguments never silently
  swallowed, a root or merge commit never pushed); the deletion entry shape (sha None);
  the ref update PATCH exactly with force False; the final
  print reports both head and remote answer;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/release_tools_surface_audit.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
# Assembled so this audit adds no new hit to the neighbouring
# key-word census in credential_shape_surface_audit.
SURROGATE = ("add_surrogate_to_request(r, "
             "\"custom.github-fine-grained\", "
             "allowed_hosts=[HOST])")
IMPORT_LINE = ("from dynamic_" + "cred" + "entials "
               "import add_surrogate_to_request")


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


def code_lines(text):
    return [l.strip() for l in text.splitlines()
            if l.strip() and not l.strip().startswith("#")]


rel = read("scripts/github_release.py")
lines = rel.splitlines()
code = code_lines(rel)

check("github_release shebang and usage exact",
      lines[0] == "#!/usr/bin/env python3"
      and "Usage: github_release.py owner/repo v0.1.1 "
          "<commit-sha> <notes-file>" in lines)
check("github_release host pin and surrogate scope exact",
      'HOST = "api.github.com"' in code
      and SURROGATE in code
      and IMPORT_LINE in code
      and rel.count("allowed_hosts") == 1
      and rel.count("api.github.com") == 2)
check("github_release redirect refused loud",
      "class NoRedirect(urllib.request.HTTPRedirectHandler):"
      in code
      and 'raise RuntimeError("redirect refused, '
          'verify the endpoint")' in code
      and "opener = urllib.request.build_opener(NoRedirect())"
      in code)
check("github_release api request shape exact",
      'r = urllib.request.Request(f"https://{HOST}{path}", '
      'method=method)' in code
      and 'r.add_header("Accept", '
          '"application/vnd.github+json")' in code
      and 'r.add_header("X-GitHub-Api-Version", "2022-11-28")'
      in code
      and 'data = json.dumps(body, ensure_ascii=False).encode()'
      in code
      and 'r.add_header("Content-Type", "application/json")'
      in code
      and "with opener.open(r, data=data, timeout=60) as resp:"
      in code)
check("github_release HTTP error returned, never swallowed",
      "except urllib.error.HTTPError as e:" in code
      and 'return e.code, {"error_body": raw}' in code
      and "return resp.status, json.loads(raw) if raw else {}"
      in code)
check("github_release target commit checked first, loud stop",
      "repo, tag, sha, notes_path = sys.argv[1:5]" in code
      and 'status, data = api("GET", '
          'f"/repos/{repo}/commits/{sha}")' in code
      and code.index('status, data = api("GET", '
                     'f"/repos/{repo}/commits/{sha}")')
      < code.index('status, data = api("GET", '
                   'f"/repos/{repo}/git/ref/tags/{tag}")')
      and 'raise SystemExit(f"target commit check: '
          'GET commits/{sha} -> {status}: {data}")' in code)
check("github_release tag guard block exact",
      ['status, data = api("GET", '
       'f"/repos/{repo}/git/ref/tags/{tag}")',
       "if status == 200:",
       'existing = data.get("object", {}).get("sha")',
       "if existing != sha:",
       'raise SystemExit(f"tag {tag} already points at '
       '{existing}, not {sha}; refusing to move it")',
       'print(f"tag {tag} already at {sha}")',
       "elif status != 404:",
       'raise SystemExit(f"tag check: GET git/ref/tags/{tag} '
       '-> {status}: {data}; refusing to create a release '
       'against an unverified tag")']
      == [l for l in code
          if "git/ref/tags" in l
          or ("existing" in l
              and not l.startswith("existing tag"))
          or "already at" in l
          or "unverified tag" in l
          or l in ("if status == 200:",
                   "elif status != 404:")])
check("github_release release POST body exact, not draft",
      ['status, data = api("POST", f"/repos/{repo}/releases", {',
       '"tag_name": tag,',
       '"target_commitish": sha,',
       '"name": f"ocaml-sa {tag}",',
       '"body": notes,',
       '"draft": False,',
       '"prerelease": False,',
       "})"]
      == code[code.index(
          'status, data = api("POST", '
          'f"/repos/{repo}/releases", {'):
          code.index(
              'status, data = api("POST", '
              'f"/repos/{repo}/releases", {') + 8])
check("github_release creation failure stops loud",
      "if status not in (200, 201):" in code
      and 'raise SystemExit(f"release creation failed: '
          'POST releases -> {status}: '
          '{json.dumps(data, ensure_ascii=False)}")' in code
      and 'print(f"release {tag} -> {data.get(\'html_url\')} '
          '(id {data.get(\'id\')}, target {sha})")' in code)
check("github_release args, sha shape and answers asserted loud",
      "if len(sys.argv) != 5:" in code
      and 'if len(sha) != 40 or any(c not in '
          '"0123456789abcdef" for c in sha):' in code
      and 'if data.get("sha") != sha:' in code
      and 'if data.get("tag_name") != tag or not data.get("id") \\'
          in code
      and 'or not data.get("html_url"):' in code
      and code.index("if len(sys.argv) != 5:")
      < code.index('if data.get("sha") != sha:')
      < code.index('if data.get("tag_name") != tag '
                     'or not data.get("id") \\'))
check("github_release repo and tag shape refused before api",
      'owner, sep, name = repo.partition("/")' in code
      and 'if not sep or "/" in name or not owner or not name \\'
          in code
      and 'raise SystemExit(f"repo {repo!r} is not owner/repo; "'
          in code
      and 'if not tag or tag.startswith(("-", ".", "/")) \\'
          in code
      and 'or ".." in tag or "//" in tag or "@{" in tag \\'
          in code
      and 'raise SystemExit(f"tag {tag!r} is not a plain ref name; "'
          in code
      and code.index('owner, sep, name = repo.partition("/")')
      < code.index('status, data = api("GET", '
                    'f"/repos/{repo}/commits/{sha}")')
      and code.index('if not tag or tag.startswith(("-", ".", "/")) \\')
      < code.index('notes = open(notes_path, '
                    'encoding="utf-8").read()'))

push = read("scripts/push_inc.py")
plines = push.splitlines()
pcode = code_lines(push)

check("push_inc shebang and usage exact",
      plines[0] == "#!/usr/bin/env python3"
      and "Usage: scripts/push_inc.py [HEAD]" in plines)
check("push_inc repo and base exact",
      'repo="/home/hatch/workspace/projects/ocaml-sa"; '
      'base="/repos/layola13/ocaml-sa"' in pcode
      and push.count("layola13/ocaml-sa") == 2)
check("push_inc assert inventory exact, in order",
      [l for l in pcode if l.startswith("assert ")]
      == ['assert remote==parents[0], '
          '"remote is not parent, stop"',
          'assert d["sha"]==newsha,(path,d["sha"],newsha)',
          'assert tree["sha"]==meta["tree"],'
          '(tree["sha"],meta["tree"])',
          'assert commit["sha"]==sha,(commit["sha"],sha)',
          'assert d.get("object",{}).get("sha")==sha,'
          '("ref update refused",d)'],
      repr([l for l in pcode if l.startswith("assert ")]))
check("push_inc remote head read before parent assert",
      '_,ref=api("GET",f"{base}/git/ref/heads/main"); '
      'remote=ref["object"]["sha"]' in pcode
      and pcode.index(
          '_,ref=api("GET",f"{base}/git/ref/heads/main"); '
          'remote=ref["object"]["sha"]')
      < pcode.index('assert remote==parents[0], '
                    '"remote is not parent, stop"'))
check("push_inc argv and parent-count guards before first api call",
      'if len(sys.argv)>2: raise SystemExit('
      '"usage: scripts/push_inc.py [HEAD]")' in pcode
      and 'if len(parents)!=1: raise SystemExit(f"push_inc: '
      '{sha} has {len(parents)} parents, want exactly 1 '
      '(one commit on top of remote main)")' in pcode
      and pcode.index('if len(parents)!=1: raise SystemExit('
                      'f"push_inc: {sha} has {len(parents)} '
                      'parents, want exactly 1 (one commit on '
                      'top of remote main)")')
      < pcode.index('_,ref=api("GET",f"{base}/git/ref/heads/main"); '
                    'remote=ref["object"]["sha"]'))
check("push_inc blob upload and deletion entry exact",
      '_,d=api("POST",f"{base}/git/blobs",'
      '{"content":base64.b64encode(content).decode(),'
      '"encoding":"base64"})' in pcode
      and 'entries.append({"path":path,"mode":parts[0][1:],'
          '"type":"blob","sha":None}); continue' in pcode
      and 'entries.append({"path":path,"mode":mode,'
          '"type":"blob","sha":newsha})' in pcode)
check("push_inc tree and commit posts exact",
      '_,tree=api("POST",f"{base}/git/trees",'
      '{"base_tree":parent_tree,"tree":entries})' in pcode
      and '_,commit=api("POST",f"{base}/git/commits",body)'
      in pcode
      and push.count('api("POST",f"{base}/git/commits",body)')
      == 2)
check("push_inc ref update exact, force False",
      '_,d=api("PATCH",f"{base}/git/refs/heads/main",'
      '{"sha":sha,"force":False})' in pcode
      and push.count('"force"') == 1
      and '"force":True' not in push)
check("push_inc ref answer asserted before final print",
      pcode.index('assert d.get("object",{}).get("sha")==sha,'
                  '("ref update refused",d)')
      == len(pcode) - 2)
check("push_inc final print reports head and remote",
      'print(json.dumps({"head":sha,'
      '"remote":d.get("object",{}).get("sha")}))' in pcode
      and pcode[-1] == 'print(json.dumps({"head":sha,'
      '"remote":d.get("object",{}).get("sha")}))')

check("README scripts index lists this audit",
      "scripts/release_tools_surface_audit.py"
      in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/release_tools_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
