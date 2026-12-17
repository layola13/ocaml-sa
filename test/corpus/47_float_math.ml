let pf x = print_endline (string_of_float x)
let rec iter f = function [] -> () | x :: r -> f x; iter f r
let () =
 iter pf [sqrt 2.; sqrt 0.; sqrt (-1.); exp 1.; exp 0.; exp 709.; exp 710.;
          log 2.; log 1.; log 0.; log10 1000.; Float.log2 1024.;
          sin 1.; cos 1.; tan 1.; sin 0.; cos 0.; asin 0.5; acos 0.5;
          atan 1.; atan2 1. 2.; atan2 (-1.) (-2.); sinh 1.; cosh 1.; tanh 1.;
          tanh 100.; expm1 1.; log1p 1.; Float.hypot 3. 4.;
          2. ** 10.; 2. ** 0.5; 2.25 ** 1.5; 0. ** 0.; (-2.) ** 3.;
          (-2.) ** 2.; (-2.) ** 0.5; 10. ** 300.; 10. ** (-300.);
          1.0001 ** 10000.; 2. ** (-10.); (-8.) ** (1. /. 3.); 0. ** (-1.);
          (-0.) ** (-1.); (-0.) ** 3.; 1. ** nan; nan ** 0.];
 (* a numeric loop, the shape real programs take *)
 let rec newton x n = if n = 0 then x else newton (0.5 *. (x +. 2. /. x)) (n - 1) in
 pf (newton 1. 10);
 let a = Array.init 1000 (fun i -> sin (float_of_int i /. 100.)) in
 let s = ref 0. in
 for i = 0 to 999 do s := !s +. a.(i) done;
 pf !s
