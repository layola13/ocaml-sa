(* Past 2GB, where a 32-bit offset would fall over. The file is
   sparse and the program removes it before finishing, since the
   tree comparison has better things to do than hash three
   gigabytes of zeros twice; what gets printed is the positions and
   the bytes at the far end. *)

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
  let oc = open_out_bin "huge" in
  LargeFile.seek_out oc 3000000000L;
  show "pos out there" (fun () -> Int64.to_string (LargeFile.pos_out oc));
  output_string oc "end";
  flush oc;
  show "length" (fun () -> Int64.to_string (LargeFile.out_channel_length oc)
                           ^ " plain " ^ string_of_int (out_channel_length oc));
  LargeFile.seek_out oc 4294967296L;
  output_char oc '!';
  close_out oc;
  let ic = open_in_bin "huge" in
  show "in length" (fun () -> Int64.to_string (LargeFile.in_channel_length ic));
  LargeFile.seek_in ic 2999999999L;
  show "around 3e9" (fun () -> "[" ^ String.escaped (really_input_string ic 5)
                               ^ "] pos " ^ Int64.to_string (LargeFile.pos_in ic)
                               ^ " plain " ^ string_of_int (pos_in ic));
  LargeFile.seek_in ic 4294967296L;
  show "last byte" (fun () -> String.make 1 (input_char ic));
  show "past it" (fun () -> string_of_int (input_byte ic));
  seek_in ic 0;
  show "hole reads zero" (fun () -> string_of_int (input_byte ic));
  show "seek -5L" (fun () -> LargeFile.seek_in ic (-5L); "ok");
  show "seek -1L" (fun () -> LargeFile.seek_in ic (-1L);
                             "ok, pos " ^ Int64.to_string (LargeFile.pos_in ic));
  close_in ic;
  Sys.remove "huge";
  print_endline ("removed " ^ string_of_bool (not (Sys.file_exists "huge")))
