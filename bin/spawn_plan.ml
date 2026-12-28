(* The fork+exec spawn transform, in its disabled state.

   bear's final unlock checklist (relay 70664/70665, 181 lines) is
   clear about where this stands: the backend's sa_unix_spawn with
   bit 16 and the close table has not landed, no pin has been
   reported, and G0 has not passed, so the frontend may write the
   recognizer, the plan and the census, and it may not emit a hit
   for a real call site. This module is exactly that much. The
   switch below is a constant, not an environment variable, because
   an environment variable is a way to turn it on and there is not
   supposed to be one yet. Code generation does not read anything
   here, which is what makes "the SA did not change" a property of
   the construction rather than a hope about a flag.

   What the recognizer does produce, per fork call site, is a plan
   wherever one can be built and the full list of reasons the site
   falls back. It does not stop at the first reason. A census that
   stops early tells muse which rule happened to be checked first;
   the question the checklist's section 7 actually asks -- have the
   real call sites landed in one fallback class in bulk, and should
   the rule be re-argued -- needs every reason at every site, plus
   the near misses whose only problem is one named shape.

   The SA emission is not here yet. bear sent the specification in
   relay 70693-70695 and it hashes to what he said, so the layouts
   are no longer a guess: argv and env are (ptr, len) pairs at a
   16-byte stride, the close table is i32, a null envp inherits
   while a non-null zero length is a truly empty environment, and
   the 1MiB staging formula adds no per-item byte. What is still
   missing is a backend to meet -- bit 16 and the close table have
   not landed and no pin has been reported -- and emission that
   has never run against the exit it calls would look finished
   without being tested. The plan and the cfg encoding are the
   boundary until G4.

   This is rule version 2. Version 1 was the source-text census in
   scripts/spawn_census.py, which could count a tree without
   compiling it and found no hits in ococ at all. The Typedtree
   version differs in two ways that matter, and R10 wants both
   named: close of a variable descriptor is a runtime guard rather
   than an immediate fd-unproven, because the checklist allows the
   guard and bear accepted the accounting in relay 70692, and the
   failure shapes a text scan had to file together as handler-form
   split here into the shapes muse would actually have to decide
   about separately. docs/SPAWN-TRANSFORM.md defines every token
   and carries the incremental numbers. *)

open Typedtree
open Asttypes

let rule_version = 2
let transform_enabled = false

(* cfg, from the review sheet's section 3, which quotes the
   specification's section 2: 64 bytes, zeroed, then filled.
   stdio i32 at 0/4/8, flags u32 at 12, cwd pointer and length at
   16/24, pgid i32 at 32, reserved at 36, the close table's
   pointer and length at 40/48, reserved at 56. The offsets live
   here as data so the test can pin them before any emission reads
   them. *)
let cfg_size = 64
let cfg_offsets =
  [ ("stdin", 0); ("stdout", 4); ("stderr", 8); ("flags", 12);
    ("cwd", 16); ("cwd_len", 24); ("pgid", 32); ("reserved36", 36);
    ("close", 40); ("close_len", 48); ("reserved56", 56) ]

