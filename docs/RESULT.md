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
