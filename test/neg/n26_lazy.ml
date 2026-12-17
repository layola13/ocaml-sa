let x = lazy (1 + 2)
let () = print_int (Lazy.force x)
