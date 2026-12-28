# Threads 运行时（并发冲刺，2026-12-18）

> Status (2026-12-28): dated readings from the sprint that
> landed this surface, not the current surface. The smoke-only
> claims below (edge semantics and byte-for-byte differential
> testing left to merge time) were true when written and are
> kept as the section's ledger. Threads are in the
> differential gate now (test/threads corpus, run by test/run_tests.sh): the
> current surface is README's feature section plus that corpus.

这一轮的目标是全量写完、冒烟跑通，边角语义和逐字节对拍留合并期，
所以下面的读数是冒烟读数，不是门禁读数。设计来自前置轮的
DESIGN.md，形状照着它走：一把运行时锁、每线程一份影子栈、共享
蹦床缓冲只有一份而切换时存取瞬态区、调度核心在 SA 里而
Mutex/Condition/Event/Semaphore 是普通 OCaml 队列、抢占靠计数器。

## 写了什么

调度核心在 `bin/main.ml` 的 SA 运行时里，紧挨着收集器。描述符
各自 mmap，带 id、状态、影子栈三词、启动 thunk、队列链和一份
瞬态区副本；死掉的描述符连影子栈一起复用，id 只涨不复用。锁的
队列是 FIFO，等待者在一把全局 OS 锁加一个条件变量上重查自己
是不是 owner，所以没有丢唤醒，也不需要每线程信号量。定死的
六个入口签名如下，其他线按这个写：

- `ocaml_thr_current() -> i64`：调用者的描述符，放在 bear 的
  TLS 词里，没拿锁时也答得对。
- `ocaml_thr_release() -> i64`：阻塞前放锁，返回 token。进程里
  只有一个活线程时返回 0，什么都没存。
- `ocaml_thr_acquire(token) -> void`：阻塞后重新排队拿锁，0 是
  空操作。errno 要在调用它之前取。
- `ocaml_thr_tick() -> void`：预算耗尽时进来，量子 10ms，队列
  空就补预算回去。
- `ocaml_thr_park() -> void`：停到有人 wake 为止。
- `ocaml_thr_wake(id) -> void`：按 Thread.id 把 parked 线程送回
  锁队列尾，锁空着顺手 grant。

预算词是共享缓冲的词 2071，全局槽因此从 2072 起，这是一次机械
平移，`bin/dce.ml` 和 `test/dce.py` 跟着改了，快照还没重生成。
递减点三个：while/for 回边、自尾调用、`ocaml_apply` 的蹦床循环。
单线程时预算设成 2^40，spawn 时重置，所以不用线程的程序只付
回边的递减。

GC 在扫完当前缓冲和影子栈之后走线程表：每个非 DONE 非 owner 的
线程扫影子栈区间、存着的瞬态区（闭包、待处理异常、按 count 的
参数区）和启动 thunk。不移动这个旧决定在这里兑现了，堵在 read
里的线程手里那个 bytes 地址，别人收集多少次都不变。

阻塞点加了括号：read/write、open、readdir、Sys.command 的 wait、
fsync、sleep、wait 的阻塞分支、epoll wait 那一句、tcp/unix
connect、accept、peek、域名解析。spawn 本体故意没放锁，因为
unix.ml 在父进程里重定向 fd 再调它，放锁会让别的线程在重定向
窗口里做 IO。errno 在重新排队之前取，bear 那边本来也是每线程的。

通道加了一把可嵌套的锁，罩住整个操作，包括阻塞的读和写本身。
这比原版安全，原版只罩缓冲层、共读会丢行，差别只出现在原版
本来就竞态的地方。

表面是 `stdlib/thread.ml`、`mutex.ml`、`condition.ml`、`event.ml`、
`semaphore.ml` 加顺手的 `atomic.ml`，记录和队列住在运行时单元里，
因为通道要用同一套锁而它先编译。Thread 依赖 Unix，select 和
wait_pid 直接转过去。驱动认 threads 目录，项目模式的 compile.sh
也认。DCE 现在认得 `@ffi_wrapper`，不然不用线程的程序会把线程
入口当未知项的根全背上；实测单线程程序里 spawn/entry/sa_thr_create
一个不剩，tick 还在。

## 冒烟读数

后端用了两个头：bear 新头 fa972af（拉到 ocaml-sci-fa9 构建）和
sa_thr S2 的 a7cb1c4，冒烟在两边都过。程序在
`test/threads_smoke/`，没跑全量门禁，没逐字节对拍。

- smoke1：四线程 mutex 计数各一万次，得 40000，main 是 0，id 是
  1,2,3,4。带 OCAML_SA_GC_EVERY=1 加毒值再跑，还是 40000。
