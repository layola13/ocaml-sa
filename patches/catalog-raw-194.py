#!/usr/bin/env python3
"""Catalog raw cut for ococ 0.1.194 packaging: delete the bundled
snapshot blob (catalog_snapshot.ml stubbed), raw-embed the catalog
Marshal payload (no base64), raw-embed openapi/web_shell gzip.
The only bundled catalog copy left is catalog_marshal.ml's raw
payload; schema/digest/shape/count checks stay.

Usage: catalog-raw-194.py OCOC_SRC_DIR
  OCOC_SRC_DIR is the flattened 194 tree AFTER
  patches/komodo194-v75.patch has been applied (see README
  quick-start step 5). Operates in place. Not idempotent: a second
  run fails loudly on the first missing anchor, by design.
Fails loudly on any mismatch; prints byte accounting.

Verified 2026-12-25 (evidence komodo-evidence/catalog-raw-2026-12-25):
density strip 103.72MB -> 102,597,000B, about -1.12MB; --version,
models list and serve smoke green. If lion updates the catalog
snapshot, the payload md5 assert below trips: regenerate
catalog_marshal.ml upstream-side first, then update the pinned
hashes here -- do not just re-pin blindly."""
import base64, hashlib, re, sys
from pathlib import Path

if len(sys.argv) != 2:
    sys.exit("usage: catalog-raw-194.py OCOC_SRC_DIR")
ROOT = Path(sys.argv[1])
assert (ROOT / "catalog_marshal.ml").is_file(), ROOT

def chunks(text, name):
    m = re.search(rf"let {name} =\n  String\.concat \"\"\n    \[(.*?)\n    \]", text, re.S)
    assert m, name
    return "".join(re.findall(r'"([^"]*)"', m.group(1)))

def raw_literal(data, per=100):
    lines = []
    for i in range(0, len(data), per):
        lines.append('      "' + "".join(f"\\x{b:02x}" for b in data[i:i+per]) + '";')
    return "  String.concat \"\"\n    [\n" + "\n".join(lines) + "\n    ]"

# --- catalog_marshal.ml: payload_base64 -> payload raw, drop b64 decode ---
p = ROOT / "catalog_marshal.ml"
t = p.read_text()
b64 = chunks(t, "payload_base64")
payload = base64.b64decode(b64)
md5 = hashlib.md5(payload).hexdigest()
assert md5 == "e78c92b9dd70f608db0a73cd316469c2", md5
head = t[:t.index("let payload_base64")]
tail = t[t.index("(* Bytes-direct base64 decode"):]
tail = """let decode_payload ~schema_expected ~shape_ok payload =
  if schema <> schema_expected then
    Error
      (Printf.sprintf
         "schema %s, expected %s (regenerate catalog_marshal.ml)" schema
         schema_expected)
  else if Digest.to_hex (Digest.string payload) <> payload_md5 then
    Error "payload digest mismatch (corrupted embedded marshal)"
  else
    try
      let catalog, date_costs =
        (Marshal.from_string payload 0
          : Models_catalog.catalog * Models_catalog.date_cost list)
      in
      let models =
        List.fold_left
          (fun acc (snapshot : Models_catalog.snapshot) ->
            acc + List.length snapshot.models)
          0 catalog
      in
      if catalog = [] || not (shape_ok catalog) then
        Error "catalog shape check failed"
      else if
        List.length catalog <> provider_count
        || models <> model_count
        || List.length date_costs <> date_cost_count
      then
        Error
          (Printf.sprintf
             "counts %d providers/%d models/%d date costs, expected %d/%d/%d"
             (List.length catalog) models (List.length date_costs)
             provider_count model_count date_cost_count)
      else Ok (catalog, date_costs)
    with exn -> Error ("unmarshal failed: " ^ Printexc.to_string exn)

let decode ~schema_expected ~shape_ok =
  decode_payload ~schema_expected ~shape_ok payload
"""
head = head.replace(
    "   Regenerate whenever catalog_snapshot.ml changes or the decoded\n",
    "   catalog_snapshot.ml is stubbed out in this build (the snapshot\n"
    "   blob is deleted; this payload is the only bundled copy, raw-\n"
    "   embedded, no base64). Regenerate whenever the upstream snapshot\n"
    "   changes or the decoded\n")
head = head.replace(
    "   cache schema in catalog_fetch.ml is bumped (any shape change in\n"
    "   types reachable from Models_catalog.catalog): decode below\n"
    "   rejects a schema or snapshot-digest mismatch, a payload digest\n"
    "   mismatch, a bad shape or wrong counts, and the caller falls\n"
    "   back loudly to the original bundled decode. The payload digest\n",
    "   cache schema in catalog_fetch.ml is bumped (any shape change in\n"
    "   types reachable from Models_catalog.catalog): decode below\n"
    "   rejects a schema mismatch, a payload digest mismatch, a bad\n"
    "   shape or wrong counts, and the caller then has NO bundled\n"
    "   catalog (populate falls to file/cache/fetch), so packaging\n"
    "   must gate on regeneration. The payload digest\n")
new = head + "let payload =\n" + raw_literal(payload) + "\n\n" + tail
p.write_text(new)
print(f"catalog_marshal: b64 {len(b64)} -> raw {len(payload)} save {len(b64)-len(payload)}")

