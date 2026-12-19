let counter = ref 0
let bump x = counter := !counter + x; !counter
let f ?(x=10) y z = x+y+z
let rec even n = if n=0 then true else odd (n-1)
and odd n = if n=0 then false else even (n-1)
module Sub = struct let g x = x*3 let h = g end
module F (X : sig val v : int end) = struct let get x = x + X.v end
module R : sig val r : int -> int end = struct let r x = x-1 let hidden x = x end
let shadow x = x+1
