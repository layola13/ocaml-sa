# ocaml-sa

一个新的 OCaml 编译器：把 OCaml 代码编译成 SA，再由 ocaml-sci 后端出
x86-64 ASM。取向类似 OxCaml，不背叛 OCaml 语义地追求性能和可控的低层
表达；区别是中间层和后端全是自己的，整条链路能审计、能差分验证。
定位和路线图见 docs/DESIGN.md，SA 语法笔记见 docs/SA-NOTES.md，
当前读数见 docs/RESULT.md。

## 用法

    ./_build/default/bin/main.exe --version   # ocaml-sa 0.1.2
    dune build
    ./compile.sh prog.ml -o prog   # OCaml -> SA -> ASM -> 可执行文件
    ./test/run_tests.sh             # 和原版 ocaml 差分对拍

后端默认找 ../ocaml-sci-pin53-cf62ab5 的 main.exe（bear-ocaml-asm cf62ab5，seg46-53 逐段连读回收后落 pin，底下含 f4454a7：srem 修复 5dd6ed3、直出 .o 7fc4ec6 加 movsx 0c78d59 和之后的编码器刀，常量传播默认关（开着后端多花约 12s 只换二进制小 81KB，编译优先；depth-2 内联也关着，它在 f4454a7 误编译异常路径，corpus 33/55 段错误），底下是 f8a20a0 的全部——cab27bb 的 fork 家族、信号与内核掩码、描述符基础件、exit_group、pty 子进程 cwd、alloc 快径、TUI 渲染合并和 chan select/yield 语义，加上编译性能链——批量 build-asm 加内容缓存、叶子内联、常量传播、模板数据化、直出 .o 的 U1 解析器），可用 OCAML_SCI 环境变量指别处，但批量模式已经是构建路径的一部分，9449e68 之前的后端会被拆分器响亮拒绝。需要 OCaml 4.14.1、dune 3.14.0，
以及 as 和 ld；scripts/setup-toolchain.sh 是这台机器上的安装步骤，
包括 apt 只用 Azure 源那件小事（cogentco 镜像会卡住，看着像装死了）。

## Hello, world

examples/hello.ml 不只是一行 print_endline：它用了 List.iter、
List.fold_left 和 String.length，所以跑通就说明标准库那条链是真的——
List 是 stdlib/ 下未改一字的官方 4.14.1 源码，由 ocaml-sa 自己编译。

    ./compile.sh examples/hello.ml -o /tmp/hello && /tmp/hello

输出（2026-12-17 亲自编出来跑的，和原版 ocaml 4.14.1 逐字节一致，
退出码 0）：

    Hello, world!
      hello, OCaml!
      hello, SA!
      hello, x86-64!
    greeted 3 names, 13 characters in all

每个示例对应的 SA 一条命令就生成，不用在仓库里存一份会过期的：
编译的中间产物就在输出文件旁边，上面那条命令给出 /tmp/hello.sa
（可读的 SA 文本）和 /tmp/hello.s（后端出的 x86-64 ASM），其余示例
和 --project 也一样，输出叫什么，.sa 就叫什么加 .sa。死代码消除
默认开，所以 .sa 里只有真会跑到的代码：hello 是 5,342 行，
消除前 93,629 行，因为运行时和 vendored 标准库单元先整块编进来、
再按可达性删。想看消除前的全貌给编译器 --no-dce，想看读数给
--dce-stats；想读示例自己的部分，在文件里搜函数名或者 ocaml_init。
这个示例进了 test/run_tests.sh 门禁，每轮都和原版对拍，防止以后烂掉。
其余示例也一样，见下一节。

## 示例

examples/ 里每个已支持的大块至少有一个小而真的程序，带注释，
不是把测试语料改了个名字。单个文件的编法都一样，
`./compile.sh examples/<名字>.ml -o /tmp/<名字> && /tmp/<名字>`；
多文件工程用 `--project`。全部进了 test/run_tests.sh 门禁，
每轮和原版 4.14.1 逐字节对拍，原版和我们的在各自的新目录里跑，
所以 file_io 能真写文件、sys_info 能真读 argv。

