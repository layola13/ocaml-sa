type t = [ `Int of int | `Plus | `Name of string ]
let sample = [ `Int 1; `Plus; `Name "abc"; `Int 2 ]
let one = `Int 41
exception Bad of t
let () = print_endline "tok init"
