#!/usr/bin/env python3
"""G7 differential probe: sqlite_store transport switch (muse 112758).

Two parts, honestly labelled:

A. Patch verification. patches/ococ194-sqlite-transport-extern.patch
   applies cleanly to pristine ococ 194 (054bc18c) lib/sqlite_store.ml,
   the patched file parses under ocamlc 4.14.1, every hunk stays in
   the transport region (original lines < 900: type/fields, mark_dead,
   run_script dispatch, bootstrap/connect/open/close/ensure_open), and
   the switch markers are present (OPENCODE_SQLITE_TRANSPORT fallback,
   extern dispatch, wal line only on spawn, mark_dead closes the
   extern handle). This does NOT typecheck against ococ's Platform /
   Message units and does NOT run the whole stack.

B. Caller-visible semantics differential. The same script sequence
   runs through (1) the spawn transport shape: a long-lived sqlite3
   CLI child, .bail on, sentinel row, EOF-as-error, lazy respawn,
   :memory: cannot reopen; and (2) a contract-faithful simulator of
   the extern host (Python sqlite3 engine, dot-command minimal
   surface, retained blob drained in 8192-byte chunks, status codes)
   plus the caller logic the patch implements (close-on-error so a
   SQL error rolls back and respawns exactly like CLI death,
   wal_exempt logged once). Ok lines must match byte for byte; error
   steps must both error (texts are printed, not required equal:
   normalizing engine text to CLI shape is the host engine's job per
   the 112715 contract). The simulator is not sunny's Node engine nor
   xiaohuoche's browser engine; their conformance run is separate
   (docs/G7-SQLITE-EXTERN-CONFORMANCE.md).

Exit 0 iff every check passes. Prints one line per check.
"""

import os
import re
import sqlite3
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCH = os.path.join(ROOT, "patches", "ococ194-sqlite-transport-extern.patch")
OCOC_REPO = os.environ.get(
    "OCOC_REPO", os.path.expanduser("~/workspace/projects/ococ"))
BASE = "054bc18c"

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + detail) if detail else ""))
    if not cond:
        failures.append(name)


# ---------------------------------------------------------------- A
def part_a(tmp):
    src = subprocess.run(
        ["git", "-C", OCOC_REPO, "show", BASE + ":lib/sqlite_store.ml"],
        capture_output=True)
    if src.returncode != 0:
        check("A0 pristine 194 source available", False,
              "git show failed in " + OCOC_REPO)
        return
    check("A0 pristine 194 source available", True,
          "%d bytes" % len(src.stdout))
    lib = os.path.join(tmp, "lib")
    os.makedirs(lib)
    with open(os.path.join(lib, "sqlite_store.ml"), "wb") as f:
        f.write(src.stdout)
    applied = subprocess.run(["patch", "-p1", "-i", PATCH], cwd=tmp,
                             capture_output=True, text=True)
    check("A1 patch applies to pristine 194", applied.returncode == 0,
          applied.stdout.strip() + applied.stderr.strip())
    if applied.returncode != 0:
        return
    parsed = subprocess.run(
        ["ocamlc", "-stop-after", "parsing",
         os.path.join(lib, "sqlite_store.ml")],
        capture_output=True, text=True)
    check("A2 patched file parses (ocamlc 4.14.1)", parsed.returncode == 0,
          parsed.stderr.strip()[:200])
    with open(PATCH) as f:
        patch_text = f.read()
    starts = [int(m) for m in re.findall(r"^@@ -(\d+),", patch_text, re.M)]
    check("A3 hunks confined to transport region (orig line < 900)",
          bool(starts) and max(starts) < 900, "hunk starts %s" % starts)
    with open(os.path.join(lib, "sqlite_store.ml")) as f:
        body = f.read()
    for marker in [
            "OPENCODE_SQLITE_TRANSPORT",
            "run_script_locked_extern",
            'external sqlite_open : string -> int array'
            ' = "ocaml_sa_sqlite_open"',
            'external sqlite_run : int -> string -> int array'
            ' = "ocaml_sa_sqlite_run"',
            '"ocaml_sa_sqlite_read"', '"ocaml_sa_sqlite_close"',
            "sqlite_open store.path", "sqlite_run handle script",
            "sqlite_read handle chunk 0 want",
            "sqlite_close handle",
            "wal_exempt_logged",
            "if wal then"]:
        check("A4 marker " + marker, marker in body)
    # caller shape: local externals only; the stock Unix interface
    # has no sqlite values, a qualified call would not typecheck
    check("A4b no qualified Unix.sqlite call", "Unix.sqlite" not in body)
    # spawn path retained verbatim: sentinel pump still present
    check("A5 spawn sentinel pump retained",
          "__lion_sqlite_done_" in body and "run_script_locked_spawn" in body)


