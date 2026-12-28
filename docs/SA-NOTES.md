# SA 语法笔记（ocaml-sa 第一小节，2026-12-17）

状态横幅（2026-12-28 加）：这是开工日第一小节的带日期
笔记，语法出处标注仍可读，但文中的第一版声称（只收
字面量、闭包不是第一版的事、引用不了 sa_std 等）是
当天的记录，不是当前面；闭包、字符串堆块与 sa_std
映射都已落地，发射形状以代码为准。当前面以 README
「现在支持什么」一节为准。

每条都标了出处。规格优先级按 ocaml-sci 的约定：实现代码现状高于文档快照，
所以 sala 文档和 ocaml-sci 代码冲突时我以代码为准，并把冲突写出来
（ocaml-sci-bear/docs/ARCHITECTURE.md 开头）。

## SA 是什么

- SA 不是给人手写的高级语言，它是扁平指令流加所有权验证协议。没有 AST，
  没有 if/else/while，控制流全是标签和跳转
  （sala/content/03_sa_asm/01_sa_model.html，ocaml-sci-bear/README.md）。
- 源文件里直接出现 `{}`、`if`、`while`、`a.b.c` 这类写法会触发
  ForbiddenSyntax（sala/content/03_sa_asm/02_sa_syntax.html）。
  对前端的含义很直接：ocaml-sa 必须自己把 OCaml 的结构化控制流
  全部降成基本块，后端不替你做这件事。
- 流水线是 .sa 文本经 Flattener 变扁平 IR，Referee 线性验证所有权，
  然后发 x86-64 ASM，或者进解释器（ocaml-sci-bear/docs/ARCHITECTURE.md）。
- Referee 不做作用域分析。释放点、Phi 一致性、清理路径全是前端的责任，
  它只在事后验证（sala/content/03_sa_asm/01_sa_model.html 末节）。

## 顶层形式

- 导入：`@import "sa_std/io/print.sai"`。相对路径先试当前目录，
  不行就逐段剥离首段重试；`sa_std/` 前缀走 SA_STD_PATH 搜索；
  无扩展名按 .sa、.sal、.sai 探测；同茎侧车自动注入
  （ocaml-sci-bear/docs/ARCHITECTURE.md 导入解析节，lib/flattener.ml 141-246 行）。
- 常量：`@const HELLO = utf8:"hello\n"`，另有 `hex:` 字节串、
  `vtable { call = @dbl }`、struct（ocaml-sci-bear/lib/flattener.ml
  1699-1871 行，examples/vtable.sa）。
- 偏移常量：`#def Obj_value = +0`，字段访问就是 `load obj+Obj_value as i64`
  （ocaml-sci-bear/examples/vtable.sa）。还有 `#loc "file":line:col`
  记上游位置（sala/content/03_sa_asm/02_sa_syntax.html），这对 ocaml-sa
  以后回映射 OCaml 源位置有用，第一版先用注释。
- 外部声明：`@extern sa_print_bytes(&msg: ptr, len: u64) -> void`，
  行尾没有冒号（ocaml-sci-bear/examples/hello.sa，lib/syntax.ml write_header）。
- 函数定义行尾有冒号：`@fib(n: i64) -> i64:`。参数可带能力前缀，
  `&arr: ptr` 是借用，`^msg: ptr` 是移交所有权，`*path: ptr` 是裸指针。
  `-> i32!` 表示可失败函数，函数体内才能用 `?`
  （sala/content/03_sa_asm/02_sa_syntax.html）。
- 还有 `@export`、`@ffi_wrapper`（气闸舱，裸指针和 assume_safe 只许在里面用）、
  `@test`、`[MACRO]`/`EXPAND`/`[REP]`、`$ ... $` 原生逃逸
  （ocaml-sci-bear/lib/syntax.ml 的 inst_kind，lib/flattener.ml）。

## 函数、调用、入口

- 入口是 `@main() -> i32:`，返回码就是进程退出码
  （ocaml-sci-bear/examples/hello.sa，我亲手跑的 examples/smoke.sa）。
