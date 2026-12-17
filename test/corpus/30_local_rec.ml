let p n = print_int n; print_newline ()
let top = 5
let rec with_x n = if n = 0 then x else with_x (n - 1) and x = 42
let a = 1 and b = 2
let () =
  p (with_x 3); p (a + b);
  (* local mutual recursion capturing a local *)
  let base = 1000 in
  let rec ev n = if n = 0 then base + 1 else od (n - 1)
  and od n = if n = 0 then base + 2 else ev (n - 1) in
  p (ev 100000); p (od 100000);
  (* a let/and group sees the outer scope, not its siblings *)
  let v = 10 in
  let v = 20 and w = v + 1 in
  p v; p w;
  (* local let rec with pattern parameters and a guard *)
  let rec sum acc = function
    | [] -> acc
    | x :: t when x > 0 -> sum (acc + x) t
    | _ :: t -> sum acc t in
  p (sum 0 [1; -2; 3; -4; 5]);
  let rec fst_pair (a, b) n = if n = 0 then a + b else fst_pair (a + 1, b) (n - 1) in
  p (fst_pair (0, 7) 100000);
  (* escaping local recursion *)
  let mk () =
    let rec go n acc = if n = 0 then acc else go (n - 1) (acc + n) in
    fun n -> go n 0 in
  p ((mk ()) 100);
  (* function as match scrutinee result, and immediate application *)
  p ((fun x -> x * 2) 21);
  p ((if top > 0 then (fun x -> x + 1) else (fun x -> x - 1)) 41)
