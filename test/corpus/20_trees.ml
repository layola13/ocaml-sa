type tree = Leaf | Node of tree * int * tree
let rec insert x = function
  | Leaf -> Node (Leaf, x, Leaf)
  | Node (l, v, r) ->
      if x < v then Node (insert x l, v, r)
      else if x > v then Node (l, v, insert x r)
      else Node (l, v, r)
let rec mem x = function
  | Leaf -> false
  | Node (l, v, r) -> if x = v then true else if x < v then mem x l else mem x r
let rec total = function Leaf -> 0 | Node (l, v, r) -> total l + v + total r
let rec inorder t acc =
  match t with Leaf -> acc | Node (l, v, r) -> inorder l (v :: inorder r acc)
let rec from_list t = function [] -> t | h :: rest -> from_list (insert h t) rest
let opt_map f = function None -> None | Some _ -> f
let () =
  let t = from_list Leaf [5;3;8;1;4;7;9;2;6;5] in
  print_int (total t); print_newline ();
  print_int (if mem 7 t && not (mem 10 t) then 1 else 0); print_newline ();
  print_int (if inorder t [] = [1;2;3;4;5;6;7;8;9] then 1 else 0); print_newline ();
  (* options through functions, nested *)
  let x = Some (Some 41) in
  print_int (match x with Some (Some n) -> n + 1 | _ -> 0); print_newline ();
  print_int (match opt_map (Some 3) (Some 1) with Some n -> n | None -> 0);
  print_newline ()
