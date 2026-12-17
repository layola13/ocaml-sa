(* The old version of this case, print_int (add 1), never reaches code
   generation any more: the official type checker rejects it first.
   This version is well typed, so it still tests our own diagnostic. *)
let add a b = a + b
let () = let inc = add 1 in print_int (inc 2)
