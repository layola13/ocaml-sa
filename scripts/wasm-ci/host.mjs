// Host shim for ocaml-sa runtime externs on sa-wasm glue.
// Browser-safe core (no node imports): stdout/stderr via callback,
// env/argv from supplied values, mmap = bump reserve in linear memory.
// A refused value as bounded diagnostic text. Never throws:
// bare JSON.stringify on a winsize() return carrying a BigInt,
// circular or throwing-toJSON cols (nested included) used to
// escape raw, losing the "host: winsize()" refusal it was
// formatting; a Symbol cols was silently dropped from the
// object, a huge cols string entered unbounded (5000 chars in,
// 5083-char message out), and U+0085/U+2028/U+2029 entered raw
// into the refusal and the stub first-call path log, forging a
// fresh log line for splitlines()-style consumers. The replacer
// names
// nested BigInt/Symbol/function values instead of throwing on
// the first and dropping the rest
// (wasm-ci-refuse-value-format-funnel, same caliber as
// wasm-browser/worker-run.mjs).
const MAX_DESCRIBE_CHARS = 500;
function describeValue(v) {
  try {
    if (typeof v === "bigint") {
      const t = v.toString() + "n";
      return t.length > MAX_DESCRIBE_CHARS
        ? t.slice(0, MAX_DESCRIBE_CHARS) +
          "...[truncated " + t.length + " chars]"
        : t;
    }
    const s = JSON.stringify(v, (_k, val) =>
      typeof val === "bigint" ? val.toString() + "n" :
      typeof val === "symbol" || typeof val === "function"
        ? typeof val : val);
    if (s !== undefined) {
      const t = s.replace(/[\u0085\u2028\u2029]/g,
        (c) => "\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"));
      return t.length > MAX_DESCRIBE_CHARS
        ? t.slice(0, MAX_DESCRIBE_CHARS) +
          "...[truncated " + t.length + " chars]"
        : t;
    }
  } catch { /* fall through to the type name */ }
  return typeof v;
}
// A refused-name list (makeFs unknown/not-function externs) as
// bounded diagnostic text: joining every key raw let 200 junk
// keys make a 22k-char refusal and one huge/newline key forge
// log lines inside it. First names named, the rest counted.
function describeNames(keys) {
  const shown = keys.slice(0, 8).map(describeValue).join(", ");
  return keys.length > 8
    ? shown + ", ... and " + (keys.length - 8) + " more" : shown;
}

