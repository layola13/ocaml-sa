(* The runtime parameter string in a clean environment, with no
   OCAMLRUNPARAM leaking in from the shell. *)
let () = print_endline (Sys.runtime_parameters ())
