#!/usr/bin/env python3
"""The readable-names switch: short spelling by default, long on ask.

The reserved registers and labels spell short in the shipping form
(v_sh, v_ab, L_XR and kin, 18.1MB of ococ 0.1.181's SA) and
--readable-names / OCAML_SA_READABLE_NAMES=1 expands them at the
output boundary (v_shadow, v_argbuf, L_EXNRET). This holds the
switch to its contract: the default text carries no long spelling,
the readable text carries no short spelling outside string literals
and comments, both have the same lines, a string literal that
happens to spell v_sh is data and stays v_sh, the readable .sa
ships no split index (its offsets describe the short text), and a
readable separate build still compiles and runs -- the splitter
falls back to reading the text when the stream's index is empty.
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND = os.path.join(HERE, "_build/default/bin/main.exe")
SHORT = ["v_sh", "v_shs", "v_sht", "v_shn", "v_she", "v_sho",
         "v_ab", "v_gc", "L_SH_OVER", "L_SH_OK", "L_SH_DONE",
         "L_SH_GO", "L_SH_RET", "L_XR"]
LONG = ["v_shadow", "v_argbuf", "v_gcstate", "L_EXNRET", "L_EXNOK_"]
# 5 LONG absent in default + 14 SHORT absent in readable
# + L_XO/v_b needles 2 + 5 LONG present + line count, larger,
# literal, no-idx 4 + separate build/run 1 = 31.  Pinned so a
# dropped assertion cannot shrink the gate silently.
EXPECTED_TOTAL = 31


def strip_strings_comments(text):
    out = []
    i, n = 0, len(text)
    while i < n:
        if text[i] == '"':
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                elif text[i] == '"':
                    i += 1
                    break
                else:
                    i += 1
            out.append('""')
        elif text.startswith("//", i):
            j = text.find("\n", i)
            i = n if j < 0 else j
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def has_ident(text, name):
    return re.search(r"(?<![A-Za-z0-9_])" + re.escape(name) +
                     r"(?![A-Za-z0-9_])", text) is not None


def main():
    work = tempfile.mkdtemp(prefix="readable-names-")
    prog = os.path.join(work, "prog.ml")
    with open(prog, "w") as f:
        f.write('let b = 41\n'
                'let () = print_endline "v_sh v_ab L_XR";\n'
                '  print_int (b + 1); print_newline ()\n')
    short_sa = os.path.join(work, "short.sa")
    read_sa = os.path.join(work, "readable.sa")
    subprocess.run([FRONTEND, prog, "-o", short_sa], check=True)
    subprocess.run([FRONTEND, "--readable-names", prog, "-o", read_sa],
                   check=True)
    short = open(short_sa).read()
    readable = open(read_sa).read()
    short_code = strip_strings_comments(short)
    read_code = strip_strings_comments(readable)
    problems = []
    checks = 0
    for name in LONG:
        checks += 1
        if name in short_code:
            problems.append("default text carries long spelling " + name)
    for name in SHORT:
        checks += 1
        if has_ident(read_code, name):
            problems.append("readable text keeps short spelling " + name)
    checks += 1
    if re.search(r"(?<![A-Za-z0-9_])L_XO_[0-9]", read_code):
        problems.append("readable text keeps L_XO_ labels")
    checks += 1
    if re.search(r"(?<![A-Za-z0-9_])v_b_[0-9]", read_code):
        problems.append("readable text keeps v_b_ bounce parameters")
    for name in LONG:
        checks += 1
        if name not in read_code:
            problems.append("readable text lacks " + name)
    checks += 1
    if short.count("\n") != readable.count("\n"):
        problems.append("line counts differ: %d vs %d"
                        % (short.count("\n"), readable.count("\n")))
    checks += 1
    if len(readable) <= len(short):
        problems.append("readable text is not larger than short text")
    checks += 1
    if '"v_sh v_ab L_XR"' not in readable:
        problems.append("string literal was expanded as if it were code")
    checks += 1
    if os.path.exists(read_sa + ".idx"):
        problems.append("readable .sa ships a split index for short text")
    # The env spelling of the switch, through compile.sh separate
    # mode, which is the split-stream path whose index the readable
    # form drops.
    env = dict(os.environ, OCAML_SA_READABLE_NAMES="1")
    exe = os.path.join(work, "prog-readable")
    r = subprocess.run([os.path.join(HERE, "compile.sh"), "--separate",
                        prog, "-o", exe],
                       env=env, capture_output=True, text=True)
    checks += 1
    if r.returncode != 0:
        problems.append("readable separate build failed: "
                        + (r.stderr or r.stdout)[-500:])
    else:
        out = subprocess.run([exe], capture_output=True, text=True)
        if out.stdout != "v_sh v_ab L_XR\n42\n" or out.returncode != 0:
            problems.append("readable build ran wrong: %r rc=%d"
                            % (out.stdout, out.returncode))
    if checks != EXPECTED_TOTAL:
        problems.append("check total %d != %d"
                        % (checks, EXPECTED_TOTAL))
    if problems:
        print("readable-names FAIL:")
        for p in problems:
            print("  " + p)
        return 1
    print("readable-names: short %d bytes, readable %d bytes, "
          "same %d lines, literal intact, separate build runs"
          % (len(short), len(readable), short.count("\n")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