| 示例 | 演示什么 | 怎么编 |
|---|---|---|
| hello.ml | List 和 String 的第一口，标准库链是真的 | `./compile.sh examples/hello.ml -o /tmp/hello` |
| strings.ml | String 拆词、拼接、大小写，bytes 原地改 | `./compile.sh examples/strings.ml -o /tmp/strings` |
| arrays.ml | 筛法求素数，排序、fold、二维数组 | `./compile.sh examples/arrays.ml -o /tmp/arrays` |
| records.ml | 记录和元组，mutable 字段、with 副本 | `./compile.sh examples/records.ml -o /tmp/records` |
| expr.ml | 递归变体加解释器：function 模式匹配、关联列表、Let 遮蔽 | `./compile.sh examples/expr.ml -o /tmp/expr` |
| variants.ml | 化简表达式：多态变体、or 模式、as 绑定 | `./compile.sh examples/variants.ml -o /tmp/variants` |
| closures.ml | 捕获、部分应用、管道，两百万次尾调用 | `./compile.sh examples/closures.ml -o /tmp/closures` |
| exceptions.ml | 自定义异常带数据，Fun.protect 保证收尾 | `./compile.sh examples/exceptions.ml -o /tmp/exceptions` |
| refs_and_loops.ml | ref、while、for，Collatz 和原地反转 | `./compile.sh examples/refs_and_loops.ml -o /tmp/refs` |
| floats.ml | 数值积分算 pi，精确打印，Int64 | `./compile.sh examples/floats.ml -o /tmp/floats` |
| labels.ml | 标签参数随便排序，可选参数带默认值 | `./compile.sh examples/labels.ml -o /tmp/labels` |
| cyclic.ml | let rec 的环列表和双向树，物理相等都对 | `./compile.sh examples/cyclic.ml -o /tmp/cyclic` |
| lazy_streams.ml | lazy 无穷流，只算一次的证明，Seq | `./compile.sh examples/lazy_streams.ml -o /tmp/lazy` |
| maps_sets.ml | Map.Make 和 Set.Make，自己写的函子 | `./compile.sh examples/maps_sets.ml -o /tmp/maps` |
| word_count.ml | Hashtbl 数词频，add 叠层和 remove | `./compile.sh examples/word_count.ml -o /tmp/words` |
| marshal.ml | 带环图 Marshal 往返，读回仍是同一批块 | `./compile.sh examples/marshal.ml -o /tmp/marshal` |
| weak_cache.ml | Weak 缓存，冲刷临时键后只剩保活条目 | `./compile.sh examples/weak_cache.ml -o /tmp/weak` |
| unix_sqlite.ml | 长命 sqlite3 子进程，两条 cloexec 管道加哨兵行 | `./compile.sh examples/unix_sqlite.ml -o /tmp/unix_sqlite` |
| unix_server.ml | TCP server 加 client 同程序，accept 前 peek 请求 | `./compile.sh examples/unix_server.ml -o /tmp/unix_server` |
| text_buffer.ml | Buffer 拼乘法表，倍增扩容 | `./compile.sh examples/text_buffer.ml -o /tmp/buffer` |
| file_io.ml | 真 channel 写读、seek、二进制、Digest，自己清理 | `./compile.sh examples/file_io.ml -o /tmp/file_io` |
| sys_info.ml | argv、环境变量、Sys.command，带几个参数跑试试 | `./compile.sh examples/sys_info.ml -o /tmp/sys && /tmp/sys a b` |
| pipeline_cli.ml | 一行管道读文件挑行写回，AI 最常写的形状 | `./compile.sh examples/pipeline_cli.ml -o /tmp/pipe` |
| hello_printf.ml | 用户原样的 Printf 管道版 hello | `./compile.sh examples/hello_printf.ml -o /tmp/hello2` |
| scanf.ml | 格式串当日志解析器，坏行带字符编号单独报 | `./compile.sh examples/scanf.ml -o /tmp/scanf` |
| printf.ml | 对齐表格、整数的各种读法、%a/%t、格式串当值 | `./compile.sh examples/printf.ml -o /tmp/printf` |
| format_boxes.ml | Format 盒子排版，同一棵树三个边距 | `./compile.sh examples/format_boxes.ml -o /tmp/boxes` |
| cli_wc.ml | 小 wc：管道、filter_map、fold 总计 | `./compile.sh examples/cli_wc.ml -o /tmp/wc` |
| cli_csv.ml | CSV 按类汇总，坏行单独报 | `./compile.sh examples/cli_csv.ml -o /tmp/csv` |
| project/ | 三个单元加 .mli，ocamldep 定序 | `./compile.sh --project examples/project -o /tmp/project` |

