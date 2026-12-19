(* Close-on-exec has to be the kernel flag, not only our registry.
   A listener gets set_close_on_exec before bind, and bind dups the
   real socket onto the placeholder number, which clears the flag;
   socket, socketpair and accept used to record ?cloexec without
   applying it at all. ococ 0.1.42's test_cloexec read fdinfo and
   caught the listener. The shapes here are the flag bit only, so
   they can match stock byte for byte. *)
let cloexec fd =
  let ic = open_in (Printf.sprintf "/proc/self/fdinfo/%d" (Obj.magic fd : int)) in
  let rec loop () =
    match input_line ic with
    | line when String.length line > 6 && String.sub line 0 6 = "flags:" -> line
    | _ -> loop ()
    | exception End_of_file -> ""
  in
  let line = loop () in
  close_in ic;
  (* fdinfo flags are octal; O_CLOEXEC is 02000000 *)
  let s = String.trim (String.sub line 6 (String.length line - 6)) in
  let v = int_of_string ("0o" ^ s) in
  v land 0o2000000 <> 0

let show name fd = Printf.printf "%s cloexec=%b\n" name (cloexec fd)

let () =
  let listener = Unix.socket Unix.PF_INET Unix.SOCK_STREAM 0 in
  Unix.set_close_on_exec listener;
  show "placeholder" listener;
  Unix.setsockopt listener Unix.SO_REUSEADDR true;
  Unix.bind listener (Unix.ADDR_INET (Unix.inet_addr_loopback, 0));
  Unix.listen listener 5;
  show "listener" listener;
  let port =
    match Unix.getsockname listener with
    | Unix.ADDR_INET (_, p) -> p
    | _ -> 0
  in
  let client = Unix.socket ~cloexec:true Unix.PF_INET Unix.SOCK_STREAM 0 in
  show "client placeholder" client;
  Unix.connect client (Unix.ADDR_INET (Unix.inet_addr_loopback, port));
  show "client" client;
  let conn, _ = Unix.accept ~cloexec:true listener in
  show "accepted" conn;
  let plain = Unix.socket Unix.PF_INET Unix.SOCK_STREAM 0 in
  show "plain socket" plain;
  let a, b = Unix.socketpair ~cloexec:true Unix.PF_UNIX Unix.SOCK_STREAM 0 in
  show "pair a" a; show "pair b" b;
  let c, d = Unix.socketpair Unix.PF_UNIX Unix.SOCK_STREAM 0 in
  show "plain pair" c;
  Unix.clear_close_on_exec listener;
  show "listener cleared" listener;
  List.iter Unix.close [ listener; client; conn; plain; a; b; c; d ]
