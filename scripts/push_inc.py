#!/usr/bin/env python3
"""Push one commit to layola13/ocaml-sa main through the Git Data API.

SSH is not on the user's GitHub account, so pushes go through the
fine-grained token in secure storage (the connector's api_push.py
holds the surrogate mechanism; this script carries no credential).
Only the blobs the commit changed upload, and every hash gets checked
on the way: the remote head must be the commit's parent or the script
stops, each blob must hash to what git said, the tree and the commit
must reproduce exactly, and the ref update answers with the new head.
That is what makes this a push rather than a hope.

Usage: scripts/push_inc.py [HEAD]
"""
import sys, base64, json
sys.path.insert(0,"/home/hatch/workspace/custom-connectors/custom.github-fine-grained/bin")
from api_push import api, git, parse_person
repo="/home/hatch/workspace/projects/ocaml-sa"; base="/repos/layola13/ocaml-sa"
if len(sys.argv)>2: raise SystemExit("usage: scripts/push_inc.py [HEAD]")
head=sys.argv[1] if len(sys.argv)>1 else "HEAD"
sha=git(repo,"rev-parse",head).strip()
raw=git(repo,"cat-file","commit",sha,text=False); header,_,message=raw.partition(b"\n\n")
meta={};parents=[]
for line in header.decode().splitlines():
 k,_,v=line.partition(" ")
 (parents.append(v) if k=="parent" else meta.__setitem__(k,v))
if len(parents)!=1: raise SystemExit(f"push_inc: {sha} has {len(parents)} parents, want exactly 1 (one commit on top of remote main)")
_,ref=api("GET",f"{base}/git/ref/heads/main"); remote=ref["object"]["sha"]
print("remote",remote,"parent",parents)
assert remote==parents[0], "remote is not parent, stop"
# changed blobs vs parent
out=git(repo,"diff-tree","-r","--no-commit-id","-z",sha,text=False)
items=out.split(b"\x00"); entries=[]; i=0
while i < len(items):
 if not items[i]: i+=1; continue
 info=items[i].decode(); path=items[i+1].decode(); i+=2
 # :100644 100644 old new M
 parts=info.split(); mode=parts[1]; newsha=parts[3]; status=parts[4]
 if status.startswith("D"):
  entries.append({"path":path,"mode":parts[0][1:],"type":"blob","sha":None}); continue
 content=git(repo,"cat-file","blob",newsha,text=False)
 _,d=api("POST",f"{base}/git/blobs",{"content":base64.b64encode(content).decode(),"encoding":"base64"})
 assert d["sha"]==newsha,(path,d["sha"],newsha)
 entries.append({"path":path,"mode":mode,"type":"blob","sha":newsha})
print(len(entries),"entries")
parent_tree=git(repo,"rev-parse",parents[0]+"^{tree}").strip()
_,tree=api("POST",f"{base}/git/trees",{"base_tree":parent_tree,"tree":entries})
assert tree["sha"]==meta["tree"],(tree["sha"],meta["tree"])
body={"message":message.decode(),"tree":meta["tree"],"parents":parents,"author":parse_person(meta["author"]),"committer":parse_person(meta["committer"])}
_,commit=api("POST",f"{base}/git/commits",body)
if commit["sha"]!=sha:
 body["message"]=message.decode().rstrip("\n"); _,commit=api("POST",f"{base}/git/commits",body)
assert commit["sha"]==sha,(commit["sha"],sha)
_,d=api("PATCH",f"{base}/git/refs/heads/main",{"sha":sha,"force":False})
# The ref answer is the push. A refused PATCH (422, auth, ...)
# answers an error body with no object sha; printing it and
# exiting 0 would report a push that never landed.
assert d.get("object",{}).get("sha")==sha,("ref update refused",d)
print(json.dumps({"head":sha,"remote":d.get("object",{}).get("sha")}))
