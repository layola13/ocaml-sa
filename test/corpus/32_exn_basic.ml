let p n = print_int n; print_newline ()
let b v = p (if v then 1 else 0)
exception E of int * string
exception F
exception G = Failure
exception H = E
exception R of { x : int; y : string }
type exn += Extra of int list
let rec len = function [] -> 0 | _ :: t -> 1 + len t
let () =
  p (try raise (E (42, "hi")) with E (n, s) -> n + String.length s);
  p (try raise F with F -> 1 | _ -> 0);
  (* A rebind is the same exception under two names. *)
  print_endline (try raise (G "via G") with Failure s -> s);
  p (try raise (Failure "x") with G s -> String.length s);
  p (try raise (H (7, "s")) with E (n, _) -> n);
  p (try raise (R { x = 3; y = "abcd" }) with R { x; y } -> x + String.length y);
  p (try raise (Extra [ 1; 2; 3 ]) with Extra xs -> len xs | _ -> 0);
  (* Exceptions are values: they live in lists, match outside a try,
     and compare by identifier then payload. *)
  let es = [ E (1, "a"); F; Failure "z" ] in
  p (match es with E (n, _) :: _ -> n | _ -> 0);
  b (E (1, "a") = E (1, "a"));
  b (F == F);
  p (compare (E (1,"")) (E (2,"")));
  let e = E (5, "kept") in
  p (try raise e with E (n, _) -> n);
  (* A heap payload keeps its identity through the raise. *)
  let cell = ref 0 in
  let exception C of int ref in
  (try raise (C cell) with C r -> r := 99);
  p !cell
