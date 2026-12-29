#!/usr/bin/env python3
"""Audit: the filesystem path contract behind Sys and Unix.

Every file ococ opens, stats, lists or renames rides these exits,
and they are the largest family a JS/WASM host must supply. This
audit pins the frontend half so a host implementing them (sunny's
JS host, xiaohuoche's WASM host) knows the exact shapes:

- twenty-six exits, NO capability gate: sa_std_fs_open_options,
  sa_std_fs_exists, sa_std_fs_remove,
  sa_std_fs_read_dir_entries, sa_fs_dir_entries_len,
  sa_fs_dir_entries_entry, sa_fs_rename, sa_fs_create_dir_mode,
  sa_fs_remove_dir, sa_fs_chown, sa_fs_chroot, sa_fs_fchown,
  sa_fs_file_sync, sa_fs_file_truncate, sa_fs_hard_link,
  sa_fs_set_times_ms, sa_fs_symlink, sa_std_fs_canonicalize,
  sa_std_fs_read_link, sa_fs_mkfifo, sa_stat, sa_lstat,
  sa_fstat, sa_access, sa_chmod, sa_fchmod. None is stripped and
  no OCAML_SA_EXITS name selects them, so every host must supply
  all twenty-six imports unconditionally;
- TWO error families, and mixing them up inverts every error.
  The fs family answers an i64 status (0 ok, nonzero failure)
  and writes the real errno to sa_last_errno, which the wrapper
  reads the moment the call fails; mkfifo answers i32 but rides
  the same family, with EIO 5 substituted when errno reads 0.
  The stat/access/chmod family answers i32 0 or the NEGATED
  errno directly and never touches sa_last_errno;
- paths are ptr+len with NO NUL terminator, always. open and
  readdir bounce the path through the io scratch first (the exit
  never sees a heap address) and release the GIL, capturing
  sa_last_errno before reacquiring; every other path exit is
  handed the OCaml string block itself and runs under the GIL,
  so the pointer is stable for the call but must not be retained
  past it. unix.ml refuses NUL-bearing paths (ENOENT 2) and
  paths of 4096 bytes or more (ENAMETOOLONG 36) before any exit
  is reached; Sys.file_exists answers false for both instead;
- open_options: flags carries sa_std access bits only (1 read,
  2 write, 3 read-write; internal probes pass 0 with O_PATH),
  because sa bits cannot spell read|append. Everything else
  rides custom_flags as real Linux bits: NONBLOCK 2048, APPEND
  1024, CREAT 64, TRUNC 512, EXCL 128, NOCTTY 256, DSYNC 4096,
  SYNC/RSYNC 1052672, CLOEXEC 524288, and the internal probes
  O_PATH 2097152 and O_DIRECTORY 65536. create_mode is the
  permission bits for CREAT. Success leaves fd+1000000 in the
  out slot and the frontend subtracts the offset; failure
  answers the pair (-1, errno). A host must honour the custom
  bits it is given or fail loudly through status+errno -- in
  particular O_PATH|O_DIRECTORY is how is_directory and chdir
  judge, and O_PATH must succeed without permissions;
- exists is status-shaped, not boolean: 0 means the path
  exists, nonzero means it does not, and no errno is read, so
  permission-denied and missing are indistinguishable by
  design, matching Sys.file_exists;
- readdir is a snapshot: read_dir_entries(path, max 1000000)
  answers a handle, dir_entries_len counts it,
  dir_entries_entry(h, i, &name, &len, &kind) fills name
  ptr+len (no NUL, copied by length) -- and the frontend
  ignores the entry status AND the kind slot, so a host that
  fails an entry mid-listing hands back whatever the slots
  held. Dot and dotdot are the host's to skip; unix.ml puts
  them back at the front. There is no close/free exit for the
  entries handle: the host must reclaim it itself. Entries
  created after the call are invisible, and the 1000000 cap
  truncates silently;
- read_link and canonicalize answer a descriptor handle in the
  out slot: length at +0, bytes at +16, copied out by length.
  Known silent corners, stated not hidden: read_link truncates
  at 512 bytes without saying so, and canonicalize hands a
  broken link back unchanged with status 0, which is why
  realpath probes with O_PATH first and raises that errno;
- stat/lstat/fstat fill the raw 144-byte kernel struct stat in
  the caller's buffer: dev+0, ino+8, nlink+16, mode i32+24,
  uid i32+28, gid i32+32, rdev+40, size+48, then atime,
  mtime, ctime as sec/nsec word pairs at +72/+80, +88/+96,
  +104/+112. A host with synthetic files must keep dev/ino
  stable across calls or identity checks in ococ break;
- the rest are thin: remove/rmdir/mkdir(perm)/rename answer
  errno or 0; hard_link and symlink take (from, to) in that
  order, symlink's first argument being the target text;
  chown/fchown pass uid/gid with has_uid/has_gid flags derived
  from non-negative values, so -1 means leave unchanged and is
  never sent as a real id; set_times_ms takes accessed and
  modified in milliseconds; file_truncate takes a u64 size and
  the BARE fd; file_sync takes the bare fd, releases the GIL,
  and captures errno before reacquiring; chroot is status+
  errno like the rest.

Pinned, 2026-12-29:
- the twenty-six extern declarations, each exactly once;
- no fs capability in exit_capabilities;
- raw_open bounce, GIL release, errno capture order, handle
  offset subtraction, (-1, errno) failure pair;
- unix.ml access/custom bit mapping and O_PATH probes;
- exists status-0 shape and file_exists guards;
- readdir snapshot cap, ignored entry status/kind, no free;
- descriptor +0/+16 copy, read_link/canonicalize corners;
- stat 144-byte layout offsets and negated-errno family;
- chown has-flags, link argument order, fsync GIL shape;
- README scripts index lists this audit; ci.yml runs it.

Run: python3 scripts/fs_path_contract_audit.py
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

for decl in (
        "@extern sa_std_fs_open_options(&path: ptr, path_len: u64, "
        "flags: u32, create_mode: u32, custom_flags: u32, "
        "&out_handle: ptr) -> i64",
        "@extern sa_std_fs_exists(&path: ptr, path_len: u64) -> i64",
        "@extern sa_std_fs_remove(&path: ptr, path_len: u64) -> i64",
        "@extern sa_std_fs_read_dir_entries(&path: ptr, "
        "path_len: u64, max_entries: u64, &out_handle: ptr) -> i64",
        "@extern sa_fs_dir_entries_len(entries: u64) -> i64",
        "@extern sa_fs_dir_entries_entry(entries: u64, index: u64, "
        "&out_name_ptr: ptr, &out_name_len: ptr, "
        "&out_kind: ptr) -> i64",
        "@extern sa_fs_rename(&from_path: ptr, from_len: u64, "
        "&to_path: ptr, to_len: u64) -> i64",
        "@extern sa_fs_create_dir_mode(&path: ptr, path_len: u64, "
        "mode: u32) -> i64",
        "@extern sa_fs_remove_dir(&path: ptr, path_len: u64) -> i64",
        "@extern sa_fs_chown(&path: ptr, path_len: u64, uid: u32, "
        "gid: u32, has_uid: u32, has_gid: u32) -> i64",
        "@extern sa_fs_chroot(&path: ptr, path_len: u64) -> i64",
        "@extern sa_fs_fchown(file: u64, uid: u32, gid: u32, "
        "has_uid: u32, has_gid: u32) -> i64",
        "@extern sa_fs_file_sync(file: u64) -> i64",
        "@extern sa_fs_file_truncate(file: u64, new_size: u64) -> i64",
        "@extern sa_fs_hard_link(&from_path: ptr, from_len: u64, "
        "&to_path: ptr, to_len: u64) -> i64",
        "@extern sa_fs_set_times_ms(&path: ptr, path_len: u64, "
        "accessed_ms: i64, modified_ms: i64) -> i64",
        "@extern sa_fs_symlink(&target_path: ptr, target_len: u64, "
        "&link_path: ptr, link_len: u64) -> i64",
        "@extern sa_std_fs_canonicalize(&path: ptr, path_len: u64, "
        "&out_handle: ptr) -> i64",
        "@extern sa_std_fs_read_link(&path: ptr, path_len: u64, "
        "&out_handle: ptr) -> i64",
        "@extern sa_fs_mkfifo(&path: ptr, path_len: u64, "
        "mode: u32) -> i32",
        "@extern sa_stat(&path: ptr, path_len: u64, &out: ptr) -> i32",
        "@extern sa_lstat(&path: ptr, path_len: u64, &out: ptr) -> i32",
        "@extern sa_fstat(fd: i32, &out: ptr) -> i32",
        "@extern sa_access(&path: ptr, path_len: u64, mode: i32) -> i32",
        "@extern sa_chmod(&path: ptr, path_len: u64, mode: i32) -> i32",
        "@extern sa_fchmod(fd: i32, mode: i32) -> i32"):
    check("extern declared once, never stripped: "
          + decl.split("(")[0],
          main_ml.count(decl) == 1,
          "count %d" % main_ml.count(decl))

check("no fs capability gate exists",
      '("fs"' not in main_ml and '("filesystem"' not in main_ml
      and '[ ("signals", 1); ("sigmask", 2); ("itimer", 4);'
          ' ("ioctl", 8);' in main_ml)


def body_of(name):
    m = re.search(r"\n@%s\(.*?(?=\n@|\Z)" % name, main_ml, re.S)
    if not m:
        return ""
    # The capture runs into the next function's header comment;
    # comment lines are not code and must not trip the checks.
    return "\n".join(
        line for line in m.group(0).splitlines()
        if not line.lstrip().startswith("//"))


op = body_of("ocaml_raw_open")
check("open: path bounced, GIL released, errno captured before "
      "reacquire, handle minus 1000000, failure (-1, errno)",
      "p = call @ocaml_io_bounce_out(path, n)" in op
      and op.index("ocaml_thr_release")
      < op.index("sa_std_fs_open_options(&p, n, flags, perm, "
                   "custom, &out)")
      < op.index("thr_e = call @sa_last_errno()")
      < op.index("ocaml_thr_acquire")
      and "fd = sub h, 1000000" in op
      and "t = call @ocaml_raw_tag(-1)" in op)

check("open flags: sa access bits 1/2/3, Linux custom bits, "
      "O_PATH and O_DIRECTORY probes",
      "| O_RDONLY -> access := !access lor 1" in unix_ml
      and "| O_WRONLY -> access := !access lor 2" in unix_ml
      and "| O_RDWR -> access := 3" in unix_ml
      and "custom := !custom lor 2048" in unix_ml
      and "custom := !custom lor 1024" in unix_ml
      and "custom := !custom lor 64" in unix_ml
      and "custom := !custom lor 512" in unix_ml
      and "custom := !custom lor 128" in unix_ml
      and "custom := !custom lor 1052672" in unix_ml
      and "custom := !custom lor 524288" in unix_ml
      and "raw_open path 0 0 2097152" in unix_ml
      and "2097152 lor 65536" in unix_ml)

ex = body_of("ocaml_raw_exists")
check("exists: status returned raw, 0 means exists, no errno "
      "read; file_exists guards NUL and 4096 first",
      "st = call @sa_std_fs_exists(&path, n)" in ex
      and "return st" in ex and "sa_last_errno" not in ex
      and "raw_exists path = 0" in main_ml
      and "has_nul path || string_length path >= 4096" in main_ml)

check("check_path: NUL refused ENOENT 2, 4096+ ENAMETOOLONG 36",
      "if String.contains path '\\000' then fail 2 fn path"
      in unix_ml
      and "if String.length path >= 4096 then fail 36 fn path"
      in unix_ml)

rd = body_of("ocaml_raw_readdir")
check("readdir: snapshot cap 1000000, bounced path, GIL "
      "released, entry status and kind ignored, no free exit",
      "sa_std_fs_read_dir_entries(&p, n, 1000000, &out)" in rd
      and "count = call @sa_fs_dir_entries_len(h)" in rd
      and "st2 = call @sa_fs_dir_entries_entry(h, i, &p1, &p2, &p3)"
      in rd
      and rd.count("st2") == 1
      and "load slot+16" not in rd
      and "dir_entries_free" not in main_ml
      and "dir_entries_close" not in main_ml)
check("readdir: dot and dotdot put back at the front",
      'Array.append [| "."; ".." |] a' in unix_ml)

desc = body_of("ocaml_raw_desc")
check("descriptor: length at +0, bytes at +16, null is empty",
      "len = load d+0" in desc and "src = add d, 16" in desc
      and "missing = eq d, 0" in desc)
ps = body_of("ocaml_u_path_str")
check("read_link/canonicalize: status plus errno, descriptor "
      "copied out, corners stated in the header comment",
      "st = call @sa_std_fs_read_link(&path, n, &out)" in ps
      and "st = call @sa_std_fs_canonicalize(&path, n, &out)" in ps
      and "e = call @sa_last_errno()" in ps
      and "read_link truncates at 512 bytes" in main_ml
      and "canonicalize hands a broken link back unchanged"
      in main_ml)

sb = body_of("ocaml_u_stat_block")
check("stat block: 144-byte record read at kernel offsets, "
      "mode/uid/gid as i32",
      all(s in sb for s in (
          "v = load m+0", "v = load m+8", "v = load m+16",
          "v = load m+24 as i32", "v = load m+28 as i32",
          "v = load m+32 as i32", "v = load m+40",
          "v = load m+48", "v = load m+72", "v = load m+80",
          "v = load m+88", "v = load m+96", "v = load m+104",
          "v = load m+112", "a = call @ocaml_alloc(14, 0)")))
st = body_of("ocaml_u_stat")
fs = body_of("ocaml_u_fstat")
check("stat family: 144-byte buffer, negated errno, no "
      "sa_last_errno",
      "out = stack_alloc 144" in st and "out = stack_alloc 144"
      in fs
      and "e = sub 0, r" in st and "e = sub 0, r" in fs
      and "sa_last_errno" not in st and "sa_last_errno" not in fs
      and "r = call @sa_lstat(&path, n, &out)" in st
      and "r = call @sa_stat(&path, n, &out)" in st
      and "r = call @sa_fstat(fd, &out)" in fs)

for name, call in (("ocaml_u_access", "sa_access(&path, n, mode)"),
                   ("ocaml_u_chmod", "sa_chmod(&path, n, mode)"),
                   ("ocaml_u_fchmod", "sa_fchmod(fd, mode)")):
    b = body_of(name)
    check(name + ": negated-errno answer returned raw",
          call in b and "return r" in b
          and "sa_last_errno" not in b)

mk = body_of("ocaml_u_mkfifo")
check("mkfifo: fs-family status plus errno, EIO 5 when errno "
      "reads 0, negated on the way up",
      "st = call @sa_fs_mkfifo(&path, n, mode)" in mk
      and "e = call @sa_last_errno()" in mk
      and "e = 5" in mk and "r = sub 0, e" in mk)

for name, call in (
        ("ocaml_raw_unlink", "sa_std_fs_remove(&path, n)"),
        ("ocaml_raw_rmdir", "sa_fs_remove_dir(&path, n)"),
        ("ocaml_raw_mkdir", "sa_fs_create_dir_mode(&path, n, perm)"),
        ("ocaml_raw_rename", "sa_fs_rename(&src, n, &dst, m)"),
        ("ocaml_u_chroot", "sa_fs_chroot(&path, n)")):
    b = body_of(name)
    check(name + ": status plus sa_last_errno, heap path, "
          "GIL held",
          call in b and "e = call @sa_last_errno()" in b
          and "ocaml_thr_release" not in b
          and "ocaml_io_bounce_out" not in b)

lk = body_of("ocaml_u_link2")
check("link: hard and symlink both (from, to), symlink first "
      "argument is the target text",
      "st = call @sa_fs_hard_link(&a, n, &b, m)" in lk
      and "st = call @sa_fs_symlink(&a, n, &b, m)" in lk)

for name, call in (
        ("ocaml_u_chown",
         "sa_fs_chown(&path, n, uid, gid, hu, hg)"),
        ("ocaml_u_fchown", "sa_fs_fchown(fd, uid, gid, hu, hg)")):
    b = body_of(name)
    check(name + ": has-flags from non-negative ids",
          call in b and "hu = sge uid, 0" in b
          and "hg = sge gid, 0" in b)

tm = body_of("ocaml_u_set_times")
tr = body_of("ocaml_u_ftruncate")
check("set_times_ms accessed then modified; truncate bare fd "
      "u64 size",
      "sa_fs_set_times_ms(&path, n, ams, mms)" in tm
      and "sa_fs_file_truncate(fd, size)" in tr)

sy = body_of("ocaml_u_fsync")
check("fsync: bare fd, GIL released, errno captured before "
      "reacquire",
      sy.index("ocaml_thr_release")
      < sy.index("sa_fs_file_sync(fd)")
      < sy.index("thr_e = call @sa_last_errno()")
      < sy.index("ocaml_thr_acquire"))

check("README scripts index lists this audit",
      "- scripts/fs_path_contract_audit.py" in readme)
check("ci.yml runs this audit",
      "python3 scripts/fs_path_contract_audit.py" in ci)

print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
