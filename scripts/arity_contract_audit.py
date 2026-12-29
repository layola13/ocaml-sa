#!/usr/bin/env python3
"""Audit: the arity census.

How many parameters a backend exit takes is contract a host
implementing the exits (sunny's JS host, xiaohuoche's WASM
host) meets one signature at a time, and the shape of the
whole set matters: a host can write a generic marshaller for
the common widths and hand-check the few wide ones, but only
if the wide set is known and stays small. The 150 extern
declarations distribute as:

- 0 params x14, 1 x41, 2 x33, 3 x30, 4 x16, 5 x9, 6 x3 --
  146 of 150 exits take at most six parameters, and 118
  take at most three;
- then a gap: no exit takes 7, 8 or 11 parameters;
- the wide tail is exactly four exits: sa_pty_spawn_cwd (9),
  sa_aes_gcm_encrypt and sa_aes_gcm_decrypt (10 each), and
  sa_std_process_spawn_command_ext (12, the widest). These
  four are the only signatures a host must marshal
  parameter by parameter with no generic shortcut, and each
  is a spawn/crypto composite whose width is inherent.

The 14 zero-parameter exits are pinned as an exact set:
twelve pure readings (the three sa_time_* clocks,
sa_last_errno, sa_env_current_dir/current_exe, the four
sa_std_process_* id getters, sa_signal_pending,
sa_thr_tls_get) plus the two actions sa_unix_fork and
sa_unix_setsid, which take no input because the process
itself is the input. A new zero-parameter exit that is
neither a reading nor one of those actions is a design
smell this audit forces into the open.

Pinned, 2026-12-30:
- exactly 150 extern declarations, arity distribution
  0:14 1:41 2:33 3:30 4:16 5:9 6:3 9:1 10:2 12:1, no
  other arity (7, 8, 11 absent);
- the zero-parameter set and the wide (>=9) set exactly as
  pinned below; the three 6-parameter exits exactly
  sa_std_fs_open_options, sa_fs_chown, sa_unix_execve;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/arity_contract_audit.py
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

exts = re.findall(r"^@extern (sa_[a-z0-9_]+)\(([^)]*)\) -> (\w+)",
                  main_ml, re.M)
check("150 extern declarations", len(exts) == 150, str(len(exts)))


def arity(params):
    return len([x for x in params.split(",") if x.strip()])


dist = collections.Counter(arity(p) for _n, p, _r in exts)
check("arity distribution exactly pinned",
      dist == collections.Counter(
          {0: 14, 1: 41, 2: 33, 3: 30, 4: 16, 5: 9, 6: 3,
           9: 1, 10: 2, 12: 1}),
      str(sorted(dist.items())))
check("no 7/8/11-parameter exit",
      all(k not in dist for k in (7, 8, 11)))
check("146 exits take at most 6 params",
      sum(v for k, v in dist.items() if k <= 6) == 146)
check("118 exits take at most 3 params",
      sum(v for k, v in dist.items() if k <= 3) == 118)

PINNED_ZERO = [
    'sa_env_current_dir', 'sa_env_current_exe', 'sa_last_errno',
    'sa_signal_pending', 'sa_std_process_group_id',
    'sa_std_process_id', 'sa_std_process_parent_id',
    'sa_std_process_user_id', 'sa_thr_tls_get',
    'sa_time_cpu_ns', 'sa_time_instant_ns', 'sa_time_unix_ns',
    'sa_unix_fork', 'sa_unix_setsid',
]
zero = sorted(n for n, p, _r in exts if arity(p) == 0)
check("zero-parameter set exactly the pinned 14",
      zero == sorted(PINNED_ZERO),
      str(sorted(set(zero) ^ set(PINNED_ZERO))))

wide = sorted((arity(p), n) for n, p, _r in exts if arity(p) >= 9)
check("wide exits exactly pty_spawn_cwd 9, aes_gcm pair 10, "
      "spawn_command_ext 12",
      wide == [(9, 'sa_pty_spawn_cwd'),
               (10, 'sa_aes_gcm_decrypt'),
               (10, 'sa_aes_gcm_encrypt'),
               (12, 'sa_std_process_spawn_command_ext')],
      str(wide))

six = sorted(n for n, p, _r in exts if arity(p) == 6)
check("6-parameter exits exactly the pinned 3",
      six == ['sa_fs_chown', 'sa_std_fs_open_options',
              'sa_unix_execve'],
      str(six))

check("README index lists arity audit",
      "scripts/arity_contract_audit.py" in readme)
check("ci.yml runs arity audit",
      "python3 scripts/arity_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
