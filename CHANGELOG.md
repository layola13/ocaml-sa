# Changelog

版本号从 0.1.0 起，每新增一个特性或改进递增 0.1.x 的 x。发包在
GitHub release tag。读数都来自 test/run_tests.sh 的差分门禁，
裁判是原版 OCaml 4.14.1，细节见 docs/RESULT.md。

## 0.1.54 — 影子帧收缩到活下来的镜像，零镜像的函数不再推帧

生成器按函数碰过的每个寄存器给影子帧定宽，因为它写序言的时候还没人知道
哪些值会被收集撞上。DCE 是唯一知道的地方：镜像分析和 worklist 之间已经
定死了哪些镜像行留下来，而 ococ 0.1.42 上那只剩 556,522 个不同槽装在
875,821 个推上去的槽里，还有 2,927 个函数一条镜像都没剩、照样在每次进入
时付一次 push 调用和一次 memset。帧太宽不只是清零字节。GC 每次暂停逐字扫
整条影子栈，热函数偏偏是宽的——Tui_util.decode 推 46 槽用 9 个，
is_control 推 20 槽零镜像。先量过只截尾到最大已用槽：洞散布在帧里，截尾
只省约 6%，压缩省 36%，所以不单做截尾。

压缩是重编号，这正是这个 pass 平时拒绝做的事，所以许可写得很窄。
v_shadow 在生成代码里是保留名，只出现在序言和镜像 store；代码还是逐个核
形状，push 必须是两个打印机拼写之一、top 必须正好是帧大小的字节数、
每条活镜像必须是帧内的整槽，任何一条对不上整帧保留。零镜像且没 top 的
函数删掉 push 和它的状态 load；有 top 没镜像的推 0 槽，直接调用后恢复的
顶还是 push 回答的地址。身份摘要不需要逐行记账：收缩由原跨度和 kept
位图唯一决定，kept 摘要升到 version 2 并带上
OCAML_SA_NO_SHADOW_SHRINK 开关，frontend_cache 的 ENV_KEYS 也加了它。

编译价单独量了，没拿运行收益盖。同二进制、暖缓存、开关交替三轮，DCE
emit 段逐轮多 0.37/0.38/0.27s CPU，分配多约 302MB；瘦身版和第一版的整流
sha256 逐字相同，但分配没降下来，不冒认。TUI 同场交替三轮（ococ 0.1.42，
本地 pty 不外联，锁外一直有别的门禁在跑，所以以进程 CPU 和配对差为主）：
settle CPU 10.33/10.26/9.69s 对 9.54/9.25/8.70s，三轮都少约一秒；打字
中位 17.5/15.2/14.6 对 14.0/13.5/13.8ms；burst -0.18/+0.01/-0.31s；
idle RSS 的堆台阶盖住了配对差，不认领。二进制少约 0.5%。

语料 113 把危险形状摆齐对 stock，dce.py 加了帧不变式（推 n 槽镜像正好
0..n-1，没推帧的不许有镜像）。这节在 v0.1.52 上定价和 A/B，另一条线先落了
v0.1.53，所以 rebase 之后重编 ococ、普查和全量门禁整跑，236 过 / 0 败，
含 unix 33/33 和 chunk-identity 45/0。槽位按生命周期复用没碰，GC 候选
不取，spawn 恒禁用，没抬 pin。

## 0.1.53 — TLS 账本的三刀：标注参数归组，Char 站内，定宽整数拆箱第一步

TLS 剖面说握手约 4.2s CPU 对官方 0.074s，八成在 ECDSA 的 Int64 装箱，
mont_mul 内层每 limb 七次两词盒子分配，外加每轮一次 ocaml_lit_sized。
这一节落前端能落的三刀；逐位 GHASH 是源码和后端的份，已带读数派给 bear，
CA 包缓存提了 lion/bear，ococ 和 sqrequest 源码没动。

第一刀是个生成 bug。(m : mont) 在 Typedtree 里是 alias over any，
simple_pat 不认，于是 mont_mul 编成三层柯里化，每次调用两个中间闭包。
现在 alias-any 就是普通参数，元组里带标注的也算。但无条件归组会改
可观察语义，我拿 stock 探过：默认值在标注参数前面时，原版在标注参数
到达那一刻就跑默认值，部分应用重用也不重跑；归成一组会把时机和次数
都改掉。所以组里或当前参数带默认值时保留旧的断组，后面的真模式照常
结束组，Match_failure 的时机不动。生成 SA 里 mont_mul 从 26 行的柯里化
外壳变成一个三元组函数。

第二刀，Char.code 和 unsafe_chr 进原语表，它们在 vendored char.ml 里
本来就是 %identity；Char.chr 是普通函数，作为具名例外内联，范围检查
和 Invalid_argument "Char.chr" 都照原样。这一刀顺手抓出一只后端误编译：
u8 load 的窄类型沿运算链传播，lsr 发射时先 and 255，bn_of_bytes_be
每轮的溢出位全丢。现行编译器上 String.get_uint8 直接喂 lsr 就能触发，
以前只是被 Char.code 的调用挡住了。前端在字节 load 后补一条 i64 拓宽，
根子已派 bear。

第三刀是定宽整数拆箱第一步，表达式和 let 层，表示契约不动。原语签名表
逐项声明 Int32/Int64/Nativeint 和 Float bits 原语的每个参数是定宽 bits
还是普通词，链中间不落盒，字面量和模块常量直接成常数，未知生产者
（用户调用、字段、数组读）普通生成后只拆一次。局部 let 只有在 body 里
每次使用都落在 bits 位置时才绑裸值；存储、返回、匹配、物理相等、
Obj/Marshal、用户调用、闭包逃逸，任何一次普通使用都否决，绑定处照常
只装一个盒。覆盖面照实说：本地 ref 还持盒子，所以 mont_mul 的 carry
和 SHA 的 a..hh 每轮还剩约一个盒子；函数参数和返回值、Int64 数组和
记录、Bytes.get_int64 一类 vendored 闭包、顶层和递归绑定，都没覆盖。

读数是 TLS harness 在 cpu.lock 里交替两轮的 CPU 时间，基线 4ca8205，
同源同 scale 0.5，两边 sink 和原生逐项一致；墙钟被并行门禁污染了，
不拿来比。mont_mul 100 次 5.8/5.2ms 到 1.4/1.4ms，X25519 169/171ms
到 51/49ms，P-384 验签 1481/1511ms 到 401/423ms，P-256 524/488ms
到 149/160ms。AES-128-GCM 16KB 420/416ms 到 140/132ms，拆箱把
GHASH 的 Int64 链也便宜了，但原生是 18ms，逐位算法的量级还在，
那一刀仍然等 bear。Char.chr 加 Bytes.set 十万次 7/6ms 到 1/1ms，
和 unsafe 版打平。int64_ops 十万次约 12ms 到约 4.5ms。

corpus 110/111/112 分别守参数组（含四种默认值位置）、Char 原语和
u8 溢出形状、拆箱的链与逃逸，裁判都是 stock 4.14.1。全量门禁
233 绿加两份 snapshot 有意漂移，快照重新生成后逐字节复核过，
合起来 235/0。功劳算团队的：TLS 账本把刀口指出来，bear 的后端和
lion 的 ococ 形状让读数有意义。

## 0.1.52 — 分配三刀：闭包少一次分配，存满的块不再清零，代码指针站内读

编译账走完之后转运行，靶子是 TUI 剖出来的现况：Tui_util.decode 每次调用
建 byte 和 cont 两个闭包，一共 5 次分配，忙碌样本里 ocaml_alloc_st 约占
27%。三刀都先核过可行性才落代码。

第一刀，闭包的空 supplied 不再现分配，共享 buffer+176 那个 [||] 也在用的
共享空数组。敢共享是因为 apply 通用循环逐行核过：快路径只读 supplied 的
头，通用循环往外拷（部分应用拷进新块、精确调用拷去补全参数），从不原地
写它，递归组回填写的也是闭包的捕获字段而不是字段 2。所以一个闭包的两个
部分应用看不见对方，部分应用在有东西可装的那一刻就拿到自己的块。Obj
能看见这份共享（两个新闭包的字段 2 是同一个块，就是 [||]），但闭包布局
本来就是我们的而不是原版的，原版根本不留 supplied 块，所以没什么能和
原版对拍的答案变了。运行时的 lazy 闭包走了同一刀。

第二刀，alloc_block 不再清零。分配器过去给每个块的字段清零，理由是半成品
撞上收集得是合法形状；但 alloc_block 在调用返回后紧接着的指令里就把字段
存满，中间没有 GC 点——分配器在切块之前轮询信号和收集，不在之后，字段
store 和发射器拼进去的镜像都是普通 store，后面的异常检查只读一个标志。
等到有什么能收集的时候，头声称的每个字都已经是程序选的值了，零在被谁
遇见之前就被盖掉了。偶数字段后面的填充字留着空闲块的旧内容，标记只扫
头的字数，sweep 从同一个头重算块的范围，没人读字段之外。部分填充的全部
保留清零，而且它们本来就不走这条路：ocaml_alloc 照旧承诺零字段，所以
Bytes 和字符串（含填充）、非叶数组字面量（后面的元素能分配和收集，而
前面的字段还空着）、环形占位符、ephemeron 和弱数组、Array.make 都还是
合法形状。手写运行时里跳过清零的那几处逐个读过同样的性质——字面量 float
和 sized 盒子、apply 循环的四次拷贝（copy_words 不分配不轮询，拷贝在下
一次可能收集的调用之前盖满每个字段）、lazy 闭包、float 数组读的分支盒子
——每处都在站内写明。

第三刀，ocaml_code_of 没了，它的全部身体就是一次 load。emit_closure 现在
在站内写地址加那一次 vtable load。地址行对镜像规则本来就是标量，load
不是，所以它的确切拼写先登记进 scalar_loads，代码地址不会被当根镜像进
影子帧。DCE 得先学会这件事发射器才能写它：地址右值是纯的（一个地址、一个
标识符、后面什么都没有，形状保持精确，免得没读过的拼写借用这份证明），
闭包目标的走查跟着 vtable 寄存器穿过它的 load。地址行要是留成根，它会
在每个死闭包后面活下来，隔着 vtable 把死函数也吊活，那正好是这刀的反面。
test/dce.py 加了死局部闭包和死递归对必须连代码一起消失。顺带记一笔我
本来想要的形状：大到要 outline 的死表在旧编译器上也活着（tick 的 store
和调用让 part 助手算不上纯），所以它锁不住这节，我也不为这节认领它。

读数是同场交替三轮，同一台机、同一个 pty_driver（160x40、新鲜 HOME、离线
环境变量）、ococ 0.1.42（2e7e077）两边各编一份，后端 pin cf62ab5 没动，
重测量全程走本机 cpu.lock 排队。逐轮配对同向：settle CPU 10.18/10.32/10.09s
对 9.37/10.00/9.42s，中位少约 0.76s（约 7.5%）；打字 30 键中位 16.8/18.7/16.8ms
对 14.8/14.5/14.8ms，每键 CPU 中位 23.3 对 17.0ms；200 键 burst CPU
4.72/4.65/4.56s 对 3.89/4.10/4.12s，中位少约 12%。idle RSS 中位 373.7 对
361.0MiB，但基线自己三轮就飘了 352.0 到 374.6（堆增长台阶），所以 RSS 只
报逐轮配对少 9.2/10.1/12.7MiB，不往上冒认。settle 墙钟是 1 秒泵的量子，
11.0/12.0 这种跳动不拿来当收益证据，CPU 才是读数。十二个阶段的屏幕原始
字节同轮对照只有随机占位提示那行不同（"Fix a TODO..." 对 "Fix broken
tests"，和代码无关），其余逐字节相同，所以比的是同一份输出的价钱。难看的
照直说：二进制涨了，77,028,536 对 78,750,712 字节（约 +2.2%），SA 行数也
略涨（4,454,819 对 4,477,161），因为每个闭包站多了一行地址和一次共享
load，省掉的是一次分配调用和一次助手调用；函数数少了 68 个（28,537 对
28,469），行数变化挪了 outline 决定。编译读数不认领：两边各编一次，
65.36s 对 60.01s 墙钟是这台机的漂移量级。

语义对 stock 逐字。语料 109_alloc_cuts 把危险形状摆齐：先把空闲表弄脏
再收集、然后按每个小尺寸建块逐字段读回，五十个部分应用活在一起过一次
收集再交错应用、部分的部分、过应用和带标签，120 元素数组字面量的元素
在块还大半空着时强行全收集，环形、lazy map/黑洞/记住的异常、float 数组
经多态别名读、Bytes 和 Buffer 的填充。快照按规矩故意重生成（降低变了，
diff 普查在证据里）。全量门禁 232 过 / 0 败，含 GC 压测的每次分配都收集
那组。门禁第一跑被 VM 重启吃掉（180 过、0 败时死的），重启后 ocamlrun 的
shebang 路径没了，先补上符号链接再整跑，不是代码的红。

没做的写明：影子帧不收缩值得单独定价，这节没顺手；GC 候选按 muse 71222
不取；spawn 等 bear pin 走完 G5-G7，开关恒禁用，这节没抬 pin（bear 71507
的 ef2fa32 是另一条线在记段）。外部联网欠账仍欠——sqrequest TLS、真模型
调用、models 拉取、OAuth 都不在这节里，本地 pty 不外联。运行离原生还差
一个量级，这节是 settle 约 7.5% 和打字约 12% 的一刀，不是那笔账本身。
证据在 komodo-evidence/alloc3-2026-12-20/。

## 0.1.51 — bundle 重叠：类型围着 bundle 跑，字节没动

bundle miss 时父进程过去坐在 waitpid 里等约 2.2s，一个核在跑、其余
预算闲着，而用户类型检查根本不碰 bundle（生成和缓存校验才咨询它）。
动手前先量了表：ococ 的 bundle 是 13.6MB fragment，生成真正咨询的表
marshal 只有 174KB、往返约 1.3ms。拆类型和生成要搬 Typedtree 或重查
一遍类型，类型又是贵的那一半，所以选工人类型完等一份 marshal 过来的
表，不拆。bundle 子进程照 muse 71233 占一个 job 槽，预算诚实。

调度上真正要做的是等待者让槽：堵在表文件上睡觉的 Full 工人会让整段
bundle 时间只推进一个单位。现在工人类型完（.cmi 已写、scan 和
missing 判定都做完）落一个 typed 标记就停住，父进程把 CPU 槽还给下
一个单位，bundle 落地后按关键路径优先级逐个放行生成——放行权不在
文件手里，三十几个等待者看到文件一起醒就没预算了。forkserver 按需补
fork（上限 slots+32），懒加载一次表，之后的工人从 fork 继承，和过去
继承整个 bundle 同形，少 13MB 文本；fragment 本体推迟到用户段结束才
读进父进程。有缓存条目的单位在表到前搁置规划（拿空表校验会把命中
全拒掉），Need_more_vendored 抛异常前收齐子进程，bundle 失败杀在飞
工人再退。jobs=1、bundle hit、旧路径照旧串行，OCAML_SA_NO_BUNDLE_OVERLAP=1
回旧形状。stamp 保证没碰：父进程等待期间只调度，类型段不碰
unit_modules。

同场交替 A/B（同一二进制，冷编 ococ 0.1.42 三轮，jobs=2）：前端
bundle+user-units 串行 23.07/23.60/23.39s 对重叠 22.30/22.19/21.93s，
中位快约 1.2s，逐轮同向，比定价的 0.5-1s 好一点，因为 bundle 本身在
限流下被拉长、可回收的闲置更多；多核上限仍是 bundle 段本身约 2.2s。
整编墙钟原样报（串行 61.59/65.10/63.40 对 61.76/62.03/62.16），第一轮
后端漂移盖过了前端收益，所以整编不拿来当收益证据。CPU 总量没多付。
六轮的 271 个 .cmi 清单、整份 SA 和最终二进制 sha256 全同，330 块零
fallback；TUI 全阶段走完，机器那轮只给约 46% 一个核，墙钟难看是环境
不是产物（二进制和串行逐字节相同）。

test/bundle_overlap.py 进门禁，12 项：五种形状字节全同、只删 bundle
条目时单位命中照样被取、窄 bundle 重试、gated 类型错误响亮失败，
timing 行证明真有单位在 bundle 前类型完。门禁单次全跑 231 过 / 0 败。
GC 候选按裁决不取，spawn 继续等 bear pin。证据在
komodo-evidence/bundle-overlap-body-2026-12-20/。

## 0.1.50 — .cmi 作用域：一次构建一个目录，不再共用 /tmp 的名字

bundle 重叠定价（muse 71230/71233）抓到的真风险之一，动重叠本体前先关
掉。Typemod 总会往给定的 prefix 写一份 .cmi，下游没人读的 vendored
单元也一样，旧 prefix 是 /tmp/ocaml_sa_<unit>，全机所有构建共用一个
名字：构建内靠 shadowed 集合不撞，两个构建同时跑就互截对方的文件，
重叠之后那会从调度意外变成常态。先探针核了 stock 4.14.1：Typemod
只在同名 .mli 存在时才把 prefix 的 .cmi 当接口读回，vendored 标准库
只有 .ml，所以 /tmp 的残留从来不是输入；真危害是互截，外加带同名
.mli 又没 -I 的孤文件，它的报错悄悄取决于先前构建在共享路径留了什么。

现在一次构建一个目录，父进程在任何 fork 之前建好，bundle 子进程、
forkserver 和工人全从 fork 继承同一作用域；名字带父进程 pid（活着的
构建不可能重名），计数器绕过 pid 回收的死构建残留，mkdir 本身就是
判据，没有先查后建的窗口。父进程退出时删掉作用域，清理带 pid 守卫，
因为 at_exit 处理器会被继承，工人的退出不能抽走兄弟还在用的目录。
OCAML_SA_CMI_SCOPE 可显式指定并保留目录，字节对比就是这么拿文件的。

