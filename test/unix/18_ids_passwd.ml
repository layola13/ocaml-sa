let () =
  Printf.printf "uid=%b euid=%b gid=%b egid=%b\n" (Unix.getuid () >= 0)
    (Unix.geteuid () = Unix.getuid ()) (Unix.getgid () >= 0) (Unix.getegid () = Unix.getgid ());
  let pw = Unix.getpwuid (Unix.getuid ()) in
  Printf.printf "pw uid ok=%b dir>0 %b shell>0 %b\n" (pw.Unix.pw_uid = Unix.getuid ())
    (String.length pw.Unix.pw_dir > 0) (String.length pw.Unix.pw_shell > 0);
  Printf.printf "byname %b\n" ((Unix.getpwnam pw.Unix.pw_name).Unix.pw_uid = pw.Unix.pw_uid);
  let root = Unix.getpwnam "root" in
  Printf.printf "root %d %s\n" root.Unix.pw_uid root.Unix.pw_dir;
  (try ignore (Unix.getpwnam "nosuchuser-xyz"); print_endline "missing ok"
   with Not_found -> print_endline "missing Not_found");
  Printf.printf "hostname>0 %b groups>=0 %b login>0 %b\n"
    (String.length (Unix.gethostname ()) > 0) (Array.length (Unix.getgroups ()) >= 0)
    (try String.length (Unix.getlogin ()) > 0 with Unix.Unix_error (Unix.ENOENT, _, _) -> true);
  let t = Unix.times () in
  Printf.printf "times >=0 %b %b\n" (t.Unix.tms_utime >= 0.) (t.Unix.tms_stime >= 0.);
  let t0 = Unix.gettimeofday () in
  Unix.sleepf 0.12;
  Printf.printf "slept %b\n" (Unix.gettimeofday () -. t0 >= 0.1);
  Printf.printf "time whole %b\n" (Unix.time () = floor (Unix.time ()))
