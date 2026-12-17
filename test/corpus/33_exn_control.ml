let p n = print_int n; print_newline ()
exception E of int
exception Done of int
(* Deep non-tail chain: the exception travels back through every
   frame without running the code after the call. *)
let counter = ref 0
let rec deep n =
  if n = 0 then raise (E 123)
  else begin
    let r = deep (n - 1) in
    counter := !counter + 1;
    r + 1
  end
(* The trampoline: a million mutual tail bounces, then a raise in
   tail position. The bounce buffer carries the pending exception
   back to the handler outside, flat in stack and arena. *)
let rec ping n = if n = 0 then raise (Done 7) else pong (n - 1)
and pong n = ping n
let rec loop f n = if n = 0 then raise (Done 8) else loop f (n - 1)
let () =
  p (try deep 5000 with E n -> n);
  p !counter;
  p (try ping 1000000 with Done n -> n);
  (* A raise through an unknown closure, and one in a partially
     applied tail loop. *)
  let f x y = if x = 0 then raise (Done y) else x + y in
  p (try (f 0) 9 with Done n -> n);
  let rec spin g n = if n = 0 then g 0 else spin g (n - 1) in
  p (try spin (fun n -> raise (Done (n + 10))) 100000 with Done n -> n);
  (* Over-application where the first part raises. The argument was
     already evaluated, as stock evaluates it, but nothing gets
     applied to the exception. *)
  let ran = ref 0 in
  let h x = raise (Done x) in
  p (try (h 11) (ran := 1; 2) with Done n -> n);
  p !ran;
  (* Loops: raise out of while and for, with the state left exactly
     where stock leaves it. *)
  let i = ref 0 in
  p (try while true do incr i; if !i = 1000 then raise (Done !i) done; 0
       with Done n -> n);
  p !i;
  let total = ref 0 in
  p (try
       for k = 1 to 100 do
         total := !total + k;
         if k = 10 then raise (Done k)
       done; 0
     with Done n -> n);
  p !total;
  (* A handler inside a tail loop: each iteration catches its own
     exception and keeps going, a hundred thousand times. A million
     exception blocks outgrow the backend 16MB arena, which the
     heap ruling still has to answer; stock reclaims them. *)
  let rec count n acc =
    if n = 0 then acc
    else count (n - 1) (acc + (try raise (Done 1) with Done d -> d))
  in
  p (count 100000 0);
  (* Nested handlers, and a raise in the handler itself. *)
  p (try (try raise (E 1) with E n -> raise (Done (n + 1))) with Done n -> n);
  p (try loop (fun x -> x) 100000 with Done n -> n)
