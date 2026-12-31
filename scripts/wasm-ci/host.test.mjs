// CI/server host boundary (host.mjs): env/cwd are real, guest
// pointers are checked, unknown fds refuse instead of faking
// success on stdout. Fake api: 4MiB memory, heap bump at 64KiB.
import { readFileSync } from "node:fs";
import { makeOcamlSaHost } from "./host.mjs";

let n = 0;
const eq = (got, want, name) => { n++; if (got !== want) throw new Error("FAIL " + name + ": got " + String(got) + " want " + String(want)); };
const ok = (cond, name) => { n++; if (!cond) throw new Error("FAIL " + name); };
const throws = (fn, name) => { n++; try { fn(); } catch { return; } throw new Error("FAIL " + name + ": did not throw"); };

function fakeApi(pages = 64) {
  const memory = new WebAssembly.Memory({ initial: pages });
  const heap = { value: 65536 };
  return () => ({ instance: { exports: { memory, sa_heap_ptr: heap } } });
}
const enc = new TextEncoder(), dec = new TextDecoder();
function put(api, s, at = 1024) {
  const b = enc.encode(s);
  new Uint8Array(api().instance.exports.memory.buffer).set(b, at);
  return [BigInt(at), BigInt(b.length)];
}
function desc(api, ptr) {
  const buf = api().instance.exports.memory.buffer;
  const len = Number(new DataView(buf).getBigInt64(Number(ptr), true));
  return dec.decode(new Uint8Array(buf).subarray(Number(ptr) + 16, Number(ptr) + 16 + len));
}

// Construction boundary.
throws(() => makeOcamlSaHost(null), "getApi not function");
throws(() => makeOcamlSaHost(fakeApi(), { argv: "ococ" }), "argv not array");
throws(() => makeOcamlSaHost(fakeApi(), { argv: [1] }), "argv non-string");
throws(() => makeOcamlSaHost(fakeApi(), { env: [] }), "env array");
throws(() => makeOcamlSaHost(fakeApi(), { writeOut: 1 }), "writeOut not function");
throws(() => makeOcamlSaHost(fakeApi(), { sleepMs: 1 }), "sleepMs not function");
// Exact opts: a typo'd key used to drop silently onto defaults,
// terminal accepted any truthy value, and writeOut/writeErr null
// fell through to the console default.
throws(() => makeOcamlSaHost(fakeApi(), { writeout: () => {} }), "opts typo writeout");
throws(() => makeOcamlSaHost(fakeApi(), { terminl: true }), "opts typo terminl");
throws(() => makeOcamlSaHost(fakeApi(), { BANANA: 1 }), "opts unknown key");
throws(() => makeOcamlSaHost(fakeApi(), { terminal: "yes" }), "terminal string");
throws(() => makeOcamlSaHost(fakeApi(), { terminal: "false" }), "terminal false-string");
throws(() => makeOcamlSaHost(fakeApi(), { terminal: 1 }), "terminal number");
throws(() => makeOcamlSaHost(fakeApi(), { writeOut: null }), "writeOut null");
throws(() => makeOcamlSaHost(fakeApi(), { writeErr: 0 }), "writeErr zero");
ok(makeOcamlSaHost(fakeApi(), { terminal: false, writeOut: () => {}, writeErr: () => {} }), "terminal false good shape");
// makeFs return table: a junk return used to Object.assign straight
// into the host -- null/empty silently left the guest on the
// in-memory FS (no persistence, no error), a string installed its
// index keys, a non-function value overwrote a real extern.
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => null }), "makeFs null table");
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => ({}) }), "makeFs empty table");
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => { const a = []; a.sa_stat = () => 0n; return a; } }), "makeFs array table");
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => "sa_stat" }), "makeFs string table");
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => ({ sa_stat: 42 }) }), "makeFs non-function extern");
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => ({ sa_stat: () => 0n, junk: 1 }) }), "makeFs mixed junk value");
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => ({ _errno: 0, sa_stat: () => 0n }) }), "makeFs _errno data field");
// makeFs keys are exact FS externs: a typo'd key used to install
// silently while the guest kept the in-memory FS for the real
// extern, a non-FS key overwrote a host exit, __proto__ rewrote
// the host prototype through Object.assign.
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => ({ sa_stattt: () => 0n }) }), "makeFs typo key");
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => ({ evil: () => 0n }) }), "makeFs unknown key");
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => ({ sys_exit: () => 0n }) }), "makeFs non-FS overwrite");
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => ({ sa_stat: () => 0n, sa_time_unix_ns: () => 0n }) }), "makeFs mixed non-FS key");
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => ({ ["__proto__"]: () => 0n }) }), "makeFs proto key");
throws(() => makeOcamlSaHost(fakeApi(), { makeFs: () => ({ _errno: () => 0 }) }), "makeFs _errno function key");
{
  // Good shape still overrides the in-memory FS wholesale.
  const marker = () => 777n;
  const h = makeOcamlSaHost(fakeApi(), { writeOut: () => {}, writeErr: () => {}, makeFs: () => ({ sa_stat: marker }) });
  eq(h.sa_stat, marker, "makeFs good table overrides");
}

// Env: own-property only, set/remove real, caller object untouched.
{
  const api = fakeApi();
  const callerEnv = { HOME: "/home/ococ" };
  const out = [], err = [];
  const h = makeOcamlSaHost(api, { argv: ["ococ", "--help"], env: callerEnv, writeOut: (s) => out.push(s), writeErr: (s) => err.push(s) });
  eq(desc(api, h.sa_env_get(...put(api, "HOME"))), "/home/ococ", "env get");
  eq(h.sa_env_get(...put(api, "toString")), 0n, "env get toString not prototype");
  eq(h.sa_env_get(...put(api, "constructor")), 0n, "env get constructor not prototype");
  eq(h.sa_env_set_var(...put(api, "FOO", 2048), ...put(api, "bar", 3072)), 0n, "env set status");
  eq(desc(api, h.sa_env_get(...put(api, "FOO"))), "bar", "env set read back");
  eq(callerEnv.FOO, undefined, "caller env untouched");
  eq(h.sa_env_set_var(...put(api, "A=B", 2048), ...put(api, "x", 3072)), 22n, "env set bad name EINVAL");
  eq(h.sa_last_errno(), 22n, "env set bad name errno");
  eq(h.sa_env_remove_var(...put(api, "FOO")), 0n, "env remove status");
  eq(h.sa_env_get(...put(api, "FOO")), 0n, "env removed");
  eq(h.sa_env_remove_var(...put(api, "")), 22n, "env remove empty EINVAL");

  // argv bounds.
  eq(h.sys_argc(), 2n, "argc");
  ok(h.sys_argv(0n) !== 0n, "argv0 ptr");
  eq(h.sys_argv(2n), 0n, "argv out of range");
  eq(h.sys_argv(-1n), 0n, "argv negative");

  // cwd: real store, missing dir errno value (opfs-fs shape).
  eq(desc(api, h.sa_env_current_dir()), "/", "cwd initial");
  eq(h.sa_env_set_current_dir(...put(api, "/tmp")), 0n, "chdir /tmp");
  eq(desc(api, h.sa_env_current_dir()), "/tmp", "cwd after chdir");
  eq(h.sa_env_set_current_dir(...put(api, "/missing")), 2n, "chdir missing ENOENT value");
  eq(desc(api, h.sa_env_current_dir()), "/tmp", "cwd unchanged after failed chdir");

  // Unknown fd write/close refuse EBADF, stdio still works.
  eq(h.sa_fd_write(99n, ...put(api, "nope")), -1n, "write unknown fd");
  eq(h.sa_last_errno(), 9n, "write unknown fd errno");
  eq(out.join(""), "", "unknown fd nothing on stdout");
  eq(h.sa_fd_write(1n, ...put(api, "hi")), 2n, "write stdout");
  eq(out.join(""), "hi", "stdout got hi");
  eq(h.sa_fd_close(99n), -1n, "close unknown fd");
  eq(h.sa_fd_close(1n), 0n, "close stdout ok");

  // Out-of-range guest reads refuse, never truncate.
  throws(() => h.sa_env_get(4100000n, 100000n), "env get OOB");
  throws(() => h.memset(4100000n, 65n, 100000n), "memset OOB");
  throws(() => h.memmove(1024n, 4100000n, 100000n), "memmove src OOB");
  throws(() => h.sa_md5(...put(api, "abc"), 4194300n), "md5 out OOB");
  eq(h.mmap(0n, -1n, 0n, 16418n, -1n, 0n), -22n, "mmap negative len -EINVAL");
  eq(h.mmap(4194304n, 4096n, 0n, 16434n, -1n, 0n), -12n, "mmap fixed OOB -ENOMEM no throw");

  // Crypto chunking past the 65536 getRandomValues cap.
  eq(h.sa_crypto_random_bytes(200000n, 200000n), 0n, "crypto 200k chunked");
  throws(() => h.sa_crypto_random_bytes(4100000n, 100000n), "crypto OOB");

  // Sleep validation via injected sleepMs.
  eq(h.sa_time_sleep_ns(-1n), 22n, "sleep negative EINVAL");
}

// MD5 known vector still exact after boundary change.
{
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { writeOut: () => {}, writeErr: () => {} });
  eq(h.sa_md5(...put(api, "abc"), 8192n), 0n, "md5 status");
  const hex = [...new Uint8Array(api().instance.exports.memory.buffer).subarray(8192, 8208)]
    .map((b) => b.toString(16).padStart(2, "0")).join("");
  eq(hex, "900150983cd24fb0d6963f7d28e17f72", "md5 abc vector");
  // exists 0=yes (opfs-fs pinned shape).
  eq(h.sa_std_fs_exists(...put(api, "/tmp")), 0n, "exists dir 0");
  eq(h.sa_std_fs_exists(...put(api, "/nope")), 1n, "exists missing nonzero");
}

// In-memory FS body: parent/type/pointer discipline matches the
// opfs-fs errno table; nothing below may fake success or throw a
// bare DataView/typed-array error into the guest.
{
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { writeOut: () => {}, writeErr: () => {} });
  const dv = () => new DataView(api().instance.exports.memory.buffer);
  const open = (path, createMode = 0n) => {
    // flags: read+write+create when a mode is given, else read.
    const st = h.sa_std_fs_open_options(...put(api, path),
      createMode ? 7n : 1n, createMode, 0n, 8192n);
    return st === 0n ? dv().getBigInt64(8192, true) - 1000000n : null;
  };

  // close: negative fd is not stdio.
  eq(h.sa_fd_close(-5n), -1n, "close negative fd");
  eq(h.sa_last_errno(), 9n, "close negative errno EBADF");

  // mkdir: missing parent ENOENT, file parent ENOTDIR, existing
  // file EEXIST (never both file and dir), real mkdir works.
  eq(h.sa_fs_create_dir_mode(...put(api, "/no/such/dir"), 0o755n), 1n, "mkdir missing parent");
  eq(h.sa_last_errno(), 2n, "mkdir missing parent errno");
  eq(h.sa_fs_create_dir_mode(...put(api, "/etc/localtime/sub"), 0o755n), 1n, "mkdir file parent");
  eq(h.sa_last_errno(), 20n, "mkdir file parent ENOTDIR");
  eq(h.sa_fs_create_dir_mode(...put(api, "/etc/localtime"), 0o755n), 1n, "mkdir existing file");
  eq(h.sa_last_errno(), 17n, "mkdir existing file EEXIST");
  eq(h.sa_fs_create_dir_mode(...put(api, "/tmp/work"), 0o755n), 0n, "mkdir real");

  // rmdir: root refuses, file ENOTDIR, non-empty ENOTEMPTY.
  eq(h.sa_fs_remove_dir(...put(api, "/")), 1n, "rmdir root");
  eq(h.sa_std_fs_exists(...put(api, "/")), 0n, "root still exists");
  eq(h.sa_fs_remove_dir(...put(api, "/etc/localtime")), 1n, "rmdir file");
  eq(h.sa_last_errno(), 20n, "rmdir file ENOTDIR");
  eq(h.sa_fs_create_dir_mode(...put(api, "/tmp/work/inner"), 0o755n), 0n, "mkdir inner");
  eq(h.sa_fs_remove_dir(...put(api, "/tmp/work")), 1n, "rmdir non-empty");
  eq(h.sa_last_errno(), 39n, "rmdir non-empty ENOTEMPTY");
  eq(h.sa_fs_remove_dir(...put(api, "/tmp/work/inner")), 0n, "rmdir empty");
  eq(h.sa_std_fs_remove(...put(api, "/tmp")), 1n, "remove dir");
  eq(h.sa_last_errno(), 21n, "remove dir EISDIR");

  // stat/open out pointers: -EFAULT / status+EFAULT, no bare
  // throw, and a failed open creates nothing and burns no fd.
  eq(h.sa_stat(...put(api, "/tmp"), 4194300n), -14, "stat out OOB -EFAULT");
  eq(h.sa_stat(...put(api, "/dev/urandom"), 16384n), 0, "stat urandom");
  eq(dv().getInt32(16384 + 24, true), 0o020666, "stat urandom char mode");
  eq(h.sa_std_fs_open_options(...put(api, "/tmp/new.txt"), 0n, 0o644n, 0n, 4194300n), 1n, "open out OOB");
  eq(h.sa_last_errno(), 14n, "open out OOB EFAULT");
  eq(h.sa_std_fs_exists(...put(api, "/tmp/new.txt")), 1n, "failed open created nothing");
  eq(h.sa_std_fs_open_options(...put(api, "/no/dir/f.txt"), 0n, 0o644n, 0n, 8192n), 1n, "open create missing parent");
  eq(h.sa_last_errno(), 2n, "open create missing parent ENOENT");

  // Directory fd: read/write refuse EBADF, no same-named file.
  const dfd = open("/tmp/work");
  ok(dfd !== null, "open dir");
  eq(h.sa_fd_write(dfd, ...put(api, "hello", 2048)), -1n, "write dir fd");
  eq(h.sa_last_errno(), 9n, "write dir fd EBADF");
  eq(h.sa_fd_read(dfd, 4096n, 16n), -1n, "read dir fd not fake EOF");
  eq(h.sa_std_fs_exists(...put(api, "/tmp/work")), 0n, "dir still dir");

  // File roundtrip with real seek; bad whence/negative pos refuse
  // without moving; unknown fd EBADF with errno set.
  const fd = open("/tmp/work/data.txt", 0o644n);
  ok(fd !== null, "open create file");
  eq(h.sa_fd_write(fd, ...put(api, "abcdef", 2048)), 6n, "write file");
  eq(h.sa_std_fs_file_seek(fd, 0n, 2n, 8192n), 0n, "seek set");
  eq(dv().getBigInt64(8192, true), 2n, "seek position out");
  eq(h.sa_fd_read(fd, 4096n, 2n), 2n, "read after seek");
  eq(dec.decode(new Uint8Array(api().instance.exports.memory.buffer).subarray(4096, 4098)), "cd", "read bytes after seek");
  eq(h.sa_std_fs_file_seek(fd, 9n, 0n, 8192n), 1n, "seek bad whence");
  eq(h.sa_last_errno(), 22n, "seek bad whence EINVAL");
  eq(h.sa_std_fs_file_seek(fd, 0n, -1n, 8192n), 1n, "seek negative pos");
  eq(h.sa_std_fs_file_seek(99n, 0n, 0n, 8192n), 1n, "seek unknown fd");
  eq(h.sa_last_errno(), 9n, "seek unknown EBADF");
  eq(h.sa_std_fs_file_seek(fd, 2n, 0n, 4194300n), 1n, "seek out OOB");
  eq(h.sa_last_errno(), 14n, "seek out OOB EFAULT");

  // Read bounds: negative cap EINVAL, OOB buf EFAULT, urandom
  // chunked past the 65536 getRandomValues cap, urandom seek
  // ESPIPE and write EBADF.
  eq(h.sa_fd_read(fd, 4096n, -1n), -1n, "read negative cap");
  eq(h.sa_last_errno(), 22n, "read negative cap EINVAL");
  eq(h.sa_fd_read(fd, 4194300n, 100000n), -1n, "read buf OOB");
  eq(h.sa_last_errno(), 14n, "read buf OOB EFAULT");
  eq(h.sa_fd_write(fd, 4194300n, 100000n), -1n, "write buf OOB");
  eq(h.sa_last_errno(), 14n, "write buf OOB EFAULT");
  const ufd = open("/dev/urandom");
  ok(ufd !== null, "open urandom");
  eq(h.sa_fd_read(ufd, 200000n, 200000n), 200000n, "urandom read 200k chunked");
  eq(h.sa_fd_read(ufd, 4096n, -1n), -1n, "urandom negative cap");
  eq(h.sa_std_fs_file_seek(ufd, 0n, 0n, 8192n), 1n, "urandom seek");
  eq(h.sa_last_errno(), 29n, "urandom seek ESPIPE");
  eq(h.sa_fd_write(ufd, ...put(api, "x", 2048)), -1n, "urandom write refused");
}

