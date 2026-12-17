let pf x = print_endline (string_of_float x)
let rec iter f = function [] -> () | x :: r -> f x; iter f r
let () =
 iter pf [1.; 1.5; 0.1; 1e20; 1e21; 1e-4; 1e-5; 123456789012.;
          1234567890123.; 1. /. 3.; 2. /. 3.; nan; -. nan; infinity;
          neg_infinity; 5e-324; 1.7976931348623157e308; 100000.; 1000000.;
          0.0001; 0.00001; 123.456e15; 9.999999999995e10; 1.000000000005;
          2.5e-10; -0.; 0.; 1234567890125.; 9999999999995.; 0.5; 0.25;
          3.141592653589793; 2.718281828459045; 1e-323; 1e-310; 123.0;
          1e11; 1e12; 999999999999.; 99999999999.99; 0.000123456789012345];
 (* powers of two across the range *)
 let rec go n = if n > 1023 then () else (pf (ldexp 1.5 n); go (n + 97)) in
 go (-1074);
 let rec go2 n = if n > 308 then () else (pf (10. ** float_of_int n); go2 (n + 37)) in
 go2 (-308)
