(* Every application runs the body again. Refs, lazy suspensions and
   exception identifiers are fresh per application, effects happen
   per application, and the argument evaluates before the functor
   expression (G(A)(B) runs B first, probed against stock). *)
module G (X : sig end) (Y : sig end) = struct let () = print_string "body" end
module M = G (struct let () = print_string "A" end) (struct let () = print_string "B" end)
let () = print_newline ()
module F (X : sig val x : int end) = struct
  let () = print_string "F"
  let r = ref 0
  exception E of int
  let lz = lazy (print_string "L"; X.x)
  let inc () = incr r; !r
end
module A = struct let x = 1 end
module M1 = F (A)
module M2 = F (A)
let () =
  print_newline ();
  print_int (M1.inc () + M1.inc () + !M2.r); print_newline ();
  (try raise (M1.E 3) with M2.E _ -> print_string "same\n"
   | M1.E n -> print_int n; print_newline ());
  print_int (Lazy.force M1.lz); print_int (Lazy.force M1.lz);
  print_int (Lazy.force M2.lz); print_newline ()
(* Unit functors are generative too, and an application inside a
   function is fresh per call. *)
module Counter () = struct let r = ref 0 let inc () = incr r; !r end
module C1 = Counter ()
module C2 = Counter ()
let run () = let module C = Counter () in C.inc () + C.inc ()
let () =
  C1.r := 7;
  print_int (!C1.r + !C2.r); print_string " ";
  print_int (run ()); print_int (run ()); print_newline ()
(* Closures and lazy values inside a body capture the parameter
   block, labels included; an exception from the parameter keeps
   its identity, and a rebind aliases it. *)
module H (X : sig exception E of int val x : int module N : sig val y : int end end) = struct
  open X
  module Alias = X.N
  let f () = Alias.y + x
  exception E2 = X.E
  let g () = try raise (E2 3) with X.E n -> n
  let h ?(k = 1) () = k + X.x
end
module HM = H (struct exception E of int let x = 1 module N = struct let y = 2 end end)
let () = print_int (HM.f () + HM.g () + HM.h ()); print_newline ()
