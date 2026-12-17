let rec x = lazy (Lazy.force x + 1)
let () = print_string "before "; print_int (Lazy.force x)
