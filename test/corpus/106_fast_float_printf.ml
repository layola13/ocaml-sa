(* The C float conversions through the literal-format fast path,
   mixed with the conversions that were already there, so a wrong
   argument word or a padding rule borrowed from integers shows up
   as wrong bytes. %F and %h stay generic and sit beside them. *)
let vals =
  [0.; -0.; 1.5; -1.5; 0.5; 999999.5; 0.0001; 0.00001; 1. /. 3.; 0.1;
   1e20; 1e-5; 1e308; 5e-324; infinity; neg_infinity;
   Int64.float_of_bits 0x7ff8000000000000L;
   Int64.float_of_bits 0xfff8000000000000L; 1234567.89; 0.075]

let () =
  List.iter
    (fun x ->
      print_endline
        (Printf.sprintf
           "[%.15g|%g|%f|%.3f|%e|%E|%G|%+g|% g|%10.3f|%-10g|%010.3f|%.0f|%.0g|%#g|%F|%h]"
           x x x x x x x x x x x x x x x x x);
      print_endline
        (Printf.sprintf "%s:%d:%.15g:%s:%c:%b" "model" 42 x "x" 'q' true))
    vals;
  let b = Buffer.create 64 in
  Printf.bprintf b "buf %.15g %010.3f" 0.075 (-1.5);
  print_endline (Buffer.contents b);
  Printf.printf "out %g %.3f\n" 2.5 0.125;
  Printf.eprintf "err %.15g\n" (1. /. 3.);
  (* string_of_float shares the exact digits now *)
  List.iter (fun x -> print_endline (string_of_float x)) vals;
  for i = 1 to 50 do
    print_endline (string_of_float (float_of_int i /. 7.))
  done