字节不变是同树同项目目录验的，没有路径差异可解释：ococ 0.1.42
（2e7e077）冷编旧代码一遍、新代码一遍，271 个项目 .cmi 的 sha256
清单全同，作用域里 34 个 vendored .cmi 全同，最终二进制 cmp 相同
（77,029,016 字节，330 块零 fallback），新一遍 /tmp 没留任何
ocaml_sa_*.cmi。test/prefix_scope.py 进门禁（13 项）：构建后临时
目录原样、旧共享名上的毒文件不读不碰、四路并发八个共用全部单元名
的构建各自出自己的 SA、两个不同路径长度的保留作用域字节全同、
带 .mli 的孤文件在旧路径埋了有效残留也照样响亮失败。门禁单次全跑
230 过 / 0 败。这一节不报提速，冷编两遍 66.17s 对 59.64s 是机器
漂移，不是作用域的功劳。GC 候选按 muse 裁决不取，spawn 命中变换
继续等 bear pin。证据在 komodo-evidence/prefix-scope-2026-12-20/。

## 0.1.49 — 类型段内部分账：本体占五分之四，本体外没有够格的一刀

muse 71047 定的一节。`user:type` 是前端最大一笔账，ococ 0.1.42 上
约 12.6–13.2s 工人 CPU / 17.2–18.0s 墙（271 单元），这一节把账分清，
结论直说：类型检查本体占 80.6%（约 10.5s，统一化一线最大），本体外
没有一刀够 15% 关节，所以这一节交账本和记账本身，不冒认提速，也没
为了有刀去动本体。

本体外的账：Env 刷新和懒组件替换合计 8.7%（约 1.1s，strengthen 直接
计时几乎为零，钱在 Subst 里），但跨工人共享这份状态 0.1.44 已实测净
亏；注释遍历 5.0%，annotations 关着也走，因为未用警告住在那趟遍历里，
stock 同样付，砍它等于复制 type_implementation 丢警告；存签名 2.7%；
加载 .cmi 直接计时 0.26–0.29s（1412 次，约 2%），采样给它 3.0%，小
I/O 桶被 SIGPROF 高估，账本用直接计时校准。段外 setup 0.22s、
initial-env 0.19s、cmi-canon 0.24s，bundle 类型段约 1.0s 同形状，父
进程 preload 0.02s。段内 major GC 按 space_overhead 变体约 0.7–1.0s，
代价最大工人堆 376MiB 到 3.2GiB，留作带 RSS 价的候选，没悄悄改。

记账的做法：compiler-libs 给驱动的几个接缝（.cmi 加载器、strengthen、
函子应用、良构检查）计时开时才包，按段记账、嵌套扣账；没接缝的用带段
标签、40 帧的 SIGPROF 采样定价，bundle 子进程也采。工人 dump 现在带墙
钟，接口 save 和父进程 preload 直接计时。关时包装不装，段切换读一次
布尔：同场交替三对前端 CPU 43.38/43.10/43.09 对 v0.1.48 的
42.82/43.50/42.90，漂移之内。SA 计时开对关零差异行，对 v0.1.48 只有
树路径能解释的 625 行，未解释零处。冷编 330 块零 fallback，门禁
229/0，TUI settle 9.7s CPU、15 键中位 17.8ms、退出 0。本地不外联；
sqrequest TLS、decode_dl、真模型 API、models fetch、OAuth、upgrade、
websearch 只点名。证据在 komodo-evidence/type-internal-2026-12-20/。

## 0.1.48 — 摘要工人本身：内部分账，mirror 和异常检查共用一张 CFG

上一节把摘要工人约十秒 CPU 现形，这一节剖它花在哪、砍最大的一刀。
SIGPROF 采样会被收集器糊掉，所以工人带了子阶段记账
（`OCAML_SA_DCE_SUBTIMING=1`，关时一个函数读一次布尔）。ococ
0.1.42 上 parse 工人合计约 3.0s CPU：偏移扫描 0.82、走条目 0.21、
建条目 1.59（里面含每函数 MD5 0.60）、组装 0.22、写缓存 0.21。
classify 约 6.4s，是四笔相近的账，不是一笔独大：形状扫描 1.32、
主 token 循环 1.47、mirror 1.37、异常检查 1.23。

最大的一刀不在某一笔里面，在两笔之间。mirror 和异常检查各把整张
控制流图推一遍——标签、终结符、终结符目标——走的时候还反复重问：
收集点测试每次不动点走过一条 call 就把它的名字重新审计一遍，5.6M
body 行问了约 17M 次；终结符测试在块走、后继走、每个检查的区域走和
每条安全问题上都重读行首字节。现在图是表，读一次两边共用，有效性
一个标志——块在终结符后开始，所以 mirror 验的终结符集合本来就和
检查验的是同一个。mirror 的块后继保持旧 token 扫描 cons 的顺序，
队列走法不变。

同场交替三对，前端 jobs=2：classify 工人 6.14/5.81/5.58s CPU 对
v0.1.47 的 6.42/6.55/6.35s，每对都降约 0.7s，约摘要总账的九分之一；
没碰的 parse 原地。墙钟在机器漂移里，直说盖住了——有一对 DCE 墙在
限流下翻倍、工人 CPU 几乎没动。生成的 SA 是同一个程序：对改动前同
树零差异行，对 v0.1.47 只有树路径和字符串长度能解释的 625 行，未
解释零处。冷编全量 330 块零 fallback；TUI settle 带了一轮，限流下
settle 12.0s CPU、15 键中位 17.4ms、退出码 0，SA 逐字节相同所以不
是倒退，是机器。剩下具名不追：形状和主扫描还把每个 token 哈希进名字
表，parse 还逐字节走偏移和引用、每函数 MD5；bundle 内部并行和 bundle
与 user 类型检查重叠仍没做。本地不外联；sqrequest TLS、decode_dl、
真模型 API、models fetch、OAuth、upgrade、websearch 只点名。证据在
komodo-evidence/summary-workers-2026-12-20/。

## 0.1.47 — DCE 摘要和 bundle、单元重叠；计时终于有墙钟

这一节第一件事是给段计时补墙钟，补完账就变了。DCE 在所有剖面里
一直是 1.9s，那是父进程 CPU；摘要段是 fork 的，工人在 ococ
0.1.42 上合计约十秒 CPU（parse 约 3.7、classify 约 6.4），构建
在所有单元跑完之后干等它。摘要是前端第二大笔，仅次于类型检查，
之前没人看得见。bundle 子进程同形：父进程 0.03s，墙钟约 2s。

- 段摘要不需要整个程序。carry 链在链接时一个单元一条，fragment
  一到就知道它在链里哪，所以驱动在 fragment 到达时就预热摘要
  缓存，bundle 第一个进去。预热只是提示：每份摘要都落在 pass 自
  己算的内容键上，上下文从解析后的条目重拼，预测错了只多写一份
  没人读的摘要，pass 照旧自己算。
- 预热在哪跑是量了两遍定的。和工人并排跑、只靠 nice，在限流机器
  上是明确的亏：nice 对总配额没用，user 段拉长一半，四十几个孩子
  各扫父堆。现在预热只用图填不满的空槽，攒批、nice，剩下的在末
  尾 parse+classify 一次做完。按 muse 的裁决它默认关——这台机器
  jobs=2 已经超配额——`OCAML_SA_DCE_WARM` 给正数才开，给真多核机
  器留的。大家都拿到的是墙钟、工人记账和更便宜的摘要。
- 摘要本身也便宜了。采样显示 parse 每行切两三次子串；trivia、
  head 和引用现在都在 span 上定，classifier 的 span 比较先问最
  后一字节。松堆设置试过又撤了：CPU 分辨不出，峰值 RSS 从约
  600MiB 涨过 1GB。

ococ 0.1.42（2e7e077）同场交替，前端 jobs=2：新版约 42.9s CPU，
v0.1.46 是 45.2–46.4s，墙钟在机器漂移里不冒认。预热开时 DCE 段
从 8.7–11.4s 墙钟塌到约 1.6s 加 0.6s 末尾等待，摘要搬进了 user
段；图让出的空槽 jobs=2 约 1.8 槽秒、jobs=4 约 8.8、jobs=8 约
57，所以重叠的价值在更好的机器上，这里不编多核读数。冷编全量
61.2/61.6s 对基线 62.3s，330 块零 fallback；noop 0.42s，真改一
个常量只排队那一个 fragment、重编一块。SA 流和 v0.1.46 逐行一
样，除树路径能解释的 601 处字符串长度，jobs 2/4/8 同流。TUI 首
帧 0.44s、settle 10.0s CPU、15 键中位 16.1ms、退出码 0。本地不
外联；sqrequest TLS、decode_dl、真模型 API、models fetch、
OAuth、upgrade、websearch 只点名。证据在
komodo-evidence/dce-bundle-2026-12-20/。

## 0.1.46 — spawn 变换的禁用态：Typedtree 识别器、计划和诚实的零命中

muse 裁这一节转 spawn 禁用态，其后才是 DCE 与 bundle 重叠。fork+exec
变换的后端出口还没落地、没报 pin，所以这一版写到计划和 cfg 编码
为止：开关是代码里的常量，没有环境变量能打开它，代码生成不读识别
器的任何结果，生成的 SA 和二进制逐字节不变是构造保证的，门禁仍
实测。设计、记号定义和读数在 docs/SPAWN-TRANSFORM.md。

- 识别器在 Typedtree 上认精确形（规则 v2）。v1 是源码文本普查，能
  数没编译过的树；v2 知道每条语句被哪个 try 盖着，于是 v1 的
  handler-form 拆成 muse 真正要分别裁的几件事：静默 127、没保护
  的 dup2（今天未捕获抛错退 2）、单句吞错的 chdir 和 setsid、只接
  Unix_error 的窄 handler。close 变量 fd 按运行时守卫记账，不再
  直接判死；同一守卫形盖内嵌 NUL 和空 argv。回退时计划照建，近失
  形带着 stdio 编码、flags、close 表和守卫，放宽任何一条时看得见
  会发什么。
- ococ 0.1.42（2e7e077）冷编普查：21 处 fork，命中 0，18 处建了完
  整计划。silent-127 16 处、p 形 11 处、shared-state 10 处。只差
  静默一条的有一处（plugin_js）；要到十三处得把真语义差一并放宽。
  命中为零不是失败，是计数：按清单 §7 只报数请 muse 再议，bear 的
  意见是两类都不放宽、逐处改调用点或逐处带证据。继续跑 OCaml 的
  两处（双 fork 迁移、pty daemon）在回退名单里，和 62841 对上了。
- 门禁新增 spawn-disabled 51 项：命中形九种、回退形二十六种精确断
  言原因集，代表形编译运行对原版逐字节，静默 127 保持静默。
  F01–F12 的变换侧等后端 pin，不冒认。

全量门禁单次全跑 229 过 / 0 败，这次 signals 也绿。ococ 0.1.42 冷
编普查开和关一对：62.28s 对 65.05s 墙钟，后端活量本身飘了 10s，
不冒认快慢；二进制逐字节相同。TUI 首帧 0.45s、settle 9.89s CPU
后静默、15 键中位 16.4ms、退出码 0，sqlite3 子进程走真 fork。本
地不外联；sqrequest TLS、decode_dl、真模型 API、models fetch、
OAuth、upgrade、websearch 只点名。

## 0.1.45 — 关键路径调度、ocamldep 分片，生成扫描不再逐行复制

muse 裁决这一节不碰类型检查本体，所以先重剖了现况。上一节账本里
后端 88.50s 是负载下每文件墙钟之和，安静窗口里同样 331 个 chunk
是 31.7–34.2s 真 CPU；生成的 SA 也比计划假设的瘦，指令占 87.5%
字节，注释 1.0%、extern 1.2%。剩下的大头——shadow mirror、参数
缓冲、异常测试、入口 tick——各自撑着 root、异常或线程抢占。把
tick 全删后端只动 0–1s 噪声，所以 tick 留着：抢占论证不值得换一个
机器分辨不出的收益。抬外提预算被函数大小门禁响亮拒绝，那是门禁在
正常工作。设计和读数在 docs/COMPILE-PERF.md 末节。

- 调度按关键路径走，不再只按大小。旧调度器会把刚解锁的小任务直接
  塞进空槽、排在等了更久且下游更重的任务前面，队列还保持到达顺序。
  现在每个节点按它身后最长链定价（固定 worker 成本加源文件大小，
  加最重下游），所有真编译进同一个队列按价启动。ococ 真图模拟：
  jobs=2 前端墙钟约快 4%、jobs=4 约 12%、jobs=8 约 15–19%。本地
  只有约 1.5 CPU 且限流很重，只能量到 jobs=2 那一端，多核那段靠
  模拟，读数里写明了。
- ocamldep 分片并行。它原来一个进程解析全部源码，ococ 上 1.8–2.9s
  串行在所有事情前面。超过 16 个文件且源码至少 256KiB 时按大小分片
  并行跑 `-modules`；小编辑仍只起一个进程。任一分片失败都回 stock
  `-sort`，因为语法错误的诊断应该是 stock 的，不是分片的碎片——
  门禁正好查这件事。
- 生成期逐行扫描瘦身，SA 逐字节不变。emit 锚 at 符号而不是走每行
  每个 c；shadow mirror 按首字母和长度认操作名，不再切子串；
  bounce 测试锚 `L_BOUNCE_` 的 B，而不是扫每个 L（标签占文本六分之
  一）。函数和单元 buffer 的初值也更接近它们最终的大小。

ococ 0.1.42（2e7e077）冷编 jobs=2 同场交替三轮：墙钟中位 58.09s
对 v0.1.44 的 60.28s，约快 3.6%；总 CPU 中位 81.90 对 83.07s；
ocamldep 1.33–1.48s 对 1.84–2.52s。worker CPU 在机器飘移里
（主回收 873 对 874 次），所以扫描那刀只报"活删掉了"，不报墙钟
收益。jobs=4 一对是 63.24s 对 67.10s，带同样的限流说明。SA 流
归一化树路径后和 v0.1.44 逐字节相同（152,929,209 字节），二进制
同为 77,028,824 字节，TUI 首帧约 0.9s、settle 约 10s CPU、15 键
中位 17.6ms、斜杠菜单/Ctrl-P/resize/idle 不变、退出码 0。外部
欠账不变：sqrequest TLS、decode_dl、真模型 API、models fetch、
OAuth、upgrade、websearch 只点名，本地不外联。

## 0.1.44 — .cmi 规范化字节：可复现拿下了，缓存没拿回来

上一节留下的下一笔真钱是项目 .cmi 的重复加载，警告也写明了：
加载会铸本地 stamp，任务分到哪个 server 就会改变 .cmi 字节。
这版先把可复现性解决掉，答案是写盘规范化——.cmi 只由本单元
源码和它依赖的 .cmi 决定，job 数、server 分配、缓存冷热都不
进字节。缓存随后实测净亏，所以它留成显式开关，默认不开。
设计和读数在 docs/CMI-REPRO.md。

- 历史住在三处，探针逐个钉死。加载 .cmi 按签名顺序刷新
  ident 的本地 stamp，缓存里的签名本身就是历史；cmi_crcs
  记录进程加载过的所有持久单元加它们的 imports，无关单元会
  进后来任务的 .cmi；声明 uid 来自进程计数器，检查期间的懒
  组件工作也会铸 uid，Skill_discovery 上正好差 4 个。worker
  写完 .cmi 后重写它：stamp 和本单元 uid 按签名首次出现重
  编号，依赖的 uid 保留原值，imports 只留构建能保证的集合，
  output_cmi 重算自己的 CRC（它 digest 的是命名文件，传原
  路径会把历史从这一个字段放回来，第一轮矩阵抓到的）。
- 重复量是量出来的，不是估的。OCAML_SA_CMI_TRACE 记录检查
  真正加载的单元：ococ 0.1.42（2e7e077）271 个单元约 1,400
  次项目加载，Json 160 次、Message 90 次，18.65MB 对唯一
  文件 3.23MB。unmarshal 几乎免费（271 个文件 0.05s），贵
  的是 Env 刷新和组件替换。

ococ 矩阵八档——jobs=1/2/4、缓存开到全缓存的 jobs=1/2、关池、
删 fragments 热跑、删 .cmi 热跑——271 个 .cmi 清单和 SA 流
哈希全同。缓存的同场交替 A/B 难看也照报：v0.1.43 worker CPU
50.73/50.68s（873/874 次主回收），规范化无缓存 53.08/52.09s
（874 次，规范化本身 0.42–0.48s，其余在机器飘移里），缓存
HOT>=20 是 55.67/54.33s（884 次），HOT>=8 是 58.48/60.20s
（943/941 次），HOT>=4 是 57.96/58.74s。预载本身便宜，但每个
worker 继承活着的 Env 缓存，主 GC 在解析、检查、生成全程扫
它。stock 预载划算是因为 worker 本来就要持有那些签名；项目
缓存里大半是当前任务不提的单元。不触摸组件、放宽堆、检查完
扔缓存、worker 自己预载都试过，全亏。

全量门禁 228 过 / 0 败，新增 test/cmi_repro.py（40 项）拿菱形
依赖、无关分支、include/别名、函子、GADT、开放类型、多态
变体、递归模块、一等模块、孤立 .mli 守同一性质，还测 stock
ocamlc 能读规范化文件、无关接口编辑不移动邻居的 .cmi。SA 逐
字节没变，TUI settle 14.06s 后静默、15 键中位 17.3ms、退出
码 0，--version/--help 正常。VM 在 TUI 测量中途重启过，TUI
是重启后重跑的。外部联网欠账照旧点名不做：sqrequest TLS、
decode_dl、真模型 API、models fetch、OAuth、upgrade、
websearch。

## 0.1.43 — 前端 worker 阶段拆分：先看清钱在哪，再下刀

worker 在每份读数里都只是一个 CPU 总数，内部的阶段计时随进程
一起丢了。这版把阶段数带回父进程、给 worker 加了 SIGPROF 采样
（OCAML_SA_PROFILE），然后对着栈修掉生成代码里的平方级和重复
拷贝。ococ 0.1.42（2e7e077）同场次前端 A/B：worker CPU 约 -3%，
bundle 子进程约 -0.8s，前端一共约 -4%；全量冷编 user 时间中位
约 -2.3%，总 CPU 被 sys 噪声盖住分不开，照报。生成 SA 逐行没变
（差异只有编译树路径长度带来的 602 行字符串长度）。

