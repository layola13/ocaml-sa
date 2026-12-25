# ocaml-sa

一个新的 OCaml 编译器：把 OCaml 代码编译成 SA，再由 ocaml-sci 后端出
x86-64 ASM。取向类似 OxCaml，不背叛 OCaml 语义地追求性能和可控的低层
表达；区别是中间层和后端全是自己的，整条链路能审计、能差分验证。
定位和路线图见 docs/DESIGN.md，SA 语法笔记见 docs/SA-NOTES.md，
当前读数见 docs/RESULT.md 和 docs/COMPILE-PERF.md。

当前版本 0.1.58（VERSION 文件为准）。已经能把 lion 的 ococ
（0.1.48 约 33 万行 OCaml）全量编译成 x86-64 原生二进制并跑起来：
TUI、serve、API、sqlite 持久化都和原版 OCaml 构建对拍过。下面这条
「快速开始」就是从一台干净机器到编出 ococ 的全流程，照着走应当能通；
走不通的地方就是 bug，请带命令和报错原文回报。

## 快速开始：从零编译 ococ

### 0. 前提和相关仓库

- 机器：x86-64 Linux，本文按 Ubuntu 24.04 写（CI 也是这个环境）。
  内存建议 4 GiB 以上，磁盘预留 5 GiB（克隆、构建缓存、ococ 的
  中间产物和二进制都在里面）。核数不限，少核只是慢：本机约 1.5 核
  配额时 ococ 冷编约 60–90 秒墙钟，多核更快。
- 需要联网克隆三个仓库并装 apt 包。除此之外编译过程不联网。

相关仓库（地址 / 分支 / pin 都写死，改 pin 是有意的提交，不追头）：

| 仓库 | 地址 | 分支 / pin | 用途 |
|---|---|---|---|
| ocaml-sa | https://github.com/layola13/ocaml-sa | main 分支（本文写作时 v0.1.49，提交 d401533） | 本仓库：OCaml → SA 前端 |
| ocaml-sci | https://github.com/layola13/ocaml-sci | bear-ocaml-asm 分支，钉死 81e801cf6f809bbcef576e6a47ba3d8b153c31bc（短号 81e801c） | SA → x86-64 ASM 后端（bear 的线），含 sa_std 出口 |
| ococ | https://github.com/layola13/ococ | 钉死 ab1e441ec2563b51547d6b445a640f67309583fa（0.1.48，稳定版） | 要编译的目标程序（lion 的线） |
| sala | https://github.com/layola13/sala | — | SA 语言本身的仓库；只读参考，构建不需要克隆 |

两个稳定版 ococ 都锁了：0.1.48（ab1e441，上面这条）和 0.1.24
（ff080bfcf794142ae9da713e0fa14945eb7a9479，标签 v2.5.1-0.1.24）。
本文流程用 0.1.48；换 0.1.24 只改第 5 步的 checkout 提交号，
其余命令不变（0.1.24 是 262 个 .ml，0.1.48 是 271 个）。
ococ 的 main 已经走远，不要直接编 main——新版可能带还没接的
external，编不过是预期行为，不是流程坏了。

不用另外克隆的东西：OCaml 4.14.1 标准库源码 vendored 在本仓库
stdlib/（官方源码未改一字），notty 0.2.3
（e035d069370da436f1fc53525c1e16bff3ed687e）和 uutf 1.0.4
（28f8d4437e354f01c59b04dcf6588bfc8b6a1e09）vendored 在 libraries/，
都是 ococ 需要的版本，编译时自动带上，不用 opam。

### 1. 安装依赖

OCaml 版本不是偏好，是蓝图：前端走官方 4.14.1 的 compiler-libs
做类型检查，vendored 标准库和 .cmi 都来自这个版本。装完先验版本，
对不上就停，不要带病往下走。

    sudo apt-get update
    sudo apt-get install -y ocaml libcompiler-libs-ocaml-dev \
      libstdlib-ocaml-dev ocaml-dune binutils python3 git sqlite3
    ocamlc -version    # 必须是 4.14.1
    dune --version     # Ubuntu 24.04 包是 3.14.0
    as --version | head -1
    ld --version | head -1

