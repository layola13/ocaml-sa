let pf x = print_endline (string_of_float x)
let pb b = print_endline (if b then "true" else "false")
let pi n = print_int n; print_newline ()
let () =
 pf (1.5 +. 2.25); pf (1.5 -. 2.25); pf (1.5 *. 2.25); pf (1.5 /. 2.25);
 pf (-. 1.5); pf (~+. 1.5); pf (abs_float (-0.)); pf (-0.); pf 0.;
 pf (0.1 +. 0.2); pf (1e308 *. 10.); pf (1. /. 0.); pf (-1. /. 0.); pf (0. /. 0.);
 pi (truncate (-1.9)); pi (int_of_float 1.9); pi (int_of_float (-1.9)); pi (int_of_float nan);
 pi (int_of_float infinity); pi (int_of_float 1e30); pi (int_of_float (-1e30));
 pi (int_of_float 4611686018427387904.); pi (int_of_float (-4611686018427387904.));
 pf (float_of_int max_int); pf (float_of_int min_int); pf (float (-3));
 pb (nan = nan); pb (nan <> nan); pb (nan < 1.); pb (1. < nan); pb (nan <= nan);
 pi (compare nan 1.); pi (compare 1. nan); pi (compare nan nan);
 pi (compare nan neg_infinity); pi (compare (-0.) 0.); pb (-0. = 0.);
 let x = nan in pb (x = x); pb (x == x); pi (compare x x);
 pb (1.5 == 1.5); let y = 1.5 in pb (y == y);
 pf (min nan 1.); pf (min 1. nan); pf (max nan 1.); pf (max 1. nan);
 pf (Float.min nan 1.); pf (Float.min_num nan 1.); pf (Float.max_num 1. nan);
 pf (Float.min (-0.) 0.); pf (Float.max (-0.) 0.);
 pf epsilon_float; pf min_float; pf max_float; pf Float.pi;
 print_float 1.5; print_newline ();
 let classify x = match classify_float x with
   | FP_normal -> "normal" | FP_subnormal -> "sub" | FP_zero -> "zero"
   | FP_infinite -> "inf" | FP_nan -> "nan" in
 let rec iter f = function [] -> () | x :: r -> f x; iter f r in
 iter (fun x -> print_endline (classify x)) [1.; 5e-324; 0.; infinity; nan];
 iter pf [floor (-1.5); ceil (-1.5); floor 1.5; ceil 1.5; 
          Float.trunc 1.9; Float.round 2.5; Float.round (-2.5);
          Float.round 2.4999999999999996; copysign 3. (-1.); copysign (-3.) 0.;
          mod_float (-7.) 3.; mod_float 7. (-3.); mod_float 1e30 3.;
          mod_float 5. 0.; mod_float infinity 3.; mod_float 3. infinity;
          mod_float 5.5 2.; ldexp 0.75 4; ldexp 1. (-1074); ldexp 1. 1023;
          ldexp 1.5 2000; ldexp 1.5 (-2000)];
 let m, e = frexp 12. in pf m; pi e;
 let m, e = frexp 0. in pf m; pi e;
 let m, e = frexp 5e-324 in pf m; pi e;
 let m, e = frexp (-3.) in pf m; pi e;
 let fr, i = modf 3.7 in pf fr; pf i;
 let fr, i = modf (-3.7) in pf fr; pf i;
 let fr, i = modf infinity in pf fr; pf i;
 pb (Float.is_nan nan); pb (Float.is_infinite infinity); pb (Float.is_finite 1.);
 pb (Float.is_integer 2.); pb (Float.is_integer 2.5); pb (Float.sign_bit (-0.));
 print_endline (match 1.5 with 1.5 -> "y" | _ -> "n");
 print_endline (match -0. with 0. -> "z" | _ -> "n");
 print_endline (match nan with 0. -> "z" | _ -> "other");
 (* closures and higher order over floats *)
 let add x y = x +. y in pf (add 1. 2.); pf ((add 1.) 2.);
 let rec sum n acc = if n = 0 then acc else sum (n - 1) (acc +. float_of_int n) in
 pf (sum 100000 0.);
 let r = ref 1.5 in r := !r *. 2.; pf !r;
 let exception E of float in
 (try raise (E 2.5) with E x -> pf x)
