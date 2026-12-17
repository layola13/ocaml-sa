let p n = print_int n; print_newline ()
let f a b c d = a * 1000 + b * 100 + c * 10 + d
let g a = if a > 0 then (fun b -> a + b) else (fun b -> a - b)
let h a = fun b c -> a + b + c
let k f x = f x 3 4
let trace s x = print_endline s; x
let () =
  (* every split of four arguments, and reuse of a partial closure *)
  p (f 1 2 3 4); p ((f 1) 2 3 4); p ((f 1 2) 3 4);
  p (((f 1) 2) 3 4); p ((f 1 2 3) 4);
  let q = f 1 2 in p (q 3 4); p (q 9 9); p (q 3 4);
  let r = q 3 in p (r 4); p (r 8);
  (* over-application: the exact part returns a function *)
  p (g 1 2); p (g (-1) 2); p ((g 5) 5); p (h 1 2 3);
  p (k (fun a b c -> a + b + c) 1);
  p (k (fun a -> fun b c -> a * b + c) 2);
  p (k (fun a -> if a > 0 then (fun b c -> a + b * c) else (fun _ _ -> 0)) 1);
  (* a deep exact part with arguments still left over *)
  let rec count n = if n = 0 then (fun x -> x + 7) else count (n - 1) in
  p (count 100000 35);
  (* curry chains, one argument at a time *)
  let add3 a b c = a + b + c in
  p (add3 1 2 3); p (((add3 1) 2) 3);
  (* evaluation order: arguments right to left, function last *)
  let fn a b = a + b in
  p ((trace "fn" fn) (trace "a" 1) (trace "b" 2));
  p (fn (trace "a2" 10) (trace "b2" 20));
  (* over-application through a ref and through fst *)
  let slot = ref (fun a b -> a * b) in
  p (!slot 6 7);
  p (fst ((fun a b -> a + b), 0) 20 22)
