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
已支持：整数算术和位运算（含 63 位溢出语义）、按类型选路的比较
（int/bool/char/unit）、真短路的 && 和 ||、let 和遮蔽、顶层函数、
递归与互递归、自尾调用常数栈、if、标量 match（或模式、字符范围、
as、守卫、function 多案例）、while、for、本地标量 ref、assert、
类型缩写和 open、多态标量函数、print_int/print_char、字面量打印。
子集外的一切响亮报错并指出位置，不静默兜底。
