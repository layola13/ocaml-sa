let () =
  let r, w = Unix.pipe () in
  let t0 = Unix.gettimeofday () in
  let a, b, c = Unix.select [r] [] [] 0.15 in
  Printf.printf "timeout %d %d %d elapsed>=0.1 %b\n" (List.length a)
    (List.length b) (List.length c) (Unix.gettimeofday () -. t0 >= 0.1);
  ignore (Unix.write_substring w "x" 0 1);
  let a, b, _ = Unix.select [r] [w] [] 1.0 in
  Printf.printf "ready r=%b w=%b\n" (a = [r]) (b = [w]);
  Unix.close w;
  let a, _, _ = Unix.select [r] [] [] 1.0 in
  Printf.printf "hup readable %b\n" (a = [r]);
  let fd = Unix.openfile "/dev/null" [Unix.O_RDONLY] 0 in
  let t0 = Unix.gettimeofday () in
  let a, _, _ = Unix.select [fd] [] [] 5.0 in
  Printf.printf "devnull ready %b fast %b\n" (a = [fd])
    (Unix.gettimeofday () -. t0 < 1.0);
  (* A descriptor we opened and closed ourselves: magic numbers
     are environment luck, since fd 99 is open in some harnesses
     and closed in others, which is how this case once passed
     locally and failed in CI. *)
  let dead = Unix.openfile "/dev/null" [Unix.O_RDONLY] 0 in
  Unix.close dead;
  (try ignore (Unix.select [dead] [] [] 0.0); print_endline "bad ok"
   with Unix.Unix_error (e, fn, _) -> Printf.printf "bad %s %b\n" fn (e = Unix.EBADF));
  (try ignore (Unix.select [Obj.magic 9999] [] [] 0.0); print_endline "range ok"
   with Unix.Unix_error (e, fn, _) -> Printf.printf "range %s %b\n" fn (e = Unix.EINVAL));
  let a, b, c = Unix.select [] [] [] 0.05 in
  Printf.printf "empty %d %d %d\n" (List.length a) (List.length b) (List.length c)
