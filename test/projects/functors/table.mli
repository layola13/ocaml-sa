module Make (Key : Ordered.S) : sig
  type 'a t
  val empty : 'a t
  val add : Key.t -> 'a -> 'a t -> 'a t
  val find : Key.t -> 'a t -> 'a
  val keys : 'a t -> string
  val fresh : unit -> int
end