# --- catalog_snapshot.ml: stub ---
p = ROOT / "catalog_snapshot.ml"
old = p.read_text()
snap_b64 = chunks(old, "gzip_base64")
p.write_text(
    "(* Stub: the bundled snapshot blob is deleted in this build.\n"
    "   The only bundled catalog copy is the raw Marshal payload in\n"
    "   catalog_marshal.ml (snapshot_base64_md5 there records which\n"
    "   upstream snapshot it was generated from: raw sha256\n"
    "   fa6427f9e0561e5de499b8609d903f5d8bd2e9537efb0dd1cb3fca5254c0cbe0,\n"
    "   raw 10989488 bytes). If lion updates the snapshot, the patch\n"
    "   hunk on this file conflicts loudly: regenerate\n"
    "   catalog_marshal.ml, then re-stub. *)\n\n"
    "let raw_length = 0\n\nlet gzip_base64 = \"\"\n")
print(f"catalog_snapshot: b64 {len(snap_b64)} -> 0 save {len(snap_b64)}")

# --- catalog_fetch.ml: Embedded variant ---
p = ROOT / "catalog_fetch.ml"
t = p.read_text()
subs = [
    ("  | Raw_gzip_base64 of string\n",
     "  | Raw_gzip_base64 of string\n  | Embedded of string (* cache-key material; payload in Catalog_marshal *)\n"),
    ("    bundled = Some (Raw_gzip_base64 Catalog_snapshot.gzip_base64);",
     "    bundled = Some (Embedded Catalog_marshal.snapshot_base64_md5);"),
    ("let decode_bundled = function\n",
     "let decode_bundled = function\n  | Embedded _ -> None\n"),
    ("""  | Raw_gzip_base64 encoded ->
      Json.Object [ ("rawGzipBase64", Json.String encoded) ]""",
     """  | Raw_gzip_base64 encoded ->
      Json.Object [ ("rawGzipBase64", Json.String encoded) ]
  | Embedded key -> Json.Object [ ("embedded", Json.String key) ]"""),
    ("let embedded_bundled_catalog options encoded =",
     "let embedded_bundled_catalog options key ="),
    ("""      Catalog_marshal.decode ~schema_expected:decoded_cache_schema
        ~snapshot_base64:encoded ~shape_ok:decoded_cache_shape_ok""",
     """      Catalog_marshal.decode ~schema_expected:decoded_cache_schema
        ~shape_ok:decoded_cache_shape_ok"""),
    ("               decoded_cache_write options encoded catalog)",
     "               decoded_cache_write options key catalog)"),
    ("""        Printf.eprintf
          "catalog embedded marshal rejected: %s; falling back to \\
           bundled snapshot decode\\n%!"
          reason;""",
     """        Printf.eprintf
          "catalog embedded marshal rejected: %s; no bundled \\
           catalog in this build\\n%!"
          reason;"""),
    ("""               | Raw_gzip_base64 encoded -> (
                   match decoded_cache_read t.options encoded with
                   | Some _ as hit -> hit
                   | None -> (
                       match embedded_bundled_catalog t.options encoded with
                       | Some _ as embedded -> embedded
                       | None ->
                           let decoded = decode_bundled bundled in
                           (match decoded with
                            | Some catalog ->
                                decoded_cache_write t.options encoded
                                  catalog
                            | None -> ());
                           decoded))""",
     """               | Embedded key -> (
                   match decoded_cache_read t.options key with
                   | Some _ as hit -> hit
                   | None -> embedded_bundled_catalog t.options key)
               | Raw_gzip_base64 encoded -> (
                   match decoded_cache_read t.options encoded with
                   | Some _ as hit -> hit
                   | None ->
                       let decoded = decode_bundled bundled in
                       (match decoded with
                        | Some catalog ->
                            decoded_cache_write t.options encoded catalog
                        | None -> ());
                       decoded)"""),
]
for a, b in subs:
    assert a in t, a[:80]
    t = t.replace(a, b, 1)
assert "Catalog_snapshot" not in t
p.write_text(t)
print("catalog_fetch: Embedded variant wired")

# --- openapi/web_shell gzip raw ---
total = 0
for fname in ("openapi_snapshot.ml", "web_shell_snapshot.ml"):
    p = ROOT / fname
    t = p.read_text()
    b64 = chunks(t, "gzip_base64")
    raw = base64.b64decode(b64)
    head = t[:t.index("let gzip_base64")]
    p.write_text(head + "let gzip_raw =\n" + raw_literal(raw) + "\n")
    total += len(b64) - len(raw)
    print(f"{fname}: b64 {len(b64)} -> raw {len(raw)} save {len(b64)-len(raw)}")
p = ROOT / "openapi.ml"
t = p.read_text()
for a, b in [
    ("Option.bind (base64_decode Openapi_snapshot.gzip_base64) gunzip_text",
     "gunzip_text Openapi_snapshot.gzip_raw"),
    ("""Option.bind (base64_decode Web_shell_snapshot.gzip_base64)
          gunzip_text""",
     "gunzip_text Web_shell_snapshot.gzip_raw"),
]:
    assert a in t, a
    t = t.replace(a, b, 1)
p.write_text(t)
print("openapi: raw gzip wired; base64_decode now unused there:",
      t.count("base64_decode"))
print(f"TOTAL blob save = {len(snap_b64) + (1185684-889262) + total}")
