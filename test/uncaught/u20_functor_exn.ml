module F (X : sig end) = struct exception E of int end
module M = F (struct end)
let () = raise (M.E 5)
