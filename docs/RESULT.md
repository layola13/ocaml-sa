# ocaml-sa RESULT（2026-12-17 开工）

> Status (2026-12-28): dated readings from each section as it
> landed, not the current surface. The early claims below (a
> local project with no remote and no pushes, section two in
> progress, Typedtree/heap values/closures/exceptions/floats/
> standard library not yet done) were true when written and are
> kept as the project's ledger. The current surface is README's
> feature section plus the differential gate corpus.

目标：全新编译器，把 OCaml 代码编译成 SA 代码，再用 ocaml-sci 后端到 x86-64 ASM。
本地工程 ~/workspace/projects/ocaml-sa，不加远端、不推送。ocaml-sci 只当后端和裁判，不改它。

## 第一小节：吃透 SA（完成）

- 产物：docs/SA-NOTES.md，每条结论标了 sala 文档或 ocaml-sci 代码出处。
- 关键发现：SA 没有结构化控制流，前端要自己降基本块；ephemeral 标量无所有权义务
  （实现现状，sala 文档的仿射说法对标量不成立）；字符串只有 @const 全局形态；
  panic(2) 退出码实测 130，不能模拟异常退出码；sa_std 契约在 sci 仓，本机未克隆，
  第一版走自包含 sa_print_bytes extern。
- 冒烟：examples/smoke.sa 手写递归 fib 加递归打印 i64，check OK 56 instructions，
  build-asm 后 as/ld 运行输出 610 和 -42，退出码 0。
- sala 仓只读了文档文本，没有运行它任何脚本。

## 第二小节：最小编译器切片（进行中）

支持的子集：63 位整数算术（+ - * / mod、位运算、移位、abs、min_int/max_int）、
比较、真短路 && 和 ||、not、let 与遮蔽、顶层函数、递归和互递归、
自尾调用优化（参数重赋值加 jmp，常数栈）、if 表达式、顺序执行、
print_int、字面量 print_string/print_endline（含 ^ 常量折叠）、print_newline。
前端是官方 compiler-libs 的 Parse.implementation 加 Parsetree 代码生成，
DESIGN.md 写了什么时候必须换 Typedtree。

读数：./test/run_tests.sh 是 15 passed、0 failed。10 个语料程序和原版
ocaml 4.14.1 逐字节对拍标准输出并比退出码，5 个负例验具体诊断和位置
（变体类型定义、高阶函数、动态字符串、部分应用、模块限定名），
合法对照组就是语料本身，所以全拒绝的编译器过不了。完整输出在
test/last-run.txt，生成的 .sa 在 test/_work/。

施工中撞到的真问题：sum_to 100000 第一次跑直接 segfault，SA 后端的帧
加上 8MB 栈撑不住深递归。这不是能绕的，OCaml 保证尾递归常数栈，
所以我把自尾调用优化做了，语料也加码到 sum_to 1000000，过了。

还没做的，按 DESIGN.md 路线图排：Typedtree 前端；堆值（字符串、元组、
变体、列表）和它带来的所有权释放插入；闭包；模块与 dune 工程级编译；
异常、refs、浮点、标准库子集。已知偏差两个：除零是 SA panic（退出码
130），不是 OCaml 的 Division_by_zero 异常；互递归尾调用还涨栈。

中继：第一小节汇报 id 59724，第二小节 id 59729。本地提交 e457848、5a8abfb。没收到改线派单。

## 第三小节：Typedtree 前端加标量基础语法（完成）

蓝图已由用户锁定为 OCaml 4.14.1 到 SA：官方 4.14.1 的解析、类型检查
和运行时语义是裁判，对拍固定拿本机 4.14.1 比。节次先基础语法、
后标准库，DESIGN.md 的路线图按这个重排过，每节标了前置条件。

这一节朝 4.14.1 全量推进的是前端地基和标量语法：

- 前端走完整官方类型检查（Typemod.type_implementation），代码生成走
  Typedtree。类型错误和未绑定名字保留官方诊断原文。
- 类型真用上了：名字按 Path/Ident 解析，用户 (+) 和 Stdlib.(+) 分得开，
  语料 11_typed 专门验了遮蔽；比较、min/max、compare 按操作数类型选路，
  bool/char/unit 一条指令，字符串结构比较响亮拒绝；函数签名从类型里
  分解逐个验；类型缩写和 open 免费；类型变量擦除成 i64 字，前提是
  堆值在每个边界都被拦住，堆值进来要重审这条。
- 基础语法增量：标量 match（常量、或模式含字符范围、as、when 守卫、
  function 多案例，尾位置自尾调用照样降跳转）、while、for 到和倒数
  （界只求值一次，循环到 max_int 不回绕）、本地标量 ref 加 !、:=、
  incr/decr、assert、char 和 print_char、ignore、succ/pred、物理相等。
- 撞到的真问题：SA 普通赋值消费源寄存器，match 守卫落空后被审值
  已被移走，Referee 报 UseAfterMove。寄存器复制现在全走 add 0，
  原因写在代码注释里。旧负例 n4（print_int (add 1)）其实是类型错误，
  官方类型检查先拦了，我把它换成类型合法的部分应用，继续验我们
  自己的诊断。

读数：./test/run_tests.sh 是 23 passed、0 failed，原有 15 项一项没退。
13 个语料和本机 OCaml 4.14.1 逐字节对拍标准输出并比退出码；10 个负例
分两族，我们的 unsupported 诊断验具体文本和行列号，官方类型诊断
（类型错误、未绑定名字）验原文和官方位置格式。合法对照组就是语料。
证据在 test/last-run.txt 和 test/_work/。

离 4.14.1 全量还差的大块，按节次排：堆值和模式匹配的堆那半（元组、
记录、变体、列表、option）、动态字符串、闭包和高阶函数、异常、
逃逸的可变状态和数组、浮点、模块和工程级编译、标签参数与多态变体
和对象那一档；标准库整块在基础语法之后，现在只有 Stdlib 运算符和
打印的常用面。已知偏差：除零、match 落空、assert 失败现在都是 SA
panic，不是 OCaml 的真异常；互递归尾调用还涨栈。

下一节是堆值地基，前置是堆模型裁决。我实测了 Referee 的三条约束
（alloc 根不释放报 MemoryLeak、return ptr 合法、循环内 alloc 豁免），
把精确释放、arena、运行时 GC 三个候选加约束送 muse 裁了，中继消息
59753，我的倾向是 arena 起步、分配走统一运行时入口、布局从第一天
按 4.14.1 块头，GC 以后换入不动前端。

本节提交 e52a5cd4a35839ea4e418f9264b5dfd8939ecb14 已用 GitHub fine
token 的 Git Data API 推送到 layola13/ocaml-sa 的 main，ls-remote
回读远端头与本地一致。本行所在的收尾提交随后同法推送并核头，
最终头以远端为准。

## 第四小节：堆值地基（完成，堆模型待裁决）

开工时 muse 的裁决还没回来（送裁是 59753，我查了收件箱和 history），
所以我按送裁的倾向做了 arena 起步，并把分配收在一个运行时入口
ocaml_alloc(words, tag) 后面。这是待裁决的临时选择：换 GC 只换这个
函数加根集合，前端降级不动。工作期间裁决也没回来，我在汇报里
又催了一次，并把两个新实测问题一并送裁。

实测到的后端真相，值得单独记：ocaml-sci 的 alloc 本身就是 bump
arena。emit_asm.ml 里是 16MB 静态堆加游标，从不释放，Release 在
机器层是空操作，堆满以 235 退出；而且 sa_heap 基址没对齐，裸 alloc
指针低位是奇的，我的探针先撞上才发现。所以 ocaml_alloc 多分配
15 字节自己对齐到 16。16MB 是真上限：10 万 cons 加反转没问题，
40 万 cons 直接 235。SA 也没有可变全局，Referee 拦对 @const 存储，
所以函数还闭不上顶层值。这两条都问了 muse。

这一节朝 4.14.1 全量推进的是值表示和堆语法：

- 表示换成 4.14.1 统一布局，出处是本机 caml/mlvalues.h：立即数
  2n+1，块指针指向第一个字段，块头在 -8（wosize lsl 10、白色、
  tag）。算术脱标签、截 63 位、打标签，溢出语料一项没退。
- 元组、记录（可变字段、with、unboxed、模式）、变体（内联记录、
  unboxed、官方 tag）、列表、option、result 全进了。模式编译改成
  顺序测试加失败跳转，堆字段只在块和 tag 测试过后才 load，所以
  立即数不会被解引用；嵌套、或模式带绑定、as 别名、守卫读别名
  再落空都有语料。
- 结构比较和物理相等分开。== 是字测试；= 和顺序对立即数一条
  指令，对堆和不透明类型走运行时 ocaml_compare，规则按 4.14.1
  实测（立即数在块前、tag、字段、大小）。多态 eq/compare 因此
  是对的。深结构比较是递归的，三千 cons 验过，更深会吃栈，
  原版用显式栈，这是已知差距。
- ref 变成真堆块，能逃逸和别名。求值顺序对齐 4.14.1：字段、
  参数、操作数右到左（我探了本机字节码和原生），语料锁着。
  顶层值在 main 里按源顺序跑。

读数：34 passed、0 failed。21 个语料和本机 OCaml 4.14.1 逐字节
对拍输出加退出码，原有语料一项没退；13 个负例验具体诊断，
新增环值、数组、列表里的字符串、函数闭顶层值、多态变体，
旧的变体和元组负例因为功能落地换掉了。证据 test/last-run.txt。

已知偏差和欠账：后端 16MB arena 上限；环值拒绝（要回填）；
函数闭不上顶层值；除零、match 落空、assert 还是 panic；
互递归尾调用涨栈；深结构比较吃栈。下一节是动态字符串和 bytes，
前置就是这一节的堆块，字符串按 4.14.1 是 tag 252 加末尾填充
字节，运行时比较要在那节认这个 tag。

## 第五小节：动态字符串和 bytes（完成）

开工时我查了中继收件箱，堆模型裁决还没回来，所以我继续不停线，
分配还是收在 ocaml_alloc 一个入口后面。

字符串和 bytes 用的是 4.14.1 的真表示：String_tag 252（出处是本机
caml/mlvalues.h），字节从偏移 0 开始，零填充，最后一字节存填充计数，
长度等于 wosize*8 减最后一字节再减一。字面量每次求值都新分配一块、
从 @const 拷字节进来；我实测过原版字节码，两个相同字面量物理不等，
变量和自己物理相等，我们的形状正好对上。

这一节吃进来的面：字面量成真值、^ 拼接、String.length/get/sub/make、
s.[i]、字符串进列表元组记录变体 option 和模式（常量模式、或模式、
守卫）、打印走真字符串。bytes 吃了 create、make、length、get、set、
copy、of_string、to_string、sub、blit、blit_string、fill，Char.code
和 Char.chr 也在内。结构比较现在认 tag 252，按无符号字节字典序再比
长度，字符串和 bytes 在结构里、多态比较里都对。String 和 Bytes 模块
的系统性覆盖我没提前堆，uppercase_ascii、unsafe_get 这类按名字响亮
拒绝，等标准库阶段。

语料专门锁了这些边角：长度 0、1、6、7、8、9、15、16、17 把每种
填充计数都走一遍；嵌入 NUL 和 UTF-8 字节逐字节对拍；空字符串拼接
和比较；300 次拼接成长串加 10 万字节的 make 加校验和；bytes 别名
（同块多名、进列表、传进函数里改）、拷贝独立性、blit 重叠的两个
方向、拼接求值顺序右到左。

读数：40 passed、0 failed，原有 34 项一项没退。25 个语料和本机
OCaml 4.14.1 逐字节对拍输出加退出码，13 个负例验具体诊断，另外
新增 2 个偏差锁：越界和 Bytes.create (-1) 在原版是 Invalid_argument、
未捕获退出 2，我们现在是 panic(5) 退出 133，标准输出相同。测试只在
偏差恰好是这个形状时才过，异常落地那节它会响亮失败逼我更新，不会
冒充一致。

已知欠账照旧记：16MB arena 上限（长串拼接的中间块全在 arena 里，
40 万 cons 那种量级迟早撞）、边界失败还不是真异常、环值、函数闭不上
顶层值、互递归尾调用涨栈。下一节是闭包和高阶函数，前置是堆值，
环境块就是堆块；要一并想清尾调用在闭包下怎么保常数栈、部分应用的
arity 形状，还有本地 let rec。

## 第六小节：闭包和高阶函数（完成）