- 调用分两形：有结果 `r = call @fib(10)`，无结果 `call @sa_print_bytes(&MSG, 3)`。
  参数可以是寄存器、立即数、`&常量`、`&寄存器`、`^寄存器`
  （ocaml-sci-bear/examples/fib.sa，test/test_sci.ml 里的语料）。
- `return call @f(...)` 不支持，必须先绑寄存器再 `return r`
  （sala/content/03_sa_asm/01_sa_model.html）。`return` 可带值或不带。
- 递归没问题，fib 例子和我的冒烟都靠它（ocaml-sci-bear/examples/fib.sa）。
- 间接调用 `v = call_indirect fn(&data_cell)`，函数指针从 vtable 里 load
  （ocaml-sci-bear/examples/vtable.sa）。这条路以后能撑 OCaml 闭包，
  但闭包还要环境块，不是第一版的事。

## 变量、赋值、字面量

- 值都住在命名寄存器里。`x = 0` 是普通赋值（Assign），
  `r = t1` 也是赋值（ocaml-sci-bear/lib/flattener.ml 约 1401 行的
  plain assign 分支）。我验过分支里给同一个结果寄存器赋值、
  再跳到汇合标签返回，Referee 放行，运行结果也对。这是 if 表达式
  降级的地基。
- 整数立即数支持十进制、负号、`0x` 十六进制和下划线分隔
  （ocaml-sci-bear/lib/flattener.ml is_int_pattern）。立即数可以直接
  出现在 op、call、store、return 的操作数位置，也可带 `as i64` 后缀。
- 字符串只以 `@const X = utf8:"..."` 的全局常量形态存在，
  用 `&X` 取地址、长度自己数。转义支持 \n \t \r \0 \\ \xNN
  （ocaml-sci-bear/lib/flattener.ml 649-690 行）。没有字符串值类型，
  所以 OCaml 的 string 以后必须降成 ptr 加 len 的堆块，第一版只收字面量。
- 类型只有标量和指针族：i8 到 i64、u8 到 u64、f32/f64、ptr、v128
  （sala/content/03_sa_asm/02_sa_syntax.html，ocaml-sci-bear/lib/sa_types.ml）。

## 指令

- 算术比较统一写 `r = op a, b`。op 全表在 ocaml-sci-bear/lib/syntax.ml
  的 op_kind：add sub mul sdiv udiv srem urem neg and or xor shl lshr ashr
  not eq ne slt sle sgt sge ult ule ugt uge，浮点 fadd 等和 fcmp_*，
  转换 trunc zext sext fptosi sitofp bitcast，还有 div/rem/gt/lt/shr
  这些按左操作数类型定符号性的别名。我不用别名，只用名义符号性的，
  免得推导类型一变语义就飘。
- 内存：`p = alloc N` 堆，`s = stack_alloc N` 栈槽，
  `v = load p+off as T`，`store p+off, v as T`，`q = ptr_add p, i`
  （sala/content/03_sa_asm/02_sa_syntax.html）。可变局部变量的官方惯例是
  stack_alloc 槽加 load/store，循环变量就这么写（同页 04_loop 例子）。
- 控制流：`jmp L`、`br c -> L1, L2`、`br_null`、`return [v]`、
  `panic(code)`。终结指令后必须跟标签，函数体末尾必须有终结符；
  落入标签本身合法（ocaml-sci-bear/docs/ARCHITECTURE.md fallthrough 条，
  lib/syntax.ml is_terminator）。我实测 panic(2) 的进程退出码是 130，
  不是 2，所以它不能拿来模拟 OCaml 异常的退出码，只能响亮地停。
- 原子、memcpy/memset/memmove、transfer 都在指令表里，第一版用不上
  （ocaml-sci-bear/lib/syntax.ml body 类型）。

## 所有权：文档和实现有一处关键差别

- 五符号是 `= & ^ ! *` 加 `?`。`!r` 释放，alloc 的根寄存器被释放就是
  free 整块，内部指针释放只结束自己的一生，不替根还债。根没释放报
  MemoryLeak，重复释放报 UseAfterMove
  （sala/content/03_sa_asm/01_sa_model.html）。
