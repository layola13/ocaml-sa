# Changelog

版本号从 0.1.0 起，每新增一个特性或改进递增 0.1.x 的 x。发包在
GitHub release tag。读数都来自 test/run_tests.sh 的差分门禁，
裁判是原版 OCaml 4.14.1，细节见 docs/RESULT.md。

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
