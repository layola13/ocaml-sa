(* The sized integer parsers on their own, plus Float.of_string.

   These arrived with Scanf, because the vendored scanf.ml declares
   caml_int32_of_string and its siblings as externals, but they are
   the same functions the module names reach, so the edges belong in
   a file that does not need a scanner to explain them. The rules
   are the stock runtime's: plain decimal stops at the signed range,
   an unsigned spelling (0x, 0o, 0b, 0u) reaches the full width and
   wraps, a minus in front of an unsigned spelling is tolerated the
   same way, and a digit string long enough to wrap a 64-bit word
   fails instead of coming back into range. *)

external caml_int64_of_string : string -> int64 = "caml_int64_of_string"
external caml_int_of_string : string -> int = "caml_int_of_string"
external caml_float_of_string : string -> float = "caml_float_of_string"

let t label f =
  Printf.printf "%-30s = %s\n" label
    (try f () with Failure m -> "Failure " ^ m)

let () =
  List.iter
    (fun s -> t ("Int64 " ^ String.escaped s) (fun () ->
         Int64.to_string (Int64.of_string s)))
    [ "0"; "42"; "-42"; "+42"; "9223372036854775807";
      "-9223372036854775808"; "9223372036854775808";
      "-9223372036854775809"; "0xffffffffffffffff";
      "-0xffffffffffffffff"; "0x10000000000000000"; "0X2A"; "0o777";
      "0O777"; "0b101"; "0B101"; "0u18446744073709551615";
      "0u18446744073709551616"; "0U42"; "1_000_000"; "42__"; "_42";
      "0x_42"; "0x42_"; ""; "-"; "+"; "0x"; " 42"; "42 "; "42x";
      "42\000"; "0b2"; "0o8"; "0xg"; "18446744073709551616";
      "99999999999999999999999999"; "-0"; "007" ];
  List.iter
    (fun s -> t ("Int32 " ^ String.escaped s) (fun () ->
         Int32.to_string (Int32.of_string s)))
    [ "2147483647"; "-2147483648"; "2147483648"; "-2147483649";
      "0xffffffff"; "-0xffffffff"; "0x100000000"; "0u4294967295";
      "0u4294967296"; "0b11111111111111111111111111111111";
      "0b100000000000000000000000000000000" ];
  List.iter
    (fun s -> t ("Nativeint " ^ String.escaped s) (fun () ->
         Nativeint.to_string (Nativeint.of_string s)))
    [ "-42"; "9223372036854775807"; "9223372036854775808";
      "0xffffffffffffffff"; "0x10000000000000000" ]

let () =
  let opt show = function None -> "None" | Some x -> "Some " ^ show x in
  t "Int64.of_string_opt" (fun () ->
      opt Int64.to_string (Int64.of_string_opt "0x2a") ^ " "
      ^ opt Int64.to_string (Int64.of_string_opt "junk"));
  t "Int32.of_string_opt" (fun () ->
      opt Int32.to_string (Int32.of_string_opt "-1") ^ " "
      ^ opt Int32.to_string (Int32.of_string_opt "2147483648"));
  t "Nativeint.of_string_opt" (fun () ->
      opt Nativeint.to_string (Nativeint.of_string_opt "7") ^ " "
      ^ opt Nativeint.to_string (Nativeint.of_string_opt ""));
  (* Float.of_string was still refusing with a message from before
     the exact parser existed. It is float_of_string, bits and all. *)
  t "Float.of_string 0.1" (fun () ->
      Printf.sprintf "%.17g %h" (Float.of_string "0.1")
        (Float.of_string "0.1"));
  t "Float.of_string junk" (fun () -> string_of_float (Float.of_string "junk"));
  t "Float.of_string_opt" (fun () ->
      opt string_of_float (Float.of_string_opt "2.5") ^ " "
      ^ opt string_of_float (Float.of_string_opt "junk"));
  (* Declaring the externals by hand reaches the same runtime
     functions the vendored sources use. *)
  t "external caml_int64" (fun () ->
      Int64.to_string (caml_int64_of_string "0xffffffffffffffff"));
  t "external caml_int" (fun () -> string_of_int (caml_int_of_string "0x2a"));
  t "external caml_float" (fun () ->
      Printf.sprintf "%h" (caml_float_of_string "0.1"));
  (* Round trips at the edges, through Printf's own spellings. *)
  t "round trip %Ld" (fun () ->
      String.concat " "
        (List.map
           (fun x ->
             string_of_bool
               (Int64.of_string (Printf.sprintf "%Ld" x) = x))
           [ 0L; 1L; -1L; Int64.max_int; Int64.min_int ]));
  t "round trip %Lx" (fun () ->
      String.concat " "
        (List.map
           (fun x ->
             string_of_bool
               (Int64.of_string (Printf.sprintf "0x%Lx" x) = x))
           [ 0L; -1L; Int64.min_int; 0xdeadbeefcafeL ]))
