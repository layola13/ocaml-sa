(* Genuinely illegal, and illegal in stock too: the right-hand side
   dereferences the name it is defining, so Rec_check refuses it and
   we print the official diagnostic. The old n1 was let rec xs =
   1 :: xs, which is legal OCaml and now lives in the corpus. *)
let rec n = 1 + n
let () = print_int n
