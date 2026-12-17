(* First-class modules are the block the package signature promises,
   so they travel in lists and through functions like any value,
   and a local module keeps tail position for its body. *)
module type V = sig val v : int val f : int -> int end
let ms =
  [ (module struct let v = 1 let f x = x + 1 end : V);
    (module struct let v = 2 let f x = x * 2 end : V) ]
let rec iter f = function [] -> () | x :: r -> f x; iter f r
let () =
  iter (fun (module Q : V) -> print_int (Q.f Q.v); print_string " ") ms;
  print_newline ()
let choose b =
  if b then (module struct let v = 1 let f x = x + 10 end : V)
  else (module struct let v = 2 let f x = x + 20 end : V)
let () =
  let module Q = (val choose false) in
  print_int (Q.f Q.v); print_newline ()
module type W = sig type t val v : t val show : t -> int end
let p = (module struct type t = int let v = 3 let show x = x * 2 end : W with type t = int)
let () = let module Q = (val p) in print_int (Q.show Q.v); print_newline ()
(* State in a package is shared by everyone who unpacks it, because
   the block is one block. *)
module type C = sig val inc : unit -> int end
let c = (module struct let r = ref 0 let inc () = incr r; !r end : C)
let () =
  let module A = (val c) in
  let module B = (val c) in
  print_int (A.inc ()); print_int (B.inc ()); print_newline ()
let rec loop n acc =
  if n = 0 then acc
  else let module L = struct let x = n end in loop (n - 1) (acc + L.x)
let () = print_int (loop 20000 0); print_newline ()
