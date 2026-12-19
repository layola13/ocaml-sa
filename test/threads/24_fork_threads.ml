(* Fork with threads alive, the ococ shell shape that hung the whole
   service (deep-test F1): the fork child is single-threaded, so its
   first blocking call must not hand the runtime lock to a thread
   that does not exist there. The spinners below keep the lock queue
   populated on purpose, because a queue of runnable threads is
   exactly what made the child's execve precheck park forever on a
   futex. The cases run in order and every child is waited for
   before the next print, so the output is deterministic.

   What stock does, probed before this was written, and what this
   case pins: the surviving thread keeps its id, a mutex held by a
   vanished thread stays locked (joining one hangs in stock too, so
   that is not exercised), channels stay usable in the child even
   when a vanished thread was blocked inside one, Thread.exit in
   the child does not wait for the vanished, and a child can create
   threads of its own, collect garbage, take signals and run
   finalisers. *)

let stop = ref false
let spin_count = ref 0

let spinner () =
  while not !stop do
    incr spin_count;
    Thread.yield ()
  done

let exited = function
  | Unix.WEXITED c -> string_of_int c
  | Unix.WSIGNALED s -> "signal " ^ string_of_int s
  | Unix.WSTOPPED s -> "stopped " ^ string_of_int s

let wait pid = exited (snd (Unix.waitpid [] pid))

(* Some allocation with a checkable answer, enough of it that a
   collector running over a torn thread table would notice. *)
let garbage n =
  let acc = ref 0 in
  for i = 1 to n do
    let a = Array.init 50 (fun j -> (i + j, string_of_int (i * j))) in
    acc := !acc + fst a.(49) + String.length (snd a.(10))
  done;
  !acc

