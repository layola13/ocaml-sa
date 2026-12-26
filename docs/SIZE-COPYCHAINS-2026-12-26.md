# 错位复制链残池普查 2026-12-26（v0.1.85 二进制）

对象: `release-v0.1.85-2026-12-26/pkg-bin85/ococ` 35,892,960B
（前端 main ca4cda0，fieldcopy 已合）。census.py 流式 objdump
普查（不存反汇编），链定义同 fieldcopy 普查：连续 mov
load/store 对、同 src/dst/tmp、soff 步进 8、delta=doff-soff
恒定。census-v85.txt 全量输出，单跑约 40s。

## 结论先行：回执估算被推翻

回执 97425 按 v0.1.83 残池口径估 delta=+-8 各约 0.81MB、
合计毛池约 1.62MB。v85 实测：delta=+-8 链 >=8 字只剩
131 段 / 38,627B 毛池，扣每站 16-24B call 设置净约
35-37KB。原因：fieldcopy 的 alloc_record_copy 整块复制
把 record update 的所有分段链一并消掉，不只 delta=0 段；
v83 残池数字在 fieldcopy 落地后已失效。错位复制单独
开刀不划算，如实纠正，不拿旧口径冒充收益。

## 残余复制链全池（全 delta）

- 链 >=4 字: 4,148 段 / 600,024B，净模型 @24B/站 500,472B
- 链 >=6 字: 2,368 段 / 527,726B，净 @24B/站 470,894B
- 链 >=8 字: 1,574 段 / 479,394B，净 @24B/站 441,618B
- 链 >=16 字: 663 段 / 381,789B，净 @24B/站 365,877B

load/store 对总量 608,621 对 / 5,586,621B，绝大多数是
孤立对（mirror/reload/spill），不在链池内。

## delta 分账（链 >=8 字）

- delta=-24: 349 段 / 86,706B，最大单池。soff0=24、
  doff0=0 占 257/349 段，src 多为 r13/r14/r15、dst rbx。
  形状是把闭包捕获区（field 3 起，偏移 24）连续复制到
  普通块 field 0 起。
- delta=+24: 182 段 / 42,470B，soff0=0、doff0=24 占
  40 段，src rbx、dst rax 为主。普通块字段复制进闭包
  捕获区。
- delta=-32: 146 段 / 38,422B，soff0=40、doff0=8 占
  60 段。
- delta=-40: 71 段 / 24,978B；delta=+16: 80 段 /
  19,526B；delta=+8: 71 段 / 19,431B；delta=-8:
  60 段 / 19,196B；delta=0: 55 段 / 12,458B。

即残链不是单一生成点：闭包捕获区与普通块之间互拷的
多种偏移都在。前端 alloc_block 是共同出口（字段逐个
store），capture/字段 load 在其前连续发出。要兑现约
0.44MB 净模型，需要 alloc 侧识别「字段寄存器是同一
基址连续 load」并改走 copy_words(dst+doff, src+soff, n)
（基址预偏后复用现有入口），且证明这些 load 单用、
中间无收集点。来源归因（emit_closure 捕获、record/
tuple 构造、module 块各占多少）未分清前不盲改。

## 下一刀排序（前端可独立做，不等 BEAR）

1. bool gen_cond（前端条件上下文生成）：三池普查已定账
   约 0.25MB（tag-untag 216,730B + 尾巴 copy/spill 约
   37KB），生成点明确（if/while/assert/guard 消费比较
   结果），风险在短路顺序、handler 上下文、浮点 NaN
   runtime_cmp 语义。先行。
2. 残余复制链 alloc 侧 outline：净模型约 0.44MB（>=8 字
   口径），先做来源归因再定改法，与 gen_cond 不重叠。
3. tag lea 形：剩余 tag 站 33,684 处每站省 2B 约 67KB，
   须 flags 死证明，可与 gen_cond 同批评估、不重复计数。

exn cmp-mem（约 1.08MB）与 tick dec-mem（约 0.41-0.55MB）
是 BEAR 后端融合池，不在本线等待之列，整栈 A/B 定账。
