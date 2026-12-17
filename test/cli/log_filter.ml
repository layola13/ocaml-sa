(* Keep log lines at or above a level, and count what each level had. *)
type level = Debug | Info | Warn | Error

let level_of_string = function
  | "DEBUG" -> Some Debug | "INFO" -> Some Info
  | "WARN" -> Some Warn | "ERROR" -> Some Error | _ -> None

let rank = function Debug -> 0 | Info -> 1 | Warn -> 2 | Error -> 3
let name = function Debug -> "DEBUG" | Info -> "INFO" | Warn -> "WARN" | Error -> "ERROR"

let parse line =
  match String.index_opt line ' ' with
  | None -> None
  | Some i ->
      String.sub line 0 i |> level_of_string
      |> Option.map (fun l -> (l, String.sub line (i + 1) (String.length line - i - 1)))

let () =
  let threshold = ref Info and path = ref "" in
  Arg.parse
    [ ("-l", Arg.String (fun s -> threshold := Option.value ~default:Info (level_of_string s)),
       "LEVEL minimum level to keep") ]
    (fun p -> path := p)
    "usage: log_filter [-l LEVEL] FILE";
  let lines = In_channel.with_open_text !path In_channel.input_all
              |> String.split_on_char '\n' |> List.filter (fun l -> l <> "") in
  let parsed = lines |> List.filter_map parse in
  parsed
  |> List.filter (fun (l, _) -> rank l >= rank !threshold)
  |> List.iter (fun (l, msg) -> Printf.printf "%-5s %s\n" (name l) msg);
  [Debug; Info; Warn; Error]
  |> List.map (fun l -> (l, parsed |> List.filter (fun (x, _) -> x = l) |> List.length))
  |> List.iter (fun (l, n) -> Printf.printf "%s: %d\n" (name l) n);
  Printf.printf "unparsed: %d\n" (List.length lines - List.length parsed)
