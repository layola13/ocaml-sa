(* 变体、多态变体和模式匹配：一个能算的小表达式语言。
   代数数据类型是 OCaml 的中心，match 漏了分支编译器会提醒；
   守卫、or 模式、as 绑定都在 simplify 里出现。 *)

type expr =
  | Num of int
  | Var of string
  | Add of expr * expr
  | Mul of expr * expr
  | Neg of expr

let rec eval env = function
  | Num n -> n
  | Var x -> List.assoc x env
  | Add (a, b) -> eval env a + eval env b
  | Mul (a, b) -> eval env a * eval env b
  | Neg a -> -eval env a

(* 顺手的化简：x + 0、x * 1、x * 0、双重否定，常量直接折叠。 *)
let rec simplify = function
  | Add (e, Num 0) | Add (Num 0, e) -> simplify e
  | Mul (e, Num 1) | Mul (Num 1, e) -> simplify e
  | Mul (_, Num 0) | Mul (Num 0, _) -> Num 0
  | Neg (Neg e) -> simplify e
  | Add (Num a, Num b) -> Num (a + b)
  | Mul (Num a, Num b) -> Num (a * b)
  | Add (a, b) -> Add (simplify a, simplify b)
  | Mul (a, b) -> Mul (simplify a, simplify b)
  | Neg e -> Neg (simplify e)
  | (Num _ | Var _) as e -> e

let rec show = function
  | Num n -> string_of_int n
  | Var x -> x
  | Add (a, b) -> "(" ^ show a ^ " + " ^ show b ^ ")"
  | Mul (a, b) -> "(" ^ show a ^ " * " ^ show b ^ ")"
  | Neg a -> "(-" ^ show a ^ ")"

(* 多态变体不用先声明类型，标签自己就是名字。 *)
let describe = function
  | `Ok n -> "ok " ^ string_of_int n
  | `Missing name -> "no variable called " ^ name
  | `Empty -> "nothing there"

let lookup env x =
  match List.assoc_opt x env with Some n -> `Ok n | None -> `Missing x

let () =
  let env = [ ("x", 3); ("y", 4) ] in
  let e = Add (Mul (Var "x", Num 1), Add (Neg (Neg (Var "y")), Num 0)) in
  print_endline ("before: " ^ show e);
  print_endline ("after:  " ^ show (simplify e));
  print_endline ("value:  " ^ string_of_int (eval env e));
  let big = Mul (Add (Var "x", Num 2), Add (Var "y", Num 1)) in
  print_endline (show big ^ " = " ^ string_of_int (eval env big));
  print_endline (describe (lookup env "x"));
  print_endline (describe (lookup env "z"));
  print_endline (describe `Empty)
