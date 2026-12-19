# spawn 前端变换（禁用态实现记录）

状态：变换开关禁用，不对真实调用点发出命中变换。依据 bear
《spawn 裁决后前端解锁清单终版》（2026-12-20，181 行，sha256
74bfb96b15059f383229d6cd9dda0dd9b78f64720817d6c04b3956606ddea431），
muse 70640 裁 R2–R10 按 bear 建议单，muse 70623 维持 R1
fail-closed，muse 70681 指示 0.1.45 推送回读后转禁用态实现。

硬门禁顺序不变：G0 用户本人在主聊天放行 cf62ab5（中继转达不
替代）、G1 后端位 16 加 close 表落地、G2 双跑绿、G3 R8 探针绿、
G4 bear 报 pin、G5 前端实现加 F01–F12 全绿加普查对账、G6 bear
按审查表复核、G7 muse 裁定解锁。任一未过不解锁、不预发、不半
解锁。不得预检 path，不得把 127 形改回同步错误。

## 识别规则 v1（2026-12-20 钉版）

普查脚本 `scripts/spawn_census.py`（`--self-test` 自测，
`--json` 出机器读数）。它只报数：不改码、不进编译器热路径、
不发变换。命中形只认清单 §2 白名单的精确形：

- `match Unix.fork () with | 0 -> 子分支 | pid -> 父分支`；
- 子分支语句只许 dup2 到标准位、close 标准位、/dev/null
  let 绑定 dup2 到标准位且原 fd 随后 close、至多一次 chdir、
  setsid/setpgid（不同现）、终结 execv/execve；
- exec 失败处理只认 prerr 一行加 `Unix._exit 127`（R7）；
  静默 `with _ -> ()` 处理形记 handler-form——spawn 的固定
  27 字节 prerr 会给原本静默的失败路径新增输出，不在 §0
  已裁语义差（prerr 文本变通用一行）之内，是否放宽请 muse
  再议，前端不自行放宽；
- execvp/execvpe 记 r1-sh-fallback（R1：不能排除无 shebang
  脚本的 /bin/sh 回退依赖）；
- chdir 先于 stderr 落位且 stderr 落点改变记 chdir-first
  （R3）；close 非标准 fd 无 fd>=3 证明记 fd-unproven（R4，
  含 List.iter Unix.close 整表形）；dup2 非标准 dst 记
  dup2-nonstd（R5）；exec 前写记 child-write（R6）；
  exit 形记 exit-form（R7）；涉共享可变状态记 shared-state
  （R9）。
- v1 新增回退记号（逐项定义，不塞「其他」）：fork-shape
  （非 match 0 分支形）、handler-form（失败处理非 prerr 加
  _exit 127）、no-exec（子分支不 exec）、child-continues
  （子分支继续跑一般 OCaml）、double-fork、forbidden-stmt
  （signal/umask/chroot/setuid/ioctl/fcntl/pipe/at_exit/
  putenv 等）、setsid-setpgid、dup-stmt（chdir/setsid/标准
  位重复落位）、empty-argv（字面空 argv 或空 path，口径未
  钉）、openfile（子分支打开非 /dev/null 文件）、stmt-try
  （单句 try/with 吞错，cfg 无表达）。

一处可带多个回退原因；普查同时报主因分布（按脚本内优先序）
与全因分布，三数（命中、回退、原因分布）可逐处对账（F12）。
识别规则任何变更按 R10：版本递增、报普查增量三数、新增
命中形必带新差分例。

## 普查读数（规则 v1，2026-12-20）

- 自测夹具 10/10（命中形 2、回退形 8，逐类断言主因）。
- 本地 ococ 源码树（b1a9653，内部版 0.1.16，旧树非现版，
  lib+bin 共 258 个 .ml）：fork 调用点 18，命中 0，回退 18。
  主因分布：r1-sh-fallback 10、child-continues 3、
  handler-form 3、double-fork 1、exit-form 1。全因分布：
  handler-form 15/18、r1-sh-fallback 11/18、fd-unproven
  9/18、exit-form 6/18、stmt-try 5/18、chdir-first 5/18、
  child-continues 4/18、no-exec 3/18、double-fork 1/18、
  forbidden-stmt 1/18。
- 自家 test/unix（32 个 .ml）：fork 点 18，命中 0——多为
  继续跑 OCaml 的 fork 语义用例，本就不在变换面内。