- Stock 接口父进程预载一次。每个 worker 原来各自重读
  Stdlib/Unix 的 .cmi 并重做子模块组件替换；父进程现在 fork
  之前加载一次、每模块摸一个值，所有 worker 继承同一状态，
  池开池关和加宽重试都一样。项目自己的 .cmi 不这样缓存，
  因为加载会铸本地 stamp，任务分配会改变 .cmi 字节；被遮蔽
  的名字不载。expr_weight 记忆化（12.2M 到 0.92M 个节点，
  计数不变），mirror 不切子串，free_collect 用表，tick 拼接
  按段写，bundle 子进程拿到 worker 的堆设置。

全量门禁 227 过 / 0 败（叠在 pin53 3403621 上的最终树整轮跑）。
TUI 字节帧数逐项相同、退出码 0，settle 没看出倒退——SA 没变，
本来就不该变。VM 在测量中途重启过，跨场次绝对数不可比，证据
里写明了。外部联网欠账照旧：sqrequest TLS、decode_dl、真模型
API、models fetch、OAuth、upgrade、websearch。

## 0.1.42 — 异常检查合并：后一次检查会做的，这次不做

生成器在每个可能抛异常的调用后面检查挂起标志，程序带信号时
每次分配后面也检查，ococ 0.1.42（2e7e077）的 SA 里有
267,862 处、每处三行。删掉一处检查不会让异常消失——标志还
挂着，下一次检查读的是同一个标志——所以这版问的是中间那段
代码会不会看出区别，删掉能证明看不出的 136,791 处。

- 运行时是读过才算的。ocaml_alloc 遇到已经挂起的异常不跑
  用户代码（pending 队列有挂起守卫），还照常给有效块、标志
  不动；字面量构建器、ocaml_code_of、sa_math_ 和影子 push 是
  同一份审计。真正能抛的调用在异常时给的是假值，所以它的
  结果算污染：可以旅行、可以存进没人看得见的块，一旦要被
  解引用、交给调用或喂给可能 trap 的操作，检查就留。更早
  分配的块哪怕看着再新也不算私有，因为早先的调用可能拿到
  过它；其余存储、除法、回边和没见过的行形状全都留检查，
  handler 目的地的检查绝不推到 return 后面。说不清就全
  保留，事实只关于本函数的文本，摘要缓存照记。

同场次交替 A/B 四轮（基线 v0.1.41 a6f6b79 同场重编，jobs=2）：
冷编中位 CPU 117.30 到 115.01s（约 -2.0%），SA 4,866,355
到 4,454,819 行（-8.5%），检查少一半，二进制 -5.7%，330 块
零回落，DCE 里看不见多走一遍图的钱。汇率和镜像那刀一个样：
后端按函数收费比按行重，前端 worker 那约 38s 一点没动，
下一刀就是冲它去的。中途 VM 被替换过，绝对读数和上一节
不可比（sys 时间涨了约 25s），证据里写明了。TUI settle
13.04/13.68 对 13.77/14.18s CPU（约 -4%），字节帧数逐项
相同，退出码 0；RSS 两边自己就飘 30MiB 以上，照报。

全量门禁 227 过 / 0 败，VM 替换后整轮重跑的。新 corpus
108_exn_check 摆齐能看出区别的形状：假值带着标志 return、
handler 在本帧跑、raising 调用后的 mutation 不能发生、
越界和除零不能覆盖路上的异常、嵌套 handler、互弹跳、lazy、
部分和过量应用、异常物理同一、纯分配循环里的 raise；
SIGALRM 探针确认分配循环照样听得见信号。快照的差异只有
删除、逐行全是检查，--no-dce 逐字节没动。

外部联网欠账照旧不做：sqrequest TLS、decode_dl、真模型
API、models fetch、OAuth、upgrade、websearch。

## 0.1.41 — 影子镜像活性：收集点碰不到的根不写

上一节留的下一刀。生成器在每个可能带堆值的寄存器定义后无条件
写一条影子镜像，ococ 0.1.42（2e7e077）上是 883,939 行，文本序
普查给的可删上限约 35 万，但文本序看不见回边。这一版在 DCE
分类时问控制流图，只删能证明没用的镜像，实际删掉 306,626 条。

- 收集只在调用里跑：ocaml_alloc 或显式 Gc，运行时锁保证一次
  一条 OCaml 线程，信号等 tick。所以分析只需要把调用当收集
  点，一次后向位集走图带两个集合——哪些寄存器活着，哪些会被
  前面的收集点碰上还重要。调用后还活着的值、调用的操作数、
  以及存进 v_argbuf 且前面还有调用的值都保留镜像：参数缓冲
  是栈、没人扫它，ocaml_apply 的通用循环会在被调方镜像参数
  之前复制闭包，trampoline 也明说调用者的帧要替整个调用守住
  闭包和参数。存进堆块或共享缓冲则把职责交出去——缓冲按布局
  扫，块要么本来就从根可达，要么只活在寄存器里，那时块自己
  的镜像在同一道问题前守住内容。
- 只有三类读过的调用不算收集点：ocaml_code_of 是一次 load，
  sa_math_ 在本线程持锁时算 f64，影子 push 推指针加 memset。
  图说不清的形状（跳转到不在这儿的标签、分支缺目标、标签
  同时是寄存器）让整个函数退回全保留。事实只关于本函数的
  文本，摘要缓存照记；帧不重编号，快照的差异逐行全是镜像
  删除，--no-dce 快照逐字节没动。

同场次交替 A/B（基线 v0.1.39 f91f46a 同场重编，jobs=2，干净
窗口三轮）：冷编中位 CPU 89.77 到 87.24s（-2.8%），墙钟
68.66 到 65.68s；SA 5,148,183 到 4,840,792 行（-6.0%），
二进制 80.9 到 74.1MB（-8.4%），334 块零回落，后端多内联
194 个站。单独量后端 CPU 41.76 到 39.85s，分类的分析本身在
DCE 的 2s 里看不见。第一组三轮撞上 sim 线的全量门禁，中位是
平的，读数原样留在证据里，干净窗口才是上面的数。

运行没倒退，还顺带快了一点：TUI 同脚本 settle 11.63/11.77
对 12.28/12.37s CPU（约 -5%），15 键中位 17.6/17.6 对
18.2/18.5ms，各阶段字节帧数逐项相同，退出码 0。RSS 难看的
照报：settle 375-380 对 367MiB，堆台阶在飘还是真涨了约
10MiB 这一节分不开。这一节中途 sim 线发了 v0.1.40，所以
最终树 rebase 到 d4f8fa6 上再验：全量门禁 226 过 / 0 败
（gc stress、threads、signals 都在里面），ococ 冷编零回落、
TUI settle 11.13s。新 corpus 107_mirror_liveness 把危险
形状摆在收集压力下：部分和过量应用时参数只在参数缓冲里、
异常 handler 读调用前的值、回边携带的累加器、填好的块跨
调用、互递归弹跳。

外部联网欠账照旧不做：sqrequest TLS、decode_dl、真模型
API、models fetch、OAuth、upgrade、websearch。下一刀是异常
检查的约 56 万行，再往后前端 worker 阶段拆分。

## 0.1.40 — sim 驱动的对话段：浮点格式化进 SA 和快 Printf，影子 push 传状态

这一版用本机模拟大模型量 ococ 0.1.48（ab1e441）的整轮对话，模拟
服务器毫秒级应答，所以时间全是程序自己的。采样把请求组装那段
钉在两个没想到这么贵的地方上，启动那段也顺带查清了一笔。

- %.15g 一次 52 微秒，原生 0.5 微秒。精确十进制展开是 base-ten
  数字逐位过 OCaml refs 乘的，string_of_float 的 SA 版还没分块，
  而字面量格式的快 Printf 本来就拒绝浮点，所以序列化模型目录
  的几千个价格还要再付整个 CamlinternalFormat。现在展开进 SA
  （base-1e9 limbs 加 5^13/2^30 分块，两处共用一份），C 浮点
  转换 %f/%e/%E/%g/%G 带字面量填充和精度进快 Printf；%F 和
  十六进制留通用路径。隔离读数：20k 次 %.15g 从 1.01-1.12 到
  0.20-0.21s CPU，string_of_float 0.24 到 0.020。
- 每个生成函数的影子 push 都走 ocaml_gc_state()，底下是后端
  modstate 的线性扫描，两样加起来占启动样本一成，而分配早就从
  共享缓冲一加载了。prologue 现在同样一加载，push 传状态；
  没缓冲的运行时助手留旧包装，DCE 的纯助手和空 init 判据同步
  教了新形状。调用形基准约 -8%。
- 根标记先过零和奇数测试再调用，影子栈大半是零槽和立即数；
  大分配在快路径里也试 carve 块，try 本来就先问它。

sim 对照（基准 v0.1.39 和新版同场次重编 ococ 0.1.48，干净 HOME，
serve+REST，交替跑，机器约 1.5 核且 load 2 到 4，CPU 为主读数）：
对话 CPU 工具轮 5.88/6.58 到 3.41/4.67s，文本轮 5.60/6.26 到
3.42/3.88s，约 -35~42%；总 CPU 约 -17%。三工具每轮都对。启动
基本平（listening 约 9.2s CPU，官方约 1.25s），catalog 解码和
GC 还在里面，那是下一刀。二进制 81.6 到 82.5MB，prologue 每
函数多一条加载的账原样记。全量门禁 225 过 / 0 败，printf 矩阵
6,135,506 字节跟 stock 相同，新 corpus 106_fast_float_printf。

## 0.1.39 — 入口不变量：GC 状态、影子顶和常数只写一次

继续压冷编。普查 ococ 0.1.42（2e7e077）的 5,501,286 行 SA 时，
影子镜像旁边冒出一个同样大、而且不用活性分析的靶子：每一次
分配和每一次直调都重新加载 GC 状态指针（249,631 次），每一次
直调都重新加载影子顶（67,880 处），每一次用到常数都重新定义
它（170,501 次里只有 84,795 是该值在该函数里的第一次，unit
一个人 71,777 次）。这一版把三样都搬进 prologue。

- 三样都是不变量，理由逐个核过。状态指针属于进程，共享缓冲
  那个词写一次就没人再写。直调恢复的影子顶是本函数自己帧的
  末尾，在每条能到达调用的路径上都是：trampoline、弹跳循环、
  推帧的运行时助手都把顶放回去，线程切换把顶带在描述符里。
  prologue 用帧基址加帧大小算出来，调用后的 store 留着。
  常数一个值一个寄存器；首次用处经常坐在一个分支里，懒发射
  保证不了支配，prologue 能。emit 拒绝后来对这些寄存器的
  定义，共享不靠调用者守规矩。
- 每次索取照花临时名和行数，outline 预算继续读原来的大小，
  没有函数改形状。只写身体真用到的，不分配的叶子一个状态
  加载都不带。main 的不变量落在影子 push 后面，因为它开始时
  共享缓冲还不存在。tick 要不要落也不再逐字扫成品文本四遍，
  emit 在调用写下时记事实。
- tick 助手化量了没要：再省约 15 万行 SA 和约 1s 冷编，但分离
  链接时助手跨块内联不了，settle 付约 2% 真调用。运行别倒退，
  拒了。

同场次交替、jobs=2（本机内存整场低于冷编窗口，两版同口径，
CPU 为主读数）：冷编中位 96.6 到 90.6s，约 -6%；SA
5,501,286 到 5,148,183 行（-6.4%），二进制 87.1 到 80.9MB，
337 块零回落，后端多内联 144 个站。TUI 同脚本 settle 两版
分布重叠算平（12.20/12.83 对 12.39/12.66s），打字略好，各
阶段字节帧数相同。全量门禁 224 过 / 0 败，新 corpus
105_entry_invariants 覆盖分支常数、深直调递归、异常和 lazy
交错、init chunk 与 main。镜像活性（883,939 行）是下一刀。

## 0.1.38 — 瘦直调调用站：不弹跳的被调函数不带标志测试，RSS 归因到底

上一版的交换记着运行 -12% 换冷编 +13%、二进制 +16%、RSS
+约 50MiB 没归因。这一版收冷编那份，并把 RSS 查到底。靶子还是
ococ 0.1.42（2e7e077），v0.1.37 的编译器和二进制同场次重编
重跑，上一节的数不冒认。本地 pty，不外联；机器约 1.5 CPU 且有
并行线，CPU 是主读数。

### 弹跳是被调函数文本的事实

生成代码里只有 emit_bounce 写弹跳标志，而函数体做的每次调用
都在返回前把标志结清，所以自己没有 emit_bounce 的函数体返回时
标志必为零，调用站测它只能读到零。自尾循环也在这一类，它跳
L_RECUR。事实住在 known_code 的第三个字段，跟代码名和组 arity
一起走，别名、include、再导出都漂不了它。

- 注册时答 true，因为函数体还不存在而调用者经常先生成——init
  块、递归组排在前面的成员、刚注册了内层函数就要调它的外层、
  整组 drain 的 vendored bundle。组 drain 完就知道了：
  emit_bounce 写时就标函数，drain 收集答案，组内文本里多余的
  测试修补掉，表里写进真答案，之后的单元发射时根本不写测试。
  生成两遍太贵，从 Typedtree 预测要重导出 outline 预算；
  已发射的文本是唯一精确的证人。修补只认 apply_known 写的那
  一种形状，别的形状响亮拒绝。
- 缓存是最危险的一条。表的 digest 随函数开始或停止弹跳而动，
  依赖单元的缓存条目被拒、调用站重新生成；组内 consulted
  digest 改写成补表后的表，不然咨询过自己或邻居的单元永远
  miss。unit_cache 加了翻转案例：接口、槽位、arity 全不动，
  身体改成弹跳，调用者必须重编——旧的无测试站会把弹跳哑元
  当答案，输出检查直接抓住。
- 发射时省测试也照花名字和行数，从表拿到答案的站和事后修补
  的站留下同样的文本，串行和并行输出不漂；outline 预算继续
  读原来的大小。影子栈顶还在每站，被调函数弹不弹跳都推帧。
  快照 diff 是纯删除：992 站各六行，一行新增没有。

### 读数

- 冷编同场次交替：CPU 中位 103.8→98.4s，约 -5%，配对每对都
  是瘦站低；SA 5,733,089→5,501,286 行，二进制 89.3→87.1MB，
  339 块零回落。27,602 个函数里 9,031 个会弹跳，67,880 个
  直调站里 39,331 个指向不弹跳的，每站砍六行加标志的栈槽。
  后端内联 sites 少 39k（消失的蹦床调用），expanded 还多 45。
  账没收完：v0.1.36 是 4.94M 行、76.7MB，剩下的大头是每站
  三行影子顶、入口 tick 和内联展开。前端修补第一版拆行列表
  差点吃掉收益（worker 31.9→35.1s），改按偏移定位、整段
  拷贝后约 +0.5s。
- TUI 同脚本：settle 13.22/13.07→12.54/12.54s CPU，再 -4~5%；
  打字没动，各阶段字节帧数逐项相同。
- RSS 归因：smaps 分类显示常驻文本页只多 2.8MiB（二进制大
  12.6MB，热的才进内存），线程栈合计两兆多，剩下几乎全是
  GC 堆。最终 live 三版一样约 22MiB，堆却按台阶跳——回收
  恰好落在 catalog 洪峰上时 live 读到 7.5M words，增长规则
  按四倍 live 买堆，收缩阈值又让台阶留着。同一二进制两跑能
  差 60MiB，v0.1.36 四跑 255-296MiB、v0.1.37 266-323MiB，
  分布重叠；上一节 +50MiB 有真倾向（线程 5→6、tick 搬家
  改了抢占点），单点读数也夸大了它。瘦站没可靠降 RSS，不
  假装修了；真收 RSS 的靶子是收缩阈值和四倍增长，代价是停顿。

### 门禁和欠账

全量门禁 223 过 / 0 败，一次过。新 corpus 104_settled_bounce
把两种形状缠到最紧（无测试包装包百万转、弹跳链末端异常、
handler 尾调用、深非尾加分配），跨单元项目加自尾、混合分支、
再导出和 include 的弹跳子模块，都跟 stock 4.14.1 逐字；两份
快照故意更新。外部联网仍全是欠账：sqrequest TLS、decode_dl、
真模型 API、models fetch、OAuth、upgrade、websearch；
Str/Bigarray/Dynlink/Graphics 也没动。

## 0.1.37 — 运行性能第二刀：已知函数直调，ococ settle 同场次 14.28→12.5s CPU

上一版剖面剩下的前端大头是 apply 占 17%，这一版就是冲它去的。
靶子还是 ococ 0.1.42（2e7e077），基线 v0.1.36（c49543d），基线
二进制同场次重跑了，上一节的数不冒认。本地 pty 和本地 serve，
外部联网一条没做；机器约 1.5 CPU，CPU 是主读数。

### 直调的许可只有一条

编译器能担保这个名字加载出的闭包指向哪段代码，且实参个数恰好
等于那段代码的参数组 arity——collect_params 切的组，不是类型
箭头数。闭包连捕获一起照传，参数还是那个栈槽，所以被调函数
分不出来；消失的是 ocaml_apply 的栈帧、supplied/arity 检查和
间接调用，点名代码还让后端能内联它看得见的小叶子（ococ 冷编
内联了 9,316 个站）。

- 代码事实（SA 名加组 arity）跟值的位置同行，住在 mr_values 的
  条目里。遮蔽、include、签名约束都只是搬条目或在前面压新条目，
  事实没法漂到同名的另一个值上。本地标识符进 Ident.Tbl：命名
  函数和 external 注册自己，别名继承，include/open 铸的新
  标识符从源表继承。运行时块的字段一律不带事实——函子结果
  取决于应用，递归模块字段可能还没填——那些保持普通 apply。
- partial、over、标签洞、值当值用全到不了直调。非简单模式结束
  参数组，所以对 (0|1) y 给一个参数恰好精确，Match_failure 在
  被调入口抛，跟 stock 一样；给两个是过应用，留给运行时循环。
  复用的 partial 还是每次重跑默认值。编译器自己的表内调用
  （fmt_fast、Buffer.add_string、解析器、Unix stub）走同一条路；
  outline 和 array_fill 帮手故意保持 apply 形状，DCE 的纯帮手
  规则读的正是那个形状，DCE 的缓冲区守卫认了直调和新蹦床。
