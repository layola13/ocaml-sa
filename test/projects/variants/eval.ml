type wide = [ Tok.t | `Eof ]
let value = function
  | #Tok.t as x -> (match x with `Int n -> n | `Plus -> 0 | `Name s -> String.length s)
  | `Eof -> -1
let rec total = function
  | [] -> 0
  | x :: rest -> value (x :> wide) + total rest
let () = print_endline "eval init"