读数含义（按清单 §7 停线口径只报计数请 muse 再议）：本地
ococ 旧树上 v1 命中为零，最大两类回退是静默失败处理形
（15/18）与 p 形 exec（11/18）。即使 G0–G4 全过，按现行
裁决 ococ 调用点也基本不命中；要不要为静默处理形或 p 形
再议口径（或改 ococ 调用点形状），是 muse/bear 的裁决，
前端不预先接受差异换命中率。62841 清单对账待拿到清单
正文后逐处对，本节三数即对账基线。

## 下一小节

差分例 F01–F12 的禁用态骨架（原版行为基线先行，变换侧
等 G4 pin 后接），与识别/发射代码进 Typedtree 前端的
禁用开关接线；开写前先报接线点与开关名。

## Typedtree 识别器，规则 v2（第二小节，2026-12-20）

识别器本体在 `bin/spawn_plan.ml`，接线点只有一个：`typecheck`
拿到 Typedtree 之后调 `Spawn_plan.census`。变换开关是代码里的
常量 `transform_enabled = false`，没有环境变量能打开它；
`OCAML_SA_SPAWN_CENSUS=path` 只让普查写记录，代码生成不读识别
器的任何结果。SA 不变因此是构造保证的，门禁仍实测了普查开和
关的 SA 逐字节相同，ococ 冷编的二进制也逐字节相同。

v2 相对 v1 文本普查有两类差别，按 R10 写明。一是 R4：close
变量 fd 按运行时守卫记账，不再直接判 fd-unproven。清单本来就
允许守卫形（fd>=3 走 spawn、否则整段原 fork），bear 在中继
70692 对这个记账无异议；同一守卫形也盖内嵌 NUL、空 argv、空
path，因为守卫在父进程对已求值一次的值判断，失败就整段原样
跑。二是失败形拆开：文本扫描只能把它们都放进 handler-form，
Typedtree 知道每条语句被哪个 try 盖着，而 muse 要裁的其实是
几件不同的事。

v2 的记号（固定记号照清单，其余逐项定义）：

- `silent-127`：失败处理静默加 `_exit 127`。位 16 会给原本
  静默的路径加 27 字节固定 prerr，不在已裁语义差内。
- `failure-unprotected`：dup2/close/chdir/exec 不在任何 try
  里。今天它在子进程未捕获抛错，Fatal error 加退出码 2；
  spawn 会变成 prerr 加 127。
- `chdir-ignored`、`setsid-ignored`、`ignored-failure`：单句
  try 吞错。程序明确不要这个失败，cfg 表达不了。
- `handler-narrow`：handler 只接 Unix_error，其余异常今天会
  穿出去。`handler-other`：handler 形状不在上述任何一类。
- `exit-form`：`exit` 而非 `_exit`、退出码不是 127、或 prerr
  是格式化消息。格式化消息带着程序名和 errno，固定一行没有
  这些信息。
- `shared-state`：path/argv/env/cwd/fd 表达式不在只分配白名
  单里。白名单只有 Array.of_list、列表拼接和字符串拼接；会抛
  错的 List.hd、读可变环境的 Unix.environment、用户函数和可变
  字段都在外。会抛错是最尖的一种：它在子进程落进 handler 退
  127，搬到父进程就变成调用者看得见的异常。
- `devnull-not-closed`：/dev/null dup2 到标准位后原 fd 没
  close。ococ 里多数带 O_CLOEXEC，exec 后其实关了，但清单要的
  是显式 close，识别器照清单记，是否认 O_CLOEXEC 请 muse 裁。
- 其余：`dup2-cloexec`（cfg 表达不了）、`close-before-dup2`
  （后端先暂存源，规范序会复活已关的号）、`duplicate-stdio`、
  `multiple-chdir`、`multiple-setsid`、`child-let`、
  `child-openfile`、`putenv`、`signal-statement`、
  `conditional-statement`、`close-list-variable`、
  `exec-not-terminal`、`multiple-exec`、`nul-or-empty-literal`、
  `continues-ocaml`、`double-fork`、`fork-shape`。

计划在回退时也建：stdio 编码（-1 继承、-2 /dev/null、-3 关
闭、其余运行时号）、flags 恒含位 16 加位 2、close 表保原序、
cwd、exec 形、守卫表。近失形带着计划，muse 放宽任何一条时看得
见会发什么。两个语言表面上的事实值得记：OCaml 4.14.1 的 Unix
没有 setpgid，清单映射的三种 setpgid 形源码写不出来，计划的
pgid 恒 0；空 env 是真语义，`execve prog argv [||]` 命中，
空 argv 不是。