# ---------------------------------------------------------------- B
def hexs(s):
    return "CAST(x'%s' AS TEXT)" % s.encode().hex()


def encoded(cols, rest):
    parts = ["(CASE WHEN (%s) IS NULL THEN 'N' ELSE 'V' || "
             "hex(CAST((%s) AS TEXT)) END)" % (c, c) for c in cols]
    return "SELECT " + " || '|' || ".join(parts) + " " + rest + ";"


class SpawnTransport:
    """Long-lived sqlite3 CLI child, store's current shape."""

    def __init__(self, path):
        self.path = path
        self.proc = None
        self.counter = 0

    def open(self):
        self.proc = subprocess.Popen(
            ["sqlite3", "-batch", "-noheader", "-list", self.path],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1)
        return None  # no wal_exempt on spawn

    @property
    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def run(self, script):
        if not self.alive:
            return (False, "sqlite3 connection is closed")
        self.counter += 1
        sentinel = "__lion_sqlite_done_%d__" % self.counter
        payload = script + "\nSELECT %s;\n" % (
            "(CASE WHEN (%s) IS NULL THEN 'N' ELSE 'V' || "
            "hex(CAST((%s) AS TEXT)) END)" % (hexs(sentinel), hexs(sentinel)))
        self.proc.stdin.write(payload)
        self.proc.stdin.flush()
        lines = []
        want = "V" + sentinel.encode().hex().upper()
        while True:
            line = self.proc.stdout.readline()
            if line == "":
                self.proc = None
                out = "\n".join(l for l in lines if l != "")
                return (False, out or "sqlite3 exited unexpectedly")
            line = line.rstrip("\n")
            if line.upper() == want:
                return (True, lines)
            lines.append(line)

    def close(self):
        if self.alive:
            try:
                self.proc.stdin.write(".quit\n")
                self.proc.stdin.flush()
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()
        self.proc = None


class ExternHost:
    """Simulator of the 112715 host contract over a real engine."""

    def __init__(self, force_wal_exempt=False):
        self.conn = None
        self.blob = b""
        self.pos = 0
        self.bail = True
        self.headers = False
        self.force_wal_exempt = force_wal_exempt

    def open(self, path):
        try:
            self.conn = sqlite3.connect(path, isolation_level=None)
            self.conn.execute("PRAGMA synchronous = NORMAL")
            self.conn.execute("PRAGMA busy_timeout = 5000")
            self.conn.execute("PRAGMA foreign_keys = ON")
            wal_exempt = 0
            if self.force_wal_exempt:
                wal_exempt = 1
            elif path != ":memory:":
                row = self.conn.execute(
                    "PRAGMA journal_mode = WAL").fetchone()
                if not row or row[0].lower() != "wal":
                    wal_exempt = 1
            return (1, 0, wal_exempt)
        except sqlite3.Error:
            return (-1, 5, 0)  # errno-ish, loud

    def _statements(self, script):
        """Yield (kind, text): dot commands and complete SQL."""
        buf = ""
        for raw in script.split("\n"):
            line = raw.strip()
            if not buf and line.startswith("."):
                yield ("dot", line)
            else:
                buf += raw + "\n"
                if sqlite3.complete_statement(buf):
                    yield ("sql", buf)
                    buf = ""
        if buf.strip():
            yield ("sql", buf)

    def run(self, script):
        if self.conn is None:
            self.blob = b"sqlite3 connection is closed"
            self.pos = 0
            return (1, len(self.blob))
        out = []
        status = 0
        for kind, text in self._statements(script):
            if kind == "dot":
                parts = text.split()
                cmd = parts[0].lower()
                arg = parts[1].lower() if len(parts) > 1 else ""
                if cmd == ".bail" and arg in ("on", "off"):
                    self.bail = arg == "on"
                elif cmd == ".mode" and arg == "list":
                    pass
                elif cmd == ".headers" and arg in ("on", "off"):
                    self.headers = arg == "on"
                elif cmd == ".quit":
                    self.close()
                    break
                else:
                    status = 3
                    out = ["unsupported dot-command: " + text]
                    break
                continue
            try:
                cur = self.conn.execute(text)
                if cur.description is not None:
                    if self.headers:
                        out.append("|".join(d[0] for d in cur.description))
                    for row in cur.fetchall():
                        out.append("|".join(
                            "" if v is None else str(v) for v in row))
            except sqlite3.Error as e:
                status = 1
                out = ["Error: " + str(e)]
                if self.bail:
                    break
        self.blob = "".join(l + "\n" for l in out).encode()
        self.pos = 0
        return (status, len(self.blob))

    def read(self, cap):
        if self.conn is None and self.pos >= len(self.blob):
            return -9
        chunk = self.blob[self.pos:self.pos + cap]
        self.pos += len(chunk)
        return chunk

    def close(self):
        if self.conn is not None:
            self.conn.close()  # rolls back open transaction
            self.conn = None
        return 0


