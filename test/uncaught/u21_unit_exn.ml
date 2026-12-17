module U () = struct module N = struct exception E of int end end
module M = U ()
let () = raise (M.N.E 1)