- 两件职责搬家不消失。影子栈顶还在调用两侧保存恢复，因为生成
  函数没有 epilogue；被调函数尾弹跳时标志测试把它交给
  ocaml_run_bounce，就是 ocaml_apply 本来会进的通用循环。无帧的
  精确弹跳循环实测过、丢了：通用循环本来就在一个帧里转完整条
  链，2000 万转互递归没变快。抢占 tick 搬进被调入口，每函数一次
  而不是每调用站一次；不调用生成代码的函数（ococ 约九千个叶子）
  不花这个预算，它们界内返回，弹跳也算，蹦床按转记账。

### 读数

- TUI 同脚本（pty 160x40，新 HOME，--standalone，禁 fetch）：
  settle 14.28s→12.53/12.58s CPU（两轮），startup+settle
  15.74→13.9s，15 键 0.33→0.30s、首字节中位 20.1→18.7ms，
  小屏 15 键 0.24→0.22s。打字只动一点，每键的成本大头不在
  调用层；原生 settle 0.22s，差距还很大。各阶段字节和帧数
  逐项相同。RSS 难看原样报：328.7→约 375MiB，二进制只大了
  13MB，剩下的还没归因，体积线一起查。
- 本地 serve 加真插件：就绪 27.6→24.33s CPU（墙 35.23→25.09s，
  load 不同，CPU 口径 -12% 跟 settle 对得上），rpc status/echo
  200、fail 400 deep.boom、info 200。
- 隔离基准：inc 2000 万 0.57-0.59→0.38-0.39s，非尾互递归
  0.99-1.08→0.61-0.67，peek 2.18-2.23→1.85-1.88，listmap
  2.43-2.46→1.92-1.98，printf 0.88→0.78；互递归尾弹跳没变快，
  alloc 没动，本来就不调用。
- 编译账难看，原样报：ococ 冷编 88.6→100.4s CPU，341 块零回落，
  二进制 76.7→89.3MB，SA 4.94M→5.73M 行。67,875 个直调站每站
  多约 7 行，入口 tick 和后端内联都有份。运行 -12% 换冷编
  +13% 和体积 +16%，这个交换记在这里，不藏。

### 门禁和欠账

首跑 219/3，三红全是预期的：两份 .sa 快照（调用形状故意变了，
已故意更新）和 GC 根门禁挑出新蹦床 ocaml_run_bounce 没影子帧
（审计后豁免并写明理由：弹跳缓冲区根住待跑闭包和参数区，
ocaml_apply_general 从那里带帧）。重跑全量 222 过 / 0 败。新
corpus 103_direct_calls 和 test/projects/direct_calls 把 partial
复用、过应用、模式时机、百万转弹跳、别名抗遮蔽、每实例捕获、
跨单元和函子两实例都锁在 stock 4.14.1 逐字上。后端份带读数
交 bear：内联拒绝约 497k 是 sig_kind（跨块看不见函数体），约
17k 是 v_argbuf 的 stack_alloc。外部联网仍全是欠账：sqrequest
TLS、decode_dl、真模型 API、models fetch、OAuth、upgrade、
websearch；Str/Bigarray/Dynlink/Graphics 也没动。

## 0.1.36 — 运行性能第一刀：字面量按位置只建一块、回收按分配量走、普通调用不再替通用路径付钱

这一版先同口径复测、再剖、后修，靶子是 ococ 0.1.42（2e7e077），
基线 v0.1.34（a5debfa），本地 pty 和本地 serve，外部联网一条没做。
机器约 1.5 CPU 且有并行线，所以 CPU 是主读数，墙钟都带 load；
难看的数原样记在这里。

### 改了什么

- **一个字面量位置只建一块。** 以前字符串、浮点和定宽整数字面量
  每次求值都重新分配并复制：JSON 打印器每个值都重建一遍 "null" 和
  转义串，TUI 每帧重建样式串和 Printf 规格，收集器再把它们标记清扫
  一遍。先对 stock 4.14.1 字节码实测过形状才敢动：同一拼写求值两次
  物理相等，不同拼写即使内容相同也不相等，折叠拼接每次新鲜。每个
  位置现在占一个全局槽，首次求值建块、之后 load；新
  test/corpus/100_literal_identity 把这几条全锁住。字符串模式也
  不再建字面量走通用 compare，而是长度加字节直比 @const。
- **回收按分配量 pacing。** catalog 解析剖面里最扎眼的是收集器：
  活集还不到堆的 40%，它已经在同一堆大小上全量回收了十一次，每次
  都因为一个 Hashtbl 数组找不到连续空洞——小分配早把大空洞切碎了。
  现在分配失败不再自动等于全量标记；自上次回收分配满一个活集
  （至少一百万 words，小程序行为不变）才回收，预算内先长堆。
  预算试过一倍、两倍、四倍活集，四倍把基准 RSS 推到 600MB，拒了。
- **普通路径不再替通用路径付钱。** GC 状态指针搬进共享缓冲区
  （word 2072，全局槽顺移一位），每次分配不再穿过后端线性扫描的
  modstate 表；ocaml_apply 对精确调用不推影子帧，partial、over 和
  bounce 落到拆出去的 ocaml_apply_general，快路径也不再背通用循环
  的栈帧；GC 标记合成一个循环，原来每个对象三层调用；分配的 bucket
  pop 和 carve 内联进 alloc_st。

### 读数

- TUI 同脚本复测（pty 160x40，新 HOME，--standalone，禁 fetch）：
  settle 21.63s→16.57s CPU（墙钟 25.06→30.13s，新版那轮 load 更高，
  不拿墙钟冒认），15 键 0.56→0.48s、首字节中位 25.5→20.2ms，
  ctrl-p 0.51→0.35s，down5 0.32→0.16s，startup 1.55→1.20s。
  原生同版 settle 0.22s、首字节 2.0ms，差距还很大，这只是第一刀。
  RSS 基本没动，323.8MiB 对原生 75.5MiB。各阶段字节和帧数三边逐项相同。
- 本地 serve 加真 Plugin_sdk 插件：就绪 71.89s 墙/42.3s CPU →
  35.23s 墙/27.6s CPU，原生 6.07s/3.9s；rpc status/echo 200、
  fail 400 deep.boom。深测旧数 70–94s 和这次基线对得上。
- 隔离基准（真 json.ml 解 10,989,488 字节 catalog，文本来自
  0.1.24 证据，是迭代基准不是本体）：解析 8.7–8.8→4.5s CPU，
  打印 3.5→1.9–2.0s，回收 31→10 次，RSS 492→463MB，输出字节相同；
  原生 0.40s。微基准 printf 1.459→0.961、buffer 0.541→0.379、
  peek 0.337→0.228、listmap 0.397→0.254、float 1.597→1.031。
- 编译账难看，原样报：ococ 冷编 88.6s CPU（基线 83.2s），337 块
  零回落，二进制 71.5→76.7MB。字面量槽和内联快路径的体积账记在这里，
  体积线以后再收。

### 门禁和欠账

改动先在 a5debfa 上跑全量 217/3，三红全是预期的：两份 .sa 快照
（运行时形状故意变了，已故意更新）和 DCE 守卫测试还往旧的全局区
起点 16576 伸手（现在那是 GC 状态指针，测试改到 16584）。兄弟线
期间发了 0.1.35（adb7b61，main 大栈线程），本线 rebase 到它之上
重跑全量，220 过 / 0 败，一次跑完。剖面剩下的大头是已知函数直调
（跨单元代码名元数据加捕获和 partial 语义），没在这节仓促上；
SA 底层份带读数交了 bear。外部联网仍全是欠账：sqrequest TLS 和
证书校验、decode_dl 的 brotli/zstd、真模型 API 整轮、models fetch、
OAuth、upgrade、websearch；agent bash 真 provider 回路、对原版
opencode 的 conformance、Str/Bigarray/Dynlink/Graphics 也没动。

## 0.1.35 — main 挪到自有大栈线程：ococ 0.1.48 的 TUI 对话和 CLI run 在默认栈上真能跑了

靶子是 ococ 0.1.48（ab1e441），用户定的稳定基线。这一版的代码
变化只有一件（a6b7ae4），但它是深测挖出的第二个严重 bug，也
是用户 12-18 说「TUI 对话还不能用」的真身。第一个严重 bug，
多线程 fork 死锁，修法已经在 0.1.34 里出货（814eb99）；这里把
两个放在一起记，因为深测的结论要合起来才完整。

### 两个严重 bug

- **主线程栈溢出（这一版）**：生成的帧比 stock 大得多（纯递归
  每帧机栈约 1.1KB，stock 原生 16 字节），继承来的 8MiB 主栈
  只装得下约 7,700 帧。ococ run 在主线程上组装指令和模型请求，
  默认栈下三次段错误，请求根本没发出去；serve 的 handler 线程
  有自有栈，所以一直没事，深测第一次真走到请求组装才暴露。
  生成的 main 现在第一行调 bootstrap，在收集器和描述符都还不
  存在时起一根自有栈（512MiB，带保护页的 mmap，只有真碰到的
  页才驻留）的线程重入 main，原线程屏蔽一切信号停泊在 join
  里，跑程序的那根恢复继承的掩码——没有 SA_RESTART 时信号落
  到停泊线程上会让阻塞的 read 继续睡，这个竞态不能留。没走
  setrlimit：实测 Linux 确实能把主栈长到新上限，但后端没有
  rlimit 出口，而且抬了上限每个子进程都继承。ulimit -s 对
  OCaml 代码从此没有意义，两个方向都是，控制换成
  OCAML_SA_STACK_KB；clone 或 mmap 被拒时 stderr 警告一句、
  在继承的栈上跑，不让一个本来能跑的程序死在启动。默认栈下
  纯递归 7,687 帧段错误变成 381,000 帧后影子栈报错 exit 2
  （stock 522,000），限制现在完全是 32MiB 影子栈。
- **fork 死锁（0.1.34）**：多线程进程 fork 后，孩子里调度器锁
  还记在不存在的线程名下，第一次分配就 futex 挂死，shell
  全灭，整台服务跟着楔死。孩子现在重置调度器、保留存活线程
  自己的描述符和影子栈。

### ococ 0.1.48 端到端，全部默认栈、本地假 provider

- **TUI 真对话通了**。pty 里打字回车，shell/glob/grep 三轮工具
  跑完，终答上屏，marker 落盘，provider 收到 5 个请求，之后还
  能打字，ctrl-c 干净退出。旧二进制同脚本在标题请求之后段
  错误 exit -11，provider 停在 1 个请求。慢还是慢，请求从第一
  个到最后一个跨了约 16s，运行时性能的账没变。
- CLI run 两轮 rc=0，三轮工具真执行；serve 加 prompt 没回归。
  四条 fork 路（fs/find、异步 shell、会话 shell、插件 RPC）在
  冷 HOME 两轮全通，没孤儿进程。
- lion 的 conformance 477/478，唯一红是共用 HOME 的脚本假象：
  first-run 依赖清单被先跑的原生消费掉了，清空 HOME 各跑一遍
  stdout/stderr/退出码逐字节相同。API 面近乎逐字节一致
  （571,048 B 的 openapi.json、model/agent/skill、git vcs、
  错误体），SSE 序列、sqlite schema 和行数、重启持久化、目录
  缓存交叉读都对上，diff 只有 pid、时间戳和生成 id。
- 体积原样记：SA 二进制 72,158,200 字节（约 72MB），原生
  42.8MB。体积线按用户定的排在正确性后面。

### 门禁

合并树 e7ff8df（0.1.34 的 a5debfa 加 a6b7ae4，快照无冲突，
main-stack 那份就是合并后编译器该生成的，门禁里逐字节验过）
全量 test/run_tests.sh 单轮跑完 1607s：218 过、1 红，红是
signals 段 pty.real 30 秒超时，当时机器上还有运行时性能线在
跑 ococ（load 峰值 6.69，可用内存低到 160MB）。没拿拼凑的数
冒充单轮 219/0。那一段随后单独重跑两遍都绿（12 个 PASS，
FAILURES: none，38-42s 一遍），pty.real 单独连跑 120 次全过，
最慢 0.17s，所以这红归因超时假红，根因没钉死，记在证据里。
顶层口径仍是 219 段：threads 整段只算一个 ok，known-fail 删除
体现在段内，28 过 1 known-fail 变成 29/0/0，
19_churn_stack 整条转绿。其余摘录：sweep 1344/1344 行、io
115 过 1 known-fail、unix 33/0、gc root gate 256 个运行时
函数、compile-perf 44/0、seplink 47/0、fn-size 92,867 个
函数最大 1549/2000 行。开跑前亲验参考侧：ocaml 4.14.1、
ocamlc 编出的程序、unix.cma 都 rc=0，后端 pin 是 bear
6dfa456。

### 没测的和欠账，点名

外部联网一条没做：TLS/decode_dl、真模型 API、models fetch、
OAuth、upgrade、websearch 都欠，假 provider 是本地的。
Stack_overflow 还是不可捕获，深递归到顶我们 exit 2 带一句话，
stock 抛异常能接住继续跑；依赖捕获栈溢出降级的程序还是跑
不了，真异常是单独一节。formatter、mcp stdio、
snapshot/worktree、oauth、identity 这几处 fork 点没单独触发。
Str/Bigarray/Dynlink/Graphics 没做。每个程序现在多一根停泊的
OS 线程（/proc 里 Threads: 2），启动中位 0.60ms 到 0.69ms。

功劳不是科莫多一个人的：bear 的后端（6dfa456 的 pty 预算、
sa_thr_create、fork 后的后端重置）让主栈这条路不用等任何人，
lion 的 ococ 和 conformance 套件是深测的靶子和裁判之一。证据
komodo-evidence/deep-test-0.1.48/（conformance/、merge-retest/、
main-stack/、release/）。

## 0.1.34 — ococ 深测修复收口：多线程 fork 不再挂死、pty 普通环境能开、listener 的 close-on-exec 保住，pin 抬到 6dfa456

- ococ 0.1.42（2e7e077）正确性深测在 v0.1.33 上抓到三个红，
  这节把三条并行修复线按序合回 main，外部联网仍一条没做。
  fork：多线程进程 fork 后，孩子里调度器锁还记在不存在的
  线程名下，第一次分配就 futex 挂死，shell 全灭；孩子现在
  重置调度器、保留存活线程自己的描述符和影子栈（814eb99，
  新 test/threads/24_fork_threads）。pty：bear 6dfa456 把
  spawn 暂存改成按向量大小 mmap，前端预算对齐新上限
  （总 4MB、4096 条、单串 1MB），超限仍响亮拒绝并报三数；
  Sys.command 的 7000 守卫保留，因为 spawn_command_ext 没动
  （7ec2293）。cloexec：bind 的 dup2 会清掉 listener 的
  O_CLOEXEC、登记表也被顺手删掉，materialize 现在 dup 前
  记下、dup 后重应用，socket/socketpair/pipe/accept 的
  ?cloexec 也真去设内核标志（c74f0f5，新
  test/unix/32_socket_cloexec 读 fdinfo 和 stock 逐字对拍）。
- pin 链一并进来，不是单变量：term-restore 接线、5333edd
  （后端缓存冷 key 短路，缓存恢复默认开）、54dc542、排队的
  store/atomic_store ^reg move 和 direct-.o 编码器刀，最后
  6dfa456。muse 在中继 67861 裁定 pin 正式抬 6dfa456 并合
  pty-budget、全量门禁后推送。478bcf6 留下的三处过期门禁
  期望（快照 exits mask、compile_perf/seplink 还断言缓存
  opt-in）在 42cf897 修好，冷缓存覆盖保留：compile_perf 真
  删 .backend-cache 并先查 misses=16/16。
- 合并一节一门禁。pin54d+fork（7d68c2e）：snapshot 两份
  逐字节、threads 28/1known/0、unix 32/0、signals 绿、
  io 115/1known/0、compile_perf 44/0、seplink 47/0。
  加 pty（9dd06e9）：dune 绿、snapshot 同、signals 绿。
  加 cloexec（3ae5e7e）：unix 33/0 含新 cloexec 例。
  全量门禁 test/run_tests.sh 在合并头上 219 过 / 0 败
  （VM 重启在 signals 后杀掉进程，threads 28/1known/0 和
  fn-size 74783 函数最大 1549 行是重启后补跑的，日志里
  写明了，没冒认一次跑完）。
- shell 和 pty 面回测 ococ 本体（0.1.42 2e7e077，271 个
  .ml pristine 副本，合并树冷编 69.27s 墙钟/83.22s CPU、
  335 块直出零回落、二进制 71,484,840 字节，load 起约
  3.1；本地 serve 127.0.0.1，HOME 隔离，不外联）。会话
  shell 过去 45s 超时不回，现在 0.31s 回 204，和原生一样
  消息列表为空；/api/shell create 200、get exited、output
  真拿到 via-handler；pty 在包装后正好 8720 字节环境下
  create/list/token 200、websocket 101 收到 hi-pty 和
  cursor 帧、delete 204，服务全程活着。delete 后 cat 僵尸
  仍在，和深测时记录的现象一致，未归因。
- 没做的点名：外部联网全欠（sqrequest TLS 证书校验和
  decode_dl、真模型 API 一整轮、models fetch、OAuth、
  upgrade、websearch），要做得先说清端点和凭证；agent
  bash 工具回路、conformance 对原版 opencode、Str/
  Bigarray/Dynlink/Graphics 也没做。lion 的 test_audit4
  keybind count 原生也红，归 lion 更新测试。证据
  komodo-evidence/merge-deep-test-2026-12-19/ 和
  deep-test-0.1.42/READINGS.md。

## 0.1.33 — ococ 0.1.42 基线立住，冷编 60-64 秒，ocaml_unsetenv 接上

- 0.1.42 在 lib/pty.ml 多了第三个 C 桩 ocaml_unsetenv，前端响亮
  拒绝了它，所以先补缺口再量读数。实现住在 unix.ml 的 putenv
  旁边：环境列表和后端表（sa_env_remove_var）一起动，glibc 拒绝
  的名字（空、带 =）保持安静，因为 C 桩本来就忽略返回值。探针和
  test/signals/pty.ml 都验了 Sys/Unix/列表三处一致、空串和未设置
  分得开、子进程继承的是删除后的环境。快照多了运行时函数七行，
  gc root gate 现在数 251 个运行时函数。
