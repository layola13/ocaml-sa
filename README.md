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

整数算术和位运算（含 63 位溢出语义）、比较、真短路的 && 和 ||、let 和
遮蔽、顶层函数、递归与互递归、自尾调用常数栈、if 表达式、顺序执行、
print_int、字面量的 print_string/print_endline、print_newline。
子集外的一切响亮报错并指出位置，不静默兜底。
