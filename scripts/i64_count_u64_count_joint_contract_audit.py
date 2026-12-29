#!/usr/bin/env python3
"""Audit: extern i64-count by u64-count joint.

The i64 count is crossed with ptr count and with
return type, and the u64 count with ptr and return,
but the two 64-bit word lanes have never been
crossed with each other. A host marshalling signed
and unsigned words wants to know whether they
travel together:

- 9 of the 20 joint cells (i64 counts 0..3 by u64
  counts 0..4) are occupied. Row totals are
  134/13/1/2 and column totals 67/61/16/4/2, so
  the wide unsigned tail is sealed to the 0-i64
  row: all 22 exits taking 2 or more u64 take no
  i64 at all.
- The two lanes almost never travel together:
  only 2 of the 150 exits take both, exactly
  sa_std_fs_file_seek at 1/1 and
  sa_fs_set_times_ms at 2/1. The other 14 i64
  exits take no u64, and 81 exits take u64 only.
  Neither lane appears on 53 exits.
- The modal cell is 0 i64 by 1 u64 with 59, then
  0/0 at 53: the two modal cells are both in the
  no-i64 row and cover 112 of 150. The largest
  i64 cell is 1/0 at 12, and the 3-i64 pair
  (sa_setitimer, sa_ioctl) takes no u64.

This audit pins the joint so a wide-u64 exit
gaining an i64 parameter, or a third exit mixing
the signed and unsigned lanes, is a visible host
decision rather than a silent shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 9 of 20 cells
  occupied, row totals 134/13/1/2, column totals
  67/61/16/4/2;
- 2-or-more u64 sealed to 0 i64 (22 exits);
  both lanes on exactly 2 exits, named;
- modal cells 0/1 59, 0/0 53; largest i64 cell
  1/0 at 12; i64-only 14, u64-only 81, neither 53;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i64_count_u64_count_joint_contract_audit.py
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


rows = [(name, ptypes(params).count("i64"),
         ptypes(params).count("u64"))
        for name, params, _ret in decls]
joint = collections.Counter((i, u) for _n, i, u in rows)

check("9 of 20 cells occupied",
      len(joint) == 9, str(sorted(joint.items())))
check("i64 row totals 134/13/1/2",
      [sum(v for (i, _u), v in joint.items() if i == k)
       for k in range(4)] == [134, 13, 1, 2])
check("u64 column totals 67/61/16/4/2",
      [sum(v for (_i, u), v in joint.items() if u == k)
       for k in range(5)] == [67, 61, 16, 4, 2])
check("full joint table exact",
      dict(joint) == {(0, 0): 53, (0, 1): 59, (0, 2): 16,
                      (0, 3): 4, (0, 4): 2,
                      (1, 0): 12, (1, 1): 1,
                      (2, 1): 1, (3, 0): 2},
      str(sorted(joint.items())))
check("2-or-more u64 sealed to 0 i64, 22 exits",
      all(i == 0 for _n, i, u in rows if u >= 2)
      and sum(1 for _n, _i, u in rows if u >= 2) == 22)
check("both lanes on exactly 2 named exits",
      sorted((n, i, u) for n, i, u in rows if i >= 1 and u >= 1)
      == [("sa_fs_set_times_ms", 2, 1),
          ("sa_std_fs_file_seek", 1, 1)])
check("i64-only 14, u64-only 81, neither 53",
      sum(1 for _n, i, u in rows if i >= 1 and u == 0) == 14
      and sum(1 for _n, i, u in rows if i == 0 and u >= 1) == 81
      and sum(1 for _n, i, u in rows if i == 0 and u == 0) == 53)
check("2-or-more i64 tail exact shapes",
      sorted((n, i, u) for n, i, u in rows if i >= 2)
      == [("sa_fs_set_times_ms", 2, 1),
          ("sa_ioctl", 3, 0), ("sa_setitimer", 3, 0)])
check("modal cells 0/1 59, 0/0 53",
      joint.most_common(2) == [((0, 1), 59), ((0, 0), 53)],
      str(joint.most_common(2)))
check("largest i64 cell 1/0 at 12",
      max((v, k) for k, v in joint.items() if k[0] >= 1)
      == (12, (1, 0)))
check("3-or-more u64 tail exact, all 0 i64",
      sorted(n for n, _i, u in rows if u >= 3)
      == ["sa_aes_gcm_decrypt", "sa_aes_gcm_encrypt",
          "sa_pty_spawn_cwd", "sa_std_process_spawn_command_ext",
          "sa_term_epoll_ctl", "sa_unix_execve"])

check("README index lists i64-count u64-count joint audit",
      "scripts/i64_count_u64_count_joint_contract_audit.py"
      in readme)
check("ci.yml runs i64-count u64-count joint audit",
      "python3 scripts/i64_count_u64_count_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
