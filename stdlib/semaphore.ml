(* Counting and binary semaphores over one runtime record. Counting
   is unbounded above and Binary saturates, both probed from stock
   before the core was written. *)

module Counting = struct
  type t = int
  external make : int -> t = "ocaml_sa_thr_sem_counting_make"
  external release : t -> unit = "ocaml_sa_thr_sem_release"
  external acquire : t -> unit = "ocaml_sa_thr_sem_acquire"
  external try_acquire : t -> bool = "ocaml_sa_thr_sem_try_acquire"
  external get_value : t -> int = "ocaml_sa_thr_sem_get_value"
end

module Binary = struct
  type t = int
  external make : bool -> t = "ocaml_sa_thr_sem_binary_make"
  external release : t -> unit = "ocaml_sa_thr_sem_release"
  external acquire : t -> unit = "ocaml_sa_thr_sem_acquire"
  external try_acquire : t -> bool = "ocaml_sa_thr_sem_try_acquire"
end
