let () =
  let fd = Unix.openfile "f" [Unix.O_RDWR; Unix.O_CREAT; Unix.O_TRUNC] 0o644 in
  Printf.printf "w %d\n" (Unix.write_substring fd "0123456789" 0 10);
  Printf.printf "seek %d\n" (Unix.lseek fd 3 Unix.SEEK_SET);
  let b = Bytes.create 10 in
  let n = Unix.read fd b 2 4 in
  Printf.printf "r %d [%s]\n" n (Bytes.sub_string b 0 6);
  Printf.printf "cur %d end %d\n" (Unix.lseek fd 0 Unix.SEEK_CUR) (Unix.lseek fd (-2) Unix.SEEK_END);
  Unix.ftruncate fd 4;
  Printf.printf "size %d\n" (Unix.fstat fd).Unix.st_size;
  Unix.ftruncate fd 8;
  Unix.fsync fd;
  let d = Unix.dup fd in
  ignore (Unix.lseek fd 0 Unix.SEEK_SET);
  ignore (Unix.read fd b 0 2);
  let n = Unix.read d b 0 2 in
  Printf.printf "dup shared [%s] n=%d\n" (Bytes.sub_string b 0 n) n;
  Unix.close d;
  Unix.close fd;
  let fd = Unix.openfile "f" [Unix.O_WRONLY; Unix.O_APPEND] 0 in
  ignore (Unix.lseek fd 0 Unix.SEEK_SET);
  ignore (Unix.write_substring fd "Z" 0 1);
  Unix.close fd;
  let ic = open_in_bin "f" in
  let s = really_input_string ic 9 in
  close_in ic;
  Printf.printf "append %S\n" s;
  (try ignore (Unix.read Unix.stdin b (-1) 2); print_endline "range ok"
   with Invalid_argument m -> Printf.printf "range %s\n" m)
