(* The fc548aa descriptor batch: a real pipe, dup2 and fcntl cloexec,
   the stat family on anonymous descriptors, access, fchmod, umask
   and mkfifo. Shapes and errnos only, since inode numbers and times
   differ by construction; the tree comparison carries the modes. *)
let t n f =
  Printf.printf "%s %s\n" n
    (try f ()
     with Unix.Unix_error (e, fn, a) ->
       Printf.sprintf "%s/%s/%s" (Unix.error_message e) fn a)

let kind = function
  | Unix.S_REG -> "reg" | Unix.S_DIR -> "dir" | Unix.S_CHR -> "chr"
  | Unix.S_BLK -> "blk" | Unix.S_LNK -> "lnk" | Unix.S_FIFO -> "fifo"
  | Unix.S_SOCK -> "sock"

let () =
  let r, w = Unix.pipe () in
  let s = Unix.fstat r in
  Printf.printf "pipe fstat %s %o %d %d\n" (kind s.Unix.st_kind)
    s.Unix.st_perm s.Unix.st_size s.Unix.st_nlink;
  t "write read end" (fun () ->
      ignore (Unix.write_substring r "x" 0 1); "ok");
  t "read write end" (fun () ->
      ignore (Unix.read w (Bytes.create 1) 0 1); "ok");
  ignore (Unix.write_substring w "abc" 0 3);
  let s = Unix.fstat r in
  Printf.printf "pipe size after write %d\n" s.Unix.st_size;
  Unix.dup2 w (Obj.magic 40);
  ignore (Unix.write_substring (Obj.magic 40) "d" 0 1);
  Unix.close (Obj.magic 40);
  let b = Bytes.create 8 in
  let n = Unix.read r b 0 8 in
  Printf.printf "dup2 carried [%s]\n" (Bytes.sub_string b 0 n);
  t "dup2 same bad" (fun () ->
      Unix.dup2 (Obj.magic 9999) (Obj.magic 9999); "ok");
  t "dup2 same cloexec bad" (fun () ->
      Unix.dup2 ~cloexec:true (Obj.magic 9999) (Obj.magic 9999); "ok");
  t "dup2 bad src" (fun () ->
      Unix.dup2 (Obj.magic 9999) (Obj.magic 40); "ok");
  t "cloexec bad" (fun () -> Unix.set_close_on_exec (Obj.magic 9999); "ok");
  t "clear cloexec bad" (fun () ->
      Unix.clear_close_on_exec (Obj.magic 9999); "ok");
  Unix.set_close_on_exec r;
  Unix.clear_close_on_exec r;
  Unix.close r; Unix.close w;
  (* umask shapes what openfile and mkfifo create *)
  let old = Unix.umask 0o077 in
  let fd = Unix.openfile "masked.txt"
      [ Unix.O_WRONLY; Unix.O_CREAT; Unix.O_TRUNC ] 0o666 in
  ignore (Unix.write_substring fd "hello" 0 5);
  Unix.mkfifo "fifo1" 0o666;
  let back = Unix.umask old in
  Printf.printf "umask %o %o\n" old back;
  Printf.printf "masked %o fifo %s %o\n" (Unix.stat "masked.txt").Unix.st_perm
    (kind (Unix.lstat "fifo1").Unix.st_kind) (Unix.lstat "fifo1").Unix.st_perm;
  t "mkfifo exist" (fun () -> Unix.mkfifo "fifo1" 0o644; "ok");
  (* fchmod on the open descriptor, then on a deleted one *)
  Unix.fchmod fd 0o640;
  Printf.printf "fchmod %o %o\n" (Unix.fstat fd).Unix.st_perm
    (Unix.stat "masked.txt").Unix.st_perm;
  Unix.unlink "masked.txt";
  Unix.fchmod fd 0o600;
  let s = Unix.fstat fd in
  Printf.printf "deleted fstat %s %o %d %d\n" (kind s.Unix.st_kind)
    s.Unix.st_perm s.Unix.st_size s.Unix.st_nlink;
  Unix.close fd;
  t "fstat bad" (fun () -> ignore (Unix.fstat (Obj.magic 9999)); "ok");
  t "fchmod bad" (fun () -> Unix.fchmod (Obj.magic 9999) 0o644; "ok");
  (* stat follows, lstat does not, and the errors are the kernel's *)
  let fd = Unix.openfile "real.txt"
      [ Unix.O_WRONLY; Unix.O_CREAT; Unix.O_TRUNC ] 0o644 in
  ignore (Unix.write_substring fd "1234567" 0 7);
  Unix.close fd;
  Unix.symlink "real.txt" "link.txt";
  Unix.symlink "nowhere" "broken.txt";
  Printf.printf "stat link %s %d lstat %s %d\n"
    (kind (Unix.stat "link.txt").Unix.st_kind) (Unix.stat "link.txt").Unix.st_size
    (kind (Unix.lstat "link.txt").Unix.st_kind)
    (Unix.lstat "link.txt").Unix.st_size;
  t "stat broken" (fun () -> ignore (Unix.stat "broken.txt"); "ok");
  t "stat missing" (fun () -> ignore (Unix.stat "nope"); "ok");
  Unix.chmod "real.txt" 0o751;
  Printf.printf "chmod %o\n" (Unix.stat "real.txt").Unix.st_perm;
  t "chmod missing" (fun () -> Unix.chmod "nope" 0o644; "ok");
  (* access: the kernel judges, ACLs included *)
  t "access f" (fun () -> Unix.access "real.txt" [ Unix.F_OK ]; "ok");
  t "access rx" (fun () -> Unix.access "real.txt" [ Unix.R_OK; Unix.X_OK ]; "ok");
  t "access missing" (fun () -> Unix.access "nope" [ Unix.F_OK ]; "ok");
  Unix.chmod "real.txt" 0o444;
  t "access w denied" (fun () -> Unix.access "real.txt" [ Unix.W_OK ]; "ok");
  t "access x denied" (fun () -> Unix.access "real.txt" [ Unix.X_OK ]; "ok");
  Unix.chmod "real.txt" 0o644;
  (* a fifo really carries bytes *)
  let rd = Unix.openfile "fifo1" [ Unix.O_RDONLY; Unix.O_NONBLOCK ] 0 in
  let wr = Unix.openfile "fifo1" [ Unix.O_WRONLY ] 0 in
  ignore (Unix.write_substring wr "fifo!" 0 5);
  let b = Bytes.create 8 in
  let n = Unix.read rd b 0 8 in
  Printf.printf "fifo [%s]\n" (Bytes.sub_string b 0 n);
  Unix.close rd; Unix.close wr