- 读数（ococ 0.1.42 2e7e077，271 个 .ml，--separate 四 job，
  FN_LIMIT=4900，出货默认 SA_NO_CONSTPROP=1、SA_INLINE_DEPTH2=0、
  pin f4454a7、直出 .o 默认、后端缓存 opt-in，只编译加
  --version/--help，未联网）：冷编两轮 63.9s 墙钟/83.3s CPU 和
  60.5s/81.4s，335 块全部直出零回退、零函数警告，SA 4,765,120
  行，二进制 71,095,528 字节，--version 打 opencode v2.5.1。热
  noop 0.25s；main 真改 CPU 3.66/3.44s，json 变长真改
  3.76/3.40s，每次一单元重编、270 个 .cmi 命中。sqrequest 不在
  口径里，不和 lion 的 main+sqrequest 原生读数比，0.1.24 也不混。
- 直出 .o 净收益：同口径 OCAML_SA_DIRECT_O=0 冷编 76.0s 墙钟/
  104.3s CPU（后端工时 65.9 + as 87.7 + finish 7.3）。直出删掉
  as 和 finish，编码器让后端批量工时涨到 100.9，整编净省约 22 秒
  CPU、墙钟约 13-16 秒。后端缓存还开着时同树冷编 152.5s/207.7
  CPU，和 0.1.32 改 opt-in 的归因对得上。
- flat-summary 没合。交错 A/B（frontend-only，每侧四轮有效）DCE
  中位旧 1.442 对 flat 1.411 CPU，差 0.03 秒在噪声里，parse 分配
  56.9MB 降到 45.3MB；这个收益不值它和 classify 原地化在 dce.ml
  上的大冲突，补丁留档。冷编已在 100 秒线以内，编译优化到此停，
  下一步转正确性深测。
- 全量门禁 219 过 / 0 败（语料 102 进了计数，compile-perf 44/0，
  signals 12 过含 unsetenv 检查）。证据
  komodo-evidence/ococ-0.1.42-baseline/（READINGS.md、readings.log、
  readings-cache-on.log、flat-ab.log、gate-full.log）。

## 0.1.32 — 编译刀全合、直出 .o 默认，ococ 0.1.24 冷编 68-80 秒

- 五件编译刀合入主线：classify 原地化（摘要逐字节不变）、SA
  行数减 17.4%（每函数一个异常出口、不到的 Match_failure 不
  生成、死标签不写）、单遍类型检查加常驻 forkserver（ocamlc
  整段消失）、ocamldep 只跑 -modules 并按 stock 算法算链接
  顺序、对象模式加直出 .o 默认（Python 文本手术删掉，对象守卫
  补齐，回落整单元走 as）。合并树全量门禁 218/0。
- 后端缓存改 opt-in（OCAML_SA_BACKEND_CACHE=1）。冷缓存键计算
  在 ococ 321 个无 import 的块上吃约 109s CPU，是后端真活
  33.6s 的三倍多；前端 .o stamp 本来就盖住热重建和未改块，
  关掉只让改动回退、删 units 目录、跨构建共享块和切回 asm
  模式这几种情况重编，产物不变。compile_perf 同时钉住默认
  重编和 opt-in 命中（44/0），seplink 47/0。bear 修键计算后
  复测再议开回。
- 宽记录更新按字段数计重：保留字段不是表达式，行预算以前只
  看见被覆盖的几项，ococ Tui_app 的 cases 辅助函数涨到 2011
  条指令擦过 sci 警告（0.1.48 一个 part 辅助 2353）。字段数进
  expr_weight 后 0.1.24 冷编零函数警告，语料 102 钉住这个
  形状，fn_size 读它的 .sa。
- 读数（ococ 0.1.24 ff080bf，干净 archive，--separate 四 job，
  直出 .o 默认、后端缓存关、SA_NO_CONSTPROP=1、
  SA_INLINE_DEPTH2=0、FN_LIMIT=4900，只编译加
  --version/--help）：冷编两轮 68.1s 墙钟/73.6s CPU（load 起
  1.14）和 79.6s/76.2s（load 起 1.12，第二轮有别线门禁抢核，
  CPU 稳、墙钟涨）；320 块直出零回落、零函数警告，SA
  4,167,902 行，二进制 62,176,232 字节。有缓存时同树冷编
  123.5-160.2s/CPU 170-180s，同版旧最好干净冷编 141.9s。
  热 noop 0.89-1.10s 墙钟、CPU 0.29-0.37s；main 真改 CPU
  3.37/2.96s，json 真改 3.44/3.34s，改了再改回去 main 3.06s、
  json 3.41s，每次都只重编 1 个块，和有缓存的 3.1-3.5s 同
  量级，增量没退化。墙钟在抢核下 6.9-12.8s，不冒认。证据
  komodo-evidence/backend-cache-off-2026-12-19/。
- ococ 0.1.48 还没编通原版：三个新 C 外部函数，bear 的后端
  原语已推，前端原语表在接。冷编定数目前只有 0.1.24。

## 0.1.31 — 后端 pin 逐段抬到 f4454a7，constprop 因编译成本保留关闭

- 用户本人放行后，bear-ocaml-asm 从 f8a20a0 逐段抬到 f4454a7，
  共六十五段：原四十三段队列（含 8e046f6、1a3fbe2、00787ea、
  70fdd7d）加扩展二十二段（直出 .o 编码器、movsx 0c78d59、
  子进程侧缓存键 77e88e4 等）。段 1 是十四提交的捆绑段，含
  srem 幂二修复 5dd6ed3。拆分器新增 OCAML_SA_BACKEND_PROFILE_LOG，
  把批量后端 stderr 的 [timing]/[profile]/[inline] 行留档，
  SA_PROFILE 读数与拒绝桶同一次冷编取。
- 读数口径：ococ 0.1.24 ff080bf，--separate 四 job，冷编加
  main.ml 真改（Gc.space_overhead +1），只编译加 --version/--help，
  未联网测试，SA_NO_CONSTPROP=1 出货口径。基线 f8a20a0 冷编
  152.0 墙钟 / 200.8 CPU，后端工时 88.4；段 1 a44b7b8 后端工时
  79.3（verify 24.0→16.0，process 13.7→6.4），冷编墙钟 153.1，
  as 段吃掉收益。段 2-13 冷编墙钟 145-154、CPU 195-203、后端
  工时 76-83，基本走平，和 bear 预判一致：这批砍的是后端内
  段，冷编大头在 as（约 79 秒）和前端。内联拒绝桶（段 1）：
  sites 411,159、expanded 1,492、sig_kind 408,868（99.4%），
  放宽内联在 ococ 上天花板很小。
- 段 14 398220b 起冷编 CPU 跳到 250-303、批量墙钟 51.9→132.3
  而逐 chunk 计时和只 79→86，疑父进程串行算 326 份缓存键/
  manifest 在计时外，已带读数派 bear（中继 66491）；77e88e4
  的子进程侧缓存键正是这条的修法。段 14 起并行负载灌入，
  性能归因作废、正确性保留；用户定剩余段只验正确性：段
  32-65 每段构建后端、srem 三形状加十二样本对 stock、
  hello/maps_sets 对 stock，三十四段全过。段 0-31 每段 srem
  亦全过，ococ --version/--help rc=0。
- SA_NO_CONSTPROP 复测：srem 语料 constprop 开/关都对 stock
  （5dd6ed3 已修），但段 1 冷编 constprop 开后端工时 91.3 对
  关 79.3，约多 12 秒、二进制小 81KB。编译时间优先，保留
  SA_NO_CONSTPROP=1，理由从正确性换成成本，SA_NO_CONSTPROP=0
  可打开。
- 门禁在 f4454a7 默认配置下 213 过 / 3 败：33_exn_control、
  55_polyvariant_basic 段错误，gc stress 同源。二分：55 首坏
  623d977（depth-2 传递内联），33 首坏 b30fa90（body 128 /
  multi 8 放宽同一形状）；SA_INLINE_DEPTH2=0 单独即让两者对
  stock。compile.sh 默认关 depth-2（缓存键带开关），带二分
  派 bear 修，修好再打开。内联天花板本就小（expanded 1,492 /
  sites 411,159），关掉不伤冷编大局。
- pin 抬到 f4454a7（compile.sh 默认 ../ocaml-sci-f44，CI 与
  ococ-release 的 BACKEND_SHA 同步）。直出 .o 在后端已就绪
  （--emit-obj，as 兜底），拆分器 object mode 仍是独立线，
  本版构建路径不变。证据在 komodo-evidence/pin-raise-0.1.31/
  （results.jsonl、correct.jsonl、逐段日志）。

## 0.1.30 — worklist/emit/user-units 先剖后砍，摘要升 dce-summary-7

- 剖了再定（v0.1.29 稳态 json 改，load 约 0.7-1.3：worklist
  0.46-0.50 CPU、emit 0.35-0.58、user-units 0.42-0.63）：push census
  是 function 435,308/激活 25,324、const 109,531/52,306、slot
  38,811/3,636、register 4,803,462/1,727,515、instruction
  4,027,472/4,026,779，约 3.5M/9.4M 栈三元组是重复；activate 扫描
  4,993,182 行、emit 扫描 body 4,998,455 行保留 4,893,220（run
  240,320、slot 行 42,447、digest 25,317、refs 520,813/distinct
  188,658）；instruction/register pop 99.1% 与前一 pop 同函数，栈深
  峰值 4,517。user-units 子计时 specs 0.060-0.072、cache-read
  0.221-0.272、valid 0.010-0.012。消融（frontend-only）：emit 去
  body scan 0.326->0.207、去 digest 0.312、去 refs 0.328；worklist
  operand 读双倍 +0.20、load 读双倍 +0.06、activate scan 双倍
  +0.01。砍法：事实 push 时标记去重；热表 width 提升到函数记录
  （packed_get_w，逐读不再加载 width byte）；parse summary 存 emit
  行（有 call/address ref 或 slot 的 body 行，约 0.45M/5.0M，摘要升
  dce-summary-7），emit 走 kept bitmap word 扫描 + emit 行，rewrite
  函数保留逐行走法；emit 预存 const/extern item id 不再逐 const
  哈希；unit cache 脱 channel（Unix 整读复用 buffer +
  Marshal.from_bytes + header 核文件大小，撕毁条目用例进
  unit-cache，15 例）；specs 复用 cmi 阶段 digest（project_cmi 写
  .digests.tsv，compile.sh --digests 交 frontend，缺失回退自哈希），
  specs 段 0.060-0.072 降到 0.004-0.006。cache-read 脱 channel 后
  仍在原带（0.219-0.245），fragment 以文本为主、解码占大头，如实记。
  DCE 段计时加 alloc MB，user-units 分 specs/cache-read/valid 子计时。
  bear 新头内容触发执行风险检查，未 checkout/构建/测试，pin 保持
  f8a20a0，SA_NO_CONSTPROP=1 不动，等用户本人明确放行。
- 读数（ococ 0.1.24 ff080bf，四 job，只编译加 --version/--help，
  未联网测试，load 约 2.5-3.1、冷编降到 1.25）：编辑轮 worklist
  0.413-0.452 CPU、emit 0.417-0.508、user-units 0.242-0.268，load
  高于基线轮，墙钟不冒认同口径收益，收益在 census 计数、specs 段
  与消融上认。冷编 159.2/205.4（仍是 bear 段）；热 0.26/0.26；main
  真改两轮 9.65/3.59 与 6.41/3.19；json 变长两轮 10.71/3.86 与
  7.82/3.60。编辑后 keep-sa 文件路径切的 326 个 chunk .sa 与
  .stamp 共 652 文件与流式 v4 逐字节相同，manifest 记录除
  cached/计时/asm_lines 外一致、notes 一致。细节在
  docs/COMPILE-PERF.md，证据 komodo-evidence/ococ-compile-0.1.30/。
- 全量门禁 216 passed/0 failed，19m37s（gates/gate-0.1.30.log）；
  snapshot 与 snapshot-dce 逐字节未动，sweep 1344/1344 行对原版。

## 0.1.29 — summary 脱 channel、小块图瘦身，索引形状升 dce-summary-6

- 剖了再定：稳态编辑读 2394 个 summary 文件（1197 parse 43.2MB +
  1197 cls 46.6MB = 89.9MB），原始读文件 0.09-0.13 CPU、Marshal
  解码本身约 0.08，但 Marshal.from_channel 逐文件 open_in_bin
  隔离测 0.28、在位 parse+classify 两段 0.50-0.86。手写解码器
  建同样的图赢不了 C 解码；成本在 channel 路径和图本身约 0.9M
  小块（head_refs 120k 元组、params 89k 字符串+cons、bounce 与
  return_reg 各约 30k option、classification 8 张表与 func_parse
  3 张表的独立 bytes、digest 字符串、vtable option）。形状升
  dce-summary-6：params/bounce 不存（head 行派生 bounce_of，carry
  链读 head 第二参数）、return_reg 只存 segment、两类表各拼一个
  blob 偏移读、head_refs 按 fragment 打包、digest 32 hex 一函数
  进 fragment blob、vtable 存 ref-name 下标；读取改 Unix 整读进
  复用 buffer + Marshal.from_bytes，解码前 header 长度核文件
  大小（复用 buffer 躺着上一个 summary 的字节，截断文件不核会
  解成邻居的事实，dce-cache 新增撕毁用例当场抓到）。summary
  总量 86.9MB，隔离读 0.16 CPU（旧文件同路 0.22、channel
  0.28）；升级首编 unit cache 与 summary 因 binary digest 全失效
  重算，chunk 身份不变（325/326 stamp 命中）。全扁平访问层仍是
  下一大形状。bear 新头内容触发执行风险检查，未 checkout/
  构建/测试，pin 保持 f8a20a0，SA_NO_CONSTPROP=1 不动，等用户
  本人明确放行。
- 读数（ococ 0.1.24 ff080bf，四 job，只编译加 --version/--help，
  未联网测试，load 约 1.6-2.8、冷编升到 5.75）：parse+classify
  summaries 最好一轮 0.39 CPU（0.19+0.19），其余编辑轮
  0.57-0.76，v0.1.28 稳态 0.50-0.80、本轮基线 0.86；worklist/
  emit 本轮 0.83-0.99/0.80-0.90 随 load 膨胀，墙钟不冒认。
  冷编 298.8/401.0（仍是 bear 段）；热 0.53/0.52；main 真改
  两轮 12.88/6.96 与 5.72/6.06；json 变长两轮 7.31/6.47 与
  6.26/6.48。编辑后 keep-sa 文件路径切的 326 个 chunk .sa 与
  .stamp 共 652 文件与流式 v4 逐字节相同，manifest 记录除
  cached/计时/asm_lines 外一致、notes 一致。细节在
  docs/COMPILE-PERF.md，证据 komodo-evidence/ococ-compile-0.1.29/。
- 门禁：全量 216 passed / 0 failed（19m33s；首轮 VM 替换中断、
  二轮参考侧 ocaml 环境失效作废，整轮重跑为准），chunk-identity
  45、compile-perf 41、seplink 26、unit-cache 12、dce-cache 23
  （新增撕毁 summary 3 例）同绿，sweep 1344/1344，snapshot 与
  snapshot-dce 逐字节未动。证据
  komodo-evidence/gates/gate-0.1.29.log。

## 0.1.28 — frontend 交 partition 给 splitter，索引升 v4

- 两候选剖后选一：v0.1.27 稳态 json 改 frontend 3.19 CPU（DCE 2.15：
  parse 0.42、classify 0.38、worklist 0.58、emit 0.59），splitter
  load_index 0.42 + partition 0.21 + chunks 0.49 墙钟、split 总 1.43，
  离线三者 0.92 CPU；summary 脱 Marshal 上界约 0.80 且要重写 worklist
  访问层，partition 这边可压到约 0.1，选它。流式时 DCE emit 后在
  frontend 做 partition（规则与 split_units.py 逐条相同，emit 收集
  resolved id、stamp 数组做 chunk sets，名字哈希版 0.77 CPU 已改 id
  版 0.35-0.39），索引升 v4 chunk 形二进制 1.76MB（v3 文本 11.65MB），
  splitter 只读 chunk 目录、比 stamp、stale 块才展开 pieces：
  load_partition 0.04-0.07、chunks 0.04-0.10 墙钟，split 总约 0.46。
  chunk 身份改组合式（内容行 MD5 外包 stamp inputs 的 sha256，
  ocaml-sa-chunk-2），两路同名；升级首编全部 chunk 重 stamp 一遍，
  backend batch cache 供 .s。预算不一致/索引损坏/frontend 拼不出
  partition 时拒绝索引走文本路径。bear 新头内容触发执行风险检查，
  未 checkout/构建/测试，pin 保持 f8a20a0，SA_NO_CONSTPROP=1 不动，
  等用户本人明确放行。
- 读数（ococ 0.1.24 ff080bf，四 job，只编译加 --version/--help，
  未联网测试，load 约 1.4-3.3）：冷编 205.7/273.3（仍是 bear 段）；
  热 0.37/0.36；main 真改两轮 12.21/6.08 与 4.58/4.92；json 变长
  两轮 6.02/5.37 与 4.82/5.24。编辑后 keep-sa 文件路径切的 326 个
  chunk .sa 与 .stamp 共 652 文件与流式 v4 逐字节相同，manifest
  记录与 notes 一致。细节在 docs/COMPILE-PERF.md，证据
  komodo-evidence/ococ-compile-0.1.28/。
- 门禁：全量 216 passed / 0 failed（restart drain 中断后整轮重跑，
  40m41s），chunk-identity 45（新增 v4 对照与拒绝
  路径 6 例）、compile-perf 41、seplink 26、unit-cache 12、
  dce-cache 20 同绿，snapshot 与 snapshot-dce 逐字节未动。证据
  komodo-evidence/gates/gate-0.1.28.log。

## 0.1.27 — 摘要按值宽打包，增量大头再砍一刀

