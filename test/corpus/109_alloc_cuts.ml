(* The three allocation cuts, locked against stock where each one
   could be wrong rather than where it is fast.

   A fresh closure now names the shared empty array for its supplied
   block and loads its code pointer out of the vtable at the site,
   and a block whose fields land in the next instructions is no
   longer zeroed first. The dangerous shapes are therefore the ones
   that would notice a supplied block being written into (many
   partials of one closure, kept alive together, applied in
   interleaved order after a collection, partials of partials, and
   over-application whose leftover arguments have to survive the
   call that consumes the first part), the ones that would notice
   stale words in a reused free block (the heap is first dirtied
   with pointer-shaped garbage of every small size and collected,
   then blocks of those sizes are built and read back field by
   field), and the ones that must keep their zeros because they are
   filled in pieces across calls that collect: a 120-element array
   literal whose elements force a full collection while most of the
   block is still empty, cyclic placeholders, Array.make, and the
   bytes and buffer paths with their padding. Lazy forcing rides
   along because the runtime's own closure took the same two cuts,
   blackhole and remembered exception included. *)
let churn n =
  let s = ref 0 in
  for i = 1 to n do
    let a = (i, string_of_int i, [ i; i + 1 ], Some (i * 2)) in
    let b = [| string_of_int i; "x"; "yy" |] in
    let c = (fun x y -> x + y + i) in
    let (x, _, ys, _) = a in
    s := !s + x + List.length ys + Array.length b + c 0 0 mod 3
  done;
  !s

type shape = One of int | Two of int * string | Three of int list * float * int
type recd = { a : int; b : string; mutable c : int list; d : float }

let f a b c d = (a * 1000) + (b * 100) + (c * 10) + d
let g a = fun b c -> (a * 100) + (b * 10) + c
let labelled ~x ?(y = 7) z = (x * 100) + (y * 10) + z

