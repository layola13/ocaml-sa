(* Map and Set doing the jobs programs actually give them: word
   counts with conflicts to resolve, intervals to merge, versions
   of a config that must stay alive side by side, and a few
   thousand scrambled keys to keep in order. *)

module StrMap = Map.Make (String)
module StrSet = Set.Make (String)
module IntMap = Map.Make (Int)
module IntSet = Set.Make (Int)

let show_counts label m =
  print_endline
    (label ^ ": "
     ^ String.concat " "
         (List.map (fun (w, n) -> w ^ "=" ^ string_of_int n)
            (StrMap.bindings m)))

let count_words text =
  List.fold_left
    (fun m w ->
       StrMap.update w
         (function Some n -> Some (n + 1) | None -> Some 1) m)
    StrMap.empty (String.split_on_char ' ' text)

let doc_a =
  "the quick brown fox jumps over the lazy dog the fox runs and the \
   dog sleeps while the quick fox watches"
let doc_b =
  "the lazy cat sleeps all day and the dog watches the cat while the \
   sun runs over the hill"
let counts_a = count_words doc_a
let counts_b = count_words doc_b

let word_counts () =
  show_counts "a" counts_a;
  show_counts "b" counts_b;
  print_endline
    ("words " ^ string_of_int (StrMap.fold (fun _ n a -> a + n) counts_a 0)
     ^ " distinct " ^ string_of_int (StrMap.cardinal counts_a));
  (* Fold visits keys in order, so a strict > keeps the first word
     that reaches the best count. *)
  let best =
    StrMap.fold
      (fun w n (bw, bn) -> if n > bn then (w, n) else (bw, bn))
      counts_a ("", 0)
  in
  print_endline ("best " ^ fst best ^ " " ^ string_of_int (snd best));
  show_counts "hapax" (StrMap.filter (fun _ n -> n = 1) counts_a);
  (* Range reads: from a key that is not in the map, and the first
     key at or past a bound. *)
  print_endline
    ("from q: "
     ^ String.concat " "
         (List.map (fun (w, n) -> w ^ "=" ^ string_of_int n)
            (List.of_seq (StrMap.to_seq_from "q" counts_a))));
  print_endline
    (match StrMap.find_first_opt
             (fun w -> String.compare w "f" >= 0) counts_a with
     | Some (w, n) -> "first>=f " ^ w ^ " " ^ string_of_int n
     | None -> "first>=f none");
  print_endline
    (try "zebra " ^ string_of_int (StrMap.find "zebra" counts_a)
     with Not_found -> "zebra missing");
  (* Combining two documents. union only has to settle the words
     both sides know; merge sees every word, which is what a delta
     needs, and it drops the words whose counts did not move. *)
  show_counts "union"
    (StrMap.union (fun _ x y -> Some (x + y)) counts_a counts_b);
  show_counts "delta"
    (StrMap.merge
       (fun _ x y ->
          match x, y with
          | Some p, Some q -> if p = q then None else Some (p - q)
          | Some p, None -> Some p
          | None, Some q -> Some (-q)
          | None, None -> None)
       counts_a counts_b);
  let vocab_a = StrSet.of_list (String.split_on_char ' ' doc_a) in
  let vocab_b = StrSet.of_list (String.split_on_char ' ' doc_b) in
  print_endline
    ("shared: " ^ String.concat " " (StrSet.elements (StrSet.inter vocab_a vocab_b)));
  print_endline
    ("only b: " ^ String.concat " " (StrSet.elements (StrSet.diff vocab_b vocab_a)));
  print_endline
    ("vocab " ^ string_of_int (StrSet.cardinal (StrSet.union vocab_a vocab_b))
     ^ " subset " ^ string_of_bool (StrSet.subset vocab_a vocab_b)
     ^ " disjoint " ^ string_of_bool (StrSet.disjoint vocab_a vocab_b))

