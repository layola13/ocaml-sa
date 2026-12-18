(* Int64.of_string came in with Scanf, since the vendored scanf.ml
   declares the primitive itself. unsigned_to_int is the sized-int
   name that still refuses. *)
let () =
  match Int64.unsigned_to_int 42L with Some n -> print_int n | None -> ()