- smoke2：条件变量生产消费 200 个值和 20100；不分配的自旋和自尾
  递归自旋都被抢占放行；十个线程各睡 0.2 秒是并行的；Event 的
  poll 空、always、200 次 rendezvous 求和对；计数信号量峰值不超过
  2 且全做完；raise Exit 跑 finally 而 Thread.exit 不跑；未捕获
  异常在 stderr 打出原版行式；Atomic 四线程各五千次得 20000。
- smoke3：线程堵在管道 input_line 里时主线程照跑，写进去之后读到
  整行；四个线程各攥着两千个节点的结构 parked，主线程造垃圾加
  full_major，放行后四个和都对；四线程各写五十行到 stdout，
  200 行一行不混。
- exit1：main 返回时睡着的 worker 被带走；main 调 Thread.exit 等
  worker 打完、不跑 at_exit。第三个变体见下面的缺口。
- 语料 01_create_join 原样编译运行，输出和原版期望一字不差，
  含嵌套创建和 id 不复用。14_event 编不过，卡在 Printexc.to_string
  还不存在，那不是这条线的缺口，但语料里好几例要用它，合并期得
  先有它才能跑语料。
- 项目模式一个小工程（worker.ml 里开线程）编译运行对。单线程的
  plain 程序循环、自尾递归、List 都对。

## 撞到的真问题

`sys_exit`、`sa_unix_exit` 和 _start 的尾巴发的都是系统调用 60，
那是线程退出，不是进程退出。main 旁边躺着一个睡着的 worker 时直接
返回，进程就活着挂到超时，这是实测的。主线程的每条出路现在走
`ocaml_thr_exit_process`，主线程调 sa_thr_exit 就是 exit_group。
但 worker 调 `exit 7` 还是没有整进程退出可调：at_exit 跑了，
然后只能结束自己并把锁交出去，主线程睡醒后以 0 退出，退出码
丢了。这是 bear 的一格，sys_exit 想要 231，改完这条自动好。
GC 的 fatal 还在调 sys_exit，worker 里致命错误同样会留活口，
一并等那个修复。

另一个读数不是这条线的：fa972af 后端上 `string_of_int 1` 打出
`-1`，主树在同一个后端上也一样，a7cb1c4 上没这事，看着是 peephole
那批的。语料里 string_of_int 到处都是，合并期对拍前得先定后端头。

## 已知没验和没做的

- 22 例语料只跑了 01，其余没跑；GC_EVERY、1MiB 封顶加毒值变体
  只碰了 smoke1。快照没重生成，布局平移加 tick 的 diff 还没核。
- Mutex/Condition 的错误消息、Marshal 拒绝、custom 令牌的比较
  都按探针写了，一例没验。令牌是 kind 84 的 custom 块加计数词。
- Event 的 choose 乒乓、wrap_abort、guard、自 rendezvous 写了没验。
  wrap_abort 套在 choose 外面时每个分支都带一份 handler，这和原版
  的一整份语义可能差一格。poll 失败会触发全部 abort，照的是
  "sync 加 always None"的读法，没探过。
- 3000 次 churn 和 128 个 parked、十万层线程栈没跑。描述符复用和
  64MiB 机器栈是为它们准备的，读数还没拿。
- socket server、epoll、accept/connect/peek/resolve 的放锁只加了
  括号没跑过。通道锁碰单线程 IO 语义的风险还在，IO 和 Unix 旧
  语料一例没跑，这是合并期最该先跑的一批。
- 终结器里拿 mutex、Lazy 没锁、初始化期开线程、ococ 形状都没验。
- 信号表面响亮拒绝，sigmask 和 wait_signal 等信号那一节整体落地。
  ThreadUnix 没做，引用到它现在是驱动不认，不是友好的指路诊断。
- fork 的口子留了 `ocaml_thr_after_fork_child`，重置队列和描述符，
  没人调它，也没验。OCaml 层被消失线程拿着的锁保持锁着，照 pthread。
- Format 的 std_formatter 竞态照设计记为已知偏差，没做同步。
- 单线程性能没量。回边几条指令、apply 一圈一次递减、通道操作一把
  锁加一次 TLS 读，x25519 那种内层循环会看见，读数留性能节。
- 共享可变表的审计（out_channels、cloexec 注册表、子进程表、时区
  缓存）没逐处做，靠的是"切换点之间原子"这条论证。
- 线程数上限没定，spawn 失败抛 Sys_error 带 errno，不同步退化。
