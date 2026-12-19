let counter = ref 0
let bump x = counter := !counter + x; !counter
let f ?(x=10) y z = x+y+z
let rec even n = if n=0 then true else odd (n-1)
and odd n = if n=0 then false else even (n-1)
module Sub = struct let g x = x*3 let h = g end
module F (X : sig val v : int end) = struct let get x = x + X.v end
module R : sig val r : int -> int end = struct let r x = x-1 let hidden x = x end
let shadow x = x+1
let rec selfloop n a = if n=0 then a else selfloop (n-1) (a+1)
let wrap_even n = (if even n then 10 else 20) + Sub.g n
let mixed n = if n > 100 then even n else n = 42
module T = struct let rec x n = if n=0 then 1 else y (n-1) and y n = x n let plain v = v+5 end