各包干什么：ocaml 加两个 -dev 包给 compiler-libs 和标准库 .cmi；
ocaml-dune 编前端和后端；binutils 给 as/ld（后端直出 .o 时 as
只处理运行时前奏，ld 负责链接）；python3 跑 compile.sh 的项目
脚本（依赖排序、拆分、缓存）；git 克隆；sqlite3 是 ococ 运行时
的必需依赖，编译本身不用。

如果 apt 卡在某个镜像上不动（看着像装死了），本仓库
scripts/setup-toolchain.sh 是开发机上的装法：它只用 Azure 源装
OCaml 那四个包，其余包照上面补。非 Ubuntu 24.04 的机器：
只要能装到 OCaml 4.14.1（含 compiler-libs）和 dune 3.14.0，
后面步骤一样；版本对不上不在本文保证范围内。

### 2. 克隆并钉版

目录布局有讲究：compile.sh 默认找同级目录
../ocaml-sci-81e801c 下的后端，所以后端克隆时目录名就叫这个，
三个仓库并排放在同一个父目录里。下面的命令在一个 shell 里顺序执行。

    mkdir -p ~/sa-build && cd ~/sa-build
    git clone https://github.com/layola13/ocaml-sa.git
    git clone --filter=blob:none https://github.com/layola13/ocaml-sci.git \
      ocaml-sci-81e801c
    git -C ocaml-sci-81e801c checkout \
      81e801cf6f809bbcef576e6a47ba3d8b153c31bc
    git -C ocaml-sci-81e801c rev-parse HEAD
    # 输出必须是 81e801cf6f809bbcef576e6a47ba3d8b153c31bc
    cat ocaml-sa/VERSION    # 0.1.49 或更新

后端 pin 和 CI（.github/workflows/ci.yml 的 BACKEND_SHA）是同一个
提交，两处一起改。想把后端放别处也可以：编译时设
OCAML_SCI=/path/to/backend/_build/default/bin/main.exe 指过去，
但默认布局不用设任何环境变量。

### 3. 编后端和前端

    cd ~/sa-build/ocaml-sci-81e801c && dune build -j 2
    test -x _build/default/bin/main.exe && echo backend-ok
    cd ~/sa-build/ocaml-sa && dune build -j 2
    ./_build/default/bin/main.exe --version
    # 输出形如：ocaml-sa 0.1.49 (OCaml 4.14.1 to SA)

一个坑写明：compile.sh 只在前端二进制不存在时才自动 dune build。
以后 git pull 拉了新代码，先手动 dune build 再编译，否则跑的还是
旧二进制，--version 对不上 VERSION 就是这个原因。

### 4. 先编 hello 验链路

    cd ~/sa-build/ocaml-sa
    ./compile.sh examples/hello.ml -o /tmp/hello && /tmp/hello

输出（和原版 ocaml 4.14.1 逐字节一致，退出码 0）：

    Hello, world!
      hello, OCaml!
      hello, SA!
      hello, x86-64!
    greeted 3 names, 13 characters in all

hello.ml 用了 List.iter、List.fold_left 和 String.length，
跑通就说明标准库那条链是真的：List 是 stdlib/ 下未改一字的
官方 4.14.1 源码，由 ocaml-sa 自己编译。中间产物就在输出文件
旁边：/tmp/hello.sa 是可读的 SA 文本，/tmp/hello.s 是后端出的
x86-64 ASM。死代码消除默认开，所以 .sa 里只有真会跑到的代码；
想看消除前的全貌给编译器 --no-dce，想看读数给 --dce-stats。

### 5. 编译 ococ

