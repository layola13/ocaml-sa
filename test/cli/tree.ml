(* Directory listing with sizes, biggest first, like a small du. *)
let rec walk dir =
  Sys.readdir dir |> Array.to_list |> List.sort compare
  |> List.concat_map (fun name ->
         let path = Filename.concat dir name in
         if Sys.is_directory path then walk path
         else [(path, In_channel.with_open_bin path (fun ic -> Int64.to_int (In_channel.length ic)))])

let human n =
  if n < 1024 then Printf.sprintf "%dB" n
  else if n < 1024 * 1024 then Printf.sprintf "%.1fK" (float_of_int n /. 1024.)
  else Printf.sprintf "%.1fM" (float_of_int n /. 1048576.)

let () =
  let root = if Array.length Sys.argv > 1 then Sys.argv.(1) else "." in
  let files = walk root |> List.sort (fun (_, a) (_, b) -> compare b a) in
  files |> List.iter (fun (p, n) -> Printf.printf "%8s  %s\n" (human n) p);
  Printf.printf "%d files, %s in all\n" (List.length files)
    (human (files |> List.fold_left (fun a (_, n) -> a + n) 0))
