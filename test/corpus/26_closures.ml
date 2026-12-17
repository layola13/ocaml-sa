let p n = print_int n; print_newline ()
let b v = p (if v then 1 else 0)
type box = { run : int -> int; name : string }
type act = Inc of (int -> int) | Const of int
let base = 100
let xs = [10; 20; 30]
let shared = ref 0
let bump () = incr shared; !shared
let total () = base + (match xs with a :: b :: c :: _ -> a + b + c | _ -> 0)
let () =
  (* functions close over earlier top-level values, refs by pointer *)
  p (total ()); p (bump ()); p (bump ()); p !shared;
  (* scalar capture, nested capture, shadowing *)
  let add n = fun x -> x + n in
  let add5 = add 5 and add7 = add 7 in
  p (add5 10); p (add7 10);
  let x = 1 in
  let f = fun () -> x in
  let x = 2 in
  p (f ()); p x;
  let outer a = let middle b = fun c -> a + b + c in middle in
  p ((outer 100 20) 3);
  (* heap capture and mutable aliasing: two closures, one cell *)
  let cell = ref 0 in
  let next = fun () -> incr cell; !cell in
  let peek = fun () -> !cell in
  p (next ()); p (next ()); p (peek ());
  let counter () = let n = ref 0 in (fun () -> incr n; !n) in
  let c1 = counter () and c2 = counter () in
  p (c1 ()); p (c1 ()); p (c2 ()); p (c1 ());
  let data = [1; 2; 3; 4] in
  let sum = fun () -> let rec go acc = function [] -> acc | h :: t -> go (acc + h) t in go 0 data in
  p (sum ());
  (* closures live in heap structures *)
  let fs = [(fun x -> x + 1); (fun x -> x * 2); (fun x -> x - 3)] in
  let rec run_all x = function [] -> () | f :: t -> p (f x); run_all x t in
  run_all 10 fs;
  let pair = ((fun x -> x + 1), (fun x -> x * 3)) in
  p ((fst pair) 4); p ((snd pair) 4);
  let bx = { run = (fun x -> x * x); name = "sq" } in
  p (bx.run 9); print_endline bx.name;
  let acts = [Inc (fun x -> x + 5); Const 7] in
  let rec do_acts = function
    | [] -> ()
    | Inc f :: t -> p (f 10); do_acts t
    | Const n :: t -> p n; do_acts t in
  do_acts acts;
  p (match Some (fun x -> x + 2) with Some f -> f 40 | None -> 0);
  let slot = ref (fun x -> x) in
  slot := (fun x -> x + 100);
  p (!slot 1);
  (* physical equality: same binding yes, fresh closures no *)
  let f = fun x -> x + 1 in
  let g = f in
  b (f == g); b (f == f);
  let h = fun x -> x + 1 in
  b (f == h);
  let mk () = fun x -> x + 1 in
  b (mk () == mk ())
