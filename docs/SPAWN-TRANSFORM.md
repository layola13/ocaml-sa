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