- 剖 v0.1.26 稳态增量剩余大头：frontend 2.71 CPU 中 DCE 2.11
  （parse summaries 0.29、classify 0.37、worklist 0.57、emit
  0.68），splitter load_index 0.49 墙钟。summary 整数表此前一律
  4 字节一项，2392 文件共 186MB，比它描述的 .sa 还大，每次编辑
  Marshal 读回。现在每表按自身最大值选 1-4 字节宽打包（首字节
  拼宽度，有符号表按范围选宽、解码符号扩展，超 32 位仍响亮
  报错），摘要版本 dce-summary-5，总量 89.9MB；classify 段
  0.37-0.53 降到 0.17-0.20 CPU，parse 0.29-0.51 降到约 0.26。
  升级首编 unit cache 与 summary 因 binary digest 全失效重算，
  chunk 身份不变（325/326 stamp 命中），不重跑 backend。
  splitter 名字全程 bytes，不再 decode 77k 名字与 calls/amps
  列表，离线 load_index+partition+identity CPU 0.96 降到 0.91。
  frontend GC 默认 minor heap 16MB、space_overhead 200
  （OCAMLRUNPARAM 显式设置不动），summary 读取微测 0.64 降到
  0.55 CPU，堆约多 20MB。emit 全保留函数快路径试过没降
  （0.60 -> 0.65-0.70），已回退不冒认。bear 新头内容触发执行
  风险检查，未 checkout/构建/测试，pin 保持 f8a20a0，
  SA_NO_CONSTPROP=1 不动，等用户本人明确放行。
- 读数（ococ 0.1.24 ff080bf，四 job，只编译加 --version/--help，
  未联网测试）：本轮 load 4.5-6.7，墙钟与 CPU 都被邻居污染，
  与 v0.1.26 低 load 读数不可比，如实记不冒认构建级收益，收益
  在段级与 summary 字节数上认。冷编 208.2/275.4（load 起 6.69
  终 5.09，仍是 bear 段）；热 0.43/0.42；main 真改两轮
  10.87/6.87 与 8.56/6.03；json 变长两轮 10.51/6.71 与
  7.04/6.24。编辑后 326 个 chunk 与 kept .sa 文件路径切的逐
  字节相同，索引仍 11.65MB。细节在 docs/COMPILE-PERF.md，
  证据 komodo-evidence/ococ-compile-0.1.27/。
- 门禁：全量 216 过 0 败（load 约 3-5），chunk-identity 39、
  compile-perf 41、seplink 26、unit-cache 12、dce-cache 20
  （新增宽度边界两例）、signals 12 同绿，sweep 1344/1344，
  snapshot 与 snapshot-dce 逐字节未动。证据
  komodo-evidence/gates/gate-0.1.27.log。

## 0.1.26 — chunk 身份由 kept 摘要合成，不再哈希整份文本

- 上一节留下的靶子：split 的 chunks 段约 0.5s，chunk_pieces 加
  150MB sha256，只为学 325/326 个 chunk 没动。现在索引升 v3，
  每函数带 kept 摘要：DCE 用原 item span 的摘要（进 parse 摘要
  缓存，worker 里算，摘要版本 dce-summary-4）、kept 位图、解析后
  的 slot 行、被改写的 init 调用、从上一 fragment 继承的 trivia
  合成。chunk 身份是这些摘要加拆分器自己放的 header 行（preamble、
  extern/const head、foreign 声明）、chunk 名、stamp 输入，计数
  分段 framing；命中 chunk 不拼 pieces、不哈希文本，stale 才写。
  唯一不精确是保守方向：kept 函数里一条 dead 行移动会移原摘要、
  重编该 chunk，哈希文本本可命中；反方向漏输入静默旧对象是这节
  审计的重点，新语料 test/chunk_identity.py 39 例逐个点名
  （kept 集移动、slot 区移动、SA_* 开关、backend 同 size 同
  mtime 替换靠 inode 识别、删 chunk .sa、篡改 stamp、v2 索引
  回退文本哈希、v3 坏 digest 拒绝索引走文本、合成 fragment 验
  pending trivia/slot/rewrite 三处 extras）。stamp 输入扩到
  backend stat 身份与全部 SA_* 环境变量，热截止同口径；升级
  首编 finish+as 全重跑一遍，.s 由 bear 批量缓存供。bear 新头
  内容触发执行风险检查，未 checkout/构建/测试，pin 保持
  f8a20a0，SA_NO_CONSTPROP=1 不动，等用户明确放行。
- 读数（ococ 0.1.24 ff080bf，四 job，只编译加 --version/--help，
  未联网测试）：chunks 段 0.49-0.76s 墙钟降到 0.17-0.22；冷编
  151.7/188.9（load 1.53-1.72，v0.1.25 为 136.3/185.5 load 0.78，
  冷编仍是 bear 段不冒认收益）；热 0.28/0.27；main 真改
  11.59/5.78（load 约 0.9）；json 变长两轮 4.82/5.14 与
  4.43/4.73。墙钟与 CPU 的差仍是共享 cell 与 ld 页缓存。
  json/main 编辑后 326 个 chunk 与 kept .sa 文件路径切的逐字节
  相同。细节在 docs/COMPILE-PERF.md，证据
  komodo-evidence/ococ-compile-0.1.26/。
- 门禁：全量 215 过 1 败，唯一败 signals 段 pty.real 30s 超时，
  单项复跑 signals 全绿（12 PASS，FAILURES: none），按负载波动记
  不冒充全绿；chunk-identity 39、compile-perf 41、seplink 26、
  unit-cache 12、dce-cache 18 同绿，sweep 1344/1344，snapshot 与
  snapshot-dce 逐字节未动。门禁中途 VM 重启一次、参考侧 ocamlrun
  缺失两次污染读数，均作废重跑，证据
  komodo-evidence/gates/gate-0.1.26d.log。

## 0.1.25 — 摘要打包，调度不再重扫，热构建 0.3s

- DCE 摘要读是上一节留下的靶子（2392 文件 107MB，Marshal 分配
  0.87-1.42s CPU），剖面说成本不在读文件，在 int 数组逐元素
  Marshal、落地每项 8 字节加每数组一个头，摘要在堆里约 400MB。
  现在摘要的大整数表（行偏移、引用起点、操作数、边）打包成
  每项 4 字节的 bytes：Marshal 是一次块拷贝，解码是四次字节读
  加移位、不分配，worklist 逐访问付这个价仍净赚。carry 偏移带
  符号，三张表按有符号打包；放不进 32 位响亮报错不截断。摘要
  版本升 dce-summary-3，升级后首编在 worker 里重算一次。摘要读
  parse+classify 从约 1.30s CPU 降到约 0.37，增量 DCE 从
  2.74 降到 1.43-1.75。worklist 本身也瘦了：每函数的分类和
  解析摘要挂在 worklist 已持有的记录上，不再逐指令两次数组
  索引加 Option.get；activate 扫描让纯/镜像/fresh 行先落穿；
  emit 的索引行手工拼 buffer，不再每 item 一次 Printf 加两次
  列表 concat。worklist 约 0.53s，emit 约 0.41。
- 两个调度器都不再重扫。cmi 阶段旧循环每完成一个文件就从全部
  262 个文件重建 ready 列表、逐个做集合差，热构建里它就是
  阶段的大头；现在邻接表加堆，缓存命中内联回答（一个 key、
  一次 stat、一个小文件 digest，不再送线程池）。热构建 cmi
  阶段 0.72s 墙钟降到 0.08，热总墙钟 1.26 降到 0.32。前端单元
  调度同形：邻接表，命中不等 worker 槽位（旧 sweep 让命中排在
  编译后面），名字和表查找全改哈希表（旧 specs 逐依赖边走
  262 名列表，命中检查逐 consulted 表走 assoc 列表）。worker
  直接写单元缓存、父进程读回，冷编不再把每单元文本在父进程
  里 Marshal 第二遍；缓存写不进去时父进程重算，不为缓存目录
  挂构建。增量 user-units 父进程 0.78s CPU 降到约 0.30-0.41。
- 拆分器 load_index：77k item 里 52k 是 const，而 const 只被问
  head 文本和 vtable 目标，旧解析却逐 const 解五个整数和两张
  名字表。现在 const/extern 只解 head 跨度和 vtable，字段仍
  写在索引里（item 形状给 bear 的 object mode 没动），只是不
  解码。load_index 单测约 0.45s CPU 降到约 0.27，实测
  0.31-0.39s 墙钟。partition 和 manifest 的逐名 regex 改手工
  形状判断，chunk_pieces 的排序改 (order, name) 元组免 key
  回调。新增 OCAML_SA_SPLIT_TIMING 分段计时（load_index /
  partition / drain-wait / chunks），和 DCE 分段同口径。
- 读数（ococ 0.1.24 ff080bf，四 job，只编译加 --version/--help，
  未联网测试；bear 新头 5748727 未 checkout/构建/测试，pin 保持
  f8a20a0，SA_NO_CONSTPROP=1 不动）：冷编 136.3s 墙钟 / 185.5s
  CPU（load 起 0.78 终 2.08；v0.1.24 为 144.4/186.7，as 约
  84s 工作量仍是 bear 直出 .o U2 的靶子）；热 0.32/0.30（旧
  1.05/0.40）；main 真改两轮 12.5/5.05 与 10.8/4.29（旧
  13.5/5.24，load 约 1.1 与 0.6，ld 页缓存 1.91/1.07 占墙钟
  大头）；json 变长两轮 11.5/5.71 与 10.2/4.94（旧 12.9/6.37）。
  低 load 剖面轮 json 改 4.05s 墙钟/4.31 CPU。json 编辑后
  326 个 chunk 与 kept .sa 文件路径切的逐字节相同。细节在
  docs/COMPILE-PERF.md，证据 komodo-evidence/ococ-compile-0.1.25/。
- 门禁：全量 215 过 0 败（19m07s），sweep 1344/1344，
  compile-perf 41、seplink 26、unit-cache 12、dce-cache 18
  同绿，snapshot 与 snapshot-dce 逐字节未动。

## 0.1.24 — emit 不再逐行查哈希，索引先到拆分器先剖

- 增量剩余三块先剖后砍。DCE 3.1-3.3s CPU 里 emit 占 1.1-1.5s：
  每条保留行都拿新元组键查一次 rewrites 哈希表，问它是不是空 init
  chunk 留下的那一行改写，索引构建再把保留行走第二遍收集 calls/amps
  并逐名哈希去重。现在含改写的函数（main 与 segment）是一张布尔表，
  逐行问题是数组读；calls/amps 在 emit 循环里顺手收集，去重戳按
  fragment 的引用编号索引。摘要也改成每 fragment 的不同 @/& 名只存
  一份（p_ref_names），出现处存编号，每构建对程序表解析一次，
  worklist 和索引不再逐出现哈希字符串。输出 Buffer 按程序大小
  预分配并以 Buffer 形态离开，不再为管道拷贝 150MB 成 string。
  emit 降到 0.41-0.61s CPU，索引尾巴 0.2-0.4 降到 0.03-0.07s，
  增量 DCE 1.95-2.77s。摘要形状变了，版本升 dce-summary-2，
  升级后首编在 worker 里重算一次摘要。摘要读本身没动：2392 文件
  107MB，open 加 read 只 0.06s，成本在 Marshal 分配，0.87-1.42s
  是下一刀的靶子。
- 拆分器先读索引、边排空管道边解析分区：流本来就索引在前，旧形状
  却读满 160MB 才看。索引解析（77k item）加 partition 与 SA 传输
  重叠，drain 线程把 SA 拷进预分配 buffer，长度对不上响亮停。
  calls/amps 改 list（DCE 已去重，77k 个 set 建了只迭代一次），
  partition 把 amps 过滤回 item 本身不再建平行 refs 表，chunk 文本
  按 SA 切片逐片哈希、过期才逐片写，未变 chunk 不再 join 150MB。
  索引升 v2：第 11 字段是 item 的 emit 行数，chunk 的 .sa 行数改
  算术不再扫换行；v1 索引照读，扫描作回退。格式仍是 item 形状带
  版本，给 bear 的 object mode 留的面没动，只多了行数字段。
- 链接优先 ld.lld（PATH 上有就用，OCAML_SA_LD 可覆盖回 ld）：
  326 个对象热链约 0.15s 对 GNU ld 约 0.4s，代价二进制大约 0.9MB。
  构建 stamp 带 linker，拆分器与 frontend_cache 热截止同口径，
  切换 linker 必须重链而不是拿另一个 linker 的二进制冒充。
- 读数（ococ 0.1.24 ff080bf，四 job，load 约 1.4-1.8，CPU 为准，
  只编译加 --version/--help，未联网测试）：冷编 144.4s 墙钟 /
  186.7s CPU（旧 151.2/189.3，load 不同；as 约 90s 工作量仍是
  bear 直出 .o U2 的靶子）；热 1.05/0.40；main 真改 13.5/5.24
  （旧第二轮 14.0/7.81，load 约 3.4）；json 变长 12.9/6.37
  （旧 6.62/6.87）。增量 CPU 两项都降，墙钟受 load 与 ld 页缓存
  影响不直接比。json 编辑后 326 个 chunk 与 kept .sa 文件路径
  （索引 v2）切的逐字节相同。细节在 docs/COMPILE-PERF.md，
  证据 komodo-evidence/ococ-compile-0.1.24-final/。
- 门禁：全量 214 过 1 败（19m42s），唯一败是 signals 段 pty.real
  30s 超时，单项复跑 signals 全绿（12 PASS，FAILURES: none），
  按负载波动记，不冒充全绿。compile-perf 扩到 41 例（linker
  切换重链两例），seplink 26、dce-cache 18、sweep 同绿。

## 0.1.23 — 整份 .sa 不落盘了，索引直交拆分器

- separate 项目构建里拆分器是 .sa 的唯一读者，那份 150MB 却要写、
  读回、被 DCE 哈希填索引头、被拆分器再哈希验索引，最后才轮到
  缓存真正需要的 chunk 哈希。现在前端把 DCE 索引和 SA 直流给
  拆分器（--split-stream，长度头加索引在前），整份 .sa 不写，
  两遍整程序哈希一起删；构建身份是 link 顺序的 chunk digest，
  注释改动流出同样的 chunk 就跳后端和 ld。热截止是前端键加
  拆分器 stamp（后端、预算、constprop），在前端运行前判。
  OCAML_SA_KEEP_SA=1 保留旧形状，整份 .sa 和索引在二进制旁，
  给二分和给 bear 交文件用；单文件和非 separate 路径不变。
- 前端链接哈希瘦身：unit fragment 把四段 digest 带出单元缓存
  （生成它的 worker 里算的），DCE 不再重哈希没动过的文本；
  cmi 阶段把已算的源码和 .cmi digest 交给前端键，不再在
  Python 里重哈希 15MB；driver 的文件 digest 和被查表 digest
  按运行记忆化；拆分器索引解析改 bytes 直读加字段级 decode，
  split 从约 2s 到约 1.3s。chunk stamp 带上 SA_NO_CONSTPROP：
  bear 修完 srem、compile.sh 删掉变量那天 stamp 必须 miss，
  不能让关 constprop 的对象悄悄活过 workaround；代价是升级时
  finish 加 as 重跑一遍，.s 由 bear 批量缓存供。
- 给 bear 的接口没动要害：索引还是 item 形状带版本，chunking
  还是拆分器的策略，chunk 缓存键还是它自己的文本；变的只是
  索引和字节怎么到达。直出 .o U2 和 as 约 85s 工作量是他的。
- 读数（ococ 0.1.24 ff080bf，四 job，load 这轮约 1.6-3.6，CPU
  为准，只编译加 --version/--help）：冷编 151.2s 墙钟 / 189.3s
  CPU（load 更高，后端段求和随邻居膨胀，前端和 split 是降的）；
  热 1.46/0.41（旧 1.9/1.0）；main 真改 19.4/7.19（旧
  16.1/8.0，前端 TOTAL 4.66 降到 3.76s CPU）；json 变长
  16.6/7.36（旧 16.9/8.4）。索引解析瘦身后再测增量（load 约
  3.4）：热 1.35/0.38，main 14.0/7.81，json 6.62/6.87。
  json 编辑后的 326 个 chunk 与 v0.1.22 归一证据路径后逐字节
  相同。剩余增量大头是 DCE 本身约 3.1-3.3s CPU（摘要读取加
  emit 150MB 进管道）。细节在 docs/COMPILE-PERF.md。
- 门禁：全量 215 过 0 败（19m15s），compile-perf 扩到 39 例
  （无整份 .sa、流式 chunk 与 kept .sa 切的逐字节相同、注释改
  跳 ld、热跳前端加拆分器），seplink 26、unit-cache 12、
  dce-cache 18 同绿，sweep 1344/1344。

## 0.1.22 — 增量 DCE：摘要缓存和拆分索引

- 单元缓存落地后，增量构建基本就是 DCE，剖面说它大头不在可达性，
  在反复解析和分类没动过的文本。缓存因此只记 fragment 对自己文本
  能知道的事——item 在哪、每条指令是什么、提到哪些名字、碰哪个
  符号槽位、会撞哪些守卫——可达性每次构建都从 main 重算，因为
  活不活属于链接后的程序，缓存它就会链出一个没人编译过的程序。
  carry 上下文进键，miss 进 worker，worklist 跑整数。独立线
  perf/dce-incremental（63aa47e）交回后单独成节合并，冲突只在
  拆分器驱动段：批量调用在前，进程 worker 的 finish 在后。
- DCE 同时写一份保留 item 的索引，拆分器从 .sa 字节里切块文本，
  不再重词法几百万行。索引是 item 形状不是块形状，给 bear 的
  批量缓存和直出 .o 留了自己分组的余地；索引过期就响亮退回文本。
  汇编守卫改 regex 扫描加进程 worker，还是那个 GIL 的理由。
- 读数（ococ 0.1.24 ff080bf，四 job，load 这轮约 1.7-4.3，CPU
  为准，只编译加 --version/--help）：冷编 141.9s 墙钟 / 183.4s
  CPU，DCE 本身 16.3 降到 3.8s CPU，split 6.9 降到 2.4s；热
  1.9s；main 真改 16.1/8.0（v0.1.21 是 34.5/28.1）；json 变长
  改函数体 16.9/8.4（旧 30.4/28.1，两节前是 90.8/68.0）。冷、
  main、json 三段 .sa 归一路径后和前两轮逐字节相同，摘要缓存没
  改一个字节。剩余大头：冷编 as 约 80s 工作量（直出 .o U2 的
  靶子），增量里前端哈希链接约 11s 墙钟和 ld 2-3s。细节在
  docs/DCE-INCREMENTAL.md。
