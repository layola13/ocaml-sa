#!/usr/bin/env python3
"""Audit: the frontend's compiler-libs core surface stays known.

The dune audit pins only the compiler-libs.common library
name and the apt package that provides it; which
compiler-libs units the frontend actually names, opens
and calls was unpinned (found 2026-12-29, after the
stdlib body and libraries surfaces closed).  Census:
Typedtree and Asttypes are opened, never dotted --
Typedtree bare dce 2 / main 25 / spawn_plan 3 is the
two opens (main, spawn_plan) plus comment residual
2/24/2, Asttypes bare 1 each in main/spawn_plan is
exactly its open.  The other seven core units are
dotted only, never opened except one local let open
Types in main: Tast_iterator main 35 / spawn_plan 10,
Env main 40 (dotted 29 plus comment residual 11),
Ident main 110 / spawn_plan 6, Location main 44 /
spawn_plan 9, Predef main 20 (fifteen path_* entries),
Types main 160 (dotted 157 plus local open 1 plus
residual 2) / spawn_plan 6, Path main 68 / spawn_plan
4; dce names none of the seven.  Fifteen further
compiler-libs units appear in main only (Parsetree 1,
Clflags 3, Cmi_format 16, Config 10, Misc 6, Warnings
1, Longident 6, Ctype 6, Btype 3, Subst 1, Typemod 11,
Printtyp 1, Parse 4, Builtin_attributes 1, Load_path
5), and nineteen named compiler-libs units appear
nowhere in bin.  The lowercase seam is typedtree/
asttypes/tast_iterator zero and predef 2 in main
(comments).  No tracked path carries typedtree or
compiler as a whole token (this audit aside).
Non-bin tracked .ml files naming Typedtree are exactly
stdlib/unix.ml and test/corpus/110_param_groups.ml, 1
each; Tast_iterator/Predef/Asttypes zero.  Drift -- a
new compiler-libs unit opened, a Typedtree. dotted
call creeping in beside the open, an Env entry added
-- would quietly widen the 4.14.1 blueprint surface
only at review, later still behind the memory gate.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- bare/open/dotted census for the nine core units
  exactly as censused, per file, residuals exact;
- fifteen further units main-only exactly as
  censused, nineteen named units zero in bin;
- lowercase seam exactly as censused;
- tracked typedtree/compiler-token paths zero
  (this audit aside);
- non-bin .ml Typedtree mentions exactly as
  censused, Tast_iterator/Predef/Asttypes zero;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_compiler_libs_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]
# unit -> file -> (bare, open, dotted entries, residual)
UNITS = {'Asttypes': {'bin/dce.ml': (0, 0, {}, 0),
              'bin/main.ml': (1, 1, {}, 0),
              'bin/spawn_plan.ml': (1, 1, {}, 0)},
 'Env': {'bin/dce.ml': (0, 0, {}, 0),
         'bin/main.ml': (40,
                         0,
                         {'check_functor_application': 2,
                          'check_well_formed_module': 2,
                          'empty': 1,
                          'find_modtype': 1,
                          'find_module': 1,
                          'find_type': 1,
                          'lookup_module': 2,
                          'lookup_type': 1,
                          'lookup_value': 2,
                          'open_pers_signature': 1,
                          'reset_cache': 2,
                          'save_signature': 2,
                          'set_unit_name': 4,
                          'strengthen': 2,
                          'used_persistent': 5},
                         11),
         'bin/spawn_plan.ml': (0, 0, {}, 0)},
 'Ident': {'bin/dce.ml': (0, 0, {}, 0),
           'bin/main.ml': (110,
                           0,
                           {'Tbl': 4,
                            'create_local': 11,
                            'name': 44,
                            'persistent': 1,
                            'reinit': 1,
                            'same': 32,
                            't': 17},
                           0),
           'bin/spawn_plan.ml': (6,
                                 0,
                                 {'name': 2, 'same': 3, 't': 1},
                                 0)},
 'Location': {'bin/dce.ml': (0, 0, {}, 0),
              'bin/main.ml': (44,
                              0,
                              {'init': 3,
                               'input_lexbuf': 2,
                               'input_name': 2,
                               'loc': 1,
                               'loc_end': 1,
                               'loc_start': 6,
                               'mknoloc': 1,
                               'none': 18,
                               'report_exception': 4,
                               't': 4,
                               'txt': 2},
                              0),
              'bin/spawn_plan.ml': (9, 0, {'loc_start': 8, 't': 1}, 0)},
 'Path': {'bin/dce.ml': (0, 0, {}, 0),
          'bin/main.ml': (68,
                          0,
                          {'Papply': 4,
                           'Pdot': 11,
                           'Pident': 27,
                           'name': 4,
                           'same': 20,
                           't': 2},
                          0),
          'bin/spawn_plan.ml': (4,
                                0,
                                {'Papply': 1, 'Pdot': 1, 'Pident': 2},
                                0)},
 'Predef': {'bin/dce.ml': (0, 0, {}, 0),
            'bin/main.ml': (20,
                            0,
                            {'path_array': 1,
                             'path_bool': 1,
                             'path_bytes': 1,
                             'path_char': 1,
                             'path_exn': 1,
                             'path_float': 2,
                             'path_int': 1,
                             'path_int32': 2,
                             'path_int64': 2,
                             'path_lazy_t': 2,
                             'path_list': 1,
                             'path_nativeint': 2,
                             'path_option': 1,
                             'path_string': 1,
                             'path_unit': 1},
                            0),
            'bin/spawn_plan.ml': (0, 0, {}, 0)},
 'Tast_iterator': {'bin/dce.ml': (0, 0, {}, 0),
                   'bin/main.ml': (35,
                                   0,
                                   {'default_iterator': 15,
                                    'expr': 13,
                                    'module_expr': 2,
                                    'pat': 3,
                                    'structure': 1,
                                    'structure_item': 1},
                                   0),
                   'bin/spawn_plan.ml': (10,
                                         0,
                                         {'default_iterator': 4,
                                          'expr': 5,
                                          'structure': 1},
                                         0)},
 'Typedtree': {'bin/dce.ml': (2, 0, {}, 2),
               'bin/main.ml': (25, 1, {}, 24),
               'bin/spawn_plan.ml': (3, 1, {}, 2)},
 'Types': {'bin/dce.ml': (0, 0, {}, 0),
           'bin/main.ml': (160,
                           1,
                           {'Cstr_block': 3,
                            'Cstr_constant': 4,
                            'Cstr_extension': 11,
                            'Cstr_unboxed': 3,
                            'Exported': 4,
                            'Mp_present': 2,
                            'Mty_alias': 1,
                            'Mty_functor': 1,
                            'Mty_ident': 1,
                            'Mty_signature': 2,
                            'Named': 1,
                            'Record_extension': 2,
                            'Record_float': 13,
                            'Record_inlined': 3,
                            'Record_regular': 2,
                            'Record_unboxed': 4,
                            'Sig_class': 1,
                            'Sig_module': 4,
                            'Sig_type': 1,
                            'Sig_typext': 3,
                            'Sig_value': 4,
                            'Tarrow': 3,
                            'Tconstr': 5,
                            'Tobject': 2,
                            'Tpackage': 3,
                            'Tpoly': 3,
                            'Ttuple': 1,
                            'Tunivar': 2,
                            'Tvar': 2,
                            'Tvariant': 1,
                            'Type_abstract': 1,
                            'Unit': 1,
                            'cstr_inlined': 6,
                            'cstr_name': 8,
                            'cstr_tag': 8,
                            'get_desc': 6,
                            'lbl_name': 5,
                            'lbl_pos': 12,
                            'lbl_repres': 10,
                            'md_type': 4,
                            'mtd_type': 1,
                            'signature': 1,
                            'type_kind': 1,
                            'type_manifest': 1},
                           2),
           'bin/spawn_plan.ml': (6,
                                 0,
                                 {'cstr_name': 5, 'lbl_mut': 1},
                                 0)}}
OTHERS = {'Btype': {'bin/dce.ml': 0, 'bin/main.ml': 3, 'bin/spawn_plan.ml': 0},
 'Builtin_attributes': {'bin/dce.ml': 0,
                        'bin/main.ml': 1,
                        'bin/spawn_plan.ml': 0},
 'Clflags': {'bin/dce.ml': 0, 'bin/main.ml': 3, 'bin/spawn_plan.ml': 0},
 'Cmi_format': {'bin/dce.ml': 0,
                'bin/main.ml': 16,
                'bin/spawn_plan.ml': 0},
 'Config': {'bin/dce.ml': 0, 'bin/main.ml': 10, 'bin/spawn_plan.ml': 0},
 'Ctype': {'bin/dce.ml': 0, 'bin/main.ml': 6, 'bin/spawn_plan.ml': 0},
 'Load_path': {'bin/dce.ml': 0,
               'bin/main.ml': 5,
               'bin/spawn_plan.ml': 0},
 'Longident': {'bin/dce.ml': 0,
               'bin/main.ml': 6,
               'bin/spawn_plan.ml': 0},
 'Misc': {'bin/dce.ml': 0, 'bin/main.ml': 6, 'bin/spawn_plan.ml': 0},
 'Parse': {'bin/dce.ml': 0, 'bin/main.ml': 4, 'bin/spawn_plan.ml': 0},
 'Parsetree': {'bin/dce.ml': 0,
               'bin/main.ml': 1,
               'bin/spawn_plan.ml': 0},
 'Printtyp': {'bin/dce.ml': 0,
              'bin/main.ml': 1,
              'bin/spawn_plan.ml': 0},
 'Subst': {'bin/dce.ml': 0, 'bin/main.ml': 1, 'bin/spawn_plan.ml': 0},
 'Typemod': {'bin/dce.ml': 0,
             'bin/main.ml': 11,
             'bin/spawn_plan.ml': 0},
 'Warnings': {'bin/dce.ml': 0,
              'bin/main.ml': 1,
              'bin/spawn_plan.ml': 0}}
ZERO_UNITS = ['Compmisc',
 'Lexer',
 'Parser',
 'Pparse',
 'Syntaxerr',
 'Ast_helper',
 'Ast_mapper',
 'Attr_helper',
 'Primitive',
 'TypedtreeIter',
 'TypedtreeMap',
 'Outcometree',
 'Oprint',
 'Cmt_format',
 'Envaux',
 'Compenv',
 'Main_args',
 'Typecore',
 'Includecore']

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


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
texts = {p: read_text(p) for p in bin_ml}
for unit, per_file in UNITS.items():
    for p in bin_ml:
        bare_n, open_n, dotted, residual_n = per_file[p]
        bare = len(re.findall(r"\b" + unit + r"\b", texts[p]))
        opens = len(re.findall(r"\bopen " + unit + r"\b", texts[p]))
        entries = dict(collections.Counter(
            re.findall(r"\b" + unit + r"\.(\w+)", texts[p])))
        check("%s %s bare/open/dotted exactly as censused"
              % (unit, p),
              (bare, opens, entries) == (bare_n, open_n, dotted),
              str((bare, opens, entries)))
        check("%s %s residual exactly %d" % (unit, p, residual_n),
              bare - sum(entries.values()) - opens == residual_n,
              str(bare - sum(entries.values()) - opens))
for unit, per_file in OTHERS.items():
    got = {p: len(re.findall(r"\b" + unit + r"\b", texts[p]))
           for p in bin_ml}
    check("further unit %s main-only exactly as censused" % unit,
          got == per_file, str(got))
zero_hits = {}
for unit in ZERO_UNITS:
    for p in bin_ml:
        n = len(re.findall(r"\b" + unit + r"\b", texts[p]))
        if n:
            zero_hits[p + " " + unit] = n
check("nineteen named compiler-libs units zero in bin",
      not zero_hits, str(zero_hits))
for word, expected in (("typedtree", 0), ("asttypes", 0),
                       ("tast_iterator", 0), ("predef", 2)):
    got = {p: len(re.findall(r"\b" + word + r"\b", texts[p]))
           for p in bin_ml}
    check("lowercase %s exactly main %d" % (word, expected),
          got == {"bin/dce.ml": 0, "bin/main.ml": expected,
                  "bin/spawn_plan.ml": 0}, str(got))
self_path = "scripts/ocaml_compiler_libs_surface_audit.py"
for tok in ("typedtree", "compiler"):
    paths = sorted(
        p for p in tracked
        if re.search(r"(?<![a-z])" + tok + r"(?![a-z0-9])",
                     p.lower()) and p != self_path)
    check("tracked %s-token paths zero (this audit aside)" % tok,
          paths == [], str(paths))
expected_non_bin = {"Typedtree": {"stdlib/unix.ml": 1,
                                  "test/corpus/110_param_groups.ml": 1},
                    "Tast_iterator": {}, "Predef": {},
                    "Asttypes": {}}
for name, expected in expected_non_bin.items():
    non_bin = {}
    for p in tracked:
        if p.endswith(".ml") and not p.startswith("bin/"):
            n = len(re.findall(r"\b" + name + r"\b", read_text(p)))
            if n:
                non_bin[p] = n
    check("non-bin .ml %s mentions exactly as censused" % name,
          non_bin == expected, str(non_bin))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      "scripts/ocaml_compiler_libs_surface_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/ocaml_compiler_libs_surface_audit.py" in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
