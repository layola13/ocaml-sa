let use x = A.bump x + A.Sub.g x
let alias = A.f
module I = struct include A.Sub end
module F1 = A.F (struct let v = 100 end)
module F2 = A.F (struct let v = 200 end)
let re_self = A.selfloop
let re_even = A.even
module J = struct include A.T end
let use2 n = A.wrap_even n + A.selfloop 1000 0
