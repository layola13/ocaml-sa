# ocaml-sa

一个新的 OCaml 编译器：把 OCaml 代码编译成 SA，再由 ocaml-sci 后端出
x86-64 ASM。取向类似 OxCaml，不背叛 OCaml 语义地追求性能和可控的低层
表达；区别是中间层和后端全是自己的，整条链路能审计、能差分验证。
定位和路线图见 docs/DESIGN.md，SA 语法笔记见 docs/SA-NOTES.md，
当前读数见 docs/RESULT.md。

## 用法

    dune build
    ./compile.sh prog.ml -o prog   # OCaml -> SA -> ASM -> 可执行文件
    ./test/run_tests.sh             # 和原版 ocaml 差分对拍

后端默认找 ../ocaml-sci-bear 的 main.exe，可用 OCAML_SCI 环境变量指别处。

## 现在支持什么

蓝图锁定 OCaml 4.14.1 到 SA，官方 4.14.1 是裁判，现在是朝全量推进的
子集。前端走官方完整类型检查（Typedtree），类型错误保留官方诊断。
已支持：整数算术和位运算（含 63 位溢出语义）、4.14.1 统一值表示下的
元组、记录、变体、列表、option、result 和它们的模式匹配、动态字符串
和 bytes、结构比较与物理相等、闭包和高阶函数（捕获、部分应用、
超应用、本地和顶层互递归、闭包进堆结构、函数闭上顶层值）、真短路的
&& 和 ||、while、for、ref、assert、类型缩写和 open。尾调用常数栈，
互递归和未知闭包的百万级循环也不吃 arena。子集外的一切响亮报错并
指出位置，不静默兜底；和原版的已知偏差用测试锁着，不冒充一致。
