(* Zero under the # flag and under a zero precision. OCaml is not C
   here: %#x of 0 is "0" with no prefix, and %.0d of 0 is "0" rather
   than the empty string C produces. *)
let p s = print_endline ("[" ^ s ^ "]")
let () =
  p (Printf.sprintf "%#x" 0);
  p (Printf.sprintf "%#X" 0);
  p (Printf.sprintf "%#o" 0);
  p (Printf.sprintf "%.0d" 0);
  p (Printf.sprintf "%.0x" 0);
  p (Printf.sprintf "%.0o" 0);
  p (Printf.sprintf "%.0u" 0);
  p (Printf.sprintf "%#.0x" 0);
  p (Printf.sprintf "%#.0o" 0);
  p (Printf.sprintf "%5.0d|" 0);
  p (Printf.sprintf "%-5.0d|" 0);
  p (Printf.sprintf "%+.0d" 0);
  p (Printf.sprintf "% .0d" 0);
  p (Printf.sprintf "%#08x" 255);
  p (Printf.sprintf "%.3d" 5)
