(* Labels across module boundaries in one file: signatures, aliases,
   include, open, and an abstract type whose constructor is a
   labelled function with a default. Label order in a signature is
   not negotiable in 4.14.1, which the negative cases lock, so the
   positions here always agree with the implementation. *)
module M : sig
  val f : a:int -> ?b:int -> c:int -> unit -> int
  val make : ?start:int -> unit -> int ref
end = struct
  let f ~a ?(b = 10) ~c () = a + b + c
  let make ?(start = 0) () = ref start
end

module N = M
module P = struct
  include M
  let g ~x = f ~a:x ~c:1 ()
end

let () =
  print_int (M.f ~c:3 ~a:1 ()); print_newline ();
  print_int ((M.f ~c:3) ~a:1 ()); print_newline ();
  print_int (N.f ~a:1 ~b:2 ~c:3 ()); print_newline ();
  print_int (P.g ~x:5); print_newline ();
  print_int (P.f ~a:0 ~c:0 ()); print_newline ();
  let r = M.make ~start:7 () and s = M.make () in
  print_int (!r + !s); print_newline ();
  let open M in
  print_int (f ~a:1 ~c:1 ()); print_newline ()

module Stack : sig
  type 'a t
  val create : ?capacity:int -> unit -> 'a t
  val push : 'a t -> x:'a -> unit
  val pop : 'a t -> 'a option
end = struct
  type 'a t = 'a list ref
  let create ?capacity:_ () = ref []
  let push t ~x = t := x :: !t
  let pop t = match !t with [] -> None | x :: rest -> t := rest; Some x
end

let () =
  let s = Stack.create ~capacity:8 () in
  Stack.push s ~x:1; Stack.push s ~x:2;
  let push = Stack.push s in push ~x:3;
  (match Stack.pop s with Some v -> print_int v | None -> print_string "-");
  (match Stack.pop s with Some v -> print_int v | None -> print_string "-");
  print_newline ()

(* A submodule signature, a labelled function hidden behind a
   signature but used by its own module, and shadowing. *)
module Q : sig
  module Inner : sig val f : x:int -> ?y:int -> unit -> int end
  val total : unit -> int
end = struct
  module Inner = struct let f ~x ?(y = 2) () = x * y end
  let hidden ~a ?(b = 1) () = a + b
  let total () = hidden ~a:10 () + Inner.f ~x:3 ()
end
let () =
  print_int (Q.Inner.f ~x:4 ~y:5 ()); print_newline ();
  print_int (Q.total ()); print_newline ()
