let () =
  let listener = Unix.socket Unix.PF_UNIX Unix.SOCK_STREAM 0 in
  Unix.bind listener (Unix.ADDR_UNIX "sock1");
  Unix.listen listener 64;
  Printf.printf "kind sock=%b name=%s\n" ((Unix.lstat "sock1").Unix.st_kind = Unix.S_SOCK)
    (match Unix.getsockname listener with Unix.ADDR_UNIX p -> p | _ -> "?");
  let client = Unix.socket Unix.PF_UNIX Unix.SOCK_STREAM 0 in
  Unix.setsockopt_float client Unix.SO_RCVTIMEO 5.0;
  Unix.connect client (Unix.ADDR_UNIX "sock1");
  let conn, _ = Unix.accept ~cloexec:true listener in
  ignore (Unix.write_substring client "{\"jsonrpc\":2}\n" 0 14);
  let b = Bytes.create 64 in
  let n = Unix.read conn b 0 64 in
  Printf.printf "[%s]\n" (String.escaped (Bytes.sub_string b 0 n));
  let a, b2 = Unix.socketpair Unix.PF_UNIX Unix.SOCK_STREAM 0 in
  ignore (Unix.write_substring a "pair" 0 4);
  let n = Unix.read b2 b 0 64 in
  Printf.printf "pair [%s] rcvtimeo=%.1f\n" (Bytes.sub_string b 0 n) (Unix.getsockopt_float client Unix.SO_RCVTIMEO);
  Unix.close conn; Unix.close client; Unix.close listener;
  Unix.unlink "sock1";
  (try
     let s = Unix.socket Unix.PF_UNIX Unix.SOCK_STREAM 0 in
     Unix.connect s (Unix.ADDR_UNIX "nosuchsock"); print_endline "missing ok"
   with Unix.Unix_error (e, fn, _) -> Printf.printf "%s enoent=%b\n" fn (e = Unix.ENOENT))
