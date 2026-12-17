(* The int_of_string grammar at its edges: bases, underscores in
   every position anyone might put one, signs, and the overflow
   boundary in decimal and hex, where hex quietly allows the full
   unsigned width. bool_of_string is the same story in miniature. *)

let show label f =
  print_endline
    (label ^ " "
     ^ (try f () with
        | Sys_error s -> "Sys_error [" ^ String.escaped s ^ "]"
        | End_of_file -> "End_of_file"
        | Invalid_argument s -> "Invalid_argument [" ^ s ^ "]"
        | Failure s -> "Failure [" ^ s ^ "]"
        | Not_found -> "Not_found"
        | Sys_blocked_io -> "Sys_blocked_io"))

let () =
  List.iter
    (fun s ->
       show ("int [" ^ String.escaped s ^ "]")
         (fun () -> string_of_int (int_of_string s)
                    ^ " opt " ^ (match int_of_string_opt s with
                                  | None -> "None"
                                  | Some n -> "Some " ^ string_of_int n)))
    [ "0"; "-0"; "+0"; "007"; "42"; "-42"; "+42"; "0x0"; "0XFF"; "0xff";
      "-0xff"; "+0x10"; "0o17"; "0O17"; "0b101"; "0B101"; "-0b101";
      "1_000_000"; "0x_ff"; "0x__ff"; "_1"; "1_"; "1__2"; "0_1";
      ""; "-"; "+"; "0x"; "0x_"; " 1"; "1 "; "1.0"; "0xG"; "0b2";
      "0o8"; "12a"; "--1"; "+-1"; "0xx1"; "\t1"; "1\n";
      "4611686018427387903"; "4611686018427387904";
      "-4611686018427387904"; "-4611686018427387905";
      "0x3fffffffffffffff"; "0x4000000000000000"; "-0x4000000000000000";
      "0x7fffffffffffffff"; "0x8000000000000000"; "0xffffffffffffffff";
      "0x10000000000000000"; "-0x8000000000000000";
      "99999999999999999999999"; "0b111111111111111111111111111111";
      "0o777777777777777777777"; "18446744073709551615" ];
  List.iter
    (fun s ->
       show ("bool [" ^ s ^ "]")
         (fun () -> string_of_bool (bool_of_string s)
                    ^ " opt " ^ (match bool_of_string_opt s with
                                  | None -> "None"
                                  | Some b -> "Some " ^ string_of_bool b)))
    [ "true"; "false"; "True"; "1"; ""; "true "; "TRUE" ]