// Stub errno + io handle discipline: a -1 must carry its own
// errno (ENOSYS for stubs), never a stale one from an earlier
// call, and an unknown io handle must not fake success on stdout.
{
  const api = fakeApi();
  const out = [], err = [];
  const h = makeOcamlSaHost(api, { writeOut: (s) => out.push(s), writeErr: (s) => err.push(s) });
  eq(h.sa_fd_close(99n), -1n, "poison errno EBADF");
  eq(h.sa_last_errno(), 9n, "errno poisoned to 9");
  eq(h.sa_unix_fork(), -1, "stub fork -1");
  eq(h.sa_last_errno(), 38n, "stub fork ENOSYS");
  eq(h.sa_fs_rename(...put(api, "/a", 2048), ...put(api, "/b", 3072)), 1n, "rename missing status");
  eq(h.sa_last_errno(), 2n, "rename missing ENOENT not stale");
  eq(h.sa_term_winsize(1000001n, 2048n), 8n, "winsize pipe status 8");
  eq(h.sa_last_errno(), 25n, "winsize ENOTTY");
  eq(h.sa_pty_winsize(), -1n, "pty winsize -1");
  eq(h.sa_last_errno(), 25n, "pty winsize ENOTTY");
  eq(h.mmap(0n, -1n, 0n, 16418n, -1n, 0n), -22n, "mmap bad len -EINVAL");
  eq(h.sa_last_errno(), 22n, "mmap bad len EINVAL not stale");
  // io handles: 1 stdout, 3 stderr, everything else EBADF + no write.
  eq(h.sa_io_write_all(1n, ...put(api, "out1")), 0, "io handle1 stdout");
  eq(out.join(""), "out1", "stdout got handle1");
  eq(h.sa_io_write_all(3n, ...put(api, "err3", 2048)), 0, "io handle3 stderr");
  ok(err.join("").includes("err3"), "stderr got handle3");
  const outBefore = out.join(""), errBefore = err.join("");
  eq(h.sa_io_write_all(99n, ...put(api, "nope", 3072)), -1, "io unknown handle -1");
  eq(h.sa_last_errno(), 9n, "io unknown handle EBADF");
  eq(h.sa_io_write_all(2n, ...put(api, "nope2", 3072)), -1, "io handle2 refused");
  eq(h.sa_io_write_all(0n, ...put(api, "nope0", 3072)), -1, "io handle0 refused");
  eq(out.join(""), outBefore, "unknown handle nothing on stdout");
  eq(err.join(""), errBefore, "unknown handle nothing on stderr");
}

// mmap/mprotect: bare-syscall negative-errno shape (frontend reads
// e=-p), anonymous only, MAP_FIXED discipline, hint never zeroes
// live data, mprotect refuses what cannot have committed.
{
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { writeOut: () => {}, writeErr: () => {} });
  const mem = () => new Uint8Array(api().instance.exports.memory.buffer);
  eq(h.mmap(0n, 0n, 3n, 16418n, -1n, 0n), -22n, "mmap len0 -EINVAL");
  eq(h.sa_last_errno(), 22n, "mmap len0 errno mirror");
  eq(h.mmap(0n, 4096n, 3n, 2n, 5n, 0n), -38n, "mmap file fd -ENOSYS not zero pages");
  eq(h.mmap(0n, 4096n, 99n, 16418n, -1n, 0n), -22n, "mmap bad prot -EINVAL");
  const p = h.mmap(0n, 4096n, 3n, 16418n, -1n, 0n);
  ok(p > 0n && Number(p) % 4096 === 0, "mmap anon page aligned");
  mem().fill(0xab, Number(p), Number(p) + 4096);
  eq(h.mmap(p, 4096n, 0n, 16434n, -1n, 0n), p, "mmap fixed remap same addr");
  eq(mem()[Number(p)], 0, "mmap fixed remap zeroed");
  eq(h.mmap(p + 1n, 4096n, 0n, 16434n, -1n, 0n), -22n, "mmap fixed unaligned -EINVAL");
  mem().fill(0xcd, 8192, 12288);
  const hint = h.mmap(8192n, 4096n, 3n, 16418n, -1n, 0n);
  ok(hint > 0n && hint !== 8192n, "mmap hint reserves elsewhere");
  eq(mem()[8192], 0xcd, "mmap hint did not zero live data");
  eq(h.mprotect(p, 4096n, 3n), 0n, "mprotect commit ok");
  eq(h.mprotect(4194304n, 4096n, 3n), -12n, "mprotect OOB -ENOMEM");
  eq(h.sa_last_errno(), 12n, "mprotect OOB errno mirror");
  eq(h.mprotect(p + 1n, 4096n, 3n), -22n, "mprotect unaligned -EINVAL");
  eq(h.mprotect(p, -1n, 3n), -22n, "mprotect negative len -EINVAL");
  eq(h.mprotect(p, 4096n, 99n), -22n, "mprotect bad prot -EINVAL");
}

// Path consistency (opfs-fs discipline): relative paths resolve
// against cwd, ./../trailing slashes collapse, exists agrees
// with stat/open on urandom, empty paths name nothing, and the
// cwd cannot be removed out from under relative resolution.
{
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { writeOut: () => {}, writeErr: () => {} });
  eq(h.sa_std_fs_exists(...put(api, "/dev/urandom")), 0n, "exists urandom agrees with stat/open");
  eq(h.sa_std_fs_exists(...put(api, "/tmp/")), 0n, "exists trailing slash");
  eq(h.sa_stat(...put(api, "/tmp/"), 16384n), 0, "stat trailing slash");
  eq(h.sa_stat(...put(api, "/proc/self"), 16384n), 0, "stat seeded intermediate dir");
  eq(h.sa_env_set_current_dir(...put(api, "tmp")), 0n, "chdir relative");
  eq(desc(api, h.sa_env_current_dir()), "/tmp", "cwd after relative chdir");
  eq(h.sa_fs_create_dir_mode(...put(api, "sub"), 0o755n), 0n, "mkdir relative");
  eq(h.sa_std_fs_exists(...put(api, "/tmp/sub")), 0n, "relative mkdir landed under cwd");
  eq(h.sa_std_fs_exists(...put(api, "sub")), 0n, "exists relative");
  eq(h.sa_env_set_current_dir(...put(api, "sub")), 0n, "chdir into relative sub");
  eq(desc(api, h.sa_env_current_dir()), "/tmp/sub", "cwd is absolute, not literal sub");
  eq(h.sa_env_set_current_dir(...put(api, "..")), 0n, "chdir dotdot");
  eq(desc(api, h.sa_env_current_dir()), "/tmp", "cwd after dotdot");
  eq(h.sa_env_set_current_dir(...put(api, ".")), 0n, "chdir dot");
  eq(h.sa_std_fs_exists(...put(api, "/tmp/../tmp")), 0n, "exists dotdot collapse");
  eq(h.sa_env_set_current_dir(...put(api, "/proc/meminfo")), 20n, "chdir file ENOTDIR value");
  eq(h.sa_last_errno(), 20n, "chdir file errno ENOTDIR");
  eq(h.sa_fs_create_dir_mode(...put(api, ""), 0o755n), 1n, "mkdir empty refused");
  eq(h.sa_last_errno(), 2n, "mkdir empty ENOENT");
  eq(h.sa_std_fs_exists(...put(api, "")), 1n, "exists empty nonzero, no empty-named dir planted");
  eq(h.sa_std_fs_open_options(...put(api, ""), 0n, 0o644n, 0n, 16384n), 1n, "open-create empty refused");
  eq(h.sa_last_errno(), 2n, "open-create empty ENOENT");
  eq(h.sa_std_fs_remove(...put(api, "/dev/urandom")), 1n, "remove urandom refused");
  eq(h.sa_last_errno(), 22n, "remove urandom EINVAL not ENOENT");
  eq(h.sa_fs_remove_dir(...put(api, "/tmp")), 1n, "rmdir cwd refused");
  eq(h.sa_last_errno(), 22n, "rmdir cwd EINVAL");
  eq(h.sa_std_fs_exists(...put(api, "/tmp")), 0n, "cwd dir still exists after refused rmdir");
  eq(h.sa_env_set_current_dir(...put(api, "/")), 0n, "chdir root");
  eq(h.sa_fs_remove_dir(...put(api, "tmp/sub")), 0n, "rmdir relative nested");
}

// Signal face: real mask/pending/dispositions. sigprocmask
// writes the old mask and moves the real one, uncatchable and
// out-of-range signums refuse -EINVAL, alarm expiry lands in
// pending (held while blocked, released on unblock), and
// sigpending exists at all.
{
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { writeOut: () => {}, writeErr: () => {} });
  const dv = () => new DataView(api().instance.exports.memory.buffer);
  const oldMask = () => dv().getBigUint64(8192, true);
  const SIGTERM_BIT = 1n << 14n, SIGALRM_BIT = 1n << 13n; // bit signum-1
  dv().setBigUint64(8192, 12345n, true);
  eq(h.sa_sigprocmask(0, SIGTERM_BIT, 8192n), 0, "sigprocmask block status");
  eq(oldMask(), 0n, "sigprocmask old mask written (was empty)");
  eq(h.sa_sigprocmask(0, SIGALRM_BIT, 8192n), 0, "sigprocmask block second");
  eq(oldMask(), SIGTERM_BIT, "sigprocmask old mask is previous blocked set");
  eq(h.sa_sigprocmask(1, SIGTERM_BIT, 8192n), 0, "sigprocmask unblock");
  eq(oldMask(), SIGTERM_BIT | SIGALRM_BIT, "old mask before unblock");
  eq(h.sa_sigprocmask(2, 0n, 8192n), 0, "sigprocmask setmask empty");
  eq(oldMask(), SIGALRM_BIT, "old mask before setmask");
  eq(h.sa_sigprocmask(99, 0n, 8192n), -22, "sigprocmask bad how -EINVAL");
  eq(h.sa_last_errno(), 22n, "sigprocmask bad how errno mirror");
  eq(h.sa_sigprocmask(0, SIGTERM_BIT, 4194300n), -14, "sigprocmask old OOB -EFAULT");
  eq(h.sa_sigprocmask(2, 0n, 8192n), 0, "mask unchanged after EFAULT probe");
  eq(oldMask(), 0n, "EFAULT call did not move the mask");
  // SIGKILL/SIGSTOP bits drop silently, kernel-style.
  eq(h.sa_sigprocmask(0, (1n << 8n) | (1n << 18n) | SIGTERM_BIT, 8192n), 0, "block kill/stop/term");
  eq(h.sa_sigprocmask(2, 0n, 8192n), 0, "read back mask");
  eq(oldMask(), SIGTERM_BIT, "kill/stop bits dropped, term kept");

  // Dispositions: uncatchable and bogus signums refuse.
  eq(h.sa_signal_watch(9n), -22n, "watch SIGKILL -EINVAL");
  eq(h.sa_signal_watch(19n), -22n, "watch SIGSTOP -EINVAL");
  eq(h.sa_signal_watch(32n), -22n, "watch glibc 32 -EINVAL");
  eq(h.sa_signal_watch(999n), -22n, "watch 999 -EINVAL");
  eq(h.sa_signal_ignore(0n), -22n, "ignore 0 -EINVAL");
  eq(h.sa_signal_default(-1n), -22n, "default -1 -EINVAL");
  eq(h.sa_last_errno(), 22n, "disposition errno mirror");
  eq(h.sa_signal_watch(14n), 0n, "watch SIGALRM ok");
  eq(h.sa_alarm(-5n), -22n, "alarm negative -EINVAL");
  eq(h.sa_alarm(86400001n), -22n, "alarm past one-day cap -EINVAL");
  eq(h.sa_alarm(30n), 0n, "alarm arm 30ms");
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 70);
  eq(h.sa_signal_pending(), SIGALRM_BIT, "alarm expiry in pending");
  eq(h.sa_signal_pending(), 0n, "pending take-and-clear");
  // Blocked alarm waits in sigpending, releases after unblock.
  eq(h.sa_sigprocmask(0, SIGALRM_BIT, 8192n), 0, "block SIGALRM");
  eq(h.sa_alarm(20n), 0n, "alarm re-arm while blocked");
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 60);
  eq(h.sa_signal_pending(), 0n, "blocked alarm not delivered");
  eq(h.sa_sigpending(8192n), 0, "sigpending status");
  eq(oldMask(), SIGALRM_BIT, "sigpending shows blocked pending");
  eq(h.sa_sigpending(4194300n), -14, "sigpending out OOB -EFAULT");
  eq(h.sa_sigprocmask(1, SIGALRM_BIT, 8192n), 0, "unblock SIGALRM");
  eq(h.sa_signal_pending(), SIGALRM_BIT, "released after unblock");
  // Ignored alarm is discarded; cancel disarms.
  eq(h.sa_signal_ignore(14n), 0n, "ignore SIGALRM");
  eq(h.sa_alarm(20n), 0n, "alarm while ignored");
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 60);
  eq(h.sa_signal_pending(), 0n, "ignored alarm discarded");
  eq(h.sa_signal_watch(14n), 0n, "watch SIGALRM again");
  eq(h.sa_alarm(20n), 0n, "alarm arm then cancel");
  eq(h.sa_alarm(0n), 0n, "alarm cancel");
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 60);
  eq(h.sa_signal_pending(), 0n, "cancelled alarm never fires");
  // Default disposition: fired alarm throws loud at poll, never
  // silently dropped.
  eq(h.sa_signal_default(14n), 0n, "default SIGALRM");
  eq(h.sa_alarm(20n), 0n, "alarm under default");
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 60);
  throws(() => h.sa_signal_pending(), "default SIGALRM loud at poll");
  // OS forwarding on the Node face: a real SIGUSR1 lands in
  // pending while watched, and default restores the host.
  if (globalThis.process && process.kill) {
    eq(h.sa_signal_watch(10n), 0n, "watch SIGUSR1");
    process.kill(process.pid, "SIGUSR1");
    // Node delivers to listeners on an event-loop turn, not
    // synchronously inside kill().
    await new Promise((r) => setImmediate(r));
    eq(h.sa_signal_pending(), 1n << 9n, "OS SIGUSR1 forwarded to pending");
    eq(h.sa_signal_default(10n), 0n, "default SIGUSR1 restores host");
  }
}

