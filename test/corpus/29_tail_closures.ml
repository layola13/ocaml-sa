let p n = print_int n; print_newline ()
(* Mutual tail recursion used to grow the stack. A million rounds of
   each shape now: mutual, mutual with several arguments, a call
   inside a self tail loop, an unknown closure on every round, and a
   partially applied function whose earlier argument gets prepended
   in the bounce buffer. Flat stack is only half the test; these
   loops also have to stay out of the 16MB arena. *)
let rec even n = if n = 0 then true else odd (n - 1)
and odd n = if n = 0 then false else even (n - 1)
let rec ping n a b = if n = 0 then a + b else pong (n - 1) (a + 1) b
and pong n a b = if n = 0 then a + b else ping (n - 1) a (b + 1)
let rec loop f n acc = if n = 0 then acc else loop f (n - 1) (f acc)
let rec addto base n acc = if n = 0 then base + acc else addto base (n - 1) (acc + 1)
let () =
  p (if even 1000000 then 1 else 0);
  p (ping 1000000 0 0);
  p (loop (fun x -> x + 1) 1000000 0);
  let cell = ref (fun n acc -> acc) in
  cell := (fun n acc -> if n = 0 then acc else !cell (n - 1) (acc + 1));
  p (!cell 1000000 0);
  let a = ref (fun n -> n) in
  let b = ref (fun n -> n) in
  a := (fun n -> if n = 0 then 1 else !b (n - 1));
  b := (fun n -> if n = 0 then 2 else !a (n - 1));
  p (!a 1000000);
  let f = addto 100 in
  p (f 1000000 0);
  (* non-tail recursion still uses the stack and returns through
     the trampoline without losing the pending work *)
  let rec fib n = if n < 2 then n else fib (n - 1) + fib (n - 2) in
  p (fib 20)
let () =
  (* a call on every round of a while loop: one argument scratch
     area per frame, because the backend never returns stack_alloc
     space until the epilogue *)
  let f = fun x -> x + 1 in
  let n = ref 0 in
  while !n < 1000000 do n := f !n done;
  p !n;
  let fs = ref [] in
  for i = 0 to 4 do fs := (fun () -> i) :: !fs done;
  let rec go = function [] -> () | g :: t -> p (g ()); go t in
  go !fs;
  let add a b c = a + b + c in
  p (add (add 1 2 3) (add 4 5 6) (add 7 8 9))