- 门禁：全量 215 过 0 败（19m03s），新语料 dce-cache 18 例在内，
  compile-perf 35、seplink 26、unit-cache 12 同绿，sweep
  1344/1344。

## 0.1.21 — cmi 不记位置了，后端一发批量

- json.ml 的字符串加一个逗号，191 个下游 .cmi 全部重编、ocamlc
  约 53s 工作量，而前端单元缓存和后端块缓存都正确命中。病根在
  .cmi 记了每个接口项的绝对偏移：没有 .mli 的文件变长改函数体，
  后面的偏移整体移位，digest 就为一个和接口无关的理由动了。
  只剥缓存键不够——下游 .cmi 记着旧接口的 CRC，留它过期会让
  同时 import 两层的单元撞 "inconsistent assumptions"，三单元
  小例先验过。stock 自己的 -no-keep-locs 是正解：位置根本不写，
  变长改体 .cmi 逐字节不变，CRC 保持真实；真接口变化（新值、
  改类型、破坏性的那种）照样到达下游，测试逐个点名。代价是
  签名不匹配的诊断不再打印实际声明在哪一行。
- 后端 pin 抬到 bear 的 f8a20a0（中继 64726 定的复测口径），
  拆分器把所有过期块一发交给批量 build-asm 加内容缓存
  （9449e68），最长优先的顺序不变，bear 的 fork 池负责调度。
  我们自己的 .o stamp 先挡住常见重编，后端缓存补它看不见的
  两种：回退后回到旧文本的块、删了 units 目录但项目缓存还在。
  单文件走同一个缓存。直出 .o 在这个 pin 里是 U1（25bb4f0，
  解析器加形分类，观察-only 且只在 --object 模式），没有可开
  的开关，代码里明说，不冒充接上。
- 链上有一件没开。首跑门禁把 x mod 2 = 1 编成恒假，三处语料
  同时红：srem 2 的幂强度削弱（6f6596c）本身是错的，srem 3,2
  出来是符号位提取、答 -1，constprop 只是把寄存器除数折成
  立即数送进去。我们自己的 SA 不直出这种立即数，sdiv 2 的幂
  实测正确，所以 compile.sh 默认 SA_NO_CONSTPROP=1，等 bear
  修完再删；最小 SA 复现和形状表已发中继 64851。读数是关后
  重测的出货配置，第一轮二进制是错编的，计时不留。
- 读数（ococ 0.1.24 ff080bf，--separate 四 job，共享 cell
  load 约 0.6-1.4，只编译加 --version/--help）：冷编 149.4s
  墙钟 / 191.6s CPU（旧 210.8/210.4，后端工作量 317.5 到
  98.0s）；热 0.7s；main 真改 34.5/28.1；json 变长改函数体
  30.4/28.1（旧 90.8/68.0，cmi 191 降到 1）。增量现在大头是
  整程序 DCE 约 18s CPU，那是下一节。冷编 .sa 归一证据路径后
  和上一轮逐字节相同；join 计数单独一轮采了（92235 joins、
  62833 fast、1495798 merge rows，join 本身 0.4s / verify-body
  25.0s）。细节在 docs/COMPILE-PERF.md。
- 门禁：全量 214 过 0 败（20m03s），compile-perf 扩到 35 例
  （等长/变长/真变/破坏性变/backend cache 两形状），sweep
  1344/1344，Unix 32，threads 27 过 1 known-fail。

## 0.1.20 — 命名墙拆了：单元级名字、模块缓存、worker

- 编译节停在它自己说清的那面墙上：标识符 stamp 进程全局，代码
  生成的全局槽位、函数名、const、寄存器都走共享计数器，改一个
  单元把后面每个单元重编号。基线是真改：ococ main.ml 改一行
  130s 墙钟，几乎全是前端为改一个单元重做 262 个。
- 现在计数器住在单元上下文里，单元铸的每个名字带单元键；槽位
  保持符号引用直到链接给每个单元分带余量的区；单元的 fragment
  （文本、槽位数、模块表、生成时读过的每张表和 vendored 答案的
  记录）缓存到盘。Fork 出的 worker 按 ocamldep 图类型检查和
  生成单元，stamp 不离开铸它的进程。剩下的大头是整程序 DCE，
  那是故意留的，增量 DCE 是独立一线。
- 读数（ococ 0.1.24 ff080bf，--separate 四 job，共享 cell，
  CPU 为准）：冷编 161s 墙钟 / 206s CPU（旧 279s CPU，后端份
  没变）；热无改动 1.4s；main.ml 真改一行 35.5s 墙钟 / 27.9s
  CPU，一单元编译 261 命中，后端 326/327 块缓存；json.ml 改
  函数体 40.1s，146 个依赖 Json 的单元一个没重编，因为 Json
  的表没动；json.ml 加新顶层值 61.2s，.cmi 变了 191 单元正确
  重编，stock dune 同样如此。前端冷编 108.6s 到 42.9s，main
  改一行前端 109s 到 22.3s，其中 DCE 约 17s。细节和旧顺序藏的
  两个陷阱在 docs/UNIT-CACHE.md。缓存并行的 .sa 和无缓存串行
  的逐字节一致。
- 门禁：全量 214 过 0 败（30m13s），unit-cache 新语料在内。
  Unix 32，threads 27 过 1 known-fail，IO 115，signals 12，
  sweep 1344/1344，printf matrix 6,135,506 字节逐字节一致。
  snapshot 对按单元级名字更新。

## 0.1.19 — TUI 三刀：分配器、浮点解析、Printf 直通

- 剖面说卡顿不在终端，在三处：分配器在堆碎片化后每次小分配从头
  扫 size bucket，float_of_string 为 "0.05" 跑大整数除法，每个
  字面量 Printf 走通用 CamlinternalFormat 引擎。这一节三处都砍。
- 分配器先从记住的 carve 块切小块，再看 bucket；carve 块从最大
  空闲处补充而不是最小够用的，sweep 的最大空洞留作下一块，bump
  指针退过死堆尾而不是记账。信号轮询离开分配快路径改 1024 次
  分配倒计时，阻塞出口仍显式 poll。堆增长不再盲目翻倍：目标四倍
  活集，远超需要的 committed 页还给内核。Gc.minor 不再跑全量
  回收，这里没有 minor heap。
- float_of_string 标准精确快路径：尾数在 2^53 内、十进制指数在
  22 内，两边都是精确 double，一次乘除以精确的 10 的幂就是正确
  舍入；尾随零不进尾数，catalog 的 1.2500000000000000000 照样
  合格。其余长数字、次正规数、十六进制、ties 原样走大整数。
- 字面量格式加常见转换（%d %i %u %x %X %o %s %b %c、字面量
  padding）的 Printf 编译成运行时一遍扫描编译器从 typed format
  tree 编码的规格串，padding 语义是类型检查器的，不重猜。浮点、
  %S、%a、precision、参数 padding、%#d 分组、部分应用、channel
  中间 flush 全部退回官方引擎。求值顺序保持 stock。
- 两处测试原来靠寄存器复用而不是存活语义，Printf 改动把它们叫
  醒了：85_weak 的中间 ephemeron 再没被提过，signals finaliser
  的值坐在影子槽里熬过两次回收。两处按 86_finalise 的 helper
  形状改明说。snapshot 对按新运行时更新。
- 读数（ococ 0.1.24 pty，同驱动）：catalog 解码 25.1 到约 9.9
  CPU 秒，RSS 641 到 226 MiB，GC 暂停合计 4.25s/最长 490ms 到
  0.88s/94ms；打字 97 到 44 CPU ms 一帧，debug-fps 7.6 到 20，
  单键回显中位 31ms（安静机器），空闲 10s 0.04 CPU 秒零输出。
  下一层是调用固定税：ocaml_apply、shadow_push、状态指针线性
  扫表，加上 bear 的寄存器分配和小函数内联，清单已整理。
- 门禁：全量 213 过 0 败（26m15s），新语料 100_perf_paths 在内。
  Unix 32，threads 27 过 1 known-fail，IO 115，signals 12，
  sweep 1344/1344，printf matrix 6,135,506 字节逐字节一致。

## 0.1.18 — Unix.access 的回归语料：依赖门那条形状钉进门禁

- 用户报的 optional tools not found（zstd、ffmpeg、rg 装了却报
  缺）病根不在 PATH 查找，在 access 的权限位模拟：stat 拿权限位
  加 uid/gid 和补充组自己判 R/W/X，看不见 ACL、真 DAC override、
  noexec，描述符到上限时连 open 都做不了直接 EMFILE。任意一种
  落在三个工具身上、没落在系统工具身上，打出来的就是那一行。
  修法是让内核回答：bear 的 sa_access（faccessat、真 uid）随
  0.1.14 的 pin 已经无条件接上，没有能力位要开——这一节核对了
  那条路确实在主树里，补的是它一直缺的回归语料。
- 新语料 unix 31_access_path：依赖门的 find_in_path 形状、长
  PATH、遮挡条目、链接链、errno 形状，最后把描述符开到上限再
  查一遍。ACL 和真 DAC 需要第二个属主，单 uid 的 harness 摆不
  出来，那部分在 komodo-evidence/path-access-bug/probes/ 的证据
  脚本里，语料注释里也说了。补丁里给旧后端留的权限位兜底没有
  合：pin 已经过了 sa_access，兜底只会把答错的形状留回来。
- 门禁：全量 212 过 0 败（22m43s）。Unix 32 过 0 known-fail
  （含新语料），threads 27 过 1 known-fail，IO 115 过，
  signals 12 过。

## 0.1.17 — 子进程 stdio 搬进子进程：gzip 不再漏进 TUI

- 用户实测的两件同根：TUI 里 gzip 的 "compressed data not written
  to a terminal" 漏进界面，冷启动 serve 的 curl 响应漏进服务器
  stdout。重定向逻辑本身没坏，坏在它站在父进程里做：with_stdio
  先把父进程的 0/1/2 换成子进程的再 spawn 再换回，窗口里有
  find_prog 的 PATH 搜索和环境遍历，阻塞调用放运行时锁、抢占
  tick 也切换，并发 spawn 重叠是常态，另一线程在窗口里把终端
  恢复回 1，子进程就看见终端。修法不用锁：spawn 早就是真
  fork+execve，重定向搬进子进程、fork 之后 exec 之前做，父进程
  的描述符从此不动。父进程只校验，坏描述符在父进程抛 EBADF 且
  赢过程序不存在，和原版探过的一致；fork 和 exec 之间什么都
  不许抛出去，失败统一 127。
- 第二个病根修完窗口才露出来：close-on-exec 登记表是普通 list
  ref，先读表、算新表、再存回去，算表要调函数、调度器能在中间
  切换，另一线程登记的管道被整段抹掉，并发 gzip 五轮挂两轮，
  子进程攥着自己的管道等只有它能给的 EOF。修法是物理相等测试
  加重试，测试和存储之间没有调用、循环和阻塞调用，那正是调度
  器全部的切换点。unix.ml 里同形状的五处表更新走同一个
  update_table。没用互斥锁，因为这张表要在 fork 和 exec 之间
  读，别的线程握着的锁在子进程里指向不存在的线程。
- 合并时和 pin 的新件对齐：dup_to 用真 sa_dup2 不再是 dup 循环，
  cloexec_set 的重试更新和内核 FD_CLOEXEC 并存，SIGPIPE 的子
  进程重置删掉——fc548aa 撤了后端启动 ignore 后内核的 exec
  规则正是原版探过的那条，再重置反而会打破继承 ignore。
  snapshot 对因运行时 cloexec_set 改动按惯例更新。
- 新语料：threads 23_concurrent_spawn_stdio（gzip 160/160、
  open_process_args_full 72/72、system 72/72，只打印汇总，子
  进程漏进真 stdout 的任何字节都是 diff）和 unix
  30_spawn_stdio_edges（坏 fd、交换 1/2、同管双用、stdin 当
  stdout、cloexec 恒等、关闭恒等加父进程恢复）。
- 门禁：全量 212 过 0 败（28m54s）。threads 27 过 1 known-fail，
  Unix 31 过 0 known-fail，IO 115 过，signals 12 过，
  sweep 1344/1344，printf matrix 6,135,506 字节逐字节一致。

## 0.1.16 — 编译时间：一次类型检查、缓存的 cmi 图、诚实的截断

- 先量后砍（OCAML_SA_TIMING=1）。前端把每个用户单元类型检查两遍，
  第一遍只为扫引用；原版 .cmi 的 imports 是那个扫描的超集，所以
  驱动先查候选闭包、用户单元只查一遍，然后照样跑精确扫描兜底。
  全量 ococ 的 .sa 逐字节不变。.cmi 阶段按依赖图调度、实现文件查
  完类型就停、每个单元按源码加依赖 digest 缓存，Json 只改注释
  只重编一个文件。DCE 和拆分器不再逐行分配和正则，前端按它读的
  一切整程序缓存，拆分器按 .sa digest 截断。读数在
  docs/COMPILE-PERF.md，包括模块级并行到底卡在哪：标识符 stamp
  是进程全局的，代码生成的全局槽位和函数名走共享计数器，单元级
  命名和链接期槽位分配是它自己的那一节，不拿缓存假装重编号不存在。
- 读数（共享 cell，墙钟悲观、CPU 为准）：冷编 CPU 约 279s，前端加
  .cmi 从约 125s CPU 降到约 91s；无改动热重编 1.9s 墙钟，Json 只改
  注释 97s 墙钟 / 67s CPU，main.ml 改一行 130s / 76s，后端 326/327
  对象命中缓存。冷编的 bulk 现在是后端，约 189s CPU / 327 块，
  那份和每块的 prelude 是 bear 的 object-mode 线。
- 门禁：全量 211 过 1 败（29m18s），败的还是 threads 的
  02_mutex_counter 超时，和 0.1.15 同一形状；单独重跑 threads
  26 过 1 known-fail 0 败，是负载抖动。compile-perf 新语料 19 过，
  snapshot 对没动，Unix 30 过，IO 115 过，signals 12 过，
  sweep 1344/1344，printf matrix 6,135,506 字节逐字节一致。

## 0.1.15 — 后端 pin 抬到 cab27bb：pty 子进程 cwd

- bear 的 cab27bb 进来了，一抬四件，分开归因。pty_spawn_cwd
  （3ead3ad）是功能件：前端接上新符号（空 cwd 传长度 0、返回 i32），
  子进程自己 chdir，坏 cwd 在子进程里退 127，父进程绕 spawn 改
  cwd 的窗口退役了——以前那扇窗里别的线程能看见进程搬了家。
  pty 验收新增两条：spawn 成功和坏 cwd 之后父进程 cwd 都没动。
- render coalescing（73d54cb）和 alloc 快径（dc64543）复测了，
  对 ococ 无可测收益，如实记：渲染合并在后端 sa-tui，ococ 走
  notty 自有渲染不经过它；alloc 快径在后端堆，前端 ocaml_alloc
  不走它。TUI keys30 CPU/键 109 对 115ms、fps15 85 帧/9.95 CPU s
  对 88 帧/10.07 CPU s、catalog 解码 settled CPU 两轮第二轮持平
  34.3s、alloc 微基准中位差在 ±3% 噪声内（fc5 对 cab，证据
  komodo-evidence/tui-perf/pin-3ea/）。chan select/yield
  （cab27bb）是后端语义卫生，不记 TUI 修复，读数同样无可测变化。
- 这一抬顺带带进 itimer 真出口（ba8dd15）：signals 的垫片按它
  自己的设计退役，smoke 改测真出口且和原版逐字节一致；前端
  itimer 能力位仍关着，等单独接线验证，不借 pin 偷开。
- 读数：全量门禁 210 过 1 败（45m49s，负载高），败的是 threads
  的 02_mutex_counter 超时；单独重跑 threads 27 过 0 known-fail
  0 败，mutex 一例正常，是负载抖动不是这一节的回归，如实记两边。
  Unix 30 过 0 known-fail，IO 115 过只剩 1 条故意的，signals
  12 过（含 pty cwd 和真 itimer），sweep 1344/1344，printf
  matrix 6,135,506 字节逐字节一致。ococ 0.1.24 (ff080bf) 在
  cab 后端重编成功并完成上面的帧/解码复测。

## 0.1.14 — 后端 pin 抬到 fc548aa：真管道、SIGPIPE、exit_group

- bear 的 fc548aa 进来了，连带它下面的描述符批（704fd2c、68abf13）。
  Unix.pipe 换真 pipe2，双向 socketpair 那个 known-fail 没了——往读端
  写现在答 EBADF，和原版一样。dup2、fcntl、umask、mkfifo、access、
  fchmod 都是真系统调用；stat 一次内核调用，fstat 认得管道、套接字
  和已删文件，不再绕 /proc 报名字。close-on-exec 现在也写内核的
  FD_CLOEXEC，注册表留着，因为 spawn 路线还要按号码关。
- 后端启动不再忽略 SIGPIPE，前端也删了 exec 前的手动重置。探针先量
  过原版：原版不忽略 SIGPIPE，写死管道就被 13 号杀，处理函数跨 exec
  回默认，忽略（不管自己设的还是继承的）都穿过去——这正是内核自己
  的规矩，前端插手反而会弄坏继承忽略那一例。IO 的 fifo broken-pipe
  known-fail 跟着清了。
- 每个进程出口都是 exit_group 了，所以 worker 调 exit 终于结束整个
  进程并带上退出码，at_exit 照跑。旧的 worker 路线（先交运行时锁再
  退线程）删掉了：交锁会让幸存者在 at_exit 和退出之间跑起来，原版
  不许。threads 的 21 现在真跑五个退出变体对原版，以前它无参跑，
  其实没证明过 worker exit。
- 内核信号 mask 上了真出口（sa_sigprocmask、sa_sigpending），signals
  垫片只剩 itimer 两条。快照因运行时增删整体更新，漂移都来自这一节。
