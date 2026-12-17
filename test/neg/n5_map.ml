module M = Map.Make (Int)
let () = print_int (M.cardinal M.empty)
