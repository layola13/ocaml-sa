#!/usr/bin/env python3
"""Audit: extern i32 by u64 by ptr three-lane joint.

The five parameter lanes (ptr, u64, i64, f64, i32)
have been crossed pairwise, and three three-lane
joints (f64/u64/ptr, i32/i64/f64, i32/i64/ptr) are
pinned. This audit crosses the fd/flag i32 lane,
the handle/length u64 lane and the pointer buffer
lane together -- the three a wasm host marshals
side by side on ordinary IO-shaped exits:

- 28 of the 140 joint cells (i32 counts 0..3 by
  u64 counts 0..4 by ptr counts 0..6) are occupied.
  Lane totals are i32 124/18/7/1, u64 67/61/16/4/2
  and ptr 69/41/30/4/4/0/2 (5 ptr never occurs,
  6 ptr is the aes-gcm pair at 4 u64).
- All eight presence patterns occur, and all three
  lanes travel together on 8 exits: five at 1/1/1
  (access, chmod, pty_poll, sigprocmask,
  getsockopt_int), setsockopt at 1/2/1,
  term_epoll_wait at 1/2/2 and
  spawn_command_ext at 1/3/4. The patterns are
  u64+ptr 56, none 40, u64-only 17, ptr-only 11,
  i32-only 10, all-three 8, i32+ptr 6 and
  i32+u64 2.
- The modal cell is 0/0/0 with 40 of 150, ahead
  of 0/1/1 at 22 and 0/1/2 at 15: the plain
  handle-plus-buffer shape is the workhorse once
  the fd/flag lane is absent.

This audit pins the joint so a new exit mixing
the three lanes, or widening any of the eight
all-three shapes, is a visible host decision
rather than a silent shape change.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 28 of 140
  cells occupied, lane totals as above;
- full joint table exact; presence patterns exact,
  all-three exactly the eight named exits;
- modal cells 0/0/0 40, 0/1/1 22, 0/1/2 15;
- README scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/i32_u64_ptr_three_lane_joint_contract_audit.py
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
         ptypes(params).count("u64"),
         ptypes(params).count("ptr"))
        for name, params, _ret in decls]
joint = collections.Counter((a, b, c) for _n, a, b, c in rows)

check("28 of 140 cells occupied",
      len(joint) == 28, str(sorted(joint.items())))
check("i32 lane totals 124/18/7/1",
      [sum(1 for _n, a, _b, _c in rows if a == k)
       for k in range(4)] == [124, 18, 7, 1])
check("u64 lane totals 67/61/16/4/2",
      [sum(1 for _n, _a, b, _c in rows if b == k)
       for k in range(5)] == [67, 61, 16, 4, 2])
check("ptr lane totals 69/41/30/4/4/0/2",
      [sum(1 for _n, _a, _b, c in rows if c == k)
       for k in range(7)] == [69, 41, 30, 4, 4, 0, 2])
check("full joint table exact",
      dict(joint) == {(0, 0, 0): 40, (0, 0, 1): 6, (0, 0, 2): 4,
                      (0, 0, 3): 1, (0, 1, 0): 14, (0, 1, 1): 22,
                      (0, 1, 2): 15, (0, 1, 3): 1, (0, 1, 4): 2,
                      (0, 2, 0): 2, (0, 2, 1): 1, (0, 2, 2): 10,
                      (0, 2, 3): 1, (0, 3, 0): 1, (0, 3, 3): 1,
                      (0, 3, 4): 1, (0, 4, 6): 2,
                      (1, 0, 0): 4, (1, 0, 1): 5, (1, 1, 0): 1,
                      (1, 1, 1): 5, (1, 2, 1): 1, (1, 2, 2): 1,
                      (1, 3, 4): 1,
                      (2, 0, 0): 5, (2, 0, 1): 1, (2, 1, 0): 1,
                      (3, 0, 0): 1},
      str(sorted(joint.items())))
check("presence patterns all eight exact",
      collections.Counter((a > 0, b > 0, c > 0)
                          for _n, a, b, c in rows)
      == {(False, True, True): 56,
          (False, False, False): 40,
          (False, True, False): 17,
          (False, False, True): 11,
          (True, False, False): 10,
          (True, True, True): 8,
          (True, False, True): 6,
          (True, True, False): 2})
check("all-three exits exactly the eight named",
      sorted((n, a, b, c) for n, a, b, c in rows if a and b and c)
      == [("sa_access", 1, 1, 1), ("sa_chmod", 1, 1, 1),
          ("sa_pty_poll", 1, 1, 1), ("sa_sigprocmask", 1, 1, 1),
          ("sa_std_net_socket_getsockopt_int", 1, 1, 1),
          ("sa_std_net_socket_setsockopt", 1, 2, 1),
          ("sa_std_process_spawn_command_ext", 1, 3, 4),
          ("sa_term_epoll_wait", 1, 2, 2)])
check("no exit carries 2+ i32 with u64 and ptr together",
      not [n for n, a, b, c in rows if a >= 2 and b and c])
check("modal cells 0/0/0 40, 0/1/1 22, 0/1/2 15",
      joint.most_common(3)
      == [((0, 0, 0), 40), ((0, 1, 1), 22), ((0, 1, 2), 15)],
      str(joint.most_common(3)))

check("README index lists i32 u64 ptr three-lane joint audit",
      "scripts/i32_u64_ptr_three_lane_joint_contract_audit.py"
      in readme)
check("ci.yml runs i32 u64 ptr three-lane joint audit",
      "python3 scripts/i32_u64_ptr_three_lane_joint_contract_audit.py"
      in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
