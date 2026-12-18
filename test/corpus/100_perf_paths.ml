(* The TUI performance paths, refereed by stock: the float fast
   path and its exact fallback at the boundary between them, the
   plain Printf shapes the compiler sends straight through beside
   the ones it still declines, and a fragmented heap the carve
   block has to keep usable. Speed is measured elsewhere; what
   lives here is that none of it changed an answer. *)

let p s = Printf.printf "[%s]\n" s

let () =
  (* Floats. The boundary cases are the point: 2^53 itself is exact
     and one more is not, 10^22 is exact and 10^23 is not, trailing
     zeros belong to the exponent rather than the mantissa, and
     ties and subnormals still go through the big integer. *)
  List.iter
    (fun s ->
      Printf.printf "%s %s\n" s
        (try Int64.to_string (Int64.bits_of_float (float_of_string s))
         with Failure m -> "F:" ^ m))
    [ "0.05"; "1.25"; "0.000003"; "128000"; "1700000000.123";
      "9007199254740992"; "9007199254740993"; "9007199254740991";
      "90071992547409920"; "1e22"; "1e23"; "1e-22"; "1e-23";
      "1234567890123456e22"; "1234567890123456e-22"; "9999999999999999";
      "1.2500000000000000000"; "0.0000000000000000000001";
      "0.00000000000000000000001"; "123000000000000000000";
      "123000000000000000000.5"; "-0.0"; "0e999"; "1e308"; "1e-323";
      "4.9e-324"; "2.5e-324"; "1_000.5"; "_1.5"; "  1.5"; "+0.05";
      ".5"; "5."; "0x1.8p1"; "inf"; "-INF"; "Infinity"; "nan";
      "0.1234567890123456789"; "3.141592653589793238462643383279";
      "0.500000000000000055511151231257827021181583404541015625";
      "0.500000000000000055511151231257827021181583404541015626";
      "4503599627370496.5"; "4503599627370497.5"; "1e999"; "junk";
      "1.5e"; ""; "1.5 " ];
  (* A few thousand short decimals, the shape a price catalog is
     made of, folded into one checksum of their bits. *)
  let acc = ref 0L in
  for i = 0 to 4000 do
    let s =
      Printf.sprintf "%d.%03de%d" (i * 37 mod 100000) (i * 91 mod 1000)
        (i mod 45 - 22)
    in
    acc := Int64.logxor !acc (Int64.bits_of_float (float_of_string s));
    let s = Printf.sprintf "0.%06d" (i * 7919 mod 1000000) in
    acc := Int64.logxor !acc (Int64.bits_of_float (float_of_string s))
  done;
  Printf.printf "float checksum %s\n" (Int64.to_string !acc);
  let st = ref 0x2545f4914f6cdd1dL in
  let bad = ref 0 and n = ref 0 in
  for _ = 1 to 800 do
    st := Int64.add (Int64.mul !st 6364136223846793005L) 1442695040888963407L;
    let x = Int64.float_of_bits !st in
    (match classify_float x with
     | FP_nan | FP_infinite -> ()
     | _ ->
         incr n;
         if Int64.bits_of_float (float_of_string (Printf.sprintf "%.17g" x)) <> !st
         then incr bad)
  done;
  Printf.printf "round trips %d wrong %d\n" !n !bad;

  (* Printf, direct shapes first. *)
  p (Printf.sprintf "\027[%d;%dH" 3 160);
  p (Printf.sprintf "%d %i %d %d" 0 (-1) min_int max_int);
  p (Printf.sprintf "%u %u %u" 0 (-1) min_int);
  p (Printf.sprintf "%x %X %#x %#X %#x %x" 255 255 255 255 0 (-1));
  p (Printf.sprintf "%o %#o %#o %#o %o" 64 64 8 0 (-1));
  p (Printf.sprintf "%+d %+d % d % d %+d" 3 (-3) 3 (-3) 0);
  p (Printf.sprintf "%02d|%5d|%-5d|%05d|%05d|%+05d|% 05d|%#07x|%#07x|%-05d|%0d|%-d|%00d"
       3 3 3 3 (-3) 3 3 255 0 3 3 3 3);
  p (Printf.sprintf "%5s|%-5s|%05s|%2s|%s|%5b|%-6b|%b %b"
       "ab" "ab" "ab" "abcd" "" true false true false);
  p (Printf.sprintf "%c%c %% %d%%" 'a' '\255' 50);
  p (Printf.sprintf "no args");
  p (Printf.sprintf "%100d|" 7);
  p (Printf.sprintf "%-100s|" "x");
  p (Printf.sprintf "#%02x%02x%02x" 0 128 255);
  (* Declined shapes keep the official path. *)
  p (Printf.sprintf "%.3f %S %#d %.3d %Ld %g %C" 3.14159 "a\"b\n" 1234567 5
       1234567890123L 0.0000123 'x');
  p (Printf.sprintf "%*d %.*f" 6 3 2 3.14159);
  p (Printf.sprintf "%a %t" (fun () s -> s) "hi" (fun () -> "yo"));
  let f = Printf.sprintf "%d-%s" in p (f 1 "partial");
  let g fmt = Printf.sprintf fmt 9 in p (g "v=%d");
  let log = ref [] in
  let t n v = log := n :: !log; v in
  p (Printf.sprintf "%d %s %d" (t 1 1) (t 2 "m") (t 3 3));
  Printf.printf "order %s\n"
    (String.concat "," (List.map string_of_int (List.rev !log)));
  Printf.printf "printf %d %s\n%!" 42 "out";
  Printf.fprintf stdout "fprintf %02d\n%!" 4;
  let b = Buffer.create 16 in
  Buffer.add_string b "pre:";
  Printf.bprintf b "%d-%s-%02x" 1 "buf" 255;
  Printf.bprintf b "|%.1f" 2.5;
  p (Buffer.contents b);
  let rec loop n = if n = 0 then Printf.sprintf "done %d" n else loop (n - 1) in
  p (loop 50000);
  Printf.printf "%d\n" (String.length (Printf.sprintf "%s" (String.make 100000 'y')));

  (* A fragmented heap: keep every other string of a spread of
     sizes, collect, then churn small blocks and the odd large one
     through the holes. The checksum and the survivors are the
     reading; a carve block that overlapped anything would show up
     in both. *)
  let keep = Array.init 4000 (fun i -> String.make (16 + i mod 251) (Char.chr (97 + i mod 26))) in
  for i = 0 to 3999 do if i mod 2 = 0 then keep.(i) <- "" done;
  Gc.full_major ();
  let sum = ref 0 in
  for i = 0 to 60000 do
    let x = Some (i, string_of_int i, [| i; i + 1 |]) in
    (match x with
     | Some (a, s, arr) -> sum := !sum + (a land 7) + String.length s + arr.(1) mod 5
     | None -> ());
    if i mod 5000 = 0 then begin
      let big = String.make (50000 + i) 'z' in
      sum := !sum + String.length big mod 13;
      Gc.minor ()
    end
  done;
  Gc.full_major ();
  let alive = ref 0 in
  Array.iteri
    (fun i s ->
      if i mod 2 = 1 then begin
        if String.length s <> 16 + i mod 251 then failwith "survivor length";
        if s.[0] <> Char.chr (97 + i mod 26) then failwith "survivor content";
        incr alive
      end)
    keep;
  Printf.printf "fragmented sum %d alive %d %s\n" !sum !alive keep.(3999)
