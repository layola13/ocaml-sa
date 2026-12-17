(* Printf：格式串在类型检查时就成了构造器树，参数类型对不上
   是编译错误，不是运行时惊喜。官方的 CamlinternalFormat 原样
   编进来，底下只有几个 C 形状的转换原语是我们的，浮点数字
   来自精确十进制展开，所以和原版逐位一致。 *)

let () =
  (* 宽度、填充、对齐：表格不用自己数空格。 *)
  Printf.printf "%-10s %6s %8s\n" "name" "count" "share";
  List.iter
    (fun (name, n, total) ->
      Printf.printf "%-10s %6d %7.1f%%\n" name n
        (100. *. float_of_int n /. float_of_int total))
    [ ("apples", 1234, 5000); ("pears", 987, 5000); ("plums", 42, 5000) ];

  (* 整数的各种读法，# 给前缀，0 补零，+ 和空格管符号。 *)
  Printf.printf "255 = %#x = %#o = %08d, -1 as unsigned is %u\n" 255 255 255
    (-1);
  Printf.printf "signed: %+d %+d, grouped: %#d\n" 42 (-42) 1234567;
  Printf.printf "int32 %ld, int64 %Ld, nativeint %nd\n" (-1l) Int64.max_int
    (-1n);

  (* %S 和 %C 打印的是能再读回去的转义形式。 *)
  Printf.printf "escaped: %S %C %B\n" "tab\there\n" '\n' true;

  (* %a 把自己的打印函数嵌进去，%t 嵌一个 thunk。 *)
  let pp_pair () (a, b) = Printf.sprintf "(%d, %s)" a b in
  print_endline
    (Printf.sprintf "pair %a, and %t" pp_pair (3, "x") (fun () -> "a thunk"));

  (* 格式串是值：能存、能传、能用 ^^ 拼。 *)
  let row = "%-6s" ^^ " %4d" in
  print_endline (Printf.sprintf row "total" 2263);
  print_endline ("its spelling: " ^ string_of_format row);
  let greet = Printf.sprintf "hello, %s" in
  print_endline (greet "OCaml" ^ " / " ^ greet "SA");

  (* sprintf 之外还有 channel 和 Buffer 的脸，ifprintf 则只求值
     参数、什么都不打印，调试输出关掉时它最省事。 *)
  let b = Buffer.create 32 in
  Printf.bprintf b "buffered %d" 1;
  Printf.bprintf b " and %s" "more";
  print_endline (Buffer.contents b);
  Printf.fprintf stdout "to stdout, precision %.2f, star width [%*d]\n"
    3.14159 6 42
