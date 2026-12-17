type 'a t = Nil | Cons of 'a * 'a t Lazy.t
val nats : int -> int t Lazy.t
val take : int -> 'a t Lazy.t -> 'a list
val shared : int t Lazy.t
