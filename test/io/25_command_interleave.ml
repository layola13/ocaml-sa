(* Sys.command does not flush anything, so a child's output lands
   in front of whatever the parent had buffered, on stdout and
   stderr alike. The same goes for files: the child sees the disk,
   not the channel buffer, and a parent flush afterwards writes at
   the descriptor's own offset, over whatever the child appended. *)
let () =
  output_string stdout "stdout buffered before\n";
  output_string stderr "stderr buffered before\n";
  let c = Sys.command "echo child stdout; echo child stderr >&2" in
  print_endline ("code " ^ string_of_int c);
  prerr_endline "stderr after";
  let oc = open_out_bin "f" in
  output_string oc "pending";
  let _ = Sys.command "printf 'child sees '; wc -c < f" in
  flush oc;
  let _ = Sys.command "printf 'child sees '; wc -c < f; cat f; echo" in
  close_out oc;
  let oc = open_out_bin "g" in
  output_string oc "A";
  let _ = Sys.command "printf BBBBB >> g" in
  flush oc;
  close_out oc;
  let ic = open_in_bin "g" in
  print_endline ("g is [" ^ really_input_string ic (in_channel_length ic) ^ "]");
  close_in ic;
  (* print_endline flushes stdout and only stdout, so this stderr
     text is still in its buffer when the child runs. *)
  output_string stderr "stderr held across endline\n";
  print_endline "stdout endline";
  let _ = Sys.command "echo child stderr again >&2" in
  flush stderr;
  (* An unbuffered channel is the one case where the child sees
     everything, and set_buffered is how a program asks for it. *)
  let oc = open_out_bin "u" in
  Out_channel.set_buffered oc false;
  output_string oc "now";
  let _ = Sys.command "printf 'unbuffered child sees '; cat u; echo" in
  close_out oc