ococ 的形状是 lib/ 下 270 个模块加 bin/main.ml，compile.sh
--project 吃的是一个目录顶层的 .ml/.mli，所以先平铺：lib 文件
一字不改拷过去，bin/main.ml 只去掉两处 Ocaml_opencode_lib.
前缀（那是 dune 的库命名空间，平铺后没有这个包装）。
bin/pty_daemon_main.ml 和 sqrequest 不进主程序，不拷。

    cd ~/sa-build
    git clone --filter=blob:none https://github.com/layola13/ococ.git
    git -C ococ checkout ab1e441ec2563b51547d6b445a640f67309583fa
    git -C ococ rev-parse HEAD
    # 输出必须是 ab1e441ec2563b51547d6b445a640f67309583fa
    mkdir -p ococ-src
    cp ococ/lib/*.ml ococ-src/
    cp ococ/lib/*.mli ococ-src/ 2>/dev/null || true
    sed 's/Ocaml_opencode_lib\.//g' ococ/bin/main.ml > ococ-src/main.ml
    ls ococ-src/*.ml | wc -l    # 0.1.48 是 271

然后全量编译。--separate 是分离链接（前端和死代码消除仍看全
程序，切口在后端汇编段），大程序都走这条；OCAML_SA_JOBS 是
并行度，默认 4，核少或内存紧的机器设 2。

    cd ~/sa-build/ocaml-sa
    OCAML_SA_JOBS=2 ./compile.sh --separate --project ~/sa-build/ococ-src \
      -o ~/sa-build/opencode
    ls -l ~/sa-build/opencode

预期：退出码 0，产物是约 78 MB 的 x86-64 可执行文件（strip 后
略小，体积优化排在正确性和编译性能之后，还没做）。编译期间
后端可能打 fn-size 警告（单个生成函数超过 2000 行的警告线；
5000 是报错线，前端拆分器保证不越报错线），警告不等于失败，
看退出码和产物。冷编时间随机器浮动，量级是一到三分钟；
再跑同一条命令是增量编译，没改代码时几秒内结束，改一个文件
只重编受影响的块。

### 6. 运行验证

    mkdir -p ~/sa-build/smoke-home
    HOME=~/sa-build/smoke-home ~/sa-build/opencode --help | head -5
    HOME=~/sa-build/smoke-home ~/sa-build/opencode --version

--help 输出里应有 opencode-fast 0.1.48 字样，--version 正常
打印版本，两条退出码都是 0。用新鲜 HOME 是为了不碰你已有的
ococ 配置和缓存。直接运行 ~/sa-build/opencode 进 TUI；
serve 模式首跑要联网拉模型目录、建 sqlite 库，那是 ococ
自己的运行时行为，不在编译验收范围内。运行时依赖照 ococ
自己的检查走：sqlite3 必需，curl、git、rg 等可选；二进制
本身是 ld 直链的，不依赖 libc。

已知缺口如实写：只有主二进制，没有 sqrequest（ococ 的压缩
响应解压 decode_dl 在 sqrequest 里，SA 侧还没做，压缩响应
路径是明确缺口）；回溯记录（backtrace）还没接，Printexc
不打印假帧。编得过、跑得起、和原版对拍过的是上面这些，
没验过的外部网络路径（真模型 API、OAuth 等）不在本文承诺里。

### 7. 跑门禁（可选）

    cd ~/sa-build/ocaml-sa && ./test/run_tests.sh

和原版 OCaml 4.14.1 差分对拍：语料、示例、Unix、Threads、
信号、GC、Marshal 互通等，stdout/stderr/退出码逐字节比。
全量跑一轮在小机器上是十几分钟量级，CI 里同一条命令。
最后一行形如 N passed, 0 failed（N 随版本涨，0.1.49 时 229）。

## 用法速查

    ./compile.sh prog.ml -o prog              # 单文件：OCaml -> SA -> ASM -> 可执行文件
    ./compile.sh --project DIR -o prog        # 多文件工程（DIR 顶层 .ml/.mli，ocamldep 定序）
    ./compile.sh --separate --project DIR -o prog   # 大程序用分离链接
    ./_build/default/bin/main.exe --version   # 前端版本

项目模式下 .mli 接口不匹配报的是官方诊断：stock ocamlc 先写
.cmi，我们的编译器再用 compiler-libs 类型检查每个实现
（代码生成需要 Typedtree），按依赖序链成一份 SA。
常用环境变量：OCAML_SCI（后端路径）、OCAML_SA_JOBS（并行度，
默认 4）、OCAML_SA_TIMING=1（每段计时）、OCAML_SA_NO_CACHE=1
（关两级缓存，量冷编时用）。后端开关 SA_NO_CONSTPROP=1 和
SA_INLINE_DEPTH2=0 由 compile.sh 默认设好（原因写在脚本注释
里），不要随手改，改了读数和正确性口径都变。

## 冷编译与热编译（增量缓存）

后端用 bear 的哪条线：ocaml-sci 仓库 `bear-ocaml-asm` 分支，钉死
`81e801cf6f809bbcef576e6a47ba3d8b153c31bc`（短号 81e801c），和
compile.sh 默认路径、CI 的 BACKEND_SHA 三处一致，不追分支头。
克隆目录名就叫 `ocaml-sci-81e801c` 并与本仓库并排（见上面第 2 步），
compile.sh 默认找 `../ocaml-sci-81e801c/_build/default/bin/main.exe`；
放别处用 `OCAML_SCI=/path/to/main.exe` 指过去。

冷编译（无缓存、全量）：

    OCAML_SA_JOBS=2 ./compile.sh --separate --project DIR -o prog
    # 量真冷编：OCAML_SA_NO_CACHE=1 同上（关两级缓存）

热编译（增量）：同一条命令原样再跑就是增量，不用加开关。前端
unit-cache（OCaml→SA 按单元缓存）+ shape 门控 DCE 复用/segment
拼接 + 后端 chunk 缓存默认全开，缓存落在输出旁的 `.unit-cache`、
`.backend-cache` 等目录；改一个文件只重编受影响的单元和 chunk，
没改代码的 noop 只走校验和链接。关缓存用 `OCAML_SA_NO_CACHE=1`，
每段计时用 `OCAML_SA_TIMING=1`。

读数（2026-12-24/25，本机约 1.5 核共享格子、Ubuntu 24.04，
ococ 0.1.187 全量工程，墙钟；负载会影响，量级参考）：

| 场景 | 读数 | 口径 |
|---|---|---|
| 冷编译 | jobs=2 约 89s，jobs=1 约 107s | 全量无缓存；后端 batch 约 41.6s 墙、前端 worker 约 38.7s CPU 是大头 |
| 热编译真改 | 约 0.95s | 改一个叶子文件（真改代码不是改注释）再跑同一条命令，jobs=2 |
| 热编译 noop | 约 0.27s | 不改代码原样再跑 |

两档后端开关的区别（都经环境变量传给 bear 后端）：

- density 默认档：compile.sh 默认设 `SA_SLOT_SHARE=1
  SA_IMM32_MOV=1 SA_NO_INLINE=1`（另有 `SA_NO_CONSTPROP=1`、
  `SA_INLINE_DEPTH2=0`，原因在脚本注释里）。这是日常编译和冷/热
  读数的档，编译快、体积较大（ococ 192 上 strip 约 103.7MB）。
- regalloc 发布档：手动 `SA_REGALLOC=1` opt-in，默认永不开。
  体积小得多（ococ 192 上约 69.4MB，整栈组合约 56.1MB），但冷编
  慢约一倍量级（separate 约 221.6s），只适合发包时用；帧读数
  不差于 density。发包前要补齐正确性 gate，不要拿它当日常档。

bear 的定义级增量缓存（defcache）还在他那边 opt-in 验证，
没有进 pin、不是默认路径；上面 0.95s 的热编译是前端增量
（unit-cache + shape DCE 复用）加现有后端 chunk 缓存的读数，
不依赖 defcache。defcache 合并进 pin 后会在这里更新口径。

## 示例

examples/ 里每个已支持的大块至少有一个小而真的程序，带注释，
不是把测试语料改了个名字。单个文件的编法都一样，
./compile.sh examples/<名字>.ml -o /tmp/<名字> && /tmp/<名字>；
多文件工程用 --project。全部进了 test/run_tests.sh 门禁，
每轮和原版 4.14.1 逐字节对拍，原版和我们的在各自的新目录里跑，
所以 file_io 能真写文件、sys_info 能真读 argv。

| 示例 | 演示什么 | 怎么编 |
|---|---|---|
| hello.ml | List 和 String 的第一口，标准库链是真的 | ./compile.sh examples/hello.ml -o /tmp/hello |
| strings.ml | String 拆词、拼接、大小写，bytes 原地改 | ./compile.sh examples/strings.ml -o /tmp/strings |
| arrays.ml | 筛法求素数，排序、fold、二维数组 | ./compile.sh examples/arrays.ml -o /tmp/arrays |
| records.ml | 记录和元组，mutable 字段、with 副本 | ./compile.sh examples/records.ml -o /tmp/records |
| expr.ml | 递归变体加解释器：function 模式匹配、关联列表、Let 遮蔽 | ./compile.sh examples/expr.ml -o /tmp/expr |
| variants.ml | 化简表达式：多态变体、or 模式、as 绑定 | ./compile.sh examples/variants.ml -o /tmp/variants |
| closures.ml | 捕获、部分应用、管道，两百万次尾调用 | ./compile.sh examples/closures.ml -o /tmp/closures |
| exceptions.ml | 自定义异常带数据，Fun.protect 保证收尾 | ./compile.sh examples/exceptions.ml -o /tmp/exceptions |
| refs_and_loops.ml | ref、while、for，Collatz 和原地反转 | ./compile.sh examples/refs_and_loops.ml -o /tmp/refs |
| floats.ml | 数值积分算 pi，精确打印，Int64 | ./compile.sh examples/floats.ml -o /tmp/floats |
| labels.ml | 标签参数随便排序，可选参数带默认值 | ./compile.sh examples/labels.ml -o /tmp/labels |
| cyclic.ml | let rec 的环列表和双向树，物理相等都对 | ./compile.sh examples/cyclic.ml -o /tmp/cyclic |
| lazy_streams.ml | lazy 无穷流，只算一次的证明，Seq | ./compile.sh examples/lazy_streams.ml -o /tmp/lazy |
| maps_sets.ml | Map.Make 和 Set.Make，自己写的函子 | ./compile.sh examples/maps_sets.ml -o /tmp/maps |
| word_count.ml | Hashtbl 数词频，add 叠层和 remove | ./compile.sh examples/word_count.ml -o /tmp/words |
| marshal.ml | 带环图 Marshal 往返，读回仍是同一批块 | ./compile.sh examples/marshal.ml -o /tmp/marshal |
| weak_cache.ml | Weak 缓存，冲刷临时键后只剩保活条目 | ./compile.sh examples/weak_cache.ml -o /tmp/weak |
| printexc.ml | 自定义异常打印机；回溯没记录就明说，不印假帧 | ./compile.sh examples/printexc.ml -o /tmp/printexc |
| unix_sqlite.ml | 长命 sqlite3 子进程，两条 cloexec 管道加哨兵行 | ./compile.sh examples/unix_sqlite.ml -o /tmp/unix_sqlite |
| unix_server.ml | TCP server 加 client 同程序，accept 前 peek 请求 | ./compile.sh examples/unix_server.ml -o /tmp/unix_server |
| text_buffer.ml | Buffer 拼乘法表，倍增扩容 | ./compile.sh examples/text_buffer.ml -o /tmp/buffer |
| file_io.ml | 真 channel 写读、seek、二进制、Digest，自己清理 | ./compile.sh examples/file_io.ml -o /tmp/file_io |
| sys_info.ml | argv、环境变量、Sys.command，带几个参数跑试试 | ./compile.sh examples/sys_info.ml -o /tmp/sys && /tmp/sys a b |
| pipeline_cli.ml | 一行管道读文件挑行写回，AI 最常写的形状 | ./compile.sh examples/pipeline_cli.ml -o /tmp/pipe |
| hello_printf.ml | 用户原样的 Printf 管道版 hello | ./compile.sh examples/hello_printf.ml -o /tmp/hello2 |
| scanf.ml | 格式串当日志解析器，坏行带字符编号单独报 | ./compile.sh examples/scanf.ml -o /tmp/scanf |
| printf.ml | 对齐表格、整数的各种读法、%a/%t、格式串当值 | ./compile.sh examples/printf.ml -o /tmp/printf |
| format_boxes.ml | Format 盒子排版，同一棵树三个边距 | ./compile.sh examples/format_boxes.ml -o /tmp/boxes |
| cli_wc.ml | 小 wc：管道、filter_map、fold 总计 | ./compile.sh examples/cli_wc.ml -o /tmp/wc |
| cli_csv.ml | CSV 按类汇总，坏行单独报 | ./compile.sh examples/cli_csv.ml -o /tmp/csv |
| project/ | 三个单元加 .mli，ocamldep 定序 | ./compile.sh --project examples/project -o /tmp/project |

test/cli/ 还有六个完整的 AI 风格小工具（wc、日志过滤、CSV 汇总、
目录清单、文本替换、词频），门禁里真跑：两边各一个沙盒，
比 stdout、stderr、退出码和跑完的整个目录。

## 现在支持什么

蓝图锁定 OCaml 4.14.1 到 SA，官方 4.14.1 是裁判。前端走官方
完整类型检查（Typedtree），类型错误保留官方诊断。子集外的一切
响亮报错并指出位置，不静默兜底；和原版的已知偏差用测试锁着，
不冒充一致。

语言这边：4.14.1 统一值表示下的整数、浮点、定宽整数、元组、
记录、变体、多态变体、列表、option、result、数组、字符串和
bytes，模式匹配含守卫、or、as 和异常模式；闭包和高阶函数
（捕获、部分应用、超应用、互递归），标签和可选参数，lazy，
真异常和 Fun.protect，ref、while、for；模块、多文件工程和
.mli、函子、递归模块、第一类模块、对象和类，let rec 的环值，
绑定运算符（let* / and+，顺序照原版）。尾调用常数栈。

堆有真收集器：不移动的 mark-sweep，影子栈给精确根。
OCAML_SA_GC_HEAP_KB / MAX_KB / OFF / POISON / VERBOSE / EVERY
在启动时读一次，写错了响亮报错。Gc 模块给真读数；
generational 控制（Gc.get/set 一类）响亮拒绝，不假装。

标准库是映射不是重写。纯值的官方源码未改一字 vendored 在
stdlib/，由 ocaml-sa 自己编译，覆盖 ococ 需要的面（sweep 枚举
官方 .mli 逐个值对拍，覆盖和通过率见 docs/RESULT.md）；
系统和字节原语映射后端 sa_std，薄适配层补表示和语义差。
Marshal 的流和原版 4.14.1 双向逐字节互通，环和物理共享都对；
闭包只能在同一个 ocaml-sa 程序里往返，原版会响亮拒绝。
浮点打印和 float_of_string 解析都精确舍入。

Unix、信号、Threads 都进来了：文件和描述符、spawn/fork、
套接字、select、pty、信号 handler、真线程，都和原版差分对拍，
ococ 的 TUI 和 serve 就是在这一层上跑的。还没做的如实说：
Bigarray、Str、Dynlink、Graphics 没做；回溯记录没接
（Printexc 不印假帧）；Stack_overflow 还抓不住；
ococ 的 sqrequest（decode_dl）没做。细节和偏差清单见
docs/UNIX-RESULT.md、docs/THREADS-RESULT.md、
docs/NOTTY-PRINTEXC-RESULT.md。

## 仓库里有什么

- bin/ 前端本体（单个 main.ml，生成 SA 的全部逻辑）
- compile.sh 一条命令入口：单文件、--project、--separate
- stdlib/ vendored 官方 4.14.1 标准库源码（未改一字）
- libraries/ vendored notty / uutf（见 libraries/README.md）
- examples/ 示例（只交 .ml，.sa 一条命令生成，不存过期副本）
- test/ 差分门禁：语料、负例、Unix/Threads/信号/GC/Marshal 等
- scripts/ 项目脚本（依赖排序、拆分、缓存）和工具链安装
- docs/ 设计、SA 笔记、编译性能账本和各节读数
- .github/workflows/ CI 门禁（ci.yml）和 ococ 实验发包
  （ococ-release.yml，钉版和本文同一套）

版本和发包：每个新功能或改进升 0.1.x，包发到 GitHub release
标签。抬后端 pin、换 ococ 基线都是有意提交，读数写进提交
信息，不悄悄追头。
