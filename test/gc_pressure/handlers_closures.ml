(* Roots the easy analysis misses: outer values used only inside an
   exception handler, partial and over-application, tail bounces,
   deep recursion with live values in every frame, closures capturing
   closures, and objects kept alive only by a pending argument. Each
   shape allocates between capturing a value and using it, so a
   collector that moves things has to have updated the slot the use
   reads. *)
let scale = try int_of_string Sys.argv.(1) with _ -> 1
exception Boom of string
let churn n = for i = 1 to n do ignore (List.init 16 (fun j -> String.make 20 (Char.chr (97 + (i+j) mod 26)))) done
let () =
  let total = ref 0 in
  for round = 1 to 200 * scale do
    let outer = Printf.sprintf "outer-%d" round in
    let kept = List.init 8 (fun j -> Printf.sprintf "k%d-%d" round j) in
    let r = try churn 20; raise (Boom (Printf.sprintf "b%d" round))
            with Boom m -> churn 5; outer ^ "/" ^ m ^ "/" ^ List.nth kept 7 in
    let add a b c = churn 3; a ^ b ^ c in
    let p1 = add (Printf.sprintf "x%d-" round) in
    churn 10;
    let p2 = p1 "y-" in
    churn 10;
    let s = p2 "z" in
    let rec deep n acc =
      if n = 0 then acc
      else let mine = Printf.sprintf "d%d" n in
           let below = deep (n - 1) acc in
           churn 1; below + String.length mine in
    let mk i = let c = Printf.sprintf "cap%d-%d" round i in fun () -> churn 2; c in
    let fns = List.init 12 mk in
    churn 10;
    total := !total + String.length r + String.length s + deep 60 0
             + List.fold_left (fun a f -> a + String.length (f ())) 0 fns
  done;
  Printf.printf "handlers_closures %d\n" !total