- sala 文档把寄存器说成仿射的，读起来像标量也只能用一次。实现不是这样：
  op 结果、标量 load、标量按值参数是 ephemeral 标量，没有所有权义务，
  可以重绑、可以多次读、return 前可以不释放，ARCHITECTURE.md 说这对齐
  sci 自己的 EphemeralScalar 豁免。我的冒烟里 n 读了多次、没释放，
  check 和运行都过了，算是亲手验了这条。ocaml-sa 第一版全是 i64 标量，
  所以不用做释放插入；等堆值进来（字符串、变体、闭包），
  这块就是真正的工程量。
- Phi 合并：未初始化和任意状态兼容、取定义侧，其余不一致报
  PhiStateConflict（ocaml-sci-bear/docs/ARCHITECTURE.md）。

## 打印和标准库

- 自包含程序只要声明 `@extern sa_print_bytes(&msg: ptr, len: u64) -> void`，
  后端内置这个 extern，as 加 ld 直链，无 libc
  （ocaml-sci-bear/examples/hello.sa，README.md）。想用标准库就
  `@import "sa_std/io/print.sai"`，完整 io 面是 sa_std/io.sai，
  签名表在 sala/content/06_stdlib/02_io_print.html。
- ocaml-sci 的后端和解释器内置了 sa_std extern 家族，README 记的是
  1300/1300 覆盖。但 sa_std 的 .sai 契约文件在 sci 仓里，本机没克隆 sci，
  所以我现在引用不了 sa_std 导入。第一版走自包含 extern 加自己写的
  SA 运行时，整数打印我用递归加栈上单字节实现了，负数和多位都验过。

## 后端链路实测

examples/smoke.sa 是我手写的：递归 fib、递归打印 i64、负数。命令是

    ocaml-sci-bear/_build/default/bin/main.exe check examples/smoke.sa
    ocaml-sci-bear/_build/default/bin/main.exe build-asm examples/smoke.sa -o /tmp/smoke.s
    as -o /tmp/smoke.o /tmp/smoke.s && ld -o /tmp/smoke /tmp/smoke.o && /tmp/smoke

check 回 OK（56 instructions），程序输出 610 和 -42 两行，退出码 0。
CLI 全貌以 main.exe --help 为准：check、run、build-asm、test、layout、
explain 是真实现，build-c 和 sab-disasm 是 deferred 桩。

## 对 ocaml-sa 的直接结论

1. OCaml int 是 63 位（ocamlc -config 的 int_size: 63），SA 只有 i64。
   不处理的话溢出语义就和原版 OCaml 分叉。我的做法是算术后 shl 1 再
   ashr 1 截回 63 位，min_int 除以 -1 也正好落回 min_int。
2. bool 和 unit 都能用 i64 装（0/1 和 0），函数统一返回 i64，
   main 再转成 i32 退出码 0。
3. && 和 || 必须真短路，用分支降级，不能降成 and/or 指令，
   不然右侧副作用和除零时机都错。
4. 字符串字面量收集成 @const，长度在编译期数。动态字符串等堆值那一节。

## 浮点实测（第九节）

- fadd/fsub/fmul/fdiv/fneg/sitofp/fptosi 在 i64 槽位里吃 f64 位型，
  后端搬 XMM，结果回普通槽位。手写探针逐条对过位型。
- fcmp_eq、fcmp_lt、fcmp_le 对 NaN 回 1（ucomisd 无序标志加裸
  setcc），只有 fcmp_gt、fcmp_ge 回 0。别直接拿它们当语言比较。
- fptosi 是 cvttsd2si，NaN 和溢出回 INT_MIN。
- sa_math_pow 不可信：f2xm1 超量程，2.25 ** 1.5 回 1.48。sqrt、exp、
  sin、floor 等 x87 家族探针下位型正确，参数是整数寄存器里的 f64
  位型，结果在 xmm0。
- sa_fmt_f64 是粗糙定点格式化，大数溢出，不是 printf。
