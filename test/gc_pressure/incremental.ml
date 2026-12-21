(* A major cycle that takes its time, with the program mutating the
   heap underneath it. The graph is old and shared, slices are asked
   for explicitly between rounds of writes -- young values into old
   blocks, old values into blocks born during the cycle, an
   ephemeron whose data only the ephemeron names, weak keys that die
   and weak keys that do not, finalisers -- and a compaction lands in
   the middle of one cycle on purpose. Under the slice pressure mode
   the automatic cycles crawl too, so a marking pass spans hundreds
   of minor collections; the checksums are what catch a white object
   the collector lost, because losing one does not crash, it reuses
   the space. The printed values are the program's own, never the
   collector's counters, so stock is the referee. *)
let scale = try int_of_string Sys.argv.(1) with _ -> 1
type node = { mutable next : node option; mutable tag : string; id : int }
module E = Ephemeron.K1.Make (struct
  type t = string
  let hash = Hashtbl.hash
  let equal = String.equal
end)
let () =
  let graph =
    Array.init 120 (fun i -> { next = None; tag = Printf.sprintf "n%d" i; id = i })
  in
  for i = 0 to 118 do graph.(i).next <- Some graph.(i + 1) done;
  graph.(119).next <- Some graph.(0);            (* a cycle, old *)
  let ring = Array.make 128 "" in
  let weak = Weak.create 8 in
  let keep = Array.make 4 "" in
  let eph = E.create 16 in
  let keys = Array.make 8 "" in
  let fin = ref 0 in
  let sum = ref 0 in
  for round = 1 to 60 * scale do
    (* writes of every colour combination the program can spell *)
    for i = 0 to 119 do
      if (i + round) mod 7 = 0 then
        graph.(i).tag <- Printf.sprintf "r%d-%d-%s" round i (String.make (i mod 23 + 1) 't');
      if (i + round) mod 11 = 0 then
        graph.(i).next <- Some graph.((i + round) mod 120)
    done;
    (* a block born now, pointing at old white-or-black data *)
    let fresh = { next = Some graph.(round mod 120);
                  tag = String.make 300 'f'; id = 1000 + round } in
    graph.(round mod 120).next <- Some fresh;
    for i = 1 to 400 do
      let xs = List.init 10 (fun j -> (j, String.make 50 'x')) in
      if i mod 25 = 0 then ring.((round * 16 + i / 25) mod 128) <- String.make 3000 'y';
      sum := !sum + List.length xs
    done;
    if round mod 5 = 0 then begin
      let k = Printf.sprintf "key-%d" round in
      keys.(round / 5 mod 8) <- k;
      E.add eph k (List.init 12 (fun j -> Printf.sprintf "data-%d-%d" round j));
      let v = String.make 200 'w' in
      Weak.set weak (round / 5 mod 8) (Some v);
      if round mod 10 = 0 then keep.(round / 10 mod 4) <- v;
      Gc.finalise (fun _ -> incr fin) (String.make 120 'z')
    end;
    ignore (Gc.major_slice 0);
    if round = 30 * scale then Gc.compact ();    (* mid-cycle, on purpose *)
    if round mod 13 = 0 then ignore (Gc.major_slice 5000)
  done;
  Gc.full_major ();
  let walk n =
    let rec go acc k = function
      | None -> acc
      | Some x -> if k = 0 then acc else go (acc + x.id + String.length x.tag) (k - 1) x.next
    in go 0 n (Some graph.(0))
  in
  let eph_sum =
    Array.fold_left (fun a k ->
      match E.find_opt eph k with
      | Some xs -> a + List.fold_left (fun b s -> b + String.length s) 0 xs
      | None -> a) 0 keys
  in
  Printf.printf "sum=%d walk=%d ring=%d eph=%d weak_kept=%d fin_positive=%b %s %s\n"
    !sum (walk 500)
    (Array.fold_left (fun a s -> a + String.length s) 0 ring)
    eph_sum
    (Array.fold_left (fun a s -> a + String.length s) 0 keep)
    (!fin > 0) graph.(3).tag (List.hd (E.find eph keys.(1)))
