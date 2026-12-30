# ocaml-sa

一个新的 OCaml 编译器：把 OCaml 代码编译成 SA，再由 ocaml-sci 后端出
x86-64 ASM。取向类似 OxCaml，不背叛 OCaml 语义地追求性能和可控的低层
表达；区别是中间层和后端全是自己的，整条链路能审计、能差分验证。
定位和路线图见 docs/DESIGN.md，SA 语法笔记见 docs/SA-NOTES.md。
当前面看下面「现在支持什么」一节；docs/RESULT.md 是各节完成时的
历史读数总账，docs/COMPILE-PERF.md 是编译时间历史账，都不是当前口径。

当前版本 0.1.58（VERSION 文件为准，前端版本号；ococ SA 安装包
另走 v0.1.x release 标签，当前 v0.1.87）。已经能把 lion 的 ococ
（0.1.194，约 45 万行 OCaml）全量编译成 x86-64 原生二进制并跑起来：
TUI、serve、API、sqlite 持久化都和原版 OCaml 构建对拍过。下面这条
「快速开始」就是从一台干净机器到编出 ococ 的全流程，照着走应当能通；
走不通的地方就是 bug，请带命令和报错原文回报。只想用不想编：
直接下 release 的 tar.xz，ococ 和 sqrequest 原名同级放好即可。

## 快速开始：从零编译 ococ

### 0. 前提和相关仓库

- 机器：x86-64 Linux，本文按 Ubuntu 24.04 写（CI 也是这个环境）。
  内存建议 4 GiB 以上，磁盘预留 5 GiB（克隆、构建缓存、ococ 的
  中间产物和二进制都在里面）。核数不限，少核只是慢：本机约 1.5 核
  配额时 ococ 194 冷编约 3–5 分钟墙钟，多核更快。
- 需要联网克隆三个仓库并装 apt 包。除此之外编译过程不联网。

相关仓库（地址 / 分支 / pin 都写死，改 pin 是有意的提交，不追头）：

| 仓库 | 地址 | 分支 / pin | 用途 |
|---|---|---|---|
| ocaml-sa | https://github.com/layola13/ocaml-sa | main 分支 | 本仓库：OCaml → SA 前端，含 patches/ 补丁集 |
| ocaml-sci | https://github.com/layola13/ocaml-sci | bear-ocaml-asm 分支，钉死 81e801cf6f809bbcef576e6a47ba3d8b153c31bc（短号 81e801c） | SA → x86-64 ASM 后端（bear 的线），含 sa_std 出口 |
| ococ | https://github.com/layola13/ococ | 钉死 054bc18c9debd03d5da9062392bb08bc07ab75b9（0.1.194，tag v2.6.6-0.1.194） | 要编译的目标程序（lion 的线） |
| sala | https://github.com/layola13/sala | — | SA 语言本身的仓库；只读参考，构建不需要克隆 |

ococ 的 main 已经走远，不要直接编 main——新版可能带还没接的
external，编不过是预期行为，不是流程坏了。只编钉死的 0.1.194，
且必须打本仓库 patches/komodo194-v75.patch（21 个文件：启动/goal 懒加载/
帧/TLS/锁修复集）并跑 patches/catalog-raw-194.py 去 catalog 双份
（第 5 步），再配同级 sqrequest（第 6 步）。漏任何一件，
编出来的都不是发包的程序。

**警告：不要照旧版 README 编 0.1.48 裸编。** 那条配方
（ab1e441 平铺直编、无补丁、无 sqrequest）已退役，实测形状是：
大 HOME / 多 MCP 下启动 10–30 秒量级（后端 select 等待者自旋、
stats 全历史双扫、wellknown 同步两跳串行叠加，干净 HOME 不触发
所以冒烟看不出来），且没有 sqrequest 时发消息走 curl 子进程
兜底、压缩响应路径缺失，表现为发消息卡。0.1.48/0.1.24 只作
历史对照，不再是可安装版本。

不用另外克隆的东西：OCaml 4.14.1 标准库源码 vendored 在本仓库
stdlib/（官方源码未改一字，unix/thread 等 6 件自写除外，
见 stdlib/README.md），notty 0.2.3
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
    cat ocaml-sa/VERSION    # 0.1.58 或更新

后端 pin 和 CI（.github/workflows/ci.yml 的 BACKEND_SHA）是同一个
提交，两处一起改。想把后端放别处也可以：编译时设
OCAML_SCI=/path/to/backend/_build/default/bin/main.exe 指过去，
但默认布局不用设任何环境变量。

### 3. 编后端和前端

    cd ~/sa-build/ocaml-sci-81e801c && dune build -j 2
    test -x _build/default/bin/main.exe && echo backend-ok
    cd ~/sa-build/ocaml-sa && dune build -j 2
    ./_build/default/bin/main.exe --version
    # 输出形如：ocaml-sa 0.1.58 (OCaml 4.14.1 to SA)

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
x86-64 ASM。死代码消除默认 full（OCAML_SA_DCE=full）：不可达整项、函数内
死行和影子帧改写全开，所以 .sa 里只有真会跑到的代码。
OCAML_SA_DCE=std 只做标准整项可达性（活项整项保留），
OCAML_SA_DCE=no / --no-dce 关闭；OCAML_SA_NO_DCE=1 是关闭的
别名，但只在 OCAML_SA_DCE 未设时生效（=0 不关，已设 DCE 时以
DCE 为准）；未知 DCE 值响亮退出，不静默换档。编译器同名开关
--dce=full|std|no。想看读数给 --dce-stats。

### 5. 编译 ococ（0.1.194 + komodo 补丁）

