(* Shapes this section refuses by name. Check each one against stock
   on its own; they are together here only as a list. *)
let rec x = let _ = xs in 42 and xs = x :: xs
let rec u = let _ = us in () and us = u :: us
let rec a : int array = let _ = aas in [||] and aas = a :: aas
module type S = sig val n : int end
let rec m = let _ = ms in (module struct let n = 1 end : S) and ms = m :: ms
let g ~a ~b = a + b
let rec h = let _ = hs in g ~b:1 and hs = h :: hs
let () = print_endline "stock accepted all of these"
