(* Input that ran out is End_of_file with no message, not a
   Scan_failure. *)
let () =
  print_endline "before";
  Scanf.sscanf "42" "%d %d" (fun a b -> print_int (a + b))
