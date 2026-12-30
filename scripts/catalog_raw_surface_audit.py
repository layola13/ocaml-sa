#!/usr/bin/env python3
"""Audit: catalog-raw-194.py's transform guards are the claimed ones.

patches/catalog-raw-194.py is the in-place transform both the
README quick-start packaging recipe and the WASM probe workflow
run on the flattened ococ 194 tree: it deletes the bundled
snapshot blob, raw-embeds the catalog Marshal payload and the
openapi/web_shell gzip.  Only its existence was pinned
(patch_surface); its load-bearing lines were not.  Red probe
2026-12-31: weakening the payload md5 assert to a truthiness
check, dropping the replace-once count in the catalog_fetch
substitutions, stubbing raw_length to the full snapshot size,
and truncating the TOTAL accounting constant left
patch_surface, scripts_catalog, python_source_surface and
release_recipe all green.  A drifted transform would surface
only in the packaged binary, as a stale catalog, a doubled
substitution, or a snapshot blob quietly back in.

Pinned, 2026-12-31:
- shebang, docstring first line, usage and not-idempotent
  claim exactly; import surface exactly;
- argv guard, ROOT and the catalog_marshal existence assert;
- chunks() anchor regex and loud assert, raw_literal chunk
  size and hex escape shape exactly;
- payload md5 pin exact, head/tail anchors, and the emitted
  decode_payload guards (schema, digest, unmarshal, shape,
  counts) plus the decode wrapper without snapshot_base64;
- snapshot stub exact: raw_length 0, empty gzip_base64, the
  recorded upstream sha256 and byte count;
- catalog_fetch substitutions: nine anchors, each asserted
  present and replaced exactly once, Embedded variant lines,
  and the no-Catalog_snapshot-reference assert after;
- openapi/web_shell raw gzip loop and both gunzip rewires;
- byte accounting prints and the TOTAL formula exact;
- README's scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/catalog_raw_surface_audit.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]

SUB_ANCHORS = [
    "  | Raw_gzip_base64 of string\\n",
    "bundled = Some (Raw_gzip_base64 Catalog_snapshot.gzip_base64);",
    "let decode_bundled = function\\n",
    '"rawGzipBase64", Json.String encoded',
    "let embedded_bundled_catalog options encoded =",
    "~snapshot_base64:encoded ~shape_ok:decoded_cache_shape_ok",
    "decoded_cache_write options encoded catalog)",
    "falling back to \\\\",
    "| Raw_gzip_base64 encoded -> (",
]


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


text = read("patches/catalog-raw-194.py")
lines = text.splitlines()
code = [l.strip() for l in lines
        if l.strip() and not l.strip().startswith("#")]

check("shebang and docstring first line exact",
      lines[0] == "#!/usr/bin/env python3"
      and lines[1] == '"""Catalog raw cut for ococ 0.1.194 '
                      'packaging: delete the bundled')
check("usage and not-idempotent claim exact",
      "Usage: catalog-raw-194.py OCOC_SRC_DIR" in lines
      and "  quick-start step 5). Operates in place. Not "
          "idempotent: a second" in lines
      and "  run fails loudly on the first missing anchor, "
          "by design." in lines)
check("import surface exact",
      [l for l in code if l.startswith(("import ", "from "))]
      == ["import base64, hashlib, re, sys",
          "from pathlib import Path"])
check("argv guard, ROOT and marshal existence assert exact",
      "if len(sys.argv) != 2:" in code
      and 'sys.exit("usage: catalog-raw-194.py OCOC_SRC_DIR")'
          in code
      and "ROOT = Path(sys.argv[1])" in code
      and 'assert (ROOT / "catalog_marshal.ml").is_file(), ROOT'
          in code)
check("chunks anchor regex and loud assert exact",
      'm = re.search(rf"let {name} =\\n  String\\.concat \\"\\"'
      '\\n    \\[(.*?)\\n    \\]", text, re.S)' in code
      and "assert m, name" in code
      and 'return "".join(re.findall(r\'"([^"]*)"\', '
          'm.group(1)))' in code)
