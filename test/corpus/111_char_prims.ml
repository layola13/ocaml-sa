(* Char.code and unsafe_chr are %identity in the vendored char.ml
   and chr is its range test, so exact-arity calls lower straight
   to the primitive instead of a cross-unit closure per byte. What
   must not move: the Invalid_argument message at both edges and
   far outside them, the name used as a value or partially, a
   user's own Char module, and argument effects. *)
let order = ref []
let mark n v = order := n :: !order; v

module Shadow = struct
  module Char = struct
    let chr n = n + 1000
    let code c = c + 2000
  end
  let probe () = Char.chr 1 + Char.code 2
end

let () =
  Printf.printf "chr=%c%c%c code=%d,%d unsafe=%c\n" (Char.chr 65)
    (Char.chr 0 |> fun _ -> Char.chr 66) (Char.chr 255 |> fun _ -> 'C')
    (Char.code 'a') (Char.code '\000') (Char.unsafe_chr 122);
  let bad n =
    try ignore (Char.chr n); "no"
    with Invalid_argument m -> m
  in
  Printf.printf "bad=%s|%s|%s|%s\n" (bad (-1)) (bad 256) (bad max_int)
    (bad min_int);
  let b = Bytes.create 4 in
  for i = 0 to 3 do Bytes.set b i (Char.chr (97 + i)) done;
  let sum = ref 0 in
  String.iter (fun c -> sum := !sum + Char.code c) "hello";
  Printf.printf "bytes=%s sum=%d\n" (Bytes.to_string b) !sum;
  (* As values: the vendored closures, chr's check included. *)
  let cs = List.map Char.chr [ 88; 89; 90 ] in
  let codes = List.map Char.code cs in
  let via_value =
    try ignore (List.map Char.chr [ 65; 300 ]); "no"
    with Invalid_argument m -> m
  in
  Printf.printf "values=%s codes=%s via=%s\n"
    (String.concat "" (List.map (String.make 1) cs))
    (String.concat "," (List.map string_of_int codes)) via_value;
  let x = Char.code (mark 1 (Char.chr (mark 2 70))) in
  Printf.printf "shadow=%d x=%d order=%s escaped=%s lower=%c\n"
    (Shadow.probe ()) x
    (String.concat "," (List.map string_of_int (List.rev !order)))
    (Char.escaped '\n') (Char.lowercase_ascii 'Q')

(* A byte read, tagged, then shifted logically.  The backend used
   to carry the u8 load type through the tagging shift and mask
   the lsr input back to 255, which dropped bn_of_bytes_be's spill
   past bit 22 -- reachable on the old compiler through
   String.get_uint8 alone, and through Char.code the moment the
   call in between went away. *)
let bn_of_bytes_be bytes l =
  let limbs = Array.make l 0 in
  let n = String.length bytes in
  for i = 0 to n - 1 do
    let byte = Char.code bytes.[n - 1 - i] in
    let bit = i * 8 in
    let limb = bit / 30 in
    let off = bit mod 30 in
    if limb < l then begin
      limbs.(limb) <- limbs.(limb) lor ((byte lsl off) land 0x3fffffff);
      if off > 22 && limb + 1 < l then
        limbs.(limb + 1) <- limbs.(limb + 1) lor (byte lsr (30 - off))
    end
  done;
  limbs

let () =
  let s = String.init 32 (fun i -> Char.chr ((i * 37 + 11) land 0xff)) in
  Array.iter (Printf.printf "bn %d\n") (bn_of_bytes_be s 9);
  let b = Bytes.of_string s in
  for i = 0 to 31 do
    Printf.printf "u8 %d %d %d %d\n"
      (String.get_uint8 s i lsr 1)
      (String.get_uint8 s i lsr 7)
      (Bytes.get_uint8 b i lsr 3)
      (Char.code (Bytes.unsafe_get b i) lsr 2)
  done
