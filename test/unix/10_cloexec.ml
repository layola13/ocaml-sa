let () =
  let secret = Unix.openfile "secret.txt" [Unix.O_WRONLY; Unix.O_CREAT; Unix.O_TRUNC; Unix.O_CLOEXEC] 0o644 in
  let shared = Unix.openfile "shared.txt" [Unix.O_WRONLY; Unix.O_CREAT; Unix.O_TRUNC] 0o644 in
  let r, w = Unix.pipe ~cloexec:true () in
  let script = Printf.sprintf "ls /proc/self/fd | sort -n | tr '\\n' ' '; echo; echo secret=%d shared=%d" (Obj.magic secret : int) (Obj.magic shared : int) in
  let pid = Unix.create_process "/bin/sh" [|"/bin/sh";"-c";script|] Unix.stdin w Unix.stderr in
  Unix.close w;
  let ic = Unix.in_channel_of_descr r in
  let fds = input_line ic in
  let nums = input_line ic in
  ignore (Unix.waitpid [] pid);
  Printf.printf "%s\n" nums;
  let has n = let n = (Obj.magic n : int) in List.mem (string_of_int n) (String.split_on_char ' ' fds) in
  Printf.printf "child has secret=%b shared=%b stdio=%b%b%b\n" (has secret) (has shared) (has 0) (has 1) (has 2);
  (* the descriptors still work in the parent afterwards *)
  ignore (Unix.write_substring secret "still mine\n" 0 11);
  Unix.close secret; Unix.close shared
