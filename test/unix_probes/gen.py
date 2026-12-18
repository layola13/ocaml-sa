#!/usr/bin/env python3
# Backend probes for the Unix subset section (2026-12-18).
#
# The IO/Sys section already probed fd read/write/close, open_options,
# seek, readdir, remove/rename/mkdir/rmdir, spawn+wait_raw and env_get
# (komodo-evidence/io-sys-2026-12-17). These probes cover only what
# Unix adds on top: metadata offsets and whether stat/fstat can be
# built from lstat plus /proc, read_link's cap, canonicalize,
# chmod/link/symlink/mkfifo/chown/set_times, custom open flags for
# O_APPEND and friends, the mkfifo route to an anonymous pipe, dup
# as the building block for dup2, spawn_command_ext's separate arg0,
# try_wait_raw, send_signal, epoll for select, and the small id /
# hostname / sleep exits. There is no fork, exec-in-place, pipe,
# dup2, fcntl, umask, access-with-mode, waitpid-by-pid or
# signal-handler exit in SAI_SIGNATURES.tsv at 4f3e917; grep is the
# evidence for those, and the probes check the workarounds instead.
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import Prog

FD = [
 "@extern sa_fd_read(fd: i32, &buf: ptr, cap: i64) -> i64",
 "@extern sa_fd_write(fd: i32, &buf: ptr, len: i64) -> i64",
 "@extern sa_fd_close(fd: i32) -> i64",
 "@extern sa_last_errno() -> i64",
 "@extern sa_std_fs_open_options(&path: ptr, path_len: u64, flags: u32, create_mode: u32, custom_flags: u32, &out_handle: ptr) -> i64",
 "@extern sa_std_fs_file_seek(file: u64, whence: u32, offset: i64, &out_pos: ptr) -> i64",
]
FS = [
 "@extern sa_std_fs_metadata(&path: ptr, path_len: u64, &out_handle: ptr) -> i64",
 "@extern sa_std_fs_read_link(&path: ptr, path_len: u64, &out_handle: ptr) -> i64",
 "@extern sa_std_fs_canonicalize(&path: ptr, path_len: u64, &out_handle: ptr) -> i64",
 "@extern sa_std_fs_len(&path: ptr, path_len: u64, &out_len: ptr) -> i64",
 "@extern sa_fs_set_permissions(&path: ptr, path_len: u64, mode: u32) -> i64",
 "@extern sa_fs_hard_link(&from_path: ptr, from_len: u64, &to_path: ptr, to_len: u64) -> i64",
 "@extern sa_fs_symlink(&target_path: ptr, target_len: u64, &link_path: ptr, link_len: u64) -> i64",
 "@extern sa_fs_mkfifo(&path: ptr, path_len: u64, mode: u32) -> i64",
 "@extern sa_fs_chown(&path: ptr, path_len: u64, uid: u32, gid: u32, has_uid: u32, has_gid: u32) -> i64",
 "@extern sa_fs_fchown(file: u64, uid: u32, gid: u32, has_uid: u32, has_gid: u32) -> i64",
 "@extern sa_fs_chroot(&path: ptr, path_len: u64) -> i64",
 "@extern sa_fs_set_times_ms(&path: ptr, path_len: u64, accessed_ms: i64, modified_ms: i64) -> i64",
 "@extern sa_fs_file_truncate(file: u64, new_size: u64) -> i64",
 "@extern sa_fs_file_sync(file: u64) -> i64",
 "@extern sa_std_fs_remove(&path: ptr, path_len: u64) -> i64",
 "@extern sa_std_fd_dup_raw(fd: i32, &out_handle: ptr) -> i64",
 "@extern sa_std_fd_is_terminal(handle: u64, &out_flag: ptr) -> i64",
]
PROC = [
 "@extern sa_std_process_spawn(&argv: ptr, argv_len: u64, &out_handle: ptr) -> i64",
 "@extern sa_std_process_spawn_command_ext(&argv: ptr, argv_len: u64, &cwd: ptr, cwd_len: u64, has_cwd: u32, &arg0: ptr, arg0_len: u64, has_arg0: u32, process_group: i32, has_process_group: u32, setsid: u32, &out_handle: ptr) -> i64",
 "@extern sa_std_process_wait_raw(handle: u64, &out_raw: ptr) -> i64",
 "@extern sa_std_process_try_wait_raw(handle: u64, &out_ready: ptr, &out_raw: ptr) -> i64",
 "@extern sa_std_process_child_id(handle: u64, &out_pid: ptr) -> i64",
 "@extern sa_std_process_send_signal(handle: u64, signal: i32) -> i64",
 "@extern sa_std_process_kill(handle: u64) -> i64",
 "@extern sa_std_process_id() -> i64",
 "@extern sa_std_process_parent_id() -> i64",
 "@extern sa_std_process_user_id() -> i64",
 "@extern sa_std_process_group_id() -> i64",
 "@extern sa_time_sleep_ms(ms: u64) -> i64",
 "@extern sa_time_sleep_ns(ns: u64) -> i64",
 "@extern sa_time_unix_ns() -> i64",
]
NET = [
 "@extern sa_std_net_unix_pair(&out_left: ptr, &out_right: ptr) -> i64",
 "@extern sa_std_net_tcp_stream_set_nonblocking(stream: u64, enabled: i32) -> i64",
 "@extern sa_net_tcp_stream_shutdown(stream: u64, how: u32) -> i64",
]
MISC = [
 "@extern sa_term_epoll_create(flags: u32, &out_handle: ptr) -> i64",
 "@extern sa_term_epoll_ctl(epoll: u64, op: u32, target: u64, events: u32, data: u64) -> i64",
 "@extern sa_term_epoll_wait(epoll: u64, &events: ptr, max_events: u64, timeout_ms: i32, &out_count: ptr) -> i64",
 "@extern sa_term_epoll_close(epoll: u64) -> i64",
 "@extern sa_std_net_hostname(&out: ptr, out_cap: u64, &out_len: ptr) -> i64",
 "@extern sa_env_get(&name: ptr, nlen: u64) -> i64",
 "@extern sa_env_set_var(&name: ptr, nlen: u64, &val: ptr, vlen: u64) -> i64",
 "@extern sa_env_remove_var(&name: ptr, nlen: u64) -> i64",
 "@extern sa_env_vars_json() -> i64",
]

def slots(p):
    p.w("slots = stack_alloc 256", "buf = stack_alloc 8192", "av = stack_alloc 512")
    for i in range(8):
        p.w(f"o{i+1} = add slots, {i*8}")

def call_path(p, label, fn, path, extra=""):
    nm, n = p.C(path)
    p.st(f"{label}", f"@{fn}(&{nm}, {n}{extra})")

