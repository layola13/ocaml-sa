(* Labels and optionals as daily code writes them. The official type
   checker puts arguments in parameter order and inserts the ghost
   None where an optional erases, so what this locks is that our
   positions really line up: reordering, shorthand, forwarding,
   labelled patterns, higher-order use, recursion. *)
let show n v = print_string n; print_int v; print_newline ()

let rect ~w ?(h = 1) ~d () = w * h * d

let () =
  show "rect:" (rect ~d:3 ~w:2 ());
  show "rect-h:" (rect ~h:5 ~d:3 ~w:2 ());
  let w = 4 and d = 2 in
  show "shorthand:" (rect ~w ~d ());
  let h = Some 3 in
  show "opt-short:" (rect ~w:2 ?h ~d:2 ());
  show "opt-none:" (rect ~w:2 ?h:None ~d:2 ());
  show "opt-some:" (rect ~w:2 ?h:(Some 7) ~d:1 ())

(* An optional with no default receives the option itself, and ?x
   forwarding passes that same word through: stock says the option
   is physically the same, so nothing is recomputed or rewrapped. *)
let g ?x () = x
let h ?x () = g ?x ()
let () =
  let o = Some 1 in
  print_endline (if g ?x:o () == o then "same" else "copy");
  print_endline (if h ?x:o () == o then "same2" else "copy2");
  print_endline (if g () == None then "none" else "?");
  show "fwd:" (match h ~x:9 () with Some v -> v | None -> 0);
  show "fwd-none:" (match h () with Some v -> v | None -> 42)

(* Labelled patterns and constraints, optional patterns, unit. *)
let () =
  let f ~p:(x, y) () = x + y in show "pair:" (f ~p:(3, 4) ());
  let f ~(x : int) () = x * 2 in show "constraint:" (f ~x:21 ());
  let f ?(x : int = 3) () = x in show "opt-constraint:" (f ());
  let f ~a:(Some v) () = v in show "pat-some:" (f ~a:(Some 5) ());
  let f ~a () = match a with Some v -> v | None -> 0 in
  show "pat-none:" (f ~a:None ());
  let f ?x:(Some y) () = y in show "opt-pat:" (f ~x:8 ());
  let f ~_x ~y = y in show "wild:" (f ~_x:0 ~y:6)

(* Unerasable optional: no positional argument ever follows, so the
   only way in is to give it. *)
let () =
  let f ~a ?(b = 10) = a + b in
  show "unerasable:" ((f ~a:1) ~b:2);
  let f ?(x = 1) = x in show "only-opt:" (f ~x:5)

(* Higher-order: the labels live in the type, so an annotated
   parameter and a function in a list or record behave alike. *)
type ops = { run : a:int -> ?b:int -> c:int -> unit -> int }
let () =
  let apply (f : a:int -> ?b:int -> c:int -> unit -> int) = f ~c:3 ~a:1 () in
  show "ho:" (apply (fun ~a ?(b = 10) ~c () -> a + b + c));
  let fs = [ (fun ~x ?(y = 1) () -> x + y); (fun ~x ?(y = 100) () -> x * y) ] in
  (match fs with f :: g :: _ -> show "list:" (f ~x:2 () + g ~x:2 ()) | _ -> ());
  let o = { run = (fun ~a ?(b = 10) ~c () -> a + b + c) } in
  show "record:" (o.run ~c:1 ~a:2 ~b:3 ());
  let twice (f : x:int -> int) = f ~x:(f ~x:1) in
  show "twice:" (twice (fun ~x -> x + 10))

(* Recursion with labels, mutual recursion, a default that resets
   every iteration, and exceptions crossing labelled calls. *)
let rec even ~n = if n = 0 then true else odd ~n:(n - 1)
and odd ~n = if n = 0 then false else even ~n:(n - 1)
let () =
  print_endline (if even ~n:100000 then "even" else "odd");
  let rec f ?(a = 0) n = if n = 0 then a else f (n - 1) in
  show "million-default:" (f 1000000);
  let rec g ~acc ~n = if n = 0 then acc else g ~n:(n - 1) ~acc:(acc + 1) in
  show "million-labels:" (g ~n:1000000 ~acc:0);
  let f ~a ?(b = 1) () = if a < 0 then failwith "neg" else a + b in
  (try ignore (f ~a:(-1) ()) with Failure s -> print_endline ("F" ^ s));
  show "after:" (f ~a:1 ())

(* Polymorphic labelled functions, floats and strings through
   optional positions, and labels on a function that also matches. *)
let () =
  let id ~x = x in
  show "poly:" (id ~x:3); print_endline (id ~x:"str");
  let f ?(x = 1.5) () = x *. 2. in print_endline (string_of_float (f ()));
  let f ?(s = "d") () = s in print_endline (f () ^ f ~s:"e" ());
  let f ?(a = 10) = function 0 -> a | n -> n in
  show "function:" (f 0 + f 5 + f ~a:1 0);
  let f ~a = function Some x -> a + x | None -> a in
  show "lab-function:" (f ~a:1 (Some 2) + f ~a:1 None)
