(* Mentioning Printexc changes the uncaught printer in stock, and
   here too: %S escaping instead of raw bytes truncated at a NUL,
   and a real float instead of an underscore. u6_shapes is the same
   shape without Printexc, through the C-shaped printer. *)
exception E of string * int * float
let () = ignore Printexc.to_string; raise (E ("a\nb\000c\"d", 42, 1.5))
