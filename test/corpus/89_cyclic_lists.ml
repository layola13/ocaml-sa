(* Cyclic lists: the address exists before the fields do, so the
   tail really is the list itself and not a copy of it. Physical
   equality is the point of most of these checks; taking a prefix
   alone would pass with an unfolding implementation too. *)
let rec take n = function
  | [] -> []
  | x :: xs -> if n = 0 then [] else x :: take (n - 1) xs

let show xs = String.concat " " (List.map string_of_int xs)

let rec ones = 1 :: ones
let rec ab = 1 :: ba and ba = 2 :: ab
let rec long = 1 :: 2 :: 3 :: long
let rec shared = 9 :: tail and tail = 8 :: tail
let rec with_plain = n :: with_plain and n = 42

let make x = let rec xs = x :: xs in xs

exception Loop of int list

let () =
  Printf.printf "ones %s self %b\n" (show (take 5 ones)) (List.tl ones == ones);
  Printf.printf "ab %s ba %s back %b cross %b\n" (show (take 6 ab))
    (show (take 6 ba)) (List.tl (List.tl ab) == ab) (List.tl ab == ba);
  Printf.printf "long %s third %b\n" (show (take 7 long))
    (List.tl (List.tl (List.tl long)) == long);
  Printf.printf "shared %s tailself %b nothead %b\n" (show (take 4 shared))
    (List.tl (List.tl shared) == List.tl shared) (List.tl shared != shared);
  Printf.printf "plain %s\n" (show (take 3 with_plain));
  (* Each call builds its own cycle. *)
  let a = make 7 and b = make 7 in
  Printf.printf "fresh %b %b %d %d\n" (a != b) (List.tl a == a)
    (List.hd a) (List.hd b);
  (* A cycle through an exception and through a pattern. *)
  (match (try raise (Loop ab) with Loop xs -> xs) with
   | x :: y :: rest ->
       Printf.printf "exn %d %d same %b\n" x y (rest == ab)
   | _ -> print_endline "exn wrong shape");
  (* Nested: a local recursive group inside a function that also
     closes over the top-level cycle. *)
  let f k =
    let rec xs = k :: ys and ys = List.hd ones :: xs in
    (take 4 xs, List.tl (List.tl xs) == xs)
  in
  let xs, same = f 5 in
  Printf.printf "nested %s %b\n" (show xs) same;
  (* Mutation elsewhere does not disturb the cycle, and a ref can
     hold one like any other value. *)
  let cell = ref ones in
  cell := ab;
  Printf.printf "cell %s\n" (show (take 4 !cell))
