(* A weak cache under pressure: thousands of keys die, a working
   set stays, and the answers have to be the working set's alone.
   If data kept keys alive the count would be the whole history; if
   keys were followed by the marker nothing would ever be erased;
   if a dead slot were left dangling the poison would make the
   checksum garbage. *)
module KH = Ephemeron.K1.Make (struct
    type t = string
    let equal = String.equal
    let hash = Hashtbl.hash
  end)

let churn h n =
  for i = 1 to n do
    let k = Printf.sprintf "dead-%d-%s" i (String.make 40 'x') in
    KH.add h k (i * 7);
    ignore (List.init 50 (fun j -> (j, String.make 20 'y')))
  done

let () =
  let h = KH.create 64 in
  let keys = Array.init 50 (fun i -> Printf.sprintf "key-%d" i) in
  Array.iteri (fun i k -> KH.add h k (i * i + 1)) keys;
  churn h 3000;
  Gc.full_major ();
  KH.clean h;
  let sum = Array.fold_left (fun a k -> a + KH.find h k) 0 keys in
  Printf.printf "cache %d %d\n" (KH.length h) sum;
  churn h 3000;
  Gc.full_major ();
  KH.clean h;
  Printf.printf "cache again %d %d %s\n" (KH.length h)
    (Array.fold_left (fun a k -> a + KH.find h k) 0 keys) keys.(49);
  (* Weak arrays of big blocks, mostly dead. *)
  let w = Weak.create 2000 in
  let live = ref [] in
  let fill () =
    for i = 0 to 1999 do
      let v = Array.init 30 (fun j -> i * 100 + j) in
      Weak.set w i (Some v);
      if i mod 200 = 0 then live := v :: !live
    done
  in
  fill ();
  Gc.full_major ();
  let n = ref 0 and sum = ref 0 in
  for i = 0 to 1999 do
    match Weak.get w i with
    | Some a -> incr n; sum := !sum + a.(29)
    | None -> ()
  done;
  Printf.printf "weak %d %d %d\n" !n !sum (List.length !live)