开工时我查了中继收件箱，堆模型裁决和扩堆协调都还没回来，所以我
没停线，分配还是收在 ocaml_alloc 后面。这一节最要紧的实测有两条。
一，SA 只能用 @const vtable 把函数说成值，我手验了 load 代码指针
加 call_indirect，顺带发现间接调用的结果寄存器得显式释放，不然
Referee 报 MemoryLeak。二，后端 stack_alloc 从 rsp 扣空间、到
epilogue 才还，每次调用都分配参数槽的版本在百万次 while 循环里
直接 segfault，所以参数草稿区改成每帧一块、入口按最宽调用分配。

表示贴 4.14.1：tag 247，field 0 代码指针，field 1 closinfo，
field 2 是已供参数块（这点和原生不同，原生用共享 apply 桩），
捕获从 field 3 起。捕获按值，ref 和记录捕获指针所以别名精确。
递归组先建全部闭包再回填组内引用，顶层函数闭包在定义点捕获更早
的顶层值，函数闭不上顶层值那条偏差就此消失，不需要可变全局。
标准库原语作值会生成包装闭包，map String.length、fold (+)、
(+) 1 都能跑；每次用都建新闭包，所以 String.length ==
String.length 是假的，原版是真，这是已知小偏差。

三个硬点都是正面解的。常数栈：自尾调用跳标签，其余尾调用写进
main 分配一次的 bounce 缓冲，ocaml_apply 循环捡起来再转，参数前
留了 1024 个字的头，蹦床能就地拼上更早供的参数。百万级语料覆盖
互递归、多参数互递归、每轮都过未知闭包、部分应用的尾循环、while
里每轮调用，栈平、arena 也不涨。arity：欠应用、恰好应用、超应用
同一个运行时循环，四个参数的每种切分、部分闭包复用、深蹦跳之后
还剩参数的超应用都有语料；原语 arity 按原语定不数类型箭头，
!cell x y 验了这条。函数比较：两边是块且任一边 tag 247 就停，
同一个闭包也一样；原版抛 Invalid_argument 退出 2，我们 panic(5)
退出 133，偏差测试锁着，闭包对立即数和更早字段分胜负的合法比较
进了语料。

读数：47 passed、0 failed，原有语料一项没退。31 个语料和本机
OCaml 4.14.1 逐字节对拍输出加退出码，13 个负例验具体诊断（闭包、
部分应用、String.length 作值、顶层值捕获四个旧负例因为功能落地
换成了标签参数、可选参数、不支持的 String 函数作值、模块），
3 个偏差锁。顺手修了一个旧 bug：let/and 组的右侧现在都看原环境，
不再被同组兄弟遮蔽，语料锁着。

已知欠账：异常还没落地（除零、match 落空、assert、边界、函数比较
都是 panic）、环值、标签和可选参数、16MB arena 上限、深结构比较
吃栈、标准库闭包的物理相等。下一节是异常：try/with、raise 和
内建异常的真语义，它要一并替换上面所有 panic 近似，控制流约定
（返回码通道还是展开）是那节的第一个设计决定，蹦床 flag 的单缓冲
假设也要在那时重审。

## 第七小节：异常（完成）

开工时 muse 的堆裁决还没回来，我没停线；它在这一节中途回来了，
中继 59781：arena 起步、GC 收官，块布局从第一天对齐 4.14.1，
分配统一走 ocaml_alloc，arena 倍增扩容且旧块不释放不搬移，
sa_std 没有共享计数惯例可借。前三条就是现在的实现。倍增扩容
还差一步：后端其实有 mmap extern，我查到了，但分配器状态现在
没地方住，SA 没有可变全局，ocaml_alloc 也没收到共享缓冲，
所以扩堆要先把状态穿过分配入口，那是单独一节，不塞进异常里。

控制流选的是返回通道，决定和证据报备了 muse（中继 59780）。
SA 只有函数内标签跳转和 call_indirect，panic 和 trap 直接退出，
没有保存恢复栈帧的入口；展开只能靠原生逃逸手写汇编，Referee
验不了。返回通道把待处理标志和异常值放在已有的共享缓冲里，
每个可能抛的调用后面检查一次，有本地 handler 就跳过去，没有
就带着标志返回。蹦床的单缓冲假设我重审过：异常状态排在参数
头区之前，就地拼参数碰不到它；ocaml_apply 在继续蹦跳和超应用
的剩余参数之前先看标志。try 体内的调用不算尾调用，原版也一样，
handler 分支保持真尾位置。

异常值是 4.14.1 真形状，拿 Obj 实测的：标识是 tag 248 的名字加
唯一号，常量异常就是标识本身，带参数的是 tag 0 块、标识在
field 0，内联记录的字段紧跟标识。内建异常的显示名和唯一号也
是实测值，比如 Stdlib.Exit 和 Stdlib.Sys.Break。声明把标识当普通
值绑进环境，所以闭包照常捕获，重绑别名同一个标识，局部
exception 每次求值建新标识，两个 maker 不互认、结构比较也不同。

进来的面：顶层和局部声明、type exn +=、raise 和 raise_notrace、
failwith、invalid_arg、try/with 的守卫和或模式和重新抛出、
match 的 exception 案例含与值案例或在一起的形状、异常当值进
列表和比较、全部内建异常。所有 panic 近似都换掉了：除零、match
和 let 和参数落空、assert、字符串与 bytes 的边界、函数比较，
现在抛的都是真异常，Invalid_argument 的消息逐个按原版实测。
运行时边界失败回哨兵，调用点才抛，因为只有调用点知道这条
原语在原版里叫什么。Fun.protect 带标签参数，还拒绝并有负例；
finally 的形状手写版在语料里，清理两条路都跑、异常继续走。

读数：63 passed、0 failed，原有语料一项没退。36 个语料和本机
OCaml 4.14.1 逐字节对拍输出加退出码，14 个负例验具体诊断，
13 个未捕获案例把 stdout、stderr 和退出码全比了。未捕获的裁判
换成 ocamlc，因为脚本模式和编译版打印的形状不同，编译程序该
和编译程序比。Match_failure 和 Assert_failure 的文件、行、列
逐字节对齐，文件就是命令行上给的那个名字，位置规则是实测的：
match 和 function 用表达式位置，let 和参数用模式位置。三个旧
偏差锁转正成了未捕获语料，偏差目录没了。

已知差距如实记：没有回溯，OCAMLRUNPARAM 的 b 标志我们不认，
原版默认也不打回溯，所以默认形状对齐、开了回溯就不对齐。
Printexc 还没做，那是标准库阶段的事。百万次抛并接住异常会撞
16MB arena，语料是十万次；异常块和别的堆块一样不回收，扩堆
和 GC 收官才解。深非尾递归的异常传播每帧多一次检查，栈深度
上限还是后端帧大小决定的，没有 Stack_overflow 的真检测，
爆栈仍是 segfault。下一节是可变状态做全：数组、逃逸 ref 的
剩余面、while/for 的完整语义，前置的异常现在立住了，数组越界
能抛真 Invalid_argument；扩堆那节要不要插队，我在中继里问 muse。

## 第八小节：可变状态做全，数组是主体（完成）

开工时我查了中继收件箱并补拉了 history，59787 之后没有任何消息，
扩堆插队没人裁，所以按原序做数组，不停线。sa_plugin_sla 对照手记
我也读了，这一节顺手吸收了其中一件：.sa 快照逐字节 diff 进了测试
门禁（test/snapshot，UPDATE_SNAPSHOTS=1 才允许有意更新）。它抓的是
重构时的发射漂移，行为对拍抓不到那一档；它不是语义裁判，语义裁判
永远是原版 4.14.1。手记里计划对象先于发射、标准库表面数据化这两件
我记在后续清单里，扩堆和 GC 那节借它的 drop 插入点清单做根盘点，
合成 alloc 没人清理被 Referee 拦那个坑它处理过。单态化、所有权
drop 插入、fallible panic 码都不借，理由手记里有，我们站在官方
Typedtree 上，不反过来学它在 emitter 里查 AST。

数组形状是查证后做的。普通数组 tag 0，长度就是块头 wosize，元素
从偏移 0，Obj 实测。浮点数组是另一回事：tag 254 的 unboxed
doubles，连多态 get 都得在运行时把两种形状分开。浮点还没落地，
所以这一节的决定是已知 float array 在类型边界按名字响亮拒绝，
create_float 和 make_float 同样点名拒绝，不假装 tag 0 的路能盖住
它。不透明元素仍是堆值，因为浮点字面量和浮点边界先拒绝了，没有
浮点数组能被造出来混进多态函数。

一个实测才发现的细节值得单独记：原版所有造空数组的路径返回的都是
同一个物理 [||]。字面量、make 0、copy 空、append 双空、sub 零长、
concat [] 和 concat 一串空、init 0，全部物理相等。所以共享缓冲里
加了一个槽位专住这个空数组，蹦床参数头区整体后移一个字。反过来
append 一边空和 concat 单数组在原版都拷贝，我们也拷贝，语料锁着。

进来的面：字面量和模式（空、精确长度、嵌套、或、守卫落空）、下标
读写、length、make 和 create、init、copy、sub、fill、blit、append、
concat、make_matrix 和 create_matrix。形状按本机 array.ml 来，因为
它的边角可观察：init 0 从不调用函数，负长度在调用前抛 Array.init，
巨大长度先调用 f 0 再死在 Array.make；make_matrix 零行时负宽度也
成功，因为行循环根本不跑。越界全是真 Invalid_argument，消息逐条
原语实测，index out of bounds、Array.make、Array.init、Array.sub、
Array.fill、Array.blit，巨大长度按 Sys.max_array_length 判。求值
顺序全右到左并有语料锁：字面量元素、赋值先值后下标后数组、make、
sub、fill、blit、append、init 的参数都是，失败的赋值也先跑完值那
边的副作用。Array.map、iter、sort 这一档系统覆盖没提前堆，按名字
拒绝并有负例，留标准库阶段。

逃逸 ref 和循环的剩余面核过并补了语料：ref 的 contents 字段读写和
记录模式、ref 进数组和数组进 ref、计数器闭包加 cell 一起逃逸、
ref 结构比较、for 界只求值一次、每轮闭包捕获各自的循环变量、
min_int 倒数边、while true 靠异常退、嵌套循环异常穿两层、循环内
handler 接住再继续。这些以前大多已经对，缺的是语料证明，现在有。

施工里撞到的真问题：arity 按名字判把 Bytes.create（一元）误判成
Array.create（二元），包装闭包无限递归，编译器在 24_bytes 上挂死。
arity 现在按模块判，注释记了原因。

读数：73 passed、0 failed，原有 63 项一项没退。新增 6 个语料
（37 到 42：基础与模式、原语面、求值顺序与全部越界消息、可变状态、
筛法排序矩阵乘法和十万元素、多态与函数数组）、1 个未捕获数组越界、
2 个负例加 n9 换成浮点数组拒绝、1 个 .sa 快照。语料和本机 OCaml
4.14.1 逐字节对拍 stdout 和退出码，未捕获把 stderr 也比了。证据在
test/last-run.txt。

已知欠账：浮点数组等浮点那节一起做，多态数组操作那时要学会认
tag 254；合法长度内的大数组仍会撞 16MB arena，扩堆那节解，顺序
我仍建议插在标准库之前；环值、标签和可选参数、深比较吃栈、没
Stack_overflow 检测都照旧。后续清单加上手记的两件：调用和聚合
决定收成计划对象（main.ml 变大之前）、标准库原语表数据化（标准库
阶段一行一条，异常走真异常不走状态码）。

下一节是浮点和定宽整数：SA 浮点指令先实测，float 在 4.14.1 装箱
（tag 253）、浮点数组 tag 254、浮点记录也是特殊形状，表示和多态
操作怎么认这些 tag 是那节的第一个设计决定，打印要对齐原版的
float 格式化，那大概率是全节最贵的一块。

## 第九小节：浮点和定宽整数（完成）

先实测再设计，这一节两次靠探针躲开了后端。手写 .sa 探针证实
fadd/fsub/fmul/fdiv/fneg/sitofp/fptosi 都在 i64 槽位里吃 f64 位型，
后端自己搬 XMM，位型能和现有 i64 字机制共存。但 fcmp_eq、fcmp_lt、
fcmp_le 对 NaN 全部回 1，因为 ucomisd 的无序标志被裸 setcc 读成
相等，所以 OCaml 比较不直接用它们：运行时先从位型认 NaN，再拿
fcmp_gt 问两个方向。sa_math_pow 也不用，它把超出量程的值喂给
f2xm1，2.25 ** 1.5 回 1.48；pow 在运行时自己写，整数指数平方乘，
其余走 exp 和 log，特殊情况逐条实测原版（1 ** nan 和 nan ** 0 都是
nan，负底分数指数是 -nan，0 ** 0 是 1）。sa_fmt_f64 是粗糙定点，
大数溢出，没拿来冒充格式化。

