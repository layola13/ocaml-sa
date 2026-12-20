(* The shadow push written out at the entry, locked where writing
   it out could be wrong rather than where it is fast.

   A small frame's bump, bound check and zeroing now sit in the
   function itself, so the dangerous shapes are the ones that
   trust the top afterwards: recursion deep enough that a bump of
   the wrong width would hand one level the tail of another,
   exceptions unwinding thousands of frames before the handler
   allocates into the space they vacated, tail bounces that must
   not accumulate frames at all, and a function that collects
   before it mirrors anything, entered right after deep frames
   full of dead strings returned -- a slot the entry forgot to
   zero roots whatever they left there. A frame wider than the
   threshold rides along too, holding thirty strings across a
   collection, because that one still makes the call and the two
   shapes share one stack. Every block carries a string read back
   after forced collections and churn, since a root the collector
   missed only shows once the block has been reused. *)

let churn n =
  let s = ref 0 in
  for i = 1 to n do
    let a = (i, String.make (i mod 13 + 1) 'z', [ i; i + 1 ]) in
    s := !s + (let (x, w, ys) = a in x mod 7 + String.length w + List.length ys)
  done;
  !s

let tag c n = String.make (n mod 9 + 2) c ^ string_of_int n

let sum_string w =
  let s = ref 0 in
  String.iter (fun c -> s := !s + Char.code c) w;
  !s

(* Twenty thousand inlined frames, each holding a pair across the
   call and reading it on the way out. A bump one slot short makes
   neighbours share a slot, and the strings come back wrong long
   before anything crashes. *)
let rec deep n =
  let held = (n, tag 'r' n) in
  let arr = [| tag 'a' n; tag 'A' n |] in
  if n = 0 then (Gc.full_major (); sum_string (snd held))
  else begin
    let below = deep (n - 1) in
    if n mod 4000 = 0 then begin ignore (churn 200); Gc.full_major () end;
    below + fst held mod 5 + sum_string (snd held) mod 11
    + sum_string arr.(0) mod 7 + sum_string arr.(1) mod 3
  end

exception Bail of string * int

let rec dive n =
  let held = (tag 'd' n, [ n; n + 1 ]) in
  if n = 0 then raise (Bail (tag 'e' 17, 41))
  else dive (n - 1) + sum_string (fst held) + List.length (snd held)

(* The handler runs where thousands of frames just were. *)
let unwind () =
  try dive 8000
  with Bail (w, k) ->
    let own = [| tag 'w' k; tag 'W' k; w |] in
    ignore (churn 400);
    Gc.full_major ();
    sum_string w + k + sum_string own.(0) + sum_string own.(1)
    + sum_string own.(2)

(* Tail bounces: two hundred thousand turns, no frame kept. A bump
   the trampoline failed to restore would pass the bound check's
   reservation well before the count ran out, which is also what
   keeps this honest about the check being there. *)
let rec tail n acc =
  if n = 0 then List.fold_left (fun s w -> s + sum_string w) 0 acc
  else begin
    let step = (n, tag 't' n) in
    if n mod 20000 = 0 then Gc.full_major ();
    tail (n - 1) (if n mod 5000 = 0 then snd step :: acc else acc)
  end

(* Mutual tail calls through closures, so the bounce goes through
   the general loop rather than a direct call. *)
let rec ping n =
  if n = 0 then 0
  else begin
    let f = if n mod 2 = 0 then pong else pong in
    let w = tag 'p' n in
    ignore (sum_string w mod 3);
    f (n - 1)
  end
and pong n =
  if n = 0 then 7
  else ping (n - 1)

(* Collects before it mirrors anything of its own. Entered after
   deep and dive have filled the shadow stack with pointers to
   strings nobody holds any more, this is the frame whose zeroing
   matters: the collection at its head walks every slot the bump
   claimed. *)
let collects_first n =
  Gc.full_major ();
  let a = tag 'a' n in
  let b = [ tag 'b' n; tag 'B' n ] in
  let c = (n, fun x -> x + n) in
  ignore (churn 300);
  Gc.full_major ();
  sum_string a + List.fold_left (fun s w -> s + sum_string w) 0 b + snd c 5

(* Thirty strings alive at one collection: wider than the
   threshold, so this entry still calls the runtime push while
   everything around it writes its own. *)
let wide n =
  let a01 = tag 'a' (n+1) and a02 = tag 'b' (n+2) and a03 = tag 'c' (n+3)
  and a04 = tag 'd' (n+4) and a05 = tag 'e' (n+5) and a06 = tag 'f' (n+6)
  and a07 = tag 'g' (n+7) and a08 = tag 'h' (n+8) and a09 = tag 'i' (n+9)
  and a10 = tag 'j' (n+10) and a11 = tag 'k' (n+11) and a12 = tag 'l' (n+12)
  and a13 = tag 'm' (n+13) and a14 = tag 'n' (n+14) and a15 = tag 'o' (n+15)
  and a16 = tag 'p' (n+16) and a17 = tag 'q' (n+17) and a18 = tag 'r' (n+18)
  and a19 = tag 's' (n+19) and a20 = tag 't' (n+20) and a21 = tag 'u' (n+21)
  and a22 = tag 'v' (n+22) and a23 = tag 'w' (n+23) and a24 = tag 'x' (n+24)
  and a25 = tag 'y' (n+25) and a26 = tag 'z' (n+26) and a27 = tag 'A' (n+27)
  and a28 = tag 'B' (n+28) and a29 = tag 'C' (n+29) and a30 = tag 'D' (n+30) in
  ignore (churn 400);
  Gc.full_major ();
  let small = collects_first n in
  small + sum_string a01 + sum_string a02 + sum_string a03 + sum_string a04
  + sum_string a05 + sum_string a06 + sum_string a07 + sum_string a08
  + sum_string a09 + sum_string a10 + sum_string a11 + sum_string a12
  + sum_string a13 + sum_string a14 + sum_string a15 + sum_string a16
  + sum_string a17 + sum_string a18 + sum_string a19 + sum_string a20
  + sum_string a21 + sum_string a22 + sum_string a23 + sum_string a24
  + sum_string a25 + sum_string a26 + sum_string a27 + sum_string a28
  + sum_string a29 + sum_string a30

(* Partial application and over-application, whose frames belong
   to the general loop, beside direct calls with staged arguments. *)
let add4 a b c d = sum_string a + sum_string b + sum_string c + d
let staged n =
  let f = add4 (tag 'a' n) (tag 'b' n) in
  ignore (churn 200);
  Gc.full_major ();
  f (tag 'c' n) n + add4 (tag 'd' n) (tag 'e' n) (tag 'f' n) (n * 2)

let () =
  Printf.printf "deep %d\n" (deep 20000);
  Printf.printf "unwind %d %d\n" (unwind ()) (unwind ());
  Printf.printf "first %d\n" (collects_first 3 + collects_first 100);
  Printf.printf "tail %d ping %d\n" (tail 200000 []) (ping 100000);
  Printf.printf "wide %d staged %d\n" (wide 5 + wide 60) (staged 9);
  Printf.printf "deep again %d\n" (deep 3000)
