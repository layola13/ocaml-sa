type t
val create : unit -> t
val put : t -> string -> int -> unit
val get : t -> string -> int option
exception Missing of string
module Stats : sig val puts : unit -> int end
