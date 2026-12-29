#!/usr/bin/env python3
"""Audit: the signature-shape census.

A host implementing the backend exits (sunny's JS host,
xiaohuoche's WASM host) marshals by signature, not by name:
exits with the same parameter-type list and return type take
the same generic marshaller, and only the semantics differ.
Folded that way the 150 extern declarations collapse to 69
distinct shapes:

- 45 shapes are singletons (one exit each, hand-checked);
- 10 shapes hold 2 exits, 3 hold 3, 5 hold 4, 2 hold 6,
  and one each holds 7, 8, 11 and 18;
- so 105 of 150 exits share a shape with at least one other
  exit, and 11 shapes of size >= 4 cover 76 exits -- half
  the surface marshals through eleven generic paths.

The big families, pinned as exact member sets below:

- (f64) -> f64 x18: exactly the unary sa_math_* functions;
  a float crosses the boundary only inside this family and
  the two binary math exits, never as i64 bits;
- () -> i64 x11: the pure readings (three clocks,
  last_errno, env current_dir/current_exe, four process id
  getters, signal_pending) -- the twelfth pure reading,
  sa_thr_tls_get, answers u64 and sits in its own shape,
  so () -> i64 is never a handle or a word to mask;
- (ptr, u64) -> i64 x8: one length-prefixed byte string in,
  a status or length word out (env get/remove, chroot,
  remove_dir, exists, remove, random_bytes, set_current_dir);
- (u64, ptr) -> i64 x7: a handle in, an out slot filled;
- (ptr, u64, ptr) -> i64 x6 and (u64) -> i64 x6.

A new exit that lands in an existing shape inherits that
shape's marshaller for free; a new shape is a new host
obligation. This audit pins the shape count, the size
distribution and the six largest families so a new shape
cannot appear silently.

Pinned, 2026-12-30:
- exactly 150 extern declarations, 69 distinct shapes,
  size distribution 1:45 2:10 3:3 4:5 6:2 7:1 8:1 11:1
  18:1, no shape of size 5 or 9/10/12+;
- 105 exits in multi-exit shapes, 11 shapes >= 4 covering
  76 exits;
- the six families above exactly as pinned below;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/signature_shape_contract_audit.py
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


def shape(params, ret):
    types = [x.rsplit(":", 1)[-1].strip()
             for x in params.split(",") if x.strip()]
    return tuple(types) + (ret,)


groups = collections.defaultdict(list)
for name, params, ret in exts:
    groups[shape(params, ret)].append(name)

check("69 distinct signature shapes", len(groups) == 69,
      str(len(groups)))

sizes = collections.Counter(len(v) for v in groups.values())
check("shape size distribution exactly pinned",
      sizes == collections.Counter(
          {1: 45, 2: 10, 3: 3, 4: 5, 6: 2, 7: 1, 8: 1,
           11: 1, 18: 1}),
      str(sorted(sizes.items())))

check("105 exits share a shape with another exit",
      sum(len(v) for v in groups.values() if len(v) > 1) == 105)
check("11 shapes of size >= 4 cover 76 exits",
      sum(1 for v in groups.values() if len(v) >= 4) == 11
      and sum(len(v) for v in groups.values()
              if len(v) >= 4) == 76)

PINNED = {
    ('f64', 'f64'): [
        'sa_math_acos', 'sa_math_asin', 'sa_math_atan',
        'sa_math_ceil', 'sa_math_cos', 'sa_math_cosh',
        'sa_math_exp', 'sa_math_expm1', 'sa_math_floor',
        'sa_math_log', 'sa_math_log10', 'sa_math_log1p',
        'sa_math_log2', 'sa_math_sin', 'sa_math_sinh',
        'sa_math_sqrt', 'sa_math_tan', 'sa_math_tanh',
    ],
    ('i64',): [
        'sa_env_current_dir', 'sa_env_current_exe',
        'sa_last_errno', 'sa_signal_pending',
        'sa_std_process_group_id', 'sa_std_process_id',
        'sa_std_process_parent_id', 'sa_std_process_user_id',
        'sa_time_cpu_ns', 'sa_time_instant_ns',
        'sa_time_unix_ns',
    ],
    ('ptr', 'u64', 'i64'): [
        'sa_crypto_random_bytes', 'sa_env_get',
        'sa_env_remove_var', 'sa_env_set_current_dir',
        'sa_fs_chroot', 'sa_fs_remove_dir',
        'sa_std_fs_exists', 'sa_std_fs_remove',
    ],
    ('u64', 'ptr', 'i64'): [
        'sa_pty_pid', 'sa_std_fd_is_terminal',
        'sa_std_net_unix_accept', 'sa_std_process_child_id',
        'sa_std_process_wait_raw', 'sa_term_raw_enter',
        'sa_term_winsize',
    ],
    ('ptr', 'u64', 'ptr', 'i64'): [
        'sa_md5', 'sa_std_fs_canonicalize',
        'sa_std_fs_read_link', 'sa_std_net_unix_connect',
        'sa_std_net_unix_listen', 'sa_std_process_spawn',
    ],
    ('u64', 'i64'): [
        'sa_fs_dir_entries_len', 'sa_fs_file_sync',
        'sa_pty_close', 'sa_term_epoll_close',
        'sa_term_raw_leave', 'sa_time_sleep_ns',
    ],
}
for sh, members in sorted(PINNED.items()):
    got = sorted(groups.get(sh, []))
    check("shape %s exactly the pinned %d"
          % ("->".join(sh), len(members)),
          got == sorted(members),
          str(sorted(set(got) ^ set(members))))

check("sa_thr_tls_get alone in () -> u64",
      sorted(groups.get(('u64',), [])) == ['sa_thr_tls_get'],
      str(groups.get(('u64',), [])))

check("README index lists signature shape audit",
      "scripts/signature_shape_contract_audit.py" in readme)
check("ci.yml runs signature shape audit",
      "python3 scripts/signature_shape_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
