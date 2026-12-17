(* A fifo is where Open_nonblock stops being decoration. With no
   writer, a nonblocking reader reads end of input at once; with a
   writer attached but silent, the same read is Sys_blocked_io; and
   opening the writing end with nobody reading is ENXIO. The fifos
   stay in the tree, type and mode included. *)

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
  print_endline ("mkfifo " ^ string_of_int (Sys.command "mkfifo pipe1 pipe2"));
  show "out with no reader" (fun () ->
    let oc = open_out_gen [Open_wronly; Open_nonblock] 0o666 "pipe1" in
    close_out oc; "ok");
  let ic = open_in_gen [Open_rdonly; Open_nonblock; Open_binary] 0 "pipe1" in
  show "read with no writer" (fun () -> string_of_int (input_byte ic));
  show "pos" (fun () -> string_of_int (pos_in ic));
  let oc = open_out_gen [Open_wronly; Open_nonblock; Open_binary] 0o666 "pipe1" in
  show "read silent writer" (fun () -> string_of_int (input_byte ic));
  show "line silent writer" (fun () -> input_line ic);
  show "input silent" (fun () -> string_of_int (input ic (Bytes.create 8) 0 8));
  show "input 0 silent" (fun () -> string_of_int (input ic (Bytes.create 8) 0 0));
  output_string oc "hello\nwor";
  show "before flush" (fun () -> string_of_int (input_byte ic));
  flush oc;
  show "line" (fun () -> input_line ic ^ " pos " ^ string_of_int (pos_in ic));
  output_string oc "ld\n"; flush oc;
  show "second line" (fun () -> input_line ic);
  show "seek fifo" (fun () -> seek_in ic 0; "ok");
  show "length fifo" (fun () -> string_of_int (in_channel_length ic));
  close_out oc;
  show "read after writer closed" (fun () -> string_of_int (input_byte ic));
  close_in ic;
  (* Blocking ends work too, as long as the reader opens first and
     does not ask for more than was written. *)
  let ic = open_in_gen [Open_rdonly; Open_nonblock] 0 "pipe2" in
  let oc = open_out_bin "pipe2" in
  output_string oc "through"; close_out oc;
  show "blocking write read back" (fun () -> really_input_string ic 7);
  close_in ic
