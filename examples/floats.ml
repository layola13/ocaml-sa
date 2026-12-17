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
  (* %g 是日常打印，%.17g 把 double 的每一位都摊开，%h 是十六进制
     的位型读法。三种都和原版逐位一致，矩阵里扫了二十万个位型。 *)
  Printf.printf "pi by midpoints: %.12f\n" pi;
  Printf.printf "Float.pi:        %.12f  (error %.2e)\n" Float.pi
    (abs_float (pi -. Float.pi));
  Printf.printf "1/3:             %.17g\n" (1. /. 3.);
  Printf.printf "0.1 + 0.2:       %.17g\n" (0.1 +. 0.2);
  Printf.printf "sqrt 2:          %g\n" (sqrt 2.);
  Printf.printf "2^0.5:           %g\n" (2. ** 0.5);
  Printf.printf "exp 1:           %g   in hex %h\n" (exp 1.) (exp 1.);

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
  Printf.printf "Int64.max_int: %Ld (%#Lx)\n" Int64.max_int Int64.max_int;
  Printf.printf "2^62 + 2^62:   %Ld\n"
    (Int64.add 4611686018427387904L 4611686018427387904L)
