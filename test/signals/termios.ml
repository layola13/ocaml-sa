(* Termios on a real pty, stock against us, with run.py reading the
   kernel's struct back afterwards. The cases are ococ's and
   notty's own shapes: echo off alone for the auth prompt, notty's
   four flags, baud changes, and the refusals. *)

let p t =
  let open Unix in
  Printf.printf
    "ignbrk=%b brkint=%b ignpar=%b parmrk=%b inpck=%b istrip=%b inlcr=%b \
     igncr=%b icrnl=%b ixon=%b ixoff=%b\n"
    t.c_ignbrk t.c_brkint t.c_ignpar t.c_parmrk t.c_inpck t.c_istrip
    t.c_inlcr t.c_igncr t.c_icrnl t.c_ixon t.c_ixoff;
  Printf.printf
    "opost=%b obaud=%d ibaud=%d csize=%d cstopb=%d cread=%b parenb=%b \
     parodd=%b hupcl=%b clocal=%b\n"
    t.c_opost t.c_obaud t.c_ibaud t.c_csize t.c_cstopb t.c_cread t.c_parenb
    t.c_parodd t.c_hupcl t.c_clocal;
  Printf.printf "isig=%b icanon=%b noflsh=%b echo=%b echoe=%b echok=%b echonl=%b\n"
    t.c_isig t.c_icanon t.c_noflsh t.c_echo t.c_echoe t.c_echok t.c_echonl;
  Printf.printf
    "vintr=%d vquit=%d verase=%d vkill=%d veof=%d veol=%d vmin=%d vtime=%d \
     vstart=%d vstop=%d\n%!"
    (Char.code t.c_vintr) (Char.code t.c_vquit) (Char.code t.c_verase)
    (Char.code t.c_vkill) (Char.code t.c_veof) (Char.code t.c_veol) t.c_vmin
    t.c_vtime (Char.code t.c_vstart) (Char.code t.c_vstop)

let t n f =
  try f (); Printf.printf "%s ok\n%!" n
  with Unix.Unix_error (e, fn, _) ->
    Printf.printf "%s Unix_error(%s,%s)\n%!" n (Unix.error_message e) fn

let () =
  match Sys.argv.(1) with
  | "get" -> p (Unix.tcgetattr Unix.stdin)
  | "echooff" ->
      (* ococ's auth prompt: only echo moves, everything the record
         has no name for has to survive in the kernel. *)
      let a = Unix.tcgetattr Unix.stdin in
      a.Unix.c_echo <- false;
      Unix.tcsetattr Unix.stdin Unix.TCSANOW a;
      p (Unix.tcgetattr Unix.stdin)
  | "notty" ->
      (* notty's setup with nosig, then restore. *)
      let orig = Unix.tcgetattr Unix.stdin in
      let a = Unix.tcgetattr Unix.stdin in
      a.Unix.c_icanon <- false;
      a.Unix.c_echo <- false;
      a.Unix.c_isig <- false;
      a.Unix.c_ixon <- false;
      a.Unix.c_vmin <- 1;
      a.Unix.c_vtime <- 0;
      Unix.tcsetattr Unix.stdin Unix.TCSAFLUSH a;
      p (Unix.tcgetattr Unix.stdin);
      Unix.tcsetattr Unix.stdin Unix.TCSADRAIN orig;
      print_endline "restored";
      p (Unix.tcgetattr Unix.stdin)
  | "baud" ->
      let test o i =
        let a = Unix.tcgetattr Unix.stdin in
        a.Unix.c_obaud <- o;
        a.Unix.c_ibaud <- i;
        Unix.tcsetattr Unix.stdin Unix.TCSANOW a;
        let a = Unix.tcgetattr Unix.stdin in
        Printf.printf "set o=%d i=%d -> o=%d i=%d\n%!" o i a.Unix.c_obaud
          a.Unix.c_ibaud
      in
      test 9600 0; test 0 9600; test 115200 9600; test 134 134;
      test 4000000 4000000; test 38400 38400
  | "bad" ->
      let a = Unix.tcgetattr Unix.stdin in
      a.Unix.c_obaud <- 12345;
      t "badbaud" (fun () -> Unix.tcsetattr Unix.stdin Unix.TCSANOW a);
      let a = Unix.tcgetattr Unix.stdin in
      a.Unix.c_csize <- 9;
      t "csize9" (fun () -> Unix.tcsetattr Unix.stdin Unix.TCSANOW a);
      let a = Unix.tcgetattr Unix.stdin in
      a.Unix.c_cstopb <- 3;
      t "cstopb3" (fun () -> Unix.tcsetattr Unix.stdin Unix.TCSANOW a);
      p (Unix.tcgetattr Unix.stdin)
  | "errs" ->
      let fd = Unix.openfile "/dev/null" [ Unix.O_RDWR ] 0 in
      t "tcgetattr null" (fun () -> ignore (Unix.tcgetattr fd));
      t "tcflush null" (fun () -> Unix.tcflush fd Unix.TCIFLUSH);
      t "tcflush stdin" (fun () -> Unix.tcflush Unix.stdin Unix.TCIOFLUSH);
      t "tcflow stdin" (fun () -> Unix.tcflow Unix.stdin Unix.TCOON);
      t "tcsendbreak stdin" (fun () -> Unix.tcsendbreak Unix.stdin 0);
      t "tcdrain stdin" (fun () -> Unix.tcdrain Unix.stdin)
  | _ -> ()
