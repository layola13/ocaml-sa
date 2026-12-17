exception E of [ `A | `B of int ] * int
let () = print_endline "before"; raise (E (`B 3, 7))