ococ 的形状是 lib/ 下 303 个模块加 bin/main.ml，compile.sh
--project 吃的是一个目录顶层的 .ml，所以先平铺。平铺不是
cp 那么简单：要去 Ocaml_opencode_lib. 前缀、剔 c_flags.ml，
并把 ocaml-sa 没有原语行的 external 换成 POSIX 语义桩
（gc_policy、Gc.Memprof 等 30 处）。这一步收在
patches/flatten-ococ194.sh 里，脚本会核 ococ 的 HEAD 必须是
钉死提交；产物就是补丁的 pristine 基线。随后打补丁：

    cd ~/sa-build
    git clone --filter=blob:none https://github.com/layola13/ococ.git
    git -C ococ checkout 054bc18c9debd03d5da9062392bb08bc07ab75b9
    git -C ococ rev-parse HEAD
    # 输出必须是 054bc18c9debd03d5da9062392bb08bc07ab75b9
    ocaml-sa/patches/flatten-ococ194.sh ococ ococ-src
    ls ococ-src/*.ml | wc -l    # 304
    cd ococ-src && patch -p1 < ../ocaml-sa/patches/komodo194-v75.patch
    cd ~/sa-build
    python3 ocaml-sa/patches/catalog-raw-194.py ococ-src

补丁必须干净应用（21 个文件，0 FAILED）；有 reject 说明
基线不对，停下来查 checkout，不要手工糊。补丁内容是发包
程序和上游 194 的全部差：catalog 缓存、wellknown 锁外网络、
stats SQL 快路径、消息批量 part 查询、timing 聚合、帧/keybind
适配、TLS seam 等。

打完补丁再跑 catalog-raw-194.py（体积刀，2026-12-25 落位）：
删 catalog 双份——catalog_snapshot.ml 的 bundled snapshot blob
stub 化，唯一 bundled 副本只剩 catalog_marshal.ml 的 raw Marshal
payload（去 base64，schema/digest/shape/count 校验保留），
openapi/web_shell 的 gzip 同样 raw 嵌入。脚本原地改 ococ-src，
任一锚点或哈希对不上就响亮失败，二次运行也响亮失败（不幂等，
防重复套）；正常输出 TOTAL blob save = 1100385。lion 若更新
catalog snapshot，payload md5 断言会先炸：先在上游侧重新生成
catalog_marshal.ml 再更新脚本里钉死的哈希，不要盲目改哈希放行。
这一步漏跑编得过、跑得起，只是二进制多约 1.12 MB 且 catalog
存两份——发包口径以跑过为准。

然后全量编译。--separate 是分离链接（前端和死代码消除仍看全
程序，切口在后端汇编段），大程序都走这条；OCAML_SA_JOBS 是
并行度，默认 4，核少或内存紧的机器设 2。density 是默认档
（compile.sh 默认开关），发包同档。

    cd ~/sa-build/ocaml-sa
    SA_CLEAR_OUTLINE=1 OCAML_SA_JOBS=2 ./compile.sh --separate \
      --project ~/sa-build/ococ-src -o ~/sa-build/ococ
    strip ~/sa-build/ococ
    ls -l ~/sa-build/ococ

预期：退出码 0，strip 后约 84.8 MB 的 x86-64 可执行文件
（density 默认档；另有 regalloc 整栈实验档 v0.1.87：
SA_NO_INLINE/SLOT_SHARE/IMM32_MOV/REGALLOC/XMM15_ZERO/
FUNCTION_SECTIONS/CLEAR_OUTLINE=1 + ld.lld --icf=all
--gc-sections，后端异常检查 cmp-mem 融合、bool tag 融合、
tick dec-mem（默认开，SA_EXN_CHECK/SA_BOOL_TAG/
SA_TICK_DEC_MEM=0 可关）+ 前端条件上下文生成（比较直接
br 原始 0/1、不物化 bool）+ float 未装箱（raw 表达式链、
局部 float let、标量替换 float ref，OCAML_SA_NO_FLOAT_UNBOX=1
可关；floatloop 合并后同机中位 8.88 ns/轮对关 53.27、原版
1.38，load 约 2.5）+ 捕获闭包 exact 直调（supplied 前缀
补全调用免 apply_general，OCAML_SA_NO_CLOSURE_EXACT=1 可关；
closure 中位 33.55/min 19.65 ns/轮对关 56.35/54.05、原版
5.11/4.87，中位受并行负载污染），strip 34,940,888 B
（v0.1.86 35,095,368 B，-154,480 B），冷编 separate
257.43s、总墙钟 402s jobs=2、372 objects 0 direct-o
fallback（load 约 3-4，不进趋势），loopback TLS 5 轮中位
0.147s/复测 0.159s 对同场 v0.1.86 的 0.130s/0.156s
（load 约 3，中性），干净 HOME 首帧 0.266s 对同场
v0.1.86 的 0.388s；整栈档冷编慢、非默认，配方见
release notes）
（alloc helper blk1-12、modify helper、dead shadow-spill、shadow
零写交 helper、blk tag 专用变体默认开，DCE 默认 full，
2026-12-26 实测 84,755,088 B（backward br+label 后），
比 v0.1.81 的 87,244,200 B 小 2,489,112 B；后端
bear-clear-outline-20261225 634d69a + bear-vtable-relro-20261225
8365166 两分支合并（同基 bear-handshake-alloc-20261225
b64306b，handshake 出口 sa_x25519/sa_ecdsa_p384_verify 在内），
SA_CLEAR_OUTLINE=1 发包，vtable 修复使字符串回 .rodata；
v0.1.82 用此整编，loopback TLS 中位 0.137s 对 v0.1.81 的
0.132s，HTTP 200，干净 HOME 首帧 0.26s 对 0.359s；
警告：不要用 bear-alloc-outline-20261225 5d8133f 编 sqrequest，
该头缺 handshake 出口，握手 rc=99 静默死，v0.1.77 即此坑）
（官方原生约 32 MB，体积账在 docs/ 里，没追平，如实写）。
编译期间后端可能打 fn-size 警告（单个生成函数超过 2000 行
的警告线；5000 是报错线，前端拆分器保证不越报错线），警告
不等于失败，看退出码和产物。冷编时间随机器浮动，本机
1.5 核约 3–5 分钟墙钟；再跑同一条命令是增量编译，没改代码
时几秒内结束，改一个文件只重编受影响的块。

### 6. 编译 sqrequest（必须同级原名）

sqrequest 是 ococ 的请求宿主（fetch/TLS/压缩响应解压），
不在 ococ 仓库里，是单独的 9 文件工程。源码随 release
tar.xz 发（sq-src/ 目录），从
https://github.com/layola13/ocaml-sa/releases 下 v0.1.87
的包取。编法和主程序不同：不加 --separate，关缓存冷编：

    cd ~/sa-build
    tar -xJf ococ-0.1.194-sa-x86_64.tar.xz
    # 得到 ococ-0.1.194-sa/{ococ,sqrequest,komodo194-v75.patch,sq-src/}
    cd ~/sa-build/ocaml-sa
    SA_CLEAR_OUTLINE=1 OCAML_SA_NO_CACHE=1 OCAML_SA_TIER=sqrequest \
      ./compile.sh --project ~/sa-build/ococ-0.1.194-sa/sq-src \
      -o ~/sa-build/sqrequest
    strip ~/sa-build/sqrequest
    ls -l ~/sa-build/ococ ~/sa-build/sqrequest

两条硬规矩：sqrequest 必须和 ococ 放在同一目录、名字就叫
sqrequest（改名或挪走，ococ 找不到宿主，fetch 退回 curl
子进程兜底，表现为发消息卡）；运行时依赖 sqlite3 和 gzip。
不想自己编就直接用包里的两个二进制，效果一样。

### 7. 运行验证

    mkdir -p ~/sa-build/smoke-home
    HOME=~/sa-build/smoke-home ~/sa-build/ococ --help | head -5
    HOME=~/sa-build/smoke-home ~/sa-build/ococ --version

--help 输出里应有 opencode-fast 0.1.194 字样，--version 输出
opencode v2.6.6，两条退出码都是 0。用新鲜 HOME 是为了不碰
你已有的 ococ 配置和缓存。直接运行 ~/sa-build/ococ 进 TUI
（sqrequest 必须已同级，见第 6 步）；serve 模式首跑要联网
拉模型目录、建 sqlite 库，那是 ococ 自己的运行时行为，不在
编译验收范围内。运行时依赖：sqlite3、gzip 必需，curl、git、
rg 等可选；二进制本身是 ld 直链的，不依赖 libc。启动计时
排查：OPENCODE_DEBUG_TIMING=<文件路径> ./ococ，日志里看
startup.tui_enter 和 build_data.light.mutex_wait 两行。

已知缺口如实写：decode_dl、回溯记录（backtrace）仍是桩，
Printexc 不打印假帧；pty 路径是真的（pty_fd 出口默认开，
test/signals 门禁对真后端跑 pty master）。编得过、跑得起、和原版对拍过
的是上面这些，没验过的外部网络路径（真模型 API、OAuth 等）
不在本文承诺里。

### 8. 跑门禁（可选）

    cd ~/sa-build/ocaml-sa && ./test/run_tests.sh

和原版 OCaml 4.14.1 差分对拍：语料、示例、Unix、Threads、
信号、GC、Marshal 互通等，stdout/stderr/退出码逐字节比。
全量跑一轮在小机器上是十几分钟量级，CI 里同一条命令。
最后一行形如 N passed, 0 failed（N 随版本涨）。

## 用法速查

    ./compile.sh prog.ml -o prog              # 单文件：OCaml -> SA -> ASM -> 可执行文件
    ./compile.sh --project DIR -o prog        # 多文件工程（DIR 顶层 .ml/.mli，ocamldep 定序）
    ./compile.sh --separate --project DIR -o prog   # 大程序用分离链接
    ./compile.sh --single --project DIR -o prog   # 显式整编（压回分离/只切档）
    ./compile.sh --chunks-only --project DIR -o prog   # 只切 prog.chunks/ 供非 asm 后端，不链接
    ./_build/default/bin/main.exe --version   # 前端版本

三种模式 --separate/--single/--chunks-only 可叠写、最后一个为准；
OCAML_SA_SEPARATE=1 给分离链接定默认（=0 为关），--single 能压回去。
省略 -o 时单文件产物是输入名去掉 .ml 后缀、工程产物落 DIR/main；
./compile.sh --help（-h 同）打用法，帮助旗只认在输入位置。

项目模式下 .mli 接口不匹配报的是官方诊断：stock ocamlc 先写
.cmi，我们的编译器再用 compiler-libs 类型检查每个实现
（代码生成需要 Typedtree），按依赖序链成一份 SA。
常用环境变量：OCAML_SCI（后端路径）、OCAML_SA_JOBS（并行度：
未设或 OCAML_SA_JOBS=0 为 auto，前端默认 4、splitter 与 cmi
阶段 min(4, 核数)；正整数定值，写错响亮 exit 2）、
OCAML_SA_TIMING=1（每段计时）、OCAML_SA_NO_CACHE=1
（关两级缓存，量冷编时用）、OCAML_SA_TIER（堆 arena 档位：
默认/ococ 不动后端 256MiB，sqrequest 64MiB，small 32MiB；
显式 SA_HEAP_MB 优先于档位）、OCAML_SA_KEEP_SA=1（分离链接默认不落整份 .sa，前端流式喂 splitter；要整份给 bear 或二分时设它，保留整份 .sa 与 index 在产物旁）。分离链接调参/二分开关：OCAML_SA_UNIT_LINES 与 OCAML_SA_UNIT_FUNCS 是分块预算（默认 60000 行/800 函数，前端与 splitter 同默认）、OCAML_SA_SEPARATE_STATS=1 打分块汇总、OCAML_SA_DIRECT_O=0 退回对象文本加 as（默认后端直写 .o）、OCAML_SA_LEGACY_STRIP=1 走旧 strip 路径（与显式设的 OCAML_SA_DIRECT_O 同设会响亮报错，二选一）、OCAML_SA_STOCK_CMI=1 恢复原版 ocamlc 阶段做二分对照。布尔开关统一拼写：未设、空或
=0 为关，其余为开（OCAML_SA_NO_FLOAT_UNBOX=0 不关 float 未装箱、
OCAML_SA_WASM_PROFILE=0 不开 wasm 档，scripts/env_knob_audit.py
钉住）。后端开关 SA_NO_CONSTPROP=1 和
SA_INLINE_DEPTH2=0 由 compile.sh 默认设好（原因写在脚本注释
里），不要随手改，改了读数和正确性口径都变。调试 .sa 时
OCAML_SA_READABLE_NAMES=1（前端旗 --readable-names 同义，
经 compile.sh 用环境变量）把默认短拼写 v_sh/v_ab/L_XR 等在
输出边界展开成长拼写 v_shadow/v_argbuf/L_EXNRET；代价是
readable 构建丢 split index（偏移描述的是短拼写文本），
分离链接时 splitter 回退读文本，慢但正确。目录定位覆盖：
OCAML_SA_STDLIB、OCAML_SA_LIBRARIES 与 OCAML_SA_LIBRARY_CMI
分别指 vendored 标准库、vendored 库与库 .cmi 目录，搬动前端
或目录后用它们指路；覆盖值只是候选列首位，还要过哨兵文件校验
（stdlib 查 list.ml、libraries 查 notty/notty.ml、library-cmi
查 notty.cmi），指错目录不响亮报错、会落到相对目录
stdlib/libraries（library-cmi 为 _build/ocaml-sa-libraries）
再到可执行文件相对目录；经 compile.sh 时
library-cmi 由脚本自动导出，不用手设。函数上限与链接器开关：
OCAML_SA_FN_LIMIT 是单函数行数上限（默认 2000，须正整数、
写错响亮报错；只是量测覆盖，抬高不算过 2000 规则）、
OCAML_SA_LD（链接器覆盖，默认优先 ld.lld、无则 ld，
可覆盖回 plain ld，进 build stamp）、OCAML_SA_LD_THREADS
（lld 默认 --threads=2，=0 恢复 lld 自带默认，
非 lld 链接器同设响亮报错，写错也响亮报错，不进 stamp）。
cmi 调试/二分开关：OCAML_SA_CMI_CACHE=1 让 forkserver 预载
热依赖 .cmi 进 Env 缓存，默认关——ococ 上每个阈值都实测负收益
（预载便宜，但每个 worker 继承活缓存、major GC 全程扫它，
读数在 docs/CMI-REPRO.md），只作可复现性测试的杠杆与
图/GC 平衡不同时的开关；OCAML_SA_CMI_HOT 是热阈值默认 8
（依赖者数达到阈值才算热），写错静默回落 8、不响亮报错，
设时自己核拼写；OCAML_SA_CMI_SCOPE 显式指定 .cmi 目录且保留
（默认是每构建私有的临时目录、退出清理），
两构建同指一目录恢复旧共享、明知故犯才设；OCAML_SA_CMI_TRACE=path 追加每
worker 实际载入的 persistent units 到该文件，空为关；
OCAML_SA_NO_CMI_STAT=1 强制每次全哈希校验 .cmi 缓存命中、
不信 stat stamp（大小/mtime/inode/device），做 A/B 二分时用。
诊断/剖析开关（追编译时间、越过 OCAML_SA_TIMING 的阶段粗账时
用）：OCAML_SA_PROFILE=path 在 unit worker 内 SIGPROF 采样，
每样本带 section、40 帧，worker 退出时追加到该路径；
OCAML_SA_PROFILE_MS 是采样间隔毫秒默认 4，写错静默回落 4ms、
不响亮报错，设时自己核拼写；OCAML_SA_DCE_PROFILE=path 是
DCE summary worker 内的同形采样，固定 2ms、12 帧；
OCAML_SA_DCE_TIMING=1 打 DCE 分相计时（cpu/wall/alloc）到
stderr，OCAML_SA_DCE_SUBTIMING=1 再拆 summary worker 子相账；
OCAML_SA_DCE_STATS=1 等同 --dce-stats，打消除统计到 stderr；
OCAML_SA_BACKWARD_DEBUG=1 逐函数打 br+label 拷贝被拒原因
计数，只诊断、不改语义；OCAML_SA_SPAWN_CENSUS=path 追加
每 fork 调用点一条记录（spawn 变换本身仍禁用，只计数），
缓存命中单元不计、须冷跑才数得全。路径类空为关、只追加不截断，
布尔类未设/空/=0 为关。shadow 帧二分开关（做帧宽/入口成本
A/B 时用，只在 DCE Full 生效，std/no 档入口照生成样保留、
翻它们量不到东西）：OCAML_SA_NO_SHADOW_SHRINK=1 保留生成器
定的帧宽（默认按存活 mirror 收缩）、OCAML_SA_NO_SHADOW_REUSE=1
忽略槽位着色、只做压缩（默认生命周期不重叠的槽共享）、
OCAML_SA_NO_SHADOW_INLINE=1 push 处处保留调用（默认小帧
内联 bump/界检/零存）、OCAML_SA_NO_SHADOW_OUTLINE=1 恢复
整段内联入口（默认检查段 outline 回 helper）、
OCAML_SA_NO_SHADOW_LEAF=1 保留旧 leaf 入口（默认无存活
mirror 的 leaf 不留帧）、OCAML_SA_NO_SHADOW_ZERO_ELIDE=1
保留全部零存（默认省掉 prologue 随即 mirror 的槽的零存）。
三个阈值：OCAML_SA_SHADOW_INLINE_MAX 内联帧宽阈值默认 16、
OCAML_SA_SHADOW_OUTLINE_MAX outline 零存转 memset 帧宽默认 16、
OCAML_SA_SHADOW_ZERO_HELPER_MIN 零存交 helper 最小存数默认 3
（=0 保留 caller 零存）；阈值须非负整数、写错响亮报错。
缓存/调度开关（查热编为什么没命中、或做缓存 A/B 时用）：
OCAML_SA_NO_DCE_CACHE=1 只关 DCE summary 缓存、单位缓存照留
（整目录关掉是 OCAML_SA_NO_CACHE，见上），证明缓存输出与
无缓存一致时用；OCAML_SA_DCE_WARM 默认关，正整数才开那么多
summary warmer 在空槽里预热（本机约 1.5 核实测净亏、默认关
是 2026-12-20 裁决，真多核机器再量），写错、零或未设都静默关、
不响亮报错，jobs 不大于 1 时恒关；OCAML_SA_NO_BUNDLE_OVERLAP=1
回旧式串行 join bundle 做 A/B（默认 bundle 与用户单元重叠跑，
jobs 小于 2 本就串行）；OCAML_SA_BACKEND_PROFILE_LOG=path 追加后端
timing/profile 原文到该文件（默认被 splitter 吞掉只报汇总），
空为关、只追加不截断。OCAML_SA_BACKEND_CACHE 已退役：代码里
只剩历史注释、没人读它，后端缓存默认开、关它用
OCAML_SA_NO_CACHE，设了也不生效，不要拿它做 A/B。
优化二分开关（体积/速度某一刀疑似退步时，用一个二进制做 A/B
逐刀关掉定位）：十二个 NO_* 各关一刀——
OCAML_SA_NO_ALLOC_HELPER=1 关 blk 分配 helper、
OCAML_SA_NO_BLK_TAG_VARIANT=1 关 tag 专用 blk 变体、
OCAML_SA_NO_MODIFY_HELPER=1 关字段写 helper、
OCAML_SA_NO_DEAD_SPILL_BLK=1 恢复 blk 操作数 caller mirror、
OCAML_SA_NO_COPY_PROP=1 保留全部拷贝、
OCAML_SA_NO_BACKWARD_COPY=1 保留 join 拷贝、
OCAML_SA_NO_RET1_SHARE=1 保留各函数私有 return-1 出口、
OCAML_SA_NO_CALL_FACTS=1 每调用点保留 shadow-top 恢复与异常检查、
OCAML_SA_NO_GEN_COND=1 条件上下文恢复物化 bool、
OCAML_SA_NO_LIT_HDR=1 短字面量恢复旧拼写、
OCAML_SA_NO_VGC_RENAME=1 GC 状态寄存器恢复 v_gc 名、
OCAML_SA_NO_TICK_SLIM=1 tick 恢复 sle 形状（运行时站点恒瘦形）。
布尔拼写同上：未设、空或 =0 为关，所以 =0 不关优化，要关设 =1。
另 OCAML_SA_FIELD_COPY_MIN 是 record 更新整块拷贝的保留字段阈值，
默认 8、=0 关，须非负整数、写错响亮报错。全族进 frontend cache
环境键，翻开关热编不会串档回旧设置。

流水线开关（同二进制 A/B 与后端能力门）：OCAML_SA_EXITS 是后端
exit 能力名单（逗号分隔 signals、sigmask、itimer、ioctl、pty_fd、
term_restore），未设时除 itimer 外五项默认开，设了以名单为准
（空名单全关），写错名字响亮报错 exit 2，与 --exits 同校验。
OCAML_SA_SHAPE_DCE 是唯一默认开的布尔开关，只有 =0 关 shape
DCE（其余值都开）。其余 NO_* 布尔拼写同上（未设、空或 =0 为关，
要关设 =1）：OCAML_SA_NO_STATE_BLOBS=1 强制 shape 状态 blob
加载时全解码、OCAML_SA_NO_INDEX_STREAM=1 索引物化不流式、
OCAML_SA_NO_SPLICE_POSITIONAL=1 splice 恢复逐项名字查找、
OCAML_SA_NO_SPLIT_SPLICE=1 强制 split stream 版本 1、
OCAML_SA_NO_META_INDEX=1 关 .cmi meta 索引、
OCAML_SA_NO_WORKER_POOL=1 worker 恢复从父进程 fork、
OCAML_SA_NO_SPLIT_INDEX=1 splitter 不用分区/条目索引。
OCAML_SA_WORKER_SPACE_OVERHEAD 覆盖 worker 与 bundle 子进程的
Gc space_overhead（默认无 OCAMLRUNPARAM 时 1000，写错静默忽略、
不响亮报错）。OCAML_SA_SPLIT_TIMING=1 打印 splitter 分阶段
墙钟。EXITS、SHAPE_DCE 与四个 NO_SPLIT_SPLICE/NO_STATE_BLOBS/
NO_SPLICE_POSITIONAL/NO_INDEX_STREAM 进 frontend cache 环境键，
翻开关热编不串档；其余五项只影响当次进程形状或计时，不进键。

wasm 档（v2）：前端编译时设 OCAML_SA_WASM_PROFILE=1，运行时
预留从原生地址空间口径（堆 cap 2GiB、nursery 512MiB、
remembered 256MiB、marshal 8GiB+2GiB×3、主栈 512MiB）缩到
linear memory 配额内：堆 cap 默认 16MiB、marker 与 major
ephemeron 表各 cap/2（默认各 8MiB，ephemeron 无下限）、
shadow 可用上限 256KiB（预留 512KiB，Gc stack_limit 同步
报告）、fin/pend 各 512KiB、nursery 4MiB（默认 minor heap
2MiB）、remembered 4MiB、dirty 1MiB、minor scan 2MiB、
minor ephemeron 2MiB、marshal 16MiB+4MiB×3（首次 marshal
才取，不在 init）、主栈 8MiB（与 shadow 上限配比，约
16384 帧深递归先响亮 Stack_overflow 而不是先 trap）。
预留账（scripts/wasm_mem_v2_audit.py 钉住）：GC init 时取的
prot-3 预留合计 27.83MiB，prot-0 span 合计 48MiB（堆 cap
16MiB 加 nursery 4MiB 加 marshal 28MiB），加主栈 8MiB，
总 span 83.83MiB；宿主按 span 还是按已提交页计 linear
memory 取决于其 mmap，span 是要守住的数。语义上限随之
收紧并明示：堆 cap 默认 16MiB（OCAML_SA_GC_MAX_KB 可抬到
128MiB、marker/ephemeron 随 cap/2 同步涨，总 span 涨到
309.58MiB 仍在 512MiB 配额内；超 128MiB 或低于 1024KiB
启动响亮 fatal，要更大堆须重切配额）、OCAML_SA_STACK_KB
限 8192..16384KiB、finaliser 条目上限 16380、marshal 值
大小受 16MiB scratch 限，溢出都是响亮 fatal 或回退扫描，
不静默丢。关档时生成的 SA 与原生档逐字节一致。

产物自带版本戳：`readelf -n prog`（或 `strings prog | grep
'^ocaml-sa 0'`）读 .note.ocaml_sa，strip 后仍在，一行写清
前端版本、后端 pin 和堆档位，如 `ocaml-sa 0.1.58
backend=81e801c heap_mb=64`；.sa 头注释也带前端版本。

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
  读数的档，编译快、体积较大（ococ 192 年代读数：strip 约
  103.7MB；194 当前读数见上面第 5 步）。
- regalloc 发布档：手动 `SA_REGALLOC=1` opt-in，默认永不开。
  体积小得多（ococ 192 年代读数：约 69.4MB，整栈组合约
  56.1MB，separate 冷编约 221.6s；194 当前读数见上面第 5 步），
  但冷编慢约一倍量级，只适合发包时用；帧读数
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
所以 file_io 能真写文件、sys_info 能真读 argv。例外是
examples/smoke.sa：第一小节的手写 SA（递归 fib、递归打印
i64），不是 .ml 示例，不在上表、也不进门禁，编法记在
docs/SA-NOTES.md（后端 check/build-asm）。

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

堆有真收集器：nursery 分代加 major 增量 mark-sweep，
影子栈给精确根。运行时 GC 开关共十三个，启动时读一次，
只认纯非负十进制，写错了响亮报错（带变量名 exit 2，空值
也算写错）：OCAML_SA_GC_HEAP_KB 是初始堆（原生默认
1024KiB），OCAML_SA_GC_MAX_KB 是堆 cap（默认
2097152KiB（2GiB），初始堆超过 cap 时压到 cap；wasm 档
cap 口径见上文），OCAML_SA_GC_RETURN_KB 是 sweep 归还
整页的最小跨度（默认 64KiB）。布尔开关大于 0 为开：
OCAML_SA_GC_OFF 关收集器（堆只涨不收、增长翻倍）、
OCAML_SA_GC_POISON 把死块填 0x5a、
OCAML_SA_GC_VERBOSE 每轮收集在 stderr 打一行、
OCAML_SA_GC_EVERY 每次分配都收集、
OCAML_SA_GC_NO_RETURN 不归还空闲页；
OCAML_SA_GC_OLD_GROW 已退役，仍解析（写错照样响亮
报错）但设了也不生效。压力测试开关大于 0 才生效：
OCAML_SA_GC_MINOR_EVERY=n 每 n 次分配前跑一轮 minor、
OCAML_SA_GC_NURSERY_KB 定 nursery 大小并给 Gc.set 的
minor_heap_size 封顶、OCAML_SA_GC_REMEMBERED_MAX 是
remembered set 条目上限、OCAML_SA_GC_SLICE_WORDS 给
增量 major 每片工作封顶（全量收集与 cap 紧急收集不受
它限）。
Gc 模块给真读数，Gc.get/set 控制记录可用：minor_heap_size
真改 nursery 大小，space_overhead 真调 major 节奏
（test/gc_policy.py 在门禁里探这套数值契约）。真拒绝的
只有 stock 内部面（get_minor_free、get_bucket、get_credit
一类平滑桶和 credit，这台收集器没有），响亮拒绝，不假装。

标准库是映射不是重写。纯值的官方源码未改一字 vendored 在
stdlib/，由 ocaml-sa 自己编译，覆盖 ococ 需要的面（sweep 枚举
官方 .mli 逐个值对拍；账本里是各节落地时的带日期读数，
当前面以本节为准）；
系统和字节原语映射后端 sa_std，薄适配层补表示和语义差。
Marshal 的流和原版 4.14.1 双向逐字节互通，环和物理共享都对；
闭包只能在同一个 ocaml-sa 程序里往返，原版会响亮拒绝。
浮点打印和 float_of_string 解析都精确舍入。

Unix、信号、Threads 都进来了：文件和描述符、spawn/fork、
套接字、select、pty、信号 handler、真线程，都和原版差分对拍，
ococ 的 TUI 和 serve 就是在这一层上跑的。还没做的如实说：
Bigarray、Str、Dynlink、Graphics 没做；回溯记录没接
（Printexc 不印假帧）；Stack_overflow 还抓不住；
ococ 的 sqrequest 已随包发（同级原名，快速开始第 6 步），
decode_dl 仍是桩。上面这份没做清单就是当前口径；
docs/UNIX-RESULT.md、docs/THREADS-RESULT.md、
docs/NOTTY-PRINTEXC-RESULT.md 账本里是各节落地时的带日期读数，
不是当前偏差清单。

## 仓库里有什么

- README.md 本文：快速开始、编译口径与仓库索引
- CHANGELOG.md 版本账：0.1.x 每版读数与裁判口径
- VERSION 前端版本号单行文件（各处拼写由审计钉一致）
- dune-project dune 工程声明（lang dune 3.0，name ocaml-sa）
- .gitignore 构建残留与测试工作目录忽略清单
- bin/ 前端本体（main.ml 生成 SA、dce.ml 死代码消除、
  spawn_plan.ml spawn 计划，dune 构建）
- compile.sh 一条命令入口：单文件、--project、--separate
- stdlib/ vendored 官方 4.14.1 标准库源码（未改一字，6 件自写除外：
  unix/thread/mutex/condition/event/semaphore，见 stdlib/README.md）
- libraries/ vendored notty / uutf（见 libraries/README.md）
- examples/ 示例（只交 .ml，.sa 一条命令生成，不存过期副本）
- test/ 差分门禁：语料、负例、Unix/Threads/信号/GC/Marshal 等
- scripts/ 项目脚本（依赖排序、拆分、缓存）和工具链安装
- patches/ ococ 0.1.194 平铺脚本 + komodo194-v75.patch +
  catalog-raw-194.py（发包程序与上游 194 的全部差，快速开始
  第 5 步；192 的 flatten-ococ192.sh + komodo192-v74.patch
  留作历史配方）
- docs/ 设计、SA 笔记、编译性能账本和各节读数
- .github/ workflows：CI 门禁（ci.yml）和 ococ 实验发包
  （ococ-release.yml：后端 pin 与 ci.yml 同一份、两处一起改；
  ococ 钉的是历史实验基线 0.1.24，不是本文的 194）

版本和发包：每个新功能或改进升 0.1.x，包发到 GitHub release
标签。抬后端 pin、换 ococ 基线都是有意提交，读数写进提交
信息，不悄悄追头。

### docs/ 索引

契约与设计（当前口径）：

- docs/SEPARATE-SUPPLY.md separate 供料契约：非 asm 后端
  （ruili emit_c 首用）怎么拿 chunk、manifest 与 index
- docs/DESIGN.md 定位、路线图与总体设计
  （定位当前，前段现在时声称为逐节历史记录）
- docs/SA-NOTES.md SA 语法笔记
  （2026-12-17 第一小节笔记，第一版声称为历史记录）
- docs/SEPLINK.md 分单元汇编链接（--separate）设计
  （设计理由当前，读数为分节历史记录）
- docs/DCE-INCREMENTAL.md 增量 DCE 与把 DCE 已知信息交给拆分器
  （设计理由当前，读数为分节历史记录）
- docs/SINGLE-TYPING.md 每单元只类型检查一次
  （设计理由当前，读数为分节历史记录）
- docs/UNIT-CACHE.md 单元级名字、模块缓存与 worker
  （设计理由当前，读数为分节历史记录）
- docs/WORKER-POOL.md 单元 worker 的 forkserver 与 fork 税账
  （设计理由当前，读数为分节历史记录）
- docs/CMI-REPRO.md .cmi 字节可复现性与服务端缓存为何还没回本
  （设计理由当前，读数为分节历史记录）
- docs/SPAWN-TRANSFORM.md spawn 前端变换（禁用态实现记录）

账本与读数（带日期的历史读数，不是当前口径）：

- docs/RESULT.md 各节完成历史读数总账（2026-12-17 开工起，
  当前面见功能段）
- docs/COMPILE-PERF.md 编译时间历史账（去向与已落地优化，
  当前读数随发包报，当前面见功能段）
- docs/UNIX-RESULT.md Unix 层历史读数（按 ococ 需求定尺寸；
  fork/exec/信号已真，当前面见功能段）
- docs/UNIX-GAPS.md Unix 缺口对 ococ 的历史实测清单
  （lockf 等已真，当前面见功能段）
- docs/THREADS-RESULT.md Threads 运行时历史读数
  （已进差分门禁，当前面见功能段）
- docs/SIGNALS-RESULT.md 信号、termios 与 pty 的历史读数
  （默认开、已进门禁，当前面见功能段）
- docs/NOTTY-PRINTEXC-RESULT.md notty 与 Printexc 历史读数
  （已进差分门禁，当前面见功能段）

给后端的需求单（当时向 bear 提的出口清单）：

- docs/UNIX-BEAR.md Unix 需要后端提供的出口（历史需求单，
  所索出口已落地，当前面见功能段）
- docs/SIGNALS-BEAR.md 信号、termios 与 pty master 历史需求单
  （所索出口已落地，当前面见功能段）
- docs/NOTTY-BEAR.md notty 需要后端提供的出口（历史需求单，
  所索出口已落地，当前面见功能段）

### scripts/ 索引

构建路径（compile.sh 每次构建调用）：

- scripts/project_cmi.py 工程 .cmi：按依赖并行、按内容缓存、
  类型检查后即停
- scripts/frontend_cache.py 整程序前端缓存：键覆盖前端读的
  一切，未变则整层命中
- scripts/split_units.py 分单元汇编与链接；--chunks-only 只切
  chunk 加 manifest 供非 asm 后端
- scripts/version_stamp.py 链接二进制携带的版本戳（前端版本、
  后端 pin、堆大小）

静态审计（ci.yml 静态审计步全跑，只读源码）：

- scripts/absolute_path_surface_audit.py 绝对路径面（家目录路径
  恰十四件 37 处、临时目录恰十三件 60 处、系统配置恰四件
  11 处、可选软件恰两件两处，异机绝对路径拼写零出现）
- scripts/accept_stream_contract_audit.py accept/stream 契约
  （kind 分 tcp/unix、放 GIL、失败 cfd=-1 状态入 r.(1) 按
  net_fail likely EAGAIN、peer 格式化失败静默 any/0 已钉、
  recv MSG_PEEK -(1000+status)、send 单写、shutdown 走
  sa_net_ 出口）
- scripts/address_surface_audit.py 裸地址面（点分四段只在恰八件
  共 27 处、字面值恰六个且回环占 22、回环主机名恰八件 15 处、
  邮箱形状零出现）
- scripts/arity_contract_audit.py 参数个数普查（150 条 extern
  分布 0:14/1:41/2:33/3:30/4:16/5:9/6:3，146 条至多 6 参、
  118 条至多 3 参；7、8、11 参断档一条没有，宽出口恰四条：
  pty_spawn_cwd 9、aes_gcm 两条各 10、spawn_command_ext 12
  封顶，宿主逐参对的只有这四条；零参恰 14 条，十二条纯读数
  加 fork/setsid 两个动作，新出口参数个数未登记即红）
- scripts/audit_suffix_surface_audit.py 审计后缀面（_audit.py
  全在 scripts 且计数下限/claim、surface、tracked 家族下限/
  scripts 非审计 .py 工具恰八件/audit 字样只在后缀形）
- scripts/bear_request_ledger_claim_audit.py 给 bear 的需求单
  历史口径与接线门禁一致
- scripts/binary_fixture_surface_audit.py 跟踪二进制面（恰七对
  .cmi/.cmo、4.14 magic、与同名 .ml 配对、总量上限）
- scripts/blank_surface_audit.py 空行面（连续空行至多三行、
  三行恰四件、无文件以空行开头、尾部空行恰六件）
- scripts/bundle_overlap_surface_audit.py test/bundle_overlap
  重叠形状（四变体字节全等、typed 先行计数、bundle 条目删后
  hits 照取、窄 bundle 重试、门控类型错响亮失败逐行钉）
- scripts/fn_size_surface_audit.py test/fn_size 单函数门
  （LIMIT 2000、@const/@extern 关函数、注释空行不计数、
  over 判定与退出码逐行钉）
- scripts/dce_modes_surface_audit.py test/dce_modes DCE 档位
  （default 字节全等 full、行数 full<std<no、三档 compile.sh
  运行、bogus 模式 exit 2 响亮逐行钉）
- scripts/unit_cache_surface_audit.py test/unit_cache 单元缓存
  （body edit 只重编一单元、table/bounce 到达 consulters、
  cached 与 cacheless 字节全等、torn 重算、worker 类型错逐行钉）
- scripts/run_gc_surface_audit.py test/run_gc GC 压力门
  （小堆毒化差分、collections>0、GC 关/坏 env/OOM、每分配收集、
  fd finalise、页归还与 RSS 对照逐行钉）
- scripts/shape_dce_surface_audit.py test/shape_dce 形状 DCE 复用门
  （同长字面 splice hit、spliced 与 reuse-off 字节全等、变长/截断/
  外来头响亮 miss、A/B 开关同 chunk、形状编辑响亮 miss 逐行钉）
- scripts/cmi_repro_surface_audit.py test/cmi_repro .cmi 可复现门
  （jobs1/2/4 与 cmi-cache/no-pool/no-cache 矩阵 .cmi 与 SA 字节全等、
  热层逐层删仍全等、stock ocamlc 读 canonical、无关编辑不动邻居逐行钉）
- scripts/dce_cache_surface_audit.py test/dce_cache 增量 DCE 缓存门
  （删引用杀子树、恢复复活、cached 与 uncached 字节全等、split index
  与 text 同 chunk、stale index 拒用、packed widths、torn summaries、
  warmer/cmi stamp/meta index 矩阵逐行钉）
- scripts/dce_surface_audit.py test/dce 死代码消除门
  （15 例名册与总数钉、stock 差分、absent/present 针、shadow
  frame/outlined/shared 非零、overflow 与 guard 段逐行钉）
- scripts/content_digest_surface_audit.py test/content_digest 摘要身份门
- scripts/dep_order_surface_audit.py test/dep_order 链接顺序门
- scripts/comdat_guard_surface_audit.py test/comdat_guard ELF 守卫门
- scripts/shape_projection_surface_audit.py test/shape_projection 投影门
- scripts/reload_pass_surface_audit.py test/reload_pass reload 门
- scripts/prefix_scope_surface_audit.py test/prefix_scope .cmi 作用域门
- scripts/run_io_surface_audit.py test/run_io IO/Sys 差分门
- scripts/run_unix_surface_audit.py test/run_unix Unix 差分门
- scripts/aes_gcm_surface_audit.py test/aes_gcm 加密接缝门
- scripts/printf_matrix_surface_audit.py test/printf_matrix Printf 格式矩阵门
- scripts/scanf_matrix_surface_audit.py test/scanf_matrix Scanf 格式矩阵门
- scripts/gc_policy_surface_audit.py test/gc_policy GC 数值契约门
- scripts/chunk_identity_surface_audit.py test/chunk_identity chunk 身份门
- scripts/scale_surface_audit.py test/scale 规模形状门
- scripts/seplink_surface_audit.py test/seplink 分单元链接门
- scripts/compile_perf_surface_audit.py test/compile_perf 编译缓存诚实门
- scripts/gc_gate_surface_audit.py test/gc_gate 运行时根纪律门
  （两次分配/循环分配/跑用户代码须带 shadow frame 并恢复、阻塞 IO
  锁外指针离堆、收集点后 value 寄存器不得 stale 用、VALUES 审计表
  齐全逐行钉）
- scripts/gc_pressure_surface_audit.py test/gc_pressure GC 压力门
  （六模式毒化全开、校准收集下限与 slice 门槛、与 stock 4.14.1
  stdout/退出码/stderr 差分全等、无可跑模式响亮失败逐行钉）
- scripts/stdlib_sweep_surface_audit.py test/stdlib_sweep 标准库扫掠门
  （枚举 1363/覆盖 1342/未覆盖 21 总数钉、构建前 count gate、
  uncovered 无记录/过期/孤儿 case 响亮失败逐行钉）
- scripts/spawn_disabled_surface_audit.py test/spawn_disabled
  spawn 变换禁用态门（35 例命中/拒绝理由精确、plan flags/guards、
  census 开关 SA 字节相同、无 sa_unix_spawn extern、与 stock
  stdout/stderr/退出码差分逐行钉）
- scripts/run_tests_surface_audit.py test/run_tests.sh 主门
  （corpus/neg/uncaught/projects/examples 与 stock 字节对比、
  WANT 22 条诊断、snapshot 字节相同、32 个 python harness 名册、
  末尾 fail 门逐行钉）
- scripts/subharness_roster_surface_audit.py 三个子 harness
  名册门（threads 25 例加 smoke 5 例、signals 5 例、
  printexc_notty 4 例加 pty，未知 only 选择子响亮拒绝）
- scripts/cyclic_probes_surface_audit.py test/cyclic_probes
  四探针名册与原版 4.14.1 读数锚（order/shapes/copy_identity/
  nonterminating，我方未跑的诚实句一并钉）
- scripts/dce_scale_surface_audit.py test/dce_scale DCE 规模
  读数脚本（vanish/stay 收缩断言、stats 解析、与 stock 差分、
  五形状名册逐行钉）
- scripts/wasm_browser_node_tests_audit.py wasm-browser node
  测试接线（十二测试名册与 n/n 汇总、ci.yml setup-node 24
  一次、十二测试在静态步各跑一次逐行钉）
- scripts/wasm_ci_node_tests_audit.py wasm-ci node 测试接线
  （host/entry/run-mem-lib 三测试名册与 n/n 汇总、ci.yml
  setup-node 24 一次、三测试在静态步各跑一次逐行钉）
- scripts/c_source_surface_audit.py 跟踪 C 面（恰两件 .c、无头文件，
  winsize 两 CAMLprim、shim 零 include 两 itimer 出口）
- scripts/cache_knob_claim_audit.py 构建缓存/调度开关
  声称与前端、splitter 一致
- scripts/capability_contract_audit.py 能力门契约
  （六项能力位 1..32 表唯一定义、默认五开 itimer 关、
  OCAML_SA_EXITS 与 --exits 都是整表替换空名单全关、
  写错名字 exit 2、mask 编译期立即数宿主不能运行时
  协商、sigmask/itimer 关时运行时文本剥声明答 -38、
  其余四项 OCaml 侧查 mask 按名拒绝）
- scripts/case_spec_surface_audit.py io/unix 用例 .json spec 形状
  （字段集与两 runner 一致、variants 不重名、stdin/fixtures 不逃逸）
- scripts/catalog_raw_surface_audit.py catalog raw 变换承重面
  （md5 钉/subs 逐一替换/stub 形状/TOTAL 公式逐行钉，漂移红探针）
- scripts/cli_harness_surface_audit.py test/cli_harness 差分形状
  （FIXTURE/RUNS 逐字钉、四元组对比、恒零退出红探针）
- scripts/changelog_audit.py CHANGELOG 版本账与 VERSION 对齐、无跳号
- scripts/ci_audit_wiring_audit.py 每个静态审计都接进了 CI
- scripts/cli_flag_audit.py 命令行表面（compile.sh 与前端 flag）
- scripts/cmi_knob_claim_audit.py 五个 cmi 开关声称与前端一致
- scripts/compile_default_output_claim_audit.py 默认输出与
  --help 声称与解析一致
- scripts/compile_mode_claim_audit.py 三种编译模式各处口径一致
- scripts/compile_perf_notty_ledger_claim_audit.py 编译/notty
  账本历史口径与门禁一致
- scripts/compile_sh_surface_audit.py compile.sh 用户面
  （usage 头、set/ulimit/HERE/SA 行、exit 与调用清单）钉死
- scripts/conflict_marker_surface_audit.py 合并冲突标记面
  （七连标记行首与四连尖括号全树零出现）
- scripts/corpus_numbering_audit.py 编号语料套件一号一例、无缺号
- scripts/credential_shape_surface_audit.py 凭证形状面
  （私钥头与访问键前缀零出现、相关词只在钉住的落点）
- scripts/crypto_random_contract_audit.py crypto/random 契约
  （七出口无能力门宿主必须全供、sa_md5 写恰十六字节且
  前端不读状态、aes_gcm nonce 固定十二字节短答 status 1
  不穿透且容量恰好、ecdsa 固定宽 64/96 前端先验、x25519
  固定 32 字节小阶全零原样回、random seed 六十四字节
  重试十六次后时钟加 pid 兜底不报错）
- scripts/dce_env_claim_audit.py NO_DCE 别名与优先级
  声称与 compile.sh 一致
- scripts/debt_marker_surface_audit.py 欠账标记面
  （欠账标记只在 vendored 与上游 stdlib 加 CHANGELOG
  引文、自有源码零标记）
- scripts/debug_surface_audit.py 调试残留面（交互调试拼写
  全树零出现、assert 恰十三条落四件、无调试模块 import）
- scripts/decl_order_contract_audit.py extern 声明顺序普查
  （150 条分 52 段交错、39 家族里 8 家族被拆开，env 散
  4 段；只有 math 20 末尾整段、thr 10、unix 9 整段，
  fs/std_net/pty 各有孤出口落在 128/129/95；54/149 相邻
  降序，不是字母序也不是家族序）
- scripts/design_notes_claim_audit.py DESIGN 与 SA-NOTES
  头部横幅与索引声称一致
- scripts/design_record_claim_audit.py 设计记录读数年代
  与索引声称一致
- scripts/design_roadmap_claim_audit.py DESIGN 路线图声称与落地一致
- scripts/diagnostic_knob_claim_audit.py 八个诊断/剖析开关声称与前端一致
- scripts/dns_resolve_contract_audit.py DNS 解析契约
  （三出口 status 家族无 errno、host 不带 NUL 靠 host_len、
  GIL 只在解析调用放开、失败静默空表、64 地址上限、格式化
  字符串回解析丢弃不可解析者、addr list 句柄无 free 出口
  每解析漏一个的已知缺口）
- scripts/docs_catalog_audit.py 每份 docs 都在 README docs 索引里，
  生产源码的路径指针（test/examples/docs/scripts/bin/libraries）
  都指向真文件，外部指针只许注明在 ocaml-sci 的 OBJECT_MODE 一例
- scripts/dune_surface_audit.py dune-project 与 bin/dune 的
  lang、executable、libraries 声称与 README/CI 一致
- scripts/dup2_fcntl_contract_audit.py dup2/fcntl 契约
  （两出口声明永不剥离无能力门宿主必须全供、描述符裸过界
  返回负 errno 家族、dup2 flags 只有 0 与 524288 O_CLOEXEC
  前者清目标 cloexec 后者原子置位、src 等于 dst 时无 cloexec
  路径不进出口命名了才进出口由宿主判 EBADF、别名必须同 open
  file description 原子替换不许按路径重开不放 GIL、fcntl 只
  有 cmd 2 与 1030 两命令、内部调用忽略 fcntl 结果但登记表
  照更新宿主不真置位就静默漏描述符进 exec）
- scripts/env_argv_exit_contract_audit.py env/argv/exit 契约
  （九出口无能力门宿主必须全供、sa_env_get 名字 ptr+len
  无 NUL 且 null 为未设/空串为真描述符、GC 环境旋钮读错
  sys_exit(2) 响亮死、Sys.argv 逐 C 字符串且负 argc 钳 0、
  Unix.environment 读 /proc/self/environ 与 Sys.getenv 读
  宿主表两路、putenv 双写、exit 先 do_at_exit 再 sys_exit
  全进程且不先放 GIL）
- scripts/env_knob_audit.py 每个 OCAML_SA_* 环境开关都有登记
- scripts/env_knob_coverage_audit.py 生产源码每个 OCAML_SA_* 名字
  都在 README 登记（两个非环境标记除外）
- scripts/errno_contract_audit.py errno 契约普查
  （sa_last_errno 恰二十个调用点二十个包装、五处 GIL 窗内
  无条件捕获十五处失败分支读、宿主答正数 errno、五取负
  十一原样四配对、只有 mkfifo 改 5 与 dup 改 9 两处守零、
  其余十八处宿主不置 errno 就静默变成功形状）
- scripts/examples_catalog_audit.py 示例目录与盘上、README、
  门禁三处一致
- scripts/examples_smoke_claim_audit.py 示例段 smoke.sa 例外
  声称与门禁、SA-NOTES 一致
- scripts/extern_decl_audit.py 运行时模板的 @extern 声明
- scripts/extern_namespace_contract_audit.py extern 命名空间普查
  （150 条只有 32 条 sa_std_、118 条直挂 sa_，std 子家族
  net 15/process 8/fs 7/fd 2；fs、fd、net 三家族名两层都
  出现、剥 std_ 不撞全名但家族归属全错；18 条两段裸 POSIX
  名无家族段，12 条名字带数字且数字承重，最长名 37 字符）
- scripts/extern_reference_contract_audit.py extern 引用形状普查
  （150 条声明外字面引用共 328 处、89 条恰 1 次；15 条零字面
  引用全是 math 一元函数，靠 3 处 sa_math_ 前缀拼接到达，
  照字面判死代码会误删；最热 sa_io_write_all 83 处、
  sa_last_errno 24 处，前四出口占四成引用）
- scripts/param_position_contract_audit.py 参数位置普查
  （136 条有参声明首参 ptr 48/u64 42/f64 20/i32 16/i64 9，
  u32 首参只有 sa_term_epoll_create；末参 ptr 54/u64 29，
  u16 末参只有 sa_pty_resize；out 槽 62 个在 50 条声明里、
  48 个在末位但 14 个不在，unix_pair 与 pipe 的 out 在首位，
  照「out 必在最后」封送会错位）
- scripts/param_pair_contract_audit.py 参数类型相邻对普查
  （95 条至少两参声明共 229 个相邻类型对、只有 25 种，
  ptr 到 u64 63 加 u64 到 ptr 53 占过半；f64 只与 f64 相邻
  2 次、从不与 ptr 或整数混排；名字对却有 160 种，
  path 到 path_len 19 次居首，照名字封送压不下去）
- scripts/name_tail_contract_audit.py extern 名字尾段普查
  （150 条出口 123 种尾段、104 种只出现一次，19 种尾段被
  46 条共用：id 5、ns 4、close/dir/wait 各 3 且跨家族语义
  不等价；10 条尾段带数字且数字承重，注册键只能用全名，
  照尾段动词分发会在共用尾段上撞车）
- scripts/name_token_contract_audit.py extern 名字词表普查
  （150 条出口去 sa 前缀共 402 词次、172 个不同词，118 个
  只出现一次，54 个共用词覆盖 284 词次，头部 std 32、fs 21、
  math 20 全是层与家族词；两对前缀名 spawn/spawn_command_ext
  与 setsockopt/setsockopt_int，照前缀匹配会截错，注册只能
  用全名）
- scripts/name_length_contract_audit.py extern 名字长度普查
  （150 条出口名长 6 到 37 字节、总长 2,407 字节，最短
  sa_md5、最长 sa_std_net_tcp_stream_set_nonblocking 独占
  37；49 条不超过 12 字节，5 条至少 30 字节且全在 std 层，
  长度在 27、29、31 与 33 到 36 处有空档，32 字节固定槽宽
  恰截断最长那一条）
- scripts/signature_width_contract_audit.py extern 签名字节
  宽度普查（150 条出口参数总宽 0 到 80 字节、合计 2,640，
  120 条 8 的倍数、30 条 4 mod 8、无奇数宽，u16 全成对；
  最宽 aes_gcm 两条 80 字节，宽过 12 参的 spawn 76）
- scripts/param_alignment_contract_audit.py extern 参数对齐
  填充普查（按自然对齐排帧 133 条零内部填充、16 条填 4、
  唯一 sa_term_epoll_ctl 填 8，合计 72 字节；尾填 16 条各
  4，只有 waitpid 两头都填，对齐总宽 2,776 对紧凑 2,640，
  最宽帧 spawn 补齐后与 aes 两条同为 80）
- scripts/type_run_contract_audit.py extern 参数类型连跑
  普查（101 条每步换型、最长连跑 4 只有 chown/fchown
  的 u32 四连；单型 52 条里 41 条是单参，多参同型只
  11 条；一声明最多 4 种类型共 4 条；u64 出现在 83
  条、ptr 81 条，两者皆无的 50 条占三分之一）
- scripts/return_type_contract_audit.py extern 返回类型
  普查（返回值只有 i64 87、i32 41、f64 20、u64 2 四种，
  无 ptr/u32/u16/void 返回；f64 恰是 math 整族，u64 只有
  modstate_get_u64 与 thr_tls_get 两条，其余整数返回全
  有符号）
- scripts/type_cooccurrence_contract_audit.py extern
  参数类型共现普查（7 种类型 21 种组合只有 12 种真共现，
  9 种从未共现；ptr+u64 占 64 条、次名 u32+u64 只 16 条；
  f64 与任何类型都不共现，u16 只与 ptr/u64 共现；最稀有
  i64+u32 只有 file_seek 一条）
- scripts/type_variety_contract_audit.py extern 单声明
  类型种数与同型重复普查（种数分布 0:14 1:52 2:63 3:17
  4:4，无一条用 5 种以上；u32/u16 从不单独成型；纯同型
  多参只有 11 条，重复最深 aes_gcm 两条各 6 个 ptr、
  无一条重复 5 次）
- scripts/type_transition_contract_audit.py extern
  参数类型有向转移普查（229 个相邻对、49 种有向转移只有
  25 种真出现；ptr 到 u64 与 u64 到 ptr 合计 116 占一半
  以上；ptr 到 u32 从未出现而反向 9 次；f64 只自转移）
- scripts/type_boundary_contract_audit.py extern
  首末参数类型普查（136 条有参首参 ptr 48/u64 42/f64 20、
  u32 居首只有 epoll_create、u16 从不居首；末参 ptr 54、
  u16 居末只有 pty_resize；多参首末同型 35/95）
- scripts/type_position_contract_audit.py extern
  参数类型绝对位置普查（12 个参数位逐位分布钉死；第 1 位
  u64 42 反超 ptr 31、第 2 位起 ptr 居首；f64 只在第
  0/1 位、i64 第 4 位起绝迹、u16 只在第 1/2/4/5 位各 1）
- scripts/type_return_joint_contract_audit.py extern
  参数类型存在与返回类型联合普查（含 ptr 的 81 条只回
  i64 56/i32 25、f64 入参 20 条全回 f64、含 u32 回 i32
  只有 sa_fs_mkfifo、含 u64 回 u64 只有 modstate_get_u64）
- scripts/arity_return_joint_contract_audit.py extern
  元数与返回类型联合普查（10 种元数乘 4 种返回 40 格只有
  21 格有人、元数 1 唯一四种返回齐全、元数 3 起 62 条只回
  i64/i32、元数 4 回 i32 只有 sa_thr_create）
- scripts/boundary_return_joint_contract_audit.py extern
  首末参数类型与返回类型联合普查（首参 6 种乘 4 种返回
  24 格只有 11 格有人、末参 7 种 28 格只有 13 格；f64 在
  任一边界 20 条全回 f64、有参 u64 返回只有首末皆 u64 的
  sa_modstate_get_u64、ptr 边界只回 i64/i32）
- scripts/family_return_joint_contract_audit.py extern
  家族与返回类型联合普查（39 家族乘 4 种返回 156 格只有
  44 格有人、34 家族单一返回覆盖 104 条；混合家族只有
  fs/pty/term/thr/modstate 五个且例外逐条有名、std_ 层
  32 条全回 i64）
- scripts/family_arity_joint_contract_audit.py extern
  家族与元数联合普查（39 家族乘 10 个元数档 390 格只有
  74 格有人、25 家族单一元数只覆盖 28 条，家族名预测不
  了元数；fs 最宽 1..6 六档、pty/thr/unix 各五档、元数
  3 铺 20 家族最广、7/8/11 元不存在）
- scripts/family_param_type_joint_contract_audit.py extern
  家族与参数类型联合普查（39 家族乘 7 种参数类型 273 格
  只有 88 格有人、pty 最宽 6 种、f64 只在 math、u16 只
  在 pty；11 家族单一参数类型覆盖 37 条、12 家族从不吃
  ptr）
- scripts/family_first_param_joint_contract_audit.py extern
  家族与首参类型联合普查（39 家族乘 7 种首参含零参档 273
  格只有 57 格有人、term 最宽 4 种首参、u32 只在 term 居
  首一次、u16 从不居首；27 家族单一首参覆盖 51 条但 22
  个是单例、fs/std_net 各两种首参整族可覆盖）
- scripts/family_last_param_joint_contract_audit.py extern
  家族与末参类型联合普查（39 家族乘 8 种末参含零参档 312
  格只有 61 格有人、fs/pty/thr/unix 并列最宽 4 种末参、
  u16 只在 pty 居末一次；27 家族单一末参覆盖 50 条但 22
  个是单例、末参 ptr 54 条比首参 48 还多、u64 29 比首参
  42 少，句柄居首、缓冲居尾）
- scripts/boundary_pair_joint_contract_audit.py extern
  首参乘末参联合普查（136 条有参声明 6 种首参乘 7 种末参
  42 格只有 17 格有人、ptr-ptr 26/u64-ptr 21/f64-f64 20
  前三对占 67 条；对角 76 条里 41 条是元数 1、f64 两端
  封死、单例只有 u64-u16 与 u32-ptr）
- scripts/ptr_count_return_joint_contract_audit.py extern
  ptr 个数乘返回类型联合普查（ptr 数 0/1/2/3/4/6 共
  69/41/30/4/4/2 条、无恰好 5 个、24 格只有 13 格有人；
  f64 20 与 u64 2 返回全在零 ptr 区、带缓冲 81 条只回
  i32/i64、3 个以上 ptr 时 i32 占 7/10、6 ptr 的
  aes-gcm 对回 i32）
- scripts/ptr_count_arity_joint_contract_audit.py extern
  ptr 个数乘元数联合普查（6 个 ptr 档乘 10 个元数档
  60 格只有 24 格有人、无元数 7/8/11、无恰好 5 个
  ptr；元数 3 按 ptr 拆 5/10/14/1、参数表长度预判
  不了缓冲数；元数 6 以上只有 7 条、最宽 spawn ext
  元数 12 只带 4 个 ptr、ptr 占多数仅 26 条、全 ptr
  仅 6 条）
- scripts/u64_count_ptr_count_joint_contract_audit.py
  extern u64 个数乘 ptr 个数联合普查（5 个 u64 档乘
  6 个 ptr 档 30 格只有 17 格有人、无恰好 5 个 u64
  或 5 个 ptr；两路同行 64 条对单 u64 19、单 ptr 17、
  两路皆无 50，正对角 39 条；2 个以上 ptr 无 u64 仅
  5 条、x25519 独占 3 ptr 零 u64；最宽 aes-gcm 对
  4 u64 6 ptr、次宽 spawn ext 与 pty spawn cwd
  3 u64 4 ptr）
- scripts/f64_count_ptr_count_joint_contract_audit.py
  extern f64 个数乘 ptr 个数联合普查（3 个 f64 档乘
  6 个 ptr 档 18 格只有 8 格有人、呈 L 形；f64 与 ptr
  永不同行、两路同行恰 0，单 f64 20、单 ptr 81、
  两路皆无 49；20 条 f64 出口全是 sa_math 且全回 f64、
  只有 atan2/hypot 带 2 个 f64；两路总量 22 对 141）
- scripts/f64_count_u64_count_joint_contract_audit.py
  extern f64 个数乘 u64 个数联合普查（3 个 f64 档乘
  5 个 u64 档 15 格只有 7 格有人、呈 L 形；两条标量路
  永不同行、两路同行恰 0，单 f64 20、单 u64 83、
  两路皆无 47，众数格 1 u64 占 61；u64 出口按
  61/16/4/2 分 1/2/3/4 个、最宽 aes-gcm 对 4 u64；
  两路总量 22 对 113，f64 对 ptr 与 u64 皆封死）
- scripts/f64_u64_ptr_three_lane_joint_contract_audit.py
  extern f64 乘 u64 乘 ptr 三路联合普查（3 乘 5 乘 7
  共 105 格只有 19 格有人；无一条出口三路同行，路数
  分布 0 路 30、1 路 56、2 路 64、3 路恰 0；唯一同行
  对是 u64 加 ptr 占满全部 64 条两路出口，20 条 f64
  全是独行 sa_math；ptr 档 5 为空、6 只有 aes-gcm 对
  兼最宽 4 u64 加 6 ptr；三路总量 22/113/141）
- scripts/i32_i64_f64_three_lane_joint_contract_audit.py
  extern i32 乘 i64 乘 f64 三路联合普查（4 乘 4 乘 3
  共 48 格只有 11 格有人；无一条出口三路同行，f64 与
  i32、i64 皆永不同行，唯一同行对是 i32 加 i64 共 4 条
  （fd_read/fd_write/lockf/fcntl）；存在模式无 92、单 i32
  22、单 f64 20、单 i64 12；众数格 0/0/0 占 92）
- scripts/i32_i64_ptr_three_lane_joint_contract_audit.py
  extern i32 乘 i64 乘 ptr 三路联合普查（4 乘 4 乘 7
  共 112 格只有 21 格有人；八种存在模式全有但三路同行
  只有 fd_read/fd_write 各 1/1/1，i32 加 i64 无缓冲是
  lockf/fcntl；存在模式单 ptr 61、无 51、i32 加 ptr 12、
  单 i32 10、i64 加 ptr 与单 i64 各 6；众数格 0/0/0 占 51）
- scripts/i32_u64_ptr_three_lane_joint_contract_audit.py
  extern i32 乘 u64 乘 ptr 三路联合普查（4 乘 5 乘 7
  共 140 格只有 28 格有人；八种存在模式全有，三路同行
  8 条（access/chmod/pty_poll/sigprocmask/getsockopt_int
  各 1/1/1，setsockopt 1/2/1、epoll_wait 1/2/2、
  spawn_command_ext 1/3/4），无一条 2 个以上 i32 与
  u64 加 ptr 同行；存在模式 u64 加 ptr 56、无 40、
  单 u64 17、单 ptr 11、单 i32 10；众数格 0/0/0 占 40）
- scripts/i64_u64_ptr_three_lane_joint_contract_audit.py
  extern i64 乘 u64 乘 ptr 三路联合普查（4 乘 5 乘 7
  共 140 格只有 24 格有人；存在模式只有七种，i64 加
  u64 无 ptr 一条都没有，三路同行只有 file_seek
  1/1/1 与 set_times_ms 2/1/1；存在模式 u64 加 ptr
  62、无 42、单 u64 19、单 ptr 11、单 i64 8、i64 加
  ptr 6；众数格 0/0/0 占 42）
- scripts/i32_i64_u64_three_lane_joint_contract_audit.py
  extern i32 乘 i64 乘 u64 三路联合普查（4 乘 4 乘 5
  共 80 格只有 18 格有人；存在模式只有七种，三条
  整数路从不同行一条出口；存在模式单 u64 71、无
  41、单 i32 12、单 i64 10、i32 加 u64 10、i32 加
  i64 4、i64 加 u64 2；众数格 0/0/1 占 52）
- scripts/i32_f64_u64_three_lane_joint_contract_audit.py
  extern i32 乘 f64 乘 u64 三路联合普查（4 乘 3 乘 5
  共 60 格只有 14 格有人；存在模式只有五种，f64 与
  i32、u64 皆永不同行，20 条 f64 全独行；存在模式
  单 u64 73、无 31、单 f64 20、单 i32 16、i32 加
  u64 10；众数格 0/0/1 占 54）
- scripts/i32_f64_ptr_three_lane_joint_contract_audit.py
  extern i32 乘 f64 乘 ptr 三路联合普查（4 乘 3 乘 7
  共 84 格只有 15 格有人；存在模式只有五种，f64 与
  i32、ptr 皆永不同行，20 条 f64 全独行；存在模式
  单 ptr 67、无 37、单 f64 20、i32 加 ptr 14、单
  i32 12；众数格 0/0/0 占 37）
- scripts/i64_u64_f64_three_lane_joint_contract_audit.py
  extern i64 乘 u64 乘 f64 三路联合普查（4 乘 5 乘 3
  共 60 格只有 11 格有人；存在模式只有五种，f64 与
  i64、u64 皆永不同行，20 条 f64 全独行；存在模式
  单 u64 81、无 33、单 f64 20、单 i64 14、i64 加
  u64 2；众数格 0/1/0 占 59）
- scripts/i64_f64_ptr_three_lane_joint_contract_audit.py
  extern i64 乘 f64 乘 ptr 三路联合普查（4 乘 3 乘 7
  共 84 格只有 14 格有人；存在模式只有五种，f64 与
  i64、ptr 皆永不同行，20 条 f64 全独行；存在模式
  单 ptr 73、无 41、单 f64 20、i64 加 ptr 8、单
  i64 8；众数格 0/0/0 占 41；十组三路联合至此全钉）
- scripts/five_lane_joint_contract_audit.py
  extern 五路全联合普查（i32/i64/u64/f64/ptr 五路同表，
  1680 格只有 39 格有人；存在模式只有 14 种，众数
  u64 加 ptr 54、单 f64 20、单 u64 17、无 14；f64 与
  任何其他路皆永不同行，单条最多三路；众数格
  0/0/1/0/1 占 20；参数类型序列 56 种、带返回 69 种）
- scripts/lane_count_return_joint_contract_audit.py
  extern 路数乘返回类型联合普查（4 个路数档乘 4 种
  返回共 16 格只有 9 格有人，3 路整行空；众数格
  2 路回 i64 占 48、次 1 路回 i64 占 22；f64 返回
  封死在 1 路 20 条 sa_math，u64 返回全表面仅 2 条
  （0 路 tls_get、1 路 modstate_get_u64）；2 路出口
  只回 i32 16 或 i64 48；返回总量 i64 87、i32 41、
  f64 20、u64 2，i64 在每个存在的路数档皆众数）
- scripts/arity_lane_count_joint_contract_audit.py
  extern arity 乘路数联合普查（arity 0 到 12 共 13 档
  乘路数 0/1/2/3 共 52 格只有 17 格有人，arity 跳过
  7/8/11，3 路整列空；众数格 arity 1 一路 32、次
  arity 3 两路 19；0 路最宽 arity 3、1 路最宽 5，
  arity 6 以上 7 条全是两路 u64 加 ptr、最宽 12 参
  spawn_command_ext，宽签名必是缓冲签名）
- scripts/family_lane_count_joint_contract_audit.py
  extern family 乘路数联合普查（39 family 乘路数
  0/1/2/3 共 156 格只有 53 格有人，3 路整列空；
  28 个 mono 路数 family 覆盖 59 条但 22 个是单例，
  多出口 mono 只有 math 20 条一路、std_fs 7 条两路、
  signal 4 条零路等六家；std_net/fs/pty 全拆 1/2 路
  且两路众数；只有 term/thr/unix 跨三档，env 与
  std_process 跳过一路整档 0/2 分裂）
- scripts/u64_count_return_joint_contract_audit.py
  extern u64 路计数乘返回类型联合普查（u64 计数 0 到 4
  共 5 档乘 4 种返回共 20 格只有 12 格有人，计数总量
  67/61/16/4/2；f64 返回 20 条全封在 0 u64 行，u64
  返回仅 thr_tls_get 与 modstate_get_u64 两条，2 个
  以上 u64 参只回 i32/i64；众数格 1 u64 回 i64 占
  47，4 u64 行只有 aes_gcm 一对且全回 i32）
- scripts/i64_count_return_joint_contract_audit.py
  extern i64 路计数乘返回类型联合普查（i64 计数 0 到 3
  共 4 档乘 4 种返回共 16 格只有 8 格有人，计数总量
  134/13/1/2、仅 16 条出口吃 i64 参共 21 个；f64 与
  u64 返回全封在 0 i64 行，吃 i64 参只回 i32/i64，
  2 个以上只有 set_times_ms/setitimer/ioctl 三条且
  全回 i64；众数格 0 i64 回 i64 占 75 正好半面）
- scripts/i64_count_ptr_count_joint_contract_audit.py
  extern i64 路数乘 ptr 路数联合普查（i64 计数 0 到 3
  共 4 档乘 ptr 计数 0 到 6 共 7 档 28 格只有 12 格
  有人，行总量 134/13/1/2、列总量 69/41/30/4/4/0/2；
  3 个以上 ptr 的 10 条全封在 0 i64 行，吃 i64 的
  16 条带 ptr 与不带正好 8/8 且至多 2 ptr；众数格
  0/0 占 61，i64 最大格 1/0 只有 7）
- scripts/i64_count_u64_count_joint_contract_audit.py
  extern i64 路数乘 u64 路数联合普查（i64 计数 0 到 3
  共 4 档乘 u64 计数 0 到 4 共 5 档 20 格只有 9 格
  有人，行总量 134/13/1/2、列总量 67/61/16/4/2；
  2 个以上 u64 的 22 条全封在 0 i64 行，两路同行
  只有 file_seek 与 set_times_ms 两条；i64 独行 14、
  u64 独行 81、两路皆无 53；众数格 0/1 占 59）
- scripts/f64_count_i64_count_joint_contract_audit.py
  extern f64 路数乘 i64 路数联合普查（f64 计数 0 到 2
  共 3 档乘 i64 计数 0 到 3 共 4 档 12 格只有 6 格
  有人，行总量 130/18/2、列总量 134/13/1/2；两路
  完全不相交、同行 0 条，f64 独行 20 条正是 sa_math
  全族（18 条一元加 atan2/hypot 二元，纯 f64 进出）、
  i64 独行 16、两路皆无 114；众数格 0/0 占 114）
- scripts/i32_count_return_joint_contract_audit.py
  extern i32 路数乘返回类型联合普查（i32 计数 0 到 3
  共 4 档乘 4 种返回 16 格只有 9 格有人，行总量
  124/18/7/1；吃 i32 的 26 条只回 i32/i64 共 15/11，
  f64 与 u64 返回全封在 0 i32 行；2 个以上尾巴 8 条
  7 条回 i32，3 i32 行只有 sa_dup2；众数格 0/i64
  占 76）
- scripts/i32_count_ptr_count_joint_contract_audit.py
  extern i32 路数乘 ptr 路数联合普查（i32 计数 0 到 3
  共 4 档乘 ptr 计数 0 到 6 共 7 档 28 格只有 13 格
  有人，行总量 124/18/7/1、列总量 69/41/30/4/4/0/2；
  两路同行 14 条、i32 独行 12、ptr 独行 67、皆无 57，
  同行 11 条是 1 乘 1，3 个以上 ptr 旁带 i32 只有
  spawn_command_ext；2 个以上 i32 尾巴 8 条 7 条无 ptr；
  众数格 0/0 占 57）
- scripts/i32_count_u64_count_joint_contract_audit.py
  extern i32 路数乘 u64 路数联合普查（i32 计数 0 到 3
  共 4 档乘 u64 计数 0 到 4 共 5 档 20 格只有 12 格
  有人，行总量 124/18/7/1、列总量 67/61/16/4/2；
  两路同行只有 10 条、i32 独行 16、u64 独行 73、
  皆无 51，同行 6 条是 1 乘 1，3 个以上 u64 旁带
  i32 只有 spawn_command_ext；2 个以上 i32 尾巴 8 条
  7 条无 u64；众数格 0/1 占 54、次 0/0 占 51）
- scripts/i32_count_i64_count_joint_contract_audit.py
  extern i32 路数乘 i64 路数联合普查（i32 计数 0 到 3
  共 4 档乘 i64 计数 0 到 3 共 4 档 16 格只有 9 格
  有人，行总量 124/18/7/1、列总量 134/13/1/2；
  两路同行只有 4 条、i32 独行 22、i64 独行 12、
  皆无 112，同行是 fd_read/fd_write 的 1 乘 1 加
  fcntl/lockf 的 2 乘 1，2 个以上 i64 旁带 i32
  一条都没有；众数格 0/0 占 112、次 1/0 占 16）
- scripts/i32_count_f64_count_joint_contract_audit.py
  extern i32 路数乘 f64 路数联合普查（五路两两交叉
  最后一对，i32 计数 0 到 3 共 4 档乘 f64 计数 0 到 2
  共 3 档 12 格只有 6 格有人，行总量 124/18/7/1、
  列总量 130/18/2；两路完全不相交、同行 0 条，
  i32 独行 26、f64 独行 20 正是 sa_math 全族、
  皆无 104；2 个以上 i32 尾巴 8 条无一带 f64，
  2 f64 列只有 atan2、hypot；众数格 0/0 占 104、
  次 0/1 与 1/0 并列 18）
- scripts/fd_io_contract_audit.py fd 读写/close 契约
  （sa_fd_read/write/close 吃裸 fd 非 fd+1000000、read/write
  放 GIL 并紧贴取 errno、close 不放 GIL 宿主挂死带全 VM、
  bounce_in 钳制、dup 陈旧 errno 守卫）
- scripts/fixture_pair_surface_audit.py 配对夹具不落单（.mli/.ml、
  unix_probes .sa/.out 与生成器/run 名单、snapshot 期望）
- scripts/flatten_sh_surface_audit.py flatten 两代脚本承重面
  （HEAD/REF 校验、前缀 sed、探针桩断言与 ENOSYS 清单逐行钉死）
- scripts/fn_limit_linker_knob_claim_audit.py 函数上限与
  链接器开关声称与前端、splitter 一致
- scripts/fork_spawn_pipe_close_contract_audit.py fork/spawn/
  pipe-close 失败契约（fork ENOSYS 前端 loud 抛 Unix_error、
  open_process 异常关管道两端再抛、u_spawn 无调用方未复活；
  sunny 106637 serve 卡 sqlite 子进程 fork 的前端面）
- scripts/fs_path_contract_audit.py FS 路径契约（二十六出口
  无能力门宿主必须全供、两族错误形状不可混：fs 族 status 加
  sa_last_errno 与 stat/access/chmod 族负 errno、open 的 sa
  访问位加 Linux custom 位与句柄 fd+1000000、exists status 0
  为真、readdir 快照无 free 且 entry 状态/kind 被忽略、stat
  144 字节内核布局、read_link 512 截断与 canonicalize 坏链
  原样回两静默角明示）
- scripts/frontend_cache_audit.py 前端缓存键看见前端读的一切
- scripts/frontend_cache_surface_audit.py 前端缓存承重面
  （key 构成/stamp tail/退出形状逐行钉，漂移红探针）
- scripts/gate_coverage_audit.py 每个测试在门禁里或明示手工
- scripts/gc_claim_audit.py GC 形状与 Gc.get/set 声称与实现一致
- scripts/gc_runtime_knob_claim_audit.py 十三个 GC 运行时
  开关声称与运行时一致
- scripts/gil_release_contract_audit.py GIL 释放契约
  （恰二十个 release/acquire 窗口、十九窗单出口加 accept
  窗 tcp/unix 分支、二十一个可阻塞出口全名单、其余出口
  持锁阻塞即冻全 VM、单线程 token 0 快路径、窗口内地址
  只许栈槽与 per-thread scratch 永不堆地址、五窗在
  acquire 前捕获 errno 宿主须在出口返回时已定版）
- scripts/gitignore_audit.py .gitignore 覆盖每个 test 工作目录
- scripts/handle_shape_contract_audit.py 句柄形状普查
  （同一 fd 三种形状：open_options/dup_raw 的 out 是句柄字
  fd+1000000 三处前端减偏移、net 家族六出口七描述符的 out
  是指针且首字裸 fd 不减、十处句柄入参前端先加 1000000、
  dup 裸 fd 进句柄字出、readdir 的 1000000 是条数上限不是
  句柄）
- scripts/jobs_default_claim_audit.py JOBS 默认三处口径与
  README 一致
- scripts/keep_sa_claim_audit.py KEEP_SA 声称与 compile.sh 一致
- scripts/last_run_evidence_audit.py last-run 历史账的年代与覆盖口径
- scripts/line_ending_surface_audit.py 行尾面（BOM 零出现、
  CRLF 只在 pty.out 恰五处、孤 CR 只在十三件二进制夹具）
- scripts/license_surface_audit.py 许可面（版权词只在
  vendored 与上游 stdlib 加两件既有审计、许可文件恰两件）
- scripts/markdown_surface_audit.py 跟踪 markdown 面（唯一一级
  标题/层级不跳/围栏成对/无方括号链接，LICENSE 例外集钉住）
- scripts/marshal_interop_surface_audit.py test/marshal_interop
  双向互通形状（双写字节全等、四读一致、闭包拒读名逐行钉）
- scripts/math_contract_audit.py 数学契约
  （二十出口无能力门宿主必须全供、裸 f64 bits 过界不装箱、
  atan2/hypot 参数序不换、log2 只有 Float.log2、无 pow 出口
  前端用 log/exp 加整数平方乘、数学调用不是收集点宿主必须
  纯函数不分配不回调不陷阱、定义域错答 NaN/inf 不抛异常、
  负零必须保留）
- scripts/mem_block_contract_audit.py 内存块契约
  （memset/memmove/memcmp 三裸出口无能力门宿主必须全供、
  memset 十五调十二零两毒 90 一变量 c 取低字节恰填 n、
  memmove 十七调须真重叠安全非 memcpy、指针不对齐 n 可零、
  memcmp 两调只读等零与符号须无符号字节序、幅度不读）
- scripts/memory_contract_audit.py 内存契约
  （mmap/mprotect 两裸系统调用无能力门宿主必须全供、无
  munmap/madvise/brk 出口、只匿名 fd=-1 flags 只 16418/
  16434 prot 只 0/3、失败答负 errno 响亮死不重试、
  MAP_FIXED 换页必须答准地址否则 RETMAP 死、预留 prot-0
  不许按跨度收费、commit 从底 mprotect、页大小 4096 写死）
- scripts/mli_interface_surface_audit.py 跟踪 .mli 接口面
  （恰十六件、自有接口不超十六行、vendored 头与声明普查下限）
- scripts/notty_term_claim_audit.py Term.create 可用声称与门禁一致
- scripts/ocaml_arg_surface_audit.py 前端自身命令行面
  （Arg/argv/Sys.argv 确集、parse_expand/read_arg 与
  spec 构造子拼写全零）
- scripts/ocaml_callback_surface_audit.py 前端自身 Callback 面
  （前端不调用 Callback、register 只在注释与预载探针、
  caml_register_named_value 丢弃注册、call-in 拼写全零）
- scripts/ocaml_collection_surface_audit.py 前端自身集合面
  （List/Array/Option 确集、fold_right/unsafe 数组/
  seq 转换/排序稳定性切换拼写全零）
- scripts/ocaml_container_surface_audit.py 前端自身容器面
  （Queue/Stack/Set/Map 确集、未用入口与 Set.Make/
  Map.Make 函子拼写全零）
- scripts/ocaml_env_surface_audit.py 前端自身环境面
  （getenv_opt/argv/executable_name/set_signal 确集、
  平台形状拼写全零、Sys.getenv 只在注释）
- scripts/ocaml_exception_surface_audit.py 前端自身异常面
- scripts/ocaml_gc_surface_audit.py 前端自身 Gc 面
  （Gc 入口与十一个原语行确集、79 个 ocaml_gc_* 运行时名
  确集、Memprof/full_major/平滑内部拼写全零）
- scripts/ocaml_io_surface_audit.py 前端自身标准 IO 面
  （stdin/stdout/stderr/flush 与 print/prerr/input/output
  确集、sa_io_* 运行时名确集、input_all 等拼写全零）
- scripts/ocaml_lazy_surface_audit.py 前端自身延迟与小模块面
- scripts/ocaml_lexing_surface_audit.py 前端自身词法与字符面
  （Lexing 位置/Char/Uchar/Stream 确集、
  Parsing/Genlex 全零）
  （Lazy/lazy/force 与 Seq/Result/Queue/Stack/Fun/
  Atomic/Either 确集、Domain/Effect/Graphics 全零）
  （failwith/invalid_arg/raise/exit/at_exit 与内建异常
  拼写确集、Pervasives/register_exception/reraise 全零）
- scripts/ocaml_marshal_surface_audit.py 前端自身 Marshal 面
  （裸 Marshal 与完整入口确集、Closures 标志、七个 marshal
  运行时缝与六个 caml 值通道名确集、No_sharing/Compat_32 全零）
- scripts/ocaml_weak_ephemeron_surface_audit.py 前端自身
  Weak/Ephemeron 面（裸 Weak/Ephemeron 与入口确集、
  caml_weak 五名/caml_ephe 十四名/ocaml_ephe 六名与 GC 侧
  四名运行时缝确集、open 与 sa_ 第二命名空间全零）
- scripts/ocaml_obj_surface_audit.py 前端自身 Obj 面
  （裸 Obj 与完整入口确集、caml_obj 十名/ocaml_obj 三名与
  GC 侧 is_obj 三谓词运行时缝确集、open 与 sa_ 第二命名空间全零）
- scripts/ocaml_stdlib_surface_audit.py 前端自身 Stdlib 面
  （裸 Stdlib 与点号入口确集、引号单元名与 Stdlib__ 前缀、
  小写 stdlib 生成器缝确集、open/Pervasives 与第二命名空间全零）
- scripts/ocaml_labels_surface_audit.py 前端自身 Labels 面
  （大写 *Labels 普查与引号单元名确集、别名映射箭头计数、
  StdLabels 路径拼写与后缀构造、MoreLabels 与第二命名空间全零）
- scripts/ocaml_random_surface_audit.py 前端自身 Random 面
  （裸 Random 与引号单元名确集、点号入口仅 Random.int、
  ocaml_random_seed/sa_crypto_random_bytes 熵缝确集、
  open/Random__/Random.State 全零）
- scripts/ocaml_camlinternal_surface_audit.py 前端自身
  Camlinternal 面（裸名与引号单元名确集、点号入口仅
  Type_mismatch/output_acc/concat_fmt/Undefined、
  open/不存在内部单元/小写缝全零）
- scripts/ocaml_complex_surface_audit.py 前端自身
  Complex 面（裸名仅预载探针 Complex.zero 字符串 1 处、
  引号单元名/小写缝/open/Complex__ 全零、无 vendored
  complex 单元）
- scripts/ocaml_seq_surface_audit.py 前端自身 Seq 面
  （裸 Seq 与引号单元名确集、点号入口仅 Seq.map、
  小写 seq 缝词形确集、open/Seq__ 全零）
- scripts/ocaml_either_surface_audit.py 前端自身
  Either 面（裸名仅 dce 注释英文 Either 2 处、
  引号单元名/点号入口/open/Either__ 全零、无
  vendored either 单元）
- scripts/ocaml_result_surface_audit.py 前端自身
  Result 面（裸名 4 处构成确集、引号单元名在依赖表、
  点号入口仅 bind 注释与 map 探针名、小写 result
  缝词形确集、open/Result__ 全零）
- scripts/ocaml_dynlink_surface_audit.py 前端自身
  Dynlink 面（裸名/引号单元名/点号入口/open/
  Dynlink__/小写缝全零、无 vendored dynlink 单元，
  绑 README 没做声明）
- scripts/ocaml_bigarray_surface_audit.py 前端自身
  Bigarray 面（裸名仅 main Gc custom_* 注释 1 处、
  引号单元名/点号入口/open/Bigarray__/小写缝全零、
  无 vendored bigarray 单元，绑 README 没做声明）
- scripts/ocaml_graphics_surface_audit.py 前端自身
  Graphics 面（裸名/引号单元名/点号入口/open/
  Graphics__/小写缝全零、无 vendored graphics 单元，
  绑 README 没做声明，未做四件至此齐）
- scripts/ocaml_channel_surface_audit.py 前端自身
  In_channel/Out_channel 面（裸名 main 3/4、引号依赖行、
  点号仅 stdin/stdout 预载探针、open/mangled 全零、
  小写 channel 缝确集、vendored 单元在位）
- scripts/ocaml_uchar_surface_audit.py 前端自身
  Uchar 面（裸名 main 13、引号依赖行 8、点号仅
  of_int 预载探针、open/mangled/小写缝全零、
  tracked 路径恰 vendored 单元、非 bin 提及确集）
- scripts/ocaml_atomic_surface_audit.py 前端自身
  Atomic 面（裸名 main 5、引号依赖行 2、点号仅
  make 预载探针、open/mangled 全零、小写缝 main
  散文 5、tracked 路径恰三条、非 bin 提及确集）
- scripts/ocaml_fun_surface_audit.py 前端自身 Fun
  面（裸名 dce 8/main 39、引号单元名 main 13、点号
  恰 protect/Finally_raised/id、const/flip/negate
  只以引号对出现、open/mangled 全零、非 bin 提及确集）
- scripts/ocaml_unit_surface_audit.py 前端自身 Unit
  面（裸名 main 4 全构造子、引号/点号/open/mangled/
  Stdlib.Unit 全零、无 vendored unit.ml、小写缝
  dce 51/main 383/spawn_plan 13、非 bin 提及确集）
- scripts/ocaml_option_surface_audit.py 前端自身
  Option 面（裸名 dce 54/main 143/spawn_plan 7、
  引号单元名 main 3、is_some/join/fold 单点入口、
  open/mangled/Stdlib.Option 全零、非 bin 提及确集）
- scripts/ocaml_list_surface_audit.py 前端自身 List
  面（裸名 dce 260/main 753/spawn_plan 44、引号单元名
  main 20/spawn_plan 2、collection 未点名的 17 个在用
  入口、open List main 1、Stdlib.List main 5、mangled
  全零、非 bin 提及 178 文件共 970 次）
- scripts/ocaml_array_surface_audit.py 前端自身 Array
  面（裸名 dce 320/main 128/spawn_plan 10、引号单元名
  main 41/spawn_plan 1、collection 未点名的 9 个在用
  入口、Stdlib.Array main 1、open/mangled 全零、
  非 bin 提及 96 文件共 546 次）
- scripts/ocaml_bytes_surface_audit.py 前端自身 Bytes
  面（裸名 dce 323/main 68/spawn_plan 0、引号单元名
  main 37 加引号 Bytes.create 3、string 未点名的 17 个
  在用入口含端序存取与 blit 家族、open/mangled/
  Stdlib.Bytes 全零、非 bin 提及 73 文件共 430 次）
- scripts/ocaml_buffer_surface_audit.py 前端自身 Buffer
  面（裸名 dce 209/main 145/spawn_plan 9、引号单元名
  main 18 加引号 Buffer.create 1、string 未点名的 11 个
  在用入口、open/mangled/Stdlib.Buffer 全零、
  非 bin 提及 36 文件共 338 次）
- scripts/ocaml_char_surface_audit.py 前端自身 Char
  面（裸名 dce 106/main 35/spawn_plan 2、引号单元名
  main 14 加引号点号拼写 6、open/mangled/Stdlib.Char/
  Char.t 全零、非 bin 提及 49 文件共 215 次）
- scripts/ocaml_digest_surface_audit.py 前端自身
  Digest 面（裸名 dce 36/main 38、引号单元名 main
  16 为 arity 表 4 行加原语表 12 行、官方
  digest.ml 未 vendored 由前端自实现、open/
  mangled/Stdlib.Digest/Digest.t/subbytes 全零、
  非 bin 提及 13 文件共 126 次）
- scripts/ocaml_file_surface_audit.py 前端自身文件面
  （channel 开关/Unix 描述符 IO/stat/目录确集、
  unlink/chmod/access 等破坏与元数据拼写全零）
- scripts/ocaml_filename_surface_audit.py 前端自身路径面
  （Filename concat/basename/dirname/temp_file 确集、
  quote/chop_extension/相对路径拼写全零）
- scripts/ocaml_format_surface_audit.py 前端自身格式化与参数解析面
  （Printf/Format/Scanf/Arg/Printexc 确集、stdin 扫描/
  Format 标准输出/Arg usage/回溯打印拼写全零）
- scripts/ocaml_hash_surface_audit.py 前端自身哈希与摘要面
  （Hashtbl/Digest 确集、randomize/seeded hash/
  seq 转换/Digest channel 拼写全零）
- scripts/ocaml_net_time_surface_audit.py 前端自身网络与时间面
  （网络拼写全零、gettimeofday/Sys.time/sleepf/select/
  setitimer/getpid 确集、日历与主机身份拼写全零）
- scripts/ocaml_numeric_surface_audit.py 前端自身数值面
  （Int64/Int32/Float/Int/Bool/Nativeint 确集、浮点
  解析与超越函数/logxor/宽松解析拼写全零）
- scripts/ocaml_process_surface_audit.py 前端自身进程面
  （fork/wait/kill/pipe 确集、shell-out 与 exec 全零、
  Sys.command 只在注释与错误串）
- scripts/ocaml_printexc_surface_audit.py 前端自身 Printexc 面
  （裸 Printexc 与入口确集、九个 caml backtrace 外部缝确集、
  print/backtrace_slots/第二命名空间拼写全零）
- scripts/ocaml_printf_surface_audit.py 前端自身 Printf
  面（裸名 dce 40/main 147/spawn_plan 5、引号单元名
  main 8 为 vendored 依赖行加六个依赖方加快速路径
  匹配器、open/mangled/Stdlib.Printf/Printf.t 与
  ifprintf 等延续入口全零、非 bin 提及 180 文件共
  1123 次）
- scripts/ocaml_runtime_surface_audit.py 前端自身运行时内省面
  （Marshal/Obj/Gc/Thread/Mutex/Condition 确集、digest 解串/
  Obj.dup/Thread.kill/随机播种/Dynlink 全零）
- scripts/ocaml_scanf_surface_audit.py 前端自身 Scanf
  面（裸名 main 10 为注释 8 加引号单元名 1 加引号
  Scanf.sscanf 1、dce/spawn_plan 全零、官方 scanf.ml
  整源 vendored 依赖行确集、open/mangled/Scanf.t
  全零、非 bin 提及 18 文件共 140 次）
- scripts/ocaml_bool_surface_audit.py 前端自身 Bool
  面（裸名 main 3 全引号拼写：vendored 依赖行加 Arg
  规格名加引号 Bool.not、dce/spawn_plan 全零、
  open/mangled/Stdlib.Bool/Bool.t 与余入口全零、
  vendored bool.ml 的 of_string 在注释里、非 bin
  提及 5 文件共 25 次）
- scripts/ocaml_float_surface_audit.py 前端自身 Float
  面（裸名 main 74 为引号单元名 34 加点号 14 加
  `Float 标签 12 加注释 14、dce/spawn_plan 全零、
  入口走引号派发对、无 vendored float.ml、open/
  mangled/Float.t 与余入口全零、非 bin 提及 12
  文件共 66 次）
- scripts/ocaml_int_surface_audit.py 前端自身 Int
  面（裸名 main 12 为引号单元名 10 加引号
  Int.max_int 加注释 1、从不普通调用 Int、
  dce/spawn_plan 全零、open/mangled/Stdlib.Int/
  Int.t 与余入口全零、vendored int.ml 的
  of_string 在注释里、非 bin 提及 19 文件共
  93 次）
- scripts/ocaml_int32_surface_audit.py 前端自身 Int32
  面（裸名 dce 10 为点号 9 加注释 1、main 26 为引号
  单元名 10 加点号 8 加注释 8 且真调用仅 of_int/to_int
  各 1、spawn_plan 全零、open/mangled/Stdlib.Int32/
  Int32.t 与余入口全零、无 vendored int32.ml 只走引号
  派发行、非 bin 提及 13 文件共 120 次）
- scripts/ocaml_int64_surface_audit.py 前端自身 Int64
  面（裸名 dce 8 为点号 5 加 open 2 加注释 1、main 169
  为引号单元名 10 加点号 148 加注释 11、spawn_plan
  全零、mangled/Stdlib.Int64/Int64.t 与余入口全零、
  无 vendored int64.ml 只走引号派发行、非 bin 提及
  25 文件共 255 次）
- scripts/ocaml_nativeint_surface_audit.py 前端自身
  Nativeint 面（裸名 main 12 为引号单元名 6 加引号
  Nativeint.of_string/zero 加注释 4、从不普通调用
  Nativeint、dce/spawn_plan 全零、open/mangled/
  Stdlib.Nativeint/Nativeint.t 与余入口全零、无
  vendored nativeint.ml 只走引号派发行、非 bin 提及
  11 文件共 46 次）
- scripts/ocaml_hashtbl_surface_audit.py 前端自身
  Hashtbl 面（裸名 dce 128 全点号、main 408 为引号
  单元名 5 加点号 400 加注释 3、spawn_plan 3 全点号、
  点号入口确集含 Make 2 与 Hashtbl.t 20、引号点号仅
  Hashtbl.create 1、open/mangled/Stdlib.Hashtbl 与
  reset/copy/seq/randomize 等余入口全零、vendored
  hashtbl.ml 在、非 bin 提及 24 文件共 189 次）
- scripts/ocaml_set_surface_audit.py 前端自身 Set 面
  （裸名 main 8 为 Misc.Stdlib.String.Set 5 加引号单元名
  1 加注释 2、dce/spawn_plan 全零、前端从不直调 Set 点号
  入口、open/mangled/Stdlib.Set 与 Make/empty/add/union
  等余入口全零、vendored set.ml 在、非 bin 提及 5 文件
  共 20 次）
- scripts/ocaml_map_surface_audit.py 前端自身 Map 面
  （裸名 main 1 恰为引号单元名、dce/spawn_plan 全零、
  点号入口全空前端从不直调 Map、open/mangled/
  Stdlib.Map 与 Make/empty/add/find 等余入口全零、
  vendored map.ml 在、非 bin 提及 7 文件共 18 次）
- scripts/ocaml_queue_surface_audit.py 前端自身 Queue 面
  （裸名 main 13 为引号单元名 2 加点号 9 加注释 2、点号真
  代码仅 code_queue 工作队列 t/create/add/is_empty/pop
  五处、引号 Queue.create 1 与注释 Empty 3、open/mangled
  与 push/take/peek/transfer 等余入口全零、vendored
  queue.ml 在、非 bin 提及 7 文件共 44 次）
- scripts/ocaml_stack_surface_audit.py 前端自身 Stack 面
  （裸名 main 3 为引号单元名 2 加引号 Stack.create 1、
  dce/spawn_plan 全零、前端从不直调 Stack、open/mangled/
  Stdlib.Stack 与 push/pop/top 等余入口全零、vendored
  stack.ml 在、非 bin 提及 6 文件共 75 次）
- scripts/ocaml_mutex_surface_audit.py 前端自身 Mutex 面
  （裸名 main 10 为引号单元名 3 加点号 3 加注释 4、点号
  仅引号 Mutex.create 与 Sys_error 串内 lock/unlock、
  前端从不直调 Mutex、open/mangled/Stdlib.Mutex 与
  t/try_lock/protect 全零、vendored mutex.ml 在、
  非 bin 提及 24 文件共 176 次）
- scripts/ocaml_condition_surface_audit.py 前端自身 Condition 面
  （裸名 main 8 为引号单元名 3 加点号 2 加注释 3、点号
  仅引号 Condition.create 与 Sys_error 串内 wait、
  前端从不直调 Condition、open/mangled/Stdlib.Condition 与
  t/signal/broadcast 全零、vendored condition.ml 在、
  非 bin 提及 12 文件共 47 次）
- scripts/ocaml_semaphore_surface_audit.py 前端自身 Semaphore 面
  （裸名 main 5 为引号单元名 3 加点号 2、注释残差零、点号
  仅 invalid_arg 串内 Counting.init 与引号 Binary.make、
  前端从不直调 Semaphore、open/mangled/Stdlib.Semaphore 与
  Counting/Binary 余入口全零、vendored semaphore.ml 在、
  非 bin 提及 2 文件共 24 次）
- scripts/ocaml_event_surface_audit.py 前端自身 Event 面
  （裸名 main 7 为引号单元名 3 加点号 3 加注释 1、点号
  仅错误串内 choose/sync 与引号 new_channel、
  前端从不直调 Event、open/mangled/Stdlib.Event 与
  channel/event/select/wrap_abort 全零、vendored event.ml 在、
  非 bin 提及 3 文件共 62 次）
- scripts/ocaml_notty_uutf_surface_audit.py 前端自身 Notty/Uutf 库面
  （六库单元裸名全在 main：Notty 8 为引号 4 加点号 1 加注释 3、
  Notty_unix 7、Notty_uucp 4 全引号、Notty_uucp_data 3 全引号、
  Notty_grapheme_cluster 4、Uutf 5；点号仅引号预载探针
  Notty.I.empty/Uutf.decoder 与注释内 Notty_unix.Term，
  前端从不直调 vendored 库、open/mangled/Stdlib.Notty 全零、
  六库单元在、非 bin Notty 提及 4 文件共 9 次、Uutf 1 文件 2 次）
- scripts/ocaml_compiler_libs_surface_audit.py 前端自身
  compiler-libs 核心面（Typedtree/Asttypes 只 open 无点号、
  Tast_iterator/Env/Ident/Location/Predef/Types/Path 点号构成
  逐件钉住、余十五单元只在 main、十九命名单元全零、
  非 bin Typedtree 提及 2 文件各 1 次）
- scripts/ocaml_backend_units_surface_audit.py 前端自身
  bytecomp/optcomp 后端单元面（52 个命名后端单元 48 个
  bin 全零，Closure/Inlining/Split/Emit 各 1 且全在 dce
  注释、从不点号/引号/open；小写 lambda 仅 main 注释 1，
  bytecomp/optcomp/middle_end 与库拼写全零，前端停在
  Typedtree 层不依赖 stock 后端管线）
- scripts/ocaml_toolchain_surface_audit.py 前端自身外部
  OCaml 工具链面（bin 只在 main 提及 ocamldep 14、ocamlc
  10、ocamlopt 1、ocamlfind 1 且从不引号，驱动靠
  ocamldep 定序、ocamlc 出 cmi 当裁判、无 package
  flags；findlib/opam/ocamlbuild/menhir/camlp4/ppx 等
  十四件 bin 全零）
- scripts/ocaml_parsing_genlex_surface_audit.py 前端自身
  Parsing/Genlex 面（vendored stdlib 39 单元无
  parsing.ml/genlex.ml，bin 对两单元及 Parse_error/
  parser_tables/caml_parse 等八 token 全零，小写
  parsing 仅 dce 2/main 3 的英文词；非 bin .ml 仅
  camlinternalFormat 注释 Parsing 1 与 examples 自备
  Parse_error 4）
- scripts/ocaml_threadunix_surface_audit.py 前端自身
  ThreadUnix 缺席面（vendored stdlib 41 单元无
  threadUnix.ml，bin 对 ThreadUnix 各拼写与
  timed_wait 全零、wait_pid 仅 main 注释 1；非 bin
  .ml 仅 stdlib/thread.ml 头注释明说不在加其
  wait_pid 转发 Unix 各 1）
- scripts/ocaml_runtime_events_surface_audit.py 前端自身
  Runtime_events 缺席面（vendored stdlib 41 单元无
  runtime_events.ml，全部跟踪 .ml 对 Runtime_events
  各拼写、caml_runtime_events_* 入口与 user_event/
  ring_buffer 全零，无 runtime_event 路径）
- scripts/ocaml_domain_effect_surface_audit.py 前端自身
  Domain/Effect 缺席面（vendored stdlib 41 单元无
  domain.ml/effect.ml，全部跟踪 .ml 对 Domain/Effect
  与 perform/discontinue/Multicore/Fiber 全零，
  无 domain/effect 路径；4.14.1 钉下无多核单元）
- scripts/ocaml_oo_surface_audit.py 前端自身 Oo
  缺席面（vendored stdlib 41 单元无 oo.ml，全部
  跟踪 .ml 对 Oo/CamlinternalOO/caml_oo 全零，
  无 oo/object 路径；bin/main 对类明示
  unsupported classes，响亮报错不半吊子解析）
- scripts/ocaml_num_bigint_surface_audit.py 前端自身
  num/Big_int 缺席面（vendored stdlib 41 单元无
  num.ml/big_int.ml/ratio.ml，全部跟踪 .ml 对
  Big_int/Ratio/Arith_status 与 Zarith 全零，Num
  仅本地 variant 构造子；无 num/big_int/ratio 路径）
- scripts/ocaml_spacetime_memprof_surface_audit.py 前端自身
  Spacetime/Memprof 缺席面（vendored stdlib 41 单元无
  spacetime.ml，全部跟踪 .ml 对 Spacetime/Memprof/
  Eventlog 全零，profiling 仅 bin/dce 注释 2 处；
  无 spacetime/memprof/profiling 路径）
- scripts/ocaml_legacy_pervasives_stream_surface_audit.py
  前端自身旧 Pervasives/Stream 缺席面（vendored stdlib
  41 单元无 pervasives.ml/stream.ml，全部跟踪 .ml 对
  Pervasives 全零，Stream 仅 bin/main 注释 3 处加 lazy
  项目自有 stream 模块 6 处，用户自有 Stream 继续遮蔽
  缺席的旧名）
- scripts/ocaml_dbm_surface_audit.py 前端自身 Dbm
  缺席面（vendored stdlib 41 单元无 dbm.ml，全部跟踪
  .ml 对 Dbm/dbm/caml_dbm/Dbm_error/opendbm/DBM 全零，
  无 dbm 路径，用户自有 Dbm 继续遮蔽缺席的 stock 名）
- scripts/ocaml_toplevel_surface_audit.py 前端自身
  toplevel 缺席面（vendored stdlib 41 单元无
  toploop.ml，全部跟踪 .ml 对 Toploop/Topdirs/
  Genprintval/Topcommon/Toplevel/toplevel 全零，
  无 toploop/toplevel 路径，AOT 前端无 REPL，
  用户自有 Toploop 继续遮蔽缺席的 stock 名）
- scripts/ocaml_debugger_surface_audit.py 前端自身
  ocamldebug 调试器缺席面（vendored stdlib 41 单元
  无 debugger 单元，全部跟踪 .ml 对 Debugger/
  Debugcom/ocamldebug/caml_debug 全零，debugger 一词
  仅 stdlib/marshal.ml 上游注释 1 处，无 debugger
  路径，AOT 前端无字节码解释器可挂调试器，用户
  自有 Debugger 继续遮蔽缺席的 stock 名）
- scripts/ocaml_ocamldoc_surface_audit.py 前端自身
  ocamldoc 文档生成缺席面（vendored stdlib 41 单元
  无 odoc 单元，全部跟踪 .ml 对 Odoc 前缀单元/
  ocamldoc/odoc 全零，无 odoc 路径，AOT 前端不
  生成文档，用户自有 Odoc_info 继续遮蔽缺席的
  stock 名）
- scripts/ocaml_ocamllex_ocamlyacc_surface_audit.py 前端自身
  ocamllex/ocamlyacc 生成器缺席面（无跟踪 .mll/.mly
  源，vendored stdlib 41 单元无 lexing/parsing 单元，
  全部跟踪 .ml 对 ocamllex/ocamlyacc/Lexgen 全零，
  无 lex/yacc 路径，AOT 前端不跑词法/语法生成器，
  用户 .mll/.mly 工程在此无生成步骤）
- scripts/ocaml_ppx_camlp4_surface_audit.py 前端自身
  ppx/camlp4 预处理缺席面（全部跟踪 .ml 对
  ppx/camlp4/camlp5/Ppxlib/Ast_mapper 全零，跟踪
  .ml/.mli 无 deriving 属性，Parsetree 仅 main 1 处
  前端自读属性，无 ppx/camlp 路径，AOT 前端不跑
  预处理，用户 ppx 扩展在此无展开步骤）
- scripts/ocaml_opam_findlib_surface_audit.py 前端自身
  opam/findlib 包管理缺席面（无跟踪 .opam/.install/
  META 文件，全部跟踪 .ml 对 opam/findlib/Findlib/
  Fl_package_base 全零，无 opam/findlib 路径，驱动
  走显式 include 目录加 vendored 库源码，用户仅靠
  opam 文件或 findlib META 描述的工程在此无包解析
  步骤）
- scripts/ocaml_ocamlbuild_surface_audit.py 前端自身
  ocamlbuild 构建系统缺席面（无跟踪 _tags/
  myocamlbuild.ml/.itarget/_build，全部跟踪 .ml 对
  ocamlbuild/Myocamlbuild_plugin/Ocamlbuild_plugin
  全零，无 ocamlbuild 路径，前端自驱编译走显式
  include 目录加 vendored 库源码，用户仅靠 _tags
  或 myocamlbuild.ml 规则描述的工程在此无构建
  描述解释步骤）
- scripts/ocaml_menhir_surface_audit.py 前端自身
  Menhir 解析器生成器缺席面（无跟踪 .mly/.mll 源，
  全部跟踪 .ml 对 menhir/Menhir/MenhirLib 全零，无
  menhir 路径，前端自解析 OCaml 源码、不跑解析器
  生成器，用户仅以 Menhir .mly 文法存在的解析器在
  此无生成步骤）
- scripts/ocaml_objinfo_surface_audit.py 前端自身
  ocamlobjinfo/stock 对象文件缺席面（跟踪 .cmo/.cmi
  恰七对 CLI 夹具、无 .cma/.cmx/.cmxa，全部跟踪 .ml
  对 ocamlobjinfo/Objinfo/cmo/cma/cmx/cmxa 全零，前端
  自编 OCaml 源码到 SA、不读不查 stock 字节码或原生
  对象，仅以 .cma/.cmxa 交付的库在此无摄入步骤）
- scripts/ocaml_ocamlrun_surface_audit.py 前端自身
  ocamlrun/字节码解释器缺席面（无跟踪 .byte/.exe，
  全部跟踪 .ml 对 ocamlrun/ocamlmktop/ocamlprof 全零，
  bytecode 一词仅既有普查处，前端自编 OCaml 源码到
  SA、不带字节码解释器，仅以 stock 字节码交付的程序
  在此无执行步骤）
- scripts/ocaml_editor_tooling_surface_audit.py 前端自身
  编辑器工具缺席面（无跟踪 .ocamlformat/.merlin 配置，
  全部跟踪 .ml 对 ocamlformat/merlin/ocp-indent/
  ocaml-lsp 全零，前端自编 OCaml 源码到 SA、不带
  格式化器或语言服务器，用户工程的编辑器集成在此
  无步骤）
- scripts/ocaml_test_framework_surface_audit.py 前端自身
  OCaml 测试框架缺席面（跟踪 test 树 489 路径为自家
  harness，全部跟踪 .ml 对 alcotest/OUnit/QCheck/
  crowbar/fuzz/ppx_expect 全零，前端自编 OCaml 源码
  到 SA、不带单元/属性/fuzz 测试框架，用户工程靠
  Alcotest/QCheck/expect test 的测试在此无步骤）
- scripts/ocaml_coverage_tooling_surface_audit.py 前端自身
  OCaml 覆盖率工具缺席面（全部跟踪 .ml 对 bisect_ppx/
  Bisect/coveralls/codecov 全零，coverage/bisect 词仅
  bin/main.ml 散文各 1 处，前端自编 OCaml 源码到 SA、
  不带覆盖率插桩或报告步骤，用户工程靠 bisect_ppx
  的覆盖率在此无步骤）
- scripts/ocaml_js_target_surface_audit.py 前端自身
  OCaml 到 JS 既有工具链缺席面（全部跟踪 .ml 对
  js_of_ocaml/jsoo/melange/bucklescript/rescript 全零，
  无跟踪 .js/.mjs/.ts 文件，JavaScript 词仅 vendored
  stdlib/random.ml 注释 2 处；JS 输出走 SA JS 后端，
  不带 js_of_ocaml/Melange 式互操作面）
- scripts/ocaml_wasm_target_surface_audit.py 前端自身
  OCaml 到 WASM 既有工具链缺席面（全部跟踪 .ml 对
  wasm_of_ocaml/wasi/WASI/emscripten/WebAssembly 全零，
  无跟踪 .wasm/.wat 文件，wasm 词仅 bin/main.ml 15 处
  自家 WASM 剖面；WASM 输出走 SA WASM 后端，宿主契约
  是 SA extern 集，不带 WASI/Emscripten 式宿主面）
- scripts/ocaml_platform_target_surface_audit.py 前端自身
  操作系统/平台目标面（全部跟踪 .ml 对 android/iOS/
  macos/darwin/mingw/msvc/freebsd 全零，windows/Linux/
  cygwin/win32/POSIX 词仅 vendored filename/unix 与
  bin/main.ml 及一处 sys 常量探针确集；前端发
  target-neutral SA，平台选择在 SA 后端与 extern
  宿主契约，不带 per-OS 前端分支）
- scripts/ocaml_async_runtime_surface_audit.py 前端自身
  OCaml 既有异步运行时库缺席面（全部跟踪 .ml 对
  lwt/Lwt/Lwt_unix/Async/Async_kernel/eio/Eio/miou/Miou
  全零，async 小写词仅 test/threads/24_fork_threads.ml
  4 处自家 fork 探针；并发走 vendored Thread/Event 面
  加 SA extern 宿主契约，不带 Lwt/Async/Eio 式协作
  异步运行时）
- scripts/ocaml_web_framework_surface_audit.py 前端自身
  OCaml 既有 Web 框架/HTTP 库缺席面（全部跟踪 .ml 对
  dream/Dream/opium/Opium/cohttp/Cohttp/httpaf/Httpaf/
  conduit/Conduit/websocket/WebSocket 全零，http/HTTP/
  https 词仅 vendored filename/bytes/unix、notty 字素表
  与 unix server 示例/探针确集；联网走 vendored Unix
  socket 面加 SA extern 宿主契约，不带 Dream/Cohttp 式
  Web 框架）
- scripts/ocaml_database_library_surface_audit.py 前端自身
  OCaml 既有数据库库缺席面（全部跟踪 .ml 对 caqti/Caqti/
  pgocaml/PGOCaml/Sqlite3/mysql/postgresql/redis/mongodb
  全零，sqlite3/sqlite/SQLite/sql/database 词仅
  unix_sqlite 示例、vendored unix 与 unix/threads 探针
  确集——长命 sqlite3 子进程形状而非数据库绑定；持久化
  走 vendored Unix/文件面加子进程与 SA extern 宿主契约，
  不带 Caqti/PGOCaml 式数据库库）
- scripts/ocaml_serialization_library_surface_audit.py 前端自身
  OCaml 既有序列化库缺席面（全部跟踪 .ml 对 yojson/Yojson/
  sexplib/Sexplib/bin_prot/Bin_prot/ppx_deriving/protobuf/
  msgpack/bson/toml/yaml 全零，json/Json/JSON/serial 词仅
  前端注释与 json 打印链 corpus 探针确集；二进制序列化走
  vendored stdlib Marshal 面，文本编码是用户程序自写
  Buffer/Bytes，不带 Yojson/Sexplib 式序列化库）
- scripts/ocaml_crypto_library_surface_audit.py 前端自身
  OCaml 既有加密库缺席面（全部跟踪 .ml 对 mirage_crypto/
  Mirage_crypto、digestif/Digestif、nocrypto/Nocrypto、
  x509/X509、tls/Tls、ssl/Ssl/SSL、aes/AES、rsa/RSA、
  crypto/Crypto、certificate/Certificate 全零，
  TLS/openssl/sha256/md5/MD5 词仅前端注释与探针确集；
  哈希走 vendored stdlib Digest 面加 sa_md5 宿主 extern，
  TLS 传输在 SA extern 宿主契约侧，不带
  mirage-crypto/digestif 式加密库）
- scripts/ocaml_gui_library_surface_audit.py 前端自身
  OCaml 既有 GUI 工具包库缺席面（全部跟踪 .ml 对
  lablgtk/Lablgtk、bogue/Bogue、tsdl/Tsdl、sdl/Sdl/SDL、
  raylib/Raylib、gtk/Gtk/GTK、qt/Qt/QT、gui/Gui/GUI、
  Window、widget/Widget、opengl/OpenGL、glfw/Glfw/GLFW、
  imgui/ImGui、curses/Curses/ncurses 全零，
  window/notty/Notty 词仅前端注释、示例、探针与
  vendored notty 终端库确集；显示面走 vendored
  Unix/notty 终端输出加 SA extern 宿主契约，
  不带 lablgtk/bogue/tsdl 式 GUI 工具包）
- scripts/ocaml_image_library_surface_audit.py 前端自身
  OCaml 既有图像库缺席面（全部跟踪 .ml 对
  imagelib/Imagelib、camlimages/Camlimages、FFmpeg、
  png/Png/PNG、jpeg/Jpeg/JPEG、jpg/JPG、gif/Gif/GIF、
  bmp/BMP、webp/WebP、svg/Svg/SVG、Image、pixel/Pixel、
  Bitmap 全零，无跟踪图片文件，ffmpeg/image/bitmap
  词仅子进程探针、notty 终端图像与 DCE 位图确集；
  字节面走 vendored Bytes/Buffer 加 SA extern
  宿主契约，不带 imagelib/camlimages 式图像编解码库）
- scripts/ocaml_audio_library_surface_audit.py 前端自身
  OCaml 既有音频库缺席面（全部跟踪 .ml 对
  alsa/Alsa/ALSA、portaudio/PortAudio、
  pulseaudio/PulseAudio、jack/Jack、sndfile/Sndfile、
  vorbis/Vorbis、opus/Opus、flac/FLAC、mp3/MP3、
  wav/WAV、midi/Midi/MIDI、Sound、audio/Audio、
  music/Music、ogg/OGG、aac/AAC、speaker/Speaker、
  microphone/Microphone、volume/Volume 全零，
  无跟踪音频文件，sound 词仅 bin/main.ml 英文义确集；
  字节面走 vendored Bytes/Buffer 加 SA extern
  宿主契约，不带 alsa/portaudio 式音频库）
- scripts/ocaml_video_library_surface_audit.py 前端自身
  OCaml 既有视频库缺席面（全部跟踪 .ml 对
  gstreamer/GStreamer、vlc/VLC、mp4/MP4、mkv/MKV、
  h264/H264、h265、hevc、vp8、vp9、av1、webm/WebM、
  video/Video、movie/Movie、film/Film、camera/Camera、
  webcam/Webcam、subtitle/Subtitle 全零，无跟踪视频
  文件，streaming/codec/encoder/decoder 词仅流式发射、
  unix 注释与 uutf UTF 编解码确集；字节面走 vendored
  Bytes/Buffer 加 SA extern 宿主契约，不带
  gstreamer/vlc 式视频库）
- scripts/ocaml_machine_learning_library_surface_audit.py 前端自身
  OCaml 既有机器学习库缺席面（全部跟踪 .ml 对
  owl/Owl、torch/Torch、pytorch/PyTorch、
  tensorflow/TensorFlow、onnx/ONNX、sklearn、
  keras/Keras、neural/Neural、tensor/Tensor、
  gradient/Gradient、inference/Inference、
  dataset/Dataset、transformer/Transformer、
  embedding/Embedding、llm/LLM、gpt/GPT、
  llama/Llama、openai/OpenAI 全零，无跟踪模型
  文件，matrix/vector/model/learning 词仅前端与
  探针非 ML 义确集；数值面走 vendored Float/Array
  加 SA extern 宿主契约，不带 Owl/Torch 式机器
  学习库）
- scripts/ocaml_document_library_surface_audit.py 前端自身
  OCaml 既有文档库缺席面（全部跟踪 .ml 对
  pdf/Pdf/PDF、camlpdf/Camlpdf、epub/Epub、
  docx/Docx、xlsx/Xlsx、pptx、odt、rtf/Rtf、
  latex/LaTeX、tex/TeX、typst/Typst、
  markdown/Markdown、document/Document、
  spreadsheet/Spreadsheet、excel/Excel、
  powerpoint/PowerPoint、pandoc/Pandoc、font/Font、
  glyph/Glyph、cairo/Cairo 全零，无跟踪文档文件，
  word/Word/printer/printing/Printing 词仅机器字与
  Format 打印义确集；文本面走 vendored
  String/Bytes/Buffer 加 Format/Printf 与 SA extern
  宿主契约，不带 camlpdf 式文档库）
- scripts/ocaml_email_library_surface_audit.py 前端自身
  OCaml 既有邮件库缺席面（全部跟踪 .ml 对
  Letters、mrmime/Mrmime、emile/Emile、
  colombe/Colombe、sendmail/Sendmail、smtp/SMTP、
  imap/IMAP、pop3/POP3、mime/MIME、email/Email、
  mail/Mail、mailbox/Mailbox、inbox/Inbox、
  gmail/Gmail、attachment/Attachment、
  multipart/Multipart 全零，无跟踪邮件文件，
  letters/base64 词仅英文与编码义确集；字节面走
  vendored String/Bytes/Buffer 加 Unix socket 与
  SA extern 宿主契约，不带 letters/mrmime 式
  邮件库）
- scripts/ocaml_game_library_surface_audit.py 前端自身
  OCaml 既有游戏库缺席面（全部跟踪 .ml 对
  Tsdl/tsdl、SDL/sdl/SDL2、raylib/Raylib、
  gamelle/Gamelle、Game/games、sprite/Sprite、
  opengl/OpenGL/GL、glfw/GLFW、vulkan/Vulkan、
  unity/Unity、godot/Godot、joystick/Joystick、
  gamepad/Gamepad、keyboard/Keyboard、shader/Shader、
  texture/Texture、vertex/Vertex、pixel/Pixel、
  framebuffer/Framebuffer、renderer/Renderer、
  Window、canvas/Canvas 全零，无跟踪 shader/sprite
  文件，game/mouse/Mouse/fragment/Fragment/window/
  windows 词仅随机探针、终端鼠标、代码片段与滑动
  窗口义确集；输入输出面走 vendored notty 加 Unix
  与 SA extern 宿主契约，不带 Tsdl/raylib 式游戏库）
- scripts/ocaml_geospatial_library_surface_audit.py 前端自身
  OCaml 既有地理空间库缺席面（全部 443 个跟踪 .ml 对
  geojson/GDAL/PROJ、latitude/longitude、gps、
  leaflet/mapbox、shapefile、postgis 等地理空间库词
  全零，bearing/location/Location/locations/maps 词
  仅前端源码位置与英文义确集，无跟踪 geo 文件；
  数值面走 vendored stdlib 数值核心加数组与 SA extern
  宿主契约，不带 geojson/GDAL 式地理空间库）
- scripts/ocaml_natural_language_library_surface_audit.py 前端自身
  OCaml 既有自然语言处理库缺席面（全部 443 个跟踪 .ml 对
  nltk/spacy/transformers、bert/gpt/llm、tokenizer、
  stemming/lemmatization、sentiment、word2vec/glove、
  embeddings、chatbot、linguistics、nlp、ocr/tesseract、
  whisper、lexicon、stopwords、tfidf 等自然语言库词
  全零，syntax/semantics/translation/vocab 词仅语言
  语义与测试词确集；文本面走 vendored stdlib 字符串
  核心加数组与 SA extern 宿主契约，不带 nltk/spacy
  式自然语言处理库）
- scripts/ocaml_blockchain_library_surface_audit.py 前端自身
  OCaml 既有区块链库缺席面（全部 443 个跟踪 .ml 对
  blockchain/bitcoin/ethereum/tezos、solidity、wallet、
  cryptocurrency、mining、satoshi、web3、defi、nft、
  staking、merkle 等区块链库词全零，ledger/token/
  Token/contract/validator/proof 词仅前端记账、词法与
  契约义确集；哈希面走 vendored stdlib Digest 核心加
  SA extern 宿主契约，不带 Tezos 式区块链库）
- scripts/ocaml_robotics_library_surface_audit.py 前端自身
  OCaml 既有机器人/IoT 库缺席面（全部 443 个跟踪 .ml 对
  ros/robot/robotics、sensor/actuator、arduino/
  raspberry、mqtt/zigbee/bluetooth、gpio/servo/motor、
  lidar/drone、firmware/microcontroller、modbus/scada/
  plc、telemetry/iot 等机器人库词全零，embedded 词仅
  前端嵌入义确集；设备面走 vendored stdlib Unix 核心加
  SA extern 宿主契约，不带 ROS 式机器人库）
- scripts/ocaml_observability_library_surface_audit.py 前端自身
  OCaml 既有可观测性库缺席面（全部 443 个跟踪 .ml 对
  prometheus/opentelemetry、grafana/jaeger/zipkin、
  sentry/datadog/splunk、syslog/flamegraph 等可观测性
  库词全零，vector/histogram/profiling/perf/slo 词仅
  前端与探针义确集；上报面走 vendored stdlib
  Printexc/Format 核心加 SA extern 宿主契约，不带
  Prometheus 式可观测性库）
- scripts/ocaml_finance_library_surface_audit.py 前端自身
  OCaml 既有金融/交易/会计库缺席面（全部 443 个跟踪 .ml 对
  finance/trading、bloomberg/reuters/nasdaq/forex、
  portfolio/dividend、invoice/billing/payment、
  stripe/paypal、quantlib/orderbook/backtest、
  arbitrage/derivative/futures、mortgage/actuarial/
  payroll/revenue 等金融库词全零，ledger/accounting/
  ticker/credit/insurance/tax/loss/shares/swap/budget
  词仅前端与探针义确集；资金面走 vendored stdlib 核心加
  SA extern 宿主契约，不带交易系统式金融库）
- scripts/ocaml_healthcare_library_surface_audit.py 前端自身
  OCaml 既有医疗/健康库缺席面（全部 443 个跟踪 .ml 对
  fhir/hl7/dicom、medical/patient/diagnosis/clinical、
  hospital/pharmacy/vaccine/disease、genome/ehr/emr、
  snomed/hipaa/radiology、healthcare/health 等医疗库词
  全零，diagnostic/pressure 词仅编译诊断与 GC/寄存器
  压力义确集；健康数据面走 vendored stdlib 核心加
  SA extern 宿主契约，不带 FHIR 式医疗库）
- scripts/ocaml_education_library_surface_audit.py 前端自身
  OCaml 既有教育/在线学习库缺席面（全部 443 个跟踪 .ml 对
  moodle/scorm/xapi、curriculum/syllabus/quiz/gradebook、
  classroom/student/teacher/school、course/homework/exam/
  grade、enrollment/lecture/tutorial、elearning/coursera/
  education 等教育库词全零，lesson/assignment/textbook/
  degree 词仅英文与图度数义确集；学习数据面走 vendored
  stdlib 核心加 SA extern 宿主契约，不带 Moodle 式教育库）
- scripts/ocaml_legal_library_surface_audit.py 前端自身
  OCaml 既有法律/合规库缺席面（全部 443 个跟踪 .ml 对
  law/lawyer/attorney/court/jury、statute/regulation/
  compliance/litigation、plaintiff/defendant/liability/
  tort、patent/trademark/gdpr/privacy、jurisdiction/
  arbitration/lawsuit/testimony、constitution/legislation/
  treaty/notary/probate/custody/divorce/immigration/
  criminal/felony/sanctions/antitrust/bankruptcy/mortgage/
  tenant/zoning/ordinance/fiduciary/shareholder/disclosure/
  docusign/lexis/westlaw 等法律库词全零，legal/judge/
  contract/clauses/copyright/license/verdict/witness/
  evidence/will/civil 词仅编译合法性、接口契约、vendored
  许可头与英文义确集；法律数据面走 vendored stdlib 核心加
  SA extern 宿主契约，不带 Lexis 式法律库）
- scripts/ocaml_transportation_library_surface_audit.py 前端自身
  OCaml 既有交通/物流库缺席面（全部 443 个跟踪 .ml 对
  logistics/freight/airline/airport、aviation/gtfs/transit/
  subway、railway/train/taxi/ferry、maritime/vessel/
  warehouse/fleet、vehicle/truck/courier/parcel、shipment/
  routing/navigation/gps、traffic/highway/timetable/
  passenger、customs/tariff/supply_chain 等交通库词全零，
  Transport/shipping/cargo/flight/port/container/inventory/
  delivery/tracking/route/toll/road/parking/reservation/
  dispatch/driver/fuel 词仅编译器在飞、socket 端口、容器、
  路线与驱动义确集；交通数据面走 vendored stdlib 核心加
  SA extern 宿主契约，不带 GTFS 式交通库）
- scripts/ocaml_energy_library_surface_audit.py 前端自身
  OCaml 既有能源/电力库缺席面（全部 443 个跟踪 .ml 对
  energy/solar/photovoltaic、wind/turbine/battery、
  electricity/voltage/kilowatt、petroleum/oil/coal、
  nuclear/renewable/hydroelectric/geothermal/biomass、
  carbon/methane/utility/inverter/charger、transformer/
  substation/refinery/uranium/reactor、smart_meter/
  tariff/consumption/outage/blackout 等能源库词全零，
  grid/current/emission/charging/generator/pipeline/
  demand/supply/capacity/load/peak/utilities 词仅编译器
  当前、代码发射、生成器、流水线与加载义确集；能源
  数据面走 vendored stdlib 核心加 SA extern 宿主契约，
  不带电力/能源库）
- scripts/ocaml_agriculture_library_surface_audit.py 前端自身
  OCaml 既有农业/食品库缺席面（全部 443 个跟踪 .ml 对
  agriculture/farm/irrigation/livestock/harvest、
  tractor/fertilizer/pesticide/soil/greenhouse、
  cattle/dairy/poultry/wheat/corn/rice/soybean、
  vineyard/orchard/pasture/ranch/agronomy、
  horticulture/aquaculture/fishery/forestry/timber、
  food/recipe/restaurant/grocery/nutrition/cuisine、
  chef/diet/organic/vegan/acre/hectare/animal 等
  农业库词全零，crop/seed/seeds/kitchen/yield/
  field/fields 词仅编译器裁剪、随机种子与记录字段义
  确集；农业数据面走 vendored stdlib 核心加 SA extern
  宿主契约，不带农业/食品库）
- scripts/ocaml_retail_library_surface_audit.py 前端自身
  OCaml 既有零售/电商库缺席面（全部 443 个跟踪 .ml 对
  retail/ecommerce/commerce/shop/shopping/storefront、
  cart/checkout/basket/customer/merchant/sku/discount、
  coupon/refund/invoice/payment/billing/marketplace、
  amazon/shopify/woocommerce/magento/cashier/receipt、
  loyalty/wishlist/seller/buyer/purchase/transaction 等
  零售库词全零，store/order/stock/pos/catalog/inventory、
  price/sale/shipping/delivery 词仅编译器存储与排序、
  stock 原版、位置与示例记录数据义确集；零售数据面走
  vendored stdlib 核心加 SA extern 宿主契约，不带零售/
  电商库）
- scripts/ocaml_hospitality_library_surface_audit.py 前端自身
  OCaml 既有酒店/旅游预订库缺席面（全部 443 个跟踪 .ml 对
  hospitality/hotel/tourism/tourist/vacation/holiday、
  booking/guest/checkin/checkout/itinerary/airline、
  airport/ticket/passenger/luggage/cruise/resort/hostel、
  motel/lodging/accommodation/concierge/housekeeping、
  breakfast/buffet/sightseeing/tour/guide/visa/passport、
  expedia/airbnb/tripadvisor/kayak/trivago/hostelworld 等
  酒店旅游库词全零，travel/travelling/reservation/flight、
  destination/occupancy 词仅编译器遍历、分配预留、在飞与
  跳转目标义确集；酒店旅游数据面走 vendored stdlib 核心加
  SA extern 宿主契约，不带酒店/旅游预订库）
- scripts/ocaml_real_estate_library_surface_audit.py 前端自身
  OCaml 既有房产/租赁库缺席面（全部 443 个跟踪 .ml 对
  real_estate/realtor/zillow/redfin/trulia/mls/listings、
  landlord/tenant/lease/renting/rental/rent/apartment、
  condo/condominium/townhouse/duplex/foreclosure/escrow、
  appraisal/broker/brokerage/housing/homeowner/cap_rate、
  square_feet/sqft/bedroom/bathroom/eviction/sublease、
  hoa/deed/title_insurance/closing_costs/down_payment、
  property_tax/rent_roll/occupancy_rate/lease_term、
  security_deposit 等房产库词全零，listing/property/
  properties 词仅编译器列表与属性义确集；房产租赁数据面
  走 vendored stdlib 核心加 SA extern 宿主契约，不带
  房产/租赁库）
- scripts/ocaml_insurance_library_surface_audit.py 前端自身
  OCaml 既有保险库缺席面（全部 443 个跟踪 .ml 对
  insurer/policyholder/underwriting/actuarial/premium、
  deductible/copay/coinsurance/reinsurance/annuity、
  claimant/liability/casualty/indemnity/beneficiary、
  insured/uninsured/rider/endorsement/solvency、
  geico/allstate/prudential/metlife/aflac、
  life_insurance/health_insurance/auto_insurance、
  loss_ratio/combined_ratio 等保险库词全零，
  insurance/policy/claim/claims/coverage 词仅编译器
  比喻与分配策略义确集；保单理赔数据面走 vendored
  stdlib 核心加 SA extern 宿主契约，不带保险库）
- scripts/ocaml_construction_library_surface_audit.py 前端自身
  OCaml 既有建筑/施工库缺席面（全部 443 个跟踪 .ml 对
  contractor/subcontractor/blueprint/scaffolding/crane、
  rebar/drywall/hvac/roofing/masonry/carpentry、
  excavation/bulldozer/forklift/hardhat/building_permit、
  foundation/slab/beam/truss/joist/plywood/lumber、
  cement/asphalt/gravel/insulation/electrician/plumber、
  demolition/renovation/architect/bim/revit/autocad、
  takeoff/punch_list/change_order/osha/formwork/shoring
  等建筑库词全零，construction/concrete/plumbing/
  column/architecture/estimate 词仅编译器构造与布局义
  确集；项目工地数据面走 vendored stdlib 核心加 SA
  extern 宿主契约，不带建筑/施工库）
- scripts/ocaml_manufacturing_library_surface_audit.py 前端自身
  OCaml 既有制造业/工业自动化库缺席面（全部 443 个跟踪 .ml 对
  manufacturing/factory/assembly_line/production_line、
  scada/plc/mes/erp/mrp、machining/milling/lathe/cnc/welding、
  conveyor/quality_control/spc/six_sigma/lean_manufacturing、
  kanban/just_in_time/work_order/bill_of_materials、
  throughput/yield_rate/defect_rate/oee/downtime/uptime、
  workcell/robot_arm/actuator/industrial_automation、
  process_control/modbus/opcua/profibus/ethercat、
  siemens/fanuc/kuka、supply_chain/procurement、
  warehouse_management/tooling/serial_number/inspection、
  tolerance/calibration/maintenance/spare_parts/plant
  等制造业库词全零，assembly/production/machine/batch/lot/
  bom/BOM 词仅编译器组装、捕获输出、抽象机、批处理与
  Unicode 字节序标记义确集；工厂产线数据面走 vendored
  stdlib 核心加 SA extern 宿主契约，不带制造业库）
- scripts/ocaml_weather_library_surface_audit.py 前端自身
  OCaml 既有天气/气候库缺席面（全部 443 个跟踪 .ml 对
  weather/climate/forecast/meteorology、temperature/
  humidity/rainfall/precipitation/snowfall/dewpoint、
  celsius/fahrenheit/kelvin/thermometer/hygrometer/
  anemometer、grib/netcdf/openweathermap/accuweather/
  noaa/ecmwf、hurricane/tornado/cyclone/typhoon/
  blizzard/drought/heatwave/monsoon、pollen/uv_index/
  air_quality/climatology/isotherm/isobar、
  thunderstorm/lightning/hail/fog/frost/snowpack、
  sunrise/sunset/solstice/equinox/seasonal/rainy/
  sunny/cloudy/drizzle 等天气库词全零，avalanche 6 仅
  splitmix64 哈希雪崩义确集；预报观测数据面走 vendored
  stdlib 核心加 SA extern 宿主契约，不带天气库）
- scripts/ocaml_sports_fitness_library_surface_audit.py 前端自身
  OCaml 既有体育/健身库缺席面（全部 443 个跟踪 .ml 对
  sports/fitness/athlete/football/soccer/basketball/
  baseball/tennis/golf/hockey/olympics/marathon/
  triathlon/workout/gym/yoga/swimming/wrestling/
  stadium/tournament/championship/scoreboard/
  standings/playoffs/coach/players/teams/racing/
  medal/doping、strava/garmin/fitbit/heart_rate/
  calories/pedometer/weightlifting/crossfit/pilates/
  treadmill/dumbbell/barbell/squat/deadlift/cardio/
  endurance/stamina/nutrition/protein/hydration/
  wearable/cycling 等体育健身库词全零，
  exercise 2/boxing 2/league 1/referee 10/player 4/
  race 16/steps 11/running 84 仅编译器/测试义确集；赛事与活动
  数据面走 vendored stdlib 核心加 SA extern 宿主
  契约，不带体育健身库）
- scripts/ocaml_marketing_library_surface_audit.py 前端自身
  OCaml 既有营销/广告库缺席面（全部 443 个跟踪 .ml 对
  marketing/advertising/campaign/seo/crm、hubspot/
  salesforce/mailchimp、newsletter/subscriber/
  engagement/funnel/prospect/branding、influencer/
  affiliate/analytics/mixpanel/amplitude、impression/
  banner/adwords/retargeting/utm/cpc/cpm/ctr 等营销
  库词全零，sem 7/audience 1/conversion 45/lead 3/
  leads 5/segment 62/churn 153/retention 2/funnels 1 仅编译器/
  运行时义确集；活动与受众数据面走 vendored stdlib
  核心加 SA extern 宿主契约，不带营销库）
- scripts/ocaml_food_restaurant_library_surface_audit.py 前端自身
  OCaml 既有餐饮/菜谱库缺席面（全部 443 个跟踪 .ml 对
  restaurant/menu/recipe/chef/cuisine/ingredient、
  catering/michelin/yelp/doordash/takeout、allergen/
  vegan/cookbook 等餐饮库词全零，kitchen 1/waiter 10
  仅示例记录与条件变量等待义确集；菜单与订单数据面
  走 vendored stdlib 核心加 SA extern 宿主契约，
  不带餐饮库）
- scripts/ocaml_astronomy_space_library_surface_audit.py 前端自身
  OCaml 既有天文/航天库缺席面（全部 443 个跟踪 .ml 对
  astronomy/telescope/planet/galaxy/nebula/asteroid、
  comet/orbit/satellite/spacecraft/astronaut/nasa、
  constellation/cosmology/exoplanet/pulsar/quasar 等
  118 词全零，astronomical 4/star 2/iss 6/universe 2/
  sun 1/fits 51 仅预算比喻、星号与生成变量、stock
  universe、语料字符串与普通动词义确集；星表与历表
  数据面走 vendored stdlib 核心加 SA extern 宿主契约，
  不带天文/航天库）
- scripts/ocaml_biology_genomics_library_surface_audit.py 前端自身
  OCaml 既有生物/基因组库缺席面（全部 443 个跟踪 .ml 对
  biology/genomics/dna/rna/protein/gene/chromosome、
  sequencing/fasta/fastq/crispr/nucleotide/codon、
  ribosome/organism/taxonomy/phylogeny/bacteria/virus、
  antibody/vaccine/neuron/ecology/biodiversity 等
  131 词全零，translation 1/cell 130/cells 15/mutation 8/
  mutations 1/variant 22/variants 10/alignment 1/
  artifact 1 仅编译器与运行时义确集；序列与注释数据面
  走 vendored stdlib 核心加 SA extern 宿主契约，
  不带生物/基因组库）
- scripts/ocaml_chemistry_materials_library_surface_audit.py 前端自身
  OCaml 既有化学/材料库缺席面（全部 443 个跟踪 .ml 对
  chemistry/molecule/periodic/covalent/catalyst/reagent、
  benzene/ethanol/polymer/titration/chromatography、
  spectroscopy/crystallography/alloy/pharmaceutical、
  toxicology/hydrocarbon/ester/ketone/peptide/ligand、
  rdkit/smiles/inchi 等 163 词全零，atom 8/atoms 10/
  atomic 13/element 39/elements 48/lead 3/xyz 12 仅
  立即值与 reader atom 表、集合元素、lead 片段与测试
  占位字符串义确集；分子与材料数据面走 vendored
  stdlib 核心加 SA extern 宿主契约，不带化学/材料库）
- scripts/ocaml_electronics_embedded_library_surface_audit.py 前端自身
  OCaml 既有电子/嵌入式库缺席面（全部 443 个跟踪 .ml 对
  electronics/microcontroller/arduino/raspberry/gpio、
  i2c/spi/uart/pwm/adc/dac/transistor/capacitor/resistor、
  schematic/pcb/spice/kicad/verilog/vhdl/fpga/stm32/esp32、
  firmware/bootloader/oscilloscope/voltage/ohm/impedance、
  analog/waveform/ethernet/wifi/bluetooth/zigbee/lora、
  nfc/antenna/router 等 132 词全零，embedded 10/relay 6/
  circuit 5/circuits 1/arm 45/charging 1/current 104/
  signal 122/signals 33/digital 2/baud 2/rf 6/receiver 5/
  switch 55/switches 11/hub 1 仅嵌入数据、短路求值、目标
  架构名、当前状态、Unix 信号与 switch 分发义确集；
  设备与总线访问走 SA extern 宿主契约，
  不带电子/嵌入式库）
- scripts/ocaml_human_resources_recruitment_library_surface_audit.py 前端自身
  OCaml 既有人力资源/招聘库缺席面（全部 443 个跟踪 .ml 对
  human_resources/recruitment/interview/hiring/onboarding、
  payroll/salary/employee/workforce/vacancy/applicant、
  workday/greenhouse/benefits/pension/timesheet/roster、
  appraisal/staffing/talent/cv/ats/career/mentor/training、
  offer_letter/sourcing/agency/contractor/overtime/holiday、
  vacation/attendance/feedback/surveys/vesting/severance 等
  170 词全零，candidate 22/candidates 12/resumes 2/hr 16/
  leave 27/shift 23/shifts 5/lever 1/union 26/job 82/
  jobs 37/promotion 1/intern 7/interns 1/credential 1/
  retention 2/goal 4/survey 1 仅 .cmi 与内联候选、线程恢复、
  Map 高度变量、算术移位、集合并、并行 job 与字符串驻留义
  确集；人事数据面走 vendored stdlib 核心加 SA extern
  宿主契约，不带人力资源/招聘库）
- scripts/ocaml_logistics_supply_chain_library_surface_audit.py 前端自身
  OCaml 既有物流/供应链库缺席面（全部 443 个跟踪 .ml 对
  logistics/supply_chain/warehouse/shipment/freight/pallet、
  barcode/sku/courier/parcel/customs/tariff/procurement、
  supplier/purchase_order/waybill/consignee/depot、
  fulfillment/stocktake/lead_time/cold_chain/intermodal、
  last_mile/fleet/telematics/cross_dock/putaway/carton、
  rfid/conveyor/inbound/outbound/incoterms/reefer/hazmat、
  shelf_life/traceability/quarantine/bonded/demurrage、
  sortation/locker/drone_delivery 等 212 词全零，
  inventory 5/shipping 3/cargo 1/dispatch 7/dispatched 1/
  container 21/containers 4/vendor 4/delivery 5/
  delivered 3/reorder 2/slotting 1/manifest 20/tms 5/
  lane 2/lanes 2/hub 1 仅编译器清单、代码交付、派发表、
  值容器、vendor 字符串、信号投递、manifest 文件与
  SIMD lane 义确集；货物数据面走 vendored stdlib 核心加
  SA extern 宿主契约，不带物流/供应链库）
- scripts/ocaml_telecommunications_library_surface_audit.py 前端自身
  OCaml 既有电信库缺席面（全部 443 个跟踪 .ml 对
  telecom/telephony/voip/sip/pstn/pbx/ivr/dtmf/voicemail、
  caller_id/cellular/gsm/cdma/lte/5g/roaming/sim_card/esim、
  imei/imsi/sms/rcs/text_message/base_station/cell_tower、
  handover/volte/webrtc/rtp/stun/ice_candidate/sip_trunk、
  did_number/number_portability/interconnect/prepaid、
  postpaid/cdr/charging_system/hotspot/tethering/modem、
  broadband/gpon/ftth/isp/mimo/beamforming/mmwave、
  starlink/phone_number/dialing/ringtone/missed_call 等
  178 词全零，mms 2/operator 12/operators 7/handoff 1/
  ran 59/network 1/band 1/voice 1 仅毫秒参数名、
  let-operator 语法、Mutex FIFO 交接、run 过去式与
  注释散文义确集；通信数据面走 vendored stdlib 核心加
  SA extern 宿主契约，不带电信库）
- scripts/ocaml_fashion_apparel_library_surface_audit.py 前端自身
  OCaml 既有时尚/服装库缺席面（全部 443 个跟踪 .ml 对
  apparel/garment/textile/fabric/sewing/tailoring/couture、
  boutique/wardrobe/outfit/runway/designer/luxury/size_chart、
  pattern_making/embroidery/knitting/weaving/lookbook/thrift、
  sneaker/footwear/handbag/jewelry/eyewear/sunglasses、
  cosmetics/makeup/skincare/perfume/lipstick/mascara/salon、
  fashion_week/menswear/womenswear/activewear/swimwear、
  tuxedo/hoodie/jeans/dress/leather/cotton/wool/silk/denim、
  zipper/collar/sleeve/scarf/gloves/heels/sandals/boots、
  earrings/necklace/bracelet/diamond/pearl/ruby/emerald、
  gold/silver/moisturizer/serum/sunscreen/shampoo/manicure、
  massage/aromatherapy 等 213 词全零，fashion 1/clothing 2/
  uniform 6/button 7/needle 23/stitch 6/seam 13/seams 4/
  belt 1/tie 8/ties 8/sock 13/facial 2 仅比喻、uniform 值
  形状、notty 命名、tie-breaking 与 socket 简写义确集；
  目录与产品数据面走 vendored stdlib 核心加 SA extern
  宿主契约，不带时尚/服装库）
- scripts/ocaml_quantum_computing_library_surface_audit.py 前端自身
  OCaml 既有量子计算库缺席面（全部 443 个跟踪 .ml 对
  qubit/superposition/entanglement/hadamard/cnot/pauli、
  shor/grover/qiskit/cirq/qasm/openqasm/variational/vqe、
  qaoa/ansatz/hamiltonian/unitary/quantum_circuit、
  quantum_gate/quantum_state/surface_code/stabilizer、
  decoherence/tomography/bloch/phase_estimation/deutsch、
  post_quantum/kyber/dilithium/sphincs/falcon/mceliece、
  ntru/isogeny/supersingular/rainbow/picnic/pqc/qkd/bb84、
  quantum_key_distribution/quantum_network/quantum_sensor、
  quantum_simulation/fermionic/jordan_wigner/transpiler、
  quantum_compiler/quantum_backend/ion_trap/trapped_ion、
  superconducting/photonic/neutral_atom/majorana/anyon 等
  110 词全零，quantum 3/circuit 5/circuits 1/gate 21/
  phase 89/spin 24/density 7/simulation 2/hash 176 仅线程
  时间片、短路与 gate 散文、编译阶段、忙等测试、二进制
  density 账、simulation 散文与哈希表义确集；量子设备与
  PQC 提供方走 SA extern 宿主契约，不带量子计算库）
- scripts/ocaml_music_library_surface_audit.py 前端自身
  OCaml 既有音乐库缺席面（全部 443 个跟踪 .ml 对
  music/melody/harmony/rhythm/tempo/chord/octave/piano、
  guitar/violin/playlist/spotify/midi/synthesizer、
  sequencer/daw/ableton/musescore/lilypond/musicxml、
  sheet_music/clef/metronome/bpm/pitch/tablature/lyrics、
  orchestra/symphony/concerto/opera/jazz/vinyl/turntable、
  mastering/equalizer/reverb/vocoder/autotune/sampler、
  soundcloud/bandcamp/karaoke/podcast 等 121 词全零，
  scale 72/scales 1/notation 1/tuning 2/dj 2/mixing 3/
  sampling 4/beat 2/beats 7 仅规模账、记号散文、GC 调优、
  变量名、混合与采样义确集；音频设备与流媒体提供方走
  SA extern 宿主契约，不带音乐库）
- scripts/ocaml_publishing_library_surface_audit.py 前端自身
  OCaml 既有出版/编辑库缺席面（全部 443 个跟踪 .ml 对
  publishing/publisher/isbn/issn/ebook/manuscript、
  journal/newspaper/bibliography/citation/footnote、
  bookstore/kindle/gutenberg/peer_review/copyediting/
  proofreading 等 94 词全零，books 1/author 1/printer 55/
  printers 10/printing 55/binding 46/issue 1/issues 3
  仅编译器 pretty-printer 与变量绑定义确集；目录与编辑
  提供方走 SA extern 宿主契约，不带出版库）
- scripts/ocaml_environment_library_surface_audit.py 前端自身
  OCaml 既有环境/生态库缺席面（全部 443 个跟踪 .ml 对
  environmental/ecosystem/conservation/pollution/
  recycling/landfill/sustainability/deforestation、
  habitat/endangered/wildlife/wetland/watershed、
  sanitation/ozone/toxic/carbon_offset/ipcc 等 107 词
  全零，environment 97/emission 32/recycled 4/waste 5/
  cleanup 13 仅编译器环境、代码发射、值回收与资源清理义
  确集；环境数据与提供方走 SA extern 宿主契约，
  不带环境/生态库）
- scripts/ocaml_government_library_surface_audit.py 前端自身
  OCaml 既有政府/公共部门库缺席面（全部 443 个跟踪 .ml 对
  government/municipal/mayor/election/voter/ballot、
  referendum/democracy/ministry/civil_service/citizen、
  passport/treasury/police/firefighter/embassy/fema 等
  115 词全零，candidate 22/candidates 12/census 33/
  policy 5/public 9/service 8/authority 3 仅编译器候选、
  代码普查与 GC 策略义确集；公民数据与提供方走 SA extern
  宿主契约，不带政府/公共部门库）
- scripts/ocaml_nonprofit_charity_library_surface_audit.py 前端自身
  OCaml 既有非营利/慈善库缺席面（全部 443 个跟踪 .ml 对
  nonprofit/charity/philanthropy/donation/donor、
  fundraiser/crowdfunding/volunteer/ngo/foundation、
  endowment/beneficiary/humanitarian/food_bank/shelter、
  homeless/orphanage 等 144 词全零，grant 1/grants 1/
  trust 6 仅编译器与 vendored 义确集；捐赠数据与支付
  提供方走 SA extern 宿主契约，不带非营利/慈善库）
- scripts/ocaml_i18n_localization_library_surface_audit.py 前端自身
  OCaml 既有国际化/本地化库缺席面（全部 443 个跟踪 .ml 对
  i18n/l10n/internationalization/localization/gettext、
  ngettext/msgid/msgstr/cldr/icu/collation、
  transliteration/camomile/shift_jis/gb18030/big5、
  bcp47/multilingual 等 126 词全零，locale 2/setlocale 1
  仅 C locale strerror 注释、translation 1 仅 CR 转换、
  uutf 7/uucp 1/grapheme 2 仅 notty 终端栈、iconv 96
  仅 Printf 内部转换名、uppercase 7/lowercase 12/
  capitalize 7 仅 ASCII vendored 大小写；locale 数据与
  翻译目录走 SA extern 宿主契约，不带 i18n 库）
- scripts/ocaml_accessibility_library_surface_audit.py 前端自身
  OCaml 既有无障碍库缺席面（全部 443 个跟踪 .ml 对
  accessibility/a11y/screen_reader/braille/wcag/aria、
  assistive/voiceover/talkback/caption/subtitle、
  sign_language/speech_to_text/text_to_speech/espeak、
  whisper/liblouis/universal_design/reduced_motion、
  contrast_ratio 等 99 词全零，blink 1/mouse 14 仅
  notty 终端栈、cursor 26/outline 20/semantic 7/
  visible 10/hidden 24 仅编译器与 vendored 义、voice 1
  仅 vendored Unix；辅助技术走 SA extern 宿主契约，
  不带无障碍库）
- scripts/ocaml_cybersecurity_library_surface_audit.py 前端自身
  OCaml 既有网络安全库缺席面（全部 443 个跟踪 .ml 对
  cybersecurity/infosec/siem/soar/edr/xdr、intrusion_detection/
  firewall/antivirus/malware/ransomware/phishing、cve/cvss/
  owasp/pentest/threat_intelligence/yara、snort/suricata/zeek/
  splunk/crowdstrike/clamav/virustotal、honeypot/dlp/zero_trust/
  soc/incident_response、digital_forensics/chain_of_custody/
  audit_trail、iso_27001/pci_dss/password_manager/
  secrets_management、credential_stuffing/brute_force/
  bot_detection、modsecurity/fail2ban/wazuh/osquery、
  wireshark/tcpdump/nmap/metasploit/nessus、tenable/openvas/
  sqlmap/hashcat/exploit/shellcode、rootkit/keylogger/trojan/
  backdoor/botnet、lateral_movement/privilege_escalation/
  exfiltration、data_breach/attack_surface/phishing_simulation、
  security/virus/worm/sandbox/forensic/compliance、breach/
  attack/threat/vulnerability/incident/password、
  authentication/authorization/encryption/decryption/
  certificate 等 158 词全零，ids 49/sentinel 31/payload 30
  仅编译器标识集、哨兵值与载荷字段义、audit 17/
  credential 1/secret 14/cookie 2 仅编译器与 vendored 义；
  安全工具走 SA extern 宿主契约，不带网络安全库）
- scripts/ocaml_mining_library_surface_audit.py 前端自身
  OCaml 既有矿业库缺席面（全部 443 个跟踪 .ml 对
  mining/miner/mineral/ore/excavation/drill、blasting/
  quarry/shaft/open_pit/tailings/slag、smelting/refinery/
  beneficiation/flotation/leaching、iron_ore/bauxite/
  rare_earth/gemstone、limestone/granite/marble/pit/vein/
  lode/deposit、assay/geology/geotechnical/borehole/
  prospecting、mining_claim/concession/royalty/reclamation、
  haulage/dragline/crushing/grinding/concentrator、
  tailings_dam/subsidence/strata/ore_body/overburden、
  gold/coal/copper/lithium/diamond、sand/gravel/rock/
  tunnel/bench/mill/shovel 等 112 词全零，mine 53 仅
  编译器义、seam 13/seams 4 仅代码接缝义、reserve 14/
  reserves 1 仅容量预留义、aggregate 3/core 21/fault 2/
  loader 1/waste 5/claim 9 仅编译器与 vendored 义；
  矿业工具走 SA extern 宿主契约，不带矿业库）
- scripts/ocaml_forestry_library_surface_audit.py 前端自身
  OCaml 既有林业库缺席面（全部 443 个跟踪 .ml 对
  forester/forest/logging/sawmill/lumber/afforestation、
  reforestation/silviculture/arboriculture/wood/pulp、
  plantation/canopy/sapling/seedling/stump/bark/trunk、
  foliage/pine/oak/spruce/cedar/bamboo/harvester/feller、
  skidder/chainsaw/thinning/clearcut/coppice/pollarding、
  grafting/orchards/vineyards/wildfire/prescribed_burn、
  firebreak/forest_fire/dendrochronology/tree_ring、
  biomass/old_growth/riparian/stumpage/board_foot、
  cordwood/firewood/charcoal/woodchip/pellet/resin、
  turpentine/lignin/cellulose/xylem/phloem/cambium、
  heartwood/sapwood/veneer/plywood/glulam/mass_timber、
  ranger/forest_service/national_forest/timberland、
  woodland/grove/thicket/underbrush/snag/deadwood、
  litterfall 等 170 词全零，agriculture 已钉的
  forestry/timber/orchard/vineyard 单词本节避开；
  tree 81/trees 7/branch 83/branches 16/leaf 85/
  leaves 96 仅 AST 与编译器义、nursery 56 仅 GC
  苗圃义、pruning 2/slash 3/reserve 14/reserves 1/
  log 160/root 207/roots 52/ring 23/stand 10/stands 30/
  survey 1/inventory 5/density 7/height 44/growth 16/
  yield 10 仅编译器与 vendored 义；林业工具走 SA
  extern 宿主契约，不带林业库）
- scripts/ocaml_fisheries_aquaculture_library_surface_audit.py 前端自身
  OCaml 既有渔业/水产库缺席面（全部 443 个跟踪 .ml 对
  fisherman/fishing/angler/trawler/longline/seine、
  gillnet/hatchery/fish_farm/broodstock/fry/fingerling、
  smolt/roe/shrimp/lobster/oyster/seaweed/kelp/salmon、
  tuna/bycatch/overfishing/fish_stock/marine_reserve、
  closed_season/seafood/aerator/dissolved_oxygen、
  pellet_feed/sea_lice/fish_ladder/estuary/telemetry、
  otolith/cpue/codend/mesh_size/turtle_excluder、
  pot_trap/cast_net/live_bait/fly_tying/waders/skiff、
  outboard_motor/livewell/downrigger/jigging、
  ice_fishing/mangrove/seagrass/intertidal/benthic、
  pelagic/eutrophication/hypoxia/algal_bloom、
  depuration/fish/cage/pond/tank/vessel/ocean/sea、
  marine/river/lake/water/tide/salinity/oxygen/algae、
  species/habitat/harvest/market/permit/larva/egg、
  embryo/disease/parasite/vaccine/sediment/nutrient
  等 300 词全零，agriculture 已钉的 aquaculture/
  fishery/fisheries 单词本节避开；spawn 70/spawning 3
  仅进程派生义、quota 7 仅构建/内存配额义、feeding 3/
  tagging 4/popping 1/net 5/trap 7/traps 4/feed 6/
  catch 20/catches 19/landing 8/ship 2/ships 5/
  stream 37/current 104/wave 1/depth 33/migration 9/
  yield 10/license 1/hatch 1/escape 20/waste 5/pot 4/
  scale 72/tags 59 仅编译器与 vendored 义；渔业工具
  走 SA extern 宿主契约，不带渔业库）
- scripts/ocaml_veterinary_pet_care_library_surface_audit.py 前端自身
  OCaml 既有兽医/宠物照护库缺席面（全部 443 个跟踪 .ml 对
  veterinary/veterinarian/vet_clinic/animal_hospital、
  pet_care/companion_animal/puppy/kitten/canine/feline、
  equine/bovine/porcine/rabbit/hamster/ferret/parrot、
  kennel/cattery/boarding/grooming/pet_sitter、
  dog_walker/leash/muzzle/litter_box/spay/neuter、
  microchip/rabies/distemper/parvovirus/heartworm、
  flea/deworming/dermatitis/otitis/gingivitis、
  periodontal/anesthesia/sedation/euthanasia/necropsy、
  biopsy/radiograph/cruciate/hip_dysplasia/pyometra、
  dystocia/whelping/foaling/calving/foal/calf/lamb、
  piglet/alpaca/donkey/pony/stallion/mare/gelding、
  bull/heifer/sow/boar/ewe/ram/hoof_trimming/farrier、
  horseshoe/saddle/bridle/wellness_exam、
  vaccination_record/bloodwork/urinalysis/fecal_exam、
  heart_murmur/echocardiogram/oxygen_therapy、
  fluid_therapy/iv_catheter/wound_care/bandaging、
  splint/weight_management/body_condition_score、
  senior_pet/hospice_pet/pain_management、
  separation_anxiety/breed_standard/pedigree、
  kennel_club/dog_show/show_jumping/dressage/rodeo、
  sled_dog/mushing/search_rescue_dog/detection_dog、
  herding_dog/guard_dog/police_dog、
  wildlife_rehabilitation/radio_collar/gps_collar、
  registry_pet/lost_pet/pet_insurance/pet_license、
  rabies_tag/health_certificate/animal_transport、
  horse_trailer/pet_carrier/travel_crate、
  positive_reinforcement/shock_collar、
  retractable_leash/treat_pouch/poop_bag、
  automatic_feeder/water_fountain/pet_camera、
  gps_tracker/pet_door/underground_fence、
  puzzle_feeder/snuffle_mat/slow_feeder/heat_lamp、
  uvb_light/basking_spot/dental_chew/rawhide/kibble、
  wet_food/raw_diet/prescription_diet/renal_diet、
  puppy_food/kitten_food/food_allergy/allergy_testing
  等 370 词全零，agriculture 已钉的 livestock/cattle/
  animal/horse、healthcare 已钉的 clinic/clinical 与
  既有审计已钉的 collar/crate/litter/shelter/adoption/
  foster_care/llama/cow 单词本节避开；dog 7/cat 54
  仅示例串与 String.cat 拼接义、harness 29 仅测试
  harness 义、fetch 6 仅缓存 fetch 义、treat 3 仅
  动词义、kid 14/doe 8/buck 4/bone 9 仅生成与
  vendored 名义、stable 3 仅形容词义、rescue 1 仅
  注释动词义、weight 6 仅子树/函数权重义、
  tracking 2/colon 2 仅 vendored 义、door 5/gate 21/
  node 134 仅编译器门与 AST 节点义、behavior 1/
  pain 1 仅注释义；兽医工具走 SA extern 宿主契约，
  不带兽医库）
- scripts/ocaml_waste_recycling_library_surface_audit.py 前端自身
  OCaml 既有废弃物/回收库缺席面（全部 443 个跟踪 .ml 对
  composting/incinerator/incineration/trash/rubbish、
  dumpster/curbside/segregation/hazardous_waste、
  medical_waste/electronic_waste/ewaste/solid_waste、
  waste_management/waste_disposal/waste_collection、
  garbage_collection/trash_collection/recycling_center、
  recycling_bin/recycling_plant/material_recovery/mrf、
  transfer_station/landfill_gas/leachate/biogas、
  anaerobic_digestion/food_waste/organic_waste、
  yard_waste/green_waste/compost_bin/vermicompost、
  plastic_recycling/glass_recycling/paper_recycling、
  metal_recycling/scrap_metal/scrap_yard/junkyard、
  salvage/demolition_waste/construction_waste/rubble、
  debris/asbestos_removal/soil_remediation、
  bioremediation/chemical_waste/toxic_waste、
  radioactive_waste/sewerage/septic_tank/stormwater、
  biosolids/sludge/dewatering/digester/clarifier、
  activated_sludge/water_treatment/potable_water、
  water_utility/sewer_utility/street_sweeping、
  littering/illegal_dumping/fly_tipping/bulky_waste、
  mattress_recycling/textile_recycling/bottle_deposit、
  deposit_return/reverse_vending/single_stream、
  waste_audit/waste_diversion/zero_waste/upcycling、
  circular_economy/downcycling/reuse_center、
  battery_recycling/tire_recycling/mercury_waste、
  sharps_container/biohazard_waste/waste_manifest、
  landfill_liner/landfill_cap/methane_capture、
  waste_to_energy/pyrolysis/gasification/rendering_plant、
  manure_management/digestate/biochar_production、
  wood_waste/mulch_production/tree_waste 等 164 词全零，
  environment 已钉的 recycling/recycle/landfill/compost/
  wastewater/sewage/sanitation/litter/waste 单词本节
  避开；garbage 45 仅 GC 义、refuse 26 仅动词义、
  sorting 3 仅列表排序与语料注释义；废弃物工具走
  SA extern 宿主契约，不带废弃物/回收库）
- scripts/ocaml_photography_library_surface_audit.py 前端自身
  OCaml 既有摄影库缺席面（全部 443 个跟踪 .ml 对
  photography/photographer/photograph/aperture/shutter、
  exif/dslr/mirrorless/tripod/monopod/gimbal/strobe、
  softbox/light_meter/exposure_compensation/focal_length、
  depth_of_field/bokeh/vignetting/chromatic_aberration、
  white_balance/raw_converter/demosaic/bayer_filter、
  full_frame/medium_format/film_grain/darkroom/enlarger、
  contact_sheet/photo_album/wedding_photography、
  focus_stacking/exposure_bracketing/panorama_stitching、
  golden_hour/long_exposure/nd_filter/polarizing_filter、
  lens_hood/camera_bag/cfexpress/lightroom/darktable、
  gphoto/intervalometer/burst_mode/rolling_shutter、
  dynamic_range/tone_curve/color_grading/film_simulation、
  lens_flare/star_trail/drone_photography/macro_lens、
  telephoto_lens/fisheye_lens/prime_lens/zoom_lens 等
  148 词全零，video 已钉的 camera 单词本节避开；
  lens 15 仅 lengths 复数义、image 19/frame 224/
  capture 35/raw 169/hdr 152/ghost 8 仅编译器与
  vendored 义；摄影工具走 SA extern 宿主契约，
  不带摄影库）
- scripts/ocaml_genealogy_library_surface_audit.py 前端自身
  OCaml 既有家谱库缺席面（全部 443 个跟踪 .ml 对
  genealogist/family_tree/kinship/lineage/heredity、
  surname/maiden_name/obituary/cemetery/gravestone、
  marriage_certificate/census_record/parish_register、
  gedcom/familysearch/myheritage/findagrave/haplogroup、
  cousin/nephew/niece/spouse/widow/widower/orphan、
  heir/heirloom/bloodline/progeny/offspring/forebear、
  matrilineal/patrilineal/consanguinity/baptism/burial、
  funeral/memorial/epitaph/tombstone/mausoleum/crypt、
  ancestor/descendant/descendants/twins/triplet、
  vital_record/birth_record/death_record/marriage_record、
  naturalization/passenger_list/immigration_record、
  land_deed/tax_record/church_record/cemetery_record、
  soundex/metaphone/record_linkage/entity_resolution、
  pedigree_chart/descendant_chart/ahnentafel/fan_chart、
  kinship_calculator/cousin_removed/great_grandparent、
  aunt/uncle/brother/sister/mother/husband/wife/bride 等
  131 词全零，legal 已钉的 marriage/divorce、biology
  已钉的 ancestry/ancestors 单词本节避开；grandparent 1/
  grandchild 8/inheritance 1/twin 2/father 6/parent 185/
  child 234/children 34 仅编译器、进程与 vendored 义；
  家谱工具走 SA extern 宿主契约，不带家谱库）
- scripts/ocaml_archaeology_library_surface_audit.py 前端自身
  OCaml 既有考古库缺席面（全部 443 个跟踪 .ml 对
  archaeologist/excavate/artefact/stratigraphy/radiocarbon、
  carbon_dating/pottery/shard/sherd/lithic/flint/obsidian、
  microlith/handaxe/biface/tumulus/barrow/cairn/dolmen、
  menhir/megalith/henge/hillfort/settlement/prehistoric、
  neolithic/mesolithic/paleolithic/bronze_age/iron_age、
  hominid/neanderthal/denisovan/palaeontology/dinosaur、
  trilobite/ammonite/coprolite/petroglyph/pictograph、
  burial_mound/grave_goods/hoard/midden/bone_tool/antler、
  kiln/crucible/quern/loom_weight/spindle_whorl/fibula、
  torc/coin_hoard/denarius/amphora/terra_sigillata/samian、
  roman_villa/mosaic_floor/hypocaust/bathhouse/aqueduct、
  votive_offering/reliquary/shrine/priory/grange/tithe_barn、
  motte_and_bailey/drawbridge/portcullis/earthwork/rampart、
  palisade/posthole/stakehole/cesspit/garderobe/fieldwalking、
  geophysics/magnetometry/cropmark/soilmark/ring_ditch、
  cursus/long_barrow/chambered_tomb/passage_grave/stone_circle、
  ogham/runestone/epigraphy/numismatics/treasure_trove、
  portable_antiquities/heritage_asset/scheduled_monument、
  context_record/context_sheet/harris_matrix/single_context、
  finds_processing/wet_sieving/flotation_sample/pollen_sample、
  micromorphology/phytolith/isotope_analysis/ancient_dna、
  archaeogenetics/zooarchaeology/archaeobotany/osteology、
  human_remains/inhumation/urn_burial/cist_burial/mass_grave、
  shipwreck/crannog/lake_dwelling/acropolis/agora/necropolis、
  ossuary/charnel_house/trench/stone/coin/roman/medieval、
  ancient/heritage/period/culture/industry/assemblage、
  ceramic/glass 等 260 词全零，biology 已钉的
  archaeology/fossil/paleontology/museum/archive、construction
  与 mining 已钉的 excavation、forestry 已钉的
  dendrochronology、fashion 已钉的 brooch、photography
  已钉的 aerial_photography 单词本节避开；artifact 1/
  feature 1/survey 1/bone 9/sample 12/finds 18/layer 34/
  context 43/plan 51/phase 89/site 105/section 111 仅
  编译器、构建与 vendored 义；考古工具走 SA extern
  宿主契约，不带考古库）
- scripts/ocaml_heraldry_library_surface_audit.py 前端自身
  OCaml 既有纹章库缺席面（全部 443 个跟踪 .ml 对
  herald/heraldry/heraldic/blazon/blazonry/armorial、
  coat_of_arms/escutcheon/inescutcheon/banneret/gonfalon、
  tincture/argent/gules/azure/vert/sable/purpure/ermine、
  vair/potent/chequy/lozengy/bendy/paly/barry/chevron、
  canton/bordure/orle/martlet/annulet/fleur_de_lis、
  lion_rampant/lion_passant/eagle_displayed/griffin/wyvern、
  supporters/compartment/mantling/lambrequin/torse/wreath、
  coronet/mural_crown/naval_crown/celestial_crown/fess/pale、
  bend/saltire/cross_pattee/cross_moline/gyron/quartering、
  impalement/marshaling/augmentation/dexter/nombril/armiger、
  grant_of_arms/armorial_bearing/counterchanged/voided、
  fimbriated/cotised/engrailed/indented/embattled/dancetty、
  murrey/sanguine/tenne/heraldic_beast/heraldic_bird、
  heraldic_monster/heraldic_plant/heraldic_star/heraldic_lion、
  heraldic_eagle/heraldic_dragon/heraldic_griffin、
  heraldic_unicorn/heraldic_phoenix 等 214 词全零，
  genealogy 已钉家谱面、archaeology 已钉考古面均不覆盖
  纹章面；base 397/cross 23/star 2/sun 1/rose 1/ship 2/
  anchor 2/stag 21/bear 58/dog 7/cat 54/fox 4/order 320/
  charge 2/ordinary 133/label 344/quarter 3/proper 1/
  colour 15/field 187/point 85/honor 1 仅编译器、构建与
  vendored 义；纹章工具走 SA extern 宿主契约，不带纹章库）
- scripts/ocaml_history_library_surface_audit.py 前端自身
  OCaml 既有史学库缺席面（全部 443 个跟踪 .ml 对
  historiography/historian/primary_source/source_criticism、
  archival_research/finding_aids/codicology/paleography/
  diplomatics/epigraphy、oral_history/collective_memory/
  public_history/digital_history/historical_gis、
  economic_history/social_history/cultural_history/
  political_history/intellectual_history/microhistory/
  longue_duree/annales_school、ancient_history/
  medieval_history/early_modern_history/contemporary_history、
  colonial_history/slavery_history/labor_history/
  womens_history/gender_history/environmental_history/
  military_history/legal_history/religious_history、
  heritage_studies/museum_studies/museology/historic_preservation、
  prosopography/biography_studies/historical_atlas/
  historical_gazetteer/cliometrics/quantitative_history、
  holocaust_studies/genocide_history/memory_politics/
  transitional_justice_history、historical_demography/
  parish_registers_history/census_history 等
  1480 词全零，genealogy 已钉家谱面、heraldry 已钉
  纹章面、archaeology 已钉考古面、numismatics 已钉
  钱币面均不覆盖过去与史学本身；歧义词仅编译器、
  构建、运行时与 vendored 义（history 本身仅增长、
  哈希表与弱缓存历史，record/source/memory/era/past/
  present/event/evidence/fact/theory/method/catalog/
  register/index/story/truth/origin/change/cause/
  effect/account/letter/paper/map/name/text/time/
  year/age/state/family/custom/collection/copy
  计数见脚本 WORD_TOTALS）；史学工具走 SA extern
  宿主契约，不带史学库）
- scripts/ocaml_philosophy_library_surface_audit.py 前端自身
  OCaml 既有哲学库缺席面（全部 443 个跟踪 .ml 对
  philosophy/philosopher/metaphysics/ontology/
  epistemology/ethics/metaethics/aesthetics、
  phenomenology/hermeneutics/existentialism/stoicism/
  platonism/kantian/hegelian/utilitarianism/deontology/
  consequentialism/virtue_ethics、philosophy_of_mind/
  philosophy_of_language/philosophy_of_science/
  philosophy_of_law、analytic_philosophy/
  continental_philosophy/ancient_philosophy/
  contemporary_philosophy/eastern_philosophy/
  western_philosophy、bioethics/medical_ethics/
  environmental_ethics/animal_ethics/computer_ethics/
  ai_alignment_philosophy 等 1051 词全零，psychology
  已钉心理面、sociology 已钉社会面、history 已钉史学面、
  legal 已钉法律面均不覆盖哲学本身；歧义词仅编译器、
  构建、运行时与 vendored 义（value/values/good/bad/
  right/wrong/duty/reason/knowledge/truth/mind/body/
  logic/argument/meaning/identity/self/person/action/
  time/space/cause/effect/form/matter/being/nothing/
  void/whole/part/order/rule/norm/limit/category/
  abstract/concrete/possible/necessary/character/
  habit/custom/will/choice/decision/purpose/end/means/
  origin/source/principle/definition/theory/practice/
  language/reference/word/name/sign/symbol/reality/
  appearance/essence/existence/becoming/relation/
  capacity/goal/equality/power/authority/rights
  计数见脚本 WORD_TOTALS）；哲学工具走 SA extern
  宿主契约，不带哲学库）
- scripts/ocaml_economics_library_surface_audit.py 前端自身
  OCaml 既有经济学库缺席面（全部 443 个跟踪 .ml 对
  economics/economist/microeconomics/macroeconomics/
  econometrics、monetary_policy/fiscal_policy/
  central_bank/inflation/unemployment/gdp、
  supply_and_demand/elasticity/consumer_surplus/
  deadweight_loss、externality/public_goods/
  moral_hazard/adverse_selection、game_theory/
  nash_equilibrium/pareto_efficiency、perfect_competition/
  monopoly/oligopoly/cartel/antitrust、
  comparative_advantage/trade_deficit/exchange_rate、
  business_cycle/recession/phillips_curve、
  gini_coefficient/income_inequality/poverty_rate、
  labour_economics/health_economics/
  development_economics/environmental_economics、
  behavioral_economics/mechanism_design/auction_theory、
  carbon_tax/cap_and_trade/pigouvian_tax/coase_theorem
  等 652 词全零，finance 已钉金融面、government 已钉
  政府面、sociology 已钉社会面、philosophy 已钉哲学面
  均不覆盖经济学本身；歧义词仅编译器、构建、运行时
  与 vendored 义（allocation/budget/cost/cycle/debt/
  demand/environment/exchange/growth/land/local/loss/
  option/policy/price/public/quota/rate/share/stock/
  supply/tax/trade/trust/value/values 计数见脚本
  WORD_TOTALS）；经济学工具走 SA extern 宿主契约，
  不带经济学库）
- scripts/ocaml_geography_library_surface_audit.py 前端自身
  OCaml 既有地理学库缺席面（全部 443 个跟踪 .ml 对
  geography/geographer/physical_geography/human_geography、
  geomorphology/climatology/hydrology/biogeography、
  cartography/map_projection/mercator_projection/atlas/
  gazetteer、latitude/longitude/prime_meridian/equator/
  hemisphere、toponymy/place_names/choronym/demonym、
  landform/watershed/drainage_basin/floodplain/delta/
  estuary、glacier/moraine/fjord/caldera/karst、
  desertification/savanna/steppe/tundra/taiga/rainforest/
  mangrove/wetland、coastline/continental_shelf/
  archipelago/atoll/peninsula/isthmus/strait、
  urbanization/megacity/metropolitan_area/urban_sprawl/
  primate_city、settlement_pattern/population_density/
  push_factors/pull_factors、geopolitics/heartland_theory/
  rimland_theory、regional_science/spatial_analysis/
  central_place_theory/gravity_model/distance_decay、
  biome/ecoregion/phytogeography/zoogeography/
  island_biogeography、climate_classification/
  koppen_classification/microclimate/urban_heat_island、
  land_use_change/land_cover_change/deforestation_geography、
  fieldwork_geography/participatory_mapping/counter_mapping、
  mental_map/cognitive_mapping、formal_region/
  functional_region/vernacular_region、exclusive_economic_zone/
  maritime_boundary、rank_size_rule/urban_hierarchy、
  food_desert/brownfield_geography、permafrost/treeline/
  snowline、fluvial_geomorphology/coastal_geomorphology/
  aeolian_geomorphology 等 1190 词全零，geospatial 已钉
  GIS 工具面、geology 已钉地质面、oceanography 已钉海洋面、
  weather 已钉气象面均不覆盖地理学本身；歧义词仅编译器、
  构建、运行时与 vendored 义（access/area/boundary/
  channel/city/current/datum/delta/field/global/land/
  local/location/map/migration/network/park/peak/place/
  plain/population/port/region/regs/reserve/route/scale/
  site/space/state/survey/trade/transport/world/zone
  计数见脚本 WORD_TOTALS）；地理学工具走 SA extern
  宿主契约，不带地理学库）
- scripts/ocaml_anthropology_library_surface_audit.py 前端自身
  OCaml 既有人类学库缺席面（全部 443 个跟踪 .ml 对
  anthropology/anthropologist/cultural_anthropology/
  social_anthropology/biological_anthropology/
  linguistic_anthropology、ethnography/ethnographer/
  participant_observation/fieldnotes/thick_description、
  kinship/descent_group/lineage/clan/moiety/totem/
  exogamy/endogamy/bridewealth/matrilineal/patrilineal、
  ritual/liminality/communitas/rite_of_passage/shaman/
  divination/witchcraft/animism、myth/folklore/trickster/
  taboo、gift_economy/kula_ring/potlatch/reciprocity、
  chiefdom/big_man/segmentary_lineage/acephalous/
  hunter_gatherer/pastoralism/transhumance/swidden、
  cultural_relativism/ethnocentrism/emic/etic、
  franz_boas/margaret_mead/malinowski/levi_strauss/geertz、
  hominin/australopithecus/homo_erectus/neanderthal/
  denisovan/paleoanthropology/bioarchaeology/
  forensic_anthropology、primatology/primatologist、
  bipedalism/encephalization/grandmother_hypothesis/
  gene_culture_coevolution/dual_inheritance_theory、
  language_endangerment/language_revitalization/
  sapir_whorf/code_switching/diglossia、
  cultural_consensus_analysis/free_listing/pile_sort、
  material_culture/object_biography/multispecies_ethnography、
  visual_anthropology/ethnographic_film/sensory_ethnography、
  lithic_analysis/oldowan/acheulean/hand_axe/microlith、
  cave_art/venus_figurine/bog_body/megalith/dolmen/menhir、
  gobekli_tepe/catalhoyuk/stonehenge/cahokia 等 2122 词全零，
  sociology 已钉社会学面、archaeology 已钉考古面、
  history 已钉历史面、genealogy 已钉谱系面均不覆盖
  人类学本身；歧义词仅编译器、构建、运行时与 vendored
  义（age/ages/authority/birth/bodies/body/bone/boundaries/boundary/care/cares/change/changes/child/children/city/class/classes/clothing/conflicts/control/custom/dance/death/...
  计数见脚本 WORD_TOTALS）；人类学工具走 SA extern
  宿主契约，不带人类学库）
- scripts/ocaml_political_science_library_surface_audit.py 前端自身
  OCaml 既有政治学库缺席面（全部 443 个跟踪 .ml 对
  political_science/political_scientist/comparative_politics/
  international_relations/political_theory/public_policy/
  public_administration/psephology、democratization/
  democratic_backsliding/authoritarianism/totalitarianism/
  dictatorship/autocracy/oligarchy/kleptocracy/theocracy、
  federalism/federation/confederation/devolution/
  subsidiarity、parliament/parliamentary_system/
  presidential_system/bicameral/unicameral/separation_of_powers/
  checks_and_balances、electoral_system/proportional_representation/
  first_past_the_post/ranked_choice_voting/gerrymandering/
  referendum/plebiscite、political_party/party_system/
  partisanship/polarization/ideology/liberalism/conservatism/
  populism/nationalism/libertarianism、interest_group/lobbying/
  civil_society/social_movement/protest/revolution/coup_d_etat/
  insurgency、campaign/campaign_finance/canvassing/
  voter_registration/disenfranchisement/suffrage/polling/
  public_opinion/exit_poll、diplomacy/foreign_policy/treaty/
  international_law/united_nations/european_union/nato/
  deterrence/sanctions/peacekeeping/conflict_resolution、
  hegemony/balance_of_power/soft_power/hard_power/sovereignty/
  secession/decolonization/imperialism、social_contract/
  popular_sovereignty/human_rights/civil_liberties/
  habeas_corpus/bill_of_rights、corruption/clientelism/
  patronage/machine_politics/civil_service/bureaucracy、
  policy_cycle/policymaking/policy_analysis/policy_diffusion、
  veto_player/filibuster/cloture/agenda_setting/pork_barrel/
  logrolling、impeachment/term_limits/lame_duck/divided_government/
  gridlock/roll_call_vote/committee_system/oversight、
  transitional_justice/truth_commission/lustration/amnesty、
  consociationalism/power_sharing/coalition_government/
  minority_government/caretaker_government、prime_minister/
  chancellor/head_of_state/head_of_government/cabinet、
  local_government/municipal_government/global_governance/
  multilevel_governance/state_capacity/nation_building、
  welfare_regime/varieties_of_capitalism/austerity/
  redistribution/inequality_politics、security_dilemma/
  democratic_peace/audience_costs/rally_round_the_flag、
  free_trade_agreement/customs_union/common_market/
  monetary_union/privatization/deregulation 等 3512 词全零，
  government 已钉政府面、legal 已钉法律面、economics 已钉
  经济面、sociology 已钉社会学面、history 已钉历史面、
  philosophy 已钉哲学面均不覆盖政治学本身；歧义词仅
  编译器、构建、运行时与 vendored 义（action/actions/age/
  ages/argument/arguments/assembly/authority/behavior/
  behaviour/behaviours/budget/budgets/candidate/capital/
  change/changes/child/children/choice/city/class/classes/...
  计数见脚本 WORD_TOTALS）；政治学工具走 SA extern
  宿主契约，不带政治学库）
- scripts/ocaml_linguistics_library_surface_audit.py 前端自身
  OCaml 既有语言学库缺席面（全部 443 个跟踪 .ml 对
  linguistics/linguist/phonetics/phonology/morphology/syntax/
  semantics/pragmatics、sociolinguistics/psycholinguistics/
  neurolinguistics/historical_linguistics/comparative_linguistics、
  phoneme/allophone/morpheme/allomorph/grapheme/syllable/
  diphthong/fricative/plosive/affricate、vowel_harmony/umlaut/
  ablaut/lenition/assimilation/metathesis/epenthesis、ergative/
  absolutive/nominative/accusative/dative/genitive/locative、
  causative/applicative/passive/antipassive/evidential/mirativity、
  universal_grammar/phrase_structure/dependency_grammar/
  categorial_grammar/minimalism/x_bar_theory、wh_movement/
  relative_clause/control_raising/binding_theory/anaphora/
  coreference、presupposition/implicature/speech_act/illocutionary/
  politeness/honorifics、etymology/cognate/false_friend/sound_change/
  grimm_law/grammaticalization、dialect/dialectology/isogloss/
  pidgin/creole/diglossia/code_switching、lexicography/dictionary/
  thesaurus/glossary/wordnet/framenet、language_acquisition/
  critical_period/endangered_language/language_revitalization/
  bilingualism/multilingualism、corpus_linguistics/concordance/
  lemmatization/treebank/word_embedding 等 1916 词全零，
  natural_language 已钉 NLP 工具面、anthropology 已钉人类学面、
  philosophy 已钉哲学面均不覆盖语言学本身；歧义词仅
  编译器、构建、运行时与 vendored 义（abstract/active/actual/
  age/ages/alignment/alphabet/answer/answers/area/back/barrier/
  base/bases/books/borrowing/bound/branch/branches/case/cases/...
  计数见脚本 WORD_TOTALS）；语言学工具走 SA extern
  宿主契约，不带语言学库）
- scripts/ocaml_criminology_library_surface_audit.py 前端自身
  OCaml 既有犯罪学库缺席面（全部 443 个跟踪 .ml 对
  criminology/criminologist/penology/victimology、recidivism/
  desistance/deterrence/incapacitation/retribution/rehabilitation、
  restorative_justice/broken_windows/hot_spots_policing、
  criminogenic/anomie/strain_theory/labeling_theory/
  social_disorganization/routine_activity/rational_choice、
  biosocial/neurocriminology/forensic_psychology、delinquency/
  juvenile_delinquency/psychopathy/serial_killer/homicide/
  manslaughter、burglary/robbery/larceny/embezzlement/forgery/
  smuggling/human_trafficking/money_laundering/extortion/
  racketeering/organized_crime、hate_crime/domestic_violence/
  sexual_assault/stalking/kidnapping/terrorism/cybercrime/
  phishing/ransomware/identity_theft、white_collar_crime/
  corporate_crime/environmental_crime、probation/parole/
  incarceration/felony/misdemeanor/plea_bargaining/sentencing/
  mandatory_minimum/death_penalty/solitary_confinement、
  expungement/diversion_program/drug_court/electronic_monitoring、
  pretrial_detention/grand_jury/voir_dire/prosecutor/public_defender、
  search_warrant/probable_cause/miranda_rights/exclusionary_rule/
  habeas_corpus/mens_rea/actus_reus、insanity_defense/castle_doctrine/
  double_jeopardy/sentencing_guidelines、criminal_profiling/
  geographic_profiling/crime_mapping/predictive_policing、
  forensic_science/toxicology/autopsy/crime_scene/chain_of_custody、
  eyewitness_identification/false_confession/wrongful_conviction/
  exoneration/witness_protection、clearance_rate/victimization_rate/
  dark_figure/fear_of_crime/collective_efficacy、defensible_space/
  situational_prevention/target_hardening/community_policing、
  use_of_force/qualified_immunity/mass_incarceration/
  school_to_prison_pipeline、juvenile_justice/reentry/halfway_house/
  collateral_consequences/felon_disenfranchisement、asset_forfeiture/
  extradition_treaty/international_criminal_court/war_crimes、
  classical_criminology/positivist_criminology/critical_criminology/
  feminist_criminology/green_criminology、reintegrative_shaming/
  secondary_deviance/differential_association/social_learning_theory/
  code_of_the_street/focused_deterrence 等 2055 词全零，
  legal 已钉法律面、sociology 已钉社会学面、government 已钉
  政府面均不覆盖犯罪学本身；歧义词仅编译器、构建、运行时与
  vendored 义（bodies/body/cell/cells/charge/charged/charges/claim/claims/corrupt/corruption/crime/danger/dangerous/dead/death/... 计数见脚本 WORD_TOTALS）；犯罪学工具走
  SA extern 宿主契约，不带犯罪学库）
- scripts/ocaml_demography_library_surface_audit.py 前端自身
  OCaml 既有人口学库缺席面（全部 443 个跟踪 .ml 对
  demography/demographer/demographic_transition、fertility/
  total_fertility_rate/age_specific_fertility_rate、mortality/
  infant_mortality_rate/life_expectancy/life_table、lee_carter_model/
  cohort_component_method/leslie_matrix、net_reproduction_rate/
  replacement_level/population_momentum、migration_rate/
  internal_migration/return_migration/refugee_flow/remittances、
  urbanization/megacity/suburbanization、census_tract/
  post_enumeration_survey/dual_system_estimation、vital_statistics/
  birth_registration/marriage_rate/divorce_rate/nuptiality、
  household_size/headship_rate/family_formation、parity/
  contraceptive_prevalence/abortion_rate、population_aging/
  median_age/age_structure/cohort_analysis、dependency_ratio/
  demographic_dividend/youth_bulge、segregation_index/
  dissimilarity_index、paleodemography/historical_demography/
  formal_demography/biodemography、population_projection/
  euler_lotka_equation/reproductive_value、small_area_estimation/
  gridded_population/dasymetric_mapping、climate_migration/
  disaster_displacement、pronatalist_policy/one_child_policy、
  demographic_health_survey/ipums/census_microdata_sample 等 6101 词全零，
  sociology 已钉社会学面、geography 已钉地理学面、political_science 已钉
  政治学面均不覆盖人口学本身；歧义词仅编译器、构建、运行时与
  vendored 义（age/area/child/city/count/death/family/head/land/
  live/map/name/old/parent/population/register/size/state/table/
  total/value/worker 等，census 33 为编译器普查义，计数见脚本
  WORD_TOTALS）；人口学工具走 SA extern 宿主契约，不带人口学库）
- scripts/ocaml_architecture_library_surface_audit.py 前端自身
  OCaml 既有建筑学库缺席面（全部 443 个跟踪 .ml 对
  architecture/architectural/architect/architrave、bauhaus/brutalism/
  baroque/rococo/neoclassical/neogothic/romanesque、vernacular_architecture/
  modernist_architecture/postmodern_architecture/deconstructivism/
  parametricism/biophilic_design/passive_house/net_zero_building、
  building_information_modeling/ifc_schema/revit/archicad/sketchup、
  floor_plan/elevation_drawing/section_drawing/facade/curtain_wall/
  mullion/transom/fenestration/clerestory/dormer/mansard/gambrel/eaves/
  cornice/frieze/pediment/entablature/doric_order/ionic_order/
  corinthian_order/pilaster/buttress/flying_buttress/barrel_vault/
  groin_vault/rib_vault/cupola/rotunda/atrium/colonnade/loggia/portico/
  peristyle/narthex/nave/transept/apse/chancel/cloister/minaret/stupa/
  pagoda/courtyard_house/rowhouse/townhouse/brownstone/skyscraper/highrise/
  supertall/megatall/podium_tower/mixed_use_development/zoning_code/
  building_code/fire_code/egress_stair/stairwell/elevator_core/
  structural_grid/bay_spacing/floor_plate/floor_area_ratio/setback_line/
  building_envelope/rainscreen/cladding_system/glazing_system/daylighting/
  brise_soleil/louver_system/hvac_design/fire_sprinkler/smoke_control/
  shear_wall/moment_frame/braced_frame/truss_system/space_frame/
  shell_structure/tensile_structure/pile_foundation/raft_foundation/
  landscape_architecture/site_plan/grading_plan/hardscape/softscape/
  urban_design/masterplan/streetscape/public_realm/placemaking/
  interior_architecture/space_planning/adjacency_diagram/massing_model/
  axonometric/isometric_drawing/perspective_drawing/detail_drawing/
  wall_section/door_schedule/finish_schedule/specification_section/
  construction_document/schematic_design/design_development/punch_list/
  shop_drawing/architectural_history/architectural_theory/
  critical_regionalism/new_urbanism/form_based_code/historic_preservation/
  adaptive_reuse/heritage_conservation/landmark_designation/
  leed_certification/breeam/embodied_carbon/operational_carbon/
  energy_modeling/daylight_simulation/acoustic_design/
  means_of_egress/occupant_load/exit_width/travel_distance/building_permit/
  occupancy_permit/certificate_of_occupancy/design_review_board/
  architect_license 等 4778 词全零，construction 已钉施工面、geospatial 已钉
  空间面、real_estate 已钉房地产面均不覆盖建筑学本身；歧义词仅编译器、构建、
  运行时与 vendored 义（architecture 1 为后端义、building/design/plan/
  structure/wall/floor/room/space/site/land/house/city/window/door/core/
  frame/section/model/code/fire/access/open/closed/level/height/width/
  area/grid/line/point/shadow/finish 等，计数见脚本 WORD_TOTALS）；
  建筑学工具走 SA extern 宿主契约，不带建筑学库）
- scripts/ocaml_vexillology_library_surface_audit.py 前端自身
  OCaml 既有旗帜学库缺席面（全部 443 个跟踪 .ml 对
  vexillology/vexillologist/flagpole/flagstaff/ensign、
  pennant/burgee/guidon/vexillum/labarum/oriflamme、
  standard_bearer/colour_party/hoist/fly/defacement、
  national_flag/civil_flag/naval_ensign/union_jack/halyard、
  half_mast/flag_etiquette/flag_code/flag_protocol、
  flag_folding/flag_ceremony/signal_flag/semaphore_flag、
  answering_pennant/international_code_of_signals、
  checkered_flag/parade_flag/regimental_colour、
  flag_design/flag_ratio/flag_construction_sheet、
  flag_fabric/bunting_cloth/embroidered_flag/flag_grommet、
  flag_finial/swallowtail_flag/triangular_pennant、
  battle_streamer/flag_museum/flag_register/pride_flag、
  rainbow_flag/pirate_flag/jolly_roger/surrender_flag、
  quarantine_flag/distress_flag/triband/tricolour/tricolor、
  nordic_cross_flag/banner/stripe/streamer/ribbon/pole、
  staff/jack 等 214 词全零，heraldry 已钉纹章面（含
  banneret/gonfalon/canton/saltire 本节避开）、genealogy
  已钉家谱面、archaeology 已钉考古面均不覆盖旗帜面；
  flag 195/standard 44/colour 15/color 10/cross 23 仅
  编译器、构建与 vendored 义；旗帜工具走 SA extern
  宿主契约，不带旗帜学库）
- scripts/ocaml_numismatics_library_surface_audit.py 前端自身
  OCaml 既有钱币学库缺席面（全部 443 个跟踪 .ml 对
  numismatics/numismatist/coinage/mintmark/planchet/flan、
  obverse/exergue/seigniorage/debasement/coin_hoard、
  doubled_die/broadstrike/brockage/mule_coin/pattern_coin、
  die_variety/reeded_edge/collar_strike/counterstamp、
  coin_catalog/coin_grading/sheldon_scale/mint_state、
  slabbed_coin/certified_coin/pcgs/ngc/population_report、
  price_guide/greysheet/melt_value/bullion_value/key_date、
  rarity_scale/toning/verdigris/cartwheel_luster、
  gold_coin/silver_coin/bimetallic_coin/clad_coinage、
  morgan_dollar/buffalo_nickel/wheat_penny/mercury_dime、
  saint_gaudens/double_eagle/sovereign_coin/guinea_coin、
  sixpence/farthing_coin/ducat_coin/thaler/kopek、
  tetradrachm/denarius/sestertius/dirham_coin/dinar_coin、
  sycee/tael_coin/cash_coin/peso_coin/escudo_coin 等
  294 词全零，heraldry 已钉纹章面、vexillology 已钉
  旗帜面、genealogy 已钉家谱面均不覆盖钱币面；
  coins 1/mint 2/minted 4/minting 1/die 20/dies 32/
  proof 5/rare 1/common 12/population 7/census 33/
  quarter 3/dollar 2/trade 5/standing 6/walking 7/
  union 26/won 14/reverse 16 仅编译器、构建与
  vendored 义；钱币工具走 SA extern 宿主契约，
  不带钱币学库）
- scripts/ocaml_philately_library_surface_audit.py 前端自身
  OCaml 既有集邮库缺席面（全部 443 个跟踪 .ml 对
  philately/philatelist/philatelic/stamp_catalog、
  postage_stamp/revenue_stamp/commemorative_stamp、
  souvenir_sheet/miniature_sheet/plate_block/gutter_pair、
  tete_beche/se_tenant/imperforate/perforation_gauge、
  first_day_cover/cachet_cover/flown_cover/postal_history、
  postal_stationery/aerogramme/overprint/surcharge_stamp、
  watermark_stamp/never_hinged/original_gum/regummed_stamp、
  reperforated_stamp/plate_variety/selvedge/plate_proof、
  specimen_stamp/postmark/circular_date_stamp/meter_indicia、
  dead_letter_office/returned_to_sender/registered_mail、
  scott_catalogue/michel_catalogue/stanley_gibbons、
  penny_black/twopenny_blue/mulready_envelope/inverted_jenny、
  treskilling_yellow/universal_postal_union/reply_coupon、
  stamp_dealer/stamp_auction/thematic_stamp/topical_collection、
  photogravure_stamp/phosphor_stamp/cinderella_stamp、
  christmas_seal/pony_express/balloon_mail/censored_mail、
  disinfected_mail/postal_censorship 等 474 词全零，
  numismatics 已钉钱币面、vexillology 已钉旗帜面、
  heraldry 已钉纹章面均不覆盖集邮面；歧义词仅
  编译器、构建与 vendored 义（stamp/stamps/
  local_stamp 为 timestamp 与编译器义、collector/
  collection 为 GC 义，其余计数见脚本 WORD_TOTALS）；
  集邮工具走 SA extern 宿主契约，不带集邮库）
- scripts/ocaml_horology_library_surface_audit.py 前端自身
  OCaml 既有钟表/计时库缺席面（全部 443 个跟踪 .ml 对
  horology/horologist/watchmaking/clockmaking、
  timepiece/wristwatch/pocket_watch/chronometer、
  chronograph/tourbillon/escapement/balance_wheel、
  hairspring/mainspring/pallet_fork/escape_wheel、
  impulse_jewel/ruby_bearing/incabloc/overcoil、
  going_train/gear_train/cannon_pinion/motion_work、
  keyless_work/crown_wheel/ratchet_wheel/mainplate、
  guilloche/enamel_dial/mother_of_pearl/dauphine_hands、
  hour_hand/minute_hand/second_hand/subdial、
  power_reserve/date_window/annual_calendar、
  perpetual_calendar/moonphase/equation_of_time、
  world_time/flyback/rattrapante/column_wheel、
  automatic_winding/micro_rotor/oscillating_weight、
  tachymeter/telemeter/pulsometer/rotating_bezel、
  sapphire_crystal/screw_down_crown/caseback、
  spring_bar/deployant_clasp/tang_buckle/oyster_bracelet、
  water_resistance/helium_escape_valve/dive_watch、
  marine_chronometer/pendulum_clock/minute_repeater、
  grande_sonnerie/alarm_clock/cuckoo_clock/quartz_watch、
  smartwatch/bicompax/tricompax/panda_dial/daytona、
  submariner/speedmaster/datejust/nautilus/royal_oak、
  calibre/caliber/isochronism/amplitude/beat_rate、
  cosc_certified/geneva_seal/rose_gold/platinum_case、
  diamond_bezel/skeleton_dial/flying_tourbillon、
  jumping_hour/retrograde_hand/sidereal_time、
  Rolex/Omega/Patek/Cartier/Seiko/Casio 等 780 词全零，
  numismatics 已钉钱币面、philately 已钉集邮面、
  heraldry 已钉纹章面均不覆盖钟表面；歧义词仅
  编译器、构建与 vendored 义（watch/watches/clock 为
  Unix 与 vendored 义、alarm 为信号义、fork 为进程义，
  其余计数见脚本 WORD_TOTALS）；钟表工具走 SA extern
  宿主契约，不带钟表/计时库）
- scripts/ocaml_typography_library_surface_audit.py 前端自身
  OCaml 既有字体排印库缺席面（全部 443 个跟踪 .ml 对
  typography/typeface/font_family/font_weight、
  kerning/ligature/glyph/glyph_outline/advance_width、
  ascender/descender/cap_height/x_height/em_square、
  text_layout/line_breaking/letter_spacing/justification、
  hyphenation/grapheme_cluster/bidi_algorithm/text_shaping、
  opentype/truetype/woff2/cmap_table/gsub_table/gpos_table、
  small_caps/oldstyle_figures/tabular_figures/slashed_zero、
  calligraphy/blackletter/fraktur/letterpress/typesetting、
  imposition/galley_proof/widows_orphans/baseline_grid、
  pica/didot/cicero/em_dash/en_dash/thin_space、
  braille_patterns/contracted_braille/nemeth_code、
  harfbuzz/freetype/fontforge/variable_font/variation_axis、
  hinting/subpixel_rendering/font_fallback/font_subsetting、
  helvetica/garamond/bodoni/caslon/baskerville、
  roboto_font/open_sans/noto_sans/twemoji/font_awesome 等
  568 词全零，publishing 已钉出版面、document 已钉文档面、
  image 已钉图像面均不覆盖字体排印面；歧义词仅编译器、
  构建与 vendored 义（grapheme 为 notty 义、mark 为 GC
  与编译器义，其余计数见脚本 WORD_TOTALS）；字体排印
  工具走 SA extern 宿主契约，不带字体排印库）
- scripts/ocaml_theatre_library_surface_audit.py 前端自身
  OCaml 既有戏剧与表演艺术库缺席面（全部 443 个跟踪 .ml 对
  theatre/dramaturgy/playwright/libretto/proscenium、
  stagecraft/backstage/upstage/fly_loft/cyclorama/scrim、
  followspot/footlights/fresnel/gobo/dimmer_board、
  scenic_designer/costume_designer/prop_master/understudy、
  soliloquy/monologue/fourth_wall/dress_rehearsal、
  stanislavski/brecht/verfremdungseffekt/epic_theatre、
  west_end/broadway/matinee/curtain_call/playbill、
  plie/pirouette/fouette/arabesque/pointe_shoes/tutu、
  corps_de_ballet/prima_ballerina/choreography/labanotation、
  tap_dance/flamenco/ballroom_dance/lindy_hop/breakdancing、
  trapeze/tightrope/juggler/contortionist/clowning、
  puppetry/marionette/bunraku/ventriloquist/illusionist、
  musical_theatre/reprise/overture/pit_orchestra、
  audition/headshot/actors_equity/box_office/front_of_house、
  performance_rights/grand_rights/mechanical_rights 等
  649 词全零，music 已钉音乐面、video 已钉视频面、
  game 已钉游戏面均不覆盖舞台面；歧义词仅编译器、
  构建与 vendored 义（trampoline/blocking/aside 为
  编译器义，其余计数见脚本 WORD_TOTALS）；戏剧工具
  走 SA extern 宿主契约，不带戏剧/表演艺术库）
- scripts/ocaml_oceanography_library_surface_audit.py 前端自身
  OCaml 既有海洋学与海洋科学库缺席面（全部 443 个跟踪 .ml 对
  oceanography/bathymetry/hydrography/nautical_chart、
  continental_shelf/abyssal_plain/mid_ocean_ridge/seamount、
  tidal_range/spring_tide/neap_tide/storm_surge/tsunami、
  ocean_current/upwelling/ekman_transport/geostrophic、
  thermohaline_circulation/gulf_stream/kuroshio/el_nino、
  thermocline/halocline/pycnocline/mixed_layer_depth、
  phytoplankton/zooplankton/biological_pump/ocean_acidification、
  argo_float/profiling_float/underwater_glider/submersible、
  sediment_core/turbidite/hydrothermal_vent/black_smoker、
  cold_seep/methane_hydrate/submarine_canyon/rip_current、
  sea_level_rise/steric_height/rossby_wave/kelvin_wave、
  atlantic_ocean/pacific_ocean/indian_ocean/arctic_ocean、
  southern_ocean/marine_heatwave/deoxygenation/sea_ice、
  ice_shelf/iceberg_calving/grounding_line/meltwater_plume、
  antarctic_bottom_water/north_atlantic_deep_water/water_mass、
  mesoscale_eddy/potential_vorticity/submesoscale/frontogenesis、
  kelp_forest/seagrass_meadow/salt_marsh/mangrove_forest 等
  772 词全零，fisheries 已钉渔业面、weather 已钉气象面、
  geospatial 已钉地理空间面均不覆盖海洋本身；歧义词仅编译器、
  构建与 vendored 义（channel/current/depth/front/lens/ring/
  surface/wave/bottom/delta 计数见脚本 WORD_TOTALS）；海洋学
  工具走 SA extern 宿主契约，不带海洋学/海洋科学库）
- scripts/ocaml_geology_library_surface_audit.py 前端自身
  OCaml 既有地质学与地球科学库缺席面（全部 443 个跟踪 .ml 对
  geology/seismology/volcanology/stratigraphy/paleontology、
  plate_tectonics/subduction/mid_ocean_ridge/accretionary_wedge、
  earthquake/aftershock/epicenter/seismograph/moment_magnitude、
  volcano/eruption/lava/magma_chamber/caldera/pyroclastic、
  anticline/syncline/unconformity/cross_bedding/graded_bedding、
  basalt/granite/gabbro/gneiss/schist/marble/quartzite、
  quartz/feldspar/olivine/garnet/calcite/dolomite/pyrite、
  trilobite/ammonite/brachiopod/stromatolite/foraminifera、
  radiometric_dating/uranium_lead/potassium_argon/radiocarbon、
  glacier/moraine/drumlin/esker/cirque/fjord/loess/karst、
  aquifer/water_table/hydraulic_conductivity/darcy_law、
  seismic_reflection/gravity_survey/magnetometer/well_logging、
  craton/orogen/suture_zone/pangaea/gondwana/rodinia、
  turbidite/contourite/hemipelagic/manganese_nodule、
  liquefaction/landslide/rockfall/debris_flow/paleoseismology 等
  987 词全零，geospatial 已钉地理空间面、oceanography 已钉海洋面、
  weather 已钉气象面、environment 已钉环境面均不覆盖固体地球本身；
  歧义词仅编译器、构建与 vendored 义（magnitude/fault/fold/stock/
  regression/compaction/matrix 与 channel/current/depth/surface/
  wave/bottom/front/lens/ring/delta 计数见脚本 WORD_TOTALS）；
  地质学工具走 SA extern 宿主契约，不带地质学/地球科学库）
- scripts/ocaml_psychology_library_surface_audit.py 前端自身
  OCaml 既有心理学库缺席面（全部 443 个跟踪 .ml 对
  psychology/psychometrics/cognition/cognitive_dissonance、
  classical_conditioning/operant_conditioning/reinforcement_schedule、
  working_memory/episodic_memory/semantic_memory/forgetting_curve、
  selective_attention/inattentional_blindness/stroop_effect、
  perception/psychophysics/signal_detection_theory/gestalt、
  developmental_psychology/attachment_theory/theory_of_mind、
  social_psychology/conformity/bystander_effect/groupthink、
  extraversion/introversion/neuroticism/big_five、
  clinical_psychology/psychotherapy/cognitive_behavioral_therapy、
  schizophrenia/bipolar_disorder/anxiety_disorder/phobia、
  intelligence_quotient/fluid_intelligence/crystallized_intelligence、
  likert_scale/cronbach_alpha/item_response_theory 等
  711 词全零，healthcare 已钉医疗面、education 已钉教育面、
  human_resources_recruitment 已钉人力面、natural_language 已钉
  自然语言面均不覆盖心智与行为本身；歧义词仅编译器、构建与
  vendored 义（behavior/behaviour/learning/memory/sleep/stress 与
  identity/status/values/category/decision/language/power/reasoning/
  response/trust/validity/norm/chunking 计数见脚本 WORD_TOTALS）；
  心理学工具走 SA extern 宿主契约，不带心理学库）
- scripts/ocaml_sociology_library_surface_audit.py 前端自身
  OCaml 既有社会学库缺席面（全部 443 个跟踪 .ml 对
  sociology/anthropology/ethnography/demography/kinship、
  social_stratification/social_mobility/class_structure/caste_system、
  symbolic_interactionism/labeling_theory/deviance/social_control、
  social_capital/social_network_analysis/weak_ties/structural_holes、
  collective_action/social_movements/resource_mobilization、
  ethnic_identity/racial_inequality/segregation/gentrification、
  urban_sociology/rural_sociology/suburbanization/megacities、
  sociology_of_gender/intersectionality/patriarchy/feminist_theory、
  family_sociology/kinship_systems/exogamy/endogamy、
  demographic_transition/fertility_rates/mortality_rates/aging_society、
  secularization/sociology_of_religion/sociology_of_health、
  criminology/mass_incarceration/surveillance_studies/panopticon、
  anomie_durkheim/mechanical_solidarity/organic_solidarity、
  rationalization_weber/iron_cage/charismatic_authority、
  habitus/cultural_capital_bourdieu/social_reproduction、
  participant_observation/thick_description/grounded_theory、
  gini_coefficient/income_inequality/socioeconomic_status 等
  821 词全零，psychology 已钉心理面、
  human_resources_recruitment 已钉人力面、government 已钉
  政府面、nonprofit_charity 已钉公益面均不覆盖社会与结构
  本身；歧义词仅编译器、构建与 vendored 义（state/field/
  group/work/identity/values/status/custom/family/structure/
  class/census/generation/rights/change/language/power/trust/
  race/migration/population/policy/age/sample/death/birth/
  authority/capital/network/norm 计数见脚本 WORD_TOTALS）；
  社会学工具走 SA extern 宿主契约，不带社会学库）
- scripts/ocaml_scientific_library_surface_audit.py 前端自身
  OCaml 既有科学计算库缺席面（全部跟踪 .ml 对
  gsl/Gsl/GSL、lacaml/Lacaml、eigen/Eigen、
  blas/Blas/BLAS、lapack/Lapack/LAPACK、
  fftw/Fftw/FFTW、fft/FFT、probability/Probability、
  tensor/Tensor、matrices、Vector、Algebra、
  physics/Physics、chemistry/Chemistry、
  biology/Biology、genome/Genome、dna/DNA、rna/RNA、
  protein/Protein 全零，Numerical/numeric/Numeric/
  matrix/vector/vectors/algebra/statistics/
  regression/Regression/simulation/scientific/
  Scientific 词仅 vendored 与前端义确集；数值面走
  vendored stdlib 数值核心加数组与 SA extern 宿主
  契约，不带 GSL/Lacaml 式科学计算库）
- scripts/ocaml_source_surface_audit.py 跟踪 OCaml 源码面（.ml/.mli
  普查与五树分布、小写蛇形命名、camlinternal 三件例外、bin 恰三件）
- scripts/ocaml_str_surface_audit.py 前端自身 Str 面
  （不链接 Str、裸 Str/regex 只在 dce 注释、八个
  ocaml_str_* 运行时名确集各定义一次、Str 入口/
  regexp/caml_re_*/sa_str_* 拼写全零）
