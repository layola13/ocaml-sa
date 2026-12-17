(* Hashtbl, Map and arrays churned against a retained table, array
   matrix and append (the half-built shapes), and float bit patterns
   that look like addresses held across collections. *)
module M = Map.Make (String)
let () =
  let keep = Hashtbl.create 64 in
  for i = 1 to 200 do Hashtbl.replace keep i (Printf.sprintf "v%d" i) done;
  let acc = ref 0 in
  for round = 1 to 600 do
    let h = Hashtbl.create 32 in
    for i = 1 to 100 do Hashtbl.replace h (i mod 37) (List.init 5 (fun j -> round + i + j)) done;
    let m = List.fold_left (fun m i -> M.add (string_of_int i) (i * round) m) M.empty
              (List.init 60 (fun i -> i)) in
    let mat = Array.make_matrix 12 12 (string_of_int round) in
    let a = Array.append (Array.make 50 round) (Array.init 50 (fun i -> i)) in
    acc := !acc + Hashtbl.length h + M.cardinal m + String.length mat.(11).(11) + a.(99) mod 7
  done;
  (* Floats whose bits are even, aligned and heap-shaped, plus real
     floats unboxed across allocation. The marker must not follow
     any of them into the middle of a block. *)
  let fakes = Array.init 100 (fun i ->
    Int64.float_of_bits (Int64.add 0x0000780000000008L (Int64.of_int (i * 16)))) in
  let reals = Array.init 100 (fun i -> float_of_int i *. 1.5) in
  for i = 1 to 20000 do ignore (List.init 16 (fun j -> (i + j, string_of_int j))) done;
  let fsum = Array.fold_left ( +. ) 0. reals in
  let bits = Int64.bits_of_float fakes.(50) in
  Printf.printf "acc=%d keep=%s %s fsum=%.1f bits=%Lx\n" !acc
    (Hashtbl.find keep 7) (Hashtbl.find keep 200) fsum bits