check("raw_literal chunk size and hex shape exact",
      "def raw_literal(data, per=100):" in code
      and 'lines.append(\'      "\' + "".join(f"\\\\x{b:02x}" '
          'for b in data[i:i+per]) + \'";\')' in code)
check("payload decode and md5 pin exact",
      'b64 = chunks(t, "payload_base64")' in code
      and "payload = base64.b64decode(b64)" in code
      and 'assert md5 == "e78c92b9dd70f608db0a73cd316469c2", md5'
          in code)
check("head and tail anchors exact",
      'head = t[:t.index("let payload_base64")]' in code
      and 'tail = t[t.index("(* Bytes-direct base64 decode"):]'
          in code
      and 'new = head + "let payload =\\n" + raw_literal(payload)'
          ' + "\\n\\n" + tail' in code)
check("emitted decode guards present",
      all(s in text for s in [
          "if schema <> schema_expected then",
          "Digest.to_hex (Digest.string payload) <> payload_md5",
          "(Marshal.from_string payload 0",
          "if catalog = [] || not (shape_ok catalog) then",
          "List.length catalog <> provider_count",
          "|| models <> model_count",
          "|| List.length date_costs <> date_cost_count",
          'Error ("unmarshal failed: " ^ Printexc.to_string exn)',
      ]))
check("decode wrapper drops snapshot_base64",
      "let decode ~schema_expected ~shape_ok =\n"
      "  decode_payload ~schema_expected ~shape_ok payload"
      in text
      and text.count("~snapshot_base64:encoded") == 1)
check("snapshot stub exact",
      '"let raw_length = 0\\n\\nlet gzip_base64 = \\"\\"\\n")'
      in code
      and "fa6427f9e0561e5de499b8609d903f5d8bd2e9537efb0dd1cb3fca"
          "5254c0cbe0," in text
      and "raw 10989488 bytes" in text
      and 'snap_b64 = chunks(old, "gzip_base64")' in code)
check("catalog_fetch nine sub anchors present",
      all(a in text for a in SUB_ANCHORS),
      repr([a for a in SUB_ANCHORS if a not in text]))
check("subs asserted present and replaced exactly once",
      "for a, b in subs:" in code
      and "assert a in t, a[:80]" in code
      and text.count("t = t.replace(a, b, 1)") == 2
      and "t = t.replace(a, b)" not in text)
check("Embedded variant wiring exact",
      "  | Embedded of string (* cache-key material; payload "
      "in Catalog_marshal *)\\n" in text
      and "bundled = Some (Embedded "
          "Catalog_marshal.snapshot_base64_md5);" in text
      and "  | Embedded _ -> None\\n" in text
      and '"embedded", Json.String key' in text
      and 'assert "Catalog_snapshot" not in t' in code)
check("openapi and web_shell raw gzip loop exact",
      'for fname in ("openapi_snapshot.ml", '
      '"web_shell_snapshot.ml"):' in code
      and 'p.write_text(head + "let gzip_raw =\\n" '
          '+ raw_literal(raw) + "\\n")' in code
      and "gunzip_text Openapi_snapshot.gzip_raw" in text
      and "gunzip_text Web_shell_snapshot.gzip_raw" in text)
check("byte accounting and TOTAL formula exact",
      'print(f"catalog_marshal: b64 {len(b64)} -> raw '
      '{len(payload)} save {len(b64)-len(payload)}")' in code
      and 'print(f"TOTAL blob save = {len(snap_b64) '
          '+ (1185684-889262) + total}")' in code)
check("README scripts index lists this audit",
      "scripts/catalog_raw_surface_audit.py" in read("README.md"))
check("ci.yml runs this audit",
      "python3 scripts/catalog_raw_surface_audit.py"
      in read(".github/workflows/ci.yml"))

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
