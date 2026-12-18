let () =
  let r, w = Unix.pipe () in
  (try
     let n = Unix.write_substring r "wrong way" 0 9 in
     Printf.printf "write read end %d\n" n
   with Unix.Unix_error (e, fn, _) -> Printf.printf "%s ebadf=%b\n" fn (e = Unix.EBADF));
  Unix.close r; Unix.close w
