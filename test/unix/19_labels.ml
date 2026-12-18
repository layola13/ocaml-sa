module U = UnixLabels
let () =
  let fd = U.openfile "f" ~mode:[U.O_RDWR; U.O_CREAT; U.O_TRUNC] ~perm:0o644 in
  ignore (U.write_substring fd ~buf:"labeled" ~pos:0 ~len:7);
  Printf.printf "seek %d\n" (U.lseek fd 0 ~mode:U.SEEK_SET);
  let b = Bytes.create 16 in
  let n = U.read fd ~buf:b ~pos:0 ~len:16 in
  Printf.printf "[%s] size=%d\n" (Bytes.sub_string b 0 n) (U.stat "f").U.st_size;
  U.close fd;
  let r, w = U.pipe () in
  ignore (U.write_substring w ~buf:"x" ~pos:0 ~len:1);
  let a, _, _ = U.select ~read:[r] ~write:[] ~except:[] ~timeout:1.0 in
  Printf.printf "select %b\n" (a = [r]);
  (try ignore (U.stat "nosuch")
   with Unix.Unix_error (e, fn, _) -> Printf.printf "same exception %s %b\n" fn (e = Unix.ENOENT))
