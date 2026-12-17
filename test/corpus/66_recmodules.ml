(* Recursive modules: blocks exist before bodies run, bodies
   initialize in immediate-dependency order whatever order the
   source wrote, and a field nobody has stored yet raises
   Undefined_recursive_module instead of reading a null word. *)
module rec R : sig val f : int -> int end = struct let f n = S.g n + 1 end
and S : sig val g : int -> int val y : int end = struct
  let g n = if n <= 0 then 0 else R.f (n - 1)
  let y = 3
end
let () = print_int (R.f 5 + S.y); print_newline ()
module rec A : sig val x : int end = struct let x = B.y + 1 end
and B : sig val y : int end = struct let () = print_string "B" let y = 1 end
let () = print_int A.x; print_newline ()
(* Recursive modules inside a functor capture the parameter, and a
   recursive functor's closure lands in its word when it runs. *)
module F (X : sig val x : int end) = struct
  module rec P : sig val f : int -> int end = struct
    let f n = if n <= 0 then X.x else Q.g (n - 1)
  end
  and Q : sig val g : int -> int end = struct let g n = P.f n + 1 end
  let v = P.f 3
end
module FM = F (struct let x = 10 end)
module rec RF : functor (X : sig end) -> sig val x : int end =
  functor (X : sig end) -> struct let x = RA.y + 1 end
and RA : sig val y : int end = struct let y = 1 end
module RFM = RF (struct end)
let () = print_int FM.v; print_string " "; print_int RFM.x; print_newline ()
module Bad () = struct
  module rec P : sig val f : int -> int end = struct let f n = n + Q.y end
  and Q : sig val y : int val z : int end = struct let z = P.f 1 let y = 2 end
  let v = Q.z
end
let () =
  try let module B = Bad () in print_int B.v
  with Undefined_recursive_module _ -> print_string "undef\n"
