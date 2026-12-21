(* Blocks that meet a collection while they are still being built: an
   array literal whose elements allocate hard, Array.init and
   List.init the same way, a cyclic value patched after the fact, a
   recursive closure group, and lazy suspensions that are old by the
   time they are forced into young results. These are the cases where
   "initialization needs no barrier" stops being true. *)
let scale = try int_of_string Sys.argv.(1) with _ -> 1
let churn n =
  let acc = ref 0 in
  for i = 1 to n do
    acc := !acc + List.length (List.init 12 (fun j -> String.make 16 (Char.chr (97 + (i+j) mod 26))))
  done; !acc
type 'a cell = { mutable next : 'a cell; item : 'a }
let () =
  let total = ref 0 in
  for round = 1 to 60 * scale do
    let lit = [| (ignore (churn 30); Printf.sprintf "a%d" round);
                 (ignore (churn 30); Printf.sprintf "b%d" round);
                 (ignore (churn 30); String.make 40 'z');
                 (ignore (churn 30); Printf.sprintf "d%d-%d" round (churn 5)) |] in
    let arr = Array.init 300 (fun i -> ignore (churn 3); (i, Printf.sprintf "e%d-%d" round i)) in
    let lst = List.init 200 (fun i -> ignore (churn 3); Printf.sprintf "l%d" i) in
    total := !total + String.length lit.(3) + fst arr.(299)
             + String.length (snd arr.(150)) + List.length lst
  done;
  (* Cyclic, built by back-patching, then walked after much churn. *)
  let rec c1 = { next = c2; item = "one" } and c2 = { next = c3; item = "two" }
      and c3 = { next = c1; item = "three" } in
  let rec even n = if n = 0 then true else (ignore (churn 2); odd (n-1))
      and odd n = if n = 0 then false else even (n-1) in
  ignore (churn (200 * scale));
  let names = ref [] and c = ref c1 in
  for _ = 1 to 7 do names := !c.item :: !names; c := !c.next done;
  (* Old suspensions, young results; one of them raises. *)
  let lazies = Array.init 40 (fun i -> lazy (ignore (churn 20); List.init 8 (fun j -> Printf.sprintf "z%d-%d" i j))) in
  let bad = lazy (ignore (churn 20); raise (Failure "lazy-boom")) in
  ignore (churn (200 * scale));
  let lsum = Array.fold_left (fun a l -> a + List.length (Lazy.force l)) 0 lazies in
  let msg = try ignore (Lazy.force bad); "none" with Failure m -> m in
  let msg2 = try ignore (Lazy.force bad); "none" with Failure m -> m in
  Printf.printf "half_built %d %s %b %d %s %s %s\n" !total
    (String.concat "," (List.rev !names)) (even 40) lsum msg msg2
    (List.hd (Lazy.force lazies.(39)))
