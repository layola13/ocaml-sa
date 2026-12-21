(* The hand-written runtime helpers, each one holding a value across
   the allocation that can move it. Every helper here used to trust
   the register its argument arrived in -- raw_pair stored it after
   allocating the pair, md5 read through a bare pointer built from
   it, list_append rebuilt neither cur nor tail, the trampoline
   left arguments in a stack buffer nobody scans. Under a moving
   collector with from-space poisoned, any one of those reads 0x5a
   or somebody else's block, and the checksum says so. *)
let scale = try int_of_string Sys.argv.(1) with _ -> 1
let churn n =
  for i = 1 to n do
    ignore (List.init 12 (fun j -> String.make 18 (Char.chr (97 + (i + j) mod 26))))
  done
let () =
  let total = ref 0 in
  let add n = total := !total + n in
  for round = 1 to 150 * scale do
    let a = Printf.sprintf "alpha-%d-%s" round (String.make (round mod 13 + 1) 'a') in
    let b = Printf.sprintf "-beta-%d" round in
    churn 3;
    let c = a ^ b in
    add (String.length c);
    add (String.length (String.sub c 2 (String.length c - 4)));
    add (String.length (Bytes.to_string (Bytes.of_string c)));
    let d = Digest.string c in
    add (String.length (Digest.to_hex d));
    add (Char.code (Digest.from_hex (Digest.to_hex d)).[0] mod 7);
    let arr = Array.make 9 c in
    let fl = Array.make 5 (float_of_int round +. 0.5) in
    churn 2;
    add (Array.length (Array.sub arr 2 5));
    add (Array.length (Array.append arr (Array.make 3 b)));
    add (Array.length (Array.concat [ arr; [| a; b |]; arr ]));
    add (int_of_float fl.(4));
    let m = Array.make_matrix 4 6 c in
    add (String.length m.(3).(5));
    let l = List.init 30 (fun i -> Printf.sprintf "i%d-%d" round i) @ [ a; b; c ] in
    add (List.fold_left (fun n s -> n + String.length s) 0 l);
    (* Partial, supplied and over-application, with churn between
       the arguments and the call that consumes them. *)
    let join x y z w = x ^ y ^ z ^ w in
    let p = join a b in
    churn 4;
    add (String.length (p "-p" "-q"));
    let mk x = fun y z -> x ^ y ^ z in
    add (String.length (mk a b "-over"));
    (* Tail bounces carrying a string, and a lazy family whose
       suspension is forced after the value it captures has had
       every chance to move. *)
    let rec ping n s = if n = 0 then s else pong (n - 1) s
    and pong n s = if n = 0 then s else ping (n - 1) s in
    add (String.length (ping 200 c));
    let z = lazy (churn 3; c ^ "-lazy") in
    churn 3;
    add (String.length (Lazy.force (Lazy.map (fun s -> s ^ "!") z)));
    let w = Weak.create 2 in
    let o = ref c in
    Weak.set w 0 (Some o);
    churn 2;
    (match Weak.get w 0 with Some r -> add (String.length !r) | None -> failwith "weak lost a live key");
    (match Weak.get_copy w 0 with Some r -> add (String.length !r) | None -> failwith "weak copy");
    let v = Marshal.to_string (l, arr, ref c) [] in
    churn 2;
    let (l2, arr2, r2) = Marshal.from_string v 0 in
    add (List.length l2 + Array.length arr2 + String.length !r2)
  done;
  Printf.printf "runtime_helpers %d\n" !total
