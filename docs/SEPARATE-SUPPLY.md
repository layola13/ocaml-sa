# separate 供料契约（给非 asm 后端，ruili emit_c 首用）

2026-12-28，muse 在中继 103538 裁定 ruili 走「流式 + separate」，komodo 配合供料。
本文把前端现成的 separate 形状写成可直接对接的契约：chunk 怎么拿、chunk 文件
长什么样、清单字段是什么意思、index 格式有哪几版。所有数字与字段名都对
`compile.sh`、`scripts/split_units.py`、`bin/dce.ml` 现读核实，并由
`scripts/separate_supply_audit.py` 钉住，代码改了文档没跟上审计会红。
separate 的设计理由与历史读数在 `docs/SEPLINK.md`，本文只讲对接面。

背景读数（ruili 103531）：ococ 194 整 SA 161,854,581B / 5,447,746 行，
emit_c 默认 64MiB cap 在整文件读入处先触发，抬 cap 探针 600s 未完、
RSS 约 4.2GB 无产物。separate 把这件事变成逐 chunk 喂：单 chunk 有行数与
函数数双预算（见下），远在 64MiB cap 之下，emit_c 只需流式读入单个 chunk、
逐片出 TU，不再全量驻留整 SA。

## 一、怎么拿到 chunk

三条现成路径，chunk 与清单同形：

1. **纯供料 `--chunks-only`**（推荐，2026-12-28 落地）：
   `./compile.sh --chunks-only --project DIR -o prog`（单文件
   `./compile.sh --chunks-only prog.ml -o prog` 同理）只切 chunk，
   不跑 asm 后端、不链接，产物在 `prog.chunks/` 下：每个 chunk 一份
   `<chunk名>.sa`，外加 `manifest.json` 清单，命令回显 `prog.chunks`
   一行。工程形状走流式 partition 直切，不写整 `.sa`，也不查热
   cutoff（那回答的是「二进制是否最新」，供料要的是 chunk 目录
   真被写出来）；单文件形状整 `.sa` 留在 `prog.sa` 旁。模式 flag
   是 last-wins：`--chunks-only --separate` 回到链接构建，
   `--separate --chunks-only` 是供料。直接跑 splitter 同理：
   `python3 scripts/split_units.py PROG.sa --chunks-only --out PROG`
   （流式输入把 `PROG.sa` 换成 `-`；`--dir DIR` 指定目录，缺省
   `<out>.chunks`，与链接构建的 `<out>.units` 分开，供料不改写
   链接构建的 chunk 文件与清单）。`--chunks-only` 不需要
   `--backend`（消费方机器上可以没有 asm 后端）；带上 `--backend`
   时链接构建的 chunk stamp 可命中、未变的 chunk 文件不重写，
   不带则每份 chunk 文件都重写。供料不写 build stamp、不写 chunk
   stamp（stamp 是「此 digest 已有 object」的链接构建声明），
   上一份清单里有、这一份没有的 chunk `.sa` 会被清掉，glob 目录
   的消费方不会吃到程序已没有的单元。`--backend-cache-dir` 与
   `--chunks-only` 同给响亮报错（没有后端在跑）。
2. **separate 构建的 units 目录**（顺带要 asm 二进制时）：
   `./compile.sh --separate --project DIR -o prog` 后，chunk 在
   `prog.units/` 下，清单同形；这条路顺带跑 asm 后端并链接出
   `prog`。单文件形状 `./compile.sh --separate prog.ml -o prog`
   同理。环境开关 `OCAML_SA_SEPARATE=1` 等价于 `--separate`
   （`=0` 为关）。
3. **保留整 SA + index**（要自己切时）：`OCAML_SA_KEEP_SA=1` 时
   separate 不走流式，整 `.sa` 与同名 `.sa.idx` 留在二进制旁；
   或直接跑
   `python3 scripts/split_units.py PROG.sa --backend PATH --out PROG`
   完成链接构建（`--dir DIR` 指定 units 目录，缺省 `<out>.units`；
   不带 `--chunks-only` 时 `--backend` 必填，缺了响亮报错）。

预算：chunk 同时受行数与函数数约束，缺省 `OCAML_SA_UNIT_LINES=60000`、
`OCAML_SA_UNIT_FUNCS=800`（splitter 的 `--budget-lines` / `--budget-funcs`
同义）。emit_c 若想更小的 TU，直接调小这两个数重切即可，划分规则不变；
反过来调大也行，但单 chunk 就可能再撞 64MiB cap，按 emit_c 自己的
驻留账定。`OCAML_SA_SEPARATE_STATS=1` 打印 chunk 数、最大 chunk 行数等汇总。

## 二、chunk 文件形状

每个 `<chunk名>.sa` 是自包含的 SA 文本，段序固定（splitter 的
`partition_chunk_pieces` / `chunk_pieces` 两条路同序）：

1. 一行注释：`// <chunk名>, split from the whole-program .sa after DCE by scripts/split_units.py`
2. preamble（整程序的前导注释段，每 chunk 一份）
3. extern 头：本 chunk 直接调用的运行时助手与声明过的 extern，签名抄定义行
4. foreign 声明：vtable 或 init 指向别 chunk 的函数，写成 `@export <签名>`
   （无冒号形；签名与定义那一行逐字相同，不会漂）
5. 空行，const 头（本 chunk 引用的常量；const 可在 chunk 间重复，地址不逃逸，
   重复不可观察，emit_c 可按 TU 内静态处理、跨 TU 不必去重）
