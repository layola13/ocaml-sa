#!/usr/bin/env python3
"""Audit: extern i32-count by u64-count joint.

The i32 lane is crossed with return type and ptr
count, and the u64 lane with ptr, i64, f64 and
return, but the fd/flag lane and the unsigned lane
never have been crossed with each other. A host
marshalling both wants to know whether they travel
together:

- 12 of the 20 joint cells (i32 counts 0..3 by u64
  counts 0..4) are occupied. Row totals are
  124/18/7/1 and column totals 67/61/16/4/2.
- The lanes travel together on only 10 exits
  against 16 i32-only and 73 u64-only, with 51
  taking neither. Six of the 10 sit at 1 by 1, and
  the only exit with 3 or more u64 beside an i32
  is sa_std_process_spawn_command_ext (1 by 3).
- The 2-or-more i32 tail (8 exits) is u64-free
  seven times, sa_std_net_socket_setsockopt_int
  (2 by 1) the lone exception, and the 3-i32 row
  is sa_dup2 alone.
- The modal cell is 0/1 with 54 of 150, ahead of
  0/0 at 51; the top two both sit in the no-i32
  row and cover 105 of 150.

This audit pins the joint so a first wide-u64 exit
also taking i32s, or a second 3-i32 exit, is a
visible host decision rather than a silent shape
change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 12 of 20 cells
  occupied, row totals 124/18/7/1, column totals
  67/61/16/4/2;
- full joint table exact; both lanes 10, i32-only
  16, u64-only 73, neither 51;
- co-travelling exits named, 6 of 10 at 1 by 1,
  3-or-more u64 beside i32 exactly
  sa_std_process_spawn_command_ext;
- 2-or-more i32 tail named, u64-free seven of
  eight, 3-i32 row exactly sa_dup2;
- modal cells 0/1 54, 0/0 51, 0/2 14;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i32_count_u64_count_joint_contract_audit.py
"""

import collections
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
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")

decls = re.findall(
    r"^@extern (sa_[a-z0-9_]+)\(([^)]*)\)\s*->\s*([a-z0-9]+)",
    main_ml, re.M)
check("150 extern declarations", len(decls) == 150, str(len(decls)))


def ptypes(params):
    if not params.strip():
        return []
    return [t.rsplit(":", 1)[-1].strip() for t in params.split(",")]


rows = [(name, ptypes(params).count("i32"),
         ptypes(params).count("u64"))
        for name, params, _ret in decls]
joint = collections.Counter((a, b) for _n, a, b in rows)

check("12 of 20 cells occupied",
      len(joint) == 12, str(sorted(joint.items())))
check("i32 row totals 124/18/7/1",
      [sum(v for (a, _b), v in joint.items() if a == k)
       for k in range(4)] == [124, 18, 7, 1])
check("u64 column totals 67/61/16/4/2",
      [sum(v for (_a, b), v in joint.items() if b == k)
       for k in range(5)] == [67, 61, 16, 4, 2])
check("full joint table exact",
      dict(joint) == {(0, 0): 51, (0, 1): 54, (0, 2): 14,
                      (0, 3): 3, (0, 4): 2, (1, 0): 9,
                      (1, 1): 6, (1, 2): 2, (1, 3): 1,
                      (2, 0): 6, (2, 1): 1, (3, 0): 1},
      str(sorted(joint.items())))
check("both 10, i32-only 16, u64-only 73, neither 51",
      (sum(1 for _n, a, b in rows if a and b),
       sum(1 for _n, a, b in rows if a and not b),
       sum(1 for _n, a, b in rows if b and not a),
       sum(1 for _n, a, b in rows if not a and not b))
      == (10, 16, 73, 51))
check("co-travelling exits exact, 6 of 10 at 1 by 1",
      sorted((n, a, b) for n, a, b in rows if a and b)
      == [("sa_access", 1, 1), ("sa_chmod", 1, 1),
          ("sa_pty_poll", 1, 1), ("sa_sigprocmask", 1, 1),
          ("sa_std_net_socket_getsockopt_int", 1, 1),
          ("sa_std_net_socket_setsockopt", 1, 2),
          ("sa_std_net_socket_setsockopt_int", 2, 1),
          ("sa_std_net_tcp_stream_set_nonblocking", 1, 1),
          ("sa_std_process_spawn_command_ext", 1, 3),
          ("sa_term_epoll_wait", 1, 2)])
check("3-or-more u64 beside i32 exactly spawn_command_ext",
      [(n, a, b) for n, a, b in rows if b >= 3 and a]
      == [("sa_std_process_spawn_command_ext", 1, 3)])
check("2-or-more i32 tail exact, u64-free seven of eight",
      sorted((n, a, b) for n, a, b in rows if a >= 2)
      == [("sa_dup2", 3, 0), ("sa_fchmod", 2, 0),
          ("sa_fcntl", 2, 0),
          ("sa_std_net_socket_setsockopt_int", 2, 1),
          ("sa_unix_kill", 2, 0), ("sa_unix_lockf", 2, 0),
          ("sa_unix_setpgid", 2, 0),
          ("sa_unix_waitpid", 2, 0)])
check("3-i32 row exactly sa_dup2",
      [n for n, a, _b in rows if a == 3] == ["sa_dup2"])
check("modal cells 0/1 54, 0/0 51, 0/2 14",
      joint.most_common(3)
      == [((0, 1), 54), ((0, 0), 51), ((0, 2), 14)],
      str(joint.most_common(3)))

check("README index lists i32-count u64-count joint audit",
      "scripts/i32_count_u64_count_joint_contract_audit.py"
      in readme)
check("ci.yml runs i32-count u64-count joint audit",
      "python3 scripts/i32_count_u64_count_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
