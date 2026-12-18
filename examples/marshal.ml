(* Saving a program's state with Marshal, and getting the same
   structure back -- sharing included. The bytes are stock OCaml
   4.14.1's format, so a file this program writes can be read by a
   stock program and the other way round; test/marshal_interop.py
   proves that in both directions. *)

type node = { name : string; mutable links : node list }

let () =
  (* A little graph with a cycle in it. Marshal handles the cycle
     and the sharing, which a hand-written printer would not. *)
  let a = { name = "alpha"; links = [] } in
  let b = { name = "beta"; links = [ a ] } in
  let c = { name = "gamma"; links = [ a; b ] } in
  a.links <- [ b; c ];
  let oc = open_out_bin "graph.bin" in
  Marshal.to_channel oc (a, [ a; b; c ]) [];
  Marshal.to_channel oc (42, "answer", [| 1.5; 2.5 |]) [];
  close_out oc;
  let ic = open_in_bin "graph.bin" in
  let (root, all) : node * node list = Marshal.from_channel ic in
  let (n, word, floats) : int * string * float array =
    Marshal.from_channel ic
  in
  close_in ic;
  Printf.printf "%s links to %s\n" root.name
    (String.concat ", " (List.map (fun x -> x.name) root.links));
  (* The cycle really is a cycle, and the shared nodes really are
     the same blocks, not copies that happen to look alike. *)
  let beta = List.hd root.links in
  Printf.printf "beta links back to root: %b\n"
    (List.hd beta.links == root);
  Printf.printf "root is all.(0): %b, %d nodes\n"
    (root == List.hd all) (List.length all);
  Printf.printf "also saved: %d %s %g\n" n word floats.(1);
  (* To a string and back, with the header doing the measuring. *)
  let s = Marshal.to_string (List.init 1000 (fun i -> (i, string_of_int i))) [] in
  Printf.printf "%d bytes for 1000 pairs, total_size says %d\n"
    (String.length s) (Marshal.total_size (Bytes.of_string s) 0)