- scripts/ocaml_string_surface_audit.py 前端自身字符串与字节面
  （String/Bytes/Buffer/Char 确集、seq 转换/escaped/
  Bytes.to_string 安全拷贝/Buffer 截断拼写全零）
- scripts/ocaml_sys_surface_audit.py 前端自身 Sys 面
  （file_exists/remove/rename/time/readdir/command 确集、
  chdir/opaque_identity/is_regular_file 拼写全零）
- scripts/ocaml_thread_surface_audit.py 前端自身线程面
  （Thread/Mutex/Condition/Event/Semaphore 与 46 个
  sa_thr_* 名确集、Thread.join 等未用入口与 Domain 全零）
- scripts/ocaml_unix_surface_audit.py 前端自身 Unix 余面
  （裸 Unix/wait 状态/errno/open flag/stat 字段/itimer
  与 sa_unix/sa_fd/sa_fs_* 运行时名确集、tty/凭证/
  地址解析拼写全零）
- scripts/opt_knob_claim_audit.py 十二个 NO_* 优化二分开关
  与 FIELD_COPY_MIN 声称与前端一致
- scripts/param_name_contract_audit.py 参数名普查
  （365 个参数只有 150 个不同名字、85 个单例、34 个高频名
  覆盖 218 个；15 个名字跨类型复用、名字定不了宽度，sig 与
  value 各三种类型；out/out_* 62 处 61 处 ptr 槽、out_cap
  是唯一 u64 容量入参，141 个 ptr 里 140 个带 &、唯一例外
  thr_create 的 *entry）
