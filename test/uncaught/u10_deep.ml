let rec f n = if n = 0 then raise Not_found else f (n - 1) + 1
let () = print_endline "before"; ignore (f 1000)