// Stdio/modstate/time faces: bad ranges answer -1 with errno
// (never a bare RangeError), closed stdio stays closed, u64
// modstate slots canonicalize, CPU time is not wall time.
{
  const api = fakeApi();
  const out = [], err = [];
  const h = makeOcamlSaHost(api, { writeOut: (s) => out.push(s), writeErr: (s) => err.push(s) });
  eq(h.sa_fd_write(1n, 4194300n, 100n), -1n, "stdio write bad buf -1");
  eq(h.sa_last_errno(), 14n, "stdio write bad buf EFAULT");
  eq(h.sa_fd_write(1n, 1024n, -5n), -1n, "stdio write neg len -1");
  eq(h.sa_last_errno(), 22n, "stdio write neg len EINVAL");
  eq(h.sa_fd_write(2n, 4194300n, 100n), -1n, "stderr write bad buf -1");
  eq(h.sa_io_write_all(3n, 4194300n, 100n), -1, "io_write_all bad buf -1");
  eq(h.sa_last_errno(), 14n, "io_write_all bad buf EFAULT");
  eq(h.sa_io_write_all(3n, 1024n, -1n), -1, "io_write_all neg len -1");
  eq(h.sa_last_errno(), 22n, "io_write_all neg len EINVAL");
  eq(out.join("") + err.join(""), "", "bad stdio writes wrote nothing");
  eq(h.sa_fd_close(1n), 0n, "close stdout");
  eq(h.sa_fd_close(1n), -1n, "second close stdout EBADF");
  eq(h.sa_last_errno(), 9n, "second close errno");
  eq(h.sa_fd_write(1n, ...put(api, "hi")), -1n, "write closed stdout EBADF");
  eq(out.join(""), "", "closed stdout got nothing");
  eq(h.sa_fd_write(2n, ...put(api, "yo")), 2n, "stderr still open");

  eq(h.sa_modstate_get_u64(3405737795n), 0n, "modstate unset 0");
  eq(h.sa_modstate_set_u64(3405737795n, 12345n), 0, "modstate set status");
  eq(h.sa_modstate_get_u64(3405737795n), 12345n, "modstate read back");
  h.sa_modstate_set_u64(-1n, 777n);
  eq(h.sa_modstate_get_u64(18446744073709551615n), 777n, "modstate u64 key canonical");
  h.sa_modstate_set_u64(42n, 99);
  eq(typeof h.sa_modstate_get_u64(42n), "bigint", "modstate value always bigint");
  h.sa_modstate_set_u64(43n, -2n);
  eq(h.sa_modstate_get_u64(43n), -2n, "modstate value bits preserved");

  const i1 = h.sa_time_instant_ns(), u1 = h.sa_time_unix_ns();
  ok(i1 > 0n && h.sa_time_instant_ns() >= i1, "instant monotonic");
  ok(u1 > 0n && h.sa_time_unix_ns() >= u1, "unix non-decreasing");
  ok(Math.abs(Number(u1 / 1000000n) - Date.now()) < 5000, "unix near Date.now");
  // A sleep bills wall time, not CPU: cpu must advance far less
  // than the slept interval (the old face billed all of it).
  const c1 = h.sa_time_cpu_ns();
  h.sa_time_sleep_ns(150_000_000n);
  const cpuDelta = Number(h.sa_time_cpu_ns() - c1) / 1e6;
  ok(cpuDelta < 75, "cpu does not bill sleep, delta ms=" + cpuDelta);
}

// argv identity + process ids + mem family.
{
  throws(() => makeOcamlSaHost(fakeApi(), { argv: [] }), "argv empty refused");
  throws(() => makeOcamlSaHost(fakeApi(), { argv: [""] }), "argv0 empty refused");
  throws(() => makeOcamlSaHost(fakeApi(), { argv: ["oc\0oc"] }), "argv NUL refused");
  throws(() => makeOcamlSaHost(fakeApi(), { argv: ["ococ", "a\0b"] }), "argv arg NUL refused");

  const api = fakeApi();
  const callerArgv = ["ococ", "--help"];
  const h = makeOcamlSaHost(api, { argv: callerArgv, writeOut: () => {}, writeErr: () => {} });
  const cstr = (ptr) => {
    const b = new Uint8Array(api().instance.exports.memory.buffer);
    let e = Number(ptr); while (b[e]) e++;
    return dec.decode(b.subarray(Number(ptr), e));
  };
  eq(cstr(h.sys_argv(0n)), "ococ", "argv0 cstr");
  eq(desc(api, h.sa_env_current_exe()), "ococ", "exe equals argv0");
  callerArgv[0] = "mutated"; callerArgv.push("--extra");
  eq(h.sys_argc(), 2n, "caller argv mutation does not change argc");
  eq(cstr(h.sys_argv(0n)), "ococ", "caller argv mutation does not change argv0");
  eq(desc(api, h.sa_env_current_exe()), "ococ", "caller argv mutation does not change exe");
  eq(cstr(h.sys_argv(1n)), "--help", "argv1 cstr");

  // Node face: real identity, and stat ownership agrees.
  eq(h.sa_std_process_id(), BigInt(process.pid), "pid is real");
  eq(h.sa_std_process_parent_id(), BigInt(process.ppid), "ppid is real");
  eq(h.sa_std_process_user_id(), BigInt(process.getuid()), "uid is real");
  eq(h.sa_std_process_group_id(), BigInt(process.getgid()), "gid is real");
  eq(h.sa_stat(...put(api, "/tmp"), 8192n), 0, "stat /tmp for owner");
  const dv = new DataView(api().instance.exports.memory.buffer);
  eq(dv.getInt32(8192 + 28, true), process.getuid(), "stat uid matches getuid");
  eq(dv.getInt32(8192 + 32, true), process.getgid(), "stat gid matches getgid");

  // mem family: overlap both directions, c masked to a byte,
  // bad ranges refuse loud and write nothing.
  const m = new Uint8Array(api().instance.exports.memory.buffer);
  eq(h.memset(1024n, 0x141n, 4n), 1024n, "memset returns dst");
  eq([...m.subarray(1024, 1028)].join(","), "65,65,65,65", "memset c masked");
  m.set([1, 2, 3, 4, 5, 6, 7, 8], 2048);
  eq(h.memmove(2050n, 2048n, 6n), 2050n, "memmove returns dst");
  eq([...m.subarray(2048, 2056)].join(","), "1,2,1,2,3,4,5,6", "memmove overlap forward");
  m.set([1, 2, 3, 4, 5, 6, 7, 8], 2048);
  h.memmove(2048n, 2050n, 6n);
  eq([...m.subarray(2048, 2056)].join(","), "3,4,5,6,7,8,7,8", "memmove overlap backward");
  throws(() => h.memset(1024n, 65n, -1n), "memset negative len throws");
  throws(() => h.memmove(1024n, 2048n, -5n), "memmove negative len throws");
  throws(() => h.memcmp(1024n, 2048n, -1n), "memcmp negative len throws");
  eq(h.memset(4194304n, 65n, 0n), 4194304n, "memset zero len at end ok");
  ok(h.memcmp(2048n, 2050n, 2n) !== 0n, "memcmp differs nonzero");
  eq(h.memcmp(2048n, 2048n, 8n), 0n, "memcmp equal zero");
}

// Math family: all twenty declared exits present (the host
// used to carry nine; Float.tan/acos/log2/... then imported a
// name nobody provided), libm domain/signed-zero shapes exact.
{
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { writeOut: () => {}, writeErr: () => {} });
  for (const name of "sqrt exp log log10 log2 expm1 log1p cos sin tan acos asin atan cosh sinh tanh ceil floor atan2 hypot".split(" "))
    eq(typeof h["sa_math_" + name], "function", "sa_math_" + name + " present");
  eq(h.sa_math_tan(0), 0, "tan 0");
  eq(h.sa_math_log2(8), 3, "log2 8");
  eq(h.sa_math_log10(1000), 3, "log10 1000");
  eq(h.sa_math_atan(1), Math.PI / 4, "atan 1");
  eq(h.sa_math_acos(1), 0, "acos 1");
  eq(h.sa_math_asin(0), 0, "asin 0");
  ok(Number.isNaN(h.sa_math_acos(2)), "acos 2 NaN not trap");
  ok(Number.isNaN(h.sa_math_sqrt(-1)), "sqrt -1 NaN");
  ok(Number.isNaN(h.sa_math_log(-1)), "log -1 NaN");
  eq(h.sa_math_log(0), -Infinity, "log 0 -inf");
  eq(h.sa_math_exp(1000), Infinity, "exp overflow +inf");
  eq(h.sa_math_expm1(0), 0, "expm1 0");
  eq(h.sa_math_log1p(0), 0, "log1p 0");
  eq(h.sa_math_sinh(0), 0, "sinh 0");
  eq(h.sa_math_cosh(0), 1, "cosh 0");
  eq(h.sa_math_tanh(Infinity), 1, "tanh inf");
  ok(Object.is(h.sa_math_ceil(-0.5), -0), "ceil -0.5 is -0");
  ok(Object.is(h.sa_math_floor(0.5), 0), "floor 0.5 is +0");
  eq(h.sa_math_atan2(-0, -1), -Math.PI, "atan2 -0 -1 is -pi");
  eq(h.sa_math_hypot(Infinity, NaN), Infinity, "hypot inf nan is inf");
  eq(h.sa_math_hypot(3, 4), 5, "hypot 3 4");

  // MD5 padding boundaries (55/56/64/119/120) and empty input,
  // vectors from a reference implementation.
  const m = new Uint8Array(api().instance.exports.memory.buffer);
  const vectors = [[0, "d41d8cd98f00b204e9800998ecf8427e"],
    [55, "ef1772b6dff9a122358552954ad0df65"],
    [56, "3b0c8ac703f828b04c6c197006d17218"],
    [64, "014842d480b571495a4a0363793f7367"],
    [119, "8a7bd0732ed6a28ce75f6dabc90e1613"],
    [120, "5f61c0ccad4cac44c75ff505e1f1e537"],
    [1000, "cabe45dcc9ae5b66ba86600cca6b8ba8"]];
  for (const [len, want] of vectors) {
    m.fill(97, 1024, 1024 + len);
    eq(h.sa_md5(1024n, BigInt(len), 8192n), 0n, "md5 len " + len + " status");
    const hex = [...m.subarray(8192, 8208)]
      .map((b) => b.toString(16).padStart(2, "0")).join("");
    eq(hex, want, "md5 a*" + len + " vector");
  }
  throws(() => h.sa_md5(1024n, -1n, 8192n), "md5 negative len throws");
  throws(() => h.sa_crypto_random_bytes(1024n, -1n), "crypto negative len throws");
  eq(h.sa_crypto_random_bytes(1024n, 0n), 0n, "crypto zero len ok");
}