- scripts/patch_surface_audit.py 两代 ococ 补丁内部形状
  （21 件同集、a/b 配对、路径不逃逸、flatten 不漂移）
- scripts/pipeline_knob_claim_audit.py 流水线开关与 EXITS
  能力名单声称与前端、splitter 一致
- scripts/probe_output_surface_audit.py 跟踪 probe .out 读数面
  （恰十一件、每件恰一 exit 行、CR 只在 pty、易变字段普查）
- scripts/process_control_contract_audit.py 进程控制契约
  （kill/waitpid/execve/lockf 四出口声明永不剥离宿主必须全供、
  无一有能力门不能做的宿主自己答负 errno 不许假成功、返回是
  负 errno 家族不是压缩 status、kill pid 原样过界信号是 Linux
  号抽象号前端翻译无表项按 EINVAL 拒信号 0 是存在探针且不放
  GIL、waitpid options 只有 WNOHANG 1 与 WUNTRACED 2 放 GIL
  阻塞等 out 预置 0 读 i32 原始 wait status 前端解码 EINTR
  -4 特殊、execve argv/envp 是 16 字节 ptr/len 对向量各封顶
  1024 前端答 -7 空 argv 前端替成 prog 继承与空环境是两种
  调用只有失败返回 cloexec 前端先关、lockf fd 裸过界 cmd
  顺序 0 到 5 放 GIL 语义是 POSIX 记录锁不是 flock）
