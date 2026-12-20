(* Sized arithmetic without the box, expressions and local lets.
   A primitive's sized arguments generate as bits and a local let
   binds bits when every use takes bits; anything that can see a
   box's identity -- (==), Obj, Marshal, a store, a match, a user
   call -- keeps the box the old code built. This case locks the
   arithmetic corners inside chains (division by zero, min_int/-1,
   shift counts past the width, Int32 truncation, unsigned
   operations), evaluation order, and every escape shape beside
   the loops the optimisation exists for. *)
let order = ref []
let mark n v = order := n :: !order; v
let show64 s x = Printf.printf "%s=%Ld\n" s x
let show32 s x = Printf.printf "%s=%ld\n" s x

let () =
  (* Chains and literals, all three kinds. *)
  show64 "chain"
    Int64.(logand (add (mul 123456789L 987654321L) (sub 5L 9L)) 0xffffffffffffL);
  show64 "shifts"
    Int64.(logor (shift_left 1L 62) (shift_right_logical (-1L) 60));
  show64 "shift-past" Int64.(add (shift_left 3L 65) (shift_right (-64L) 100));
  show64 "divrem" Int64.(add (mul (div (-1000000L) 7L) 7L) (rem (-1000000L) 7L));
  show64 "divwrap" Int64.(div min_int (-1L));
  show64 "remwrap" Int64.(rem min_int (-1L));
  show64 "unsigned"
    Int64.(add (unsigned_div (-1L) 3L) (unsigned_rem (-1L) 3L));
  show64 "unary" Int64.(neg (abs (succ (pred (lognot 41L)))));
  show64 "minmax" Int64.(add (min 5L (-5L)) (max 5L (-5L)));
  show32 "i32chain"
    Int32.(add (mul 100000l 100000l) (shift_right_logical (-1l) 4));
  show32 "i32wrap" Int32.(div min_int (-1l));
  show32 "i32shift" Int32.(add (shift_left 1l 33) (shift_right (-128l) 35));
  show32 "i32unsigned" Int32.(unsigned_div (-1l) 7l);
  Printf.printf "native=%nd %nd\n"
    Nativeint.(add (mul 123456n 789n) (logand (-1n) 0xffn))
    Nativeint.(div min_int (-1n));
  Printf.printf "conv=%d %ld %Ld %nd %Ld %.3f %s\n"
    (Int64.to_int 0x123456789L) (Int64.to_int32 0x123456789L)
    (Int64.of_int32 (-5l)) (Int64.to_nativeint 42L)
    (Int64.of_int32 (-7l)) (Int64.to_float 12345L)
    (Int64.to_string (Int64.add 40L 2L));
  Printf.printf "cmp=%d %d %b %d bits=%Ld %.17g\n"
    (Int64.compare 5L 9L) (Int64.unsigned_compare (-1L) 1L)
    (Int64.equal (Int64.add 2L 3L) 5L) (Int32.compare (-1l) 1l)
    (Int64.bits_of_float 1.5) (Int64.float_of_bits (Int64.add (Int64.bits_of_float 2.5) 0L));
  Printf.printf "ofint=%Ld %ld ofstring=%Ld\n" (Int64.of_int (-99))
    (Int32.of_int 0x12345)
    (Int64.add (Int64.of_string "123456789012345") 1L);
  let dz s h =
    try show64 s (h ()) with Division_by_zero -> Printf.printf "%s=Division_by_zero\n" s
  in
  dz "divzero" (fun () -> Int64.(add 1L (div 5L (sub 3L 3L))));
  dz "remzero" (fun () -> Int64.(rem 5L 0L));
  (* Evaluation order: arguments right to left, through chains. *)
  let r =
    Int64.add (mark 1 (Int64.mul (mark 2 6L) (mark 3 7L))) (mark 4 100L)
  in
  let s = Int64.shift_left (mark 5 1L) (mark 6 10) in
  Printf.printf "order=%s r=%Ld s=%Ld\n"
    (String.concat "," (List.map string_of_int (List.rev !order))) r s

