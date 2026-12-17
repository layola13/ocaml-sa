let () = print_endline "base init"
let cell = ref 0
exception Boom of int
let next () = cell := !cell + 1; !cell
type item = A of int | B of string
