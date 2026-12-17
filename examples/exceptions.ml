(* 异常：自定义的、内置的，还有收尾保证。
   异常是真值，能带数据；Fun.protect 保证 finally 在哪条路上都跑。 *)

exception Parse_error of string * int

let parse_int s =
  let n = String.length s in
  let rec go i acc =
    if i = n then acc
    else
      let c = s.[i] in
      if c < '0' || c > '9' then raise (Parse_error (s, i));
      go (i + 1) (acc * 10 + (Char.code c - Char.code '0'))
  in
  if n = 0 then raise (Parse_error (s, 0));
  go 0 0

let try_parse s =
  match parse_int s with
  | n -> s ^ " is " ^ string_of_int n
  | exception Parse_error (_, i) ->
      s ^ " goes wrong at character " ^ string_of_int i

let () =
  List.iter (fun s -> print_endline (try_parse s)) [ "42"; "007"; "12x3"; "" ];

  let safe_div a b =
    try string_of_int (a / b) with Division_by_zero -> "nope"
  in
  print_endline ("10 / 3 = " ^ safe_div 10 3 ^ ", 10 / 0 = " ^ safe_div 10 0);
  print_endline
    (try ignore (List.hd []); "unreachable"
     with Failure msg -> "List.hd said: " ^ msg);
  print_endline
    (try ignore ([| 1; 2 |].(5)); "unreachable"
     with Invalid_argument msg -> "array said: " ^ msg);

  (* finally 在正常和抛错两条路上都跑，这就是 protect 的全部意义。 *)
  let log = ref [] in
  let work fail =
    Fun.protect
      ~finally:(fun () -> log := "cleaned" :: !log)
      (fun () -> if fail then raise Not_found else "done")
  in
  print_endline (work false);
  print_endline (try work true with Not_found -> "caught");
  print_endline ("cleanups: " ^ string_of_int (List.length !log))
