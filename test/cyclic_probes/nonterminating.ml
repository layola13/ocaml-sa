(* One case per run, under a timeout. Nothing here should answer.
     ocaml nonterminating.ml equal
     ocaml nonterminating.ml self-equal
     ocaml nonterminating.ml compare
   Stock should reach its explicit-stack cap and raise Out_of_memory;
   ours recurses on the machine stack and will probably segfault.
   That difference is the debt to record, not a semantics bug. *)
let rec ones = 1 :: ones
let rec ones2 = 1 :: ones2
let () =
  match Sys.argv.(1) with
  | "equal" -> print_endline (string_of_bool (ones = ones2))
  | "self-equal" -> print_endline (string_of_bool (ones = ones))
  | "compare" -> print_int (compare ones ones2); print_newline ()
  | s -> Printf.printf "unknown case %s\n" s