test/cli/ 还有六个完整的 AI 风格小工具（wc、日志过滤、CSV 汇总、
目录清单、文本替换、词频），门禁里真跑：两边各一个沙盒，
比 stdout、stderr、退出码和跑完的整个目录。

## 现在支持什么

蓝图锁定 OCaml 4.14.1 到 SA，官方 4.14.1 是裁判，现在是朝全量推进的
子集。前端走官方完整类型检查（Typedtree），类型错误保留官方诊断。

语言这边：4.14.1 统一值表示下的整数、浮点、定宽整数、元组、记录、
变体、多态变体、列表、option、result、数组、字符串和 bytes，
模式匹配含守卫、or、as 和异常模式；闭包和高阶函数（捕获、部分应用、
超应用、互递归），标签和可选参数，lazy，真异常和 Fun.protect，
ref、while、for；模块、多文件工程和 .mli、函子、递归模块、
第一类模块，let rec 的环值，绑定运算符（let* / and+，顺序照原版）。尾调用常数栈，互递归和未知闭包的百万级循环也不涨堆。

堆有真收集器了：不移动的 mark-sweep，一段预留地址空间按需提交，
影子栈给精确根，对象起始 bitmap 挡假指针。长跑程序不再有 arena
上限，Printf 矩阵二十万次格式化现在一个进程跑完。Gc 模块给真读数，
OCAML_SA_GC_HEAP_KB / MAX_KB / OFF / POISON / VERBOSE / EVERY 在启动时
读一次，写错了响亮报错。

标准库是映射不是重写。纯值的官方源码未改一字 vendored 在 stdlib/，
由 ocaml-sa 自己编译：List、Seq、Option、Result、Queue、Stack、Bool、
Int、Char、Uchar、Bytes、String、Array、Buffer、Map、Set、Random、
Hashtbl、Filename、In_channel、Out_channel，Printf 和 Format 连同
CamlinternalFormat，还有 Arg、Marshal、Weak、Ephemeron、Obj、Scanf（Scanning 一起）。
Marshal 的流和原版 4.14.1 双向逐字节互通，环和物理共享都对；
闭包只能在同一个 ocaml-sa 程序里往返，原版会响亮拒绝。格式字面量到我们手里已经是构造器树，
所以 GADT 不用特殊照顾；底下几个 C 形状的转换原语是我们的，
浮点打印和 float_of_string 解析都精确舍入，矩阵扫了二十万个位型。
可扩展变体也放开了，type Format.stag += ... 跨单元能用。channel 和 Sys 是真的，
跑在后端 fd 出口上；Digest 的 MD5 映射 sa_std。sweep 枚举官方 .mli
逐个值对拍，覆盖和通过率都印在读数里，见 docs/RESULT.md。

Unix 进来了（0.1.2）：文件和描述符、spawn 进程面、套接字、
select、本地时间都和原版差分对拍，sqlite3 长命子进程是真形状；
但 fork、exec 原地、信号 handler、termios 全状态还没有后端
出口，调用时响亮拒绝或如实记录，清单和偏差见 docs/UNIX-RESULT.md，
给 bear 的出口单在 docs/UNIX-BEAR.md。还没支持的也如实说：
对象和类、Printexc、Threads 都还没进（几条线在并行写）；acosh 一家没有后端出口；
Sys 的信号 handler 也没有，Signal_ignore 只记录处置，
SIGPIPE 还会带走进程，这是当前最要紧的后端缺口。
子集外的一切响亮报错并指出位置，不静默兜底；和原版的已知偏差
用测试锁着，不冒充一致。
