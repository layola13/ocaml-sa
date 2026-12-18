let () =
  let r, w = Unix.pipe () in
  let oc = Unix.out_channel_of_descr w in
  let ic = Unix.in_channel_of_descr r in
  Printf.printf "descrs %b %b\n" (Unix.descr_of_in_channel ic = r) (Unix.descr_of_out_channel oc = w);
  output_string oc "line one\nline two\n";
  flush oc;
  print_endline (input_line ic);
  print_endline (input_line ic);
  close_out oc;
  (match input_line ic with s -> Printf.printf "extra %s\n" s | exception End_of_file -> print_endline "eof");
  let fd = Unix.openfile "f.txt" [Unix.O_WRONLY; Unix.O_CREAT; Unix.O_TRUNC] 0o644 in
  let oc = Unix.out_channel_of_descr fd in
  output_string oc "flushed at exit\n"
  (* deliberately not flushed or closed: exit must flush it *)
