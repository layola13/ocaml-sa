(* CSV 按类汇总：坏行不让程序倒下，Result 链把它们挑出来单独报。
   float_of_string 是正确舍入的，所以 0.1 这种数和原版落在同一个
   double 上，%.2f 打出来才对得上。真工具版在 test/cli/csv_sum.ml，
   那版读 Sys.argv 给的文件。 *)

let parse_row line =
  match String.split_on_char ',' line with
  | [ name; category; amount ] ->
      float_of_string_opt (String.trim amount)
      |> Option.to_result ~none:("bad amount: " ^ line)
      |> Result.map (fun a -> (String.trim name, String.trim category, a))
  | _ -> Error ("wrong fields: " ^ line)

let () =
  Out_channel.with_open_text "sales.csv" (fun oc ->
      Out_channel.output_string oc
        "name,category,amount\napples,fruit,12.50\npears,fruit,3.25\n\
         nails,hardware,40\nscrews,hardware,oops\nplums,fruit,0.1\n");
  let rows =
    In_channel.with_open_text "sales.csv" In_channel.input_all
    |> String.split_on_char '\n'
    |> List.filter (fun l -> String.trim l <> "")
    |> List.tl
  in
  let parsed = rows |> List.map parse_row in
  let totals =
    parsed
    |> List.fold_left
         (fun acc -> function
           | Error _ -> acc
           | Ok (_, cat, amount) ->
               let prev = List.assoc_opt cat acc |> Option.value ~default:0. in
               (cat, prev +. amount) :: List.remove_assoc cat acc)
         []
    |> List.sort (fun (a, _) (b, _) -> compare a b)
  in
  totals |> List.iter (fun (c, t) -> Printf.printf "%-12s %9.2f\n" c t);
  Printf.printf "%-12s %9.2f\n" "TOTAL"
    (totals |> List.fold_left (fun a (_, t) -> a +. t) 0.);
  parsed
  |> List.filter_map (function Error e -> Some e | Ok _ -> None)
  |> List.iter (fun e -> Printf.printf "skipped %s\n" e)
