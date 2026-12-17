module F (X : sig val x : int end) = struct let a = X.x end
module M = F (struct let y = 1 end)
