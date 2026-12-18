let () =
  let r, w = Unix.pipe ~cloexec:true () in
  ignore (Unix.write_substring w "through" 0 7);
  let b = Bytes.create 32 in
  let n = Unix.read r b 0 32 in
  Printf.printf "[%s] %d\n" (Bytes.sub_string b 0 n) n;
  Unix.set_nonblock r;
  (try ignore (Unix.read r b 0 32); print_endline "nonblock read ok"
   with Unix.Unix_error (e, fn, _) ->
     Printf.printf "nonblock %s eagain=%b\n" fn (e = Unix.EAGAIN));
  Unix.clear_nonblock r;
  Unix.close w;
  Printf.printf "eof %d\n" (Unix.read r b 0 32);
  Unix.close r;
  (* dup2 onto a chosen number, then onto stdout and back *)
  let fd = Unix.openfile "redir.txt" [Unix.O_WRONLY; Unix.O_CREAT; Unix.O_TRUNC] 0o644 in
  let saved = Unix.dup Unix.stdout in
  flush stdout;
  Unix.dup2 fd Unix.stdout;
  ignore (Unix.write_substring Unix.stdout "into the file\n" 0 14);
  Unix.dup2 saved Unix.stdout;
  Unix.close saved;
  Unix.close fd;
  print_endline "back on stdout"