class ExternTransport:
    """Caller logic from the patch over the simulated host."""

    def __init__(self, path, force_wal_exempt=False):
        self.path = path
        self.host = ExternHost(force_wal_exempt)
        self.handle = None
        self.wal_logs = 0
        self._wal_logged = False

    def open(self):
        handle, errno, wal_exempt = self.host.open(self.path)
        if errno != 0:
            return ("error", errno)
        self.handle = handle
        if wal_exempt == 1 and not self._wal_logged:
            self._wal_logged = True
            self.wal_logs += 1
        return wal_exempt

    @property
    def alive(self):
        return self.handle is not None

    def _mark_dead(self):
        if self.handle is not None:
            self.host.close()
            self.handle = None

    def run(self, script):
        if self.handle is None:
            return (False, "sqlite3 connection is closed")
        status, blob_len = self.host.run(script)
        acc = b""
        while len(acc) < blob_len:
            chunk = self.host.read(min(8192, blob_len - len(acc)))
            if isinstance(chunk, int) or chunk == b"":
                break
            acc += chunk
        if len(acc) != blob_len:
            self._mark_dead()
            return (False, "sqlite_read: host blob truncated")
        blob = acc.decode()
        if status == 0:
            lines = blob.split("\n")
            if lines and lines[-1] == "":
                lines.pop()
            return (True, [] if blob == "" else lines)
        self._mark_dead()  # mirror CLI death: rollback + lazy respawn
        text = "\n".join(l for l in blob.split("\n") if l != "")
        return (False, text or "sqlite3 exited unexpectedly")

    def close(self):
        self._mark_dead()


class Store:
    """ensure_open / bootstrap shape shared by both transports."""

    def __init__(self, transport, path, wal_line):
        self.t = transport
        self.path = path
        self.wal_line = wal_line
        self.bootstrapped = False

    def connect(self):
        opened = self.t.open()
        if isinstance(opened, tuple):
            return (False, "open errno %s" % (opened[1],))
        script = (".bail on\n.mode list\n.headers off\n"
                  + ("PRAGMA journal_mode = WAL;\n" if self.wal_line else "")
                  + "PRAGMA synchronous = NORMAL;\n"
                  + "PRAGMA busy_timeout = 5000;\n"
                  + "PRAGMA foreign_keys = ON;\n")
        if not self.bootstrapped:
            script += ("CREATE TABLE IF NOT EXISTS t "
                       "(id TEXT PRIMARY KEY, v TEXT);\n")
        ok, res = self.t.run(script)
        if ok:
            self.bootstrapped = True
        return (ok, res)

    def exec(self, script):
        if not self.t.alive:
            if self.path == ":memory:":
                return (False, "sqlite3 connection is closed and "
                               ":memory: cannot be reopened")
            ok, res = self.connect()
            if not ok:
                return (ok, res)
        return self.t.run(script)


