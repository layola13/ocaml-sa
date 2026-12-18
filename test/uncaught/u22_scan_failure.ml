(* An uncaught Scan_failure, which is an ordinary way for a program
   to die. Stock names it Stdlib.Scanf.Scan_failure, because the
   unit lives under Stdlib; the vendored units used to keep the bare
   file name as their prefix, and this is the case that made that
   worth fixing. *)
let () = Scanf.sscanf "x" "%d" (fun n -> print_int n)
