(* Random with fixed seeds, doing the things a reproducible
   generator is for -- a shuffled deck, a sample, dice, a Monte
   Carlo estimate, and a replay from a saved state -- and Digest
   keeping a manifest over chunks of data and finding the chunk
   somebody changed.

   Every section seeds itself, so the numbers do not depend on
   what ran before them, and the only entropy-seeded draws are at
   the end, where nothing is printed but whether they landed in
   range. Draws are bound one at a time rather than written inline
   in string building, because the order a concatenation evaluates
   its pieces is not something a program gets to assume. *)

let ranks = [|"A"; "2"; "3"; "4"; "5"; "6"; "7"; "8"; "9"; "10"; "J"; "Q"; "K"|]
let suits = [|"s"; "h"; "d"; "c"|]

let fresh_deck () =
  Array.init 52 (fun i -> ranks.(i mod 13) ^ suits.(i / 13))

(* Fisher-Yates, from the tail: each position swaps with a uniform
   choice among itself and everything before it. *)
let shuffle deck =
  for i = Array.length deck - 1 downto 1 do
    let j = Random.int (i + 1) in
    let card = deck.(i) in
    deck.(i) <- deck.(j);
    deck.(j) <- card
  done

let cards () =
  Random.init 20261217;
  let deck = fresh_deck () in
  shuffle deck;
  (* Four hands of five off the top, dealt round the table rather
     than in blocks, then what is left of the deck. *)
  for player = 0 to 3 do
    let hand = Array.init 5 (fun round -> deck.(round * 4 + player)) in
    print_endline
      ("player " ^ string_of_int player ^ ": "
       ^ String.concat " " (Array.to_list hand))
  done;
  print_endline
    ("deck: "
     ^ String.concat " " (Array.to_list (Array.sub deck 20 32)));
  (* The same seed deals the same game, and a checksum over the
     whole deck says so in one line instead of fifty-two. *)
  let checksum d = Digest.to_hex (Digest.string (String.concat "," (Array.to_list d))) in
  let first = checksum deck in
  Random.init 20261217;
  let again = fresh_deck () in
  shuffle again;
  Random.init 20261218;
  let other = fresh_deck () in
  shuffle other;
  print_endline
    ("deck digest " ^ first
     ^ " replay " ^ string_of_bool (checksum again = first)
     ^ " next seed " ^ checksum other);
  print_endline
    ("sorted again "
     ^ string_of_bool
         (List.sort String.compare (Array.to_list deck)
          = List.sort String.compare (Array.to_list (fresh_deck ()))))

