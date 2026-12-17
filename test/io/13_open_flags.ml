(* The open_flag surface, including the combinations nobody writes
   on purpose. Open_rdonly is zero, so it loses to Open_wronly and
   an empty flag list reads; Open_append carries write access with
   it; Open_trunc truncates a file opened for reading. Permission
   bits are checked by the tree comparison -- the harness pins the
   umask -- and reopening an existing file does not touch its mode. *)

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
  show "excl new" (fun () ->
    let oc = open_out_gen [Open_wronly; Open_creat; Open_excl; Open_binary] 0o640 "excl" in
    output_string oc "first"; close_out oc; "ok");
  show "excl again" (fun () ->
    let oc = open_out_gen [Open_wronly; Open_creat; Open_excl] 0o640 "excl" in
    close_out oc; "ok");
  show "excl without creat" (fun () ->
    let ic = open_in_gen [Open_rdonly; Open_excl] 0 "excl" in
    let s = really_input_string ic 5 in close_in ic; s);
  show "trunc" (fun () ->
    let oc = open_out_gen [Open_wronly; Open_trunc] 0o666 "excl" in
    let n = out_channel_length oc in
    output_string oc "new"; close_out oc; "len was " ^ string_of_int n);
  show "no trunc keeps tail" (fun () ->
    let oc = open_out_gen [Open_wronly] 0o666 "excl" in
    output_string oc "X"; close_out oc;
    let ic = open_in_bin "excl" in
    let s = really_input_string ic (in_channel_length ic) in close_in ic; s);
  show "rdonly+wronly reads" (fun () ->
    let ic = open_in_gen [Open_rdonly; Open_wronly] 0 "excl" in
    let r = (try string_of_int (input_byte ic)
             with Sys_error s -> "Sys_error [" ^ s ^ "]") in
    close_in_noerr ic; r);
  show "empty flags" (fun () ->
    let ic = open_in_gen [] 0 "excl" in
    let c = input_char ic in close_in ic; String.make 1 c);
  show "append alone writes" (fun () ->
    let oc = open_out_gen [Open_append] 0o666 "excl" in
    output_string oc "+app"; close_out oc; "ok");
  show "creat rdonly creates" (fun () ->
    let ic = open_in_gen [Open_rdonly; Open_creat] 0o640 "created-by-reader" in
    close_in ic; string_of_bool (Sys.file_exists "created-by-reader"));
  let oc = open_out_bin "victim" in output_string oc "0123456789"; close_out oc;
  show "trunc rdonly" (fun () ->
    let ic = open_in_gen [Open_rdonly; Open_trunc] 0 "victim" in
    let n = in_channel_length ic in close_in ic; "len " ^ string_of_int n);
  show "nonblock regular" (fun () ->
    let oc = open_out_gen [Open_wronly; Open_creat; Open_nonblock; Open_binary] 0o666 "nb" in
    output_string oc "nb"; close_out oc;
    let ic = open_in_gen [Open_rdonly; Open_nonblock] 0 "nb" in
    let s = really_input_string ic 2 in close_in ic; s);
  show "missing in" (fun () -> let ic = open_in "nosuch" in close_in ic; "ok");
  show "missing in subdir" (fun () -> let ic = open_in "no/dir/file" in close_in ic; "ok");
  show "missing out no creat" (fun () ->
    let oc = open_out_gen [Open_wronly] 0o666 "nosuch" in close_out oc; "ok");
  Sys.mkdir "adir" 0o755;
  show "dir in" (fun () ->
    let ic = open_in_bin "adir" in
    let r = (try string_of_int (input_byte ic)
             with Sys_error s -> "Sys_error [" ^ s ^ "]"
                  | End_of_file -> "End_of_file") in
    close_in_noerr ic; "opened, read: " ^ r);
  show "dir out" (fun () -> let oc = open_out_bin "adir" in close_out oc; "ok");
  show "file as dir" (fun () -> let ic = open_in "excl/inner" in close_in ic; "ok");
  show "empty path" (fun () -> let ic = open_in "" in close_in ic; "ok");
  show "long component" (fun () ->
    try let oc = open_out (String.make 300 'x') in close_out oc; "ok"
    with Sys_error s ->
      "Sys_error len " ^ string_of_int (String.length s)
      ^ " tail [" ^ String.sub s (String.length s - 25) 25 ^ "]");
  show "path past PATH_MAX" (fun () ->
    try let ic = open_in (String.make 5000 'y') in close_in ic; "ok"
    with Sys_error s ->
      "Sys_error len " ^ string_of_int (String.length s)
      ^ " tail [" ^ String.sub s (String.length s - 25) 25 ^ "]");
  (* Permissions. The modes themselves ride in the tree; here is
     what the kernel does with them afterwards. *)
  let mk name perm =
    let oc = open_out_gen [Open_wronly; Open_creat; Open_excl] perm name in
    output_string oc name; close_out oc
  in
  mk "p600" 0o600; mk "p640" 0o640; mk "p777" 0o777; mk "p444" 0o444;
  mk "p000" 0o000; mk "p755" 0o755;
  show "write read-only" (fun () -> let oc = open_out "p444" in close_out oc; "ok");
  show "append read-only" (fun () ->
    let oc = open_out_gen [Open_append] 0o666 "p444" in close_out oc; "ok");
  show "read p000" (fun () -> let ic = open_in "p000" in close_in ic; "ok");
  show "reopen keeps mode" (fun () ->
    let oc = open_out_gen [Open_wronly; Open_creat; Open_trunc] 0o777 "p640" in
    output_string oc "again"; close_out oc; "ok");
  (* Text and binary are the same thing on Unix, \r\n and all. *)
  let oc = open_out "text" in output_string oc "a\r\nb\nc\r"; close_out oc;
  let oc = open_out_bin "binary" in output_string oc "a\r\nb\nc\r"; close_out oc;
  show "text read back" (fun () ->
    let ic = open_in "text" in
    let s = really_input_string ic (in_channel_length ic) in close_in ic;
    "[" ^ String.escaped s ^ "]");
  (* An out channel on a read-only descriptor and the reverse: the
     error waits for the flush, because the buffer takes the bytes
     happily enough. *)
  show "write to rdonly" (fun () ->
    let oc = open_out_gen [Open_rdonly] 0 "excl" in
    output_string oc "buffered";
    let r = (try flush oc; "flushed" with Sys_error s -> "Sys_error [" ^ s ^ "]") in
    close_out_noerr oc; r)
