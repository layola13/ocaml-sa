let use x = A.bump x + A.Sub.g x
let alias = A.f
module I = struct include A.Sub end
module F1 = A.F (struct let v = 100 end)
module F2 = A.F (struct let v = 200 end)
