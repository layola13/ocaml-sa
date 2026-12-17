module F (X : sig val x : int end) = struct let y = X.x + 1 end
let () = print_int 0
