(* Replace every occurrence in a file, in place, counting the hits. *)
let replace_all ~from ~into s =
  let fl = String.length from and sl = String.length s in
  let b = Buffer.create sl and hits = ref 0 in
  let rec go i =
    if i + fl <= sl && String.sub s i fl = from then begin
      Buffer.add_string b into; incr hits; go (i + fl)
    end else if i < sl then begin Buffer.add_char b s.[i]; go (i + 1) end
  in
  go 0; (Buffer.contents b, !hits)

let () =
  match Sys.argv with
  | [| _; from; into; path |] ->
      let content = In_channel.with_open_bin path In_channel.input_all in
      let updated, hits = replace_all ~from ~into content in
      Out_channel.with_open_bin path (fun oc -> Out_channel.output_string oc updated);
      Printf.printf "%s: %d replacement%s\n" path hits (if hits = 1 then "" else "s")
  | _ ->
      Printf.eprintf "usage: replace FROM INTO FILE\n"; exit 2
