(* The Sys constants and the small queries. backend_type is left
   out on purpose: ours says Other "ocaml-sa" where the reference
   bytecode program says Bytecode, which RESULT records as a
   deliberate deviation, and printing it here would only turn this
   case permanently red for a known answer. Sys.time gets shape
   questions only, plus one that tells CPU time from wall time. *)

let show label f =
  print_endline
    (label ^ " "
     ^ (try f () with
        | Sys_error s -> "Sys_error [" ^ String.escaped s ^ "]"
        | End_of_file -> "End_of_file"
        | Invalid_argument s -> "Invalid_argument [" ^ s ^ "]"
        | Failure s -> "Failure [" ^ s ^ "]"
        | Not_found -> "Not_found"
        | Sys_blocked_io -> "Sys_blocked_io"))

let () =
  print_endline ("word " ^ string_of_int Sys.word_size
                 ^ " int " ^ string_of_int Sys.int_size
                 ^ " big_endian " ^ string_of_bool Sys.big_endian);
  print_endline ("max_string " ^ string_of_int Sys.max_string_length);
  print_endline ("max_array " ^ string_of_int Sys.max_array_length);
  print_endline ("max_floatarray " ^ string_of_int Sys.max_floatarray_length);
  print_endline ("os " ^ Sys.os_type ^ " unix " ^ string_of_bool Sys.unix
                 ^ " win32 " ^ string_of_bool Sys.win32
                 ^ " cygwin " ^ string_of_bool Sys.cygwin);
  print_endline ("version " ^ Sys.ocaml_version
                 ^ " development " ^ string_of_bool Sys.development_version);
  let r = Sys.ocaml_release in
  print_endline ("release " ^ string_of_int r.Sys.major ^ "."
                 ^ string_of_int r.Sys.minor ^ "."
                 ^ string_of_int r.Sys.patchlevel ^ " extra "
                 ^ (match r.Sys.extra with
                    | None -> "None"
                    | Some (Sys.Plus, s) -> "Plus " ^ s
                    | Some (Sys.Tilde, s) -> "Tilde " ^ s));
  print_endline ("interactive " ^ string_of_bool !Sys.interactive);
  Sys.interactive := true;
  print_endline ("interactive set " ^ string_of_bool !Sys.interactive);
  Sys.interactive := false;
  print_endline ("signals "
                 ^ String.concat " "
                     (List.map string_of_int
                        [ Sys.sigabrt; Sys.sigalrm; Sys.sigfpe; Sys.sighup;
                          Sys.sigill; Sys.sigint; Sys.sigkill; Sys.sigpipe;
                          Sys.sigquit; Sys.sigsegv; Sys.sigterm; Sys.sigusr1;
                          Sys.sigusr2; Sys.sigchld; Sys.sigcont; Sys.sigstop;
                          Sys.sigtstp; Sys.sigttin; Sys.sigttou; Sys.sigvtalrm;
                          Sys.sigprof; Sys.sigbus; Sys.sigpoll; Sys.sigsys;
                          Sys.sigtrap; Sys.sigurg; Sys.sigxcpu; Sys.sigxfsz ]));
  print_endline ("opaque " ^ string_of_int (Sys.opaque_identity 42)
                 ^ " " ^ Sys.opaque_identity "s");
  print_endline ("runtime_variant [" ^ Sys.runtime_variant () ^ "]");
  show "warnings" (fun () ->
    let a = Sys.runtime_warnings_enabled () in
    Sys.enable_runtime_warnings true;
    let b = Sys.runtime_warnings_enabled () in
    Sys.enable_runtime_warnings false;
    let c = Sys.runtime_warnings_enabled () in
    string_of_bool a ^ " " ^ string_of_bool b ^ " " ^ string_of_bool c);
  let t0 = Sys.time () in
  let acc = ref 0 in
  for i = 1 to 2000000 do acc := !acc + i mod 7 done;
  let t1 = Sys.time () in
  print_endline ("time nonnegative " ^ string_of_bool (t0 >= 0.)
                 ^ " moves forward " ^ string_of_bool (t1 >= t0)
                 ^ " plausible " ^ string_of_bool (t1 < 3600.)
                 ^ " acc " ^ string_of_int !acc);
  let before = Sys.time () in
  let _ = Sys.command "sleep 1" in
  let after = Sys.time () in
  print_endline ("sleeping a second is not CPU time "
                 ^ string_of_bool (after -. before < 0.5)
                 ^ " still forward " ^ string_of_bool (after >= before))
