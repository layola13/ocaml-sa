(* Binding operators. The order prints are the point: bound
   expressions run left to right and each and operator fires as soon
   as its right side lands, which is not what ordinary application
   does with arguments. Result.bind under a local alias is ococ's
   shape, 739 times over. *)
let (let*) = Result.bind

let parse s =
  let* n = int_of_string_opt s |> Option.to_result ~none:"not a number" in
  let* m = if n >= 0 then Ok (n * 2) else Error "negative" in
  Ok (m + 1)

module Opt = struct
  let (let+) x f = Option.map f x
  let (and+) a b = match a, b with Some x, Some y -> Some (x, y) | _ -> None
end

let traced name v = print_endline name; v

let (let/) x f = print_endline "let/"; f x
let (and/) a b = print_endline "and/"; (a, b)

let () =
  (match parse "20", parse "-1", parse "x" with
   | Ok a, Error b, Error c -> Printf.printf "parse %d %s %s\n" a b c
   | _ -> print_endline "parse wrong");
  let open Opt in
  (match (let+ x = Some 3 and+ y = Some 4 and+ z = Some 5 in x + y + z) with
   | Some n -> Printf.printf "opt %d\n" n
   | None -> print_endline "opt wrong");
  (match (let+ x = Some 3 and+ _y = None in x) with
   | None -> print_endline "opt none"
   | Some _ -> print_endline "opt none wrong");
  (* Patterns in the binding, a wildcard, and nesting. *)
  let (let*) = Result.bind in
  (match
     let* (a, b) = Ok (1, 2) in
     let* _ = Ok () in
     let* c = Ok (a + b) in
     Ok (c * 10)
   with
   | Ok n -> Printf.printf "pattern %d\n" n
   | Error _ -> print_endline "pattern wrong");
  (* A failing pattern raises Match_failure where stock raises it. *)
  (try
     let* (Some n) = Ok None in
     Printf.printf "no raise %d\n" n; Ok ()
   with Match_failure _ -> print_endline "match failure"; Ok ())
  |> ignore;
  (* Order: e1, e2, and/, e3, and/, let/, body. *)
  let total =
    let/ (x, _) = traced "e1" (1, 0)
    and/ (y, _) = traced "e2" (2, 0)
    and/ (z, _) = traced "e3" (3, 0) in
    print_endline "body"; x + y + z
  in
  Printf.printf "total %d\n" total;
  (* Captures and a loop, so the closure is a real one. *)
  let base = 100 in
  let rec loop n acc =
    if n = 0 then acc
    else
      match (let* k = Ok n in Ok (k + base)) with
      | Ok v -> loop (n - 1) (acc + v)
      | Error _ -> acc
  in
  Printf.printf "loop %d\n" (loop 10000 0);
  (* Short-circuit: the body of a failed bind never runs. *)
  (match (let* x = Error "stop" in print_endline "ran"; Ok x) with
   | Error s -> Printf.printf "short %s\n" s
   | Ok _ -> print_endline "short wrong")