string_of_float 是全节最贵的一块，走精确路线打全了。有限非零数写成
m·2^e，精确十进制展开是有限整数乘 10 的幂，运行时用大整数把展开
一位位建出来，再按 12 位有效数字舍入（精确半值取偶），按 %g 规则
排版，最后照 caml_format_float 原样扫一遍补尾随点。单独验证拿
13091 个位型和本机 4.14.1 对拍，零不一致，样本含全部 2 的幂、10 的
幂加邻位、3305 个舍入边界、随机位型和次正规。代价是慢，平均约 1ms
一次；语料以后大量打浮点时把乘数换成 5^13 就能快一个量级，改动点
记在代码里。

表示全按 Obj 实测的真形状。float 是 tag 253 一字块，字面量每次求值
新装箱，1.5 == 1.5 为假和原版一致。浮点数组 tag 254 unboxed，全
float 记录也是 tag 254，混合记录保留装箱字段。关键决定是 tag 判定
放运行时不放类型，因为 [|x|] 里 x 是类型变量、运行时是 float 时
原版照样造浮点数组，Array.make 和 init 同理，多态 get 必须把 tag 254
元素装箱。这些全探过，所以数组原语统一走运行时 get/set word，make
看初始值的 tag，append、concat、sub、copy 保留非空那边的 tag，空
浮点数组仍是那个共享 [||]。

比较分两种语义，运行时 compare 带 total 标志。关系比较遇 NaN 回
无序码，所以 <、<=、= 全假而 <> 真，嵌在列表里和穿过类型变量都
一样；同指针也不能短路，let a = [|nan|] in a = a 是假。compare 要
全序，NaN 排在 neg_infinity 前面。-0. 和 0. 相等但 string_of_float
分得开，浮点模式走真浮点相等，所以 -0. 匹配 0.。int_of_float 靠
cvttsd2si 加 63 位截断正好对齐原版：NaN、无穷和溢出回 0，2^62 回绕。
哈希还没做，Hashtbl 是标准库阶段的事，这一节只把比较认 tag 做实，
不把两件事混着报。

定宽整数是 tag 255 两字块，原版第一字是 custom 操作表指针，我们放
一个小 kind 字，Obj 之外看不出区别；数据字符号扩展，Int32 每次运算
后截回 32 位。Int32、Int64、Nativeint 三家共用一份按模块分路的降级，
算术、位运算、移位（计数按硬件掩码，实测过超宽）、无符号除法和
比较、转换、to_string、compare 都有。除零抛真 Division_by_zero，
min_int / -1 有守卫回绕，不让硬件 trap。

读数：78 passed、0 failed。原有语料一项没退，n9 和 n10 两条旧浮点
拒绝现在合法，删掉换成 float_of_string 和 Int64.of_string 的拒绝
负例；.sa 快照因运行时故意变大而重新生成。新增 5 个语料（43 到
47：基础与 NaN 边角、格式化、浮点数组和记录、定宽整数、math 和
数值循环），全和本机 4.14.1 逐字节对拍。证据在 test/last-run.txt。

已知欠账：float_of_string 和定宽整数的 of_string 按名字拒绝，正确
舍入的十进制解析留标准库；Printf 系统覆盖同样留那一阶段；math
函数走后端 x87 extern，12 位打印下和原版一致，但没承诺逐 ulp 一致，
语料锁的是可观察输出。16MB arena、环值、标签参数照旧。

下一节建议是模块和工程级编译（多文件、.cmi、别名和 include，先不
做函子），扩堆仍建议插在标准库之前。

## 第十小节：模块和工程级编译（完成，先不做函子）

链接模型是整程序展平。每个模块级的值和异常标识在共享缓冲里占一个
字，排在蹦床参数区之后，缓冲按槽位数动态变大；每个函数本来就收到
那个指针，所以跨模块引用就是使用点一次 load，不用捕获管道。编译期
的模块只是三张名字表（值、异常、子模块）：别名共享同一张表，
include 把条目拷进包含者，签名约束按签名过滤。隐藏值保留槽位，
模块自己的闭包还能捕获它，只是名字够不着；抽象类型不需要任何
运行时动作，因为它的值就是普通字。

几条形状是探针定的。open 在 Typedtree 里保留限定路径，所以槽位
解析天然覆盖 open 和遮蔽，类型检查器已经决定每个名字指哪条路。
include 会给被包含的名字造新鲜 ident，被包含的签名正好是那张映射
表：每条在 main 里 load 一次源槽位（初始化顺序保证已经填好），同一
槽位再进本模块的表，别名因此是物理的不是拷贝，语料验了别名和
include 共享同一个 ref。单元不能按名字提自己，原版报 Unbound
module，所以单元做完才登记不丢任何东西。同结构里模块重名在编译版
是官方错误，脚本模式却放行，语料按编译版走。

接口故意交给 ocamlc。工程驱动先用 ocamldep 定序（循环依赖是官方
诊断，测试里锁了），再用原版 ocamlc 写 .cmi，接口不匹配因此也是
官方的；我们的编译器再走 compiler-libs 自己类型检查每个实现，
因为代码生成要 Typedtree，.cmi 里没有。自己写 .cmi 写入器是重造一
份我们还不值得拥有的格式。入口一条命令：
./compile.sh --project DIR，编 DIR 顶层的 .ml 和 .mli，初始化按
ocamldep 依赖序跑，菱形依赖的共享状态和副作用顺序因此和原版一致。

读数：87 passed、0 failed，原有 78 项没退。新增单文件模块语料两
个（48 子模块、别名物理性、include、open 遮蔽、抽象 Stack、构造子
和记录、匿名模块副作用、异常重绑；49 include 后重定义、with 类型
约束），真多文件工程两个进门禁（diamond 菱形依赖加共享 ref 加跨
模块异常，interfaces 带 .mli 抽象类型、子模块签名、别名、open、
include 子模块），裁判是原版 ocamlc 按同一 ocamldep 序编同一目录，
stdout、stderr、退出码逐字节比。循环依赖负例验 ocamldep 诊断。
快照因全局槽位故意重新生成，diff 只有缓冲大小加一字和一条槽位
store。

响亮拒绝并有负例的：函子和函子应用（展平模型装不下，要运行时模块
块）、递归模块、first-class module、let module（每次调用重新求值的
本地模块同理要模块块）、外部库（Unix 这类不在本次编译里的模块按
名字拒绝，外部库链接还没做）。标签参数、多态变体、lazy、对象照旧
在剩下的语言面那节。

下一节建议：剩下的语言面里先吃标签和可选参数，它挡着 Fun.protect
和大量日常代码，也挡标准库签名；多态变体和 lazy 跟在后面，函子
单独立节因为它要把模块表变成运行时块。扩堆仍等真挡路，bear 的
256MiB 扩容落地后复测 40 万 cons。

## 第十一小节：标签和可选参数（完成）

运行时里没有任何标签机制，探针证明不需要。官方类型检查器已经把
每次应用的参数排成函数自己的参数序，给了的可选参数包好 Some，
擦除的位置（后面跟来位置参数时）塞好 ghost None。所以参数在
降级层就是位置，可选位置收到真 option，不做拆箱小聪明；?x 转发
因此传的是同一个 option 字，物理相等和原版一致，语料锁着。
签名里标签顺序不同于实现，在 4.14.1 是官方类型错误，本地签名和
.mli 都实测过，负例锁了诊断，不用在链接层做重排。

真正要做的是三件探针才看得见的事。

第一是洞。f ~c:3 这种应用在 Typedtree 里留着 None 洞，原版不做
整体 eta 展开：第一个洞之前的前缀按参数序右到左求值，函数随后
求值，前缀当场真应用（模式失败、函数体副作用都会在后面参数之前
触发），洞之后给了的参数再左到右求值。剩下的包一层闭包，参数
正好是洞。运行时不用改：后面多给的参数是普通超应用，可选洞只是
一个等 Some 或 ghost None 的位置，wrapper 复用时每轮重新应用
原闭包，默认值因此每轮都跑。wrapper 的主体走蹦床而不是嵌套
ocaml_apply，所以尾循环里每轮造 wrapper 也不涨栈；256KB 栈上限
下跑两万轮验过。轮数上限现在是 16MB arena，五万轮会退出 235，
这笔账还是扩堆的。

第二是默认值时机和参数分组。默认值在 Typedtree 里是夹在可选参数
和其余参数之间的 #default let，但原版等整组参数到齐才在入口按
参数序跑它，模式参数排在同一条序里。非简单模式结束一组，简单是
变量、通配、unit 和简单的元组，变量的 alias 不简单，逐形状探的。
这一条顺带修了旧偏差：以前全部参数收成一个 arity，(0|1) y 给 2
要等 y 才抛 Match_failure，现在和原版一样当场抛。默认值能用前面
的参数和前面的默认值，给了就不跑，递归每轮重跑，ref 默认值每轮
是新鲜的。

第三是 Fun.protect。finally 在正常和异常两条路上都跑，工作的异常
原样重抛，finally 自己抛就换成 Fun.Finally_raised 包着它；标识符
形状用 Obj 探的（Stdlib.Fun.Finally_raised，唯一号 5），共享缓冲
因此多一字，空数组和蹦床区整体后移。未捕获打印认它的自定义形状，
Fun.Finally_raised: Failure("fin")，异常打印抽成了可递归的运行时
函数。顺手接的还有 Fun.id、Bytes.sub_string 和 Labels 模块
（StringLabels、BytesLabels、ArrayLabels、open StdLabels），它们的
.mli 和无标签版同序，共享同一份原语实现；Fun.flip 这类系统覆盖
仍按名字拒绝，留标准库阶段。

读数：94 passed、0 failed，原有 87 项没退。新增语料五个（50 日常
形状和高阶递归、51 洞和求值顺序、52 默认值时机和分组、53
Fun.protect 和 Labels、54 模块签名别名 include），多文件工程一个
（labels，.mli 带标签加跨模块的洞），未捕获 Finally_raised 一个。
旧的三个标签拒绝负例现在合法，换成签名标签顺序、Fun.flip 和缺
标签三个新负例。.sa 快照因缓冲布局后移一字和 Finally 打印故意
重新生成，diff 核过只有这些和随之的编号变化。证据在
test/last-run.txt。

欠账照旧记：标准库里带可选参数的函数（Hashtbl.create ?random
那类）还没碰到，因为标准库系统覆盖没开始；stdlib 包装闭包按位置
造，那时要核可选位置。16MB arena、环值、函子、多态变体、lazy、
对象照旧。开工查过中继，bear 的 256MiB 扩容还没落地消息，按原序
做了，没停线。

下一节建议多态变体：hash 形状、行多态交给 Typedtree、模式和
强制转换；lazy 跟在后面，函子仍单独立节。

## 第十二小节：多态变体（完成）

这一节的运行时改动是零，.sa 快照逐字节没变，这本身就是读数。
Obj 探针先定的形状：无参构造子就是它的 hash 立即数，带参是 tag 0
两字块，hash 在前、参数在后，元组参数是普通的一个元组字。现有的
运行时 compare 早就懂这个形状，因为立即数先于块、块按字段走正是
4.14.1 的规则，所以常量和块混排、NaN 躲在标签下面、闭包标签拒绝
结构比较，全都不用加代码。

hash 不重造。Btype.hash_variant 就在 compiler-libs 里，我直接调它，
探针拿大小写、数字、下划线、prime 和长名字逐个和 Obj 对过，负
hash 也在内。未捕获语料把 hash 变成可观察输出：原版把异常里的
常量标签按它本来就是的整数打印，所以三十个 Z 那个标签锁的是
-856339136，不需要把 Obj 放进语言。

强制转换同样没有代码。探针说原版的强制转换是物理恒等，类型检查
器把它留在 exp_extra 里，我们的遍历本来就忽略 extras，忽略它就是
语义而不是偷懒。语料用两次强制转换再 == 来锁，拷贝式的实现过不
了。#type 模式也不要额外机制，类型检查器已经把它展开成标签的
or 模式，包括 #M.t。行多态整个交给 Typedtree：开放行、上下界、
私有变体类型在运行时都不存在，所以语料专挑函数从没提过的标签喂
进去，再验它原样回来。

构造子名字不是合法标识符的情况不存在，词法层就拒了。hash 碰撞
我真找了一对，Ntntoxtb 和 Yakksjos 都 hash 到 -728780029，原版在
同一行里直接报类型错误，负例锁的是官方诊断，我们不发明表示层
撑不住的消歧。

分派仍是逐 case 顺序测，四十个标签的 match 验了答案和守卫效应
顺序。原版会建 switch，这是速度欠账不是语义欠账，记在这里，等
性能阶段和其它模式编译一起做。

