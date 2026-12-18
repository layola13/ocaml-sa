(* Marshal interop: the same program writes a file of values or
   reads one back and prints what it found, so the harness can have
   stock 4.14.1 and ocaml-sa each read what the other wrote. The
   reader checks physical sharing and cycles, not just content,
   because a format that quietly copies shared blocks would pass a
   content check and still be wrong. *)

type cyc = { id : int; mutable next : cyc option }
type rec_ = { name : string; nums : int list; ratio : float }
type var = A | B of int | C of string * int list | D of { x : int; y : string }

module SM = Map.Make (String)

let ints =
  [ 0; 1; 63; 64; 127; 128; -1; -128; -129; 32767; 32768; -32768; -32769;
    1073741823; 1073741824; -1073741824; -1073741825; max_int; min_int ]

let write path =
  let oc = open_out_bin path in
  let out v = Marshal.to_channel oc v [] in
  out ints;
  out [ ""; "a"; String.make 31 'b'; String.make 32 'c';
        String.make 255 'd'; String.make 256 'e'; "nul\000inside";
        "caf\xc3\xa9 \xe4\xb8\xad\xe6\x96\x87" ];
  out [ 0.0; -0.0; 1.5; Float.pi; Float.infinity; Float.neg_infinity;
        1e-300; 1.7976931348623157e308 ];
  out (Array.init 300 (fun i -> float_of_int i /. 3.0));
  out [| 1; 2; 3 |];
  out ([||] : int array);
  out (Array.init 5000 (fun i -> i * i - i));
  out { name = "record"; nums = [ 3; 1; 4; 1; 5 ]; ratio = 2.5 };
  out [ A; B 7; C ("see", [ 1; 2 ]); D { x = 9; y = "dee" } ];
  out (42l, -2147483648l, 42L, Int64.max_int, Int64.min_int, 42n,
       5000000000n, -2147483648n);
  (* Sharing: one list three times, a shared string, a shared ref
     whose mutation must be visible through every alias. *)
  let shared = [ 10; 20; 30 ] in
  let s = String.make 12 's' in
  let r = ref 5 in
  out (shared, shared, [ shared ], s, s, r, r);
  (* Sharing far enough apart to need the two-byte offset. *)
  let x = ref 99 in
  out (x, Array.init 1000 (fun i -> ref i), x);
  (* A cycle through a mutable field, plus a self-reference. *)
  let a = { id = 1; next = None } in
  let b = { id = 2; next = Some a } in
  a.next <- Some b;
  out a;
  out (Bytes.of_string "bytes\000here");
  out (List.fold_left (fun m (k, v) -> SM.add k v m) SM.empty
         [ ("one", 1); ("two", 2); ("three", 3); ("four", 4) ]);
  out (Ok (Some [ "nested" ]));
  out (Failure "boom");
  out Not_found;
  let l = lazy (String.make 4 'L') in
  ignore (Lazy.force l);
  out l;
  out (List.init 100000 (fun i -> i));
  out (String.make 10000 'q');
  (* Flags, in the same stream. *)
  let y = [ 1; 2 ] in
  Marshal.to_channel oc (y, y) [ Marshal.No_sharing ];
  Marshal.to_channel oc [ 1073741823; -1073741824 ] [ Marshal.Compat_32 ];
  output_value oc ("output_value", [ 4; 5; 6 ]);
  out `Polymorphic;
  out (`With (3, "arg"));
  close_out oc

