(* The add-x-0 copy propagation: named bindings of computed temps,
   immediate bindings live across allocation, chains, a join whose
   one arm is a constant and whose other arm is a block (that copy
   must stay), handlers reading renamed registers, and a deep
   recursion whose frames hold renamed roots through collection. *)
let churn n =
  let acc = ref [] in
  for i = 1 to n do acc := (i, string_of_int i) :: !acc done;
  List.length !acc

let pick flag =
  let v = if flag then 42 else churn 200 in
  v + 1

let rec deep n =
  if n = 0 then churn 500
  else
    let rest = deep (n - 1) in
    let mine = string_of_int n in
    rest + String.length mine

let () =
  let a = churn 300 in
  let b = a in
  let c = b in
  let imm = 12345 in
  let s = string_of_int (a + c) in
  let t = s in
  ignore (churn 1000);
  Printf.printf "%d %d %d %s %d %d\n" a c imm t (pick true) (pick false);
  Printf.printf "%d\n" (deep 2000);
  let handler =
    try
      let x = churn 100 in
      if x > 0 then raise (Failure (string_of_int x)) else x
    with Failure m -> String.length m
  in
  Printf.printf "%d\n" handler;
  let total = ref 0 in
  for i = 1 to 200 do
    let v = churn 20 in
    let w = v + i in
    total := !total + w
  done;
  Printf.printf "%d\n" !total
