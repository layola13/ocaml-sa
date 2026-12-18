(* A TCP server and its client in one program: bind on an ephemeral
   loopback port, read the port back, accept, peek at the request
   before reading it, answer, and watch the hangup arrive as EOF.
   select does the waiting, with a deadline, the way a real server
   loop would. *)

let () =
  let server = Unix.socket Unix.PF_INET Unix.SOCK_STREAM 0 in
  Unix.set_close_on_exec server;
  Unix.setsockopt server Unix.SO_REUSEADDR true;
  Unix.bind server (Unix.ADDR_INET (Unix.inet_addr_loopback, 0));
  Unix.listen server 16;
  let port =
    match Unix.getsockname server with
    | Unix.ADDR_INET (_, p) -> p
    | _ -> failwith "not an inet socket"
  in
  Printf.printf "listening on 127.0.0.1:%d\n" port;
  let client = Unix.socket Unix.PF_INET Unix.SOCK_STREAM 0 in
  Unix.connect client (Unix.ADDR_INET (Unix.inet_addr_loopback, port));
  ignore (Unix.write_substring client "GET /hello HTTP/1.0\r\n\r\n" 0 23);
  let ready, _, _ = Unix.select [ server ] [] [] 5.0 in
  if ready = [] then failwith "no connection";
  let conn, peer = Unix.accept ~cloexec:true server in
  (match peer with
   | Unix.ADDR_INET (a, p) ->
       Printf.printf "connection from %s:%d\n" (Unix.string_of_inet_addr a) p
   | _ -> ());
  let buf = Bytes.create 256 in
  let n = Unix.recv conn buf 0 3 [ Unix.MSG_PEEK ] in
  Printf.printf "peeked %s\n" (Bytes.sub_string buf 0 n);
  let ic = Unix.in_channel_of_descr conn in
  let request = input_line ic in
  Printf.printf "request: %s\n" (String.trim request);
  let body = "hello from ocaml-sa\n" in
  let reply =
    Printf.sprintf "HTTP/1.0 200 OK\r\nContent-Length: %d\r\n\r\n%s"
      (String.length body) body
  in
  ignore (Unix.write_substring conn reply 0 (String.length reply));
  Unix.shutdown conn Unix.SHUTDOWN_ALL;
  let n = Unix.read client buf 0 256 in
  Printf.printf "client read %d bytes:\n%s" n (Bytes.sub_string buf 0 n);
  Unix.close client;
  Unix.close server;
  let t = Unix.localtime (Unix.gettimeofday ()) in
  Printf.printf "done at %02d:%02d local\n" t.Unix.tm_hour t.Unix.tm_min