// Env descriptor + stdin faces: constructor refuses fabricated
// env values and names set/remove refuse, /proc/self/environ
// mirrors the env copy, descriptor header gap and argv C-string
// terminator are written not assumed, and stdin reads pre-fed
// bytes (remainder kept) then EOF instead of EBADF.
{
  throws(() => makeOcamlSaHost(fakeApi(), { env: { A: undefined } }), "env undefined value refused");
  throws(() => makeOcamlSaHost(fakeApi(), { env: { A: null } }), "env null value refused");
  throws(() => makeOcamlSaHost(fakeApi(), { env: { A: {} } }), "env object value refused");
  throws(() => makeOcamlSaHost(fakeApi(), { env: { A: 42 } }), "env number value refused");
  throws(() => makeOcamlSaHost(fakeApi(), { env: { "A=B": "x" } }), "env name with = refused");
  throws(() => makeOcamlSaHost(fakeApi(), { env: { "": "x" } }), "env empty name refused");
  throws(() => makeOcamlSaHost(fakeApi(), { env: { A: "a\0b" } }), "env NUL value refused");
  throws(() => makeOcamlSaHost(fakeApi(), { readStdin: 42 }), "readStdin not function refused");
  throws(() => makeOcamlSaHost(fakeApi(), { unreadStdin: 42 }), "unreadStdin not function refused");

  const api = fakeApi();
  const h = makeOcamlSaHost(api, { env: { HOME: "/home/ococ", EMPTY: "" }, writeOut: () => {}, writeErr: () => {} });
  eq(desc(api, h.sa_env_get(...put(api, "EMPTY"))), "", "env empty value is present, not missing");
  eq(h.sa_env_get(...put(api, "MISSING")), 0n, "env missing still 0");
  // environ mirrors env, including set/remove mutations.
  const readEnviron = () => {
    const st = h.sa_std_fs_open_options(...put(api, "/proc/self/environ"), 0n, 0n, 0n, 8192n);
    eq(st, 0n, "environ open");
    const fd = new DataView(api().instance.exports.memory.buffer).getBigInt64(8192, true) - 1000000n;
    const got = h.sa_fd_read(fd, 4096n, 1024n);
    h.sa_fd_close(fd);
    return dec.decode(new Uint8Array(api().instance.exports.memory.buffer).subarray(4096, 4096 + Number(got)));
  };
  eq(readEnviron(), "HOME=/home/ococ\0EMPTY=\0", "environ mirrors initial env");
  eq(h.sa_env_set_var(...put(api, "FOO", 2048), ...put(api, "bar", 3072)), 0n, "env set for environ");
  ok(readEnviron().includes("FOO=bar\0"), "environ sees set");
  eq(h.sa_env_remove_var(...put(api, "FOO")), 0n, "env remove for environ");
  ok(!readEnviron().includes("FOO"), "environ sees remove");
  eq(h.sa_env_set_var(...put(api, "BAD", 2048), ...put(api, "a\0b", 3072)), 22n, "env set NUL value EINVAL");
  eq(h.sa_env_get(...put(api, "BAD")), 0n, "env NUL value not stored");

  // Descriptor shape on dirty bump memory: header gap zero,
  // argv terminator zero, alignment 8.
  const api2 = fakeApi();
  new Uint8Array(api2().instance.exports.memory.buffer).fill(0xff, 65536, 131072);
  const h2 = makeOcamlSaHost(api2, { env: { X: "v" }, writeOut: () => {}, writeErr: () => {} });
  const dp = h2.sa_env_get(...put(api2, "X"));
  eq(Number(dp) % 8, 0, "descriptor 8-aligned");
  const m2 = new Uint8Array(api2().instance.exports.memory.buffer);
  eq([...m2.subarray(Number(dp) + 8, Number(dp) + 16)].join(","), "0,0,0,0,0,0,0,0", "descriptor header gap zeroed");
  const ap = h2.sys_argv(0n);
  eq(m2[Number(ap) + 4], 0, "argv0 terminator written on dirty memory");

  // Stdin: chunk larger than cap keeps remainder; drained queue
  // is EOF; no feeder is EOF; closed stdin EBADF; bad cap/buf
  // refuse without consuming.
  const api3 = fakeApi();
  let queue = [enc.encode("hello stdin")];
  const h3 = makeOcamlSaHost(api3, {
    writeOut: () => {}, writeErr: () => {},
    readStdin: () => queue.shift() ?? new Uint8Array(0),
  });
  const readIn = (cap) => {
    const got = h3.sa_fd_read(0n, 4096n, BigInt(cap));
    return got < 0n ? got : dec.decode(new Uint8Array(api3().instance.exports.memory.buffer).subarray(4096, 4096 + Number(got)));
  };
  eq(h3.sa_fd_read(0n, 4096n, -1n), -1n, "stdin negative cap");
  eq(h3.sa_last_errno(), 22n, "stdin negative cap EINVAL");
  eq(h3.sa_fd_read(0n, 4194300n, 100n), -1n, "stdin bad buf");
  eq(h3.sa_last_errno(), 14n, "stdin bad buf EFAULT");
  eq(readIn(5), "hello", "stdin first chunk part");
  eq(readIn(64), " stdin", "stdin remainder kept, not dropped");
  eq(readIn(64), "", "stdin drained EOF");
  eq(h3.sa_fd_close(0n), 0n, "close stdin");
  eq(h3.sa_fd_read(0n, 4096n, 64n), -1n, "read closed stdin EBADF");
  eq(h3.sa_last_errno(), 9n, "closed stdin errno");
  const api4 = fakeApi();
  const h4 = makeOcamlSaHost(api4, { writeOut: () => {}, writeErr: () => {} });
  eq(h4.sa_fd_read(0n, 4096n, 64n), 0n, "stdin no feeder EOF not EBADF");
  eq(h4.sa_fd_read(1n, 4096n, 64n), -1n, "read stdout EBADF");
  const h5 = makeOcamlSaHost(fakeApi(), { writeOut: () => {}, writeErr: () => {}, readStdin: () => "text" });
  throws(() => h5.sa_fd_read(0n, 4096n, 64n), "readStdin non-bytes loud");
}

// Open-options flags/custom + dir entries: create is the flag
// bit (not createMode), trunc/append/access-mode are real, EXCL
// and unknown/NONBLOCK bits refuse, and readdir serves a real
// snapshot instead of the ENOSYS stub (opfs-fs shape).
{
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { writeOut: () => {}, writeErr: () => {} });
  const dv = () => new DataView(api().instance.exports.memory.buffer);
  const open = (path, fl = 1n, mode = 0n, cu = 0n) => {
    const st = h.sa_std_fs_open_options(...put(api, path), fl, mode, cu, 8192n);
    return st === 0n ? dv().getBigInt64(8192, true) - 1000000n : null;
  };
  const readAll = (fd) => {
    const got = h.sa_fd_read(fd, 16384n, 64n);
    return got < 0n ? got
      : dec.decode(new Uint8Array(api().instance.exports.memory.buffer)
          .subarray(16384, 16384 + Number(got)));
  };
  ok(open("/tmp/a.txt", 6n, 0n) !== null, "create flag mode 0 creates");
  eq(open("/tmp/b.txt", 2n, 0o644n), null, "no create flag mode does not create");
  eq(h.sa_last_errno(), 2n, "no-create missing ENOENT");
  eq(h.sa_std_fs_exists(...put(api, "/tmp/b.txt")), 1n, "b.txt not planted");
  let fd = open("/tmp/c.txt", 7n, 0o644n);
  eq(h.sa_fd_write(fd, ...put(api, "hello", 2048)), 5n, "write c");
  h.sa_fd_close(fd);
  fd = open("/tmp/c.txt", 10n); h.sa_fd_close(fd); // write|trunc
  fd = open("/tmp/c.txt", 1n);
  eq(readAll(fd), "", "trunc emptied file");
  eq(h.sa_fd_write(fd, ...put(api, "Q", 2048)), -1n, "read-only fd write EBADF");
  eq(h.sa_last_errno(), 9n, "read-only write errno");
  h.sa_fd_close(fd);
  fd = open("/tmp/c.txt", 18n); // write|append on empty
  h.sa_fd_write(fd, ...put(api, "XYZ", 2048)); h.sa_fd_close(fd);
  fd = open("/tmp/c.txt", 18n);
  h.sa_fd_write(fd, ...put(api, "!", 2048)); h.sa_fd_close(fd);
  fd = open("/tmp/c.txt", 1n);
  eq(readAll(fd), "XYZ!", "append writes at end");
  h.sa_fd_close(fd);
  fd = open("/tmp/c.txt", 2n);
  eq(h.sa_fd_read(fd, 16384n, 64n), -1n, "write-only fd read EBADF");
  h.sa_fd_close(fd);
  eq(open("/tmp/c.txt", 6n, 0o644n, 128n), null, "EXCL existing refused");
  eq(h.sa_last_errno(), 17n, "EXCL EEXIST");
  eq(open("/tmp/c.txt", 32n), null, "unknown flag bit refused");
  eq(h.sa_last_errno(), 22n, "unknown flag EINVAL");
  eq(open("/tmp/c.txt", 1n, 0n, 2048n), null, "NONBLOCK refused");
  eq(h.sa_last_errno(), 22n, "NONBLOCK EINVAL");
  eq(open("/tmp", 2n), null, "dir write-open refused");
  eq(h.sa_last_errno(), 21n, "dir write EISDIR");
  eq(open("/tmp/c.txt", 1n, 0n, 65536n), null, "O_DIRECTORY on file");
  eq(h.sa_last_errno(), 20n, "O_DIRECTORY ENOTDIR");
  fd = open("/tmp/c.txt", 0n, 0n, 2097152n); // O_PATH
  ok(fd !== null, "O_PATH opens");
  eq(h.sa_fd_read(fd, 16384n, 64n), -1n, "O_PATH read EBADF");
  eq(h.sa_fd_write(fd, ...put(api, "Q", 2048)), -1n, "O_PATH write EBADF");
  h.sa_fd_close(fd);
  // Dir entries snapshot.
  eq(h.sa_std_fs_read_dir_entries(...put(api, "/tmp"), 100n, 8192n), 0n,
    "read_dir /tmp");
  const names = [];
  for (let i = 0; i < Number(h.sa_fs_dir_entries_len(1n)); i++) {
    eq(h.sa_fs_dir_entries_entry(1n, BigInt(i), 8192n, 8200n, 8208n), 0n,
      "dir entry " + i);
    const p = Number(dv().getBigInt64(8192, true));
    const l = Number(dv().getBigInt64(8200, true));
    names.push(dec.decode(new Uint8Array(api().instance.exports.memory.buffer)
      .subarray(p, p + l)) + ":" + dv().getBigInt64(8208, true));
  }
  ok(names.includes("a.txt:8") && names.includes("c.txt:8"),
    "dir entries list files kind8: " + names.join(","));
  eq(h.sa_fs_dir_entries_entry(1n, 99n, 8192n, 8200n, 8208n), 1n,
    "dir entry OOB refused");
  eq(h.sa_std_fs_read_dir_entries(...put(api, "/tmp/c.txt"), 100n, 8192n), 1n,
    "read_dir file refused");
  eq(h.sa_last_errno(), 20n, "read_dir file ENOTDIR");
  eq(h.sa_std_fs_read_dir_entries(...put(api, "/missing"), 100n, 8192n), 1n,
    "read_dir missing refused");
  eq(h.sa_last_errno(), 2n, "read_dir missing ENOENT");
  eq(h.sa_std_fs_read_dir_entries(...put(api, "/tmp"), -1n, 8192n), 1n,
    "read_dir negative cap refused");
  eq(h.sa_last_errno(), 22n, "read_dir negative cap EINVAL");
  eq(h.sa_std_fs_read_dir_entries(...put(api, "/dev"), 100n, 8192n), 0n,
    "read_dir /dev");
  eq(h.sa_fs_dir_entries_len(1n), 1n, "/dev one entry");
  eq(h.sa_fs_dir_entries_entry(1n, 0n, 8192n, 8200n, 8208n), 0n, "/dev entry");
  eq(dv().getBigInt64(8208, true), 2n, "urandom kind2");
}

// Canonicalize/access/chmod/fstat: real on this face now (was
// ENOSYS stubs while opfs-fs served them), modes stored.
{
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { writeOut: () => {}, writeErr: () => {} });
  const dv = () => new DataView(api().instance.exports.memory.buffer);
  const modeOf = (path) => {
    eq(h.sa_stat(...put(api, path), 16384n), 0, "stat " + path);
    return dv().getInt32(16384 + 24, true);
  };
  eq(h.sa_std_fs_canonicalize(...put(api, "/tmp/../tmp"), 8192n), 0n,
    "canonicalize collapses");
  eq(desc(api, dv().getBigInt64(8192, true)), "/tmp", "canonicalize desc");
  eq(h.sa_std_fs_canonicalize(...put(api, "/missing"), 8192n), 1n,
    "canonicalize missing refused");
  eq(h.sa_last_errno(), 2n, "canonicalize missing ENOENT");
  eq(h.sa_std_fs_canonicalize(...put(api, ""), 8192n), 1n,
    "canonicalize empty refused");
  eq(h.sa_std_fs_canonicalize(...put(api, "/tmp"), 4194300n), 1n,
    "canonicalize bad out refused");
  eq(h.sa_last_errno(), 14n, "canonicalize bad out EFAULT");
  eq(h.sa_std_fs_read_link(...put(api, "/tmp")), 1n, "read_link no symlinks");
  eq(h.sa_last_errno(), 22n, "read_link EINVAL");
  eq(h.sa_std_fs_read_link(...put(api, "/missing")), 1n, "read_link missing");
  eq(h.sa_last_errno(), 2n, "read_link missing ENOENT");
  // mkdir/open modes land in stat; chmod/fchmod move them;
  // access judges the stored owner bits.
  eq(h.sa_fs_create_dir_mode(...put(api, "/tmp/priv"), 0o700n), 0n, "mkdir 700");
  eq(modeOf("/tmp/priv"), 0o040700, "stat mkdir mode");
  eq(h.sa_chmod(...put(api, "/tmp/priv"), 0o500n), 0, "chmod dir 500");
  eq(modeOf("/tmp/priv"), 0o040500, "stat chmodded dir");
  eq(h.sa_access(...put(api, "/tmp/priv"), 2n), -13, "access W on 500");
  eq(h.sa_access(...put(api, "/tmp/priv"), 4n), 0, "access R on 500");
  eq(h.sa_access(...put(api, "/tmp/priv"), 99n), -22, "access junk mode");
  eq(h.sa_access(...put(api, "/missing"), 0n), -2, "access missing");
  eq(h.sa_chmod(...put(api, "/missing"), 0o644n), -2, "chmod missing");
  eq(h.sa_chmod(...put(api, "/dev/urandom"), 0o644n), -22, "chmod urandom");
  eq(h.sa_std_fs_open_options(...put(api, "/tmp/secret"), 7n, 0o600n, 0n, 8192n),
    0n, "open create 600");
  const fd = dv().getBigInt64(8192, true) - 1000000n;
  eq(modeOf("/tmp/secret"), 0o100600, "stat create mode");
  eq(h.sa_fstat(fd, 16384n), 0, "fstat file fd");
  eq(dv().getInt32(16384 + 24, true), 0o100600, "fstat mode");
  eq(h.sa_fchmod(fd, 0o400n), 0, "fchmod 400");
  eq(modeOf("/tmp/secret"), 0o100400, "stat after fchmod");
  eq(h.sa_access(...put(api, "/tmp/secret"), 2n), -13, "access W on 400");
  eq(h.sa_fstat(1n, 16384n), 0, "fstat stdout");
  eq(dv().getInt32(16384 + 24, true), 0o020666, "fstat stdout char dev");
  eq(h.sa_fstat(-1n, 16384n), -9, "fstat negative fd");
  eq(h.sa_fstat(99n, 16384n), -9, "fstat unknown fd");
  eq(h.sa_fchmod(99n, 0o644n), -9, "fchmod unknown fd");
  h.sa_fd_close(2n);
  eq(h.sa_fstat(2n, 16384n), -9, "fstat closed stdio");
  h.sa_fd_close(fd);
  eq(h.sa_fstat(fd, 16384n), -9, "fstat closed fd");
}

