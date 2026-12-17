(* Escaping closures, partial and over-application. The leftover
   arguments of an over-application live in a heap block across the
   first call, which allocates hard here on purpose. *)
let churn n = let a = ref 0 in
  for i = 1 to n do a := !a + String.length (string_of_int (i * 7)) done; !a
let make k = let captured = List.init 20 (fun i -> k + i) in
  fun x y -> List.fold_left ( + ) (x + y) captured
let () =
  let fns = Array.init 32 (fun i -> make (i * 100)) in
  let partials = Array.map (fun f -> f 5) fns in
  let total = ref 0 in
  for i = 1 to 2000 do
    let g = make i in
    total := !total + (g (churn 30 mod 17) i) mod 101;
    (* over-application: (curried a b) c, c must survive churn in a *)
    let curried a b = let _ = churn 40 in fun c -> a + b + c + String.length (string_of_int a) in
    total := !total + curried i (i + 1) (i + 2) mod 89
  done;
  Array.iteri (fun i f -> total := !total + f i) partials;
  Printf.printf "total=%d first=%d\n" !total (fns.(0) 1 2)
