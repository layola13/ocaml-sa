(* Sum a CSV column by category, skipping and reporting bad rows. *)
let parse_row line =
  match String.split_on_char ',' line with
  | [name; category; amount] ->
      float_of_string_opt (String.trim amount)
      |> Option.to_result ~none:("bad amount: " ^ line)
      |> Result.map (fun a -> (String.trim name, String.trim category, a))
  | _ -> Error ("wrong fields: " ^ line)

let () =
  let path = Sys.argv.(1) in
  let rows =
    In_channel.with_open_text path In_channel.input_all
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
  |> List.iter (fun e -> Printf.eprintf "skipped %s\n" e)
