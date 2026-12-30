#!/usr/bin/env python3
"""Smoke for signals, termios and the pty stubs. Not the full gate.

signals.ml runs under stock 4.14.1 and under us with the same
driver sending the same signals at the same READY lines, and the
outputs have to match byte for byte. termios.ml gets the same
treatment on a real pty, with the kernel's own struct read back
afterwards, because the record agreeing while the kernel disagrees
is exactly the failure this section exists to remove. real.ml and pty.ml run against
bear's actual backend with no shim, because signals and the pty
master landed while this line was being written; pty.ml is ours
only, since stock would need ococ's C stub linked. refusals.ml builds without the
capabilities and pins down that nothing regressed and everything
missing still says so by name.

The exits all come from bear's backend since the cab27bb pin
(itimer included, ba8dd15); exits_shim.c stays for the next exit
that needs a shim before it lands.
"""
import os
import pty
import select
import signal
import subprocess
import sys
import termios
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from build import build  # noqa: E402

WORK = os.path.join(HERE, "_smoke")
os.makedirs(WORK, exist_ok=True)
FAIL = []

# Roster pins (2026-12-31): the five programs are referenced by
# hardcoded name, so a sixth .ml landing here was silently never
# run, and a mistyped only selector matched no block, printed
# FAILURES: none and exited 0. Both now die before any build.
EXPECTED_PROGRAMS = {"signals", "termios", "real", "pty", "refusals"}
EXPECTED_PROGRAM_COUNT = 5
SELECTORS = {"", "signals", "termios", "real", "refusals"}


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + detail) if detail else ""))
    if not ok:
        FAIL.append(name)


def stock(src, out):
    subprocess.run(["ocamlc", "unix.cma", src, "-o", out], check=True)


def drive_signals(prog):
    """Run signals.ml, sending what each READY line asks for."""
    p = subprocess.Popen([prog], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         bufsize=0)
    actions = {
        "read": lambda: os.kill(p.pid, signal.SIGWINCH),
        "read2": lambda: (p.stdin.write(b"x"), p.stdin.flush()),
        "select": lambda: os.kill(p.pid, signal.SIGWINCH),
        "sleep": lambda: (time.sleep(0.2), os.kill(p.pid, signal.SIGWINCH)),
        "blocked": lambda: os.kill(p.pid, signal.SIGUSR1),
        "ignore": lambda: os.kill(p.pid, signal.SIGUSR2),
        "pause": lambda: os.kill(p.pid, signal.SIGWINCH),
        "sigsuspend": lambda: os.kill(p.pid, signal.SIGWINCH),
        "break": lambda: os.kill(p.pid, signal.SIGINT),
        "gc": lambda: os.kill(p.pid, signal.SIGWINCH),
    }
    lines = []
    buf = b""
    deadline = time.time() + 25
    while time.time() < deadline:
        r, _, _ = select.select([p.stdout], [], [], 1.0)
        if not r:
            if p.poll() is not None:
                break
            continue
        chunk = os.read(p.stdout.fileno(), 4096)
        if not chunk:
            break
        buf += chunk
        while b"\n" in buf:
            raw, buf = buf.split(b"\n", 1)
            line = raw.decode() + "\n"
            lines.append(line)
            if line.startswith("READY "):
                what = line.split()[1]
                time.sleep(0.15)  # let the blocking call actually block
                actions[what]()
    if buf:
        lines.append(buf.decode())
    try:
        rc = p.wait(timeout=3)
    except subprocess.TimeoutExpired:
        p.kill()
        rc = "timeout"
    print("--- " + prog + " rc=" + str(rc))
    print("".join(lines), end="")
    return "".join(lines), rc


