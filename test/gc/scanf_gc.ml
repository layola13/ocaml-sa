(* Scanning under a capped heap with poisoned dead blocks. A scan
   allocates a buffer, a token buffer, the reader list and the
   argument list, and the buffer itself has to survive collections
   between scans with its lookahead character intact. The retained
   table is verified by content at the end, so a missed root in any
   of that shows up as a wrong checksum rather than as a pass. *)

let () =
  let table = Hashtbl.create 64 in
  let total = ref 0 in
  for round = 0 to 199 do
    let text =
      String.concat "\n"
        (List.init 20 (fun i ->
             Printf.sprintf "key%d=%d %d.5 tag-%d" i
               (round * 20 + i) i i))
    in
    let ib = Scanf.Scanning.from_string text in
    for _ = 1 to 20 do
      let key, n, x, tag =
        Scanf.bscanf ib " %[^=]=%d %f %s"
          (fun k n x t -> (k, n, x, t))
      in
      total := !total + n + int_of_float x + String.length tag;
      Hashtbl.replace table key (n, tag)
    done;
    (* Formats read from input allocate a format tree per call,
       which is the other shape worth collecting in the middle of. *)
    let f = Scanf.format_from_string "%05d/%s" "%d/%s" in
    total :=
      !total + Scanf.sscanf "00042/x" f (fun n s -> n + String.length s)
  done;
  let check =
    Hashtbl.fold (fun k (n, t) acc -> acc + n + String.length k + String.length t)
      table 0
  in
  Printf.printf "total %d keys %d check %d\n" !total (Hashtbl.length table)
    check
