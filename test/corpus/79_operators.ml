(* The pipeline shapes the type checker does not rewrite for us: a
   function literal on the right, (|>) as a value, @@, and a loop
   whose tail call is written as a pipeline. Effects on both sides
   lock the evaluation order stock uses, value before function. *)
let log = ref []
let mark s v = log := s :: !log; v
let show () = String.concat "," (List.rev !log)

let () =
  let r = mark "x" 1 |> mark "f" (fun n -> n + 1) in
  print_endline (show () ^ " " ^ string_of_int r);
  log := [];
  let r = mark "f" (fun n -> n + 1) @@ mark "x" 1 in
  print_endline (show () ^ " " ^ string_of_int r);
  print_endline
    ([ "OCaml"; "SA"; "x86-64" ]
     |> List.fold_left (fun (n, t) s -> (n + 1, t + String.length s)) (0, 0)
     |> fun (n, t) -> string_of_int n ^ " names, " ^ string_of_int t);
  let pipe = ( |> ) in
  print_endline (string_of_int (pipe 4 (fun n -> n * n)));
  let into = ( |> ) 5 in
  print_endline (string_of_int (into (fun n -> n + 2)));
  print_endline (string_of_int ((fun a -> a + 1) @@ (fun a -> a * 2) @@ 3));
  print_endline (string_of_int ((3 |> fun a b -> a * b) 7));
  let rec loop n =
    if n = 0 then "done" else n - 1 |> fun m -> loop m
  in
  print_endline (loop 1000000);
  print_endline (string_of_bool (true & (1 < 2)));
  print_endline (string_of_bool (false or (2 < 1)))
