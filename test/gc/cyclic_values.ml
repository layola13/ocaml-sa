(* Recursive values against a capped heap with poison. The retained
   ring is verified by content and by identity at the end, dropped
   cycles have to be reclaimed for the loop to fit at all, and the
   churn inside each right-hand side forces collections while a
   placeholder is still zeros -- the moment this section has to get
   right, because the marker meets a block nobody has filled yet. *)
type node = { id : int; name : string; kids : node array; parent : node }

let churn n =
  let a = ref 0 in
  for i = 1 to n do a := !a + String.length (string_of_int (i * 7)) done;
  !a

let make i =
  let rec root =
    let _ = churn 60 in
    { id = i; name = Printf.sprintf "root-%d" i; kids = [| kid |];
      parent = root }
  and kid =
    { id = i + 1; name = Printf.sprintf "kid-%d" i; kids = [| root |];
      parent = root }
  and xs = i :: ys
  and ys = (i + 1) :: xs
  in
  (root, xs)

let () =
  let kept = Array.make 32 (make 0) in
  let acc = ref 0 in
  for i = 1 to 8000 do
    let root, xs = make i in
    acc := !acc + root.kids.(0).id mod 7 + List.hd (List.tl xs) mod 5;
    if i mod 613 = 0 then kept.(i / 613 mod 32) <- (root, xs)
  done;
  Gc.full_major ();
  Array.iter
    (fun (root, xs) ->
      Printf.printf "%s %s back %b up %b ring %b %d\n" root.name
        root.kids.(0).name (root.kids.(0).kids.(0) == root)
        (root.kids.(0).parent == root) (List.tl (List.tl xs) == xs)
        (List.hd xs))
    kept;
  Printf.printf "acc=%d\n" !acc
