let kind = function
  | Unix.S_REG -> "reg" | Unix.S_DIR -> "dir" | Unix.S_CHR -> "chr"
  | Unix.S_BLK -> "blk" | Unix.S_LNK -> "lnk" | Unix.S_FIFO -> "fifo"
  | Unix.S_SOCK -> "sock"
let show label st =
  Printf.printf "%s %s size=%d perm=%o nlink=%d uid=%b gid=%b\n" label
    (kind st.Unix.st_kind) st.Unix.st_size st.Unix.st_perm st.Unix.st_nlink
    (st.Unix.st_uid = Unix.getuid ()) (st.Unix.st_gid = Unix.getgid ())
let () =
  let oc = open_out "f1" in output_string oc "abcde"; close_out oc;
  Unix.chmod "f1" 0o640;
  Unix.mkdir "adir" 0o750;
  Unix.symlink "f1" "lnk";
  Unix.symlink "adir" "dlnk";
  Unix.symlink "nosuch" "broken";
  Unix.link "f1" "hard";
  show "stat f1" (Unix.stat "f1");
  show "lstat lnk" (Unix.lstat "lnk");
  show "stat lnk" (Unix.stat "lnk");
  show "lstat broken" (Unix.lstat "broken");
  show "stat dlnk" (Unix.stat "dlnk");
  show "hard" (Unix.stat "hard");
  Printf.printf "same ino %b\n" ((Unix.stat "f1").Unix.st_ino = (Unix.stat "hard").Unix.st_ino);
  Printf.printf "readlink %s %s\n" (Unix.readlink "lnk") (Unix.readlink "broken");
  (try ignore (Unix.stat "broken"); print_endline "broken stat ok"
   with Unix.Unix_error (e, fn, a) -> Printf.printf "broken stat %s %s %b\n" fn a (e = Unix.ENOENT));
  let fd = Unix.openfile "f1" [Unix.O_RDONLY] 0 in
  show "fstat" (Unix.fstat fd);
  Printf.printf "isatty %b %b\n" (Unix.isatty fd) (Unix.isatty Unix.stdin);
  Unix.close fd;
  Printf.printf "devnull %s rdev=%d\n" (kind (Unix.stat "/dev/null").Unix.st_kind) (Unix.stat "/dev/null").Unix.st_rdev;
  Unix.utimes "f1" 1000000000.5 1100000000.25;
  let st = Unix.stat "f1" in
  Printf.printf "times %.3f %.3f\n" st.Unix.st_atime st.Unix.st_mtime;
  Printf.printf "realpath ends %b\n"
    (let p = Unix.realpath "adir/../lnk" in
     String.length p > 3 && String.sub p (String.length p - 3) 3 = "/f1")
