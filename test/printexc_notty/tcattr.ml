(* notty's own terminal setup, run by the harness on a real pty.
   Our tcsetattr maps a cleared c_icanon onto the backend's
   raw_enter, which is the whole of cfmakeraw where notty clears
   four flags, so this case pins what ococ depends on rather than
   flag-for-flag equality: CR survives untranslated (ococ clears
   ICRNL itself for exactly this, and raw mode does it anyway),
   Ctrl-C and Ctrl-S arrive as bytes instead of signals or flow
   control, and revert puts the kernel's saved termios back
   exactly, which the harness checks from outside. *)
let () =
  let `Revert revert =
    Notty_unix.Private.setup_tcattr ~nosig:true Unix.stdin
  in
  print_string "READY\n";
  flush stdout;
  let b = Bytes.create 16 in
  let n = Unix.read Unix.stdin b 0 16 in
  Printf.printf "read %d:" n;
  for i = 0 to n - 1 do
    Printf.printf " %02x" (Char.code (Bytes.get b i))
  done;
  print_string "\n";
  flush stdout;
  revert ();
  print_string "REVERTED\n";
  flush stdout
