// CI/server host boundary (host.mjs): env/cwd are real, guest
// pointers are checked, unknown fds refuse instead of faking
// success on stdout. Fake api: 4MiB memory, heap bump at 64KiB.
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
  eq(h.mmap(0n, -1n, 0n, 0n, -1n, 0n), -1n, "mmap negative len");
  throws(() => h.mmap(4100000n, 100000n, 0n, 0n, -1n, 0n), "mmap fixed OOB");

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

console.log("host " + n + "/" + n + " ok");
