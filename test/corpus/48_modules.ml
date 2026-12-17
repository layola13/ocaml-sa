(* Submodules, aliases, include, open, signatures, abstract types.
   Effects print in initialization order, so the differential catches
   a module that runs at the wrong time as surely as a wrong value. *)
let () = print_endline "top1"
let base = 10

module Counter = struct
  let () = print_endline "counter init"
  let cell = ref base
  exception Too_big of int
  let bump n =
    cell := !cell + n;
    if !cell > 100 then raise (Too_big !cell);
    !cell
  module Inner = struct
    let () = print_endline "inner init"
    let tag = "inner"
    let read () = !cell
  end
end

module Alias = Counter

module Extended = struct
  include Counter
  let bump2 n = bump n + bump n
end

module Stack : sig
  type t
  val empty : t
  val push : int -> t -> t
  val top : t -> int option
  val size : t -> int
end = struct
  type t = int list
  let empty = []
  let push x s = x :: s
  let top = function [] -> None | x :: _ -> Some x
  let rec size = function [] -> 0 | _ :: r -> 1 + size r
  let hidden = 12345
  let _ = hidden
end

module Shapes = struct
  type shape = Circle of int | Rect of int * int | Dot
  type point = { x : int; mutable y : int }
  let area = function Circle r -> 3 * r * r | Rect (a, b) -> a * b | Dot -> 0
end

module type NAMED = sig val name : string end
module Greeter : NAMED = struct let name = "komodo" end

module _ = struct let () = print_endline "anonymous effects run" end

exception Rebound = Counter.Too_big

let x = 1
open Counter.Inner
let shadowed = tag
let x = 2

let pi n = print_int n; print_char ' '
let ps s = print_string s; print_char ' '
let pb b = ps (if b then "true" else "false")
let nl () = print_newline ()

let () =
  print_endline "top2";
  let a = Counter.bump 5 in let b = Alias.bump 5 in
  pi a; pi b; pi (Extended.bump2 1); ps Counter.Inner.tag; nl ();
  (* The alias and the include share one cell, physically. *)
  pb (Alias.cell == Counter.cell); pb (Extended.cell == Counter.cell);
  pi (Counter.Inner.read ()); nl ();
  (try ignore (Counter.bump 1000) with Rebound n -> ps "too"; ps "big"; pi n; nl ());
  let s = Stack.push 3 (Stack.push 2 (Stack.push 1 Stack.empty)) in
  pi (Stack.size s); pi (match Stack.top s with Some n -> n | None -> -1); nl ();
  let p = { Shapes.x = 4; y = 5 } in
  p.Shapes.y <- 6;
  pi (Shapes.area (Shapes.Circle 2)); pi (Shapes.area (Shapes.Rect (3, 7)));
  pi p.Shapes.y; ps Greeter.name; pi x; ps shadowed; nl ()
