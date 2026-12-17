let f x = x + 1
let () = print_endline "before"; print_int (if f = f then 1 else 0)
