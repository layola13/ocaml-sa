(* A working set that outgrows the starting heap several times over,
   then mostly dies. The heap has to grow rather than collect itself
   to death, and everything retained gets checked. *)
let () =
  let big = Array.init 4000 (fun i -> (i, String.make 200 (Char.chr (65 + i mod 26)),
                                       List.init 20 (fun j -> i + j))) in
  let check a = Array.fold_left (fun acc (i, s, l) ->
      acc + i mod 17 + String.length s + (if s.[0] = Char.chr (65 + i mod 26) then 1 else 1000)
      + List.hd l mod 5) 0 a in
  let c1 = check big in
  let small = Array.sub big 0 10 in
  for i = 1 to 50000 do ignore (List.init 12 (fun j -> string_of_int (i + j))) done;
  Printf.printf "c1=%d small=%d\n" c1 (check small)