let () =
  let spinners = List.init 3 (fun _ -> Thread.create spinner ()) in
  (* A thread blocked in a pipe read and one parked on a condition,
     so the child inherits every scheduler state, not just runnable. *)
  let pipe_r, pipe_w = Unix.pipe () in
  let pipe_ic = Unix.in_channel_of_descr pipe_r in
  let _reader =
    Thread.create
      (fun () -> try while true do ignore (input_line pipe_ic) done
                 with _ -> ())
      ()
  in
  (* Parked on a mutex main holds, not on a condition: stock
     4.14.1 itself hangs a fork child that allocates enough while
     a thread sits in Condition.wait (native always, bytecode once
     spinners join in), and a referee that hangs referees nothing.
     Our runtime parks both the same way, so the state covered is
     the same. *)
  let cm = Mutex.create () in
  Mutex.lock cm;
  let parker =
    Thread.create (fun () -> Mutex.lock cm; Mutex.unlock cm) ()
  in
  let held = Mutex.create () in
  let held_ready = ref false in
  let holder =
    Thread.create
      (fun () ->
         Mutex.lock held; held_ready := true;
         while not !stop do Thread.delay 0.01 done;
         Mutex.unlock held)
      ()
  in
  while not !held_ready do Thread.delay 0.005 done;
  Thread.delay 0.05;
  flush stdout;

  (* 1. The ococ shell itself: a handler thread forks, the child
     setsid/dup2/allocates its arguments and execs. The parent
     reads the shell's output from a pipe. *)
  let shell () =
    let out_r, out_w = Unix.pipe () in
    flush stdout;
    match Unix.fork () with
    | 0 ->
        (try
           ignore (Unix.setsid ());
           Unix.dup2 out_w Unix.stdout;
           Unix.dup2 out_w Unix.stderr;
           Unix.close out_r; Unix.close out_w;
           let args =
             Array.of_list
               ("/bin/sh" :: "-c" ::
                [ Printf.sprintf "printf shell-hi-%d" (garbage 2000 mod 1000) ])
           in
           Unix.execve "/bin/sh" args (Unix.environment ())
         with _ -> Unix._exit 127)
    | pid ->
        Unix.close out_w;
        let ic = Unix.in_channel_of_descr out_r in
        let s = try input_line ic with End_of_file -> "<eof>" in
        let st = wait pid in
        Printf.printf "shell %s exit %s\n%!" s st
  in
  let handler = Thread.create shell () in
  Thread.join handler;

  (* 2. Twenty fork+exec rounds from rotating worker threads while
     the spinners run, because the scheduler lock itself is part of
     the race: a thread returning from a system call may be holding
     it at the fork instant. *)
  let results = Array.make 20 "" in
  let rm = Mutex.create () in
  let workers =
    List.init 4 (fun w ->
      Thread.create
        (fun () ->
           for i = 0 to 4 do
             let k = w * 5 + i in
             let out_r, out_w = Unix.pipe () in
             flush stdout;
             match Unix.fork () with
             | 0 ->
                 (try
                    Unix.dup2 out_w Unix.stdout;
                    Unix.close out_r; Unix.close out_w;
                    ignore (garbage 300);
                    Unix.execv "/bin/echo"
                      [| "/bin/echo"; "n" ^ string_of_int k |]
                  with _ -> Unix._exit 127)
             | pid ->
                 Unix.close out_w;
                 let ic = Unix.in_channel_of_descr out_r in
                 let s = try input_line ic with End_of_file -> "<eof>" in
                 ignore (wait pid);
                 Mutex.lock rm; results.(k) <- s; Mutex.unlock rm
           done)
        ())
  in
  List.iter Thread.join workers;
  Printf.printf "rounds %s\n%!" (String.concat "," (Array.to_list results));

  (* 2b. create_process forks too, underneath, and its child was
     only ever lucky: it runs no blocking call before execve, so it
     hung only if a preemption tick landed in between. Same fix,
     because the reset sits in the fork exit itself. *)
  let cps = Array.make 8 "" in
  let cws =
    List.init 4 (fun w ->
      Thread.create
        (fun () ->
           for i = 0 to 1 do
             let k = w * 2 + i in
             let out_r, out_w = Unix.pipe () in
             let pid =
               Unix.create_process "/bin/echo"
                 [| "/bin/echo"; "c" ^ string_of_int k |]
                 Unix.stdin out_w Unix.stderr
             in
             Unix.close out_w;
             let ic = Unix.in_channel_of_descr out_r in
             let s = try input_line ic with End_of_file -> "<eof>" in
             ignore (wait pid);
             Mutex.lock rm; cps.(k) <- s; Mutex.unlock rm
           done)
        ())
  in
  List.iter Thread.join cws;
  Printf.printf "spawn %s\n%!" (String.concat "," (Array.to_list cps));

  (* 3. Main forks and the child keeps living as an OCaml program:
     allocation, a full collection, threads of its own under a
     mutex, a vanished mutex that stays locked, and a second fork
     from inside the child. *)
  flush stdout;
  (match Unix.fork () with
   | 0 ->
       let g = garbage 5000 in
       Gc.full_major ();
       let m = Mutex.create () and n = ref 0 in
       let ts =
         List.init 4 (fun _ ->
           Thread.create
             (fun () ->
                for _ = 1 to 1000 do
                  Mutex.lock m; incr n; Mutex.unlock m
                done;
                ignore (garbage 200))
             ())
       in
       List.iter Thread.join ts;
       flush stdout;
       let grand =
         match Unix.fork () with
         | 0 ->
             Printf.printf "grandchild %d\n%!" (garbage 1000 mod 10000);
             exit 6
         | pid -> wait pid
       in
       Printf.printf "child main self=%d garbage=%d count=%d held=%b grand=%s\n%!"
         (Thread.id (Thread.self ())) (g mod 10000) !n
         (Mutex.try_lock held) grand;
       exit 3
   | pid -> Printf.printf "child main exit %s\n%!" (wait pid));

  (* 4. A worker forks and the child keeps living. This is the case
     a naive reset gets wrong: the backend hands the child the main
     thread's TCB with the TLS word cleared, so asking who I am
     after the fork answers "main", and the survivor would run on
     main's descriptor with its own shadow stack. The child creates
     a thread and switches back and forth under GC pressure, which
     is where that mismatch corrupts roots. *)
  let w =
    Thread.create
      (fun () ->
         let me = Thread.id (Thread.self ()) in
         flush stdout;
         match Unix.fork () with
         | 0 ->
             let deep =
               let rec go d acc =
                 if d = 0 then acc
                 else go (d - 1) (acc + String.length (string_of_int d))
               in
               go 2000 0
             in
             let t =
               Thread.create
                 (fun () ->
                    let g = garbage 3000 in
                    Gc.full_major ();
                    Printf.printf "child new thread %d garbage=%d\n%!"
                      (Thread.id (Thread.self ())) (g mod 10000))
                 ()
             in
             ignore (garbage 3000);
             Thread.join t;
             Gc.full_major ();
             Printf.printf "child worker self=%d was=%d deep=%d\n%!"
               (Thread.id (Thread.self ())) me deep;
             exit 4
         | pid -> Printf.printf "child worker exit %s\n%!" (wait pid))
      ()
  in
  Thread.join w;

  (* 5. The input channel a vanished thread was blocked inside.
     Stock lets the child read from it; our channel lock covers the
     blocking read itself, so the child has to recognise the owner
     as vanished rather than park behind it. The parent's reader is
     still alive and may steal lines, so a feeder keeps writing
     until the child gets one. *)
  flush stdout;
  (match Unix.fork () with
   | 0 ->
       let done_ = ref false in
       let feeder =
         Thread.create
           (fun () ->
              let i = ref 0 in
              while not !done_ && !i < 1000 do
                ignore (Unix.write pipe_w (Bytes.of_string "hello\n") 0 6);
                incr i; Thread.delay 0.005
              done)
           ()
       in
       let s = input_line pipe_ic in
       done_ := true;
       Thread.join feeder;
       Printf.printf "child channel %s\n%!" s;
       exit 0
   | pid -> Printf.printf "child channel exit %s\n%!" (wait pid));

  (* 6. Signals and finalisers in the child: the disposition is
     inherited, the pending mask is not, and the collector's queue
     still runs. *)
  let hits = ref 0 in
  Sys.set_signal Sys.sigusr1 (Sys.Signal_handle (fun _ -> incr hits));
  flush stdout;
  (match Unix.fork () with
   | 0 ->
       Unix.kill (Unix.getpid ()) Sys.sigusr1;
       Unix.sleepf 0.05;
       (* In a helper, or the shadow frame mirrors the value and the
          finaliser waits on register reuse instead. *)
       let reg () =
         Gc.finalise (fun _ -> Printf.printf "child finaliser\n%!") (ref 1)
       in
       reg ();
       Gc.full_major ();
       Gc.full_major ();
       Printf.printf "child hits=%d\n%!" !hits;
       exit 0
   | pid ->
       Printf.printf "child signal exit %s parent hits=%d\n%!" (wait pid) !hits);

  (* 7. Leaving: main's Thread.exit in the child must not wait for
     threads that do not exist there, and a worker simply returning
     ends the child cleanly. *)
  flush stdout;
  (match Unix.fork () with
   | 0 -> Printf.printf "child thread.exit\n%!"; Thread.exit ()
   | pid -> Printf.printf "child thread.exit %s\n%!" (wait pid));
  let w2 =
    Thread.create
      (fun () ->
         flush stdout;
         match Unix.fork () with
         | 0 -> Printf.printf "child worker returns %d\n%!" (garbage 500 mod 100)
         | pid -> Printf.printf "child worker return exit %s\n%!" (wait pid))
      ()
  in
  Thread.join w2;

  (* 7b. The other two shapes the deep test caught, with a thread
     busy allocating the way catalog decoding is at cold start,
     because that is when ococ hung most readily. The asynchronous
     shell registry does not wait: it registers the child, answers
     other work, and polls. And fs/find forks a search tool and
     reads it dry, which took 30.4 seconds to answer an empty array
     when the child never execed. *)
  let _busy =
    Thread.create
      (fun () -> while not !stop do ignore (garbage 30) done) ()
  in
  Thread.delay 0.02;
  let served = ref 0 in
  let async_pid =
    let fd =
      Unix.openfile "async.out" [ Unix.O_WRONLY; Unix.O_CREAT; Unix.O_TRUNC ]
        0o644
    in
    flush stdout;
    match Unix.fork () with
    | 0 ->
        (try
           ignore (Unix.setsid ());
           Unix.dup2 fd Unix.stdout;
           Unix.close fd;
           ignore (garbage 1000);
           Unix.execv "/bin/sh"
             [| "/bin/sh"; "-c"; "sleep 0.2; printf async-done" |]
         with _ -> Unix._exit 127)
    | pid -> Unix.close fd; pid
  in
  let rec poll () =
    match Unix.waitpid [ Unix.WNOHANG ] async_pid with
    | 0, _ -> incr served; ignore (garbage 20); Thread.delay 0.01; poll ()
    | _, st -> exited st
  in
  let async_st = poll () in
  let async_out =
    let ic = open_in "async.out" in
    let s = try input_line ic with End_of_file -> "<eof>" in
    close_in ic; s
  in
  Printf.printf "async %s exit %s served %b\n%!" async_out async_st
    (!served > 0);
  Unix.mkdir "tree" 0o755;
  Unix.mkdir "tree/sub" 0o755;
  List.iter
    (fun f ->
       let oc = open_out f in output_string oc "x\n"; close_out oc)
    [ "tree/hello.txt"; "tree/sub/hello-again.txt"; "tree/other.txt" ];
  let finder =
    Thread.create
      (fun () ->
         let out_r, out_w = Unix.pipe () in
         flush stdout;
         match Unix.fork () with
         | 0 ->
             (try
                Unix.dup2 out_w Unix.stdout;
                Unix.close out_r; Unix.close out_w;
                ignore (garbage 1000);
                Unix.execv "/bin/sh"
                  [| "/bin/sh"; "-c";
                     "find tree -name '*hello*' | sort | tr '\n' ' '" |]
              with _ -> Unix._exit 127)
         | pid ->
             Unix.close out_w;
             let ic = Unix.in_channel_of_descr out_r in
             let s = try input_line ic with End_of_file -> "<eof>" in
             Printf.printf "find [%s] exit %s\n%!" s (wait pid))
      ()
  in
  Thread.join finder;

  (* 8. The parent is still whole: its threads ran through all of
     it, the parked thread still wakes, and a fresh shell still works. *)
  Mutex.unlock cm;
  stop := true;
  List.iter Thread.join spinners;
  Thread.join holder; Thread.join parker;
  Printf.printf "parent spinners ran %b held still %b\n%!"
    (!spin_count > 0) (Mutex.try_lock held);
  let handler2 = Thread.create shell () in
  Thread.join handler2;
  Printf.printf "done\n%!"
