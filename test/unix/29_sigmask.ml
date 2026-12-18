(* The kernel mask on bear's real exits: a blocked signal waits in
   the kernel, shows in sigpending, and its handler runs on unblock.
   Self-sent, so the case needs no driver and stock judges it
   directly. *)
let show n sigs =
  Printf.printf "%s [%s]\n" n
    (String.concat ";" (List.map string_of_int sigs))

let () =
  let hits = ref [] in
  Sys.set_signal Sys.sigusr1
    (Sys.Signal_handle (fun n -> hits := n :: !hits));
  show "initial" (Unix.sigprocmask Unix.SIG_BLOCK []);
  show "block prev" (Unix.sigprocmask Unix.SIG_BLOCK [ Sys.sigusr1 ]);
  show "now" (Unix.sigprocmask Unix.SIG_BLOCK []);
  Unix.kill (Unix.getpid ()) Sys.sigusr1;
  Printf.printf "blocked hits %d\n" (List.length !hits);
  show "pending" (Unix.sigpending ());
  show "unblock prev" (Unix.sigprocmask Unix.SIG_UNBLOCK [ Sys.sigusr1 ]);
  Printf.printf "after unblock hits [%s]\n"
    (String.concat ";" (List.map string_of_int !hits));
  show "pending now" (Unix.sigpending ());
  (* SIGKILL and nonsense drop out quietly, the kernel's own reading *)
  show "kill and 999" (Unix.sigprocmask Unix.SIG_BLOCK [ 999; Sys.sigkill; 0 ]);
  show "mask after" (Unix.sigprocmask Unix.SIG_BLOCK []);
  ignore (Unix.sigprocmask Unix.SIG_SETMASK []);
  show "setmask empty" (Unix.sigprocmask Unix.SIG_BLOCK [])
