(* A hundred channels open at once, written round-robin so every
   buffer holds something, then flush_all and a directory full of
   the evidence. Reading them back goes through readdir, sorted. *)
let () =
  Sys.mkdir "many" 0o755;
  let ocs =
    Array.init 100 (fun i ->
      open_out_bin (Printf.sprintf "many/f%03d" i))
  in
  for round = 0 to 9 do
    Array.iteri
      (fun i oc -> output_string oc
                     (Printf.sprintf "file %d round %d\n" i round))
      ocs
  done;
  flush_all ();
  let ic = open_in_bin "many/f042" in
  print_endline ("f042 after flush_all " ^ string_of_int (in_channel_length ic));
  close_in ic;
  Array.iter close_out ocs;
  let names = List.sort String.compare (Array.to_list (Sys.readdir "many")) in
  print_endline ("files " ^ string_of_int (List.length names)
                 ^ " first " ^ List.hd names
                 ^ " last " ^ List.nth names 99);
  let total = ref 0 and digests = Buffer.create 1024 in
  List.iter
    (fun n ->
       let ic = open_in_bin ("many/" ^ n) in
       total := !total + in_channel_length ic;
       Buffer.add_string digests (Digest.to_hex (Digest.channel ic (-1)));
       close_in ic)
    names;
  print_endline ("total bytes " ^ string_of_int !total
                 ^ " digest of digests "
                 ^ Digest.to_hex (Digest.string (Buffer.contents digests)))