def run_pty(prog, mode, *args):
    m, s = pty.openpty()
    if mode == "weird":
        a = termios.tcgetattr(s)
        a[0] = (termios.IGNBRK | termios.IGNPAR | termios.PARMRK | termios.INPCK
                | termios.ISTRIP | termios.INLCR | termios.IGNCR | termios.IXOFF
                | 0o40000)  # IUTF8, which OCaml has no name for
        a[1] = 0
        a[2] = termios.CS8 | termios.CSTOPB | termios.CREAD | termios.CLOCAL | termios.B9600
        a[3] = termios.NOFLSH | termios.ECHONL | 0o100000  # IEXTEN
        a[4] = termios.B9600
        a[5] = termios.B9600
        a[6][termios.VINTR] = b"\x01"
        a[6][termios.VEOF] = b"\x05"
        a[6][termios.VMIN] = 7
        a[6][termios.VTIME] = 3
        termios.tcsetattr(s, termios.TCSANOW, a)
    p = subprocess.Popen([prog, *args], stdin=s, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT)
    os.close(s)
    out = p.communicate(timeout=20)[0].decode()
    k = termios.tcgetattr(m)
    os.close(m)
    kernel = "kernel iflag=%o oflag=%o cflag=%o lflag=%o ispeed=%s ospeed=%s cc=%s" % (
        k[0], k[1], k[2], k[3], k[4], k[5],
        ",".join(str(c[0] if isinstance(c, bytes) and c else c) for c in k[6][:12]))
    return out, kernel, p.returncode


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    programs = sorted(f[:-3] for f in os.listdir(HERE)
                      if f.endswith(".ml"))
    if programs != sorted(EXPECTED_PROGRAMS) \
            or len(EXPECTED_PROGRAMS) != EXPECTED_PROGRAM_COUNT \
            or only not in SELECTORS:
        print(f"FAIL roster programs {programs} "
              f"unknown-only {only!r}")
        return 1

    if only in ("", "signals"):
        src = os.path.join(HERE, "signals.ml")
        stock(src, f"{WORK}/signals.stock")
        print("shimmed:", ", ".join(build(src, f"{WORK}/signals.ours")))
        want, rc1 = drive_signals(f"{WORK}/signals.stock")
        got, rc2 = drive_signals(f"{WORK}/signals.ours")
        open(f"{WORK}/signals.stock.out", "w").write(want)
        open(f"{WORK}/signals.ours.out", "w").write(got)
        check("signals byte-identical to stock", want == got and rc1 == rc2 == 0,
              f"rc stock={rc1} ours={rc2}")
        if want != got:
            for a, b in zip(want.splitlines(), got.splitlines()):
                if a != b:
                    print(f"  stock: {a}\n  ours:  {b}")
            print("  stock lines", len(want.splitlines()),
                  "ours", len(got.splitlines()))

    if only in ("", "termios"):
        src = os.path.join(HERE, "termios.ml")
        stock(src, f"{WORK}/termios.stock")
        build(src, f"{WORK}/termios.ours")
        for mode, arg in [("cooked", "get"), ("weird", "get"),
                          ("cooked", "echooff"), ("weird", "echooff"),
                          ("cooked", "notty"), ("cooked", "baud"),
                          ("cooked", "bad"), ("cooked", "errs")]:
            w = run_pty(f"{WORK}/termios.stock", mode, arg)
            g = run_pty(f"{WORK}/termios.ours", mode, arg)
            check(f"termios {mode}/{arg} record+kernel", w == g)
            if w != g:
                print("  stock:", w)
                print("  ours: ", g)

    if only in ("", "real"):
        # Bear's real exits, no shim, at the cf62ab5 pin: signals,
        # the kernel mask, ioctl and the pty master.
        sci = os.path.join(ROOT := os.path.dirname(os.path.dirname(HERE)),
                           "../ocaml-sci-pin53-cf62ab5/_build/default/bin/main.exe")
        if os.path.exists(sci):
            src = os.path.join(HERE, "real.ml")
            stock(src, f"{WORK}/real.stock")
            build(src, f"{WORK}/real.ours", exits="signals,sigmask,ioctl,pty_fd",
                  shim=False, sci=sci)
            want, rc1 = drive_signals(f"{WORK}/real.stock")
            got, rc2 = drive_signals(f"{WORK}/real.ours")
            open(f"{WORK}/real.stock.out", "w").write(want)
            open(f"{WORK}/real.ours.out", "w").write(got)
            check("real backend signals byte-identical", want == got and rc1 == rc2 == 0,
                  f"rc stock={rc1} ours={rc2}")
            if want != got:
                for a, b in zip(want.splitlines(), got.splitlines()):
                    if a != b:
                        print(f"  stock: {a}\n  ours:  {b}")
            src = os.path.join(HERE, "pty.ml")
            build(src, f"{WORK}/pty.real", exits="signals,sigmask,ioctl,pty_fd",
                  shim=False, sci=sci)
            p = subprocess.run([f"{WORK}/pty.real", WORK], capture_output=True,
                               text=True, timeout=30)
            open(f"{WORK}/pty.real.out", "w").write(p.stdout + p.stderr)
            print(p.stdout, end="")
            if p.stderr:
                print("stderr:", p.stderr)
            check("real backend pty", p.returncode == 0 and "PTY OK" in p.stdout,
                  f"rc={p.returncode}")
        else:
            print("skip real: no fc548aa backend on this machine")

    if only in ("", "refusals"):
        src = os.path.join(HERE, "refusals.ml")
        build(src, f"{WORK}/refusals.ours", exits="", shim=False)
        p = subprocess.run([f"{WORK}/refusals.ours"], capture_output=True,
                           text=True, timeout=30)
        open(f"{WORK}/refusals.out", "w").write(p.stdout + p.stderr)
        print(p.stdout, end="")
        check("without exits: no regression, loud refusals",
              p.returncode == 0 and "REFUSALS OK" in p.stdout, f"rc={p.returncode}")

    print("FAILURES:", FAIL if FAIL else "none")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
