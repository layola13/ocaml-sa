(* Currying, partial application, aliases, functors in submodules,
   higher-order functors, with constraints, include and open of an
   application, and signatures that hide, add or reorder fields. *)
module F (X : sig val x : int end) (Y : sig val y : int end) = struct let a = X.x + Y.y end
module A = struct let x = 1 end
module B = struct let y = 2 end
module FA = F (A)
module FAB = FA (B)
module I = struct include F (A) (B) let b = a + 1 end
let () =
  print_int FAB.a; print_int I.b;
  print_int (let open F (A) (B) in a); print_newline ()
module type T = sig type t val v : t end
module W (X : T with type t = int) = struct let a = X.v + 1 end
module W2 = W
module WM = W2 (struct type t = int let v = 1 end)
module Outer = struct
  module Inner (X : sig val x : int end) = struct let a = X.x + 2 end
  let k = 1
end
module OM = Outer.Inner (struct let x = 3 end)
let () = print_int WM.a; print_int OM.a; print_newline ()
module type Ord = sig type t val compare : t -> t -> int end
module Apply (Mk : functor (X : Ord) -> sig val v : int end) (X : Ord) = struct
  module R = Mk (X)
  let v = R.v
end
module Mk (X : Ord) = struct let v = 42 end
module Applied = Apply (Mk) (struct type t = int let compare = compare end)
let () = print_int Applied.v; print_newline ()
(* The promised layout differs from the functor's own, in both
   directions: a result signature hides and reorders, a parameter
   signature promises more than the body uses. *)
module type S = sig val x : int val y : int end
module H : functor (X : S) -> sig val b : int val a : int end =
  functor (X : S) -> struct let a = X.x let b = X.y let c = 99 end
module HM = H (struct let y = 2 let x = 1 end)
module P : functor (X : S) -> sig val a : int end =
  functor (X : sig val x : int end) -> struct let a = X.x end
module PM = P (struct let x = 5 let y = 6 end)
let () = print_int (HM.a * 10 + HM.b); print_string " "; print_int PM.a; print_newline ()
(* module type of, and including the parameter itself. *)
module Base = struct let x = 1 let y = 2 end
module C (X : module type of Base) = struct include X let z = x + y end
module CM = C (Base)
let () = print_int CM.z; print_newline ()
(* A functor defined inside a function captures the local. *)
let make base =
  let module L = struct
    module F (X : sig val x : int end) = struct let a = base + X.x end
  end in
  let module R = L.F (struct let x = 1 end) in
  R.a
let () = print_int (make 40); print_newline ()
