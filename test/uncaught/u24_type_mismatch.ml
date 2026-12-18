(* CamlinternalFormat.Type_mismatch escaping, through the
   ignored-reader ambiguity scanf.ml's own comment describes: "%_r%d"
   and "%d%_r" type the same way, so the format read from the input
   cannot be checked and the internal exception gets out. The
   Camlinternal units sit at the top level rather than under Stdlib,
   so this name stays bare where Scan_failure does not. *)
let () =
  let s, n =
    Scanf.sscanf "\"%_r%d\"3" "%(%d%_r%)" ignore
      (fun fmt n -> string_of_format fmt, n)
  in
  Printf.printf "%s %d\n" s n
