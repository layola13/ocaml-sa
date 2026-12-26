(* Directed float-unbox probes: every line must match stock 4.14.1. *)
let p fmt = Printf.printf fmt
let () =
  (* NaN / negative zero / infinities through raw chains *)
  let nan = 0.0 /. 0.0 in
  let nz = -0.0 in
  p "nan: %b %b %b %b %.17g\n" (nan = nan) (nan <> nan) (nan < 1.0)
    (Float.is_nan (nan +. 1.0)) (1.0 /. nz);
  p "nz: %.17g %b %b %Ld %Ld\n" (nz +. 0.0) (nz = 0.0) (Float.sign_bit nz)
    (Int64.bits_of_float nz) (Int64.bits_of_float (nz *. -1.0));
  p "cmp: %d %d %d %d %b %b\n" (compare nan 1.0) (compare 1.0 nan)
    (compare nz 0.0) (compare 2.5 2.5) (min nan 1.0 = 1.0)
    (Float.is_nan (Float.min nan 1.0));
  p "minmax: %.17g %.17g %.17g %.17g\n" (min 1.0 nan) (max nan 1.0)
    (Float.min_num nan 1.0) (Float.max_num 1.0 nan);
  p "classify: %s %s %s\n"
    (match classify_float nan with FP_nan -> "nan" | _ -> "?")
    (match classify_float nz with FP_zero -> "zero" | _ -> "?")
    (match classify_float 1e-320 with FP_subnormal -> "sub" | _ -> "?");
  (* local float lets: chain, if, let, sequence *)
  let x = 1.5 *. 2.0 +. 0.25 in
  let y = if x > 3.0 then x /. 2.0 else -.x in
  let z = (let t = y *. y in t -. 1.0) in
  p "lets: %.17g %.17g %.17g\n" x y z;
  (* ref accumulator, contents spelling, ordinary deref escape *)
  let s = ref 0.0 in
  for i = 1 to 100 do s := !s +. float_of_int i *. 0.5 done;
  s.contents <- s.contents +. 1.0;
  p "acc: %.17g %.17g\n" !s s.contents;
  (* assign RHS raises: cell keeps the old value, handler reads it *)
  let s2 = ref 3.25 in
  (try s2 := !s2 +. (raise (Failure "boom")) with Failure _ -> ());
  p "exn-assign: %.17g\n" !s2;
  (* evaluation order: right operand first *)
  let log = ref [] in
  let tap n v = log := n :: !log; v in
  let s3 = ref 0.0 in
  s3 := tap 1 !s3 +. tap 2 10.0;
  p "order: %s %.17g\n"
    (String.concat "," (List.map string_of_int (List.rev !log))) !s3;
  (* escaping refs keep their cell: alias, closure, list, return *)
  let e = ref 1.0 in
  let alias = e in
  alias := 2.5;
  let bump () = e := !e +. 1.0 in
  bump (); bump ();
  let cells = [ e; ref 9.0 ] in
  p "escape: %.17g %.17g\n" !e !(List.hd cells);
  (* closure capturing a raw float let *)
  let c = 2.5 *. 4.0 in
  let f v = v +. c in
  p "capture: %.17g %.17g\n" (f 1.0) (f 2.0);
  (* float arrays: get/set, unsafe, bounds, polymorphic read *)
  let a = Array.init 5 (fun i -> float_of_int i *. 1.5) in
  a.(2) <- a.(2) +. 100.0;
  Array.unsafe_set a 3 (Array.unsafe_get a 3 *. 2.0);
  let poly_get arr i = arr.(i) in
  p "arr: %.17g %.17g %.17g\n" a.(2) a.(3) (poly_get a 4 +. 0.5);
  (try ignore (a.(5) +. 1.0) with Invalid_argument m -> p "oob: %s\n" m);
  (try a.(9) <- 1.0 with Invalid_argument m -> p "oob-set: %s\n" m);
  (* all-float record *)
  let module M = struct type r = { mutable x : float; y : float } end in
  let r = { M.x = 1.25; y = 2.5 } in
  r.M.x <- r.M.x *. r.M.y;
  let r2 = { r with M.y = r.M.x +. 1.0 } in
  p "record: %.17g %.17g\n" r.M.x r2.M.y;
  (* Float module + sized bits round trip *)
  p "floatmod: %.17g %.17g %Ld %.17g\n" (Float.add 1.5 2.25)
    (Float.sqrt 2.0) (Int64.bits_of_float 1.5)
    (Int64.float_of_bits (Int64.add (Int64.bits_of_float 1.5) 1L));
  p "sized: %Ld %.17g\n" (Int64.bits_of_float (3.5 *. 2.0))
    (Int64.float_of_bits 4611686018427387904L);
  (* while condition on raw compare *)
  let w = ref 0.0 in
  while !w < 10.0 do w := !w +. 3.0 done;
  p "while: %.17g\n" !w;
  (* GC pressure while accumulating: allocation churn + live data *)
  let keep = Array.init 200 (fun i -> String.make 64 (Char.chr (65 + i mod 26))) in
  let g = ref 0.0 in
  for i = 1 to 20000 do
    let junk = [ string_of_int i; String.make (i mod 97) 'x' ] in
    g := !g +. a.(i mod 5) *. float_of_int (List.length junk)
  done;
  Gc.minor ();
  p "gc: %.17g %d %c\n" !g (String.length keep.(7)) keep.(7).[0];
  (* shadowed refs and nested lets *)
  let s = ref 100.0 in
  let inner =
    let s = ref 1.0 in
    s := !s +. 2.0;
    !s
  in
  p "shadow: %.17g %.17g\n" !s inner;
  (* tail-recursive float accumulator (boxed at the boundary) *)
  let rec loop n acc =
    if n = 0 then acc else loop (n - 1) (acc +. a.(n mod 5) *. 0.25)
  in
  p "tail: %.17g\n" (loop 10000 0.0)
