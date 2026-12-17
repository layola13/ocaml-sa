(* 浮点：数值积分顺便看精度。
   string_of_float 走的是精确十进制展开，和原版 4.14.1 逐位一致，
   不是近似打印；1/3 那行可以自己数。 *)

let integrate f a b n =
  let h = (b -. a) /. float_of_int n in
  let acc = ref 0. in
  for i = 0 to n - 1 do
    acc := !acc +. f (a +. (float_of_int i +. 0.5) *. h)
  done;
  !acc *. h

let () =
  (* 4 / (1 + x^2) 在 [0,1] 上的积分是 pi。 *)
  let pi = integrate (fun x -> 4. /. (1. +. x *. x)) 0. 1. 100000 in
  print_endline ("pi by midpoints: " ^ string_of_float pi);
  print_endline ("Float.pi:        " ^ string_of_float Float.pi);
  print_endline ("1/3:             " ^ string_of_float (1. /. 3.));
  print_endline ("0.1 + 0.2:       " ^ string_of_float (0.1 +. 0.2));
  print_endline ("sqrt 2:          " ^ string_of_float (sqrt 2.));
  print_endline ("2^0.5:           " ^ string_of_float (2. ** 0.5));
  print_endline ("exp 1:           " ^ string_of_float (exp 1.));

  let show name x =
    print_endline
      (name ^ " = " ^ string_of_float x ^ " ("
      ^ (match classify_float x with
         | FP_normal -> "normal"
         | FP_subnormal -> "subnormal"
         | FP_zero -> "zero"
         | FP_infinite -> "infinite"
         | FP_nan -> "nan")
      ^ ")")
  in
  show "1/0" (1. /. 0.);
  show "-1/0" (-1. /. 0.);
  show "0/0" (0. /. 0.);
  show "smallest" 5e-324;
  show "largest" max_float;

  (* 定宽整数也在：Int64 是整整 64 位，63 位的 int 装不下的它装得下。 *)
  print_endline ("Int64.max_int: " ^ Int64.to_string Int64.max_int);
  print_endline
    ("2^62 + 2^62:   "
    ^ Int64.to_string (Int64.add 4611686018427387904L 4611686018427387904L))
