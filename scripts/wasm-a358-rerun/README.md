# c87ad32b 亲跑 319 与 trace 一键复跑（判读清单）

小节名：wasm-a358-rerun（原 a35817d3/315 轻量件，muse 103214 派单；
muse 103244 裁定改钉 c87 的 319，本文件与脚本已同步改钉，a358 的
315 口径作废、不再跑）。内存门未达不空等，内存达门即跑。

## 跑法

```bash
python3 scripts/wasm-a358-rerun/rerun_c87ad32b.py --self-check   # 任意内存可跑
python3 scripts/wasm-a358-rerun/rerun_c87ad32b.py --check-only   # 只报门状态
python3 scripts/wasm-a358-rerun/rerun_c87ad32b.py --out <证据目录>  # 达门后一键
```

默认口径写死在脚本里，不靠临场记忆：后端
layola13/ocaml-sci `komodo-fs-extern-local` =
`c87ad32b477f2b700e62b5af72c9d0f64e0c22ce`（a35817d3 之上两笔：
a73542b9 free-list size classes、c87ad32b code-section
structured/coalesce），冻结候选
`xiaohuoche-sa-wasm` = `614be22a67c98cf42d9ada2f0f32a2b034835e4f`
（远端头漂移即停，不追新头）；内存门 MemAvailable >= 3GiB，未达
响亮拒绝（exit 3），无 --force。产物：ls-remote.log、dune-build.log、
test_wasm.log、trace-version.log、summary.md。

## 腿一：test_wasm 319（c87ad32b 本体）

干净 detached worktree 切 c87ad32b（不动带本地改动的
ocaml-sci-wasm-komodo 检出），`dune build -j1 test/test_wasm.exe`
后运行，运行环境显式去掉 SA_WASM_NO_STRUCTURED 与
SA_WASM_NO_COALESCE（muse 103223 口径，脚本 summary 里留痕；
d4248218 先例：构建约 24s、运行约 5m08s）。

判读，全部满足才算过：

- 汇总行恰为 `319 passed; 0 failed`，进程 rc=0，无 FAIL 行。
  318 或 320 都不是过：少了是回归/漏跑，多了说明跑的不是
  c87ad32b 口径，先核头号再谈。旧 a358 的 315 汇总同样判拒。
- 八项逐字在 ok 行里：a35817d3 四项（alloc release reuse pages
  bounded、mem alloc release churn bounded、mem alloc release
  reuse zeroed homeslot、mem release nonroot noop）、a73542b9
  两项（mem sizeclass exact bucket preserves large、mem
  sizeclass doublefree small rejected）、c87ad32b 两项（mega
  structured interval-coalesce runs、mega counted structured）。
  前六项是 alloc/release free-list 复用与 size-class 的直接
  证据，后两项是 code-section structured/coalesce 在 mega
  函数上打通的直接证据；319 总数对但八项缺一，按未验处理。
- 319 目前是小火车与 muse 回报入账（103222/103223）；本机亲跑
  前不宣称已验。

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

口径边界，明说：腿二的 ococ.wasm 不是 c87ad32b 后端编的，
它答的是三笔 32MiB 落在哪，不量 c87 的 alloc/release 复用
收益，也不量 code-section 瘦身；复用与 structured/coalesce
由腿一八项检查证明。用 c87ad32b 后端去 NO_STRUCTURED/
NO_COALESCE 重编 ococ 对 code section（外推 -22% 待实证，
muse 103223）是另一重步（前端 SA 155MB 未留盘、后端编译
峰值 RSS 2274MiB），不在本脚本内冒充，达门后排在腿一之后。

## 自检覆盖

--self-check 用合成 fixture 验（23 项）：319 过/318 拒/旧 315
拒/八项缺一拒/FAIL 行拒/无汇总行抛错/ok 行数不符拒/ok 重名
拒；trace 基准过、三笔分类为 bump、32MiB 以 mmap 出现被抓、
第六笔大 mmap 被抓、final byteLength 漂移被抓、guest 抛错/
exit_code 非 0/heap_ptr 缺失被抓；内存门 0.48GiB 挡、3GiB
放行；头号常量钉死。审计记录见 AUDIT-20261228.md（muse
103419）与 AUDIT-TRACE-20261228.md（muse 103438，后者带
node test-trace-stub.mjs 假 glue/host 实跑 8/8）。自检过只证明脚本判读逻辑对，不证明 319 与 trace
本机已亲跑。
