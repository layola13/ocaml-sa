#!/usr/bin/env python3
"""notty and the Printexc deviations, against stock OCaml 4.14.1.

The referee is stock ocamlc building the same vendored sources from
libraries/, C stub included, because notty is not installed on this
machine and the vendored copy is the thing under test on both sides.
Our side goes through compile.sh and the library machinery, so the
case also proves a program that mentions Notty finds the units
without carrying their sources.

One dependency is worth stating here rather than discovering in a
red gate: notty.ml's demux is `let rec f = let chr = Char.chr in
function ...`, a recursive function under a let wrapper, and the
cyclic-values section is what taught gen_bindings that shape. This
harness only passes once that section is in the tree.
"""
import fcntl
import os
import pty
import select
import shutil
import struct
import subprocess
import sys
import termios
import time

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CASES = os.path.join(HERE, "test", "printexc_notty")
WORK = os.path.join(HERE, "test", "_work", "printexc_notty")

LIB_SOURCES = [
    "libraries/uutf/uutf.mli", "libraries/uutf/uutf.ml",
    "libraries/notty/notty_uucp_data.mli", "libraries/notty/notty_uucp_data.ml",
    "libraries/notty/notty_uucp.mli", "libraries/notty/notty_uucp.ml",
    "libraries/notty/notty_grapheme_cluster.mli",
    "libraries/notty/notty_grapheme_cluster.ml",
    "libraries/notty/notty.mli", "libraries/notty/notty.ml",
    "libraries/notty/notty_unix.mli", "libraries/notty/notty_unix.ml",
]

# Roster pins (2026-12-31): the four cases are referenced by
# hardcoded name, so a fifth .ml landing here was silently never
# run, a mistyped only selector ran zero cases and exited 0, and
# asking for pty alone silently skipped the winsize case because
# unix_io had not been built. The roster and selector set now die
# before any build, and pty builds unix_io itself when needed.
EXPECTED_CASES = {"core", "unix_io", "deviations", "tcattr"}
EXPECTED_CASE_COUNT = 4
SELECTORS = EXPECTED_CASES | {"pty"}

passed = failed = 0