- scripts/process_identity_contract_audit.py 进程身份/会话/umask 契约
  （十出口声明永不剥离宿主必须全供、无一有能力门、身份四出口
  无 status 无错误通道 u_ids 每 call 全问四件不缓存、group_id
  是真 gid 无 getpgrp 出口、有效 id 走 /proc/self/status 缺失
  静默退回真 id、child_id status 不读预置 0 失败静默答 pid 0、
  setsid 负 errno 按名抛 spawn 路径忽略结果、setpgid/getpgid/
  getsid 三 op 无 OCaml 调用方 dispatch else 即 getsid、umask
  答旧 mask 不查 i32 边界截断且须与文件创建出口同一进程状态）
- scripts/ptr_len_contract_audit.py ptr+len 配对普查
  （150 条 extern 声明 141 个 ptr 参数分两类：64 个带长度
  字紧跟其后、bounce 只拷恰好 n 字节不写 NUL 宿主必须按
  长度读写不许扫 C 字符串，其中 57 个 len 形宿主读恰好
  len 字节、7 个 cap 形宿主至多写 cap，长度字 62 个 u64
  加 fd_read/fd_write 两个 i64；77 个不带长度尺寸由契约
  钉死，out/old 槽、stat 144B 三处、crypto 定长、sigset/
  itimer、mutex/cond 五处、entry 函数指针，新 ptr 无长度
  未登记即红）
