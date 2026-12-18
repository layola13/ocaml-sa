(* A cycle built while Ring initialised, shared by everyone who
   names it afterwards. *)
let alias = Ring.xs
let () =
  Printf.printf "%s %b %b\n"
    (String.concat " " (List.map string_of_int (Ring.take 6 Ring.xs)))
    (alias == Ring.xs) (List.tl (List.tl Ring.xs) == Ring.xs);
  Printf.printf "root %d kid %d back %b up %b\n" Ring.root.id
    Ring.root.kids.(0).id (Ring.root.kids.(0).kids.(0) == Ring.root)
    (Ring.root.kids.(0).parent == Ring.root)
