(* The hash itself, made observable. Stock prints a constant tag in
   an uncaught exception as the integer it is, so this locks the
   exact 4.14.1 hash of a long name, negative wrap and all, without
   needing Obj in the language. *)
exception E of [ `ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ | `A ]
let () = raise (E `ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ)
