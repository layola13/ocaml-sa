# a35817d3 亲跑 315 与 trace 一键复跑（判读清单）

小节名：wasm-a358-rerun。派单 muse 103214（2026-12-28）：内存门未达
不空等，先写轻量件入仓带自检，内存达门即跑，推后报号。

## 跑法

```bash
python3 scripts/wasm-a358-rerun/rerun_a35817d3.py --self-check   # 任意内存可跑
python3 scripts/wasm-a358-rerun/rerun_a35817d3.py --check-only   # 只报门状态
python3 scripts/wasm-a358-rerun/rerun_a35817d3.py --out <证据目录>  # 达门后一键
```

默认口径写死在脚本里，不靠临场记忆：后端
layola13/ocaml-sci `komodo-fs-extern-local` =
`a35817d3ed98293e6ff23f6c117ff217b4f73191`，冻结候选
`xiaohuoche-sa-wasm` = `614be22a67c98cf42d9ada2f0f32a2b034835e4f`
（远端头漂移即停，不追新头）；内存门 MemAvailable >= 3GiB，未达
响亮拒绝（exit 3），无 --force。产物：ls-remote.log、dune-build.log、
test_wasm.log、trace-version.log、summary.md。

## 腿一：test_wasm 315（a35817d3 本体）

干净 detached worktree 切 a35817d3（不动带本地改动的
ocaml-sci-wasm-komodo 检出），`dune build -j1 test/test_wasm.exe`
后运行（d4248218 先例：构建约 24s、运行约 5m08s）。

判读，全部满足才算过：

- 汇总行恰为 `315 passed; 0 failed`，进程 rc=0，无 FAIL 行。
  314 或 316 都不是过：少了是回归/漏跑，多了说明跑的不是
  a35817d3 口径，先核头号再谈。
- a35817d3 新增四项逐字在 ok 行里：alloc release reuse pages
  bounded、mem alloc release churn bounded、mem alloc release
  reuse zeroed homeslot、mem release nonroot noop。这四项是
  alloc/release free-list 复用的直接证据；315 总数对但四项缺，
  按未验处理。
- 315/315 目前是小火车与 muse 回报入账；本机亲跑前不宣称已验。

## 腿二：ococ.wasm --version alloc/reserve trace（三笔 32MiB）

现有 ococ.wasm（后端 614be22a + 本地一字补丁、前端
feat/wasm-v1-20261228 7b3f940、115,584,545B）经
trace-version.mjs 跑 --version，env 钉 v1 口径
GC_MAX_KB=65536、GC_HEAP_KB=8192。host.mjs 的 [cnt] 只打前 5 次，
trace runner 另包一层：每次 host mmap/mprotect（addr/len/prot/
结果/前后 byteLength/heap_ptr）与每次 linear memory grow 全打，
末行 [trace-summary] JSON 给脚本分类。

判读基准（证据 wasm-runtime-mem-20261228 修正版构成表）：

- 实例化 byteLength 2.875MiB（3,014,656B），--version 后
  204.6875MiB（214,630,400B）。同口径复跑必须逐字节对上，
  对不上先查 env/host/glue 口径，不直接改基准。
- 前五次 mmap lens 依次 1313192、4096、67108864、1052672、
  2097152，合计 71,575,976B（68.260MiB）。这五笔是 host mmap
  全部大头；出现第六笔大 mmap 即口径变化，响亮报。
- 三笔 32MiB 级前端预留（cap 64MiB 下 major marker stack
  33,558,528B、major ephemeron list 33,558,528B、main stack
  33,554,432B）预期不以 host mmap 出现，而是 in-wasm
  bump/reserve（构成表 non-mmap bump 133.5MiB 的主体）。
  任一笔以 mmap len 出现，68.3/133.5 拆分作废、重做构成表。
- grow 日志看 byteLength 是在 gc_init 阶段一把涨到位还是
  --version 业务期继续涨：v1 口径 post-init 只涨约 4.324MiB
  （含 thread descriptor + per-thread shadow 约 2.03MiB），
  业务期大涨即 churn/reserve 重复申请的证据。
- guest 输出含 opencode v2.6.6 且 exit 0，否则 trace 读数
  不作数（先修跑通，再谈内存）。

口径边界，明说：腿二的 ococ.wasm 不是 a35817d3 后端编的，
它答的是三笔 32MiB 落在哪，不量 a35817d3 的 alloc/release
复用收益；复用收益由腿一四项 churn 检查证明。用 a35817d3
后端重编 ococ.wasm 是另一重步（前端 SA 155MB 未留盘、后端
编译峰值 RSS 2274MiB），不在本脚本内冒充。

## 自检覆盖

--self-check 用合成 fixture 验：315 过/314 拒/四项缺一拒/
FAIL 行拒/无汇总行抛错；trace 基准过、三笔分类为 bump、
32MiB 以 mmap 出现被抓、final byteLength 漂移被抓；内存门
0.48GiB 挡、3GiB 放行；头号常量钉死。自检过只证明脚本判读
逻辑对，不证明 315 与 trace 本机已亲跑。
