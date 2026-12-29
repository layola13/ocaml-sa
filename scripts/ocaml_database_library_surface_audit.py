#!/usr/bin/env python3
"""Audit: the OCaml database-library surface.

The dbm audit pins the stdlib Dbm surface and the
async/web audits pin Lwt/Dream, but nothing pinned
the established OCaml database library surface
(found 2026-12-29): Caqti, PGOCaml, the sqlite3
binding, mysql, postgresql and redis clients are
how most OCaml programs reach a database, and a
user project written against one of them has no
step here.  Census: no tracked .ml names caqti,
Caqti, pgocaml, PGOCaml, Sqlite3, mysql, Mysql,
MySQL, postgresql, Postgresql, PostgreSQL, redis,
Redis, mongodb, MongoDB, mariadb, MariaDB,
Database, SQL, Sqlite -- all zero, quoted or bare;
the words sqlite3, sqlite, SQLite, sql and database
appear only in the unix_sqlite example, vendored
unix and the unix/threads probes exactly as
censused below -- that is a long-lived sqlite3
subprocess shape over pipes, not a database
binding -- and no tracked path carries a
database-library token besides this audit, the
three sqlite-named example/probe files aside.
This frontend compiles OCaml source to SA itself;
persistence here is the vendored Unix/file surface
plus subprocesses over the SA extern host contract,
not a database library.  That shape should change
only deliberately, not drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent database-library names appear nowhere in
  any tracked .ml, quoted names included;
- the words sqlite3, sqlite, SQLite, sql and
  database count exactly as censused;
- sqlite-named paths exactly the known three, no
  other database-library-token path besides this
  audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_database_library_surface_audit.py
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
STDLIB_ML = [
    "stdlib/arg.ml", "stdlib/array.ml", "stdlib/atomic.ml",
    "stdlib/bool.ml", "stdlib/buffer.ml", "stdlib/bytes.ml",
    "stdlib/camlinternalAtomic.ml", "stdlib/camlinternalFormat.ml", "stdlib/camlinternalFormatBasics.ml",
    "stdlib/char.ml", "stdlib/condition.ml", "stdlib/ephemeron.ml",
    "stdlib/event.ml", "stdlib/filename.ml", "stdlib/format.ml",
    "stdlib/fun.ml", "stdlib/hashtbl.ml", "stdlib/in_channel.ml",
    "stdlib/int.ml", "stdlib/list.ml", "stdlib/map.ml",
    "stdlib/marshal.ml", "stdlib/mutex.ml", "stdlib/obj.ml",
    "stdlib/option.ml", "stdlib/out_channel.ml", "stdlib/printexc.ml",
    "stdlib/printf.ml", "stdlib/queue.ml", "stdlib/random.ml",
    "stdlib/result.ml", "stdlib/scanf.ml", "stdlib/semaphore.ml",
    "stdlib/seq.ml", "stdlib/set.ml", "stdlib/stack.ml",
    "stdlib/string.ml", "stdlib/thread.ml", "stdlib/uchar.ml",
    "stdlib/unix.ml", "stdlib/weak.ml",
]

ZERO_WORDS = ["caqti", "Caqti", "pgocaml", "PGOCaml",
              "Pgocaml", "Sqlite3", "mysql", "Mysql",
              "MySQL", "postgresql", "Postgresql",
              "PostgreSQL", "redis", "Redis", "mongodb",
              "MongoDB", "mariadb", "MariaDB",
              "Database", "SQL", "Sqlite"]
QUOTED_ZERO = ['"caqti"', '"Caqti"', '"pgocaml"',
               '"PGOCaml"', '"Sqlite3"', '"mysql"',
               '"postgresql"', '"redis"']
WORD_COUNTS = {
    "sqlite3": {"examples/unix_sqlite.ml": 5,
                "stdlib/unix.ml": 1,
                "test/threads/22_ococ_shape.ml": 1,
                "test/unix/17_sqlite_shape.ml": 1,
                "test/unix/24_fork_sqlite.ml": 5,
                "test/unix/31_access_path.ml": 2},
    "sqlite": {"stdlib/unix.ml": 1,
               "test/unix/17_sqlite_shape.ml": 1,
               "test/unix/24_fork_sqlite.ml": 6,
               "test/unix/34_select_many_waiters.ml": 3},
    "SQLite": {"examples/unix_sqlite.ml": 1,
               "stdlib/unix.ml": 1,
               "test/unix/24_fork_sqlite.ml": 1},
    "sql": {"examples/unix_sqlite.ml": 2},
    "database": {"test/unix/24_fork_sqlite.ml": 1},
}
SQLITE_PATHS = ["examples/unix_sqlite.ml",
                "test/unix/17_sqlite_shape.ml",
                "test/unix/24_fork_sqlite.ml"]
SELF = "scripts/ocaml_database_library_surface_audit.py"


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
stdlib_ml = sorted(p for p in tracked
                   if p.startswith("stdlib/")
                   and p.endswith(".ml"))
check("vendored stdlib .ml set exactly as censused",
      stdlib_ml == STDLIB_ML, str(stdlib_ml))
all_ml = [p for p in tracked if p.endswith(".ml")]
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for word in ZERO_WORDS:
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + word] += n
check("absent database-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent database-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_COUNTS.items()):
    counts = {}
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            counts[p] = n
    check("word count %s exactly as censused" % word,
          counts == expected, str(counts))
sqlite_paths = sorted(p for p in tracked
                      if "sqlite" in p.lower())
check("sqlite-named paths exactly the known three",
      sqlite_paths == SQLITE_PATHS, str(sqlite_paths))
paths = sorted(
    p for p in tracked
    if re.search(r"caqti|pgocaml|mysql|postgres|redis|mongo|database_library", p.lower())
    and p != SELF)
check("no tracked database-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