def report(ok, label, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print(f"ok   {label}" + (f" ({detail})" if detail else ""))
    else:
        failed += 1
        print(f"FAIL {label}" + (f": {detail}" if detail else ""))


def run(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=600)


def build_ref(name):
    d = os.path.join(WORK, name + ".ref")
    os.makedirs(d, exist_ok=True)
    for src in LIB_SOURCES:
        shutil.copy(os.path.join(HERE, src), d)
    shutil.copy(os.path.join(HERE, "libraries/notty/winsize.c"), d)
    shutil.copy(os.path.join(CASES, name + ".ml"), os.path.join(d, "main.ml"))
    files = [os.path.basename(s) for s in LIB_SOURCES] + ["main.ml"]
    r = run(["ocamlc", "-custom", "-o", "refbin", "unix.cma"] + files
            + ["winsize.c"], d)
    if r.returncode != 0:
        report(False, name + " referee build", r.stderr.decode()[:400])
        return None
    return os.path.join(d, "refbin")


def build_ours(name):
    d = os.path.join(WORK, name + ".ours")
    os.makedirs(d, exist_ok=True)
    src = os.path.join(d, name + ".ml")
    shutil.copy(os.path.join(CASES, name + ".ml"), src)
    r = run([os.path.join(HERE, "compile.sh"), src, "-o",
             os.path.join(d, "bin")], HERE)
    if r.returncode != 0:
        report(False, name + " build",
               (r.stdout + r.stderr).decode()[-600:])
        return None
    return os.path.join(d, "bin")


def differential(name):
    ref, ours = build_ref(name), build_ours(name)
    if not ref or not ours:
        return None
    a = run([ref], os.path.dirname(ref))
    b = run([ours], os.path.dirname(ours))
    ok = a.stdout == b.stdout and a.returncode == b.returncode
    report(ok, name, f"{len(b.stdout)} bytes, exit {b.returncode}")
    if not ok:
        for i, (x, y) in enumerate(zip(a.stdout.splitlines(),
                                       b.stdout.splitlines())):
            if x != y:
                print(f"  line {i}: ref {x[:160]!r}\n          got {y[:160]!r}")
                break
    return ours


def pty_run(prog, rows, cols, send=b""):
    m, s = pty.openpty()
    fcntl.ioctl(s, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    before = termios.tcgetattr(s)
    pid = os.fork()
    if pid == 0:
        os.setsid()
        fcntl.ioctl(s, termios.TIOCSCTTY, 0)
        os.dup2(s, 0); os.dup2(s, 1); os.dup2(s, 2)
        os.chdir(os.path.dirname(prog))
        os.execv(prog, [prog])
    os.close(s)
    out = b""
    if send:
        # Wait for the program to take the terminal before sending,
        # or the cooked line discipline eats the bytes first.
        end = time.time() + 10
        while b"READY" not in out and time.time() < end:
            r, _, _ = select.select([m], [], [], 0.2)
            if r:
                out += os.read(m, 65536)
        os.write(m, send)
    end, status = time.time() + 10, None
    while time.time() < end:
        r, _, _ = select.select([m], [], [], 0.2)
        if r:
            try:
                d = os.read(m, 65536)
            except OSError:
                d = b""
            if d:
                out += d
        w, st = os.waitpid(pid, os.WNOHANG)
        if w:
            status = os.waitstatus_to_exitcode(st)
            try:
                while True:
                    d = os.read(m, 65536)
                    if not d:
                        break
                    out += d
            except OSError:
                pass
            break
    if status is None:
        os.kill(pid, 9); os.waitpid(pid, 0); status = -9
    return out, status, before, termios.tcgetattr(m)


def main():
    only = sys.argv[1:]
    cases = sorted(f[:-3] for f in os.listdir(CASES)
                   if f.endswith(".ml"))
    bad = [n for n in only if n not in SELECTORS]
    if cases != sorted(EXPECTED_CASES) \
            or len(EXPECTED_CASES) != EXPECTED_CASE_COUNT or bad:
        print(f"FAIL roster cases {cases} unknown-only {bad}")
        return 1
    os.makedirs(WORK, exist_ok=True)
    ours = {}
    for name in ("core", "unix_io"):
        if not only or name in only:
            ours[name] = differential(name)
    if not only or "deviations" in only:
        prog = build_ours("deviations")
        if prog:
            r = run([prog], os.path.dirname(prog))
            want = (b"status=false len=0 str=[] callstack=0\n"
                    b"Term.create ok\n")
            report(r.stdout == want and r.returncode == 0, "deviations",
                   repr(r.stdout[:200]))
    if not only or "pty" in only:
        prog = ours.get("unix_io") or build_ours("unix_io")
        if prog:
            out, code, _, _ = pty_run(prog, 41, 123)
            report(b"stdout winsize: Some (123,41)" in out
                   and code == 0,
                   "winsize on a 123x41 pty", repr(out[:160]))
    if not only or "tcattr" in only:
        prog, ref = build_ours("tcattr"), build_ref("tcattr")
        if prog and ref:
            # Exact termios now, so the case is differential: notty
            # clears icanon/echo/isig/ixon and leaves ICRNL, which
            # turns the CR into LF on both sides alike.
            out, code, before, after = pty_run(
                prog, 24, 80, send=b"\r\n\x03\x13a")
            rout, rcode, _, _ = pty_run(ref, 24, 80, send=b"\r\n\x03\x13a")
            report(out == rout and code == rcode == 0,
                   "tcattr byte-identical to stock on a pty", repr(out[:160]))
            report(after == before, "revert restores the termios exactly")
    print(f"{passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