(* A key order that is not the natural one: short words first, then
   alphabetical. The same counts come out in a different shape, and
   min/max/split answer in this order, not String's. *)
module ByLen = Map.Make (struct
    type t = string
    let compare a b =
      let c = compare (String.length a) (String.length b) in
      if c <> 0 then c else String.compare a b
  end)

(* Equality is the compare's business too. A case-insensitive set of
   tags treats three spellings of ocaml as one element, and add
   keeps the spelling that got there first. *)
module Tags = Set.Make (struct
    type t = string
    let compare a b =
      String.compare (String.lowercase_ascii a) (String.lowercase_ascii b)
  end)

let custom_orders () =
  let m =
    StrMap.fold (fun w n acc -> ByLen.add w n acc) counts_a ByLen.empty
  in
  print_endline
    ("bylen: "
     ^ String.concat " "
         (List.map (fun (w, n) -> w ^ "=" ^ string_of_int n) (ByLen.bindings m)));
  let lo, hi = ByLen.min_binding m, ByLen.max_binding m in
  print_endline ("bylen ends " ^ fst lo ^ " " ^ fst hi);
  let short, long = ByLen.partition (fun w _ -> String.length w <= 3) m in
  print_endline
    ("bylen split " ^ string_of_int (ByLen.cardinal short) ^ " "
     ^ string_of_int (ByLen.cardinal long));
  (* "zzzz" is absent but sits past every four-letter word, so the
     left side is everything of length four or less. *)
  let left, hit, right = ByLen.split "zzzz" m in
  print_endline
    ("bylen <=4 " ^ string_of_int (ByLen.cardinal left) ^ " "
     ^ (match hit with Some n -> string_of_int n | None -> "none") ^ " "
     ^ string_of_int (ByLen.cardinal right));
  let tags =
    List.fold_left (fun s t -> Tags.add t s) Tags.empty
      ["OCaml"; "sa"; "ocaml"; "Compiler"; "SA"; "COMPILER"; "x86"; "oCaMl"]
  in
  print_endline
    ("tags: " ^ String.concat " " (Tags.elements tags)
     ^ " (" ^ string_of_int (Tags.cardinal tags) ^ ")");
  print_endline
    ("find OCAML=" ^ Tags.find "OCAML" tags
     ^ " mem Sa=" ^ string_of_bool (Tags.mem "Sa" tags)
     ^ " removed=" ^ String.concat " " (Tags.elements (Tags.remove "oCaML" tags)));
  print_endline
    (try "find zig=" ^ Tags.find "zig" tags with Not_found -> "zig missing")

(* Intervals keyed by start, with the longer interval first when two
   start together, so the merge fold meets a nested interval only
   after the one that swallows it. *)
module Intervals = Set.Make (struct
    type t = int * int
    let compare (a1, b1) (a2, b2) =
      let c = compare a1 a2 in
      if c <> 0 then c else compare b2 b1
  end)

let show_intervals l =
  String.concat " "
    (List.map (fun (a, b) -> string_of_int a ^ "-" ^ string_of_int b) l)

let merge_intervals () =
  let raw =
    Intervals.of_list
      [(12, 18); (1, 4); (3, 7); (20, 22); (12, 15); (7, 9); (30, 30);
       (22, 25); (1, 4); (41, 50); (45, 46); (9, 10)]
  in
  print_endline ("raw: " ^ show_intervals (Intervals.elements raw));
  (* Touching intervals merge: 3-7 and 7-9 become one. The fold
     builds the answer backwards and the print reverses it. *)
  let merged =
    Intervals.fold
      (fun (a, b) acc ->
         match acc with
         | (x, y) :: rest when a <= y -> (x, max y b) :: rest
         | _ -> (a, b) :: acc)
      raw []
  in
  let merged = List.rev merged in
  print_endline ("merged: " ^ show_intervals merged);
  print_endline
    ("covered "
     ^ string_of_int (List.fold_left (fun n (a, b) -> n + (b - a)) 0 merged));
  let rec gaps = function
    | (_, b) :: ((a, _) :: _ as rest) -> (b, a) :: gaps rest
    | _ -> []
  in
  print_endline ("gaps: " ^ show_intervals (gaps merged));
  let a, b = Intervals.find_first (fun (a, _) -> a >= 20) raw in
  print_endline ("first>=20 " ^ string_of_int a ^ "-" ^ string_of_int b);
  (* From (20, 1000), not (20, 0): the second component runs
     backwards, so (20, 22) sorts before (20, 0). *)
  print_endline
    ("from 20: "
     ^ show_intervals (List.of_seq (Intervals.to_seq_from (20, 1000) raw)));
  print_endline
    (try
       let a, _ = Intervals.find_first (fun (a, _) -> a > 100) raw in
       "first>100 " ^ string_of_int a
     with Not_found -> "first>100 none")

let versions () =
  (* Persistence is the point of a functional map, so keep every
     version, branch one of them, and only read them all back after
     the last edit. *)
  let v0 =
    StrMap.of_seq
      (List.to_seq [("timeout", 10); ("retries", 3); ("debug", 1); ("port", 8080)])
  in
  let v1 = StrMap.add "workers" 4 (StrMap.add "timeout" 30 v0) in
  let v2 =
    StrMap.remove "debug"
      (StrMap.update "timeout"
         (function Some n -> Some (n * 2) | None -> None) v1)
  in
  let branch = StrMap.add "timeout" 5 (StrMap.remove "port" v0) in
  List.iteri
    (fun i m -> show_counts ("v" ^ string_of_int i) m)
    [v0; v1; v2];
  show_counts "branch" branch;
  print_endline
    ("timeouts "
     ^ String.concat " "
         (List.map (fun m -> string_of_int (StrMap.find "timeout" m))
            [v0; v1; v2; branch])
     ^ " debug in v2 " ^ string_of_bool (StrMap.mem "debug" v2)
     ^ " in v0 " ^ string_of_bool (StrMap.mem "debug" v0));
  (* A set shares the same way, and the official add even hands the
     very same tree back when the element is already there. *)
  let s0 = IntSet.of_list [5; 3; 8; 1] in
  let s1 = IntSet.add 4 (IntSet.remove 8 s0) in
  print_endline
    ("sets "
     ^ String.concat "," (List.map string_of_int (IntSet.elements s0)) ^ " / "
     ^ String.concat "," (List.map string_of_int (IntSet.elements s1))
     ^ " same-tree " ^ string_of_bool (IntSet.add 3 s0 == s0)
     ^ " new-tree " ^ string_of_bool (IntSet.add 9 s0 == s0));
  print_endline
    (try
       let w, _ = StrMap.min_binding (StrMap.filter (fun _ _ -> false) v2) in
       "min of nothing " ^ w
     with Not_found -> "min of nothing raises");
  print_endline
    (try "choose empty " ^ string_of_int (IntSet.choose IntSet.empty)
     with Not_found -> "choose empty raises")

let large () =
  (* 4096 keys in a scrambled order: an odd multiplier permutes the
     residues mod 4096, so every key from 0 to 4095 arrives exactly
     once and the rebalancing does real work. The size stays modest
     because the arena does not collect the paths add copies. *)
  let n = 4096 in
  let big = ref IntMap.empty in
  for i = 0 to n - 1 do
    let k = (i * 2654435761) land 0xfff in
    big := IntMap.add k (k * k) !big
  done;
  let big = !big in
  let prev, ordered, seen, checksum =
    IntMap.fold
      (fun k v (p, ok, c, s) ->
         (k, ok && k > p && v = k * k, c + 1, (s * 31 + k * 7 + v) land 0xffffff))
      big (-1, true, 0, 0)
  in
  print_endline
    ("big cardinal " ^ string_of_int (IntMap.cardinal big)
     ^ " ordered " ^ string_of_bool ordered
     ^ " seen " ^ string_of_int seen
     ^ " last " ^ string_of_int prev
     ^ " checksum " ^ string_of_int checksum);
  print_endline
    ("big ends " ^ string_of_int (fst (IntMap.min_binding big)) ^ " "
     ^ string_of_int (fst (IntMap.max_binding big))
     ^ " find 2048 " ^ string_of_int (IntMap.find 2048 big)
     ^ " choose " ^ string_of_int (fst (IntMap.choose big)));
  (* Half the keys leave; the original has to survive untouched. *)
  let odds = ref big in
  for i = 0 to n / 2 - 1 do odds := IntMap.remove (2 * i) !odds done;
  let odds = !odds in
  let left, hit, right = IntMap.split 2048 odds in
  print_endline
    ("odds " ^ string_of_int (IntMap.cardinal odds)
     ^ " all-odd " ^ string_of_bool (IntMap.for_all (fun k _ -> k mod 2 = 1) odds)
     ^ " split " ^ string_of_int (IntMap.cardinal left) ^ " "
     ^ (match hit with Some v -> string_of_int v | None -> "none") ^ " "
     ^ string_of_int (IntMap.cardinal right)
     ^ " big still " ^ string_of_int (IntMap.cardinal big)
     ^ " " ^ string_of_int (IntMap.find 4094 big));
  print_endline
    ("odds from 4080: "
     ^ String.concat " "
         (List.map (fun (k, _) -> string_of_int k)
            (List.of_seq (IntMap.to_seq_from 4080 odds)))
     ^ " first>=4000 "
     ^ string_of_int (fst (IntMap.find_first (fun k -> k >= 4000) odds))
     ^ " last<=10 "
     ^ string_of_int (fst (IntMap.find_last (fun k -> k <= 10) odds)));
  print_endline
    (try "odds 4094 " ^ string_of_int (IntMap.find 4094 odds)
     with Not_found -> "odds 4094 missing");
  (* The set side goes through of_list instead, which sorts and
     builds a balanced tree from the sorted list: 4096 scrambled
     values with every key twice, 2048 survivors. *)
  let s =
    IntSet.of_list (List.init 4096 (fun i -> (i * 2654435761) land 0x7ff))
  in
  let evens = IntSet.of_list (List.init 1024 (fun i -> 2 * i)) in
  let _, ordered, checksum =
    IntSet.fold
      (fun k (p, ok, c) -> (k, ok && k > p, (c * 31 + k) land 0xffffff))
      s (-1, true, 0)
  in
  let l, present, r = IntSet.split 1024 s in
  print_endline
    ("set cardinal " ^ string_of_int (IntSet.cardinal s)
     ^ " ordered " ^ string_of_bool ordered
     ^ " checksum " ^ string_of_int checksum
     ^ " split " ^ string_of_int (IntSet.cardinal l) ^ " "
     ^ string_of_bool present ^ " " ^ string_of_int (IntSet.cardinal r));
  print_endline
    ("set inter " ^ string_of_int (IntSet.cardinal (IntSet.inter s evens))
     ^ " diff " ^ string_of_int (IntSet.cardinal (IntSet.diff s evens))
     ^ " subset " ^ string_of_bool (IntSet.subset evens s)
     ^ " rev-head "
     ^ String.concat " "
         (List.map string_of_int
            (List.of_seq (Seq.take 5 (IntSet.to_rev_seq s)))))

let () =
  word_counts ();
  custom_orders ();
  merge_intervals ();
  versions ();
  large ()