let read path =
  let ic = open_in_bin path in
  let inp () = Marshal.from_channel ic in
  let p fmt = Printf.printf (fmt ^^ "\n") in
  let v : int list = inp () in
  p "ints %b %d" (v = ints) (List.fold_left ( + ) 0 v land 0xffffff);
  let v : string list = inp () in
  p "strings %s" (String.concat "," (List.map (fun s -> string_of_int (String.length s)) v));
  p "nul %S utf8 %s" (List.nth v 6) (List.nth v 7);
  let v : float list = inp () in
  p "floats %s"
    (String.concat " " (List.map (fun f -> Int64.to_string (Int64.bits_of_float f)) v));
  let v : float array = inp () in
  p "floatarray %d %.17g %.17g" (Array.length v) v.(0) v.(299);
  let v : int array = inp () in
  p "array %d %d" v.(0) v.(2);
  let v : int array = inp () in
  p "empty %d %b" (Array.length v) (v == [||]);
  let v : int array = inp () in
  p "bigarray %d %d %d" (Array.length v) v.(4999) (Array.fold_left ( + ) 0 v land 0xffffff);
  let v : rec_ = inp () in
  p "record %s %d %g" v.name (List.length v.nums) v.ratio;
  let v : var list = inp () in
  p "variants %s"
    (String.concat " "
       (List.map (function
          | A -> "A" | B n -> "B" ^ string_of_int n
          | C (s, l) -> "C" ^ s ^ string_of_int (List.length l)
          | D r -> "D" ^ string_of_int r.x ^ r.y) v));
  let (a, b, c, d, e, f, g, h) : int32 * int32 * int64 * int64 * int64 * nativeint * nativeint * nativeint = inp () in
  p "sized %ld %ld %Ld %Ld %Ld %nd %nd %nd" a b c d e f g h;
  let (x, y, z, s1, s2, r1, r2) :
        int list * int list * int list list * string * string * int ref * int ref = inp () in
  r1 := 1234;
  p "sharing list %b %b string %b ref %b %d %d"
    (x == y) (x == List.hd z) (s1 == s2) (r1 == r2) !r2 (List.length x);
  let (x, arr, y) : int ref * int ref array * int ref = inp () in
  p "far sharing %b %d %d" (x == y) !x !(arr.(999));
  let a : cyc = inp () in
  let b = match a.next with Some b -> b | None -> a in
  let a2 = match b.next with Some c -> c | None -> b in
  p "cycle %d %d %b %b" a.id b.id (a == a2) (a == b);
  let v : bytes = inp () in
  p "bytes %d %S" (Bytes.length v) (Bytes.to_string v);
  let v : int SM.t = inp () in
  p "map %d %d" (SM.find "three" v) (SM.cardinal v);
  let v : (string list option, string) result = inp () in
  p "result %s" (match v with Ok (Some [ s ]) -> s | _ -> "wrong");
  let v : exn = inp () in
  (* A marshalled exception keeps its name and arguments but not its
     identity, in stock as much as here, so read the block. *)
  let o = Obj.repr v in
  let id = Obj.field o 0 in
  p "exn %s %d %s" (Obj.obj (Obj.field id 0) : string)
    (Obj.obj (Obj.field id 1) : int) (Obj.obj (Obj.field o 1) : string);
  let v : exn = inp () in
  let o = Obj.repr v in
  p "exnconst %d %s %d" (Obj.tag o) (Obj.obj (Obj.field o 0) : string)
    (Obj.obj (Obj.field o 1) : int);
  let v : string = inp () in
  p "forced lazy %s" v;
  let v : int list = inp () in
  p "deep %d %d" (List.length v) (List.fold_left ( + ) 0 v land 0xffffff);
  let v : string = inp () in
  p "longstring %d %c" (String.length v) v.[9999];
  let (x, y) : int list * int list = inp () in
  p "no_sharing %b %b" (x == y) (x = y);
  let v : int list = inp () in
  p "compat32 %s" (String.concat "," (List.map string_of_int v));
  let (s, l) : string * int list = input_value ic in
  p "%s %d" s (List.length l);
  let v : [ `Polymorphic ] = inp () in
  p "poly %b" (v = `Polymorphic);
  let v : [ `With of int * string ] = inp () in
  p "polyarg %s" (match v with `With (n, s) -> string_of_int n ^ s);
  p "pos %d" (pos_in ic);
  (try ignore (Marshal.from_channel ic : int); p "eof no"
   with End_of_file -> p "eof yes");
  close_in ic

let () =
  match Sys.argv with
  | [| _; "write"; path |] -> write path
  | [| _; "read"; path |] -> read path
  | _ -> prerr_endline "usage: prog write|read FILE"; exit 2
