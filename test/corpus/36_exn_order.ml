let p n = print_int n; print_newline ()
exception E of int
let trace = ref []
let mark n = trace := n :: !trace; n
let boom n = trace := n :: !trace; raise (E n)
let rec show = function [] -> () | x :: t -> show t; print_int x; print_string " "
let flush () = show !trace; print_newline (); trace := []
let () =
  (* Arguments go right to left, so the rightmost raise wins and the
     others never run. *)
  p (try (fun a b c -> a + b + c) (mark 1) (boom 2) (mark 3) with E n -> n);
  flush ();
  p (match (try (mark 1, boom 2, mark 3) with E n -> (n, 0, 0)) with a, _, _ -> a);
  flush ();
  (* Short circuit still short-circuits around a raise. *)
  p (if true || (boom 9 = 9) then 1 else 0);
  p (try if false || (boom 9 = 9) then 1 else 0 with E n -> n);
  flush ();
  (* A raise while building a closure capture, and in a guard. *)
  p (try let x = boom 4 in (fun () -> x) () with E n -> n);
  p (try (match 1 with _ when boom 5 = 5 -> 1 | _ -> 2) with E n -> n);
  flush ();
  (* The exception value itself raises while its payload evaluates. *)
  p (try raise (E (boom 6)) with E n -> n);
  (* Recursion that catches at every level on the way back. *)
  let rec f n =
    if n = 0 then raise (E 0)
    else (try f (n - 1) with E k -> raise (E (k + 1)))
  in
  p (try f 1000 with E n -> n);
  (* A closure that raises a captured exception identifier. *)
  let g =
    let exception L of int in
    (fun n -> try raise (L n) with L k -> k * 2)
  in
  p (g 21)
let () =
  (* raise and failwith as values, and a handler that only the
     outermost of five hundred nested tries matches. *)
  let r = raise in p (try r (E 3) with E n -> n);
  let f = failwith in p (try f "x" with Failure s -> String.length s);
  let rec g n =
    try if n = 0 then raise (E 1) else g (n - 1)
    with E k when n = 500 -> k + 500
  in
  p (g 500)