let () =
  (* The loops this exists for: a let used twice as bits, a ref
     carry that still holds a box, arrays of limbs and of Int64. *)
  let a = Array.init 13 (fun i -> (i * 1234567 + 89) land 0x3fffffff) in
  let b = Array.init 13 (fun i -> (i * 7654321 + 7) land 0x3fffffff) in
  let t = Array.make 27 0 in
  for i = 0 to 12 do
    let carry = ref 0L in
    let bi = Int64.of_int b.(i) in
    for j = 0 to 12 do
      let cur =
        Int64.add
          (Int64.add (Int64.of_int t.(i + j))
             (Int64.mul (Int64.of_int a.(j)) bi))
          !carry
      in
      t.(i + j) <- Int64.to_int (Int64.logand cur 0x3fffffffL);
      carry := Int64.shift_right_logical cur 30
    done;
    t.(i + 13) <- t.(i + 13) + Int64.to_int !carry
  done;
  Printf.printf "limbs=%s\n"
    (String.concat "," (List.map string_of_int (Array.to_list t)));
  let w = Array.init 64 (fun i -> Int32.of_int (i * 2654435761 land 0xffffffff)) in
  for i = 16 to 63 do
    let s0 =
      Int32.logxor
        (Int32.logxor (Int32.shift_right_logical w.(i - 15) 7)
           (Int32.shift_left w.(i - 15) 25))
        (Int32.shift_right_logical w.(i - 15) 3)
    in
    let s1 = Int32.add w.(i - 2) s0 in
    w.(i) <- Int32.add (Int32.add w.(i - 16) s1) w.(i - 7)
  done;
  Printf.printf "sha-ish=%ld %ld\n" w.(63) w.(40);
  (* Result positions of let, sequence and if inside a chain. *)
  let flag = ref 0 in
  let v =
    Int64.add
      (if !flag = 0 then (incr flag; Int64.mul 6L 7L) else 0L)
      (let y = Int64.of_int 10 in Int64.mul y y)
  in
  let v2 = Int64.mul (if false then 1L else 3L) (ignore (incr flag); 5L) in
  Printf.printf "positions=%Ld %Ld flag=%d\n" v v2 !flag

let () =
  (* A closure whose body only takes bits captures a copy; one
     that returns the value keeps the very box. *)
  let x = Int64.add 40L 2L in
  let g = fun () -> Int64.to_int (Int64.mul x 2L) in
  Printf.printf "closure-bits=%d %d\n" (g ()) (Int64.to_int x);
  let x = Int64.add 40L 2L in
  let g = fun () -> x in
  Printf.printf "closure-box=%b %Ld\n" (g () == x) (g ());
  (* Escapes: identity, Obj, Marshal, stores, patterns, user
     calls, polymorphic compare and hashing. *)
  let x = Int64.add 100L 23L in
  let tup = (x, x) in
  let arr = [| x; Int64.add x 1L |] in
  let cell = ref x in
  let ident v = v in
  Printf.printf "identity=%b %b %b %b %b\n" (x == x) (fst tup == snd tup)
    (arr.(0) == x) (!cell == x) (ident x == x);
  Printf.printf "obj=%d %d marshal=%Ld cmp=%d %b hash=%b\n"
    (Obj.tag (Obj.repr x)) (Obj.size (Obj.repr x))
    (Marshal.from_string (Marshal.to_string x []) 0)
    (compare x 200L) (x = 123L) (Hashtbl.hash x = Hashtbl.hash 123L);
  let matched =
    match x with 123L -> "yes" | 124L -> "no" | _ -> "other"
  in
  let y = 1L in
  Printf.printf "match=%s literal=%b %b\n" matched (y == y)
    ((fun () -> 9L) () == (fun () -> 9L) ());
  cell := Int64.add !cell 1L;
  arr.(1) <- Int64.mul arr.(1) 2L;
  Printf.printf "stores=%Ld %Ld\n" !cell arr.(1);
  (* Partial application and the name as a value stay closures. *)
  let add5 = Int64.add 5L in
  let total = List.fold_left Int64.add 0L [ 1L; 2L; 3L; 4000000000L ] in
  Printf.printf "partial=%Ld fold=%Ld map=%s\n" (add5 37L) total
    (String.concat "," (List.map Int64.to_string (List.map add5 [ 1L; 2L ])));
  (* An alias module and a user function returning Int64 feed a
     chain through one unbox each. *)
  let module I = Int64 in
  let twice v = Int64.add v v in
  Printf.printf "alias=%Ld call=%Ld\n" (I.add (I.mul 6L 7L) 1L)
    (Int64.add (twice 21L) (twice 100L));
  (* A long chain and a deep let nest, for the line budget. *)
  let acc = ref 0L in
  for i = 1 to 100000 do
    let cur = Int64.add !acc (Int64.mul (Int64.of_int i) 2654435761L) in
    acc := Int64.logxor cur (Int64.shift_right_logical cur 13)
  done;
  Printf.printf "loop=%Ld\n" !acc
