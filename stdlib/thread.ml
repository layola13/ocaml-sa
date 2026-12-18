(* Thread, over the runtime unit's scheduler core. This file owns
   what is genuinely Thread's own -- the Exit exception, the
   uncaught-exception handler and stock's two stderr lines, the
   deprecated no-ops, and the routes into Unix -- while birth,
   death, joining, delay and yield go through the core, which is
   also where the channels get their locks.

   Signals are the honest gap. sigmask and wait_signal refuse by
   name until the signal surface lands as a whole, rather than
   pretending a mask was set. ThreadUnix is not here at all: it is
   Unix under older names, the target program does not mention it,
   and a program that does should be pointed at Unix. *)

type t = int

exception Exit

external create_raw : (unit -> unit) -> t = "ocaml_sa_thr_thread_create"
external self : unit -> t = "ocaml_sa_thr_self"
external id : t -> int = "ocaml_sa_thr_thread_id"
external join : t -> unit = "ocaml_sa_thr_join"
external exit : unit -> unit = "ocaml_sa_thr_exit"
external delay : float -> unit = "ocaml_sa_thr_delay"
external yield : unit -> unit = "ocaml_sa_thr_yield_fn"
external current_id : unit -> int = "ocaml_sa_thr_current_id"
external print_uncaught : int -> exn -> int -> unit
  = "ocaml_sa_thr_print_uncaught"

let default_uncaught_exception_handler e =
  print_uncaught (current_id ()) e 0

let uncaught_handler = ref default_uncaught_exception_handler

let set_uncaught_exception_handler f = uncaught_handler := f

(* Exit ends the thread quietly and runs finally clauses on the way,
   because it is an ordinary exception until it lands here. Anything
   else goes to the handler in the dying thread; a handler that
   raises itself falls back to the default line for the original
   exception plus a second line for its own, in stock's shape. *)
let create f x =
  create_raw (fun () ->
    try ignore (f x)
    with
    | Exit -> ()
    | e ->
        (try !uncaught_handler e
         with e2 ->
           default_uncaught_exception_handler e;
           print_uncaught (current_id ()) e2 1))

let kill _ = invalid_arg "Thread.kill: not implemented"

(* Deprecated in stock and no-ops there, so no-ops here. *)
let wait_read _ = ()
let wait_write _ = ()

let select = Unix.select

let wait_timed_read fd t =
  match Unix.select [ fd ] [] [] t with _ :: _, _, _ -> true | _ -> false

let wait_timed_write fd t =
  match Unix.select [] [ fd ] [] t with _, _ :: _, _ -> true | _ -> false

let wait_pid pid = Unix.waitpid [] pid

let sigmask _ _ =
  failwith
    "Thread.sigmask: not implemented yet (the signal surface lands \
     as a whole with the backend's signal exits; this refuses \
     rather than pretending a mask was set)"

let wait_signal _ =
  failwith
    "Thread.wait_signal: not implemented yet (the signal surface \
     lands as a whole with the backend's signal exits)"