读数：102 passed、0 failed，原有 94 项没退。新增语料四个（55
形状、排序和容器，56 行多态、强制转换和 #type，57 守卫、or 绑定
和四十标签分派，58 模块边界），多文件工程一个（variants，.mli
里的变体类型加跨文件的 #Tok.t），未捕获两个。旧的多态变体拒绝
负例现在合法，换成 hash 碰撞，另加 lazy 拒绝负例。证据在
test/last-run.txt。

lazy 我探过，决定单独一节，没塞进这一节。探针看到的面不小：未求
值 tag 246 包闭包，求值后变 tag 250 forward，from_val 可能是直接
值；异常只跑一次但 is_val 仍是 false，递归 lazy 抛 Undefined 说明
要 blackholing；结构 compare 不触发求值却给出非平凡的序，运行时
compare 要为它加特例。形状、记忆化和比较三件事绑在一起，值得
自己的语料。

欠账照旧记：16MB arena、环值、函子、对象。开工查过中继，59897
之后没有新消息，bear 的 256MiB 扩容还没落地，按原序做了，没停线。

下一节建议 lazy，然后函子单独立节；扩堆等真挡路，标准库之前要
解决。

## 第十三小节：lazy（完成）

表示照本机 lazy.ml 和 camlinternalLazy.ml 的形状，每个状态转换先用
Obj 探过。悬置是 tag 246 一字块装 unit 闭包，forward 是 tag 250
一字块装算好的值，别的任何形状本身就是值、已经强制过。force 住在
运行时里，模式、Lazy.force 和 Lazy.map 共用同一套 blackholing：跑
计算之前先把闭包换成一个抛 Lazy.Undefined 的闭包，计算强制自己就
撞上它，抓住自己的 Undefined 还能照常给出值。成功把结果写回同一块、
只改块头的 tag 位，别名因此都看得见，闭包引用直接丢掉，arena 里不花
钱，将来的 GC 也正好想找到这个状态。异常靠存一个重抛同一异常值的
闭包记住，物理上是同一块，所以计算只跑一次、is_val 仍是 false；
force_val 不记，blackhole 留在原地，第二次调用因此答 Undefined，
和原版一样。

探针最要紧的收获是关键字不总是造悬置，而且这件事可观察。标识符、
常量、函数和常量构造子本身已经是值，lazy x、lazy 3、lazy (fun ...)
和 lazy None 出来就是强制过的；带参数的构造子、多态变体标签、元组、
数组全都悬置，看着再常也一样。现成值在类型排不掉 float 或另一个
lazy 时还要 forward 包一层，不然裸的 tag 253 块进多态数组会被读成
浮点数组元素。类型变量和抽象类型因此要包，已知的列表、记录、变体
和函数类型不包，语料用物理相等锁这条线。Lazy.from_val 在运行时按
tag 判，照 lazy.ml 原样。

比较从来不触发求值，序就是底下块的序，我整表探过才写。forward 在
compare 里透明，链也跟，强制过的 lazy 因此按它的值比，NaN 的两种
语义都还在。悬置就是它的 tag 246 块：排在立即数和列表后面、字符串
和浮点前面，两个悬置会撞上里面的闭包并按原版消息拒绝，同一个悬置
和自己关系比较也拒绝，只有 compare 的同字短路答 0。运行时为此只
加了一个跟随 forward 的入口循环，其余规则本来就在。

递归组学会了 lazy 绑定。悬置块先占位，函数、thunk 和 lazy (fun ...)
里的函数统一建闭包、统一回填组内捕获，所以流的尾能提流自己，互递归
的流、函数和 lazy 互相提也都活。普通循环数据照旧拒绝，装着 lazy 的
元组提自己也算在内，那是通用回填的欠账。原版拒绝 let rec x = lazy y，
探过，不用我们发明。lazy 参数不是简单模式，所以它结束参数组，部分
应用会先强制它，语料锁着这个时机。

Lazy 模块在 4.14.1 里很小，这一节做全了：force、force_val、from_fun、
from_val、is_val、map、map_val 和三个 deprecated 别名。from_exception
在 4.14.1 里根本不存在，官方类型检查器说 unbound，负例锁的是官方
诊断，我们不发明新版本的 API。Undefined 占了共享缓冲里新的一字，
存的名字是探到的 CamlinternalLazy.Undefined，原版未捕获时也这么打；
空数组和蹦床区整体后移一字。

读数：109 passed、0 failed，原有 102 项没退。新增语料四个（59 形状、
现成值和物理相等、容器，60 异常记忆、force_val、blackholing，61 模式
顺序和流，62 比较整表），多文件工程一个（lazy，.mli 里的 lazy 加跨
模块共享记忆），未捕获两个。旧的 lazy 拒绝负例换成 from_exception
的官方诊断。.sa 快照因缓冲后移和 lazy 运行时故意重新生成，diff 核过
只有这些和随之的编号变化。证据在 test/last-run.txt。

欠账照实说。原版 GC 会把 forward 缩短成值本身，时机取决于分配，
我们的 arena 从不缩短，所以强制过的 lazy 和它的值做物理相等在原版
本来就不是稳定的可观察行为，语料不锁这一条，GC 那节再对齐。16MB
arena、环值、函子、对象照旧。开工和收尾都查过中继，bear 的 256MiB
扩容还没落地（59929 又确认过），按原序做了，没停线。

标准库路线用户已经定了：OCaml 标准库映射到 sa_std 标准库，不在我们
的运行时里从零重造。标准库阶段以映射加薄适配层为主，语义对不上的
地方才自己补，比如真异常和求值顺序、4.14.1 的值布局和字符串表示、
string_of_float 的精确格式化。盘点已经出来了
（komodo-evidence/sa-std-mapping.md），结论是映射路线成立，但 sa_std
承接的是系统面和字节面，值面没有对应物：ocaml-sci 后端内置 1378 个
extern，.sa 里声明一行就能用，Sys 大半、文件 IO 下层和数学直映射，
String/Bytes、Buffer、Random 薄适配，List、Map/Set、Hashtbl、Printf
和 float_of_string 自己写，或者先试编官方源码，List.ml 不碰 external，
我们的模块编译可能直接能编，标准库节先试这个。硬上限记在这里免得
语料绿着错：bytes_buffer 64KiB 不扩容，idmap 键限 i64 且最多 16 张表
还没迭代，parse_float 非法回 0，fd_open 和 signal 是罐头桩。头号探针
是 sa_fs_file_read，读代码疑似回 0 不回字节数，channel 缓冲设计等它
的答案。sa_std 缓冲和 OCaml 堆抢同一个 16MiB arena，bear 的 256MiB
扩容最好在标准库前落地，我在这一节汇报时跟它对时间。这一节的流形状
就是 Seq 适配要用的底。

下一节我建议函子。它是剩下语言面里最大的一块，要把编译期的模块表
变成运行时块，Map 和 Set 又都挡在它后面，所以标准库阶段之前躲不开；
对象命中率低得多，排在后面。扩堆等真挡路，标准库之前要解决。

## 第十四小节：函子（完成，递归模块和一等模块共用同一块）

普通模块没动。展平对它们本来就是对的，所以这一节没有推翻
槽位表，只是让模块表能说出一个词住在哪：共享缓冲的槽位、
运行时块的字段链，或者当前函数的寄存器。槽位成了"基址是缓冲、
字段链为空"的那一种，普通工程发出的 load 和从前逐字一样，
.sa 快照逐字节没变，这是这节最值得说的读数之一。

函子是一只普通闭包，从参数块到结果块，建在定义点、捕获函数体
提到外面的东西。块是 tag 0，字段是签名导出的运行时项按签名序，
值、异常和子模块都在内，和原版形状一致。函数体在运行时上下文里
生成，所以两次应用什么都不共享：ref、lazy 和异常标识每次都是
新的，副作用每次都跑，两个应用的异常互不相认。求值顺序探过才
写的，参数先于函子表达式，G(A)(B) 先跑 B。参数按名字取字段
物化，额外值和乱序都落成承诺的布局；约束承诺的布局和函子自己的
不同时，包装闭包双向转换，结果签名藏字段和重排、参数签名承诺
更多，两种方向语料都锁了。

运行时块绑定标识符这件事是整节的枢纽。自由变量分析知道哪些
模块标识符是运行时词，所以提到 X.foo 的闭包捕获 X 块本身，
提到展平模块的闭包什么都不捕获。局部模块因此只是绑到标识符的
块，尾位置还保得住，两万轮每轮建模块的循环栈是平的。一等模块
是包签名承诺的那个块，进列表、过函数、模式解包、with type 都行，
两次解包同一包共享状态，因为它本来就是同一块。递归模块先把块
建出来、字段填空词，函数体按即时依赖排序（原版也重排，探过），
没人存过的字段抛 Undefined_recursive_module，不会把空指针交给
程序后面。递归函子的闭包落在自己的词里。

异常显示名逐形状探的：F(X).E、嵌套参数叠起来，单元函子和局部
模块把名字重置成裸的 E，子模块也一样，未捕获语料锁了两种。
跨文件函子还顺带挖出一个工程驱动的真 bug：没接口的单元会把自己
的 .cmi 写在原版那份上面，后面提到它的 .mli 记的是原版摘要，
工程当场不一致。现在没接口的单元写到别处，每单元前清 Env 缓存。

读数：117 passed、0 failed，原有 109 项没退。新增语料五个（63
Map 形状和应用作参数，64 生成性、顺序和捕获，65 柯里化、高阶、
with、include、open 和约束包装，66 递归模块，67 一等模块），
多文件工程一个（functors，.mli 里的函子签名加跨文件两次应用，
计数器证明状态独立），未捕获两个。旧的四个拒绝负例现在合法，
换成参数签名不匹配、函子里的 external、别名到外部库和类。
证据在 test/last-run.txt。

欠账照实说。互相别名函数的那种递归模块环（A.f = B.g 同时
B.h = A.f）原版能初始化，我们会抛 Undefined_recursive_module，
因为原版的递归绑定比即时依赖排序更细；Undefined_recursive_module
里的位置我们报使用点，原版报外层递归绑定。对象、环值、external
和外部库链接照旧。这一节没撞到后端缺口，闭包和块的原语都够；
bear 的 256MiB 扩容已落地（59949），复测线在独立目录跑，本节
没中途换后端。

下一节我建议进标准库阶段，先试编官方源码（List.ml 这类不碰
external 的），因为 Map/Set 挡着的函子现在通了；对象命中率低，
排在标准库后面。切换 256MiB 后端的建议等复测线读数，标准库
语料上规模之前最好切完。

## 第十五小节：标准库阶段一，试编官方源码加纯值面（完成）

