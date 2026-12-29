#!/usr/bin/env python3
"""Audit: the strerror split-table census.

Errno messages live in two tables on purpose. The runtime
template in bin/main.ml carries the errnos the Sys and channel
surface can produce, so every program that prints a line pays
for those strings. stdlib/unix.ml carries the socket and
process extras in Unix.error_message, so only programs linking
Unix pay for them. Nothing counted the split, so a named errno
could fall out of both tables and degrade to the unknown shape
silently, or land in both and bloat every binary.

Pinned, 2026-12-30:
- the runtime table has exactly 33 entries, the Unix table
  exactly 36, and the two are disjoint;
- their union covers every one of the 67 named errnos
  error_of_errno can produce, plus exactly two runtime-only
  extras with no Unix.error constructor: 26 (ETXTBSY) and
  122 (EDQUOT), which only the Sys/channel surface raises;
- error_of_errno and errno_of_error are exact inverses over
  the named set; EWOULDBLOCK is only an alias for 11 in
  errno_of_error and is never produced by error_of_errno
  (stock answers EAGAIN);
- the unknown shape is one place: the runtime table falls
  back to "Unknown error " ^ n, and the Unix table delegates
  its fallback to strerror_rt, the ocaml_sa_strerror prim
  (arity 1 in the frontend prim table), so an unlisted errno
  spells the same through Sys_error and Unix_error;
- every message in both tables is non-empty and no message
  text is duplicated across the split;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/strerror_table_audit.py
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]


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


main_ml = read_text("bin/main.ml")
unix_ml = read_text("stdlib/unix.ml")
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")


def segment(src, start, end):
    i = src.index(start)
    return src[i:src.index(end, i)]


def msg_table(src, start, end):
    seg = segment(src, start, end)
    return {int(a): b for a, b in
            re.findall(r'\|\s*(\d+)\s*->\s*"([^"]*)"', seg)}


runtime = msg_table(main_ml, "let strerror = function", "let sys_error")
unix_extra = msg_table(unix_ml, "let error_message e =",
                       "let rec update_table")

RUNTIME_KEYS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 16, 17,
                18, 19, 20, 21, 22, 23, 24, 26, 27, 28, 29, 30, 31,
                32, 36, 39, 40, 122]
UNIX_KEYS = [10, 25, 33, 34, 35, 37, 38, 75] + list(range(88, 116))

check("runtime table is exactly the 33 channel errnos",
      sorted(runtime) == RUNTIME_KEYS,
      "keys %r" % (sorted(runtime),))
check("unix table is exactly the 36 socket/process extras",
      sorted(unix_extra) == UNIX_KEYS,
      "keys %r" % (sorted(unix_extra),))
check("the two tables are disjoint",
      not (set(runtime) & set(unix_extra)),
      "overlap %r" % (sorted(set(runtime) & set(unix_extra)),))

# error_of_errno: number -> constructor; errno_of_error: the
# inverse, with EAGAIN | EWOULDBLOCK sharing 11.
seg = segment(unix_ml, "let error_of_errno", "let errno_of_error")
named = {int(a): b for a, b in
         re.findall(r'\|\s*(\d+)\s*->\s*(E[A-Z0-9]+)', seg)}
seg = segment(unix_ml, "let errno_of_error", "(* glibc strerror")
inverse = {}
for names, num in re.findall(
        r'\|\s*((?:E[A-Z0-9]+\s*\|\s*)*E[A-Z0-9]+)\s*->\s*(\d+)', seg):
    for name in names.split("|"):
        inverse[name.strip()] = int(num)

check("67 named errnos, each with a message in one table",
      len(named) == 67
      and set(named) <= set(runtime) | set(unix_extra),
      "named %d uncovered %r" % (
          len(named),
          sorted(set(named) - set(runtime) - set(unix_extra))))
check("union adds only 26 and 122 beyond the named set",
      sorted((set(runtime) | set(unix_extra)) - set(named))
      == [26, 122])
check("error_of_errno and errno_of_error are exact inverses",
      all(inverse.get(name) == num for num, name in named.items())
      and set(inverse) == set(named.values()) | {"EWOULDBLOCK"},
      "inverse-only %r" % (
          sorted(set(inverse) - set(named.values())),))
check("EWOULDBLOCK aliases 11 and is never produced",
      inverse.get("EWOULDBLOCK") == 11
      and named.get(11) == "EAGAIN"
      and "EWOULDBLOCK" not in named.values())

check("runtime fallback is the glibc unknown shape",
      '| n -> "Unknown error " ^ string_of_int n' in main_ml)
check("unix fallback delegates to the runtime table",
      "| n -> strerror_rt n" in unix_ml
      and 'external strerror_rt : int -> string'
          ' = "ocaml_sa_strerror"' in unix_ml)
check("ocaml_sa_strerror prim is arity 1 in the frontend",
      re.search(r'\("ocaml_sa_strerror", \{ prim_arity = 1;',
                main_ml) is not None)

messages = list(runtime.values()) + list(unix_extra.values())
check("every message non-empty, none duplicated across tables",
      all(messages) and len(messages) == len(set(messages)),
      "messages %d distinct %d" % (len(messages), len(set(messages))))

check("README scripts index lists this audit",
      "- scripts/strerror_table_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/strerror_table_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
