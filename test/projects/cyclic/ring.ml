type node = { id : int; kids : node array; parent : node }
let rec root = { id = 1; kids = [| kid |]; parent = root }
and kid = { id = 2; kids = [| root |]; parent = root }
let rec xs = 1 :: 2 :: xs
let rec take n = function
  | [] -> []
  | x :: rest -> if n = 0 then [] else x :: take (n - 1) rest
