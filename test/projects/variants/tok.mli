type t = [ `Int of int | `Plus | `Name of string ]
val sample : t list
val one : t
exception Bad of t
