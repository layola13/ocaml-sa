(* Condition, over the same runtime core as Mutex. The mutex a
   waiter carries is the runtime's own record, which is why this
   file does not need to see inside Mutex at all. *)

type t = int

external create : unit -> t = "ocaml_sa_thr_condition_create"
external wait : t -> int -> unit = "ocaml_sa_thr_condition_wait"
external signal : t -> unit = "ocaml_sa_thr_condition_signal"
external broadcast : t -> unit = "ocaml_sa_thr_condition_broadcast"
