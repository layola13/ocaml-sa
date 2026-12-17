(* float_of_string, correctly rounded. Round trips through %.17g
   have to come back as the same bits, and hand-shaped decimals
   near ties and the subnormal boundary have to land where glibc
   strtod puts stock. *)
let () =
  let st = ref 0x2545f4914f6cdd1dL in
  let bad = ref 0 and n = ref 0 in
  for _ = 1 to 600 do
    st := Int64.add (Int64.mul !st 6364136223846793005L) 1442695040888963407L;
    let x = Int64.float_of_bits !st in
    (match classify_float x with
     | FP_nan | FP_infinite -> ()
     | _ ->
         incr n;
         if Int64.bits_of_float (float_of_string (Printf.sprintf "%.17g" x)) <> !st
         then incr bad)
  done;
  Printf.printf "round trips %d, wrong %d\n" !n !bad;
  List.iter
    (fun s ->
      Printf.printf "%s -> %s\n" s
        (try Printf.sprintf "%h" (float_of_string s)
         with Failure m -> "Failure " ^ m))
    [ "0.1"; "0.30000000000000004"; "1_000.5"; "0x1.8p1"; "0X1P-2"; "inf";
      "-infinity"; "nan"; "-nan"; "+1.5"; ".5"; "5."; "5e"; "e5"; "";
      " 1.5"; "1.5 "; "1e999"; "1e-999"; "0x1.fffffffffffff8p0";
      "0x1p1024"; "-0"; "0e999"; "2.5e-324"; "2.4703282292062327e-324";
      "2.4703282292062328e-324"; "4.9406564584124654e-324";
      "1.7976931348623157e308"; "1.7976931348623159e308";
      "0.5"; "0.500000000000000055511151231257827021181583404541015625";
      "0.500000000000000055511151231257827021181583404541015626";
      "9007199254740993"; "9007199254740992.5"; "1e23"; "1e-23";
      "3.141592653589793238462643383279502884197169399375105820974944";
      "123456789012345678901234567890.5"; "0x0.0000000000001p-1022";
      "0x1.fffffffffffffp1023"; "0x1.fffffffffffff8p1023"; "1.5e3_0";
      "nan(1)"; "infinityy"; "0.000001"; "1000000.5"; "-2.5e-10" ];
  Printf.printf "%s %s\n"
    (match float_of_string_opt "2.5" with Some x -> string_of_float x | None -> "none")
    (match float_of_string_opt "junk" with Some _ -> "some" | None -> "none")