def meta(p, label, path):
    """sa_std_fs_metadata, then dump raw struct stat at handle+16.
    x86-64 offsets: dev 0 ino 8 nlink 16 mode 24 uid 28 gid 32
    rdev 40 size 48 blksize 56 blocks 64 atime 72 atime_ns 80
    mtime 88 mtime_ns 96 ctime 104 ctime_ns 112."""
    nm, n = p.C(path)
    p.pr(f"{label} ")
    p.w(f"r = call @sa_std_fs_metadata(&{nm}, {n}, &o1)")
    p.kv("ret", "r"); p.errno(); p.nl()
    p.w("m = load o1+0 as i64")
    meta.k = getattr(meta, "k", 0) + 1
    p.w(f"z = eq m, 0", f"br z -> L_M{meta.k}E, L_M{meta.k}B", f"L_M{meta.k}B:")
    p.pr("  ")
    for name, off, ty in [("dev",0,"i64"),("ino",8,"i64"),("nlink",16,"i64"),
                          ("mode",24,"i32"),("uid",28,"i32"),("gid",32,"i32"),
                          ("rdev",40,"i64"),("size",48,"i64"),
                          ("atime",72,"i64"),("atime_ns",80,"i64"),
                          ("mtime",88,"i64"),("mtime_ns",96,"i64"),
                          ("ctime",104,"i64"),("ctime_ns",112,"i64")]:
        p.w(f"v = load m+{16+off} as {ty}")
        p.kv(name, "v")
    p.nl()
    p.w(f"L_M{meta.k}E:")

def openfd(p, label, path, flags, perm, custom, var="fd"):
    nm, n = p.C(path)
    p.pr(f"{label} ")
    p.w(f"r = call @sa_std_fs_open_options(&{nm}, {n}, {flags}, {perm}, {custom}, &o1)")
    p.kv("ret", "r"); p.errno()
    p.w("h = load o1+0 as i64", f"{var} = sub h, 1000000")
    p.kvn(var, var)

def pair(p, label="unix_pair"):
    """socketpair(AF_UNIX, SOCK_STREAM); each out is a block whose
    first word is the bare fd. This is the only pipe-shaped exit:
    mkfifo in the backend issues syscall 80, which is chdir."""
    p.pr(label + " ")
    p.w("r = call @sa_std_net_unix_pair(&o1, &o2)")
    p.kv("ret", "r"); p.errno()
    p.w("b1 = load o1+0 as i64", "rfd = load b1+0 as i64",
        "b2 = load o2+0 as i64", "wfd = load b2+0 as i64")
    p.kv("rfd", "rfd"); p.kvn("wfd", "wfd")


# ---------------------------------------------------------------- fs
p = Prog("fs", FD + FS + [x for x in PROC if "process_user_id" in x or "process_group_id" in x])
slots(p)
p.line("== metadata: lstat offsets (fixture: f1 5 bytes 640, adir, lnk->f1, dlnk->adir, broken, fifo1)")
meta(p, "metadata(f1)", "f1")
meta(p, "metadata(adir)", "adir")
meta(p, "metadata(lnk)", "lnk")
meta(p, "metadata(dlnk)", "dlnk")
meta(p, "metadata(broken)", "broken")
meta(p, "metadata(fifo1)", "fifo1")
meta(p, "metadata(/dev/null)", "/dev/null")
meta(p, "metadata(nosuch)", "nosuch")
meta(p, "metadata(f1/sub)", "f1/sub")
p.line("== stat route: O_PATH then canonicalize then metadata of that")
openfd(p, "open(lnk, O_PATH)", "lnk", 0, 0, 2097152)
nm, n = p.C("lnk")
p.pr("canonicalize(lnk) ")
p.w(f"r = call @sa_std_fs_canonicalize(&{nm}, {n}, &o2)")
p.kv("ret", "r"); p.errno()
p.w("d = load o2+0 as i64", "call @p_buf(d)"); p.nl()
nm, n = p.C("broken")
p.pr("canonicalize(broken) ")
p.w(f"r = call @sa_std_fs_canonicalize(&{nm}, {n}, &o2)")
p.kv("ret", "r"); p.errno()
p.w("d = load o2+0 as i64", "call @p_buf(d)"); p.nl()
nm, n = p.C("adir/../f1")
p.pr("canonicalize(adir/../f1) ")
p.w(f"r = call @sa_std_fs_canonicalize(&{nm}, {n}, &o2)")
p.kv("ret", "r"); p.w("d = load o2+0 as i64", "call @p_buf(d)"); p.nl()
nm, n = p.C("/dev/null")
p.pr("canonicalize(/dev/null) ")
p.w(f"r = call @sa_std_fs_canonicalize(&{nm}, {n}, &o2)")
p.kv("ret", "r"); p.w("d = load o2+0 as i64", "call @p_buf(d)"); p.nl()
p.line("== fstat route: read_link /proc/self/fd/N (fd is the O_PATH fd above, still open)")
# build "/proc/self/fd/<fd>" by hand for fd<10
nm, n = p.C("/proc/self/fd/")
p.w(f"call @fill(buf, 64, 0)")
p.w("i = 0")
p.w("L_CP:")
p.w(f"more = slt i, {n}", "br more -> L_CPB, L_CPE")
p.w("L_CPB:")
p.w(f"q = add &{nm}, i", "c = load q+0 as u8", "q2 = add buf, i",
    "store q2+0, c as u8", "i = add i, 1", "jmp L_CP")
p.w("L_CPE:")
p.w("c = add fd, 48", "q2 = add buf, 14", "store q2+0, c as u8")
p.pr("read_link(/proc/self/fd/N) ")
p.w("r = call @sa_std_fs_read_link(&buf, 15, &o2)")
p.kv("ret", "r"); p.errno()
p.w("d = load o2+0 as i64", "call @p_buf(d)"); p.nl()
p.w("r = call @sa_fd_close(fd)")
p.line("== read_link")
for path in ["lnk", "f1", "nosuch", "longlnk"]:
    nm, n = p.C(path)
    p.pr(f"read_link({path}) ")
    p.w(f"r = call @sa_std_fs_read_link(&{nm}, {n}, &o2)")
    p.kv("ret", "r"); p.errno()
    p.w("d = load o2+0 as i64")
    if path == "longlnk":
        p.w("v = load d+0 as i64"); p.kv("len_only", "v")
    else:
        p.w("call @p_buf(d)")
    p.nl()
