(* Stock checks lseek's answer against the target, and a failed
   lseek answers -1, so seeking to -1 fakes success on files and
   pipes alike while -5 is an honest Invalid argument. The channel
   then carries on from wherever the descriptor really is, with a
   position that counts from -1. /dev/null answers 0 to every seek,
   which is its own small comedy. We keep all of it rather than
   fixing any of it into a difference. *)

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
  (* /dev/null goes first on purpose. Its lseek answers 0 without
     failing, so stock raises whatever errno was lying around --
     Illegal seek from the startup lseek on a pipe, but Invalid
     argument if a seek to -5 failed earlier in the same process,
     which an earlier draft of this case demonstrated. A fresh
     process is the only version of the question with one answer,
     and ours says Illegal seek there too. *)
  let ic = open_in_bin "/dev/null" in
  show "null seek 0" (fun () -> seek_in ic 0; "ok");
  show "null seek 5" (fun () -> seek_in ic 5; "ok, pos " ^ string_of_int (pos_in ic));
  show "null length" (fun () -> string_of_int (in_channel_length ic));
  show "null read" (fun () -> string_of_int (input_byte ic));
  close_in ic;
  let oc = open_out_bin "/dev/null" in
  output_string oc "gone"; flush oc;
  show "null out pos" (fun () -> string_of_int (pos_out oc));
  show "null out length" (fun () -> string_of_int (out_channel_length oc));
  show "null out seek 5" (fun () -> seek_out oc 5; "ok, pos " ^ string_of_int (pos_out oc));
  close_out oc;
  let oc = open_out_bin "f" in output_string oc "0123456789"; close_out oc;
  let ic = open_in_bin "f" in
  show "read 4" (fun () -> really_input_string ic 4);
  show "seek_in -1" (fun () -> seek_in ic (-1); "ok, pos " ^ string_of_int (pos_in ic));
  show "read after -1" (fun () -> "[" ^ really_input_string ic 3 ^ "] pos "
                                  ^ string_of_int (pos_in ic));
  show "seek_in -5" (fun () -> seek_in ic (-5); "ok");
  show "pos after -5" (fun () -> string_of_int (pos_in ic));
  show "read after -5" (fun () -> "[" ^ really_input_string ic 2 ^ "] pos "
                                  ^ string_of_int (pos_in ic));
  close_in ic;
  let ic = open_in_bin "f" in
  show "fresh seek_in -1" (fun () -> seek_in ic (-1); "ok, pos " ^ string_of_int (pos_in ic));
  show "fresh read" (fun () -> "[" ^ really_input_string ic 10 ^ "] pos "
                               ^ string_of_int (pos_in ic));
  close_in ic;
  let oc = open_out_gen [Open_wronly; Open_binary] 0o666 "f" in
  output_string oc "AB"; flush oc;
  show "seek_out -1" (fun () -> seek_out oc (-1); "ok, pos " ^ string_of_int (pos_out oc));
  output_string oc "CD"; flush oc;
  show "pos after write" (fun () -> string_of_int (pos_out oc));
  show "seek_out -5" (fun () -> seek_out oc (-5); "ok");
  show "pos after -5" (fun () -> string_of_int (pos_out oc));
  close_out oc;
  (* stdin, fed both ways by the variants. *)
  show "stdin read 2" (fun () -> really_input_string stdin 2 ^ " pos "
                                 ^ string_of_int (pos_in stdin));
  show "stdin seek -1" (fun () -> seek_in stdin (-1);
                                  "ok, pos " ^ string_of_int (pos_in stdin));
  show "stdin rest" (fun () -> "[" ^ String.escaped (input_line stdin) ^ "] pos "
                               ^ string_of_int (pos_in stdin));
  show "stdin seek -5" (fun () -> seek_in stdin (-5); "ok")