let sampling () =
  (* A state of its own, so the sample does not move when the
     default generator does. Partial shuffle: eight draws settle
     the first eight positions, and the rest of the population
     never needs shuffling at all. *)
  let state = Random.State.make [|42; 271828|] in
  let population = Array.init 100 (fun i -> i + 1) in
  for i = 0 to 7 do
    let j = i + Random.State.int state (100 - i) in
    let x = population.(i) in
    population.(i) <- population.(j);
    population.(j) <- x
  done;
  let sample = Array.sub population 0 8 in
  print_endline
    ("sample "
     ^ String.concat "," (List.map string_of_int (Array.to_list sample))
     ^ " sorted "
     ^ String.concat ","
         (List.map string_of_int (List.sort compare (Array.to_list sample))));
  (* Two states interleaved: neither one's draws show up in the
     other's sequence. *)
  let a = Random.State.make [|1|] in
  let b = Random.State.make [|2|] in
  let rec rounds n acc =
    if n = 0 then List.rev acc
    else
      let x = Random.State.int a 100 in
      let y = Random.State.int b 100 in
      rounds (n - 1) ((x, y) :: acc)
  in
  print_endline
    ("interleaved "
     ^ String.concat " "
         (List.map (fun (x, y) -> string_of_int x ^ "/" ^ string_of_int y)
            (rounds 6 [])));
  (* A copied state replays, then goes its own way. *)
  let saved = Random.State.copy a in
  let rec draws s n = if n = 0 then [] else let x = Random.State.int s 1000 in x :: draws s (n - 1) in
  let first = draws a 5 in
  let replay = draws saved 5 in
  let _ = draws a 20 in
  let next = Random.State.int saved 1000 in
  print_endline
    ("state replay "
     ^ String.concat "," (List.map string_of_int first)
     ^ " = " ^ String.concat "," (List.map string_of_int replay)
     ^ " then " ^ string_of_int next)

let dice_and_pi () =
  Random.init 27182818;
  let histogram = Array.make 13 0 in
  for _ = 1 to 6000 do
    let d1 = Random.int 6 + 1 in
    let d2 = Random.int 6 + 1 in
    histogram.(d1 + d2) <- histogram.(d1 + d2) + 1
  done;
  print_endline
    ("dice "
     ^ String.concat " "
         (List.init 11
            (fun i -> string_of_int (i + 2) ^ ":" ^ string_of_int histogram.(i + 2))));
  (* The estimate itself is a float, but the count underneath it is
     an integer, so the line pins the draws exactly and only then
     divides. Five thousand points is plenty for that and stays
     modest on purpose: every float here is a box, and the arena
     does not collect them. *)
  Random.init 31415926;
  let inside = ref 0 in
  let total = 5000 in
  for _ = 1 to total do
    let x = Random.float 1. in
    let y = Random.float 1. in
    if x *. x +. y *. y <= 1. then incr inside
  done;
  print_endline
    ("pi inside " ^ string_of_int !inside ^ " of " ^ string_of_int total
     ^ " estimate "
     ^ string_of_float (4. *. float_of_int !inside /. float_of_int total));
  (* A random walk with coins, and the widest draws the generator
     offers, bounded and raw. *)
  Random.init 99;
  let position = ref 0 and furthest = ref 0 in
  for _ = 1 to 1000 do
    if Random.bool () then incr position else decr position;
    if abs !position > !furthest then furthest := abs !position
  done;
  let wide = Random.full_int max_int in
  let i32 = Random.int32 Int32.max_int in
  let i64 = Random.int64 Int64.max_int in
  let native = Random.nativeint Nativeint.max_int in
  let b32 = Random.bits32 () in
  let b64 = Random.bits64 () in
  let nb = Random.nativebits () in
  let bits = Random.bits () in
  print_endline
    ("walk ends " ^ string_of_int !position
     ^ " furthest " ^ string_of_int !furthest);
  print_endline
    ("wide " ^ string_of_int wide
     ^ " int32 " ^ Int32.to_string i32
     ^ " int64 " ^ Int64.to_string i64
     ^ " native " ^ Nativeint.to_string native);
  print_endline
    ("bits " ^ string_of_int bits
     ^ " bits32 " ^ Int32.to_string b32
     ^ " bits64 " ^ Int64.to_string b64
     ^ " nativebits " ^ Nativeint.to_string nb);
  (* get_state and set_state around the default generator: save,
     spend some draws, restore, and the same draws come back. *)
  Random.init 1234;
  let rec draws n = if n = 0 then [] else let x = Random.int 10000 in x :: draws (n - 1) in
  let _ = draws 3 in
  let saved = Random.get_state () in
  let first = draws 6 in
  Random.set_state saved;
  let second = draws 6 in
  print_endline
    ("replay " ^ String.concat "," (List.map string_of_int first)
     ^ " = " ^ String.concat "," (List.map string_of_int second))

let manifest () =
  (* A manifest over 64-byte chunks. The data is built rather than
     typed so it can be long enough for the padding boundaries
     inside MD5 to matter, and every byte value shows up. *)
  let data =
    Bytes.init 1000 (fun i -> Char.chr ((i * 37 + i / 7) mod 256))
  in
  let chunk = 64 in
  let count = (Bytes.length data + chunk - 1) / chunk in
  let digest_of b i =
    let start = i * chunk in
    Digest.subbytes b start (min chunk (Bytes.length b - start))
  in
  let manifest = Array.init count (digest_of data) in
  print_endline
    ("data " ^ Digest.to_hex (Digest.bytes data)
     ^ " chunks " ^ string_of_int count
     ^ " last " ^ string_of_int (Bytes.length data - (count - 1) * chunk));
  Array.iteri
    (fun i d ->
       if i < 4 || i = count - 1 then
         print_endline ("chunk " ^ string_of_int i ^ " " ^ Digest.to_hex d))
    manifest;
  (* Hex round-trips, upper case included, and compare orders
     digests the way the bytes fall. *)
  let hex = Digest.to_hex manifest.(0) in
  print_endline
    ("roundtrip " ^ string_of_bool (Digest.equal (Digest.from_hex hex) manifest.(0))
     ^ " upper "
     ^ string_of_bool
         (Digest.equal (Digest.from_hex (String.uppercase_ascii hex)) manifest.(0))
     ^ " order " ^ string_of_int (Digest.compare manifest.(0) manifest.(1))
     ^ "/" ^ string_of_int (Digest.compare manifest.(1) manifest.(0))
     ^ "/" ^ string_of_int (Digest.compare manifest.(0) manifest.(0)));
  (* Somebody flips two bytes, in different chunks. The whole-data
     digest says something changed; the manifest says where. *)
  let tampered = Bytes.copy data in
  Bytes.set tampered 200 (Char.chr (Char.code (Bytes.get tampered 200) lxor 0xff));
  Bytes.set tampered 999 'z';
  print_endline
    ("tampered " ^ Digest.to_hex (Digest.bytes tampered)
     ^ " same " ^ string_of_bool (Digest.equal (Digest.bytes tampered) (Digest.bytes data)));
  let changed = ref [] in
  for i = count - 1 downto 0 do
    if not (Digest.equal (digest_of tampered i) manifest.(i)) then
      changed := i :: !changed
  done;
  print_endline
    ("changed chunks "
     ^ String.concat "," (List.map string_of_int !changed));
  (* Substring digests agree with digesting the substring itself,
     empty ones included. *)
  let text = Bytes.to_string data in
  print_endline
    ("substring "
     ^ Digest.to_hex (Digest.substring text 128 64)
     ^ " agrees "
     ^ string_of_bool
         (Digest.equal (Digest.substring text 128 64)
            (Digest.string (String.sub text 128 64)))
     ^ " empty " ^ Digest.to_hex (Digest.substring text 1000 0));
  print_endline
    ("empty string " ^ Digest.to_hex (Digest.string "")
     ^ " abc " ^ Digest.to_hex (Digest.string "abc"))

let failures () =
  let attempt label f =
    print_endline
      (label ^ " "
       ^ (try f () with Invalid_argument s -> "Invalid_argument " ^ s))
  in
  Random.init 5;
  attempt "int 0" (fun () -> string_of_int (Random.int 0));
  attempt "int -5" (fun () -> string_of_int (Random.int (-5)));
  attempt "int too wide" (fun () -> string_of_int (Random.int 0x40000000));
  attempt "full_int 0" (fun () -> string_of_int (Random.full_int 0));
  attempt "int32 0" (fun () -> Int32.to_string (Random.int32 0l));
  attempt "int64 -1" (fun () -> Int64.to_string (Random.int64 (-1L)));
  (* A refused bound does not advance the state, so this is still
     the first draw of seed 5. *)
  print_endline ("first draw still " ^ string_of_int (Random.int 1000));
  attempt "from_hex short" (fun () -> Digest.to_hex (Digest.from_hex "abcd"));
  attempt "from_hex junk"
    (fun () -> Digest.to_hex (Digest.from_hex "900150983cd24fb0d6963f7d28e17f7z"));
  attempt "to_hex short" (fun () -> Digest.to_hex (String.make 15 'a'));
  attempt "substring past end"
    (fun () -> Digest.to_hex (Digest.substring "abc" 2 2));
  attempt "subbytes past end"
    (fun () -> Digest.to_hex (Digest.subbytes (Bytes.of_string "abc") 2 2))

let entropy () =
  (* Real entropy, so ranges are all that can be printed. A hundred
     draws each, because one draw in range proves very little. *)
  Random.self_init ();
  let ok = ref true in
  for _ = 1 to 100 do
    let i = Random.int 1000 in
    let f = Random.float 10. in
    let b = Random.bits () in
    if i < 0 || i >= 1000 || f < 0. || f > 10. || b < 0 || b >= 1073741824
    then ok := false
  done;
  let state = Random.State.make_self_init () in
  for _ = 1 to 100 do
    let i = Random.State.full_int state max_int in
    let i64 = Random.State.int64 state 100L in
    if i < 0 || i64 < 0L || i64 >= 100L then ok := false
  done;
  print_endline ("entropy in range " ^ string_of_bool !ok)

let () =
  cards ();
  sampling ();
  dice_and_pi ();
  manifest ();
  failures ();
  entropy ()
