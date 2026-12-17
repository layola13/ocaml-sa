let first a = a.(0)
let swap a i j = let t = a.(i) in a.(i) <- a.(j); a.(j) <- t
let total a =
  let s = ref 0 in
  for i = 0 to Array.length a - 1 do s := !s + a.(i) done; !s
let () =
  (* one polymorphic definition, several element types *)
  print_int (first [|3;4|]); print_newline ();
  print_endline (first [|"hi"; "yo"|]);
  print_int (match first [|Some 5|] with Some n -> n | None -> 0); print_newline ();
  let a = [|1;2;3|] in swap a 0 2; print_int (total a * 100 + a.(0) * 10 + a.(2));
  print_newline ();
  (* functions in arrays, arrays from functions *)
  let ops = [|(fun x -> x + 1); (fun x -> x * 2); (fun x -> x - 3)|] in
  print_int (ops.(2) (ops.(1) (ops.(0) 10))); print_newline ();
  print_int (total (Array.init 10 (fun i -> i + 1))); print_newline ();
  (* comparing arrays of functions raises, like stock *)
  (try ignore (compare ops ops); print_endline "ok"
   with Invalid_argument s -> print_endline s);
  (* stdlib primitives as values *)
  let len = Array.length in
  print_int (len [|1;2;3;4|]); print_newline ();
  let get1 = Array.get in
  print_int (get1 [|9;8|] 1); print_newline ();
  (* nested mutation through a list of arrays *)
  let rows = [[|1|]; [|2|]] in
  (match rows with r :: _ -> r.(0) <- 100 | [] -> ());
  print_int (match rows with r :: _ -> r.(0) | [] -> 0); print_newline ()
