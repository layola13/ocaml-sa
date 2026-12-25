(* The backward copy rename: join registers defined in both arms,
   each arm's single-definition temp renamed to the join. Value
   joins (blocks), immediate/block joins, raw joins from integer
   arithmetic, a handler reading the joined value, nested joins,
   and a deep recursion whose frames hold joined roots through
   collection. *)
let churn n =
  let acc = ref [] in
  for i = 1 to n do acc := (i, string_of_int i) :: !acc done;
  List.length !acc

let pick flag =
  let v = if flag then string_of_int (churn 50) else "small" in
  String.length v

let pick2 flag =
  let v = if flag then 42 else churn 200 in
  v + 1

let raw flag x =
  let v = if flag then x * 3 + 1 else x - 7 in
  v * 2

let nested a b =
  let v =
    if a then (if b then string_of_int (churn 30) else "inner")
    else string_of_int (churn 10)
  in
  String.length v

(* A three-arm join: the same destination claimed arm by arm. *)
let pick3 k =
  let v =
    match k with
    | 0 -> string_of_int (churn 40)
    | 1 -> "one"
    | _ -> string_of_int (churn 5 + 100)
  in
  String.length v + churn 20

let rec deep n =
  if n = 0 then churn 300
  else
    let rest = deep (n - 1) in
    let mine = if n mod 2 = 0 then string_of_int n else "odd" in
    rest + String.length mine

let () =
  Printf.printf "%d %d %d %d %d %d\n" (pick true) (pick false)
    (pick2 true) (pick2 false) (raw true 10) (raw false 10);
  Printf.printf "%d %d %d %d\n" (nested true true) (nested true false)
    (nested false true) (deep 1500);
  let handler =
    try
      let v = if churn 20 > 0 then string_of_int (churn 40) else "no" in
      raise (Failure v)
    with Failure m -> String.length m
  in
  Printf.printf "%d\n" handler;
  Printf.printf "%d %d %d\n" (pick3 0) (pick3 1) (pick3 2);
  let total = ref 0 in
  for i = 1 to 200 do
    let v = if i mod 3 = 0 then string_of_int (churn 10) else "x" in
    total := !total + String.length v
  done;
  Printf.printf "%d\n" !total
