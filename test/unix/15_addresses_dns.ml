let () =
  List.iter (fun s ->
    let a = Unix.inet_addr_of_string s in
    Printf.printf "%s -> %s v6=%b\n" s (Unix.string_of_inet_addr a) (Unix.is_inet6_addr a))
    ["127.0.0.1"; "0.0.0.0"; "192.168.1.255"; "::1"; "::"; "2001:db8::1";
     "fe80::1ff:fe23:4567:890a"; "2001:0db8:0000:0000:0000:ff00:0042:8329";
     "::ffff:192.0.2.1"; "1:0:0:2:0:0:0:3"];
  Printf.printf "any %s %s loop %s %s\n" (Unix.string_of_inet_addr Unix.inet_addr_any)
    (Unix.string_of_inet_addr Unix.inet6_addr_any)
    (Unix.string_of_inet_addr Unix.inet_addr_loopback)
    (Unix.string_of_inet_addr Unix.inet6_addr_loopback);
  (try ignore (Unix.inet_addr_of_string "999.1.1.1"); print_endline "bad ok"
   with Failure m -> Printf.printf "bad Failure %s\n" m);
  let infos = Unix.getaddrinfo "localhost" "8080" [Unix.AI_SOCKTYPE Unix.SOCK_STREAM] in
  Printf.printf "localhost %b\n" (infos <> []);
  (* The backend resolver answers localhost with the IPv4 entry only,
     where glibc also gives ::1, so the case pins the entry both
     promise rather than the whole list. The gap is in the report. *)
  Printf.printf "  has 127.0.0.1:8080 stream=%b\n"
    (List.exists (fun i ->
       i.Unix.ai_addr = Unix.ADDR_INET (Unix.inet_addr_loopback, 8080)
       && i.Unix.ai_socktype = Unix.SOCK_STREAM) infos);
  let h = Unix.gethostbyname "localhost" in
  Printf.printf "host %s addrs>0 %b first %s\n" h.Unix.h_name (Array.length h.Unix.h_addr_list > 0)
    (Unix.string_of_inet_addr h.Unix.h_addr_list.(0));
  Printf.printf "domain %b %b\n"
    (Unix.domain_of_sockaddr (Unix.ADDR_UNIX "x") = Unix.PF_UNIX)
    (Unix.domain_of_sockaddr (Unix.ADDR_INET (Unix.inet6_addr_loopback, 1)) = Unix.PF_INET6)
