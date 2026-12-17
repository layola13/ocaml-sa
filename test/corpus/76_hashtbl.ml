(* Hash tables doing the jobs programs actually give them: word
   counts and an inverted index over the same text, a header table
   whose keys ignore case, a table with collisions on purpose, and
   a memo cache that outgrows its first bucket array several times
   over.

   Every table whose order gets printed is created with
   ~random:false, or through Make, which never randomises. The
   bucket order is then the official one -- same bucket array, same
   polymorphic hash -- so this prints it whole rather than sorting
   it into something prettier and less informative. Randomised
   tables, at the end, answer only questions that do not depend on
   order. *)

let text =
  "the compiler reads the program and the program becomes a tree \
   and the tree becomes code and the code runs and the program \
   that the compiler read is the program that runs while the \
   compiler waits for the next program and the next tree"

let words = String.split_on_char ' ' text

let show_pairs label l =
  print_endline
    (label ^ ": "
     ^ String.concat " " (List.map (fun (k, v) -> k ^ "=" ^ string_of_int v) l))

let show_stats label s =
  print_endline
    (label ^ " bindings " ^ string_of_int s.Hashtbl.num_bindings
     ^ " buckets " ^ string_of_int s.Hashtbl.num_buckets
     ^ " longest " ^ string_of_int s.Hashtbl.max_bucket_length
     ^ " histogram "
     ^ String.concat "," (List.map string_of_int (Array.to_list s.Hashtbl.bucket_histogram)))

let build_counts () =
  let h = Hashtbl.create ~random:false 16 in
  List.iter
    (fun w ->
       match Hashtbl.find_opt h w with
       | Some n -> Hashtbl.replace h w (n + 1)
       | None -> Hashtbl.add h w 1)
    words;
  h

let word_counts () =
  let counts = build_counts () in
  (* The raw bucket order, collisions and all. Words that share a
     bucket appear in reverse order of first arrival, because add
     puts each new cell at the head of its bucket and replace
     rewrites the cell it finds instead of moving it. *)
  let order = ref [] in
  Hashtbl.iter (fun w n -> order := (w, n) :: !order) counts;
  show_pairs "counts" (List.rev !order);
  print_endline
    ("words " ^ string_of_int (List.length words)
     ^ " distinct " ^ string_of_int (Hashtbl.length counts)
     ^ " the " ^ string_of_int (Hashtbl.find counts "the")
     ^ " program " ^ string_of_int (Hashtbl.find counts "program")
     ^ " zebra "
     ^ (match Hashtbl.find_opt counts "zebra" with
        | Some n -> string_of_int n
        | None -> "none")
     ^ " mem tree " ^ string_of_bool (Hashtbl.mem counts "tree"));
  show_stats "counts" (Hashtbl.stats counts);
  (* Fold visits buckets, not the alphabet, so a strict > keeps the
     first word in bucket order that reaches the best count. The
     runner-up count is shared, which makes the tie real. *)
  let best =
    Hashtbl.fold (fun w n (bw, bn) -> if n > bn then (w, n) else (bw, bn))
      counts ("", 0)
  in
  let second =
    Hashtbl.fold
      (fun w n acc -> if w <> fst best && n > acc then n else acc)
      counts 0
  in
  print_endline
    ("best " ^ fst best ^ " " ^ string_of_int (snd best)
     ^ " second " ^ string_of_int second);
  print_endline
    (try "zebra " ^ string_of_int (Hashtbl.find counts "zebra")
     with Not_found -> "zebra missing")

let inverted_index () =
  (* One binding per occurrence: add shadows rather than replaces,
     so find_all hands back every position, most recent first. *)
  let index = Hashtbl.create ~random:false 16 in
  List.iteri (fun i w -> Hashtbl.add index w i) words;
  let show w =
    print_endline
      (w ^ " at "
       ^ String.concat "," (List.map string_of_int (Hashtbl.find_all index w))
       ^ " latest " ^ string_of_int (Hashtbl.find index w))
  in
  show "program";
  show "tree";
  show "compiler";
  print_endline
    ("bindings " ^ string_of_int (Hashtbl.length index)
     ^ " distinct "
     ^ string_of_int
         (Hashtbl.fold (fun w _ seen -> if List.mem w seen then seen else w :: seen)
            index [] |> List.length));
  (* Removing a word removes one occurrence, the latest, and the
     one underneath becomes current again. Replace rewrites only
     the current binding and leaves the history below it alone. *)
  Hashtbl.remove index "tree";
  show "tree";
  Hashtbl.replace index "compiler" 999;
  show "compiler";
  Hashtbl.remove index "zebra";
  print_endline
    ("after edits " ^ string_of_int (Hashtbl.length index)
     ^ " zebra " ^ string_of_bool (Hashtbl.mem index "zebra"));
  show_pairs "index" (List.of_seq (Hashtbl.to_seq index))

