(* ococ's shape in miniature: a listener thread blocked in accept,
   a thread per connection, clients in threads, shared counters
   under a mutex. Loopback, ephemeral port, exact totals. *)
let scale = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 1
let () =
  let lsock = Unix.socket Unix.PF_INET Unix.SOCK_STREAM 0 in
  Unix.setsockopt lsock Unix.SO_REUSEADDR true;
  Unix.bind lsock (Unix.ADDR_INET (Unix.inet_addr_loopback, 0));
  Unix.listen lsock 16;
  let port = match Unix.getsockname lsock with
    | Unix.ADDR_INET (_, p) -> p | _ -> assert false in
  let nclients = 6 and per = 50 * scale in
  let served = ref 0 and m = Mutex.create () in
  let handle fd =
    let ic = Unix.in_channel_of_descr fd in
    let oc = Unix.out_channel_of_descr fd in
    (try while true do
       let line = input_line ic in
       Mutex.lock m; incr served; Mutex.unlock m;
       Printf.fprintf oc "echo:%s\n%!" line
     done with End_of_file -> ());
    (try Unix.close fd with _ -> ()) in
  let server = Thread.create (fun () ->
    let handlers = ref [] in
    for _ = 1 to nclients do
      let (fd, _) = Unix.accept lsock in
      handlers := Thread.create handle fd :: !handlers
    done;
    List.iter Thread.join !handlers) () in
  let errors = ref 0 in
  let client c =
    let fd = Unix.socket Unix.PF_INET Unix.SOCK_STREAM 0 in
    Unix.connect fd (Unix.ADDR_INET (Unix.inet_addr_loopback, port));
    let ic = Unix.in_channel_of_descr fd in
    let oc = Unix.out_channel_of_descr fd in
    for i = 1 to per do
      let msg = Printf.sprintf "c%d-%d" c i in
      Printf.fprintf oc "%s\n%!" msg;
      let reply = input_line ic in
      if reply <> "echo:" ^ msg then (Mutex.lock m; incr errors; Mutex.unlock m)
    done;
    Unix.shutdown fd Unix.SHUTDOWN_ALL;
    Unix.close fd in
  let clients = List.init nclients (fun c -> Thread.create client c) in
  List.iter Thread.join clients;
  Thread.join server;
  Unix.close lsock;
  Printf.printf "served=%d expected=%d errors=%d\n" !served (nclients * per) !errors
