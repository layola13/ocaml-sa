(* 一个小 wc，AI 写 CLI 时最常见的形状：管道把读文件、数行数词、
   filter_map 掉读不到的、fold 出总计串起来，Printf 对齐输出。
   程序先造两个样本文件，所以在哪儿跑都自包含；把底下的文件
   列表换成 Sys.argv，它就是真工具了，test/cli/wc.ml 是那一版。 *)

let count path =
  try
    let content = In_channel.with_open_bin path In_channel.input_all in
    let lines =
      String.fold_left (fun n c -> if c = '\n' then n + 1 else n) 0 content
    in
    let words =
      content
      |> String.map (fun c ->
             if List.mem c [ ' '; '\n'; '\t'; '\r' ] then ' ' else c)
      |> String.split_on_char ' '
      |> List.filter (fun w -> w <> "")
      |> List.length
    in
    Some (lines, words, String.length content, path)
  with Sys_error msg ->
    Printf.eprintf "wc: %s\n" msg;
    None

let () =
  Out_channel.with_open_text "a.txt" (fun oc ->
      Out_channel.output_string oc "the cat sat\non the mat\nthe dog watched\n");
  Out_channel.with_open_text "b.txt" (fun oc ->
      Out_channel.output_string oc "one two\nthree\n");
  let results = [ "a.txt"; "b.txt"; "missing.txt" ] |> List.filter_map count in
  results
  |> List.iter (fun (l, w, b, p) -> Printf.printf "%7d %7d %7d %s\n" l w b p);
  results
  |> List.fold_left
       (fun (l, w, b) (l', w', b', _) -> (l + l', w + w', b + b'))
       (0, 0, 0)
  |> fun (l, w, b) -> Printf.printf "%7d %7d %7d total\n" l w b
