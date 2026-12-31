#!/usr/bin/env python3
"""Create a GitHub tag + release through the fine-grained token API.

The token lives in secure storage and only reaches api.github.com as
a surrogate (same mechanism as api_push.py), so this script carries
no credential. It creates the release with an explicit target commit,
which is also what creates the tag, and it refuses to move an
existing tag: if the tag already points somewhere else, the script
says so and stops. An API error is printed verbatim, never downgraded
to a silent local tag.

Usage: github_release.py owner/repo v0.1.1 <commit-sha> <notes-file>
"""
import json
import sys
import urllib.error
import urllib.request

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request

HOST = "api.github.com"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def api(method, path, body=None):
    r = urllib.request.Request(f"https://{HOST}{path}", method=method)
    r.add_header("Accept", "application/vnd.github+json")
    r.add_header("X-GitHub-Api-Version", "2022-11-28")
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode()
        r.add_header("Content-Type", "application/json")
    add_surrogate_to_request(r, "custom.github-fine-grained", allowed_hosts=[HOST])
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(r, data=data, timeout=60) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        return e.code, {"error_body": raw}


def main():
    if len(sys.argv) != 5:
        raise SystemExit("usage: github_release.py owner/repo v0.1.1 "
                         "<commit-sha> <notes-file> (got %d arguments)"
                         % (len(sys.argv) - 1))
    repo, tag, sha, notes_path = sys.argv[1:5]
    # repo and tag are interpolated straight into API paths, so
    # their shape is part of the endpoint: a repo with extra
    # segments (layola13/ocaml-sa/../../heads/main) rewrites
    # every call, and a tag like ../../heads/main makes the
    # tag check below read the main branch ref instead -- the
    # refuse-to-move guarantee would verify a different ref
    # than the tag being created, then POST anyway.  A query
    # or fragment spelling (?x=1, #...) likewise changes what
    # the GET asks.  Refuse anything that is not exactly
    # owner/repo and a plain ref name, before any API call.
    owner, sep, name = repo.partition("/")
    if not sep or "/" in name or not owner or not name \
            or owner.startswith("-") or owner.endswith("-") \
            or name in (".", "..") \
            or any(c not in "abcdefghijklmnopqrstuvwxyz"
                   "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"
                   for c in owner) \
            or any(c not in "abcdefghijklmnopqrstuvwxyz"
                   "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"
                   for c in name):
        raise SystemExit(f"repo {repo!r} is not owner/repo; "
                         "refusing to build API paths from it")
    if not tag or tag.startswith(("-", ".", "/")) \
            or tag.endswith((".", "/", ".lock")) \
            or ".." in tag or "//" in tag or "@{" in tag \
            or any(c not in "abcdefghijklmnopqrstuvwxyz"
                   "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._/-"
                   for c in tag) \
            or any(part.startswith(".")
                   or part.endswith(".lock")
                   for part in tag.split("/")):
        raise SystemExit(f"tag {tag!r} is not a plain ref name; "
                         "refusing to build API paths from it")
    # The target must be a full commit sha, spelled out: a branch
    # name passes the existence check below just as well, and
    # target_commitish=<branch> would pin the tag to wherever the
    # branch head happens to be when the POST lands -- the exact
    # opposite of the explicit target commit this script promises.
    # A short sha is refused for the same reason: it names a
    # prefix, not the commit the caller verified.
    if len(sha) != 40 or any(c not in "0123456789abcdef" for c in sha):
        raise SystemExit(f"target {sha!r} is not a full 40-hex commit "
                         "sha; refusing to pin a tag to a branch name "
                         "or a short prefix")
    notes = open(notes_path, encoding="utf-8").read()
    # The target commit has to exist on the remote first, and the
    # answer has to be that commit: a 200 naming some other sha
    # means the check verified a different commit than the one
    # the tag would point at.
    status, data = api("GET", f"/repos/{repo}/commits/{sha}")
    if status != 200:
        raise SystemExit(f"target commit check: GET commits/{sha} -> {status}: {data}")
    if data.get("sha") != sha:
        raise SystemExit(f"target commit check: GET commits/{sha} answered "
                         f"sha {data.get('sha')!r}, not the requested "
                         "commit; refusing to create a release against "
                         "an unverified target")
    status, data = api("GET", f"/repos/{repo}/git/ref/tags/{tag}")
    if status == 200:
        existing = data.get("object", {}).get("sha")
        if existing != sha:
            raise SystemExit(f"tag {tag} already points at {existing}, not {sha}; refusing to move it")
        print(f"tag {tag} already at {sha}")
    elif status != 404:
        # Only a definite 404 means the tag is absent. Any other
        # answer (403, 5xx, ...) leaves the existing-tag question
        # open, and POSTing anyway would create the release
        # against a tag nobody verified -- the refuse-to-move
        # guarantee above would be void exactly when it matters.
        raise SystemExit(f"tag check: GET git/ref/tags/{tag} -> {status}: {data}; refusing to create a release against an unverified tag")
    status, data = api("POST", f"/repos/{repo}/releases", {
        "tag_name": tag,
        "target_commitish": sha,
        "name": f"ocaml-sa {tag}",
        "body": notes,
        "draft": False,
        "prerelease": False,
    })
    if status not in (200, 201):
        raise SystemExit(f"release creation failed: POST releases -> {status}: {json.dumps(data, ensure_ascii=False)}")
    # A 201 whose answer names another tag, or carries no id/url,
    # is not evidence this release exists where the caller thinks:
    # printing it as success would send the caller to a None url
    # for a release nobody verified.
    if data.get("tag_name") != tag or not data.get("id") \
            or not data.get("html_url"):
        raise SystemExit(f"release creation answer does not confirm tag "
                         f"{tag}: POST releases -> {status}: "
                         f"{json.dumps(data, ensure_ascii=False)}")
    print(f"release {tag} -> {data.get('html_url')} (id {data.get('id')}, target {sha})")


if __name__ == "__main__":
    main()