def run_sequence(store):
    """Returns list of (name, ok, lines_or_error)."""
    out = []
    out.append(("connect",) + store.connect())
    out.append(("insert",) + store.exec(
        "INSERT INTO t VALUES (%s, %s), (%s, NULL), (%s, %s);" % (
            hexs("a|b"), hexs("héllo\nwörld"), hexs("c"), hexs("d"),
            hexs("x"))))
    out.append(("query",) + store.exec(
        encoded(["id", "v"], "FROM t ORDER BY id")))
    out.append(("bad-sql",) + store.exec("SELECT * FROM nope;"))
    out.append(("after-error-respawn",) + store.exec(
        encoded(["count(*)"], "FROM t")))
    out.append(("begin",) + store.exec("BEGIN IMMEDIATE;"))
    out.append(("txn-insert",) + store.exec(
        "INSERT INTO t VALUES (%s, %s);" % (hexs("txn"), hexs("gone"))))
    out.append(("txn-bad-sql",) + store.exec("INSERT INTO nope VALUES (1);"))
    out.append(("txn-rolled-back",) + store.exec(
        encoded(["count(*)"], "FROM t WHERE id = " + hexs("txn"))))
    out.append(("big",) + store.exec(
        "WITH RECURSIVE c(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM c "
        "WHERE n < 20000) SELECT 'V' || hex(CAST(n AS TEXT)) FROM c;"))
    return out


def part_b(tmp):
    spawn = Store(SpawnTransport(os.path.join(tmp, "spawn.db")),
                  os.path.join(tmp, "spawn.db"), wal_line=True)
    extern = Store(ExternTransport(os.path.join(tmp, "extern.db")),
                   os.path.join(tmp, "extern.db"), wal_line=False)
    a = run_sequence(spawn)
    b = run_sequence(extern)
    for (name, ok_a, res_a), (_, ok_b, res_b) in zip(a, b):
        if ok_a and ok_b:
            if name == "connect":
                # Intentional divergence, caller ignores these lines
                # (Ok _): spawn pragma script answers the WAL row,
                # extern host open owns journal_mode so no WAL row.
                check("B connect both ok (pragma answer rows differ "
                      "by design)", True,
                      "spawn=%r extern=%r" % (res_a, res_b))
                continue
            same = res_a == res_b
            detail = ""
            if name == "big":
                detail = "%d lines" % len(res_a)
            elif not same:
                detail = "spawn=%r extern=%r" % (res_a[:3], res_b[:3])
            check("B " + name + " lines identical", same, detail)
        else:
            check("B " + name + " both error", not ok_a and not ok_b,
                  "spawn=%r extern=%r" % (res_a, res_b))
    spawn.t.close()
    extern.t.close()

    # unsupported dot-command: extern loud status 3 path, never executes
    marker = os.path.join(tmp, "shell-ran")
    ext2 = Store(ExternTransport(os.path.join(tmp, "dot.db")),
                 os.path.join(tmp, "dot.db"), wal_line=False)
    ext2.connect()
    ok, res = ext2.exec(".shell touch " + marker)
    check("B .shell rejected loud, not executed",
          not ok and "unsupported dot-command" in res
          and not os.path.exists(marker), repr(res))
    ok, _ = ext2.exec(encoded(["1"], ""))
    check("B respawn after dot rejection", ok)
    ext2.t.close()

    # wal_exempt logged exactly once across reconnects
    ext3 = Store(ExternTransport(os.path.join(tmp, "wal.db"),
                                 force_wal_exempt=True),
                 os.path.join(tmp, "wal.db"), wal_line=False)
    ext3.connect()
    ext3.exec("SELECT * FROM nope;")   # dies, respawns on next exec
    ext3.exec(encoded(["1"], ""))
    check("B wal_exempt logged once", ext3.t.wal_logs == 1,
          "logs=%d" % ext3.t.wal_logs)
    ext3.t.close()

    # :memory: cannot reopen on either transport
    for label, store in [
            ("spawn", Store(SpawnTransport(":memory:"), ":memory:", True)),
            ("extern", Store(ExternTransport(":memory:"), ":memory:",
                             False))]:
        store.connect()
        store.exec("SELECT * FROM nope;")
        ok, res = store.exec(encoded(["1"], ""))
        check("B :memory: cannot reopen (%s)" % label,
              not ok and "cannot be reopened" in res, repr(res))
        store.t.close()


def main():
    with tempfile.TemporaryDirectory(prefix="g7-probe-") as tmp:
        part_a(tmp)
        part_b(tmp)
    print("RESULT: %s (%d failures)" % ("OK" if not failures else "FAIL",
                                        len(failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
