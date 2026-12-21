(* Values that look like heap addresses and are not. A collector that
   rewrites root slots has to know a bare Int64 from a pointer, and
   getting it wrong edits the user's number; this program keeps many
   such numbers live across heavy allocation -- aligned addresses in
   plausible heap ranges, NaN payloads, Int32/Int64 in records,
   arrays, closures and refs -- and checks every bit afterwards. *)
let scale = try int_of_string Sys.argv.(1) with _ -> 1
let () =
  let addrs = Array.init 256 (fun i ->
    Int64.add 0x5555_0000_0000L (Int64.of_int (i * 16 + 8))) in
  let low = Array.init 256 (fun i -> Int64.of_int (0x100000 + i * 16 + 8)) in
  let nans = Array.init 64 (fun i ->
    Int64.float_of_bits (Int64.logor 0x7ff8_0000_0000_0000L (Int64.of_int (i * 16 + 8)))) in
  let boxed = ref (List.init 100 (fun i -> (Int64.of_int (i * 16 + 8), Int32.of_int (i * 16 + 8), float_of_int i))) in
  let keep = Array.make 32 "" in
  for round = 1 to 400 * scale do
    let xs = List.init 40 (fun j -> (j, String.make 30 'q', Int64.of_int (round * 16 + j))) in
    keep.(round mod 32) <- Printf.sprintf "k%d-%d" round (List.length xs);
    (* Re-read the fakes mid-run while they are also live in registers
       across the allocations above. *)
    if round mod 37 = 0 then begin
      let a = addrs.(round mod 256) and b = low.(round mod 256) in
      ignore (List.init 30 (fun j -> String.make 40 'w'));
      if a <> addrs.(round mod 256) || b <> low.(round mod 256) then failwith "fake moved"
    end
  done;
  let ok = ref true in
  Array.iteri (fun i v -> if v <> Int64.add 0x5555_0000_0000L (Int64.of_int (i * 16 + 8)) then ok := false) addrs;
  Array.iteri (fun i v -> if Int64.bits_of_float v <> Int64.logor 0x7ff8_0000_0000_0000L (Int64.of_int (i * 16 + 8)) then ok := false) nans;
  let sum = List.fold_left (fun a (x, y, f) -> a + Int64.to_int x + Int32.to_int y + int_of_float f) 0 !boxed in
  Printf.printf "fake_pointers %b %d %Ld %Ld %s\n" !ok sum addrs.(255) low.(255) keep.(5)
