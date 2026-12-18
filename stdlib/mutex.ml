(* Mutex, as a face over the runtime unit's lock core. The record
   itself lives there, because the channels need the same lock and
   compile first; [t] here is only a word the externals pass back
   and forth, while user code type-checks against the stock .cmi
   and sees the abstract type it expects. *)

type t = int

external create : unit -> t = "ocaml_sa_thr_mutex_create"
external lock : t -> unit = "ocaml_sa_thr_mutex_lock"
external try_lock : t -> bool = "ocaml_sa_thr_mutex_try_lock"
external unlock : t -> unit = "ocaml_sa_thr_mutex_unlock"
