(* The vendored official List, exercised as a user would: the whole
   module is stock 4.14.1 list.ml compiled by ocaml-sa itself. *)
let pi n = print_int n; print_newline ()
let pl l = List.iter (fun x -> print_int x; print_char ' ') l; print_newline ()

let () =
  let l = [ 5; 3; 8; 3; 1 ] in
  pi (List.length l);
  pl (List.map (fun x -> x * 2) l);
  pl (List.filter (fun x -> x mod 2 = 1) l);
  pl (List.sort compare l);
  pl (List.sort_uniq compare l);
  pl (List.stable_sort (fun a b -> compare b a) l);
  pi (List.fold_left ( + ) 0 l);
  pi (List.fold_right ( - ) l 0);
  pl (List.rev l);
  pl ([ 1; 2 ] @ [ 3; 4 ]);
  pl (List.append [ 1 ] [ 2; 3 ]);
  pl (List.concat [ [ 1 ]; []; [ 2; 3 ] ]);
  pl (List.flatten [ [ 1; 2 ]; [ 3 ] ]);
  pi (List.nth l 2);
  pi (match List.nth_opt l 9 with Some x -> x | None -> -1);
  pi (if List.mem 8 l then 1 else 0);
  pi (if List.memq 8 l then 1 else 0);
  pi (List.find (fun x -> x > 4) l);
  pi (match List.find_opt (fun x -> x > 40) l with Some x -> x | None -> -1);
  let a, b = List.partition (fun x -> x < 4) l in
  pl a; pl b;
  let x, y = List.split [ (1, "a"); (2, "b") ] in
  pl x; List.iter print_endline y;
  pl (List.map fst (List.combine [ 1; 2 ] [ 3; 4 ]));
  pi (List.assoc 2 [ (1, 10); (2, 20) ]);
  pi (if List.mem_assoc 3 [ (1, 10) ] then 1 else 0);
  pl (List.map fst (List.remove_assoc 1 [ (1, 10); (2, 20) ]));
  pi (List.init 1000 (fun i -> i) |> List.fold_left ( + ) 0);
  pi (List.init 60 (fun i -> i) |> List.length);
  pl (List.filter_map (fun x -> if x > 2 then Some (x * 10) else None) l);
  pl (List.concat_map (fun x -> [ x; -x ]) [ 1; 2 ]);
  pi (List.compare compare [ 1; 2 ] [ 1; 3 ]);
  pi (if List.equal ( = ) [ 1; 2 ] [ 1; 2 ] then 1 else 0);
  pi (List.fold_left_map (fun acc x -> (acc + x, acc)) 0 [ 1; 2; 3 ] |> fst);
  let _, mapped = List.fold_left_map (fun acc x -> (acc + x, acc)) 0 [ 1; 2; 3 ] in
  pl mapped;
  pi (List.to_seq l |> Seq.fold_left ( + ) 0);
  pl (List.of_seq (Seq.take 3 (Seq.ints 7)));
  (try ignore (List.hd []) with Failure s -> print_endline s);
  (try ignore (List.nth l 99) with Failure s -> print_endline s);
  (try ignore (List.find (fun _ -> false) l) with Not_found -> print_endline "nf");
  (try ignore (List.init (-1) (fun i -> i))
   with Invalid_argument s -> print_endline s);
  pi (List.length (List.init 20000 (fun i -> i)))
