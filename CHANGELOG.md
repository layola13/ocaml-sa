# Changelog

版本号从 0.1.0 起，每新增一个特性或改进递增 0.1.x 的 x。发包在
GitHub release tag。读数都来自 test/run_tests.sh 的差分门禁，
裁判是原版 OCaml 4.14.1，细节见 docs/RESULT.md。

## 0.1.2 — Unix

- Unix 单元进来，覆盖 ococ 主代码用到的每个小写 Unix 名字。
  stdlib/unix.ml 是我们自己写的（官方单元两百个 caml_unix_*
  external 会在声明处拒绝），签名仍是原版 4.14.1 unix.cmi，
  类型和诊断都是官方的。只在程序提到 Unix/UnixLabels 时编入。
- 真的：文件/描述符全表面和真 errno、stat 纳秒、spawn 进程面
  加子进程表、真环境和 close-on-exec、TCP/Unix 套接字、select、
  DNS、本地时间（TZif 解析，DST 两边和原版逐字段一致）。
  长命 sqlite3 子进程端到端跑通，示例 unix_sqlite.ml。
- 响亮拒绝不假装：fork、exec 家族、setsid、信号 handler、alarm、
  lockf、mkfifo、umask 等调用时 Failure 点名缺的出口；
  map_file、信号掩码、pause、itimers、setuid 一家、recvfrom/
  sendto 等二十个值编译期拒绝并指向 docs/UNIX-BEAR.md。
- 已知偏差写实：管道是 socketpair 仍双向（语料 known-fail 一例）、
  套接字错误名按上下文猜、SIGPIPE 还杀进程、termios 只有
  cooked/raw 两态。给 bear 的出口单按 SIGPIPE、fork/exec、
  spawn、原始套接字排序，见 docs/UNIX-BEAR.md。
- 门禁加 test/run_unix.py 二十例差分（19 过、1 known-fail），
  语料加 87_unix，示例加 unix_sqlite/unix_server。

## 0.1.1 — Marshal、Weak、终结器、CI

- Marshal 和原版 4.14.1 双向互通：两边写出的流逐字节相同，
  环和物理共享都对。闭包只能在同一个 ocaml-sa 程序里往返，
  原版会以 unknown code module 响亮拒绝我们的闭包字节，
  这是如实记下的边界，不是假装。
- Weak、Ephemeron、Gc.finalise / finalise_last / finalise_release
  和 alarms 接进标记器。没关的输入 channel 漏 fd 那笔账还了。
- 官方 weak.ml、ephemeron.ml、marshal.ml、obj.ml 未改一字
  vendored；示例加了 marshal.ml 和 weak_cache.ml。
- GitHub Actions CI 上线：干净 runner 装 OCaml 4.14.1、构建钉住
  提交的 bear 后端、跑全量门禁。后端钉住是有意的，升级是
  一次带着复测读数的提交。
- 编译器有了 --version，仓库根有 VERSION。

已知边界：Marshal 运行时还编在每个程序里，快照因此涨了，
死代码消除单独一节处理；未知 custom 块读不了，响亮拒绝。

## 0.1.0 — 第一版基线（GC 节）

语言核心到 GC 的完整链路：官方 Typedtree 前端，4.14.1 统一
值表示，闭包、真异常、标签参数、lazy、多态变体、模块和多文件
工程、函子；标准库以 vendored 官方源码加原语表为主，Printf/
Format/Arg、IO/Sys、Map/Set/Hashtbl 都在，sweep 逐值对拍；
不移动 mark-sweep GC 加影子栈，长跑不再有 arena 上限。
164 项门禁全过。还没的：对象、环值、Scanf、Unix、死代码消除。