export function makeOcamlSaHost(getApi, opts = {}) {
  if (typeof getApi !== "function") throw new TypeError("makeOcamlSaHost: getApi must be a function");
  if (!opts || typeof opts !== "object" || Array.isArray(opts)) throw new TypeError("makeOcamlSaHost: opts must be an object");
  // Exact opts (the browser host-glue face already is): an unknown
  // key is a typo (writeout/terminl/sleepms) that used to be
  // silently dropped while the host ran on defaults the caller
  // never asked for -- output to console, pipe shape instead of
  // terminal, Atomics.wait instead of the capped sleep.
  const OPT_FIELDS = ["argv", "env", "writeOut", "writeErr",
    "sleepMs", "makeFs", "readStdin", "unreadStdin", "winsize",
    "terminal"];
  for (const k of Object.keys(opts))
    if (!OPT_FIELDS.includes(k))
      throw new TypeError("makeOcamlSaHost: unknown opts " + describeValue(k) +
        " (known: " + OPT_FIELDS.join("/") + ")");
  if (opts.terminal !== undefined
      && typeof opts.terminal !== "boolean")
    throw new TypeError("makeOcamlSaHost: opts.terminal must be a boolean");
  // Copy argv like env: the caller's array staying live made a
  // later mutation change argc/exe while the cached argv0 C
  // string kept the old value, so Sys.argv[0] and
  // Sys.executable_name disagreed. Empty argv, empty argv[0]
  // and NUL-bearing entries refuse at construction (the browser
  // protocol face already requires the first two): an OS argv
  // never contains NUL, and sys_argv's C string would silently
  // truncate at it while the exe descriptor kept the whole
  // string. Inventing "ococ" for an empty argv[0] was the same
  // disagreement in the other direction.
  const argv = opts.argv === undefined ? ["ococ"] : opts.argv;
  if (!Array.isArray(argv) || argv.length === 0
      || argv.some((a) => typeof a !== "string" || a.includes("\0"))
      || argv[0].length === 0)
    throw new TypeError("makeOcamlSaHost: opts.argv must be a non-empty array of NUL-free strings with a non-empty argv[0]");
  const argvCopy = argv.slice();
  if (opts.env !== undefined && (!opts.env || typeof opts.env !== "object" || Array.isArray(opts.env))) throw new TypeError("makeOcamlSaHost: opts.env must be an object");
  // Copy env: set/remove mutate this host copy, never the caller's
  // object, and lookups below are own-property only (a guest asking
  // for "toString" must not find Object.prototype). Names and
  // values validate like sa_env_set_var does at runtime: the old
  // String() coercion fabricated "undefined"/"null"/"[object
  // Object]" values the caller never supplied, and a name with
  // "=" (or empty) was readable here while set/remove refused it.
  const env = Object.assign(Object.create(null), opts.env || {});
  for (const k of Object.keys(env)) {
    if (!k || k.includes("=") || k.includes("\0")
        || typeof env[k] !== "string" || env[k].includes("\0"))
      throw new TypeError("makeOcamlSaHost: opts.env must map non-empty NUL/=-free names to NUL-free strings");
  }
  // Only an omitted callback defaults: an explicit null/0 used to
  // fall through || to the console default silently, like the
  // other callbacks below already refuse.
  const writeOut = opts.writeOut === undefined
    ? ((s) => console.log(s)) : opts.writeOut;
  const writeErr = opts.writeErr === undefined
    ? ((s) => console.error(s)) : opts.writeErr;
  if (typeof writeOut !== "function" || typeof writeErr !== "function") throw new TypeError("makeOcamlSaHost: writeOut/writeErr must be functions");
  // Diagnostic log lines ([fs]/[cnt]/[stub]) are host
  // observability, not guest output: a throwing log sink used
  // to break the guest call being logged (fs exists and the
  // [cnt]-wrapped env get threw instead of answering). Guest
  // stderr itself still goes through writeErr raw below.
  const diag = (s) => { try { writeErr(s); } catch { /* sink dead: guest continues */ } };
  if (opts.sleepMs !== undefined && typeof opts.sleepMs !== "function") throw new TypeError("makeOcamlSaHost: opts.sleepMs must be a function");
  if (opts.makeFs !== undefined && typeof opts.makeFs !== "function") throw new TypeError("makeOcamlSaHost: opts.makeFs must be a function");
  if (opts.readStdin !== undefined && typeof opts.readStdin !== "function") throw new TypeError("makeOcamlSaHost: opts.readStdin must be a function");
  if (opts.unreadStdin !== undefined && typeof opts.unreadStdin !== "function") throw new TypeError("makeOcamlSaHost: opts.unreadStdin must be a function");
  if (opts.winsize !== undefined && typeof opts.winsize !== "function") throw new TypeError("makeOcamlSaHost: opts.winsize must be a function");
  let cwd = "/";
  const modstate = new Map();
  const stdioClosed = new Set();
  let stdinBuf = new Uint8Array(0); // pre-fed stdin remainder
  // Signal state (frontend defaults signals+sigmask exits on, so
  // the guest believes these): blocked mask, pending mask (bit
  // signum-1, the kernel sigset first word), watched/ignored
  // dispositions, and the alarm deadline. The old face answered 0
  // to everything -- sigprocmask never wrote the old mask, watch
  // on SIGKILL faked success, alarm armed nothing. Alarm expiry
  // materializes lazily at poll/sigpending because the guest runs
  // synchronously and a timer callback could not fire mid-run.
  let sigMask = 0n, sigPending = 0n, alarmDeadline = 0;
  let alarmIntervalNs = 0n; // ITIMER_REAL reload, 0 = one-shot
  const sigWatched = new Set(), sigIgnored = new Set();
  const SIG_UNCATCHABLE = new Set([9, 19, 32, 33]); // KILL/STOP + glibc 32/33
  const SIG_NAMES = { 1: "SIGHUP", 2: "SIGINT", 3: "SIGQUIT", 4: "SIGILL",
    5: "SIGTRAP", 6: "SIGABRT", 7: "SIGBUS", 8: "SIGFPE", 10: "SIGUSR1",
    11: "SIGSEGV", 12: "SIGUSR2", 13: "SIGPIPE", 14: "SIGALRM",
    15: "SIGTERM", 16: "SIGSTKFLT", 17: "SIGCHLD", 18: "SIGCONT",
    20: "SIGTSTP", 21: "SIGTTIN", 22: "SIGTTOU", 23: "SIGURG",
    24: "SIGXCPU", 25: "SIGXFSZ", 26: "SIGVTALRM", 27: "SIGPROF",
    28: "SIGWINCH", 29: "SIGIO", 30: "SIGPWR", 31: "SIGSYS" };
  const sigListeners = new Map();
  const sigBit = (sig) => 1n << BigInt(sig - 1);
  const raiseSignal = (sig) => {
    if (!sigIgnored.has(sig)) sigPending |= sigBit(sig);
  };
  // On the Node/server face a watched or ignored signal is really
  // delivered by the OS: forward it into the pending mask (watch)
  // or drop it (ignore, which also keeps the host alive, as a
  // real SIG_IGN does). In the browser there is no process and no
  // OS signal source; the disposition is recorded and simply
  // never fires, like a native process nobody signals.
  const sigForward = (sig, mode) => {
    const proc = globalThis.process;
    const name = SIG_NAMES[sig];
    const old = sigListeners.get(sig);
    if (old && proc && name) proc.removeListener(name, old);
    sigListeners.delete(sig);
    if (mode === "default" || !proc || !name) return true;
    const fn = mode === "watch" ? () => raiseSignal(sig) : () => {};
    try { proc.on(name, fn); } catch { return false; }
    sigListeners.set(sig, fn);
    return true;
  };
  // One timer, two exits: sa_alarm (ms, one-shot) and
  // sa_setitimer ITIMER_REAL (ns, optional reload) are the same
  // kernel timer, so they share this deadline/interval pair --
  // arming either replaces the other, cancelling either disarms
  // both. A periodic expiry coalesces missed periods into one
  // SIGALRM and reloads from the previous expiry, kernel-style.
  const alarmMaterialize = () => {
    if (!alarmDeadline || Date.now() < alarmDeadline) return;
    raiseSignal(14); // SIGALRM
    const stepMs = Number(alarmIntervalNs) / 1e6;
    if (stepMs > 0) {
      const missed = Math.floor((Date.now() - alarmDeadline) / stepMs) + 1;
      alarmDeadline += missed * stepMs;
    } else {
      alarmDeadline = 0;
      alarmIntervalNs = 0n;
    }
  };
  const sigValid = (sig) => Number.isSafeInteger(sig) && sig >= 1 && sig <= 64
    && !SIG_UNCATCHABLE.has(sig);
  const dec = new TextDecoder("utf-8");
  const enc = new TextEncoder();
  const mem = () => new Uint8Array(getApi().instance.exports.memory.buffer);
  // Guest pointers are untrusted: an out-of-range read must refuse
  // loudly, not silently truncate into a shorter string/buffer.
  const checkRange = (ptr, len, what) => {
    const p = Number(ptr), n = Number(len), size = mem().length;
    if (!Number.isSafeInteger(p) || !Number.isSafeInteger(n) || p < 0 || n < 0 || p > size || n > size - p)
      throw new RangeError("host " + what + ": range ptr=" + describeValue(ptr) + " len=" + describeValue(len) + " outside linear memory " + size);
    return [p, n];
  };
  const readBytes = (ptr, len) => { const [p, n] = checkRange(ptr, len, "read"); return mem().slice(p, p + n); };
  const readStr = (ptr, len) => dec.decode(readBytes(ptr, len));
  // Path discipline mirrors opfs-fs (the browser face of the same
  // contract): relative paths resolve against cwd, "."/".." and
  // duplicate/trailing slashes collapse. Raw-string keys made
  // chdir("sub") store a literal "sub" cwd and mkdir("rel") land
  // outside the cwd it was relative to. Empty/NUL-bearing paths
  // name nothing: "" is in no map, so every extern answers its
  // family's ENOENT shape instead of normalizing to the cwd.
  const normalizePath = (p) => {
    if (!p.startsWith("/")) p = cwd.replace(/\/$/, "") + "/" + p;
    const parts = [];
    for (const seg of p.split("/")) {
      if (seg === "" || seg === ".") continue;
      if (seg === "..") parts.pop(); else parts.push(seg);
    }
    return "/" + parts.join("/");
  };
  const pathOf = (ptr, len) => {
    const s = readStr(ptr, len);
    return s === "" || s.includes("\0") ? "" : normalizePath(s);
  };
  // Bump-reserve n bytes (align 4096 for GC mmap), zero-filled by
  // fresh/grown memory; explicitly zero reused ranges.
  const reserve = (n, align = 8) => {
    if (!Number.isSafeInteger(n) || n < 0) throw new RangeError("host reserve: bad size " + describeValue(n));
    if (!Number.isSafeInteger(align) || align < 1 || (align & (align - 1)) !== 0) throw new RangeError("host reserve: bad align " + describeValue(align));
    const heap = getApi().instance.exports.sa_heap_ptr;
    let ptr = Math.ceil(heap.value / align) * align;
    const end = ptr + n;
    if (!Number.isSafeInteger(end) || end > 0xffffffff) return 0;
    const have = getApi().instance.exports.memory.buffer.byteLength;
    if (end > have) {
      const pages = Math.ceil((end - have) / 65536);
      if (getApi().instance.exports.memory.grow(pages) === -1) return 0;
    }
    heap.value = (end + 7) & ~7;
    // No fill: bump region is never reused, grown memory is zero.
    // (GC reservations are hundreds of MiB of PROT_NONE space.)
    return ptr;
  };
  const allocDesc = (str) => { // {len@0, bytes@16}
    const b = enc.encode(str);
    const ptr = reserve(16 + b.length);
    if (!ptr) return 0n;
    const dv = new DataView(getApi().instance.exports.memory.buffer);
    dv.setBigInt64(ptr, BigInt(b.length), true);
    // Header gap +8..16 is part of the descriptor shape: zero it
    // explicitly instead of trusting bump memory to be fresh.
    dv.setBigInt64(ptr + 8, 0n, true);
    mem().set(b, ptr + 16);
    return BigInt(ptr);
  };
  const allocCStr = (str) => {
    const b = enc.encode(str);
    const ptr = reserve(b.length + 1);
    if (!ptr) return 0n; // never write the string at address 0
    mem().set(b, ptr);
    mem()[ptr + b.length] = 0; // terminator, not fresh-memory luck
    return BigInt(ptr);
  };
  const argvPtrs = [];
  const procId = (() => {
    const p = globalThis.process;
    const num = (v, dflt) =>
      Number.isSafeInteger(v) && v >= 0 ? v : dflt;
    if (!p) return { pid: 1, ppid: 0, uid: 1000, gid: 1000 };
    return {
      pid: num(p.pid, 1), ppid: num(p.ppid, 0),
      uid: num(typeof p.getuid === "function" ? p.getuid() : undefined, 1000),
      gid: num(typeof p.getgid === "function" ? p.getgid() : undefined, 1000),
    };
  })();
  const host = {
    // io handles: 1 stdout, 3 stderr (the only handle the
    // frontend emits, 83 call sites). Any other handle used to
    // fall through to stdout and report success; refuse EBADF
    // and write nothing instead.
    sa_io_write_all: (h, ptr, len) => {
      const handle = Number(h);
      if (handle !== 1 && handle !== 3) { host._errno = 9; return -1; }
      // Same discipline as fd_write: a bad guest range answers
      // -1 with errno, never a bare RangeError past the guest.
      const lenN = Number(len);
      if (!Number.isSafeInteger(lenN) || lenN < 0) { host._errno = 22; return -1; }
      if (!bufOk(ptr, lenN)) { host._errno = 14; return -1; }
      const s = readStr(ptr, len);
      if (handle === 3) writeErr(s); else writeOut(s);
      return 0;
    },
    sys_exit: (code) => { throw Object.assign(new Error("exit " + describeValue(code)), { exitCode: Number(code) }); },
    sa_env_get: (name, nlen) => {
      const k = readStr(name, nlen);
      return Object.hasOwn(env, k) ? allocDesc(env[k]) : 0n;
    },
    sa_env_current_exe: () => allocDesc(argvCopy[0]),
    sys_argc: () => BigInt(argvCopy.length),
    sys_argv: (i) => {
      const idx = Number(i);
      if (!Number.isSafeInteger(idx) || idx < 0 || idx >= argvCopy.length) return 0n;
      if (!argvPtrs[idx]) argvPtrs[idx] = allocCStr(argvCopy[idx]);
      return argvPtrs[idx];
    },
    // POSIX 6-arg mmap used by the GC heap: anonymous reserve.
    // Failure shape is the bare syscall's negative errno in the
    // register (frontend: p<0, e=-p, fatal with e), never -1: a
    // -1 answer made the guest report errno 1 for every failure.
    // host._errno mirrors it for sa_last_errno readers.
    mmap: (addr, len, prot, flags, fd, off) => {
      const fail = (e) => { host._errno = e; return BigInt(-e); };
      const n = Number(len), pr = Number(prot), fl = Number(flags);
      if (!Number.isSafeInteger(n) || n <= 0) return fail(22); // EINVAL: len 0 included
      if (!Number.isSafeInteger(pr) || pr < 0 || (pr & ~7) !== 0) return fail(22);
      if (!Number.isSafeInteger(fl) || fl < 0) return fail(22);
      // No file-backed mapping on this face: answering anonymous
      // zero pages for a file fd fakes success with wrong bytes.
      if ((fl & 0x20) === 0) return fail(38); // ENOSYS, not MAP_ANONYMOUS
      const a = Number(addr);
      if (!Number.isSafeInteger(a) || a < 0) return fail(22);
      if (a !== 0 && (fl & 0x10) !== 0) {
        // MAP_FIXED return of free pages: keep address, zero the
        // range (fresh anonymous pages semantics). Unaligned is
        // EINVAL, outside linear memory ENOMEM; neither may
        // throw bare into the guest past its errno fatal path.
        if ((a & 4095) !== 0) return fail(22);
        if (a > mem().length || n > mem().length - a) return fail(12);
        mem().fill(0, a, a + n);
        return addr;
      }
      // addr without MAP_FIXED is a hint the kernel may ignore;
      // zeroing that range in place would corrupt live guest data.
      const ptr = reserve(n, 4096);
      if (!ptr) return fail(12); // ENOMEM
      return BigInt(ptr);
    },
    // Same negative-errno shape. Protection itself is a no-op in
    // linear memory, but an unaligned/OOB/bad-prot call answering
    // 0 tells the GC a commit landed that never could have.
    mprotect: (addr, len, prot) => {
      const fail = (e) => { host._errno = e; return BigInt(-e); };
      const a = Number(addr), n = Number(len), pr = Number(prot);
      if (!Number.isSafeInteger(pr) || pr < 0 || (pr & ~7) !== 0) return fail(22);
      if (!Number.isSafeInteger(a) || a < 0 || (a & 4095) !== 0) return fail(22);
      if (!Number.isSafeInteger(n) || n < 0) return fail(22);
      if (a > mem().length || n > mem().length - a) return fail(12); // ENOMEM unmapped
      return 0n;
    },
    // Keys and values are u64: canonicalize to unsigned bits so
    // the signed i64 form the wasm boundary delivers (-1) and
    // the unsigned form (2^64-1) name the same slot, and always
    // answer a BigInt (a stored Number would fail the i64
    // return conversion at the boundary).
    sa_modstate_get_u64: (k) =>
      BigInt.asIntN(64, modstate.get(BigInt.asUintN(64, BigInt(k))) ?? 0n),
    sa_modstate_set_u64: (k, v) => {
      modstate.set(BigInt.asUintN(64, BigInt(k)),
        BigInt.asUintN(64, BigInt(v)));
      return 0;
    },
    memset: (d, c, n) => { const [p, len] = checkRange(d, n, "memset"); mem().fill(Number(c) & 0xff, p, p + len); return d; },
    memmove: (d, s, n) => { const [dp, len] = checkRange(d, n, "memmove dst"); const [sp] = checkRange(s, n, "memmove src"); mem().copyWithin(dp, sp, sp + len); return d; },
    memcmp: (a, b, n) => {
      const x = readBytes(a, n), y = readBytes(b, n);
      for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return BigInt(x[i] - y[i]);
      return 0n;
    },
    sa_time_instant_ns: () => BigInt(Math.round(performance.now() * 1e6)),
    // CPU time is not wall time: answering performance.now()
    // made a 200ms sleep bill 200ms of CPU to the guest's
    // Sys.time accounting. Node exposes real user+system CPU;
    // the browser face has no such counter and falls back to
    // the monotonic clock, which is at least not fabricated
    // per-call.
    sa_time_cpu_ns: () => {
      const cpu = globalThis.process?.cpuUsage;
      if (typeof cpu === "function") {
        const u = cpu.call(globalThis.process);
        return BigInt(u.user + u.system) * 1000n;
      }
      return BigInt(Math.round(performance.now() * 1e6));
    },
    // Epoch ns with sub-ms resolution: Date.now() alone pinned
    // every reading to a whole millisecond, so gettimeofday
    // differences under 1ms read as zero. timeOrigin+now is
    // the same epoch with microsecond digits.
    sa_time_unix_ns: () =>
      BigInt(Math.round((performance.timeOrigin + performance.now()) * 1e6)),
    // how: 0 block, 1 unblock, 2 setmask (kernel order, unix.ml).
    // Old mask is written through &old; failure is the negated
    // errno (frontend r<0 -> fail(-r); the stripped wasm shape is
    // r=-38, same convention). SIGKILL/SIGSTOP bits drop silently,
    // as the kernel drops them. Blocked pending bits stay pending:
    // sa_signal_pending below only releases unblocked ones.
    sa_sigprocmask: (how, set, oldPtr) => {
      const h = Number(how);
      if (h !== 0 && h !== 1 && h !== 2) { host._errno = 22; return -22; }
      let p;
      try { [p] = checkRange(oldPtr, 8, "sigprocmask old"); }
      catch { host._errno = 14; return -14; } // EFAULT, mask untouched
      const m = BigInt.asUintN(64, BigInt(set))
        & ~sigBit(9) & ~sigBit(19);
      new DataView(getApi().instance.exports.memory.buffer)
        .setBigUint64(p, sigMask, true);
      if (h === 0) sigMask |= m;
      else if (h === 1) sigMask &= ~m;
      else sigMask = m;
      return 0;
    },
    // Blocked-and-pending mask through &out, not cleared (kernel
    // sigpending). This exit was missing from the host entirely:
    // a guest importing it failed instantiation instead of
    // getting an answer.
    sa_sigpending: (outPtr) => {
      let p;
      try { [p] = checkRange(outPtr, 8, "sigpending out"); }
      catch { host._errno = 14; return -14; }
      alarmMaterialize();
      new DataView(getApi().instance.exports.memory.buffer)
        .setBigUint64(p, sigPending & sigMask, true);
      return 0;
    },
    // Take-and-clear the deliverable (unblocked) pending mask,
    // one xchg in the backend. A fired alarm under the default
    // disposition is process death natively; here it throws loud
    // at the poll safe point instead of being silently dropped
    // by the frontend's no-handler path.
    sa_signal_pending: () => {
      alarmMaterialize();
      const deliverable = sigPending & ~sigMask;
      sigPending &= sigMask;
      if ((deliverable & sigBit(14)) !== 0n
          && !sigWatched.has(14) && !sigIgnored.has(14))
        throw new Error("host: SIGALRM fired under default disposition (native would terminate)");
      return deliverable;
    },
    sa_last_errno: () => BigInt(host._errno || 0),
    sa_fd_write: (fd, buf, len) => {
      // Stdio face of the same discipline the file face already
      // had: bad len/buf answers -1 with errno (opfs-fs shape),
      // not a bare RangeError into the guest.
      const lenN = Number(len);
      if (!Number.isSafeInteger(lenN) || lenN < 0) { host._errno = 22; return -1n; }
      if (!bufOk(buf, lenN)) { host._errno = 14; return -1n; }
      const s = readStr(buf, len);
      if (Number(fd) === 2) writeErr(s); else writeOut(s);
      return BigInt(lenN);
    },
    sa_std_fs_file_seek: () => -1n,
  };

  // Real math + misc browser faces. All twenty sa_math_* exits
  // the frontend declares (scripts/math_contract_audit.py: no
  // capability gate, every host supplies all twenty
  // unconditionally) -- this host used to carry only nine, so a
  // guest calling Float.tan/acos/log2/... imported a name the
  // host never provided and instantiation failed outright.
  // JS Math.* matches the libm shape the contract pins: domain
  // errors answer NaN/-inf, signed zero survives (ceil(-0.5)
  // is -0, atan2(-0, -1) is -pi), hypot(inf, nan) is inf.
  Object.assign(host, {
    sa_math_acos: Math.acos, sa_math_asin: Math.asin,
    sa_math_atan: Math.atan, sa_math_atan2: Math.atan2,
    sa_math_ceil: Math.ceil, sa_math_cos: Math.cos,
    sa_math_cosh: Math.cosh, sa_math_exp: Math.exp,
    sa_math_expm1: Math.expm1, sa_math_floor: Math.floor,
    sa_math_hypot: Math.hypot, sa_math_log: Math.log,
    sa_math_log10: Math.log10, sa_math_log1p: Math.log1p,
    sa_math_log2: Math.log2, sa_math_sin: Math.sin,
    sa_math_sinh: Math.sinh, sa_math_sqrt: Math.sqrt,
    sa_math_tan: Math.tan, sa_math_tanh: Math.tanh,
    sa_crypto_random_bytes: (buf, len) => {
      const [p, n] = checkRange(buf, len, "crypto random");
      // getRandomValues refuses views over 65536 bytes; chunk it
      // instead of throwing into the guest on a large request.
      for (let off = 0; off < n; off += 65536)
        globalThis.crypto.getRandomValues(mem().subarray(p + off, p + Math.min(n, off + 65536)));
      return 0n;
    },
    sa_env_current_dir: () => allocDesc(cwd),
    // Real env mutation on the host copy. Invalid names (empty,
    // containing "=" or NUL) refuse with EINVAL status + errno,
    // never silent success.
    sa_env_set_var: (name, nlen, val, vlen) => {
      const k = readStr(name, nlen);
      if (!k || k.includes("=") || k.includes("\0")) { host._errno = 22; return 22n; }
      const v = readStr(val, vlen);
      if (v.includes("\0")) { host._errno = 22; return 22n; }
      env[k] = v; syncEnviron(); return 0n;
    },
    sa_env_remove_var: (name, nlen) => {
      const k = readStr(name, nlen);
      if (!k || k.includes("=") || k.includes("\0")) { host._errno = 22; return 22n; }
      delete env[k]; syncEnviron(); return 0n;
    },
    // Real cwd against the in-memory dir set (dirs is declared
    // below; this runs after construction). Missing dir answers
    // the errno value, same shape as opfs-fs chdir.
    sa_env_set_current_dir: (ptr, len) => {
      const p = pathOf(ptr, len);
      // A file (or urandom) is ENOTDIR, not ENOENT: conflating
      // them misleads guest retries (opfs-fs chdir, same shape).
      if (files.has(p) || p === "/dev/urandom") { host._errno = 20; return 20n; }
      if (!dirs.has(p)) { host._errno = 2; return 2n; }
      cwd = p; return 0n;
    },
    // Dispositions answer 0 or the negated errno: SIGKILL,
    // SIGSTOP and glibc's 32/33 are the kernel's -EINVAL, and so
    // is any signum outside 1..64. A failed OS forwarding on the
    // Node face also refuses instead of recording a watch that
    // could never fire.
    sa_signal_watch: (signum) => {
      const sig = Number(signum);
      if (!sigValid(sig)) { host._errno = 22; return -22n; }
      if (!sigForward(sig, "watch")) { host._errno = 22; return -22n; }
      sigIgnored.delete(sig); sigWatched.add(sig);
      return 0n;
    },
    sa_signal_ignore: (signum) => {
      const sig = Number(signum);
      if (!sigValid(sig)) { host._errno = 22; return -22n; }
      if (!sigForward(sig, "ignore")) { host._errno = 22; return -22n; }
      sigWatched.delete(sig); sigIgnored.add(sig);
      sigPending &= ~sigBit(sig); // ignoring discards pending, kernel-style
      return 0n;
    },
    sa_signal_default: (signum) => {
      const sig = Number(signum);
      if (!sigValid(sig)) { host._errno = 22; return -22n; }
      sigForward(sig, "default");
      sigWatched.delete(sig); sigIgnored.delete(sig);
      return 0n;
    },
    // Milliseconds, one-day cap, 0 cancels (bear's sa_alarm shape;
    // unix.ml tracks the previous timer itself). Past the cap or
    // negative refuses -EINVAL rather than arming a shorter timer
    // than asked. Expiry sets the SIGALRM pending bit at the next
    // poll (alarmMaterialize); blocked, it waits in sigpending.
    sa_alarm: (ms) => {
      const n = Number(ms);
      if (!Number.isSafeInteger(n) || n < 0 || n > 86400000) {
        host._errno = 22; return -22n;
      }
      alarmDeadline = n === 0 ? 0 : Date.now() + n;
      alarmIntervalNs = 0n; // alarm is the one-shot shape
      return 0n;
    },
    // Process identity: on the Node/server face these are the
    // real pid/ppid/uid/gid (a constant pid 1 made every
    // instance seed temp names and lock files identically, and
    // group 1 was neither the gid nor coherent with stat). The
    // browser face has no process: synthetic 1/0/1000/1000,
    // matching the opfs-fs owner bits. stat below answers the
    // same uid/gid so getuid and file ownership agree.
    sa_std_process_id: () => BigInt(procId.pid),
    sa_std_process_parent_id: () => BigInt(procId.ppid),
    sa_std_process_group_id: () => BigInt(procId.gid),
    sa_std_process_user_id: () => BigInt(procId.uid),
    // opts.sleepMs overrides the wait (browser: capped syncDelay
    // split, no SharedArrayBuffer). Default server wait is the
    // full request; the old silent 10s truncation is gone.
    sa_time_sleep_ns: (ns) => { const ms = Number(ns) / 1e6; if (!Number.isFinite(ms) || ms < 0) { host._errno = 22; return 22n; } if (ms > 0) { if (opts.sleepMs) opts.sleepMs(ms); else Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms); } return 0n; },
    // sa_std_fd_is_terminal/sa_term_winsize/sa_ioctl live with
    // the FS face below: they must resolve the descriptor
    // (stdio vs file vs closed) and honour opts.terminal/
    // opts.winsize, which this early face cannot see. The old
    // shapes here never wrote the out flag (a dirty slot read
    // back as the answer) and answered winsize -1 where the
    // frontend contract is a status code (8 pipe, 2 bad fd).
    sa_pty_winsize: () => { host._errno = 25; return -1n; },
  });

  // --- trace v2: in-memory FS + real MD5 (semantics per frontend
  // wrappers in ocaml-sa bin/main.ml: open status 0 + handle
  // fd+1000000, errno via sa_last_errno; stat 144B kernel struct,
  // 0 or -errno; md5 writes raw 16 bytes; exists 0=yes nonzero=no) ---
  // Intermediate dirs of the seeded files are real dirs too
  // (opfs-fs seeds them the same way): without them stat of
  // /proc/self answered ENOENT while /proc/self/environ existed.
  const dirs = new Set(["/", "/tmp", "/proc", "/etc", "/dev",
    "/proc/self", "/proc/sys", "/proc/sys/kernel"]);
  const files = new Map([
    ["/proc/self/environ", new Uint8Array(0)],
    ["/proc/sys/kernel/ostype", enc.encode("Linux\n")],
    ["/proc/sys/kernel/osrelease", enc.encode("6.0.0-wasm\n")],
    ["/etc/localtime", new Uint8Array(0)],
    ["/proc/meminfo", enc.encode("MemTotal:       1048576 kB\nMemAvailable:    524288 kB\n")],
  ]);
  // /proc/self/environ mirrors the env copy (KEY=VAL\0...): it
  // used to be seeded empty forever, so a guest reading environ
  // and a guest calling sa_env_get saw two different processes.
  const syncEnviron = () => {
    files.set("/proc/self/environ", enc.encode(
      Object.keys(env).map((k) => k + "=" + env[k] + "\0").join("")));
  };
  syncEnviron();
  const fds = new Map(); let nextFd = 10;
  // Per-descriptor close-on-exec and shared stdio descriptions
  // (opfs-fs same contract): dup aliases the same open
  // description -- offset included -- while cloexec is per-fd.
  // Stdio descriptions are shared objects too, so dup(1) really
  // aliases stdout instead of naming a file at path undefined.
  const cloexec = new Set();
  const stdioDesc = [0, 1, 2].map((n) => ({ stdio: n, pos: 0,
    readable: n === 0, writable: n !== 0 }));
  const MAX_FD = 1048576;
  let pipeSeq = 0;
  const allocFd = (entry) => {
    const fd = nextFd++; fds.set(fd, entry);
    cloexec.delete(fd); return fd;
  };
  // A dup2 target planted in the map wins over the stdio
  // default for that number; closed stdio resolves to nothing.
  const descFor = (fd) => {
    if (!Number.isSafeInteger(fd) || fd < 0 || fd > MAX_FD)
      return null;
    if (fds.has(fd)) return fds.get(fd);
    if (fd <= 2 && !stdioClosed.has(fd)) return stdioDesc[fd];
    return null;
  };
  // Permission bits are real state (opfs-fs stores them the same
  // way): mkdir/open createMode used to be dropped and stat
  // answered 755/644 forever, so chmod/access had nothing true
  // to judge. Defaults stay 755 dirs / 644 files.
  const dirModes = new Map(), fileModes = new Map();
  // mtimes are real state too (opfs-fs stores them the same
  // way): stat used to answer Date.now() for every path, so
  // utimes had nothing to set and every file always looked
  // just-modified. Absent entry = seeded/never-touched, stat
  // falls back to now for those.
  const dirMtimes = new Map(), fileMtimes = new Map();
  const permOf = (p) => dirs.has(p) ? (dirModes.get(p) ?? 0o755)
    : files.has(p) ? (fileModes.get(p) ?? 0o644) : 0o666;
  let dirSnapshot = []; // last read_dir_entries snapshot
  const setErr = (e) => { host._errno = e; };
  // Errno values match the opfs-fs table (the browser face of the
  // same contract); shapes stay as before: status ops answer 1n on
  // failure with errno set, fd ops -1n, stat -errno.
  const E = { ENOENT: 2, EACCES: 13, EBADF: 9, EFAULT: 14, EEXIST: 17,
    ENOTDIR: 20, EISDIR: 21, EINVAL: 22, EFBIG: 27, ESPIPE: 29,
    ENOSYS: 38, ENOTEMPTY: 39 };
  const parentOf = (path) => {
    const i = path.lastIndexOf("/");
    return i <= 0 ? "/" : path.slice(0, i);
  };
  // Parent must be a directory: a file parent is ENOTDIR, a
  // missing one ENOENT (opfs-fs parentErr, same reasoning).
  const parentErr = (path) => {
    // "" names nothing; its "parent" must not resolve to "/" and
    // let mkdir("")/open-create("") plant an empty-named entry.
    if (path === "") return E.ENOENT;
    const par = parentOf(path);
    if (dirs.has(par)) return 0;
    return files.has(par) || par === "/dev/urandom" ? E.ENOTDIR : E.ENOENT;
  };
  const bufOk = (ptr, len) => {
    try { checkRange(ptr, len, "buf"); return true; } catch { return false; }
  };
  const MD5 = (bytes) => {
    const S=[7,12,17,22,7,12,17,22,7,12,17,22,7,12,17,22,5,9,14,20,5,9,14,20,5,9,14,20,5,9,14,20,4,11,16,23,4,11,16,23,4,11,16,23,4,11,16,23,6,10,15,21,6,10,15,21,6,10,15,21,6,10,15,21];
    const K=[]; for(let i=0;i<64;i++) K[i]=Math.floor(Math.abs(Math.sin(i+1))*4294967296);
    const msg=Array.from(bytes); const bitLen=bytes.length*8;
    msg.push(0x80); while(msg.length%64!==56) msg.push(0);
    for(let i=0;i<8;i++) msg.push(Math.floor(bitLen/Math.pow(2,8*i))%256);
    let a0=0x67452301,b0=0xefcdab89,c0=0x98badcfe,d0=0x10325476;
    const rot=(x,c)=>(x<<c)|(x>>>(32-c));
    for(let off=0;off<msg.length;off+=64){
      const M=[]; for(let i=0;i<16;i++) M[i]=msg[off+4*i]|(msg[off+4*i+1]<<8)|(msg[off+4*i+2]<<16)|(msg[off+4*i+3]<<24);
      let A=a0,B=b0,C=c0,D=d0;
      for(let i=0;i<64;i++){
        let F,g;
        if(i<16){F=(B&C)|(~B&D);g=i;} else if(i<32){F=(D&B)|(~D&C);g=(5*i+1)%16;}
        else if(i<48){F=B^C^D;g=(3*i+5)%16;} else {F=C^(B|~D);g=(7*i)%16;}
        F=(F+A+K[i]+M[g])|0; A=D;D=C;C=B; B=(B+rot(F,S[i]))|0;
      }
      a0=(a0+A)|0;b0=(b0+B)|0;c0=(c0+C)|0;d0=(d0+D)|0;
    }
    const out=new Uint8Array(16);
    [a0,b0,c0,d0].forEach((v,i)=>{for(let j=0;j<4;j++)out[4*i+j]=(v>>(8*j))&255;});
    return out;
  };
  // Terminal/session/kill state. The guest process namespace
  // contains only itself: pgid/sid start inherited from the
  // parent (Node exposes no real pgid; starting as own leader
  // would make setsid EPERM forever and setpgid a no-op),
  // setsid/setpgid mutate that state kernel-style, and kill
  // can only reach itself -- other pids answer ESRCH rather
  // than signalling real host processes the guest never forked.
  let pgid = procId.ppid > 0 ? procId.ppid : procId.pid;
  let sid = pgid;
  // File-creation mask. sa_umask was missing from this host
  // entirely (not even a stub), so a guest calling Unix.umask
  // imported a name nobody supplied and instantiation failed;
  // mkdir/open create modes were stored unmasked besides. The
  // initial mask is the host process's own on the Node face
  // (inherited, like a forked child), 022 in the browser.
  let fileUmask = (() => {
    const proc = globalThis.process;
    const m = proc && typeof proc.umask === "function"
      ? proc.umask() : 0o022;
    return Number.isSafeInteger(m) ? m & 0o777 : 0o022;
  })();
  // Previous/current ITIMER_REAL as [intervalNs, remainingNs],
  // materializing an expiry first so a fired one-shot reads
  // 0/0 and a periodic timer reads time to its next period.
  const itimerSnapshot = () => {
    alarmMaterialize();
    if (!alarmDeadline) return [0n, 0n];
    const leftMs = Math.max(0, alarmDeadline - Date.now());
    return [alarmIntervalNs, BigInt(Math.round(leftMs * 1e6))];
  };
  // Raw-mode sessions, terminal-restore state and POSIX record
  // locks were ENOSYS stubs on this face: raw_enter failed even
  // on a declared terminal (session slot left 0, which unix.ml
  // reads as no session), restore install/set_active stored
  // nothing, and lockf answered -1/ENOSYS so the credential-file
  // lock ococ holds around OAuth refresh could never be taken
  // on the server face. Sessions are nonzero ids in a live set;
  // restore keeps the copied sequence (255-byte backend cap)
  // and the active flag; locks are per-path held by the one
  // guest process, released by closing any fd for the file
  // (kernel POSIX rule), migrated by rename.
  const rawSessions = new Set();
  let nextRawSession = 1;
  let restoreSeq = null, restoreActive = false;
  const fileLocks = new Map(); // path -> "read" | "write"
  const winsizeOf = () => {
    const ws = opts.winsize ? opts.winsize() : { cols: 80, rows: 24 };
    if (!ws || !Number.isSafeInteger(ws.cols)
        || !Number.isSafeInteger(ws.rows)
        || ws.cols < 1 || ws.cols > 65535
        || ws.rows < 1 || ws.rows > 65535)
      throw new Error("host: winsize() returned " + describeValue(ws)
        + "; refusing to wrap it into u16 fields");
    return ws;
  };
  const isTermDesc = (f) => !!opts.terminal && !!f && f.stdio !== undefined;
  Object.assign(host, {
    // Status + out flag, mirroring opfs-fs: the flag is always
    // written (the old face returned 0 and left whatever the
    // guest had in the slot), terminal only for stdio descs
    // when the caller declared a terminal.
    sa_std_fd_is_terminal: (handle, outFlag) => {
      if (!bufOk(outFlag, 8)) { setErr(E.EFAULT); return 1n; }
      const f = descFor(Number(handle) - 1000000);
      new DataView(getApi().instance.exports.memory.buffer)
        .setBigInt64(Number(outFlag), isTermDesc(f) ? 1n : 0n, true);
      return 0n;
    },
    // Status shape the frontend probed on the backend: 0 with
    // u16 rows/cols written, 8 for a non-terminal descriptor,
    // 2 for a bad one -- not -1 with a stale errno.
    sa_term_winsize: (handle, out) => {
      const f = descFor(Number(handle) - 1000000);
      if (!f) { setErr(E.EBADF); return 2n; }
      if (!isTermDesc(f)) { setErr(25); return 8n; } // ENOTTY
      if (!bufOk(out, 4)) { setErr(E.EFAULT); return 1n; }
      const ws = winsizeOf();
      const view = new DataView(getApi().instance.exports.memory.buffer);
      view.setUint16(Number(out), ws.rows, true);
      view.setUint16(Number(out) + 2, ws.cols, true);
      return 0n;
    },
    // Raw ioctl shape: result or negated errno. TIOCGWINSZ is
    // answered for a declared terminal; everything else is
    // -ENOTTY on a non-terminal (opfs-fs same) and -EINVAL for
    // an unknown request on a terminal -- termios state does
    // not exist here and is not fabricated.
    sa_ioctl: (fd, request, arg) => {
      const f = descFor(Number(fd));
      if (!f) { setErr(E.EBADF); return -9n; }
      const req = Number(request);
      if (req === 0x5413) { // TIOCGWINSZ
        if (!isTermDesc(f)) { setErr(25); return -25n; }
        if (!bufOk(arg, 8)) { setErr(E.EFAULT); return -14n; }
        const ws = winsizeOf();
        const view = new DataView(getApi().instance.exports.memory.buffer);
        view.setUint16(Number(arg), ws.rows, true);
        view.setUint16(Number(arg) + 2, ws.cols, true);
        view.setUint16(Number(arg) + 4, 0, true);
        view.setUint16(Number(arg) + 6, 0, true);
        return 0n;
      }
      if (!isTermDesc(f)) { setErr(25); return -25n; }
      setErr(E.EINVAL); return -22n;
    },
    // Raw mode is a session: status 0 with a NONZERO session in
    // the out slot (unix.ml treats session 0 as no session and
    // would never call raw_leave). Only a declared terminal's
    // stdio desc can enter; anything else is nonzero status
    // (8 non-terminal / 2 bad handle, the winsize contract) and
    // the slot is left alone. Leave forgets a live session;
    // an unknown session is nonzero status, not fake success.
    sa_term_raw_enter: (handle, outSession) => {
      const f = descFor(Number(handle) - 1000000);
      if (!f) { setErr(E.EBADF); return 2n; }
      if (!isTermDesc(f)) { setErr(25); return 8n; } // ENOTTY
      if (!bufOk(outSession, 8)) { setErr(E.EFAULT); return 1n; }
      const session = nextRawSession++;
      rawSessions.add(session);
      new DataView(getApi().instance.exports.memory.buffer)
        .setBigInt64(Number(outSession), BigInt(session), true);
      return 0n;
    },
    sa_term_raw_leave: (session) => {
      const n = Number(session);
      if (!rawSessions.delete(n)) { setErr(E.EINVAL); return 1n; }
      return 0n;
    },
    // Terminal restore: install copies the sequence by length
    // (255-byte cap, truncated like the backend), set_active
    // flips the flag. Statuses are ignored all the way up, but
    // the state is real: a bad range stores nothing and answers
    // -EFAULT, a non-0/1 active answers -EINVAL and changes
    // nothing. There is no fatal-signal handler to fire it from
    // here; kill-self SIGKILL writes it out first (below).
    sa_term_restore_install: (seq, seqLen) => {
      const len = Number(seqLen);
      if (!Number.isSafeInteger(len) || len < 0) {
        setErr(E.EINVAL); return -E.EINVAL;
      }
      if (!bufOk(seq, len)) { setErr(E.EFAULT); return -E.EFAULT; }
      restoreSeq = readBytes(seq, Math.min(len, 255));
      return 0;
    },
    sa_term_restore_set_active: (active) => {
      const a = Number(active);
      if (a !== 0 && a !== 1) { setErr(E.EINVAL); return -E.EINVAL; }
      restoreActive = a === 1;
      return 0;
    },
    // POSIX record locks, negated-errno i32, cmd in unix.ml's
    // lock_command order (0 ULOCK, 1 LOCK, 2 TLOCK, 3 TEST,
    // 4 RLOCK, 5 TRLOCK). The guest is the only process on this
    // filesystem, so its own locks never conflict with itself:
    // F_TEST always answers unlocked once the fd is judged, and
    // blocking F_LOCK never waits. Access mode is judged like
    // the kernel: write locks need a writable description, read
    // locks a readable one (EBADF otherwise). Only regular
    // files lock; stdio/pipe/dir/urandom answer EINVAL.
    sa_unix_lockf: (fd, cmd, len) => {
      const f = descFor(Number(fd));
      const fail = (e) => { setErr(e); return -e; };
      if (!f || f.pathOnly) return fail(E.EBADF);
      const c = Number(cmd), n = Number(len);
      if (!Number.isSafeInteger(c) || c < 0 || c > 5
          || !Number.isSafeInteger(n)) return fail(E.EINVAL);
      if (f.stdio !== undefined || f.pipe || f.dir
          || f.path === "/dev/urandom" || !files.has(f.path))
        return fail(E.EINVAL);
      if (c === 0) { fileLocks.delete(f.path); return 0; }
      if (c === 3) return 0; // F_TEST: no other holder exists
      const write = c === 1 || c === 2;
      if (write && !f.writable) return fail(E.EBADF);
      if (!write && !f.readable) return fail(E.EBADF);
      fileLocks.set(f.path, write ? "write" : "read");
      return 0;
    },
    // umask answers the previous mask (i32 value, not a status)
    // and stores the new one masked to the permission bits,
    // kernel-style; mkdir/open-create below consume it, chmod
    // does not. Setuid/setgid bits in a creation mode survive:
    // the mask only ever clears 0777 bits.
    sa_umask: (mask) => {
      const old = fileUmask;
      fileUmask = Number(mask) & 0o777;
      return old;
    },
    // Interval timers, negated-errno i64 (unix.ml fail(-r)),
    // nanoseconds in and out, previous pair through the out
    // slots. These exits were missing entirely: with the itimer
    // capability compiled in, instantiation failed on the import
    // instead of Unix.setitimer working. ITIMER_REAL is the
    // shared alarm timer above. VIRTUAL/PROF have no CPU-timer
    // source on this face: they stay permanently disarmed, so
    // get/disarm truthfully answer 0/0 and arming refuses
    // -ENOSYS loudly rather than faking a timer that never
    // fires. A bad out slot is -EFAULT and changes nothing; a
    // negative time is -EINVAL likewise.
    sa_setitimer: (which, intervalNs, valueNs, oldInterval, oldValue) => {
      const w = Number(which);
      if (w !== 0 && w !== 1 && w !== 2) {
        setErr(E.EINVAL); return -22n;
      }
      let iv, v;
      try { iv = BigInt(intervalNs); v = BigInt(valueNs); }
      catch { setErr(E.EINVAL); return -22n; }
      if (iv < 0n || v < 0n) { setErr(E.EINVAL); return -22n; }
      if (!bufOk(oldInterval, 8) || !bufOk(oldValue, 8)) {
        setErr(E.EFAULT); return -14n;
      }
      const view = new DataView(getApi().instance.exports.memory.buffer);
      if (w !== 0) {
        view.setBigInt64(Number(oldInterval), 0n, true);
        view.setBigInt64(Number(oldValue), 0n, true);
        if (v === 0n) return 0n; // disarming a disarmed timer
        setErr(E.ENOSYS); return -38n;
      }
      const [oldIv, oldV] = itimerSnapshot();
      view.setBigInt64(Number(oldInterval), oldIv, true);
      view.setBigInt64(Number(oldValue), oldV, true);
      if (v === 0n) {
        alarmDeadline = 0;
        alarmIntervalNs = 0n;
      } else {
        alarmIntervalNs = iv;
        alarmDeadline = Date.now() + Number(v) / 1e6;
      }
      return 0n;
    },
    sa_getitimer: (which, intervalOut, valueOut) => {
      const w = Number(which);
      if (w !== 0 && w !== 1 && w !== 2) {
        setErr(E.EINVAL); return -22n;
      }
      if (!bufOk(intervalOut, 8) || !bufOk(valueOut, 8)) {
        setErr(E.EFAULT); return -14n;
      }
      const [iv, v] = w === 0 ? itimerSnapshot() : [0n, 0n];
      const view = new DataView(getApi().instance.exports.memory.buffer);
      view.setBigInt64(Number(intervalOut), iv, true);
      view.setBigInt64(Number(valueOut), v, true);
      return 0n;
    },
    // Session family, negated-errno i32 (unix.ml fail(-r);
    // setsid answers the new sid). Only the guest itself
    // exists to query or move.
    sa_unix_getpgid: (pid) => {
      const p = Number(pid);
      if (p === 0 || p === procId.pid) return pgid;
      setErr(3); return -3; // ESRCH
    },
    sa_unix_getsid: (pid) => {
      const p = Number(pid);
      if (p === 0 || p === procId.pid) return sid;
      setErr(3); return -3;
    },
    sa_unix_setsid: () => {
      // A process group leader cannot setsid (kernel EPERM);
      // the guest starts as leader of its own group here.
      if (pgid === procId.pid && sid === procId.pid) {
        setErr(1); return -1; // EPERM
      }
      sid = procId.pid; pgid = procId.pid;
      return sid;
    },
    sa_unix_setpgid: (pid, group) => {
      const p = Number(pid), g = Number(group);
      if (p !== 0 && p !== procId.pid) { setErr(3); return -3; }
      const target = g === 0 ? procId.pid : g;
      // Joining a group that does not exist in this namespace
      // is EPERM, as is moving across sessions; the only real
      // groups are its own pid and its current group.
      if (target !== procId.pid && target !== pgid) {
        setErr(1); return -1;
      }
      pgid = target;
      return 0;
    },
    // kill reaches only the guest itself (pid 0 = own group,
    // -1 = broadcast within the namespace, -pgid = own
    // group). sig 0 is the existence check; a real signal
    // lands in the same pending mask alarm/watch feed, so a
    // watched handler sees it at the next poll and an ignored
    // one is dropped. SIGKILL/SIGSTOP cannot be represented
    // as pending bits: loud throw, like the default-disposition
    // alarm, instead of fake success.
    sa_unix_kill: (pid, sig) => {
      const p = Number(pid), s = Number(sig);
      if (!Number.isSafeInteger(s) || s < 0 || s > 64) {
        setErr(E.EINVAL); return -22;
      }
      const self = p === procId.pid || p === 0 || p === -1 || p === -pgid;
      if (!self) { setErr(3); return -3; } // ESRCH
      if (s === 0) return 0;
      if (s === 9 && restoreActive && restoreSeq)
        writeOut(dec.decode(restoreSeq));
      if (s === 9 || s === 19)
        throw new Error("host: kill self with SIG"
          + (s === 9 ? "KILL" : "STOP")
          + " (native would terminate/stop the process)");
      raiseSignal(s);
      return 0;
    },
    sa_md5: (data, len, out) => { const digest = MD5(readBytes(data, len)); const [o] = checkRange(out, 16, "md5 out"); mem().set(digest, o); return 0n; },
    sa_std_fs_exists: (ptr, len) => { const p=pathOf(ptr,len); const r=(dirs.has(p)||files.has(p)||p==="/dev/urandom")?0n:1n; diag("[fs] exists "+describeValue(p)+" -> "+r+"\n"); return r; },
    sa_fs_create_dir_mode: (ptr, len, mode) => {
      const p=pathOf(ptr,len);
      // An existing file is EEXIST too: adding it to dirs as well
      // would make one path both file and directory.
      if(dirs.has(p)||files.has(p)||p==="/dev/urandom"){setErr(E.EEXIST);diag("[fs] mkdir "+describeValue(p)+" EEXIST\n");return 1n;}
      const pe=parentErr(p);
      if(pe){setErr(pe);diag("[fs] mkdir "+describeValue(p)+" parent errno="+pe+"\n");return 1n;}
      dirs.add(p);
      dirModes.set(p,
        (Number(mode) ? Number(mode) & 0o7777 : 0o777) & ~fileUmask);
      dirMtimes.set(p, Date.now());
      diag("[fs] mkdir "+describeValue(p)+"\n"); return 0n;
    },
    sa_fs_remove_dir: (ptr, len) => {
      const p=pathOf(ptr,len);
      if(files.has(p)||p==="/dev/urandom"){setErr(E.ENOTDIR);return 1n;}
      if(!dirs.has(p)){setErr(E.ENOENT);diag("[fs] rmdir "+describeValue(p)+" ENOENT\n");return 1n;}
      // Root and non-empty dirs refuse; deleting "/" used to
      // succeed and strand every absolute path under it.
      if(p==="/"){setErr(E.EINVAL);return 1n;}
      // Removing the cwd (or an ancestor) would leave relative
      // paths resolving inside a directory that no longer
      // exists; refuse loudly instead of dangling the cwd.
      if(cwd===p||cwd.startsWith(p+"/")){setErr(E.EINVAL);return 1n;}
      for(const d of dirs) if(d!==p&&parentOf(d)===p){setErr(E.ENOTEMPTY);return 1n;}
      for(const f of files.keys()) if(parentOf(f)===p){setErr(E.ENOTEMPTY);return 1n;}
      dirs.delete(p); dirModes.delete(p); dirMtimes.delete(p); diag("[fs] rmdir "+describeValue(p)+"\n"); return 0n;
    },
    sa_std_fs_remove: (ptr, len) => {
      const p=pathOf(ptr,len);
      if(dirs.has(p)){setErr(E.EISDIR);return 1n;}
      // urandom exists (stat/open/exists all say so) but is not
      // removable storage: EINVAL, not the ENOENT of a missing
      // file (opfs-fs remove, same shape).
      if(p==="/dev/urandom"){setErr(E.EINVAL);return 1n;}
      if(!files.delete(p)){setErr(E.ENOENT);return 1n;}
      fileModes.delete(p); fileMtimes.delete(p); fileLocks.delete(p);
      diag("[fs] remove "+describeValue(p)+"\n"); return 0n;
    },
    sa_stat: (ptr, len, out) => statInto(pathOf(ptr,len), out),
    sa_lstat: (ptr, len, out) => statInto(pathOf(ptr,len), out),
    // Canonicalize/access/chmod/fstat were ENOSYS stubs on this
    // face while opfs-fs served them for real, so realpath and
    // Unix.access/chmod/fstat could never work on the CI/server
    // host. Shapes mirror opfs-fs: canonicalize/read_link are
    // status+errno, access/chmod/fchmod/fstat negated-errno i32
    // (errno mirrored too). No symlinks exist here: read_link on
    // a real path is EINVAL, never a fabricated target.
    sa_std_fs_canonicalize: (ptr, len, outHandle) => {
      const p=pathOf(ptr,len);
      if(!dirs.has(p)&&!files.has(p)&&p!=="/dev/urandom"){
        setErr(E.ENOENT); return 1n;
      }
      if(!bufOk(outHandle,8)){ setErr(E.EFAULT); return 1n; }
      new DataView(getApi().instance.exports.memory.buffer)
        .setBigInt64(Number(outHandle), allocDesc(p), true);
      return 0n;
    },
    sa_std_fs_read_link: (ptr, len) => {
      const p=pathOf(ptr,len);
      const e=(dirs.has(p)||files.has(p)||p==="/dev/urandom")
        ? E.EINVAL : E.ENOENT;
      setErr(e); return 1n;
    },
    sa_access: (ptr, len, mode) => {
      const p=pathOf(ptr,len), m=Number(mode ?? 0);
      if(!Number.isSafeInteger(m)||m<0||m>7){ setErr(E.EINVAL); return -E.EINVAL; }
      if(!dirs.has(p)&&!files.has(p)&&p!=="/dev/urandom"){
        setErr(E.ENOENT); return -E.ENOENT;
      }
      const perm=permOf(p);
      if(((m&4)&&!(perm&0o400))||((m&2)&&!(perm&0o200))
          ||((m&1)&&!(perm&0o100))){ setErr(E.EACCES); return -E.EACCES; }
      return 0;
    },
    sa_chmod: (ptr, len, mode) => {
      const p=pathOf(ptr,len);
      if(p==="/dev/urandom"){ setErr(E.EINVAL); return -E.EINVAL; }
      if(!dirs.has(p)&&!files.has(p)){ setErr(E.ENOENT); return -E.ENOENT; }
      const m=Number(mode);
      if(!Number.isSafeInteger(m)||m<0){ setErr(E.EINVAL); return -E.EINVAL; }
      if(dirs.has(p)) dirModes.set(p, m & 0o7777);
      else fileModes.set(p, m & 0o7777);
      return 0;
    },
    sa_fchmod: (fd, mode) => {
      const f=descFor(Number(fd));
      if(!f||f.pathOnly){ setErr(E.EBADF); return -E.EBADF; }
      if(f.stdio!==undefined||f.pipe){ setErr(E.EINVAL); return -E.EINVAL; }
      if(f.path==="/dev/urandom"){ setErr(E.EINVAL); return -E.EINVAL; }
      const m=Number(mode);
      if(!Number.isSafeInteger(m)||m<0){ setErr(E.EINVAL); return -E.EINVAL; }
      if(f.dir) dirModes.set(f.path, m & 0o7777);
      else if(files.has(f.path)) fileModes.set(f.path, m & 0o7777);
      else { setErr(E.EBADF); return -E.EBADF; }
      return 0;
    },
    sa_fstat: (fd, out) => {
      const f=descFor(Number(fd));
      if(!f){ setErr(E.EBADF); return -E.EBADF; }
      if(f.path) return statInto(f.path, out);
      // Stdio is a char device, a pipe is a fifo whose size is
      // the buffered byte count (opfs-fs shapes); a closed
      // stdio fd already resolved to nothing above.
      if(!bufOk(out,144)) return -E.EFAULT;
      const dv=new DataView(getApi().instance.exports.memory.buffer);
      const o=Number(out);
      for(let i=0;i<144;i+=8) dv.setBigInt64(o+i,0n,true);
      dv.setBigInt64(o+16, 1n, true); // nlink
      dv.setInt32(o+28, procId.uid, true);
      dv.setInt32(o+32, procId.gid, true);
      if(f.pipe){
        dv.setBigInt64(o+8, BigInt(1000+f.pipe.id), true); // ino
        dv.setInt32(o+24, 0o010644, true); // fifo
        dv.setBigInt64(o+48, BigInt(f.pipe.buf.length), true);
      } else {
        dv.setBigInt64(o+8, BigInt(3+f.stdio), true); // ino
        dv.setInt32(o+24, 0o020666, true); // char device
      }
      return 0;
    },
    // Rename/set-times/truncate/sync were ENOSYS stubs on this
    // face (answering -1n, the wrong shape for this status
    // family) while opfs-fs served them for real, so
    // Unix.rename/ftruncate/fsync/utimes could never work on
    // the CI/server host. Shapes mirror opfs-fs: status 0n/1n
    // with errno set. Open descriptions here hold a path (not
    // a file object), so a rename must re-point every fd at or
    // under the source, or the next write recreates the old
    // path and the renamed file keeps stale bytes.
    sa_fs_rename: (fp, fl, tp, tl) => {
      const from=pathOf(fp,fl), to=pathOf(tp,tl);
      const fail=(e)=>{ setErr(e); return 1n; };
      const srcFile=files.has(from), srcDir=dirs.has(from);
      if(!srcFile&&!srcDir)
        return fail(from==="/dev/urandom" ? E.EINVAL : E.ENOENT);
      if(from===to) return 0n; // self-rename no-op success
      // Renaming the root would strand every child path;
      // renaming a dir into its own subtree likewise.
      if(srcDir&&from==="/") return fail(E.EINVAL);
      if(srcDir&&to.startsWith(from+"/")) return fail(E.EINVAL);
      const pe=parentErr(to); if(pe) return fail(pe);
      const dstFile=files.has(to), dstDir=dirs.has(to);
      if(srcFile&&(dstDir||to==="/dev/urandom")) return fail(E.EISDIR);
      if(srcDir&&(dstFile||to==="/dev/urandom")) return fail(E.ENOTDIR);
      if(srcDir&&dstDir){
        for(const d of dirs)
          if(d!==to&&parentOf(d)===to) return fail(E.ENOTEMPTY);
        for(const f of files.keys())
          if(parentOf(f)===to) return fail(E.ENOTEMPTY);
        dirs.delete(to); dirModes.delete(to); dirMtimes.delete(to);
      }
      const moveMeta=(a,b)=>{
        for(const m of [dirModes,fileModes,dirMtimes,fileMtimes,fileLocks])
          if(m.has(a)){ m.set(b,m.get(a)); m.delete(a); }
      };
      if(srcFile){
        files.set(to,files.get(from)); files.delete(from);
        moveMeta(from,to);
      } else {
        for(const d of [...dirs])
          if(d===from||d.startsWith(from+"/")){
            const np=to+d.slice(from.length);
            dirs.delete(d); dirs.add(np); moveMeta(d,np);
          }
        for(const f of [...files.keys()])
          if(f.startsWith(from+"/")){
            const np=to+f.slice(from.length);
            files.set(np,files.get(f)); files.delete(f);
            moveMeta(f,np);
          }
        if(cwd===from||cwd.startsWith(from+"/"))
          cwd=to+cwd.slice(from.length);
      }
      for(const f of fds.values())
        if(f.path&&(f.path===from||f.path.startsWith(from+"/")))
          f.path=to+f.path.slice(from.length);
      diag("[fs] rename "+describeValue(from)+" -> "+describeValue(to)+"\n");
      return 0n;
    },
    sa_fs_set_times_ms: (ptr, len, _ams, mms) => {
      const p=pathOf(ptr,len), ms=Number(mms);
      // An unchecked mtime (NaN/Infinity/huge) later makes stat
      // throw converting it to BigInt; refuse it at the door
      // (opfs-fs bound: 9999-12-31 in ms).
      if(!Number.isSafeInteger(ms)||ms<0||ms>253402300799999){
        setErr(E.EINVAL); return 1n;
      }
      if(files.has(p)){ fileMtimes.set(p,ms); return 0n; }
      if(dirs.has(p)){ dirMtimes.set(p,ms); return 0n; }
      setErr(p==="/dev/urandom" ? E.EINVAL : E.ENOENT);
      return 1n;
    },
    // No symlinks/hard links on this face: loud ENOSYS in the
    // status shape, never fake success (opfs-fs same).
    sa_fs_symlink: () => { setErr(E.ENOSYS); return 1n; },
    sa_fs_hard_link: () => { setErr(E.ENOSYS); return 1n; },
    sa_fs_file_truncate: (fd, newSize) => {
      const f=descFor(Number(fd));
      if(!f||f.pathOnly||f.dir||f.pipe||f.stdio!==undefined
          ||f.path==="/dev/urandom"||!f.writable){
        setErr(E.EBADF); return 1n;
      }
      if(!files.has(f.path)){ setErr(E.EBADF); return 1n; }
      const size=Number(newSize);
      if(!Number.isSafeInteger(size)||size<0){
        setErr(E.EINVAL); return 1n;
      }
      // Same 256MiB cap as opfs-fs: an unchecked size is an
      // arbitrary allocation in the host; refuse loudly.
      if(size>256*1024*1024){ setErr(E.EFBIG); return 1n; }
      const old=files.get(f.path), nf=new Uint8Array(size);
      nf.set(old.subarray(0,nf.length));
      files.set(f.path,nf); fileMtimes.set(f.path,Date.now());
      return 0n;
    },
    sa_fs_file_sync: (fd) => {
      const f=descFor(Number(fd));
      // Stdio/unknown/path-only descriptions refuse EBADF;
      // pipe/urandom EINVAL; a real file or dir is already
      // durable in memory, so sync is a true no-op success
      // (opfs-fs flushes its sync handle the same way).
      if(!f||f.pathOnly||f.stdio!==undefined){
        setErr(E.EBADF); return 1n;
      }
      if(f.pipe||f.path==="/dev/urandom"){
        setErr(E.EINVAL); return 1n;
      }
      return 0n;
    },
    sa_std_fs_open_options: (ptr, len, flags, createMode, custom, outHandle) => {
      const p=pathOf(ptr,len); const fl=Number(flags), cu=Number(custom);
      diag("[fs] open "+describeValue(p)+" flags="+fl+" create="+describeValue(createMode)+" custom="+describeValue(custom)+"\n");
      // Flag discipline mirrors opfs-fs (same contract, browser
      // face): sa_std bits 1 read, 2 write, 4 create, 8 truncate,
      // 16 append; custom_flags are Linux bits. This face used to
      // ignore flags/custom entirely and guess create from
      // createMode!=0 -- create with mode 0 answered ENOENT, a
      // plain read-open with a mode planted the file, trunc and
      // append did nothing, EXCL/NONBLOCK/unknown bits faked
      // success, and every fd was readable+writable whatever it
      // was opened as. Unknown bits, NONBLOCK and SYNC/DSYNC
      // refuse loudly: semantics this synchronous in-memory face
      // cannot honor must not be silently dropped.
      const CUSTOM={O_CREAT:64,O_EXCL:128,O_NOCTTY:256,O_TRUNC:512,
        O_APPEND:1024,O_NONBLOCK:2048,O_DSYNC:4096,O_DIRECTORY:65536,
        O_CLOEXEC:524288,O_SYNC:1052672,O_PATH:2097152};
      const CUSTOM_KNOWN=Object.values(CUSTOM).reduce((a,b)=>a|b,0);
      const fail=(e)=>{ setErr(e); return 1n; };
      if(!Number.isSafeInteger(fl)||fl<0||(fl&~31)||
         !Number.isSafeInteger(cu)||cu<0||(cu&~CUSTOM_KNOWN))
        return fail(E.EINVAL);
      if(cu&CUSTOM.O_NONBLOCK) return fail(E.EINVAL);
      if(cu&(CUSTOM.O_SYNC|CUSTOM.O_DSYNC)) return fail(E.EINVAL);
      // Validate the out slot before creating anything or burning
      // an fd: a bad outHandle used to throw a bare DataView
      // RangeError after the file already existed.
      if(!bufOk(outHandle, 8)) return fail(E.EFAULT);
      const wantCreate=(fl&4)||(cu&CUSTOM.O_CREAT);
      const isDir=dirs.has(p);
      const finish=(desc)=>{
        const fd=nextFd++; fds.set(fd,desc);
        // O_CLOEXEC was accepted and dropped; store it so
        // fcntl F_GETFD answers the truth (opfs-fs same).
        if(cu&CUSTOM.O_CLOEXEC) cloexec.add(fd);
        else cloexec.delete(fd);
        new DataView(getApi().instance.exports.memory.buffer)
          .setBigInt64(Number(outHandle), BigInt(fd+1000000), true);
        return 0n;
      };
      const readable=!(fl&2)||!!(fl&1), writable=!!(fl&2);
      if(cu&CUSTOM.O_PATH){
        if(!isDir&&!files.has(p)&&p!=="/dev/urandom") return fail(E.ENOENT);
        if((cu&CUSTOM.O_DIRECTORY)&&!isDir) return fail(E.ENOTDIR);
        return finish({path:p,pos:0,dir:isDir,pathOnly:true,
          readable:false,writable:false});
      }
      if(p==="/dev/urandom"){
        if(cu&CUSTOM.O_DIRECTORY) return fail(E.ENOTDIR);
        if(wantCreate&&(cu&CUSTOM.O_EXCL)) return fail(E.EEXIST);
        return finish({path:p,pos:0,dir:false,readable,writable});
      }
      if(isDir){
        if(wantCreate&&(cu&CUSTOM.O_EXCL)) return fail(E.EEXIST);
        if((fl&2)||(fl&8)||(cu&CUSTOM.O_TRUNC)) return fail(E.EISDIR);
        return finish({path:p,pos:0,dir:true,readable:true,writable:false});
      }
      if((cu&CUSTOM.O_DIRECTORY)&&files.has(p)) return fail(E.ENOTDIR);
      if(!files.has(p)){
        if(!wantCreate) return fail(E.ENOENT);
        const pe=parentErr(p);
        if(pe) return fail(pe);
        files.set(p,new Uint8Array(0));
        fileMtimes.set(p, Date.now());
        fileModes.set(p,
          (Number(createMode) ? Number(createMode) & 0o7777 : 0o666)
            & ~fileUmask);
      } else if(wantCreate&&(cu&CUSTOM.O_EXCL)) {
        return fail(E.EEXIST);
      }
      if((fl&8)||(cu&CUSTOM.O_TRUNC)) files.set(p,new Uint8Array(0));
      const append=!!((fl&16)||(cu&CUSTOM.O_APPEND));
      return finish({path:p,dir:false,append,readable,writable,
        pos:append?files.get(p).length:0});
    },
    // Directory listing was a loud ENOSYS stub on this face while
    // opfs-fs served a real snapshot, so readdir could never work
    // on the CI/server host. Same snapshot shape as opfs-fs:
    // read_dir_entries fills the snapshot and answers handle 1,
    // len/entry read it back (name bytes at desc+16, kind 4 dir /
    // 8 file / 2 char device for urandom under /dev).
    sa_std_fs_read_dir_entries: (ptr, len, maxEntries, outHandle) => {
      const p=pathOf(ptr,len), max=Number(maxEntries);
      if(!Number.isSafeInteger(max)||max<0){ setErr(E.EINVAL); return 1n; }
      if(!bufOk(outHandle,8)){ setErr(E.EFAULT); return 1n; }
      if(files.has(p)||p==="/dev/urandom"){ setErr(E.ENOTDIR); return 1n; }
      if(!dirs.has(p)){ setErr(E.ENOENT); return 1n; }
      const baseOf=(q)=>q.slice(q.lastIndexOf("/")+1);
      const names=[];
      for(const d of dirs)
        if(d!==p&&parentOf(d)===p) names.push({name:baseOf(d),kind:4});
      for(const f of files.keys())
        if(parentOf(f)===p) names.push({name:baseOf(f),kind:8});
      if(p==="/dev") names.push({name:"urandom",kind:2});
      dirSnapshot=names.slice(0,max);
      new DataView(getApi().instance.exports.memory.buffer)
        .setBigInt64(Number(outHandle),1n,true);
      return 0n;
    },
    sa_fs_dir_entries_len: () => BigInt(dirSnapshot.length),
    sa_fs_dir_entries_entry: (_h, index, outPtr, outLen, outKind) => {
      const e=dirSnapshot[Number(index)];
      if(!e){ setErr(E.EINVAL); return 1n; }
      if(!bufOk(outPtr,8)||!bufOk(outLen,8)||!bufOk(outKind,8)){
        setErr(E.EFAULT); return 1n;
      }
      const desc=allocDesc(e.name);
      const view=new DataView(getApi().instance.exports.memory.buffer);
      view.setBigInt64(Number(outPtr), desc+16n, true);
      view.setBigInt64(Number(outLen),
        BigInt(enc.encode(e.name).length), true);
      view.setBigInt64(Number(outKind), BigInt(e.kind), true);
      return 0n;
    },
    sa_fd_read: (fd, buf, cap) => {
      const f=descFor(Number(fd));
      // Stdin on this face: pre-fed bytes via opts.readStdin,
      // EOF (0) when the queue is empty or no feeder was given --
      // the opfs-fs shape. A chunk larger than cap keeps its
      // remainder here instead of being dropped. A description
      // dup2-planted onto fd 0 wins over the stdin default, and
      // a dup of stdin reads the same queue.
      if (f && f.stdio === 0) {
        const capN = Number(cap);
        if (!Number.isSafeInteger(capN) || capN < 0) { setErr(E.EINVAL); return -1n; }
        if (!bufOk(buf, capN)) { setErr(E.EFAULT); return -1n; }
        if (stdinBuf.length === 0 && opts.readStdin) {
          const chunk = opts.readStdin();
          if (!(chunk instanceof Uint8Array))
            throw new TypeError("host readStdin must return a Uint8Array");
          stdinBuf = chunk.slice();
        }
        const n = Math.min(capN, stdinBuf.length);
        if (n > 0) mem().set(stdinBuf.subarray(0, n), Number(buf));
        stdinBuf = stdinBuf.subarray(n);
        return BigInt(n);
      }
      if (f && f.pipe) {
        if (f.pipeEnd !== "read") { setErr(E.EBADF); return -1n; }
        const capN = Number(cap);
        if (!Number.isSafeInteger(capN) || capN < 0) { setErr(E.EINVAL); return -1n; }
        if (!bufOk(buf, capN)) { setErr(E.EFAULT); return -1n; }
        const n = Math.min(capN, f.pipe.buf.length);
        if (n > 0) mem().set(f.pipe.buf.subarray(0, n), Number(buf));
        f.pipe.buf = f.pipe.buf.slice(n);
        return BigInt(n); // 0 when drained (EOF shape, opfs-fs)
      }
      // A directory fd is not an empty file: reading it used to
      // answer 0 (fake EOF). opfs-fs answers EBADF. Access mode
      // is real too: a write-only (or O_PATH) description does
      // not read.
      if(!f||f.dir||f.pathOnly||!f.readable){setErr(E.EBADF);return -1n;}
      const capN=Number(cap);
      if(!Number.isSafeInteger(capN)||capN<0){setErr(E.EINVAL);return -1n;}
      if(!bufOk(buf,capN)){setErr(E.EFAULT);return -1n;}
      if(f.path==="/dev/urandom"){
        // Chunked like sa_crypto_random_bytes: getRandomValues
        // refuses views over 65536 bytes.
        const m=mem(), base=Number(buf);
        for(let off=0;off<capN;off+=65536)
          globalThis.crypto.getRandomValues(m.subarray(base+off,base+Math.min(capN,off+65536)));
        return BigInt(capN);
      }
      const data=files.get(f.path)||new Uint8Array(0);
      const n=Math.min(capN, Math.max(0, data.length-f.pos));
      if(n>0) mem().set(data.subarray(f.pos,f.pos+n), Number(buf));
      f.pos+=n; diag("[fs] read fd="+describeValue(fd)+" "+describeValue(f.path)+" -> "+n+"\n");
      return BigInt(n);
    },
    // Real seek on in-memory files (the early stub answered -1
    // with a stale errno for every fd, so lseek never worked on
    // the CI/server face while opfs-fs seeked fine). Status shape
    // matches opfs-fs: 0 success with position in outPos, 1n
    // failure with errno set.
    sa_std_fs_file_seek: (fd, whence, off, outPos) => {
      const f=descFor(Number(fd));
      if(!f||f.dir||f.pathOnly){setErr(E.EBADF);return 1n;}
      if(f.pipe||f.stdio!==undefined||f.path==="/dev/urandom"){
        setErr(E.ESPIPE);return 1n;
      }
      const w=Number(whence), o=Number(off);
      if(w!==0&&w!==1&&w!==2){setErr(E.EINVAL);return 1n;}
      if(!Number.isSafeInteger(o)){setErr(E.EINVAL);return 1n;}
      if(!bufOk(outPos,8)){setErr(E.EFAULT);return 1n;}
      const size=(files.get(f.path)||new Uint8Array(0)).length;
      const pos=(w===0?0:w===1?f.pos:size)+o;
      if(!Number.isSafeInteger(pos)||pos<0){setErr(E.EINVAL);return 1n;}
      f.pos=pos;
      new DataView(getApi().instance.exports.memory.buffer)
        .setBigInt64(Number(outPos), BigInt(pos), true);
      return 0n;
    },
    sa_fd_close: (fd) => {
      const n=Number(fd);
      // A description planted on a stdio number by dup2 closes
      // from the map, not by marking stdio closed and leaking
      // the entry. Only real stdio closes clean, and only
      // once: the old <=2 test accepted every negative fd, and
      // a second close faked success on a dead fd.
      const closing = fds.get(n);
      if (fds.delete(n)) {
        cloexec.delete(n);
        // POSIX: closing ANY descriptor for a file releases the
        // process's record locks on it, dup or not.
        if (closing && closing.path) fileLocks.delete(closing.path);
        return 0n;
      }
      if ((n===0||n===1||n===2) && !stdioClosed.has(n)) {
        stdioClosed.add(n); cloexec.delete(n); return 0n;
      }
      setErr(E.EBADF); return -1n;
    },
    // dup2/fcntl/pipe/dup_raw were ENOSYS stubs on this face
    // while opfs-fs served them for real, so Unix.dup/dup2/
    // pipe and cloexec handling could never work on the
    // CI/server host. Shapes mirror opfs-fs: dup_raw is
    // status+errno with the handle (fd+1000000) through out,
    // dup2/fcntl/pipe are negated-errno i32 (errno mirrored).
    // Dup aliases the same open description, offset included.
    sa_std_fd_dup_raw: (fd, outHandle) => {
      const src=descFor(Number(fd));
      if(!src){ setErr(E.EBADF); return 1n; }
      if(!bufOk(outHandle,8)){ setErr(E.EFAULT); return 1n; }
      const nfd=allocFd(src);
      new DataView(getApi().instance.exports.memory.buffer)
        .setBigInt64(Number(outHandle), BigInt(nfd+1000000), true);
      return 0n;
    },
    sa_dup2: (oldfd, newfd, flags) => {
      oldfd=Number(oldfd); newfd=Number(newfd);
      const fl=Number(flags ?? 0);
      const nfail=(e)=>{ setErr(e); return -e; };
      if(fl!==0&&fl!==524288) return nfail(E.EINVAL); // O_CLOEXEC
      if(!Number.isSafeInteger(newfd)||newfd<0||newfd>MAX_FD)
        return nfail(E.EBADF);
      if(oldfd===newfd){
        // Flagless self-dup succeeds even for a bad descriptor
        // (stock edge, opfs-fs same); naming cloexec judges
        // the descriptor and sets the flag in place.
        if(fl===0) return newfd;
        if(!descFor(oldfd)) return nfail(E.EBADF);
        cloexec.add(newfd);
        return newfd;
      }
      const src=descFor(oldfd);
      if(!src) return nfail(E.EBADF);
      fds.set(newfd,src);
      stdioClosed.delete(newfd);
      if(fl===524288) cloexec.add(newfd); else cloexec.delete(newfd);
      if(newfd>=nextFd) nextFd=newfd+1;
      return newfd;
    },
    sa_fcntl: (fd, cmd, arg) => {
      fd=Number(fd);
      const src=descFor(fd);
      const nfail=(e)=>{ setErr(e); return -e; };
      if(!src) return nfail(E.EBADF);
      const c=Number(cmd), a=Number(arg);
      if(c===2){ // F_SETFD
        if(a!==0&&a!==1) return nfail(E.EINVAL);
        if(a) cloexec.add(fd); else cloexec.delete(fd);
        return 0;
      }
      if(c===1) return cloexec.has(fd)?1:0; // F_GETFD
      if(c===1030){ // F_DUPFD_CLOEXEC
        if(!Number.isSafeInteger(a)||a<0||a>MAX_FD)
          return nfail(E.EINVAL);
        let nfd=a;
        while(fds.has(nfd)||(nfd<=2&&!stdioClosed.has(nfd))) nfd++;
        if(nfd>MAX_FD) return nfail(E.EINVAL);
        fds.set(nfd,src);
        stdioClosed.delete(nfd);
        cloexec.add(nfd);
        if(nfd>=nextFd) nextFd=nfd+1;
        return nfd;
      }
      return nfail(E.EINVAL); // loud, not fake success
    },
    sa_pipe: (out, flags) => {
      const fl=Number(flags ?? 0);
      const nfail=(e)=>{ setErr(e); return -e; };
      // NONBLOCK pipe reads cannot be honored synchronously;
      // unknown bits likewise refuse instead of being dropped.
      if(fl&2048) return nfail(E.EINVAL); // O_NONBLOCK
      if(fl&~524288) return nfail(E.EINVAL); // only O_CLOEXEC
      if(!bufOk(out,8)) return nfail(E.EFAULT);
      const pipe={buf:new Uint8Array(0),id:pipeSeq++};
      const r=allocFd({pipe,pipeEnd:"read",
        readable:true,writable:false});
      const w=allocFd({pipe,pipeEnd:"write",
        readable:false,writable:true});
      if(fl&524288){ cloexec.add(r); cloexec.add(w); }
      const view=new DataView(getApi().instance.exports.memory.buffer);
      view.setInt32(Number(out),r,true);
      view.setInt32(Number(out)+4,w,true);
      return 0;
    },
    // epoll was an ENOSYS stub on this face, so Unix.select --
    // which the frontend routes through sa_term_epoll_* -- died
    // ENOSYS on the server host while the native backend served
    // it. Compressed statuses mirror the probed backend: 0 ok,
    // 2 bad descriptor, 6 refused (regular file, directory,
    // O_PATH: exactly what stock select counts ready at once),
    // 1 other invalid (errno mirrored). The instance is a real
    // fd in the table (handle fd+1000000, dup aliases it, plain
    // close works); level-triggered only, EPOLLET bits are
    // accepted and ignored like the wants the guest sends
    // (IN 1, PRI 2, OUT 4). HUP/ERR are always reported.
    // A deliverable signal folds the wait into zero events,
    // which unix.ml tells from a timeout via signal_poll.
    sa_term_epoll_create: (flags, outHandle) => {
      const fl=Number(flags);
      if(fl!==0&&fl!==524288){ setErr(E.EINVAL); return 1n; }
      if(!bufOk(outHandle,8)){ setErr(E.EFAULT); return 1n; }
      const fd=allocFd({epoll:new Map(),readable:false,writable:false});
      if(fl===524288) cloexec.add(fd);
      new DataView(getApi().instance.exports.memory.buffer)
        .setBigInt64(Number(outHandle), BigInt(fd+1000000), true);
      return 0n;
    },
    sa_term_epoll_ctl: (epoll, op, target, events, data) => {
      const e=descFor(Number(epoll)-1000000);
      if(!e||!e.epoll){ setErr(E.EBADF); return 2n; }
      const o=Number(op), tfd=Number(target)-1000000;
      if(o!==1&&o!==2&&o!==3){ setErr(E.EINVAL); return 1n; }
      if(o===2){ // DEL: events ignored, target need not be open
        if(!e.epoll.delete(tfd)){ setErr(E.ENOENT); return 1n; }
        return 0n;
      }
      const f=descFor(tfd);
      if(!f){ setErr(E.EBADF); return 2n; }
      if(f.epoll){ setErr(40); return 1n; } // ELOOP, no nesting
      if(f.dir||f.pathOnly||(f.path&&f.path!=="/dev/urandom")){
        setErr(1); return 6n; // EPERM refused, select-ready set
      }
      if(o===1&&e.epoll.has(tfd)){ setErr(E.EEXIST); return 1n; }
      if(o===3&&!e.epoll.has(tfd)){ setErr(E.ENOENT); return 1n; }
      e.epoll.set(tfd,{events:Number(events)>>>0,data:BigInt(data)});
      return 0n;
    },
    sa_term_epoll_wait: (epoll, eventsPtr, maxEvents, timeoutMs, outCount) => {
      const e=descFor(Number(epoll)-1000000);
      if(!e||!e.epoll){ setErr(E.EBADF); return 2n; }
      const mx=Number(maxEvents), tms=Number(timeoutMs);
      if(!Number.isSafeInteger(mx)||mx<1||mx>1048576){
        setErr(E.EINVAL); return 1n;
      }
      if(!Number.isSafeInteger(tms)||tms<-1){ setErr(E.EINVAL); return 1n; }
      if(!bufOk(eventsPtr,mx*16)||!bufOk(outCount,8)){
        setErr(E.EFAULT); return 1n;
      }
      const readyMask=(tfd,want)=>{
        const f=descFor(tfd);
        if(!f) return 8; // ERR: closed under the instance
        let m=0;
        if(f.pipe){
          let peer=false;
          for(const d of fds.values())
            if(d.pipe===f.pipe&&d.pipeEnd!==f.pipeEnd) peer=true;
          if(f.pipeEnd==="read"){
            if(f.pipe.buf.length>0) m|=1;
            if(!peer) m|=16; // HUP: no writers left
          }else{
            if(f.pipe.buf.length<256*1024*1024) m|=4;
            if(!peer) m|=8; // ERR: no readers left
          }
        }else if(f.stdio===0){
          if(stdinBuf.length===0&&opts.readStdin){
            const chunk=opts.readStdin();
            if(!(chunk instanceof Uint8Array))
              throw new TypeError("host readStdin must return a Uint8Array");
            stdinBuf=chunk.slice();
          }
          // Empty queue reads EOF on this face, and EOF is
          // readable: IN|HUP, never a silent not-ready.
          m|=stdinBuf.length>0?1:17;
        }else if(f.stdio!==undefined){
          m|=4; // stdout/stderr always take more
        }else if(f.path==="/dev/urandom"){
          if(f.readable) m|=1;
          if(f.writable) m|=4;
        }
        // Wanted bits, plus HUP/ERR unconditionally (kernel).
        return m&(want|8|16);
      };
      const deadline=tms<0?Infinity:Date.now()+tms;
      for(;;){
        alarmMaterialize();
        const ready=[];
        for(const [tfd,reg] of e.epoll){
          const m=readyMask(tfd,reg.events);
          if(m) ready.push([m,reg.data]);
          if(ready.length>=mx) break;
        }
        const signalled=(sigPending&~sigMask)!==0n;
        if(ready.length||signalled||Date.now()>=deadline){
          const view=new DataView(
            getApi().instance.exports.memory.buffer);
          ready.forEach(([m,data],i)=>{
            const o=Number(eventsPtr)+i*16;
            view.setInt32(o,m,true);
            view.setInt32(o+4,0,true);
            view.setBigInt64(o+8,data,true);
          });
          view.setBigInt64(Number(outCount),BigInt(ready.length),true);
          return 0n;
        }
        const slice=Math.min(10,deadline-Date.now());
        if(opts.sleepMs) opts.sleepMs(slice);
        else Atomics.wait(new Int32Array(new SharedArrayBuffer(4)),
          0,0,slice);
      }
    },
    sa_term_epoll_close: (epoll) => {
      const fd=Number(epoll)-1000000;
      const e=descFor(fd);
      if(!e||!e.epoll){ setErr(E.EBADF); return 2n; }
      fds.delete(fd); cloexec.delete(fd);
      return 0n;
    },
  });
  function statInto(p, out){
    const isDir=dirs.has(p), isFile=files.has(p);
    diag("[fs] stat "+describeValue(p)+" dir="+isDir+" file="+isFile+"\n");
    if(!isDir && !isFile && p!=="/dev/urandom") return -E.ENOENT;
    // A bad out pointer answers -EFAULT in the same -errno shape
    // instead of throwing a bare DataView RangeError.
    if(!bufOk(out, 144)) return -E.EFAULT;
    const dv=new DataView(getApi().instance.exports.memory.buffer); const o=Number(out);
    for(let i=0;i<144;i+=8) dv.setBigInt64(o+i,0n,true);
    dv.setBigInt64(o+8, 1n, true); // ino
    dv.setBigInt64(o+16, 1n, true); // nlink
    dv.setInt32(o+24, (isDir?0o040000|(dirModes.get(p)??0o755):p==="/dev/urandom"?0o020666:0o100000|(fileModes.get(p)??0o644)), true); // mode
    dv.setInt32(o+28, procId.uid, true); dv.setInt32(o+32, procId.gid, true);
    dv.setBigInt64(o+48, BigInt(isFile?files.get(p).length:4096), true); // size
    dv.setBigInt64(o+56, 4096n, true); // blksize
    const mt=isDir?(dirMtimes.get(p)??Date.now())
      :isFile?(fileMtimes.get(p)??Date.now()):Date.now();
    const t=BigInt(Math.floor(mt/1000));
    dv.setBigInt64(o+72,t,true); dv.setBigInt64(o+88,t,true); dv.setBigInt64(o+104,t,true);
    return 0;
  }
  // fd_write to real files (fd>2), else stdio
  const origWrite = host.sa_fd_write;
  host.sa_fd_write = (fd, buf, len) => {
    const f=fds.get(Number(fd));
    // Writing a directory fd used to create a same-named file in
    // the map. Access mode is real: a read-only (or O_PATH)
    // description does not write. /dev/urandom opened writable
    // discards like the native device (opfs-fs same); opened
    // read-only it is EBADF by the access check.
    if(f&&(f.dir||f.pathOnly||!f.writable)){ setErr(E.EBADF); return -1n; }
    const lenN=Number(len);
    if(f&&(!Number.isSafeInteger(lenN)||lenN<0)){ setErr(E.EINVAL); return -1n; }
    if(f&&!bufOk(buf,lenN)){ setErr(E.EFAULT); return -1n; }
    if(f&&f.stdio!==undefined) return origWrite(f.stdio,buf,len);
    if(f&&f.pipe){
      if(f.pipeEnd!=="write"){ setErr(E.EBADF); return -1n; }
      // Same 256MiB growth cap as truncate: repeated writes
      // must not be an unbounded host allocation.
      if(f.pipe.buf.length+lenN>256*1024*1024){
        setErr(E.EFBIG); return -1n;
      }
      const data=readBytes(buf,lenN);
      const nb=new Uint8Array(f.pipe.buf.length+data.length);
      nb.set(f.pipe.buf); nb.set(data,f.pipe.buf.length);
      f.pipe.buf=nb; return BigInt(lenN);
    }
    if(!f) {
      // stdio only: an unknown fd must not fake success on stdout
      // (opfs-fs answers EBADF the same way), and neither may a
      // stdio fd that was already closed.
      const n = Number(fd);
      if ((n === 1 || n === 2) && !stdioClosed.has(n)) return origWrite(fd,buf,len);
      setErr(9); return -1n;
    }
    if(f.path==="/dev/urandom") return BigInt(lenN); // discarded
    const data=readBytes(buf,len); const old=files.get(f.path)||new Uint8Array(0);
    if(f.append) f.pos=old.length; // append seeks to end per write
    const need=f.pos+data.length; const nf=new Uint8Array(Math.max(old.length,need));
    nf.set(old); nf.set(data,f.pos); files.set(f.path,nf); f.pos=need;
    fileMtimes.set(f.path, Date.now());
    diag("[fs] write fd="+describeValue(fd)+" "+describeValue(f.path)+" "+data.length+"B\n");
    return BigInt(len);
  };


  // Browser FS override (scripts/wasm-browser/opfs-fs.mjs): when the
  // worker supplies makeFs, its externs replace the in-memory FS
  // above wholesale. Server/CI path passes no makeFs and is unchanged.
  // The returned table is shape-checked here, at the assign point,
  // with the same rules host-glue.mjs checkExterns enforces on the
  // browser path: this face used to Object.assign whatever came
  // back, so a null/empty return silently left the guest on the
  // in-memory FS (files never persisted, no error), a string
  // installed its index keys, and a non-function value overwrote a
  // real extern to fail unnamed at first guest call.
  if (opts.makeFs) {
    const fsTable = opts.makeFs({
      mem, readStr, readBytes, allocDesc,
      setErrno: (e) => { host._errno = e; },
      writeOut, writeErr,
      readStdin: opts.readStdin, unreadStdin: opts.unreadStdin,
      sleepMs: opts.sleepMs,
      winsize: opts.winsize, terminal: !!opts.terminal,
      umask: () => fileUmask,
    });
    if (!fsTable || typeof fsTable !== "object" || Array.isArray(fsTable))
      throw new TypeError("makeOcamlSaHost: opts.makeFs must return an externs object, got " +
        (fsTable === null ? "null" : Array.isArray(fsTable) ? "array" : typeof fsTable));
    const fsKeys = Object.keys(fsTable);
    if (fsKeys.length === 0)
      throw new TypeError("makeOcamlSaHost: opts.makeFs returned an empty externs table; refusing to run the guest against the in-memory FS");
    const fsBad = fsKeys.filter((k) => typeof fsTable[k] !== "function");
    if (fsBad.length)
      throw new TypeError("makeOcamlSaHost: opts.makeFs externs not functions: " +
        describeNames(fsBad));
    // Keys are exact too: the table replaces the in-memory FS, so
    // its keys are the FS externs (the opfs-fs overlay set). A
    // typo'd key (sa_stattt) used to install silently while the
    // guest kept the in-memory FS/stub for the real extern --
    // files never persisted, no error; an unknown key rode into
    // the host table; a non-FS key (sys_exit) overwrote a real
    // host exit; __proto__ rewrote the host prototype through
    // Object.assign. A future FS extern joins this list loudly,
    // like OPT_FIELDS above.
    const FS_KEYS = ["sa_std_fs_exists", "sa_fs_create_dir_mode",
      "sa_fs_remove_dir", "sa_std_fs_remove", "sa_fs_rename",
      "sa_fs_set_times_ms", "sa_std_fs_canonicalize", "sa_fs_symlink",
      "sa_fs_hard_link", "sa_std_fs_read_link",
      "sa_std_fs_read_dir_entries", "sa_fs_dir_entries_len",
      "sa_fs_dir_entries_entry", "sa_stat", "sa_lstat", "sa_fstat",
      "sa_access", "sa_chmod", "sa_fchmod", "sa_std_fs_open_options",
      "sa_fd_read", "sa_fd_write", "sa_fd_close",
      "sa_std_fs_file_seek", "sa_fs_file_truncate", "sa_fs_file_sync",
      "sa_std_fd_dup_raw", "sa_dup2", "sa_fcntl", "sa_pipe",
      "sa_env_current_dir", "sa_env_set_current_dir",
      "sa_std_fd_is_terminal", "sa_term_winsize", "sa_ioctl",
      "sa_term_epoll_create", "sa_term_epoll_ctl",
      "sa_term_epoll_wait", "sa_term_epoll_close"];
    const fsUnknown = fsKeys.filter((k) => !FS_KEYS.includes(k));
    if (fsUnknown.length)
      throw new TypeError("makeOcamlSaHost: opts.makeFs unknown externs: " +
        describeNames(fsUnknown) + " (FS externs: " + FS_KEYS.join("/") + ")");
    Object.assign(host, fsTable);
  }

  for (const n of ["sa_time_instant_ns","sa_time_cpu_ns","sa_time_unix_ns","sa_time_sleep_ns","sa_crypto_random_bytes","sa_env_get","sa_signal_pending","sa_modstate_get_u64","sa_modstate_set_u64","mmap","mprotect","memset","memmove","memcmp"]) {
    const orig = host[n]; let c=0;
    if (orig) host[n]=(...a)=>{ c++; if(c<=5||c%100000===0) diag("[cnt] "+n+" #"+c+" "+a.map(describeValue).join(",")+"\n"); return orig(...a); };
  }
  // Loud stubs for fs/net/pty/process/epoll/unix: return -1 and
  // log first call per name. These are the web-port work list,
  // not silent success.
  const stubNames = ("sa_access sa_chmod sa_dup2 sa_fchmod sa_fcntl " +
    "sa_fd_close sa_fd_read sa_fs_create_dir_mode sa_fs_dir_entries_entry " +
    "sa_fs_dir_entries_len sa_fs_file_sync sa_fs_file_truncate " +
    "sa_fs_hard_link sa_fs_remove_dir sa_fs_rename sa_fs_set_times_ms " +
    "sa_fs_symlink sa_fstat sa_ioctl sa_lstat sa_md5 " +
    "sa_net_tcp_stream_shutdown sa_pipe sa_pty_close sa_pty_kill " +
    "sa_pty_master_fd sa_pty_pid sa_pty_poll sa_pty_resize " +
    "sa_pty_spawn_cwd sa_pty_try_wait sa_stat sa_std_fd_dup_raw " +
    "sa_std_fs_canonicalize sa_std_fs_exists sa_std_fs_open_options " +
    "sa_std_fs_read_dir_entries sa_std_fs_read_link sa_std_fs_remove " +
    "sa_std_net_addr_format sa_std_net_addr_list_next " +
    "sa_std_net_socket_getsockopt_int sa_std_net_socket_setsockopt " +
    "sa_std_net_socket_setsockopt_int sa_std_net_tcp_accept_addr " +
    "sa_std_net_tcp_connect sa_std_net_tcp_listen " +
    "sa_std_net_tcp_stream_peek sa_std_net_tcp_stream_set_nonblocking " +
    "sa_std_net_to_socket_addr_list sa_std_net_unix_accept " +
    "sa_std_net_unix_connect sa_std_net_unix_listen sa_std_net_unix_pair " +
    "sa_std_process_spawn sa_std_process_wait_raw sa_term_epoll_close " +
    "sa_term_epoll_create sa_term_epoll_ctl sa_term_epoll_wait " +
    "sa_term_raw_enter sa_term_raw_leave sa_term_restore_install " +
    "sa_term_restore_set_active sa_thr_cond_broadcast sa_thr_cond_wait " +
    "sa_thr_create sa_thr_detach sa_thr_join sa_thr_mutex_lock " +
    "sa_thr_mutex_unlock sa_thr_tls_get sa_thr_tls_set sa_unix_execve " +
    "sa_unix_fork sa_unix_getpgid sa_unix_getsid sa_unix_kill " +
    "sa_unix_lockf sa_unix_setpgid sa_unix_setsid sa_unix_waitpid " +
    // Declared in bin/main.ml but absent here until the stub-shape
    // audit: a guest importing one of these failed instantiation
    // outright instead of reaching a loud ENOSYS. Crypto exits are
    // async-only in WebCrypto, chown/chroot/mkfifo have no OPFS or
    // in-memory-FS meaning, pty/process handles never exist on this
    // face -- all loud stubs, never fake success.
    "sa_aes_gcm_decrypt sa_aes_gcm_encrypt sa_ecdsa_p256_verify " +
    "sa_ecdsa_p384_verify sa_fs_chown sa_fs_chroot sa_fs_fchown " +
    "sa_fs_mkfifo sa_pty_read sa_pty_write sa_std_process_child_id " +
    "sa_std_process_spawn_command_ext sa_x25519").split(" ");
  const i32Names = new Set(("sa_access sa_chmod sa_dup2 sa_fchmod " +
    "sa_fcntl sa_fstat sa_lstat sa_pipe sa_pty_spawn_cwd sa_stat " +
    "sa_term_restore_install sa_term_restore_set_active " +
    "sa_thr_cond_broadcast sa_thr_cond_wait sa_thr_create sa_thr_detach " +
    "sa_thr_join sa_thr_mutex_lock sa_thr_mutex_unlock sa_thr_tls_set " +
    "sa_unix_execve sa_unix_fork sa_unix_getpgid sa_unix_getsid " +
    "sa_unix_kill sa_unix_lockf sa_unix_setpgid sa_unix_setsid " +
    "sa_unix_waitpid sa_aes_gcm_decrypt sa_aes_gcm_encrypt " +
    "sa_ecdsa_p256_verify sa_ecdsa_p384_verify sa_fs_mkfifo " +
    "sa_x25519").split(" "));
  for (const n of stubNames) {
    if (host[n]) continue;
    let cnt = 0;
    host[n] = (...args) => {
      cnt++;
      // First call per name only, as the stub comment above
      // promises: a polling guest (pty poll and kin) used to
      // spew one formatted stderr line per call, unbounded,
      // paying args formatting and a readStr attempt each time.
      // The x100000 milestone below keeps a hot stub visible.
      if (cnt === 1) {
        let extra=""; try { const a0=Number(args[0]), a1=Number(args[1]);
          if (a0>0 && a1>0 && a1<4096) extra=" path="+describeValue(readStr(a0,a1));
        } catch(e) {}
        diag("[stub#"+cnt+"] " + n + " args=" + args.map(describeValue).join(",") + extra + "\n");
      }
      if (cnt % 100000 === 0 && cnt>0) diag("[stub x" + cnt + "] " + n + "\n");
      // ENOSYS: a stub answering -1 with whatever errno an
      // earlier call left behind sends the guest chasing the
      // wrong failure (opfs-fs table has ENOSYS=38 too).
      host._errno = 38;
      return i32Names.has(n) ? -1 : -1n;
    };
  }
  host.sa_thr_exit = () => { throw new Error("sa_thr_exit"); };
  return host;
}
