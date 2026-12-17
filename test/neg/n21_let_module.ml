let f () = let module M = struct let x = 1 end in M.x
let () = print_int (f ())
