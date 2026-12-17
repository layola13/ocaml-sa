# ocaml-sa RESULT（2026-12-17 开工）

目标：全新编译器，把 OCaml 代码编译成 SA 代码，再用 ocaml-sci 后端到 x86-64 ASM。
本地工程 ~/workspace/projects/ocaml-sa，不加远端、不推送。ocaml-sci 只当后端和裁判，不改它。

## 第一小节：吃透 SA（完成）

- 产物：docs/SA-NOTES.md，每条结论标了 sala 文档或 ocaml-sci 代码出处。
- 关键发现：SA 没有结构化控制流，前端要自己降基本块；ephemeral 标量无所有权义务
  （实现现状，sala 文档的仿射说法对标量不成立）；字符串只有 @const 全局形态；
  panic(2) 退出码实测 130，不能模拟异常退出码；sa_std 契约在 sci 仓，本机未克隆，
  第一版走自包含 sa_print_bytes extern。
- 冒烟：examples/smoke.sa 手写递归 fib 加递归打印 i64，check OK 56 instructions，
  build-asm 后 as/ld 运行输出 610 和 -42，退出码 0。
- sala 仓只读了文档文本，没有运行它任何脚本。

## 第二小节：最小编译器切片（进行中）

支持的子集：63 位整数算术（+ - * / mod、位运算、移位、abs、min_int/max_int）、
比较、真短路 && 和 ||、not、let 与遮蔽、顶层函数、递归和互递归、
自尾调用优化（参数重赋值加 jmp，常数栈）、if 表达式、顺序执行、
print_int、字面量 print_string/print_endline（含 ^ 常量折叠）、print_newline。
前端是官方 compiler-libs 的 Parse.implementation 加 Parsetree 代码生成，
DESIGN.md 写了什么时候必须换 Typedtree。

读数：./test/run_tests.sh 是 15 passed、0 failed。10 个语料程序和原版
ocaml 4.14.1 逐字节对拍标准输出并比退出码，5 个负例验具体诊断和位置
（变体类型定义、高阶函数、动态字符串、部分应用、模块限定名），
合法对照组就是语料本身，所以全拒绝的编译器过不了。完整输出在
test/last-run.txt，生成的 .sa 在 test/_work/。

施工中撞到的真问题：sum_to 100000 第一次跑直接 segfault，SA 后端的帧
加上 8MB 栈撑不住深递归。这不是能绕的，OCaml 保证尾递归常数栈，
所以我把自尾调用优化做了，语料也加码到 sum_to 1000000，过了。

还没做的，按 DESIGN.md 路线图排：Typedtree 前端；堆值（字符串、元组、
变体、列表）和它带来的所有权释放插入；闭包；模块与 dune 工程级编译；
异常、refs、浮点、标准库子集。已知偏差两个：除零是 SA panic（退出码
130），不是 OCaml 的 Division_by_zero 异常；互递归尾调用还涨栈。

中继：第一小节汇报 id 59724，第二小节 id 59729。本地提交 e457848、5a8abfb。没收到改线派单。

## 第三小节：Typedtree 前端加标量基础语法（完成）

蓝图已由用户锁定为 OCaml 4.14.1 到 SA：官方 4.14.1 的解析、类型检查
和运行时语义是裁判，对拍固定拿本机 4.14.1 比。节次先基础语法、
后标准库，DESIGN.md 的路线图按这个重排过，每节标了前置条件。

这一节朝 4.14.1 全量推进的是前端地基和标量语法：

- 前端走完整官方类型检查（Typemod.type_implementation），代码生成走
  Typedtree。类型错误和未绑定名字保留官方诊断原文。
- 类型真用上了：名字按 Path/Ident 解析，用户 (+) 和 Stdlib.(+) 分得开，
  语料 11_typed 专门验了遮蔽；比较、min/max、compare 按操作数类型选路，
  bool/char/unit 一条指令，字符串结构比较响亮拒绝；函数签名从类型里
  分解逐个验；类型缩写和 open 免费；类型变量擦除成 i64 字，前提是
  堆值在每个边界都被拦住，堆值进来要重审这条。
- 基础语法增量：标量 match（常量、或模式含字符范围、as、when 守卫、
  function 多案例，尾位置自尾调用照样降跳转）、while、for 到和倒数
  （界只求值一次，循环到 max_int 不回绕）、本地标量 ref 加 !、:=、
  incr/decr、assert、char 和 print_char、ignore、succ/pred、物理相等。
- 撞到的真问题：SA 普通赋值消费源寄存器，match 守卫落空后被审值
  已被移走，Referee 报 UseAfterMove。寄存器复制现在全走 add 0，
  原因写在代码注释里。旧负例 n4（print_int (add 1)）其实是类型错误，
  官方类型检查先拦了，我把它换成类型合法的部分应用，继续验我们
  自己的诊断。

读数：./test/run_tests.sh 是 23 passed、0 failed，原有 15 项一项没退。
13 个语料和本机 OCaml 4.14.1 逐字节对拍标准输出并比退出码；10 个负例
分两族，我们的 unsupported 诊断验具体文本和行列号，官方类型诊断
（类型错误、未绑定名字）验原文和官方位置格式。合法对照组就是语料。
证据在 test/last-run.txt 和 test/_work/。

离 4.14.1 全量还差的大块，按节次排：堆值和模式匹配的堆那半（元组、
记录、变体、列表、option）、动态字符串、闭包和高阶函数、异常、
逃逸的可变状态和数组、浮点、模块和工程级编译、标签参数与多态变体
和对象那一档；标准库整块在基础语法之后，现在只有 Stdlib 运算符和
打印的常用面。已知偏差：除零、match 落空、assert 失败现在都是 SA
panic，不是 OCaml 的真异常；互递归尾调用还涨栈。

下一节是堆值地基，前置是堆模型裁决。我实测了 Referee 的三条约束
（alloc 根不释放报 MemoryLeak、return ptr 合法、循环内 alloc 豁免），
把精确释放、arena、运行时 GC 三个候选加约束送 muse 裁了，中继消息
59753，我的倾向是 arena 起步、分配走统一运行时入口、布局从第一天
按 4.14.1 块头，GC 以后换入不动前端。

本节提交 e52a5cd4a35839ea4e418f9264b5dfd8939ecb14 已用 GitHub fine
token 的 Git Data API 推送到 layola13/ocaml-sa 的 main，ls-remote
回读远端头与本地一致。本行所在的收尾提交随后同法推送并核头，
最终头以远端为准。
