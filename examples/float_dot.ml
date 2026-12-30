(* BEAR's C float kernel through the sa_c_f64_dot primitive
   (bear-ocaml-asm 2f15a92, --c-float=on).  The whole dot loop
   runs in the C object the backend links in; accumulation is
   sequential f64 from 0.0, bit-identical to the OCaml loop
   below.  Build single-file with the kernel linked:

     ./compile.sh examples/float_dot.ml -o /tmp/float_dot
     # with backend --c-float=on (see docs/C_FLOAT.md upstream)

   Without --c-float=on the extern has no kernel behind it and
   the build or the stub fails loudly; it never falls back to a
   different computation silently. *)

external dot : float array -> float array -> int -> int -> float
  = "sa_c_f64_dot"

let () =
  let n = 4096 in
  let a = Array.init n (fun i -> float_of_int i /. 7.0) in
  let b = Array.init n (fun i -> float_of_int (n - i) /. 11.0) in
  let s = ref 0.0 in
  for i = 0 to n - 1 do
    s := !s +. a.(i) *. b.(i)
  done;
  let k = dot a b n 1 in
  Printf.printf "loop %.17g kernel %.17g bits_equal %s\n" !s k
    (string_of_bool (Int64.bits_of_float !s = Int64.bits_of_float k))