meta(p, "metadata(longlnk) (true target len in size)", "longlnk")
p.line("== chmod/link/symlink/mkfifo/chown/set_times")
call_path(p, "set_permissions(f1, 0o751=489)", "sa_fs_set_permissions", "f1", ", 489")
meta(p, "metadata(f1) after chmod", "f1")
call_path(p, "set_permissions(nosuch)", "sa_fs_set_permissions", "nosuch", ", 420")
call_path(p, "set_permissions(lnk, 0o600) follows?", "sa_fs_set_permissions", "lnk", ", 384")
meta(p, "metadata(f1) after chmod via link", "f1")
a, an = p.C("f1"); b, bn = p.C("hard1")
p.st("hard_link(f1, hard1)", f"@sa_fs_hard_link(&{a}, {an}, &{b}, {bn})")
meta(p, "metadata(hard1)", "hard1")
p.st("hard_link(f1, hard1) again", f"@sa_fs_hard_link(&{a}, {an}, &{b}, {bn})")
a, an = p.C("nosuch"); b, bn = p.C("hard2")
p.st("hard_link(nosuch, hard2)", f"@sa_fs_hard_link(&{a}, {an}, &{b}, {bn})")
a, an = p.C("adir"); b, bn = p.C("hard3")
p.st("hard_link(adir, hard3)", f"@sa_fs_hard_link(&{a}, {an}, &{b}, {bn})")
a, an = p.C("f1"); b, bn = p.C("sym1")
p.st("symlink(f1, sym1)", f"@sa_fs_symlink(&{a}, {an}, &{b}, {bn})")
p.st("symlink(f1, sym1) again", f"@sa_fs_symlink(&{a}, {an}, &{b}, {bn})")
a, an = p.C("/no/such/target"); b, bn = p.C("sym2")
p.st("symlink(broken target, sym2)", f"@sa_fs_symlink(&{a}, {an}, &{b}, {bn})")
call_path(p, "mkfifo(fifo2, 0o640) -- syscall 80 in the backend is chdir, not mknod", "sa_fs_mkfifo", "fifo2", ", 416")
meta(p, "metadata(fifo2)", "fifo2")
p.w("u = call @sa_std_process_user_id()", "g = call @sa_std_process_group_id()")
p.kv("uid", "u"); p.kvn("gid", "g")
nm, n = p.C("f1")
p.st("chown(f1, own uid/gid, 1, 1)", f"@sa_fs_chown(&{nm}, {n}, u, g, 1, 1)")
p.st("chown(f1, -1, -1 as has=0,0)", f"@sa_fs_chown(&{nm}, {n}, 0, 0, 0, 0)")
p.st("chown(f1, uid 0, has_uid=1) as nobody", f"@sa_fs_chown(&{nm}, {n}, 0, 0, 1, 0)")
nm, n = p.C("nosuch")
p.st("chown(nosuch)", f"@sa_fs_chown(&{nm}, {n}, u, g, 1, 1)")
nm, n = p.C("f1")
p.st("set_times_ms(f1, 1000000000123, 1100000000456)",
     f"@sa_fs_set_times_ms(&{nm}, {n}, 1000000000123, 1100000000456)")
