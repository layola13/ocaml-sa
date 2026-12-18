(* Every thread churns garbage and keeps a live set with a known
   checksum; some threads also force collections while the others
   are mid-allocation. Run this under OCAML_SA_GC_EVERY=1 and under
   a 1MiB cap with poison too -- the harness variants say so, and
   the output must not change. *)
let scale = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 1
type tree = Leaf of int | Node of tree * string * tree
let rec build d n =
  if d = 0 then Leaf n
  else Node (build (d-1) (n*2), Printf.sprintf "n%d-%d" d n, build (d-1) (n*2+1))
let rec checksum = function
  | Leaf n -> n
  | Node (l, s, r) -> checksum l + String.length s * 7 + checksum r
let () =
  let n = 6 and rounds = 60 * scale in
  let sums = Array.make n 0 in
  let ts = List.init n (fun t -> Thread.create (fun () ->
    let live = ref [] in
    for r = 1 to rounds do
      (* garbage: lists, strings, closures, float arrays *)
      let junk = List.init 400 (fun i ->
        (i + r, String.make (i mod 64) 'x', (fun y -> y + i), [| float i; float r |])) in
      ignore (Sys.opaque_identity junk);
      if r mod 6 = 0 then live := build 7 (t * 1000 + r) :: !live;
      if r mod 15 = t then Gc.full_major ()
    done;
    sums.(t) <- List.fold_left (fun a tr -> a + checksum tr) 0 !live) ()) in
  List.iter Thread.join ts;
  (* the same computation single-threaded is the referee inside the
     program, so the schedule cannot hide a lost root *)
  let expect t =
    let live = ref [] in
    for r = 1 to rounds do
      if r mod 6 = 0 then live := build 7 (t * 1000 + r) :: !live
    done;
    List.fold_left (fun a tr -> a + checksum tr) 0 !live in
  Printf.printf "checksums_match=%b total=%d\n"
    (Array.for_all (fun t -> sums.(t) = expect t) (Array.init n (fun i -> i)))
    (Array.fold_left (+) 0 sums);
  Gc.full_major ();
  let st = Gc.stat () in
  Printf.printf "collections_happened=%b live_positive=%b\n"
    (st.Gc.major_collections > 0) (st.Gc.live_words > 0)
