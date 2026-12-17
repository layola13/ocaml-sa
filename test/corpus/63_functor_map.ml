(* A Map in the shape the standard library will need: an ordered
   key functor, an abstract tree, and two applications whose key
   types the type checker keeps apart. *)
module type Ordered = sig type t val compare : t -> t -> int end
module Make (Key : Ordered) = struct
  type key = Key.t
  type 'a t = Empty | Node of 'a t * key * 'a * 'a t
  let empty = Empty
  let rec add k v = function
    | Empty -> Node (Empty, k, v, Empty)
    | Node (l, k', v', r) ->
        let c = Key.compare k k' in
        if c = 0 then Node (l, k, v, r)
        else if c < 0 then Node (add k v l, k', v', r)
        else Node (l, k', v', add k v r)
  let rec find k = function
    | Empty -> raise Not_found
    | Node (l, k', v, r) ->
        let c = Key.compare k k' in
        if c = 0 then v else find k (if c < 0 then l else r)
  let rec fold f m acc =
    match m with
    | Empty -> acc
    | Node (l, k, v, r) -> fold f r (f k v (fold f l acc))
  let cardinal m = fold (fun _ _ n -> n + 1) m 0
end
module IntMap = Make (struct type t = int let compare = compare end)
module StrMap = Make (struct type t = string let compare = compare end)
let () =
  let m = IntMap.empty in
  let m = IntMap.add 3 "three" (IntMap.add 1 "one" (IntMap.add 2 "two" m)) in
  let m = IntMap.add 2 "TWO" m in
  print_string (IntMap.find 1 m); print_string " ";
  print_string (IntMap.find 2 m); print_string " ";
  print_int (IntMap.cardinal m); print_newline ();
  IntMap.fold (fun k _ () -> print_int k) m ();
  print_newline ();
  (try print_string (IntMap.find 9 m) with Not_found -> print_string "missing\n");
  let s = StrMap.add "b" 2 (StrMap.add "a" 1 StrMap.empty) in
  print_int (StrMap.find "a" s + StrMap.find "b" s); print_newline ()
(* A functor argument that is itself an application, and a set
   built on the map the way Set sits beside Map. *)
module Wrap (X : sig val x : int end) = struct let x = X.x + 1 end
module Use (X : sig val x : int end) = struct let y = X.x * 10 end
module Used = Use (Wrap (struct let x = 1 end))
let () = print_int Used.y; print_newline ()
