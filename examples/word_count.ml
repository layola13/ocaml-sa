(* Hashtbl：数词频，它最常见的工作。
   哈希函数和原版逐值一致，所以桶的布局和迭代顺序都跟原版走；
   打印前还是排了序，因为词频表本来就该有序地读。 *)

let () =
  let text =
    "the cat sat on the mat and the dog sat on the log \
     while the cat watched the dog"
  in
  let counts = Hashtbl.create ~random:false 16 in
  List.iter
    (fun w ->
      let n = match Hashtbl.find_opt counts w with Some n -> n | None -> 0 in
      Hashtbl.replace counts w (n + 1))
    (String.split_on_char ' ' text);

  let ranked =
    Hashtbl.fold (fun w n acc -> (w, n) :: acc) counts []
    |> List.sort (fun (a, x) (b, y) ->
           if x <> y then compare y x else compare a b)
  in
  List.iter
    (fun (w, n) -> print_endline ("  " ^ w ^ ": " ^ string_of_int n))
    ranked;
  print_endline ("distinct words: " ^ string_of_int (Hashtbl.length counts));

  (* add 是叠上去的，find_all 看得见每一层，remove 只掀掉最上面那层。 *)
  let h = Hashtbl.create ~random:false 4 in
  Hashtbl.add h "k" 1;
  Hashtbl.add h "k" 2;
  print_endline
    ("stacked: "
    ^ String.concat " " (List.map string_of_int (Hashtbl.find_all h "k")));
  Hashtbl.remove h "k";
  print_endline ("after one remove: " ^ string_of_int (Hashtbl.find h "k"));
  print_endline ("hash of a tuple: " ^ string_of_int (Hashtbl.hash ("cat", 3)))