// Rename/set-times/truncate/sync: real on this face now (was
// ENOSYS stubs answering -1n while opfs-fs served them).
{
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { writeOut: () => {}, writeErr: () => {} });
  const dv = () => new DataView(api().instance.exports.memory.buffer);
  const openFd = (path, flags = 7n, mode = 0o644n) => {
    eq(h.sa_std_fs_open_options(...put(api, path), flags, mode, 0n, 8192n),
      0n, "open " + path);
    return dv().getBigInt64(8192, true) - 1000000n;
  };
  const readAll = (path) => {
    const fd = openFd(path, 1n);
    const got = h.sa_fd_read(fd, 24576n, 4096n);
    h.sa_fd_close(fd);
    return dec.decode(new Uint8Array(
      api().instance.exports.memory.buffer).subarray(24576, 24576 + Number(got)));
  };
  const mtimeOf = (path) => {
    eq(h.sa_stat(...put(api, path), 16384n), 0, "stat " + path);
    return dv().getBigInt64(16384 + 88, true);
  };
  const fd = openFd("/tmp/a.txt", 7n, 0o600n);
  eq(h.sa_fd_write(fd, ...put(api, "hello", 2048)), 5n, "write a.txt");
  // Rename moves bytes+mode; the still-open fd follows the new
  // path instead of recreating the old one on next write.
  eq(h.sa_fs_rename(...put(api, "/tmp/a.txt"), ...put(api, "/tmp/b.txt", 2048)),
    0n, "rename file");
  eq(h.sa_std_fs_exists(...put(api, "/tmp/a.txt")), 1n, "old path gone");
  eq(readAll("/tmp/b.txt"), "hello", "renamed bytes");
  eq(h.sa_stat(...put(api, "/tmp/b.txt"), 16384n), 0, "stat renamed");
  eq(dv().getInt32(16384 + 24, true), 0o100600, "renamed mode kept");
  eq(h.sa_fd_write(fd, ...put(api, "!", 2048)), 1n, "write via renamed fd");
  eq(readAll("/tmp/b.txt"), "hello!", "fd write landed at new path");
  eq(h.sa_std_fs_exists(...put(api, "/tmp/a.txt")), 1n, "old path not recreated");
  eq(h.sa_fs_rename(...put(api, "/tmp/b.txt"), ...put(api, "/tmp/b.txt", 2048)),
    0n, "self rename no-op");
  eq(readAll("/tmp/b.txt"), "hello!", "self rename kept bytes");
  eq(h.sa_fs_rename(...put(api, "/missing"), ...put(api, "/tmp/x", 2048)),
    1n, "rename missing refused");
  eq(h.sa_last_errno(), 2n, "rename missing ENOENT");
  eq(h.sa_fs_rename(...put(api, "/dev/urandom"), ...put(api, "/tmp/x", 2048)),
    1n, "rename urandom refused");
  eq(h.sa_last_errno(), 22n, "rename urandom EINVAL");
  eq(h.sa_fs_rename(...put(api, "/tmp/b.txt"), ...put(api, "/tmp", 2048)),
    1n, "rename file onto dir refused");
  eq(h.sa_last_errno(), 21n, "rename file onto dir EISDIR");
  eq(h.sa_fs_rename(...put(api, "/tmp/b.txt"), ...put(api, "/nope/x", 2048)),
    1n, "rename into missing parent refused");
  eq(h.sa_last_errno(), 2n, "rename missing parent ENOENT");
  eq(h.sa_fs_rename(...put(api, "/tmp/b.txt"), ...put(api, "", 2048)),
    1n, "rename to empty refused");
  eq(h.sa_std_fs_exists(...put(api, "")), 1n, "empty entry not planted");
  // Directory rename moves the subtree and the cwd inside it.
  eq(h.sa_fs_create_dir_mode(...put(api, "/tmp/d"), 0o755n), 0n, "mkdir d");
  const inner = openFd("/tmp/d/inner.txt");
  h.sa_fd_write(inner, ...put(api, "in", 2048)); h.sa_fd_close(inner);
  eq(h.sa_env_set_current_dir(...put(api, "/tmp/d")), 0n, "chdir d");
  eq(h.sa_fs_rename(...put(api, "/tmp/d"), ...put(api, "/tmp/e", 2048)),
    0n, "rename dir");
  eq(readAll("/tmp/e/inner.txt"), "in", "subtree moved");
  eq(desc(api, h.sa_env_current_dir()), "/tmp/e", "cwd followed rename");
  eq(h.sa_fs_rename(...put(api, "/tmp/e"), ...put(api, "/tmp/e/sub", 2048)),
    1n, "rename into own subtree refused");
  eq(h.sa_last_errno(), 22n, "rename subtree EINVAL");
  eq(h.sa_fs_rename(...put(api, "/"), ...put(api, "/tmp/root", 2048)),
    1n, "rename root refused");
  eq(h.sa_env_set_current_dir(...put(api, "/")), 0n, "chdir back");
  // Truncate shrinks and zero-extends; sync is a true no-op on
  // real files, EBADF/EINVAL elsewhere.
  eq(h.sa_fs_file_truncate(fd, 5n), 0n, "truncate shrink");
  eq(readAll("/tmp/b.txt"), "hello", "truncated bytes");
  eq(h.sa_fs_file_truncate(fd, 7n), 0n, "truncate extend");
  eq(readAll("/tmp/b.txt"), "hello\0\0", "truncate zero-extends");
  eq(h.sa_fs_file_truncate(fd, -1n), 1n, "truncate negative refused");
  eq(h.sa_last_errno(), 22n, "truncate negative EINVAL");
  eq(h.sa_fs_file_truncate(fd, 268435457n), 1n, "truncate over cap refused");
  eq(h.sa_last_errno(), 27n, "truncate over cap EFBIG");
  eq(h.sa_fs_file_truncate(99n, 0n), 1n, "truncate unknown fd refused");
  eq(h.sa_last_errno(), 9n, "truncate unknown fd EBADF");
  const ro = openFd("/tmp/b.txt", 1n);
  eq(h.sa_fs_file_truncate(ro, 0n), 1n, "truncate read-only refused");
  eq(h.sa_last_errno(), 9n, "truncate read-only EBADF");
  h.sa_fd_close(ro);
  eq(h.sa_fs_file_sync(fd), 0n, "sync file");
  eq(h.sa_fs_file_sync(1n), 1n, "sync stdio refused");
  eq(h.sa_last_errno(), 9n, "sync stdio EBADF");
  eq(h.sa_fs_file_sync(99n), 1n, "sync unknown fd refused");
  const urn = openFd("/dev/urandom", 1n);
  eq(h.sa_fs_file_sync(urn), 1n, "sync urandom refused");
  eq(h.sa_last_errno(), 22n, "sync urandom EINVAL");
  eq(h.sa_fs_file_truncate(urn, 0n), 1n, "truncate urandom refused");
  h.sa_fd_close(urn); h.sa_fd_close(fd);
  // set_times lands in stat; junk times and missing paths refuse.
  eq(h.sa_fs_set_times_ms(...put(api, "/tmp/b.txt"), 0n, 1234567000n),
    0n, "set_times file");
  eq(mtimeOf("/tmp/b.txt"), 1234567n, "stat mtime set");
  eq(h.sa_fs_set_times_ms(...put(api, "/tmp/e"), 0n, 2000000n),
    0n, "set_times dir");
  eq(mtimeOf("/tmp/e"), 2000n, "stat dir mtime set");
  eq(h.sa_fs_set_times_ms(...put(api, "/tmp/b.txt"), 0n, -1n),
    1n, "set_times negative refused");
  eq(h.sa_last_errno(), 22n, "set_times negative EINVAL");
  eq(h.sa_fs_set_times_ms(...put(api, "/missing"), 0n, 1000n),
    1n, "set_times missing refused");
  eq(h.sa_last_errno(), 2n, "set_times missing ENOENT");
  eq(h.sa_fs_set_times_ms(...put(api, "/dev/urandom"), 0n, 1000n),
    1n, "set_times urandom refused");
  eq(h.sa_last_errno(), 22n, "set_times urandom EINVAL");
  // No links on this face: loud ENOSYS in status shape.
  eq(h.sa_fs_symlink(...put(api, "/tmp/b.txt"), ...put(api, "/tmp/l", 2048)),
    1n, "symlink refused");
  eq(h.sa_last_errno(), 38n, "symlink ENOSYS");
  eq(h.sa_fs_hard_link(...put(api, "/tmp/b.txt"), ...put(api, "/tmp/hl", 2048)),
    1n, "hard_link refused");
  eq(h.sa_last_errno(), 38n, "hard_link ENOSYS");
  eq(h.sa_std_fs_exists(...put(api, "/tmp/l")), 1n, "no link planted");
}

