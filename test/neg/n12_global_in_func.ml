let xs = [1; 2]
let f () = match xs with h :: _ -> h | [] -> 0
let () = print_int (f ())
