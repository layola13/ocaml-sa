let () = print_endline "store init"
type t = (string * int) list ref
let count = ref 0
exception Missing of string
let create () = ref []
let put t k v = count := !count + 1; t := (k, v) :: !t
let rec find k = function [] -> None | (a,b)::r -> if a=k then Some b else find k r
let get t k = find k !t
module Stats = struct let puts () = !count end
let hidden = 999
let _ = hidden
