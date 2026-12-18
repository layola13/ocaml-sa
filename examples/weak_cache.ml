(* A cache that doesn't keep its keys alive. An ephemeron table
   holds a value only while somebody else holds the key, so a
   memo table over values you don't own can't leak: when the
   program drops a key, the entry goes with it. Weak and
   Ephemeron here are the stock 4.14.1 sources over this
   compiler's collector. *)

module Cache = Ephemeron.K1.Make (struct
  type t = string
  let equal = String.equal
  let hash = Hashtbl.hash
end)

let expensive s =
  (* Pretend this is slow. *)
  String.fold_left (fun a c -> a * 31 + Char.code c) 7 s mod 100000

let cache = Cache.create 16

let lookups = ref 0

let cached s =
  match Cache.find_opt cache s with
  | Some v -> v
  | None ->
      incr lookups;
      let v = expensive s in
      Cache.add cache s v;
      v

(* The transient keys live and die in here, so nothing outside
   this function still names them when the collection runs. *)
let flood () =
  let total = ref 0 in
  for i = 1 to 2000 do
    total := !total + cached (Printf.sprintf "transient-%d" i)
  done;
  !total

let () =
  let keep = List.map (fun i -> Printf.sprintf "keep-%d" i) [1;2;3;4;5] in
  List.iter (fun k -> ignore (cached k)) keep;
  let total = flood () in
  Gc.full_major ();
  Cache.clean cache;
  Printf.printf "flood total %d\n" total;
  Printf.printf "cache holds %d entries after the flood\n" (Cache.length cache);
  let before = !lookups in
  let again = List.map cached keep in
  Printf.printf "kept keys still hit: %b, values %s\n"
    (!lookups = before)
    (String.concat "," (List.map string_of_int again));
  (* Weak pointers and finalisers, briefly: a weak slot empties
     when its value dies, and a finaliser runs once for it. *)
  let finalised = ref 0 in
  let make w =
    let v = String.make 100 'x' in
    Weak.set w 0 (Some v);
    Gc.finalise (fun _ -> incr finalised) v
  in
  let w = Weak.create 1 in
  make w;
  Gc.full_major ();
  (* The finaliser keeps the value alive for that one collection;
     the next one collects it and the weak slot empties. *)
  let ran = !finalised in
  Gc.full_major ();
  Printf.printf "finaliser ran %d time(s), weak slot alive after: %b\n"
    ran (Weak.check w 0)
