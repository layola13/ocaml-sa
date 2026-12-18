(* The other vendored exceptions took the Stdlib. prefix in the same
   change that gave it to Scan_failure, so one of them gets locked
   too rather than riding along unchecked. *)
let () = ignore (Queue.take (Queue.create ()))