meta(p, "metadata(f1) after set_times", "f1")
p.st("set_times_ms(f1, 0, 0)", f"@sa_fs_set_times_ms(&{nm}, {n}, 0, 0)")
meta(p, "metadata(f1) after set_times 0,0", "f1")
nm, n = p.C("nosuch")
p.st("set_times_ms(nosuch)", f"@sa_fs_set_times_ms(&{nm}, {n}, 1, 1)")
nm, n = p.C("adir")
p.st("chroot(adir) as nobody (want EPERM, and not to succeed)", f"@sa_fs_chroot(&{nm}, {n})")
p.line("== custom open flags: APPEND=1024 CREAT=64 TRUNC=512 EXCL=128 NONBLOCK=2048 NOCTTY=256 DSYNC=4096 SYNC=1052672")
# O_RDONLY|O_APPEND: sa bits alone cannot say this (1|16 would be RDWR)
openfd(p, "open(f1, sa=1 read, custom=APPEND)", "f1", 1, 0, 1024)
p.w("r = call @sa_fd_write(fd, &buf, 3)"); p.kv("write to it (want EBADF)", "r"); p.errno(); p.nl()
p.w("r = call @sa_fd_close(fd)")
openfd(p, "open(new1, sa=2 write, custom=CREAT|EXCL, 0o640)", "new1", 2, 416, 192)
nm, n = p.C("hello")
p.w(f"r = call @sa_fd_write(fd, &{nm}, 5)"); p.kvn("write", "r")
p.w("r = call @sa_fs_file_sync(fd)"); p.kv("sync", "r"); p.errno(); p.nl()
p.w("r = call @sa_fs_file_truncate(fd, 2)"); p.kv("truncate 2", "r"); p.errno(); p.nl()
p.w("r = call @sa_fs_file_truncate(fd, 10)"); p.kv("truncate 10", "r"); p.errno(); p.nl()
p.w("r = call @sa_fd_close(fd)")
meta(p, "metadata(new1)", "new1")
openfd(p, "open(new1, CREAT|EXCL again)", "new1", 2, 416, 192)
openfd(p, "open(new1, write|TRUNC)", "new1", 2, 0, 512)
p.w("r = call @sa_fd_close(fd)")
meta(p, "metadata(new1) after trunc", "new1")
openfd(p, "open(f1, RDWR sa=3, NONBLOCK|NOCTTY|DSYNC)", "f1", 3, 0, 2048+256+4096)
p.w("r = call @sa_fd_close(fd)")
openfd(p, "open(f1, RDWR, SYNC)", "f1", 3, 0, 1052672)
p.w("r = call @sa_fs_file_truncate(fd, 5)")
p.w("r = call @sa_fd_close(fd)")
openfd(p, "open(adir, read)", "adir", 1, 0, 0)
p.w("r = call @sa_fd_read(fd, &buf, 10)"); p.kv("read dir fd", "r"); p.errno(); p.nl()
p.w("r = call @sa_fs_file_truncate(fd, 0)"); p.kv("truncate dir fd", "r"); p.errno(); p.nl()
p.w("r = call @sa_fd_close(fd)")
openfd(p, "open(fifo1, read|NONBLOCK)", "fifo1", 1, 0, 2048)
p.w("r = call @sa_fd_read(fd, &buf, 10)"); p.kv("read empty fifo nonblock (want EAGAIN=11 or 0?)", "r"); p.errno(); p.nl()
p.w("r = call @sa_fd_close(fd)")
p.line("== fchown / truncate bad fd / sync bad fd")
openfd(p, "open(f1, read)", "f1", 1, 0, 0)
p.w("r = call @sa_fs_fchown(fd, u, g, 1, 1)"); p.kv("fchown own", "r"); p.errno(); p.nl()
p.w("r = call @sa_fs_file_truncate(fd, 1)"); p.kv("truncate read-only fd", "r"); p.errno(); p.nl()
p.w("r = call @sa_fd_close(fd)")
p.w("r = call @sa_fs_file_truncate(99, 1)"); p.kv("truncate fd 99", "r"); p.errno(); p.nl()
p.w("r = call @sa_fs_file_sync(99)"); p.kv("sync fd 99", "r"); p.errno(); p.nl()
p.w("r = call @sa_fs_fchown(99, u, g, 1, 1)"); p.kv("fchown fd 99", "r"); p.errno(); p.nl()
p.line("== mkfifo on an existing directory (chdir in disguise?)")
call_path(p, "mkfifo(adir, 0o640)", "sa_fs_mkfifo", "adir", ", 416")
meta(p, "metadata(inside) -- only there if cwd moved into adir", "inside")
p.render(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fs.sa"))

# ------------------------------------------------------------ pipe/proc
p = Prog("pipeproc", FD + FS + PROC + NET)
slots(p)
p.line("== pipe through unix_pair (mkfifo is chdir in the backend, see fs probe)")
pair(p)
nm, n = p.C("through the pipe")
p.w(f"r = call @sa_fd_write(wfd, &{nm}, {n})"); p.kvn("write wfd", "r")
p.w("call @fill(buf, 64, 46)")
p.w("r = call @sa_fd_read(rfd, &buf, 64)"); p.kv("read rfd", "r")
p.pr(" ["); p.w("call @sa_print_bytes(&buf, r)"); p.line("]")
p.w(f"r = call @sa_fd_write(rfd, &{nm}, 4)"); p.kv("write to the read end (socket: succeeds?)", "r"); p.errno(); p.nl()
p.w("r = call @sa_fd_read(wfd, &buf, 64)"); p.kv("read from write end", "r")
p.pr(" ["); p.w("call @sa_print_bytes(&buf, r)"); p.line("]")
p.line("-- no shutdown: writing a shut-down end dies of SIGPIPE (exit 141, first run), so the pair stays bidirectional")
nm, n = p.C("still works")
p.w(f"r = call @sa_fd_write(wfd, &{nm}, {n})"); p.kvn("write wfd again", "r")
p.w("r = call @sa_fd_close(wfd)")
p.w("r = call @sa_fd_read(rfd, &buf, 64)"); p.kv("read rest", "r")
p.pr(" ["); p.w("call @sa_print_bytes(&buf, r)"); p.line("]")
p.w("r = call @sa_fd_read(rfd, &buf, 64)"); p.kv("read after writer closed (want 0 EOF)", "r"); p.errno(); p.nl()
p.line("-- nonblocking through the net fcntl, on a fresh pair")
pair(p, "unix_pair 2")
p.w("v = add rfd, 1000000", "r = call @sa_std_net_tcp_stream_set_nonblocking(v, 1)")
p.kv("set_nonblocking(rfd+1000000, 1)", "r"); p.errno(); p.nl()
p.w("r = call @sa_fd_read(rfd, &buf, 64)"); p.kv("read empty nonblock (want -1/11)", "r"); p.errno(); p.nl()
p.w("v = add rfd, 1000000", "r = call @sa_std_net_tcp_stream_set_nonblocking(v, 0)")
p.kv("set_nonblocking(0)", "r"); p.errno(); p.nl()
p.w("v = add 99, 1000000", "r = call @sa_std_net_tcp_stream_set_nonblocking(v, 1)")
p.kv("set_nonblocking(bad fd)", "r"); p.errno(); p.nl()
p.line("== dup_raw and dup2 by close+dup (dup must give lowest free fd)")
openfd(p, "open(f1, read)", "f1", 1, 0, 0, var="fd")
p.w("r = call @sa_std_fd_dup_raw(fd, &o1)", "h = load o1+0 as i64", "d1 = sub h, 1000000")
p.kv("dup_raw ret", "r"); p.errno(); p.kvn("new fd", "d1")
p.w("r = call @sa_std_fd_dup_raw(99, &o1)"); p.kv("dup_raw(99)", "r"); p.errno(); p.nl()
p.w("r = call @sa_std_fd_dup_raw(-1, &o1)"); p.kv("dup_raw(-1)", "r"); p.errno(); p.nl()
# close rfd (a low fd), dup should reuse exactly it
p.kv("rfd was", "rfd")
p.w("r = call @sa_fd_close(rfd)", "r = call @sa_std_fd_dup_raw(fd, &o1)",
    "h = load o1+0 as i64", "d2 = sub h, 1000000")
p.kvn("dup after closing rfd gives", "d2")
# shared file offset?
p.w("r = call @sa_fd_read(fd, &buf, 2)"); p.kv("read 2 from fd", "r")
p.pr(" ["); p.w("call @sa_print_bytes(&buf, 2)"); p.line("]")
p.w("r = call @sa_fd_read(d1, &buf, 2)"); p.kv("read 2 from dup (shared offset?)", "r")
p.pr(" ["); p.w("call @sa_print_bytes(&buf, 2)"); p.line("]")
p.w("v = add fd, 1000000", "r = call @sa_std_fd_is_terminal(v, &o1)", "t = load o1+0 as i64")
p.kv("is_terminal(file+1000000)", "t")
p.w("r = call @sa_std_fd_is_terminal(1000001, &o1)", "t = load o1+0 as i64")
p.kv("is_terminal(stdout as 1000001)", "t")
p.w("r = call @sa_std_fd_is_terminal(1000099, &o1)", "t = load o1+0 as i64")
p.kvn("is_terminal(bad)", "t")
p.line("== ids and sleep")
p.w("v = call @sa_std_process_id()"); p.kv("pid", "v")
p.w("v = call @sa_std_process_parent_id()"); p.kv("ppid", "v")
p.w("v = call @sa_std_process_user_id()"); p.kv("uid", "v")
p.w("v = call @sa_std_process_group_id()"); p.kvn("gid", "v")
p.w("a = call @sa_time_unix_ns()", "r = call @sa_time_sleep_ms(120)", "b = call @sa_time_unix_ns()",
    "d = sub b, a", "d = sdiv d, 1000000")
p.kv("sleep_ms(120) ret", "r"); p.kvn("elapsed ms", "d")
p.w("a = call @sa_time_unix_ns()", "r = call @sa_time_sleep_ns(50000000)", "b = call @sa_time_unix_ns()",
    "d = sub b, a", "d = sdiv d, 1000000")
p.kv("sleep_ns(50ms) ret", "r"); p.kvn("elapsed ms", "d")
p.w("r = call @sa_time_sleep_ns(0)"); p.kvn("sleep_ns(0)", "r")

def argv(p, args):
    for i, a in enumerate(args):
        nm, n = p.C(a)
        p.w(f"q = add av, {i*16}", f"store q+0, &{nm} as i64", f"store q+8, {n} as i64")
    return len(args)

p.line("== spawn_command_ext: separate arg0 (prog is argv[0], child argv0 is arg0?)")
k = argv(p, ["/bin/sh", "-c", "echo argv0=$0; exit 4"])
nm, n = p.C("my-arg0")
p.pr("spawn_ext(arg0=my-arg0) ")
p.w(f"r = call @sa_std_process_spawn_command_ext(&av, {k}, &buf, 0, 0, &{nm}, {n}, 1, 0, 0, 0, &o1)")
p.kv("ret", "r"); p.errno(); p.nl()
p.w("h = load o1+0 as i64", "r = call @sa_std_process_child_id(h, &o2)", "c = load o2+0 as i32")
p.kv("child_id ret", "r"); p.kvn("pid(i32)", "c")
p.w("r = call @sa_std_process_wait_raw(h, &o3)", "raw = load o3+0 as i32")
p.kv("wait_raw", "r"); p.kvn("raw", "raw")
p.line("== try_wait_raw on a sleeper, then send_signal TERM=15")
k = argv(p, ["/bin/sh", "-c", "sleep 30"])
p.w(f"r = call @sa_std_process_spawn(&av, {k}, &o1)", "h = load o1+0 as i64")
p.kvn("spawn sleeper", "r")
p.w("r = call @sa_std_process_try_wait_raw(h, &o2, &o3)",
    "ready = load o2+0 as i32", "raw = load o3+0 as i32")
p.kv("try_wait ret", "r"); p.kv("ready(i32)", "ready"); p.kvn("raw", "raw")
p.w("r = call @sa_std_process_send_signal(h, 15)"); p.kv("send_signal(15)", "r"); p.errno(); p.nl()
p.w("r = call @sa_std_process_wait_raw(h, &o3)", "raw = load o3+0 as i32")
p.kv("wait_raw", "r"); p.kvn("raw (want 15)", "raw")
p.w("r = call @sa_std_process_send_signal(h, 15)"); p.kv("send_signal after reap", "r"); p.errno(); p.nl()
p.w("r = call @sa_std_process_try_wait_raw(h, &o2, &o3)",
    "ready = load o2+0 as i32", "raw = load o3+0 as i32")
p.kv("try_wait after reap (cached?)", "r"); p.kv("ready", "ready"); p.kvn("raw", "raw")
p.line("== stopped child: SIGSTOP=19 then try_wait (WUNTRACED absent?)")
k = argv(p, ["/bin/sh", "-c", "sleep 30"])
p.w(f"r = call @sa_std_process_spawn(&av, {k}, &o1)", "h = load o1+0 as i64")
p.w("r = call @sa_std_process_send_signal(h, 19)")
p.kvn("send STOP", "r")
p.w("r = call @sa_time_sleep_ms(100)")
p.w("r = call @sa_std_process_try_wait_raw(h, &o2, &o3)",
    "ready = load o2+0 as i32", "raw = load o3+0 as i32")
p.kv("try_wait stopped", "r"); p.kv("ready", "ready"); p.kvn("raw", "raw")
p.w("r = call @sa_std_process_kill(h)"); p.kvn("kill(handle)", "r")
p.w("r = call @sa_std_process_wait_raw(h, &o3)", "raw = load o3+0 as i32")
p.kv("wait after kill", "r"); p.kvn("raw", "raw")
p.line("== redirection by dup2-in-parent around spawn (create_process route)")
openfd(p, "open(redir.txt, write|creat|trunc, 0o644)", "redir.txt", 2, 420, 576, var="ofd")
p.w("r = call @sa_std_fd_dup_raw(1, &o1)", "h = load o1+0 as i64", "saved = sub h, 1000000")
p.kvn("saved stdout fd", "saved")
p.w("r = call @sa_fd_close(1)", "r = call @sa_std_fd_dup_raw(ofd, &o1)",
    "h = load o1+0 as i64", "v = sub h, 1000000")
p.kvn("dup(ofd) after close(1) gives (want 1, printed to file)", "v")
k = argv(p, ["/bin/sh", "-c", "echo child-went-to-file; exit 6"])
p.w(f"r = call @sa_std_process_spawn(&av, {k}, &o1)", "ch = load o1+0 as i64")
p.w("r = call @sa_fd_close(1)", "r = call @sa_std_fd_dup_raw(saved, &o1)",
    "h = load o1+0 as i64", "v = sub h, 1000000", "r = call @sa_fd_close(saved)")
p.kvn("stdout restored as", "v")
p.w("r = call @sa_std_process_wait_raw(ch, &o3)", "raw = load o3+0 as i32")
p.kvn("child raw (want 6<<8)", "raw")
p.line("== exec failure still 127? and PATH search with arg0")
k = argv(p, ["/no/such/prog", "x"])
p.w(f"r = call @sa_std_process_spawn(&av, {k}, &o1)", "h = load o1+0 as i64")
p.kv("spawn nosuch", "r"); p.errno(); p.nl()
p.w("r = call @sa_std_process_wait_raw(h, &o3)", "raw = load o3+0 as i32")
p.kvn("raw", "raw")
k = argv(p, ["sh", "-c", "echo path-search-ok argv0=$0"])
nm, n = p.C("arg0name")
p.w(f"r = call @sa_std_process_spawn_command_ext(&av, {k}, &buf, 0, 0, &{nm}, {n}, 1, 0, 0, 0, &o1)",
    "h = load o1+0 as i64", "r = call @sa_std_process_wait_raw(h, &o3)", "raw = load o3+0 as i32")
p.kvn("path search raw", "raw")
p.line("== child environment: set_var visible? (IO probe said no; recheck at 4f3)")
p.render(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pipeproc.sa"))

# ---------------------------------------------------------------- misc
p = Prog("misc", FD + FS + PROC + MISC + NET)
slots(p)
p.line("== env set/get/remove and child visibility")
a, an = p.C("KOMODO_UNIX_X"); b, bn = p.C("from-parent")
p.st("set_var(KOMODO_UNIX_X)", f"@sa_env_set_var(&{a}, {an}, &{b}, {bn})")
p.w(f"d = call @sa_env_get(&{a}, {an})"); p.pr("get: "); p.w("call @p_buf(d)"); p.nl()
k = argv(p, ["/bin/sh", "-c", "echo child-sees=[$KOMODO_UNIX_X] inherited=[$KOMODO_INH]"])
p.w(f"r = call @sa_std_process_spawn(&av, {k}, &o1)", "h = load o1+0 as i64",
    "r = call @sa_std_process_wait_raw(h, &o3)")
a, an = p.C("BAD=NAME"); b, bn = p.C("v")
p.st("set_var(BAD=NAME)", f"@sa_env_set_var(&{a}, {an}, &{b}, {bn})")
a, an = p.C(""); 
p.st("set_var(empty name)", f"@sa_env_set_var(&{a}, {an}, &{b}, {bn})")
a, an = p.C("KOMODO_UNIX_X")
p.st("remove_var(KOMODO_UNIX_X)", f"@sa_env_remove_var(&{a}, {an})")
p.w(f"d = call @sa_env_get(&{a}, {an})"); p.pr("get after remove: "); p.w("call @p_buf(d)"); p.nl()
p.line("== /proc/self/environ and status are readable raw?")
openfd(p, "open(/proc/self/environ, read)", "/proc/self/environ", 1, 0, 0)
p.w("r = call @sa_fd_read(fd, &buf, 4000)"); p.kvn("read bytes", "r")
p.w("r = call @sa_fd_close(fd)")
openfd(p, "open(/proc/self/status, read)", "/proc/self/status", 1, 0, 0)
p.w("r = call @sa_fd_read(fd, &buf, 4000)"); p.kvn("read bytes", "r")
p.w("call @sa_print_bytes(&buf, 600)"); p.nl()
p.w("r = call @sa_fd_close(fd)")
openfd(p, "open(/proc/self/stat, read)", "/proc/self/stat", 1, 0, 0)
p.w("r = call @sa_fd_read(fd, &buf, 1000)")
p.pr("stat: "); p.w("call @sa_print_bytes(&buf, r)"); p.nl()
p.w("r = call @sa_fd_close(fd)")
p.line("== hostname: sa_std_net_hostname segfaults (utsname is 390 bytes, frame is 256); /proc instead")
openfd(p, "open(/proc/sys/kernel/hostname, read)", "/proc/sys/kernel/hostname", 1, 0, 0)
p.w("r = call @sa_fd_read(fd, &buf, 256)")
p.pr("hostname=["); p.w("call @sa_print_bytes(&buf, r)"); p.line("]")
p.w("r = call @sa_fd_close(fd)")
p.line("== epoll for select: socketpair readable/writable, regular file, timeout")
pair(p)
p.pr("epoll_create(0) ")
p.w("r = call @sa_term_epoll_create(0, &o1)", "ep = load o1+0 as i64")
p.kv("ret", "r"); p.errno(); p.kvn("handle", "ep")
# op: EPOLL_CTL_ADD=1 ; events EPOLLIN=1 EPOLLOUT=4 ; target shape?
p.w("v = add rfd, 1000000", "r = call @sa_term_epoll_ctl(ep, 1, v, 1, 111)")
p.kv("ctl ADD rfd+1000000 EPOLLIN data=111", "r"); p.errno(); p.nl()
p.w("a = call @sa_time_unix_ns()")
p.w("r = call @sa_term_epoll_wait(ep, &buf, 8, 150, &o2)", "cnt = load o2+0 as i64")
p.w("b = call @sa_time_unix_ns()", "d = sub b, a", "d = sdiv d, 1000000")
p.kv("wait 150ms empty pipe ret", "r"); p.kv("count", "cnt"); p.kvn("elapsed ms", "d")
nm, n = p.C("x")
p.w(f"r = call @sa_fd_write(wfd, &{nm}, 1)")
p.w("call @fill(buf, 128, 0)")
p.w("r = call @sa_term_epoll_wait(ep, &buf, 8, 1000, &o2)", "cnt = load o2+0 as i64")
p.kv("wait after write ret", "r"); p.kvn("count", "cnt")
p.pr("event bytes: "); p.w("call @p_hex(buf, 32)"); p.nl()
p.w("v = add wfd, 1000000", "r = call @sa_term_epoll_ctl(ep, 1, v, 4, 222)")
p.kv("ctl ADD wfd EPOLLOUT", "r"); p.errno(); p.nl()
openfd(p, "open(f1 read)", "f1", 1, 0, 0, var="ffd")
p.w("v = add ffd, 1000000", "r = call @sa_term_epoll_ctl(ep, 1, v, 1, 333)")
p.kv("ctl ADD regular file (kernel EPERM)", "r"); p.errno(); p.nl()
p.w("call @fill(buf, 128, 0)")
p.w("r = call @sa_term_epoll_wait(ep, &buf, 8, 0, &o2)", "cnt = load o2+0 as i64")
p.kv("wait 0 ret", "r"); p.kvn("count", "cnt")
p.pr("event bytes: "); p.w("call @p_hex(buf, 64)"); p.nl()
p.w("r = call @sa_fd_close(wfd)")
p.w("call @fill(buf, 128, 0)")
p.w("r = call @sa_term_epoll_wait(ep, &buf, 8, 0, &o2)", "cnt = load o2+0 as i64")
p.kv("wait after writer close (EPOLLHUP=16?) ret", "r"); p.kvn("count", "cnt")
p.pr("event bytes: "); p.w("call @p_hex(buf, 64)"); p.nl()
p.w("v = add 99, 1000000", "r = call @sa_term_epoll_ctl(ep, 1, v, 1, 444)")
p.kv("ctl ADD bad fd 99", "r"); p.errno(); p.nl()
openfd(p, "open(adir read)", "adir", 1, 0, 0, var="dfd")
p.w("v = add dfd, 1000000", "r = call @sa_term_epoll_ctl(ep, 1, v, 1, 555)")
p.kv("ctl ADD directory", "r"); p.errno(); p.nl()
openfd(p, "open(/dev/null read)", "/dev/null", 1, 0, 0, var="nfd")
p.w("v = add nfd, 1000000", "r = call @sa_term_epoll_ctl(ep, 1, v, 1, 666)")
p.kv("ctl ADD /dev/null", "r"); p.errno(); p.nl()
p.w("r = call @sa_term_epoll_ctl(ep, 1, 1000000, 1, 777)")
p.kv("ctl ADD stdin as 1000000", "r"); p.errno(); p.nl()
p.w("r = call @sa_term_epoll_close(ep)"); p.kvn("epoll_close", "r")
p.w("r = call @sa_term_epoll_create(524288, &o1)", "ep = load o1+0 as i64")
p.kv("epoll_create(CLOEXEC=524288)", "r"); p.kvn("handle", "ep")
p.w("r = call @sa_term_epoll_close(ep)")
p.line("== SIGPIPE: write to pipe with no reader (separate program would die; last thing here)")
p.line("(not attempted in this probe; see sigpipe.sa)")
p.render(os.path.join(os.path.dirname(os.path.abspath(__file__)), "misc.sa"))

# sigpipe alone: exit code tells the story (141 = killed, 0 = EPIPE returned)
p = Prog("sigpipe", FD + FS + PROC + NET)
slots(p)
pair(p)
p.w("r = call @sa_fd_close(rfd)")
nm, n = p.C("boom")
p.line("writing to a pipe with no readers now")
p.w(f"r = call @sa_fd_write(wfd, &{nm}, 4)")
p.kv("write ret", "r"); p.errno(); p.nl()
p.line("survived")
p.render(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sigpipe.sa"))

# ---------------------------------------------------------------- net
NET2 = [
 "@extern sa_std_net_tcp_listen(&host: ptr, host_len: u64, port: u32, &out_handle: ptr, &out_bound_port: ptr) -> i64",
 "@extern sa_std_net_tcp_accept(listener: u64, &out_handle: ptr) -> i64",
 "@extern sa_std_net_tcp_connect(&host: ptr, host_len: u64, port: u32, &out_handle: ptr) -> i64",
 "@extern sa_std_net_tcp_stream_peek(stream: u64, &buf: ptr, cap: u64, &out_read: ptr) -> i64",
 "@extern sa_std_net_socket_setsockopt_int(handle: u64, level: i32, optname: u32, value: i32) -> i64",
 "@extern sa_std_net_socket_getsockopt_int(handle: u64, level: i32, optname: u32, &out_value: ptr) -> i64",
 "@extern sa_std_net_socket_setsockopt(handle: u64, level: i32, optname: u32, &value: ptr, value_len: u64) -> i64",
 "@extern sa_std_net_unix_listen(&path: ptr, path_len: u64, &out_handle: ptr) -> i64",
 "@extern sa_std_net_unix_connect(&path: ptr, path_len: u64, &out_handle: ptr) -> i64",
 "@extern sa_std_net_unix_accept(listener: u64, &out_handle: ptr) -> i64",
 "@extern sa_std_net_to_socket_addr_list(&host: ptr, host_len: u64, port: u32, &out_handle: ptr) -> i64",
 "@extern sa_std_net_addr_list_next(list: u64, &out_ok: ptr, &out_addr: ptr) -> i64",
 "@extern sa_std_net_addr_format(addr: u64, &out: ptr, out_cap: u64, &out_len: ptr) -> i64",
 "@extern sa_net_addr_family(addr: u64) -> i64",
 "@extern sa_net_addr_port(addr: u64) -> i64",
 "@extern sa_std_net_raw_socket(domain: u32, sock_type: u32, protocol: u32, &out_handle: ptr) -> i64",
 "@extern sa_term_raw_enter(handle: u64, &out_session: ptr) -> i64",
]
p = Prog("net", FD + FS + PROC + NET + NET2)
slots(p)
p.line("== tcp_listen 127.0.0.1:0, connect, accept, peek, sockopt (ococ http server shape)")
nm, n = p.C("127.0.0.1")
p.w(f"r = call @sa_std_net_tcp_listen(&{nm}, {n}, 0, &o1, &o2)",
    "b1 = load o1+0 as i64", "lfd = load b1+0 as i64", "port = load o2+0 as i32")
p.kv("listen ret", "r"); p.errno(); p.kv("fd", "lfd"); p.kvn("bound port", "port")
p.w(f"r = call @sa_std_net_tcp_listen(&{nm}, {n}, port, &o3, &o4)")
p.kv("listen same port again (EADDRINUSE=98?)", "r"); p.errno(); p.nl()
p.w(f"r = call @sa_std_net_tcp_connect(&{nm}, {n}, port, &o3)",
    "b2 = load o3+0 as i64", "cfd = load b2+0 as i64")
p.kv("connect ret", "r"); p.errno(); p.kvn("fd", "cfd")
p.w("v = add lfd, 1000000", "r = call @sa_std_net_tcp_accept(v, &o4)",
    "b3 = load o4+0 as i64", "afd = load b3+0 as i64")
p.kv("accept(listener+1000000)", "r"); p.errno(); p.kvn("fd", "afd")
a, an = p.C("GET / HTTP/1.0")
p.w(f"r = call @sa_fd_write(cfd, &{a}, {an})"); p.kvn("client write", "r")
p.w("call @fill(buf, 64, 46)", "v = add afd, 1000000",
    "r = call @sa_std_net_tcp_stream_peek(v, &buf, 4, &o5)", "cnt = load o5+0 as i64")
p.kv("peek 4 ret", "r"); p.errno(); p.kv("out_read", "cnt")
p.pr(" ["); p.w("call @sa_print_bytes(&buf, cnt)"); p.line("]")
p.w("r = call @sa_fd_read(afd, &buf, 64)"); p.kv("read after peek (full?)", "r")
p.pr(" ["); p.w("call @sa_print_bytes(&buf, r)"); p.line("]")
p.line("-- sockopt: SO_REUSEADDR=2 SO_ERROR=4 SO_TYPE=3 RCVBUF=8, timeval RCVTIMEO=20")
p.w("v = add afd, 1000000", "r = call @sa_std_net_socket_getsockopt_int(v, 1, 4, &o5)", "cnt = load o5+0 as i32")
p.kv("getsockopt_int SO_ERROR", "r"); p.kvn("value", "cnt")
p.w("v = add lfd, 1000000", "r = call @sa_std_net_socket_getsockopt_int(v, 1, 2, &o5)", "cnt = load o5+0 as i32")
p.kv("listener SO_REUSEADDR (set by tcp_listen?)", "cnt")
p.w("r = call @sa_std_net_socket_getsockopt_int(v, 1, 3, &o5)", "cnt = load o5+0 as i32")
p.kvn("SO_TYPE", "cnt")
p.w("v = add afd, 1000000", "r = call @sa_std_net_socket_setsockopt_int(v, 6, 1, 1)")
p.kv("setsockopt_int TCP_NODELAY", "r"); p.errno(); p.nl()
p.w("tv = add buf, 128", "store tv+0, 5 as i64", "store tv+8, 0 as i64",
    "r = call @sa_std_net_socket_setsockopt(v, 1, 20, &tv, 16)")
p.kv("setsockopt SO_RCVTIMEO timeval{5,0}", "r"); p.errno(); p.nl()
p.w("r = call @sa_std_net_socket_setsockopt_int(1000099, 1, 2, 1)")
p.kv("setsockopt bad fd", "r"); p.errno(); p.nl()
p.line("-- connect refused / bad host")
p.w("r = call @sa_fd_close(lfd)")
p.w(f"r = call @sa_std_net_tcp_connect(&{nm}, {n}, port, &o3)")
p.kv("connect refused (ECONNREFUSED=111?)", "r"); p.errno(); p.nl()
p.w("r = call @sa_fd_close(cfd)", "r = call @sa_fd_read(afd, &buf, 64)")
p.kvn("read after client close (EOF)", "r")
p.line("== unix stream: listen path, connect, accept")
nm, n = p.C("sock1")
p.w(f"r = call @sa_std_net_unix_listen(&{nm}, {n}, &o1)", "b1 = load o1+0 as i64", "lfd = load b1+0 as i64")
p.kv("unix_listen(sock1)", "r"); p.errno(); p.kvn("fd", "lfd")
p.w(f"r = call @sa_std_net_unix_listen(&{nm}, {n}, &o3)")
p.kv("unix_listen again (EADDRINUSE?)", "r"); p.errno(); p.nl()
meta(p, "metadata(sock1)", "sock1")
p.w(f"r = call @sa_std_net_unix_connect(&{nm}, {n}, &o3)", "b2 = load o3+0 as i64", "cfd = load b2+0 as i64")
p.kv("unix_connect", "r"); p.errno(); p.kvn("fd", "cfd")
p.w("v = add lfd, 1000000", "r = call @sa_std_net_unix_accept(v, &o4)",
    "b3 = load o4+0 as i64", "afd2 = load b3+0 as i64")
p.kv("unix_accept", "r"); p.kvn("fd", "afd2")
a, an = p.C("ndjson line")
p.w(f"r = call @sa_fd_write(cfd, &{a}, {an})", "r = call @sa_fd_read(afd2, &buf, 64)")
p.kv("read", "r"); p.pr(" ["); p.w("call @sa_print_bytes(&buf, r)"); p.line("]")
nm2, n2 = p.C("nosuchsock")
p.w(f"r = call @sa_std_net_unix_connect(&{nm2}, {n2}, &o3)")
p.kv("unix_connect nosuch (ENOENT?)", "r"); p.errno(); p.nl()
p.line("== DNS: to_socket_addr_list localhost / 127.0.0.1 / nosuch.invalid")
for hi, host in enumerate(["localhost", "127.0.0.1", "::1", "nosuch.invalid.example"]):
    nm, n = p.C(host)
    p.pr(f"resolve {host} ")
    p.w(f"r = call @sa_std_net_to_socket_addr_list(&{nm}, {n}, 8080, &o1)", "lst = load o1+0 as i64")
    p.kv("ret", "r"); p.errno(); p.kvn("list_nonzero", "lst")
    for i in range(3):
        p.w("r = call @sa_std_net_addr_list_next(lst, &o2, &o3)",
            "ok = load o2+0 as i64", "ad = load o3+0 as i64")
        p.pr(f"  next{i} "); p.kv("ret", "r"); p.kv("ok", "ok")
        p.w(f"z = eq ok, 0", f"br z -> L_D{hi}{i}E, L_D{hi}{i}B", f"L_D{hi}{i}B:")
        p.w("v = call @sa_net_addr_family(ad)"); p.kv("family", "v")
        p.w("v = call @sa_net_addr_port(ad)"); p.kv("port", "v")
        p.w("call @fill(buf, 128, 46)", "r = call @sa_std_net_addr_format(ad, &buf, 128, &o5)",
            "cnt = load o5+0 as i64")
        p.kv("fmt_len", "cnt"); p.pr("["); p.w("call @sa_print_bytes(&buf, cnt)"); p.pr("]")
        p.w(f"L_D{hi}{i}E:")
        p.nl()
p.line("== raw_socket limits and term raw on a pipe")
p.w("r = call @sa_std_net_raw_socket(2, 1, 0, &o1)"); p.kv("raw_socket(INET, STREAM)", "r"); p.errno(); p.nl()
p.w("r = call @sa_std_net_raw_socket(1, 1, 0, &o1)"); p.kv("raw_socket(UNIX, STREAM)", "r"); p.errno(); p.nl()
p.w("r = call @sa_std_net_raw_socket(2, 2, 0, &o1)", "b1 = load o1+0 as i64", "v = load b1+0 as i64")
p.kv("raw_socket(INET, DGRAM)", "r"); p.kvn("fd", "v")
pair(p)
p.w("v = add rfd, 1000000", "r = call @sa_term_raw_enter(v, &o1)")
p.kv("raw_enter(socketpair, not a tty)", "r"); p.errno(); p.nl()
p.render(os.path.join(os.path.dirname(os.path.abspath(__file__)), "net.sa"))

# ---------------------------------------------------------------- spawn2
p = Prog("spawn2", FD + FS + PROC + NET)
slots(p)
p.line("== spawn_command_ext cwd / setsid / process_group")
k = argv(p, ["/bin/sh", "-c", "echo cwd=$(pwd) pid=$$ pgid=$(ps -o pgid= -p $$) sid=$(ps -o sid= -p $$)"])
nm, n = p.C("adir")
p.w(f"r = call @sa_std_process_spawn_command_ext(&av, {k}, &{nm}, {n}, 1, &buf, 0, 0, 0, 0, 1, &o1)", "h = load o1+0 as i64")
p.kvn("spawn cwd=adir setsid=1", "r")
p.w("r = call @sa_std_process_wait_raw(h, &o3)", "raw = load o3+0 as i32"); p.kvn("raw", "raw")
p.w(f"r = call @sa_std_process_spawn_command_ext(&av, {k}, &buf, 0, 0, &buf, 0, 0, 0, 1, 0, &o1)", "h = load o1+0 as i64")
p.kvn("spawn process_group=0(has)", "r")
p.w("r = call @sa_std_process_wait_raw(h, &o3)", "raw = load o3+0 as i32"); p.kvn("raw", "raw")
p.w("v = call @sa_std_process_id()"); p.kvn("parent pid", "v")
p.line("== cloexec dance feasibility: dup a socketpair end, close orig, dup back")
pair(p)
p.w("r = call @sa_std_fd_dup_raw(rfd, &o1)", "h = load o1+0 as i64", "sv = sub h, 1000000")
p.kvn("saved", "sv")
p.w("r = call @sa_fd_close(rfd)", "r = call @sa_std_fd_dup_raw(sv, &o1)", "h = load o1+0 as i64", "v = sub h, 1000000")
p.kv("restored as (want rfd)", "v"); p.kvn("rfd", "rfd")
p.render(os.path.join(os.path.dirname(os.path.abspath(__file__)), "spawn2.sa"))
