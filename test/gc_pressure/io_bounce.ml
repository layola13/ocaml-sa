(* Blocking IO while another thread collects. One thread sits in a
   pipe read, a select, an accept or a peek with a heap buffer
   waiting; the others churn hard enough that collections certainly
   run underneath it. The kernel must be writing into off-heap
   scratch the whole time, because a moving collector would otherwise
   leave it writing into from-space -- and the checks here (exact
   bytes, untouched sentinels around every offset, a buffer bigger
   than the scratch's first size and one bigger than its page-return
   threshold) are what would notice. Output is deterministic: every
   print happens after a join, and no timing is reported. *)
let scale = try int_of_string Sys.argv.(1) with _ -> 1
let churn n =
  let ring = Array.make 32 "" in
  for i = 1 to n do
    let xs = List.init 24 (fun j -> (j, String.make 32 (Char.chr (97 + (i+j) mod 26)))) in
    ring.(i mod 32) <- Printf.sprintf "c%d-%d" i (List.length xs)
  done; ring.(7)
let pattern n = Bytes.init n (fun i -> Char.chr ((i * 31 + i / 251) mod 256))
let checksum b ofs n =
  let acc = ref 0 in
  for i = ofs to ofs + n - 1 do acc := (!acc * 131 + Char.code (Bytes.get b i)) mod 1000000007 done;
  !acc
let rec write_all fd b ofs n =
  if n > 0 then let w = Unix.write fd b ofs n in write_all fd b (ofs + w) (n - w)
let rec read_all fd b ofs n =
  if n = 0 then () else
  let r = Unix.read fd b ofs n in
  if r = 0 then failwith "short read" else read_all fd b (ofs + r) (n - r)
let () =
  (* A large pipe transfer: the writer blocks in the kernel while the
     reader drains, and a third thread collects underneath both. *)
  let size = 300_000 in
  let src = pattern size in
  let dst = Bytes.make (size + 64) '\xAA' in
  let r, w = Unix.pipe () in
  let spinner = Thread.create (fun () -> ignore (churn (3000 * scale))) () in
  let writer = Thread.create (fun () -> write_all w src 0 size; Unix.close w) () in
  read_all r dst 32 size;
  Thread.join writer; Thread.join spinner; Unix.close r;
  let pipe_ok = checksum dst 32 size = checksum src 0 size
                && Bytes.get dst 31 = '\xAA' && Bytes.get dst (32 + size) = '\xAA' in
  (* One request past the page-return threshold, through a real file,
     plus paths, readdir and channels on the same bytes. *)
  let big = 2_500_000 in
  let data = pattern big in
  let path = Filename.temp_file "ocaml_sa_bounce" ".bin" in
  let fd = Unix.openfile path [Unix.O_WRONLY; Unix.O_TRUNC] 0o600 in
  write_all fd data 0 big;
  Unix.fsync fd; Unix.close fd;
  let spinner = Thread.create (fun () -> ignore (churn (2000 * scale))) () in
  let fd = Unix.openfile path [Unix.O_RDONLY] 0 in
  let back = Bytes.make (big + 16) '\xBB' in
  read_all fd back 8 big;
  Unix.close fd; Thread.join spinner;
  let file_ok = checksum back 8 big = checksum data 0 big && Bytes.get back 7 = '\xBB' in
  let ic = open_in_bin path in
  let head = really_input_string ic 1000 in
  close_in ic;
  let dir = Filename.dirname path in
  let names = Sys.readdir dir in
  let found = Array.exists (fun n -> Filename.concat dir n = path) names in
  Sys.remove path;
  (* select on an empty pipe while another thread churns and then
     writes; then a TCP round trip with a peek that must not consume. *)
  let r, w = Unix.pipe () in
  let t = Thread.create (fun () -> ignore (churn (500 * scale)); ignore (Unix.write w (Bytes.of_string "go") 0 2)) () in
  let (ready, _, _) = Unix.select [r] [] [] 10.0 in
  let two = Bytes.create 2 in
  read_all r two 0 2;
  Thread.join t; Unix.close r; Unix.close w;
  let srv = Unix.socket Unix.PF_INET Unix.SOCK_STREAM 0 in
  Unix.setsockopt srv Unix.SO_REUSEADDR true;
  Unix.bind srv (Unix.ADDR_INET (Unix.inet_addr_loopback, 0));
  Unix.listen srv 4;
  let port = match Unix.getsockname srv with Unix.ADDR_INET (_, p) -> p | _ -> failwith "addr" in
  let msg = pattern 70_000 in
  let server_sum = ref 0 in
  let server = Thread.create (fun () ->
    let (c, _) = Unix.accept srv in
    let buf = Bytes.make 70_008 '\xCC' in
    read_all c buf 4 70_000;
    write_all c buf 4 70_000;
    Unix.close c; server_sum := checksum buf 4 70_000) () in
  let spinner = Thread.create (fun () -> ignore (churn (2000 * scale))) () in
  let cli = Unix.socket Unix.PF_INET Unix.SOCK_STREAM 0 in
  Unix.connect cli (Unix.ADDR_INET (Unix.inet_addr_loopback, port));
  write_all cli msg 0 70_000;
  let peeked = Bytes.make 100 '\x00' in
  let rec peek_some () =
    let n = Unix.recv cli peeked 0 100 [Unix.MSG_PEEK] in
    if n = 0 then peek_some () else n in
  let pn = peek_some () in
  let got = Bytes.make 70_000 '\x00' in
  read_all cli got 0 70_000;
  Unix.close cli; Unix.close srv;
  Thread.join server;
  Thread.join spinner;
  Printf.printf "io_bounce pipe=%b file=%b head=%d found=%b select=%b %s peek=%b tcp=%b\n"
    pipe_ok file_ok (String.length head) found (ready <> []) (Bytes.to_string two)
    (pn > 0 && Bytes.sub peeked 0 pn = Bytes.sub msg 0 pn)
    (checksum got 0 70_000 = checksum msg 0 70_000 && !server_sum = checksum msg 0 70_000)
