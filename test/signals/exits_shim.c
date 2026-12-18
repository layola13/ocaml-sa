/* The docs/SIGNALS-BEAR.md exits, spelled directly over syscalls,
   for the smoke test only.

   This file exists so the frontend can be checked against a real
   kernel before bear's batch lands, instead of against a fake that
   agrees with whatever the frontend already believed. It is not a
   backend, it ships nowhere, and the smoke driver deletes it from
   the picture the day the real exits answer. What it does pin down
   is the contract: if bear's exits behave like these -- 0 or the
   negated errno, bit (signum-1), no SA_RESTART, an atomic take of
   the pending mask -- the frontend needs no changes, because this
   is the shape the tests passed against.

   Signals, the pty master, ioctl and the kernel mask have all
   landed in the real backend since (the mask in fc548aa, with
   sa_sigpending taking an out pointer rather than answering the
   mask directly), so the smoke runs those against bear's exits and
   this shim now only covers what hasn't: the itimers. */

typedef long i64;
typedef unsigned long u64;

static i64 sys3(i64 n, i64 a, i64 b, i64 c) {
  i64 r;
  __asm__ volatile("syscall" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c)
                   : "rcx", "r11", "memory");
  return r;
}
static i64 sys4(i64 n, i64 a, i64 b, i64 c, i64 d) {
  i64 r;
  register i64 r10 __asm__("r10") = d;
  __asm__ volatile("syscall" : "=a"(r)
                   : "a"(n), "D"(a), "S"(b), "d"(c), "r"(r10)
                   : "rcx", "r11", "memory");
  return r;
}

static volatile u64 pending_mask;

static void shim_handler(int sig) {
  __sync_fetch_and_or(&pending_mask, 1UL << (sig - 1));
}

__attribute__((naked)) static void shim_restorer(void) {
  __asm__ volatile("mov $15, %rax\n\tsyscall\n");
}

struct k_sigaction {
  void *handler;
  u64 flags;
  void *restorer;
  u64 mask;
};

static i64 install(i64 sig, void *handler) {
  struct k_sigaction act;
  act.handler = handler;
  /* SA_RESTORER, and deliberately no SA_RESTART: a blocking read
     has to come back EINTR, which is the whole point. */
  act.flags = 0x04000000UL;
  act.restorer = (void *)shim_restorer;
  act.mask = 0;
  return sys4(13, sig, (i64)&act, 0, 8); /* rt_sigaction */
}


struct k_timeval { i64 sec; i64 usec; };
struct k_itimerval { struct k_timeval interval; struct k_timeval value; };

static void ns_to_tv(i64 ns, struct k_timeval *tv) {
  tv->sec = ns / 1000000000L;
  tv->usec = (ns % 1000000000L) / 1000;
}
static i64 tv_to_ns(struct k_timeval *tv) {
  return tv->sec * 1000000000L + tv->usec * 1000;
}

i64 sa_setitimer(i64 which, i64 iv_ns, i64 v_ns, i64 *old_iv, i64 *old_v) {
  struct k_itimerval it, old;
  ns_to_tv(iv_ns, &it.interval);
  ns_to_tv(v_ns, &it.value);
  i64 r = sys3(38, which, (i64)&it, (i64)&old);
  if (r == 0) {
    *old_iv = tv_to_ns(&old.interval);
    *old_v = tv_to_ns(&old.value);
  }
  return r;
}

i64 sa_getitimer(i64 which, i64 *iv, i64 *v) {
  struct k_itimerval it;
  i64 r = sys3(36, which, (i64)&it, 0);
  if (r == 0) {
    *iv = tv_to_ns(&it.interval);
    *v = tv_to_ns(&it.value);
  }
  return r;
}