let () =
  (* Dirty the free lists, then reuse them at every small size. *)
  ignore (churn 4000);
  Gc.full_major ();
  let total = ref 0 in
  for i = 1 to 500 do
    let p = (i, i + 1) in
    let t = (i, string_of_int i, i * 3) in
    let r = { a = i; b = string_of_int (i * 2); c = [ i; i + 1 ]; d = float_of_int i /. 2. } in
    let s =
      match i mod 3 with
      | 0 -> One i
      | 1 -> Two (i, string_of_int i)
      | _ -> Three ([ i ], float_of_int i, i + 5)
    in
    let fl = float_of_int i *. 1.5 in
    let sv = match s with One n -> n | Two (n, w) -> n + String.length w | Three (xs, x, n) -> List.length xs + int_of_float x + n in
    total := !total + fst p + snd p + (let (x, w, y) = t in x + String.length w + y)
             + r.a + String.length r.b + List.length r.c + int_of_float r.d
             + sv + int_of_float fl
  done;
  Printf.printf "reuse %d\n" !total;
  (* Closures per call, the decode shape that started the section. *)
  let decode s i =
    let n = String.length s in
    let byte j = Char.code s.[j] in
    let cont j = j < n && byte j >= 0x80 && byte j < 0xC0 in
    let c = byte i in
    if c < 0x80 then (c, 1)
    else if c >= 0xC2 && c < 0xE0 && cont (i + 1) then
      (((c land 0x1F) lsl 6) lor (byte (i + 1) land 0x3F), 2)
    else (0xFFFD, 1)
  in
  let s = String.concat "" (List.init 200 (fun i -> if i mod 3 = 0 then "\195\169" else "a")) in
  let rec go i acc =
    if i >= String.length s then acc
    else let cp, w = decode s i in go (i + w) (acc + cp)
  in
  Printf.printf "decode %d\n" (go 0 0);
  (* Partials of one closure, alive together across a collection. *)
  let ps = Array.init 50 (fun i -> f i) in
  let qs = Array.init 50 (fun i -> ps.(i) (i + 1)) in
  ignore (churn 2000);
  Gc.full_major ();
  let sum = ref 0 in
  for i = 49 downto 0 do
    sum := !sum + ps.(i) 1 2 3 + qs.(i) 4 5 + ps.(i) 9 9 9
  done;
  let over = ref 0 in
  for i = 1 to 100 do
    over := !over + g i (i + 1) (i + 2) + (g i) 3 4 + labelled ~x:i 5 + labelled ~x:i ~y:1 5
  done;
  Printf.printf "partials %d over %d\n" !sum !over;
  (* A partial whose supplied arguments are heap blocks, and a
     closure that escapes through a list, a ref and an exception. *)
  let join a b c = String.concat "-" [ a; b; c ] in
  let j1 = join "one" and j2 = join "two" in
  ignore (churn 1000);
  Gc.full_major ();
  Printf.printf "join %s %s %s\n" (j1 "b" "c") (j2 "b" "c") (j1 "x" "y");
  let fs = [ (fun x -> x + 1); (fun x -> x * 2); (fun x -> x - 3) ] in
  let cell = ref (fun x -> x + 100) in
  Printf.printf "escape %d %d\n" (List.fold_left (fun a h -> h a) 10 fs) (!cell 5);
  (* Recursive group: captures backpatched after the closures exist. *)
  let rec ev n = if n = 0 then true else od (n - 1)
  and od n = if n = 0 then false else ev (n - 1) in
  let evp = ev and odp = od in
  Printf.printf "rec %b %b %b\n" (evp 100) (odp 100) (ev 7);
  (* Lazy: map, blackhole, remembered exception, under churn. *)
  let base = lazy (ignore (churn 200); 40) in
  let mapped = Lazy.map (fun v -> v + 2) base in
  let bad = lazy (raise (Failure "lazy-bad")) in
  let badm = Lazy.map (fun v -> v + 1) bad in
  Printf.printf "lazy %d %d " (Lazy.force mapped) (Lazy.force base);
  (try ignore (Lazy.force badm); print_string "no "
   with Failure m -> print_string (m ^ " "));
  (try ignore (Lazy.force badm); print_string "no\n"
   with Failure m -> print_endline m);
  (* Float and int arrays read through a polymorphic alias, which is
     the read that boxes a float in a branch. *)
  let get a i = a.(i) in
  let fa = [| 1.5; 2.5; 3.5; 4.5 |] and ia = [| 10; 20; 30 |] in
  let ft = ref 0. in
  for i = 0 to 399 do ft := !ft +. get fa (i mod 4) done;
  Printf.printf "arrays %.1f %d %d\n" !ft (get ia 2) (Array.length (Array.make 5 "z"));
  (* Filled in pieces, so the zeros are load-bearing. *)
  let mark i =
    if i mod 10 = 0 then Gc.full_major ();
    (i, string_of_int i)
  in
  let big = [|
    mark 0;
    mark 1;
    mark 2;
    mark 3;
    mark 4;
    mark 5;
    mark 6;
    mark 7;
    mark 8;
    mark 9;
    mark 10;
    mark 11;
    mark 12;
    mark 13;
    mark 14;
    mark 15;
    mark 16;
    mark 17;
    mark 18;
    mark 19;
    mark 20;
    mark 21;
    mark 22;
    mark 23;
    mark 24;
    mark 25;
    mark 26;
    mark 27;
    mark 28;
    mark 29;
    mark 30;
    mark 31;
    mark 32;
    mark 33;
    mark 34;
    mark 35;
    mark 36;
    mark 37;
    mark 38;
    mark 39;
    mark 40;
    mark 41;
    mark 42;
    mark 43;
    mark 44;
    mark 45;
    mark 46;
    mark 47;
    mark 48;
    mark 49;
    mark 50;
    mark 51;
    mark 52;
    mark 53;
    mark 54;
    mark 55;
    mark 56;
    mark 57;
    mark 58;
    mark 59;
    mark 60;
    mark 61;
    mark 62;
    mark 63;
    mark 64;
    mark 65;
    mark 66;
    mark 67;
    mark 68;
    mark 69;
    mark 70;
    mark 71;
    mark 72;
    mark 73;
    mark 74;
    mark 75;
    mark 76;
    mark 77;
    mark 78;
    mark 79;
    mark 80;
    mark 81;
    mark 82;
    mark 83;
    mark 84;
    mark 85;
    mark 86;
    mark 87;
    mark 88;
    mark 89;
    mark 90;
    mark 91;
    mark 92;
    mark 93;
    mark 94;
    mark 95;
    mark 96;
    mark 97;
    mark 98;
    mark 99;
    mark 100;
    mark 101;
    mark 102;
    mark 103;
    mark 104;
    mark 105;
    mark 106;
    mark 107;
    mark 108;
    mark 109;
    mark 110;
    mark 111;
    mark 112;
    mark 113;
    mark 114;
    mark 115;
    mark 116;
    mark 117;
    mark 118;
    mark 119
  |] in
  let bt = ref 0 in
  Array.iter (fun (i, w) -> bt := !bt + i + String.length w) big;
  let rec cyc = 1 :: 2 :: 3 :: cyc in
  let rec take n = function [] -> [] | x :: xs -> if n = 0 then [] else x :: take (n - 1) xs in
  let bytes = Bytes.make 13 'q' in
  Bytes.set bytes 12 'z';
  let buf = Buffer.create 4 in
  for i = 1 to 50 do Buffer.add_string buf (string_of_int i) done;
  Printf.printf "pieces %d %d %s %s %d %s\n" !bt (Array.length big)
    (String.concat "," (List.map string_of_int (take 7 cyc)))
    (Bytes.to_string bytes) (Buffer.length buf)
    (String.sub (Buffer.contents buf) 0 12);
  (* Empty arrays stay the shared block stock says they are, and a
     closure built beside one does not disturb it. *)
  let e1 = [||] and e2 = Array.make 0 1 in
  let keep = List.init 20 (fun i -> fun x -> x + i) in
  Gc.full_major ();
  Printf.printf "empty %b %d %d\n" (e1 == e2) (Array.length e1)
    (List.fold_left (fun a h -> h a) 0 keep)
