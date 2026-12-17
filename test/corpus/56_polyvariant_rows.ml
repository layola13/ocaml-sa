(* Row polymorphism and coercions. The probe said a coercion is
   physical identity in stock, and the type checker leaves it in
   exp_extra, so the compiler emits nothing for one; this file is
   where that claim has to survive aliases, refs and open rows,
   because a copy anywhere would break the == tests. *)
type a = [ `A | `B of int ]
type b = [ a | `C of string ]
type c = [ b | `D ]

let p n = print_int n; print_string " "

let show_b = function
  | `A -> 1 | `B n -> n | `C s -> String.length s

let widen (x : a) : c = (x :> c)
let widen_b (x : a) = (x :> b)

let () =
  let x : a = `B 3 in
  let y = widen x in
  p (if (x :> c) == y then 1 else 0); (* a copying coercion fails this *)
  p (show_b (widen_b x));
  (match y with `B n -> p n | _ -> p (-1));
  (* Identity through a ref: coercing the contents and writing the
     result back must still be the same block. *)
  let r = ref (`B 4 : a) in
  p (if (!r :> b) == (!r :> b) then 1 else 0);
  print_newline ()

(* Implicit coercion where the expected type is known: arguments,
   list elements, record fields, returns, and a conditional whose
   branches start at different rows. *)
type holder = { v : b }

let take_b (x : b) = show_b x
let pick flag (x : a) : b = if flag then (x :> b) else `C "abcd"

let () =
  p (take_b `A);
  p (take_b (`B 8));
  let xs : b list = [ `A; `B 2; `C "xyz" ] in
  (match xs with [ `A; `B n; `C s ] -> p (n + String.length s) | _ -> p (-1));
  p (show_b { v = `B 5 }.v);
  p (show_b (pick true (`B 6)));
  p (show_b (pick false `A));
  print_newline ()

(* Open and bounded rows. A function over [> `A] must accept tags it
   has never seen and hand them back untouched; [< ...] says the
   opposite; the two-sided form pins both. None of this exists at
   runtime, which is exactly why the tags it never mentions are the
   interesting inputs. *)
let tag_a (x : [> `A ]) = x
let only (x : [< `A | `B of int ]) = match x with `A -> 0 | `B n -> n
let both (x : [< `A | `B of int | `C > `A ]) =
  match x with `A -> 0 | `B n -> n | `C -> 9
let ensure_a = function `A -> `A | x -> x

let () =
  (match tag_a (`Zzz 41) with `Zzz n -> p n | `A -> p 0 | _ -> p (-1));
  (match tag_a `A with `A -> p 1 | _ -> p 0);
  p (only (`B 3)); p (only `A);
  p (both `C); p (both (`B 2)); p (both `A);
  (match ensure_a (`Q 7) with `Q n -> p n | `A -> p 0 | _ -> p (-1));
  print_newline ()

(* Row-polymorphic recursion: the classic eval that grows a case,
   which is the reason polymorphic variants exist at all. *)
type 'a expr = [ `Lit of int | `Add of 'a * 'a ]
type plain = plain expr
type 'a expr2 = [ 'a expr | `Mul of 'a * 'a ]
type rich = rich expr2

let rec eval_plain = function
  | `Lit n -> n
  | `Add (x, y) -> eval_plain x + eval_plain y

(* Open recursion over the row: the base evaluator handles the tags
   it knows and calls back for children, so the richer evaluator can
   reuse it without the base ever hearing about `Mul. *)
let eval_base eval = function
  | `Lit n -> n
  | `Add (x, y) -> eval x + eval y

let rec eval_rich e =
  match e with
  | `Mul (x, y) -> eval_rich x * eval_rich y
  | (`Lit _ | `Add _) as e -> eval_base eval_rich e

let () =
  let e : rich = `Mul (`Add (`Lit 2, `Lit 3), `Lit 4) in
  p (eval_rich e);
  p (eval_plain (`Add (`Lit 1, `Lit 2)));
  print_newline ()

(* #type patterns, with and without an alias, nested, under an or,
   behind a guard, and naming a module's type. The type checker
   expands each one into an or-pattern of tags before we see it. *)
let classify (x : c) =
  match x with
  | #a as y -> 100 + (match y with `A -> 0 | `B n -> n)
  | `C s -> 200 + String.length s
  | `D -> 300

let classify2 (x : c) =
  match x with
  | #a -> 1
  | _ -> 2

module M = struct
  type t = [ `M1 of int | `M2 ]
  let x = `M1 12
end

let use_m (x : [ M.t | `Other ]) =
  match x with
  | #M.t as y -> (match y with `M1 n -> n | `M2 -> 0)
  | `Other -> -1

let () =
  p (classify `A); p (classify (`B 5)); p (classify (`C "ab")); p (classify `D);
  p (classify2 (`B 1)); p (classify2 `D);
  p (use_m `Other); p (use_m (M.x :> [ M.t | `Other ])); p (use_m `M2);
  (* #a behind a guard that fails must fall through with the
     scrutinee intact. *)
  let f (x : c) = match x with
    | #a as y when (match y with `B n -> n > 10 | `A -> false) -> 1
    | `B n -> n
    | _ -> 0 in
  p (f (`B 20)); p (f (`B 3)); p (f `D);
  print_newline ()

(* A private variant type: construction stays inside the module,
   matching outside needs the wildcard, and the wildcard really can
   be reached only by tags the signature did not name. *)
module Token : sig
  type t = private [> `Word of string | `Eof ]
  val make : int -> t
end = struct
  type t = [ `Word of string | `Eof | `Hidden of int ]
  let make = function
    | 0 -> `Eof
    | 1 -> `Word "hi"
    | n -> `Hidden n
end

let () =
  let f x = match x with `Eof -> 0 | `Word s -> String.length s | _ -> -1 in
  p (f (Token.make 0)); p (f (Token.make 1)); p (f (Token.make 5));
  print_newline ()

(* Polymorphic plumbing: identity at several rows, comparison
   through a type variable, a higher-order function that builds
   tags, labelled and optional arguments carrying them. *)
let id x = x
let same x y = compare x y
let apply f x = f x
let make ?(tag = `A) ~n () = match tag with `A -> `B n | `B _ -> `A

let () =
  (match id (`B 3) with `B n -> p n | `A -> p 0);
  p (same `A (`B 0));
  p (same (`B 2) (`B 2));
  (match apply (fun n -> `Made n) 8 with `Made n -> p n);
  (match make ~n:4 () with `B n -> p n | `A -> p 0);
  (match make ~tag:(`B 0) ~n:4 () with `B n -> p n | `A -> p 0);
  print_newline ()
