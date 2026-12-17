let p n = print_int n; print_newline ()
let rec map f = function [] -> [] | x :: t -> f x :: map f t
let rec fold f acc = function [] -> acc | x :: t -> fold f (f acc x) t
let rec filter ok = function
  | [] -> []
  | x :: t -> if ok x then x :: filter ok t else filter ok t
let rec iter f = function [] -> () | x :: t -> f x; iter f t
let compose f g x = f (g x)
let flip f a b = f b a
let curry f a b = f (a, b)
let uncurry f (a, b) = f a b
let twice f x = f (f x)
let rec range n = if n = 0 then [] else n :: range (n - 1)
let () =
  iter p (map (fun x -> x * x) [1; 2; 3; 4]);
  p (fold (+) 0 (range 100));
  p (fold ( * ) 1 [1; 2; 3; 4; 5]);
  iter p (filter (fun x -> x mod 2 = 0) (range 10));
  p (compose (fun x -> x + 1) (fun x -> x * 2) 20);
  p (twice (fun x -> x * 3) 2);
  p (flip (-) 3 10);
  p (curry (fun (a, b) -> a - b) 10 3);
  p (uncurry (-) (10, 3));
  (* stdlib primitives as closures, applied and partially applied *)
  iter p (map String.length ["a"; "bb"; "ccc"; ""]);
  let len = String.length in p (len "komodo");
  let inc = (+) 1 in p (inc 41);
  iter p (map ((+) 10) [1; 2; 3]);
  p (fold max 0 [3; 9; 4; 7]);
  (* returning functions and pipelines built by hand *)
  let pipe f g h x = h (g (f x)) in
  p (pipe (fun x -> x + 1) (fun x -> x * 2) (fun x -> x - 3) 10);
  let make_adder n = (fun x -> x + n) in
  iter p (map (fun f -> f 100) (map make_adder [1; 2; 3]))