// dup2/fcntl/pipe/dup_raw: real descriptions on this face too
// (were ENOSYS stubs while opfs-fs served them), negated-errno
// i32 shapes, cloexec per-fd, offset shared by every alias.
{
  const api = fakeApi();
  const out = [];
  let feed = enc.encode("in!");
  const h = makeOcamlSaHost(api, { writeOut: (s) => out.push(s),
    writeErr: () => {},
    readStdin: () => { const c = feed; feed = new Uint8Array(0); return c; } });
  const dv = () => new DataView(api().instance.exports.memory.buffer);
  const open = (path, flags, custom = 0n) => {
    const st = h.sa_std_fs_open_options(...put(api, path), flags, 0o644n, custom, 8192n);
    return st === 0n ? Number(dv().getBigInt64(8192, true) - 1000000n) : null;
  };
  const readStr = (fd, cap) => {
    const n = h.sa_fd_read(BigInt(fd), 4096n, BigInt(cap));
    return n < 0n ? null : dec.decode(new Uint8Array(
      api().instance.exports.memory.buffer).subarray(4096, 4096 + Number(n)));
  };
  const fd = open("/tmp/dup.txt", 7n);
  eq(h.sa_fd_write(BigInt(fd), ...put(api, "hello")), 5n, "dup seed write");
  eq(h.sa_std_fs_file_seek(BigInt(fd), 0n, 0n, 8200n), 0n, "dup seek0");
  eq(h.sa_std_fd_dup_raw(BigInt(fd), 8192n), 0n, "dup_raw status");
  const dup = Number(dv().getBigInt64(8192, true) - 1000000n);
  ok(dup !== fd, "dup_raw new fd");
  eq(readStr(fd, 2), "he", "read orig 2");
  eq(readStr(dup, 3), "llo", "dup shares offset");
  eq(h.sa_fd_close(BigInt(fd)), 0n, "close orig");
  eq(h.sa_std_fs_file_seek(BigInt(dup), 0n, 0n, 8200n), 0n, "dup seek after close");
  eq(readStr(dup, 5), "hello", "dup survives orig close");
  eq(h.sa_std_fd_dup_raw(9999n, 8192n), 1n, "dup_raw bad fd status");
  eq(h.sa_last_errno(), 9n, "dup_raw bad fd EBADF");
  eq(h.sa_std_fd_dup_raw(BigInt(dup), 4194300n), 1n, "dup_raw bad out status");
  eq(h.sa_last_errno(), 14n, "dup_raw bad out EFAULT");
  // dup2 shapes + cloexec discipline.
  eq(h.sa_dup2(-1, 40, 0), -9, "dup2 negative src -EBADF");
  eq(h.sa_dup2(1, -1, 0), -9, "dup2 negative dst -EBADF");
  eq(h.sa_dup2(1, 41, 999), -22, "dup2 junk flags -EINVAL");
  eq(h.sa_dup2(9999, 9999, 0), 9999, "dup2 self flagless bad fd ok");
  eq(h.sa_dup2(9999, 9999, 524288), -9, "dup2 self cloexec bad fd -EBADF");
  eq(h.sa_dup2(dup, 42, 0), 42, "dup2 flagless");
  eq(h.sa_fcntl(42, 1, 0n), 0, "dup2 flagless cloexec clear");
  eq(h.sa_dup2(42, 42, 524288), 42, "dup2 self cloexec");
  eq(h.sa_fcntl(42, 1, 0n), 1, "dup2 self cloexec set in place");
  eq(h.sa_fcntl(-1, 2, 0n), -9, "fcntl negative fd -EBADF");
  eq(h.sa_fcntl(42, 2, 7n), -22, "F_SETFD junk arg -EINVAL");
  eq(h.sa_fcntl(42, 999, 0n), -22, "fcntl unknown cmd -EINVAL loud");
  eq(h.sa_fcntl(42, 2, 0n), 0, "F_SETFD clear");
  eq(h.sa_fcntl(42, 1, 0n), 0, "F_GETFD reads back clear");
  const cfd = h.sa_fcntl(42, 1030, 50n);
  ok(cfd >= 50, "F_DUPFD_CLOEXEC at/after arg");
  eq(h.sa_fcntl(cfd, 1, 0n), 1, "F_DUPFD_CLOEXEC flag set");
  eq(h.sa_fcntl(42, 1030, -1n), -22, "F_DUPFD_CLOEXEC negative arg -EINVAL");
  // O_CLOEXEC at open is stored, plain open is clear.
  const cx = open("/tmp/dup.txt", 1n, 524288n);
  eq(h.sa_fcntl(cx, 1, 0n), 1, "open O_CLOEXEC stored");
  const pl = open("/tmp/dup.txt", 1n);
  eq(h.sa_fcntl(pl, 1, 0n), 0, "open plain cloexec clear");
  // dup2 file onto stdout: writes land in the file, not stdout.
  eq(h.sa_dup2(dup, 1, 0), 1, "dup2 file onto stdout");
  eq(h.sa_std_fs_file_seek(1n, 0n, 5n, 8200n), 0n, "seek dup2 stdout");
  eq(h.sa_fd_write(1n, ...put(api, "!", 2048)), 1n, "write fd1 after dup2");
  eq(out.join(""), "", "dup2 stdout nothing on real stdout");
  eq(h.sa_fd_close(1n), 0n, "close dup2 stdout");
  eq(readStr(pl, 6), "hello!", "dup2 write landed in file");
  // Stdio aliases: dup(1) writes out, dup(0) reads the feeder.
  eq(h.sa_std_fd_dup_raw(1n, 8192n), 0n, "dup stdout status");
  const outDup = Number(dv().getBigInt64(8192, true) - 1000000n);
  eq(h.sa_fd_write(BigInt(outDup), ...put(api, "via-dup", 2048)), 7n, "write dup stdout");
  eq(out.join(""), "via-dup", "dup stdout reached writeOut");
  eq(h.sa_std_fd_dup_raw(0n, 8192n), 0n, "dup stdin status");
  const inDup = Number(dv().getBigInt64(8192, true) - 1000000n);
  eq(readStr(inDup, 3), "in!", "dup stdin reads feeder");
  eq(h.sa_fstat(BigInt(outDup), 16384n), 0, "fstat dup stdout");
  eq(dv().getInt32(16384 + 24, true), 0o020666, "fstat dup stdout char dev");
  eq(h.sa_fchmod(BigInt(outDup), 0o600n), -22, "fchmod stdio -EINVAL");
  // Pipe: direction, EOF shape, flag discipline, fstat/seek/sync.
  eq(h.sa_pipe(8192n, 2048n), -22, "pipe NONBLOCK -EINVAL");
  eq(h.sa_pipe(8192n, 999n), -22, "pipe junk flags -EINVAL");
  eq(h.sa_pipe(4194300n, 0n), -14, "pipe bad out -EFAULT");
  eq(h.sa_pipe(8192n, 524288n), 0, "pipe cloexec");
  const rfd = dv().getInt32(8192, true), wfd = dv().getInt32(8196, true);
  ok(rfd !== wfd, "pipe ends distinct");
  eq(h.sa_fcntl(rfd, 1, 0n), 1, "pipe read cloexec");
  eq(h.sa_fcntl(wfd, 1, 0n), 1, "pipe write cloexec");
  eq(h.sa_fd_write(BigInt(wfd), ...put(api, "abc", 2048)), 3n, "pipe write");
  eq(h.sa_fstat(BigInt(rfd), 16384n), 0, "fstat pipe");
  eq(dv().getInt32(16384 + 24, true), 0o010644, "fstat pipe fifo mode");
  eq(dv().getBigInt64(16384 + 48, true), 3n, "fstat pipe buffered size");
  eq(readStr(rfd, 2), "ab", "pipe read 2");
  eq(readStr(rfd, 2), "c", "pipe read rest");
  eq(h.sa_fd_read(BigInt(rfd), 4096n, 2n), 0n, "pipe drained EOF 0");
  eq(h.sa_fd_write(BigInt(rfd), ...put(api, "x", 2048)), -1n, "write pipe read end EBADF");
  eq(h.sa_last_errno(), 9n, "write pipe read end errno");
  eq(h.sa_fd_read(BigInt(wfd), 4096n, 2n), -1n, "read pipe write end EBADF");
  eq(h.sa_std_fs_file_seek(BigInt(rfd), 0n, 0n, 8200n), 1n, "seek pipe refused");
  eq(h.sa_last_errno(), 29n, "seek pipe ESPIPE");
  eq(h.sa_fs_file_sync(BigInt(wfd)), 1n, "sync pipe refused");
  eq(h.sa_last_errno(), 22n, "sync pipe EINVAL");
  eq(h.sa_fchmod(BigInt(wfd), 0o600n), -22, "fchmod pipe -EINVAL");
  // Rename with a pipe fd open must not trip on pathless descs.
  eq(h.sa_fs_rename(...put(api, "/tmp/dup.txt"), ...put(api, "/tmp/dup2.txt", 2048)), 0n, "rename with pipe open");
  eq(h.sa_fd_write(BigInt(wfd), ...put(api, "z", 2048)), 1n, "pipe still works after rename");
  eq(readStr(rfd, 1), "z", "pipe read after rename");
}

// Terminal/session/kill: out slots really written, winsize
// status shape (8 pipe / 2 bad fd), ioctl negated errno,
// session state machine, kill self into the pending mask.
{
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { argv: ["ococ"], env: {},
    writeOut: () => {}, writeErr: () => {},
    terminal: true, winsize: () => ({ cols: 123, rows: 41 }) });
  const dv = () => new DataView(api().instance.exports.memory.buffer);
  dv().setBigInt64(2048, 99n, true);
  eq(h.sa_std_fd_is_terminal(1000001n, 2048n), 0n, "isatty stdout status");
  eq(dv().getBigInt64(2048, true), 1n, "isatty stdout flag written");
  dv().setBigInt64(2048, 99n, true);
  eq(h.sa_std_fd_is_terminal(1000099n, 2048n), 0n, "isatty bad fd status");
  eq(dv().getBigInt64(2048, true), 0n, "isatty bad fd flag 0 not stale");
  eq(h.sa_std_fd_is_terminal(1000001n, 4194300n), 1n, "isatty bad out refused");
  eq(h.sa_last_errno(), 14n, "isatty bad out EFAULT");
  eq(h.sa_term_winsize(1000001n, 2048n), 0n, "winsize stdout status");
  eq(dv().getUint16(2048, true), 41, "winsize rows");
  eq(dv().getUint16(2050, true), 123, "winsize cols");
  eq(h.sa_term_winsize(1000099n, 2048n), 2n, "winsize bad fd status 2");
  eq(h.sa_last_errno(), 9n, "winsize bad fd EBADF");
  // A file descriptor is not a terminal even when stdio is.
  eq(h.sa_std_fs_open_options(...put(api, "/tmp/t.txt"), 7n, 0o644n, 0n, 8192n), 0n, "open file for term checks");
  const ffd = Number(dv().getBigInt64(8192, true) - 1000000n);
  dv().setBigInt64(2048, 99n, true);
  eq(h.sa_std_fd_is_terminal(BigInt(ffd + 1000000), 2048n), 0n, "isatty file status");
  eq(dv().getBigInt64(2048, true), 0n, "isatty file flag 0");
  eq(h.sa_term_winsize(BigInt(ffd + 1000000), 2048n), 8n, "winsize file status 8");
  eq(h.sa_last_errno(), 25n, "winsize file ENOTTY");
  eq(h.sa_ioctl(1n, 21523n, 2048n), 0n, "ioctl TIOCGWINSZ stdout");
  eq(dv().getUint16(2048, true), 41, "ioctl winsize rows");
  eq(dv().getUint16(2050, true), 123, "ioctl winsize cols");
  eq(h.sa_ioctl(BigInt(ffd), 21523n, 2048n), -25n, "ioctl file -ENOTTY");
  eq(h.sa_ioctl(99n, 21523n, 2048n), -9n, "ioctl bad fd -EBADF");
  eq(h.sa_ioctl(1n, 9999n, 2048n), -22n, "ioctl unknown req on terminal -EINVAL");
  eq(h.sa_ioctl(1n, 21523n, 4194300n), -14n, "ioctl winsize bad arg -EFAULT");
  // No terminal declared: stdio answers pipe shape.
  const h2 = makeOcamlSaHost(fakeApi(), { argv: ["ococ"], env: {},
    writeOut: () => {}, writeErr: () => {} });
  eq(h2.sa_term_winsize(1000001n, 2048n), 8n, "winsize no-terminal status 8");
  eq(h2.sa_ioctl(1n, 21523n, 2048n), -25n, "ioctl no-terminal -ENOTTY");
  throws(() => makeOcamlSaHost(fakeApi(), { winsize: 80 }), "winsize not function");
  const hBad = makeOcamlSaHost(fakeApi(), { argv: ["ococ"], env: {},
    writeOut: () => {}, writeErr: () => {},
    terminal: true, winsize: () => ({ cols: 70000, rows: 24 }) });
  throws(() => hBad.sa_term_winsize(1000001n, 2048n), "winsize oversize refuses");
  // Session family.
  const pid = Number(h.sa_std_process_id());
  const pg0 = h.sa_unix_getpgid(0);
  ok(pg0 > 0, "getpgid self positive");
  eq(h.sa_unix_getpgid(pid), pg0, "getpgid own pid");
  eq(h.sa_unix_getpgid(999999), -3, "getpgid other -ESRCH");
  eq(h.sa_last_errno(), 3n, "getpgid other errno ESRCH");
  eq(h.sa_unix_getsid(999999), -3, "getsid other -ESRCH");
  eq(h.sa_unix_setpgid(999999, 0), -3, "setpgid other -ESRCH");
  eq(h.sa_unix_setpgid(0, 424242), -1, "setpgid foreign group -EPERM");
  eq(h.sa_unix_setsid(), pid, "setsid answers own pid");
  eq(h.sa_unix_getpgid(0), pid, "getpgid after setsid");
  eq(h.sa_unix_getsid(0), pid, "getsid after setsid");
  eq(h.sa_unix_setsid(), -1, "second setsid -EPERM leader");
  eq(h.sa_last_errno(), 1n, "second setsid errno EPERM");
  // Kill: existence, bad sig/pid, self into pending, ignored drop.
  eq(h.sa_unix_kill(pid, 0), 0, "kill self sig0");
  eq(h.sa_unix_kill(0, 0), 0, "kill own group sig0");
  eq(h.sa_unix_kill(999999, 0), -3, "kill other -ESRCH");
  eq(h.sa_unix_kill(pid, 65), -22, "kill bad sig -EINVAL");
  eq(h.sa_unix_kill(pid, -1), -22, "kill negative sig -EINVAL");
  eq(h.sa_signal_watch(10n), 0n, "watch SIGUSR1");
  eq(h.sa_unix_kill(pid, 10), 0, "kill self SIGUSR1");
  eq(h.sa_signal_pending(), 1n << 9n, "SIGUSR1 pending bit delivered");
  eq(h.sa_signal_ignore(12n), 0n, "ignore SIGUSR2");
  eq(h.sa_unix_kill(pid, 12), 0, "kill self ignored SIGUSR2");
  eq(h.sa_signal_pending(), 0n, "ignored signal dropped");
  throws(() => h.sa_unix_kill(pid, 9), "kill self SIGKILL loud");
}


// lockf / raw sessions / terminal restore: were ENOSYS stubs
// (lockf -1/38, raw_enter failed on a declared terminal with
// the session slot left 0, restore stored nothing).
{
  const api = fakeApi();
  const out = [];
  const h = makeOcamlSaHost(api, { terminal: true,
    writeOut: (s) => out.push(s), writeErr: () => {} });
  const dv = () => new DataView(api().instance.exports.memory.buffer);
  const open = (path, flags) => {
    const st = h.sa_std_fs_open_options(...put(api, path),
      BigInt(flags), 0o644n, 0n, 8192n);
    return st === 0n ? dv().getBigInt64(8192, true) - 1000000n : null;
  };
  const rw = open("/tmp/cred.json", 7); // read+write+create
  ok(rw !== null && rw > 2n, "lockf fixture open rw");
  eq(h.sa_unix_lockf(rw, 1, 0n), 0, "F_LOCK rw");
  eq(h.sa_unix_lockf(rw, 3, 0n), 0, "F_TEST own lock no conflict");
  eq(h.sa_unix_lockf(rw, 2, 0n), 0, "F_TLOCK relock self");
  eq(h.sa_unix_lockf(rw, 0, 0n), 0, "F_ULOCK");
  eq(h.sa_unix_lockf(rw, 4, 0n), 0, "F_RLOCK rw");
  eq(h.sa_unix_lockf(rw, 6, 0n), -22, "lockf bad cmd -EINVAL");
  eq(h.sa_last_errno(), 22n, "lockf bad cmd errno");
  eq(h.sa_unix_lockf(99n, 1, 0n), -9, "lockf bad fd -EBADF");
  eq(h.sa_unix_lockf(1n, 1, 0n), -22, "lockf stdio -EINVAL");
  const ro = open("/tmp/cred.json", 1);
  eq(h.sa_unix_lockf(ro, 1, 0n), -9, "F_LOCK read-only -EBADF");
  eq(h.sa_unix_lockf(ro, 5, 0n), 0, "F_TRLOCK read-only ok");
  // POSIX: closing any fd for the file releases its locks; the
  // observable here is F_ULOCK/lock still judged on live fds and
  // a fresh lock after close succeeding (no stale holder).
  eq(h.sa_fd_close(ro), 0n, "close ro releases locks");
  eq(h.sa_unix_lockf(rw, 1, 0n), 0, "F_LOCK after close-release");
  eq(h.sa_fs_rename(...put(api, "/tmp/cred.json", 1024),
    ...put(api, "/tmp/cred2.json", 2048)), 0n, "rename locked file");
  eq(h.sa_unix_lockf(rw, 0, 0n), 0, "F_ULOCK after rename");
  eq(h.sa_fd_close(rw), 0n, "close rw");

  // Raw sessions: nonzero session, leave forgets, unknown loud.
  dv().setBigInt64(4096, 0n, true);
  eq(h.sa_term_raw_enter(1000000n, 4096n), 0n, "raw_enter terminal");
  const sess = dv().getBigInt64(4096, true);
  ok(sess !== 0n, "raw session nonzero");
  eq(h.sa_term_raw_enter(1000099n, 4096n), 2n, "raw_enter bad handle 2");
  const f2 = open("/tmp/plain.txt", 7);
  eq(h.sa_term_raw_enter(f2 + 1000000n, 4096n), 8n,
    "raw_enter file 8 non-terminal");
  eq(h.sa_term_raw_enter(1000000n, 4194300n), 1n, "raw_enter bad out");
  eq(h.sa_last_errno(), 14n, "raw_enter bad out EFAULT");
  eq(h.sa_term_raw_leave(sess), 0n, "raw_leave live session");
  eq(h.sa_term_raw_leave(sess), 1n, "raw_leave twice loud");
  eq(h.sa_term_raw_leave(0n), 1n, "raw_leave session 0 loud");
  eq(h.sa_fd_close(f2), 0n, "close plain");

  // Restore: copied by length, active flag real, bad input loud
  // and changes nothing; SIGKILL-self writes it only while active.
  eq(h.sa_term_restore_install(...put(api, "RESTORE!")), 0,
    "restore install");
  eq(h.sa_term_restore_set_active(2n), -22, "restore active 2 -EINVAL");
  throws(() => h.sa_unix_kill(0, 9), "SIGKILL inactive loud");
  eq(out.join(""), "", "inactive restore not written");
  eq(h.sa_term_restore_set_active(1n), 0, "restore set active");
  throws(() => h.sa_unix_kill(0, 9), "SIGKILL active loud");
  eq(out.join(""), "RESTORE!", "active restore written on SIGKILL");
  eq(h.sa_term_restore_install(4194300n, 100n), -14,
    "restore install bad range -EFAULT");
  eq(h.sa_term_restore_install(1024n, -1n), -22,
    "restore install negative len -EINVAL");
  // No terminal declared: raw_enter refuses 8, never invents one.
  const h2 = makeOcamlSaHost(fakeApi(),
    { writeOut: () => {}, writeErr: () => {} });
  eq(h2.sa_term_raw_enter(1000000n, 4096n), 8n,
    "raw_enter no terminal declared 8");
}

