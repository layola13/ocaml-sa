(* wc: lines, words, bytes, with a total. *)
let count path =
  try
    let content = In_channel.with_open_bin path In_channel.input_all in
    let lines = String.fold_left (fun n c -> if c = '\n' then n + 1 else n) 0 content in
    let words =
      content
      |> String.map (fun c -> if List.mem c [' '; '\n'; '\t'; '\r'] then ' ' else c)
      |> String.split_on_char ' '
      |> List.filter (fun w -> w <> "")
      |> List.length
    in
    Some (lines, words, String.length content, path)
  with Sys_error msg -> Printf.eprintf "wc: %s\n" msg; None

let () =
  let files = Sys.argv |> Array.to_list |> List.tl in
  let results = files |> List.filter_map count in
  results |> List.iter (fun (l, w, b, p) -> Printf.printf "%7d %7d %7d %s\n" l w b p);
  if List.length results > 1 then
    results
    |> List.fold_left (fun (l, w, b) (l', w', b', _) -> (l + l', w + w', b + b')) (0, 0, 0)
    |> fun (l, w, b) -> Printf.printf "%7d %7d %7d total\n" l w b