- scripts/project_cmi_surface_audit.py 工程 .cmi 面
  （缓存键含依赖 .cmi 摘要早截止、ocamldep_order 扫掠反转、
  -stop-after typing 与 -no-keep-locs、命中验盘上摘要逐行钉死）
- scripts/pty_contract_audit.py pty 契约
  （十一出口声明永不剥离宿主必须全供、只有 master_fd 有
  pty_fd 能力门且默认开关时 spawn 按名拒不假造描述符、
  spawn argv 十六字节对进 8192 栈缓冲无界检查是明示角、
  cwd 空继承坏 cwd 与缺程序同走 127 子进程、pid 的
  status 不读预置 0 失败静默答 pid 0、master 借用答
  非零 status 塌成 -9 立即 dup 加 cloexec、read/write/
  poll 放 GIL 其余五出口握 GIL 必须便宜、close 双半
  handle 半 status 被忽略宿主不真挂断子进程永不见 EOF）
- scripts/pty_stub_claim_audit.py pty 路径可用声称与门禁一致
- scripts/push_inc_surface_audit.py push_inc 交付守卫面
  （远端头须为父提交、blob/tree/commit 哈希逐一复现四 assert、
  ref 更新 force 为 False、删除条目 sha 为 None、无凭证形状串）
- scripts/python_call_surface_audit.py 跟踪 Python 危险调用面
  （动态求值/导入与 os shell-out 全零、compile 与 shell=True
  各恰一处、网络 import 只在发包脚本、exec_module 恰五件）
