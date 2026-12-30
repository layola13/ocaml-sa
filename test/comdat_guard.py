#!/usr/bin/env python3
"""ELF guard: backend COMDAT/function sections, constrained.

Audit 2026-12-26: the direct-.o guard refused every allocatable
section outside a fixed list, so regalloc/FS recipes carrying
.text.sa_pr_* COMDAT stubs, .text.sa_f_* function sections and
.rodata.sa_k_<md5> const groups could never link separately.
The fix admits only the exact backend shape (PROGBITS, alloc+exec
or alloc-only, real COMDAT group signed by the section suffix,
no duplicate section name); everything else keeps the refusal.
Cases assemble real objects with GNU as and run the guard itself.
"""
import importlib.util
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "su", os.path.join(HERE, "scripts", "split_units.py"))
su = importlib.util.module_from_spec(spec)
spec.loader.exec_module(su)

# 1 accepted shape plus 4 refusals: the total is pinned so a
# dropped case fails the gate instead of passing it with fewer
# constraints on the backend object shape.
EXPECTED_TOTAL = 5
passed, failed = 0, []


def check(name, ok, detail=""):
    global passed
    if ok:
        passed += 1
        print("ok   %s %s" % (name, detail))
    else:
        failed.append(name)
        print("FAIL %s %s" % (name, detail))


K = "sa_k_0123456789abcdef0123456789abcdef"
CASES = [
    ("comdat stub + function section + const group accepted", True,
     ["foo", "bar"], """
    .text
    .globl sa_f_foo
sa_f_foo: ret
    .pushsection .text.sa_pr_rbx,"axG",@progbits,sa_pr_rbx,comdat
    .globl sa_pr_rbx
    .hidden sa_pr_rbx
sa_pr_rbx: push rbx
    ret
    .popsection
    .pushsection .text.sa_f_bar,"ax",@progbits
    .globl sa_f_bar
sa_f_bar: ret
    .popsection
    .section .rodata.%s,"aG",@progbits,%s,comdat
    .globl %s
    .hidden %s
%s: .ascii "hi"
    .section .note.GNU-stack,"",@progbits
""" % (K, K, K, K, K)),
    ("unknown allocatable section refused", False, ["foo"], """
    .text
    .globl sa_f_foo
sa_f_foo: ret
    .section .text.evil,"awx",@progbits
    .quad 0
"""),
    ("writable sa_k refused", False, ["foo"], """
    .text
    .globl sa_f_foo
sa_f_foo: ret
    .section .rodata.%s,"aw",@progbits
    .globl %s
%s: .ascii "hi"
""" % (K, K, K)),
    ("sa_k without COMDAT group refused", False, ["foo"], """
    .text
    .globl sa_f_foo
sa_f_foo: ret
    .section .rodata.%s,"a",@progbits
    .globl %s
%s: .ascii "hi"
""" % (K, K, K)),
    ("sa_pr without COMDAT group refused", False, ["foo"], """
    .text
    .globl sa_f_foo
sa_f_foo: ret
    .section .text.sa_pr_rbx,"ax",@progbits
    .globl sa_pr_rbx
sa_pr_rbx: ret
"""),
]

with tempfile.TemporaryDirectory() as td:
    for name, accept, funcs, asm in CASES:
        src = os.path.join(td, "case.s")
        obj = os.path.join(td, "case.o")
        open(src, "w").write(asm)
        r = subprocess.run(["as", src, "-o", obj],
                           capture_output=True, text=True)
        if r.returncode != 0:
            check(name, False, "as failed: " + r.stderr[:200])
            continue
        try:
            su.check_object_elf("case", open(obj, "rb").read(),
                                funcs, [])
            got = True
        except SystemExit:
            got = False
        check(name, got == accept)

if passed + len(failed) != EXPECTED_TOTAL:
    failed.append("case total %d != %d"
                  % (passed + len(failed), EXPECTED_TOTAL))
    print("FAIL case total %d != %d"
          % (passed + len(failed) - 1, EXPECTED_TOTAL))
print("%d passed, %d failed" % (passed, len(failed)))
sys.exit(1 if failed else 0)
