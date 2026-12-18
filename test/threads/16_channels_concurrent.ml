(* Stock locks each channel around its buffer work, blocking IO
   included, so one output_string lands whole and a shared input
   channel hands each line to exactly one reader. A whole
   Printf.fprintf line is NOT atomic in stock -- the newline is a
   separate call and another thread can land between them, which the
   first version of this case caught by failing its own determinism
   check -- so fprintf is judged on byte totals, where a missing
   channel lock would lose or duplicate buffer contents. Our chan
   record has no lock today; this case is what forces one. *)
let scale = if Array.length Sys.argv > 1 then int_of_string Sys.argv.(1) else 1
let () =
  let n = 6 and per = 400 * scale in
  (* one output_string per line: lines stay pure *)
  let oc = open_out "threads_out.txt" in
  let ts = List.init n (fun t -> Thread.create (fun () ->
    for i = 1 to per do
      output_string oc
        (String.make 60 (Char.chr (Char.code 'a' + t)) ^ string_of_int i ^ "\n")
    done) ()) in
  List.iter Thread.join ts;
  close_out oc;
  let ic = open_in "threads_out.txt" in
  let counts = Array.make n 0 and mixed = ref 0 and total = ref 0 in
  (try while true do
     let line = input_line ic in
     incr total;
     let c = if line = "" then '?' else line.[0] in
     let pure = ref (String.length line > 60) in
     if !pure then
       for i = 1 to 59 do if line.[i] <> c then pure := false done;
     if not !pure then incr mixed
     else if c >= 'a' && c < Char.chr (Char.code 'a' + n)
     then counts.(Char.code c - Char.code 'a') <-
            counts.(Char.code c - Char.code 'a') + 1
   done with End_of_file -> ());
  close_in ic;
  Printf.printf "lines=%d mixed=%d per_thread_ok=%b\n" !total !mixed
    (Array.for_all (fun c -> c = per) counts);
  (* fprintf: interleaving is allowed, losing bytes is not *)
  let oc = open_out "threads_fprintf.txt" in
  let ts = List.init n (fun t -> Thread.create (fun () ->
    for _ = 1 to per do
      Printf.fprintf oc "%s\n" (String.make 60 (Char.chr (Char.code 'a' + t)))
    done) ()) in
  List.iter Thread.join ts;
  close_out oc;
  let ic = open_in_bin "threads_fprintf.txt" in
  let data = really_input_string ic (in_channel_length ic) in
  close_in ic;
  let letters = Array.make n 0 and newlines = ref 0 and other = ref 0 in
  String.iter (fun c ->
    if c = '\n' then incr newlines
    else if c >= 'a' && c < Char.chr (Char.code 'a' + n)
    then letters.(Char.code c - Char.code 'a') <-
           letters.(Char.code c - Char.code 'a') + 1
    else incr other) data;
  Printf.printf "fprintf bytes=%d newlines=%d letters_ok=%b other=%d\n"
    (String.length data) !newlines
    (Array.for_all (fun c -> c = 60 * per) letters) !other;
  (* stdout itself, flushed lines from several threads *)
  let ts = List.init 4 (fun _ -> Thread.create (fun () ->
    for _ = 1 to 50 do print_string (String.make 40 'z' ^ "\n"); flush stdout done) ()) in
  List.iter Thread.join ts;
  (* one input channel, many readers, serialized by the user the way
     stock requires: unserialized input_line loses and garbles lines
     under stock itself (probed: missing, duplicated and malformed
     lines in half the trials), so the differential case cannot ask
     for it. Our channel lock will cover a whole operation, which
     makes the unserialized shape safe for us; that belongs in an
     ocaml-sa-only stress, not in a case stock has to pass. *)
  let oc = open_out "threads_in.txt" in
  let total_lines = 3000 * scale in
  for i = 0 to total_lines - 1 do Printf.fprintf oc "%d\n" i done;
  close_out oc;
  let ic = open_in "threads_in.txt" in
  let seen = Array.make total_lines 0 and m = Mutex.create () in
  let ts = List.init 5 (fun _ -> Thread.create (fun () ->
    let rec go () =
      Mutex.lock m;
      match input_line ic with
      | line -> seen.(int_of_string line) <- seen.(int_of_string line) + 1;
                Mutex.unlock m; go ()
      | exception End_of_file -> Mutex.unlock m
    in go ()) ()) in
  List.iter Thread.join ts;
  close_in ic;
  Printf.printf "input each_once=%b\n" (Array.for_all (fun c -> c = 1) seen)
