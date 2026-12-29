#!/usr/bin/env python3
"""Audit: the return-shape census.

Every backend exit answers a scalar, and the width of that
scalar is contract a host implementing the exits (sunny's JS
host, xiaohuoche's WASM host) must get exactly right -- a
host that declares an i32 exit as i64 (or the reverse) reads
garbage in the high word on WASM and sign-extends wrongly in
JS. The 150 extern declarations answer in exactly four
shapes, and there is no fifth:

- i64 x87: the default shape, status and value alike;
- i32 x41: the older POSIX-shaped family (stat/access/chmod,
  the unix_* process exits, thr_* control, crypto verify,
  sigprocmask/sigpending, pipe/dup2/fcntl/umask...), pinned
  as an exact set below. i32 is a width, not a meaning:
  sa_unix_fork answers a pid, sa_umask the old mask and
  sa_fcntl a value, so a host must not read every i32 as a
  status code;
- f64 x20: exactly the sa_math_* family, and f64 parameters
  (22: 18 unary x, atan2/hypot binary x,y) occur nowhere
  else, so a float crosses the boundary only as a math
  argument or result, as an f64 value -- never as i64 bits
  in a general exit. A host's float surface is those twenty
  pure functions and nothing more;
- u64 x2: sa_modstate_get_u64 and sa_thr_tls_get, the two
  value getters whose setters (sa_modstate_set_u64,
  sa_thr_tls_set) answer i32 status. The stored word comes
  back whole; sign-extending it corrupts any value with the
  top bit set.

No exit returns void and none returns a pointer: handles
and descriptors come back through out slots (see the
handle-shape census), never as a returned address a host
could hand out unchecked. Parameter widths are pinned too:
365 params -- ptr 141, u64 113, i32 35, u32 29, f64 22,
i64 21, u16 4, the four u16 being exactly the pty cols/rows
pairs in sa_pty_spawn_cwd and sa_pty_resize, so terminal
geometry is the only 16-bit surface a host must mask.

Pinned, 2026-12-30:
- exactly 150 extern declarations, returns i64 87 / i32 41
  / f64 20 / u64 2, no void, no ptr, no other width;
- the i32 set, the f64 set and the u64 pair exactly as
  pinned below; f64 params only inside sa_math_*;
- param census 365 = ptr 141 + u64 113 + i32 35 + u32 29
  + f64 22 + i64 21 + u16 4, u16 sites exactly the two
  pty cols/rows pairs;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/return_shape_contract_audit.py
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

by_ret = collections.defaultdict(list)
for name, _params, ret in exts:
    by_ret[ret].append(name)
check("return widths exactly i64/i32/f64/u64",
      sorted(by_ret) == ["f64", "i32", "i64", "u64"],
      str(sorted(by_ret)))
check("87 i64 returns", len(by_ret["i64"]) == 87,
      str(len(by_ret["i64"])))
check("41 i32 returns", len(by_ret["i32"]) == 41,
      str(len(by_ret["i32"])))
check("20 f64 returns", len(by_ret["f64"]) == 20,
      str(len(by_ret["f64"])))
check("2 u64 returns", len(by_ret["u64"]) == 2,
      str(len(by_ret["u64"])))
check("no void or ptr return",
      "void" not in by_ret and "ptr" not in by_ret)

PINNED_I32 = [
    'sa_access', 'sa_aes_gcm_decrypt', 'sa_aes_gcm_encrypt',
    'sa_chmod', 'sa_dup2', 'sa_ecdsa_p256_verify',
    'sa_ecdsa_p384_verify', 'sa_fchmod', 'sa_fcntl',
    'sa_fs_mkfifo', 'sa_fstat', 'sa_io_write_all',
    'sa_lstat', 'sa_modstate_set_u64', 'sa_pipe',
    'sa_pty_spawn_cwd', 'sa_sigpending', 'sa_sigprocmask',
    'sa_stat', 'sa_term_restore_install',
    'sa_term_restore_set_active', 'sa_thr_cond_broadcast',
    'sa_thr_cond_wait', 'sa_thr_create', 'sa_thr_detach',
    'sa_thr_exit', 'sa_thr_join', 'sa_thr_mutex_lock',
    'sa_thr_mutex_unlock', 'sa_thr_tls_set', 'sa_umask',
    'sa_unix_execve', 'sa_unix_fork', 'sa_unix_getpgid',
    'sa_unix_getsid', 'sa_unix_kill', 'sa_unix_lockf',
    'sa_unix_setpgid', 'sa_unix_setsid', 'sa_unix_waitpid',
    'sa_x25519',
]
check("i32 return set exactly the pinned 41",
      sorted(by_ret["i32"]) == sorted(PINNED_I32),
      str(sorted(set(by_ret["i32"]) ^ set(PINNED_I32))))

PINNED_F64 = [
    'sa_math_sqrt', 'sa_math_exp', 'sa_math_log',
    'sa_math_log10', 'sa_math_log2', 'sa_math_expm1',
    'sa_math_log1p', 'sa_math_cos', 'sa_math_sin',
    'sa_math_tan', 'sa_math_acos', 'sa_math_asin',
    'sa_math_atan', 'sa_math_cosh', 'sa_math_sinh',
    'sa_math_tanh', 'sa_math_ceil', 'sa_math_floor',
    'sa_math_atan2', 'sa_math_hypot',
]
check("f64 returns exactly the 20 sa_math_*",
      sorted(by_ret["f64"]) == sorted(PINNED_F64),
      str(sorted(set(by_ret["f64"]) ^ set(PINNED_F64))))

check("u64 returns exactly modstate_get_u64 + thr_tls_get",
      sorted(by_ret["u64"]) == ['sa_modstate_get_u64',
                                'sa_thr_tls_get'],
      str(sorted(by_ret["u64"])))
check("u64 getters' setters answer i32 status",
      'sa_modstate_set_u64' in by_ret["i32"]
      and 'sa_thr_tls_set' in by_ret["i32"])

param_types = collections.Counter()
f64_param_sites = []
u16_sites = []
for name, params, _ret in exts:
    for p in [x.strip() for x in params.split(",") if x.strip()]:
        pname, _, ptype = p.partition(":")
        pname = pname.strip().lstrip("&*")
        ptype = ptype.strip()
        param_types[ptype] += 1
        if ptype == "f64":
            f64_param_sites.append((name, pname))
        if ptype == "u16":
            u16_sites.append((name, pname))

check("365 params total", sum(param_types.values()) == 365,
      str(sum(param_types.values())))
check("param census ptr141 u64:113 i32:35 u32:29 f64:22 "
      "i64:21 u16:4",
      param_types == collections.Counter(
          {"ptr": 141, "u64": 113, "i32": 35, "u32": 29,
           "f64": 22, "i64": 21, "u16": 4}),
      str(param_types))
check("22 f64 params, all inside sa_math_*",
      len(f64_param_sites) == 22
      and all(n.startswith("sa_math_")
              for n, _p in f64_param_sites),
      str(f64_param_sites))
binary = sorted(n for n, p in f64_param_sites if p == "y")
check("f64 binary only atan2/hypot, 18 unary x",
      binary == ['sa_math_atan2', 'sa_math_hypot']
      and sum(1 for _n, p in f64_param_sites if p == "x") == 20,
      str(binary))
check("u16 sites exactly the two pty cols/rows pairs",
      sorted(u16_sites) == [('sa_pty_resize', 'cols'),
                            ('sa_pty_resize', 'rows'),
                            ('sa_pty_spawn_cwd', 'cols'),
                            ('sa_pty_spawn_cwd', 'rows')],
      str(sorted(u16_sites)))

check("README index lists return_shape audit",
      "scripts/return_shape_contract_audit.py" in readme)
check("ci.yml runs return_shape audit",
      "python3 scripts/return_shape_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
