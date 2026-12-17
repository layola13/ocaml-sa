(* Millions of short-lived blocks against a small retained ring.
   Every retained string is checked by content at the end, so a
   missed root turns into a wrong checksum or a crash under the
   poison mode, never a quiet pass. *)
let ring = Array.make 64 ""
let () =
  let acc = ref 0 in
  for i = 1 to 400000 do
    let xs = List.init 12 (fun j -> (i + j, string_of_int (i * 31 + j))) in
    acc := !acc + List.length xs;
    if i mod 997 = 0 then ring.(i / 997 mod 64) <- Printf.sprintf "keep-%d-%s" i (snd (List.nth xs 5));
    let s = String.concat "," (List.map snd xs) in
    acc := !acc + String.length s mod 7
  done;
  Array.iter (fun s -> if s <> "" then print_endline s) ring;
  Printf.printf "acc=%d\n" !acc