- scripts/python_source_surface_audit.py 跟踪 Python 源码面
  （.py 普查与三树分布、蛇形命名、连字符例外两件、无包标记与字节码）
- scripts/readable_names_claim_audit.py readable-names 开关
  声称与前端一致
- scripts/readable_names_surface_audit.py test/readable_names
  开关验收面（默认无长拼写、readable 无短拼写、字面量不展开、
  无 split index、separate 构建运行逐行钉）
- scripts/readings_account_surface_audit.py readings 对账面
  （容差/标量清单/拒绝形状逐行钉，self-test 盲区红探针）
- scripts/readings_account_wiring_audit.py readings 对账自测接线
  （ci 静态步跑 readings-account 61 项自测、probe 同脚本对账）
- scripts/readme_feature_pointer_claim_audit.py 功能段指针
  与账本历史口径一致
- scripts/release_recipe_audit.py 发包配方各处口径一致
- scripts/release_tools_surface_audit.py 发包两工具承重面
  （拒移 tag、draft/prerelease 皆 False、remote 须为 parent、
  blob/tree/commit 哈希断言与 force False 逐行钉死）
- scripts/result_ledger_claim_audit.py RESULT 历史总账口径与功能段一致
- scripts/return_shape_contract_audit.py 返回值形状普查
  （150 条 extern 声明返回恰四类：i64 87、i32 41、f64 20、
  u64 2，无 void 无 ptr 返回，句柄描述符只走 out 槽；i32 是
  宽度不是 status，fork 答 pid、umask 答旧 mask、fcntl 答值；
  f64 返回恰 20 条 sa_math_*，f64 参数 22 个也只在 math 家族
  （18 一元加 atan2/hypot 二元），浮点过界只有这一条路且以
  f64 值过界不以 i64 位模式；u64 返回恰 modstate_get_u64 与
  thr_tls_get 两 getter，setter 答 i32，整字回来不许符号扩展；
  参数 365 个 ptr141/u64 113/i32 35/u32 29/f64 22/i64 21/
  u16 4，u16 恰 pty 两处 cols/rows，新出口返回形状未登记即红）
