(* Unix is top-level, so its exceptions must not grow the Stdlib
   prefix the vendored standard library units carry. The Scanf
   section's rule would have prefixed it; the notty merge caught
   that, and this case keeps it caught. *)
let () = ignore (Unix.stat "/ocaml-sa-nosuch-path-xyz")