let edits () =
  let counts = build_counts () in
  let edited = Hashtbl.copy counts in
  Hashtbl.remove edited "the";
  Hashtbl.replace edited "program" 100;
  Hashtbl.add edited "zebra" 1;
  Hashtbl.replace counts "code" 50;
  (* Neither table saw the other's edits, in-place replaces
     included, and both keep the bucket layout they started with. *)
  show_pairs "original" (List.of_seq (Hashtbl.to_seq counts));
  show_pairs "edited" (List.of_seq (Hashtbl.to_seq edited));
  (* Drop the words that occur once and double the rest, in place. *)
  let frequent = build_counts () in
  Hashtbl.filter_map_inplace
    (fun _ n -> if n = 1 then None else Some (n * 2)) frequent;
  show_pairs "frequent" (List.of_seq (Hashtbl.to_seq frequent));
  (* Sequences in both directions. add_seq shadows, replace_seq
     rewrites, and a key repeated inside one sequence ends with
     its last value in the cell its first value made. *)
  let h = Hashtbl.create ~random:false 16 in
  Hashtbl.replace_seq h
    (List.to_seq [("alpha", 1); ("beta", 2); ("gamma", 3); ("beta", 20)]);
  Hashtbl.add_seq h (List.to_seq [("delta", 4); ("alpha", 10)]);
  show_pairs "seq" (List.of_seq (Hashtbl.to_seq h));
  print_endline
    ("seq keys " ^ String.concat "," (List.of_seq (Hashtbl.to_seq_keys h))
     ^ " values "
     ^ String.concat "," (List.map string_of_int (List.of_seq (Hashtbl.to_seq_values h))));
  (* Clearing keeps the bucket array; resetting a table that never
     grew looks the same, so the cache below is where reset has
     something to shrink. *)
  Hashtbl.clear h;
  Hashtbl.add h "fresh" 1;
  show_pairs "cleared" (List.of_seq (Hashtbl.to_seq h));
  show_stats "cleared" (Hashtbl.stats h)

(* Header names do not care about case, so equality and the hash
   both fold it away. The hash has to agree with equality, which is
   why it hashes the folded name rather than the name itself. *)
module Headers = Hashtbl.Make (struct
    type t = string
    let equal a b = String.lowercase_ascii a = String.lowercase_ascii b
    let hash a = Hashtbl.hash (String.lowercase_ascii a)
  end)

(* An identity hash puts every multiple of the bucket count in one
   bucket. Useless in production, and exactly what a test wants:
   the collisions are chosen, not stumbled into. *)
module IntTable = Hashtbl.Make (struct
    type t = int
    let equal = ( = )
    let hash i = i
  end)

let functor_tables () =
  (* of_seq has no ~random parameter, so a generic table built that
     way would take its order from the process default. Make's
     tables are never randomised, which makes this the honest place
     to print an of_seq order whole. *)
  let h =
    Headers.of_seq
      (List.to_seq
         [("Content-Type", 1); ("host", 2); ("Accept", 3);
          ("X-Trace", 4); ("content-length", 5); ("HOST", 20)])
  in
  show_pairs "headers" (List.of_seq (Headers.to_seq h));
  print_endline
    ("host " ^ string_of_int (Headers.find h "Host")
     ^ " accept " ^ string_of_int (Headers.find h "ACCEPT")
     ^ " length " ^ string_of_int (Headers.length h));
  (* Replace keeps the cell and takes the new spelling of the key. *)
  Headers.replace h "CONTENT-TYPE" 10;
  Headers.add h "accept" 30;
  show_pairs "headers edited" (List.of_seq (Headers.to_seq h));
  print_endline
    ("accept history "
     ^ String.concat "," (List.map string_of_int (Headers.find_all h "Accept")));
  Headers.remove h "aCcEpT";
  Headers.remove h "x-trace";
  show_pairs "headers final" (List.of_seq (Headers.to_seq h));
  show_stats "headers" (Headers.stats h);
  print_endline
    (try "cookie " ^ string_of_int (Headers.find h "Cookie")
     with Not_found -> "cookie missing");
  let t = IntTable.create 16 in
  List.iter (fun k -> IntTable.add t k (k * 10))
    [0; 16; 32; 48; 1; 17; 33; 2; 15; 31; -1; -16; 7; 23];
  IntTable.add t 16 999;
  print_endline
    ("collisions: "
     ^ String.concat " "
         (List.map
            (fun (k, v) -> string_of_int k ^ "=" ^ string_of_int v)
            (List.of_seq (IntTable.to_seq t))));
  show_stats "collisions" (IntTable.stats t);
  (* The deepest bucket still finds its tail, and removing the
     shadow on 16 restores the value underneath. *)
  print_endline
    ("find 0 " ^ string_of_int (IntTable.find t 0)
     ^ " find -16 " ^ string_of_int (IntTable.find t (-16))
     ^ " find 16 " ^ string_of_int (IntTable.find t 16));
  IntTable.remove t 16;
  print_endline
    ("16 again " ^ string_of_int (IntTable.find t 16)
     ^ " length " ^ string_of_int (IntTable.length t))

