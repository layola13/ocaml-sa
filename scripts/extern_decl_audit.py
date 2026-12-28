#!/usr/bin/env python3
"""Static audit of the runtime template's @extern declarations.

No build, no run: this checks bin/main.ml's hand-written runtime
template against itself -- every @extern declaration's arity and
void/non-void shape at every call site (template text and frontend
emit sites alike), no duplicate or dead declarations, no call to an
undeclared sa_*/libc-shaped name, the frontend-generated sa_math_*
names all declared at the arity the generator emits, and every
apply_runtime name present in the OCaml runtime unit source.

Why: a declaration that drifts from its call sites is the
sa_thr_exit void-vs-i32 class of bug, and a dead declaration is
host surface the wasm/JS/C backends must still provide under
--no-dce (the default DCE drops it, which is exactly how seven
dead declarations survived unnoticed). Run from the repo root:

    python3 scripts/extern_decl_audit.py

Exit 0 and one PASS line per check when declarations and call
sites agree; a drift fails loudly here instead of at backend
link or host-instantiation time.
"""

import pathlib
import re
import sys

SRC = pathlib.Path(__file__).resolve().parent.parent / "bin" / "main.ml"

failures = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (" " + detail if detail else ""))
    if not ok:
        failures.append(name)


def arg_count(line, open_paren):
    """Top-level argument count of the call whose '(' is at open_paren."""
    depth = 0
    commas = 0
    has = False
    for ch in line[open_paren:]:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                break
        elif depth == 1:
            if ch == ",":
                commas += 1
            elif not ch.isspace():
                has = True
    return commas + 1 if has else 0


def main():
    src = SRC.read_text()
    lines = src.split("\n")

    # Declarations: name -> (arg types, return type, line number).
    decls = {}
    dup = []
    for i, line in enumerate(lines, 1):
        m = re.match(r"@extern\s+([A-Za-z_][\w]*)\(([^)]*)\)\s*->\s*(\w+)", line)
        if not m:
            continue
        name, args, ret = m.group(1), m.group(2), m.group(3)
        types = [a.split(":")[1].strip() for a in args.split(",") if ":" in a]
        if name in decls:
            dup.append(name)
        decls[name] = (types, ret, i)
    check("no duplicate @extern declarations", not dup, str(dup))
    check("declaration count pinned", len(decls) == 158,
          "%d declared, want 158" % len(decls))

    known_types = {"ptr", "u64", "i64", "u32", "i32", "u16", "f64"}
    bad_types = sorted({t for types, _, _ in decls.values()
                        for t in types if t not in known_types})
    check("argument types all known", not bad_types, str(bad_types))
    bad_rets = sorted({ret for _, ret, _ in decls.values()
                       if ret not in known_types | {"void"}})
    check("return types all known", not bad_rets, str(bad_rets))

    # ptr arguments are written &name (borrowed) or *name (entry).
    bad_ptr = []
    for i, line in enumerate(lines, 1):
        m = re.match(r"@extern\s+([\w]+)\(([^)]*)\)", line)
        if not m:
            continue
        for a in m.group(2).split(","):
            if ":" in a and a.split(":")[1].strip() == "ptr":
                if not a.strip().startswith(("&", "*")):
                    bad_ptr.append((m.group(1), a.strip()))
    check("ptr arguments written &name or *name", not bad_ptr, str(bad_ptr))

    # Call sites: template text and frontend emit format strings
    # share the call @name(...) spelling.  A name containing a
    # format hole (ocaml_blk%d) is generated, not an extern.
    calls = {}
    problems = []
    for i, line in enumerate(lines, 1):
        for m in re.finditer(r"(=\s*)?call @([A-Za-z_][\w]*)(\(|%)", line):
            if m.group(3) == "%":
                continue
            name = m.group(2)
            n = arg_count(line, m.end() - 1)
            calls.setdefault(name, []).append(i)
            if name in decls:
                types, ret, _ = decls[name]
                if n != len(types):
                    problems.append((i, name, "arity %d vs declared %d"
                                     % (n, len(types))))
                if ret == "void" and m.group(1):
                    problems.append((i, name, "void result assigned"))
                if ret != "void" and not m.group(1):
                    problems.append((i, name, "%s result dropped" % ret))
    check("every extern call site matches its declaration",
          not problems, str(problems[:8]))
    check("extern call sites counted", sum(len(v) for k, v in calls.items()
          if k in decls) > 300,
          "%d sites over %d externs"
          % (sum(len(v) for k, v in calls.items() if k in decls),
             len([k for k in calls if k in decls])))

    # A call target must be a declared extern, a template function
    # (@name: or @ffi_wrapper name), or the generated @main.  An
    # sa_*/libc-shaped target in none of those is an undeclared
    # extern the backend would have to guess at.
    defs = set(re.findall(r"^@([A-Za-z_][\w]*)\(", src, re.M))
    defs |= set(re.findall(r"^@ffi_wrapper\s+([A-Za-z_][\w]*)", src, re.M))
    defs.add("main")
    undeclared = sorted(n for n in calls if n not in decls and n not in defs)
    check("no call to an undeclared name", not undeclared, str(undeclared))
    shadowed = sorted(set(decls) & defs)
    check("no extern shadows a template function", not shadowed,
          str(shadowed))

    # Frontend-generated math calls: float_prim_app's math1 table
    # plus log2 reach the sa_math_<name> catch-alls at arity 1,
    # atan2/hypot at arity 2.  Every such name must be declared
    # f64 -> f64 (or f64,f64 -> f64), or the catch-all emits a
    # call to an extern nobody declared.
    m = re.search(r"let math1 =\s*\[(.*?)\]\s*in", src, re.S)
    math1 = re.findall(r'"([a-z0-9]+)"', m.group(1)) if m else []
    check("math1 table extracted", len(math1) == 17, str(math1))
    generated = {"sa_math_" + n: 1 for n in math1 + ["log2"]}
    generated.update({"sa_math_atan2": 2, "sa_math_hypot": 2})
    bad_math = []
    for name, arity in sorted(generated.items()):
        if name not in decls:
            bad_math.append((name, "undeclared"))
        else:
            types, ret, _ = decls[name]
            if types != ["f64"] * arity or ret != "f64":
                bad_math.append((name, types, ret))
    check("generated sa_math_* names declared at emitted arity",
          not bad_math, str(bad_math))

    # Dead declarations: declared, never called in the template,
    # and not reachable through the frontend math catch-alls.
    # DCE drops these by default, so they only surface as host
    # imports under --no-dce; keep the set empty on purpose.
    dead = sorted(n for n in decls if n not in calls and n not in generated)
    check("no dead @extern declarations", not dead, str(dead))

    # apply_runtime names resolve into the OCaml runtime unit
    # (io_runtime_source), not the SA template; each must be a
    # let-binding there or the prim row emits a dangling call.
    start = src.index("let io_runtime_source = {runtime|")
    end = src.index("|runtime}", start)
    unit = src[start:end]
    unit_lets = set(re.findall(r"^let\s+(?:rec\s+)?([a-z_][\w]*)", unit, re.M))
    unit_lets |= set(re.findall(r"^and\s+([a-z_][\w]*)", unit, re.M))
    applied = set(re.findall(r'apply_runtime f loc "([a-z_0-9]+)"', src))
    missing = sorted(applied - unit_lets)
    check("apply_runtime names all defined in the runtime unit",
          not missing, "%d names, missing %s" % (len(applied), missing))

    print("%s: %d failure(s)" % ("FAIL" if failures else "PASS",
                                  len(failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