6. 函数体：每函数前一空行，函数文本与整 SA 里逐字相同

命名：chunk 名即单元名（如 `Json`）；大单元超预算切续块 `<单元>.part1`、
`<单元>.part2`……；手写运行时加 main 永远一份，名 `runtime`（清单里
`unit` 为 null、`runtime` 为 true）；无 init 可达的孤儿函数收进
`Ocaml_sa_shared`，共享函数留先到单元、另一边经 `@export` vtable 引用，
两件事都写进清单 `notes`，不静默吸收。

不变量（emit_c 可依赖）：

- 划分精确：全部 chunk 的函数合起来恰好是 DCE 留下的函数，splitter 写文件
  前核对，少一个多一个都停构建。
- 不重编号：全局槽偏移、异常标识在 chunk 里与整 SA 同义，跨 TU 不需要
  任何重定位表；槽号直接当共享缓冲区的偏移用。
- 生成函数从不按名字直调另一个生成函数：跨 chunk 引用只有 vtable 常量
  （经 `@export` 声明）、槽加载、运行时/extern 直调、main 调 init 块四种。
- `runtime` chunk 声明程序声明过的每一个 extern（asm 路径拿它生成
  `runtime-prelude.sa`）；emit_c 的运行时 TU 同理从它取 extern 全集，
  不要从各 chunk 的 extern 头并集反推。

## 三、manifest.json 清单字段

顶层：`source`（整 SA 文件名，流式时为 `<stream>`）、`items_from`
（`partition` / `index` / `text`，说明划分从哪来）、`chunks_only`
（布尔，这份清单是不是纯供料切的）、`budget_lines`、
`budget_funcs`、`jobs`、`linker`（供料时为 null）、`asm_mode`、
`runtime_prelude`、`notes`
（孤儿/共享等说明数组）、`chunks`、`split_s`、`ld_s`、`backend_batch`、
`total_s`。emit_c 需要的是 `budget_lines`、`budget_funcs`、`notes`、`chunks`，
其余是 asm 路径的账，可忽略。

`chunks` 每项：`name`、`unit`（续块归属单元，runtime 为 null）、`runtime`
（布尔）、`functions`（函数数）、`inits`（本 chunk 的 init 块名数组）、
`segments`（init segment 名数组）、`sa_lines`（chunk 的 SA 行数）、
`asm_lines`、`consts`（const 数）、`foreign`（`@export` 指向别 chunk 的
函数名数组，emit_c 据此出跨 TU 声明，不必再扫文本）、`backend_s`
（恒 null，批处理不摊墙钟）、`as_s`、`finish_s`、`cached`、`stubs_removed`。
后五项是 asm 路径的账，忽略。

示意（字段名真实，数值示意）：

    {"name": "Json.part1", "unit": "Json", "runtime": false,
     "functions": 800, "inits": [], "segments": [], "sa_lines": 59873,
     "asm_lines": 0, "consts": 1204, "foreign": ["ocaml_alloc"],
     "backend_s": null, "as_s": 0.0, "finish_s": 0.0,
     "cached": false, "stubs_removed": 0}

## 四、index 格式（自己切或流式对接时才需要）

- **文件 index**（`<prog>.sa.idx`，与整 SA 并排）：首行
  `ocaml-sa-split-index <版本> <sa字节数> <sa的md5>`，次行
  `preamble <preamble字节数>`，其后每 item 一行、空格分字段：
  kind（`f` 函数 / `c` const / `e` extern）、name、span 起、head span 起、
  head span 止、span 止、body 行数、vtable 目标（无为 `-`）、calls
  （逗号分，无为 `-`）、amps（同）、版本 2 起加 emitted 行数、版本 3 起
  函数加 kept digest（32 位十六进制，const/extern 为 `-`）。
  版本 1/2/3 都可读；index 与 SA 对不上（长度或 md5 不符）时 splitter
  响亮退回读文本，不静默错切。
- **流式**（前端 `--split-stream`，compile.sh separate 缺省路）：首行
  `ocaml-sa-split-stream <版本> <index字节数> <sa字节数>`，版本 2 再加
  `<piece清单字节数>`；其后依次是 index 字节、（版本 2 的 piece 清单与
  inline 字节）、SA 字节。版本 2 是 splice 形：未改的 segment 按路径加
  偏移引用、只内联改动片，piece 必须严丝合缝拼满整 SA。
- **partition index 版本 4**（流式专用，前端已切好 chunk）：首行
  `ocaml-sa-split-index 4 <sa字节数> - <budget_lines> <budget_funcs>`，
  其后二进制（小端 u32）：preamble 字节数、chunk 数、notes、名字 blob 与
  偏移表、chunk 目录；每 chunk 记录含 name/unit/runtime/sa_lines/const 数、
  16 字节 content digest、extern span 表、foreign 表（name id + head span）、
  const span 表、函数表（name id + span）、init 与 segment 的 name id 表。
  预算与请求不一致、或任何偏移越界，splitter 拒绝该 index 并退回读文本。

emit_c 的建议接法：用路径一的 `--chunks-only` 供料目录加清单逐 chunk
喂（零新代码，不付 asm 那一遍），TU 大小用 `OCAML_SA_UNIT_LINES` /
`OCAML_SA_UNIT_FUNCS` 调；跑通 ococ 后若还想省前端流式那一遍，
再直接吃版本 4 流。
chunk 内的 extern 全集、foreign 名单、init 名单都在清单里，emit_c 不需要
为了拿这些再全量扫一遍整 SA——那正是 103531 里 4.2GB 驻留的来源。
