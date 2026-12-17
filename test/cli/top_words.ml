(* The ten most common words, lowercased, punctuation stripped. *)
module Counts = Map.Make (String)

let () =
  let n = ref 10 and path = ref "-" in
  Arg.parse
    [ ("-n", Arg.Set_int n, "N how many words to show");
      ("--version", Arg.Unit (fun () -> print_endline "top_words 1.0"; exit 0),
       " print version") ]
    (fun p -> path := p) "usage: top_words [-n N] FILE";
  In_channel.with_open_text !path In_channel.input_all
  |> String.lowercase_ascii
  |> String.map (fun c -> if (c >= 'a' && c <= 'z') || c = '\'' then c else ' ')
  |> String.split_on_char ' '
  |> List.filter (fun w -> String.length w > 2)
  |> List.fold_left
       (fun m w -> Counts.update w (fun o -> Some (Option.value ~default:0 o + 1)) m)
       Counts.empty
  |> Counts.bindings
  |> List.sort (fun (a, x) (b, y) -> if x <> y then compare y x else compare a b)
  |> List.filteri (fun i _ -> i < !n)
  |> List.iteri (fun i (w, c) -> Printf.printf "%2d. %-14s %d\n" (i + 1) w c)
