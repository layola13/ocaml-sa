(* Cycles mixed with the rest of the language: closures that capture
   a cycle and cycles that hold closures, a lazy inside a tuple, a
   function under a let, the wrappers Rec_check peels, and modules.
   The tuple holding a lazy is the exact shape the lazy section left
   as debt. *)
let rec take n = function
  | [] -> []
  | x :: xs -> if n = 0 then [] else x :: take (n - 1) xs

(* The closure is in the list, and the closure can see the list. *)
let rec fns = f :: fns and f n = n + if List.hd fns == f then 1 else 100

(* A lazy inside a cyclic tuple, and a suspension that names its own
   list. Forcing happens long after the placeholders are filled. *)
type pholder = PH of (int * pholder lazy_t)
let rec p = (1, lazy h) and h = PH p and ring = p :: ring
type lholder = LH of lholder lazy_t list
let rec lazies = lazy lring :: lazies and lring = LH lazies

(* The common shape the old code refused outright: state allocated
   before the recursive function exists. *)
let rec count =
  let r = ref 0 in
  fun () -> incr r; if !r < 3 then count () else !r

(* Wrappers, one per group so their effects cannot be confused. *)
let rec seq = (print_endline "building seq"; 1 :: seq)
let rec letted = let n = 40 + 2 in n :: letted
let rec local = let rec ws = 7 :: local in ws
let rec opened = let open List in 3 :: opened
let rec moduled = let module M = struct let n = 9 end in M.n :: moduled
let rec _discarded = (print_endline "discarded ran"; 1 :: kept) and kept = 2 :: kept

module type RING = sig val xs : int list end

module Ring = struct
  let rec xs = 1 :: 2 :: xs
  let take = take
end

module Make (X : sig val n : int end) = struct
  let rec xs = X.n :: xs
  let cell = ref xs
end

module A = Make (struct let n = 5 end)
module B = Make (struct let n = 5 end)

module rec Left : sig
  val xs : int list
  val peek : unit -> int
end = struct
  let rec xs = 1 :: xs
  let peek () = Right.head ()
end
and Right : sig
  val head : unit -> int
  val peek : unit -> int
end = struct
  (* Only functions here: stock refuses a cycle with no safe module,
     so the cyclic value lives in Left and Right stays safe. *)
  let head () = 2
  let peek () = List.hd Left.xs
end

let () =
  Printf.printf "closure %d %b\n" ((List.hd fns) 41) (List.hd fns == f);
  Printf.printf "lazy tuple %d %b %b\n" (fst p) (match Lazy.force (snd p) with PH back -> back == p)
    (List.tl ring == ring);
  Printf.printf "lazy self %b\n" (match Lazy.force (List.hd lazies) with LH back -> back == lazies);
  Printf.printf "count %d %d\n" (count ()) (count ());
  Printf.printf "wrappers %d %d %d %d %d %d self %b %b\n" (List.hd seq)
    (List.hd letted) (List.hd local) (List.hd opened) (List.hd moduled)
    (List.hd kept) (List.tl local == local) (List.tl moduled == moduled);
  Printf.printf "module %s %b\n"
    (String.concat " " (List.map string_of_int (Ring.take 5 Ring.xs)))
    (List.tl (List.tl Ring.xs) == Ring.xs);
  (* Two functor applications share nothing, cycles included. *)
  Printf.printf "functor %d %d fresh %b self %b\n" (List.hd A.xs)
    (List.hd B.xs) (A.xs != B.xs) (!A.cell == A.xs);
  let m = (module Ring : RING) in
  let module R = (val m) in
  Printf.printf "first class %d %b\n" (List.hd R.xs) (R.xs == Ring.xs);
  Printf.printf "recmodules %d %d %b\n" (Left.peek ()) (Right.peek ())
    (List.tl Left.xs == Left.xs)

(* Evaluation order inside one group, locked from the probe: plain
   values first, cyclic right-hand sides in source order, discarded
   bindings last, which is what stock prints too. *)
let rec oxs = (print_endline "cyclic xs"; 1 :: oxs)
and on = (print_endline "plain n"; 42)
and oys = (print_endline "cyclic ys"; on :: oys)
and _odiscarded = (print_endline "discarded"; 1 :: oxs)
and of_ () = List.hd oxs

(* Stock's dummy update breaks a local name's identity the same way
   our placeholder copy does: the closure returns the block the
   right-hand side built, not xs. Locked from copy_identity. *)
type fns = F of (unit -> fns) list
let rec cxs = let rec cys = (fun () -> F cys) :: cxs in cys

let () =
  Printf.printf "order %d %d %d\n" (List.hd oxs) (List.hd oys) (of_ ());
  Printf.printf "copy tail %b closure %b\n" (List.tl cxs == cxs)
    (match List.hd cxs () with F back -> back == cxs)