核心问题先答：能。List.ml 这类官方 4.14.1 源码我们直接编得动，
而且这成了标准库阶段的主映射方式。官方源码就在本机工具链里
（/usr/lib/ocaml/*.ml），seq、list、option、result、queue、stack、
bool、int、char 加 camlinternalAtomic 十个文件未改一字 vendored
进 stdlib/，出处和许可证写在 stdlib/README.md。程序提到哪个
模块，驱动就扫 Typedtree 里的 Stdlib.<Module> 路径、闭包依赖、
把那几个单元排在用户单元前面初始化；没提到的不进程序，快照
因此只涨了运行时那部分。用户代码照旧对原版 .cmi 类型检查，
签名和诊断都是官方的；vendored 单元单独类型检查，值在使用点
按名字解析。用户自己有同名单元就遮蔽 vendored 的，和遮蔽原版
模块一个道理。别名、open、include、ListLabels、一等模块打包
List 都走普通模块表，语料 72 锁着。

试编撞到的缺口分类如下，没有大缺口。原语缺口三个：@ 运算符
原来根本没有（List.append 就是它），补了迭代版运行时 append，
右表共享；Sys.backend_type 这个值没有，补成 Other "ocaml-sa"，
诚实形状，vendored List 拿它选 init 阈值，小栈分支对我们是
真的，程序打印它会和原版 Native 不同，这是记录在案的偏差；
string_of_int 没有，补上。语言面缺口一个：external 声明原来
响亮拒绝，现在 external 是普通值，闭包体是原语表里它点名的
那一行。原语表从这节起数据化，一行一条（名字、arity、降级），
external 原语和模块原语共用形状，Fun.const/flip/negate 是表里
的模块行；旧的 String/Bytes/Array 面还在 match 里，系统化那节
迁进表，不让两套长期并存。表里现在有 %identity、%eq、整数
算术全家、%bytes_unsafe_set、caml_create_bytes、caml_format_int、
caml_obj_truncate。caml_format_int 是新写的运行时，格式探过：
宽度、精度、进制、# 前缀、无符号按 63 位掩码；原版给字面量
后缀插 l 的 bug 不复刻。Fun 没 vendored，它的源码要 Printexc
注册打印机和带回溯重抛，那是后面的节；id/protect/const/flip/
negate 在原语表里齐了。Seq 依赖 CamlinternalAtomic，vendored
了，它的 %eq/%ignore 进了表。Map/Set 还没做，负例锁着拒绝，
它们等自己的节（官方源码加函子，形状已经通了）。

施工里挖出一个真 bug：vendored 单元在用户单元之后类型检查会
搅乱用户 Typedtree 已经拿着的 ident stamp，函子工程里 Char
一进来 Key.compare 就解析不到。现在有 vendored 单元时用户单元
在它们之后重新类型检查一遍，顺序和原版链接一致；第一遍只为
扫引用。

验收升级了。test/stdlib_sweep.py 从原版 .mli 枚举这九个模块
声明的全部 231 个值，每个给一个样本表达式，生成一个程序，
原版和我们逐行比：231/231 全对，覆盖 231/231。sweep 进了
run_tests 门禁，读数每次都打。语料新增五个（68 List、69
Seq/Option/Result、70 Queue/Stack、71 Int/Char/Bool/Fun、
72 别名面），负例 n5 换成 Map、n24 换成 Sys.getenv。读数：
123 passed、0 failed，原有 117 项没退；快照因运行时故意变大
重新生成，diff 只有新运行时函数。证据在 test/last-run.txt。

后端状态：bear 的 fd/time/errno/sai 签名表已落 b9823e2（60022），
arena_alloc 还在做（60035），提交号没到，本节全程旧后端
16MiB，语料规模压住了。提交号一到就按 59998 切 ocaml_alloc
一处、新后端重跑全量加 40 万 cons。标准库其余单子（signal
后置）按 bear 排队走。

下一节建议 String/Bytes/Array 系统化加 Buffer：官方 string.ml
和 bytes.ml 碰 external 的密度高，适合原语表加 sa_std 字节
原语（memcpy/memcmp、搜索）映射，顺带把旧 match 迁进表；
Printf、Hashtbl、IO/Sys 在它后面，IO 那节接 bear 的 fd 出口。

## 第十六小节：标准库阶段二，String/Bytes/Array 系统化加 Buffer（完成）

四个模块全是 vendored 官方 4.14.1 源码，string.ml、bytes.ml、
array.ml、buffer.ml 连同它们依赖的 uchar.ml 未改一字进了 stdlib/。
所以 Array.sort 是官方堆排、stable_sort 是官方归并、Buffer 是官方
自倍增、split_on_char、trim、add_substitute 和 UTF-8/16 编解码全都
不是我写的形状，是原版自己的。旧的手写 String/Bytes/Array/Char
match 分支整段删掉了，external 全进原语表，一行一条，现在只有一套
机制：安全和不安全的字节与数组访问、int16/32/64 的多字节访问加
字节交换、caml_make_vect、caml_array_sub/append/concat/blit/fill、
Floatarray 全家、caml_blit/fill/equal。边界检查放在调用点而不是
运行时哨兵，因为 64 位加载的每个字都是真答案，没有哨兵可用。

sa_std 映射前先探了针，读数记在这里。memmove 重叠两方向都对
（abcdef 前移得 cdefef、后移得 ababcd），memcmp 符号对但回的是
字节差而不是 ±1，第一次接进来就把 compare 的 1 变成了 158，旧语料
当场抓住，现在归一符号。sa_string_index_of 边界也探了（空针回
from、越界和负 from 回 -1、针长于干草回 -1），但官方 String.index
是找字符不是找子串，vendored 源码根本用不上它，我没为映射而映射。
growvec 是固定预留加超限 panic，data_ptr 稳定、len 和 capacity 都对，
但 Buffer 的大小事先不知道，官方自倍增才是对的后备。字节拷贝、
填充和比较底下现在走 memmove、memset、memcmp。顺手修了一个旧洞：
Bytes.create max_int 以前会撞 arena，现在按 Sys.max_string_length
抛真 Invalid_argument。

Buffer 逼出了 channel 的最小形状，因为 buffer.ml 里有 add_channel
和 output_buffer。stdin/stdout/stderr 是 sa_io 句柄字，output 走
sa_io_write_all 是真的，input 走 sa_io_read，而探针证明它用 recv，
对管道和重定向文件回错误，所以重定向的 stdin 现在读起来像 EOF。
bear 的 sa_fd_read 已在新后端 b9823e2，IO 那节切后端时接它；这一节
不假装输入已经通了。另一个后端缺口是单函数 10000 指令上限
（FnSizeLimitExceeded）：sweep 的 main 一度有 14926 条指令被拒，
sweep 分块绕开了，但真程序的大 main 会撞同一面墙，单子发了 bear。

验收：sweep 扩到这四个模块加 Array.Floatarray 子模块的全部 .mli
值，497/497 覆盖、497/497 和原版逐行一致（原来是 231）。create_float
在原版回未初始化内存、我们回 0.，语料先写后读，这是原版未指定
行为上的记录偏差。新增语料两个：73 锁异常消息、Labels 和别名面、
重叠 blit、unsafe 转换的物理共享；74 用 5000 元素验堆排和归并的
序与稳定性、浮点排序、Buffer 万次增长和 substitute。五个旧拒绝
负例现在合法，换成 Printf、Hashtbl、Random、Digest、Marshal。
读数：125 passed、0 failed，原有 123 项没退。快照故意重新生成，
因为快照程序用 Array，现在会把 vendored Array 和 Seq 一起拉进来，
3264 行涨到一万五千多行，这正是 vendoring 的真实代价，我没把快照
程序改小来藏它。代价也体现在门禁时间上，全量约 52 秒。

后端状态没变：bear 的 arena_alloc 提交号开工时还没到（中继最新到
60085，60035 说在 arena-wt 进行中），本节全程旧后端 16MiB。提交号
一到就切 ocaml_alloc 一处、新后端重跑全量加 40 万 cons。

下一节建议 Map/Set 加 Hashtbl，或者先 IO/Sys。Map/Set 是官方源码加
函子，形状已经通了；Hashtbl 要自己实现 caml_hash，因为哈希值可观察；
IO/Sys 等 arena_alloc 切新后端后接 fd 出口最顺。Printf 仍是最贵的一块，
我排在这两节之后。

## 第十七小节：Map/Set/Hashtbl/Random/Digest，加前端函数拆分和 arena_alloc（完成）

map.ml、set.ml、hashtbl.ml、random.ml 未改一字 vendored。Hashtbl 的官方
源码只有一个 external，就是 caml_hash，所以桶结构、resize 时机和迭代序
都靠 vendoring 免费拿到，硬活全在哈希。caml_hash 先写成 Python 模型对
本机 4.14.1 逐值验过（定向 1516 组参数、随机共享/环图 9600 组、真实值
186 组），再翻成 SA 运行时：MurmurHash3 的 MIX 和 fmix32、广度优先
256 队列、count 在循环头检查、浮点归一 -0. 和所有 NaN、自定义块按
tag 分路。Hashtbl.hash 的数值和原版逐值一致，非随机迭代序直接比不排序，
randomize 之后只比功能。闭包哈希含代码地址，跨实现不可复现，sweep 不打
它的具体值，注释写了为什么。这一节还挖出一个旧 bug：全序 compare f f
原版回 0，我们先查 closure tag 而抛异常，现在 total 且同字先回 0，
关系比较没有这个捷径，f = f 仍抛、[|nan|] 同指针仍不等。

Random 是官方源码，init 42 的序列和原版一致，播种走 Digest。Digest 的
MD5 本体映射 sa_std 的 sa_md5（28 个向量对 hashlib 全对），十六进制面是
薄适配；channel/file/input 还没做，sweep 如实列 uncovered，负例锁
Digest.file 拒绝。Sys.getenv 接 sa_env_get，未设和设为空串分得开。

函数大小按用户纠正的口径在前端拆，不靠后端抬上限。实测旧 sweep 里
2149 个函数只有两个超过 2000 行：main 8896 行，因为所有 vendored 单元
都初始化在 main 里；还有一个 Uchar 的 UTF-8 解码函数 2024 行。现在每个
单元在自己的初始化函数里跑，单元内按结构项分块、环境寄存器经堆块携带；
表达式和剩余 match case 超过行预算就 outline 成闭包，尾位置走蹦床保常数
栈，异常走同一条返回通道。深算术链要靠预测而不是预算，因为它先降到叶子
才开始发指令。拆不下去的形状（单个巨大模式、巨大字面量这类）在前端响亮
报错，不把后端必拒的函数交出去。门禁 test/fn_size.py 测这一跑生成的每个
.sa：28652 个函数、107 个文件，最大 1704 行，上限 2000。后端 47b6f6a
的阈值和 sci 对不上：referee.ml 是默认一百万条指令才报错、没有警告，
sci 是 2000 警告、5000 报错，已在中继请 bear 校准，并收回抬上限的请求。

后端切到 bear-ocaml-asm 47b6f6a。ocaml_alloc 一处从 alloc 加释放根换成
arena_alloc，其余分配调用点不动；堆从 16MiB 变成 256MiB。40 万 cons
输出 400000 和 80000200000，约 0.9 秒。arena 耗尽仍然一声不吭退出 235、
没有诊断，这条发了 bear，它比容量本身更值得先修。

读数：130 passed、0 failed，原有 125 项没退。sweep 691/691 和原版逐行
一致，覆盖 691/694，缺的正是 Digest 的文件三件。语料新增 75 到 78：
Map/Set 真程序、Hashtbl 词频和倒排索引加 2228 绑定的 resize、Random
洗牌和 Digest 清单、以及一个专门撑爆函数的语料（三百句顺序、二百 case
的 match、深算术链、十万次尾循环）。快照故意重新生成，16347 行。

下一节建议 IO/Sys：新后端已经在手，sa_fd_read/write/close、errno 和
CPU 时间都在 b9823e2 里，重定向 stdin 读起来像 EOF 这个已知偏差能一并
修掉，Digest 的文件三件也顺手补齐。Printf 在它之后。

## 第十八小节：标准库阶段四，IO 和 Sys（完成），加 hello 示例

channel 是真的了。核心决定是把有 OCaml 语义的那层写成 ocaml-sa 自己
编译的第一个运行时单元（源码嵌在 bin/main.ml 里），SA 侧只留一小把裸
fd 和系统原语桥，下层映射 bear 的 sa_fd_read/write/close、
sa_std_fs_open_options 和 sa_last_errno。开工前两份探针先行：一份摸原版
4.14.1 的怪癖，一份摸 sa_std 出口的坑（sa_fs_file_read 扔字节数、
exec_capture 大输出死锁、spawn 的 argv 暂存区约 7.9KB 不查界，证据在
komodo-evidence 的 io-sys 和 io-sys-stock 两个目录）。

语义上对齐的面包括：65536 全缓冲（stderr 也不无缓冲）、output_char
恰好满不冲而 putblock 填满立刻冲、input 只给缓冲里的东西（要 65535 会
得到 65535、1、65535、1）、管道 pos 从 -1 起算、seek -1 假成功、
append 的 pos_out=0、close 两次静默、关后零长度操作可用、/dev/full
的 flush 保留数据、未捕获异常时未关文件和 stdout 都在、at_exit 用原版
自己的闭包链形状（handler 抛错第二趟继续、晚注册的 handler 这趟不跑）。
重定向 stdin 读起来像 EOF 的已知偏差修掉了，语料真喂管道和重定向文件。

Sys 做了大半：argv、executable_name（/proc/self/exe）、getenv、
getcwd/chdir、文件存在性、目录、删除、重命名、mkdir/rmdir、readdir、
CPU 时间、command、exit 和全部常量。4.14.1 的 Sys 没有 setenv，所以没
发明这个接口。错误走真 Sys_error，errno 从 sa_last_errno 取，文案按
glibc C locale 拼，带路径和光 strerror 两种形状、NUL 路径合成 ENOENT
都按探针。Sys.command 走 spawn 加 wait_raw，信号杀死回 255，它不 flush
任何东西，子进程输出真的排在父进程缓冲前面；长命令超过 7000 字节响亮
拒绝，因为后端暂存区不查界，20000 字节会让父进程段错误，这条发了 bear。
signal 的 handler 没有后端出口，Sys.signal/set_signal/catch_break 响亮
拒绝，28 个信号常量逐个真比。Unix 库不在本节。

Digest.channel/file/input 补齐了，负长度读到 EOF、短读保留已消费状态。
filename.ml、in_channel.ml、out_channel.ml 未改一字 vendored；Filename
的临时文件名需要一处 Printf.sprintf，所以前端只拦截字面量格式的窄子集
（%s %c %B 和整数家，未知规格响亮拒绝），完整 Printf 仍是下一节。

验收新增 test/run_io.py：52 个程序展开 108 例，每例在两个独立临时目录
分别跑原版和我们的二进制，比 stdout、stderr、退出码和整棵目录树产物，
stdin 有管道、重定向、空、关 fd 四种喂法。结果 107 passed、1 known-fail、
0 failed；唯一 known-fail 是刻意的，runtime_parameters 的 l=0 是原版
native 的值，harness 裁判 ocamlc 字节码说 1048576，我们是 native 二进制
就保留 native 值。harness 第一轮抓到 8 个真 bug，最严重的是写已关闭
channel 会死循环、越界写甚至 segfault，全部修掉并摘了标记。sweep 扩到
Sys、Filename、In_channel、Out_channel 和 Stdlib 的 IO 节：884/884 行和
原版一致（882 例），覆盖 882/891，未覆盖 9 个逐个写了理由（backend_type
刻意偏差、信号 handler 三件、Marshal 两件、read_float 两件、Immediate64）。

examples/hello.ml 进了仓库和门禁：List.iter、List.fold_left 和
String.length 都在，一条命令编出来跑，输出和原版逐字节一致，README
写清了命令、输出和 .sa 的位置。

读数：132 passed、0 failed，原有 130 项没退，新增的是 hello 和 IO
harness 两项门禁。fn-size 测了 47386 个函数、109 个文件，最大 1704 行，
上限 2000。快照因运行时故意变化重新生成。全量输出在 test/last-run.txt。

后端状态：bear 的 fn-size 校准和 arena 耗尽诊断已合入 bear-ocaml-asm
4f3e917（中继 60301，511 passed），但我还没复测——VM 替换先把 OCaml
工具链弄没了，重装回来之后，那批新拉取的后端代码又被执行风险检查拦下，
要用户明确放行才能构建运行。本节全程仍用 47b6f6a，复测三项（超 2000
警告、超 5000 报错、Array.make 50000000 0 耗尽诊断）等放行。给 bear 的
新缺口：spawn 的 argv 暂存区查界扩容、build-asm 随程序规模递归会爆
8MB 栈（5.2MB 的 .sa 就 Stack overflow，sweep 现在给 64MB）、chdir 和
exists 写 errno、跟随链接的 stat、信号处理整体。

下一节按用户确认的顺序是 Printf，然后 GC。Printf 要做真格式化：
CamlinternalFormat 那套、%f 的精确浮点、%a/%t、格式串当值传递，窄字面量
通道到时候退役。

## 示例集（2026-12-17，f368588 + 2a3f68a，已推）

examples/ 从只有 hello 变成每块已支持功能一个真程序，加用户点名的
递归变体解释器 expr.ml 和一行管道 CLI。每个示例进门禁，在独立
目录和原版对拍 stdout、退出码和整个目录；README 有索引和如实的
还缺清单，.sa 不进仓库（一条命令生成，没死代码消除前几万行）。
管道 hello 撞出真缺口：右手是函数字面量时类型检查器不改写 |>，
现在 |> 和 @@ 按原版顺序求值、尾位置走 trampoline，弃用的 & 和 or
同批补齐。151 passed。

## Printf、Format、Arg 和浮点解析（2026-12-17，未提交）

勘察说 GADT 风险已解除，实际也正是如此：格式字面量到手已是构造器
树，camlinternalFormatBasics、camlinternalFormat、printf、format、
arg 五份官方源码未改一字编进来，我们只补底下 C 形状的转换原语。
原语写在编译器内嵌的 OCaml 运行时单元里，SA 里那份 @ocaml_format_int
删了；整数四种位宽共用一份，浮点数字来自精确十进制展开、ties to
even，%h 读位型。形状外的格式响亮拒绝，Uchar 的 %04X 没被收紧误伤。
窄 sprintf 拦截退役，^^、string_of_format、format_of_string 补齐，
扫描认顶层 CamlinternalFormat 家和 ^^。

可扩展变体放开了。底下机制本来就通用，删拒绝就够，但单独验过
type Format.stag += Bold | Color of int | RGB of {r;g;b} 跨单元。
顺手修了两个真 bug：function String_tag s -> ... 的扩展标识符以前
不算捕获（vendored Format 第一个撞上），单文件 buffer.ml 以前会把
vendored Buffer 遮蔽掉。

验收：test/printf_matrix.py 生成程序对拍，6774 个转换用例加 7700 个
浮点位型乘 27 种格式共 207900 例，6136114 字节和原版一致。矩阵必须
分块跑，因为没 GC 时二十万次格式化会耗尽 256MiB arena 退出 235；
这是真实限制，记在这里而不是把矩阵缩小藏起来。语料 80/81 盖
channel 和 Buffer 的脸、%a/%t、子格式、坏转换的延迟异常、盒子断行、
tabulation、几何和 stag。sweep 扩到 Printf、Format、Arg 全面，
1066/1066 行一致，覆盖 1064/1071，未覆盖只剩 backend_type、信号
三件、Marshal 两件、Immediate64。

CLI 语料单列：6 个程序（wc、日志过滤、CSV 汇总、目录清单、文本
替换、词频），首次编过 2 个，缺口两类——Arg 没 vendored、
float_of_string 没有正确舍入解析。两个都修了：Arg 只想要 Printf；
浮点解析写了精确版，十进制数字成大整数、一次精确除法决定舍入，
十六进制、下划线、inf/nan、次正规边界都盖，600 次 %.17g 往返
位型不变。修完 6/6，14 次运行在沙盒里和原版比 stdout、stderr、
退出码和整个目录，0 失败。wc 和 CSV 的自包含版进了 examples，
旧示例也美化成 Printf 写法，用户 hello 行原样进 hello_printf.ml。

已知偏差：格式树每次求值新分配，物理相等和原版不同；Scanf 留
下一节（parse_format 已编进来）；acosh 一家没后端出口，响亮拒绝。
后端默认切到 4f3e917，全量门禁没红。scripts/setup-toolchain.sh
写了 OCaml 4.14.1 + dune 3.14.0 的安装，apt 只用 Azure 源。
快照因运行时故意变化重新生成。

读数：161 项门禁（160 过加快照路径修正后单验，见 test/last-run.txt
注记），fn-size 92855 个函数、144 个文件，最大 1704 行，上限 2000；
IO 107 passed、1 known-fail。

## GC（2026-12-17）

不移动 mark-sweep，收集只在 ocaml_alloc 或显式 Gc 调用里发生，单线程
停世界。不移动是承重的选择：物理相等、sa_std 存的地址、闭包里的代码
指针都不用写屏障就能保持为真，代价是碎片，用合并空闲链表和按存活集
长堆来付。堆是一段 PROT_NONE|MAP_NORESERVE 预留（默认 2GiB 上限），
从底部 mprotect 提交，所以堆成员判断是一次范围比较。块是偶数字
（块头加字段，字段偶数时一个余字），块头因此 16 对齐，切分余料永远
能用，sweep 是步长来自块头本身的线性走。对象起始 bitmap 一字一位：
根槽位置精确、内容保守，浮点位型可能长得像堆地址，只有 bitmap 能
分清对象起始和块中间。字段走同一道校验。

根来自影子栈，不扫机器栈。emit 是全部发射点的唯一出口，镜像就住在
那里：load、call 结果、add x 0 复制这三条能带进堆值的路全镜像，已知
标量跳过，不认识的形状默认镜像，代码指针和 f64 数学出口点名排除。
蹦床在 call_indirect 前后保存恢复栈顶，所以普通返回、尾蹦床和异常
返回通道都不用专门弹帧，生成的几千个 return 一个没动。手写运行时
跨分配或跨用户代码的函数自己压小帧（apply、lazy_force 的原闭包、
lazy_map 一家、list_append、matrix、argv、readdir），test/gc_gate.py
机械地守这条纪律：分配两次、循环里分配或跑用户代码却没压帧的运行时
函数直接让门禁红。共享缓冲按真实布局扫，不当它伪装的 tag-0 块；
make_bounce 现在整块填成立即数，参数区按 count 无条件扫、消费后清零。
init 块不走蹦床，main 在每个 init 调用前后做蹦床的活。

施工中最值得记的 bug：镜像判 load 的后缀长度写错一位（" as i64" 是
7 个字符不是 8），所有 load 都没镜像。普通门禁全绿，压力语料在毒值
模式下立刻崩了 Map 和 lazy，这正是毒值存在的意义。OCAML_SA_GC_EVERY=1
每次分配都收集，是后来定位用的，现在留作门禁工具。

验收读数：164 项门禁（163 过加快照路径修正后单验；快照因收集器、镜像
和预算收紧故意重新生成，diff 核过全是这些）。Printf 矩阵不分块一个
进程跑完，181 次收集，6135506 字节和原版一致——分块就是没 GC 时的
绕法，现在退役。压力语料 test/gc/ 八个程序在 1MiB 封顶堆加毒值下和
原版对拍（growth 从 512KiB 长），churn 1310 次收集、lazy 779 次、
tables 104 次；15 个关键旧语料（28、29、32-36、lazy 四例等）每次分配
都收集重跑全对。sweep 1066/1066，IO 107 过 1 known-fail，fn-size
109003 个函数、最大 1589 行（镜像计入行数，预算从 1150 收到 850，
预测系数相应上调；sweep 先撞出一个 2242 行的函数才调的）。

性能如实说，第一版不快。hello 1.0ms 对关 GC 0.8ms；churn 默认堆
15.3s、1MiB 封顶 15.3s、关 GC 9.1s，1310 次收集暂停中位 0.68ms、
最长 1.97ms、总计 0.9s，所以大头不在暂停，在分配快速路径的几次调用
和空闲表复用上；tables 0.95s 对 0.43s。标记和 sweep 每字段每块都是一次
函数调用，内联校验和位图操作是明显的下一刀，但正确性先行。

Gc 表面：stat 先收集再给真读数（一个堆，所以 minor 和 promoted 是零，
不是造的数），quick_stat、counters、allocated_bytes、minor/major/
full_major/major_slice/compact 都是真的（compact 只能收集，不移动的
收集器没什么可滑到一起，compactions 保持零）。finalise、alarm、
get/set 响亮拒绝：终结器静默不跑比拒绝更糟，没关的输入 channel 因此
漏 fd 到进程结束，如实记着。Weak 还没做。耗尽先收集、不够长堆、最后
带读数响亮报错退出 2，不再有静默 235；环境变量启动读一次，写错点名
报错。自尾调用的临时量会多留一轮，第一版接受。保守机器栈扫描对照
没做：后端不给栈界，毒值模式抓漏根比猜范围诚实。

后端缺口一个，去了中继：ocaml-sci 对整个 .sa 递归，文件过约 18 万行
就在默认 8MiB 栈上溢出，镜像让这变成日常（矩阵撞上的）。compile.sh
先 ulimit -s 加大绕着，复现和读数发给 bear 了。

## Marshal、Weak、终结器和发包（0.1.1）

Marshal 是真的互通，不是自洽：test/marshal_interop.py 里我们和
原版 4.14.1 写出的流各 576,792 字节且逐字节相同，四种读法
全一致，29 项检查盖内容、物理共享和环。闭包能在同一个
ocaml-sa 程序里往返调用；原版读我们的闭包字节以 unknown
code module 响亮拒绝，这条边界写实，不冒充跨程序闭包。
未知 custom 块同样响亮拒绝。

Weak、Ephemeron、Gc.finalise / finalise_last / finalise_release
和 alarms 接进了现有标记器，官方 weak.ml、ephemeron.ml、
marshal.ml、obj.ml 未改一字 vendored。语料 84/85/86 和原版
对拍，GC 压力语料在 1MiB 封顶堆加毒值下一致，终结器和
weak_cache 都进了压力集；没关的输入 channel 漏 fd 那笔账还了
（60 次 open 后剩 4 个 fd）。示例 marshal.ml 读回带环图仍是
同一批块，weak_cache.ml 冲刷 2000 个临时键后只剩 5 个保活条目。

sweep 扩到 Marshal/Weak/Ephemeron/Obj/Gc：1283/1283 行和原版
一致，覆盖 1281/1295。未覆盖逐个写了理由，Obj.Closure.info
是字节码裁判和 native 的差别，我们和原版 native 一致。

代价如实说：Marshal 运行时编在每个程序里，快照从 47,999 行
涨到 61,527 行。拆分不做，死代码消除那节正面处理它，届时
示例的 .sa 也会瘦下来。快照已故意更新。

发包口径落地：0.1.0 是 GC 节基线已发 GitHub release，本节
0.1.1。VERSION、--version、CHANGELOG 齐了，以后每节特性或
改进递增 0.1.x。GitHub Actions CI 上线，干净 runner 装
4.14.1、构建钉住 4f3e917 的 bear 后端、跑全量门禁；后端
钉住是有意的，升级是一次带复测读数的提交。

方向按真目标 ococ 重排（27 万行 opencode 复刻，没有对象、
GADT、PPX、Bigarray、Dynlink，第三方只有 notty）：Unix 全表面、
死代码消除、Scanf 并行写，Threads 先和 bear 对线程原语接口，
对象和环值降级。纯模块子集试编（json/qr/x25519 加 lion 测试）
时机已在中继和 muse 对。


## Unix（0.1.2）

Unix 线基于 8bcb4b9 写成，合并到 Marshal 基线 82e1f23 发
0.1.2。bin/main.ml 三方合并三处冲突，都是两边各加一段列表
（单元表、原语表、运行时 external），全保留只修终结符。
覆盖面和偏差见 docs/UNIX-RESULT.md，给 bear 的出口单见
docs/UNIX-BEAR.md：SIGPIPE 启动忽略第一，fork/exec/waitpid/kill
第二，spawn stdio/环境/查界第三，原始套接字加 errno 第四。
bear 的 SIGPIPE 单元合并时还没提交推送（中继 62565），fork、
信号 handler、termios 出口都没落地，所以这节全是响亮拒绝或
如实记录，没有假装。接线补了 Unix 线没做的部分：run_unix
二十例进全量门禁，语料 87_unix，负例 n5/n20/n22 换成仍拒绝
的形状（catch_break、第一类模块内联签名、Unix.map_file），
examples 的 stock 参照带 unix.cma，unix_server 的临时端口和
本地时间归一化后逐字节比，CI 装 sqlite3。合并撞出一个真 bug：
compile.sh --project 无条件 -I +unix，Debian 扁平布局下
ocamldep 直接拒绝，六个 project 例全挂；改成目录存在才加，
第一轮门禁 167 过 7 挂（另加一例编辑竞态）就是它。

读数：全量门禁 174 passed、0 failed，21 分 11 秒，证据
test/last-run.txt。内含 unix 19 过 1 known-fail（双向管道）、
io 107 过 1 known-fail、sweep 1283/1283、Printf 矩阵逐字节
一致、Marshal 双向 576,792 字节一致、GC 根门禁 193 个运行时
函数、fn-size 151,467 个函数最大 1589 行。84_marshal 本轮在
10 秒门禁限内过，输出逐字节一致。快照故意重生成 61,527 到
63,678 行，函数集只加 44 个 Unix 运行时函数、零消失，其余
是编号漂移。性能归因按用户令拆分发 bear（中继 62666，
证据 62677-62679）：数组 apply 是前端份约 94%，apply 本体
235ns、整数基线 13 倍、分配快速路径是后端份，bear 已接
1/2/3 审核修复，窥孔单元排在 sa_thr 之后。

## 死代码消除，加数组访问直发（0.1.3，2026-12-18）

这一节两件事，顺序是先消除、门禁绿了再内联、再门禁，因为
内联碰发射形状、消除碰快照，叠在一起出问题分不清是谁。
消除那半是并行线在旧基上写完的，合到 Marshal/Weak/Unix 之上；
合并时逐个核了新根：Marshal 闭包带原始代码地址，能写出的
闭包在同一二进制里必然静态可达，vtable 边已经留着它；
finalise 闭包是调用的参数、弱数组是有人 load 的槽位、Unix 是
extern 和整块留的手写运行时，都走普通规则。语料给这三类各加
一例（test/dce.py 共 14 例），死助手在旁边陪跑，两个方向都验。

### 为什么在 SA 上做，不在 Typedtree 上做

Typedtree 层的活性分析要把生成器已经做过的决定再推导一遍：
别名、include、一等模块打包、outline 助手、捕获寄存器、原语
表、按名字查的运行时单元。每个都是能错的地方，而这里错了是
静默的。生成的 SA 没有这种歧义，它就是程序，引用全拼写出来
了：闭包的代码指针走 vtable const，跨模块值是共享缓冲里一个
编号槽位的 load，运行时助手是直接调用。pass 在 bin/dce.ml。

光从 main 做可达性什么都删不掉：init 把它建的每个闭包都存进
槽位，提到 List 就永远留着整个 List。所以 pass 还要删指令，
范围划得很窄，窄就是正确性论证本身：

- 控制流永远留。每个标签、分支、跳转、return 都是根，所以这
  不是数据流问题：结果没人要的纯指令，在每条路径上删都安全。
- 调用是根，只有三个点名的分配例外（ocaml_alloc、
  ocaml_code_of、ocaml_str_of_const），再加上下面那个纯
  outline 助手。初始化效应靠这一条保住：顶层值是调用算出来
  的，哪怕没人读它的槽位，调用也留着，和原版链接跑它一样。
- 能证明死的存储只有三种。没人 load 的全局槽位（缓冲从立即数
  1 开始，收集器按布局扫，没存过的槽位是 marker 会跳过的合法
  字）；存进本函数刚分配的块、而块本身没人要（基址必须只有
  一个定义且是 ocaml_alloc）；init carry 块里下一块不读的字段。
- 影子栈镜像正好在寄存器因别的原因被需要时留着，它自己不让
  寄存器变活。帧大小、槽位和 const 编号都不重排，后端不在乎
  编号有洞。
- 手写运行时整块留或整块走。不认识的指令形状和顶层项都是根，
  引用全留，所以后面某节加的形状在有人教 pass 之前，它点名的
  东西都不会被删。

间接引用逐个说清。闭包：vtable const 是代码变成值的唯一路，
部分应用拷贝已有的闭包，蹦床透过 field 0 调用。函子和一等
模块：结果和打包都是块，块活着字段就全活着，所以用 Map.Make
会留着整个 Map 结果、(module List) 会留着全部导出——这是
保守，不是漏了。异常标识：计数器在共享缓冲 +40，存储是根，
死异常照样消耗它的唯一号，活着的编号因此不动。extern 没人
调用就走，字符串 const 没人取地址就走。空掉的 init 块整块
删，main 里的调用换成立即数；判据是字面的，装着异常声明的块
不合格。

两个假设撑着槽位论证，都在运行时守着，不靠信任。共享缓冲只
能被生成代码按常数偏移读写、只能交给点名审计过的一小把运行时
助手，别的运行时函数不许知道全局区从哪开始。守卫一响，全部
槽位算活着、stderr 点名说是谁，不可达函数照删。test/dce.py
里真拼了一只扫全局区的运行时助手进去验这条。Marshal 不扫
全局槽位、也不按索引恢复闭包（上面说了，它带地址），合并时
读过它的运行时，没有撞守卫；外部 Marshal 流里带着更全的
二进制的闭包，pass 管不了，如实记着，那个地址在别的程序里
本来就是野的，消除不改变这一点。

开关默认开，默认本身是重点：只在有人要求时才跑的 pass，门禁
永远练不到它。--no-dce（和 OCAML_SA_NO_DCE）留给二分定位和
发射快照，--dce-stats 打读数，--dce-only 对已有的 .sa 跑。
删死分配会动收集器自己的读数——分配字数、收集次数、verbose
日志——打 Gc.allocated_bytes 的程序能看见差别，OCaml 语义
没变，这条不藏。门禁里 GC 的断言是不等式和「收集过」，不是
精确计数，核过。

### 规模：分析本身，和它撞出的三个平方级问题

分析是单调事实上的 worklist，不是一轮轮到不动点：每个函数
激活一次，每条指令留一次，每个寄存器变活一次，每条边在源头
第一次成真时跟一次。没人到达的函数连分类都不做。

施工里撞出的平方级问题三个都修了：init carry 块带着整个环境
走（五百个顶层绑定量出 187,000 行），现在 chunk 边界只带剩余
结构项还提到的寄存器，问的是现成的自由变量分析，漏了会在
lookup 处响亮失败；顺手补了它一个旧洞，递归 let 的模式提到
的异常标识以前不算捕获。add_const 是列表扫描加 append，现在
哈希表加反向列表，编号和打印序不变。code_defs 往列表尾巴
append 再按下标取，现在是真队列。还有一个旧 bug 是 DCE 案例
第一个撞上的：Set 的 vendored 依赖缺 List（Set.of_list 用
List.length），没人只用 Set 不提 List 过，修了。

没修的记清：expr_weight 在每个 gen 节点上走整棵子树，深表达
式是平方的。活数据一个字面量一个 outline 助手（约 35 行一个），
8000 个是 28 万行、后端一分钟；真正的出路是分块构造 cons 链
或者静态常量块，排在 ococ 试编之前。分单元编译缓存这一节没
做：pass 的接口是 fragment 列表（纯数据，可 Marshal 到磁盘），
挡路的全在生成器那边——全局计数器命名、槽位生成时分配、模块
表全局。单位级可达性（ocamldep 从入口闭包）比缓存先值得做。

### 数组访问直发原语

muse 的性能单（剖分在 komodo-evidence/perf-int-array）：用户
代码里 a.(i) 走的是通用闭包 apply，约 235ns 一次，x25519 内层
一次迭代 4 次数组访问占实测的约 94%。根源是 vendored 模块的
值一律走普通 apply。这一节把这条路拆了，两层：

一层是直发。vendored 定义本身就是一条 external 声明的值，
在精确元数应用时直接降到那个原语，不经过闭包。表是审计
本身（bin/main.ml 的 direct_prims，Array/String/Bytes 共 27 个
名字，每组注释记着 vendored 里的声明形状）：闭包体就是原语
本身，所以这是同一降法去掉 apply。部分应用、标签空洞、把值
当值用、用户自己的 Array 模块（路径不是 Stdlib.Array）全走
原来的闭包路。参数仍右到左求值，它替掉的函数位置是个无效应
的槽位 load，所以求值顺序和越界异常都不动。语料 88 锁这些：
求值顺序、越界消息、float 数组经多态别名装箱、部分应用、
遮蔽。

一层是原语本体内联。len、range、get/set word 原来是三个运行
时 call 围着一次访问，现在把运行时助手自己的指令搬到发射点：
header 取长度、填充字节、tag 254 的 float 装箱和拆箱，逐字
搬不是重新推导。元素类型不查，tag 254 谁问都装箱，和助手
行为一致。装箱分配可能触发收集，数组和 load 出来的字走
发射器普通的镜像规则，新盒子在下一次分配前就存好了。运行时
的副本留着，模式匹配和运行时内部还在用。

### 读数（2026-12-18）

- hello：93,629 -> 5,342 行，整条编译 0.65 秒。maps_sets
  27,228 行、printf 47,835、marshal 57,705、unix_sqlite
  60,848，编译 1.3 到 2.8 秒，运行都是毫秒级。函子结果和
  Format 是真活着的大块，这两个数就是保守边界的价钱。
- 规模（test/dce_scale.py）：3000 函数链没人调用 160,607 ->
  5,037 行、前端 0.83 秒带 pass 1.15 秒、整条 1.22 秒；从末尾
  调用 160,624 -> 116,520、整条 6.93 秒、答案对。8000 字面量
  纯列表 336,512 -> 4,639；concat 后用上 373,434 -> 280,657、
  整条 59.9 秒，大半是后端在吃一个字面量一个助手的形状。
- 性能微基准复跑（同剖分那套，校验和逐例相等）：array_read
  109.7x -> 13.6x，array_rw 222.7x -> 22.7x，mulmod 内层
  197.2x -> 19.4x，alloc_make 30.7x -> 14.0x。iteri 仍 41.7x，
  每元素一次闭包 apply，那是下一刀。整数基线 13 倍那份还在，
  拆分照旧：前端 tag/untag 化简和后端寄存器分配，bear 已接
  后端份。
- 快照现在两份：prog.sa.expected 是 --no-dce（61,872 行，
  保住抓运行时漂移的活），prog.dce.sa.expected 是用户真拿到
  的（5,335 行）。这一节故意重生成了两份，核过 diff：carry
  剪枝动了 init 形状，内联让 apply 和 len/range/get_word 的
  call 消失，其余是编号漂移。
- 门禁：消除单独一跑 176 passed、0 failed、12m32（Unix 节是
  174 项 21m11，多的两项是 snapshot-dce 和 dce 语料）；内联、
  语料 88 和 select 修复后全量 177 passed、0 failed、12m28。
  中间有一跑 174/3（io、marshal-interop、unix）：io 和 marshal
  是 /tmp tmpfs 满了（No space left on device 在 marshal 日志
  里），unix 是 select 坏 fd 真 bug 加一例超时，定性后修的
  就是上面那条 select。CI 在 0.1.2 推送上是红的（run
  50226035977，173 passed、1 failed），失败正是 select 那例：
  本地 fd 99 开着让错误实现蒙混，CI 上关着。

已知欠账照实说。函子结果和一等打包是整块活性。活数据一个
字面量一个助手。expr_weight 平方。影子帧不重排。调用算出来
的死顶层值留着调用，String.concat 的快照没人用也一样；要再
进一步是点名纯函数表，每加一个都是一次审计，这节不做。
Array.iteri 这类高阶函数每元素 apply 还在，整数基线还在。

## 环值和绑定运算符（0.1.4，2026-12-18）

环值线在独立 worktree 写完时机器上没有 OCaml 工具链，一行没跑过，
所以这一节的活儿是三方合并到主线（基 8bcb4b9，中间隔了 Marshal、
Unix、死代码消除和直发内联，bin/main.ml 无冲突），把草稿语料里
原版自己都过不了的形状按原意图修好，再让探针回答它留下的三个问题。
muse 62884 把它提前到 Scanf 前面，因为 notty 依赖它。

设计没动，因为它是对的。合法性是官方 Rec_check 的事，剩下的是地址：
提组又装着已知宽度块的绑定先分配占位块，右手边照常走 gen、名字由
占位块顶着，算完整块复制过去，原版 dummy 更新是同一件事。走 gen 而
不是再写一遍构造子遍历是承重的：字段求值顺序、运行时才知道的浮点
数组、扩展记录、元组里的 lazy、let 底下的函数都还只有一份实现。
收集器不用改形状，占位块每个时刻都是合法块，复制只有 load 和 store，
收集看不到块卡在两个 tag 中间。宽度算不出来的提组绑定按名字拒绝，
立即数、一等模块、带洞的部分应用、共享空数组都在内；空数组和常量
异常标识是故意不做的，复制一份会悄悄弄坏原版承诺的物理相等。

探针三个问题都有答案了，而且都是好消息。组内求值顺序和原版逐字
相同（普通值先、环右手边按源码序、丢弃绑定最后），不需要依赖排序，
读数锁进了语料 91。复制身份也一样：原版 dummy 更新同样断掉局部名
的物理身份，闭包返回的是右手边建的块而不是 xs，两边都印 false，
同样锁进 91。拒绝形状原版全收、我们按名字拒，这是如实记下的边界。
比较的死法差异照旧欠着：永不出现差别的环原版抛 Out_of_memory，
我们在机器栈上递归多半段错误，语义上没分歧，这节没动 ocaml_compare。

草稿语料修了四处，都是测试自己的错不是编译器的：元组和 lazy 两例
是无限类型（原版要 -rectypes 才收），套了名义类型保住原形状；
let rec _ 原版不许；递归模块两个都是不安全值，原版拒整个环，
Right 改成只有函数。编译器本体一次编过，89-93 语料、工程、示例、
GC 压力（cyclic_values 62 次收集，右手边里先 churn 逼收集撞上还是
零的占位块）全和原版逐字节相同，Marshal 环往返 93 从 pending 挪正。
快照两份逐字节没变，不用重生成：这一节没碰运行时和已有 lowering。

顺手补了规模探针抓到的真洞：绑定运算符 let* 根本没实现，ococ 739
处全是 Result.bind。实现照原版 -dlambda 的形状，绑定表达式左到右
求值、每个 and 运算符在右手边落地时就合并、let 运算符最后拿合并值
和一个盖住 body 模式的闭包。普通应用会把顺序弄错（参数右到左），
所以顺序在这里写死，零件才共享：运算符是普通标识符，本地别名、
模块里的运算符、Stdlib 包装走同一条路；body 是语法函数，捕获、
模式、Match_failure 时机、尾调用都还是那一份实现。语料 94 用打印
锁顺序，ococ 的最小复现也过了。大字面量拆分和 String.concat 常量
折叠是探针另两笔账，这节没做：它们动的是数据发射和函数大小门禁，
值得单独一节带规模读数，不夹带。

读数：门禁 186 passed、0 failed、12m41（0.1.3 是 177，多的九项是
语料 89-94、n27、cyclic 工程和示例）。CI 上一轮（0.1.3 c005deb，
run 50237079592）写这节时还在跑，读数拿到再报。

## Scanf（0.1.5，2026-12-18）

这一节在独立 worktree 里写的，基线是 GC 的 8bcb4b9，合并时主线
已经过了 Marshal、Unix、死代码消除和环值。冲突全是并列新增
（单元表、sweep 的模块和签名表、CASES），取并集就完；主仓那份
小 Scanf 留在证据目录对照，以 worktree 完整版为准。草稿同样没
跑过，合并后编译器一次编过，语料一次全过。

scanf.ml 官方源码未改一字编进来，Scanning 子模块一起。工具链那天
不在（apt 被系统重放占着），源码从 apt 缓存里 4.14.1 的 .deb 解出来
取的，和上游 4.14.1 tag 逐字节一致；已有五份 vendored 文件也跟同一
tag 比过，全同，出处这条线是立得住的。前端没为 Scanf 加任何东西：
Scan_char_set、Scan_get_counter、Scan_next_char、Reader 这几个 Scanf
独有的构造器，到手就是普通构造器树，reader 的异质列表和 make_printf
是同一个 GADT 形状，统一表示不在乎类型被索引过。Scanning 是签名
约束过的嵌套模块，现有模块表直接就走通了。

真正的新运行时只有三个定宽整数解析原语。scanf.ml 自己声明
caml_int32_of_string 一家，因为原版里 Scanf 也够不着 Int32.of_string。
一份按宽度分键的解析器，照原版 C 运行时的 parse_intnat 一步一步来：
幅度用无符号 64 位累加，乘法前查阈值、加法后查回绕，因为有符号字
拼不出 2^64-1 这个上限，长数字串必须失败而不是绕回范围内。范围
规则也是运行时的，先探后写：普通十进制停在有符号边，0x/0o/0b/0u
到达全宽再绕进负半边，前面带负号也一样容忍，所以
"-0xffffffffffffffff" 是 1。Scanf 正靠这个，它给 %u/%x/%o/%b 的 token
拼上前缀再让原语定范围，只认有符号范围的解析器会让 %Lx 拒绝一半
输入。Failure 消息带模块名，Scanf 问的也一样，%Ld 溢出的
Scan_failure 结尾还是 "Int64.of_string"。浮点没写第二份：token 走
Printf 那节的精确 float_of_string，位型由矩阵守。顺手把模块面接上，
Int32/Int64/Nativeint 的 of_string 和 of_string_opt 到同一份解析器，
Float.of_string 那个拒绝消息自从精确解析落地就过期了，一并退役；
手写 external 声明 caml_int_of_string、caml_float_of_string 也走原语表。

顺手修了一个真偏差：vendored 单元的异常显示名以前只带文件名，
原版印的是 Stdlib.Scanf.Scan_failure、Stdlib.Queue.Empty。没捕获的
Scan_failure 是程序很普通的死法，这回值得修。Camlinternal 那几个
单元在顶层，不带前缀——CamlinternalFormat.Type_mismatch 真能逃出来，
就是 scanf.ml 自己注释里说的忽略 reader 歧义，所以这个区别是探出来
的，不是猜的。只有同名的第一个单元算 vendored，单文件 scanf.ml 用
Scanf 时自己的异常还是裸前缀。

失败的三种形状值得单独记，因为 scanf.ml 的注释自己说这个区别
「subliminal」：输入被证明对不上是 Scan_failure 带字符编号，输入
就是没了是 End_of_file 一个字都不带，token 中途被截断又是
Scan_failure。%s 永远不抛 End_of_file，空 token 是答案；%a、%t、%*、
%- 这些格式类型检查过得了（格式语言也是 Printf 的），扫描器运行时
响亮拒绝并点名整个格式串。kscanf 交给错误函数的是没包装过的异常，
"bad input at char number" 那层是 bscanf 自己的错误函数加的，
Invalid_argument 根本不进错误函数。

测试面：语料 95 盖转换和失败形状，96 盖缓冲区、lookahead、计数器、
%r（含递归 reader 和 %( %) 里面的 reader）、从输入读格式串、第一类
模块和 include，97 单独打定宽解析器的边。IO 53 是 scanf over 真
stdin（管道、文件、CRLF、垃圾、截断、空、关闭的描述符），54 是真
文件，token 和数字故意跨 1024 字节的填充边界，fscanf/kfscanf 的
memoise 也在里面。test/scanf_matrix.py 是 Printf 矩阵的镜子：生成的
整数和浮点拼法过每种转换和宽度，必须失败的那些包括在内，浮点位型
印出来再扫回去比位型，%S/%C 过每个字节。未捕获加了 Scan_failure、
End_of_file、Type_mismatch 和 Queue.Empty，工程加了 scanf_config
（一个单元扫、另一个单元接异常），GC 压力加了 scanf_gc。
examples/scanf.ml 解析日志，坏行单独报。

sweep 扩到 Scanf 和 Scanning 全面。两个坑值得记：scanf.mli 里
Scanning 的 val 顶格写，不先把 sig 切出来，枚举会发明 Scanf.stdin；
读 stdin 的三个用例必须挪到最后，因为扫描缓冲按 1024 字节取
channel，按 .mli 顺序跑的话 scanf 会把 read_* 的脚本全吞进缓冲区，
两边都读到文件尾，sweep 还保持绿——那才是最危险的部分。

读数：门禁 195 passed、1 failed，失败是 84_marshal 在门禁里
超时（那一跑整机被其他线占着，25m59 对上一节 12m41；84 单独
重跑 4.4 秒、和原版逐字节相同，所以记成争抢超时，不算通过也
不藏）。scanf 矩阵 283,614 字节和原版相同（2866 个拼法用例加
1423 个浮点位型乘 4 种拼法，一个进程 26 次收集），sweep
1307/1307 行、覆盖 1305/1319，IO 115 过 1 known-fail，GC 压力
加 scanf_gc 189 次收集，fn-size 106,928 个函数最大 1368 行。
快照故意重生成两份并核过 diff：归一编号后只有新解析器、
Stdlib. 异常名前缀和偏移漂移，--no-dce 61,872 -> 63,534 行，
用户拿到的那份行数没变。CI 上一轮（0.1.4 7eaf4f2，run
50240500764）success，0.1.3 那轮也 success。

已知偏差和没做的：格式树每次求值新分配，物理相等和原版不同，
Printf 那节记的还成立；Scanning 的内部面（next_char、peek_char
那套）在 .mli 之外，用户代码够不着，vendored 单元里有但没单独测；
Int64.unsigned_to_int 还响亮拒绝，负例 n18 换到它身上，n3 换成
Complex.norm。性能没单独测；矩阵 18 秒里浮点精确展开占大头，这句还没剖分确认。

## 规模（0.1.6，2026-12-18）

ococ 规模探针一个下午找出三种语料里没有的形状，这一节逐个收掉。
扁平数组字面量分块填充：outline 只是把整个字面量搬进助手，助手
自己又超线（288 条 Unicode 表 2,019 行，612 对 4,897 行），所以现在
先分配零块、分块闭包右到左填，块在填充结果里串起来让 DCE 能看见
死表。活数据一个字面量一个助手那笔账（0.1.3 记的）就此清掉。
全字面量的字符串折叠成一个 const，catalog 快照一个模块从 285k 行
SA、7.7k 个函数变成一行 const，每次求值仍新分配。main 的初始化
调用超量时交给 segment 函数，carry 穿过单元中间的边界，main 自己
也上了 2000 线门禁。按路径处理的标准库模块有了编译期别名，
Int32 一家不再需要一块不存在的模块块；打包成一等模块仍响亮拒绝。
Float.rem 是表不再遮住它之后露出来的，顺手补上。

合并期补的边角探针三组全和原版逐字节相同：大 float 表、宽环数组、
填充中途异常的求值顺序、带标签的 StringLabels.concat、NUL 和
高字节过折叠、别名的别名、别名 Sys.Break、遮蔽的 (^) 不折叠。
小的那组收成语料 98。快照故意重生成，归一编号后漂移只有运行时
自己一条错误消息被折叠。

读数：门禁 198 passed、0 failed，14m32，上一节争抢超时的
84_marshal 这回在门禁内过了。fn-size 108,985 个函数最大 1,368 行。
探针 87 模块子集 922,646 行、13,291 个函数降到 627,854 行、5,078
个，main 200 行，109 个模块里 104 个过前端，剩下的等 Printexc。
CI 上一轮（0.1.5 44b9a71，run 50244326876）success。

## 分单元汇编链接（0.1.7，2026-12-18）

docs/SEPLINK.md 是全文。合并时修了规模节留下的接缝（segment
跟运行时走，不读成单元名），用例加到 26 项并进门禁，对象模式
需求发了 bear。门禁 199 passed、0 failed（15m34；第一跑被 VM
替换吃掉，工具链从本地 .deb 缓存装回后重跑，日志从此放
workspace 不放 /tmp）。

## Printexc、Fun、notty（0.1.8，2026-12-18）

docs/NOTTY-PRINTEXC-RESULT.md 是全文。合并时修了 Unix 异常前缀
（顶层，不带 Stdlib.）并照原版给 Unix 注册 Unix_error 打印器，
u32 锁住。门禁 208 passed、1 failed（u32 修复前读数，修复后单独
重跑逐字相同），sweep 1342/1342。