// umask/itimer: the three exits were missing entirely (guest
// import = instantiation failure). umask answers the old mask
// and shapes mkdir/open-create modes; chmod ignores it.
// ITIMER_REAL shares the sa_alarm timer, periodic reloads,
// VIRTUAL/PROF refuse arming loudly.
{
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { writeOut: () => {}, writeErr: () => {} });
  const dv = () => new DataView(api().instance.exports.memory.buffer);
  const modeOf = (path) => {
    eq(h.sa_stat(...put(api, path), 16384n), 0, "stat " + path);
    return dv().getInt32(16384 + 24, true) & 0o7777;
  };
  const create = (path, mode) =>
    h.sa_std_fs_open_options(...put(api, path), 7n, BigInt(mode), 0n, 8192n);

  h.sa_umask(0o077);
  eq(h.sa_umask(0o077), 0o077, "umask answers previous mask");
  eq(h.sa_fs_create_dir_mode(...put(api, "/tmp/masked-dir"), 0o777n), 0n,
    "mkdir under umask 077");
  eq(modeOf("/tmp/masked-dir"), 0o700, "mkdir mode masked to 700");
  eq(create("/tmp/masked.txt", 0o666), 0n, "create under umask 077");
  eq(modeOf("/tmp/masked.txt"), 0o600, "create mode masked to 600");
  eq(create("/tmp/suid.txt", 0o4666), 0n, "create setuid under umask");
  eq(modeOf("/tmp/suid.txt"), 0o4600, "setuid bit survives umask");
  eq(h.sa_chmod(...put(api, "/tmp/masked.txt"), 0o666n), 0,
    "chmod under umask 077");
  eq(modeOf("/tmp/masked.txt"), 0o666, "chmod not masked");
  eq(h.sa_umask(0), 0o077, "umask back to 0 answers 077");
  eq(h.sa_fs_create_dir_mode(...put(api, "/tmp/open-dir"), 0o777n), 0n,
    "mkdir under umask 0");
  eq(modeOf("/tmp/open-dir"), 0o777, "mkdir mode unmasked at umask 0");
  eq(h.sa_umask(0o7777), 0, "umask wide mask answers old");
  eq(h.sa_umask(0o022), 0o777, "umask stored masked to 0777 bits");

  // itimer: dirty slots are overwritten, old pair is truthful.
  const iv = () => dv().getBigInt64(8192, true);
  const val = () => dv().getBigInt64(8200, true);
  const sleep = (ms) =>
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
  eq(h.sa_signal_watch(14n), 0n, "watch SIGALRM for itimer");
  dv().setBigInt64(8192, 99n, true); dv().setBigInt64(8200, 99n, true);
  eq(h.sa_getitimer(0n, 8192n, 8200n), 0n, "getitimer disarmed");
  eq(iv(), 0n, "getitimer interval 0 disarmed");
  eq(val(), 0n, "getitimer value 0 disarmed");
  eq(h.sa_setitimer(0n, 0n, 5000000000n, 8192n, 8200n), 0n,
    "setitimer arm 5s");
  eq(iv(), 0n, "setitimer old interval 0");
  eq(val(), 0n, "setitimer old value 0");
  eq(h.sa_getitimer(0n, 8192n, 8200n), 0n, "getitimer armed");
  ok(val() > 4000000000n && val() <= 5000000000n,
    "getitimer remaining in (4s,5s]");
  // sa_alarm is the same timer: cancelling it disarms the itimer.
  eq(h.sa_alarm(0n), 0n, "alarm cancel");
  eq(h.sa_getitimer(0n, 8192n, 8200n), 0n, "getitimer after alarm cancel");
  eq(val(), 0n, "alarm cancel disarmed itimer");
  eq(h.sa_alarm(5000n), 0n, "alarm arm 5s");
  eq(h.sa_setitimer(0n, 0n, 0n, 8192n, 8200n), 0n,
    "setitimer disarm over alarm");
  ok(val() > 4000000000n && val() <= 5000000000n,
    "setitimer old value sees alarm remaining");
  // Refusals change nothing.
  eq(h.sa_setitimer(0n, 0n, 5000000000n, 8192n, 8200n), 0n, "re-arm 5s");
  eq(h.sa_setitimer(0n, 0n, -1n, 8192n, 8200n), -22n,
    "setitimer negative -EINVAL");
  eq(h.sa_last_errno(), 22n, "setitimer negative errno");
  eq(h.sa_setitimer(3n, 0n, 1000n, 8192n, 8200n), -22n,
    "setitimer bad which -EINVAL");
  eq(h.sa_getitimer(3n, 8192n, 8200n), -22n, "getitimer bad which");
  eq(h.sa_setitimer(0n, 0n, 1000n, 4194300n, 8200n), -14n,
    "setitimer old OOB -EFAULT");
  eq(h.sa_last_errno(), 14n, "setitimer OOB errno");
  eq(h.sa_getitimer(0n, 8192n, 4194300n), -14n, "getitimer OOB -EFAULT");
  eq(h.sa_getitimer(0n, 8192n, 8200n), 0n, "timer survives refusals");
  ok(val() > 4000000000n, "refusals did not move the timer");
  eq(h.sa_setitimer(0n, 0n, 0n, 8192n, 8200n), 0n, "disarm before expiry");
  // VIRTUAL/PROF: arming loud ENOSYS, get/disarm truthful zero.
  eq(h.sa_setitimer(1n, 0n, 1000000n, 8192n, 8200n), -38n,
    "setitimer VIRTUAL arm -ENOSYS");
  eq(h.sa_last_errno(), 38n, "VIRTUAL errno ENOSYS");
  eq(h.sa_setitimer(2n, 0n, 1000000n, 8192n, 8200n), -38n,
    "setitimer PROF arm -ENOSYS");
  eq(h.sa_getitimer(1n, 8192n, 8200n), 0n, "getitimer VIRTUAL");
  eq(iv(), 0n, "VIRTUAL interval 0");
  eq(val(), 0n, "VIRTUAL value 0");
  eq(h.sa_setitimer(1n, 0n, 0n, 8192n, 8200n), 0n,
    "setitimer VIRTUAL disarm ok");
  // One-shot expiry lands in pending, then reads disarmed.
  eq(h.sa_setitimer(0n, 0n, 20000000n, 8192n, 8200n), 0n,
    "setitimer one-shot 20ms");
  sleep(80);
  eq(h.sa_signal_pending(), 1n << 13n, "itimer expiry in pending");
  eq(h.sa_getitimer(0n, 8192n, 8200n), 0n, "getitimer after expiry");
  eq(val(), 0n, "one-shot disarmed after expiry");
  // Periodic: coalesced pending, reloads, interval echoes.
  eq(h.sa_setitimer(0n, 30000000n, 30000000n, 8192n, 8200n), 0n,
    "setitimer periodic 30ms");
  sleep(110);
  eq(h.sa_signal_pending(), 1n << 13n, "periodic expiry coalesced");
  eq(h.sa_getitimer(0n, 8192n, 8200n), 0n, "getitimer periodic");
  eq(iv(), 30000000n, "periodic interval echoes");
  ok(val() > 0n && val() <= 30000000n, "periodic remaining within period");
  eq(h.sa_setitimer(0n, 0n, 0n, 8192n, 8200n), 0n, "periodic disarm");
  sleep(80);
  eq(h.sa_signal_pending(), 0n, "disarmed periodic never fires");
}


// epoll: select's route on this face. Compressed statuses
// (2 bad, 6 refused, 1 invalid), real fd handle, level-
// triggered readiness for stdin/pipe/stdio, HUP on writer
// close, timeout and signal folding.
{
  const api = fakeApi();
  let feed = enc.encode("in!");
  const h = makeOcamlSaHost(api, { argv: ["ococ"], env: {},
    writeOut: () => {}, writeErr: () => {},
    readStdin: () => { const o = feed; feed = new Uint8Array(0);
      return o; } });
  const dv = () => new DataView(api().instance.exports.memory.buffer);
  eq(h.sa_term_epoll_create(999n, 8192n), 1n, "epoll bad flags");
  eq(h.sa_last_errno(), 22n, "epoll bad flags EINVAL");
  eq(h.sa_term_epoll_create(524288n, 4194300n), 1n, "epoll bad out");
  eq(h.sa_last_errno(), 14n, "epoll bad out EFAULT");
  eq(h.sa_term_epoll_create(524288n, 8192n), 0n, "epoll create");
  const ep = dv().getBigInt64(8192, true);
  ok(ep > 1000000n, "epoll handle is fd+1000000");
  eq(h.sa_fcntl(Number(ep - 1000000n), 1, 0n), 1, "epoll cloexec");
  eq(h.sa_term_epoll_ctl(ep, 1n, 1000099n, 1n, 0n), 2n,
    "epoll ctl bad target 2");
  eq(h.sa_term_epoll_ctl(1000099n, 1n, 1000000n, 1n, 0n), 2n,
    "epoll ctl bad instance 2");
  eq(h.sa_term_epoll_ctl(ep, 9n, 1000000n, 1n, 0n), 1n,
    "epoll ctl bad op 1");
  // Regular file refused 6 (stock select counts it ready).
  eq(h.sa_std_fs_open_options(...put(api, "/tmp/ep.txt"), 2n | 4n,
    0o644n, 0n, 8200n), 0n, "epoll open file");
  const fileH = dv().getBigInt64(8200, true);
  eq(h.sa_term_epoll_ctl(ep, 1n, fileH, 1n, 0n), 6n,
    "epoll ctl regular file refused 6");
  // stdin IN + stdout OUT, data round-trips, masks exact.
  eq(h.sa_term_epoll_ctl(ep, 1n, 1000000n, 1n, 7n), 0n, "ctl stdin");
  eq(h.sa_term_epoll_ctl(ep, 1n, 1000000n, 1n, 7n), 1n, "ctl dup ADD");
  eq(h.sa_last_errno(), 17n, "ctl dup EEXIST");
  eq(h.sa_term_epoll_ctl(ep, 1n, 1000001n, 4n, 8n), 0n, "ctl stdout");
  eq(h.sa_term_epoll_wait(ep, 16384n, 4n, 0n, 8208n), 0n, "wait ready");
  eq(dv().getBigInt64(8208, true), 2n, "wait count 2");
  eq(dv().getInt32(16384, true), 1, "stdin mask IN");
  eq(dv().getBigInt64(16384 + 8, true), 7n, "stdin data");
  eq(dv().getInt32(16384 + 16, true), 4, "stdout mask OUT");
  eq(dv().getBigInt64(16384 + 24, true), 8n, "stdout data");
  // MOD to PRI only: stdin no longer matches, stdout remains.
  eq(h.sa_term_epoll_ctl(ep, 3n, 1000000n, 2n, 7n), 0n, "ctl MOD");
  eq(h.sa_term_epoll_wait(ep, 16384n, 4n, 0n, 8208n), 0n, "wait after MOD");
  eq(dv().getBigInt64(8208, true), 1n, "MOD count 1");
  eq(dv().getBigInt64(16384 + 8, true), 8n, "MOD survivor stdout");
  eq(h.sa_term_epoll_ctl(ep, 2n, 1000001n, 0n, 0n), 0n, "ctl DEL");
  eq(h.sa_term_epoll_ctl(ep, 2n, 1000001n, 0n, 0n), 1n, "ctl DEL again");
  // Pipe: empty read end waits out the timeout, data wakes it,
  // writer close reports HUP even with IN wanted only.
  eq(h.sa_pipe(8216n, 0n), 0, "epoll pipe");
  const rfd = dv().getInt32(8216, true), wfd = dv().getInt32(8220, true);
  eq(h.sa_term_epoll_ctl(ep, 1n, BigInt(rfd + 1000000), 1n, 9n), 0n,
    "ctl pipe read");
  const t0 = Date.now();
  eq(h.sa_term_epoll_wait(ep, 16384n, 4n, 60n, 8208n), 0n,
    "wait pipe timeout");
  eq(dv().getBigInt64(8208, true), 0n, "pipe timeout count 0");
  ok(Date.now() - t0 >= 50, "pipe wait really waited");
  eq(h.sa_fd_write(BigInt(wfd), ...put(api, "xy", 2048)), 2n,
    "pipe write for epoll");
  eq(h.sa_term_epoll_wait(ep, 16384n, 4n, 0n, 8208n), 0n, "wait pipe IN");
  eq(dv().getInt32(16384, true), 1, "pipe mask IN");
  eq(dv().getBigInt64(16384 + 8, true), 9n, "pipe data");
  eq(h.sa_fd_read(BigInt(rfd), 4096n, 2n), 2n, "drain pipe");
  eq(h.sa_fd_close(BigInt(wfd)), 0n, "close pipe writer");
  eq(h.sa_term_epoll_wait(ep, 16384n, 4n, 0n, 8208n), 0n, "wait HUP");
  eq(dv().getInt32(16384, true), 16, "pipe mask HUP after writer close");
  // Closed target under a live instance reports ERR.
  eq(h.sa_fd_close(BigInt(rfd)), 0n, "close pipe reader");
  eq(h.sa_term_epoll_wait(ep, 16384n, 4n, 0n, 8208n), 0n, "wait ERR");
  eq(dv().getInt32(16384, true), 8, "closed target mask ERR");
  // Wait validation + close discipline.
  eq(h.sa_term_epoll_wait(ep, 16384n, 0n, 0n, 8208n), 1n, "wait max 0");
  eq(h.sa_term_epoll_wait(ep, 16384n, 4n, -2n, 8208n), 1n,
    "wait timeout -2");
  eq(h.sa_term_epoll_wait(1000099n, 16384n, 4n, 0n, 8208n), 2n,
    "wait bad instance 2");
  eq(h.sa_term_epoll_close(ep), 0n, "epoll close");
  eq(h.sa_term_epoll_close(ep), 2n, "epoll reclose 2");
  eq(h.sa_term_epoll_wait(ep, 16384n, 4n, 0n, 8208n), 2n,
    "wait closed instance 2");
}
{
  // EOF stdin is readable (IN|HUP); a pending deliverable
  // signal folds a wait into zero events.
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { argv: ["ococ"], env: {},
    writeOut: () => {}, writeErr: () => {} });
  const dv = () => new DataView(api().instance.exports.memory.buffer);
  eq(h.sa_term_epoll_create(0n, 8192n), 0n, "epoll create eof host");
  const ep = dv().getBigInt64(8192, true);
  eq(h.sa_term_epoll_ctl(ep, 1n, 1000000n, 1n, 3n), 0n, "ctl eof stdin");
  eq(h.sa_term_epoll_wait(ep, 16384n, 4n, 0n, 8208n), 0n, "wait eof");
  eq(dv().getInt32(16384, true), 17, "eof stdin mask IN|HUP");
  eq(h.sa_term_epoll_ctl(ep, 2n, 1000000n, 0n, 0n), 0n, "del eof stdin");
  eq(h.sa_signal_watch(14n), 0n, "watch SIGALRM");
  eq(h.sa_alarm(30n), 0n, "arm alarm for epoll signal fold");
  const t0 = Date.now();
  eq(h.sa_term_epoll_wait(ep, 16384n, 4n, 5000n, 8208n), 0n,
    "wait signal fold");
  eq(dv().getBigInt64(8208, true), 0n, "signal fold count 0");
  ok(Date.now() - t0 < 2000, "signal fold did not wait out timeout");
  eq(h.sa_signal_pending(), 1n << 13n, "folded SIGALRM still pending");
}

