module M : sig val g : y:int -> x:int -> int end = struct let g ~x ~y = x - y end
let () = print_int (M.g ~x:10 ~y:3)
