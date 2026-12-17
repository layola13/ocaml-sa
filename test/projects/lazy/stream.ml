type 'a t = Nil | Cons of 'a * 'a t Lazy.t
let rec nats n = lazy (Cons (n, nats (n + 1)))
let rec take n s =
  if n = 0 then []
  else match Lazy.force s with Nil -> [] | Cons (x, t) -> x :: take (n - 1) t
let shared = nats (Lazy.force Config.answer)
