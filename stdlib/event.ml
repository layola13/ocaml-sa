(* Event, whose rendezvous core lives in the runtime unit. Stock's
   event.ml is not on this toolchain, only its .mli, so the core is
   ours: channel queues of offers under the one runtime lock, with
   wrap functions and abort handlers running in the thread that
   synced. User code still type-checks against the stock .cmi. *)

type 'a channel = int
type 'a event = int

external new_channel : unit -> 'a channel = "ocaml_sa_thr_event_new_channel"
external send : 'a channel -> 'a -> unit event = "ocaml_sa_thr_event_send"
external receive : 'a channel -> 'a event = "ocaml_sa_thr_event_receive"
external always : 'a -> 'a event = "ocaml_sa_thr_event_always"
external choose : 'a event list -> 'a event = "ocaml_sa_thr_event_choose"
external wrap : 'a event -> ('a -> 'b) -> 'b event = "ocaml_sa_thr_event_wrap"
external wrap_abort : 'a event -> (unit -> unit) -> 'a event
  = "ocaml_sa_thr_event_wrap_abort"
external guard : (unit -> 'a event) -> 'a event = "ocaml_sa_thr_event_guard"
external sync : 'a event -> 'a = "ocaml_sa_thr_event_sync"
external poll : 'a event -> 'a option = "ocaml_sa_thr_event_poll"

let select evs = sync (choose evs)