// Stub-shape audit: every @extern declared in bin/main.ml must
// exist on the host (a missing import fails instantiation before
// any loud ENOSYS can run) with the declared return family --
// i32 exits answer -1 (number), i64 status exits -1n (bigint),
// both with errno ENOSYS, never fake success. These thirteen
// were absent entirely: crypto (WebCrypto is async-only),
// chown/chroot/mkfifo (no OPFS/in-memory meaning), pty read/write
// and process child/spawn-ext (handles never exist on this face).
{
  const api = fakeApi();
  const h = makeOcamlSaHost(api, { argv: ["ococ"], env: {},
    writeOut: () => {}, writeErr: () => {} });
  const i32Stubs = ["sa_aes_gcm_encrypt", "sa_aes_gcm_decrypt",
    "sa_ecdsa_p256_verify", "sa_ecdsa_p384_verify", "sa_x25519",
    "sa_fs_mkfifo"];
  const i64Stubs = ["sa_fs_chown", "sa_fs_chroot", "sa_fs_fchown",
    "sa_pty_read", "sa_pty_write", "sa_std_process_child_id",
    "sa_std_process_spawn_command_ext"];
  for (const name of i32Stubs) {
    eq(typeof h[name], "function", name + " present");
    eq(h[name](0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n), -1,
      name + " i32 -1");
    eq(h.sa_last_errno(), 38n, name + " ENOSYS");
  }
  for (const name of i64Stubs) {
    eq(typeof h[name], "function", name + " present");
    eq(h[name](0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n), -1n,
      name + " i64 -1n");
    eq(h.sa_last_errno(), 38n, name + " ENOSYS");
  }
}

// Declaration-coverage audit for the CI host alone (no browser
// overlay): every @extern declared in bin/main.ml must be present
// on this one table -- the server/CI instantiation imports exactly
// these names, and a missing one fails with LinkError before any
// loud ENOSYS stub can run, which is how thirteen declared exits
// stayed absent until the stub-shape audit above. The host must
// not carry dead names the frontend never declares, and each exit
// must answer in its declared return family (i32/f64 number,
// i64/u64 bigint) on a typed-zero call, or the guest traps on a
// type mismatch instead of reading an errno. sys_exit and
// sa_thr_exit are throwing exits by design, pinned as throws.
{
  const src = readFileSync(new URL("../../bin/main.ml",
    import.meta.url), "utf8");
  const decls = [];
  for (const m of src.matchAll(
      /^@extern\s+([A-Za-z_]\w*)\(([^)]*)\)\s*->\s*(\w+)/gm)) {
    const args = m[2].trim()
      ? m[2].split(",").map((a) => a.split(":").pop().trim())
      : [];
    decls.push([m[1], args, m[3]]);
  }
  ok(decls.length > 100, "decl audit parsed main.ml externs " +
    decls.length);
  const declared = new Set(decls.map(([name]) => name));
  eq(declared.size, decls.length, "decl audit no duplicate names");
  const h = makeOcamlSaHost(fakeApi(), { argv: ["ococ"], env: {},
    writeOut: () => {}, writeErr: () => {} });
  for (const [name] of decls)
    eq(typeof h[name], "function", "ci host covers declared " + name);
  for (const name of Object.keys(h))
    ok(declared.has(name), "ci host no undeclared " + name);
  const zero = (t) =>
    (t === "f64" || t === "i32" || t === "u32" || t === "u16")
      ? 0 : 0n;
  for (const [name, args, ret] of decls) {
    if (name === "sys_exit" || name === "sa_thr_exit") {
      throws(() => h[name](...args.map(zero)),
        "ci host throwing exit " + name);
      continue;
    }
    const r = h[name](...args.map(zero));
    eq(typeof r,
      (ret === "i32" || ret === "f64") ? "number" : "bigint",
      "ci host return family " + name + " " + ret);
  }
}


// Stub log is bounded: first call per name only (the stub
// comment's promise), so a polling guest cannot spew one
// formatted stderr line per call; rc/errno unchanged per call,
// and each stub name still gets its own first line.
{
  const err = [];
  const h = makeOcamlSaHost(fakeApi(), { writeOut: () => {}, writeErr: (s) => err.push(s) });
  eq(h.sa_pty_poll(1n), -1n, "stub poll first -1n");
  eq(h.sa_last_errno(), 38n, "stub poll ENOSYS");
  eq(h.sa_pty_poll(1n), -1n, "stub poll repeat -1n");
  h.sa_pty_poll(1n);
  eq(err.length, 1, "stub poll logs first call only");
  ok(err[0].includes("sa_pty_poll"), "stub poll line names the stub");
  h.sa_pty_resize(1n, 80n, 24n);
  h.sa_pty_resize(1n, 80n, 24n);
  eq(err.length, 2, "second stub name gets its own first line");
}


// Refuse-value format funnel (wasm-ci-refuse-value-format-
// funnel): the winsize refusal formatted the winsize() return
// with bare JSON.stringify and the stub first-call log the
// guest path likewise, so a BigInt/circular/throwing-toJSON
// cols escaped raw losing the host prefix, a Symbol cols was
// silently dropped, a huge value entered unbounded, and
// U+2028 entered raw forging a log line.
{
  const circ = {}; circ.self = circ;
  const grabWs = (ws) => {
    const h = makeOcamlSaHost(fakeApi(), { argv: ["ococ"], env: {},
      writeOut: () => {}, writeErr: () => {},
      terminal: true, winsize: () => ws });
    try { h.sa_term_winsize(1000001n, 2048n); } catch (e) { return e; }
    return null;
  };
  let e;
  e = grabWs({ cols: 10n, rows: 24 });
  ok(!!e && e.message.startsWith("host: winsize() returned") &&
    e.message.includes("10n"), "winsize BigInt cols prefixed+named");
  e = grabWs(circ);
  ok(!!e && e.message.startsWith("host: winsize() returned"),
    "winsize circular prefixed");
  e = grabWs({ cols: "x", rows: 24,
    toJSON() { throw new Error("toJSON boom"); } });
  ok(!!e && e.message.startsWith("host: winsize() returned"),
    "winsize throwing toJSON prefixed");
  e = grabWs({ cols: Symbol("s"), rows: 24 });
  ok(!!e && e.message.includes("symbol"), "winsize Symbol cols named");
  e = grabWs({ cols: "x".repeat(5000), rows: 24 });
  ok(!!e && e.message.length < 700, "winsize huge cols bounded");
  e = grabWs({ cols: "a\u2028[result] exit=0", rows: 24 });
  ok(!!e && !e.message.includes("\u2028") &&
    e.message.includes("\\u2028"), "winsize U+2028 escaped");
  e = grabWs({ cols: 0, rows: 24, extra: { deep: 10n } });
  ok(!!e && e.message.includes("10n"), "winsize nested BigInt named");
  const api = fakeApi();
  let err = "";
  const h = makeOcamlSaHost(api, { argv: ["ococ"], env: {},
    writeOut: () => {}, writeErr: (t) => { err += t; } });
  const path = "/tmp/a\u2028[result] exit=0 " + "x".repeat(3000);
  h.sa_fs_chown(...put(api, path));
  ok(err.length < 700 && !err.includes("\u2028"),
    "stub path log bounded, no raw U+2028");
}


// Diagnostic log surface: [fs] lines interpolated the guest
// path raw (forged log lines via NL/U+2028, raw ESC, a 200k
// path made a 200k log line), unknown opts/makeFs refusal
// names joined raw and unbounded (200 junk keys = 22k chars),
// a throwing log sink broke the guest call being logged, and
// a huge-BigInt range refusal printed every digit.
{
  const api = fakeApi(); const err = [];
  const h = makeOcamlSaHost(api, { writeOut: () => {},
    writeErr: (t) => err.push(t) });
  h.sa_std_fs_exists(...put(api, "/x\n[result] forged\u2028\x1b[31m"));
  const line = err.join("");
  ok(line.endsWith("\n") && !line.slice(0, -1).includes("\n")
    && !line.includes("\u2028") && !line.includes("\x1b"),
    "fs exists log single-line escaped");
  err.length = 0;
  h.sa_std_fs_exists(...put(api, "/" + "a".repeat(200000)));
  ok(err.join("").length < 700, "fs exists huge path log bounded");
  err.length = 0;
  h.sa_fs_create_dir_mode(...put(api, "/d\nforged", 2048), 0o755n);
  ok(!err.join("").slice(0, -1).includes("\n"),
    "fs mkdir log single-line");
  const grab = (fn) => { try { fn(); } catch (e) { return e; } return null; };
  let e = grab(() => makeOcamlSaHost(fakeApi(),
    { ["k".repeat(5000) + "\u2028forged"]: 1 }));
  ok(!!e && e.message.length < 800 && !e.message.includes("\u2028"),
    "unknown opts huge key bounded escaped");
  e = grab(() => makeOcamlSaHost(fakeApi(), { makeFs: () =>
    Object.fromEntries(Array.from({ length: 200 },
      (_, i) => ["bad" + i + "x".repeat(100), () => 0n])) }));
  ok(!!e && e.message.length < 2000
    && e.message.includes("and 192 more"),
    "makeFs unknown many bounded counted");
  e = grab(() => makeOcamlSaHost(fakeApi(), { makeFs: () =>
    ({ ["z".repeat(5000) + "\nforged"]: () => 0n }) }));
  ok(!!e && e.message.length < 1400 && !e.message.includes("\n"),
    "makeFs unknown huge key bounded single-line");
  e = grab(() => makeOcamlSaHost(fakeApi(), { makeFs: () =>
    ({ ["y".repeat(5000)]: 42 }) }));
  ok(!!e && e.message.length < 700,
    "makeFs not-function huge key bounded");
  e = grab(() => h.sa_std_fs_exists(2n ** 10000n, 1n));
  ok(!!e && e.message.length < 700, "range huge BigInt bounded");
  // A dead log sink must not break the guest call it logs;
  // guest stderr itself still goes through writeErr raw.
  const api2 = fakeApi();
  const h2 = makeOcamlSaHost(api2, { writeOut: () => {},
    writeErr: () => { throw new Error("log sink dead"); } });
  eq(h2.sa_std_fs_exists(...put(api2, "/nope")), 1n,
    "throwing log sink fs exists answers");
  eq(h2.sa_env_get(...put(api2, "HOME")), 0n,
    "throwing log sink cnt env get answers");
  eq(h2.sa_pty_close(0n), -1n, "throwing log sink stub answers");
  eq(h2._errno, 38, "throwing log sink stub errno ENOSYS");
  throws(() => h2.sa_io_write_all(3n, ...put(api2, "guest err")),
    "guest stderr write failure still surfaces");
}

// Count pinned: a deleted check must fail loudly, not shrink
// the n/n summary silently (red probe 2026-12-31: entry
// 85 -> 84 still exited 0; the browser tests pin counts
// via README, these three had no pin anywhere).
const EXPECTED_CHECKS = 1370;
if (n !== EXPECTED_CHECKS)
  throw new Error("check count " + n + " != EXPECTED_CHECKS "
    + EXPECTED_CHECKS);
console.log("host " + n + "/" + n + " ok");