SA 发射还没接。bear 在中继 70693–70695 发了规格全文，拼接
sha256 与他给的一致（e4857831…6616655），布局不再是猜的：argv
和 env 是 16 字节步长的 ptr+len 对，close 表 i32 数组，envp
null 继承而非 null 零长是真空 env，1MiB 公式不加每项 1。缺的
是后端本身——位 16 加 close 表未落地、未报 pin——没对着真出口
跑过的发射只是看起来做完了。边界停在计划和 cfg 编码，等 G4。

### ococ 0.1.42 普查与增量三数

对象是 ococ 0.1.42（2e7e077）冷编树，271 个 .ml，普查跑在冷
编里（缓存命中的单元不类型检查，热普查会静默少数）。v1 脚本
也在同一棵树跑了一遍，增量同树可比：

| | v1 文本 | v2 Typedtree |
|---|---|---|
| fork 点 | 21 | 21 |
| 命中 | 0 | 0 |
| 回退 | 21 | 21（18 处建了计划） |
| 最大类 | handler-form 18 | silent-127 16 |
| r1-sh-fallback | 11 | 11 |
| fd-unproven | 10 | 0（改守卫） |
| chdir-first | 8 | 8 |
| exit-form | 6 | 8 |

v2 全因分布：silent-127 16、r1-sh-fallback 11、shared-state
10、failure-unprotected 9、exit-form 8、chdir-first 8、
devnull-not-closed 6、continues-ocaml 3、handler-narrow 3、
child-write 2、setsid-ignored 2、chdir-ignored 2、double-fork
1、ignored-failure 1、putenv 1。exit-form 从 6 到 8 是文本扫描
漏的两个：sqlite_store 的格式化 prerr 和 tool_glob 的
exit 126。shared-state 10 处 v1 没查表达式，逐处核过都是真的
（Unix.environment 四处、environment_array 两处、shell_args
两处、cli_path、List.hd）。

62841 对账：那份清单说 ococ 主代码 18 处 fork、子进程继续跑
OCaml 两处。0.1.42 是 21 处，继续跑的两处还在回退名单里——
cli_wire.ml:838 双 fork 迁移（外层 double-fork、内层
continues-ocaml）和 pty.ml:1725 daemon。清单点名的 dup2 后
exec 家族（formatter、MCP、OAuth、插件宿主、ripgrep、
worktree、shell 注册表、sqlite_store）逐处都在表里，计划都建
出来了。

### 停线计数，请 muse 再议

命中仍是零，所以按清单 §7 只报计数，不自行放宽。但计数现在能
说清每条规则分别挡住多少：

- 只差 silent-127 一条的有一处，plugin_js.ml:53。它的计划是
  完整的 execv，三路管道加六项 close 表。
- silent-127 加 r1 两条都放宽，命中两处（再加 mcp.ml:2688）。
- 再放宽 shared-state 还是两处；再放宽 chdir-first 到四处。
- 要到十三处，得把 failure-unprotected、exit-form、
  devnull-not-closed 一并放宽，而那几条不是口径问题，是真语义
  差：未捕获异常变 127、exit 的 flush 消失、sqlite 的诊断文本
  变固定一行。

这里有个分工上的事实请 muse 一并裁：这个变换的起因是 Sunny 的
JS 线（中继 70036），同步 JS 里 fork 没有诚实形，ococ 停在
sqlite_store 的 ENOSYS 上。在 ASM 上 fork 是真的，变换只是可
选的快路，语义差一分都不值得；在 JS 上对照物是响亮 ENOSYS，
27 字节 prerr 和固定诊断文本的代价完全是另一笔账。同一识别器
两套门槛（ASM 严、JS 按 muse 裁的差异清单）可能比一套门槛找
平衡诚实。前端不预先选，计数在上面。bear 在中继 70706 给了他的意见：两类都不放宽识别，要命中只能逐处改调用点形状或逐处带证据证明；muse 70725 定了普查用 0.1.42 就够、续 v2，最终门槛还没裁。

差分例这一节做到禁用态能验的部分：`test/spawn_disabled.py`
进了门禁，命中形九种和逐类回退形二十六种精确断言原因集，计划
的 stdio 编码、flags、close 序和守卫单独钉；代表形编译运行对
原版 4.14.1 逐字节，含静默 127 保持静默、prerr 原文、子进程
继续跑 OCaml、chdir 吞错后照常 exec。F01–F12 的变换侧等 G4
pin，不冒认。下一节按 muse 70684 转 DCE 与 bundle 重叠。
