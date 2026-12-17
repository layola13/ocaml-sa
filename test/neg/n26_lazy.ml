(* Lazy.from_exception does not exist in 4.14.1, so the official
   type checker refuses it; we do not invent a newer API. *)
let x = Lazy.from_exception Not_found
let () = ignore x
