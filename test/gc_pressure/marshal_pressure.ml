(* Marshal in both directions under pressure. Reading allocates as it
   goes and keeps an object table and a parent stack of bare
   addresses, which is exactly what a moving collector invalidates;
   shared and cyclic structure is where a stale table entry shows up
   as a broken identity rather than a crash, so identities are
   checked with ==, not just content. *)
let scale = try int_of_string Sys.argv.(1) with _ -> 1
type node = { id : int; name : string; mutable kids : node list; mutable up : node option }
let () =
  let shared = List.init 50 (fun i -> Printf.sprintf "shared-%d" i) in
  let root = { id = 0; name = "root"; kids = []; up = None } in
  let kids = List.init 60 (fun i ->
    { id = i + 1; name = Printf.sprintf "kid-%d" i; kids = []; up = Some root }) in
  root.kids <- kids;
  List.iter (fun k -> k.kids <- [root; k]) kids;   (* cycles and self loops *)
  let payload = (root, shared, shared, Array.init 500 (fun i -> (i, Printf.sprintf "p%d" i, shared))) in
  let bytes = Marshal.to_bytes payload [] in
  let total = ref 0 in
  for round = 1 to 25 * scale do
    let (r, s1, s2, arr) = (Marshal.from_bytes bytes 0 : node * string list * string list * (int * string * string list) array) in
    let ident = (s1 == s2) && (snd (let (_,_,c) = arr.(7) in (0,c)) == s1)
                && (match (List.hd r.kids).up with Some u -> u == r | None -> false)
                && (List.hd (List.hd r.kids).kids == r) in
    if not ident then failwith "sharing lost";
    total := !total + List.length r.kids + Array.length arr + String.length (List.hd s1)
             + (List.nth r.kids 59).id;
    ignore (List.init 40 (fun j -> String.make 50 (Char.chr (97 + (round+j) mod 26))))
  done;
  (* Closures do not marshal here; strings with every byte value do. *)
  let all = Bytes.init 4096 (fun i -> Char.chr (i mod 256)) in
  let back = (Marshal.from_bytes (Marshal.to_bytes all []) 0 : bytes) in
  Printf.printf "marshal_pressure %d %d %b %s\n" !total (Bytes.length bytes)
    (back = all) (List.nth shared 49)
