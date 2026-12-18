let () =
  let sock = Unix.socket Unix.PF_INET Unix.SOCK_STREAM 0 in
  Unix.set_close_on_exec sock;
  Unix.setsockopt sock Unix.SO_REUSEADDR true;
  Unix.bind sock (Unix.ADDR_INET (Unix.inet_addr_loopback, 0));
  Unix.listen sock 128;
  let port = match Unix.getsockname sock with Unix.ADDR_INET (_, p) -> p | _ -> 0 in
  Printf.printf "port>0 %b reuse=%b type=%d\n" (port > 0) (Unix.getsockopt sock Unix.SO_REUSEADDR) (Unix.getsockopt_int sock Unix.SO_TYPE);
  let client = Unix.socket Unix.PF_INET Unix.SOCK_STREAM 0 in
  Unix.connect client (Unix.ADDR_INET (Unix.inet_addr_of_string "127.0.0.1", port));
  let conn, peer = Unix.accept ~cloexec:true sock in
  (match peer with
   | Unix.ADDR_INET (a, p) -> Printf.printf "peer %s port>0 %b\n" (Unix.string_of_inet_addr a) (p > 0)
   | _ -> print_endline "peer unix");
  ignore (Unix.write_substring client "GET / HTTP/1.0\r\n\r\n" 0 18);
  let b = Bytes.create 64 in
  let n = Unix.recv conn b 0 4 [Unix.MSG_PEEK] in
  Printf.printf "peek [%s]\n" (Bytes.sub_string b 0 n);
  let n = Unix.read conn b 0 64 in
  Printf.printf "read %d [%s]\n" n (String.escaped (Bytes.sub_string b 0 n));
  ignore (Unix.write_substring conn "HTTP/1.0 200 OK\r\n\r\n" 0 19);
  let n = Unix.read client b 0 64 in
  Printf.printf "reply [%s]\n" (String.escaped (Bytes.sub_string b 0 n));
  Unix.shutdown client Unix.SHUTDOWN_ALL;
  Printf.printf "eof %d\n" (Unix.read conn b 0 64);
  Unix.close conn; Unix.close client; Unix.close sock;
  (try
     let s = Unix.socket Unix.PF_INET Unix.SOCK_STREAM 0 in
     Unix.connect s (Unix.ADDR_INET (Unix.inet_addr_loopback, port));
     print_endline "refused ok"
   with Unix.Unix_error (e, fn, _) -> Printf.printf "%s refused=%b\n" fn (e = Unix.ECONNREFUSED))
