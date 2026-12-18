(* Cycles through Marshal: a cycle this compiler built with let rec,
   rather than one tied by hand with mutation, has to come back as a
   cycle, with the sharing physical. *)
type node = { id : int; kids : node array; parent : node }
let rec root = { id = 1; kids = [| kid |]; parent = root }
and kid = { id = 2; kids = [| root |]; parent = root }
let rec xs = 1 :: ys and ys = 2 :: xs

let () =
  let s = Marshal.to_string (root, xs) [] in
  let root2, xs2 = (Marshal.from_string s 0 : node * int list) in
  Printf.printf "bytes %d root %d kid %d back %b up %b fresh %b\n"
    (String.length s) root2.id root2.kids.(0).id
    (root2.kids.(0).kids.(0) == root2) (root2.kids.(0).parent == root2)
    (root2 != root);
  Printf.printf "list %d %d ring %b fresh %b\n" (List.hd xs2)
    (List.hd (List.tl xs2)) (List.tl (List.tl xs2) == xs2) (xs2 != xs);
  (* Sharing inside one stream survives, which is the part a naive
     tree walk would lose. *)
  let s = Marshal.to_string (root, root, xs, List.tl xs) [] in
  let a, b, c, d =
    (Marshal.from_string s 0 : node * node * int list * int list)
  in
  Printf.printf "shared %b %b\n" (a == b) (List.tl c == d)
