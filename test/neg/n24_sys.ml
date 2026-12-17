let w : string Weak.t = Weak.create 4
let () = print_int (Weak.length w)