let cache () =
  (* Memoised Collatz lengths. The cache starts at sixteen buckets
     and the intermediate values push it through several resizes,
     so the histogram at the end is the record of rehashing that
     really happened. *)
  let memo = Hashtbl.create ~random:false 16 in
  Hashtbl.add memo 1 0;
  let rec length n =
    match Hashtbl.find_opt memo n with
    | Some l -> l
    | None ->
        let next = if n mod 2 = 0 then n / 2 else 3 * n + 1 in
        let l = length next + 1 in
        Hashtbl.add memo n l;
        l
  in
  let rec direct n = if n = 1 then 0 else 1 + direct (if n mod 2 = 0 then n / 2 else 3 * n + 1) in
  let best = ref (1, 0) in
  for n = 1 to 1000 do
    let l = length n in
    if l > snd !best then best := (n, l)
  done;
  (* Every key the resizes carried still finds its own value, the
     intermediates included, checked against the unmemoised
     definition rather than against the cache itself. *)
  let checked = ref 0 and wrong = ref 0 in
  Hashtbl.iter
    (fun n l ->
       incr checked;
       if Hashtbl.find memo n <> l || direct n <> l then incr wrong)
    memo;
  print_endline
    ("collatz best " ^ string_of_int (fst !best)
     ^ " length " ^ string_of_int (snd !best)
     ^ " 27=" ^ string_of_int (Hashtbl.find memo 27)
     ^ " 871=" ^ string_of_int (Hashtbl.find memo 871)
     ^ " checked " ^ string_of_int !checked
     ^ " wrong " ^ string_of_int !wrong);
  show_stats "cache" (Hashtbl.stats memo);
  (* The whole order of a few thousand bindings would bury the
     output, so the order travels as a rolling code that changes if
     any two bindings swap places, with the head of the sequence
     printed beside it. *)
  let code =
    Hashtbl.fold (fun k v a -> (a * 31 + k * 7 + v) land 0xffffffff) memo 0
  in
  print_endline
    ("cache order " ^ string_of_int code
     ^ " head "
     ^ String.concat " "
         (List.map
            (fun (k, v) -> string_of_int k ^ "=" ^ string_of_int v)
            (List.of_seq (Seq.take 12 (Hashtbl.to_seq memo)))));
  (* A copy rehashes nothing and shares nothing; reset is the one
     that gives the grown bucket array back. *)
  let snapshot = Hashtbl.copy memo in
  Hashtbl.reset memo;
  print_endline
    ("after reset " ^ string_of_int (Hashtbl.length memo)
     ^ " snapshot " ^ string_of_int (Hashtbl.length snapshot)
     ^ " 27 still " ^ string_of_int (Hashtbl.find snapshot 27));
  show_stats "reset" (Hashtbl.stats memo);
  print_endline
    (try "27 in reset " ^ string_of_int (Hashtbl.find memo 27)
     with Not_found -> "27 gone after reset")

let randomised () =
  (* Last, because randomize is process-wide and there is no way
     back. Default tables now draw a seed from real entropy, so
     they get asked only what does not depend on bucket order;
     ~random:false and Make still print the same order they printed
     at the top of the program. *)
  print_endline ("randomised before " ^ string_of_bool (Hashtbl.is_randomized ()));
  Hashtbl.randomize ();
  let counts = Hashtbl.create 16 in
  List.iter
    (fun w ->
       match Hashtbl.find_opt counts w with
       | Some n -> Hashtbl.replace counts w (n + 1)
       | None -> Hashtbl.add counts w 1)
    words;
  let explicit = Hashtbl.create ~random:true 16 in
  List.iter (fun (w, n) -> Hashtbl.add explicit w n)
    [("apple", 1); ("fig", 51); ("nut", 101)];
  Hashtbl.add explicit "fig" 999;
  print_endline
    ("randomised " ^ string_of_bool (Hashtbl.is_randomized ())
     ^ " distinct " ^ string_of_int (Hashtbl.length counts)
     ^ " the " ^ string_of_int (Hashtbl.find counts "the")
     ^ " total " ^ string_of_int (Hashtbl.fold (fun _ n a -> a + n) counts 0)
     ^ " mem tree " ^ string_of_bool (Hashtbl.mem counts "tree")
     ^ " fig history "
     ^ String.concat "," (List.map string_of_int (Hashtbl.find_all explicit "fig")));
  show_pairs "still deterministic" (List.of_seq (Hashtbl.to_seq (build_counts ())));
  let h = Headers.create 16 in
  List.iter (fun (k, v) -> Headers.add h k v)
    [("Content-Type", 1); ("host", 2); ("Accept", 3)];
  show_pairs "make unaffected" (List.of_seq (Headers.to_seq h))

let () =
  word_counts ();
  inverted_index ();
  edits ();
  functor_tables ();
  cache ();
  randomised ()
