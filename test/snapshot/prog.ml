let rec sum a i acc =
  if i = Array.length a then acc else sum a (i + 1) (acc + a.(i))
let () =
  let a = Array.init 5 (fun i -> i * i) in
  a.(0) <- 7;
  (try print_int (sum a 0 0 + a.(9)) with Invalid_argument s -> print_endline s);
  print_int (match a with [|x; _; _; _; y|] -> x + y | _ -> 0)
