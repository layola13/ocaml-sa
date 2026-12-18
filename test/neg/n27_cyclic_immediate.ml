(* Legal in stock, refused here by name. x mentions the group only
   through a discarded let, but x is an immediate, so there is no
   block to allocate in advance and no address for xs to hold. *)
let rec x = let _ = xs in 42 and xs = x :: xs
let () = print_int (List.hd xs)