- 读数：全量门禁 211 过 0 败（26m10s）。Unix 30 过 0 known-fail，
  IO 115 过只剩 1 条故意的（runtime_parameters 报 native 值），
  threads 26 过 1 known-fail（深递归机器栈帧，留性能阶段），
  signals 12 过，sweep 1344/1344。ococ 在新后端上默认限制重编
  5m44s、零 fn-size 警告，带缓存目录 serve 3.8 秒起来、根路径 200
  回 10,152 字节前端；全新目录首跑 180 秒没起来，但 0.1.13 的旧
  二进制在同样负载下一样没起来，是首跑 catalog 解码的性能问题，
  不是这一节的回归。lion 的 API 路由清单还没到，API 冒烟没跑。

## 0.1.13 — 初始化块切进子模块内部，ococ 默认限制直接编

- 0.1.12 欠的第三件补上了。拆分器不再只在单元自己的结构项之间
  切：它用一个帧栈下钻进子模块（带签名约束的也算）、include 的
  结构和 open 的结构，项的执行顺序和 gen_structure 一条不差，
  约束、模块注册、include 的签名绑定都延后到那一帧跑完时做。
  Flatten 模式下完成的值全在全局槽里，跨块要走的只有剩余项还
  提到的环境寄存器，carry 块照旧只带这些；栈上哪张模块表要是
  持有寄存器而不是槽，编译器响亮拒绝，不会发一个不存在的寄存
  器名。递归模块组、巨型递归绑定组这类单项还是切不开，诊断里
  点名。
- ococ（同一棵 b1a9653 源码）默认 2000 限制全量编过并链接，
  没用 OCAML_SA_FN_LIMIT，后端零 fn-size 警告。23,470 个函数里
  最大 1,916 行；Pty 的初始化从一个 2,861 条指令的块变成 6 块、
  最大 713 行，Machine_link 从 2,083 变成 10 块、最大 705 行。
  serve 冒烟照旧：127.0.0.1 起来，根路径 200 回真实前端 HTML。
  API 路由还没跑，等 lion 的清单。
- 全量门禁 211 过 0 败。scale 新增巨型约束子模块（副作用顺序、
  跨块寄存器、异常、嵌套子模块、include/open 结构）和子模块中途
  抛异常两例，对原版逐字相同。顺手修了 0.1.12 留下的一条过期负
  例：Gc.get 已经不拒绝，负例改到仍拒绝的 get_minor_free，
  get/set 补了 sweep 往返差分（1344/1344）。

## 0.1.12 — ococ 第一次全量：编过了，服务器起来了

- lion 的 ococ（b1a9653，256 个库模块加 main）全量编过并链接，
  3 分半，产物 61.6MB。--help、--version、子命令帮助、bash 补全
  都对；serve 在 127.0.0.1:14096 起来，根路径 200 回真实前端
  HTML，sqlite 数据库建了。pty 的 C external 本来就映射在原语表
  里，没桩；decode_dl 在 sqrequest 里不在主二进制，这轮没碰到。
- 全量揪出三件，前两件当场修了：Gc.get/set 不再拒绝（控制记录
  如实存和报，没有的堆形状答零）；create_process 换 fork 加真
  execve，7.9KB staging 预算退役——ococ 的服务器环境 8,243 字节
  正好撞死它。第三件还欠着：巨型子模块是一个结构项，拆分器切不
  开，Machine_link 和 Pty 两个初始化块 2,083 和 2,861 条指令，
  这轮用 OCAML_SA_FN_LIMIT 量出来的，默认仍是 2000。
- 读数：Unix 25 过 1 known-fail，DCE 14 例对原版。carry 块改整块
  定根、字段不再逐个镜像，DCE 认得那条定根拷贝。

## 0.1.11 — Threads

- 一把运行时锁、每线程一份影子栈、计数器抢占，Mutex、
  Condition、Event、Semaphore、Atomic 都是普通 OCaml 队列。
  阻塞调用放锁，通道整操作持锁，收集器走线程表扫根。信号由
  持锁线程投递，和原版只在主线程投递的差别记偏差。
- 合并揪出真撞车：调度器和信号表共用了收集器状态的两个词，
  owner 被读成 watched mask。信号词挪走后线程语料 22 例只剩
  一例 known-fail——十万层非尾递归撞 8MiB 机器栈，一万层没事，
  记帧大小读数。套接字例约 25 跑一次 connect EBADF，没圈住，
  门禁里重试一次且响亮打印。
- 读数：线程 26 过 1 known-fail，含 ococ 形状、socket server、
  3000 次 churn 和 128 个 parked。门禁 209 过、2 红（根门禁豁免
  线程入口、分离链接认 ffi_wrapper），修后单独都绿，CI 复验。
  worker 调 exit 丢退出码等 bear 的 exit_group。

## 0.1.10 — 信号、精确 termios、pty 主端

- 信号投递跑 bear 的真出口：分配后查 pending、阻塞调用两边
  poll，处理函数抛异常赢 EINTR。Sys.signal、catch_break、pause、
  sigsuspend、alarm 都和原版逐字节对过。内核 mask 和 itimer 还
  没出口，继续响亮拒绝，垫片测试保证前端形状不烂。
- termios 换成真 ioctl，记录和内核结构双读回；notty 的 tcattr
  从钉偏差升级成差分对拍，Term.create 现在能通。
- pty 主端是真 fd：控制终端、winsize、resize、echo、按 pid 杀。
- 合并修了两处：信号 poll 撑大函数、拆分预算收紧；不存在的
  出口连声明都不发，免得分离链接撞上 exit-99 桩。
- 读数：信号 12 项全过。门禁 208 过、2 红（sweep 和 seplink，
  就是上面两处），修后单独重跑都绿，CI 全量复验。

## 0.1.9 — fork 家族、lockf、新后端 pin

- fork 是真的：孩子继续跑本程序的代码，after_fork 忘掉父进程
  的 spawn 句柄和 alarm 期限，缓冲字节照原版复制。waitpid 和
  kill 换成原始系统调用，组杀够得着 setsid 子进程的孙子，
  WUNTRACED 只报一次。exec 迁到真 execve，20KB 环境没问题。
  alarm 和信号 ignore/default 都是内核真处置，handler 等下一节。
- lockf 补上，ococ 的 OAuth 刷新靠它；双进程用例盖 F_TEST、
  F_TLOCK 冲突和阻塞等待。
- 后端 pin 抬到 bear 904f7d3（peephole 修好的头，string_of_int
  全段复测过）。新后端启动时忽略 SIGPIPE，写死 fifo 从死信号
  变成 EPIPE，记 known-fail 等 bear 撤启动忽略。
- 读数：Unix 25 过 1 known-fail，含 sqlite_store 原样 spawn 和
  cli_wire 双 fork。门禁 207 过、2 红都是这一节的账（SIGPIPE
  known-fail 和偏差用例的消息串），修后单独重跑绿，CI 全量复验。

## 0.1.8 — Printexc、Fun、notty

- 官方 printexc.ml 未改一字，Atomic 和 Fun 跟着进来。to_string、
  打印器注册表、异常槽和未捕获处理器都是 Obj 上的普通 OCaml，
  没重写。提不提 Printexc 决定未捕获异常走哪条打印路径，探过
  原版两种都对。回溯没记录就说没记录：空回溯、backtrace_status
  恒 false，偏差钉在测试里。
- notty 0.2.3 和 uutf 1.0.4 未改一字 vendored 在 libraries/，
  compile.sh 用原版 ocamlc 出它们的 .cmi。纯核心 4,759 字节和
  原版相同，winsize 和 raw 输入在真 pty 上验过。Term.create 要
  SIGWINCH 处理器，信号节落地前响亮拒绝。
- 合并抓到两个旧 bug：异常标识计数器从 2 起会和内置撞号，现从
  6 起；Unix 被 Scanf 的前缀规则误加 Stdlib.，现顶层。Unix 顺
  手照原版注册 Unix_error 打印器，未捕获的 Unix_error 印
  Unix.ENOENT 而不是构造子编号，u32 锁住。
- 读数：门禁 208 passed、1 failed，失败是我新加的 u32 在修复
  前的读数；修复后单独重跑和原版逐字相同，CI 在旁边全量复验。
  sweep 1342/1342、覆盖 1340/1363，printexc-notty 6 项全过。

## 0.1.7 — 分单元汇编链接

- ./compile.sh --separate 把后端和汇编拆成每单元一个对象。刀
  切在 DCE 之后、后端之前，前端一行没改：全局槽、异常标识和
  DCE 根集全在整程序那一侧定死，对象边界在语义上不存在。大
  单元按预算再切，内容哈希缓存接得住上游没动的重编。
- 后端没有对象模式，所以拆分器让运行时对象留全套前奏、其余
  对象只留函数和只读常量，每条假设都是构建时守卫：堆只在一个
  对象里有专门的结构检查，桩、本地标签、文本边界校验都会停
  构建报名字。对象模式的需求已经发给 bear（docs/SEPLINK.md）。
- 读数：87 模块探针同一份 922,646 行 .sa，后端 CPU 194.2 秒
  降到 20.6 秒（平方项被切掉，不是并行），as 峰值 1,323 MiB
  降到 79.8 MiB。门禁 199 passed、0 failed；seplink 26 项含
  跨单元槽和异常、函子、细预算切进单元内部、--no-dce、分段
  初始化跨对象、段内未捕获异常、缓存和守卫本身。小程序不划
  算，所以默认还是单文件。

## 0.1.6 — 规模：大表、常量折叠、main 分段

- 扁平数组字面量分块填充。光 outline 救不了它：整个字面量搬进
  助手，助手自己又超线（288 条的 Unicode 表 2,019 行，612 对
  4,897 行）。现在先分配零块，分块闭包右到左填，求值顺序和
  异常位置照原版；块的注册器在填充结果里串起来，死表照样被
  DCE 整张收走。宽环表的占位复制改走运行时循环。
- 全字面量的字符串折叠成一个 const：String.concat 过字面量
  列表、(^)、String.cat，随意嵌套。ococ 的 catalog 快照一个
  模块曾占 285k 行 SA 和 7.7k 个函数，折完是一行 const。结果
  每次求值还是新分配，带变量的形状不折、照常生成。
- 初始化调用太多时 main 把它们交给 segment 函数，carry 穿过
  落在单元中间的边界，异常顺着 flag 回到 main 报。87 模块探针
  的 main 曾到 1,532 行且没门禁，现在 main 自己也过 2000 线
  门禁，越线响亮拒绝。
- 按路径处理的标准库模块（Int32、Float、Sys 一家）有了别名：
  let module I = Int32 in I.add 在编译期归一路径，结构层别名
  让别的单元能写 A.I.add，别名异常的模式也走同一条路。打包成
  一等模块还是按名字拒绝。Float.rem 顺手补上。
- 读数：门禁 198 passed、0 failed（14m32），84_marshal 这回在
  门禁内过了。test/scale.py 盖大表、折叠快照、别名、一个单元
  700 个初始化块和 130 个单元，全部和原版相同；语料 98 锁带
  标签的 StringLabels.concat、NUL 和高字节过折叠、别名的别名、
  遮蔽的 (^) 不折叠、宽环数组。探针的 87 模块子集 922,646 行、
  13,291 个函数降到 627,854 行、5,078 个，main 200 行。
- 增量推送工具收进 scripts/push_inc.py，不再住 /tmp。

## 0.1.5 — Scanf

- 官方 scanf.ml 未改一字编进来，Scanning 子模块一起。前端没为
  它加东西，格式树到手就是普通构造器树；底下只有三个定宽整数
  解析原语是我们的，照原版 C 运行时的范围规则，所以 %Lx 读满
  64 位、%Ld 停在有符号边。Int32/Int64/Nativeint 的 of_string
  一家接到同一份解析器。
- vendored 单元的异常显示名补上 Stdlib. 前缀（Camlinternal 那
  几个在顶层，不带），未捕获的 Scan_failure 和 Queue.Empty 现在
  和原版逐字相同。
- 读数：scanf 矩阵 283,614 字节和原版相同，sweep 1307/1307、
  覆盖 1305/1319，IO 115 过。门禁 195 passed、1 failed，失败是
  84_marshal 在整机争抢下超时，单独重跑逐字节相同，如实记。

## 0.1.4 — 环值、绑定运算符

- let rec 的环值真能编了：环列表、记录和数组的双向引用、环元组、
  变体和多态变体、ref 环、闭包和 lazy 混在环里、模块和函子里的环。
  做法和原版 dummy 更新同形（占位块加整块复制，右手边走普通 gen），
  组内求值顺序和复制身份都探过原版并锁进语料。宽度算不出来的
  提组绑定（立即数、一等模块、带洞的部分应用、共享空数组）按名字
  响亮拒绝；真正非法的 let rec 保留官方 Rec_check 诊断。
- 绑定运算符补上，规模探针发现它根本没实现（ococ 的 let* 有 739
  处）。求值顺序照原版 lambda：绑定表达式左到右、and 运算符随到
  随合并，不是普通应用的参数顺序。本地 Result.bind 别名、模块
  运算符、模式绑定、短路都盖了，语料 94。
- 门禁 186 passed、0 failed。快照两份逐字节没变。比较永不终止的环
  时死法和原版不同（原版 Out_of_memory），如实记着没动。

## 0.1.3 — 死代码消除、数组访问直发

- 死代码消除默认开，在生成的 SA 上做可达性加三种可证明死的
  存储（没人 load 的全局槽位、新分配块的字段、下一块不读的
  carry 字段）。调用、控制流、异常标识、手写运行时都是根，
  初始化副作用保住；守卫发现运行时助手摸进全局区就把槽位
  消除关掉并在 stderr 点名。hello 93,629 -> 5,342 行，
  --no-dce 看全貌，--dce-stats 看读数，--dce-only 对已有
  .sa 跑。快照变两份：--no-dce 的保抓漂移，用户真拿到的
  那份小到能读 diff。
- 规模三处平方级修掉：init carry 只带剩余结构项还提到的
  寄存器、字符串 const 哈希去重、代码定义真队列。3000 函数
  链没人调用 160,607 -> 5,037 行；8000 字面量纯列表
  336,512 -> 4,639 行。活数据一个字面量一个助手那笔账还在，
  记在 RESULT。
- 数组/字符串/Bytes 访问直发原语：vendored 定义本身就是一条
  external 的 27 个名字，精确元数应用时绕过闭包直降原语，
  len/range/get/set word 的运行时助手指令内联到发射点，
  float 数组装箱语义不变。微基准 array_read 109.7x -> 13.6x、
  mulmod 内层 197.2x -> 19.4x（对原版 4.14.1，校验和相等）。
  部分应用、遮蔽、求值顺序、越界消息由语料 88 锁住。
- 修 CI 在 0.1.2 推送上抓到的 select 坏 fd：本地 fd 99 开着
  让错误实现蒙混过关，CI 上是关的。坏 fd 现在 EBADF、
  越界 EINVAL，和原版一致，测试改用自己关掉的描述符。

## 0.1.2 — Unix

- Unix 单元进来，覆盖 ococ 主代码用到的每个小写 Unix 名字。
  stdlib/unix.ml 是我们自己写的（官方单元两百个 caml_unix_*
  external 会在声明处拒绝），签名仍是原版 4.14.1 unix.cmi，
  类型和诊断都是官方的。只在程序提到 Unix/UnixLabels 时编入。
- 真的：文件/描述符全表面和真 errno、stat 纳秒、spawn 进程面
  加子进程表、真环境和 close-on-exec、TCP/Unix 套接字、select、
  DNS、本地时间（TZif 解析，DST 两边和原版逐字段一致）。
  长命 sqlite3 子进程端到端跑通，示例 unix_sqlite.ml。
- 响亮拒绝不假装：fork、exec 家族、setsid、信号 handler、alarm、
  lockf、mkfifo、umask 等调用时 Failure 点名缺的出口；
  map_file、信号掩码、pause、itimers、setuid 一家、recvfrom/
  sendto 等二十个值编译期拒绝并指向 docs/UNIX-BEAR.md。
- 已知偏差写实：管道是 socketpair 仍双向（语料 known-fail 一例）、
  套接字错误名按上下文猜、SIGPIPE 还杀进程、termios 只有
  cooked/raw 两态。给 bear 的出口单按 SIGPIPE、fork/exec、
  spawn、原始套接字排序，见 docs/UNIX-BEAR.md。
- 门禁加 test/run_unix.py 二十例差分（19 过、1 known-fail），
  语料加 87_unix，示例加 unix_sqlite/unix_server。

## 0.1.1 — Marshal、Weak、终结器、CI

- Marshal 和原版 4.14.1 双向互通：两边写出的流逐字节相同，
  环和物理共享都对。闭包只能在同一个 ocaml-sa 程序里往返，
  原版会以 unknown code module 响亮拒绝我们的闭包字节，
  这是如实记下的边界，不是假装。
- Weak、Ephemeron、Gc.finalise / finalise_last / finalise_release
  和 alarms 接进标记器。没关的输入 channel 漏 fd 那笔账还了。
- 官方 weak.ml、ephemeron.ml、marshal.ml、obj.ml 未改一字
  vendored；示例加了 marshal.ml 和 weak_cache.ml。
- GitHub Actions CI 上线：干净 runner 装 OCaml 4.14.1、构建钉住
  提交的 bear 后端、跑全量门禁。后端钉住是有意的，升级是
  一次带着复测读数的提交。
- 编译器有了 --version，仓库根有 VERSION。

已知边界：Marshal 运行时还编在每个程序里，快照因此涨了，
死代码消除单独一节处理；未知 custom 块读不了，响亮拒绝。

## 0.1.0 — 第一版基线（GC 节）

语言核心到 GC 的完整链路：官方 Typedtree 前端，4.14.1 统一
值表示，闭包、真异常、标签参数、lazy、多态变体、模块和多文件
工程、函子；标准库以 vendored 官方源码加原语表为主，Printf/
Format/Arg、IO/Sys、Map/Set/Hashtbl 都在，sweep 逐值对拍；
不移动 mark-sweep GC 加影子栈，长跑不再有 arena 上限。
164 项门禁全过。还没的：对象、环值、Scanf、Unix、死代码消除。
