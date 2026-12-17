exception E of int * string
let () = print_endline "before"; raise (E (42, "hi"))
