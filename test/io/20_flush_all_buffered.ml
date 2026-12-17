(* flush_all over everything open, and set_buffered turning a
   channel into a straight-through one and back. Switching buffering
   off flushes what is pending first; switching it on again does not
   reach back for what already went out. *)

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

let on_disk name =
  let ic = open_in_bin name in
  let n = in_channel_length ic in close_in ic; n
let () =
  let a = open_out_bin "a" in output_string a "aaa";
  let b = open_out_bin "b" in output_string b "bbbbb";
  print_endline ("before: a " ^ string_of_int (on_disk "a")
                 ^ " b " ^ string_of_int (on_disk "b"));
  flush_all ();
  print_endline ("after flush_all: a " ^ string_of_int (on_disk "a")
                 ^ " b " ^ string_of_int (on_disk "b"));
  output_string a "more";
  close_out b;
  flush_all ();
  print_endline ("closed b skipped, a " ^ string_of_int (on_disk "a"));
  close_out a;
  let oc = open_out_bin "u" in
  show "buffered at open" (fun () -> string_of_bool (Out_channel.is_buffered oc));
  output_string oc "pending";
  print_endline ("pending on disk " ^ string_of_int (on_disk "u"));
  Out_channel.set_buffered oc false;
  print_endline ("set_buffered false flushed it: " ^ string_of_int (on_disk "u")
                 ^ " is_buffered " ^ string_of_bool (Out_channel.is_buffered oc));
  output_char oc '1';
  print_endline ("one unbuffered char " ^ string_of_int (on_disk "u"));
  output_string oc "23";
  output_binary_int oc 0x34353637;
  print_endline ("unbuffered string and int " ^ string_of_int (on_disk "u")
                 ^ " pos " ^ string_of_int (pos_out oc));
  Out_channel.set_buffered oc false;
  output_char oc '8';
  print_endline ("still unbuffered " ^ string_of_int (on_disk "u"));
  Out_channel.set_buffered oc true;
  output_string oc "held";
  print_endline ("buffered again " ^ string_of_int (on_disk "u")
                 ^ " pos " ^ string_of_int (pos_out oc));
  Out_channel.set_buffered oc true;
  print_endline ("set true again does not flush " ^ string_of_int (on_disk "u"));
  close_out oc;
  print_endline ("final " ^ string_of_int (on_disk "u"));
  (* stdout itself, unbuffered for a moment. *)
  Out_channel.set_buffered stdout false;
  print_string "unbuffered stdout\n";
  Out_channel.set_buffered stdout true;
  print_endline "buffered again"
