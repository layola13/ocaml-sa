(* 递归变体加解释器：OCaml 最招牌的形状，十几行一门小语言。

   核心就是三件事。expr 是递归变体，Add 的两个孩子还是 expr，
   所以任意深的表达式都装得下；eval 用 function 直接对参数
   模式匹配，每个构造器一行，漏了分支编译器会说；环境是关联
   列表，List.assoc 按名字查值。后面 Mul、Let 和打印是顺手扩的，
   骨架没变。 *)

type expr =
  | Const of int
  | Add of expr * expr
  | Mul of expr * expr
  | Var of string
  | Let of string * expr * expr

let rec eval env = function
  | Const n -> n
  | Add (a, b) -> eval env a + eval env b
  | Mul (a, b) -> eval env a * eval env b
  | Var x -> List.assoc x env
  | Let (x, value, body) ->
      (* 新绑定压在关联列表最前面，assoc 先撞见它，
         遮蔽就是这么自然发生的，不用额外机制。 *)
      eval ((x, eval env value) :: env) body

let rec show = function
  | Const n -> string_of_int n
  | Var x -> x
  | Add (a, b) -> Printf.sprintf "(%s + %s)" (show a) (show b)
  | Mul (a, b) -> Printf.sprintf "(%s * %s)" (show a) (show b)
  | Let (x, value, body) ->
      Printf.sprintf "(let %s = %s in %s)" x (show value) (show body)

let () =
  let env = [ ("x", 10); ("y", 32) ] in
  let run e =
    Printf.printf "%s = %d\n" (show e) (eval env e)
  in
  run (Add (Var "x", Var "y"));                       (* 42 *)
  run (Mul (Add (Var "x", Const 2), Const 3));
  run (Let ("x", Const 1, Add (Var "x", Var "y")));  (* 里面的 x 遮蔽外面的 *)
  run (Let ("a", Mul (Var "x", Var "x"), Add (Var "a", Var "y")));

  (* 查不到的变量是真 Not_found，解释器该怎么报错由你决定。 *)
  print_endline
    (try string_of_int (eval env (Var "z"))
     with Not_found -> "z is not in the environment")