(* Flags. Bit 16 (exec failure prints the fixed line and exits 127)
   and bit 2 (keep SIGPIPE's disposition) are always set; setsid is
   bit 1, the PATH search behind the p forms is bit 8, and bit 4
   (close everything from 3 up) is only ever set for a proven
   close-everything shape, which OCaml source cannot spell in the
   whitelist, so nothing here sets it. *)
let flag_setsid = 1
let flag_keep_sigpipe = 2
let flag_close_all = 4
let flag_path_search = 8
let flag_exec_fail_127 = 16
let flag_whitelist =
  flag_setsid lor flag_keep_sigpipe lor flag_close_all
  lor flag_path_search lor flag_exec_fail_127

type stdio = Inherit | Devnull | Closed | From of expression

let stdio_code = function
  | Inherit -> -1
  | Devnull -> -2
  | Closed -> -3
  | From _ -> 0 (* the runtime descriptor, >= 0 *)

type exec_kind = Execv | Execve | Execvp | Execvpe

let exec_kind_name = function
  | Execv -> "execv" | Execve -> "execve"
  | Execvp -> "execvp" | Execvpe -> "execvpe"

let exec_searches_path = function Execvp | Execvpe -> true | _ -> false

(* A runtime guard is the checklist's answer to what static proof
   cannot do. R4 allows it explicitly for close: descriptors that
   are all >= 3 take the spawn, anything else takes the original
   fork whole. The same shape covers the shapes section 2.8 leaves
   unpinned -- an embedded NUL, an empty argv, an empty path --
   because the guard runs in the parent on values already
   evaluated once, and a failed guard means the original code runs
   untouched. Without guards the recognizer would have to refuse
   every close of a pipe end, which is to say every real site, and
   the census would measure the recognizer instead of the program. *)
type guard =
  | Fd_at_least_3 of expression
  | Path_usable of expression
  | Argv_usable of expression
  | Env_usable of expression
  | Cwd_usable of expression

let guard_name = function
  | Fd_at_least_3 _ -> "fd>=3"
  | Path_usable _ -> "path-nonempty-no-nul"
  | Argv_usable _ -> "argv-nonempty-no-nul"
  | Env_usable _ -> "env-no-nul"
  | Cwd_usable _ -> "cwd-no-nul"

type plan = {
  stdio : stdio array;
  close : expression list;
  cwd : expression option;
  setsid : bool;
  pgid : int;
  exec : (exec_kind * expression * expression * expression option) option;
  guards : guard list;
  flags : int;
}

type site = {
  file : string;
  line : int;
  col : int;
  hit : bool;
  reasons : string list;
  plan : plan option;
  parent_pid : string option;
  fork_exception_case : bool;
}

(* ---------- names, as the type checker resolved them ---------- *)

let rec qualified = function
  | Path.Pident id -> Some [ Ident.name id ]
  | Path.Pdot (p, s) -> Option.map (fun l -> l @ [ s ]) (qualified p)
  | Path.Papply _ -> None

let ident_name e =
  match e.exp_desc with
  | Texp_ident (path, _, _) -> qualified path
  | _ -> None

let is_name names e = ident_name e = Some names

(* UnixLabels is the same unit under a labeled signature; the
   driver already maps both names onto the one Unix unit, and a
   program that opens UnixLabels writes fork with that path. *)
let unix_name e =
  match ident_name e with
  | Some [ ("Unix" | "UnixLabels"); s ] -> Some s
  | _ -> None

let call_of e =
  match e.exp_desc with
  | Texp_apply (fn, args) ->
      let args =
        List.filter_map
          (fun (label, a) -> Option.map (fun a -> (label, a)) a)
          args
      in
      Some (fn, args)
  | _ -> None

let positional args =
  List.filter_map
    (fun (label, a) -> match label with Nolabel -> Some a | _ -> None)
    args

let is_unit e =
  match e.exp_desc with
  | Texp_construct (_, cstr, []) -> cstr.Types.cstr_name = "()"
  | _ -> false

let int_literal e =
  match e.exp_desc with
  | Texp_constant (Const_int n) -> Some n
  | _ -> None

let string_literal e =
  match e.exp_desc with
  | Texp_constant (Const_string (s, _, _)) -> Some s
  | _ -> None

let std_descr e =
  match unix_name e with
  | Some "stdin" -> Some 0
  | Some "stdout" -> Some 1
  | Some "stderr" -> Some 2
  | _ -> None

let rec list_literal e =
  match e.exp_desc with
  | Texp_construct (_, cstr, []) when cstr.Types.cstr_name = "[]" -> Some []
  | Texp_construct (_, cstr, [ h; t ]) when cstr.Types.cstr_name = "::" ->
      Option.map (fun t -> h :: t) (list_literal t)
  | _ -> None

(* ---------- expression purity ----------

   The transform's largest semantic risk is timing: the original
   evaluates path, argv, env, descriptors and cwd in the child
   after the fork, and the spawn needs them in the parent before
   the call. An expression that can raise is the sharp case --
   List.hd in the child lands in the child's handler and exits 127,
   and the same List.hd in the parent raises where the caller can
   see it -- so the whitelist is allocation only. Array.of_list,
   list append and string concatenation build a fresh value from
   their arguments and raise nothing short of memory, which the
   spawn's own staging would not survive either. Everything else
   that calls anything is shared-state, including Unix.environment
   (another thread's putenv is exactly the shared mutable state R9
   names) and a mutable record field. An array identifier is fine:
   the emission snapshots it immediately before the call, which is
   the copy R9 asks for. *)
let pure_calls =
  [ [ "Stdlib"; "Array"; "of_list" ]; [ "Stdlib"; "@" ];
    [ "Stdlib"; "List"; "append" ]; [ "Stdlib"; "^" ] ]

let rec pure_expr e =
  match e.exp_desc with
  | Texp_ident _ | Texp_constant _ -> true
  | Texp_construct (_, _, es) | Texp_tuple es | Texp_array es ->
      List.for_all pure_expr es
  | Texp_field (r, _, lbl) -> lbl.Types.lbl_mut = Immutable && pure_expr r
  | Texp_record { fields; extended_expression; _ } ->
      Option.fold ~none:true ~some:pure_expr extended_expression
      && Array.for_all
           (fun (_, d) ->
             match d with Overridden (_, e) -> pure_expr e | Kept _ -> true)
           fields
  | Texp_apply _ -> (
      match call_of e with
      | Some (fn, args) ->
          (match ident_name fn with
           | Some names -> List.mem names pure_calls
           | None -> false)
          && List.for_all (fun (_, a) -> pure_expr a) args
      | None -> false)
  | Texp_open (_, e) -> pure_expr e
  | _ -> false

(* A literal the guards would always refuse is worth naming in the
   census rather than leaving as a guard nobody can see fail. *)
let literal_unusable e =
  match string_literal e with
  | Some s -> s = "" || String.contains s '\000'
  | None -> (
      match e.exp_desc with
      | Texp_array [] -> true
      | Texp_array es ->
          List.exists
            (fun e ->
              match string_literal e with
              | Some s -> String.contains s '\000'
              | None -> false)
            es
      | _ -> false)

(* ---------- the child's statements ---------- *)

type handler_kind = H_unit | H_prerr_literal | H_prerr_other | H_write | H_other

type handler = {
  h_id : int;
  h_kind : handler_kind;
  h_exit : (bool * int) option; (* Stdlib.exit rather than _exit, code *)
  h_catch_all : bool;
}

type stmt =
  | S_dup2 of expression * expression * bool (* source, dest, cloexec asked *)
  | S_close of expression
  | S_open_devnull of Ident.t * bool (* cloexec *)
  | S_chdir of expression
  | S_setsid
  | S_exec of exec_kind * expression * expression * expression option
  | S_exit of bool * int option
  | S_reason of string

type placed = { stmt : stmt; try_id : int option; loc : Location.t }

let contains_call pred e =
  let found = ref false in
  let it =
    { Tast_iterator.default_iterator with
      Tast_iterator.expr =
        (fun it e ->
          (match call_of e with
           | Some (fn, _) when pred fn -> found := true
           | _ -> ());
          Tast_iterator.default_iterator.Tast_iterator.expr it e) }
  in
  it.Tast_iterator.expr it e;
  !found

let is_unix_call names fn =
  match unix_name fn with Some s -> List.mem s names | None -> false

let exit_of e =
  match call_of e with
  | Some (fn, args) -> (
      match positional args with
      | [ a ] ->
          if is_name [ "Stdlib"; "exit" ] fn then Some (true, int_literal a)
          else if unix_name fn = Some "_exit" then Some (false, int_literal a)
          else None
      | _ -> None)
  | None -> None

(* A handler, reduced to what the checklist cares about. The prerr
   forms split because bit 16 prints one fixed 27-byte line: a
   literal line becomes that line, which muse accepted in relay
   70164, while a formatted message carrying the program name and
   the errno is information the fixed line does not have, and the
   checklist files it under exit-form. A write to a pipe is a
   handshake, not a diagnostic, and stays child-write. *)
let classify_handler id cases =
  match cases with
  | [ c ] ->
      let catch_all =
        match c.c_lhs.pat_desc with Tpat_any | Tpat_var _ -> true | _ -> false
      in
      let body = c.c_rhs in
      let rec last e =
        match e.exp_desc with Texp_sequence (_, b) -> last b | _ -> e
      in
      let h_exit =
        match exit_of (last body) with
        | Some (stdlib, Some code) -> Some (stdlib, code)
        | _ -> None
      in
      let kind =
        if contains_call (is_unix_call [ "write"; "write_substring" ]) body
        then H_write
        else if
          contains_call
            (fun fn ->
              is_name [ "Stdlib"; "prerr_endline" ] fn
              || is_name [ "Stdlib"; "prerr_string" ] fn)
            body
        then begin
          (* Exactly one prerr of a literal, optionally followed by
             the exit. Anything wrapped, formatted or repeated is
             the other kind. *)
          let head =
            match body.exp_desc with
            | Texp_sequence (a, _) when h_exit <> None -> a
            | _ -> body
          in
          match call_of head with
          | Some (fn, args)
            when (is_name [ "Stdlib"; "prerr_endline" ] fn
                  || is_name [ "Stdlib"; "prerr_string" ] fn) -> (
              match positional args with
              | [ a ] when string_literal a <> None -> H_prerr_literal
              | _ -> H_prerr_other)
          | _ -> H_prerr_other
        end
        else if is_unit body then H_unit
        else if h_exit <> None && exit_of body <> None then H_unit
        else H_other
      in
      { h_id = id; h_kind = kind; h_exit; h_catch_all = catch_all }
  | _ ->
      { h_id = id; h_kind = H_other; h_exit = None; h_catch_all = false }

let openfile_devnull e =
  match call_of e with
  | Some (fn, args) when unix_name fn = Some "openfile" -> (
      match positional args with
      | [ path; flags; _perm ] -> (
          match string_literal path with
          | Some "/dev/null" ->
              let cloexec =
                match list_literal flags with
                | Some fs ->
                    List.exists
                      (fun f ->
                        match f.exp_desc with
                        | Texp_construct (_, cstr, _) ->
                            cstr.Types.cstr_name = "O_CLOEXEC"
                        | _ -> false)
                      fs
                | None -> false
              in
              Some cloexec
          | _ -> None)
      | _ -> None)
  | _ -> None

(* Flatten the child into statements in order, each tagged with the
   try that covers it. The try structure is the whole failure
   semantics -- a chdir in its own try with a unit handler is a
   chdir whose failure the program ignores, and the same chdir
   inside the exec's try exits 127 -- so flattening without the
   tags would throw away the part the census most needs. *)
let flatten_child child =
  let stmts = ref [] in
  let handlers = ref [] in
  let next_try = ref 0 in
  let add try_id loc stmt = stmts := { stmt; try_id; loc } :: !stmts in
  let rec walk try_id e =
    match e.exp_desc with
    | Texp_sequence (a, b) -> walk try_id a; walk try_id b
    | Texp_open (_, e) -> walk try_id e
    | Texp_try (body, cases) ->
        let id = !next_try in
        incr next_try;
        handlers := classify_handler id cases :: !handlers;
        walk (Some id) body
    | Texp_let (Nonrecursive, [ vb ], body) -> (
        match vb.vb_pat.pat_desc, openfile_devnull vb.vb_expr with
        | Tpat_var (id, _), Some cloexec ->
            add try_id e.exp_loc (S_open_devnull (id, cloexec));
            walk try_id body
        | _ ->
            (* A binding the whitelist does not know. The body still
               walks, because the exec behind it is worth a plan,
               but the site falls back: the binding ran in the
               child and the plan cannot say what it did. *)
            add try_id e.exp_loc (S_reason "child-let");
            walk try_id body)
    | _ -> statement try_id e
  and statement try_id e =
    let loc = e.exp_loc in
    match exit_of e with
    | Some (stdlib, code) -> add try_id loc (S_exit (stdlib, code))
    | None -> (
        match call_of e with
        | Some (fn, args) -> (
            let pos = positional args in
            match unix_name fn, pos with
            | Some "dup2", [ src; dst ] ->
                (* dup2 carries an optional cloexec. The cfg has no
                   way to ask for it, and a stdio descriptor closed
                   at exec is not the one the program dup'd, so an
                   explicit Some is its own reason. *)
                let cloexec =
                  List.exists
                    (fun (label, a) ->
                      label = Optional "cloexec"
                      && (match a.exp_desc with
                          | Texp_construct (_, cstr, _) ->
                              cstr.Types.cstr_name = "Some"
                          | _ -> true))
                    args
                in
                add try_id loc (S_dup2 (src, dst, cloexec))
            | Some "close", [ fd ] -> add try_id loc (S_close fd)
            | Some "chdir", [ d ] -> add try_id loc (S_chdir d)
            | Some "setsid", [ _ ] -> add try_id loc S_setsid
            | Some "execv", [ p; a ] ->
                add try_id loc (S_exec (Execv, p, a, None))
            | Some "execve", [ p; a; env ] ->
                add try_id loc (S_exec (Execve, p, a, Some env))
            | Some "execvp", [ p; a ] ->
                add try_id loc (S_exec (Execvp, p, a, None))
            | Some "execvpe", [ p; a; env ] ->
                add try_id loc (S_exec (Execvpe, p, a, Some env))
            | Some ("write" | "write_substring"), _ ->
                add try_id loc (S_reason "child-write")
            | Some "putenv", _ -> add try_id loc (S_reason "putenv")
            | Some "openfile", _ -> add try_id loc (S_reason "child-openfile")
            | Some "fork", _ -> add try_id loc (S_reason "double-fork")
            | Some
                ("signal" | "sigprocmask" | "sigsuspend" | "umask" | "chroot"
                | "setuid" | "setgid" | "set_nonblock" | "clear_nonblock"
                | "pipe" | "socketpair"),
                _ ->
                add try_id loc (S_reason "signal-statement")
            | Some _, _ -> add try_id loc (S_reason "unix-statement")
            | None, _ ->
                if is_name [ "Stdlib"; "ignore" ] fn then
                  match pos with
                  | [ inner ] -> statement try_id inner
                  | _ -> add try_id loc (S_reason "continues-ocaml")
                else if is_name [ "Stdlib"; "List"; "iter" ] fn then
                  match pos with
                  | [ f; l ] when unix_name f = Some "close" -> (
                      match list_literal l with
                      | Some fds -> List.iter (fun fd -> add try_id loc (S_close fd)) fds
                      | None -> add try_id loc (S_reason "close-list-variable"))
                  | _ -> add try_id loc (S_reason "continues-ocaml")
                else if
                  is_name [ "Stdlib"; "prerr_endline" ] fn
                  || is_name [ "Stdlib"; "prerr_string" ] fn
                  || is_name [ "Stdlib"; "flush" ] fn
                then add try_id loc (S_reason "child-write")
                else if contains_call (is_unix_call [ "fork" ]) e then
                  add try_id loc (S_reason "double-fork")
                else add try_id loc (S_reason "continues-ocaml"))
        | None -> (
            match e.exp_desc with
            | Texp_ifthenelse _ | Texp_match _ | Texp_while _ | Texp_for _ ->
                if contains_call (is_unix_call [ "fork" ]) e then
                  add try_id loc (S_reason "double-fork")
                else add try_id loc (S_reason "conditional-statement")
            | _ ->
                if is_unit e then ()
                else add try_id loc (S_reason "continues-ocaml")))
  in
  walk None child;
  (List.rev !stmts, !handlers)

(* ---------- one site ---------- *)

let analyze_child child =
  let stmts, handlers = flatten_child child in
  let reasons = ref [] in
  let reason r = if not (List.mem r !reasons) then reasons := r :: !reasons in
  let handler_of id = List.find_opt (fun h -> h.h_id = id) handlers in
  let indexed = List.mapi (fun i s -> (i, s)) stmts in
  let execs =
    List.filter_map
      (fun (i, s) ->
        match s.stmt with
        | S_exec (k, p, a, env) -> Some (i, s, k, p, a, env)
        | _ -> None)
      indexed
  in
  let exec =
    match execs with
    | [] -> reason "continues-ocaml"; None
    | [ one ] -> Some one
    | one :: _ -> reason "multiple-exec"; Some one
  in
  let exec_try =
    match exec with Some (_, s, _, _, _, _) -> s.try_id | None -> None
  in
  let exec_index =
    match exec with Some (i, _, _, _, _, _) -> i | None -> List.length stmts
  in
  (* The failure form. Bit 16 prints the fixed line and exits 127
     for a bad descriptor, a failed chdir and a failed exec alike,
     so the original has to route all three to the same place
     before the two can be called the same program. A statement
     outside any try raises uncaught in the child today, which
     prints a Fatal error and exits 2; a statement in its own
     swallowing try is a failure the program deliberately ignores;
     and a silent handler in front of _exit 127 is the shape most
     of ococ actually writes, which differs from bit 16 by exactly
     the 27 bytes. Each gets its own name because muse's decision
     is different for each. *)
  let terminal_exit =
    List.find_map
      (fun (i, s) ->
        match s.stmt with
        | S_exit (stdlib, code) when i > exec_index && s.try_id = None ->
            Some (stdlib, code)
        | _ -> None)
      indexed
  in
  let check_exit stdlib code =
    if stdlib then reason "exit-form";
    match code with Some 127 -> () | _ -> reason "exit-form"
  in
  let failure_form () =
    match exec with
    | None -> ()
    | Some (_, s, _, _, _, _) -> (
        match s.try_id with
        | None -> reason "failure-unprotected"
        | Some id -> (
            match handler_of id with
            | None -> reason "failure-unprotected"
            | Some h ->
                if not h.h_catch_all then reason "handler-narrow";
                (match h.h_kind with
                 | H_write -> reason "child-write"
                 | H_prerr_other -> reason "exit-form"
                 | H_other -> reason "handler-other"
                 | H_prerr_literal -> ()
                 | H_unit -> reason "silent-127");
                match h.h_exit, terminal_exit with
                | Some (stdlib, code), _ -> check_exit stdlib (Some code)
                | None, Some (stdlib, code) -> check_exit stdlib code
                | None, None -> reason "continues-ocaml"))
  in
  failure_form ();
  List.iter
    (fun (i, s) ->
      match s.stmt with
      | S_reason r -> reason r
      | S_exit _ ->
          if exec <> None && i < exec_index then reason "conditional-statement"
      | S_exec _ -> ()
      | _ ->
          if i > exec_index then reason "exec-not-terminal";
          (match s.try_id with
           | None -> reason "failure-unprotected"
           | Some id when Some id = exec_try -> ()
           | Some id -> (
               match handler_of id with
               | None -> reason "failure-unprotected"
               | Some h -> (
                   if not h.h_catch_all then reason "handler-narrow";
                   match h.h_kind, h.h_exit with
                   | H_write, _ -> reason "child-write"
                   | H_unit, Some (stdlib, code) ->
                       reason "silent-127";
                       check_exit stdlib (Some code)
                   | H_unit, None -> (
                       match s.stmt with
                       | S_chdir _ -> reason "chdir-ignored"
                       | S_setsid -> reason "setsid-ignored"
                       | _ -> reason "ignored-failure")
                   | H_prerr_literal, Some (stdlib, code) ->
                       check_exit stdlib (Some code)
                   | H_prerr_other, _ -> reason "exit-form"
                   | _ -> reason "handler-other"))))
    indexed;
  (* The plan, built whether or not the site fell back, because a
     near miss with a plan is what a relaxed rule would emit and
     the census should show it. *)
  let stdio = Array.make 3 Inherit in
  let stdio_at = Array.make 3 None in
  let close = ref [] in
  let cwd = ref None in
  let chdir_at = ref None in
  let setsid = ref false in
  let devnulls = ref [] in
  let devnull_closed = ref [] in
  let closed_idents = ref [] in
  let ident_of e =
    match e.exp_desc with
    | Texp_ident (Path.Pident id, _, _) -> Some id
    | _ -> None
  in
  let is_devnull e =
    match ident_of e with
    | Some id -> List.exists (fun (d, _) -> Ident.same d id) !devnulls
    | None -> false
  in
  List.iter
    (fun (i, s) ->
      match s.stmt with
      | S_open_devnull (id, cloexec) -> devnulls := (id, cloexec) :: !devnulls
      | S_dup2 (src, dst, cloexec) ->
          if cloexec then reason "dup2-cloexec";
          (match ident_of src with
           | Some id
             when List.exists (Ident.same id) !closed_idents
                  && not (is_devnull src) ->
               (* close before the dup2 that reads the same number:
                  the backend stages its sources first, so the
                  canonical order would resurrect a descriptor the
                  program had already closed. *)
               reason "close-before-dup2"
           | _ -> ());
          (match std_descr dst with
           | None -> reason "dup2-nonstd"
           | Some d ->
               if stdio_at.(d) <> None then reason "duplicate-stdio";
               stdio.(d) <- (if is_devnull src then Devnull else From src);
               stdio_at.(d) <- Some i;
               if not (pure_expr src) then reason "shared-state")
      | S_close fd -> (
          match std_descr fd with
          | Some d ->
              (* close of a standard descriptor is the -3 encoding,
                 not a close-table entry. The checklist's R4 line
                 about a literal 0/1/2 is about the table, where
                 the backend skips what the original really closes;
                 in the stdio slot the two agree. *)
              stdio.(d) <- Closed;
              stdio_at.(d) <- Some i
          | None ->
              if is_devnull fd then
                (match ident_of fd with
                 | Some id -> devnull_closed := id :: !devnull_closed
                 | None -> ())
              else begin
                close := fd :: !close;
                (match ident_of fd with
                 | Some id -> closed_idents := id :: !closed_idents
                 | None -> ());
                if not (pure_expr fd) then reason "shared-state"
              end)
      | S_chdir d ->
          if !cwd <> None then reason "multiple-chdir";
          cwd := Some d;
          chdir_at := Some i;
          if not (pure_expr d) then reason "shared-state"
      | S_setsid ->
          if !setsid then reason "multiple-setsid";
          setsid := true
      | S_exec _ | S_exit _ | S_reason _ -> ())
    indexed;
  (* R3. The backend lands stdio before it chdirs, so a chdir that
     ran first in the original would report its failure on the new
     stderr instead of the old one. Only a changed stderr can tell
     the difference, which is the ruling's own condition. *)
  (match !chdir_at, stdio_at.(2) with
   | Some c, Some s when c < s && stdio.(2) <> Inherit ->
       reason "chdir-first"
   | _ -> ());
  List.iter
    (fun (id, _cloexec) ->
      let used = Array.exists (fun s -> s = Devnull) stdio in
      if used && not (List.exists (Ident.same id) !devnull_closed) then
        reason "devnull-not-closed")
    !devnulls;
  let guards = ref [] in
  let plan =
    match exec with
    | None -> None
    | Some (_, _, kind, path, argv, env) ->
        (* R1, fail-closed. The p forms in glibc fall back to
           /bin/sh for a script without a shebang and the backend's
           PATH search does not, so a p form hits only when the
           program can be shown not to depend on that. Nothing in
           Typedtree shows it -- a literal is a name, not a file --
           so rule version 2 lets no p form through and says so in
           the census rather than pretending a literal is proof. *)
        if exec_searches_path kind then reason "r1-sh-fallback";
        List.iter
          (fun e -> if not (pure_expr e) then reason "shared-state")
          (path :: argv :: Option.to_list env);
        (* An empty argv and an empty path are the unpinned shapes.
           An empty environment is not: execve with [||] is a real,
           specified request for no environment at all, and folding
           it into the same reason would refuse F07's central case. *)
        if literal_unusable path || literal_unusable argv then
          reason "nul-or-empty-literal";
        (match env with
         | Some { exp_desc = Texp_array (_ :: _ as es); _ } ->
             if
               List.exists
                 (fun e ->
                   match string_literal e with
                   | Some s -> String.contains s '\000'
                   | None -> false)
                 es
             then reason "nul-or-empty-literal"
         | _ -> ());
        (match !cwd with
         | Some d ->
             (* An empty cwd stays a non-null length 0, which bit 16
                reports and exits 127 for. A NUL in it is the
                unpinned shape, so that one still falls back. *)
             (match string_literal d with
              | Some s when String.contains s '\000' ->
                  reason "nul-or-empty-literal"
              | _ -> ());
             guards := Cwd_usable d :: !guards
         | None -> ());
        guards :=
          Path_usable path :: Argv_usable argv
          :: (match env with Some e -> [ Env_usable e ] | None -> [])
          @ !guards;
        List.iter (fun fd -> guards := Fd_at_least_3 fd :: !guards) !close;
        let flags =
          flag_exec_fail_127 lor flag_keep_sigpipe
          lor (if !setsid then flag_setsid else 0)
          lor (if exec_searches_path kind then flag_path_search else 0)
        in
        Some
          { stdio;
            close = List.rev !close;
            cwd = !cwd;
            setsid = !setsid;
            (* OCaml 4.14.1's Unix has no setpgid, so no source
               program can ask for one and the field stays 0. The
               checklist maps three setpgid forms that the language
               surface does not have; the plan keeps the slot and
               docs/SPAWN-TRANSFORM.md says why it is empty. *)
            pgid = 0;
            exec = Some (kind, path, argv, env);
            guards = !guards;
            flags }
  in
  (List.sort String.compare !reasons, plan)

(* ---------- finding the sites ---------- *)

let is_fork_call e =
  match call_of e with
  | Some (fn, args) ->
      unix_name fn = Some "fork"
      && (match positional args with [ a ] -> is_unit a | _ -> false)
  | None -> false

let split_cases cases =
  let values = ref [] and exns = ref [] in
  let rec split (p : computation general_pattern) =
    match p.pat_desc with
    | Tpat_value v -> (Some (v :> pattern), None)
    | Tpat_exception v -> (None, Some (v :> pattern))
    | Tpat_or (a, b, row) ->
        let va, ea = split a and vb, eb = split b in
        let join x y =
          match x, y with
          | Some x, Some y -> Some { p with pat_desc = Tpat_or (x, y, row) }
          | Some _, None -> x
          | None, _ -> y
        in
        (join va vb, join ea eb)
  in
  List.iter
    (fun c ->
      let v, x = split c.c_lhs in
      Option.iter (fun p -> values := (p, c.c_guard, c.c_rhs) :: !values) v;
      Option.iter (fun _ -> exns := c :: !exns) x)
    cases;
  (List.rev !values, !exns)

let site_of_match loc cases =
  let values, exns = split_cases cases in
  let child = ref None and parent = ref None and shape_ok = ref true in
  List.iter
    (fun (p, guard, rhs) ->
      if guard <> None then shape_ok := false;
      match p.pat_desc with
      | Tpat_constant (Const_int 0) ->
          if !child <> None then shape_ok := false;
          child := Some rhs
      | Tpat_var (id, _) ->
          if !parent <> None then shape_ok := false;
          parent := Some (Some (Ident.name id), rhs)
      | Tpat_any ->
          if !parent <> None then shape_ok := false;
          parent := Some (None, rhs)
      | _ -> shape_ok := false)
    values;
  let file = loc.Location.loc_start.Lexing.pos_fname in
  let line = loc.Location.loc_start.Lexing.pos_lnum in
  let col =
    loc.Location.loc_start.Lexing.pos_cnum
    - loc.Location.loc_start.Lexing.pos_bol
  in
  match !child, !parent with
  | Some child, Some (pid, _parent_rhs) when !shape_ok ->
      (* The parent branch needs no audit beyond the binding: it
         cannot name anything the child bound, the type checker
         saw to that, and a synchronous negative return raises
         Unix_error where the fork's own failure raised it, which
         is what keeps an exception case on the match honest. *)
      let reasons, plan = analyze_child child in
      { file; line; col; hit = (reasons = [] && plan <> None); reasons; plan;
        parent_pid = pid; fork_exception_case = exns <> [] }
  | _ ->
      { file; line; col; hit = false; reasons = [ "fork-shape" ]; plan = None;
        parent_pid = None; fork_exception_case = exns <> [] }

let sites_of_structure structure =
  let sites = ref [] in
  let matched_forks = ref [] in
  let loose_forks = ref [] in
  let it =
    { Tast_iterator.default_iterator with
      Tast_iterator.expr =
        (fun it e ->
          (match e.exp_desc with
           | Texp_match (scrut, cases, _) when is_fork_call scrut ->
               matched_forks := scrut.exp_loc :: !matched_forks;
               sites := site_of_match scrut.exp_loc cases :: !sites
           | _ -> if is_fork_call e then loose_forks := e.exp_loc :: !loose_forks);
          Tast_iterator.default_iterator.Tast_iterator.expr it e) }
  in
  it.Tast_iterator.structure it structure;
  (* A fork that is not a match scrutinee -- stored, tested twice,
     returned -- is still a call site, and a census that only
     counted the shape it likes would flatter the hit rate. *)
  List.iter
    (fun loc ->
      if not (List.exists (fun m -> m = loc) !matched_forks) then
        sites :=
          { file = loc.Location.loc_start.Lexing.pos_fname;
            line = loc.Location.loc_start.Lexing.pos_lnum;
            col =
              loc.Location.loc_start.Lexing.pos_cnum
              - loc.Location.loc_start.Lexing.pos_bol;
            hit = false; reasons = [ "fork-shape" ]; plan = None;
            parent_pid = None; fork_exception_case = false }
          :: !sites)
    !loose_forks;
  List.sort
    (fun a b -> compare (a.file, a.line, a.col) (b.file, b.line, b.col))
    !sites

(* ---------- the census record ---------- *)

let json_string s =
  let b = Buffer.create (String.length s + 2) in
  Buffer.add_char b '"';
  String.iter
    (fun c ->
      match c with
      | '"' -> Buffer.add_string b "\\\""
      | '\\' -> Buffer.add_string b "\\\\"
      | '\n' -> Buffer.add_string b "\\n"
      | c when Char.code c < 32 ->
          Buffer.add_string b (Printf.sprintf "\\u%04x" (Char.code c))
      | c -> Buffer.add_char b c)
    s;
  Buffer.add_char b '"';
  Buffer.contents b

let json_list items = "[" ^ String.concat "," items ^ "]"
let json_strings l = json_list (List.map json_string l)

let expr_label e =
  match ident_name e with
  | Some names -> String.concat "." names
  | None -> (
      match string_literal e with
      | Some s -> Printf.sprintf "%S" s
      | None -> (
          match call_of e with
          | Some (fn, _) -> (
              match ident_name fn with
              | Some names -> String.concat "." names ^ " (...)"
              | None -> "<call>")
          | None -> "<expr>"))

let stdio_label = function
  | Inherit -> "inherit"
  | Devnull -> "devnull"
  | Closed -> "closed"
  | From e -> "from:" ^ expr_label e

let site_to_json ~unit s =
  let plan =
    match s.plan with
    | None -> "null"
    | Some p ->
        let exec =
          match p.exec with
          | None -> "null"
          | Some (kind, path, _argv, env) ->
              Printf.sprintf
                "{\"kind\":%s,\"path\":%s,\"env\":%s}"
                (json_string (exec_kind_name kind))
                (json_string (expr_label path))
                (match env with
                 | None -> "\"inherit\""
                 | Some e -> json_string (expr_label e))
        in
        Printf.sprintf
          "{\"stdio\":%s,\"stdio_codes\":%s,\"close\":%s,\"cwd\":%s,\
           \"setsid\":%b,\"pgid\":%d,\"flags\":%d,\"exec\":%s,\"guards\":%s}"
          (json_strings (Array.to_list (Array.map stdio_label p.stdio)))
          (json_list
             (Array.to_list
                (Array.map (fun x -> string_of_int (stdio_code x)) p.stdio)))
          (json_strings (List.map expr_label p.close))
          (match p.cwd with
           | None -> "null"
           | Some e -> json_string (expr_label e))
          p.setsid p.pgid p.flags exec
          (json_strings
             (List.sort String.compare (List.map guard_name p.guards)))
  in
  Printf.sprintf
    "{\"rule\":%d,\"enabled\":%b,\"unit\":%s,\"file\":%s,\"line\":%d,\
     \"col\":%d,\"hit\":%b,\"reasons\":%s,\"parent_pid\":%s,\
     \"fork_exception_case\":%b,\"cfg_size\":%d,\"plan\":%s}"
    rule_version transform_enabled (json_string unit) (json_string s.file)
    s.line s.col s.hit (json_strings s.reasons)
    (match s.parent_pid with None -> "null" | Some p -> json_string p)
    s.fork_exception_case cfg_size plan

(* OCAML_SA_SPAWN_CENSUS=path appends one record per fork call site
   in every unit this process type-checks. Workers run in parallel
   and share the path, so a unit's records go out in one O_APPEND
   write; a torn line would look like a call site that does not
   exist. Units served from the unit cache are not type-checked and
   therefore not counted, which is why a census run is a cold run
   and the script that reads it says so. *)
(* A lone file is type-checked twice in one process, once to scan
   it and once for real, and its sites must not arrive twice. A
   project can still check a vendored unit in more than one
   process, so the reader deduplicates by site as well; this table
   only keeps the common case clean. *)
let census_seen = Hashtbl.create 64

let census ~unit structure =
  match Sys.getenv_opt "OCAML_SA_SPAWN_CENSUS" with
  | None | Some "" -> ()
  | Some path -> (
      let sites =
        List.filter
          (fun s ->
            let key = (unit, s.file, s.line, s.col) in
            if Hashtbl.mem census_seen key then false
            else (Hashtbl.add census_seen key (); true))
          (sites_of_structure structure)
      in
      match sites with
      | [] -> ()
      | sites ->
          let text =
            String.concat ""
              (List.map (fun s -> site_to_json ~unit s ^ "\n") sites)
          in
          let fd =
            Unix.openfile path
              [ Unix.O_WRONLY; Unix.O_CREAT; Unix.O_APPEND; Unix.O_CLOEXEC ]
              0o644
          in
          let rec write_all off =
            if off < String.length text then
              write_all
                (off + Unix.write_substring fd text off (String.length text - off))
          in
          write_all 0;
          Unix.close fd)
