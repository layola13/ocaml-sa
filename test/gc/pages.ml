(* Free-page return shapes, checked by content. Long-lived sentinels
   are interleaved with large garbage so the bump pointer ends up far
   past the live set and the dead space is interior runs, which is
   the shape a catalog parse leaves and the shape the old tail-only
   shrink could not touch. After a full collection the sentinels
   must read back byte for byte -- returning one page too many turns
   live data into zeros, and that is exactly what this catches --
   and then the returned space gets reused at several sizes: small
   allocations carving from a returned run's head, a large request
   that only fits a coalesced run, and a dead tail the bump pointer
   retreats over. *)

let checksum s =
  let acc = ref 0 in
  String.iter (fun c -> acc := (!acc * 31 + Char.code c) land 0x3fffffff) s;
  !acc

let sentinel i =
  String.init 1000 (fun j -> Char.chr (33 + ((i * 7 + j * 13) mod 90)))

let garbage n c =
  let b = Bytes.make n c in
  (* Touch the ends so the block is really resident, then answer a
     number; the block itself dies with this frame. *)
  Char.code (Bytes.get b 0) + Char.code (Bytes.get b (n - 1))

let () =
  let rounds = 160 in
  let sentinels = Array.make rounds "" in
  let noise = ref 0 in
  for i = 0 to rounds - 1 do
    noise := !noise + garbage 262144 (Char.chr (65 + (i mod 26)));
    sentinels.(i) <- sentinel i;
    noise := !noise + garbage 131072 'z'
  done;
  Gc.full_major ();
  let ok1 =
    Array.mapi (fun i s -> s = sentinel i) sentinels
    |> Array.for_all (fun b -> b)
  in
  (* Small allocations carve the head of a returned run; each one
     faults its page back in and must keep its own content. *)
  let small =
    Array.init 4000 (fun i ->
        String.init 200 (fun j -> Char.chr (33 + ((i + j) mod 90))))
  in
  let ok2 =
    Array.mapi
      (fun i s ->
        s = String.init 200 (fun j -> Char.chr (33 + ((i + j) mod 90))))
      small
    |> Array.for_all (fun b -> b)
  in
  (* A large request that needs a coalesced run, filled and read
     back across every page boundary it spans. *)
  let big = Bytes.make 500000 'q' in
  for i = 0 to 499999 / 4096 do
    Bytes.set big (i * 4096) (Char.chr (65 + (i mod 26)))
  done;
  Gc.full_major ();
  let ok3 =
    let good = ref true in
    for i = 0 to 499999 / 4096 do
      if Bytes.get big (i * 4096) <> Char.chr (65 + (i mod 26)) then
        good := false
    done;
    !good && Bytes.get big 499999 = 'q'
  in
  (* A dead tail: the last thing allocated is large and dropped, so
     the bump pointer retreats and the tail pages go back too. *)
  let tail_noise = garbage 8388608 't' in
  Gc.full_major ();
  let after = Array.init 100 (fun i -> sentinel (1000 + i)) in
  let ok4 =
    Array.mapi (fun i s -> s = sentinel (1000 + i)) after
    |> Array.for_all (fun b -> b)
  in
  let ok5 =
    Array.mapi (fun i s -> s = sentinel i) sentinels
    |> Array.for_all (fun b -> b)
  in
  Printf.printf "pages %b %b %b %b %b %d %d %d\n" ok1 ok2 ok3 ok4 ok5
    !noise tail_noise
    (Array.fold_left (fun a s -> a + checksum s) 0 sentinels)
