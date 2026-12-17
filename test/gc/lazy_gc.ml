(* Lazy forcing under collection. During a force, the original
   closure's only reference is a runtime local (the block holds the
   blackhole), and the thunk here allocates enough to collect
   several times before it answers. *)
let churn n = let a = ref 0 in
  for i = 1 to n do a := !a + String.length (Printf.sprintf "%d-%d" i i) done; !a
let () =
  let total = ref 0 in
  for i = 1 to 400 do
    let captured = List.init 30 (fun j -> (i + j, string_of_int (i + j))) in
    let l = lazy (let _ = churn 300 in
                  List.fold_left (fun a (n, s) -> a + n + String.length s) 0 captured) in
    let m = Lazy.map (fun x -> x + churn 50 mod 3) l in
    total := !total + Lazy.force m mod 1009;
    total := !total + Lazy.force l mod 7
  done;
  let bad = lazy (let _ = churn 200 in failwith "remembered") in
  let msg = try Lazy.force bad with Failure s -> s in
  let msg2 = try Lazy.force bad with Failure s -> s ^ "!" in
  Printf.printf "total=%d %s %s\n" !total msg msg2