- scripts/root_catalog_audit.py 顶层布局条目与盘上一致
- scripts/runtime_plumbing_contract_audit.py 运行时管线契约
- scripts/scripts_catalog_audit.py 每个 scripts 文件都在本索引里
- scripts/script_surface_audit.py 每个跟踪脚本的 shebang、
  执行位与语法（bash -n / python 编译）都对得上
- scripts/select_epoll_contract_audit.py select/epoll 契约
  （每调新建 epoll、ctl 状态取负入掩码、create 失败 -38
  哨兵抛 ENOSYS 不再静默超时、refused 全集就绪、EINTR）
- scripts/separate_knob_claim_audit.py 分离链接调参/二分开关
  声称与 compile.sh、splitter 一致
- scripts/separate_supply_audit.py SEPARATE-SUPPLY 契约与代码一致
- scripts/setup_toolchain_sh_surface_audit.py 工具链安装脚本面
  （Azure 临时源、trap、包清单、版本回显逐行钉死）
- scripts/shadow_knob_claim_audit.py 九个 shadow 帧开关
  声称与前端一致
- scripts/shell_source_surface_audit.py 跟踪 shell 源码面
  （.sh 恰七件、set 两档纪律、rm -rf 全引号、无 eval/curl）
- scripts/signature_shape_contract_audit.py 签名形状普查
  （150 条 extern 按参数类型列加返回折叠恰 69 种形状、45 种
  单例、105 条与他人同形，11 种大族覆盖 76 条；最大族
  f64 到 f64 恰 18 条一元数学、零参到 i64 恰 11 条纯读数、
  ptr/u64 到 i64 恰 8 条，宿主照形状族写通用封送、新形状
  即新义务未登记先红）
- scripts/signal_contract_audit.py 信号契约
  （signals/sigmask/itimer 三能力族、sigmask/itimer 可剥离
  答 -38、signals/alarm 出口永不剥离宿主必须供 import、
  install 后端先行、poll 升序入队 kind 3、分配每 1024 块
  轮询、alarm 一天上限拒答不缩短）
- scripts/sa_source_surface_audit.py 跟踪 SA 源码面
  （.sa 恰十二件、probe 脚手架、函数跨度警告线集）
- scripts/snapshot_expected_surface_audit.py 跟踪 snapshot
  .expected 发射面（恰两件、首行版本对 VERSION、extern/const/
  函数普查、DCE 子集与四分之一体积、函数跨度警告线）
- scripts/snapshot_extern_drift_audit.py snapshot extern 头
  与运行时模板漂移（快照多七个已删死声明、模板多 itimer
  一对默认剥离、交集 156 签名全同、DCE 27 为模板子集）
- scripts/socket_materialize_contract_audit.py socket 物化契约
  （组合出口无 raw bind/listen、bind 内已 listen、压缩状态
  net_fail 按上下文命名 errno、失败 fd=-1、connect/accept
  放 GIL；sunny serve 过 sqlite 后的下一关前端面）
- scripts/sockopt_nonblock_contract_audit.py sockopt/nonblock 契约
  （四出口声明永不剥离宿主必须全供、无一有能力门、handle
  是 fd+1000000、压缩 status 经 net_fail 命名 likely 92、
  选项号是 Linux 号原样过界宿主自己翻译、float 选项只写
  不读经 16 字节 timeval level 硬编码 1 读回答前端记的值、
  SO_LINGER 按名拒、占位 socket 的选项与 nonblock 前端
  记住物化时重放且 status 忽略、set_nonblocking 名为
  tcp_stream 实为通用 O_NONBLOCK 开关管道普通文件也走它
  任何非零 status 塌成 EBADF 9）
- scripts/spawn_census_surface_audit.py spawn 普查面
  （v1 分类优先级与 r1/handler 形状、_build 跳过、v2 去重键
  含 col 与全理由分布、R10 增量符号逐行钉死）
- scripts/split_units_surface_audit.py 分单元切割面
  （chunk 身份版本、object 守卫 section/heap 符号清单、
  后端身份四字段与 SA_ 环境集、jobs 上限与 stamp 尾逐行钉死）
- scripts/strerror_table_audit.py strerror 分表普查
  （运行时表 33 项与 Unix.error_message 附加表 36 项不重叠、
  并集恰覆盖 67 个命名 errno 加运行时独有 26/122、
  error_of_errno 与 errno_of_error 互逆、EWOULDBLOCK 只是
  11 的别名、未知 errno 两边同落 Unknown error n）
- scripts/terminal_contract_audit.py 终端契约
  （六出口声明永不剥离宿主必须全供、只有 restore 对有
  term_restore 能力门且默认开、isatty 只读 out flag 不读
  status 预置 0、raw 是 session 不是 termios 且成功必须
  答非零 session 否则永不 leave、winsize u16 row/col
  非零 status 塌成 0 即 None 不许编造 80x24、restore
  序列按长度传 status 全程被忽略无信号宿主答 0 是明示
  静默角）
- scripts/thread_contract_audit.py 线程契约
  （十出口无能力门宿主必须全供、create 失败答负 errno
  不许同步跑 thunk、栈 512MiB 默认 env 256..1048576KiB
  越界响亮死、worker 立即 detach 且状态不读、join 全运行时
  只用一次在 main bootstrap、exit 必须不返回、tls 一字
  0/1/描述符三义、cond_wait 只发 -1 且 broadcast 必须唤醒
  全部等待者、tick 10ms 预算 20000）
- scripts/threads_signals_ledger_claim_audit.py Threads/信号账本历史口径与门禁一致
- scripts/test_catalog_audit.py 每个 test 顶层件都在 README test 索引里
- scripts/tier_size_claim_audit.py 两档体积读数的年代与当前口径一致
- scripts/time_contract_audit.py 时间契约
  （四出口无能力门宿主必须全供、deadline 走墙钟不走
  instant、instant 只作 tick 节奏且必须单调、cpu 供
  Sys.time、sleep 状态被忽略、times 读 /proc 静默零、
  日历纯 OCaml 加 TZif 无出口）
- scripts/tracked_basename_surface_audit.py 跟踪 basename 重名面
  （重名组恰十五组四十二件/main.ml 一项目一件/stdlib 源码
  重名恰四件 examples 对应件）
- scripts/tracked_digit_surface_audit.py 跟踪数字面
  （数字路径下限/编号套件外恰十九件确集/目录段零数字/
  套件外 basename 不以数字开头）
- scripts/tracked_directory_surface_audit.py 跟踪目录面
  （直属目录恰三十九个/中间目录恰二/单文件目录恰三/
  深度至多三段/九项目各有入口）
- scripts/tracked_duplicate_surface_audit.py 跟踪内容重复面
  （唯一 blob 下限/重复组恰三件空 json spec/重复字节有界）
- scripts/tracked_extension_surface_audit.py 跟踪扩展名面
  （扩展名恰十七种/稀有扩展名确数与落点/cmi-cmo 与 sa-out
  配对/无扩展名、多点名、点文件确集）
- scripts/tracked_final_surface_audit.py 跟踪 stem 尾字符面
  （尾字符集确集/数字尾恰十九件/大写尾恰二十九件全 .md 与
  VERSION/无下划线连字符尾）
- scripts/tracked_hyphen_surface_audit.py 跟踪连字符面
  （连字符恰二十六件落点确集/目录段零连字符/.ml/.mli/.json
  零连字符/多连字符恰两件）
- scripts/tracked_initial_surface_audit.py 跟踪首字符面
  （数字首只落四编号套件且 NN_/NNN_ 形状/小写首恰 a 至 w、
  j 与 q 各恰一件/大写首全 .md 除 VERSION/点首恰两 .gitignore）
- scripts/tracked_executable_surface_audit.py 跟踪执行位面
  （执行位恰二十四件逐件对齐/.sh 全执行/非脚本零执行/
  shebang 与扩展名相符）
- scripts/tracked_line_surface_audit.py 跟踪行面（tab/尾随空白/
  超长行文件集恰为钉住的现集）
- scripts/tracked_length_surface_audit.py 跟踪路径长度面
  （五档长度带下限/超过四十五字符恰一件/至少四十字恰十九件/
  至多十字恰六件）
- scripts/tracked_depth_surface_audit.py 跟踪路径深度面
  （段数四档下限/四段恰三十四件确集/根文件恰六件/
  顶层九类下限）
- scripts/tracked_path_surface_audit.py 跟踪路径面（ASCII/无空格/
  无大小写冲突/模式集/无符号链接与子模块）
- scripts/tracked_portable_audit.py 跟踪可移植名面（Windows
  保留设备名零/目录与 basename 大小写变体零/字符集确集）
- scripts/tracked_size_surface_audit.py 跟踪体积/类型面（总量与
  超阈文件集/扩展名集/顶层集恰为钉住的现集）
- scripts/tracked_small_surface_audit.py 跟踪极小文件面
  （无空跟踪文件/<8B 恰三件 io spec 与 VERSION/<32B 恰十三件）
- scripts/tracked_uppercase_surface_audit.py 跟踪大写面
  （大写恰三十二件逐件对齐/.md 全大写/目录段全小写/
  docs 大写连字符/README 与 LICENSE 分布确集）
- scripts/tracked_text_surface_audit.py 跟踪文件文本面（CRLF/BOM/
  二进制/尾换行例外集恰为钉住的夹具）
- scripts/tracked_token_surface_audit.py 跟踪 stem 词数面
  （一至四词下限/五词恰六件/六词恰两件/词数上限六）
- scripts/tracked_stem_surface_audit.py 跟踪 stem 长度面
  （唯一 stem 与长度带下限/单字符恰 direct_calls a 与 b/
  至多两字符恰八件/至少三十字符恰十五件 scripts 审计）
- scripts/tracked_underscore_surface_audit.py 跟踪下划线面
  （下划线路径/basename 下限/目录段恰七个 test 子目录/
  scripts 唯一无下划线例外/双下划线与首尾零）
- scripts/txt_surface_audit.py 跟踪 .txt 面（恰三件：utf8 输入与
  json spec 逐字对齐、reload golden 案例/裁决/终止、last-run
  ok 数与尾行自洽）
- scripts/unicode_surface_audit.py 不可见字符面
  （路径纯 ASCII 无空格、九种不可见码点零出现、控制字节
  只在二进制夹具加 reload golden、bin 与 stdlib 纯 ASCII）
- scripts/unix_ledger_claim_audit.py Unix 账本历史口径与门禁一致
- scripts/unsafe_surface_audit.py 不安全面（类型不安全转换
  恰三十一处落十件、bin 未检查访问恰 206 处、原始字段
  变异只在钉住的落点、warning 抑制属性恰六处落六件测试）
- scripts/url_surface_audit.py 外链面（scheme 只在恰十件、
  字面 host 恰十九个、明文链只在 vendored/上游/工具链镜像、
  异 scheme 零出现）
- scripts/version_pin_audit.py 版本与 pin 数字各处拼写一致
- scripts/version_stamp_surface_audit.py 版本戳面（note 段
  namesz/类型/alloc 标志、pin 正则与 heap 默认 256 逐行钉死）
- scripts/vendored_dir_claim_audit.py 目录定位覆盖开关
  声称与前端一致
- scripts/vendored_deps_audit.py vendored 依赖表覆盖源文件引用
- scripts/vendored_provenance_audit.py vendored 来源声称与盘上一致
- scripts/wasm_mem_v2_audit.py wasm GC profile v2 预留算术
- scripts/workflow_surface_audit.py 两个 workflow 的触发、权限、
  runner 与 timeout 面与声称一致

手工工具（人手跑，不在构建路径上）：

- scripts/setup-toolchain.sh 安装钉版工具链 OCaml 4.14.1 与
  dune 3.14.0
- scripts/github_release.py 经细粒度 token API 建 GitHub
  tag 加 release，拒绝移动已有 tag
- scripts/push_inc.py 经 Git Data API 推单个提交到 main，
  每步哈希核对
- scripts/spawn_census.py spawn 变换普查 v1：源码文本扫
  Unix.fork 调用点并分类
- scripts/spawn_census_typed.py spawn 普查 v2：读前端写的
  Typedtree 普查 JSON 出评审表

### test/ 索引

门禁入口与差分语料（run_tests.sh 全跑，对原版 4.14.1 逐字节
对拍；哪件在门禁、哪件手工由 gate_coverage_audit 钉住）：

- test/run_tests.sh 差分门禁入口：语料加全部专项脚本
- test/corpus/ 语言核心语料（编号 .ml，stdout 逐字节对拍）
- test/neg/ 负例语料（应当响亮失败的形状）
- test/uncaught/ 未捕获异常语料（退出码与报错形状）
- test/io/ IO/Sys 语料（.ml 加 .json 输入规格）
- test/run_io.py IO/Sys 差分 harness（文件系统副作用一起判）
- test/unix/ Unix 语料（fd、pipe、select、进程等）
- test/run_unix.py Unix 差分 harness（unix.cma 参考构建）
- test/threads/ Threads 语料（create/join、mutex、condition）
- test/threads_smoke/ Threads 冒烟程序（threads/run.py 引用）
- test/signals/ 信号、termios 与 pty 语料加 shim
- test/gc/ GC 压力语料（分配远超堆大小）
- test/run_gc.py GC 差分 harness（对原版 4.14.1）
- test/gc_pressure/ GC 高压语料（毒化死空间形状）
- test/gc_pressure.py GC 高压 harness（远超真实频率回收）
- test/marshal/ Marshal 互操作程序
- test/marshal_interop.py Marshal 与原版双向互操作对拍
- test/printexc_notty/ Printexc 与 notty 语料加 runner
- test/cli/ AI 风格小工具语料（wc、日志过滤、CSV 汇总等）
- test/cli_harness.py cli 语料真跑对拍 harness
- test/projects/ 多文件工程语料（diamond、functors、labels 等）
- test/snapshot/ 发射快照（prog.ml 与 .sa 期望逐字钉住）

专项门禁脚本（run_tests.sh 逐个点名）：

- test/aes_gcm.py 主线前端的 AES-GCM 原语对拍
- test/bundle_overlap.py bundle 任务重叠时字节不动
- test/chunk_identity.py chunk 身份由 kept digest 组成、查说谎
- test/cmi_repro.py forkserver .cmi 缓存字节可复现
- test/comdat_guard.py ELF COMDAT/函数节守卫约束
- test/compile_perf.py 编译时间切刀的缓存说谎面（不断言速度）
- test/content_digest.py 快速内容摘要的身份说谎面
- test/dce.py 死代码消除在可能删错处对拍
- test/dce_cache.py 增量 DCE 与 split index 的说谎面
- test/dce_modes.py DCE 三档：full 默认、std、no
- test/dep_order.py ocamldep 链接顺序对原版 -sort
- test/fn_size.py 单函数行数门（sci 2000 警告、5000 拒绝）
- test/gc_gate.py 运行时根纪律机械检查
- test/gc_policy.py 增量回收器的数值契约探针
- test/prefix_scope.py .cmi 作用域：一构建一目录
- test/printf_matrix.py Printf 格式矩阵逐字节对拍
- test/readable_names.py 可读名字开关：默认短拼写、按需长拼写
- test/reload_pass.py reload pass 单独对 golden 输出
- test/scale.py 大程序才有的规模形状（数据表等）
- test/scanf_matrix.py Scanf 矩阵逐字节对拍
- test/seplink.py 分单元链接的边界不可见性
- test/shape_dce.py 形状门控的 DCE 复用：字面改命中、形状改未命中
- test/shape_projection.py 形状投影审计（叶字面测试够不到的改动）
- test/spawn_disabled.py spawn 变换禁用态的两半边
- test/stdlib_sweep.py vendored 标准库函数级差分扫掠
- test/unit_cache.py 单元缓存的说谎面（不断言速度）

手工探针与数据（不在门禁里，理由见 gate_coverage_audit）：

- test/cyclic_probes/ 循环值探针（先看原版行为，未进门禁）
- test/dce_scale.py DCE 规模读数脚本（合成大程序，手工跑）
- test/unix_probes/ Unix 后端探针（手工以 nobody 跑）
- test/reload_pass.golden.txt reload_pass.py 的 golden 期望
- test/last-run.txt 0.1.2 时代门禁历史账（174 项、corpus 87 件；现 corpus 122 件，不是最新门禁证据）
