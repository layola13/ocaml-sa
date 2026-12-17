let pi n = print_int n; print_newline ()

let () =
  pi (Seq.fold_left ( + ) 0 (Seq.take 10 (Seq.ints 1)));
  pi (Seq.length (Seq.take 5 (Seq.repeat 3)));
  Seq.iter (fun x -> print_int x; print_char ' ')
    (Seq.map (fun x -> x * x) (Seq.take 4 (Seq.ints 1)));
  print_newline ();
  pi (match Seq.uncons (Seq.ints 5) with
      | Some (x, _) -> x
      | None -> -1);
  pi (Seq.fold_left ( + ) 0
        (Seq.filter (fun x -> x mod 2 = 0) (Seq.take 10 (Seq.ints 0))));
  pi (Seq.fold_left ( + ) 0 (Seq.append (Seq.return 1) (Seq.return 2)));
  pi (Seq.fold_left ( + ) 0
        (Seq.flat_map (fun x -> Seq.return (x * 10)) (Seq.take 3 (Seq.ints 1))));
  pi (Seq.fold_left ( + ) 0 (Seq.zip (Seq.ints 0) (Seq.ints 10)
                               |> Seq.map (fun (a, b) -> a + b)
                               |> Seq.take 3));
  pi (Seq.find (fun x -> x > 3) (Seq.ints 0) |> Option.value ~default:(-1));
  pi (Seq.compare compare (Seq.return 1) (Seq.return 2));
  pi (if Seq.equal ( = ) (Seq.return 1) (Seq.return 1) then 1 else 0);
  let memo = Seq.memoize (Seq.map (fun x -> print_string "m"; x) (Seq.ints 0)) in
  pi (Seq.fold_left ( + ) 0 (Seq.take 3 memo));
  print_newline ();
  pi (Seq.fold_left ( + ) 0 (Seq.take 3 memo));
  print_newline ();
  pi (Option.value ~default:9 None);
  pi (Option.map (fun x -> x + 1) (Some 1) |> Option.value ~default:0);
  pi (Option.bind (Some 3) (fun x -> Some (x * 2)) |> Option.value ~default:0);
  pi (Option.fold ~none:1 ~some:(fun x -> x + 1) (Some 4));
  pi (if Option.is_some (Some 1) then 1 else 0);
  pi (if Option.is_none None then 1 else 0);
  pi (Option.compare compare (Some 1) (Some 2));
  pi (if Option.equal ( = ) None None then 1 else 0);
  pi (Option.to_result ~none:"e" (Some 5)
      |> Result.value ~default:0);
  pi (Result.value ~default:9 (Error "x"));
  pi (Result.map (fun x -> x + 1) (Ok 1) |> Result.value ~default:0);
  pi (Result.bind (Ok 3) (fun x -> Ok (x * 2)) |> Result.value ~default:0);
  pi (Result.fold ~ok:(fun x -> x) ~error:(fun _ -> -1) (Error "e"));
  pi (if Result.is_ok (Ok 1) then 1 else 0);
  pi (if Result.is_error (Error 1) then 1 else 0);
  pi (Result.compare ~ok:compare ~error:compare (Ok 1) (Ok 2));
  pi (Result.to_option (Ok 7) |> Option.value ~default:0)
