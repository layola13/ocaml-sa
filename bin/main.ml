(* ocaml-sa: OCaml -> SA compiler.

   The frontend is the official OCaml 4.14.1 compiler-libs all the way
   through type checking: Parse.implementation, then
   Typemod.type_implementation, and code generation walks the
   Typedtree. That matters beyond catching type errors with the
   official diagnostics. Names arrive resolved to Paths, so a user
   function that shadows (+) can never be mistaken for Stdlib.(+);
   type abbreviations expand; comparisons pick their instruction from
   the operand type and refuse structural types loudly instead of
   comparing pointers by accident.

   Anything outside the supported subset fails loudly with a source
   location. There is no silent fallback anywhere in this file. *)

open Typedtree
open Asttypes

exception Unsupported of Location.t * string

(* A single-typing worker found vendored units its Typedtree needs
   and the bundle does not hold; the driver widens the bundle and
   runs the pass again. *)
exception Need_more_vendored of string list

(* Phase timing, OCAML_SA_TIMING=1. Sys.time is this process's CPU
   time, which is the honest number for work this process does on a
   shared machine, and wall clock rides beside it because CPU alone
   cannot see a phase spent waiting: the bundle child and DCE's
   summary workers both looked like a few hundredths of a second
   in the parent's table while the build stood still for seconds.
   Labels accumulate, so per-unit work sums into its phase, and the
   report prints in first-seen order with a call count. *)
let timing_on =
  match Sys.getenv_opt "OCAML_SA_TIMING" with
  | Some ("" | "0") | None -> false
  | Some _ -> true
let timing_tbl : (string, float ref * float ref * int ref) Hashtbl.t =
  Hashtbl.create 16
let timing_order = ref []
let time_it label f =
  if not timing_on then f ()
  else begin
    let t0 = Sys.time () and w0 = Unix.gettimeofday () in
    let r = f () in
    let dt = Sys.time () -. t0 and dw = Unix.gettimeofday () -. w0 in
    let cell =
      match Hashtbl.find_opt timing_tbl label with
      | Some c -> c
      | None ->
          let c = (ref 0., ref 0., ref 0) in
          Hashtbl.add timing_tbl label c;
          timing_order := label :: !timing_order;
          c
    in
    let t, w, n = cell in
    t := !t +. dt;
    w := !w +. dw;
    incr n;
    r
  end
let timing_report () =
  if timing_on then begin
    let total = ref 0. in
    List.iter
      (fun label ->
        let t, w, n = Hashtbl.find timing_tbl label in
        total := !total +. !t;
        Printf.eprintf
          "ocaml-sa: timing: %-28s %8.3fs cpu %8.3fs wall  (%d calls)\n" label
          !t !w !n)
      (List.rev !timing_order);
    Printf.eprintf "ocaml-sa: timing: %-28s %8.3fs cpu\n" "TOTAL(instrumented)" !total
  end

module Ident_tbl = Hashtbl.Make (struct
  type t = Ident.t
  let equal = Ident.same
  let hash id = Hashtbl.hash (Ident.name id)
end)

let timing_counters : (string, int ref) Hashtbl.t = Hashtbl.create 16
let count_add label n =
  if timing_on then
    let c =
      match Hashtbl.find_opt timing_counters label with
      | Some c -> c
      | None -> let c = ref 0 in Hashtbl.add timing_counters label c; c
    in
    c := !c + n
(* Inside a stage, where the time went -- the type segment first.
   [user:type] is the frontend's largest single bill and almost all
   of it is compiler-libs, which this driver may not rewrite, so the
   useful question is narrower: how much of the bill is the checker
   itself, and how much is the work around it that a driver could
   in principle move, share or skip. compiler-libs exposes exactly
   a few seams a driver may wrap without touching the checker --
   the persistent-signature loader, module strengthening, functor
   application and well-formedness checks, all forward references
   meant to be filled in -- so under timing those seams time
   themselves here, charged to the section that was running. The
   seams nest (strengthening loads a .cmi), so a row is exclusive:
   a nested seam's time comes off its caller's row, and the rows of
   one section plus everything unseamed add up to the section.
   What has no seam -- Env's refresh of a loaded signature, the
   lazy component substitution behind a first lookup, saving the
   signature, the annotation walk -- is priced from the SIGPROF
   samples below, which carry their section for exactly this; the
   direct rows here are the anchor that says whether the samples
   can be trusted. Off, none of this exists: the wrappers install
   only under timing, and a section change is one boolean read. *)
let accounting_on =
  timing_on || Sys.getenv_opt "OCAML_SA_PROFILE" <> None
let type_section = ref "other"
let with_section label f =
  if not accounting_on then f ()
  else begin
    let old = !type_section in
    type_section := label;
    match f () with
    | r -> type_section := old; r
    | exception e -> type_section := old; raise e
  end
let sub_tbl : (string, float ref * float ref * int ref) Hashtbl.t =
  Hashtbl.create 16
let sub_stack : (float ref * float ref) list ref = ref []
let sub_time name f =
  let label = !type_section ^ "/" ^ name in
  let mine = (ref 0., ref 0.) in
  sub_stack := mine :: !sub_stack;
  let t0 = Sys.time () and w0 = Unix.gettimeofday () in
  let finish () =
    let dt = Sys.time () -. t0 and dw = Unix.gettimeofday () -. w0 in
    sub_stack := List.tl !sub_stack;
    (match !sub_stack with
     | (ct, cw) :: _ -> ct := !ct +. dt; cw := !cw +. dw
     | [] -> ());
    let cell =
      match Hashtbl.find_opt sub_tbl label with
      | Some c -> c
      | None ->
          let c = (ref 0., ref 0., ref 0) in
          Hashtbl.add sub_tbl label c; c
    in
    let t, w, n = cell in
    t := !t +. (dt -. !(fst mine));
    w := !w +. (dw -. !(snd mine));
    incr n
  in
  match f () with
  | r -> finish (); r
  | exception e -> finish (); raise e
let () =
  if timing_on then begin
    let load = !Persistent_env.Persistent_signature.load in
    Persistent_env.Persistent_signature.load :=
      (fun ~unit_name ->
        sub_time "cmi-load" (fun () -> load ~unit_name));
    let strengthen = !Env.strengthen in
    Env.strengthen :=
      (fun ~aliasable env mty path ->
        sub_time "strengthen" (fun () -> strengthen ~aliasable env mty path));
    let functor_app = !Env.check_functor_application in
    Env.check_functor_application :=
      (fun ~errors ~loc ~lid_whole_app ~f0_path ~args ~arg_path ~arg_mty
           ~param_mty env ->
        sub_time "functor-app" (fun () ->
            functor_app ~errors ~loc ~lid_whole_app ~f0_path ~args
              ~arg_path ~arg_mty ~param_mty env));
    let well_formed = !Env.check_well_formed_module in
    Env.check_well_formed_module :=
      (fun env loc name mty ->
        sub_time "well-formed" (fun () -> well_formed env loc name mty))
  end
let timing_clear () =
  Hashtbl.clear timing_tbl;
  Hashtbl.clear timing_counters;
  Hashtbl.clear sub_tbl;
  timing_order := []

let sub_report prefix =
  if timing_on then
    Hashtbl.iter
      (fun l (t, w, n) ->
        Printf.eprintf
          "ocaml-sa: timing: %s sub:%-28s %8.3fs cpu %8.3fs wall  (%d calls)\n"
          prefix l !t !w !n)
      sub_tbl

(* A worker's timing table as lines, for the file it leaves on the
   way out: the parent's table never saw a worker's stages, so the
   worker CPU total stood in every profile with nothing inside it. *)
let timing_dump oc =
  Hashtbl.iter
    (fun label (t, w, n) ->
      Printf.fprintf oc "%s %.4f %.4f %d\n" label !t !w !n)
    timing_tbl;
  Hashtbl.iter
    (fun label (t, w, n) ->
      Printf.fprintf oc "sub:%s %.4f %.4f %d\n" label !t !w !n)
    sub_tbl;
  Hashtbl.iter
    (fun label n -> Printf.fprintf oc "count:%s %d.0 0.0 1\n" label !n)
    timing_counters

(* OCAML_SA_PROFILE=path: SIGPROF sampling inside a worker, because
   stage timers say which stage and only a stack says what in it.
   The handler keeps raw callstacks; printing them in the handler
   would allocate in signal context and skew what it measures. Each
   worker appends its stacks to the path on the way out. A sample
   carries the section that was running, because a stack alone
   cannot say whether Env was refreshing a signature for the
   checker or for code generation, and pricing the unseamed part
   of one section needs exactly that split; forty frames because
   fourteen cut the seam frames -- gen_annot, save_signature,
   find_pers_struct -- off the deep checker stacks they were meant
   to identify. OCAML_SA_PROFILE_MS sets the interval. *)
let profile_samples : (string * Printexc.raw_backtrace) list ref = ref []
let profile_start () =
  match Sys.getenv_opt "OCAML_SA_PROFILE" with
  | None | Some "" -> ()
  | Some path ->
      Printexc.record_backtrace true;
      Sys.set_signal Sys.sigprof
        (Sys.Signal_handle
           (fun _ ->
             profile_samples :=
               (!type_section, Printexc.get_callstack 40)
               :: !profile_samples));
      let iv =
        match Sys.getenv_opt "OCAML_SA_PROFILE_MS" with
        | Some v -> (try float_of_string v /. 1000. with _ -> 0.004)
        | None -> 0.004
      in
      ignore
        (Unix.setitimer Unix.ITIMER_PROF
           { Unix.it_interval = iv; Unix.it_value = iv });
      at_exit (fun () ->
          ignore
            (Unix.setitimer Unix.ITIMER_PROF
               { Unix.it_interval = 0.; Unix.it_value = 0. });
          if !profile_samples <> [] then begin
            let oc =
              open_out_gen [ Open_append; Open_creat ] 0o644 path
            in
            List.iter
              (fun (section, bt) ->
                Printf.fprintf oc "=== %s\n" section;
                output_string oc (Printexc.raw_backtrace_to_string bt))
              !profile_samples;
            close_out oc
          end)

(* OCAML_SA_CMI_TRACE=path: each worker appends the persistent
   units its check actually loaded, because the dependency graph
   only bounds that set -- a direct dependency the checker never
   looks inside is never read, and a transitive one behind a type
   is. *)
let cmi_trace name =
  match Sys.getenv_opt "OCAML_SA_CMI_TRACE" with
  | None | Some "" -> ()
  | Some path ->
      let oc = open_out_gen [ Open_append; Open_creat ] 0o644 path in
      Printf.fprintf oc "%s: %s\n" name
        (String.concat " "
           (Misc.Stdlib.String.Set.elements (Env.used_persistent ())));
      close_out oc

let unsupported loc fmt =
  Printf.ksprintf (fun s -> raise (Unsupported (loc, s))) fmt

(* ---------- types ---------- *)

(* What a type means for code generation. Every OCaml value lives in
   one i64 word, using the real 4.14.1 uniform representation: an
   immediate is 2n+1, a heap block is an even, 8-aligned pointer to
   its first field with the header word just before it. That is what
   lets a type variable erase to a word honestly now that heap values
   exist, and what lets one runtime compare walk any value. *)
type ty =
  | TInt
  | TBool
  | TUnit
  | TChar
  | TOpaque
  | TString
  | TBytes
  | TFloat
  | TArrow
  | THeap of string
  | TOther of string

let ty_name = function
  | TInt -> "int"
  | TBool -> "bool"
  | TUnit -> "unit"
  | TChar -> "char"
  | TOpaque -> "a type variable"
  | TString -> "string"
  | TBytes -> "bytes"
  | TFloat -> "float"
  | TArrow -> "a function"
  | THeap s | TOther s -> s

let rec classify env t =
  let t = Ctype.expand_head env t in
  match Types.get_desc t with
  | Types.Tvar _ -> TOpaque
  | Types.Tarrow _ -> TArrow
  | Types.Ttuple _ -> THeap "tuple"
  | Types.Tconstr (p, _, _) ->
      if Path.same p Predef.path_int then TInt
      else if Path.same p Predef.path_bool then TBool
      else if Path.same p Predef.path_unit then TUnit
      else if Path.same p Predef.path_char then TChar
      else if Path.same p Predef.path_string then TString
      else if Path.same p Predef.path_float then TFloat
      else if Path.same p Predef.path_list then THeap "list"
      else if Path.same p Predef.path_option then THeap "option"
      else if Path.same p Predef.path_array then THeap "array"
      else if Path.same p Predef.path_bytes then TBytes
      else if Path.same p Predef.path_int32 then THeap "int32"
      else if Path.same p Predef.path_int64 then THeap "int64"
      else if Path.same p Predef.path_nativeint then THeap "nativeint"
      else if Path.same p Predef.path_lazy_t then THeap "lazy"
      else if Path.same p Predef.path_exn then THeap "exn"
      else THeap (Path.name p)
  | Types.Tobject _ -> TOther "object"
  | Types.Tvariant _ -> THeap "polymorphic variant"
  | Types.Tpackage _ -> THeap "first-class module"
  | Types.Tpoly (t, _) -> classify env t
      (* An explicitly annotated variant binding arrives wrapped
         in Tpoly, probed; the wrapper says nothing about the word. *)
  | Types.Tunivar _ -> TOpaque
  | _ -> TOther (Format.asprintf "%a" Printtyp.type_expr t)

(* An immediate whose OCaml ordering is its tagged word ordering.
   Opaque and heap types go through the runtime compare instead. *)
let is_word = function
  | TInt | TBool | TUnit | TChar -> true
  | _ -> false

(* Refuse a type outside the supported value set, with a diagnostic
   that names the actual reason. [what] says where the value sits.
   Heap values pass now; strings, floats, functions and arrays still
   wait for their sections. Strings and bytes are heap blocks
   with tag 252 since the dynamic-string section. *)
let require_value loc what env t =
  let c = classify env t in
  match c with
  | TInt | TBool | TUnit | TChar | TOpaque | THeap _ | TString | TBytes
  | TArrow | TFloat -> c
  | TOther _ -> unsupported loc "%s in %s" (ty_name c) what

(* ---------- emitter state ---------- *)

type func = { buf : Buffer.t; mutable tmp : int; mutable lab : int;
              bounce : string; mutable max_args : int;
              mutable handler : string option; mutable lines : int;
              mutable fresh_root : bool;
              shadow_slots : (string, int) Hashtbl.t;
              mutable shadow_n : int;
              mutable shadow_on : bool;
              mutable scalar_loads : string list;
              (* What the emitter knows about the shape of the function
                 so far, which is what lets it not write control flow
                 that says nothing. A census of ococ's chunks put
                 361,000 of 5.03M lines in blocks nothing can reach
                 and another half million in per-check exception
                 trampolines, and every one of those lines is paid
                 for again by DCE's cold summary parse, the
                 splitter's hash, the backend's parser and verifier
                 (a label is a basic block there, not just text),
                 and the assembler. [tail] is the last thing written,
                 [pending_jmp] is a jump held back until the next
                 label says whether it goes anywhere, [refs] is
                 every label a branch has named, [exn_ret] says some
                 check wants the shared exception exit, and
                 [recur_at]/[recur_used] do the same for the
                 self-tail-call label, which most functions never
                 jump to. *)
              mutable tail : [ `Term | `Label | `Code ];
              mutable pending_jmp : string option;
              refs : (string, unit) Hashtbl.t;
              mutable exn_ret : bool;
              mutable recur_at : int option;
              mutable recur_used : bool;
              (* Whether this body can return with the bounce flag
                 set. Only [emit_bounce] writes that flag in
                 generated code, so the emitter learns the fact
                 exactly where it becomes true, and the group that
                 drained the body uses it to take the flag test back
                 out of call sites that never needed one. *)
              mutable bounced : bool;
              (* Entry invariants, recorded while the body generates
                 and written once in the prologue. The GC state
                 pointer belongs to the process and the shared buffer
                 names it in a word nothing rewrites; the shadow top
                 a direct call restores is the end of this function's
                 own frame on every path that can reach the call,
                 because the trampoline, the bounce loop and every
                 runtime helper that pushes a frame put the top back
                 before they return, and a thread switch saves and
                 restores it whole; and a constant is a constant. A
                 census of ococ's 5.50M lines found the state load
                 249,631 times, a shadow-top load at all 67,880
                 direct calls, and 170,501 constant definitions of
                 which only 84,795 were the first of their value in
                 their function -- unit alone 71,777 times. The
                 prologue is the one place that dominates every use,
                 which is what lazy emission at the first use could
                 never promise: the first use often sits in a branch
                 its siblings do not pass. [emit] refuses a later
                 definition of any of these registers, so the
                 sharing does not rest on every caller behaving.
                 [calls_generated] is the same habit applied to a
                 fact rather than a value: the tick used to ask the
                 finished text four questions character by character,
                 and a leaf answered no only after four whole scans. *)
              mutable uses_gc_state : bool;
              mutable uses_shadow_top : bool;
              const_regs : (int64, string) Hashtbl.t;
              mutable consts_rev : (string * int64) list;
              mutable calls_generated : bool }

let new_func bounce =
  { buf = Buffer.create 8192; tmp = 0; lab = 0; bounce; max_args = 0;
    handler = None; lines = 0; fresh_root = true;
    shadow_slots = Hashtbl.create 32; shadow_n = 0;
    shadow_on = true;
    scalar_loads =
      List.map (fun off -> "load " ^ bounce ^ off)
        [ "+24 as i64"; "+40 as i64"; "+16568 as i64"; "+16576 as i64" ];
    tail = `Label; pending_jmp = None; refs = Hashtbl.create 32;
    exn_ret = false; recur_at = None; recur_used = false; bounced = false;
    uses_gc_state = false; uses_shadow_top = false;
    const_regs = Hashtbl.create 8; consts_rev = [];
    calls_generated = false }

let label_referenced f l = Hashtbl.mem f.refs l

let fresh f =
  f.tmp <- f.tmp + 1;
  "t" ^ string_of_int f.tmp

let fresh_label f base =
  f.lab <- f.lab + 1;
  "L_" ^ base ^ "_" ^ string_of_int f.lab

(* Shadow-stack mirroring lives here, in the one exit every emitted
   instruction passes through, because the alternative -- teaching
   three hundred emission sites which of their registers are roots
   -- is a list that goes stale the first time someone adds a site.
   A heap value can only arrive in a register three ways: a load, a
   call result, or the add-x-0 copy this compiler uses instead of a
   move. Everything else is arithmetic on words that have already
   lost their pointerhood. The rule is a blacklist on purpose: an
   instruction shape this function does not recognize gets mirrored,
   so a future emission site errs toward retaining an object, never
   toward losing one.

   The exceptions are few and named. A code pointer must never look
   like a root -- [emit_closure] names its one vtable load in
   [scalar_loads] before it writes it, because the address-of line
   is already scalar here and the load is the line that would
   otherwise mirror a code address into the frame -- the float
   math externs answer in f64 registers the
   backend will not store as i64, the bounce flag and identifier
   counter are plain integers read on every call, and the shadow
   stack's own bookkeeping is not heap. Scalar calls that do get
   mirrored (a string length, a comparison) cost one store and are
   rejected by the marker's range and bitmap checks; that is the
   contract, positions precise and contents conservative, and it is
   also what makes a float bit pattern in a slot harmless.

   Slots are per register name and the frame size is known by the
   time the function prints, the same trick max_args already uses.
   A register later reassigned with a scalar leaves a stale slot
   behind, which retains at most one object until the frame dies;
   clearing on every scalar write would cost more than it saves and
   would need the same blacklist to be exact, which it is not. *)
(* A match rather than a list scan, and the shadow slots a table
   rather than an association list whose length was also the next
   slot number: [mirror] runs on every instruction the compiler
   emits, and a function with a thousand registers made every new
   slot walk the thousand before it. The numbering is unchanged --
   first mirror, next number -- so this part moves no text. *)

let starts_at s i p =
  let n = String.length p in
  i + n <= String.length s
  && (let rec go k = k = n || (s.[i + k] = p.[k] && go (k + 1)) in go 0)

let mirror f line =
  if f.shadow_on then
    match String.index_opt line '=' with
    | Some i when i > 1 && line.[i - 1] = ' ' && i + 2 < String.length line ->
        (* Offsets into the line, not substrings of it: this runs on
           every instruction, and copying the right-hand side out to
           ask what it starts with was several allocations a line
           for an answer the line already holds. The dispatch is on
           the first letter for the same reason. *)
        let r0 = i + 2 in
        let n = String.length line in
        let starts p = starts_at line r0 p in
        let wanted =
          if (i - 1 = 8 && starts_at line 0 "v_shadow")
             || (i - 1 = 8 && starts_at line 0 "v_argbuf")
          then false
          else
            match line.[r0] with
            | 'l' when starts "load " ->
                (* Only word loads can carry a pointer, and the bounce
                   flag and counter never do. *)
                n - r0 > 7 && starts_at line (n - 7) " as i64"
                && not
                     (List.exists
                        (fun p ->
                          String.length p = n - r0 && starts_at line r0 p)
                        f.scalar_loads)
            | 'c' when starts "call @" ->
                not (starts "call @sa_math_"
                     || starts "call @ocaml_gc_shadow"
                     || starts "call @ocaml_gc_stat_word")
            | 'a' when starts "add " ->
                (* The copy, and only the copy: add x, 0. *)
                n - r0 > 3 && starts_at line (n - 3) ", 0"
            | _ ->
                (* The operator is named by its extent, not copied
                   out: this branch is every arithmetic line in the
                   program, and a substring plus a match over
                   thirty-odd spellings was an allocation a line for
                   a word the line already holds. The table is the
                   same table, asked by first letter and length. *)
                let wlen =
                  match String.index_from_opt line r0 ' ' with
                  | Some j -> j - r0
                  | None -> n - r0
                in
                let op p = String.length p = wlen && starts p in
                let scalar =
                  match line.[r0] with
                  | 's' -> op "sub" || op "sdiv" || op "srem" || op "shl"
                           || op "slt" || op "sle" || op "sgt" || op "sge"
                           || op "sitofp" || op "stack_alloc"
                  | 'm' -> op "mul"
                  | 'u' -> op "udiv" || op "urem" || op "ult" || op "ule"
                           || op "ugt" || op "uge"
                  | 'a' -> op "and" || op "ashr" || op "arena_alloc"
                           || op "alloc"
                  | 'o' -> op "or"
                  | 'x' -> op "xor"
                  | 'l' -> op "lshr"
                  | 'e' -> op "eq"
                  | 'n' -> op "ne" || op "not"
                  | 'f' -> op "fadd" || op "fsub" || op "fmul" || op "fdiv"
                           || op "fneg" || op "fptosi"
                  | _ -> false
                in
                if scalar then false
                else
                  (* A bare constant is scalar; anything else is a shape
                     this function has not met, and it mirrors. *)
                  let c = line.[r0] in
                  not ((c >= '0' && c <= '9') || c = '-' || c = '&')
        in
        if wanted then begin
          let reg = String.sub line 0 (i - 1) in
          let slot =
            match Hashtbl.find_opt f.shadow_slots reg with
            | Some n -> n
            | None ->
                let n = f.shadow_n in
                f.shadow_n <- n + 1;
                Hashtbl.add f.shadow_slots reg n;
                n
          in
          f.lines <- f.lines + 1;
          Buffer.add_string f.buf "    store v_shadow+";
          Buffer.add_string f.buf (string_of_int (8 * slot));
          Buffer.add_string f.buf ", ";
          Buffer.add_string f.buf reg;
          Buffer.add_string f.buf " as i64\n"
        end
    | _ -> ()

(* The emitter holds a jump back by one label. SA lets a block fall
   into the label after it (docs/SA-NOTES.md, and the backend's own
   fallthrough rule), so [jmp L] written immediately before [L:] is
   an instruction that does nothing -- 19,000 of them in ococ, from
   the second arm of every if, match and pick. Holding the jump is
   what makes dropping it a local decision: the next label either
   is the target, and the jump never existed, or it is not, and the
   jump lands exactly where it would have.

   The same state answers the dead label. A raise used to write one
   unconditionally, because SA wants a label after every terminator
   and generation continues; in 34,073 of 34,641 cases the next
   thing generated was a label of its own, which satisfies the rule
   without help. Now a label is invented only when an instruction
   actually follows a terminator, which is the case that needs it,
   and a site that forgets its label gets a dead block rather than
   invalid SA.

   Branch targets go in [refs] on the way through, including a jump
   that later turns out to be a fallthrough. That is deliberate
   slack in the safe direction: [refs] answers "did anything name
   this label", and a dropped jump naming it only keeps a block
   that could have gone. *)
let write_instr f s =
  f.lines <- f.lines + 1;
  Buffer.add_string f.buf "    ";
  Buffer.add_string f.buf s;
  Buffer.add_char f.buf '\n'

let flush_jmp f =
  match f.pending_jmp with
  | None -> ()
  | Some t -> f.pending_jmp <- None; write_instr f ("jmp " ^ t)

let label f l =
  (match f.pending_jmp with
   | Some t when t = l -> f.pending_jmp <- None
   | _ -> flush_jmp f);
  f.lines <- f.lines + 1;
  Buffer.add_string f.buf l;
  Buffer.add_string f.buf ":\n";
  f.tail <- `Label

let emit f fmt =
  Printf.ksprintf
    (fun s ->
      (* An entry invariant may not be redefined. The prologue writes
         these registers outside [emit], so a definition arriving
         here is a caller treating a shared constant or the state
         pointer as a scratch register of its own, and refusing
         loudly is what makes the sharing a property rather than a
         hope. The check is a prefix test on lines that start with
         the one letter these names share. *)
      (if String.length s > 2 && s.[0] = 'v' && s.[1] = '_' then begin
         let redefined =
           starts_at s 0 "v_gcstate =" || starts_at s 0 "v_shadow_top ="
           || (starts_at s 0 "v_k"
               && (let rec digits i =
                     i < String.length s
                     && ((s.[i] >= '0' && s.[i] <= '9' && digits (i + 1))
                         || (i > 3 && starts_at s i " ="))
                   in
                   digits 3))
         in
         if redefined then
           failwith
             ("ocaml-sa: generated code redefines an entry invariant ("
              ^ s ^ "); the register is shared by the whole function, \
                 so the caller needs a fresh one of its own")
       end);
      (if not f.calls_generated then
         (* The four shapes the tick cares about, found where they are
            written. [String.index_from_opt] walks in C and the line
            is short, so this costs a fraction of asking the finished
            function the same question. *)
         (* Only a line naming a symbol can call generated code,
            and the at-sign is one C scan against the old walk over
            every 'c' in the line -- bounce registers alone gave
            that walk two false starts a load. *)
         let rec find i =
           match String.index_from_opt s i '@' with
           | None -> ()
           | Some i ->
               if i >= 5 && starts_at s (i - 5) "call "
                  && (starts_at s i "@ocaml_fn_"
                      || starts_at s i "@ocaml_apply("
                      || starts_at s i "@ocaml_lazy_force"
                      || starts_at s i "@ocaml_run_bounce")
               then f.calls_generated <- true
               else find (i + 1)
         in
         find 0);
      if starts_at s 0 "jmp " then begin
        let t = String.sub s 4 (String.length s - 4) in
        Hashtbl.replace f.refs t ();
        if t = "L_RECUR" && not f.recur_used then begin
          f.recur_used <- true;
          f.lines <- f.lines + 1 (* the label func_text will splice in *)
        end;
        if f.tail = `Term then begin
          flush_jmp f;
          label f (fresh_label f "DEAD")
        end;
        f.pending_jmp <- Some t;
        f.tail <- `Term
      end
      else begin
        if f.tail = `Term then begin
          flush_jmp f;
          label f (fresh_label f "DEAD")
        end;
        let term =
          if starts_at s 0 "br " then begin
            (* [br c -> A, B]: the two targets, for [refs]. *)
            (match String.index_opt s '>' with
             | Some i ->
                 let rest = String.sub s (i + 2) (String.length s - i - 2) in
                 (match String.index_opt rest ',' with
                  | Some j ->
                      Hashtbl.replace f.refs (String.sub rest 0 j) ();
                      Hashtbl.replace f.refs
                        (String.sub rest (j + 2) (String.length rest - j - 2))
                        ()
                  | None -> ())
             | None -> ());
            true
          end
          else starts_at s 0 "return"
        in
        write_instr f s;
        f.tail <- (if term then `Term else `Code);
        mirror f s
      end)
    fmt

(* The self-tail-call label, remembered rather than written. Every
   closure body used to carry [L_RECUR:] and 23,137 of 24,403 in
   ococ were never jumped to, which costs a basic block in the
   backend's verifier as well as a line everywhere else. The
   position is where the label would have gone; [func_text] splices
   it back in for the functions that do loop, so those come out
   exactly as they did. *)
let recur_label f =
  flush_jmp f;
  f.recur_at <- Some (Buffer.length f.buf)

let func_text f =
  flush_jmp f;
  let s = Buffer.contents f.buf in
  match (f.recur_at, f.recur_used) with
  | Some i, true ->
      String.sub s 0 i ^ "L_RECUR:\n"
      ^ String.sub s i (String.length s - i)
  | _ -> s

(* The entry invariants the body asked for, in the order the printer
   writes them after the argument buffer and the shadow frame. Only
   what the body uses lands here, so a leaf that allocates nothing
   and calls nothing known carries no state load at all, exactly as
   it carried none when every use wrote its own. The shadow top is
   arithmetic on the frame rather than a load of the current top:
   the frame's size is known by the time the function prints, the
   same trick [max_args] and the shadow slots already use, and the
   end of the frame is where every callee's discipline leaves the
   top in any case. A function that wants the top has a frame,
   because the direct call that asks for it mirrors its result; if
   that ever stops being true the printer says so instead of naming
   a [v_shadow] nobody pushed. *)
let entry_invariants f =
  let b = Buffer.create 128 in
  if f.uses_gc_state then
    Printf.bprintf b "    v_gcstate = load %s+16576 as i64\n" f.bounce;
  if f.uses_shadow_top then begin
    if f.shadow_n = 0 then
      failwith
        "ocaml-sa: a function restores the shadow top without a \
         shadow frame of its own, so the end of its frame is not a \
         place the prologue can name";
    Printf.bprintf b "    v_shadow_top = add v_shadow, %d\n" (8 * f.shadow_n)
  end;
  List.iter
    (fun (r, n) -> Printf.bprintf b "    %s = %Ld\n" r n)
    (List.rev f.consts_rev);
  Buffer.contents b

(* One exception exit per function. [check_exn] used to build a
   two-line trampoline at every check -- a label and [return 1], or
   a label and a jump to the handler the branch could have named
   directly -- and ococ has 256,787 checks, because allocation
   checks the flag too. That was 513,574 lines and, worse, 256,787
   basic blocks of the program's 862,329 labels for the backend to
   verify and join. A handler is named by the branch itself now,
   and the no-handler case branches to a single [L_EXNRET:] that
   the function writes once at the end, where it also does the job
   the unconditional [L_END:] plus dummy return used to do.

   Two things had to stay true. DCE's pure-outline-helper rule wants
   every jump in a part or array_fill helper to go forward, and an
   exit at the end of the function is as forward as it gets. And an
   initialization chunk's carry block is recognised by DCE from the
   chunk's final [return], so a chunk writes its exit before that
   return, behind a jump over it, rather than after it: appending
   [return 1] there would have hidden the carry and kept every
   carry field in the program alive. *)
let emit_exn_ret f =
  if f.exn_ret then begin
    f.exn_ret <- false;
    label f "L_EXNRET";
    emit f "return 1"
  end

let finish_body f =
  if f.exn_ret then emit_exn_ret f
  else if f.tail <> `Term then emit f "return 1";
  flush_jmp f

let return_chunk f result =
  if f.exn_ret then begin
    let lret = fresh_label f "RET" in
    emit f "jmp %s" lret;
    emit_exn_ret f;
    label f lret
  end;
  emit f "return %s" result

(* String consts, deduplicated by content. This was a list scan plus
   an append, which is quadratic in the number of distinct literals,
   and a data module makes that number real: the target program
   embeds a snapshot as some eight thousand string literals in one
   unit, on top of whatever a few hundred thousand lines of ordinary
   code spell. The table and the reversed list keep the numbering
   and the print order exactly what they were. *)
(* ---------- unit-scoped naming ---------- *)

(* Every counter that used to be process-global lives in a unit
   context now, and every name a unit mints carries the unit's key.
   That is the whole naming wall the compile-perf section recorded:
   with shared counters, an edit to one unit renumbered every unit
   after it, so no per-unit cache could be honest and no two units
   could generate in separate processes without colliding. A unit's
   text now depends on the unit and on the tables it consulted, and
   on nothing else -- not on how many functions its neighbours have,
   not on the order units happened to run in.

   Function names keep the display first (ocaml_fn_part__Json_3),
   because DCE's pure-outline-helper rule matches the ocaml_fn_part_
   and ocaml_fn_array_fill_ prefixes literally, and that rule should
   not have to learn about units. Registers need no key: v_shadow
   already repeats in every function, so registers were always
   function-local, and the per-unit counter only has to keep them
   unique inside one function. Slots are the one family that cannot
   be finished inside a unit, because a slot is a word in a buffer
   the whole program shares; alloc_slot below mints a symbolic
   reference and the link step assigns the number. *)
type unit_ctx = {
  uc_key : string;
  mutable uc_var : int;
  mutable uc_code : int;
  mutable uc_const : int;
  mutable uc_slots : int;
  mutable uc_init : int;
  mutable uc_consts_rev : (string * string) list;
  uc_const_names : (string, string) Hashtbl.t;
  mutable uc_code_names_rev : string list;
  (* What this unit's generation actually read from the rest of the
     program: unit tables by name with the digest of the table it
     saw (None when the table was not there), and vendored-membership
     questions with their answers. A cache entry carries both, and a
     hit has to reproduce them exactly, which is what makes the
     invalidation precise rather than "something upstream moved". *)
  mutable uc_consulted : (string * string option) list;
  mutable uc_vqueries : (string * bool) list;
}

let make_ctx uc_key =
  { uc_key; uc_var = 0; uc_code = 0; uc_const = 0; uc_slots = 0;
    uc_init = 0; uc_consts_rev = []; uc_const_names = Hashtbl.create 256;
    uc_code_names_rev = []; uc_consulted = []; uc_vqueries = [] }

let main_ctx = make_ctx "main"
let current_ctx = ref main_ctx

let with_ctx ctx f =
  let old = !current_ctx in
  current_ctx := ctx;
  match f () with
  | r -> current_ctx := old; r
  | exception e -> current_ctx := old; raise e

let add_const s =
  let ctx = !current_ctx in
  match Hashtbl.find_opt ctx.uc_const_names s with
  | Some n -> n
  | None ->
      let n = Printf.sprintf "OCAML_STR_%s_%d" ctx.uc_key ctx.uc_const in
      ctx.uc_const <- ctx.uc_const + 1;
      Hashtbl.add ctx.uc_const_names s n;
      ctx.uc_consts_rev <- (n, s) :: ctx.uc_consts_rev;
      n

let escape_sa s =
  (* Runs of ordinary characters copy at once: embedded snapshots
     are megabytes of base64, and a character at a time through a
     closure showed up in the finish stage. *)
  let n = String.length s in
  let plain c = c >= ' ' && c < '\x7f' && c <> '"' && c <> '\\' in
  let rec all_plain i = i = n || (plain s.[i] && all_plain (i + 1)) in
  if all_plain 0 then s
  else begin
    let b = Buffer.create (n + 16) in
    let i = ref 0 in
    while !i < n do
      if plain s.[!i] then begin
        let j = ref (!i + 1) in
        while !j < n && plain s.[!j] do incr j done;
        Buffer.add_substring b s !i (!j - !i);
        i := !j
      end
      else begin
        (match s.[!i] with
         | '\n' -> Buffer.add_string b "\\n"
         | '\t' -> Buffer.add_string b "\\t"
         | '\r' -> Buffer.add_string b "\\r"
         | '"' -> Buffer.add_string b "\\\""
         | '\\' -> Buffer.add_string b "\\\\"
         | c -> Printf.bprintf b "\\x%02x" (Char.code c));
        incr i
      end
    done;
    Buffer.contents b
  end

let sanitize s =
  String.map
    (fun c ->
      if (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
         || (c >= '0' && c <= '9') || c = '_'
      then c else '_')
    s

let rename name =
  let ctx = !current_ctx in
  ctx.uc_var <- ctx.uc_var + 1;
  "v_" ^ sanitize name ^ "_" ^ string_of_int ctx.uc_var

(* ---------- environment ---------- *)

type binding = Reg of string
type env = (Ident.t * binding) list

let lookup env id =
  List.find_map (fun (i, b) -> if Ident.same i id then Some b else None) env

let stdlib_name = function
  | Path.Pdot (Path.Pident id, s) when Ident.name id = "Stdlib" -> Some s
  | _ -> None

(* Stdlib.String.length and friends. Only the runtime primitives the
   language itself needs live here; systematic String/Bytes module
   coverage belongs to the standard-library stage. *)
let rec qualified = function
  | Path.Pident id -> Some [ Ident.name id ]
  | Path.Pdot (p, s) -> Option.map (fun l -> l @ [ s ]) (qualified p)
  | Path.Papply _ -> None

let stdlib_module p =
  match qualified p with
  | Some [ "Stdlib"; m; s ] -> Some (m, s)
  (* open StdLabels makes String mean StringLabels, and the path
     keeps both names. *)
  | Some [ "Stdlib"; "StdLabels"; m; s ] -> Some (m ^ "Labels", s)
  | _ -> None

(* The standard library is mapped, not reimplemented, and the first
   mapping is the official source itself. A pure-value module whose
   4.14.1 .ml only needs primitives we already have is vendored
   unmodified under stdlib/ (provenance in stdlib/README.md) and
   compiled by this compiler as an ordinary unit, but only when a
   program actually references it: the driver scans the Typedtrees
   for Stdlib.<Module> paths, closes over the dependencies below,
   and prepends those units in dependency order. User code still
   type-checks against the stock .cmi files, so signatures and
   diagnostics are the official ones; the vendored unit is
   type-checked on its own and its values resolve by name at the
   use site. A user unit with the same name shadows the vendored
   one and the scan then leaves it out. *)
let vendored_modules =
  [ ("CamlinternalAtomic", []); ("Seq", [ "CamlinternalAtomic" ]);
    ("List", [ "Seq" ]); ("Option", [ "Seq" ]);
    ("Result", [ "Seq" ]); ("Queue", [ "Seq" ]);
    ("Stack", [ "List"; "Seq" ]); ("Bool", []); ("Int", []);
    ("Char", []); ("Uchar", [ "Char" ]);
    ("Bytes", [ "Seq"; "Int"; "Char"; "Uchar" ]);
    ("String", [ "Bytes"; "Seq"; "Char"; "Uchar" ]);
    ("Array", [ "Seq" ]);
    ("Buffer", [ "Bytes"; "String"; "Seq"; "Uchar" ]);
    ("Map", [ "Seq" ]);
    (* Set.of_list calls List.length and List.sort_uniq. The
       dependency was missing until the DCE cases used Set without
       naming List themselves, which no corpus program had done. *)
    ("Set", [ "Seq"; "List" ]);
    (* Random's seeding runs Digest.string over the seed, which is a
       primitive table row rather than a vendored unit, so the only
       unit dependencies are Array, Int and Char. *)
    ("Random", [ "Array"; "Int"; "Char"; "String" ]);
    (* Hashtbl's one external is caml_hash, and the runtime now has
       it exact, so the official bucket array gives stock iteration
       order for free. Sys.getenv and Obj.size are table rows. *)
    ("Hashtbl", [ "Array"; "Seq"; "String"; "Random" ]);
    (* In_channel and Out_channel are thin official wrappers over
       the channel primitives, so they vendor cleanly once channels
       are real. Filename needs caml_sys_open and caml_sys_close,
       which are primitive rows over the runtime unit, and one
       Printf.sprintf for temp names. *)
    ("In_channel", [ "Bytes" ]); ("Out_channel", []);
    (* Printf and Format are the official sources whole. The format
       GADT needed nothing special -- a format literal arrives from
       the type checker as an ordinary constructor tree, and the
       uniform representation does not care that its type was
       indexed -- so the only new runtime work is the six C-shaped
       conversions in the primitive table. Format also extends its
       own stag type, which is what opened extensible variants up
       beyond exn. *)
    ("CamlinternalFormatBasics", []);
    ("CamlinternalFormat",
     [ "CamlinternalFormatBasics"; "Buffer"; "Bytes"; "String"; "Char";
       "Int" ]);
    ("Printf", [ "CamlinternalFormat"; "Buffer" ]);
    ("Format",
     [ "CamlinternalFormat"; "Buffer"; "Bytes"; "String"; "Int"; "List";
       "Queue"; "Stack" ]);
    ("Arg", [ "Printf"; "Buffer"; "String"; "List"; "Array"; "Int" ]);
    (* Scanf is the official source whole too, Scanning submodule
       and all: the scanning buffer is an ordinary record over a
       [unit -> char] closure, the format tree arrives from the type
       checker exactly as Printf's does (the Scanf-only constructors
       -- Scan_char_set, Scan_get_counter, Scan_next_char, Reader --
       needed nothing from the frontend), and the reader
       heterogeneous list is the same GADT shape make_printf already
       compiled. The only runtime work underneath is the three sized
       integer parsers scanf.ml declares as externals, because
       Int32.of_string and friends were not reachable from Scanf in
       stock either. Channels, [input], [float_of_string] and
       [int_of_string] were already real, so lookahead, End_of_file
       and the close-at-end file buffers all come from the official
       source rather than from a description of it. *)
    ("Scanf",
     [ "CamlinternalFormat"; "Printf"; "Buffer"; "Bytes"; "String"; "Int";
       "List" ]);
    ("Filename", [ "String"; "Buffer"; "List"; "Random"; "Printf" ]);
    (* Marshal, Weak, Ephemeron and Obj are the official sources
       whole, over primitives that now exist for real: the marshal
       wire format lives in the OCaml runtime unit, and the
       ephemeron block operations sit under the collector's
       fixpoint. Weak.Make and the Ephemeron hash tables therefore
       come with stock bucket layout and stock cleaning behaviour,
       not a reimplementation of either. Obj could not be vendored
       before this section, because half of it is Obj.Ephemeron. *)
    ("Obj", []);
    ("Marshal", [ "Bytes" ]);
    ("Weak", [ "Obj"; "Hashtbl"; "Array"; "Int" ]);
    ("Ephemeron", [ "Obj"; "Hashtbl"; "Array"; "Int"; "List"; "Random"; "Seq" ]);
    (* Unix rides the same machinery without being vendored source:
       stdlib/unix.ml is ours, because the official unit declares two
       hundred caml_unix_* externals and would refuse at its own
       declarations. User code still type-checks against the stock
       unix.cmi, and the unit is a plain top-level module, so
       Unix.stat, open Unix, aliases and first-class modules all go
       through the ordinary unit table with no special case at all.
       It is included only when a program mentions it, which matters
       more here than anywhere else: the unit is large, and a program
       that prints a line should not carry a time zone parser. *)
    ("Unix",
     [ "List"; "String"; "Array"; "Bytes"; "Buffer"; "Char"; "Option";
       "Printexc"; "Printf" ]);
    (* Atomic is [include CamlinternalAtomic] in stock, which in
       4.14.1 is a sequential cell with a comment about signals, so
       vendoring it gives exactly the stock single-domain behaviour
       rather than an approximation of something stronger. *)
    ("Atomic", [ "CamlinternalAtomic" ]);
    (* Printexc is the official source whole. That matters more here
       than it looks: to_string, the printer registry, exn_slot_id
       and exn_slot_name, print, catch and the uncaught-exception
       handler are all ordinary OCaml over Obj, and our exception
       identifiers already have the real tag-248 shape, so none of
       it needed reimplementing. The backtrace externals underneath
       are the honest gap. This compiler records no call stack at a
       raise, so the primitive rows answer the way stock answers a
       program that never turned recording on -- an empty raw
       backtrace, backtrace_slots None, get_backtrace "" -- and
       backtrace_status stays false even after record_backtrace
       true, because claiming to record what we do not record would
       be the one lie in the section. docs/NOTTY-PRINTEXC-RESULT.md
       has the probes and the shape of a real implementation, which
       needs call-site instrumentation here, not a backend exit. *)
    ("Printexc", [ "Printf"; "Buffer"; "Array"; "Obj"; "Atomic" ]);
    (* Fun waited for exactly this: its official source registers a
       Printexc printer for Finally_raised and re-raises with
       backtraces, so vendoring it now gives the registered printer,
       protect's exact paths and the exception's real identity in
       one move. The table rows for const, flip, negate, id and
       protect stay below for shapes that reach them without the
       unit, but a program that mentions Fun gets the unit, which is
       also what stock linking does -- Fun pulls Printexc in there
       too, so an uncaught exception in such a program prints
       through Printexc on both sides. *)
    ("Fun", [ "Printexc" ]);
    (* The first vendored libraries beyond the standard library:
       notty 0.2.3 and the uutf 1.0.4 it depends on, unmodified
       under libraries/ with their .mli files and licences, because
       ococ's TUI is built on them and ococ's own tree carries no
       copy. They ride the same closure as the standard library
       units, dependencies included, so a program that mentions
       Notty_unix gets Unix, the image algebra, the Unicode tables
       and uutf in dependency order, and a program that mentions
       none of them carries none of them. What differs is where the
       signatures come from. There is no stock .cmi for a third-party
       library, so compile.sh builds the .cmi files from the
       vendored .mli files with stock ocamlc, the same way it already
       builds a project's, and the driver adds that directory to the
       load path when it exists. User code therefore type-checks
       against notty's real interface, abstract types and all, and
       the vendored .ml is checked against its own .cmi. *)
    ("Uutf",
     [ "Array"; "Buffer"; "Bytes"; "Char"; "Format"; "Printf"; "String";
       "Uchar" ]);
    ("Notty_uucp_data", []);
    ("Notty_uucp",
     [ "Notty_uucp_data"; "Array"; "Char"; "String"; "Uchar" ]);
    ("Notty_grapheme_cluster", [ "Notty_uucp"; "Array"; "Uchar" ]);
    ("Notty",
     [ "Uutf"; "Notty_uucp"; "Notty_grapheme_cluster"; "Array"; "Buffer";
       "Bytes"; "Char"; "Ephemeron"; "Format"; "Hashtbl"; "List"; "String";
       "Uchar" ]);
    ("Notty_unix",
     [ "Notty"; "Unix"; "Buffer"; "Bytes"; "Hashtbl" ]);
    (* Threads, in Unix's shape and for the same reason: the files
       are ours, user code type-checks against the stock threads
       .cmi files, and a program that never mentions a thread does
       not carry the units. The records and queues live in the
       runtime unit, because the channels need the same locks and
       compile first, so four of these five files are faces. Thread
       depends on Unix for select and wait_pid, whose blocking
       sections are already underneath. Atomic rides along because
       CamlinternalAtomic was already in the tree and the runtime
       lock is what makes it atomic. *)
    ("Mutex", []); ("Condition", []); ("Event", []); ("Semaphore", []);
    ("Thread", [ "Unix" ]) ]

(* Which vendored units live under libraries/ rather than stdlib/,
   and in which subdirectory. The driver type-checks these with the
   library .cmi directory on the path, because their interfaces are
   real .mli files and their siblings are not in the standard
   library. *)
let library_units =
  [ ("Uutf", "uutf"); ("Notty_uucp_data", "notty");
    ("Notty_uucp", "notty"); ("Notty_grapheme_cluster", "notty");
    ("Notty", "notty"); ("Notty_unix", "notty") ]

(* Which vendored units this compilation actually included. A
   Stdlib.List path resolves into the vendored unit only when the
   unit is in this set, so a user's own List unit is never mistaken
   for the standard library one. *)
let vendored_included : string list ref = ref []

(* Backend exits the frontend is written against but cannot assume.
   The signal, sigmask, itimer, ioctl and pty-fd exits are specified
   in docs/SIGNALS-BEAR.md and the frontend is complete against that
   shape, but a backend without them turns an unknown extern into a
   stub that exits 99, which is loud and useless: a program that
   only ignores SIGPIPE, or only wants raw mode, worked before and
   must not start dying over an exit it never needed. So the new
   paths sit behind named capabilities, off until the exits land.
   Off, the old behaviour stays exactly as it was -- recorded
   dispositions, raw-mode termios, refusals by name -- and anything
   that needs a missing exit raises Failure saying which one. On
   (the --exits flag or OCAML_SA_EXITS=signals,ioctl,...), the
   frontend calls the exits and means it. When bear's batch lands,
   the defaults flip here and nowhere else. *)
let exit_capabilities =
  [ ("signals", 1); ("sigmask", 2); ("itimer", 4); ("ioctl", 8);
    ("pty_fd", 16); ("term_restore", 32) ]

let exits_enabled : string list ref =
  ref
    (match Sys.getenv_opt "OCAML_SA_EXITS" with
     | None ->
         (* Bear's cab27bb carries signals, the pty master, ioctl and
            the kernel mask (sa_sigprocmask/sa_sigpending), so those
            four are simply on. The itimer exits arrived under this
            pin (ba8dd15) but are not wired or verified yet, so that
            capability stays off and keeps refusing by name. *)
         (* term_restore (bear a9b027e: sa_term_restore_install,
            sa_term_restore_set_active) joined the pin at 5333edd,
            so it is on like the other four. *)
         [ "signals"; "sigmask"; "ioctl"; "pty_fd"; "term_restore" ]
     | Some v ->
         List.filter (fun x -> x <> "") (String.split_on_char ',' v))

let has_exit name = List.mem name !exits_enabled

let exits_mask () =
  List.fold_left
    (fun m (n, b) -> if has_exit n then m lor b else m)
    0 exit_capabilities

(* Vendored membership, asked through one door so the asking unit can
   remember the answer. The driver generates user units against the
   .cmi candidate set, which is a superset of the exact one, and the
   recorded answers are how it knows which units would have
   generated differently against the exact set -- usually none. *)
let vendored_mem m =
  let r = List.mem m !vendored_included in
  let ctx = !current_ctx in
  if not (List.mem_assoc m ctx.uc_vqueries) then
    ctx.uc_vqueries <- (m, r) :: ctx.uc_vqueries;
  r

let vendored_unit_name m =
  (* ListLabels is include List with labels in stock; the labels
     have already become positions by the time we see the path, so
     the same closures serve both names. *)
  let m =
    match m with
    | "ListLabels" -> "List"
    | "StringLabels" -> "String"
    | "BytesLabels" -> "Bytes"
    | "ArrayLabels" -> "Array"
    | _ -> m
  in
  if vendored_mem m then Some m else None

(* ---------- modules: flattened tables and runtime blocks ---------- *)

(* Ordinary modules keep the link model the module section built,
   because it was right for them. The whole program flattens, every
   module-level value and exception identifier gets one word in the
   shared buffer past the trampoline's argument area, and a
   cross-module reference is one load at the use site with no capture
   plumbing. Aliases share tables, include copies entries, and a
   signature constraint filters them.

   A functor breaks that model in one specific way: its body runs
   again at every application, with a different argument and fresh
   state, so neither the argument nor the result can be a fixed set
   of slots. Those paths, and only those paths, get a runtime block.
   The block is a plain tag-0 block whose fields are the signature's
   exported runtime items in signature order, values, exceptions and
   submodules alike, which is the shape stock OCaml uses too. A
   functor itself is an ordinary closure from argument block to
   result block, so it rides the existing apply, bounce and
   exception machinery without a second calling convention.

   What joins the two halves is the location type below. A compile
   time module table no longer says "slot 1234"; it says where a
   word lives, and a slot is just the case where the base is the
   shared buffer and the field chain is empty. A runtime block bound
   to an identifier (a functor parameter, a let module, a recursive
   module inside a functor) is captured by closures exactly like
   any other value, because free-variable analysis knows which
   module identifiers are runtime words. A runtime block at
   structure level lives in a global slot instead, so later units
   reach it the same way they reach everything else. *)
type module_mode = Flatten | Runtime

type base = BIdent of Ident.t | BSlot of string

(* The flag on a field chain marks recursive-module fields, whose
   words start as the null word and fill in during initialization.
   Loading one early must raise Undefined_recursive_module rather
   than hand a null pointer to the rest of the program. *)
type locn = LReg of string | LField of base * int list * bool

(* The runtime layout of a module type. Types and module types take
   no field, hidden items take no field, and an absent submodule
   (an alias the type checker already resolved) takes no field,
   all of which matches what a signature actually exports at
   runtime. A functor layout remembers both sides, because a
   constraint can hand us a functor whose own parameter or result
   fields differ from the ones the signature promises, and that
   difference needs a wrapper closure rather than a shrug. *)
type layout =
  | LSignature of (string * layout_item) list
  | LFunctor of layout option * layout

and layout_item = LIValue | LIExn | LIModule of layout

type functor_info = {
  fn_clos : locn;
  fn_param : layout option;
  fn_result : layout;
}

(* A value the compiler can name the code of: the SA function its
   closure points at and that function's parameter-group arity.
   The fact rides beside the value's location rather than in a
   table of its own, so shadowing, include and signature
   constraints cannot let it drift onto a different value that
   happens to share the name -- wherever a value entry moves, its
   code fact moves with it, and a later binding of the same name
   prepends a fresh entry that every lookup meets first. A runtime
   block's fields carry None: a functor result's functions depend
   on the application, and a recursive module's fields may not
   exist yet, so neither is a code name this compiler can swear
   to.

   The third field says whether the code can return with the bounce
   flag set, which is what decides whether a direct call site owes
   the flag test and the trampoline behind it. Registration answers
   true, because the body does not exist yet and a caller in the
   same group -- an init chunk, a recursive group's earlier member,
   a vendored neighbour -- may well be generated first. The group
   that drains the body then knows better: it patches the test out
   of its own text and writes the real answer into the table, so a
   later unit reads the fact from the entry beside the slot and
   never emits the test at all. An alias or an include copies the
   whole triple, so the bounce answer travels with the code name it
   describes, exactly as the arity does. *)
type known_code = string * int * bool

type module_runtime = {
  mr_values : (string * locn * known_code option) list;
  mr_exns : (string * locn) list;
  mr_modules : (string * module_runtime) list;
  mr_functor : functor_info option;
  mr_self : locn option;
  (* The block itself, when one exists. A flattened structure has
     none and materializes on demand; an application result has
     one, and aliases of it should share it rather than copy it. *)
  mr_alias : Path.t option;
  (* An alias to a standard library module this compiler handles by
     path rather than as a unit (Int32, Float, Sys and friends).
     There is no block and no table behind it, because the values
     were never anywhere: a use of the alias rewrites to the
     Stdlib path it stands for and lowers through the same table
     the unaliased name would have used. *)
}

let empty_module =
  { mr_values = []; mr_exns = []; mr_modules = []; mr_functor = None;
    mr_self = None; mr_alias = None }

let find_value name m =
  List.find_map
    (fun (n, l, c) -> if n = name then Some (l, c) else None)
    m.mr_values

let value_locn name m = Option.map fst (find_value name m)

(* Local identifiers whose closure code is known, filled where the
   binding is generated: a named syntactic function registers its
   own code, an alias of a known name inherits the fact, and the
   fresh identifiers an include or a non-trivial open mints inherit
   it from the source table. Identifiers carry unique stamps and
   the stamp counter never rewinds inside a process, so the table
   cannot confuse two scopes or two units; a worker only ever sees
   its own unit's identifiers anyway. *)
let known_fns : known_code Ident.Tbl.t = Ident.Tbl.create 1024

let note_known id kc = Ident.Tbl.replace known_fns id kc
let known_of_id id = Ident.Tbl.find_opt known_fns id

(* Word 2072 of the shared buffer holds the GC state pointer, so
   generated code and the trampoline read it in one load instead of
   calling ocaml_gc_state, which called the backend's linear-scan
   modstate table, on every allocation and every call. The word
   sits just past the transient area the thread switch copies
   (bytes 184..16576), because the state belongs to the process,
   and the marker skips it: it is an mmap, not a heap block. *)
let globals_base_word = 2073

(* A slot reference in generated text: control characters around
   key:index, which escaped string consts can never contain (the
   escaper spells them as hex) and no identifier can either. The
   link step replaces each one with the byte offset the unit's slot
   region landed at, so DCE and the backend only ever see numbers. *)
let slot_ref key idx = Printf.sprintf "\x01%s:%d\x02" key idx

let alloc_slot () =
  let ctx = !current_ctx in
  let idx = ctx.uc_slots in
  ctx.uc_slots <- idx + 1;
  slot_ref ctx.uc_key idx

let module_idents : (Ident.t * module_runtime) list ref = ref []
let unit_modules : (string * module_runtime) list ref = ref []

(* The one door to another unit's table. Digests are memoised by name
   because a large table marshals to real bytes and a unit may ask
   for the same neighbour hundreds of times; the memo is cleared
   whenever the driver installs a different set of tables. *)
let table_digests : (string, string option) Hashtbl.t = Hashtbl.create 64

let table_digest name =
  match Hashtbl.find_opt table_digests name with
  | Some d -> d
  | None ->
      let d =
        Option.map
          (fun t -> Digest.to_hex (Digest.string (Marshal.to_string t [])))
          (List.assoc_opt name !unit_modules)
      in
      Hashtbl.add table_digests name d;
      d

let unit_table name =
  let ctx = !current_ctx in
  if not (List.mem_assoc name ctx.uc_consulted) then
    ctx.uc_consulted <- (name, table_digest name) :: ctx.uc_consulted;
  List.assoc_opt name !unit_modules

let install_unit_modules tables =
  unit_modules := tables;
  Hashtbl.clear table_digests

(* Module identifiers that are runtime words in an environment.
   Free-variable analysis consults this set, so a closure mentioning
   X.foo captures the block X itself, while a flattened module,
   whose fields are slots, captures nothing. *)
let runtime_module_idents : Ident.t list ref = ref []

let register_runtime_module id =
  if not (List.exists (Ident.same id) !runtime_module_idents) then
    runtime_module_idents := id :: !runtime_module_idents

let is_runtime_module id =
  List.exists (Ident.same id) !runtime_module_idents

let rec resolve_module = function
  | Path.Pident id ->
      if Ident.persistent id then begin
        (* UnixLabels is Unix with labels in stock, and the labels
           have become positions by the time a path reaches here, the
           same argument that lets ListLabels share the List unit.
           The parameter orders agree between the two signatures;
           that still wants confirming against the stock .cmi, and
           the corpus has a labeled case waiting for the toolchain. *)
        let name = Ident.name id in
        let name = if name = "UnixLabels" then "Unix" else name in
        unit_table name
      end
      else
        List.find_map
          (fun (i, m) -> if Ident.same i id then Some m else None)
          !module_idents
  | Path.Pdot (p, s) -> (
      (* Stdlib.List is the vendored List unit when this compilation
         included it; that one case is what lets module aliases,
         include and first-class modules over standard library
         modules work through the ordinary table machinery. *)
      match qualified (Path.Pdot (p, s)) with
      | Some [ "Stdlib"; m ] -> (
          match vendored_unit_name m with
          | Some unit -> unit_table unit
          | None -> None)
      | _ ->
          Option.bind (resolve_module p) (fun m ->
              List.assoc_opt s m.mr_modules))
  | Path.Papply _ -> None

let locn_of get = function
  | Path.Pdot (p, s) ->
      Option.bind (resolve_module p) (fun m -> List.assoc_opt s (get m))
  | _ -> None

let entry_of_path = function
  | Path.Pdot (p, s) ->
      Option.bind (resolve_module p) (fun m -> find_value s m)
  | _ -> None

(* Aliases to standard library modules that are not vendored units.
   Int32, Float, Sys and their kin exist only as rows keyed by
   Stdlib.<Module>.<name>, so [let module I = Int32 in I.add] has
   nothing to bind a block to, and materializing one would mean
   building closures for the whole signature to use three of them,
   unsupported rows included. The alias therefore stays a compile
   time fact: the binding records which Stdlib path the identifier
   stands for, and every use site canonicalizes its path before
   dispatch, so I.add, I.zero and a pattern on an aliased exception
   land exactly where Int32.add would have. Identifiers carry
   unique stamps, so a table that outlives the scope cannot confuse
   two aliases that happen to share a name, and a closure drained
   long after its let module generated still finds its alias.
   A structure-level alias also leaves mr_alias in the unit table,
   which is what lets another unit write A.I.add. *)
let stdlib_alias_idents : (Ident.t * Path.t) list ref = ref []

let alias_target path =
  match path with
  | Path.Pident id ->
      List.find_map
        (fun (i, p) -> if Ident.same i id then Some p else None)
        !stdlib_alias_idents
  | _ -> Option.bind (resolve_module path) (fun m -> m.mr_alias)

let rec canon_path = function
  | Path.Pdot (p, s) -> (
      match alias_target p with
      | Some target -> Path.Pdot (target, s)
      | None -> Path.Pdot (canon_path p, s))
  | path -> path

(* Rewrite an identifier expression's path in place, for the
   application dispatch that reads the function position before gen
   ever sees it as a value. *)
let canon_ident e =
  match e.exp_desc with
  | Texp_ident (path, lid, vd) ->
      let path' = canon_path path in
      if path' = path then e
      else { e with exp_desc = Texp_ident (path', lid, vd) }
  | _ -> e

(* Whether a module expression is an alias this mechanism can carry:
   a plain identifier naming a Stdlib module with no unit in this
   compilation, an alias of an alias, or either under a signature
   constraint. The constraint needs no code here, because the type
   checker already refused uses of anything it hid. A vendored
   module resolves to its unit and keeps the ordinary table path,
   which is also what keeps first-class modules over it working;
   an aliased Int32 packed as a first-class module still refuses by
   name where the block would have to exist. *)
let rec stdlib_alias_of_module me =
  match me.mod_desc with
  | Tmod_constraint (inner, _, _, _) -> stdlib_alias_of_module inner
  | Tmod_ident (path, _) -> (
      match alias_target path with
      | Some _ as t -> t
      | None -> (
          match qualified path with
          | Some [ "Stdlib"; _ ] when resolve_module path = None ->
              Some path
          | _ -> None))
  | _ -> None

let load_slot f off =
  let r = fresh f in
  emit f "%s = load %s+%s as i64" r f.bounce off;
  r

let rec layout_of loc env mty =
  match Mtype.scrape env mty with
  | Types.Mty_signature sg ->
      LSignature
        (List.filter_map
           (fun item ->
             match item with
             | Types.Sig_value (id, _, Types.Exported) ->
                 Some (Ident.name id, LIValue)
             | Types.Sig_typext (id, _, _, Types.Exported) ->
                 Some (Ident.name id, LIExn)
             | Types.Sig_module (id, Types.Mp_present, md, _, Types.Exported) ->
                 Some (Ident.name id, LIModule (layout_of loc env md.Types.md_type))
             | Types.Sig_class (id, _, _, Types.Exported) ->
                 unsupported loc "class %s in a module signature" (Ident.name id)
             | _ -> None)
           sg)
  | Types.Mty_functor (param, result) ->
      let p =
        match param with
        | Types.Unit -> None
        | Types.Named (_, mty) -> Some (layout_of loc env mty)
      in
      LFunctor (p, layout_of loc env result)
  | Types.Mty_alias path -> (
      match Env.find_module path env with
      | md -> layout_of loc env md.Types.md_type
      | exception Not_found -> LSignature [])
  | Types.Mty_ident _ ->
      (* An abstract module type exports nothing a program can name,
         so its block is empty rather than an error. *)
      LSignature []

(* The compile-time table for a block that already exists somewhere.
   Submodules extend the field chain; nothing loads until a use
   site asks for a word, which is what lets a recursive module's
   closures see fields that fill in after the closures were built. *)
let rec table_of_layout base idx checked = function
  | LSignature items ->
      List.fold_left
        (fun (i, m) (name, item) ->
          let here = LField (base, idx @ [ i ], checked) in
          let m =
            match item with
            | LIValue -> { m with mr_values = (name, here, None) :: m.mr_values }
            | LIExn -> { m with mr_exns = (name, here) :: m.mr_exns }
            | LIModule lay ->
                { m with
                  mr_modules =
                    (name, table_of_layout base (idx @ [ i ]) checked lay)
                    :: m.mr_modules }
          in
          (i + 1, m))
        (0, empty_module) items
      |> snd |> fun m -> { m with mr_self = Some (LField (base, idx, checked)) }
  | LFunctor (p, r) ->
      { empty_module with
        mr_functor =
          Some { fn_clos = LField (base, idx, checked); fn_param = p;
                 fn_result = r } }

(* ---------- constant strings ---------- *)

let trunc63 f r =
  let a = fresh f in
  emit f "%s = shl %s, 1" a r;
  let b = fresh f in
  emit f "%s = ashr %s, 1" b a;
  b

(* One register per value per function, defined in the prologue. The
   temporary name and the line count are spent on every ask, the way
   the settled bounce test spends its own: the outlining budget keeps
   reading the size the function had before constants were shared, so
   no function changes shape because its units got cheaper, and the
   registers around a shared constant keep the numbers they had. *)
let const_reg f n =
  ignore (fresh f);
  f.lines <- f.lines + 1;
  match Hashtbl.find_opt f.const_regs n with
  | Some r -> r
  | None ->
      let r = Printf.sprintf "v_k%d" (Hashtbl.length f.const_regs + 1) in
      Hashtbl.add f.const_regs n r;
      f.consts_rev <- (r, n) :: f.consts_rev;
      r

(* The 4.14.1 uniform representation, from caml/mlvalues.h of the
   installed toolchain: Val_long(x) is 2x+1, Long_val is an arithmetic
   shift, Is_long tests bit 0, and a block pointer points at its first
   field with the header (wosize lsl 10, color, tag) at offset -8. *)
let val_long n = Int64.add (Int64.shift_left n 1) 1L

let imm_reg f n = const_reg f (val_long n)

let unit_reg f = imm_reg f 0L

let untag f r =
  let a = fresh f in
  emit f "%s = ashr %s, 1" a r;
  a

let tag_int f r =
  let a = fresh f in
  emit f "%s = shl %s, 1" a r;
  let b = fresh f in
  emit f "%s = add %s, 1" b a;
  b

(* A raw SA 0/1 test becomes an OCaml bool; a bool becomes a raw test
   for br. Bools are immediates, so untag is exactly that conversion. *)
let bool_reg f raw = tag_int f raw

(* The exception channel's two words in the shared buffer. The
   full layout is spelled out with the exception section below;
   these two live up here because allocation has to look at the
   flag. *)
let exn_flag_off = 24
let exn_val_off = 32

(* After any call that can raise. The branch names its destination
   directly -- the handler, or the function's one [L_EXNRET:] exit
   (see [emit_exn_ret]) -- where it used to name a trampoline built
   for this check alone. *)
let check_exn f =
  let flag = fresh f in
  emit f "%s = load %s+%d as i64" flag f.bounce exn_flag_off;
  let lok = fresh_label f "EXNOK" in
  let lraise =
    match f.handler with
    | Some l -> l
    | None -> f.exn_ret <- true; "L_EXNRET"
  in
  emit f "br %s -> %s, %s" flag lraise lok;
  label f lok

(* Every heap block in the program comes through this one runtime
   entry, which is the seam where a later GC replaces the arena
   without the frontend changing at all. *)
let gc_state_reg f =
  (* The state pointer, loaded once in the prologue. Name and line
     count spent per ask, for the reason [const_reg] spends its own. *)
  ignore (fresh f);
  f.lines <- f.lines + 1;
  f.uses_gc_state <- true;
  "v_gcstate"

(* The no-zero entry, and the only caller shape that may use it is
   [alloc_block] below (plus the float-array box, which is the same
   shape spelled by hand). The allocator used to zero every field
   it handed out, because a half-built block that meets a
   collection has to be a legal shape; the TUI profile charged
   that loop on every tuple, variant and closure in the program,
   and reading the emitter showed most of it was bought for
   nothing. [alloc_block] stores every field in the instructions
   immediately after the call returns, and nothing between the
   header landing and the last store can collect, switch threads
   or run a handler: the allocator polls signals and collects
   before it carves, not after, the field stores are plain stores,
   the mirror the emitter splices in is a plain store too, and the
   exception check that may follow only reads a flag. By the time
   anything can collect, every word the header claims holds the
   value the program chose, so the zeros were overwritten before
   anyone could meet them. The padding word past an even field
   count keeps whatever the free block held; the marker scans the
   header's word count, the sweep recomputes the block's extent
   from the same header, and nothing else reads past the fields.

   What keeps the zeros is everything filled in pieces, and those
   paths never come through here: [ocaml_alloc] still promises
   zeroed fields, so bytes and strings (padding included), the
   non-leaf array literal whose later elements can allocate and
   collect while the early fields sit empty, the cyclic
   placeholders, ephemerons and weak arrays, Array.make and every
   other runtime helper that fills a block across a call all keep
   the legal shape they had. The hand-written runtime sites that
   do skip the zeroing were read one by one for the same property
   -- the literal float and sized boxes, the apply loop's copies
   (copy_words neither allocates nor polls, and the copies cover
   every field before the next call), and the lazy closure -- and
   each says so where it stands. *)
let alloc_raw f n tag =
  let st = gc_state_reg f in
  let r = fresh f in
  emit f "%s = call @ocaml_alloc_st(%s, %s, %d, 0)" r st n tag;
  r

let alloc_block f tag fields =
  let r = alloc_raw f (string_of_int (List.length fields)) tag in
  List.iteri (fun i v -> emit f "store %s+%d, %s as i64" r (8 * i) v) fields;
  (* Allocation is the signal safe point, the way it is in stock:
     ocaml_alloc polls the backend's pending mask and runs handlers
     before it allocates, so a compute-bound loop that allocates
     hears SIGALRM without doing any IO. A handler can raise, and
     the exception has to leave here rather than wait for the next
     call that happens to check -- a loop of pure allocations would
     otherwise run forever with the flag set. The fields land
     first, so the block the collector might meet on the way out is
     a legal shape. The check rides the signals capability, because
     without handlers nothing new can set the flag inside alloc
     (finalisers already could, and their delivery still waits for
     the next checked call, which is the older, recorded gap), and
     paying a load and a branch per block before the exit exists
     buys nothing. *)
  if has_exit "signals" then check_exn f;
  r

(* OCaml 4.14.1 evaluates constructor fields, tuple components and
   call arguments right to left, in both bytecode and native code; I
   probed the installed toolchain before writing this. The manual
   leaves the order unspecified, but matching the referee costs
   nothing and the corpus locks it in. *)
let gen_right_to_left gen f env exprs =
  List.rev (List.map (gen f env) (List.rev exprs))

(* A literal site owns one block for the life of the program.
   Stock 4.14.1 puts constants in static data, and probing the
   bytecode referee shows the exact shape: the same spelling
   evaluated twice is physically equal ((fun () -> "x") () ==
   (fun () -> "x") () is true when it is one function), two
   spellings of the same text are not, and the same holds for a
   float and a sized int. What this compiler did instead was
   allocate and copy a fresh string at every evaluation, which
   the profiles charged everywhere at once -- a JSON printer
   rebuilt "null" and every escape per value, a TUI frame rebuilt
   its style strings and Printf specifications per draw, and the
   collector then marked and swept all of it.

   So each site takes one global slot, built on first evaluation
   and loaded after that. Per site, not per content, is the whole
   point: interning by text would make two spellings physically
   equal, which the referee says they are not, and a program that
   mutates a literal through Bytes.unsafe_of_string sees exactly
   what stock shows it, one shared block per spelling. The slot
   starts as the immediate every slot starts as, the marker roots
   it by layout, and dead-code elimination already knows how to
   drop a slot nobody loads. A folded concatenation is not a
   literal -- stock builds "a" ^ "b" fresh per evaluation, probed
   -- so that path keeps [gen_string_fresh]. *)
let gen_string_fresh f str =
  let c = add_const str in
  let r = fresh f in
  emit f "%s = call @ocaml_str_of_const(&%s, %d)" r c (String.length str);
  r

(* One call, not an inline branch: the branch version measured
   faster per literal and still lost, because seven lines per
   literal pushed ordinary functions over the outlining budget and
   a loop body came back as a closure call per iteration. *)
let gen_string_literal f str =
  let c = add_const str in
  let slot = alloc_slot () in
  let r = fresh f in
  emit f "%s = call @ocaml_lit_string(%s, %s, &%s, %d)" r f.bounce slot c
    (String.length str);
  r

let gen_float_literal f bits =
  let slot = alloc_slot () in
  let r = fresh f in
  emit f "%s = call @ocaml_lit_float(%s, %s, %Ld)" r f.bounce slot bits;
  if has_exit "signals" then check_exn f;
  r

let gen_sized_literal f kind n =
  let slot = alloc_slot () in
  let r = fresh f in
  emit f "%s = call @ocaml_lit_sized(%s, %s, %d, %Ld)" r f.bounce slot kind n;
  if has_exit "signals" then check_exn f;
  r

let empty_array_reg f =
  let r = fresh f in
  emit f "%s = load %s+176 as i64" r f.bounce;
  r

(* Floats and sized ints, in the real 4.14.1 shapes probed with Obj.
   A float value is a tag-253 block of one word holding the f64 bit
   pattern, so it travels through closures, tuples and the bounce
   buffer as an ordinary word, and a type variable still erases to a
   word. SA's float instructions work on those same bit patterns in
   i64 slots (the backend moves them through XMM registers), which I
   verified with a hand-written probe before relying on it. Floats
   sit unboxed only where 4.14.1 puts them unboxed: tag-254 float
   arrays and all-float records, and the access sites box and unbox.
   Sized ints are tag-255 custom blocks of two words; stock puts a
   custom-operations pointer first, we put a small kind word there
   instead (32, 64 or 65 for nativeint), because SA has no such
   table and nothing outside Obj can see the difference. The data
   word holds the value sign-extended, which makes Int32 compare a
   plain signed compare. *)
let box_float f bits = alloc_block f 253 [ bits ]

let unbox_float f r =
  let v = fresh f in
  emit f "%s = load %s+0 as i64" v r;
  v

let float_bits_reg f x = const_reg f (Int64.bits_of_float x)

let box_sized f kind raw = alloc_block f 255 [ const_reg f (Int64.of_int kind); raw ]

let unbox_sized f r =
  let v = fresh f in
  emit f "%s = load %s+8 as i64" v r;
  v

(* Keep an Int32 result inside 32 bits, sign-extended. Int64 and
   Nativeint on this target are the whole word, so they need none. *)
let trunc32 f r =
  let a = fresh f in
  emit f "%s = shl %s, 32" a r;
  let b = fresh f in
  emit f "%s = ashr %s, 32" b a;
  b


(* ---------- exceptions: the return channel ---------- *)

(* SA has no non-local jump. Labels and jumps stay inside a function,
   call_indirect is an ordinary call, and panic or a trap simply
   exits, which I checked in the ocaml-sci backend before choosing.
   Unwinding would mean hand-written native escape code that the
   Referee cannot verify, so exceptions travel on a return channel
   instead: the pending flag and the exception value live in the same
   buffer main already allocates for bounces, and every call that can
   raise checks the flag on the way back. A local handler takes the
   jump; without one the function returns a dummy with the flag still
   set, and the trampoline looks at the flag before it goes around
   again. Tail calls keep stock semantics through this, because a
   call inside a try body is not a tail call in OCaml either. The
   handler has to stay alive, and gen_tail treats it that way.

   Buffer layout in words: 0 bounce flag, 1 closure, 2 count,
   3 exception pending, 4 exception value, 5 the identifier counter,
   6..21 builtin exception identifiers, 22 the shared empty array
   (stock 4.14.1 returns one physical [||] from every empty-making
   path, probed, so we keep exactly one here), then the trampoline
   headroom and argument words. *)
let exn_counter_off = 40
let builtin_base_off = 48

(* Name as the constructor is known in paths, the name stored in the
   identifier, and the stock 4.14.1 unique number, all probed from
   the installed toolchain rather than remembered. *)
let builtins =
  [ ("Match_failure", "Match_failure", -8);
    ("Assert_failure", "Assert_failure", -11);
    ("Invalid_argument", "Invalid_argument", -4);
    ("Failure", "Failure", -3);
    ("Not_found", "Not_found", -7);
    ("Out_of_memory", "Out_of_memory", -1);
    ("Stack_overflow", "Stack_overflow", -9);
    ("Sys_error", "Sys_error", -2);
    ("End_of_file", "End_of_file", -5);
    ("Division_by_zero", "Division_by_zero", -6);
    ("Sys_blocked_io", "Sys_blocked_io", -10);
    ("Undefined_recursive_module", "Undefined_recursive_module", -12);
    ("Exit", "Stdlib.Exit", 0);
    ("Sys.Break", "Stdlib.Sys.Break", 1);
    ("Fun.Finally_raised", "Stdlib.Fun.Finally_raised", 5);
    (* The stored name is CamlinternalLazy.Undefined, probed with
       Obj, and that is also what stock prints when nobody catches
       it, even though source code spells it Lazy.Undefined. The
       nonnegative numbers deserve a caveat the negative ones do
       not: Exit 0, Sys.Break 1 and CamlinternalLazy.Undefined 2
       came out the same in every probe, but Fun.Finally_raised was
       5 in a minimal program and 8 once Unix and Format joined the
       link, and a user exception moved from 5 to 11 the same way.
       Stock assigns these by link order, so the exact number is not
       a contract anyone can hold us to; uniqueness is, which is why
       the counter in the bounce buffer starts past every fixed
       number in this table. It used to start at 2, so the second
       user exception shared an identifier number with
       Lazy.Undefined and the fourth with Finally_raised. Nothing
       could see that until Printexc.exn_slot_id existed. *)
    ("Lazy.Undefined", "CamlinternalLazy.Undefined", 2) ]

let builtin_slot name =
  let rec go i = function
    | [] -> None
    | (n, _, _) :: _ when n = name -> Some (builtin_base_off + (8 * i))
    | _ :: rest -> go (i + 1) rest
  in
  go 0 builtins

let builtin_id f name =
  match builtin_slot name with
  | Some off ->
      let r = fresh f in
      emit f "%s = load %s+%d as i64" r f.bounce off;
      r
  | None -> failwith ("unknown builtin exception " ^ name)

(* Leave the current expression for the nearest handler, or for the
   caller with the flag still set. No label follows here: the
   emitter invents a dead one if an instruction turns up after this
   terminator, and the label generation usually writes next does
   the job on its own. *)
let leave_for_handler f =
  match f.handler with
  | Some l -> emit f "jmp %s" l
  | None -> emit f "return 1"

let raise_value f v =
  emit f "store %s+%d, %s as i64" f.bounce exn_val_off v;
  emit f "store %s+%d, 1 as i64" f.bounce exn_flag_off;
  leave_for_handler f



(* The preemption budget, spent at every unbounded place: loop back
   edges and self tail calls here, the trampoline's own loop in the
   runtime. Straight-line code is bounded, so allocation points need
   no tick, and a signal was never an option -- it could stop a
   thread between a heap value landing in a register and its mirror
   reaching the shadow stack. The call only happens when the budget
   runs out, and ocaml_thr_tick decides from the clock and the queue
   whether a switch is actually owed. *)
let emit_tick f =
  let b = fresh f in
  emit f "%s = load %s+16568 as i64" b f.bounce;
  emit f "%s = sub %s, 1" b b;
  emit f "store %s+16568, %s as i64" f.bounce b;
  let z = fresh f in
  emit f "%s = sle %s, 0" z b;
  let lt = fresh_label f "TICK" in
  let lok = fresh_label f "TICKOK" in
  emit f "br %s -> %s, %s" z lt lok;
  label f lt;
  emit f "call @ocaml_thr_tick()";
  emit f "jmp %s" lok;
  label f lok

let raise_if f t make =
  let lraise = fresh_label f "RAISE" in
  let lok = fresh_label f "RAISEOK" in
  emit f "br %s -> %s, %s" t lraise lok;
  label f lraise;
  make ();
  label f lok

(* An exception identifier is the real 4.14.1 block, probed with Obj:
   tag 248, field 0 the name string, field 1 a unique integer. A
   constant exception is the identifier itself, and one with arguments
   is a tag-0 block whose field 0 is the identifier. The counter in
   the buffer is what makes a local [let exception] fresh at every
   evaluation, structurally as well as physically. *)
let make_exn_id f name unique =
  let nm = gen_string_literal f name in
  let u =
    match unique with
    | Some n -> imm_reg f (Int64.of_int n)
    | None ->
        let c = fresh f in
        emit f "%s = load %s+%d as i64" c f.bounce exn_counter_off;
        let n = fresh f in
        emit f "%s = add %s, 1" n c;
        emit f "store %s+%d, %s as i64" f.bounce exn_counter_off n;
        tag_int f c
  in
  alloc_block f 248 [ nm; u ]

let make_exn f id args =
  match args with
  | [] -> id
  | _ -> alloc_block f 0 (id :: args)

let raise_builtin f name args = raise_value f (make_exn f (builtin_id f name) args)

let raise_invalid f msg =
  raise_builtin f "Invalid_argument" [ gen_string_literal f msg ]

(* Match_failure and Assert_failure carry (file, line, column), with
   the file exactly as it was named on the command line and a
   zero-based column, all probed against stock 4.14.1. *)
let raise_loc_exn f name loc =
  let pos = loc.Location.loc_start in
  let file = gen_string_literal f pos.Lexing.pos_fname in
  let tup =
    alloc_block f 0
      [ file; imm_reg f (Int64.of_int pos.Lexing.pos_lnum);
        imm_reg f (Int64.of_int (pos.Lexing.pos_cnum - pos.Lexing.pos_bol)) ]
  in
  raise_builtin f name [ tup ]

(* Read a module word from wherever the table said it lives. A slot
   with no field chain emits exactly the load the flattened model
   always emitted, so ordinary projects do not drift. A checked
   field is a recursive module's, and the null word it starts with
   is not a value any OCaml program can produce, which makes it a
   safe sentinel. The location in the exception is the use site;
   stock reports the enclosing recursive binding instead, and
   RESULT records that difference rather than hiding it. *)
let load_locn f env loc = function
  | LReg r -> r
  | LField (base, idx, checked) ->
      let start =
        match base with
        | BSlot off -> load_slot f off
        | BIdent id -> (
            match lookup env id with
            | Some (Reg r) -> r
            | None ->
                unsupported loc
                  "runtime module %s that is not in scope here"
                  (Ident.name id))
      in
      if checked then begin
        let z = fresh f in
        emit f "%s = eq %s, 0" z start;
        raise_if f z (fun () ->
            raise_loc_exn f "Undefined_recursive_module" loc)
      end;
      List.fold_left
        (fun r i ->
          let v = fresh f in
          emit f "%s = load %s+%d as i64" v r (8 * i);
          if checked then begin
            let z = fresh f in
            emit f "%s = eq %s, 0" z v;
            raise_if f z (fun () ->
                raise_loc_exn f "Undefined_recursive_module" loc)
          end;
          v)
        start idx

(* The code a name's closure points at, when this compiler can
   swear to it. The dispatch mirrors the identifier case of gen
   exactly, because the fact is only true of the word that case
   loads: a local identifier answers from the known table, a
   vendored Stdlib value and an ordinary qualified name answer
   from the unit table entry beside their slot, and everything gen
   builds on the spot -- a Stdlib wrapper closure, a constant, a
   runtime block's field, a recursive module's checked field --
   answers None and keeps the ordinary apply. *)
let known_code_of_path env path =
  let path = canon_path path in
  match path with
  | Path.Pident id ->
      if lookup env id = None then None else known_of_id id
  | _ -> (
      match stdlib_name path with
      | Some _ -> None
      | None -> (
          match stdlib_module path with
          | Some (m, c) -> (
              match vendored_unit_name m with
              | Some unit ->
                  Option.bind (unit_table unit) (fun t ->
                      Option.bind (find_value c t) snd)
              | None -> None)
          | None -> Option.bind (entry_of_path path) snd))

(* The IO and Sys runtime is an OCaml unit the compiler builds
   first, from source embedded below, so its values are ordinary
   slots and its closures go through the ordinary apply. *)
let runtime_unit_name = "Ocaml_sa_runtime"

let runtime_value f loc name =
  match
    Option.bind (unit_table runtime_unit_name)
      (fun t -> value_locn name t)
  with
  | Some l -> load_locn f [] loc l
  | None -> failwith ("runtime unit has no value " ^ name)

(* The same door for a vendored unit, for C stubs whose honest
   implementation lives in OCaml there -- ococ's pty spawn wants
   unix.ml's program search, environment wrapper and descriptor
   registries, none of which SA should re-derive. A program that
   declares the stub without touching the unit gets a refusal that
   says so, rather than a link-time surprise. *)
let unit_value f loc unit name =
  match
    Option.bind (unit_table unit)
      (fun t -> value_locn name t)
  with
  | Some l -> load_locn f [] loc l
  | None ->
      unsupported loc
        "this primitive is implemented in the %s unit, which the \
         program never references; mention %s somewhere or drop the \
         external"
        unit unit

let unit_pat pat =
  match pat.pat_desc with
  | Tpat_construct (_, cstr, [], _) -> cstr.Types.cstr_name = "()"
  | _ -> false

(* ---------- patterns ---------- *)

(* Register copies go through add 0, never a plain assignment.
   The Referee treats a plain assignment as consuming its source, so
   a match guard that binds n and then falls through would find the
   scrutinee already moved. An op result is an ephemeral scalar and
   leaves the source alone. We learned this from a UseAfterMove on
   the guard corpus, not from the docs. *)
let test_eq f r n =
  let t = fresh f in
  emit f "%s = eq %s, %Ld" t r n;
  t

(* Compile a pattern as tests that jump to [lfail] the moment one
   fails, returning the bindings it made on the success path. Heap
   fields load only after the block and tag tests pass, so matching
   an immediate against a constructor pattern never dereferences it.
   Nested patterns recurse, or-patterns backtrack into their second
   side, and both sides of an or copy their bindings into shared
   registers so the case body sees one environment either way. *)

(* Where an exception identifier comes from at a use site. A local or
   top-level declaration bound it in the environment like any other
   value, which is also how closures capture it; the builtins live
   in the shared buffer, because every function already receives
   that pointer and SA has no mutable globals to put them in. *)
let exn_id_of_path f env loc path =
  let path = canon_path path in
  match path with
  | Path.Pident id -> (
      match lookup env id with
      | Some (Reg r) -> r
      | None ->
          unsupported loc "exception %s whose declaration is not in scope here"
            (Ident.name id))
  | _ -> (
      let name =
        match qualified path with
        | Some [ "Stdlib"; n ] -> Some n
        | Some [ "Stdlib"; "Sys"; "Break" ] -> Some "Sys.Break"
        | Some [ "Stdlib"; "Fun"; "Finally_raised" ] -> Some "Fun.Finally_raised"
        | Some [ "Stdlib"; "Lazy"; "Undefined" ] -> Some "Lazy.Undefined"
        | Some [ "Stdlib"; "CamlinternalLazy"; "Undefined" ] -> Some "Lazy.Undefined"
        | Some [ "CamlinternalLazy"; "Undefined" ] -> Some "Lazy.Undefined"
        | _ -> None
      in
      match name with
      (* Finally_raised has a builtin block for the programs that
         reach it without the unit, but once the vendored Fun is in
         the compilation its own declaration is the exception, and
         the printer it registers matches on that block. Taking the
         builtin here would give protect and the user's pattern two
         different exceptions with one name. *)
      | Some "Fun.Finally_raised" when vendored_mem "Fun" -> (
          match locn_of (fun m -> m.mr_exns) path with
          | Some l -> load_locn f env loc l
          | None -> builtin_id f "Fun.Finally_raised")
      | Some n when builtin_slot n <> None -> builtin_id f n
      | _ -> (
          match locn_of (fun m -> m.mr_exns) path with
          | Some l -> load_locn f env loc l
          | None ->
              unsupported loc
                "exception %s (its module is not part of this compilation)"
                (Path.name path)))

let rec gen_pat f env scrut pat ~lfail : (Ident.t * string) list =
  let loc = pat.pat_loc in
  let jump_if_false t =
    let lok = fresh_label f "POK" in
    emit f "br %s -> %s, %s" t lok lfail;
    label f lok
  in
  match pat.pat_desc with
  | Tpat_any -> []
  | Tpat_var (id, _) ->
      let _ = require_value loc "a pattern variable" pat.pat_env pat.pat_type in
      [ (id, scrut) ]
  | Tpat_alias (p, id, _) -> (id, scrut) :: gen_pat f env scrut p ~lfail
  | Tpat_constant (Const_int n) ->
      jump_if_false (test_eq f scrut (val_long (Int64.of_int n)));
      []
  | Tpat_constant (Const_char c) ->
      jump_if_false (test_eq f scrut (val_long (Int64.of_int (Char.code c))));
      []
  | Tpat_constant (Const_string (str, _, _)) ->
      (* The scrutinee's type says string, so equality is length
         plus bytes against the @const itself. Building the literal
         and walking the generic compare per test was a real slice
         of every key match in a JSON decoder. *)
      let c = add_const str in
      let k = fresh f in
      emit f "%s = call @ocaml_str_eq_const(%s, &%s, %d)" k scrut c
        (String.length str);
      jump_if_false k;
      []
  | Tpat_constant (Const_float lit) ->
      (* Float pattern equality is OCaml float equality, not a bit
         test: stock matches -0. against 0., probed, and no literal
         can spell NaN. *)
      let bits = unbox_float f scrut in
      let k = fresh f in
      emit f "%s = call @ocaml_float_compare(%s, %Ld, 0)" k bits
        (Int64.bits_of_float (float_of_string lit));
      jump_if_false (test_eq f k 0L);
      []
  | Tpat_constant
      (Const_int32 _ | Const_int64 _ | Const_nativeint _ as c) ->
      let n =
        match c with
        | Const_int32 n -> Int64.of_int32 n
        | Const_int64 n -> n
        | Const_nativeint n -> Int64.of_nativeint n
        | _ -> assert false
      in
      jump_if_false (test_eq f (unbox_sized f scrut) n);
      []
  | Tpat_construct (_, cstr, args, _) -> (
      match cstr.Types.cstr_tag with
      | Types.Cstr_constant i ->
          jump_if_false (test_eq f scrut (val_long (Int64.of_int i)));
          []
      | Types.Cstr_unboxed -> (
          match args with
          | [ p ] -> gen_pat f env scrut p ~lfail
          | _ -> unsupported loc "unboxed constructor %s with %d arguments"
                   cstr.Types.cstr_name (List.length args))
      | Types.Cstr_extension (path, constant) ->
          let id = exn_id_of_path f env loc path in
          if constant then begin
            (* A constant exception is its identifier, so identity
               is the whole test. *)
            let t = fresh f in
            emit f "%s = eq %s, %s" t scrut id;
            jump_if_false t;
            []
          end else begin
            let imm = fresh f in
            emit f "%s = and %s, 1" imm scrut;
            jump_if_false (test_eq f imm 0L);
            let hdr = fresh f in
            emit f "%s = load %s-8 as i64" hdr scrut;
            let t = fresh f in
            emit f "%s = and %s, 255" t hdr;
            jump_if_false (test_eq f t 0L);
            let got = fresh f in
            emit f "%s = load %s+0 as i64" got scrut;
            let same = fresh f in
            emit f "%s = eq %s, %s" same got id;
            jump_if_false same;
            if cstr.Types.cstr_inlined <> None then
              (* An inlined record under an exception: the record
                 fields follow the identifier in the same block, and
                 the record pattern knows the offset through the
                 label positions plus one. *)
              List.concat_map
                (fun p -> gen_pat_record_offset f env scrut 1 p ~lfail)
                args
            else
              List.concat
                (List.mapi
                   (fun i p ->
                     let v = fresh f in
                     emit f "%s = load %s+%d as i64" v scrut (8 * (i + 1));
                     gen_pat f env v p ~lfail)
                   args)
          end
      | Types.Cstr_block tag ->
          let imm = fresh f in
          emit f "%s = and %s, 1" imm scrut;
          jump_if_false (test_eq f imm 0L);
          let hdr = fresh f in
          emit f "%s = load %s-8 as i64" hdr scrut;
          let t = fresh f in
          emit f "%s = and %s, 255" t hdr;
          jump_if_false (test_eq f t (Int64.of_int tag));
          if cstr.Types.cstr_inlined <> None then
            (* An inlined record lives directly in the constructor
               block, so its record pattern reads the scrutinee. *)
            List.concat_map (fun p -> gen_pat f env scrut p ~lfail) args
          else
            List.concat
              (List.mapi
                 (fun i p ->
                   let v = fresh f in
                   emit f "%s = load %s+%d as i64" v scrut (8 * i);
                   gen_pat f env v p ~lfail)
                 args))
  | Tpat_tuple pats ->
      List.concat
        (List.mapi
           (fun i p ->
             let v = fresh f in
             emit f "%s = load %s+%d as i64" v scrut (8 * i);
             gen_pat f env v p ~lfail)
           pats)
  | Tpat_record (fields, _) -> (
      match fields with
      | (_, { Types.lbl_repres = Types.Record_unboxed _; _ }, p) :: _ ->
          gen_pat f env scrut p ~lfail
      | _ ->
          List.concat_map
            (fun (_, lbl, p) ->
              let v = fresh f in
              emit f "%s = load %s+%d as i64" v scrut (8 * lbl.Types.lbl_pos);
              let v =
                if lbl.Types.lbl_repres = Types.Record_float then box_float f v
                else v
              in
              gen_pat f env v p ~lfail)
            fields)
  | Tpat_or (a, b, _) ->
      let lb = fresh_label f "OR" in
      let lsucc = fresh_label f "ORSUCC" in
      let ba = gen_pat f env scrut a ~lfail:lb in
      let shared = List.map (fun (id, _) -> (id, fresh f)) ba in
      List.iter
        (fun (id, r) ->
          let dst = List.assoc id shared in
          emit f "%s = add %s, 0" dst r)
        ba;
      emit f "jmp %s" lsucc;
      label f lb;
      let bb = gen_pat f env scrut b ~lfail in
      List.iter
        (fun (id, r) ->
          match List.find_opt (fun (i, _) -> Ident.same i id) shared with
          | Some (_, dst) -> emit f "%s = add %s, 0" dst r
          | None -> ())
        bb;
      label f lsucc;
      shared
  | Tpat_array pats ->
      (* An array is a tag-0 block whose length is its wosize, so
         the pattern is one length test and then ordinary fields.
         The type guarantees a block here; a known float array
         never reaches this point. *)
      let _ = require_value loc "an array pattern" pat.pat_env pat.pat_type in
      let n = fresh f in
      emit f "%s = call @ocaml_array_len(%s)" n scrut;
      jump_if_false (test_eq f n (Int64.of_int (List.length pats)));
      List.concat
        (List.mapi
           (fun i p ->
             (* The runtime get boxes a tag-254 element, so a
                polymorphic array pattern works on float arrays. *)
             let v = fresh f in
             emit f "%s = call @ocaml_array_get_word(%s, %d)" v scrut i;
             gen_pat f env v p ~lfail)
           pats)
  | Tpat_variant (label, arg, _) -> (
      (* The probed 4.14.1 shape: a constant tag is the immediate
         hash itself, and a tag with an argument is a tag-0 block of
         two words, the same hash first and the argument second.
         The hash comes from Btype.hash_variant in compiler-libs,
         so it is the official polynomial by construction rather
         than a copy that could drift; Obj probes agreed with it on
         every name tried, negative hashes included. Cases stay
         sequential here, which keeps source order and guards
         exact; stock builds a switch, and that is a speed debt,
         not a semantic one. A #type pattern needs nothing extra,
         because the type checker already expanded it into an
         or-pattern of tags. *)
      let h = val_long (Int64.of_int (Btype.hash_variant label)) in
      match arg with
      | None ->
          jump_if_false (test_eq f scrut h);
          []
      | Some p ->
          let imm = fresh f in
          emit f "%s = and %s, 1" imm scrut;
          jump_if_false (test_eq f imm 0L);
          let hdr = fresh f in
          emit f "%s = load %s-8 as i64" hdr scrut;
          let t = fresh f in
          emit f "%s = and %s, 255" t hdr;
          jump_if_false (test_eq f t 0L);
          let got = fresh f in
          emit f "%s = load %s+0 as i64" got scrut;
          jump_if_false (test_eq f got h);
          let v = fresh f in
          emit f "%s = load %s+8 as i64" v scrut;
          gen_pat f env v p ~lfail)
  | Tpat_lazy p ->
      (* Forcing happens exactly where the pattern is tested, which
         the probes showed is observable: cases run left to right,
         a case that fails on an earlier test never forces a later
         lazy, and a wildcard case in front leaves the suspension
         alone. An exception from the computation goes to the outer
         handler, not to this match's exception cases, and check_exn
         with the handler already restored gives that for free. *)
      let v = fresh f in
      emit f "%s = call @ocaml_lazy_force(%s, %s, 1)" v scrut f.bounce;
      check_exn f;
      gen_pat f env v p ~lfail


(* The record pattern under an exception constructor, with its
   fields shifted by the identifier word in front of them. *)
and gen_pat_record_offset f env scrut off pat ~lfail =
  match pat.pat_desc with
  | Tpat_record (fields, _) ->
      List.concat_map
        (fun (_, lbl, p) ->
          let v = fresh f in
          emit f "%s = load %s+%d as i64" v scrut
            (8 * (off + lbl.Types.lbl_pos));
          gen_pat f env v p ~lfail)
        fields
  | Tpat_alias (p, id, _) ->
      (id, scrut) :: gen_pat_record_offset f env scrut off p ~lfail
  | _ -> gen_pat f env scrut pat ~lfail

let bind_pat f env bs =
  List.fold_left
    (fun env (id, r) ->
      let v = rename (Ident.name id) in
      emit f "%s = add %s, 0" v r;
      (id, Reg v) :: env)
    env bs

(* ---------- functions and closures ---------- *)

type param = { p_id : Ident.t option; p_name : string; p_loc : Location.t;
               p_pat : pattern option; p_default : value_binding option }

(* The body of a top-level function is either a plain expression or a
   match on the last parameter, which is what [function] with several
   cases means after type checking. The third shape is the wrapper a
   labelled application with holes needs: it applies a captured
   closure to a fixed row of captured and freshly supplied words,
   and it does so through the bounce buffer, so a wrapper sitting in
   a million-iteration tail loop cannot grow the stack one
   ocaml_apply frame per turn. *)
type body =
  | Expr of expression
  | Match_param of Ident.t * Location.t * computation case list
  | Apply_row of Ident.t * Ident.t list
  | Custom of (func -> env -> string list -> unit)
  (* A functor is a closure whose body is a module, and a layout
     wrapper is a closure whose body converts blocks. Neither is a
     source expression, so the module generator hands the drain a
     generator instead of a tree; parameters, captures, the bounce
     buffer and the exception channel all stay the ordinary ones. *)

(* Labelled and optional parameters need no label machinery at
   runtime, and probed Typedtree is why. The official type checker
   has already put every application's arguments in the function's
   own parameter order, wrapped a supplied optional in Some, and
   inserted a ghost None exactly where an optional argument erases
   (when a following positional argument arrives). What it leaves
   behind is holes: an argument the caller did not give yet is None
   in the list, and gen_apply handles those. A parameter here is
   therefore just a position. An optional position receives the
   option itself, which is the real 4.14.1 representation, and no
   unboxing trick is worth diverging from it: ?x forwarding passes
   that same option word straight through, so it cannot recompute
   or rewrap anything.

   Two timings the Typedtree does not show directly, both probed
   against stock. A default arrives as a #default let between the
   optional parameter and the rest of the function, but stock runs
   it only once the whole parameter group has been supplied, in
   parameter order among the pattern parameters: f () on
   ?(x=effect) () y does not run the effect until y arrives, and a
   reused partial application runs it again per call. We peel the
   #default let into the parameter and run it at group entry, which
   reproduces both. The second timing is where a group ends. A
   non-simple pattern ends it, so f 2 on (0|1) y raises Match_failure
   immediately rather than waiting for y; simple means a variable,
   a wildcard, unit, or a tuple of simple patterns, which I probed
   shape by shape (an alias of a variable is not simple, a nested
   tuple is). Our earlier code collected every parameter into one
   arity, which deferred that Match_failure, and the corpus now
   locks the stock timing. *)
let rec simple_pat pat =
  match pat.pat_desc with
  | Tpat_var _ | Tpat_any -> true
  | Tpat_tuple ps -> List.for_all simple_pat ps
  | _ -> unit_pat pat

let is_default_let e =
  List.exists
    (fun (a : Parsetree.attribute) -> a.attr_name.txt = "#default")
    e.exp_attributes

let rec collect_params acc e =
  match e.exp_desc with
  | Texp_function { param; cases; _ } -> (
      match cases with
      | [ { c_lhs; c_guard = None; c_rhs } ] ->
          let default, rest =
            match c_rhs.exp_desc with
            | Texp_let (Nonrecursive, [ vb ], rest) when is_default_let c_rhs ->
                (Some vb, rest)
            | _ -> (None, c_rhs)
          in
          let p =
            match c_lhs.pat_desc with
            | Tpat_var (id, _) ->
                { p_id = Some id; p_name = Ident.name id; p_loc = c_lhs.pat_loc;
                  p_pat = None; p_default = default }
            | Tpat_any ->
                { p_id = None; p_name = "unit"; p_loc = c_lhs.pat_loc;
                  p_pat = None; p_default = default }
            | _ when unit_pat c_lhs ->
                { p_id = None; p_name = "unit"; p_loc = c_lhs.pat_loc;
                  p_pat = None; p_default = default }
            | _ ->
                (* A pattern parameter, labelled or not. The pattern
                   compiles at group entry, so self tail calls re-run
                   it, and a non-simple one ends the group. *)
                { p_id = Some param; p_name = "arg"; p_loc = c_lhs.pat_loc;
                  p_pat = Some c_lhs; p_default = default }
          in
          if simple_pat c_lhs then collect_params (acc @ [ p ]) rest
          else (acc @ [ p ], Expr rest)
      | _ ->
          let p = { p_id = Some param; p_name = "arg"; p_loc = e.exp_loc;
                    p_pat = None; p_default = None } in
          ( acc @ [ p ],
            Match_param
              ( param, e.exp_loc,
                List.map
                  (fun c -> { c with c_lhs = as_computation_pattern c.c_lhs })
                  cases ) ))
  | _ -> (acc, Expr e)

let rec arrows env n t =
  if n = 0 then ([], t)
  else
    match Types.get_desc (Ctype.expand_head env t) with
    | Types.Tarrow (_, a, b, _) ->
        let rest, r = arrows env (n - 1) b in
        (a :: rest, r)
    | _ -> ([], t)


(* ---------- closure conversion ---------- *)

(* A closure is the real 4.14.1 shape as far as SA can express it,
   from caml/mlvalues.h of the installed toolchain: tag 247
   (Closure_tag), field 0 the code pointer (Code_val), field 1 the
   closure info (Closinfo_val: arity in the top 8 bits, the
   environment's starting field below it, low bit set so it scans as
   an integer). SA has no way to name a function as a value except a
   @const vtable, so each code definition gets a one-slot vtable and
   the runtime loads the code pointer out of it; that path was hand
   tested before this section, call_indirect and all.

   One deliberate difference: field 2 holds a block of arguments
   supplied so far, and the closinfo delta is 3 to account for it.
   Native OCaml instead points partial applications at shared apply
   stubs. Ours keeps one code entry per source function and lets the
   runtime ocaml_apply read arity and supplied count, which is what
   makes under-, exact and over-application one small loop rather
   than a family of generated stubs. Captures follow from field 3,
   by value: bindings are immutable, so a captured ref or record is
   the same heap pointer and aliasing is exact, while a captured
   scalar cannot change behind the closure's back. That is also why
   top-level values needed no mutable globals after all. A top-level
   function closure is built at its definition point in main and
   captures the earlier top-level values it mentions. *)

let rec value_pat (p : computation general_pattern) : pattern =
  match p.pat_desc with
  | Tpat_value v -> (v :> pattern)
  | Tpat_or (a, b, row) ->
      { p with pat_desc = Tpat_or (value_pat a, value_pat b, row) }
  | _ -> unsupported p.pat_loc "exception pattern in a value position"

(* A match case can carry a value side, an exception side, or both
   joined by an or-pattern. Splitting it here keeps one case compiler
   for match, try and function cases alike. *)
let rec split_pat (p : computation general_pattern) : pattern option * pattern option =
  match p.pat_desc with
  | Tpat_value v -> (Some (v :> pattern), None)
  | Tpat_exception v -> (None, Some (v :> pattern))
  | Tpat_or (a, b, row) ->
      let va, ea = split_pat a and vb, eb = split_pat b in
      let join x y =
        match (x, y) with
        | Some x, Some y -> Some { p with pat_desc = Tpat_or (x, y, row) }
        | Some _, None -> x
        | None, _ -> y
      in
      (join va vb, join ea eb)

let rec pat_ids pat =
  match pat.pat_desc with
  | Tpat_var (id, _) -> [ id ]
  | Tpat_alias (p, id, _) -> id :: pat_ids p
  | Tpat_tuple ps -> List.concat_map pat_ids ps
  | Tpat_construct (_, _, ps, _) -> List.concat_map pat_ids ps
  | Tpat_record (fields, _) -> List.concat_map (fun (_, _, p) -> pat_ids p) fields
  | Tpat_array ps -> List.concat_map pat_ids ps
  | Tpat_or (a, b, _) -> pat_ids a @ pat_ids b
  | Tpat_variant (_, Some p, _) -> pat_ids p
  | Tpat_lazy p -> pat_ids p
  | _ -> []


(* The runtime word a qualified path hangs from, if it has one.
   X.foo where X is a functor parameter needs the block X; M.foo
   where M flattened into slots needs nothing, and Stdlib paths
   need nothing either. *)
let rec path_base = function
  | Path.Pident id -> Some id
  | Path.Pdot (p, _) -> path_base p
  | Path.Papply _ -> None

let runtime_base path =
  match path_base path with
  | Some id when is_runtime_module id -> Some id
  | _ -> None

let signature_ids sg =
  List.filter_map
    (function
      | Types.Sig_value (id, _, _) | Types.Sig_typext (id, _, _, _)
      | Types.Sig_module (id, _, _, _, _) -> Some id
      | _ -> None)
    sg

(* Exception identifiers a pattern mentions. They are ordinary
   captures, because a declaration bound the identifier like a value;
   an exception inside a runtime module captures the block instead. *)
let rec pat_exn_ids pat =
  match pat.pat_desc with
  | Tpat_construct (_, cstr, ps, _) ->
      (match cstr.Types.cstr_tag with
       | Types.Cstr_extension (Path.Pident id, _) -> [ id ]
       | Types.Cstr_extension (path, _) ->
           Option.to_list (runtime_base path)
       | _ -> [])
      @ List.concat_map pat_exn_ids ps
  | Tpat_alias (p, _, _) -> pat_exn_ids p
  | Tpat_tuple ps -> List.concat_map pat_exn_ids ps
  | Tpat_record (fields, _) ->
      List.concat_map (fun (_, _, p) -> pat_exn_ids p) fields
  | Tpat_array ps -> List.concat_map pat_exn_ids ps
  | Tpat_or (a, b, _) -> pat_exn_ids a @ pat_exn_ids b
  | Tpat_variant (_, Some p, _) -> pat_exn_ids p
  | Tpat_lazy p -> pat_exn_ids p
  | _ -> []

(* Free variables, in first-mention order, of an expression or of a
   whole module. A functor body needs the module walk: its closure
   captures the outer values and runtime blocks the structure
   mentions, with each structure item binding its names for the
   items after it, exactly as initialization will run them.
   Qualified paths capture only when their base is a runtime block;
   flattened modules and Stdlib are handled by slot and by name. *)
let free_collect ?(immediate = false) ?(bases = []) walk =
  let runtime_base path =
    match path_base path with
    | Some id when is_runtime_module id || List.exists (Ident.same id) bases ->
        Some id
    | _ -> None
  in
  (* First-mention order, kept by a reversed list beside a table:
     the append and the scan were both quadratic in the capture
     count, and an init chunk can capture hundreds. *)
  let acc_rev = ref [] in
  let seen = Ident_tbl.create 64 in
  let add id =
    if not (Ident_tbl.mem seen id) then begin
      Ident_tbl.add seen id ();
      acc_rev := id :: !acc_rev
    end
  in
  let bound_in bound id = List.exists (Ident.same id) bound in
  let add_free bound id = if not (bound_in bound id) then add id in
  let rec go bound e =
    match e.exp_desc with
    | Texp_ident (Path.Pident id, _, _) ->
        if not (bound_in bound id) then add id
    | Texp_ident (path, _, _) ->
        Option.iter (add_free bound) (runtime_base path)
    | Texp_constant _ | Texp_unreachable -> ()
    | Texp_let (Nonrecursive, bindings, body) ->
        List.iter
          (fun vb ->
            List.iter (fun id -> if not (bound_in bound id) then add id)
              (pat_exn_ids vb.vb_pat);
            go bound vb.vb_expr)
          bindings;
        let bound =
          List.concat_map (fun vb -> pat_ids vb.vb_pat) bindings @ bound
        in
        go bound body
    | Texp_let (Recursive, bindings, body) ->
        let bound =
          List.concat_map (fun vb -> pat_ids vb.vb_pat) bindings @ bound
        in
        List.iter
          (fun vb ->
            List.iter (fun id -> if not (bound_in bound id) then add id)
              (pat_exn_ids vb.vb_pat);
            go bound vb.vb_expr)
          bindings;
        go bound body
    | Texp_function _ when immediate -> ()
    | Texp_lazy _ when immediate -> ()
    | Texp_function { param; cases; _ } ->
        List.iter
          (fun c ->
            List.iter (fun id -> if not (bound_in bound id) then add id)
              (pat_exn_ids c.c_lhs);
            let bound = param :: (pat_ids c.c_lhs @ bound) in
            Option.iter (go bound) c.c_guard;
            go bound c.c_rhs)
          cases
    | Texp_apply (fn, args) ->
        go bound fn;
        List.iter (fun (_, a) -> Option.iter (go bound) a) args
    | Texp_match (scrut, cases, _) ->
        go bound scrut;
        List.iter
          (fun c ->
            let v, x = split_pat c.c_lhs in
            let pats = List.filter_map Fun.id [ v; x ] in
            List.iter
              (fun pat ->
                List.iter (fun id -> if not (bound_in bound id) then add id)
                  (pat_exn_ids pat))
              pats;
            let bound = List.concat_map pat_ids pats @ bound in
            Option.iter (go bound) c.c_guard;
            go bound c.c_rhs)
          cases
    | Texp_try (e, cases) ->
        go bound e;
        List.iter
          (fun c ->
            List.iter (fun id -> if not (bound_in bound id) then add id)
              (pat_exn_ids c.c_lhs);
            let bound = pat_ids c.c_lhs @ bound in
            Option.iter (go bound) c.c_guard;
            go bound c.c_rhs)
          cases
    | Texp_tuple es | Texp_array es -> List.iter (go bound) es
    | Texp_construct (_, cstr, es) ->
        (match cstr.Types.cstr_tag with
         | Types.Cstr_extension (Path.Pident id, _) -> add_free bound id
         | Types.Cstr_extension (path, _) ->
             Option.iter (add_free bound) (runtime_base path)
         | _ -> ());
        List.iter (go bound) es
    | Texp_variant (_, e) -> Option.iter (go bound) e
    | Texp_record { fields; extended_expression; _ } ->
        Array.iter
          (fun (_, def) ->
            match def with Overridden (_, e) -> go bound e | Kept _ -> ())
          fields;
        Option.iter (go bound) extended_expression
    | Texp_field (e, _, _) -> go bound e
    | Texp_setfield (a, _, _, b) -> go bound a; go bound b
    | Texp_ifthenelse (a, b, c) ->
        go bound a; go bound b; Option.iter (go bound) c
    | Texp_sequence (a, b) -> go bound a; go bound b
    | Texp_while (a, b) -> go bound a; go bound b
    | Texp_for (id, _, lo, hi, _, body) ->
        go bound lo; go bound hi; go (id :: bound) body
    | Texp_assert e | Texp_lazy e -> go bound e
    | Texp_letop { let_; ands; param; body; _ } ->
        List.iter
          (fun bop ->
            (match bop.bop_op_path with
             | Path.Pident id -> add_free bound id
             | path -> Option.iter (add_free bound) (runtime_base path));
            go bound bop.bop_exp)
          (let_ :: ands);
        List.iter (fun id -> if not (bound_in bound id) then add id)
          (pat_exn_ids body.c_lhs);
        let bound = param :: (pat_ids body.c_lhs @ bound) in
        Option.iter (go bound) body.c_guard;
        go bound body.c_rhs
    | Texp_open (od, e) ->
        (match od.open_expr.mod_desc with
         | Tmod_ident _ -> ()
         | _ -> go_module bound od.open_expr);
        go (signature_ids od.open_bound_items @ bound) e
    | Texp_letmodule (id, _, _, me, e) ->
        go_module bound me;
        go (Option.to_list id @ bound) e
    | Texp_pack me -> go_module bound me
    | Texp_letexception (ec, e) ->
        (match ec.ext_kind with
         | Text_rebind (Path.Pident id, _) -> add_free bound id
         | Text_rebind (path, _) ->
             Option.iter (add_free bound) (runtime_base path)
         | _ -> ());
        go (ec.ext_id :: bound) e
    | _ -> ()
  and go_module bound me =
    match me.mod_desc with
    | Tmod_ident (path, _) -> Option.iter (add_free bound) (runtime_base path)
    | Tmod_structure st -> ignore (go_structure bound st)
    | Tmod_functor (param, body) ->
        let bound =
          match param with
          | Unit -> bound
          | Named (id, _, _) -> Option.to_list id @ bound
        in
        go_module bound body
    | Tmod_apply (a, b, _) -> go_module bound a; go_module bound b
    | Tmod_constraint (inner, _, _, _) -> go_module bound inner
    | Tmod_unpack (e, _) -> go bound e
  and go_structure bound st =
    List.fold_left
      (fun bound item ->
        match item.str_desc with
        | Tstr_eval (e, _) -> go bound e; bound
        | Tstr_value (Recursive, bindings) ->
            let bound =
              List.concat_map (fun vb -> pat_ids vb.vb_pat) bindings @ bound
            in
            List.iter
              (fun vb ->
                List.iter (add_free bound) (pat_exn_ids vb.vb_pat);
                go bound vb.vb_expr)
              bindings;
            bound
        | Tstr_value (Nonrecursive, bindings) ->
            List.iter
              (fun vb ->
                List.iter (add_free bound) (pat_exn_ids vb.vb_pat);
                go bound vb.vb_expr)
              bindings;
            List.concat_map (fun vb -> pat_ids vb.vb_pat) bindings @ bound
        | Tstr_exception te ->
            go_exception bound te.tyexn_constructor
        | Tstr_typext te ->
            List.fold_left go_exception bound te.tyext_constructors
        | Tstr_module mb ->
            go_module bound mb.mb_expr;
            Option.to_list mb.mb_id @ bound
        | Tstr_recmodule mbs ->
            let bound =
              List.concat_map (fun mb -> Option.to_list mb.mb_id) mbs @ bound
            in
            List.iter (fun mb -> go_module bound mb.mb_expr) mbs;
            bound
        | Tstr_include incl ->
            go_module bound incl.incl_mod;
            signature_ids incl.incl_type @ bound
        | Tstr_open od ->
            (match od.open_expr.mod_desc with
             | Tmod_ident _ -> ()
             | _ -> go_module bound od.open_expr);
            signature_ids od.open_bound_items @ bound
        | _ -> bound)
      bound st.str_items
  and go_exception bound ec =
    (match ec.ext_kind with
     | Text_rebind (Path.Pident id, _) -> add_free bound id
     | Text_rebind (path, _) -> Option.iter (add_free bound) (runtime_base path)
     | _ -> ());
    ec.ext_id :: bound
  in
  walk go go_module go_structure;
  count_add "free-calls" 1;
  List.rev !acc_rev

let free_vars e = free_collect (fun go _ _ -> go [] e)
let free_of_module me = free_collect (fun _ go_module _ -> go_module [] me)

(* What a stretch of structure items mentions from before itself,
   with each item binding its names for the items after it. Init
   chunking asks this at every boundary, below. *)
let free_of_items items =
  free_collect (fun _ _ go_structure ->
      ignore
        (go_structure []
           { str_items = items; str_type = []; str_final_env = Env.empty }))

(* What a module touches while it initializes, as opposed to what
   its functions will touch later. Recursive modules initialize in
   an order this decides, because a closure can name a sibling block
   long before the sibling's fields exist, but an immediate load
   cannot. *)
let immediate_of_module bases me =
  free_collect ~immediate:true ~bases (fun _ go_module _ -> go_module [] me)

let free_of_function params body =
  let bound =
    List.concat_map
      (fun p ->
        (match p.p_id with Some id -> [ id ] | None -> [])
        @ (match p.p_pat with Some pat -> pat_ids pat | None -> [])
        @ (match p.p_default with Some vb -> pat_ids vb.vb_pat | None -> []))
      params
  in
  (* A default can mention earlier parameters, an earlier default
     included, and anything it mentions beyond them is a capture
     like any other. Exception identifiers a parameter pattern
     mentions are captures too. *)
  let param_free =
    List.concat_map
      (fun p ->
        (match p.p_pat with Some pat -> pat_exn_ids pat | None -> [])
        @ (match p.p_default with Some vb -> free_vars vb.vb_expr | None -> []))
      params
  in
  let all =
    param_free
    @ match body with
    | Apply_row (fn, args) -> fn :: args
    | Custom _ -> []
    | Expr e -> free_vars e
    | Match_param (_, _, cases) ->
        List.concat_map
          (fun c ->
            let ids = pat_ids (value_pat c.c_lhs) in
            let es =
              (match c.c_guard with Some g -> [ g ] | None -> []) @ [ c.c_rhs ]
            in
            (* Extension identifiers in the patterns are captures
               too: function String_tag s -> ... in the vendored
               Format is where missing them first showed. *)
            (let v, x = split_pat c.c_lhs in
             List.concat_map pat_exn_ids (List.filter_map Fun.id [ v; x ]))
            @ (List.concat_map free_vars es
               |> List.filter
                    (fun id -> not (List.exists (Ident.same id) ids))))
          cases
  in
  List.fold_left
    (fun acc id ->
      if List.exists (Ident.same id) bound
         || List.exists (Ident.same id) acc
      then acc else acc @ [ id ])
    [] all

type code_def = {
  cd_ctx : unit_ctx;
  cd_name : string;
  cd_self : Ident.t option;
  cd_params : param list;
  cd_body : body;
  cd_captures : Ident.t list;
}

(* Code definitions accumulate while main and other functions are
   generated, then drain as a queue, because a function body can
   contain further functions of its own. The queue is a real queue
   now: appending to a list and then indexing into it while it grows
   is quadratic in the number of functions, which a small program
   never notices and a few hundred thousand lines would not survive.
   The reversed list beside it is only for printing vtables in
   registration order. *)
let code_queue : code_def Queue.t = Queue.create ()

let register_code ~self ~display params body captures =
  let ctx = !current_ctx in
  ctx.uc_code <- ctx.uc_code + 1;
  let cd =
    { cd_ctx = ctx;
      cd_name =
        Printf.sprintf "ocaml_fn_%s__%s_%d" (sanitize display) ctx.uc_key
          ctx.uc_code;
      cd_self = self; cd_params = params; cd_body = body;
      cd_captures = captures }
  in
  Queue.add cd code_queue;
  ctx.uc_code_names_rev <- cd.cd_name :: ctx.uc_code_names_rev;
  (* A named function -- a let, a let rec member, an external --
     is known code from here on. Anonymous code (a lazy thunk, an
     outlined helper, a label wrapper) registers no name: nothing
     in the source can call it by one, and the outlined helpers in
     particular keep the ordinary apply shape, because DCE's
     pure-helper rule reads exactly that shape to learn that a dead
     data table is dead. *)
  Option.iter
    (fun id -> note_known id (cd.cd_name, List.length params, true))
    self;
  cd

(* Make_closinfo(arity, 3) for ARCH_SIXTYFOUR. *)
let closinfo arity =
  Int64.add (Int64.shift_left (Int64.of_int arity) 56) 7L

(* A closure, in three lines of plumbing instead of five and one
   allocation instead of two. The profile that started this
   section was Tui_util.decode, which builds its [byte] and [cont]
   closures on every call: five allocations a call, two of them
   empty supplied blocks, and two calls to a helper whose whole
   body was one load.

   Nothing supplied yet is the shared empty array in the buffer at
   +176, the same block [||] loads. Sharing it rests on the apply
   loop never writing into a supplied block, and that was read
   rather than assumed: the fast path only reads its header, the
   general loop copies out of it into a fresh block for a partial
   application, copies out of it again to complete an exact call,
   and backpatching a recursive group writes capture fields of
   the closure, never field 2. A partial application therefore
   gets its own supplied block the moment it has anything to put
   in it, and two partials of one closure cannot see each other.
   The buffer roots the shared block by layout for the life of the
   program, so a closure naming it adds no rooting question.
   Obj can see the sharing -- field 2 of two fresh closures is
   physically one block, and it is [||] -- but the closure layout
   itself is already ours rather than stock's (stock keeps no
   supplied block at all), so nothing that could compare against
   stock changed its answer.

   The code pointer is the vtable load written out. The
   address-of line is scalar to the mirror rule already; the load
   is not, so its exact spelling joins [scalar_loads] first,
   because a code address mirrored into the shadow frame is a
   word the marker would have to reject by range on every
   collection and a slot the frame would carry for nothing. DCE
   learned the same two lines: an address-of right-hand side is
   pure, and the closure-target walk follows the vtable register
   through its load, so a dead closure still dies whole and an
   outlined helper is still recognised. *)
let emit_closure f cd capture_regs =
  let vt = fresh f in
  emit f "%s = &VT_%s" vt cd.cd_name;
  f.scalar_loads <- ("load " ^ vt ^ "+0 as i64") :: f.scalar_loads;
  let code = fresh f in
  emit f "%s = load %s+0 as i64" code vt;
  let supplied = empty_array_reg f in
  alloc_block f 247
    (code :: const_reg f (closinfo (List.length cd.cd_params))
     :: supplied :: capture_regs)

let validate_function_types ~display e params =
  let pts, rt = arrows e.exp_env (List.length params) e.exp_type in
  if List.length pts = List.length params then
    List.iter2
      (fun p t ->
        let _ =
          require_value p.p_loc
            (Printf.sprintf "parameter %s of %s" p.p_name display)
            e.exp_env t
        in
        ())
      params pts;
  let _ =
    require_value e.exp_loc (Printf.sprintf "the result of %s" display)
      e.exp_env rt
  in
  ()

(* Prepare a code definition from a syntactic function. Captures stay
   as idents here; the caller decides what register each one gets,
   which is what lets a recursive group backpatch its own closures. *)
let prepare_function ~self ~display e =
  let params, body = collect_params [] e in
  if params = [] then invalid_arg "prepare_function: not a function";
  validate_function_types ~display e params;
  register_code ~self ~display params body (free_of_function params body)

let capture_reg loc env id =
  match lookup env id with
  | Some (Reg r) -> r
  | None ->
      unsupported loc
        "value %s from an outer scope that is not in scope here"
        (Ident.name id)

let make_closure f env ~self ~display e =
  let cd = prepare_function ~self ~display e in
  emit_closure f cd (List.map (capture_reg e.exp_loc env) cd.cd_captures)

(* ---------- lazy: the three probed shapes ---------- *)

(* A lazy value is one of three things, exactly as the installed
   lazy.ml says and Obj probes confirmed shape by shape. A suspension
   is a tag-246 block of one word holding a unit closure. A forward
   is a tag-250 block of one word holding the computed value. And
   anything else except a float is the value itself, already forced,
   which is why Lazy.from_val [1] is physically the list. Forcing
   lives in the runtime (ocaml_lazy_force), because patterns,
   Lazy.force and Lazy.map all need the same blackholing dance.

   The keyword does not always build a suspension, and the cases
   where it does not are observable through is_val and physical
   equality, so I probed them rather than guessing. An identifier, a
   constant, a function and a constant constructor are already
   values: lazy x, lazy 3, lazy (fun y -> y) and lazy None all come
   out forced. Everything else suspends, a constructor with an
   argument and a polymorphic variant tag included, even when it
   looks just as constant. An already-computed value still needs a
   forward wrapper when its type does not rule out a float or a lazy
   at runtime, because a bare tag-253 block in a polymorphic array
   would be read as a float array element and a bare suspension
   would be forced by mistake. A type variable and an abstract type
   therefore wrap; a known list, record, variant or function type
   does not. *)
let lazy_already_value e =
  match e.exp_desc with
  | Texp_ident _ | Texp_constant _ | Texp_function _ -> true
  | Texp_construct (_, cstr, _) -> (
      match cstr.Types.cstr_tag with
      | Types.Cstr_constant _ | Types.Cstr_extension (_, true) -> true
      | _ -> false)
  | _ -> false

let rec lazy_needs_forward env t =
  let t = Ctype.expand_head env t in
  match Types.get_desc t with
  | Types.Tvar _ | Types.Tunivar _ -> true
  | Types.Tpoly (t, _) -> lazy_needs_forward env t
  | Types.Tconstr (p, _, _) ->
      if Path.same p Predef.path_float || Path.same p Predef.path_lazy_t then true
      else (
        match Env.find_type p env with
        | decl ->
            decl.Types.type_kind = Types.Type_abstract
            && decl.Types.type_manifest = None
        | exception Not_found -> true)
  | Types.Tobject _ | Types.Tpackage _ -> true
  | _ -> false

(* The thunk of a suspension is an ordinary code definition with one
   unit parameter, so captures, tail calls through the bounce buffer
   and the exception channel all come for free. *)
let prepare_lazy_thunk e =
  let params =
    [ { p_id = None; p_name = "unit"; p_loc = e.exp_loc; p_pat = None;
        p_default = None } ]
  in
  register_code ~self:None ~display:"lazy" params (Expr e) (free_vars e)

let rec all_arrows env t =
  match Types.get_desc (Ctype.expand_head env t) with
  | Types.Tarrow (Nolabel, a, b, _) ->
      let rest, r = all_arrows env b in
      (a :: rest, r)
  | _ -> ([], t)

(* A Stdlib primitive used as a value gets a real wrapper closure, so
   map String.length and fold (+) work like any other higher-order
   code. The wrapper body is a synthetic exact application, which
   means the one implementation of each primitive stays in gen_stdlib
   and an unsupported primitive still refuses by name. Each use
   builds a fresh closure, so String.length == String.length is
   false here where stock says true; RESULT records that. *)
(* Arity comes from the primitive, never from counting arrows in its
   instantiated type: !cell x y types ! as a three-arrow function
   when the cell holds a two-argument closure, and the extra
   arguments belong to the closure, not to !. *)
let stdlib_arity fn =
  let by_name =
    match fn.exp_desc with
    | Texp_ident (path, _, _) -> (
        match stdlib_name path, stdlib_module path with
        | Some (("+"|"-"|"*"|"/"|"mod"|"land"|"lor"|"lxor"|"lsl"|"asr"|"lsr"
                |"="|"<>"|"=="|"!="|"<"|"<="|">"|">="|"compare"|"min"|"max"
                |"+."|"-."|"*."|"/."|"**"|"atan2"|"hypot"|"copysign"
                |"mod_float"|"ldexp"
                |"&&"|"||"|"&"|"or"|"^"|":="|"@"|"|>"|"@@"|"^^")), _ -> Some 2
        | Some ("input" | "output" | "really_input" | "unsafe_really_input"
                | "output_substring"), _ -> Some 4
        | Some ("open_in_gen" | "open_out_gen"), _ -> Some 3
        | Some ("output_string" | "output_bytes" | "output_char"
                | "output_byte" | "output_binary_int" | "output_value"
                | "seek_in" | "seek_out" | "set_binary_mode_in"
                | "set_binary_mode_out" | "really_input_string"), _ -> Some 2
        | Some "flush", _ -> Some 1
        | None, Some ("Sys", ("rename" | "mkdir" | "signal" | "set_signal")) ->
            Some 2
        | None, Some ("LargeFile", ("seek_in" | "seek_out")) -> Some 2
        | None, Some ("Digest", "channel") -> Some 2
        | Some _, _ -> Some 1
        (* Bytes.create takes one argument and Array.create two;
           keying arity by name alone sent Bytes.create into the
           wrapper path and the compiler looped building wrappers. *)
        | None, Some ("Bytes", "create") -> Some 1
        | None, Some ("Digest", ("compare" | "equal")) -> Some 2
        | None, Some ("Digest", ("substring" | "subbytes")) -> Some 3
        | None, Some ("Digest", "output") -> Some 2
        | None, Some ("Fun", "protect") -> Some 2
        | None, Some ("Lazy", ("map"|"map_val")) -> Some 2
        | None, Some ("Fun", "id") -> Some 1
        | None, Some ("Fun", ("const"|"negate")) -> Some 2
        | None, Some ("Fun", "flip") -> Some 3
        | None, Some ("Gc", ("finalise" | "finalise_last")) -> Some 2
        (* Gc.get and Gc.set take one argument each; the name-keyed
           rows below would say two and three, and a one-argument
           use then looped building wrappers. *)
        | None, Some ("Gc", _) -> Some 1
        | None, Some (("Float"|"Int32"|"Int64"|"Nativeint"),
                      ("add"|"sub"|"mul"|"div"|"rem"|"logand"|"logor"|"logxor"
                       |"shift_left"|"shift_right"|"shift_right_logical"
                       |"compare"|"equal"|"min"|"max"|"min_num"|"max_num"
                       |"atan2"|"hypot"|"copysign"|"pow"|"fmod"|"ldexp"
                       |"unsigned_div"|"unsigned_rem"|"unsigned_compare")) ->
            Some 2
        | None, Some (_, ("get"|"make"|"create"|"init"|"append")) -> Some 2
        | None, Some (_, ("sub"|"sub_string"|"set"|"make_matrix"|"create_matrix")) -> Some 3
        | None, Some (_, "fill") -> Some 4
        | None, Some (_, ("blit"|"blit_string")) -> Some 5
        | None, Some _ -> Some 1
        | None, None -> None)
    | _ -> None
  in
  match by_name with
  | Some n -> n
  | None -> List.length (fst (all_arrows fn.exp_env fn.exp_type))

(* Module constants that are values, not functions. The values come
   from this compiler's own 4.14.1 Stdlib, so they cannot drift. *)
let stdlib_const m c =
  match m, c with
  | "Float", "nan" -> Some (`Float Float.nan)
  | "Float", "infinity" -> Some (`Float Float.infinity)
  | "Float", "neg_infinity" -> Some (`Float Float.neg_infinity)
  | "Float", "max_float" -> Some (`Float Float.max_float)
  | "Float", "min_float" -> Some (`Float Float.min_float)
  | "Float", "epsilon" -> Some (`Float Float.epsilon)
  | "Float", "zero" -> Some (`Float 0.)
  | "Float", "one" -> Some (`Float 1.)
  | "Float", "minus_one" -> Some (`Float (-1.))
  | "Float", "pi" -> Some (`Float Float.pi)
  | ("Int32"|"Int64"|"Nativeint"), ("zero"|"one"|"minus_one"|"max_int"|"min_int") ->
      let kind = match m with "Int32" -> 32 | "Int64" -> 64 | _ -> 65 in
      let n =
        match c, kind with
        | "zero", _ -> 0L
        | "one", _ -> 1L
        | "minus_one", _ -> -1L
        | "max_int", 32 -> 2147483647L
        | "min_int", 32 -> -2147483648L
        | "max_int", _ -> Int64.max_int
        | _ -> Int64.min_int
      in
      Some (`Sized (kind, n))
  | _ -> None

let stdlib_closure f fn =
  let pts, _rt = arrows fn.exp_env (stdlib_arity fn) fn.exp_type in
  if pts = [] then
    unsupported fn.exp_loc "this Stdlib value (not a function in this slice)";
  let ids = List.map (fun _ -> Ident.create_local "x") pts in
  let vd =
    match fn.exp_desc with
    | Texp_ident (_, _, vd) -> vd
    | _ -> invalid_arg "stdlib_closure: not an ident"
  in
  let arg_exprs =
    List.map2
      (fun id t ->
        { fn with
          exp_desc =
            Texp_ident
              (Path.Pident id, Location.mknoloc (Longident.Lident "x"), vd);
          exp_type = t })
      ids pts
  in
  let body_expr =
    { fn with
      exp_desc =
        Texp_apply (fn, List.map (fun e -> (Nolabel, Some e)) arg_exprs) }
  in
  let params =
    List.map
      (fun id ->
        { p_id = Some id; p_name = "x"; p_loc = fn.exp_loc; p_pat = None;
          p_default = None })
      ids
  in
  let cd =
    register_code ~self:None ~display:"stdlib" params (Expr body_expr) []
  in
  emit_closure f cd []


(* ---------- code generation ---------- *)


let case_tuple c = (c.c_lhs, c.c_guard, c.c_rhs)

let split_cases cases =
  let values = ref [] and exns = ref [] in
  List.iter
    (fun c ->
      let v, x = split_pat c.c_lhs in
      Option.iter (fun pat -> values := !values @ [ (pat, c.c_guard, c.c_rhs) ]) v;
      Option.iter (fun pat -> exns := !exns @ [ (pat, c.c_guard, c.c_rhs) ]) x)
    cases;
  (!values, !exns)

(* One row of the primitive table, defined with the table itself
   further down: arity, and how the primitive lowers from evaluated
   argument registers to a result register. *)
type prim_entry = {
  prim_arity : int;
  prim_gen : func -> env -> Location.t -> string list -> string;
}

(* sci warns past 2000 lines in one function and refuses past 5000,
   on purpose, and staying under it is the frontend's job rather
   than the backend's limit to raise. The mechanism is a line
   budget: every function counts what it emits, and once it is
   past the budget, a subexpression big enough to be worth a call
   moves into its own closure instead. The helper starts with a
   fresh budget, so a huge expression splits recursively, and a
   tail position bounces into the helper so constant stack
   survives. Patterns get the same treatment in gen_cases, where
   the remaining cases move out together, because a hundred small
   cases would otherwise grow the function on tests alone.
   Initialization splits by unit in compile, which is where the
   real offender was: sweep's main had reached 8896 lines while
   every runtime function sat under 400. *)
(* Mirror stores count toward the budget like any other line, and
   they add roughly a third to a function that touches the heap a
   lot, so the budget and the prediction below both tightened when
   the collector landed. The sweep found this the honest way: a
   function that fit at 1800 lines came back at 2242. *)
let line_budget = 700

(* sci warns past 2,000 and refuses past 5,000, and 2,000 is the
   rule here. The override exists for measuring a program the
   splitter cannot yet cut without pretending the reading is a
   pass; ococ's giant submodules were the case that earned it, and
   the chunker walks into nested structures now. *)
let fn_limit =
  match Sys.getenv_opt "OCAML_SA_FN_LIMIT" with
  | Some v -> int_of_string v
  | None -> 2000
(* Tightened again when the signal poll landed: every allocation now
   checks the pending flag, and sweep's outlined helper came back at
   2,038 lines under the old numbers. *)

(* Generation asks every expression how big it is before deciding
   whether to outline it, and the answer used to be a fresh walk of
   the whole subtree: 829,108 calls visiting 12.2 million nodes on
   ococ, quadratic in exactly the large expressions the question
   exists for. A subtree's weight never changes, so the walk below
   stops at each child expression and asks the table, which makes
   the whole unit linear. The count is the same count -- the
   iterator still decides what a child is, patterns included, and
   an unsafe shape anywhere below still answers 0 at the top --
   so every outlining decision, and therefore every generated
   byte, stays where it was. Keys are physical, because two
   identical subtrees are two expressions; the location only
   hashes. The table holds the unit's Typedtree alive, which the
   worker was holding anyway, and it dies with the worker. *)
module Expr_tbl = Hashtbl.Make (struct
  type t = expression
  let equal a b = a == b
  let hash e =
    let l = e.exp_loc in
    Hashtbl.hash
      (l.Location.loc_start.Lexing.pos_cnum,
       l.Location.loc_end.Lexing.pos_cnum)
end)

let expr_weight_tbl : (int * bool) Expr_tbl.t = Expr_tbl.create 4096

let rec expr_weight_pair e =
  match Expr_tbl.find_opt expr_weight_tbl e with
  | Some r -> r
  | None ->
      let n = ref 0 and unsafe = ref false in
      let it =
        { Tast_iterator.default_iterator with
          Tast_iterator.expr =
            (fun it x ->
              if x != e then begin
                let cn, cu = expr_weight_pair x in
                n := !n + cn;
                if cu then unsafe := true
              end
              else begin
                incr n;
                match x.exp_desc with
                (* A nested function or suspension is already its own
                   code definition; only building the closure lands here. *)
                | Texp_function _ | Texp_lazy _ -> ()
                | Texp_letmodule _ | Texp_pack _ -> unsafe := true
                | Texp_record { fields; _ } ->
                    (* Kept fields are not expressions, so the iterator
                       cannot see them, but generation pays for every
                       one: a load from the base, a store into the new
                       block, and the shadow mirrors around both. ococ's
                       Tui_app updates a state record over a hundred
                       fields wide inside match cases, each update
                       costing some four hundred lines while weighing
                       like the handful of overrides it spells, and the
                       cases helper came back at 2,011 instructions on
                       0.1.24 and a part helper at 2,353 on 0.1.48. The
                       field count is the weight the budget was missing;
                       overridden expressions still count through the
                       walk below. *)
                    n := !n + Array.length fields;
                    Tast_iterator.default_iterator.Tast_iterator.expr it x
                | Texp_open (od, _) ->
                    (match od.open_expr.mod_desc with
                     | Tmod_ident _ ->
                         Tast_iterator.default_iterator.Tast_iterator.expr it x
                     | _ -> unsafe := true)
                | _ -> Tast_iterator.default_iterator.Tast_iterator.expr it x
              end);
          Tast_iterator.pat =
            (fun it p ->
              incr n;
              Tast_iterator.default_iterator.Tast_iterator.pat it p) }
      in
      it.Tast_iterator.expr it e;
      count_add "weight-nodes" 1;
      let r = (!n, !unsafe) in
      Expr_tbl.add expr_weight_tbl e r;
      r

let expr_weight e =
  count_add "weight-calls" 1;
  let n, unsafe = expr_weight_pair e in
  if unsafe then 0 else n

(* How a match branch continues, here and in an outlined helper.
   The helper forms exist because gen_cases can move its remaining
   cases into another function, where the original result register
   and join label do not exist and a tail branch must bounce rather
   than call, or recursion through the helper would grow the stack. *)
type case_cont = {
  cc_branch : env -> expression -> unit;
  cc_rebranch : func -> env -> expression -> unit;
  cc_call : string -> string -> unit;
  cc_helper_call : func -> string -> string -> unit;
}

(* A string built entirely from literals is one literal. The target
   program embeds data snapshots as thousands of base64 lines under
   String.concat "", and generating that honestly cost roughly a
   closure and two consts per line: one module accounted for 285k
   lines of SA and 7.7k functions, which the backend then charges
   for by the function. Folding is semantics-preserving here rather
   than a shortcut, because every piece is a literal with no effect
   to order, and the result still allocates fresh at every
   evaluation through gen_string_literal, the same freshness the
   runtime concat would have produced. What a program could observe
   is the collector's allocation counters, which already count our
   representation rather than stock's. The shapes are String.concat
   over a literal list, ( ^ ) and String.cat, nested as the source
   likes; anything with a variable in it declines and generates
   normally. Both gen and gen_tail ask before outlining, or a
   snapshot in tail position would bounce into the vendored concat
   with the whole list still attached. *)
(* Pieces rather than finished strings, joined once at the end, so
   a long ( ^ ) chain does not recopy its own suffix at every link. *)
let rec const_string_pieces e =
  match e.exp_desc with
  | Texp_constant (Const_string (s, _, _)) -> Some [ s ]
  | Texp_apply (fn, args) -> (
      let args = List.map (fun (_, a) -> a) args in
      match (fn.exp_desc, args) with
      | Texp_ident (path, _, _), [ Some a; Some b ] -> (
          let path = canon_path path in
          match (stdlib_name path, stdlib_module path) with
          | Some "^", _
          | _, Some (("String" | "StringLabels"), "cat") -> (
              match (const_string_pieces a, const_string_pieces b) with
              | Some x, Some y -> Some (x @ y)
              | _ -> None)
          | _, Some (("String" | "StringLabels"), "concat") -> (
              match (const_string_pieces a, const_string_list b) with
              | Some sep, Some elements ->
                  let sep = String.concat "" sep in
                  let rec join = function
                    | [] -> []
                    | [ last ] -> last
                    | x :: rest -> x @ (sep :: join rest)
                  in
                  Some (join elements)
              | _ -> None)
          | _ -> None)
      | _ -> None)
  | _ -> None

and const_string_list e =
  let rec go acc e =
    match e.exp_desc with
    | Texp_construct (_, cstr, []) when cstr.Types.cstr_name = "[]" ->
        Some (List.rev acc)
    | Texp_construct (_, cstr, [ h; t ]) when cstr.Types.cstr_name = "::" -> (
        match const_string_pieces h with
        | Some s -> go (s :: acc) t
        | None -> None)
    | _ -> None
  in
  go [] e

let const_string e = Option.map (String.concat "") (const_string_pieces e)

(* Only an application can fold; a bare literal already has its
   own arm, and asking const_string about every expression would
   walk trees gen is about to walk anyway. *)
let folded_string e =
  match e.exp_desc with Texp_apply _ -> const_string e | _ -> None


(* Printf with a literal format, straight through. The generic
   path is the official CamlinternalFormat, and it earns its keep
   on %a, %t, %(%) and the hex floats, but a TUI frame
   asks it for "\027[38;2;%d;%d;%dm" a few hundred times and pays
   for all of it every time: the format tree itself is rebuilt as
   heap blocks at each call site, because the Typedtree spells it
   as constructors, then a closure per conversion walks it, an
   accumulator list collects the pieces, and a Buffer joins them.
   The profile put convert_int alone at 15% of a typing frame and
   one sprintf at 31 microseconds.

   So when the format is a literal tree made only of literal text,
   %d/%i/%u/%x/%X/%o with literal padding, %s, %b, %c, the C float
   conversions %f/%e/%E/%g/%G with literal padding and precision,
   and %!, and
   the call supplies exactly the arguments it wants, the compiler
   encodes the tree once into a specification string and the
   runtime's fmt_fast writes the whole result in one pass over one
   growing buffer. The encoding comes from the tree rather than
   the original spelling, because the type checker has already
   settled what %05s and %-05d mean (right and left padding, not
   zeros) and re-deriving that in the runtime would be a second
   place to get it wrong. Everything else -- %F and the hex floats,
   %S, %a, integer precision, argument padding or precision, the
   %#d underscore shape, a format
   that is not a literal, a partial application -- declines and
   generates through CamlinternalFormat exactly as before, so the
   format matrix still referees the hard shapes and this path only
   has to be right about the plain ones.

   A %! in the middle of a channel format also declines: stock
   flushes what came before it and buffers what comes after, and
   one string plus one flush cannot say that. In sprintf and
   bprintf a flush is a no-op in the official code, so it simply
   drops out of the specification. *)
type fast_printf = {
  fp_kind : string;
  fp_target : expression option;
  fp_spec : string;
  fp_flush : bool;
  fp_args : expression list;
}

let fast_format_spec e =
  let cstr e =
    match e.exp_desc with
    | Texp_construct (_, c, args) -> Some (c.Types.cstr_name, args)
    | _ -> None
  in
  let padding e =
    match cstr e with
    | Some ("No_padding", []) -> Some ('N', 0)
    | Some ("Lit_padding", [ ty; w ]) -> (
        match (cstr ty, w.exp_desc) with
        | Some (("Left" | "Right" | "Zeros") as t, []),
          Texp_constant (Const_int n) when n >= 0 ->
            Some ((if t = "Left" then 'L' else if t = "Right" then 'R' else 'Z'), n)
        | _ -> None)
    | _ -> None
  in
  let iconv e =
    match cstr e with
    | Some (("Int_d" | "Int_i"), []) -> Some "d-0"
    | Some (("Int_pd" | "Int_pi"), []) -> Some "d+0"
    | Some (("Int_sd" | "Int_si"), []) -> Some "ds0"
    | Some ("Int_x", []) -> Some "x-0"
    | Some ("Int_Cx", []) -> Some "x-1"
    | Some ("Int_X", []) -> Some "X-0"
    | Some ("Int_CX", []) -> Some "X-1"
    | Some ("Int_o", []) -> Some "o-0"
    | Some ("Int_Co", []) -> Some "o-1"
    | Some ("Int_u", []) -> Some "u-0"
    | _ -> None
  in
  match cstr e with
  | Some ("Format", [ fmt; _ ]) ->
      let buf = Buffer.create 64 in
      let nargs = ref 0 in
      let flush = ref false and flush_mid = ref false in
      let rec walk e =
        match cstr e with
        | Some ("End_of_format", []) -> true
        | Some ("Flush", [ rest ]) ->
            flush := true;
            walk rest
        | Some (name, args) ->
            (* Anything real after a flush makes that flush a
               middle one, which the caller may or may not accept. *)
            if !flush then flush_mid := true;
            (match (name, args) with
             | "String_literal", [ s; rest ] -> (
                 match s.exp_desc with
                 | Texp_constant (Const_string (text, _, _)) ->
                     Printf.bprintf buf "L%d;" (String.length text);
                     Buffer.add_string buf text;
                     walk rest
                 | _ -> false)
             | "Char_literal", [ c; rest ] -> (
                 match c.exp_desc with
                 | Texp_constant (Const_char ch) ->
                     Buffer.add_string buf "L1;";
                     Buffer.add_char buf ch;
                     walk rest
                 | _ -> false)
             | "Int", [ conv; pad; prec; rest ] -> (
                 match (iconv conv, padding pad, cstr prec) with
                 | Some c, Some (ty, w), Some ("No_precision", []) ->
                     Printf.bprintf buf "I%s%c%d;" c ty w;
                     incr nargs;
                     walk rest
                 | _ -> false)
             | "String", [ pad; rest ] -> (
                 match padding pad with
                 | Some (ty, w) ->
                     Printf.bprintf buf "S%c%d;" ty w;
                     incr nargs;
                     walk rest
                 | None -> false)
             | "Bool", [ pad; rest ] -> (
                 match padding pad with
                 | Some (ty, w) ->
                     Printf.bprintf buf "B%c%d;" ty w;
                     incr nargs;
                     walk rest
                 | None -> false)
             | "Char", [ rest ] ->
                 Buffer.add_char buf 'C';
                 incr nargs;
                 walk rest
             | "Float", [ conv; pad; prec; rest ] -> (
                 (* The C conversions only. %F adds a dot and renames
                    the specials, %h/%H/%#F are hexadecimal, and
                    none of them is what a program serializing data
                    asks for a few thousand times; they keep the
                    generic path. The hash flag never reaches the
                    tree for these kinds -- compute_float_conv drops
                    it -- so the tree is the whole story, precision
                    included: absent means six, and a stated one
                    goes through abs the way format_of_fconv does. *)
                 let fconv =
                   match conv.exp_desc with
                   | Texp_tuple [ flag; kind ] -> (
                       match (cstr flag, cstr kind) with
                       | Some (("Float_flag_" | "Float_flag_p"
                               | "Float_flag_s") as fl, []),
                         Some (("Float_f" | "Float_e" | "Float_E"
                               | "Float_g" | "Float_G") as k, []) ->
                           Some
                             ( k.[6],
                               if fl = "Float_flag_p" then '+'
                               else if fl = "Float_flag_s" then 's'
                               else '-' )
                       | _ -> None)
                   | _ -> None
                 in
                 let prec =
                   match cstr prec with
                   | Some ("No_precision", []) -> Some 6
                   | Some ("Lit_precision", [ n ]) -> (
                       match n.exp_desc with
                       | Texp_constant (Const_int n) -> Some (abs n)
                       | _ -> None)
                   | _ -> None
                 in
                 match (fconv, padding pad, prec) with
                 | Some (k, signc), Some (ty, w), Some pr ->
                     Printf.bprintf buf "F%c%c%c%d;%d;" k signc ty w pr;
                     incr nargs;
                     walk rest
                 | _ -> false)
             | _ -> false)
        | None -> false
      in
      if walk fmt then Some (Buffer.contents buf, !nargs, !flush, !flush_mid)
      else None
  | _ -> None

let fast_printf_plan fn args =
  match fn.exp_desc with
  | Texp_ident (path, _, _) -> (
      match stdlib_module (canon_path path) with
      | Some ("Printf", (("sprintf" | "printf" | "eprintf" | "fprintf"
                          | "bprintf") as kind)) ->
          let target, rest =
            match (kind, args) with
            | ("fprintf" | "bprintf"), t :: rest -> (Some t, rest)
            | _ -> (None, args)
          in
          (match rest with
           | fmt :: conv -> (
               match fast_format_spec fmt with
               | Some (spec, n, flush, mid)
                 when n = List.length conv
                      && (not mid
                          || kind = "sprintf" || kind = "bprintf")
                      && (kind <> "bprintf"
                          || List.mem_assoc "Buffer" !unit_modules) ->
                   Some { fp_kind = kind; fp_target = target;
                          fp_spec = spec; fp_flush = flush && not mid;
                          fp_args = conv }
               | _ -> None)
           | [] -> None)
      | _ -> None)
  | _ -> None

let rec gen f (env : env) e : string =
  match folded_string e with
  | Some s ->
      f.fresh_root <- false;
      gen_string_fresh f s
  | None -> gen_unfolded f env e

and gen_unfolded f (env : env) e : string =
  let root = f.fresh_root in
  f.fresh_root <- false;
  let w = expr_weight e in
  (* The prediction matters as much as the budget: a long
     arithmetic chain descends to its leaves before it emits
     anything, so a budget-only check never sees a large
     subexpression again once the lines start coming. The root
     expression itself never outlines, or the helper would just
     outline itself forever. *)
  let deep =
    match e.exp_desc with
    | Texp_apply _ | Texp_construct _ | Texp_tuple _ | Texp_array _
    | Texp_record _ -> true
    | _ -> false
  in
  if w >= 16 && (f.lines > line_budget || (deep && not root && f.lines + w * 6 > 1500)) then
    match outline_expr f env e with
    | Some r -> r
    | None -> gen_here f env e
  else gen_here f env e

and gen_here f (env : env) e : string =
  let e = canon_ident e in
  let loc = e.exp_loc in
  match e.exp_desc with
  | Texp_constant (Const_int n) -> imm_reg f (Int64.of_int n)
  | Texp_constant (Const_char c) -> imm_reg f (Int64.of_int (Char.code c))
  | Texp_constant (Const_string (str, _, _)) -> gen_string_literal f str
  | Texp_constant (Const_float lit) ->
      (* The official frontend kept the spelling; float_of_string on
         it here is the same 4.14.1 parser, so the bits are exactly
         the stock ones. One box per spelling matches stock
         bytecode physical equality, probed the same way as the
         string literal above. *)
      gen_float_literal f (Int64.bits_of_float (float_of_string lit))
  | Texp_constant (Const_int32 n) ->
      gen_sized_literal f 32 (Int64.of_int32 n)
  | Texp_constant (Const_int64 n) ->
      gen_sized_literal f 64 n
  | Texp_constant (Const_nativeint n) ->
      gen_sized_literal f 65 (Int64.of_nativeint n)
  | Texp_construct (_, cstr, args) -> (
      match cstr.Types.cstr_tag with
      | Types.Cstr_constant i -> imm_reg f (Int64.of_int i)
      | Types.Cstr_unboxed -> (
          match args with
          | [ a ] -> gen f env a
          | _ -> unsupported loc "unboxed constructor %s" cstr.Types.cstr_name)
      | Types.Cstr_extension (path, constant) ->
          let id = exn_id_of_path f env loc path in
          if constant then id
          else if cstr.Types.cstr_inlined <> None then
            (* An inlined record under an exception: the fields sit
               in the exception block itself, after the identifier. *)
            (match args with
             | [ { exp_desc = Texp_record { fields; _ }; _ } ] ->
                 let overrides =
                   List.fold_left
                     (fun acc (lbl, def) ->
                       match def with
                       | Overridden (_, e) -> (lbl.Types.lbl_pos, gen f env e) :: acc
                       | Kept _ -> acc)
                     [] (List.rev (Array.to_list fields))
                 in
                 alloc_block f 0
                   (id
                    :: List.map
                         (fun (lbl, _) -> List.assoc lbl.Types.lbl_pos overrides)
                         (Array.to_list fields))
             | _ -> unsupported loc "inlined record exception %s" cstr.Types.cstr_name)
          else begin
            List.iter
              (fun a ->
                let _ = require_value a.exp_loc "an exception field" a.exp_env a.exp_type in ())
              args;
            alloc_block f 0 (id :: gen_right_to_left gen f env args)
          end
      | Types.Cstr_block tag ->
          if cstr.Types.cstr_inlined <> None then
            (* The one argument is a record expression carrying the
               inlined representation; gen_record reads its tag. *)
            (match args with
             | [ a ] -> gen f env a
             | _ -> unsupported loc "inlined record constructor %s" cstr.Types.cstr_name)
          else begin
            List.iter
              (fun a ->
                let _ = require_value a.exp_loc "a constructor field" a.exp_env a.exp_type in ())
              args;
            let fields = gen_right_to_left gen f env args in
            alloc_block f tag fields
          end)
  | Texp_ident (path, _, _) -> (
      match path with
      | Path.Pident id -> (
          match lookup env id with
          | Some (Reg r) -> r
          | None ->
              unsupported loc
                "value %s from an outer scope that is not in scope here"
                (Ident.name id))
      | _ -> (
          match stdlib_name path with
          | Some "max_int" -> imm_reg f 4611686018427387903L
          | Some "min_int" -> imm_reg f (-4611686018427387904L)
          | Some ("nan"|"infinity"|"neg_infinity"|"max_float"|"min_float"
                  |"epsilon_float" as c) ->
              box_float f
                (float_bits_reg f
                   (match c with
                    | "nan" -> nan
                    | "infinity" -> infinity
                    | "neg_infinity" -> neg_infinity
                    | "max_float" -> max_float
                    | "min_float" -> min_float
                    | _ -> epsilon_float))
          | Some ("stdin" | "stdout" | "stderr" as c) ->
              runtime_value f loc c
          | Some _ -> stdlib_closure f e
          | None -> (
              match stdlib_module path with
              | Some (m, c) when stdlib_const m c <> None ->
                  (match stdlib_const m c with
                   | Some (`Float x) -> box_float f (float_bits_reg f x)
                   | Some (`Sized (k, n)) -> box_sized f k (const_reg f n)
                   | None -> assert false)
              | Some ("Sys", "backend_type") ->
                  (* Other "ocaml-sa", honestly: the vendored List
                     reads this to pick its init threshold, and the
                     small-stack branch is the true one for us. A
                     program that prints it sees the difference from
                     stock Native, which RESULT records. *)
                  alloc_block f 0 [ gen_string_literal f "ocaml-sa" ]
              | Some ("Sys", "word_size") -> imm_reg f 64L
              | Some ("Sys", "int_size") -> imm_reg f 63L
              | Some ("Sys", "max_array_length") ->
                  imm_reg f 18014398509481983L
              | Some ("Sys", "max_string_length") ->
                  imm_reg f 144115188075855863L
              | Some ("Sys", "big_endian") -> imm_reg f 0L
              | Some ("Sys", "argv") -> runtime_value f loc "sys_argv"
              | Some ("Sys", "executable_name") ->
                  runtime_value f loc "sys_executable_name"
              | Some ("Sys", "interactive") ->
                  runtime_value f loc "sys_interactive"
              | Some ("Sys", "os_type") -> gen_string_literal f "Unix"
              | Some ("Sys", "unix") -> imm_reg f 1L
              | Some ("Sys", ("win32" | "cygwin" | "development_version")) ->
                  imm_reg f 0L
              | Some ("Sys", "max_floatarray_length") ->
                  imm_reg f 18014398509481983L
              | Some ("Sys", "ocaml_version") ->
                  gen_string_literal f "4.14.1"
              | Some ("Sys", "ocaml_release") ->
                  alloc_block f 0
                    [ imm_reg f 4L; imm_reg f 14L; imm_reg f 1L; imm_reg f 0L ]
              | Some ("Sys",
                      ("sigabrt"|"sigalrm"|"sigfpe"|"sighup"|"sigill"|"sigint"
                       |"sigkill"|"sigpipe"|"sigquit"|"sigsegv"|"sigterm"
                       |"sigusr1"|"sigusr2"|"sigchld"|"sigcont"|"sigstop"
                       |"sigtstp"|"sigttin"|"sigttou"|"sigvtalrm"|"sigprof"
                       |"sigbus"|"sigpoll"|"sigsys"|"sigtrap"|"sigurg"
                       |"sigxcpu"|"sigxfsz" as sg)) ->
                  (* The abstract negative numbers sys.ml declares,
                     in order. Handlers refuse by name below, but the
                     constants themselves are stock's. *)
                  let names =
                    [ "sigabrt"; "sigalrm"; "sigfpe"; "sighup"; "sigill";
                      "sigint"; "sigkill"; "sigpipe"; "sigquit"; "sigsegv";
                      "sigterm"; "sigusr1"; "sigusr2"; "sigchld"; "sigcont";
                      "sigstop"; "sigtstp"; "sigttin"; "sigttou"; "sigvtalrm";
                      "sigprof"; "sigbus"; "sigpoll"; "sigsys"; "sigtrap";
                      "sigurg"; "sigxcpu"; "sigxfsz" ]
                  in
                  let rec idx i = function
                    | x :: _ when x = sg -> i
                    | _ :: r -> idx (i + 1) r
                    | [] -> 0
                  in
                  imm_reg f (Int64.of_int (-(idx 1 names)))
              | Some ("Nativeint", "size") -> imm_reg f 64L
              | Some ("Int32", "size") -> imm_reg f 32L
              | Some ("Int64", "size") -> imm_reg f 64L
              | Some (m, c) when vendored_unit_name m <> None -> (
                  match
                    (match vendored_unit_name m with
                     | Some unit ->
                         Option.bind (unit_table unit)
                           (fun t -> value_locn c t)
                     | None -> None)
                  with
                  | Some l -> load_locn f env loc l
                  | None ->
                      unsupported loc
                        "Stdlib.%s.%s (the vendored %s unit has no such \
                         value; the stock signature promises it, so this \
                         is our gap, not yours)"
                        m c m)
              | Some _ -> stdlib_closure f e
              | None -> (
                  match entry_of_path path with
                  | Some (l, _) -> load_locn f env loc l
                  | None -> (
                      match qualified path with
                      | Some (("Unix" | "UnixLabels") :: rest)
                        when vendored_mem "Unix" ->
                          (* Saying the module is not in the compilation
                             would be a lie here: the unit is in, the
                             value is not, and the reason is a backend
                             exit that does not exist. *)
                          unsupported loc
                            "Unix.%s (the Unix unit is in this \
                             compilation, but this value is not: the \
                             ocaml-sci backend has no exit for it yet. \
                             Datagrams, interval timers, signal masks, \
                             memory mapping and uid changes are the \
                             families still missing, and each one is \
                             named in docs/UNIX-BEAR.md)"
                            (String.concat "." rest)
                      | _ ->
                          unsupported loc
                            "qualified name %s (its module is not part \
                             of this compilation; external libraries \
                             are not linked yet)"
                            (Path.name path))))))
  | Texp_let (rec_flag, bindings, body) ->
      gen f (gen_bindings f env rec_flag bindings) body
  | Texp_ifthenelse (cond, then_e, else_e) ->
      let c = untag f (gen f env cond) in
      let r = fresh f in
      let lt = fresh_label f "THEN" in
      let le = fresh_label f "ELSE" in
      let lj = fresh_label f "JOIN" in
      emit f "br %s -> %s, %s" c lt le;
      label f lt;
      let a = gen f env then_e in
      emit f "%s = add %s, 0" r a;
      emit f "jmp %s" lj;
      label f le;
      let b = match else_e with Some e -> gen f env e | None -> unit_reg f in
      emit f "%s = add %s, 0" r b;
      emit f "jmp %s" lj;
      label f lj;
      r
  | Texp_match (scrut, cases, _) ->
      let _ =
        require_value scrut.exp_loc "a match scrutinee" scrut.exp_env scrut.exp_type
      in
      let values, exns = split_cases cases in
      let r = fresh f in
      let lj = fresh_label f "MJOIN" in
      let cont = value_cont f r lj in
      (match exns with
       | [] ->
           let s = gen f env scrut in
           gen_cases f env s values ~cont
             ~fallthrough:(fun g _ -> raise_loc_exn g "Match_failure" loc)
       | _ ->
           let lh = fresh_label f "MHANDLER" in
           let saved = f.handler in
           f.handler <- Some lh;
           let s = gen f env scrut in
           f.handler <- saved;
           gen_cases f env s values ~cont
             ~fallthrough:(fun g _ -> raise_loc_exn g "Match_failure" loc);
           emit_handler f env lh exns ~cont);
      label f lj;
      r
  | Texp_sequence (a, b) ->
      let _ = gen f env a in
      gen f env b
  | Texp_while (cond, body) ->
      let lc = fresh_label f "WCOND" in
      let lb = fresh_label f "WBODY" in
      let le = fresh_label f "WEND" in
      emit f "jmp %s" lc;
      label f lc;
      let c = untag f (gen f env cond) in
      emit f "br %s -> %s, %s" c lb le;
      label f lb;
      let _ = gen f env body in
      emit_tick f;
      emit f "jmp %s" lc;
      label f le;
      unit_reg f
  | Texp_for (id, _, lo, hi, dir, body) ->
      (* Bounds evaluate once, in order. The loop tests equality
         before stepping, so a loop ending at max_int cannot wrap
         around and run forever. *)
      let lo_r = gen f env lo in
      let hi_r = gen f env hi in
      let i = rename (Ident.name id) in
      let lim = fresh f in
      emit f "%s = add %s, 0" i lo_r;
      emit f "%s = add %s, 0" lim hi_r;
      let lc = fresh_label f "FCOND" in
      let lb = fresh_label f "FBODY" in
      let le = fresh_label f "FEND" in
      let ls = fresh_label f "FSTEP" in
      emit f "jmp %s" lc;
      label f lc;
      let c = fresh f in
      emit f "%s = %s %s, %s" c (match dir with Upto -> "sle" | Downto -> "sge") i lim;
      emit f "br %s -> %s, %s" c lb le;
      label f lb;
      let _ = gen f ((id, Reg i) :: env) body in
      let done_ = fresh f in
      emit f "%s = eq %s, %s" done_ i lim;
      emit f "br %s -> %s, %s" done_ le ls;
      label f ls;
      let n = fresh f in
      emit f "%s = %s %s, 2" n (match dir with Upto -> "add" | Downto -> "sub") i;
      emit f "%s = add %s, 0" i n;
      emit_tick f;
      emit f "jmp %s" lc;
      label f le;
      unit_reg f
  | Texp_assert e ->
      let c = untag f (gen f env e) in
      let lo = fresh_label f "AOK" in
      let lp = fresh_label f "AFAIL" in
      emit f "br %s -> %s, %s" c lo lp;
      label f lp;
      raise_loc_exn f "Assert_failure" loc;
      label f lo;
      unit_reg f
  | Texp_open (od, e) -> (
      match od.open_expr.mod_desc with
      | Tmod_ident _ -> gen f env e
      | _ ->
          let env, src =
            gen_module_expr f env ~prefix:None ~mode:Runtime od.open_expr
          in
          let env, _ =
            bind_signature f env Runtime loc od.open_expr.mod_env src
              od.open_bound_items
          in
          gen f env e)
  | Texp_apply (fn, args) -> gen_apply f env loc (canon_ident fn) args
  | Texp_function _ -> make_closure f env ~self:None ~display:"fun" e
  | Texp_tuple exprs ->
      List.iter
        (fun a ->
          let _ = require_value a.exp_loc "a tuple component" a.exp_env a.exp_type in ())
        exprs;
      alloc_block f 0 (gen_right_to_left gen f env exprs)
  | Texp_record { fields; representation; extended_expression } -> (
      match representation with
      | Types.Record_extension _ ->
          unsupported loc "extension record outside its constructor"
      | Types.Record_unboxed _ -> (
          match Array.to_list fields with
          | [ (_, Overridden (_, e)) ] -> gen f env e
          | _ -> (
              match extended_expression with
              | Some r -> gen f env r
              | None -> unsupported loc "unboxed record shape"))
      | Types.Record_regular | Types.Record_inlined _ | Types.Record_float ->
          (* An all-float record is tag 254 with the doubles unboxed
             in the block, probed; a mixed record keeps boxed float
             fields in a tag-0 block. Kept fields of an extended
             float record are already bit patterns. *)
          let is_float = representation = Types.Record_float in
          let tag =
            match representation with
            | Types.Record_inlined t -> t
            | Types.Record_float -> 254
            | _ -> 0
          in
          (* Overrides evaluate right to left, then the extended
             record itself, which matches the 4.14.1 probe. *)
          let overrides =
            List.fold_left
              (fun acc (lbl, def) ->
                match def with
                | Overridden (_, e) ->
                    let v = gen f env e in
                    (lbl.Types.lbl_pos,
                     if is_float then unbox_float f v else v) :: acc
                | Kept _ -> acc)
              [] (List.rev (Array.to_list fields))
          in
          let base = Option.map (gen f env) extended_expression in
          let values =
            Array.to_list fields
            |> List.map (fun (lbl, def) ->
                   match def with
                   | Overridden _ -> List.assoc lbl.Types.lbl_pos overrides
                   | Kept _ -> (
                       match base with
                       | Some r ->
                           let v = fresh f in
                           emit f "%s = load %s+%d as i64" v r (8 * lbl.Types.lbl_pos);
                           v
                       | None -> unsupported loc "kept field without a record to extend"))
          in
          alloc_block f tag values)
  | Texp_field (r, _, lbl) -> (
      match lbl.Types.lbl_repres with
      | Types.Record_unboxed _ -> gen f env r
      | Types.Record_float ->
          let p = gen f env r in
          let v = fresh f in
          emit f "%s = load %s+%d as i64" v p (8 * lbl.Types.lbl_pos);
          box_float f v
      | _ ->
          let p = gen f env r in
          let v = fresh f in
          emit f "%s = load %s+%d as i64" v p (8 * lbl.Types.lbl_pos);
          v)
  | Texp_setfield (r, _, lbl, e) ->
      (* The value evaluates before the target, as in 4.14.1. *)
      let v = gen f env e in
      let v =
        if lbl.Types.lbl_repres = Types.Record_float then unbox_float f v
        else v
      in
      let p = gen f env r in
      emit f "store %s+%d, %s as i64" p (8 * lbl.Types.lbl_pos) v;
      unit_reg f
  | Texp_try (body, cases) ->
      let r = fresh f in
      let lj = fresh_label f "TJOIN" in
      let lh = fresh_label f "HANDLER" in
      let saved = f.handler in
      f.handler <- Some lh;
      let v = gen f env body in
      f.handler <- saved;
      emit f "%s = add %s, 0" r v;
      emit f "jmp %s" lj;
      emit_handler f env lh (List.map case_tuple cases)
        ~cont:(value_cont f r lj);
      label f lj;
      r
  | Texp_array exprs ->
      let _ = require_value loc "an array literal" e.exp_env e.exp_type in
      List.iter
        (fun a ->
          let _ = require_value a.exp_loc "an array element" a.exp_env a.exp_type in ())
        exprs;
      (* Elements evaluate right to left, probed like every other
         constructor. The empty literal is the shared [||], because
         stock says [||] == [||]. *)
      (match exprs with
       | [] -> empty_array_reg f
       | _ ->
           (* Even [|x|] with x a type variable is a float array at
              runtime when x turns out to be a float, probed, so the
              tag decision belongs to the runtime and not to the
              static type. *)
           let items = List.mapi (fun i e -> (i, e)) exprs in
           let a =
             if array_leaf items then
               alloc_block f 0 (gen_right_to_left gen f env exprs)
             else begin
               let a = fresh f in
               emit f "%s = call @ocaml_alloc(%d, 0)" a
                 (List.length exprs);
               gen_array_fill f env a items
             end
           in
           let r = fresh f in
           emit f "%s = call @ocaml_array_maybe_float(%s)" r a;
           r)
  | Texp_lazy inner ->
      let _ =
        require_value inner.exp_loc "a lazy computation" inner.exp_env
          inner.exp_type
      in
      if lazy_already_value inner then begin
        let v = gen f env inner in
        if lazy_needs_forward inner.exp_env inner.exp_type then
          alloc_block f 250 [ v ]
        else v
      end else begin
        let cd = prepare_lazy_thunk inner in
        let clos =
          emit_closure f cd (List.map (capture_reg loc env) cd.cd_captures)
        in
        alloc_block f 246 [ clos ]
      end
  | Texp_object _ -> unsupported loc "object"
  | Texp_new _ -> unsupported loc "new"
  | Texp_send _ -> unsupported loc "method call"
  | Texp_override _ -> unsupported loc "object override"
  | Texp_letmodule (id, _, _, me, body) -> (
      match stdlib_alias_of_module me with
      | Some target ->
          (* No block exists to build; the alias is a path fact, and
             uses in the body canonicalize to the Stdlib module. *)
          (match id with
           | Some id ->
               stdlib_alias_idents := (id, target) :: !stdlib_alias_idents
           | None -> ());
          gen f env body
      | None ->
          (* A local module is a block bound to its identifier, built
             at every evaluation, which is the whole point of writing
             one inside a function. *)
          let env, m =
            gen_module_expr f env ~prefix:None ~mode:Runtime me
          in
          let env, m =
            bind_module f env Runtime loc id me.mod_type me.mod_env m
          in
          (match id with
           | Some id -> module_idents := (id, m) :: !module_idents
           | None -> ());
          gen f env body)
  | Texp_letexception (ec, body) ->
      gen f (gen_exception_decl f env ec) body
  | Texp_pack me ->
      (* A first-class module is the block its package signature
         promises, and unpacking anchors that same block under a
         name again. Nothing else is needed, because the signature
         was the layout all along. *)
      let env, m = gen_module_expr f env ~prefix:None ~mode:Runtime me in
      let lay =
        match Types.get_desc (Ctype.expand_head e.exp_env e.exp_type) with
        | Types.Tpackage (path, _) -> (
            match (Env.find_modtype path e.exp_env).Types.mtd_type with
            | Some mty -> layout_of loc e.exp_env mty
            | None -> LSignature [])
        | _ -> layout_of loc me.mod_env me.mod_type
      in
      materialize f env loc m lay
  | Texp_letop { let_; ands; param; body; partial } ->
      (* Binding operators, in the shape stock's own lambda shows
         (-dlambda, probed): the bound expressions evaluate left to
         right, each and operator combines the running value with
         the next expression as soon as that expression lands, and
         the let operator finally takes the combined value and a
         closure over the body pattern. Ordinary application would
         get this wrong, because arguments there evaluate right to
         left, so the order is spelled out here and only the pieces
         are shared: the operator is an identifier like any other,
         which is what lets a local a local alias of Result.bind, a
         module's operator and a Stdlib wrapper all land on the
         same path, and the body is a syntactic function, so
         captures, patterns, Match_failure timing and tail calls
         keep their one implementation. ococ writes the star operator 739 times,
         all Result.bind, and the corpus locks the order with
         prints rather than trusting this paragraph. *)
      let op_expr bop =
        { e with
          exp_desc =
            Texp_ident
              ( bop.bop_op_path,
                { Location.txt = Longident.Lident bop.bop_op_name.Location.txt;
                  loc = bop.bop_op_name.Location.loc },
                bop.bop_op_val );
          exp_loc = bop.bop_loc; exp_extra = [];
          exp_type = bop.bop_op_type; exp_attributes = [] }
      in
      let combined =
        List.fold_left
          (fun left bop ->
            let right = gen f env bop.bop_exp in
            apply_regs f (gen f env (op_expr bop)) [ left; right ])
          (gen f env let_.bop_exp) ands
      in
      let fn_type =
        match arrows e.exp_env 2 let_.bop_op_type with
        | [ _; t ], _ -> t
        | _ -> e.exp_type
      in
      let closure =
        make_closure f env ~self:None ~display:"letop"
          { e with
            exp_desc =
              Texp_function
                { arg_label = Nolabel; param; cases = [ body ]; partial };
            exp_extra = []; exp_type = fn_type; exp_attributes = [] }
      in
      apply_regs f (gen f env (op_expr let_)) [ combined; closure ]
  | Texp_unreachable -> unsupported loc "unreachable"
  | Texp_variant (label, arg) -> (
      (* See the pattern side for the shape and the hash source. A
         coercion needs no code at all: the type checker leaves it
         in exp_extra, this walk ignores extras, and the probe said
         stock coercion is physical identity, so ignoring it is
         the semantics rather than a shortcut. The argument
         evaluates before the block exists, and every evaluation
         allocates fresh, as stock physical equality demands. *)
      let h = Int64.of_int (Btype.hash_variant label) in
      match arg with
      | None -> imm_reg f h
      | Some a ->
          let _ = require_value a.exp_loc "a polymorphic variant argument"
                    a.exp_env a.exp_type in
          let v = gen f env a in
          alloc_block f 0 [ imm_reg f h; v ])
  | Texp_instvar _ | Texp_setinstvar _ -> unsupported loc "instance variable"
  | Texp_extension_constructor _ -> unsupported loc "extension constructor"

and gen_cases f env scrut cases ~cont ~fallthrough =
  match cases with
  | [] -> fallthrough f scrut
  | _ when f.lines > line_budget && List.length cases >= 4 -> (
      (* The remaining cases move out together. Captures are what
         the guards, bodies and exception patterns mention beyond
         their own bindings; the scrutinee travels as the argument,
         so falling off the end can still re-raise the very same
         exception value. *)
      let caps =
        List.concat_map
          (fun (pat, guard, rhs) ->
            let bound = pat_ids pat in
            (pat_exn_ids pat
             @ List.concat_map free_vars (Option.to_list guard @ [ rhs ]))
            |> List.filter (fun id ->
                   not (List.exists (Ident.same id) bound)))
          cases
        |> List.fold_left
             (fun a id ->
               if List.exists (Ident.same id) a then a else a @ [ id ])
             []
      in
      if List.exists (fun id -> lookup env id = None) caps then
        gen_cases_here f env scrut cases ~cont ~fallthrough
      else
        let sid = Ident.create_local "scrut" in
        let params =
          [ { p_id = Some sid; p_name = "scrut";
              p_loc = (let pat, _, _ = List.hd cases in pat.pat_loc);
              p_pat = None; p_default = None } ]
        in
        let body g genv regs =
          gen_cases g genv (List.hd regs) cases
            ~cont:{ cont with cc_branch = cont.cc_rebranch g;
                              cc_call = cont.cc_helper_call g }
            ~fallthrough
        in
        let cd =
          register_code ~self:None ~display:"cases" params (Custom body) caps
        in
        cont.cc_call
          (emit_closure f cd
             (List.map (capture_reg (let pat, _, _ = List.hd cases in pat.pat_loc) env) caps))
          scrut)
  | _ -> gen_cases_here f env scrut cases ~cont ~fallthrough

and gen_cases_here f env scrut cases ~cont ~fallthrough =
  match cases with
  | [] -> fallthrough f scrut
  | (pat, guard, rhs) :: rest ->
      let lnext = fresh_label f "NEXT" in
      let bs = gen_pat f env scrut pat ~lfail:lnext in
      let env' = bind_pat f env bs in
      (match guard with
       | None -> cont.cc_branch env' rhs
       | Some g ->
           let c = untag f (gen f env' g) in
           let lbody = fresh_label f "GUARD" in
           emit f "br %s -> %s, %s" c lbody lnext;
           label f lbody;
           cont.cc_branch env' rhs);
      (* A case nothing can fall out of ends the match. Pattern
         failure is a branch to [lnext] and so is a false guard, so
         a [lnext] no branch named means this case always runs;
         when its body also ends in a terminator, which the emitter
         is asked rather than told, the cases after it and the
         fallthrough raise are code no path reaches. ococ carried
         6,116 such labels, most of them the last case of a match
         whose pattern cannot fail, each with a whole Match_failure
         block behind it -- string, block, exception check and all.
         The type checker already calls those cases unused; this
         only stops paying for them, and it decides from the
         branches this function actually emitted, so a pattern
         shape that grows a test later keeps its successors. *)
      if label_referenced f lnext || f.tail <> `Term then begin
        label f lnext;
        gen_cases f env scrut rest ~cont ~fallthrough
      end

(* The handler half of a try, or of a match with exception cases.
   The pending flag clears before any case runs, so a guard or a body
   that raises travels to the outer handler, and falling off the end
   re-raises the original exception value untouched. *)
and emit_handler f env lhandler cases ~cont =
  label f lhandler;
  emit f "store %s+%d, 0 as i64" f.bounce exn_flag_off;
  let exn = fresh f in
  emit f "%s = load %s+%d as i64" exn f.bounce exn_val_off;
  gen_cases f env exn cases ~cont
    ~fallthrough:(fun g s -> raise_value g s)


(* A declaration binds the identifier like any other value. A fresh
   block at every evaluation is the whole semantics of a local
   exception: two evaluations of the same [let exception] must not
   catch each other, and the runtime counter keeps even structural
   comparison honest. A rebind aliases the original identifier, so
   raising one name and catching the other works. Top-level names
   carry the module, as stock prints them; the caller decides the
   display name through the global below. *)
and gen_exception_decl ?display f env ec =
  let r =
    match ec.ext_kind with
    | Text_rebind (path, _) -> exn_id_of_path f env ec.ext_loc path
    | Text_decl _ ->
        let name = Option.value display ~default:ec.ext_name.txt in
        make_exn_id f name None
  in
  let v = rename (Ident.name ec.ext_id) in
  emit f "%s = add %s, 0" v r;
  (ec.ext_id, Reg v) :: env

and gen_binding f rhs_env acc vb =
  let pat = vb.vb_pat in
  match pat.pat_desc with
  | Tpat_var (id, _) ->
      (* A named syntactic function keeps its name and identity, so
         the code generator can still recognise a self tail call. *)
      let r =
        match vb.vb_expr.exp_desc with
        | Texp_function _ ->
            make_closure f rhs_env ~self:(Some id)
              ~display:(Ident.name id) vb.vb_expr
        | _ -> gen f rhs_env vb.vb_expr
      in
      let _ =
        require_value pat.pat_loc "a let binding" pat.pat_env pat.pat_type
      in
      (* An alias of a known name is the same word, so it inherits
         the code fact; anything else -- a call's result, a field, a
         conditional -- proves nothing and inherits nothing. *)
      (match vb.vb_expr.exp_desc with
       | Texp_ident (path, _, _) ->
           Option.iter (note_known id)
             (known_code_of_path rhs_env path)
       | _ -> ());
      let v = rename (Ident.name id) in
      emit f "%s = add %s, 0" v r;
      (id, Reg v) :: acc
  | Tpat_any ->
      let _ = gen f rhs_env vb.vb_expr in
      acc
  | _ when unit_pat pat ->
      let _ = gen f rhs_env vb.vb_expr in
      acc
  | _ ->
      let s = gen f rhs_env vb.vb_expr in
      let lp = fresh_label f "LETFAIL" in
      let lo = fresh_label f "LETOK" in
      let bs = gen_pat f rhs_env s pat ~lfail:lp in
      let acc = bind_pat f acc bs in
      (* An irrefutable pattern emitted no branch to [lp], so the
         failure block is unreachable and the jump over it is a jump
         over nothing. 967 of ococ's 970 let patterns are this
         shape; the same question, asked of the emitter's own
         branch record, is in [gen_cases_here] and the parameter
         patterns. *)
      if label_referenced f lp then begin
        emit f "jmp %s" lo;
        label f lp;
        raise_loc_exn f "Match_failure" pat.pat_loc;
        label f lo
      end;
      acc

(* The statically known field count of a block a recursive binding
   will hold, or None when this compiler cannot know it before the
   right-hand side runs. Legality is not our question: the official
   type checker already ran Rec_check, which accepts a binding that
   mentions the group only when every mention is guarded or delayed
   and the size is static in its sense. Our sense has to be stricter,
   because Rec_check calls a unit while loop and a first-class module
   static too, and neither is a block whose field count we can read
   off the Typedtree here. So this answers for the shapes whose block
   this compiler itself builds at a known width, peeling exactly the
   wrappers Rec_check peels (let, sequence, open, let module, let
   exception, an unboxed constructor or record), and gen_bindings
   refuses the rest by name rather than guessing a size the collector
   would then trust.

   Local let bindings are remembered with the size of their own
   right-hand side, computed against the environment before the
   group, which mirrors Rec_check's non-recursive classification:
   let rec xs = let ys = 1 :: xs in ys is a two-field block even
   though the name that says so is local. A function under a wrapper
   is a closure of three words plus its captures, the same arithmetic
   emit_closure uses, which is what makes the common
   let rec f = let r = ref 0 in fun () -> ... shape work. Two shared
   blocks are deliberately absent. The empty array and a constant
   exception identifier are not fresh, so copying one into a
   placeholder would quietly break the physical equality stock
   promises for them; a binding that needs either through a wrapper
   refuses instead. *)
and rec_block_size locals e =
  let lookup_local id =
    List.find_map
      (fun (i, n) -> if Ident.same i id then Some n else None)
      locals
    |> Option.join
  in
  match e.exp_desc with
  | Texp_let (_, bindings, body) ->
      let locals =
        List.fold_left
          (fun acc vb ->
            match vb.vb_pat.pat_desc with
            | Tpat_var (id, _) -> (id, rec_block_size locals vb.vb_expr) :: acc
            | _ -> acc)
          locals bindings
      in
      rec_block_size locals body
  | Texp_sequence (_, e) | Texp_open (_, e) -> rec_block_size locals e
  | Texp_letmodule (_, _, _, _, e) | Texp_letexception (_, e) ->
      rec_block_size locals e
  | Texp_ident (Path.Pident id, _, _) -> lookup_local id
  | Texp_function _ ->
      let params, body = collect_params [] e in
      if params = [] then None
      else Some (3 + List.length (free_of_function params body))
  | Texp_lazy inner ->
      if not (lazy_already_value inner) then Some 1
      else if lazy_needs_forward inner.exp_env inner.exp_type then Some 1
      else rec_block_size locals inner
  | Texp_constant (Const_string (str, _, _)) ->
      Some ((String.length str + 8) / 8)
  | Texp_constant (Const_float _) -> Some 1
  | Texp_constant (Const_int32 _ | Const_int64 _ | Const_nativeint _) -> Some 2
  | Texp_tuple es -> Some (List.length es)
  | Texp_array [] -> None
  | Texp_array es -> Some (List.length es)
  | Texp_variant (_, Some _) -> Some 2
  | Texp_record { fields; representation; extended_expression } -> (
      match representation with
      | Types.Record_regular | Types.Record_inlined _ | Types.Record_float ->
          Some (Array.length fields)
      | Types.Record_unboxed _ -> (
          match Array.to_list fields with
          | [ (_, Overridden (_, e)) ] -> rec_block_size locals e
          | _ -> Option.bind extended_expression (rec_block_size locals))
      | Types.Record_extension _ -> None)
  | Texp_construct (_, cstr, args) -> (
      match cstr.Types.cstr_tag with
      | Types.Cstr_constant _ -> None
      | Types.Cstr_unboxed -> (
          match args with [ a ] -> rec_block_size locals a | _ -> None)
      | Types.Cstr_extension (_, true) -> None
      | Types.Cstr_extension (_, false) ->
          if cstr.Types.cstr_inlined <> None then
            match args with
            | [ { exp_desc = Texp_record { fields; _ }; _ } ] ->
                Some (1 + Array.length fields)
            | _ -> None
          else Some (1 + List.length args)
      | Types.Cstr_block _ ->
          if cstr.Types.cstr_inlined <> None then
            match args with [ a ] -> rec_block_size locals a | _ -> None
          else Some (List.length args))
  | Texp_apply (fn, [ (_, Some _) ]) -> (
      (* ref is the one application Rec_check treats as a constructor,
         because %makemutable guards its argument. A user external
         spelling the same primitive does not reach here usefully:
         the primitive table has no row for it, so gen would refuse
         the application itself. *)
      match fn.exp_desc with
      | Texp_ident (path, _, _) when stdlib_name path = Some "ref" -> Some 1
      | _ -> None)
  | _ -> None

and gen_bindings f env rec_flag bindings =
  match rec_flag with
  | Nonrecursive ->
      (* Every right-hand side sees the original environment, in
         source order. The old sequential fold let a later binding
         in a let/and group shadow names for its siblings, which
         stock OCaml does not do. *)
      List.fold_left (fun acc vb -> gen_binding f env acc vb) env bindings
  | Recursive ->
      let rec_ids = List.concat_map (fun vb -> pat_ids vb.vb_pat) bindings in
      let is_function vb =
        match (vb.vb_pat.pat_desc, vb.vb_expr.exp_desc) with
        | Tpat_var _, Texp_function _ -> true
        | _ -> false
      in
      let is_lazy vb =
        match (vb.vb_pat.pat_desc, vb.vb_expr.exp_desc) with
        | Tpat_var _, Texp_lazy _ -> true
        | _ -> false
      in
      let functions = List.filter is_function bindings in
      let lazies = List.filter is_lazy bindings in
      let others =
        List.filter (fun vb -> not (is_function vb || is_lazy vb)) bindings
      in
      (* A recursive group may carry plain values the functions
         capture, like let rec f n = n + x and x = 42, and it may
         carry cyclic data, like let rec xs = 1 :: xs. The official
         type checker already decided which mentions are legal, so
         what is left here is addresses. A binding that mentions the
         group and holds a block of statically known width gets its
         final block allocated before any right-hand side that can
         name it runs, which is the in-place update stock itself
         uses; the right-hand side then evaluates through ordinary
         gen, with the placeholder standing in for the name, and the
         finished block is copied over the placeholder. Going through
         gen rather than a second constructor walk is the load-bearing
         choice: field evaluation order, an array that turns out to
         hold floats, an extended record, a lazy inside a tuple and a
         function under a let all keep the one implementation they
         already had, and the copy is what makes the address come
         out right anyway. Rec_check guarantees no right-hand side
         dereferences a group name, so nothing can read a placeholder
         while it is still zeros.

         Plain values still evaluate first, because a cyclic
         right-hand side may name one (let rec xs = n :: xs and n = 1)
         and a closure may capture one. A discarded binding that
         mentions the group runs after the group exists. What refuses
         is a mention whose block width this compiler cannot know in
         advance -- an immediate, a first-class module, a partial
         application with holes, the shared empty array -- and it
         refuses by name, because a guessed width is a collector
         corruption, not a wrong answer. *)
      let mentions vb =
        List.exists
          (fun id -> List.exists (Ident.same id) rec_ids)
          (free_vars vb.vb_expr)
      in
      let cyclic, discarded, plain =
        List.fold_left
          (fun (cyc, disc, plain) vb ->
            if not (mentions vb) then (cyc, disc, plain @ [ vb ])
            else
              match vb.vb_pat.pat_desc with
              | Tpat_any -> (cyc, disc @ [ vb ], plain)
              | Tpat_var (id, _) -> (
                  match rec_block_size [] vb.vb_expr with
                  | Some n -> (cyc @ [ (id, vb, n) ], disc, plain)
                  | None ->
                      unsupported vb.vb_loc
                        "recursive value %s (it mentions the group, but \
                         its block width is not known before the \
                         right-hand side runs; constructors, tuples, \
                         records, arrays, ref cells, functions and lazy \
                         values under let, sequence and open work, while \
                         an immediate, a first-class module, a partial \
                         application with holes and the shared empty \
                         array do not yet)"
                        (Ident.name id))
              | _ ->
                  unsupported vb.vb_loc
                    "recursive pattern that mentions its own group")
          ([], [], []) others
      in
      let env = List.fold_left (fun acc vb -> gen_binding f env acc vb) env plain in
      (* The placeholders. Tag 0 and the zeros ocaml_alloc promises
         make each one a legal shape at every moment a collection can
         happen, which is only inside an allocation or an explicit Gc
         call, and the shadow mirror sees the call result like any
         other root. The real tag arrives with the copy, so a float
         array or an inlined record needs nothing special here. *)
      let placeholders =
        List.map
          (fun (id, vb, n) ->
            let _ =
              require_value vb.vb_pat.pat_loc "a let rec binding"
                vb.vb_pat.pat_env vb.vb_pat.pat_type
            in
            let r = fresh f in
            emit f "%s = call @ocaml_alloc(%d, 0)" r n;
            (id, vb, n, r))
          cyclic
      in
      let env =
        List.map (fun (id, _, _, r) -> (id, Reg r)) placeholders @ env
      in
      let id_of vb =
        match vb.vb_pat.pat_desc with
        | Tpat_var (id, _) -> id
        | _ -> assert false
      in
      let group_ids = List.map id_of (functions @ lazies) in
      (* Every closure in the group, function, lazy thunk and the
         function inside a lazy (fun ...) alike, is built with
         placeholders where it captures the group and backpatched
         once every group value has a register. Suspension blocks
         come first, because a stream's tail has to be able to name
         the stream itself. Stock rejects let rec x = lazy y, probed,
         so an already-computed lazy here is only ever a constant, a
         constant constructor or a function. *)
      let pending_closures = ref [] in
      let build_closure loc cd =
        let regs =
          List.map
            (fun cap ->
              if List.exists (Ident.same cap) group_ids then imm_reg f 0L
              else capture_reg loc env cap)
            cd.cd_captures
        in
        let clos = emit_closure f cd regs in
        pending_closures := (cd, clos) :: !pending_closures;
        clos
      in
      let lazy_values =
        List.map
          (fun vb ->
            let id = id_of vb in
            let _ =
              require_value vb.vb_pat.pat_loc "a let rec binding"
                vb.vb_pat.pat_env vb.vb_pat.pat_type
            in
            let inner =
              match vb.vb_expr.exp_desc with
              | Texp_lazy e -> e
              | _ -> assert false
            in
            if lazy_already_value inner then
              match inner.exp_desc with
              | Texp_function _ ->
                  let cd =
                    prepare_function ~self:None ~display:(Ident.name id) inner
                  in
                  (id, build_closure vb.vb_loc cd, None)
              | _ ->
                  let v = gen f env inner in
                  let v =
                    if lazy_needs_forward inner.exp_env inner.exp_type then
                      alloc_block f 250 [ v ]
                    else v
                  in
                  (id, v, None)
            else (id, alloc_block f 246 [ imm_reg f 0L ], Some (vb, inner)))
          lazies
      in
      let function_values =
        List.map
          (fun vb ->
            let id = id_of vb in
            let _ =
              require_value vb.vb_pat.pat_loc "a let rec binding"
                vb.vb_pat.pat_env vb.vb_pat.pat_type
            in
            let cd =
              prepare_function ~self:(Some id) ~display:(Ident.name id)
                vb.vb_expr
            in
            (id, build_closure vb.vb_loc cd))
          functions
      in
      List.iter
        (fun (_, blk, thunk) ->
          Option.iter
            (fun (vb, inner) ->
              let clos = build_closure vb.vb_loc (prepare_lazy_thunk inner) in
              emit f "store %s+0, %s as i64" blk clos)
            thunk)
        lazy_values;
      let group =
        function_values @ List.map (fun (id, v, _) -> (id, v)) lazy_values
      in
      (* Backpatch the group's own values into each environment.
         These stores are what make mutual recursion, streams and a
         lazy that calls its sibling function see themselves without
         any mutable global. *)
      List.iter
        (fun (cd, clos) ->
          List.iteri
            (fun i cap ->
              match List.find_opt (fun (id, _) -> Ident.same id cap) group with
              | Some (_, target) ->
                  emit f "store %s+%d, %s as i64" clos (8 * (3 + i)) target
              | None -> ())
            cd.cd_captures)
        !pending_closures;
      (* Now the cyclic right-hand sides, in source order, with the
         whole group in scope: placeholders for the cyclic names,
         finished closures and suspensions for the rest. Each result
         is copied over its placeholder as soon as it exists. The
         copy is loads and stores only, unrolled or through the
         runtime loop, with no allocation between the first field
         and the header, so no
         collection can observe the block halfway between two tags;
         the mark bit is masked off the copied header for the same
         reason the sweep clears it. The width check in front is
         cheap insurance for rec_block_size: a disagreement there
         would otherwise hand the collector a header that lies, and
         a loud Failure beats a corrupt heap. The temporary block
         the right-hand side built becomes garbage, exactly as
         stock's dummy update leaves one. *)
      let full_env = List.map (fun (id, v) -> (id, Reg v)) group @ env in
      List.iter
        (fun (id, vb, n, blk) ->
          let tmp = gen f full_env vb.vb_expr in
          let imm = fresh f in
          emit f "%s = and %s, 1" imm tmp;
          let lbad = fresh_label f "RECBAD" in
          let lchk = fresh_label f "RECCHK" in
          let lok = fresh_label f "RECOK" in
          emit f "br %s -> %s, %s" imm lbad lchk;
          label f lchk;
          let hdr = fresh f in
          emit f "%s = load %s-8 as i64" hdr tmp;
          let w = fresh f in
          emit f "%s = lshr %s, 10" w hdr;
          let good = fresh f in
          emit f "%s = eq %s, %d" good w n;
          emit f "br %s -> %s, %s" good lok lbad;
          label f lbad;
          raise_builtin f "Failure"
            [ gen_string_literal f
                (Printf.sprintf
                   "ocaml-sa: recursive value %s did not produce the %d-word block its shape promised"
                   (Ident.name id) n) ];
          label f lok;
          if n > 32 then begin
            (* A wide cyclic table unrolled here would put the
               function back over the line the array split just got
               it under. *)
            emit f "call @ocaml_copy_words(%s, %s, %d)" blk tmp n
          end
          else
            for i = 0 to n - 1 do
              let v = fresh f in
              emit f "%s = load %s+%d as i64" v tmp (8 * i);
              emit f "store %s+%d, %s as i64" blk (8 * i) v
            done;
          let clean = fresh f in
          emit f "%s = and %s, -257" clean hdr;
          emit f "store %s-8, %s as i64" blk clean)
        placeholders;
      List.iter (fun vb -> ignore (gen f full_env vb.vb_expr)) discarded;
      let group =
        group @ List.map (fun (id, _, _, r) -> (id, r)) placeholders
      in
      List.fold_left
        (fun acc (id, v) ->
          let name = rename (Ident.name id) in
          emit f "%s = add %s, 0" name v;
          (id, Reg name) :: acc)
        env group
(* An application's arguments arrive in the function's own
   parameter order, whatever order the caller wrote the labels in,
   because the official type checker did that work. A supplied
   optional is already wrapped in Some and an erased one is already
   a ghost None, so the only thing left to decide here is holes. *)
and supplied_args args =
  List.map (fun (_, a) -> a) args

(* Arguments travel in a stack slot, not a heap block. An exact call
   with nothing supplied earlier therefore allocates nothing at all,
   which is what keeps deep recursion out of the 16MB arena. *)
and apply_regs f clos regs =
  (* One argument scratch area per frame, allocated at entry and
     sized to the widest call in the function. This cannot be a
     stack_alloc per call: the backend subtracts from rsp and never
     returns the space until the epilogue, so a call inside a
     million-iteration tail loop segfaulted on exactly that. Reuse
     is safe because arguments are evaluated into registers first
     and stored only immediately before the call. *)
  f.max_args <- max f.max_args (List.length regs);
  List.iteri
    (fun i r -> emit f "store v_argbuf+%d, %s as i64" (8 * i) r)
    regs;
  let r = fresh f in
  emit f "%s = call @ocaml_apply(%s, v_argbuf, %d, %s)" r clos
    (List.length regs) f.bounce;
  check_exn f;
  r

(* A call whose code the compiler knows, at exactly that code's
   parameter-group arity. The closure still travels, captures and
   all, and the arguments still travel in the same stack slot, so
   the callee cannot tell the difference: what disappears is only
   ocaml_apply's frame, its supplied-and-arity checks and the
   indirect call, which the ococ profile put at 17% of catalog
   decoding even after the fast path shed its root frame. Naming
   the code also lets the backend inline a small leaf it can see,
   which an indirect call never allows.

   Exact arity is the whole licence, and it is checked against the
   group collect_params cut, not the type's arrow count: a
   non-simple pattern ends a group, so f 2 on (0|1) y is exact here
   and raises Match_failure in the callee's entry exactly as stock
   does, while f 2 3 is over-application and keeps the runtime
   loop, leftover block and all. Under-application, a labelled
   hole and a value used as a value likewise never reach here, so
   partial applications still copy the closure in ocaml_apply and a
   reused one still reruns its defaults per call.

   Two duties move rather than vanish. The shadow top still has to
   go back around the call, because generated functions have no
   epilogue, and a callee that tail-bounces still has to meet a
   trampoline: the flag test below hands that case to
   ocaml_run_bounce, which is the general loop ocaml_apply would
   have entered. The bounce flag needs no clearing first, because
   every path that sets it returns at once and every trampoline
   clears it before running user code again, and the exception
   check runs after the bounce settles, in ocaml_apply's own order
   -- a pending exception and a set bounce flag cannot coexist,
   since a raise never writes the flag. The preemption tick lives
   in the callee's entry now, once per function instead of once per
   call site.

   The trampoline duty is conditional, and the condition is a fact
   about the callee's own text. Only [emit_bounce] sets the flag in
   generated code, and every call a body makes settles the flag
   before it returns -- ocaml_apply's loop clears it per turn, a
   bouncing direct callee meets ocaml_run_bounce here, and a pending
   exception means the flag was never set -- so a body with no
   [emit_bounce] of its own returns with the flag clear however deep
   its callees bounced, and testing it can only ever read zero.
   That covers most of a program, self-tail loops included, since a
   self tail call jumps to L_RECUR rather than bouncing. Six lines
   go per site: the flag load, the branch, two labels the backend
   would have verified as basic blocks, the trampoline call and its
   shadow mirror, along with the flag variable's stack slot. A
   callee from an earlier unit carries the answer in its table entry
   and the test is never written; a callee in this group is assumed
   to bounce here and the group patches the test out once the bodies
   exist, which is [drop_settled_bounce_tests]. The shadow top stays
   either way: the callee pushes a frame whether or not it bounces,
   and nobody else puts the top back. *)
and apply_known f (name, _arity, bounces) clos regs =
  f.max_args <- max f.max_args (List.length regs);
  List.iteri
    (fun i r -> emit f "store v_argbuf+%d, %s as i64" (8 * i) r)
    regs;
  let st = gc_state_reg f in
  (* The top to put back is the end of this frame, which the prologue
     names once. Reloading the current top at every site only ever
     read that same address back: the trampoline restores around its
     indirect call, the bounce loop restores its own frame on every
     exit, runtime helpers that push also restore, a signal handler
     arrives through the trampoline, and a thread switch carries the
     top in the descriptor. The store after the call stays, because
     the callee really did move the top. *)
  ignore (fresh f);
  f.lines <- f.lines + 1;
  f.uses_shadow_top <- true;
  let top = "v_shadow_top" in
  let r = fresh f in
  emit f "%s = call @%s(%s, v_argbuf, %s)" r name clos f.bounce;
  emit f "store %s+40, %s as i64" st top;
  let flag = fresh f in
  let lb = fresh_label f "BOUNCE" in
  let lo = fresh_label f "BOUNCEOK" in
  if bounces then begin
    f.shadow_on <- false;
    emit f "%s = load %s+0 as i64" flag f.bounce;
    f.shadow_on <- true;
    emit f "br %s -> %s, %s" flag lb lo;
    label f lb;
    emit f "%s = call @ocaml_run_bounce(%s)" r f.bounce;
    label f lo
  end
  else
    (* The names and the line count are spent either way. A callee
       whose answer arrived in a table and a callee whose answer
       the group patched in afterwards must leave the same text
       behind -- the serial driver drains its user units together
       and the parallel one does not, and their output agreeing is
       a property worth more than dense numbering -- and the
       outlining budget keeps reading the size the function had
       before the test went, so no function changes shape because
       its callees got slimmer. *)
    f.lines <- f.lines + 6;
  check_exn f;
  r

(* The compiler's own calls into a unit table -- the runtime unit's
   fmt_fast and parsers, Buffer.add_string under the Printf fast
   path, the Unix stubs -- know their code the same way a source
   name does, from the entry beside the slot. The closure load and
   its failure message stay runtime_value's and unit_value's; only
   the call shape changes, and only at the exact arity the entry
   records, so a runtime helper whose group ever splits differently
   than its callers expect falls back to the ordinary apply rather
   than entering code with the wrong row. *)
and apply_table_entry f unit name clos regs =
  match
    Option.bind (unit_table unit) (fun t ->
        Option.bind (find_value name t) snd)
  with
  | Some (_, arity, _) as k when arity = List.length regs ->
      apply_known f (Option.get k) clos regs
  | _ -> apply_regs f clos regs

and apply_runtime f loc name regs =
  apply_table_entry f runtime_unit_name name (runtime_value f loc name) regs

and apply_unit f loc unit name regs =
  apply_table_entry f unit name (unit_value f loc unit name) regs

(* Move one expression into its own unit closure and call it now.
   Captures are the expression's free identifiers, and the call goes
   through the ordinary apply, so an exception inside travels the
   same return channel and lands in the same handler. When a free
   identifier is not a register here the outline declines and the
   expression generates in place, because a wrong capture is a
   semantics bug while a long function is only a size problem, and
   the size gate will say so out loud. *)
and outline_closure f env e =
  let caps = free_vars e in
  if List.exists (fun id -> lookup env id = None) caps then None
  else
    let params =
      [ { p_id = None; p_name = "unit"; p_loc = e.exp_loc; p_pat = None;
          p_default = None } ]
    in
    let cd = register_code ~self:None ~display:"part" params (Expr e) caps in
    Some (emit_closure f cd (List.map (capture_reg e.exp_loc env) caps))

and outline_expr f env e =
  Option.map (fun clos -> apply_regs f clos [ unit_reg f ])
    (outline_closure f env e)

(* A big array literal fills in chunks, because outlining alone
   cannot save it: the outline moves the whole literal into a helper
   whose root expression is that same literal, and a root never
   outlines itself, so the helper came back at 2,019 lines for a
   288-entry Unicode table and 4,897 for 612 pairs. A list does not
   have this problem, since its tail is always a subexpression the
   budget can move; an array is flat, and flatness needs its own
   split. The block allocates first, zeros and all, which is the
   same legal-at-every-collection shape the recursive placeholders
   rely on, and each chunk is a closure that evaluates its elements
   and stores them at their offsets. Chunks run last to first and
   elements within a chunk right to left, so effects and exceptions
   keep the probed stock order; the block itself is fresh and
   unreachable until the fill finishes, so allocating it before the
   elements is observable only in the collector's counters. A chunk
   too big for one function splits again inside its own helper,
   which is what keeps the parent small however many chunks the
   whole literal needs, and a single huge element still outlines or
   chunks itself through ordinary gen. *)
and array_item_weight e =
  (* expr_weight answers 0 for shapes outlining declines, which are
     exactly the ones that are not cheap. *)
  let w = expr_weight e in
  (if w = 0 then 32 else w) + 4

and array_leaf items =
  List.length items <= 96
  && List.fold_left (fun a (_, e) -> a + array_item_weight e) 0 items <= 512

and gen_array_fill f env a items =
  let direct a items =
    List.iter
      (fun (i, e) ->
        let r = gen f env e in
        emit f "store %s+%d, %s as i64" a (8 * i) r)
      (List.rev items);
    a
  in
  if List.length items <= 1 || array_leaf items then direct a items
  else begin
    let total =
      List.fold_left (fun acc (_, e) -> acc + array_item_weight e) 0 items
    in
    (* At most 32 calls land in this function; a literal that needs
       more chunks than that gets bigger chunks here and splits
       them again one level down. *)
    let want_w = max 512 ((total + 31) / 32) in
    let want_n = max 96 ((List.length items + 31) / 32) in
    let rec partition acc cur cur_w cur_n = function
      | [] -> List.rev (if cur = [] then acc else List.rev cur :: acc)
      | ((_, e) as item) :: rest ->
          let w = array_item_weight e in
          if cur <> [] && (cur_w + w > want_w || cur_n >= want_n) then
            partition (List.rev cur :: acc) [ item ] w 1 rest
          else partition acc (item :: cur) (cur_w + w) (cur_n + 1) rest
    in
    let chunks = partition [] [] 0 0 items in
    (* Each helper answers with the block and the next chunk takes
       that register, rather than every call naming the original
       allocation. The dataflow is the point: dead-code elimination
       can then see that a fill whose result nobody reads is a dead
       table, and a live array keeps every chunk that built it. *)
    List.fold_left
      (fun a chunk ->
        let caps =
          List.fold_left
            (fun acc (_, e) ->
              List.fold_left
                (fun acc id ->
                  if List.exists (Ident.same id) acc then acc
                  else acc @ [ id ])
                acc (free_vars e))
            [] chunk
        in
        if List.exists (fun id -> lookup env id = None) caps then
          (* The outline's rule: a capture that is not a register
             here declines the split, and the size gate says so out
             loud if that leaves the function too long. *)
          direct a chunk
        else begin
          (* The block travels as a capture, not as the argument,
             and the helper takes unit like an outline helper does.
             An argument would sit in an argbuf store, which
             dead-code elimination must treat as a root, and that
             one store would keep a whole dead table alive; a
             capture sits in the closure block and dies with it. *)
          let arr_id = Ident.create_local "array" in
          let params =
            [ { p_id = None; p_name = "unit";
                p_loc = (snd (List.hd chunk)).exp_loc; p_pat = None;
                p_default = None } ]
          in
          let body g genv _regs =
            g.fresh_root <- false;
            let a =
              match lookup genv arr_id with
              | Some (Reg r) -> r
              | None -> failwith "array_fill lost its block"
            in
            emit g "return %s" (gen_array_fill g genv a chunk)
          in
          let cd =
            register_code ~self:None ~display:"array_fill" params
              (Custom body) (arr_id :: caps)
          in
          let clos =
            emit_closure f cd
              (a
              :: List.map (capture_reg (snd (List.hd chunk)).exp_loc env) caps)
          in
          apply_regs f clos [ unit_reg f ]
        end)
      a (List.rev chunks)
  end

and value_cont f r lj =
  { cc_branch =
      (fun env e ->
        let v = gen f env e in
        emit f "%s = add %s, 0" r v;
        emit f "jmp %s" lj);
    cc_rebranch = (fun g env e -> emit g "return %s" (gen g env e));
    cc_call =
      (fun clos scrut ->
        let v = apply_regs f clos [ scrut ] in
        emit f "%s = add %s, 0" r v;
        emit f "jmp %s" lj);
    cc_helper_call =
      (fun g clos scrut -> emit g "return %s" (apply_regs g clos [ scrut ])) }

and is_exact_stdlib fn nargs =
  match fn.exp_desc with
  | Texp_ident (path, _, _) ->
      (* A vendored module's values are ordinary closures in slots,
         so they go through the ordinary apply path, partial and
         over-application included. *)
      let vendored =
        match stdlib_module path with
        | Some (m, _) -> vendored_unit_name m <> None
        | None -> false
      in
      (not vendored)
      && (stdlib_name path <> None || stdlib_module path <> None)
      && nargs = stdlib_arity fn
  | _ -> false

(* Vendored values whose definition in the official source is one
   external declaration, applied at exactly that external's arity,
   lower straight to the primitive instead of through the closure
   the vendored unit built for them. The vendored closure's body is
   the primitive and nothing else, so this is the same lowering with
   the apply removed -- and the apply was the profile: an array read
   paid a slot load, an argument buffer and ocaml_apply around a
   load, which is most of why x25519 ran 158x stock. The table is
   the audit: a name belongs here only while its vendored definition
   is the external named beside it, which the comment on each row
   group records. Partial application, a labelled hole, or the value
   used as a value all keep the ordinary closure path, as does a
   user's own Array module, whose path is not Stdlib.Array. Arguments
   still evaluate right to left, and the function position it
   replaces was a slot load with no effect, so evaluation order and
   the exception a bad index raises are unchanged. *)
and direct_prims =
  [ (* stdlib/array.ml: external length/get/set/unsafe_*/make/create/
       concat, in declaration order there. *)
    (("Array", "length"), "%array_length");
    (("Array", "get"), "%array_safe_get");
    (("Array", "set"), "%array_safe_set");
    (("Array", "unsafe_get"), "%array_unsafe_get");
    (("Array", "unsafe_set"), "%array_unsafe_set");
    (("Array", "make"), "caml_make_vect");
    (("Array", "create"), "caml_make_vect");
    (("Array", "concat"), "caml_array_concat");
    (* stdlib/string.ml: external length/get/unsafe_get/equal, and
       get_uint8 which is the same external as get. *)
    (("String", "length"), "%string_length");
    (("String", "get"), "%string_safe_get");
    (("String", "unsafe_get"), "%string_unsafe_get");
    (("String", "get_uint8"), "%string_safe_get");
    (("String", "equal"), "caml_string_equal");
    (* stdlib/bytes.ml: external length/get/set/unsafe_*/create/
       equal/unsafe_to_string/unsafe_of_string, and the uint8 pair. *)
    (("Bytes", "length"), "%bytes_length");
    (("Bytes", "get"), "%bytes_safe_get");
    (("Bytes", "set"), "%bytes_safe_set");
    (("Bytes", "unsafe_get"), "%bytes_unsafe_get");
    (("Bytes", "unsafe_set"), "%bytes_unsafe_set");
    (("Bytes", "create"), "caml_create_bytes");
    (("Bytes", "equal"), "caml_bytes_equal");
    (("Bytes", "unsafe_to_string"), "%bytes_to_string");
    (("Bytes", "unsafe_of_string"), "%bytes_of_string");
    (("Bytes", "get_uint8"), "%bytes_safe_get");
    (("Bytes", "unsafe_get_uint8"), "%bytes_unsafe_get");
    (("Bytes", "set_int8"), "%bytes_safe_set");
    (* set_uint8 is a plain alias of set_int8 in the vendored source. *)
    (("Bytes", "set_uint8"), "%bytes_safe_set");
    (("Bytes", "unsafe_set_uint8"), "%bytes_unsafe_set") ]

and direct_prim fn nargs =
  match fn.exp_desc with
  | Texp_ident (path, _, _) -> (
      match stdlib_module path with
      | Some (m, name) ->
          let m =
            match m with
            | "ArrayLabels" -> "Array"
            | "StringLabels" -> "String"
            | "BytesLabels" -> "Bytes"
            | _ -> m
          in
          (match List.assoc_opt (m, name) direct_prims with
           | Some prim -> (
               match List.assoc_opt prim external_prims with
               | Some entry when entry.prim_arity = nargs -> Some entry
               | _ -> None)
           | None -> None)
      | None -> None)
  | _ -> None

and gen_apply f env loc fn args =
  let args = supplied_args args in
  match List.find_opt (fun a -> a = None) args with
  | None ->
      let args = List.map Option.get args in
      (match fast_printf_plan fn args with
       | Some plan ->
           (* Arguments right to left and the channel or buffer
              last, the order the generic application would have
              used; the format between them had no effect to
              order. The conversion words travel in one block,
              which is also what roots the strings while fmt_fast
              allocates its buffer. *)
           let regs = gen_right_to_left gen f env plan.fp_args in
           let target = Option.map (gen f env) plan.fp_target in
           let spec = gen_string_literal f plan.fp_spec in
           let argv =
             if regs = [] then empty_array_reg f else alloc_block f 0 regs
           in
           let text =
             apply_runtime f loc "fmt_fast" [ spec; argv ]
           in
           (match (plan.fp_kind, target) with
            | "sprintf", _ -> text
            | "bprintf", Some b ->
                let _ =
                  apply_unit f loc "Buffer" "add_string"
                    [ b; text ]
                in
                unit_reg f
            | _, _ ->
                let oc =
                  match (plan.fp_kind, target) with
                  | _, Some c -> c
                  | "eprintf", None -> runtime_value f loc "stderr"
                  | _ -> runtime_value f loc "stdout"
                in
                let _ =
                  apply_runtime f loc "output_string"
                    [ oc; text ]
                in
                if plan.fp_flush then
                  ignore (apply_runtime f loc "flush" [ oc ]);
                unit_reg f)
       | None -> (
      match direct_prim fn (List.length args) with
       | Some entry ->
           entry.prim_gen f env loc (gen_right_to_left gen f env args)
       | None -> (
      match fn.exp_desc with
       | Texp_ident (path, _, _) when is_exact_stdlib fn (List.length args) -> (
           match stdlib_name path, stdlib_module path with
           | Some s, _ -> gen_stdlib f env loc s args
           | None, Some (m, s) -> gen_stdlib_module f env loc m s args
           | None, None -> assert false)
       | _ ->
           (* Stock 4.14.1 evaluates arguments right to left in
              parameter order, not written order, and the function
              itself last; probed with labels written backwards,
              and the corpus locks it. A partial or labelled Stdlib
              use lands here too, because gen on the name builds its
              wrapper closure and the positions already line up. *)
           let known =
             match fn.exp_desc with
             | Texp_ident (path, _, _) -> (
                 match known_code_of_path env path with
                 | Some (_, arity, _) as k when arity = List.length args -> k
                 | _ -> None)
             | _ -> None
           in
           let regs = gen_right_to_left gen f env args in
           let clos = gen f env fn in
           (match known with
            | Some k -> apply_known f k clos regs
            | None -> apply_regs f clos regs))))
  | Some _ ->
      (* Holes, which is what f ~c:3 leaves when a and b come first.
         Stock does not eta-expand the whole application, and the
         difference is observable, so we probed it shape by shape.
         The supplied prefix before the first hole evaluates right
         to left, the function evaluates next, and that prefix is
         really applied there and then: a failing pattern parameter
         or a body effect in the prefix fires before any later
         argument runs. The supplied arguments after the first hole
         then evaluate left to right. What remains is one wrapper
         closure whose parameters are exactly the holes, in order,
         capturing the partly applied closure and the later words.
         The runtime needs nothing new for this. A later call that
         also supplies arguments past the holes is ordinary
         over-application, an optional hole is just a position the
         type checker will fill with Some or a ghost None, and a
         reused wrapper reapplies the original closure per call, so
         a default runs per call exactly as stock runs it. *)
      let rec split acc = function
        | Some e :: rest -> split (acc @ [ e ]) rest
        | rest -> (acc, rest)
      in
      let prefix, rest = split [] args in
      let regs = gen_right_to_left gen f env prefix in
      let clos = gen f env fn in
      let clos = if prefix = [] then clos else apply_regs f clos regs in
      let fn_id = Ident.create_local "fn" in
      let captures = ref [ (fn_id, clos) ] in
      let params = ref [] in
      let row =
        List.map
          (function
            | Some e ->
                let r = gen f env e in
                let id = Ident.create_local "given" in
                captures := !captures @ [ (id, r) ];
                id
            | None ->
                let id = Ident.create_local "hole" in
                params :=
                  !params
                  @ [ { p_id = Some id; p_name = "hole"; p_loc = loc;
                        p_pat = None; p_default = None } ];
                id)
          rest
      in
      let cd =
        register_code ~self:None ~display:"labels" !params
          (Apply_row (fn_id, row)) (List.map fst !captures)
      in
      emit_closure f cd (List.map snd !captures)


(* The primitive table. One row per primitive: the name it answers
   to, its arity, and how it lowers from already-evaluated argument
   registers (right to left, as everywhere) to a result register,
   raising through the ordinary exception channel where stock does.
   Two families share the shape: external primitives, which the
   vendored official sources declare with [external ... = "%addint"]
   and friends, and module primitives reached as Stdlib.<Module>.<name>
   that are not part of a vendored unit. The older String/Bytes/Array
   match migrated here when those modules were vendored, so one
   mechanism serves every external. This is the sa_plugin_sla lesson
   applied: the surface is data, the compiler does not branch on
   module names. *)
and external_prims : (string * prim_entry) list =
  let one k = { prim_arity = 1; prim_gen = (fun f env loc rs ->
    match rs with [ x ] -> k f env loc x | _ -> assert false) } in
  let two k = { prim_arity = 2; prim_gen = (fun f env loc rs ->
    match rs with [ x; y ] -> k f env loc x y | _ -> assert false) } in
  let int_binop op trunc =
    two (fun f _ _ x y ->
        let r = fresh f in
        emit f "%s = %s %s, %s" r op (untag f x) (untag f y);
        tag_int f (if trunc then trunc63 f r else r))
  in
  let int_divmod op =
    two (fun f _ _ x y ->
        let x = untag f x and y = untag f y in
        let lp = fresh_label f "PRIMDIVZERO" in
        let lo = fresh_label f "PRIMDIVOK" in
        emit f "br %s -> %s, %s" (test_eq f y 0L) lp lo;
        label f lp;
        raise_builtin f "Division_by_zero" [];
        label f lo;
        let r = fresh f in
        emit f "%s = %s %s, %s" r op x y;
        tag_int f (trunc63 f r))
  in

  let call f fn rs =
    let r = fresh f in
    emit f "%s = call @%s(%s)" r fn (String.concat ", " rs);
    r
  in
  let checked f msg sentinel r =
    raise_if f (test_eq f r sentinel) (fun () -> raise_invalid f msg);
    r
  in
  let ary n k = { prim_arity = n; prim_gen = (fun f _ _ rs -> k f rs) } in
  (* Bounds for the safe accessors. The runtime sentinel shape does
     not work for a 64-bit load, where every word is a real answer,
     so the range test happens here, before the access. *)
  (* The length, range and word helpers are inlined at the prim
     site. They were three runtime calls around every array access,
     and the profile that asked for this (x25519 at 158x stock, 94%
     of the inner iteration in the apply around Array.get) leaves
     no room to keep paying them once the apply is gone. Each body
     below is the runtime helper's own instructions moved here, not
     a re-derivation: the header word layout, the padding byte, the
     tag-254 float box and unbox. The runtime copies stay for the
     pattern matcher and the runtime's own internal uses. The range
     test drops the n<0 arm of ocaml_check_range because n is a
     literal at every call site here and never negative; off+n
     cannot overflow a 63-bit index plus a small literal. *)
  let range f total off n =
    let e = fresh f in
    emit f "%s = add %s, %d" e off n;
    let c = fresh f in
    emit f "%s = sgt %s, %s" c e total;
    let a = fresh f in
    emit f "%s = slt %s, 0" a off;
    let bad = fresh f in
    emit f "%s = or %s, %s" bad a c;
    raise_if f (test_eq f bad 1L)
      (fun () -> raise_invalid f "index out of bounds")
  in
  let str_len f x =
    let hdr = fresh f in
    emit f "%s = load %s-8 as i64" hdr x;
    let w = fresh f in
    emit f "%s = lshr %s, 10" w hdr;
    let nb = fresh f in
    emit f "%s = mul %s, 8" nb w;
    let last = fresh f in
    emit f "%s = sub %s, 1" last nb;
    let pp = fresh f in
    emit f "%s = add %s, %s" pp x last;
    let pad = fresh f in
    emit f "%s = load %s+0 as u8" pad pp;
    let t = fresh f in
    emit f "%s = sub %s, %s" t nb pad;
    let r = fresh f in
    emit f "%s = sub %s, 1" r t;
    r
  in
  let arr_len f x =
    let hdr = fresh f in
    emit f "%s = load %s-8 as i64" hdr x;
    let r = fresh f in
    emit f "%s = lshr %s, 10" r hdr;
    r
  in
  let get_byte f safe x i =
    let i = untag f i in
    if safe then range f (str_len f x) i 1;
    let pp = fresh f in
    emit f "%s = add %s, %s" pp x i;
    let v = fresh f in
    emit f "%s = load %s+0 as u8" v pp;
    tag_int f v
  in
  let set_byte f safe x i c =
    let i = untag f i in
    if safe then range f (str_len f x) i 1;
    let pp = fresh f in
    emit f "%s = add %s, %s" pp x i;
    emit f "store %s+0, %s as u8" pp (untag f c);
    unit_reg f
  in
  let get_ne f safe n x i =
    let i = untag f i in
    if safe then range f (str_len f x) i n;
    call f "ocaml_bytes_get_ne" [ x; i; string_of_int n ]
  in
  let set_ne f safe n x i v =
    let i = untag f i in
    if safe then range f (str_len f x) i n;
    emit f "call @ocaml_bytes_set_ne(%s, %s, %s, %d)" x i v n;
    unit_reg f
  in
  (* ocaml_array_get_word inlined, float box included. The element
     type is not consulted: a tag-254 array boxes on the way out
     whoever asks, exactly as the runtime helper did, so a float
     array read through a polymorphic alias behaves the same. The
     box allocation can collect; a and the loaded word are mirrored
     by the emitter's ordinary rule, and the fresh box is stored
     into before anything else can allocate. *)
  let arr_get f safe a i =
    let i = untag f i in
    if safe then range f (arr_len f a) i 1;
    let off = fresh f in
    emit f "%s = mul %s, 8" off i;
    let pp = fresh f in
    emit f "%s = add %s, %s" pp a off;
    let v = fresh f in
    emit f "%s = load %s+0 as i64" v pp;
    let hdr = fresh f in
    emit f "%s = load %s-8 as i64" hdr a;
    let t = fresh f in
    emit f "%s = and %s, 255" t hdr;
    let isf = fresh f in
    emit f "%s = eq %s, 254" isf t;
    let r = fresh f in
    let lbox = fresh_label f "ARRBOX" in
    let lplain = fresh_label f "ARRPLAIN" in
    let ljoin = fresh_label f "ARRJOIN" in
    emit f "br %s -> %s, %s" isf lbox lplain;
    label f lbox;
    (* One field, stored in the next instruction: the alloc_block
       shape spelled by hand, so it takes the no-zero entry for
       the same reason. No exception check rides it, exactly as
       the ocaml_alloc spelling had none. *)
    let b = alloc_raw f "1" 253 in
    emit f "store %s+0, %s as i64" b v;
    emit f "%s = add %s, 0" r b;
    emit f "jmp %s" ljoin;
    label f lplain;
    emit f "%s = add %s, 0" r v;
    emit f "jmp %s" ljoin;
    label f ljoin;
    r
  in
  let arr_set f safe a i v =
    let i = untag f i in
    if safe then range f (arr_len f a) i 1;
    let hdr = fresh f in
    emit f "%s = load %s-8 as i64" hdr a;
    let t = fresh f in
    emit f "%s = and %s, 255" t hdr;
    let isf = fresh f in
    emit f "%s = eq %s, 254" isf t;
    let w = fresh f in
    let lunbox = fresh_label f "ARRUNBOX" in
    let lgo = fresh_label f "ARRGO" in
    let lstore = fresh_label f "ARRSTORE" in
    emit f "br %s -> %s, %s" isf lunbox lgo;
    label f lunbox;
    let u = fresh f in
    emit f "%s = load %s+0 as i64" u v;
    emit f "%s = add %s, 0" w u;
    emit f "jmp %s" lstore;
    label f lgo;
    emit f "%s = add %s, 0" w v;
    emit f "jmp %s" lstore;
    label f lstore;
    let off = fresh f in
    emit f "%s = mul %s, 8" off i;
    let pp = fresh f in
    emit f "%s = add %s, %s" pp a off;
    emit f "store %s+0, %s as i64" pp w;
    unit_reg f
  in
  [ ("%identity", one (fun _ _ _ x -> x));
    ("%ignore", one (fun f _ _ _ -> unit_reg f));
    ("%eq", two (fun f _ _ x y ->
         let r = fresh f in emit f "%s = eq %s, %s" r x y; bool_reg f r));
    ("%bytes_to_string", one (fun _ _ _ x -> x));
    ("%boolnot", one (fun f _ _ x ->
         let r = fresh f in emit f "%s = xor %s, 2" r x; r));
    ("%sequand", two (fun f _ _ x y ->
         let r = fresh f in emit f "%s = and %s, %s" r x y; r));
    ("%sequor", two (fun f _ _ x y ->
         let r = fresh f in emit f "%s = or %s, %s" r x y; r));
    ("%negint", one (fun f _ _ x ->
         let r = fresh f in
         emit f "%s = sub 0, %s" r (untag f x);
         tag_int f (trunc63 f r)));
    ("%succint", one (fun f _ _ x ->
         let r = fresh f in
         emit f "%s = add %s, 1" r (untag f x);
         tag_int f (trunc63 f r)));
    ("%predint", one (fun f _ _ x ->
         let r = fresh f in
         emit f "%s = sub %s, 1" r (untag f x);
         tag_int f (trunc63 f r)));
    ("%addint", int_binop "add" true);
    ("%subint", int_binop "sub" true);
    ("%mulint", int_binop "mul" true);
    ("%divint", int_divmod "sdiv");
    ("%modint", int_divmod "srem");
    ("%andint", int_binop "and" false);
    ("%orint", int_binop "or" false);
    ("%xorint", int_binop "xor" false);
    ("%lslint", int_binop "shl" true);
    ("%asrint", int_binop "ashr" false);
    ("%lsrint",
     two (fun f _ _ x y ->
         let sh = fresh f in
         emit f "%s = shl %s, 1" sh (untag f x);
         let n = fresh f in
         emit f "%s = add %s, 1" n (untag f y);
         let r = fresh f in
         emit f "%s = lshr %s, %s" r sh n;
         tag_int f r));
    ("%floatofint", one (fun f _ _ x ->
         let r = fresh f in
         emit f "%s = sitofp %s" r (untag f x);
         box_float f r));
    ("%intoffloat", one (fun f _ _ x ->
         let r = fresh f in
         emit f "%s = fptosi %s" r (unbox_float f x);
         tag_int f (trunc63 f r)));
    ("caml_create_bytes", one (fun f _ _ n ->
         let r = fresh f in
         emit f "%s = call @ocaml_bytes_alloc(%s)" r (untag f n);
         raise_if f (test_eq f r 0L)
           (fun () -> raise_invalid f "Bytes.create");
         r));
    ("%bytes_unsafe_set",
     { prim_arity = 3;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ s; i; c ] ->
             let p = fresh f in
             emit f "%s = add %s, %s" p s (untag f i);
             emit f "store %s+0, %s as u8" p (untag f c);
             unit_reg f
         | _ -> assert false) });
    ("%bytes_unsafe_get", two (fun f _ _ s i ->
         let p = fresh f in
         emit f "%s = add %s, %s" p s (untag f i);
         let v = fresh f in
         emit f "%s = load %s+0 as u8" v p;
         tag_int f v));
    (* The C-shaped conversions CamlinternalFormat leans on, in the
       OCaml runtime unit beside the channels: width and padding
       already happened in the official OCaml layer, so these take
       the narrow shapes that layer sends (plus Uchar's %04X) and
       refuse the rest by name. Float digits come from the exact
       decimal expansion, ties to even, which is what glibc printf
       prints for stock. *)
    ("caml_format_int", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "format_int63" rs) });
    ("caml_int32_format", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "format_int32_rt" rs) });
    ("caml_int64_format", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "format_int64_rt" rs) });
    ("caml_nativeint_format", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "format_nativeint_rt" rs) });
    ("caml_format_float", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "format_float_rt" rs) });
    ("caml_hexstring_of_float",
     { prim_arity = 3;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "hexstring_of_float_rt" rs) });
    (* The string parsers under the names official sources declare
       them by. The vendored scanf.ml asks for the three sized ones
       itself, since Int32.of_string and friends are not reachable
       from Scanf in stock either; the plain int and float parsers
       get rows too, because a program declaring the external by
       hand is asking for the same runtime function the Stdlib name
       already reaches, exact float rounding included. *)
    ("caml_int_of_string", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "int_of_string" rs) });
    ("caml_float_of_string", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "float_of_string_rt" rs) });
    ("caml_int32_of_string", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "int32_of_string_rt" rs) });
    ("caml_int64_of_string", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "int64_of_string_rt" rs) });
    ("caml_nativeint_of_string", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "nativeint_of_string_rt" rs) });
    ("caml_obj_truncate", two (fun f _ _ a n ->
         let _ = call f "ocaml_obj_truncate" [ a; untag f n ] in
         unit_reg f));
    ("caml_obj_tag", one (fun f _ _ x ->
         let r = fresh f in
         emit f "%s = call @ocaml_obj_tag(%s)" r x;
         tag_int f r));
    ("caml_hash", ary 4 (fun f -> function
         | [ count; limit; seed; x ] ->
             tag_int f
               (call f "ocaml_hash"
                  [ untag f count; untag f limit; untag f seed; x ])
         | _ -> assert false));
    ("caml_sys_random_seed", one (fun f _ _ _ ->
         (* The vendored random.ml declares it unit -> int array; the
            entropy underneath is sa_std's getrandom, probed. *)
         let r = fresh f in
         emit f "%s = call @ocaml_random_seed()" r;
         r));
    (* String, Bytes and Array externals, for the vendored official
       sources. This table is now the only mechanism for those
       modules: the older hand-written match in gen_stdlib_module
       went away in the same section, because the vendored .ml
       files carry the module semantics (sort shapes, split, trim,
       Buffer growth) and only the true primitives belong here.
       Byte copying and comparison underneath map onto sa_std's
       memmove and memcmp, probed first for overlap in both
       directions and for the sign of a difference. *)
    ("%string_length", one (fun f _ _ x -> tag_int f (str_len f x)));
    ("%bytes_length", one (fun f _ _ x -> tag_int f (str_len f x)));
    ("%string_safe_get", two (fun f _ _ x i -> get_byte f true x i));
    ("%bytes_safe_get", two (fun f _ _ x i -> get_byte f true x i));
    ("%string_unsafe_get", two (fun f _ _ x i -> get_byte f false x i));
    ("%string_safe_set", ary 3 (fun f -> function
         | [ x; i; c ] -> set_byte f true x i c | _ -> assert false));
    ("%bytes_safe_set", ary 3 (fun f -> function
         | [ x; i; c ] -> set_byte f true x i c | _ -> assert false));
    ("%string_unsafe_set", ary 3 (fun f -> function
         | [ x; i; c ] -> set_byte f false x i c | _ -> assert false));
    ("%bytes_of_string", one (fun _ _ _ x -> x));
    ("caml_create_string", one (fun f _ _ n ->
         checked f "Bytes.create" 0L
           (call f "ocaml_bytes_alloc" [ untag f n ])));
    ("caml_blit_bytes", ary 5 (fun f -> function
         | [ src; so; dst; do_; n ] ->
             emit f "call @ocaml_copy_bytes(%s, %s, %s, %s, %s)" dst
               (untag f do_) src (untag f so) (untag f n);
             unit_reg f
         | _ -> assert false));
    ("caml_blit_string", ary 5 (fun f -> function
         | [ src; so; dst; do_; n ] ->
             emit f "call @ocaml_copy_bytes(%s, %s, %s, %s, %s)" dst
               (untag f do_) src (untag f so) (untag f n);
             unit_reg f
         | _ -> assert false));
    ("caml_fill_bytes", ary 4 (fun f -> function
         | [ x; o; n; c ] ->
             let _ = call f "ocaml_bytes_fill"
                 [ x; untag f o; untag f n; untag f c ] in
             unit_reg f
         | _ -> assert false));
    ("caml_fill_string", ary 4 (fun f -> function
         | [ x; o; n; c ] ->
             let _ = call f "ocaml_bytes_fill"
                 [ x; untag f o; untag f n; untag f c ] in
             unit_reg f
         | _ -> assert false));
    ("caml_string_equal", two (fun f _ _ x y ->
         bool_reg f (test_eq f (call f "ocaml_str_compare" [ x; y ]) 0L)));
    ("caml_bytes_equal", two (fun f _ _ x y ->
         bool_reg f (test_eq f (call f "ocaml_str_compare" [ x; y ]) 0L)));
    ("%caml_string_get16", two (fun f _ _ x i -> tag_int f (get_ne f true 2 x i)));
    ("%caml_bytes_get16", two (fun f _ _ x i -> tag_int f (get_ne f true 2 x i)));
    ("%caml_bytes_get16u", two (fun f _ _ x i -> tag_int f (get_ne f false 2 x i)));
    ("%caml_string_get32", two (fun f _ _ x i ->
         box_sized f 32 (trunc32 f (get_ne f true 4 x i))));
    ("%caml_bytes_get32", two (fun f _ _ x i ->
         box_sized f 32 (trunc32 f (get_ne f true 4 x i))));
    ("%caml_string_get64", two (fun f _ _ x i ->
         box_sized f 64 (get_ne f true 8 x i)));
    ("%caml_bytes_get64", two (fun f _ _ x i ->
         box_sized f 64 (get_ne f true 8 x i)));
    ("%caml_bytes_set16", ary 3 (fun f -> function
         | [ x; i; v ] -> set_ne f true 2 x i (untag f v) | _ -> assert false));
    ("%caml_bytes_set16u", ary 3 (fun f -> function
         | [ x; i; v ] -> set_ne f false 2 x i (untag f v) | _ -> assert false));
    ("%caml_bytes_set32", ary 3 (fun f -> function
         | [ x; i; v ] -> set_ne f true 4 x i (unbox_sized f v) | _ -> assert false));
    ("%caml_bytes_set32u", ary 3 (fun f -> function
         | [ x; i; v ] -> set_ne f false 4 x i (unbox_sized f v) | _ -> assert false));
    ("%caml_bytes_set64", ary 3 (fun f -> function
         | [ x; i; v ] -> set_ne f true 8 x i (unbox_sized f v) | _ -> assert false));
    ("%caml_bytes_set64u", ary 3 (fun f -> function
         | [ x; i; v ] -> set_ne f false 8 x i (unbox_sized f v) | _ -> assert false));
    ("%bswap16", one (fun f _ _ x ->
         tag_int f (call f "ocaml_bswap" [ untag f x; "2" ])));
    ("%bswap_int32", one (fun f _ _ x ->
         box_sized f 32 (trunc32 f (call f "ocaml_bswap" [ unbox_sized f x; "4" ]))));
    ("%bswap_int64", one (fun f _ _ x ->
         box_sized f 64 (call f "ocaml_bswap" [ unbox_sized f x; "8" ])));
    ("%array_length", one (fun f _ _ x -> tag_int f (arr_len f x)));
    ("%floatarray_length", one (fun f _ _ x -> tag_int f (arr_len f x)));
    ("%array_safe_get", two (fun f _ _ a i -> arr_get f true a i));
    ("%array_unsafe_get", two (fun f _ _ a i -> arr_get f false a i));
    ("%floatarray_safe_get", two (fun f _ _ a i -> arr_get f true a i));
    ("%floatarray_unsafe_get", two (fun f _ _ a i -> arr_get f false a i));
    ("%array_safe_set", ary 3 (fun f -> function
         | [ a; i; v ] -> arr_set f true a i v | _ -> assert false));
    ("%array_unsafe_set", ary 3 (fun f -> function
         | [ a; i; v ] -> arr_set f false a i v | _ -> assert false));
    ("%floatarray_safe_set", ary 3 (fun f -> function
         | [ a; i; v ] -> arr_set f true a i v | _ -> assert false));
    ("%floatarray_unsafe_set", ary 3 (fun f -> function
         | [ a; i; v ] -> arr_set f false a i v | _ -> assert false));
    ("caml_make_vect", two (fun f _ _ n v ->
         checked f "Array.make" 0L
           (call f "ocaml_array_make" [ untag f n; v; f.bounce ])));
    ("caml_make_float_vect", one (fun f _ _ n ->
         checked f "Float.Array.create" 0L
           (call f "ocaml_array_create_float" [ untag f n; f.bounce ])));
    ("caml_floatarray_create", one (fun f _ _ n ->
         checked f "Float.Array.create" 0L
           (call f "ocaml_array_create_float" [ untag f n; f.bounce ])));
    ("caml_array_sub", ary 3 (fun f -> function
         | [ a; o; n ] ->
             call f "ocaml_array_sub" [ a; untag f o; untag f n; f.bounce ]
         | _ -> assert false));
    ("caml_array_append", two (fun f _ _ a b ->
         call f "ocaml_array_append" [ a; b; f.bounce ]));
    ("caml_array_concat", one (fun f _ _ l ->
         call f "ocaml_array_concat" [ l; f.bounce ]));
    ("caml_array_blit", ary 5 (fun f -> function
         | [ src; so; dst; do_; n ] ->
             let _ = call f "ocaml_array_blit"
                 [ src; untag f so; dst; untag f do_; untag f n ] in
             unit_reg f
         | _ -> assert false));
    ("caml_array_fill", ary 4 (fun f -> function
         | [ a; o; n; v ] ->
             let _ = call f "ocaml_array_fill" [ a; untag f o; untag f n; v ] in
             unit_reg f
         | _ -> assert false));
    (* The raw fd layer under the OCaml IO runtime, plus the two
       externals the vendored Filename and Out_channel declare.
       Ints cross untagged; pairs come back as real OCaml blocks. *)
    ("ocaml_sa_raw_read", ary 4 (fun f -> function
         | [ fd; buf; ofs; n ] ->
             tag_int f (call f "ocaml_raw_read"
                          [ untag f fd; buf; untag f ofs; untag f n ])
         | _ -> assert false));
    ("ocaml_sa_raw_write", ary 4 (fun f -> function
         | [ fd; buf; ofs; n ] ->
             tag_int f (call f "ocaml_raw_write"
                          [ untag f fd; buf; untag f ofs; untag f n ])
         | _ -> assert false));
    ("ocaml_sa_raw_close", one (fun f _ _ fd ->
         tag_int f (call f "ocaml_raw_close" [ untag f fd ])));
    ("ocaml_sa_raw_open", ary 4 (fun f -> function
         | [ p; fl; perm; custom ] ->
             call f "ocaml_raw_open"
               [ p; untag f fl; untag f perm; untag f custom ]
         | _ -> assert false));
    ("ocaml_sa_raw_seek", ary 3 (fun f -> function
         | [ fd; w; off ] ->
             call f "ocaml_raw_seek" [ untag f fd; untag f w; untag f off ]
         | _ -> assert false));
    ("ocaml_sa_raw_unlink", one (fun f _ _ p ->
         tag_int f (call f "ocaml_raw_unlink" [ p ])));
    ("ocaml_sa_raw_rmdir", one (fun f _ _ p ->
         tag_int f (call f "ocaml_raw_rmdir" [ p ])));
    ("ocaml_sa_raw_mkdir", two (fun f _ _ p perm ->
         tag_int f (call f "ocaml_raw_mkdir" [ p; untag f perm ])));
    ("ocaml_sa_raw_rename", two (fun f _ _ a b ->
         tag_int f (call f "ocaml_raw_rename" [ a; b ])));
    ("ocaml_sa_raw_chdir", one (fun f _ _ p ->
         tag_int f (call f "ocaml_raw_chdir" [ p ])));
    ("ocaml_sa_raw_exists", one (fun f _ _ p ->
         tag_int f (call f "ocaml_raw_exists" [ p ])));
    ("ocaml_sa_raw_readdir", one (fun f _ _ p ->
         call f "ocaml_raw_readdir" [ p ]));
    ("ocaml_sa_raw_command", one (fun f _ _ c ->
         tag_int f (call f "ocaml_raw_command" [ c ])));
    ("ocaml_sa_raw_argv", one (fun f _ _ _ -> call f "ocaml_raw_argv" []));
    ("ocaml_sa_raw_getcwd", one (fun f _ _ _ -> call f "ocaml_raw_getcwd" []));
    (* ococ's own stub shape (lib/shell_select.ml): kind 0=sysname,
       1=machine, 2=release, anything else or any failure is the
       empty string, never an exception. *)
    ("ocaml_uname_field", one (fun f _ _ k ->
         call f "ocaml_uname_field" [ untag f k ]));
    ("ocaml_sa_raw_exe", one (fun f _ _ _ -> call f "ocaml_raw_exe" []));
    ("ocaml_sa_raw_exit", one (fun f _ _ c ->
         emit f "call @ocaml_thr_exit_process(%s)" (untag f c);
         unit_reg f));
    ("ocaml_sa_raw_md5", ary 3 (fun f -> function
         | [ b; ofs; n ] ->
             call f "ocaml_md5_string" [ b; untag f ofs; untag f n ]
         | _ -> assert false));
    (* Raw value access for the marshal code in the OCaml runtime
       unit. These are the only doors into the representation, and
       they are deliberately dumb: tag, size, field, raw word, a
       fresh block, and the address that sharing hashes on. *)
    ("ocaml_sa_val_is_block", one (fun f _ _ x ->
         let odd = fresh f in
         emit f "%s = and %s, 1" odd x;
         let z = fresh f in
         emit f "%s = eq %s, 0" z x;
         let bad = fresh f in
         emit f "%s = or %s, %s" bad odd z;
         let r = fresh f in
         emit f "%s = xor %s, 1" r bad;
         bool_reg f r));
    ("ocaml_sa_val_tag", one (fun f _ _ x ->
         let h = fresh f in
         emit f "%s = load %s-8 as i64" h x;
         let r = fresh f in
         emit f "%s = and %s, 255" r h;
         tag_int f r));
    ("ocaml_sa_val_size", one (fun f _ _ x ->
         let h = fresh f in
         emit f "%s = load %s-8 as i64" h x;
         let r = fresh f in
         emit f "%s = lshr %s, 10" r h;
         tag_int f r));
    ("ocaml_sa_val_field", two (fun f _ _ x i ->
         let off = fresh f in
         emit f "%s = mul %s, 8" off (untag f i);
         let p = fresh f in
         emit f "%s = add %s, %s" p x off;
         let r = fresh f in
         emit f "%s = load %s+0 as i64" r p;
         r));
    ("ocaml_sa_val_set_field", ary 3 (fun f -> function
         | [ x; i; v ] ->
             let off = fresh f in
             emit f "%s = mul %s, 8" off (untag f i);
             let p = fresh f in
             emit f "%s = add %s, %s" p x off;
             emit f "store %s+0, %s as i64" p v;
             unit_reg f
         | _ -> assert false));
    ("ocaml_sa_val_raw_word", two (fun f _ _ x i ->
         let off = fresh f in
         emit f "%s = mul %s, 8" off (untag f i);
         let p = fresh f in
         emit f "%s = add %s, %s" p x off;
         let r = fresh f in
         emit f "%s = load %s+0 as i64" r p;
         box_sized f 64 r));
    ("ocaml_sa_val_set_raw_word", ary 3 (fun f -> function
         | [ x; i; v ] ->
             let off = fresh f in
             emit f "%s = mul %s, 8" off (untag f i);
             let p = fresh f in
             emit f "%s = add %s, %s" p x off;
             emit f "store %s+0, %s as i64" p (unbox_sized f v);
             unit_reg f
         | _ -> assert false));
    ("ocaml_sa_val_new_block", two (fun f _ _ tag n ->
         call f "ocaml_alloc" [ untag f n; untag f tag ]));
    ("ocaml_sa_val_addr", one (fun f _ _ x -> tag_int f x));
    ("ocaml_sa_gc_stat_word", one (fun f _ _ i ->
         tag_int f (call f "ocaml_gc_stat_word" [ untag f i ])));
    (* The exact decimal digits of m*2^e2, in SA. The OCaml spelling
       multiplied base-ten digits one byte at a time through refs,
       and ococ formats a catalog's worth of prices with %.15g every
       time it serializes models: the sim profile put mul_small at
       the top of the request-assembly segment, and an isolated
       %.15g cost 52 microseconds against stock's half. *) 
    ("ocaml_sa_fmt_exact", ary 3 (fun f -> function
         | [ dig; m; e ] ->
             tag_int f
               (call f "ocaml_fmt_exact_digits"
                  [ dig; unbox_sized f m; untag f e ])
         | _ -> assert false));
    ("ocaml_sa_gc_finalise", ary 3 (fun f -> function
         | [ kind; clos; v ] ->
             tag_int f
               (call f "ocaml_gc_finalise_register" [ untag f kind; clos; v ])
         | _ -> assert false));
    (* Marshal's externals, over the wire format in the runtime
       unit. The vendored marshal.ml owns the bounds checks and the
       stock messages around them. *)
    ("caml_output_value", { prim_arity = 3;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "marshal_to_channel" rs) });
    ("caml_output_value_to_bytes", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "marshal_to_bytes" rs) });
    ("caml_output_value_to_string", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "marshal_to_string" rs) });
    ("caml_output_value_to_buffer", { prim_arity = 5;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "marshal_to_buffer" rs) });
    ("caml_input_value", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "marshal_from_channel" rs) });
    ("caml_input_value_from_bytes", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "marshal_from_bytes" rs) });
    ("caml_marshal_data_size", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "marshal_data_size" rs) });
    (* Obj, now that Obj.Ephemeron has a collector under it. The
       loads are the same dumb doors as above; block, dup, with_tag
       and reachable_words have enough shape to live in the runtime
       unit instead. *)
    ("%obj_is_int", one (fun f _ _ x ->
         let r = fresh f in emit f "%s = and %s, 1" r x; bool_reg f r));
    ("%obj_size", one (fun f _ _ x ->
         let h = fresh f in
         emit f "%s = load %s-8 as i64" h x;
         let r = fresh f in
         emit f "%s = lshr %s, 10" r h;
         tag_int f r));
    ("%obj_field", two (fun f _ _ x i ->
         let off = fresh f in
         emit f "%s = mul %s, 8" off (untag f i);
         let p = fresh f in
         emit f "%s = add %s, %s" p x off;
         let r = fresh f in
         emit f "%s = load %s+0 as i64" r p;
         r));
    ("%obj_set_field", ary 3 (fun f -> function
         | [ x; i; v ] ->
             let off = fresh f in
             emit f "%s = mul %s, 8" off (untag f i);
             let p = fresh f in
             emit f "%s = add %s, %s" p x off;
             emit f "store %s+0, %s as i64" p v;
             unit_reg f
         | _ -> assert false));
    ("caml_obj_set_tag", two (fun f _ _ x tag ->
         let h = fresh f in
         emit f "%s = load %s-8 as i64" h x;
         let h2 = fresh f in
         emit f "%s = and %s, -256" h2 h;
         let t = fresh f in
         emit f "%s = and %s, 255" t (untag f tag);
         let h3 = fresh f in
         emit f "%s = or %s, %s" h3 h2 t;
         emit f "store %s-8, %s as i64" x h3;
         unit_reg f));
    ("caml_obj_raw_field", two (fun f _ _ x i ->
         let off = fresh f in
         emit f "%s = mul %s, 8" off (untag f i);
         let p = fresh f in
         emit f "%s = add %s, %s" p x off;
         let r = fresh f in
         emit f "%s = load %s+0 as i64" r p;
         box_sized f 65 r));
    ("caml_obj_set_raw_field", ary 3 (fun f -> function
         | [ x; i; v ] ->
             let off = fresh f in
             emit f "%s = mul %s, 8" off (untag f i);
             let p = fresh f in
             emit f "%s = add %s, %s" p x off;
             emit f "store %s+0, %s as i64" p (unbox_sized f v);
             unit_reg f
         | _ -> assert false));
    ("caml_obj_add_offset", two (fun f _ _ x n ->
         let r = fresh f in
         emit f "%s = add %s, %s" r x (unbox_sized f n);
         r));
    ("caml_floatarray_get", two (fun f _ _ a i -> arr_get f false a i));
    ("caml_floatarray_set", ary 3 (fun f -> function
         | [ a; i; v ] -> arr_set f false a i v | _ -> assert false));
    ("caml_obj_block", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "obj_block_rt" rs) });
    ("caml_obj_dup", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "obj_dup_rt" rs) });
    ("caml_obj_with_tag", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "obj_with_tag_rt" rs) });
    ("caml_obj_reachable_words", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "obj_reachable_rt" rs) });
    (* The ephemeron block operations. Keys start at field 2 and the
       data is field 1, as in weak.h, so Weak and Obj.Ephemeron are
       the same rows with different offsets. Bounds and messages
       belong to the vendored OCaml layer. *)
    ("caml_weak_create", one (fun f _ _ n ->
         call f "ocaml_ephe_create" [ untag f n ]));
    ("caml_ephe_create", one (fun f _ _ n ->
         call f "ocaml_ephe_create" [ untag f n ]));
    ("caml_ephe_set_key", ary 3 (fun f -> function
         | [ e; i; v ] ->
             let k = fresh f in
             emit f "%s = add %s, 2" k (untag f i);
             let off = fresh f in
             emit f "%s = mul %s, 8" off k;
             let p = fresh f in
             emit f "%s = add %s, %s" p e off;
             emit f "store %s+0, %s as i64" p v;
             unit_reg f
         | _ -> assert false));
    ("caml_ephe_unset_key", two (fun f _ _ e i ->
         let k = fresh f in
         emit f "%s = add %s, 2" k (untag f i);
         let off = fresh f in
         emit f "%s = mul %s, 8" off k;
         let p = fresh f in
         emit f "%s = add %s, %s" p e off;
         emit f "store %s+0, 0 as i64" p;
         unit_reg f));
    ("caml_weak_get", two (fun f _ _ e i ->
         let k = fresh f in
         emit f "%s = add %s, 2" k (untag f i);
         call f "ocaml_ephe_get" [ e; k; "0" ]));
    ("caml_ephe_get_key", two (fun f _ _ e i ->
         let k = fresh f in
         emit f "%s = add %s, 2" k (untag f i);
         call f "ocaml_ephe_get" [ e; k; "0" ]));
    ("caml_weak_get_copy", two (fun f _ _ e i ->
         let k = fresh f in
         emit f "%s = add %s, 2" k (untag f i);
         call f "ocaml_ephe_get" [ e; k; "1" ]));
    ("caml_ephe_get_key_copy", two (fun f _ _ e i ->
         let k = fresh f in
         emit f "%s = add %s, 2" k (untag f i);
         call f "ocaml_ephe_get" [ e; k; "1" ]));
    ("caml_weak_check", two (fun f _ _ e i ->
         let k = fresh f in
         emit f "%s = add %s, 2" k (untag f i);
         let off = fresh f in
         emit f "%s = mul %s, 8" off k;
         let p = fresh f in
         emit f "%s = add %s, %s" p e off;
         let v = fresh f in
         emit f "%s = load %s+0 as i64" v p;
         let r = fresh f in
         emit f "%s = ne %s, 0" r v;
         bool_reg f r));
    ("caml_ephe_check_key", two (fun f _ _ e i ->
         let k = fresh f in
         emit f "%s = add %s, 2" k (untag f i);
         let off = fresh f in
         emit f "%s = mul %s, 8" off k;
         let p = fresh f in
         emit f "%s = add %s, %s" p e off;
         let v = fresh f in
         emit f "%s = load %s+0 as i64" v p;
         let r = fresh f in
         emit f "%s = ne %s, 0" r v;
         bool_reg f r));
    ("caml_weak_blit", ary 5 (fun f -> function
         | [ e1; o1; e2; o2; n ] ->
             let a = fresh f in
             emit f "%s = add %s, 2" a (untag f o1);
             let b = fresh f in
             emit f "%s = add %s, 2" b (untag f o2);
             let _ = call f "ocaml_ephe_blit" [ e1; a; e2; b; untag f n ] in
             unit_reg f
         | _ -> assert false));
    ("caml_ephe_blit_key", ary 5 (fun f -> function
         | [ e1; o1; e2; o2; n ] ->
             let a = fresh f in
             emit f "%s = add %s, 2" a (untag f o1);
             let b = fresh f in
             emit f "%s = add %s, 2" b (untag f o2);
             let _ = call f "ocaml_ephe_blit" [ e1; a; e2; b; untag f n ] in
             unit_reg f
         | _ -> assert false));
    ("caml_ephe_get_data", one (fun f _ _ e ->
         call f "ocaml_ephe_get" [ e; "1"; "0" ]));
    ("caml_ephe_get_data_copy", one (fun f _ _ e ->
         call f "ocaml_ephe_get" [ e; "1"; "1" ]));
    ("caml_ephe_set_data", two (fun f _ _ e v ->
         emit f "store %s+8, %s as i64" e v;
         unit_reg f));
    ("caml_ephe_unset_data", one (fun f _ _ e ->
         emit f "store %s+8, 0 as i64" e;
         unit_reg f));
    ("caml_ephe_check_data", one (fun f _ _ e ->
         let v = fresh f in
         emit f "%s = load %s+8 as i64" v e;
         let r = fresh f in
         emit f "%s = ne %s, 0" r v;
         bool_reg f r));
    ("caml_ephe_blit_data", two (fun f _ _ e1 e2 ->
         let v = fresh f in
         emit f "%s = load %s+8 as i64" v e1;
         emit f "store %s+8, %s as i64" e2 v;
         unit_reg f));
    (* Unix's raw layer, same conventions as the channel rows above:
       ints cross untagged, and records come back as real OCaml blocks
       the SA wrappers built. *)
    ("ocaml_sa_u_stat", ary 2 (fun f -> function
         | [ a; b ] -> call f "ocaml_u_stat" [ untag f a; b ]
         | _ -> assert false));
    ("ocaml_sa_u_fstat", ary 1 (fun f -> function
         | [ a ] -> call f "ocaml_u_fstat" [ untag f a ]
         | _ -> assert false));
    ("ocaml_sa_u_pipe", ary 1 (fun f -> function
         | [ a ] -> call f "ocaml_u_pipe" [ untag f a ]
         | _ -> assert false));
    ("ocaml_sa_u_dup2", ary 3 (fun f -> function
         | [ a; b; c ] ->
             tag_int f (call f "ocaml_u_dup2" [ untag f a; untag f b; untag f c ])
         | _ -> assert false));
    ("ocaml_sa_u_fcntl", ary 3 (fun f -> function
         | [ a; b; c ] ->
             tag_int f (call f "ocaml_u_fcntl" [ untag f a; untag f b; untag f c ])
         | _ -> assert false));
    ("ocaml_sa_u_umask", ary 1 (fun f -> function
         | [ a ] -> tag_int f (call f "ocaml_u_umask" [ untag f a ])
         | _ -> assert false));
    ("ocaml_sa_u_access", ary 2 (fun f -> function
         | [ a; b ] -> tag_int f (call f "ocaml_u_access" [ a; untag f b ])
         | _ -> assert false));
    ("ocaml_sa_u_fchmod", ary 2 (fun f -> function
         | [ a; b ] -> tag_int f (call f "ocaml_u_fchmod" [ untag f a; untag f b ])
         | _ -> assert false));
    ("ocaml_sa_u_mkfifo", ary 2 (fun f -> function
         | [ a; b ] -> tag_int f (call f "ocaml_u_mkfifo" [ a; untag f b ])
         | _ -> assert false));
    ("ocaml_sa_u_path_str", ary 2 (fun f -> function
         | [ a; b ] -> call f "ocaml_u_path_str" [ untag f a; b ]
         | _ -> assert false));
    ("ocaml_sa_u_link2", ary 3 (fun f -> function
         | [ a; b; c ] -> tag_int f (call f "ocaml_u_link2" [ untag f a; b; c ])
         | _ -> assert false));
    ("ocaml_sa_u_chmod", ary 2 (fun f -> function
         | [ a; b ] -> tag_int f (call f "ocaml_u_chmod" [ a; untag f b ])
         | _ -> assert false));
    ("ocaml_sa_u_chown", ary 3 (fun f -> function
         | [ a; b; c ] -> tag_int f (call f "ocaml_u_chown" [ a; untag f b; untag f c ])
         | _ -> assert false));
    ("ocaml_sa_u_fchown", ary 3 (fun f -> function
         | [ a; b; c ] -> tag_int f (call f "ocaml_u_fchown" [ untag f a; untag f b; untag f c ])
         | _ -> assert false));
    ("ocaml_sa_u_set_times", ary 3 (fun f -> function
         | [ a; b; c ] -> tag_int f (call f "ocaml_u_set_times" [ a; untag f b; untag f c ])
         | _ -> assert false));
    ("ocaml_sa_u_ftruncate", ary 2 (fun f -> function
         | [ a; b ] -> tag_int f (call f "ocaml_u_ftruncate" [ untag f a; untag f b ])
         | _ -> assert false));
    ("ocaml_sa_u_fsync", ary 1 (fun f -> function
         | [ a ] -> tag_int f (call f "ocaml_u_fsync" [ untag f a ])
         | _ -> assert false));
    ("ocaml_sa_u_chroot", ary 1 (fun f -> function
         | [ a ] -> tag_int f (call f "ocaml_u_chroot" [ a ])
         | _ -> assert false));
    ("ocaml_sa_u_dup", ary 1 (fun f -> function
         | [ a ] -> tag_int f (call f "ocaml_u_dup" [ untag f a ])
         | _ -> assert false));
    ("ocaml_sa_u_isatty", ary 1 (fun f -> function
         | [ a ] -> tag_int f (call f "ocaml_u_isatty" [ untag f a ])
         | _ -> assert false));
    ("ocaml_sa_u_pair", one (fun f _ _ _ -> call f "ocaml_u_pair" []));
    ("ocaml_sa_u_nonblock", ary 2 (fun f -> function
         | [ a; b ] -> tag_int f (call f "ocaml_u_nonblock" [ untag f a; untag f b ])
         | _ -> assert false));
    ("ocaml_sa_u_shutdown", ary 2 (fun f -> function
         | [ a; b ] -> tag_int f (call f "ocaml_u_shutdown" [ untag f a; untag f b ])
         | _ -> assert false));
    ("ocaml_sa_u_sleep_ns", ary 1 (fun f -> function
         | [ a ] -> tag_int f (call f "ocaml_u_sleep_ns" [ untag f a ])
         | _ -> assert false));
    ("ocaml_sa_u_now_ns", one (fun f _ _ _ -> tag_int f (call f "ocaml_u_now_ns" [])));
    ("ocaml_sa_u_ids", one (fun f _ _ _ -> call f "ocaml_u_ids" []));
    ("ocaml_sa_u_raw_enter", ary 1 (fun f -> function
         | [ a ] -> call f "ocaml_u_raw_enter" [ untag f a ]
         | _ -> assert false));
    ("ocaml_sa_u_raw_leave", ary 1 (fun f -> function
         | [ a ] -> tag_int f (call f "ocaml_u_raw_leave" [ untag f a ])
         | _ -> assert false));
    ("ocaml_sa_u_env_set", ary 2 (fun f -> function
         | [ a; b ] -> tag_int f (call f "ocaml_u_env_set" [ a; b ])
         | _ -> assert false));
    ("ocaml_sa_u_term_restore_install", ary 1 (fun f -> function
         | [ a ] ->
             tag_int f (call f "ocaml_u_term_restore_install" [ a ])
         | _ -> assert false));
    ("ocaml_sa_u_term_restore_set_active", ary 1 (fun f -> function
         | [ a ] ->
             tag_int f
               (call f "ocaml_u_term_restore_set_active" [ untag f a ])
         | _ -> assert false));
    ("ocaml_sa_u_env_unset", ary 1 (fun f -> function
         | [ a ] -> tag_int f (call f "ocaml_u_env_unset" [ a ])
         | _ -> assert false));
    ("ocaml_sa_u_spawn", ary 3 (fun f -> function
         | [ a; b; c ] -> call f "ocaml_u_spawn" [ a; b; untag f c ]
         | _ -> assert false));
    ("ocaml_sa_u_execve", ary 4 (fun f -> function
         | [ a; b; c; d ] ->
             tag_int f (call f "ocaml_u_execve" [ a; b; c; untag f d ])
         | _ -> assert false));
    ("ocaml_sa_u_fork", one (fun f _ _ _ ->
         tag_int f (call f "ocaml_u_fork" [])));
    ("ocaml_sa_u_waitpid", ary 2 (fun f -> function
         | [ a; b ] -> call f "ocaml_u_waitpid" [ untag f a; untag f b ]
         | _ -> assert false));
    ("ocaml_sa_u_kill", ary 2 (fun f -> function
         | [ a; b ] -> tag_int f (call f "ocaml_u_kill" [ untag f a; untag f b ])
         | _ -> assert false));
    ("ocaml_sa_u_lockf", ary 3 (fun f -> function
         | [ a; b; c ] ->
             tag_int f (call f "ocaml_u_lockf" [ untag f a; untag f b; untag f c ])
         | _ -> assert false));
    ("ocaml_sa_u_session", ary 3 (fun f -> function
         | [ a; b; c ] ->
             tag_int f (call f "ocaml_u_session" [ untag f a; untag f b; untag f c ])
         | _ -> assert false));
    ("ocaml_sa_signal_disp", ary 2 (fun f -> function
         | [ a; b ] ->
             tag_int f (call f "ocaml_signal_disp" [ untag f a; untag f b ])
         | _ -> assert false));
    ("ocaml_sa_u_alarm_ms", ary 1 (fun f -> function
         | [ a ] -> tag_int f (call f "ocaml_u_alarm_ms" [ untag f a ])
         | _ -> assert false));
    (* The Threads blocking-section doors by their agreed names, for
       OCaml-level code that blocks somewhere SA cannot see. The
       wrappers in the runtime bracket their own externs; these rows
       are the same two entries, not a second mechanism. *)
    ("ocaml_thr_release", one (fun f _ _ _ ->
         let _ = call f "ocaml_thr_release" [] in unit_reg f));
    ("ocaml_thr_acquire", one (fun f _ _ _ ->
         let _ = call f "ocaml_thr_acquire" [] in unit_reg f));
    ("ocaml_sa_pty_spawn", ary 5 (fun f -> function
         | [ a; b; c; d; e ] ->
             call f "ocaml_pty_spawn" [ a; b; untag f c; untag f d; e ]
         | _ -> assert false));
    ("ocaml_sa_pty_read", ary 4 (fun f -> function
         | [ a; b; c; d ] -> call f "ocaml_pty_read" [ untag f a; b; untag f c; untag f d ]
         | _ -> assert false));
    ("ocaml_sa_pty_write", ary 4 (fun f -> function
         | [ a; b; c; d ] -> call f "ocaml_pty_write" [ untag f a; b; untag f c; untag f d ]
         | _ -> assert false));
    ("ocaml_sa_pty_op", ary 4 (fun f -> function
         | [ a; b; c; d ] ->
             call f "ocaml_pty_op" [ untag f a; untag f b; untag f c; untag f d ]
         | _ -> assert false));
    (* Signals, sigmask, itimers, ioctl and the pty master
       descriptor: the exits docs/SIGNALS-BEAR.md specifies, behind
       the capabilities at the top of this file. The OCaml side
       checks ocaml_sa_exits_mask before it calls any of the rest,
       so a backend without the exits never meets its own exit-99
       stub through here. Signal numbers crossing this line are
       always the operating system's; the negative abstract numbers
       are mapped in OCaml, where the table can be read. Masks
       cross as two 32-bit halves, because bit 63 of a u64 mask
       does not fit an OCaml int and signal 64 is real. *)
    ("ocaml_sa_exits_mask", one (fun f _ _ _ ->
         imm_reg f (Int64.of_int (exits_mask ()))));
    ("ocaml_sa_signal_install", ary 3 (fun f -> function
         | [ a; b; c ] ->
             tag_int f (call f "ocaml_signal_install" [ untag f a; b; c ])
         | _ -> assert false));
    ("ocaml_sa_signal_clear", ary 1 (fun f -> function
         | [ a ] ->
             let _ = call f "ocaml_signal_clear" [ untag f a ] in
             unit_reg f
         | _ -> assert false));
    ("ocaml_sa_signal_dispose", ary 2 (fun f -> function
         | [ a; b ] ->
             tag_int f (call f "ocaml_signal_dispose" [ untag f a; untag f b ])
         | _ -> assert false));
    (* The poll runs handlers, and a handler can raise, so the
       exception flag gets checked before the count goes back.
       That check is what makes a raising handler win over the
       EINTR the caller was about to raise, which is what stock
       does, probed. *)
    ("ocaml_sa_signal_poll", { prim_arity = 1;
       prim_gen = (fun f _ _ _ ->
         let r = fresh f in
         emit f "%s = call @ocaml_signal_poll()" r;
         let t = tag_int f r in
         check_exn f;
         t) });
    ("ocaml_sa_sigprocmask", ary 3 (fun f -> function
         | [ a; b; c ] ->
             call f "ocaml_sigprocmask" [ untag f a; untag f b; untag f c ]
         | _ -> assert false));
    ("ocaml_sa_sigpending", one (fun f _ _ _ -> call f "ocaml_sigpending" []));
    ("ocaml_sa_itimer", ary 4 (fun f -> function
         | [ a; b; c; d ] ->
             call f "ocaml_itimer"
               [ untag f a; untag f b; untag f c; untag f d ]
         | _ -> assert false));
    (* ioctl in the raw syscall shape: the third word is a buffer
       address for TCGETS and a plain value for TCFLSH, so the
       table carries two rows rather than making one of them lie
       about its type. *)
    ("ocaml_sa_ioctl_buf", ary 3 (fun f -> function
         | [ a; b; c ] ->
             tag_int f (call f "ocaml_ioctl" [ untag f a; untag f b; c ])
         | _ -> assert false));
    ("ocaml_sa_ioctl_arg", ary 3 (fun f -> function
         | [ a; b; c ] ->
             tag_int f (call f "ocaml_ioctl" [ untag f a; untag f b; untag f c ])
         | _ -> assert false));
    ("ocaml_sa_alarm_ms", ary 1 (fun f -> function
         | [ a ] -> tag_int f (call f "ocaml_alarm_ms" [ untag f a ])
         | _ -> assert false));
    ("ocaml_sa_pty_master_fd", ary 1 (fun f -> function
         | [ a ] -> tag_int f (call f "ocaml_pty_master_fd" [ untag f a ])
         | _ -> assert false));
    (* ococ's two pty C stubs, in their exact shape
       (lib/pty_stubs.c): spawn takes argv, env, cwd, cols and rows
       and answers (pid, master_fd); resize takes the descriptor.
       Both live in unix.ml, because the environment wrapper, the
       program search and the close-on-exec registry are already
       there. Without the master-descriptor exit they raise by
       name; the handle layer above stays available either way. *)
    ("ocaml_pty_spawn", { prim_arity = 5;
       prim_gen = (fun f _ loc rs ->
         apply_unit f loc "Unix" "pty_spawn_stub" rs) });
    ("ocaml_pty_resize", { prim_arity = 3;
       prim_gen = (fun f _ loc rs ->
         apply_unit f loc "Unix" "pty_resize_stub" rs) });
    (* ococ 0.1.48's terminal-restore C stubs (lib/term_stubs.c):
       install takes the caller's restore escape sequence, set_active
       flips the flag the signal handler consults. Both live in
       unix.ml behind the term_restore exit capability, because a
       backend before bear a9b027e answers the externs with its
       exit-99 stub and the caller only ever wanted a best-effort
       restore. Without the capability they raise by name, which
       ococ's try wrappers swallow exactly as they swallow a
       failed sigaction in the C. *)
    ("ocaml_term_restore_install", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_regs f
           (unit_value f loc "Unix" "term_restore_install_stub") rs) });
    ("ocaml_term_restore_set_active", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_regs f
           (unit_value f loc "Unix" "term_restore_set_active_stub")
           rs) });
    (* ococ 0.1.42 added a third pty C stub, ocaml_unsetenv: a bare
       unsetenv(3) whose result the C ignores. It lives in unix.ml
       beside putenv, because that layer keeps the environment's
       truth and a removal has to move both its list and the
       backend table Sys.getenv reads. *)
    ("ocaml_unsetenv", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_unit f loc "Unix" "unsetenv_stub" rs) });
    ("ocaml_sa_u_epoll", ary 3 (fun f -> function
         | [ a; b; c ] -> call f "ocaml_u_epoll" [ a; b; untag f c ]
         | _ -> assert false));
    ("ocaml_sa_u_tcp_listen", ary 2 (fun f -> function
         | [ a; b ] -> call f "ocaml_u_tcp_listen" [ a; untag f b ]
         | _ -> assert false));
    ("ocaml_sa_u_tcp_connect", ary 2 (fun f -> function
         | [ a; b ] -> call f "ocaml_u_tcp_connect" [ a; untag f b ]
         | _ -> assert false));
    ("ocaml_sa_u_unix_listen", ary 1 (fun f -> function
         | [ a ] -> call f "ocaml_u_unix_listen" [ a ]
         | _ -> assert false));
    ("ocaml_sa_u_unix_connect", ary 1 (fun f -> function
         | [ a ] -> call f "ocaml_u_unix_connect" [ a ]
         | _ -> assert false));
    ("ocaml_sa_u_accept", ary 2 (fun f -> function
         | [ a; b ] -> call f "ocaml_u_accept" [ untag f a; untag f b ]
         | _ -> assert false));
    ("ocaml_sa_u_peek", ary 4 (fun f -> function
         | [ a; b; c; d ] -> tag_int f (call f "ocaml_u_peek" [ untag f a; b; untag f c; untag f d ])
         | _ -> assert false));
    ("ocaml_sa_u_sockopt_int", ary 5 (fun f -> function
         | [ a; b; c; d; e ] -> call f "ocaml_u_sockopt_int" [ untag f a; untag f b; untag f c; untag f d; untag f e ]
         | _ -> assert false));
    ("ocaml_sa_u_sockopt_time", ary 4 (fun f -> function
         | [ a; b; c; d ] -> tag_int f (call f "ocaml_u_sockopt_time" [ untag f a; untag f b; untag f c; untag f d ])
         | _ -> assert false));
    ("ocaml_sa_u_resolve", ary 2 (fun f -> function
         | [ a; b ] -> call f "ocaml_u_resolve" [ a; untag f b ]
         | _ -> assert false));
    (* The channel and close-on-exec bridges into the runtime unit,
       which owns both because Sys.command needs the registry and
       this unit cannot see the runtime's types. *)
    ("ocaml_sa_chan_in", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "chan_of_fd_in" rs) });
    ("ocaml_sa_chan_out", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "chan_of_fd_out" rs) });
    ("ocaml_sa_fd_of_chan", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "fd_of_chan" rs) });
    ("ocaml_sa_cloexec_set", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "cloexec_set" rs) });
    ("ocaml_sa_cloexec_closings", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "cloexec_closings" rs) });
    ("ocaml_sa_cloexec_list", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "cloexec_list" rs) });
    ("ocaml_sa_strerror", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "strerror" rs) });
    ("caml_sys_open", { prim_arity = 3;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "open_desc" rs) });
    ("caml_sys_close", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "close_desc" rs) });
    ("caml_ml_set_buffered", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "set_buffered" rs) });
    ("caml_ml_is_buffered", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "is_buffered" rs) });
    (* Printexc's backtrace externals. This compiler records no call
       stack at a raise -- exceptions travel as a flag in the bounce
       buffer and the shadow stack holds GC roots, not function
       identity -- so there is no trace to hand out, and these rows
       do not invent one. They answer the way stock 4.14.1 answers a
       program that never turned recording on, probed rather than
       remembered: an empty raw backtrace, which the vendored
       printexc.ml then turns into backtrace_slots None and
       get_backtrace "" by its own logic, and get_raw_backtrace_slot
       raises stock's exact Invalid_argument because every index
       into an empty trace really is out of bounds.
       record_backtrace accepts the flag and does nothing with it,
       since ococ calls it unconditionally at startup and refusing
       would take the program down over diagnostics; the honesty
       lives in backtrace_status, which stays false, because we are
       not recording and a program that asks should hear that.
       get_callstack is empty for the same reason, where stock
       answers real frames even with recording off. That is a
       deviation, listed as one in the section result, not a shape
       stock ever produces. A forged nonempty raw backtrace (only
       Obj.magic can make one here) makes the converter raise
       Failure, which is stock's own cannot-convert signal and what
       printexc.ml already catches into None. *)
    ("caml_get_exception_raw_backtrace",
     one (fun f _ _ _ -> empty_array_reg f));
    ("caml_get_current_callstack",
     one (fun f _ _ _ -> empty_array_reg f));
    ("%raise_with_backtrace", two (fun f _ _ exn _bt ->
         (* The exception itself re-raises untouched, which is the
            part programs depend on; the trace argument is empty
            here as it is everywhere else in the section. *)
         raise_value f exn;
         unit_reg f));
    ("caml_convert_raw_backtrace", one (fun f _ _ bt ->
         let n = call f "ocaml_array_len" [ bt ] in
         let nonempty = fresh f in
         emit f "%s = ne %s, 0" nonempty n;
         raise_if f nonempty
           (fun () ->
             raise_builtin f "Failure"
               [ gen_string_literal f
                   "ocaml-sa: no backtrace was recorded, so there is \
                    nothing to convert" ]);
         empty_array_reg f));
    ("caml_raw_backtrace_slot", two (fun f _ _ _ _ ->
         raise_invalid f
           "Printexc.get_raw_backtrace_slot: index out of bounds";
         unit_reg f));
    ("caml_convert_raw_backtrace_slot", one (fun f _ _ _ ->
         raise_invalid f
           "ocaml-sa: backtrace slots do not exist here, because no \
            backtrace is recorded";
         unit_reg f));
    ("caml_raw_backtrace_next_slot", one (fun f _ _ _ ->
         raise_invalid f
           "ocaml-sa: backtrace slots do not exist here, because no \
            backtrace is recorded";
         unit_reg f));
    ("caml_record_backtrace", one (fun f _ _ _ -> unit_reg f));
    ("caml_backtrace_status", one (fun f _ _ _ -> imm_reg f 0L));
    (* Zero means the debug info question does not arise, which is
       true: there is no bytecode file to be missing or corrupt, and
       printexc.ml only prints its error table for negative answers. *)
    ("caml_ml_debug_info_status", one (fun f _ _ _ -> imm_reg f 0L));
    (* The named-value registry does not exist. Printexc's
       initializer registers its uncaught handler through here, and
       the driver wires that handler in directly instead (see
       L_UNCAUGHT), so dropping the registration loses nothing for
       Printexc. Callback.register would need a real registry and a
       way for outside code to call in, which is the dlopen
       trampoline conversation, not this row quietly pretending. *)
    ("caml_register_named_value", two (fun f _ _ _ _ -> unit_reg f));
    (* notty's two C stubs, the only native code in the whole
       library: everything else in notty_unix.ml goes through the
       Unix module we already have. The window size maps onto the
       backend's sa_term_winsize (see ocaml_notty_winsize for the
       probe), and the winch number is Linux's SIGWINCH, 28, which
       is a fact about the target rather than a guess. Handing out
       the number does not make resize work, though. Term.create
       passes it to Sys.signal with Signal_handle, and the backend
       has no signal handler exit, so that call raises Failure
       exactly as it does for any other handler. That refusal is
       deliberate and stays; docs/NOTTY-BEAR.md carries the exit we
       actually need. *)
    ("caml_notty_winsize", one (fun f _ _ fd ->
         tag_int f (call f "ocaml_notty_winsize" [ untag f fd ])));
    ("caml_notty_winch_number", one (fun f _ _ _ -> imm_reg f 28L));
    (* The scheduler's SA entries, for the runtime unit's thread
       core. The fixed names are ocaml_thr_current, ocaml_thr_release,
       ocaml_thr_acquire, ocaml_thr_tick, ocaml_thr_park and
       ocaml_thr_wake; the rows here are the OCaml-shaped subset,
       with ids crossing untagged and the descriptor itself never
       leaving SA. *)
    ("ocaml_sa_thr_spawn", one (fun f _ _ th ->
         tag_int f (call f "ocaml_thr_spawn" [ th ])));
    ("ocaml_sa_thr_park", one (fun f _ _ _ ->
         emit f "call @ocaml_thr_park()"; unit_reg f));
    ("ocaml_sa_thr_wake", one (fun f _ _ id ->
         emit f "call @ocaml_thr_wake(%s)" (untag f id); unit_reg f));
    ("ocaml_sa_thr_current_id", one (fun f _ _ _ ->
         tag_int f (call f "ocaml_thr_current_id" [])));
    ("ocaml_sa_thr_yield", one (fun f _ _ _ ->
         let _ = call f "ocaml_thr_yield_now" [] in unit_reg f));
    ("ocaml_sa_thr_finish", one (fun f _ _ _ ->
         let _ = call f "ocaml_thr_finish" [] in unit_reg f));
    ("ocaml_sa_thr_token", one (fun f _ _ _ -> call f "ocaml_thr_token" []));
    ("ocaml_sa_thr_print_uncaught", ary 3 (fun f -> function
         | [ id; e; k ] ->
             let _ = call f "ocaml_thr_print_uncaught"
                 [ untag f id; e; untag f k ] in
             unit_reg f
         | _ -> assert false));
    (* Bridges from the five Threads surface files into the runtime
       unit, which owns the records because the channels need the
       same locks and compile first. One row per face; the records
       themselves never get a second definition. *)
    ("ocaml_sa_thr_mutex_create", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_mutex_create" rs) });
    ("ocaml_sa_thr_mutex_lock", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_mutex_lock" rs) });
    ("ocaml_sa_thr_mutex_try_lock", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_mutex_try_lock" rs) });
    ("ocaml_sa_thr_mutex_unlock", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_mutex_unlock" rs) });
    ("ocaml_sa_thr_condition_create", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_condition_create" rs) });
    ("ocaml_sa_thr_condition_wait", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_condition_wait" rs) });
    ("ocaml_sa_thr_condition_signal", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_condition_signal" rs) });
    ("ocaml_sa_thr_condition_broadcast", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_condition_broadcast" rs) });
    ("ocaml_sa_thr_thread_create", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_thread_create" rs) });
    ("ocaml_sa_thr_self", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_self" rs) });
    ("ocaml_sa_thr_thread_id", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_thread_id" rs) });
    ("ocaml_sa_thr_join", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_join" rs) });
    ("ocaml_sa_thr_exit", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_exit" rs) });
    ("ocaml_sa_thr_after_fork_child", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_after_fork_child" rs) });
    ("ocaml_sa_thr_delay", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_delay" rs) });
    ("ocaml_sa_thr_yield_fn", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_yield_fn" rs) });
    ("ocaml_sa_thr_sem_counting_make", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_sem_counting_make" rs) });
    ("ocaml_sa_thr_sem_binary_make", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_sem_binary_make" rs) });
    ("ocaml_sa_thr_sem_release", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_sem_release" rs) });
    ("ocaml_sa_thr_sem_acquire", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_sem_acquire" rs) });
    ("ocaml_sa_thr_sem_try_acquire", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_sem_try_acquire" rs) });
    ("ocaml_sa_thr_sem_get_value", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_sem_get_value" rs) });
    ("ocaml_sa_thr_event_new_channel", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_event_new_channel" rs) });
    ("ocaml_sa_thr_event_send", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_event_send" rs) });
    ("ocaml_sa_thr_event_receive", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_event_receive" rs) });
    ("ocaml_sa_thr_event_always", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_event_always" rs) });
    ("ocaml_sa_thr_event_choose", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_event_choose" rs) });
    ("ocaml_sa_thr_event_wrap", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_event_wrap" rs) });
    ("ocaml_sa_thr_event_wrap_abort", { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_event_wrap_abort" rs) });
    ("ocaml_sa_thr_event_guard", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_event_guard" rs) });
    ("ocaml_sa_thr_event_sync", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_event_sync" rs) });
    ("ocaml_sa_thr_event_poll", { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "thr_event_poll" rs) }) ]

and module_prims : ((string * string) * prim_entry) list =
  (* Fun's rows here predate the vendored unit and stay for shapes
     that reach the table without it; a program that mentions Fun
     gets stdlib/fun.ml, registered printer and all. *)
  (* Obj is vendored whole now that Obj.Ephemeron has a collector
     under it. These rows stay for programs that touch repr or size
     without pulling the unit in -- the vendored Hashtbl tells a
     current table from an old one by block size, and that should
     not cost a whole unit. The Array rows below exist for the same
     reason in reverse: the runtime unit's marshal tables use array
     indexing, and a program that only prints a line should not
     vendor Array for it. *)
  [ (("Array", "get"),
     { prim_arity = 2;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ a; i ] ->
             let n = fresh f in
             emit f "%s = call @ocaml_array_len(%s)" n a;
             let bad = fresh f in
             emit f "%s = call @ocaml_check_range(%s, %s, 1)" bad n (untag f i);
             raise_if f (test_eq f bad 1L)
               (fun () -> raise_invalid f "index out of bounds");
             let r = fresh f in
             emit f "%s = call @ocaml_array_get_word(%s, %s)" r a (untag f i);
             r
         | _ -> assert false) });
    (("Array", "set"),
     { prim_arity = 3;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ a; i; v ] ->
             let n = fresh f in
             emit f "%s = call @ocaml_array_len(%s)" n a;
             let bad = fresh f in
             emit f "%s = call @ocaml_check_range(%s, %s, 1)" bad n (untag f i);
             raise_if f (test_eq f bad 1L)
               (fun () -> raise_invalid f "index out of bounds");
             emit f "call @ocaml_array_set_word(%s, %s, %s)" a (untag f i) v;
             unit_reg f
         | _ -> assert false) });
    (("Array", "unsafe_get"),
     { prim_arity = 2;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ a; i ] ->
             let r = fresh f in
             emit f "%s = call @ocaml_array_get_word(%s, %s)" r a (untag f i);
             r
         | _ -> assert false) });
    (("Array", "unsafe_set"),
     { prim_arity = 3;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ a; i; v ] ->
             emit f "call @ocaml_array_set_word(%s, %s, %s)" a (untag f i) v;
             unit_reg f
         | _ -> assert false) });
    (("Obj", "repr"),
     { prim_arity = 1;
       prim_gen = (fun _ _ _ rs -> match rs with [ x ] -> x | _ -> assert false) });
    (("Obj", "obj"),
     { prim_arity = 1;
       prim_gen = (fun _ _ _ rs -> match rs with [ x ] -> x | _ -> assert false) });
    (("Obj", "magic"),
     { prim_arity = 1;
       prim_gen = (fun _ _ _ rs -> match rs with [ x ] -> x | _ -> assert false) });
    (("Obj", "size"),
     { prim_arity = 1;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ x ] ->
             let h = fresh f in
             emit f "%s = load %s-8 as i64" h x;
             let r = fresh f in
             emit f "%s = lshr %s, 10" r h;
             tag_int f r
         | _ -> assert false) });
    (("Obj", "tag"),
     { prim_arity = 1;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ x ] ->
             let r = fresh f in
             emit f "%s = call @ocaml_obj_tag(%s)" r x;
             tag_int f r
         | _ -> assert false) });
    (("Obj", "is_int"),
     { prim_arity = 1;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ x ] ->
             let r = fresh f in
             emit f "%s = and %s, 1" r x;
             bool_reg f r
         | _ -> assert false) });
    (("Sys", "getenv"),
     { prim_arity = 1;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ x ] ->
             let r = fresh f in
             emit f "%s = call @ocaml_getenv(%s)" r x;
             raise_if f (test_eq f r 0L)
               (fun () -> raise_builtin f "Not_found" []);
             r
         | _ -> assert false) });
    (("Sys", "getenv_opt"),
     { prim_arity = 1;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ x ] ->
             let r = fresh f in
             emit f "%s = call @ocaml_getenv(%s)" r x;
             let out = fresh f in
             let ln = fresh_label f "ENVNONE" in
             let ls = fresh_label f "ENVSOME" in
             let lj = fresh_label f "ENVJOIN" in
             emit f "br %s -> %s, %s" (test_eq f r 0L) ln ls;
             label f ln;
             emit f "%s = add %s, 0" out (imm_reg f 0L);
             emit f "jmp %s" lj;
             label f ls;
             emit f "%s = add %s, 0" out (alloc_block f 0 [ r ]);
             emit f "jmp %s" lj;
             label f lj;
             out
         | _ -> assert false) });
    (* Digest's string face. The official digest.ml is not vendored
       whole because file and channel need real file IO, which is
       the IO section's work; these rows follow its shape exactly,
       including which name a bad substring raises under. The MD5
       itself is sa_std's, probed against hashlib. *)
    (("Digest", "string"),
     { prim_arity = 1;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ s ] ->
             let n = fresh f in
             emit f "%s = call @ocaml_str_len(%s)" n s;
             let r = fresh f in
             emit f "%s = call @ocaml_md5_string(%s, 0, %s)" r s n;
             r
         | _ -> assert false) });
    (("Digest", "bytes"),
     { prim_arity = 1;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ s ] ->
             let n = fresh f in
             emit f "%s = call @ocaml_str_len(%s)" n s;
             let r = fresh f in
             emit f "%s = call @ocaml_md5_string(%s, 0, %s)" r s n;
             r
         | _ -> assert false) });
    (("Digest", "substring"),
     { prim_arity = 3;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ s; ofs; len ] ->
             let total = fresh f in
             emit f "%s = call @ocaml_str_len(%s)" total s;
             let bad = fresh f in
             emit f "%s = call @ocaml_check_range(%s, %s, %s)" bad total
               (untag f ofs) (untag f len);
             raise_if f (test_eq f bad 1L)
               (fun () -> raise_invalid f "Digest.substring");
             let r = fresh f in
             emit f "%s = call @ocaml_md5_string(%s, %s, %s)" r s
               (untag f ofs) (untag f len);
             r
         | _ -> assert false) });
    (("Digest", "subbytes"),
     { prim_arity = 3;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ s; ofs; len ] ->
             let total = fresh f in
             emit f "%s = call @ocaml_str_len(%s)" total s;
             let bad = fresh f in
             emit f "%s = call @ocaml_check_range(%s, %s, %s)" bad total
               (untag f ofs) (untag f len);
             (* digest.ml routes subbytes through substring, so the
                message says substring in stock too. *)
             raise_if f (test_eq f bad 1L)
               (fun () -> raise_invalid f "Digest.substring");
             let r = fresh f in
             emit f "%s = call @ocaml_md5_string(%s, %s, %s)" r s
               (untag f ofs) (untag f len);
             r
         | _ -> assert false) });
    (("Digest", "to_hex"),
     { prim_arity = 1;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ d ] ->
             let r = fresh f in
             emit f "%s = call @ocaml_digest_to_hex(%s)" r d;
             raise_if f (test_eq f r 0L)
               (fun () -> raise_invalid f "Digest.to_hex");
             r
         | _ -> assert false) });
    (("Digest", "from_hex"),
     { prim_arity = 1;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ s ] ->
             let r = fresh f in
             emit f "%s = call @ocaml_digest_from_hex(%s)" r s;
             raise_if f (test_eq f r 0L)
               (fun () -> raise_invalid f "Digest.from_hex");
             r
         | _ -> assert false) });
    (("Digest", "compare"),
     { prim_arity = 2;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ a; b ] ->
             let r = fresh f in
             emit f "%s = call @ocaml_str_compare(%s, %s)" r a b;
             tag_int f r
         | _ -> assert false) });
    (("Digest", "equal"),
     { prim_arity = 2;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ a; b ] ->
             let r = fresh f in
             emit f "%s = call @ocaml_str_compare(%s, %s)" r a b;
             bool_reg f (test_eq f r 0L)
         | _ -> assert false) });
    (("Digest", "output"),
     { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "output_string" rs) });
    (("Digest", "channel"),
     { prim_arity = 2;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "digest_channel" rs) });
    (("Digest", "file"),
     { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "digest_file" rs) });
    (("Digest", "input"),
     { prim_arity = 1;
       prim_gen = (fun f _ loc rs ->
         apply_runtime f loc "digest_input" rs) });
    (("Fun", "const"),
     { prim_arity = 2;
       prim_gen = (fun _ _ _ rs ->
         match rs with [ c; _ ] -> c | _ -> assert false) });
    (("Fun", "flip"),
     { prim_arity = 3;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ fn; x; y ] -> apply_regs f fn [ y; x ]
         | _ -> assert false) });
    (("Fun", "negate"),
     { prim_arity = 2;
       prim_gen = (fun f _ _ rs ->
         match rs with
         | [ p; v ] ->
             let r0 = apply_regs f p [ v ] in
             let r = fresh f in
             emit f "%s = xor %s, 2" r r0;
             r
         | _ -> assert false) }) ]

and gen_stdlib f env loc name args =
  (* Two operands, right one first, as 4.14.1 does it. *)
  let two () =
    match args with
    | [ a; b ] ->
        let y = gen f env b in
        let x = gen f env a in
        (a, x, y)
    | _ -> unsupported loc "operator %s with %d arguments" name (List.length args)
  in
  let binop op trunc =
    let _, x, y = two () in
    let x = untag f x and y = untag f y in
    let r = fresh f in
    emit f "%s = %s %s, %s" r op x y;
    tag_int f (if trunc then trunc63 f r else r)
  in
  (* Comparisons split three ways now. Physical equality is always a
     word test. Immediates keep their ordering under tagging, so they
     still compare in one instruction. Heap and opaque types go to
     the runtime compare, which walks blocks by header exactly as
     4.14.1 does; strings and floats cannot reach it because every
     boundary refuses them. *)
  let runtime_cmp total x y =
    let r = fresh f in
    emit f "%s = call @ocaml_compare(%s, %s, %d)" r x y total;
    (* 2 is the runtime saying it met a closure; the message is
       stock 4.14.1's, probed. *)
    raise_if f (test_eq f r 2L)
      (fun () -> raise_invalid f "compare: functional value");
    r
  in
  (* A relational compare returns 3 when it met NaN anywhere inside,
     because stock says every ordering against NaN is false while
     <> is true, and that holds nested in lists and through type
     variables too, probed. Only compare asks for the total order,
     where NaN sorts before everything. *)
  let cmp_bool op k =
    let eqc n = test_eq f k n in
    let either a b =
      let r = fresh f in
      emit f "%s = or %s, %s" r a b;
      r
    in
    match op with
    | "eq" -> eqc 0L
    | "ne" ->
        let r = fresh f in
        emit f "%s = ne %s, 0" r k;
        r
    | "slt" -> eqc (-1L)
    | "sgt" -> eqc 1L
    | "sle" -> either (eqc (-1L)) (eqc 0L)
    | _ -> either (eqc 1L) (eqc 0L)
  in
  let compare_op op =
    let a, x, y = two () in
    let c = classify a.exp_env a.exp_type in
    (match c with
     | TOther _ -> unsupported loc "comparison on %s" (ty_name c)
     | _ -> ());
    if is_word c then begin
      let r = fresh f in
      emit f "%s = %s %s, %s" r op x y;
      bool_reg f r
    end else bool_reg f (cmp_bool op (runtime_cmp 0 x y))
  in
  let physical op =
    let _, x, y = two () in
    let r = fresh f in
    emit f "%s = %s %s, %s" r op x y;
    bool_reg f r
  in
  let divmod op =
    let _, x, y = two () in
    let x = untag f x and y = untag f y in
    let z = fresh f in
    emit f "%s = eq %s, 0" z y;
    let lp = fresh_label f "DIVZERO" in
    let lo = fresh_label f "DIVOK" in
    emit f "br %s -> %s, %s" z lp lo;
    label f lp;
    raise_builtin f "Division_by_zero" [];
    label f lo;
    let r = fresh f in
    emit f "%s = %s %s, %s" r op x y;
    tag_int f (trunc63 f r)
  in
  let short_circuit is_and =
    match args with
    | [ a; b ] ->
        let x = untag f (gen f env a) in
        let r = fresh f in
        let l_rhs = fresh_label f "RHS" in
        let l_short = fresh_label f "SHORT" in
        let l_join = fresh_label f "JOIN" in
        if is_and then emit f "br %s -> %s, %s" x l_rhs l_short
        else emit f "br %s -> %s, %s" x l_short l_rhs;
        label f l_rhs;
        let y = gen f env b in
        emit f "%s = add %s, 0" r y;
        emit f "jmp %s" l_join;
        label f l_short;
        emit f "%s = %d" r (if is_and then 1 else 3);
        emit f "jmp %s" l_join;
        label f l_join;
        r
    | _ -> unsupported loc "operator %s with %d arguments" name (List.length args)
  in
  let choose is_min =
    let a, x, y = two () in
    let c = classify a.exp_env a.exp_type in
    (match c with
     | TOther _ -> unsupported loc "%s on %s" name (ty_name c)
     | _ -> ());
    let k =
      if is_word c then begin
        let k = fresh f in
        emit f "%s = %s %s, %s" k (if is_min then "sle" else "sge") x y;
        k
      end else cmp_bool (if is_min then "sle" else "sge") (runtime_cmp 0 x y)
    in
    let r = fresh f in
    let lt = fresh_label f "PICKA" in
    let le = fresh_label f "PICKB" in
    let lj = fresh_label f "JOIN" in
    emit f "br %s -> %s, %s" k lt le;
    label f lt;
    emit f "%s = add %s, 0" r x;
    emit f "jmp %s" lj;
    label f le;
    emit f "%s = add %s, 0" r y;
    emit f "jmp %s" lj;
    label f lj;
    r
  in
  let one k =
    match args with [ a ] -> k a | _ -> unsupported loc "%s with %d arguments" name (List.length args)
  in
  (* Float operands unbox, one SA float instruction works on the bit
     patterns, and the result boxes again. The backend's fcmp family
     is not used for OCaml comparisons: a probe showed fcmp_eq, lt and
     le all answer 1 against NaN, so comparisons go through the
     runtime, which knows the unordered case. *)
  let fbinop op =
    let _, x, y = two () in
    let r = fresh f in
    emit f "%s = %s %s, %s" r op (unbox_float f x) (unbox_float f y);
    box_float f r
  in
  let fcall1 fn a =
    let r = fresh f in
    emit f "%s = call @%s(%s)" r fn (unbox_float f (gen f env a));
    box_float f r
  in
  let fcall2 fn =
    let _, x, y = two () in
    let r = fresh f in
    emit f "%s = call @%s(%s, %s)" r fn (unbox_float f x) (unbox_float f y);
    box_float f r
  in
  match name with
  | "+" -> binop "add" true
  | "-" -> binop "sub" true
  | "*" -> binop "mul" true
  | "/" -> divmod "sdiv"
  | "mod" -> divmod "srem"
  | "land" -> binop "and" false
  | "lor" -> binop "or" false
  | "lxor" -> binop "xor" false
  | "lsl" -> binop "shl" true
  | "asr" -> binop "ashr" false
  | "lsr" ->
      let _, x, y = two () in
      let x = untag f x and y = untag f y in
      let sh = fresh f in
      emit f "%s = shl %s, 1" sh x;
      let n = fresh f in
      emit f "%s = add %s, 1" n y;
      let r = fresh f in
      emit f "%s = lshr %s, %s" r sh n;
      tag_int f r
  | "=" -> compare_op "eq"
  | "<>" -> compare_op "ne"
  | "==" -> physical "eq"
  | "!=" -> physical "ne"
  | "<" -> compare_op "slt"
  | "<=" -> compare_op "sle"
  | ">" -> compare_op "sgt"
  | ">=" -> compare_op "sge"
  | "compare" ->
      let a, x, y = two () in
      let c = classify a.exp_env a.exp_type in
      (match c with
         | TOther _ -> unsupported loc "comparison on %s" (ty_name c)
       | _ -> ());
      if is_word c then begin
        let lt_ = fresh f in
        emit f "%s = slt %s, %s" lt_ x y;
        let r = fresh f in
        let l1 = fresh_label f "CLT" in
        let l2 = fresh_label f "CGE" in
        let l3 = fresh_label f "CGT" in
        let l4 = fresh_label f "CEQ" in
        let lj = fresh_label f "JOIN" in
        emit f "br %s -> %s, %s" lt_ l1 l2;
        label f l1; emit f "%s = -1" r; emit f "jmp %s" lj;
        label f l2;
        let gt = fresh f in
        emit f "%s = sgt %s, %s" gt x y;
        emit f "br %s -> %s, %s" gt l3 l4;
        label f l3; emit f "%s = 1" r; emit f "jmp %s" lj;
        label f l4; emit f "%s = 0" r; emit f "jmp %s" lj;
        label f lj;
        tag_int f r
      end else
        tag_int f (runtime_cmp 1 x y)
  | "min" -> choose true
  | "max" -> choose false
  | "&&" | "&" -> short_circuit true
  | "||" | "or" -> short_circuit false
  (* The pipeline and its mirror. The type checker rewrites most
     pipelines into plain applications itself -- x |> List.map f
     never reaches us as (|>) -- but a function literal on the
     right, x |> fun (n, t) -> ..., stays a Stdlib call, and so
     does (|>) used as a value. Stock evaluates the value before
     the function on both spellings, probed with effects on each
     side, so both do that here. Tail position gets its own case in
     gen_tail, because a loop written as a pipeline still has to
     bounce rather than nest applies. *)
  | "|>" | "@@" -> (
      match args with
      | [ a; b ] ->
          let value, fn = if name = "|>" then (a, b) else (b, a) in
          let v = gen f env value in
          apply_regs f (gen f env fn) [ v ]
      | _ -> unsupported loc "operator %s with %d arguments" name (List.length args))
  | "not" ->
      one (fun a ->
          let x = gen f env a in
          let r = fresh f in
          emit f "%s = xor %s, 2" r x;
          r)
  | "~-" ->
      one (fun a ->
          let x = untag f (gen f env a) in
          let r = fresh f in
          emit f "%s = sub 0, %s" r x;
          tag_int f (trunc63 f r))
  | "~+" -> one (gen f env)
  | "succ" ->
      one (fun a ->
          let x = untag f (gen f env a) in
          let r = fresh f in
          emit f "%s = add %s, 1" r x;
          tag_int f (trunc63 f r))
  | "pred" ->
      one (fun a ->
          let x = untag f (gen f env a) in
          let r = fresh f in
          emit f "%s = sub %s, 1" r x;
          tag_int f (trunc63 f r))
  | "lnot" ->
      one (fun a ->
          let x = untag f (gen f env a) in
          let r = fresh f in
          emit f "%s = not %s" r x;
          tag_int f (trunc63 f r))
  | "abs" ->
      one (fun a ->
          let x = untag f (gen f env a) in
          let c = fresh f in
          emit f "%s = slt %s, 0" c x;
          let r = fresh f in
          let lt = fresh_label f "ABS" in
          let le = fresh_label f "POS" in
          let lj = fresh_label f "JOIN" in
          emit f "br %s -> %s, %s" c lt le;
          label f lt;
          let m = fresh f in
          emit f "%s = sub 0, %s" m x;
          let m = trunc63 f m in
          emit f "%s = add %s, 0" r m;
          emit f "jmp %s" lj;
          label f le;
          emit f "%s = add %s, 0" r x;
          emit f "jmp %s" lj;
          label f lj;
          tag_int f r)
  | "int_of_char" -> one (gen f env)
  | "ignore" ->
      one (fun a ->
          let _ = gen f env a in
          unit_reg f)
  | "fst" ->
      one (fun a ->
          let p = gen f env a in
          let r = fresh f in
          emit f "%s = load %s+0 as i64" r p;
          r)
  | "snd" ->
      one (fun a ->
          let p = gen f env a in
          let r = fresh f in
          emit f "%s = load %s+8 as i64" r p;
          r)
  (* A ref is a real one-field heap block now, so it escapes,
     aliases and lives in lists like any other value. *)
  | "ref" ->
      one (fun a ->
          let _ = require_value a.exp_loc "a ref cell" a.exp_env a.exp_type in
          alloc_block f 0 [ gen f env a ])
  | "!" ->
      one (fun a ->
          let p = gen f env a in
          let r = fresh f in
          emit f "%s = load %s+0 as i64" r p;
          r)
  | ":=" -> (
      match args with
      | [ a; b ] ->
          let v = gen f env b in
          let p = gen f env a in
          emit f "store %s+0, %s as i64" p v;
          unit_reg f
      | _ -> unsupported loc ":=")
  | "incr" | "decr" ->
      one (fun a ->
          let p = gen f env a in
          let v = fresh f in
          emit f "%s = load %s+0 as i64" v p;
          let u = untag f v in
          let n = fresh f in
          emit f "%s = %s %s, 1" n (if name = "incr" then "add" else "sub") u;
          let n = tag_int f (trunc63 f n) in
          emit f "store %s+0, %s as i64" p n;
          unit_reg f)
  (* Channels, standard streams, exit and the string parsers all
     live in the OCaml runtime unit; the names line up on purpose,
     so this stays a table rather than a second implementation.
     Arguments evaluate right to left, as everywhere. *)
  | ("input" | "output" | "really_input" | "unsafe_really_input"
     | "output_substring" | "output_string" | "output_bytes"
     | "output_char" | "output_byte" | "output_binary_int"
     | "input_char" | "input_byte" | "input_line" | "input_binary_int"
     | "really_input_string" | "open_in" | "open_in_bin" | "open_in_gen"
     | "open_out" | "open_out_bin" | "open_out_gen" | "close_in"
     | "close_out" | "close_in_noerr" | "close_out_noerr" | "flush"
     | "flush_all" | "seek_in" | "seek_out" | "pos_in" | "pos_out"
     | "in_channel_length" | "out_channel_length" | "set_binary_mode_in"
     | "set_binary_mode_out" | "print_char" | "print_string"
     | "print_bytes" | "print_int" | "print_float" | "print_endline"
     | "print_newline" | "prerr_char" | "prerr_string" | "prerr_bytes"
     | "prerr_int" | "prerr_float" | "prerr_endline" | "prerr_newline"
     | "read_line" | "read_int" | "read_int_opt" | "int_of_string"
     | "int_of_string_opt" | "bool_of_string" | "bool_of_string_opt"
     | "exit" | "at_exit" | "do_at_exit") ->
      let runtime_name =
        match name with
        | "set_binary_mode_in" | "set_binary_mode_out" -> "set_binary_mode"
        | n -> n
      in
      apply_runtime f loc runtime_name
        (gen_right_to_left gen f env args)
  | ("input_value" | "output_value") ->
      apply_runtime f loc name
        (gen_right_to_left gen f env args)
  | ("read_float" | "read_float_opt" | "float_of_string_opt") ->
      apply_runtime f loc name
        (gen_right_to_left gen f env args)
  | "string_of_bool" ->
      one (fun a ->
          let x = untag f (gen f env a) in
          let r = fresh f in
          let lt = fresh_label f "BTRUE" in
          let le = fresh_label f "BFALSE" in
          let lj = fresh_label f "JOIN" in
          emit f "br %s -> %s, %s" x lt le;
          label f lt;
          emit f "%s = add %s, 0" r (gen_string_literal f "true");
          emit f "jmp %s" lj;
          label f le;
          emit f "%s = add %s, 0" r (gen_string_literal f "false");
          emit f "jmp %s" lj;
          label f lj;
          r)
  | "string_of_int" ->
      one (fun a ->
          let r = fresh f in
          emit f "%s = call @ocaml_i64_to_string(%s)" r (untag f (gen f env a));
          r)
  | "^" ->
      let _, x, y = two () in
      let r = fresh f in
      emit f "%s = call @ocaml_str_cat(%s, %s)" r x y;
      r
  | "@" ->
      let _, x, y = two () in
      let r = fresh f in
      emit f "%s = call @ocaml_list_append(%s, %s)" r x y;
      r
  | "char_of_int" ->
      one (fun a ->
          let x = untag f (gen f env a) in
          let r = fresh f in
          emit f "%s = call @ocaml_char_of_int(%s)" r x;
          raise_if f (test_eq f r (-1L)) (fun () -> raise_invalid f "char_of_int");
          tag_int f r)
  | "raise" | "raise_notrace" ->
      one (fun a ->
          let v = gen f env a in
          raise_value f v;
          unit_reg f)
  | "failwith" ->
      one (fun a ->
          let v = gen f env a in
          raise_builtin f "Failure" [ v ];
          unit_reg f)
  | "invalid_arg" ->
      one (fun a ->
          let v = gen f env a in
          raise_builtin f "Invalid_argument" [ v ];
          unit_reg f)
  | "+." -> fbinop "fadd"
  | "-." -> fbinop "fsub"
  | "*." -> fbinop "fmul"
  | "/." -> fbinop "fdiv"
  | "**" -> fcall2 "ocaml_pow"
  | "atan2" -> fcall2 "sa_math_atan2"
  | "hypot" -> fcall2 "sa_math_hypot"
  | "copysign" -> fcall2 "ocaml_copysign"
  | "mod_float" -> fcall2 "ocaml_fmod"
  | "ldexp" ->
      let _, x, y = two () in
      let r = fresh f in
      emit f "%s = call @ocaml_ldexp(%s, %s)" r (unbox_float f x) (untag f y);
      box_float f r
  | "~-." ->
      one (fun a ->
          let r = fresh f in
          emit f "%s = fneg %s" r (unbox_float f (gen f env a));
          box_float f r)
  | "~+." -> one (gen f env)
  | ("sqrt"|"exp"|"log"|"log10"|"expm1"|"log1p"|"cos"|"sin"|"tan"
     |"acos"|"asin"|"atan"|"cosh"|"sinh"|"tanh"|"ceil"|"floor") ->
      one (fcall1 ("sa_math_" ^ name))
  | "abs_float" -> one (fcall1 "ocaml_fabs")
  | "float_of_int" | "float" ->
      one (fun a ->
          let r = fresh f in
          emit f "%s = sitofp %s" r (untag f (gen f env a));
          box_float f r)
  | "int_of_float" | "truncate" ->
      (* cvttsd2si truncates and gives the indefinite word for NaN,
         infinity and overflow; the 63-bit truncation after it is
         exactly what turns those into stock's 0 and wraps 2^62,
         probed against 4.14.1. *)
      one (fun a ->
          let r = fresh f in
          emit f "%s = fptosi %s" r (unbox_float f (gen f env a));
          tag_int f (trunc63 f r))
  | "string_of_format" ->
      (* A format is Format (tree, string), one block, so the string
         is field 1 and format_of_string is the identity the stock
         external says it is. *)
      one (fun a ->
          let p = gen f env a in
          let r = fresh f in
          emit f "%s = load %s+8 as i64" r p;
          r)
  | "format_of_string" -> one (gen f env)
  | "valid_float_lexem" ->
      one (fun a ->
          apply_runtime f loc "valid_float_lexem"
            [ gen f env a ])
  | "^^" ->
      (* Stock's own definition: concat_fmt from the vendored
         CamlinternalFormatBasics over the two trees, and the two
         strings joined with "%," between them, which is why
         string_of_format ("%d" ^^ "%s") shows the seam. The scan
         pulls Basics in whenever (^^) appears. *)
      let _, x, y = two () in
      let field p i =
        let r = fresh f in
        emit f "%s = load %s+%d as i64" r p (8 * i);
        r
      in
      let concat =
        match
          Option.bind
            (unit_table "CamlinternalFormatBasics")
            (fun t -> value_locn "concat_fmt" t)
        with
        | Some l -> load_locn f env loc l
        | None ->
            unsupported loc
              "(^^) without CamlinternalFormatBasics in the compilation"
      in
      let tree = apply_regs f concat [ field x 0; field y 0 ] in
      let cat a b =
        let r = fresh f in
        emit f "%s = call @ocaml_str_cat(%s, %s)" r a b;
        r
      in
      alloc_block f 0
        [ tree; cat (cat (field x 1) (gen_string_literal f "%,")) (field y 1) ]
  | "string_of_float" ->
      one (fun a ->
          let r = fresh f in
          emit f "%s = call @ocaml_string_of_float_bits(%s)" r
            (unbox_float f (gen f env a));
          r)
  | "classify_float" ->
      one (fun a ->
          let r = fresh f in
          emit f "%s = call @ocaml_classify_float(%s)" r
            (unbox_float f (gen f env a));
          tag_int f r)
  | "frexp" ->
      one (fun a ->
          let bits = unbox_float f (gen f env a) in
          let m = fresh f in
          emit f "%s = call @ocaml_frexp_mant(%s)" m bits;
          let e = fresh f in
          emit f "%s = call @ocaml_frexp_exp(%s)" e bits;
          alloc_block f 0 [ box_float f m; tag_int f e ])
  | "modf" ->
      one (fun a ->
          let bits = unbox_float f (gen f env a) in
          let i = fresh f in
          emit f "%s = call @ocaml_trunc(%s)" i bits;
          let fr = fresh f in
          emit f "%s = call @ocaml_modf_frac(%s, %s)" fr bits i;
          alloc_block f 0 [ box_float f fr; box_float f i ])
  | "float_of_string" ->
      one (fun a ->
          apply_runtime f loc "float_of_string_rt"
            [ gen f env a ])
  | s -> unsupported loc "Stdlib.%s (not in this slice; the standard library comes after basic syntax)" s


and gen_stdlib_module f env loc m name args =
  (* Module primitives that are neither vendored nor table rows yet:
     Fun, Float, the sized ints and Lazy. String, Bytes, Array,
     Buffer and Char left this match entirely; their vendored
     official sources carry the semantics and the primitive table
     carries the externals. Arguments evaluate right to left. *)
  let regs () = gen_right_to_left gen f env args in
  (* The Labels modules declare the same primitives in the same
     parameter order with labels attached, which I checked in the
     installed .mli files, so they share the plain implementation
     and the caller's labels have already become positions. Only
     the primitives below exist either way; StringLabels.map
     refuses just as String.map does, under the plain name. *)
  let m =
    match m with
    | "StringLabels" -> "String"
    | "BytesLabels" -> "Bytes"
    | "ArrayLabels" -> "Array"
    | "ListLabels" -> "List"
    | _ -> m
  in
  let call fn rs =
    let r = fresh f in
    emit f "%s = call @%s(%s)" r fn (String.concat ", " rs);
    r
  in
  let arity n =
    if List.length args <> n then
      unsupported loc "%s.%s applied to %d arguments (partial application needs closures)"
        m name (List.length args)
  in
  match List.assoc_opt (m, name) module_prims with
  | Some entry ->
      arity entry.prim_arity;
      entry.prim_gen f env loc (regs ())
  | None -> (
  match (m, name) with
  | ("Fun", "id") -> arity 1; (match regs () with [ x ] -> x | _ -> assert false)
  | ("Fun", "protect") ->
      (* finally:(unit -> unit) -> (unit -> 'a) -> 'a, in the shape
         of the installed fun.ml and probed on every path: finally
         runs on normal return and on exception, the work's
         exception is re-raised untouched, and an exception from
         finally itself replaces everything with Fun.Finally_raised
         carrying it. The exception channel makes this three small
         handlers rather than a runtime primitive. Arguments still
         evaluate right to left, so the work closure evaluates
         before the finally closure however the label was written. *)
      arity 2;
      (match regs () with
       | [ finally_; work ] ->
           let r = fresh f in
           let saved = f.handler in
           let lh_work = fresh_label f "PROTECTWORK" in
           let lh_fin = fresh_label f "PROTECTFIN" in
           let l_normal = fresh_label f "PROTECTOK" in
           let l_exn = fresh_label f "PROTECTEXN" in
           let l_join = fresh_label f "PROTECTJOIN" in
           let pending = fresh f in
           f.handler <- Some lh_work;
           let v = apply_regs f work [ unit_reg f ] in
           f.handler <- saved;
           emit f "%s = add %s, 0" r v;
           emit f "jmp %s" l_normal;
           label f lh_work;
           emit f "store %s+%d, 0 as i64" f.bounce exn_flag_off;
           emit f "%s = load %s+%d as i64" pending f.bounce exn_val_off;
           emit f "jmp %s" l_exn;
           label f l_normal;
           f.handler <- Some lh_fin;
           let _ = apply_regs f finally_ [ unit_reg f ] in
           f.handler <- saved;
           emit f "jmp %s" l_join;
           label f l_exn;
           f.handler <- Some lh_fin;
           let _ = apply_regs f finally_ [ unit_reg f ] in
           f.handler <- saved;
           raise_value f pending;
           label f lh_fin;
           emit f "store %s+%d, 0 as i64" f.bounce exn_flag_off;
           let e = fresh f in
           emit f "%s = load %s+%d as i64" e f.bounce exn_val_off;
           raise_builtin f "Fun.Finally_raised" [ e ];
           label f l_join;
           r
       | _ -> assert false)
  | ("Fun", _) ->
      unsupported loc
        "Stdlib.Fun.%s (not in the primitive table, and the vendored          Fun unit is not in this compilation)"
        name
  (* Float and the sized ints. One shared lowering per family, keyed
     by module, because Int32 differs from Int64 only in the 32-bit
     truncation after each operation and Nativeint is the whole word
     on this target. Division keeps stock's corners: zero raises
     Division_by_zero, and min_int / -1 wraps back to min_int, which
     needs a guard because the hardware would trap. Shifts mask the
     count the way the hardware does, which is also what stock does,
     probed with counts past the width. *)
  | (("Float" | "Int32" | "Int64" | "Nativeint"), _) ->
      let kind = match m with "Int32" -> 32 | "Int64" -> 64 | _ -> 65 in
      let fin r = if kind = 32 then trunc32 f r else r in
      let one k =
        arity 1; match regs () with [ x ] -> k x | _ -> assert false
      in
      let two k =
        arity 2; match regs () with [ x; y ] -> k x y | _ -> assert false
      in
      let f1 fn = one (fun x -> box_float f (call fn [ unbox_float f x ])) in
      let sbits x = unbox_sized f x in
      let sbin op =
        two (fun x y ->
            let r = fresh f in
            emit f "%s = %s %s, %s" r op (sbits x) (sbits y);
            box_sized f kind (fin r))
      in
      let divrem op unsigned =
        two (fun x y ->
            let x = sbits x and y = sbits y in
            raise_if f (test_eq f y 0L)
              (fun () -> raise_builtin f "Division_by_zero" []);
            if unsigned then begin
              let r = fresh f in
              let x = if kind = 32 then begin
                  let a = fresh f in
                  emit f "%s = and %s, 4294967295" a x; a
                end else x in
              let y = if kind = 32 then begin
                  let a = fresh f in
                  emit f "%s = and %s, 4294967295" a y; a
                end else y in
              emit f "%s = %s %s, %s" r op x y;
              box_sized f kind (fin r)
            end else begin
              let r = fresh f in
              let minv = if kind = 32 then -2147483648L else Int64.min_int in
              let a = test_eq f x minv in
              let b = test_eq f y (-1L) in
              let both = fresh f in
              emit f "%s = and %s, %s" both a b;
              let lw = fresh_label f "DIVWRAP" in
              let lo = fresh_label f "DIVOK" in
              let lj = fresh_label f "DIVJOIN" in
              emit f "br %s -> %s, %s" both lw lo;
              label f lw;
              emit f "%s = %Ld" r (if op = "sdiv" then minv else 0L);
              emit f "jmp %s" lj;
              label f lo;
              let q = fresh f in
              emit f "%s = %s %s, %s" q op x y;
              emit f "%s = add %s, 0" r (fin q);
              label f lj;
              box_sized f kind r
            end)
      in
      let shift op =
        two (fun x y ->
            let x = sbits x in
            let n = fresh f in
            emit f "%s = and %s, %d" n (untag f y) (if kind = 32 then 31 else 63);
            let x =
              if op = "lshr" && kind = 32 then begin
                let a = fresh f in
                emit f "%s = and %s, 4294967295" a x; a
              end else x
            in
            let r = fresh f in
            emit f "%s = %s %s, %s" r op x n;
            box_sized f kind (fin r))
      in
      if m = "Float" then
        (match name with
         | "add" -> two (fun x y -> let r = fresh f in
               emit f "%s = fadd %s, %s" r (unbox_float f x) (unbox_float f y); box_float f r)
         | "sub" -> two (fun x y -> let r = fresh f in
               emit f "%s = fsub %s, %s" r (unbox_float f x) (unbox_float f y); box_float f r)
         | "mul" -> two (fun x y -> let r = fresh f in
               emit f "%s = fmul %s, %s" r (unbox_float f x) (unbox_float f y); box_float f r)
         | "div" -> two (fun x y -> let r = fresh f in
               emit f "%s = fdiv %s, %s" r (unbox_float f x) (unbox_float f y); box_float f r)
         | "neg" -> one (fun x -> let r = fresh f in
               emit f "%s = fneg %s" r (unbox_float f x); box_float f r)
         | "abs" -> f1 "ocaml_fabs"
         | "trunc" -> f1 "ocaml_trunc"
         | "round" -> f1 "ocaml_round"
         | "succ" -> f1 "ocaml_fsucc"
         | "pred" -> f1 "ocaml_fpred"
         | ("sqrt"|"exp"|"log"|"log10"|"expm1"|"log1p"|"cos"|"sin"|"tan"
            |"acos"|"asin"|"atan"|"cosh"|"sinh"|"tanh"|"ceil"|"floor") ->
             f1 ("sa_math_" ^ name)
         | "log2" -> f1 "sa_math_log2"
         | "pow" -> two (fun x y -> box_float f (call "ocaml_pow" [ unbox_float f x; unbox_float f y ]))
         | ("fmod" | "rem") -> two (fun x y -> box_float f (call "ocaml_fmod" [ unbox_float f x; unbox_float f y ]))
         | "atan2" -> two (fun x y -> box_float f (call "sa_math_atan2" [ unbox_float f x; unbox_float f y ]))
         | "hypot" -> two (fun x y -> box_float f (call "sa_math_hypot" [ unbox_float f x; unbox_float f y ]))
         | "copysign" -> two (fun x y -> box_float f (call "ocaml_copysign" [ unbox_float f x; unbox_float f y ]))
         | "ldexp" -> two (fun x y -> box_float f (call "ocaml_ldexp" [ unbox_float f x; untag f y ]))
         | "of_int" -> one (fun x -> let r = fresh f in
               emit f "%s = sitofp %s" r (untag f x); box_float f r)
         | "to_int" -> one (fun x -> let r = fresh f in
               emit f "%s = fptosi %s" r (unbox_float f x); tag_int f (trunc63 f r))
         | "to_string" -> one (fun x -> call "ocaml_string_of_float_bits" [ unbox_float f x ])
         | "classify" -> one (fun x -> tag_int f (call "ocaml_classify_float" [ unbox_float f x ]))
         | ("is_nan"|"is_infinite"|"is_finite"|"is_integer"|"sign_bit") ->
             one (fun x ->
                 bool_reg f
                   (call "ocaml_float_pred"
                      [ unbox_float f x;
                        string_of_int
                          (match name with
                           | "is_nan" -> 0 | "is_infinite" -> 1
                           | "is_finite" -> 2 | "is_integer" -> 3 | _ -> 4) ]))
         | "compare" -> two (fun x y ->
               tag_int f (call "ocaml_float_compare" [ unbox_float f x; unbox_float f y; "1" ]))
         | "equal" -> two (fun x y ->
               bool_reg f (test_eq f (call "ocaml_float_compare" [ unbox_float f x; unbox_float f y; "0" ]) 0L))
         | ("min"|"max"|"min_num"|"max_num") ->
             two (fun x y ->
                 let code = match name with
                   | "min" -> 0 | "max" -> 1 | "min_num" -> 2 | _ -> 3 in
                 box_float f (call "ocaml_float_minmax"
                                [ unbox_float f x; unbox_float f y; string_of_int code ]))
         | "frexp" -> one (fun x ->
               let b = unbox_float f x in
               alloc_block f 0 [ box_float f (call "ocaml_frexp_mant" [ b ]);
                                 tag_int f (call "ocaml_frexp_exp" [ b ]) ])
         | "modf" -> one (fun x ->
               let b = unbox_float f x in
               let i = call "ocaml_trunc" [ b ] in
               alloc_block f 0 [ box_float f (call "ocaml_modf_frac" [ b; i ]);
                                 box_float f i ])
         | "to_bits" -> one (fun x -> box_sized f 64 (unbox_float f x))
         | "of_bits" -> one (fun x -> box_float f (unbox_sized f x))
         | "of_string" ->
             one (fun x ->
                 apply_runtime f loc "float_of_string_rt" [ x ])
         | "of_string_opt" ->
             one (fun x ->
                 apply_runtime f loc "float_of_string_opt" [ x ])
         | _ ->
             unsupported loc
               "Stdlib.Float.%s (the standard library comes after basic syntax; \
                the float primitives in this slice are arithmetic, math, \
                conversions, compare and classification)"
               name)
      else
        (match name with
         | "add" -> sbin "add"
         | "sub" -> sbin "sub"
         | "mul" -> sbin "mul"
         | "logand" -> sbin "and"
         | "logor" -> sbin "or"
         | "logxor" -> sbin "xor"
         | "div" -> divrem "sdiv" false
         | "rem" -> divrem "srem" false
         | "unsigned_div" -> divrem "udiv" true
         | "unsigned_rem" -> divrem "urem" true
         | "shift_left" -> shift "shl"
         | "shift_right" -> shift "ashr"
         | "shift_right_logical" -> shift "lshr"
         | "lognot" -> one (fun x -> let r = fresh f in
               emit f "%s = not %s" r (sbits x); box_sized f kind (fin r))
         | "neg" -> one (fun x -> let r = fresh f in
               emit f "%s = sub 0, %s" r (sbits x); box_sized f kind (fin r))
         | "succ" -> one (fun x -> let r = fresh f in
               emit f "%s = add %s, 1" r (sbits x); box_sized f kind (fin r))
         | "pred" -> one (fun x -> let r = fresh f in
               emit f "%s = sub %s, 1" r (sbits x); box_sized f kind (fin r))
         | "abs" -> one (fun x -> box_sized f kind (fin (call "ocaml_i64_abs" [ sbits x ])))
         | "of_int" -> one (fun x -> box_sized f kind (fin (untag f x)))
         | "to_int" -> one (fun x -> tag_int f (trunc63 f (sbits x)))
         | "of_float" -> one (fun x ->
               box_sized f kind (call "ocaml_sized_of_float" [ unbox_float f x; string_of_int kind ]))
         | "to_float" -> one (fun x -> let r = fresh f in
               emit f "%s = sitofp %s" r (sbits x); box_float f r)
         | "to_string" -> one (fun x -> call "ocaml_i64_to_string" [ sbits x ])
         | "to_int32" -> one (fun x -> box_sized f 32 (trunc32 f (sbits x)))
         | "to_int64" -> one (fun x -> box_sized f 64 (sbits x))
         | "to_nativeint" -> one (fun x -> box_sized f 65 (sbits x))
         | "of_int32" -> one (fun x -> box_sized f kind (sbits x))
         | "of_int64" | "of_nativeint" -> one (fun x -> box_sized f kind (fin (sbits x)))
         | "bits_of_float" -> one (fun x -> box_sized f kind (unbox_float f x))
         | "float_of_bits" -> one (fun x -> box_float f (sbits x))
         | "compare" -> two (fun x y -> tag_int f (call "ocaml_i64_compare" [ sbits x; sbits y ]))
         | "unsigned_compare" -> two (fun x y ->
               tag_int f (call "ocaml_sized_ucompare" [ sbits x; sbits y; string_of_int kind ]))
         | "equal" -> two (fun x y ->
               let r = fresh f in
               emit f "%s = eq %s, %s" r (sbits x) (sbits y); bool_reg f r)
         | ("min"|"max") -> two (fun x y ->
               box_sized f kind (call "ocaml_i64_minmax"
                                   [ sbits x; sbits y; if name = "min" then "0" else "1" ]))
         | ("of_string" | "of_string_opt") ->
             (* The runtime parser the vendored scanf.ml brought in
                through the primitive table; the module name reaches
                the same function, so %Ld and Int64.of_string cannot
                disagree about a range. *)
             one (fun x ->
                 let base =
                   match m with
                   | "Int32" -> "int32"
                   | "Int64" -> "int64"
                   | _ -> "nativeint"
                 in
                 apply_regs f
                   (runtime_value f loc
                      (base
                       ^ (if name = "of_string" then "_of_string_rt"
                          else "_of_string_opt")))
                   [ x ])
         | _ ->
             unsupported loc
               "Stdlib.%s.%s (the standard library comes after basic syntax; \
                sized-int primitives in this slice are arithmetic, shifts, \
                conversions and compare)"
               m name)
  (* The whole Lazy module of 4.14.1, because it is small and the
     keyword is unusable without it. Lazy.from_exception is not in
     4.14.1 at all; the official type checker calls it unbound, and a
     negative case locks that rather than inventing a newer API. *)
  | ("Lazy", ("force" | "force_val")) ->
      arity 1;
      (match regs () with
       | [ v ] ->
           let r =
             call "ocaml_lazy_force"
               [ v; f.bounce; if name = "force" then "1" else "0" ]
           in
           check_exn f;
           r
       | _ -> assert false)
  | ("Lazy", ("from_fun" | "lazy_from_fun")) ->
      arity 1;
      (match regs () with [ fn ] -> alloc_block f 246 [ fn ] | _ -> assert false)
  | ("Lazy", ("from_val" | "lazy_from_val")) ->
      arity 1; call "ocaml_lazy_from_val" (regs ())
  | ("Lazy", ("is_val" | "lazy_is_val")) ->
      arity 1; bool_reg f (call "ocaml_lazy_is_val" (regs ()))
  | ("Lazy", "map") ->
      arity 2; call "ocaml_lazy_map" (regs ())
  | ("Lazy", "map_val") ->
      arity 2;
      (match regs () with
       | [ fn; src ] ->
           let r = call "ocaml_lazy_map_val" [ fn; src; f.bounce ] in
           check_exn f;
           r
       | _ -> assert false)
  (* Sys over the runtime unit, LargeFile as the int64 spelling of
     the same channel positions. Signal handlers refuse by name:
     the backend has no sigaction exit at all, which went to bear,
     and a silent stub would be worse than the refusal. *)
  | ("Sys", ("file_exists" | "is_directory" | "remove" | "rename"
             | "mkdir" | "rmdir" | "chdir" | "getcwd" | "readdir"
             | "command" | "enable_runtime_warnings"
             | "runtime_warnings_enabled")) ->
      apply_runtime f loc ("sys_" ^ name) (regs ())
  | ("Sys", "time") ->
      arity 1;
      let _ = regs () in
      let ns = call "sa_time_cpu_ns" [] in
      let x = fresh f in
      emit f "%s = sitofp %s" x ns;
      let r = fresh f in
      emit f "%s = fdiv %s, %s" r x (float_bits_reg f 1e9);
      box_float f r
  | ("Sys", "runtime_variant") ->
      arity 1; let _ = regs () in gen_string_literal f ""
  | ("Sys", "runtime_parameters") ->
      arity 1; let _ = regs () in
      gen_string_literal f
        "a=2,b=0,H=0,i=15,l=0,o=120,O=500,p=0,s=262144,t=0,v=0,w=1,W=0"
  | ("Sys", "opaque_identity") ->
      arity 1; (match regs () with [ x ] -> x | _ -> assert false)
  | ("Sys", ("signal" | "set_signal")) ->
      (* Ignore and default are real kernel dispositions in the
         runtime unit now; a handler refuses there at run time,
         because delivery at a safe point is its own section and a
         recorded handler that never runs would hang a timeout. *)
      arity 2;
      apply_regs f
        (runtime_value f loc
           (if name = "signal" then "sys_signal" else "sys_set_signal"))
        (regs ())
  | ("Sys", "catch_break") ->
      (* A handler on SIGINT that raises Sys.Break, which is all
         stock's catch_break is. Without the signal exits the
         runtime refuses by name at run time, like a handler
         does, rather than at compile time: a program that arms
         it on a path it never takes should still compile. *)
      arity 1;
      apply_runtime f loc "sys_catch_break" (regs ())
  | ("LargeFile", ("seek_in" | "seek_out")) ->
      arity 2;
      (match regs () with
       | [ c; p ] ->
           apply_runtime f loc name
             [ c; tag_int f (trunc63 f (unbox_sized f p)) ]
       | _ -> assert false)
  | ("LargeFile", ("pos_in" | "pos_out" | "in_channel_length"
                   | "out_channel_length")) ->
      arity 1;
      box_sized f 64
        (untag f (apply_runtime f loc name (regs ())))
  (* The Gc module over the real collector. There is one heap here,
     not a minor and a major, so the record says exactly that:
     minor and promoted words are zero because no such heap exists,
     major words are every word ever allocated including headers,
     and live, free and largest-free come from the last sweep.
     Gc.stat collects first, as stock does, so its readings are
     current; quick_stat reports the last sweep without paying for
     a new one. compact collects and cannot do more, because a
     non-moving collector has nothing to slide together, and
     compactions stays zero rather than pretending. Finalisers and
     alarms are real now, over the collector's registry; the control
     record still refuses by name, because a Gc.set that silently
     changes nothing would be worse than the refusal. *)
  | ("Gc", ("stat" | "quick_stat")) ->
      arity 1;
      let _ = regs () in
      if name = "stat" then (ignore (call "ocaml_gc_collect_now" []); check_exn f);
      let w i = tag_int f (call "ocaml_gc_stat_word" [ string_of_int i ]) in
      let fw i =
        let n = call "ocaml_gc_stat_word" [ string_of_int i ] in
        let x = fresh f in
        emit f "%s = sitofp %s" x n;
        box_float f x
      in
      let zero_f () = box_float f (float_bits_reg f 0.) in
      alloc_block f 0
        [ zero_f (); zero_f (); fw 1; imm_reg f 0L; w 0; w 2;
          imm_reg f 1L; w 3; w 4; w 5; w 6; w 7; w 6; imm_reg f 0L;
          w 2 ]
  | ("Gc", "counters") ->
      arity 1;
      let _ = regs () in
      let n = call "ocaml_gc_stat_word" [ "1" ] in
      let x = fresh f in
      emit f "%s = sitofp %s" x n;
      alloc_block f 0
        [ box_float f (float_bits_reg f 0.);
          box_float f (float_bits_reg f 0.); box_float f x ]
  | ("Gc", "minor_words") ->
      arity 1; let _ = regs () in box_float f (float_bits_reg f 0.)
  | ("Gc", "allocated_bytes") ->
      arity 1;
      let _ = regs () in
      let n = call "ocaml_gc_stat_word" [ "1" ] in
      let b = fresh f in
      emit f "%s = mul %s, 8" b n;
      let x = fresh f in
      emit f "%s = sitofp %s" x b;
      box_float f x
  | ("Gc", "minor") ->
      (* There is no minor heap, so a minor collection has nothing
         to collect, and spelling it as a full mark-sweep was not
         a harmless approximation: ococ calls Gc.minor after each
         large provider in its catalog because stock makes that
         call nearly free, and here every one bought a full pause
         over the whole heap, up to half a second of it. What
         stock's minor does not promise is exactly what this
         leaves undone -- weak arrays keep their dead keys until
         a major, finalisers wait, alarms wait -- so the one
         thing left is running calls an earlier collection already
         queued, which any explicit Gc call does. Reclamation
         stays exhaustion-driven, where the collector knows the
         live set and the request together. *)
      arity 1;
      let _ = regs () in
      let _ = call "ocaml_gc_run_pending" [] in
      check_exn f;
      unit_reg f
  | ("Gc", ("major" | "full_major" | "compact")) ->
      arity 1;
      let _ = regs () in
      let _ = call "ocaml_gc_collect_now" [] in
      check_exn f;
      unit_reg f
  | ("Gc", "major_slice") ->
      arity 1;
      let _ = regs () in
      let _ = call "ocaml_gc_collect_now" [] in
      check_exn f;
      imm_reg f 0L
  (* Finalisers and alarms over the registry in the collector. A
     collection queues the calls and an explicit Gc call runs them
     before it returns, so an exception from a finaliser surfaces
     here, on the ordinary channel, the way stock has it. *)
  | ("Gc", ("finalise" | "finalise_last")) ->
      arity 2;
      (match regs () with
       | [ clos; v ] ->
           let kind = if name = "finalise" then "0" else "1" in
           let r = call "ocaml_gc_finalise_register" [ kind; clos; v ] in
           raise_if f (test_eq f r 0L)
             (fun () -> raise_invalid f "Gc.finalise");
           unit_reg f
       | _ -> assert false)
  | ("Gc", "finalise_release") ->
      arity 1;
      let _ = regs () in
      let _ = call "ocaml_gc_run_pending" [] in
      check_exn f;
      unit_reg f
  | ("Gc", "create_alarm") ->
      arity 1;
      (match regs () with
       | [ clos ] -> tag_int f (call "ocaml_gc_alarm_create" [ clos ])
       | _ -> assert false)
  | ("Gc", "delete_alarm") ->
      arity 1;
      (match regs () with
       | [ id ] ->
           let _ = call "ocaml_gc_alarm_delete" [ untag f id ] in
           unit_reg f
       | _ -> assert false)
  | ("Gc", "print_stat") ->
      arity 1;
      apply_runtime f loc "gc_print_stat" (regs ())
  | ("Gc", "get") ->
      arity 1;
      let _ = regs () in
      let defaults = [ 0; 15; 120; 0; 500; 1048576; 0; 1; 44; 100; 8192 ] in
      alloc_block f 0
        (List.mapi
           (fun i d ->
             let v = call "ocaml_gc_control_word" [ string_of_int i; "0"; "0" ] in
             let seen = call "ocaml_gc_control_word" [ "11"; "0"; "0" ] in
             (* Before any set the words are zero, so the default
                rides in arithmetically on the seen flag. *)
             let a = fresh f and b = fresh f and out = fresh f in
             emit f "%s = sub 1, %s" a seen;
             emit f "%s = mul %s, %d" b a d;
             emit f "%s = add %s, %s" out v b;
             tag_int f out)
           defaults)
  | ("Gc", "set") ->
      arity 1;
      (match regs () with
       | [ c ] ->
           for i = 0 to 10 do
             let v = fresh f in
             emit f "%s = load %s+%d as i64" v c (8 * i);
             ignore (call "ocaml_gc_control_word"
                       [ string_of_int i; untag f v; "1" ])
           done;
           ignore (call "ocaml_gc_control_word" [ "11"; "1"; "1" ]);
           unit_reg f
       | _ -> assert false)
  | ("Gc", ("get_minor_free" | "get_bucket" | "get_credit"
            | "huge_fallback_count" | "eventlog_pause" | "eventlog_resume")) ->
      unsupported loc
        "Stdlib.Gc.%s (one non-moving heap has no minor heap, buckets \
         or control record to report honestly; Gc.stat and the \
         OCAML_SA_GC_* variables are the real surface)"
        name
  | _ ->
      unsupported loc
        "Stdlib.%s.%s (not vendored and no row in the primitive table; \
         later standard-library sections bring it in)"
        m name)


(* ---------- structures, modules, functors ---------- *)

(* Materializing is where a compile-time table becomes the block a
   signature promises. Fields are picked by name, so a module with
   extra values, or the same values in another order, still produces
   exactly the promised layout; that one decision covers most of
   what stock's module coercions do. Values move as words, so a ref
   in the argument is the same ref inside the functor, and an
   exception identifier keeps its identity across the boundary. *)
and materialize f env loc m lay =
  match lay with
  | LSignature items ->
      alloc_block f 0
        (List.map
           (fun (name, item) ->
             match item with
             | LIValue -> (
                 match value_locn name m with
                 | Some l -> load_locn f env loc l
                 | None ->
                     unsupported loc
                       "module value %s (its module is not part of this \
                        compilation)" name)
             | LIExn -> (
                 match List.assoc_opt name m.mr_exns with
                 | Some l -> load_locn f env loc l
                 | None ->
                     unsupported loc
                       "module exception %s (its module is not part of \
                        this compilation)" name)
             | LIModule sub_lay -> (
                 match List.assoc_opt name m.mr_modules with
                 | Some sub -> materialize f env loc sub sub_lay
                 | None ->
                     unsupported loc
                       "submodule %s (its module is not part of this \
                        compilation)" name))
           items)
  | LFunctor (p, r) -> (
      match m.mr_functor with
      | None -> unsupported loc "a plain module where a functor was promised"
      | Some info ->
          if info.fn_param = p && info.fn_result = r then
            load_locn f env loc info.fn_clos
          else wrap_functor f env loc info p r)

(* A functor under a signature that promises different fields than
   the functor itself uses. The common case is a result signature
   hiding values, but a parameter signature can also add or reorder
   them, and both directions need conversion, so the wrapper
   converts the argument block into the functor's own layout, calls
   it, and converts the result back. It is an ordinary closure, so
   applications cannot tell it apart from the functor it wraps. *)
and wrap_functor f env loc info p r =
  let clos = load_locn f env loc info.fn_clos in
  let clos_id = Ident.create_local "functor" in
  let param =
    { p_id = None; p_name = "module"; p_loc = loc; p_pat = None;
      p_default = None }
  in
  let body g env regs =
    let arg = List.hd regs in
    let convert env reg from_lay to_lay =
      match (from_lay, to_lay) with
      | None, _ | _, None -> unit_reg g
      | Some from_lay, Some to_lay ->
          if from_lay = to_lay then reg
          else begin
            let id = Ident.create_local "module" in
            let env = (id, Reg reg) :: env in
            materialize g env loc (table_of_layout (BIdent id) [] false from_lay)
              to_lay
          end
    in
    let arg = convert env arg p info.fn_param in
    let clos =
      match lookup env clos_id with
      | Some (Reg r) -> r
      | None -> failwith "functor wrapper lost its closure"
    in
    let result = apply_regs g clos [ arg ] in
    let result = convert env result (Some info.fn_result) (Some r) in
    emit g "return %s" result
  in
  let cd =
    register_code ~self:None ~display:"functor_wrapper" [ param ]
      (Custom body) [ clos_id ]
  in
  emit_closure f cd [ clos ]

(* A signature constraint, without building anything the program
   may not need. Hidden values keep their slots or fields, because
   the module's own closures may still reach them, but they stop
   being reachable by name; an abstract type needs no runtime act
   at all. Only a functor whose promised layout differs pays for a
   wrapper, and it pays here, where the promise is made. *)
and constrain_module f env loc m lay =
  match lay with
  | LSignature items ->
      List.fold_left
        (fun acc (name, item) ->
          match item with
          | LIValue -> (
              match find_value name m with
              | Some (l, c) ->
                  { acc with mr_values = (name, l, c) :: acc.mr_values }
              | None -> acc)
          | LIExn -> (
              match List.assoc_opt name m.mr_exns with
              | Some l -> { acc with mr_exns = (name, l) :: acc.mr_exns }
              | None -> acc)
          | LIModule sub_lay -> (
              match List.assoc_opt name m.mr_modules with
              | Some sub ->
                  { acc with
                    mr_modules =
                      (name, constrain_module f env loc sub sub_lay)
                      :: acc.mr_modules }
              | None -> acc))
        empty_module items
  | LFunctor (p, r) -> (
      match m.mr_functor with
      | Some info when info.fn_param = p && info.fn_result = r -> m
      | Some info ->
          { empty_module with
            mr_functor =
              Some
                { fn_clos = LReg (wrap_functor f env loc info p r);
                  fn_param = p; fn_result = r } }
      | None -> unsupported loc "a plain module under a functor signature")

(* Put a block where later code can reach it. At structure level in
   a flattened unit that means a global slot, because another unit
   may name this module and slots are the one address every function
   already holds. Inside a functor or a function it means an
   identifier in the environment, which closures then capture. *)
and anchor_block f env mode lay reg =
  match mode with
  | Flatten ->
      let off = alloc_slot () in
      emit f "store %s+%s, %s as i64" f.bounce off reg;
      (env, table_of_layout (BSlot off) [] false lay)
  | Runtime ->
      let id = Ident.create_local "module" in
      register_runtime_module id;
      ((id, Reg reg) :: env, table_of_layout (BIdent id) [] false lay)

(* Bind a module the program named. A flattened plain module stays
   flattened, which is why ordinary projects emit what they always
   emitted. Everything inside a runtime context gets a block or a
   closure bound to its own identifier, even an alias: a closure
   mentioning the alias then captures that one word, instead of the
   compiler having to know which other block the alias's fields
   happened to hang from. *)
and bind_module f env mode loc id_opt mty env_t m =
  let lay = layout_of loc env_t mty in
  match (mode, m.mr_functor) with
  | Flatten, Some info -> (
      match info.fn_clos with
      | LField (BSlot _, _, _) -> (env, m)
      | _ ->
          let reg = load_locn f env loc info.fn_clos in
          let off = alloc_slot () in
          emit f "store %s+%s, %s as i64" f.bounce off reg;
          ( env,
            { m with
              mr_functor =
                Some { info with fn_clos = LField (BSlot off, [], false) };
              mr_self = Some (LField (BSlot off, [], false)) } ))
  | Flatten, None -> (env, m)
  | Runtime, _ ->
      let id =
        match id_opt with
        | Some id -> id
        | None -> Ident.create_local "module"
      in
      register_runtime_module id;
      let reg =
        match (m.mr_functor, m.mr_self) with
        | Some info, _ -> load_locn f env loc info.fn_clos
        | None, Some l -> load_locn f env loc l
        | None, None -> materialize f env loc m lay
      in
      ((id, Reg reg) :: env, table_of_layout (BIdent id) [] false lay)

(* The names an include or a non-trivial open brings in. The type
   checker mints fresh identifiers for them (probed), so the
   signature is the map: each value loads once here, where
   initialization order guarantees it exists, and aliasing stays
   physical because the word itself moves. An open of a plain
   identifier never reaches this, because its references keep their
   qualified paths. *)
and bind_signature f env mode loc env_t src sg =
  List.fold_left
    (fun (env, m) item ->
      match item with
      | Types.Sig_value (id, _, _) -> (
          match find_value (Ident.name id) src with
          | Some (l, c) ->
              let r = load_locn f env loc l in
              let v = rename (Ident.name id) in
              emit f "%s = add %s, 0" v r;
              (* The word itself moved, so the code fact moves with
                 it: the fresh identifier names the same closure. *)
              Option.iter (note_known id) c;
              ( (id, Reg v) :: env,
                { m with mr_values = (Ident.name id, l, c) :: m.mr_values } )
          | None -> (env, m))
      | Types.Sig_typext (id, _, _, _) -> (
          match List.assoc_opt (Ident.name id) src.mr_exns with
          | Some l ->
              let r = load_locn f env loc l in
              let v = rename (Ident.name id) in
              emit f "%s = add %s, 0" v r;
              ( (id, Reg v) :: env,
                { m with mr_exns = (Ident.name id, l) :: m.mr_exns } )
          | None -> (env, m))
      | Types.Sig_module (id, Types.Mp_present, md, _, _) -> (
          match List.assoc_opt (Ident.name id) src.mr_modules with
          | Some sub ->
              let env, sub =
                if mode = Runtime then
                  bind_module f env mode loc (Some id) md.Types.md_type
                    env_t sub
                else (env, sub)
              in
              module_idents := (id, sub) :: !module_idents;
              (env, { m with mr_modules = (Ident.name id, sub) :: m.mr_modules })
          | None -> (env, m))
      | _ -> (env, m))
    (env, empty_module) sg

and gen_structure ?(m0 = empty_module) f env ~prefix ~mode structure =
  List.fold_left
    (fun (env, m) item ->
      match item.str_desc with
      | Tstr_eval (e, _) ->
          let _ = gen f env e in
          (env, m)
      | Tstr_value (rec_flag, bindings) ->
          let env = gen_bindings f env rec_flag bindings in
          let ids =
            List.concat_map (fun vb -> pat_ids vb.vb_pat) bindings
            |> List.fold_left
                 (fun a id -> if List.exists (Ident.same id) a then a else a @ [id])
                 []
          in
          let m =
            List.fold_left
              (fun m id ->
                match lookup env id with
                | Some (Reg r) ->
                    (* A flattened unit stores every value in its slot
                       as it initializes. A runtime structure keeps
                       the register, because the same body will run
                       again at the next application and a slot would
                       make two applications share state. *)
                    let l =
                      match mode with
                      | Flatten ->
                          let off = alloc_slot () in
                          emit f "store %s+%s, %s as i64" f.bounce off r;
                          LField (BSlot off, [], false)
                      | Runtime -> LReg r
                    in
                    { m with
                      mr_values =
                        (Ident.name id, l, known_of_id id) :: m.mr_values }
                | None -> m)
              m ids
          in
          (env, m)
      | Tstr_exception te ->
          gen_exn_item f env m ~prefix ~mode te.tyexn_constructor
      | Tstr_typext te ->
          (* Any extensible variant, not just exn. Nothing underneath
             ever cared which open type a constructor belonged to: the
             identifier is the same tag-248 block, construction and
             patterns already went through Cstr_extension, and module
             tables already carried Sig_typext items, so Format.stag
             and a user's own open type needed the refusal lifted
             rather than new machinery. An open type declaration
             itself has no runtime act at all. *)
          List.fold_left
            (fun (env, m) ec -> gen_exn_item f env m ~prefix ~mode ec)
            (env, m) te.tyext_constructors
      | Tstr_type _ -> (env, m)
      | Tstr_open od -> (
          (* An open of an identifier keeps qualified paths in the
             Typedtree (probed), so table resolution already covers
             it, shadowing included. An open of an application or a
             structure is another matter: it has effects, its names
             are fresh identifiers, and both facts need real code. *)
          match od.open_expr.mod_desc with
          | Tmod_ident _ -> (env, m)
          | _ ->
              let env, src =
                gen_module_expr f env ~prefix:None ~mode od.open_expr
              in
              let env, _ =
                bind_signature f env mode item.str_loc od.open_expr.mod_env
                  src od.open_bound_items
              in
              (env, m))
      | Tstr_modtype _ -> (env, m)
      | Tstr_module mb ->
          let name = mb.mb_name.txt in
          let sub_prefix =
            match (prefix, name) with
            | Some p, Some n -> Some (p ^ "." ^ n)
            | None, _ -> None
            | Some _, None -> prefix
          in
          let env, sub =
            match stdlib_alias_of_module mb.mb_expr with
            | Some target ->
                (* The table remembers what the name stands for, so
                   this unit and any later one canonicalize uses to
                   the Stdlib path; nothing initializes. *)
                (match mb.mb_id with
                 | Some id ->
                     stdlib_alias_idents :=
                       (id, target) :: !stdlib_alias_idents
                 | None -> ());
                (env, { empty_module with mr_alias = Some target })
            | None ->
                let env, sub =
                  gen_module_expr f env ~prefix:sub_prefix ~mode mb.mb_expr
                in
                bind_module f env mode mb.mb_loc mb.mb_id
                  mb.mb_expr.mod_type mb.mb_expr.mod_env sub
          in
          (match mb.mb_id with
           | Some id -> module_idents := (id, sub) :: !module_idents
           | None -> ());
          let m =
            match name with
            | Some n -> { m with mr_modules = (n, sub) :: m.mr_modules }
            | None -> m
          in
          (env, m)
      | Tstr_include incl ->
          let env, src = gen_module_expr f env ~prefix ~mode incl.incl_mod in
          let env, included =
            bind_signature f env mode item.str_loc incl.incl_mod.mod_env src
              incl.incl_type
          in
          ( env,
            { m with
              mr_values = included.mr_values @ m.mr_values;
              mr_exns = included.mr_exns @ m.mr_exns;
              mr_modules = included.mr_modules @ m.mr_modules } )
      | Tstr_recmodule mbs -> gen_recmodules f env m ~prefix ~mode mbs
      | Tstr_primitive vd ->
          (* An external declaration is a value like any other: a
             closure whose body is the primitive table row it names.
             That is what lets the vendored official sources run
             unmodified, %addint and caml_format_int included. A
             primitive with no row refuses by name, here at the
             declaration, rather than at some later use site. *)
          let prim_name =
            match vd.val_prim with n :: _ -> n | [] -> ""
          in
          (match List.assoc_opt prim_name external_prims with
           | None ->
               unsupported item.str_loc
                 "external primitive %s (no row in the primitive table; \
                  backend or sa_std gaps go to bear, not into a silent stub)"
                 prim_name
           | Some entry ->
               let params =
                 List.init entry.prim_arity (fun i ->
                     { p_id = None;
                       p_name = Printf.sprintf "a%d" i;
                       p_loc = item.str_loc; p_pat = None;
                       p_default = None })
               in
               let gen_body g genv regs =
                 let r = entry.prim_gen g genv item.str_loc regs in
                 emit g "return %s" r
               in
               let cd =
                 register_code ~self:(Some vd.val_id)
                   ~display:(Ident.name vd.val_id) params
                   (Custom gen_body) []
               in
               let clos = emit_closure f cd [] in
               let env = (vd.val_id, Reg clos) :: env in
               let l =
                 match mode with
                 | Flatten ->
                     let off = alloc_slot () in
                     emit f "store %s+%s, %s as i64" f.bounce off clos;
                     LField (BSlot off, [], false)
                 | Runtime -> LReg clos
               in
               ( env,
                 { m with
                   mr_values =
                     (Ident.name vd.val_id, l, known_of_id vd.val_id)
                     :: m.mr_values } ))
      | Tstr_class _ | Tstr_class_type _ -> unsupported item.str_loc "classes"
      | Tstr_attribute _ -> (env, m))
    (env, m0) structure.str_items

(* Recursive modules share the block shape, with the blocks existing
   before any body runs. Every field starts as the null word, bodies
   initialize in immediate-dependency order (stock reorders them
   too, probed: a module that loads a sibling's value runs after the
   sibling, whatever order the source wrote), and each body stores
   its fields when it finishes. A function called during
   initialization that reaches a field nobody has stored yet raises
   Undefined_recursive_module, which is what the checked flag on
   these locations is for. *)
and gen_recmodules f env m ~prefix ~mode mbs =
  let loc = (List.hd mbs).mb_loc in
  let entries =
    List.map
      (fun mb ->
        let lay = layout_of mb.mb_loc mb.mb_expr.mod_env mb.mb_expr.mod_type in
        let items =
          match lay with LSignature items -> items | LFunctor _ -> []
        in
        let zero = const_reg f 0L in
        (* A recursive functor needs no block, only a word its
           closure will land in; the null word marks it undefined
           until then, same as a field. *)
        let blk =
          match lay with
          | LSignature _ -> alloc_block f 0 (List.map (fun _ -> zero) items)
          | LFunctor _ ->
              let r = rename "functor" in
              emit f "%s = add %s, 0" r zero;
              r
        in
        (mb, lay, items, blk))
      mbs
  in
  let env, tables =
    List.fold_left
      (fun (env, tables) (mb, lay, _, blk) ->
        let env, table =
          match mode with
          | Flatten ->
              let off = alloc_slot () in
              emit f "store %s+%s, %s as i64" f.bounce off blk;
              (env, table_of_layout (BSlot off) [] true lay)
          | Runtime ->
              let id =
                match mb.mb_id with
                | Some id -> id
                | None -> Ident.create_local "module"
              in
              register_runtime_module id;
              ((id, Reg blk) :: env, table_of_layout (BIdent id) [] true lay)
        in
        (match mb.mb_id with
         | Some id -> module_idents := (id, table) :: !module_idents
         | None -> ());
        (env, tables @ [ table ]))
      (env, []) entries
  in
  let rec_ids = List.concat_map (fun mb -> Option.to_list mb.mb_id) mbs in
  let deps mb =
    List.filter
      (fun id ->
        List.exists (Ident.same id) rec_ids
        && not (match mb.mb_id with Some own -> Ident.same own id | None -> false))
      (immediate_of_module rec_ids mb.mb_expr)
  in
  (* Ready modules first, source order among them. A remaining cycle
     keeps source order; the type checker has already refused the
     cycles no order can initialize, and the checked loads catch the
     rest at runtime exactly as stock does. *)
  let rec order done_ids remaining =
    match remaining with
    | [] -> []
    | _ ->
        let ready, _rest =
          List.partition
            (fun (mb, _, _, _) ->
              List.for_all
                (fun d -> List.exists (Ident.same d) done_ids)
                (deps mb))
            remaining
        in
        let next, rest =
          match ready with
          | [] -> (List.hd remaining, List.tl remaining)
          | first :: _ ->
              ( first,
                List.filter (fun e -> e != first) remaining )
        in
        let mb, _, _, _ = next in
        next :: order (Option.to_list mb.mb_id @ done_ids) rest
  in
  let env =
    List.fold_left
      (fun env (mb, lay, items, blk) ->
        let sub_prefix =
          match (prefix, mb.mb_name.txt) with
          | Some p, Some n -> Some (p ^ "." ^ n)
          | None, _ -> None
          | Some _, None -> prefix
        in
        (* The body always generates in a runtime context, even in a
           flattened unit, because its values belong in this block
           and nowhere else. *)
        let env, src =
          gen_module_expr f env ~prefix:sub_prefix ~mode:Runtime mb.mb_expr
        in
        (match lay with
         | LFunctor _ ->
             let clos = materialize f env loc src lay in
             emit f "%s = add %s, 0" blk clos;
             (* A flattened recursive functor also lands in its slot,
                which is where its table says the closure lives. *)
             (match
                List.find_opt
                  (fun (mb', _) -> mb' == mb)
                  (List.combine mbs tables)
              with
              | Some (_, { mr_functor = Some { fn_clos = LField (BSlot off, [], _); _ }; _ }) ->
                  emit f "store %s+%s, %s as i64" f.bounce off clos
              | _ -> ())
         | LSignature _ -> ());
        List.iteri
          (fun i (name, item) ->
            let reg =
              match item with
              | LIValue ->
                  load_locn f env loc (Option.get (value_locn name src))
              | LIExn -> load_locn f env loc (List.assoc name src.mr_exns)
              | LIModule sub_lay ->
                  materialize f env loc (List.assoc name src.mr_modules)
                    sub_lay
            in
            emit f "store %s+%d, %s as i64" blk (8 * i) reg)
          items;
        env)
      env (order [] entries)
  in
  let m =
    List.fold_left2
      (fun m mb table ->
        match mb.mb_name.txt with
        | Some n -> { m with mr_modules = (n, table) :: m.mr_modules }
        | None -> m)
      m mbs tables
  in
  (env, m)

and gen_exn_item f env m ~prefix ~mode ec =
  (* Exception display names, probed shape by shape: a named functor
     parameter shows as F(X).E, nested parameters stack, and a unit
     functor or a local module resets the name to the bare E, which
     is why the prefix is an option and None stays None through
     submodules. *)
  let display =
    match prefix with
    | Some p -> p ^ "." ^ ec.ext_name.txt
    | None -> ec.ext_name.txt
  in
  let env = gen_exception_decl ~display f env ec in
  match lookup env ec.ext_id with
  | Some (Reg r) ->
      let l =
        match mode with
        | Flatten ->
            let off = alloc_slot () in
            emit f "store %s+%s, %s as i64" f.bounce off r;
            LField (BSlot off, [], false)
        | Runtime -> LReg r
      in
      (env, { m with mr_exns = (ec.ext_name.txt, l) :: m.mr_exns })
  | None -> (env, m)

and gen_module_expr f env ~prefix ~mode me =
  match me.mod_desc with
  | Tmod_structure s -> gen_structure f env ~prefix ~mode s
  | Tmod_ident (path, _) -> (
      match resolve_module path with
      | Some m -> (env, m)
      | None ->
          unsupported me.mod_loc
            "module alias to %s (its module is not part of this compilation)"
            (Path.name path))
  | Tmod_constraint (inner, mty, _, _) ->
      let env, m = gen_module_expr f env ~prefix ~mode inner in
      (env, constrain_module f env me.mod_loc m (layout_of me.mod_loc me.mod_env mty))
  | Tmod_functor (param, body) ->
      (* A functor is a closure from argument block to result block,
         built where it is defined and capturing what its body
         mentions of the outside. The body generates in a runtime
         context every time the closure runs, so two applications
         share nothing: refs, lazy suspensions and exception
         identifiers are all fresh per application, and the runtime
         exception counter keeps even structural comparison honest
         about which application an exception came from. *)
      let param_id, param_lay, body_prefix =
        match param with
        | Unit -> (None, None, None)
        | Named (id, name, mty) ->
            let lay = layout_of me.mod_loc mty.mty_env mty.mty_type in
            (match id with
             | Some id ->
                 register_runtime_module id;
                 module_idents :=
                   (id, table_of_layout (BIdent id) [] false lay)
                   :: !module_idents
             | None -> ());
            let shown = match name.txt with Some n -> n | None -> "_" in
            ( id, Some lay,
              Option.map (fun p -> p ^ "(" ^ shown ^ ")") prefix )
      in
      let result_lay = layout_of body.mod_loc body.mod_env body.mod_type in
      let captures = free_of_module me in
      let param_rec =
        { p_id = param_id;
          p_name =
            (match param_id with Some id -> Ident.name id | None -> "module");
          p_loc = me.mod_loc; p_pat = None; p_default = None }
      in
      let gen_body g env _regs =
        let env, m =
          gen_module_expr g env ~prefix:body_prefix ~mode:Runtime body
        in
        let r = materialize g env body.mod_loc m result_lay in
        emit g "return %s" r
      in
      let cd =
        register_code ~self:None
          ~display:(match prefix with Some p -> p | None -> "functor")
          [ param_rec ] (Custom gen_body) captures
      in
      let clos =
        emit_closure f cd (List.map (capture_reg me.mod_loc env) captures)
      in
      ( env,
        { empty_module with
          mr_functor =
            Some
              { fn_clos = LReg clos; fn_param = param_lay;
                fn_result = result_lay };
          mr_self = Some (LReg clos) } )
  | Tmod_apply (fn, arg, _) ->
      (* The argument evaluates before the functor expression,
         probed: G(A)(B) runs B's effects before A's. Materializing
         the argument only loads words, so it can wait until the
         functor's own layout is known. *)
      let env, arg_m = gen_module_expr f env ~prefix:None ~mode arg in
      let env, fn_m = gen_module_expr f env ~prefix ~mode fn in
      let info =
        match fn_m.mr_functor with
        | Some info -> info
        | None ->
            unsupported me.mod_loc
              "functor application whose functor is not part of this \
               compilation"
      in
      let arg_reg =
        match info.fn_param with
        | None -> unit_reg f
        | Some lay -> materialize f env arg.mod_loc arg_m lay
      in
      let clos = load_locn f env me.mod_loc info.fn_clos in
      let result = apply_regs f clos [ arg_reg ] in
      anchor_block f env mode info.fn_result result
  | Tmod_unpack (e, mty) ->
      let reg = gen f env e in
      anchor_block f env mode (layout_of me.mod_loc me.mod_env mty) reg

(* Tail position, and the constant-stack story in one place.

   A self tail call still becomes parameter reassignment plus a jump
   to L_RECUR, which re-runs pattern parameters. Every other user
   call in tail position, mutual recursion and unknown closures
   included, writes its closure and arguments into a bounce buffer
   that main allocated once and returns a dummy; the ocaml_apply
   loop that entered this function picks the bounce up and goes
   around again. One buffer is enough because execution is
   sequential: an inner call consumes and clears the flag before it
   returns to its caller. The buffer matters as much as the loop.
   Allocating an argument block per bounce would keep the stack flat
   and eat the 16MB arena instead, at roughly 40 bytes per iteration
   of a million-iteration loop. Arguments sit 1024 words into the
   buffer so the trampoline can prepend arguments supplied earlier
   in place, which keeps even a partially applied tail loop free of
   allocation. Over-application is the one case that allocates,
   because the arguments left over have to survive the call that
   consumes the first part, bounces and all. *)

let bounce_args_offset = 8 * 1047

let emit_bounce f clos regs =
  f.bounced <- true;
  List.iteri
    (fun i r ->
      emit f "store %s+%d, %s as i64" f.bounce
        (bounce_args_offset + (8 * i)) r)
    regs;
  emit f "store %s+8, %s as i64" f.bounce clos;
  emit f "store %s+16, %d as i64" f.bounce (List.length regs);
  emit f "store %s+0, 1 as i64" f.bounce;
  emit f "return 1"

let rec tail_cont f self =
  { cc_branch = (fun env e -> gen_tail f env self e);
    (* The helper loses the self tail-call shortcut, because the
       parameter registers it would reassign belong to another
       frame. It bounces through the closure instead, which is
       still constant stack. *)
    cc_rebranch = (fun g env e -> gen_tail g env None e);
    cc_call = (fun clos scrut -> emit_bounce f clos [ scrut ]);
    cc_helper_call = (fun g clos scrut -> emit_bounce g clos [ scrut ]) }

and gen_tail f env (self : (Ident.t * string list) option) e =
  match folded_string e with
  | Some s ->
      f.fresh_root <- false;
      emit f "return %s" (gen_string_fresh f s)
  | None -> gen_tail_unfolded f env self e

and gen_tail_unfolded f env (self : (Ident.t * string list) option) e =
  let root = f.fresh_root in
  f.fresh_root <- false;
  let w = expr_weight e in
  let deep =
    match e.exp_desc with
    | Texp_apply _ | Texp_construct _ | Texp_tuple _ | Texp_array _
    | Texp_record _ -> true
    | _ -> false
  in
  if w >= 16 && (f.lines > line_budget || (deep && not root && f.lines + w * 5 > 1750)) then
    match outline_closure f env e with
    | Some clos -> emit_bounce f clos [ unit_reg f ]
    | None -> gen_tail_here f env self e
  else gen_tail_here f env self e

and gen_tail_here f env (self : (Ident.t * string list) option) e =
  match e.exp_desc with
  | Texp_ifthenelse (cond, then_e, else_e) ->
      let c = untag f (gen f env cond) in
      let lt = fresh_label f "TTHEN" in
      let le = fresh_label f "TELSE" in
      emit f "br %s -> %s, %s" c lt le;
      label f lt;
      gen_tail f env self then_e;
      label f le;
      (match else_e with
       | Some e -> gen_tail f env self e
       | None -> emit f "return 1")
  | Texp_match (scrut, cases, _) ->
      let _ =
        require_value scrut.exp_loc "a match scrutinee" scrut.exp_env scrut.exp_type
      in
      let values, exns = split_cases cases in
      let cont = tail_cont f self in
      (match exns with
       | [] ->
           let s = gen f env scrut in
           gen_cases f env s values ~cont
             ~fallthrough:(fun g _ -> raise_loc_exn g "Match_failure" e.exp_loc)
       | _ ->
           let lh = fresh_label f "MHANDLER" in
           let saved = f.handler in
           f.handler <- Some lh;
           let s = gen f env scrut in
           f.handler <- saved;
           gen_cases f env s values ~cont
             ~fallthrough:(fun g _ -> raise_loc_exn g "Match_failure" e.exp_loc);
           emit_handler f env lh exns ~cont)
  | Texp_try (body, cases) ->
      (* A call in the try body is not a tail call, in stock OCaml
         either, because the handler has to stay alive. The body
         therefore generates normally and returns its value, while
         handler branches keep true tail position. *)
      let lh = fresh_label f "HANDLER" in
      let saved = f.handler in
      f.handler <- Some lh;
      let v = gen f env body in
      f.handler <- saved;
      emit f "return %s" v;
      emit_handler f env lh (List.map case_tuple cases)
        ~cont:(tail_cont f self)
  | Texp_letexception (ec, body) ->
      gen_tail f (gen_exception_decl f env ec) self body
  | Texp_sequence (a, b) ->
      let _ = gen f env a in
      gen_tail f env self b
  | Texp_let (rec_flag, bindings, body) ->
      gen_tail f (gen_bindings f env rec_flag bindings) self body
  | Texp_open (od, e) -> (
      match od.open_expr.mod_desc with
      | Tmod_ident _ -> gen_tail f env self e
      | _ ->
          let env, src =
            gen_module_expr f env ~prefix:None ~mode:Runtime od.open_expr
          in
          let env, _ =
            bind_signature f env Runtime e.exp_loc od.open_expr.mod_env src
              od.open_bound_items
          in
          gen_tail f env self e)
  | Texp_letmodule (id, _, _, me, body) -> (
      match stdlib_alias_of_module me with
      | Some target ->
          (match id with
           | Some id ->
               stdlib_alias_idents := (id, target) :: !stdlib_alias_idents
           | None -> ());
          gen_tail f env self body
      | None ->
          (* The body keeps tail position, so a loop that builds a
             local module per turn still bounces instead of nesting
             applies. *)
          let env, m =
            gen_module_expr f env ~prefix:None ~mode:Runtime me
          in
          let env, m =
            bind_module f env Runtime e.exp_loc id me.mod_type me.mod_env m
          in
          (match id with
           | Some id -> module_idents := (id, m) :: !module_idents
           | None -> ());
          gen_tail f env self body)
  | Texp_apply (fn, args) ->
      let fn = canon_ident fn in
      let args = supplied_args args in
      if List.exists (fun a -> a = None) args then begin
        (* An application with holes builds a wrapper closure, so it
           is a value and not a tail call, however deep in tail
           position it sits. The wrapper's own body bounces. *)
        let r = gen_here f env e in
        emit f "return %s" r
      end
      else
      let args = List.map Option.get args in
      let qualified_unknown =
        match fn.exp_desc with
        | Texp_ident (path, _, _) ->
            stdlib_name path = None && stdlib_module path = None
            && (match path with Path.Pident _ -> false | _ -> true)
        | _ -> false
      in
      let pipeline =
        match fn.exp_desc, args with
        | Texp_ident (path, _, _), [ a; b ] -> (
            match stdlib_name path with
            | Some "|>" -> Some (a, b)
            | Some "@@" -> Some (b, a)
            | _ -> None)
        | _ -> None
      in
      if pipeline <> None then begin
        let value, fn = Option.get pipeline in
        let v = gen f env value in
        emit_bounce f (gen f env fn) [ v ]
      end
      else if
        direct_prim fn (List.length args) <> None
        || fast_printf_plan fn args <> None
        || is_exact_stdlib fn (List.length args) || qualified_unknown
      then begin
        let r = gen_here f env e in
        emit f "return %s" r
      end
      else if List.length args > 1024 then
        unsupported e.exp_loc
          "tail call with %d arguments (the bounce buffer holds 1024)"
          (List.length args)
      else begin
        let regs = gen_right_to_left gen f env args in
        match (self, fn.exp_desc) with
        | Some (n, params), Texp_ident (Path.Pident id, _, _)
          when Ident.same n id && List.length params = List.length regs ->
            let temps =
              List.map
                (fun r -> let t = fresh f in emit f "%s = add %s, 0" t r; t)
                regs
            in
            List.iter2 (fun p t -> emit f "%s = add %s, 0" p t) params temps;
            emit_tick f;
            emit f "jmp L_RECUR"
        | _ ->
            emit_bounce f (gen f env fn) regs
      end
  | _ ->
      let r = gen_here f env e in
      emit f "return %s" r


let runtime = {|
@extern sa_print_bytes(&msg: ptr, len: u64) -> void
@extern sa_io_write_all(handle: u64, &msg: ptr, len: u64) -> i32
@extern sa_io_read(handle: u64, &buf: ptr, len: u64, &out: ptr) -> i32
@extern memmove(&d: ptr, &s: ptr, n: u64) -> i64
@extern memset(&d: ptr, c: i64, n: u64) -> i64
@extern memcmp(&a: ptr, &b: ptr, n: u64) -> i64
@extern sa_env_get(&name: ptr, nlen: u64) -> i64
@extern sa_md5(&data: ptr, len: u64, &out: ptr) -> i64
@extern sa_crypto_random_bytes(&buf: ptr, len: u64) -> i64
@extern sa_time_unix_ns() -> i64
@extern sa_time_instant_ns() -> i64
@extern mmap(addr: i64, len: u64, prot: i64, flags: i64, fd: i64, off: i64) -> i64
@extern mprotect(addr: i64, len: u64, prot: i64) -> i64
@extern sa_modstate_get_u64(key: u64) -> u64
@extern sa_modstate_set_u64(key: u64, value: u64) -> i32
@extern sa_time_cpu_ns() -> i64
@extern sa_fd_read(fd: i32, &buf: ptr, cap: i64) -> i64
@extern sa_fd_write(fd: i32, &buf: ptr, len: i64) -> i64
@extern sa_fd_close(fd: i32) -> i64
@extern sa_last_errno() -> i64
@extern sa_std_fs_open_options(&path: ptr, path_len: u64, flags: u32, create_mode: u32, custom_flags: u32, &out_handle: ptr) -> i64
@extern sa_std_fs_file_seek(file: u64, whence: u32, offset: i64, &out_pos: ptr) -> i64
@extern sa_std_fs_exists(&path: ptr, path_len: u64) -> i64
@extern sa_std_fs_remove(&path: ptr, path_len: u64) -> i64
@extern sa_std_fs_read_dir_entries(&path: ptr, path_len: u64, max_entries: u64, &out_handle: ptr) -> i64
@extern sa_fs_dir_entries_len(entries: u64) -> i64
@extern sa_fs_dir_entries_entry(entries: u64, index: u64, &out_name_ptr: ptr, &out_name_len: ptr, &out_kind: ptr) -> i64
@extern sa_fs_rename(&from_path: ptr, from_len: u64, &to_path: ptr, to_len: u64) -> i64
@extern sa_fs_create_dir_mode(&path: ptr, path_len: u64, mode: u32) -> i64
@extern sa_fs_remove_dir(&path: ptr, path_len: u64) -> i64
@extern sa_env_current_dir() -> i64
@extern sa_env_current_exe() -> i64
@extern sa_env_set_current_dir(&path: ptr, plen: u64) -> i64
@extern sa_std_process_spawn(&argv: ptr, argv_len: u64, &out_handle: ptr) -> i64
@extern sa_std_process_wait_raw(handle: u64, &out_raw: ptr) -> i64
@extern sys_argc() -> i64
@extern sys_argv(i: i64) -> i64
@extern sys_exit(code: i32) -> void
@extern sa_std_process_id() -> i64
@extern sa_env_set_var(&name: ptr, nlen: u64, &val: ptr, vlen: u64) -> i64
@extern sa_term_restore_install(&seq: ptr, seq_len: u64) -> i32
@extern sa_term_restore_set_active(active: i64) -> i32
@extern sa_env_remove_var(&name: ptr, nlen: u64) -> i64
@extern sa_fs_chown(&path: ptr, path_len: u64, uid: u32, gid: u32, has_uid: u32, has_gid: u32) -> i64
@extern sa_fs_chroot(&path: ptr, path_len: u64) -> i64
@extern sa_fs_fchown(file: u64, uid: u32, gid: u32, has_uid: u32, has_gid: u32) -> i64
@extern sa_fs_file_sync(file: u64) -> i64
@extern sa_fs_file_truncate(file: u64, new_size: u64) -> i64
@extern sa_fs_hard_link(&from_path: ptr, from_len: u64, &to_path: ptr, to_len: u64) -> i64
@extern sa_fs_set_permissions(&path: ptr, path_len: u64, mode: u32) -> i64
@extern sa_fs_set_times_ms(&path: ptr, path_len: u64, accessed_ms: i64, modified_ms: i64) -> i64
@extern sa_fs_symlink(&target_path: ptr, target_len: u64, &link_path: ptr, link_len: u64) -> i64
@extern sa_net_tcp_stream_shutdown(stream: u64, how: u32) -> i64
@extern sa_std_fd_dup_raw(fd: i32, &out_handle: ptr) -> i64
@extern sa_std_fd_is_terminal(handle: u64, &out_flag: ptr) -> i64
@extern sa_std_fs_canonicalize(&path: ptr, path_len: u64, &out_handle: ptr) -> i64
@extern sa_std_fs_metadata(&path: ptr, path_len: u64, &out_handle: ptr) -> i64
@extern sa_std_fs_read_link(&path: ptr, path_len: u64, &out_handle: ptr) -> i64
@extern sa_std_net_addr_format(addr: u64, &out: ptr, out_cap: u64, &out_len: ptr) -> i64
@extern sa_std_net_addr_list_next(list: u64, &out_ok: ptr, &out_addr: ptr) -> i64
@extern sa_std_net_socket_getsockopt_int(handle: u64, level: i32, optname: u32, &out_value: ptr) -> i64
@extern sa_std_net_socket_setsockopt(handle: u64, level: i32, optname: u32, &value: ptr, value_len: u64) -> i64
@extern sa_std_net_socket_setsockopt_int(handle: u64, level: i32, optname: u32, value: i32) -> i64
@extern sa_std_net_tcp_connect(&host: ptr, host_len: u64, port: u32, &out_handle: ptr) -> i64
@extern sa_std_net_tcp_listen(&host: ptr, host_len: u64, port: u32, &out_handle: ptr, &out_bound_port: ptr) -> i64
@extern sa_std_net_tcp_stream_peek(stream: u64, &buf: ptr, cap: u64, &out_read: ptr) -> i64
@extern sa_std_net_tcp_stream_set_nonblocking(stream: u64, enabled: i32) -> i64
@extern sa_std_net_to_socket_addr_list(&host: ptr, host_len: u64, port: u32, &out_handle: ptr) -> i64
@extern sa_std_net_unix_accept(listener: u64, &out_handle: ptr) -> i64
@extern sa_std_net_unix_connect(&path: ptr, path_len: u64, &out_handle: ptr) -> i64
@extern sa_std_net_unix_listen(&path: ptr, path_len: u64, &out_handle: ptr) -> i64
@extern sa_std_net_unix_pair(&out_left: ptr, &out_right: ptr) -> i64
@extern sa_std_process_child_id(handle: u64, &out_pid: ptr) -> i64
@extern sa_std_process_group_id() -> i64
@extern sa_std_process_parent_id() -> i64
@extern sa_std_process_send_signal(handle: u64, signal: i32) -> i64
@extern sa_std_process_spawn_command_ext(&argv: ptr, argv_len: u64, &cwd: ptr, cwd_len: u64, has_cwd: u32, &arg0: ptr, arg0_len: u64, has_arg0: u32, process_group: i32, has_process_group: u32, setsid: u32, &out_handle: ptr) -> i64
@extern sa_std_process_try_wait_raw(handle: u64, &out_ready: ptr, &out_raw: ptr) -> i64
@extern sa_std_process_user_id() -> i64
@extern sa_pty_spawn_cwd(&file: ptr, file_len: u64, &argv: ptr, argv_len: u64, cols: u16, rows: u16, &cwd: ptr, cwd_len: u64, &out_handle: ptr) -> i32
@extern sa_pty_read(handle: u64, &buf: ptr, cap: u64, &out_read: ptr) -> i64
@extern sa_pty_write(handle: u64, &buf: ptr, len: u64, &out_written: ptr) -> i64
@extern sa_pty_poll(handle: u64, timeout_ms: i32, &out_events: ptr) -> i64
@extern sa_pty_resize(handle: u64, cols: u16, rows: u16) -> i64
@extern sa_pty_winsize(handle: u64, &out_cols: ptr, &out_rows: ptr) -> i64
@extern sa_pty_pid(handle: u64, &out_pid: ptr) -> i64
@extern sa_pty_kill(handle: u64, sig: u32) -> i64
@extern sa_pty_try_wait(handle: u64, &out_done: ptr, &out_status: ptr) -> i64
@extern sa_pty_close(handle: u64) -> i64
@extern sa_term_epoll_close(epoll: u64) -> i64
@extern sa_term_epoll_create(flags: u32, &out_handle: ptr) -> i64
@extern sa_term_epoll_ctl(epoll: u64, op: u32, target: u64, events: u32, data: u64) -> i64
@extern sa_term_epoll_wait(epoll: u64, &events: ptr, max_events: u64, timeout_ms: i32, &out_count: ptr) -> i64
@extern sa_term_raw_enter(handle: u64, &out_session: ptr) -> i64
@extern sa_time_sleep_ns(ns: u64) -> i64
@extern sa_signal_watch(signum: i64) -> i64
@extern sa_signal_pending() -> i64
@extern sa_signal_ignore(signum: i64) -> i64
@extern sa_signal_default(signum: i64) -> i64
@extern sa_sigprocmask(how: i32, set: u64, &old: ptr) -> i32
@extern sa_sigpending(&out: ptr) -> i32
@extern sa_setitimer(which: i64, interval_ns: i64, value_ns: i64, &old_interval: ptr, &old_value: ptr) -> i64
@extern sa_getitimer(which: i64, &interval: ptr, &value: ptr) -> i64
@extern sa_ioctl(fd: i64, request: i64, arg: i64) -> i64
@extern sa_pty_master_fd(handle: i64, &out_fd: ptr) -> i64
@extern sa_alarm(ms: i64) -> i64
@extern sa_thr_create(*entry: ptr, arg: u64, stack_bytes: u64, &out: ptr) -> i32
@extern sa_thr_join(handle: u64, &out: ptr) -> i32
@extern sa_thr_detach(handle: u64) -> i32
@extern sa_thr_exit(result: u64) -> void
@extern sa_thr_tls_get() -> u64
@extern sa_thr_tls_set(v: u64) -> i32
@extern sa_thr_after_fork_child() -> i32
@extern sa_thr_mutex_lock(&m: ptr) -> i32
@extern sa_thr_mutex_unlock(&m: ptr) -> i32
@extern sa_thr_cond_wait(&c: ptr, &m: ptr, timeout_ms: i64) -> i32
@extern sa_thr_cond_broadcast(&c: ptr) -> i32
@extern sa_term_raw_leave(session: u64) -> i64
@extern sa_term_winsize(handle: u64, &out_size: ptr) -> i64
@extern sa_unix_fork() -> i32
@extern sa_unix_execve(&path: ptr, path_len: u64, &argv: ptr, argv_len: u64, &envp: ptr, envp_len: u64) -> i32
@extern sa_unix_waitpid(pid: i32, &out: ptr, options: i32) -> i32
@extern sa_unix_kill(pid: i32, sig: i32) -> i32
@extern sa_unix_setsid() -> i32
@extern sa_unix_setpgid(pid: i32, pgid: i32) -> i32
@extern sa_unix_getpgid(pid: i32) -> i32
@extern sa_unix_getsid(pid: i32) -> i32
@extern sa_unix_lockf(fd: i32, cmd: i32, len: i64) -> i32
@extern sa_pipe(&out: ptr, flags: i32) -> i32
@extern sa_dup2(oldfd: i32, newfd: i32, flags: i32) -> i32
@extern sa_fcntl(fd: i32, cmd: i32, arg: i64) -> i32
@extern sa_umask(mask: i32) -> i32
@extern sa_stat(&path: ptr, path_len: u64, &out: ptr) -> i32
@extern sa_lstat(&path: ptr, path_len: u64, &out: ptr) -> i32
@extern sa_fstat(fd: i32, &out: ptr) -> i32
@extern sa_access(&path: ptr, path_len: u64, mode: i32) -> i32
@extern sa_chmod(&path: ptr, path_len: u64, mode: i32) -> i32
@extern sa_fchmod(fd: i32, mode: i32) -> i32
@extern sa_fs_mkfifo(&path: ptr, path_len: u64, mode: u32) -> i32
@extern sa_std_net_tcp_accept_addr(listener: u64, &out_stream: ptr, &out_addr: ptr) -> i64
@extern sa_math_sqrt(x: f64) -> f64
@extern sa_math_exp(x: f64) -> f64
@extern sa_math_log(x: f64) -> f64
@extern sa_math_log10(x: f64) -> f64
@extern sa_math_log2(x: f64) -> f64
@extern sa_math_expm1(x: f64) -> f64
@extern sa_math_log1p(x: f64) -> f64
@extern sa_math_cos(x: f64) -> f64
@extern sa_math_sin(x: f64) -> f64
@extern sa_math_tan(x: f64) -> f64
@extern sa_math_acos(x: f64) -> f64
@extern sa_math_asin(x: f64) -> f64
@extern sa_math_atan(x: f64) -> f64
@extern sa_math_cosh(x: f64) -> f64
@extern sa_math_sinh(x: f64) -> f64
@extern sa_math_tanh(x: f64) -> f64
@extern sa_math_ceil(x: f64) -> f64
@extern sa_math_floor(x: f64) -> f64
@extern sa_math_atan2(x: f64, y: f64) -> f64
@extern sa_math_hypot(x: f64, y: f64) -> f64
@const OCAML_MINUS = utf8:"-"
@const OCAML_FATAL = utf8:"Fatal error: exception "
@const OCAML_FINALLY = utf8:"Fun.Finally_raised: "
@const OCAML_LPAREN = utf8:"("
@const OCAML_RPAREN = utf8:")"
@const OCAML_COMMA = utf8:", "
@const OCAML_QUOTE = utf8:"\""
@const OCAML_UNDER = utf8:"_"
@const OCAML_NL = utf8:"\n"
@const OCAML_SH = utf8:"sh"
@const OCAML_SH_C = utf8:"-c"
@const OCAML_SH_DASH = utf8:"--"
@const OCAML_UNAME_OSTYPE = utf8:"/proc/sys/kernel/ostype"
@const OCAML_UNAME_OSRELEASE = utf8:"/proc/sys/kernel/osrelease"
@const OCAML_UNAME_MACHINE = utf8:"x86_64"

@const OCAML_GC_PREFIX = utf8:"ocaml-sa gc: "
@const OCAML_GC_HEAP_KB = utf8:"OCAML_SA_GC_HEAP_KB"
@const OCAML_GC_MAX_KB = utf8:"OCAML_SA_GC_MAX_KB"
@const OCAML_GC_OFF = utf8:"OCAML_SA_GC_OFF"
@const OCAML_GC_POISON = utf8:"OCAML_SA_GC_POISON"
@const OCAML_GC_VERBOSE = utf8:"OCAML_SA_GC_VERBOSE"
@const OCAML_GC_EVERY = utf8:"OCAML_SA_GC_EVERY"
@const OCAML_GC_BADENV = utf8:"bad GC environment value (want a plain non-negative decimal): "
@const OCAML_GC_MMAP = utf8:"mmap failed during GC setup, errno "
@const OCAML_GC_MPROTECT = utf8:"mprotect failed while growing the heap, errno "
@const OCAML_GC_SHADOW = utf8:"shadow stack overflow (32 MiB of roots; recursion this deep wants a bigger shadow stack, not a silent truncation)"
@const OCAML_GC_TAG = utf8:"marker met tag 249, which this compiler never emits; the heap is corrupt or a new block shape landed without teaching the marker"
@const OCAML_GC_OOM = utf8:"out of memory: requested words "
@const OCAML_GC_OOM2 = utf8:", heap words "
@const OCAML_GC_OOM3 = utf8:", live words after collecting "
@const OCAML_GC_OOM4 = utf8:", collections "
@const OCAML_GC_OOM5 = utf8:", cap words "
@const OCAML_GC_OOM6 = utf8:" (raise OCAML_SA_GC_MAX_KB if the working set is real)"
@const OCAML_GC_FINQ = utf8:"finaliser queue or registry overflow (half a million live entries; this is a limit, not a silent drop)"
@const OCAML_GC_V1 = utf8:"collect "
@const OCAML_GC_V2 = utf8:": live words "
@const OCAML_GC_V3 = utf8:", heap words "
@const OCAML_GC_V4 = utf8:", pause ns "

// ---------- the garbage collector ----------
//
// A non-moving mark-sweep collector over one reserved address range.
// Non-moving is the load-bearing choice: physical equality, the
// addresses sa_std keeps, and code pointers in closures all stay
// true without a write barrier or a forwarding story, and the price
// (fragmentation) is paid openly with coalescing free lists and a
// heap that grows when the live set says it should.
//
// The heap is one PROT_NONE|MAP_NORESERVE reservation (2 GiB by
// default) committed from the bottom with mprotect, so membership
// is a range comparison and a block's identity never depends on
// which chunk it landed in. Blocks are an even number of words
// (header plus fields, one slack word when the fields are even),
// which keeps every header 16-aligned, every split remainder usable
// (the smallest free block is two words: size, next), and the sweep
// a plain linear walk whose step comes from the header itself. A
// bitmap with one bit per word records object starts, because root
// slots are position-precise but content-conservative: a slot may
// hold the bit pattern of a float that happens to look like a heap
// address, and only the bitmap can tell an object start from the
// middle of a block. Fields go through the same validation, so Obj
// tricks and fake pointers stop at the same gate.
//
// Roots come from a shadow stack, not the machine stack. Generated
// functions mirror every register that can hold a heap value into a
// flat frame (the emitter does it; see emit in the frontend), the
// trampoline restores the top around each call_indirect, and the
// hand-written runtime pushes its own small frames where a local
// has to survive an allocation or user code. The shared bounce
// buffer is the other root set, scanned by its real layout rather
// than as the tag-0 block it pretends to be. Conservative machine
// stack scanning was considered as a cross-check and dropped: the
// backend gives no stack bounds, and the poison debug mode catches
// missed roots more honestly than a guessed range would.
//
// Collection runs only inside ocaml_alloc (or an explicit Gc call),
// single-threaded, stop-the-world. Exhaustion collects first, grows
// second, and fails loudly with readings third. Nothing here reads
// the environment after startup, and nothing allocates OCaml blocks.

// A fatal GC error: prefix, message, newline, exit 2. Never a
// silent fallback, never the backend arena's 235.
@ocaml_gc_fatal(msg: ptr, len: i64) -> i64:
L_ENTRY:
    a = call @sa_io_write_all(3, &OCAML_GC_PREFIX, 13)
    b = call @sa_io_write_all(3, &msg, len)
    c = call @sa_io_write_all(3, &OCAML_NL, 1)
    call @sys_exit(2)
    return 0

@ocaml_gc_fatal_num(msg: ptr, len: i64, n: i64) -> i64:
L_ENTRY:
    a = call @sa_io_write_all(3, &OCAML_GC_PREFIX, 13)
    b = call @sa_io_write_all(3, &msg, len)
    call @ocaml_eprint_i64(n)
    c = call @sa_io_write_all(3, &OCAML_NL, 1)
    call @sys_exit(2)
    return 0

// One environment variable, read once at startup. Missing answers
// -1; anything that is not a plain decimal dies loudly with the
// variable's name, because a typo'd heap size that silently becomes
// the default is exactly the kind of lie this project refuses.
@ocaml_gc_env(name: ptr, nlen: i64) -> i64:
L_ENTRY:
    d = call @sa_env_get(&name, nlen)
    missing = eq d, 0
    br missing -> L_NO, L_OK
L_NO:
    return -1
L_OK:
    len = load d+0 as i64
    empty = eq len, 0
    br empty -> L_BAD, L_GO
L_GO:
    v = 0
    i = 0
L_C:
    more = slt i, len
    br more -> L_B, L_DONE
L_B:
    off = add i, 16
    p = add d, off
    c = load p+0 as u8
    lo = slt c, 48
    br lo -> L_BAD, L_1
L_1:
    hi = sgt c, 57
    br hi -> L_BAD, L_2
L_2:
    v = mul v, 10
    dig = sub c, 48
    v = add v, dig
    huge = sgt v, 1099511627776
    br huge -> L_BAD, L_3
L_3:
    i = add i, 1
    jmp L_C
L_DONE:
    return v
L_BAD:
    a = call @sa_io_write_all(3, &OCAML_GC_PREFIX, 13)
    b = call @sa_io_write_all(3, &OCAML_GC_BADENV, 62)
    e = call @sa_io_write_all(3, &name, nlen)
    g = call @sa_io_write_all(3, &OCAML_NL, 1)
    call @sys_exit(2)
    return 0

// Anonymous mmap that either works or says why not. The backend's
// six-argument mmap is the bare syscall, so failure is a negative
// errno in the register, never -1 in general; the probe report has
// the table. flags 16418 is MAP_PRIVATE|MAP_ANONYMOUS|MAP_NORESERVE.
@ocaml_gc_mmap(len: i64, prot: i64) -> i64:
L_ENTRY:
    p = call @mmap(0, len, prot, 16418, -1, 0)
    bad = slt p, 0
    br bad -> L_BAD, L_OK
L_BAD:
    e = sub 0, p
    r = call @ocaml_gc_fatal_num(&OCAML_GC_MMAP, 35, e)
    return 0
L_OK:
    return p

@ocaml_gc_init() -> i64:
L_ENTRY:
    st = call @ocaml_gc_mmap(4096, 3)
    x = call @sa_modstate_set_u64(3405737795, st)
    heap_kb = call @ocaml_gc_env(&OCAML_GC_HEAP_KB, 19)
    d1 = slt heap_kb, 0
    br d1 -> L_D1, L_1
L_D1:
    heap_kb = 8192
L_1:
    max_kb = call @ocaml_gc_env(&OCAML_GC_MAX_KB, 18)
    d2 = slt max_kb, 0
    br d2 -> L_D2, L_2
L_D2:
    max_kb = 2097152
L_2:
    small = slt max_kb, heap_kb
    br small -> L_3, L_4
L_3:
    heap_kb = add max_kb, 0
L_4:
    flags = 0
    off = call @ocaml_gc_env(&OCAML_GC_OFF, 15)
    o1 = sgt off, 0
    br o1 -> L_OFF, L_5
L_OFF:
    flags = or flags, 1
L_5:
    poi = call @ocaml_gc_env(&OCAML_GC_POISON, 18)
    o2 = sgt poi, 0
    br o2 -> L_POI, L_6
L_POI:
    flags = or flags, 2
L_6:
    ver = call @ocaml_gc_env(&OCAML_GC_VERBOSE, 19)
    o3 = sgt ver, 0
    br o3 -> L_VER, L_7
L_VER:
    flags = or flags, 4
L_7:
    ev = call @ocaml_gc_env(&OCAML_GC_EVERY, 17)
    o4 = sgt ev, 0
    br o4 -> L_EV, L_7b
L_EV:
    flags = or flags, 8
L_7b:
    store st+128, flags as i64
    cap = mul max_kb, 1024
    cap = add cap, 4095
    cap = and cap, -4096
    store st+120, cap as i64
    base = call @ocaml_gc_mmap(cap, 0)
    store st+0, base as i64
    committed = mul heap_kb, 1024
    committed = add committed, 4095
    committed = and committed, -4096
    z = eq committed, 0
    br z -> L_Z, L_8
L_Z:
    committed = 4096
L_8:
    r = call @mprotect(base, committed, 3)
    bad = slt r, 0
    br bad -> L_BADP, L_9
L_BADP:
    e = sub 0, r
    q = call @ocaml_gc_fatal_num(&OCAML_GC_MPROTECT, 46, e)
L_9:
    store st+8, committed as i64
    bm = sdiv cap, 64
    bm = add bm, 4096
    bitmap = call @ocaml_gc_mmap(bm, 3)
    store st+56, bitmap as i64
    shadow = call @ocaml_gc_mmap(33554432, 3)
    store st+32, shadow as i64
    store st+40, shadow as i64
    shend = add shadow, 33554432
    store st+48, shend as i64
    ms = sdiv cap, 2
    ms = add ms, 4096
    mstack = call @ocaml_gc_mmap(ms, 3)
    store st+64, mstack as i64
    ephe = call @ocaml_gc_mmap(ms, 3)
    store st+192, ephe as i64
    fin = call @ocaml_gc_mmap(16777216, 3)
    store st+208, fin as i64
    pend = call @ocaml_gc_mmap(16777216, 3)
    store st+224, pend as i64
    alarms = call @ocaml_gc_mmap(1048576, 3)
    store st+240, alarms as i64
    sigh = call @ocaml_gc_mmap(4096, 3)
    store st+1112, sigh as i64
    return st

// The state pointer lives in one sa_modstate slot, inserted first so
// the linear scan behind it costs almost nothing. That one slot is
// what lets ocaml_alloc keep its two-argument signature.
@ocaml_gc_state() -> i64:
L_ENTRY:
    st = call @sa_modstate_get_u64(3405737795)
    z = eq st, 0
    br z -> L_INIT, L_OK
L_INIT:
    st = call @ocaml_gc_init()
L_OK:
    return st

// Push a flat root frame of n words, zeroed, and answer its base.
// Generated functions never pop their own frame: the trampoline
// restores the top around call_indirect, which covers returns,
// tail bounces and exceptions with one mechanism instead of three.
@ocaml_gc_shadow_push(n: i64) -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    r = call @ocaml_gc_shadow_push_st(st, n)
    return r

// The push with the state in hand. Generated prologues load the
// state pointer out of the shared buffer in one load, the way
// allocation already did; going through ocaml_gc_state put a
// modstate linear scan and two calls at the entry of every
// generated function, and the sim profile put gc_state plus the
// scan at a tenth of startup. Runtime helpers that hold no buffer
// keep the wrapper above.
@ocaml_gc_shadow_push_st(st: i64, n: i64) -> i64:
L_ENTRY:
    top = load st+40 as i64
    bytes = mul n, 8
    nt = add top, bytes
    shend = load st+48 as i64
    over = sgt nt, shend
    br over -> L_OVER, L_OK
L_OVER:
    r = call @ocaml_gc_fatal(&OCAML_GC_SHADOW, 113)
    return 0
L_OK:
    store st+40, nt as i64
    // memset even for small frames, unlike ocaml_alloc's zeroing:
    // a shadow frame mirrors every register a function touches, so
    // it is usually far wider than a heap block, and a word loop in
    // SA -- every variable round-tripping a stack slot -- measured
    // slower than the call it was meant to save.
    m = call @memset(&top, 0, bytes)
    return top

@ocaml_gc_shadow_top() -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    top = load st+40 as i64
    return top

@ocaml_gc_shadow_restore(top: i64) -> void:
L_ENTRY:
    st = call @ocaml_gc_state()
    store st+40, top as i64
    return

// Object-start bitmap, one bit per word of the reservation.
@ocaml_gc_bit(st: i64, p: i64) -> i64:
L_ENTRY:
    base = load st+0 as i64
    off = sub p, base
    word = lshr off, 3
    byte = lshr word, 3
    bm = load st+56 as i64
    q = add bm, byte
    v = load q+0 as u8
    sh = and word, 7
    t = lshr v, sh
    r = and t, 1
    return r

@ocaml_gc_bit_set(st: i64, p: i64, on: i64) -> void:
L_ENTRY:
    base = load st+0 as i64
    off = sub p, base
    word = lshr off, 3
    byte = lshr word, 3
    bm = load st+56 as i64
    q = add bm, byte
    v = load q+0 as u8
    sh = and word, 7
    one = shl 1, sh
    br on -> L_ON, L_OFF
L_ON:
    v = or v, one
    jmp L_ST
L_OFF:
    m = not one
    v = and v, m
L_ST:
    store q+0, v as u8
    return

// Is this word a pointer to a real object? Immediates and the
// recursive-module null sentinel answer no at once. An even word
// has to land inside the committed heap, sit 8 mod 16 from the base
// (headers are 16-aligned, values point one word in), and carry an
// object-start bit. The bit is the part that cannot be skipped: a
// float bit pattern that points into the middle of a block would
// otherwise have a field read as a header.
@ocaml_gc_is_obj(st: i64, v: i64) -> i64:
L_ENTRY:
    odd = and v, 1
    br odd -> L_NO, L_1
L_1:
    z = eq v, 0
    br z -> L_NO, L_2
L_2:
    base = load st+0 as i64
    off = sub v, base
    lo = slt off, 8
    br lo -> L_NO, L_3
L_3:
    committed = load st+8 as i64
    hi = sge off, committed
    br hi -> L_NO, L_4
L_4:
    a = and off, 15
    al = eq a, 8
    br al -> L_5, L_NO
L_5:
    hdr = sub v, 8
    r = call @ocaml_gc_bit(st, hdr)
    return r
L_NO:
    return 0

// Mark on push, so the stack holds each live object at most once
// and its size is bounded by the object count. The object test and
// the bitmap read are ocaml_gc_is_obj and ocaml_gc_bit written out
// here, because the marker asks once per field of every live block
// and two calls per field were a real slice of every pause; the
// standalone copies stay for the registry and key checks, which
// ask rarely.
@ocaml_gc_mark_value(st: i64, v: i64) -> void:
L_ENTRY:
    odd = and v, 1
    br odd -> L_NO, L_V1
L_V1:
    z = eq v, 0
    br z -> L_NO, L_V2
L_V2:
    base = load st+0 as i64
    voff = sub v, base
    lo = slt voff, 8
    br lo -> L_NO, L_V3
L_V3:
    committed = load st+8 as i64
    hi = sge voff, committed
    br hi -> L_NO, L_V4
L_V4:
    a = and voff, 15
    al = eq a, 8
    br al -> L_V5, L_NO
L_V5:
    hoff = sub voff, 8
    bword = lshr hoff, 3
    bbyte = lshr bword, 3
    bm = load st+56 as i64
    bq = add bm, bbyte
    bv = load bq+0 as u8
    bsh = and bword, 7
    bone = shl 1, bsh
    ok = and bv, bone
    br ok -> L_GO, L_NO
L_NO:
    return
L_GO:
    hdr = load v-8 as i64
    marked = and hdr, 256
    br marked -> L_NO2, L_1
L_NO2:
    return
L_1:
    h2 = or hdr, 256
    store v-8, h2 as i64
    top = load st+72 as i64
    ms = load st+64 as i64
    off = mul top, 8
    p = add ms, off
    store p+0, v as i64
    top = add top, 1
    store st+72, top as i64
    return

// Roots, most of which are not pointers: a shadow stack is mostly
// zeroed slots and immediates, and the globals are not much
// better. The zero-and-odd test written out here is what keeps a
// call per root word out of every pause; mark_value still makes
// the real decision for the words that pass it.
@ocaml_gc_mark_range(st: i64, p: i64, n: i64) -> void:
L_ENTRY:
    nb = mul n, 8
    fend = add p, nb
    q = add p, 0
L_C:
    more = slt q, fend
    br more -> L_B, L_E
L_B:
    v = load q+0 as i64
    q = add q, 8
    odd = and v, 1
    br odd -> L_C, L_1
L_1:
    z = eq v, 0
    br z -> L_C, L_2
L_2:
    call @ocaml_gc_mark_value(st, v)
    jmp L_C
L_E:
    return

// The bounce buffer by its real layout. It is marked by hand and
// never scanned as the tag-0 block it pretends to be: word 1 the
// pending closure, word 4 the exception when one is pending, words
// 6..22 the builtin identifiers and shared empty array, the
// argument area unconditionally up to the count (apply clears the
// bounce flag before it uses the arguments, so scanning by flag
// would miss roots at the most dangerous moment), and every global
// slot from 2073 to the end of the block, hidden values included.
// Word 2071 is the preemption budget and 2072 the GC state
// pointer, neither of them a heap block the marker
// never touches.
@ocaml_gc_mark_bounce(st: i64) -> void:
L_ENTRY:
    b = load st+24 as i64
    z = eq b, 0
    br z -> L_NO, L_GO
L_NO:
    return
L_GO:
    hdr = load b-8 as i64
    h2 = or hdr, 256
    store b-8, h2 as i64
    clos = load b+8 as i64
    call @ocaml_gc_mark_value(st, clos)
    pend = load b+24 as i64
    br pend -> L_EXN, L_1
L_EXN:
    e = load b+32 as i64
    call @ocaml_gc_mark_value(st, e)
L_1:
    p = add b, 48
    call @ocaml_gc_mark_range(st, p, 17)
    n = load b+16 as i64
    lo = slt n, 0
    br lo -> L_CL0, L_2
L_CL0:
    n = 0
L_2:
    hi = sgt n, 1024
    br hi -> L_CL1, L_3
L_CL1:
    n = 1024
L_3:
    args = add b, 8376
    call @ocaml_gc_mark_range(st, args, n)
    words = lshr hdr, 10
    gn = sub words, 2073
    g = add b, 16584
    call @ocaml_gc_mark_range(st, g, gn)
    return

// Scan one marked object by tag. Ordinary tags follow every field.
// A suspension (246) and a forward (250) follow field 0, and the
// forward block itself stays, because aliases hold it. A closure
// (247) never follows field 0: that word is a code pointer, and
// field 1 is an odd closinfo the validator would skip anyway. An
// exception identifier (248) follows its name. Strings, floats,
// float arrays and custom blocks (252..255) are leaves; the custom
// kind word is a bare 32/64/65, not a pointer. An ephemeron (251)
// is noted for the fixpoint and never followed here, because its
// keys must not keep anything alive. Tag 249 is never emitted, so
// meeting one means corruption and says so.
@ocaml_gc_scan(st: i64, v: i64) -> void:
L_ENTRY:
    hdr = load v-8 as i64
    tag = and hdr, 255
    words = lshr hdr, 10
    leaf = sge tag, 252
    br leaf -> L_DONE, L_1
L_1:
    a = eq tag, 249
    br a -> L_BAD, L_2
L_2:
    b = eq tag, 251
    br b -> L_EPHE, L_3
L_EPHE:
    small = slt words, 2
    br small -> L_DONE, L_EPHE1
L_EPHE1:
    n2 = load st+200 as i64
    arr = load st+192 as i64
    off2 = mul n2, 8
    q2 = add arr, off2
    store q2+0, v as i64
    n2 = add n2, 1
    store st+200, n2 as i64
    return
L_BAD:
    r = call @ocaml_gc_fatal(&OCAML_GC_TAG, 128)
    return
L_3:
    c = eq tag, 247
    br c -> L_CLOS, L_4
L_CLOS:
    p = add v, 16
    n = sub words, 2
    pos = sgt n, 0
    br pos -> L_CR, L_DONE
L_CR:
    call @ocaml_gc_mark_range(st, p, n)
    return
L_4:
    d = eq tag, 246
    br d -> L_ONE, L_5
L_5:
    e = eq tag, 250
    br e -> L_ONE, L_6
L_6:
    g = eq tag, 248
    br g -> L_ONE, L_ALL
L_ONE:
    z = eq words, 0
    br z -> L_DONE, L_ONER
L_ONER:
    call @ocaml_gc_mark_range(st, v, 1)
    return
L_ALL:
    call @ocaml_gc_mark_range(st, v, words)
L_DONE:
    return

// Free lists: exact buckets up to 128 words (state+256, one slot
// per even size, running to state+776), one first-fit list past
// that, and one carve block at state+776 that ocaml_gc_try cuts
// small allocations from directly. The sweep coalesces adjacent
// dead space before anything lands here, which is what keeps a
// non-moving heap usable without a compactor.
@ocaml_gc_push_free(st: i64, p: i64, total: i64) -> void:
L_ENTRY:
    store p+0, total as i64
    small = sle total, 128
    br small -> L_B, L_L
L_B:
    idx = lshr total, 1
    off = mul idx, 8
    slot = add st, 256
    slot = add slot, off
    head = load slot+0 as i64
    store p+8, head as i64
    store slot+0, p as i64
    return
L_L:
    head = load st+136 as i64
    store p+8, head as i64
    store st+136, p as i64
    return

// ---------- ephemerons, finalisers, alarms ----------
//
// An ephemeron is the stock block, because the vendored weak.ml and
// ephemeron.ml count its fields: tag 251, field 0 a link word we
// leave at zero, field 1 the data, fields 2.. the keys, and zero
// for an empty slot where stock keeps a shared caml_ephe_none block
// (Obj can see that difference; the Weak and Ephemeron surfaces
// cannot, and RESULT records it). A weak array is the same block
// with the data slot always empty, exactly as in weak.h.
//
// The marker never follows an ephemeron when it first meets one. It
// notes the block and moves on, and once the ordinary graph is
// marked, a fixpoint pass marks the data of every ephemeron whose
// keys are all alive, then drains and repeats, because one
// ephemeron's data can be another one's key. That is the whole
// semantics in one place: keys do not keep anything alive, data
// does not keep keys alive, and data lives precisely as long as
// every key does. Cleaning runs after finalisers have had their
// chance to resurrect a value, which is why a resurrected key is
// still in its weak array afterwards, as stock has it.
//
// Finalisers live in a registry outside the heap (state+208, 32
// bytes an entry: value, closure, kind, padding). The collector
// marks the closures but never the values. A Gc.finalise entry
// whose value came up unmarked keeps the value alive for this
// cycle and queues the call, so resurrection is real; a
// finalise_last entry only queues once the value is still unmarked
// after that, which is what makes it last. Queued calls run at a
// safe point, not inside the sweep: an explicit Gc call runs them
// before it returns, and an automatic collection leaves them for
// the next allocation that is not holding bounce arguments or a
// pending exception, because running user code on top of the
// trampoline's argument area would corrupt the call in flight. An
// exception from a finaliser stops the queue where it is; the rest
// stay queued for finalise_release or the next cycle.

// The marker's inner loop, with the scan and the per-field mark
// written out in it. The shape this replaced called ocaml_gc_scan
// per object, which called ocaml_gc_mark_range, which called
// ocaml_gc_mark_value per field: three calls around every live
// block, on a backend where every variable round-trips a stack
// slot and a call is never free. The catalog profile put 24% of
// the whole parse in mark_value's own body and another slice in
// scan and collect around it. The tag rules are ocaml_gc_scan's,
// unchanged -- it stays for the readers, this loop is the only
// caller it ever had -- and the mark stack top lives in a register
// for the duration, because nothing else runs while the marker
// drains. Base, committed size, bitmap and mark stack are read
// once; a collection does not grow the heap underneath itself.
@ocaml_gc_drain(st: i64) -> void:
L_ENTRY:
    top = load st+72 as i64
    ms = load st+64 as i64
    base = load st+0 as i64
    committed = load st+8 as i64
    bm = load st+56 as i64
L_POP:
    more = sgt top, 0
    br more -> L_ONE, L_DONE
L_ONE:
    top = sub top, 1
    off = mul top, 8
    mp = add ms, off
    v = load mp+0 as i64
    hdr = load v-8 as i64
    tag = and hdr, 255
    words = lshr hdr, 10
    leaf = sge tag, 252
    br leaf -> L_POP, L_1
L_1:
    a = eq tag, 249
    br a -> L_BAD, L_2
L_BAD:
    r = call @ocaml_gc_fatal(&OCAML_GC_TAG, 128)
    return
L_2:
    b = eq tag, 251
    br b -> L_EPHE, L_3
L_EPHE:
    small = slt words, 2
    br small -> L_POP, L_EPHE1
L_EPHE1:
    n2 = load st+200 as i64
    arr = load st+192 as i64
    off2 = mul n2, 8
    q2 = add arr, off2
    store q2+0, v as i64
    n2 = add n2, 1
    store st+200, n2 as i64
    jmp L_POP
L_3:
    c = eq tag, 247
    br c -> L_CLOS, L_4
L_CLOS:
    fp = add v, 16
    n = sub words, 2
    jmp L_FIELDS
L_4:
    d = eq tag, 246
    br d -> L_ONEF, L_5
L_5:
    e = eq tag, 250
    br e -> L_ONEF, L_6
L_6:
    g = eq tag, 248
    br g -> L_ONEF, L_ALL
L_ONEF:
    fp = add v, 0
    n = 1
    z = eq words, 0
    br z -> L_POP, L_FIELDS
L_ALL:
    fp = add v, 0
    n = add words, 0
L_FIELDS:
    nb = mul n, 8
    fend = add fp, nb
L_FC:
    fmore = slt fp, fend
    br fmore -> L_F1, L_POP
L_F1:
    w = load fp+0 as i64
    fp = add fp, 8
    odd = and w, 1
    br odd -> L_FC, L_V1
L_V1:
    z2 = eq w, 0
    br z2 -> L_FC, L_V2
L_V2:
    voff = sub w, base
    lo = slt voff, 8
    br lo -> L_FC, L_V3
L_V3:
    hi = sge voff, committed
    br hi -> L_FC, L_V4
L_V4:
    al8 = and voff, 15
    al = eq al8, 8
    br al -> L_V5, L_FC
L_V5:
    hoff = sub voff, 8
    bword = lshr hoff, 3
    bbyte = lshr bword, 3
    bq = add bm, bbyte
    bv = load bq+0 as u8
    bsh = and bword, 7
    bone = shl 1, bsh
    ok = and bv, bone
    br ok -> L_GO, L_FC
L_GO:
    whdr = load w-8 as i64
    marked = and whdr, 256
    br marked -> L_FC, L_MARK
L_MARK:
    h2 = or whdr, 256
    store w-8, h2 as i64
    moff = mul top, 8
    mq = add ms, moff
    store mq+0, w as i64
    top = add top, 1
    jmp L_FC
L_DONE:
    store st+72, top as i64
    return

// 0 empty, 1 alive, 2 a heap object nobody marked. An immediate is
// alive (an int key never dies, probed), and so is an even word
// that is not one of our objects, because the collector has no
// business erasing what it did not allocate.
@ocaml_gc_key_state(st: i64, k: i64) -> i64:
L_ENTRY:
    z = eq k, 0
    br z -> L_EMPTY, L_1
L_EMPTY:
    return 0
L_1:
    ok = call @ocaml_gc_is_obj(st, k)
    br ok -> L_OBJ, L_ALIVE
L_ALIVE:
    return 1
L_OBJ:
    hdr = load k-8 as i64
    marked = and hdr, 256
    br marked -> L_ALIVE2, L_DEAD
L_ALIVE2:
    return 1
L_DEAD:
    return 2

@ocaml_gc_ephe_fixpoint(st: i64) -> void:
L_ENTRY:
    changed = 0
    i = 0
L_C:
    n = load st+200 as i64
    more = slt i, n
    br more -> L_ONE, L_PASS
L_ONE:
    arr = load st+192 as i64
    off = mul i, 8
    p = add arr, off
    e = load p+0 as i64
    data = load e+8 as i64
    ds = call @ocaml_gc_key_state(st, data)
    want = eq ds, 2
    br want -> L_KEYS, L_NEXT
L_KEYS:
    hdr = load e-8 as i64
    words = lshr hdr, 10
    j = 2
    alive = 1
L_KC:
    more2 = slt j, words
    br more2 -> L_K1, L_KD
L_K1:
    off2 = mul j, 8
    q = add e, off2
    k = load q+0 as i64
    ks = call @ocaml_gc_key_state(st, k)
    dead = eq ks, 2
    br dead -> L_DEAD, L_KN
L_DEAD:
    alive = 0
L_KN:
    j = add j, 1
    jmp L_KC
L_KD:
    br alive -> L_MARK, L_NEXT
L_MARK:
    call @ocaml_gc_mark_value(st, data)
    changed = 1
L_NEXT:
    i = add i, 1
    jmp L_C
L_PASS:
    call @ocaml_gc_drain(st)
    br changed -> L_ENTRY, L_DONE
L_DONE:
    return

@ocaml_gc_ephe_clean(st: i64) -> void:
L_ENTRY:
    i = 0
L_C:
    n = load st+200 as i64
    more = slt i, n
    br more -> L_ONE, L_DONE
L_ONE:
    arr = load st+192 as i64
    off = mul i, 8
    p = add arr, off
    e = load p+0 as i64
    hdr = load e-8 as i64
    words = lshr hdr, 10
    j = 2
    release = 0
L_KC:
    more2 = slt j, words
    br more2 -> L_K1, L_KD
L_K1:
    off2 = mul j, 8
    q = add e, off2
    k = load q+0 as i64
    ks = call @ocaml_gc_key_state(st, k)
    dead = eq ks, 2
    br dead -> L_DEAD, L_KN
L_DEAD:
    store q+0, 0 as i64
    release = 1
L_KN:
    j = add j, 1
    jmp L_KC
L_KD:
    br release -> L_REL, L_NEXT
L_REL:
    store e+8, 0 as i64
L_NEXT:
    i = add i, 1
    jmp L_C
L_DONE:
    return

// Queue one call: closure, argument, kind (0 finalise, 1 last,
// 2 alarm; last and alarm take unit). The queue is a fixed
// reservation, and filling it is a loud fatal, not a dropped
// finaliser.
@ocaml_gc_queue(st: i64, clos: i64, arg: i64, kind: i64) -> void:
L_ENTRY:
    n = load st+232 as i64
    full = sge n, 524280
    br full -> L_FULL, L_OK
L_FULL:
    r = call @ocaml_gc_fatal(&OCAML_GC_FINQ, 102)
    return
L_OK:
    base = load st+224 as i64
    off = mul n, 32
    p = add base, 32
    p = add p, off
    store p+0, clos as i64
    store p+8, arg as i64
    store p+16, kind as i64
    n = add n, 1
    store st+232, n as i64
    return

// The roots the registry owns: every active finaliser closure,
// every alarm closure, and the queued calls that have not run yet
// (their values were kept alive on purpose). Registered values
// themselves are exactly what must not be marked.
@ocaml_gc_mark_registry(st: i64) -> void:
L_ENTRY:
    i = 0
L_C:
    n = load st+216 as i64
    more = slt i, n
    br more -> L_ONE, L_ALARMS
L_ONE:
    base = load st+208 as i64
    off = mul i, 32
    p = add base, off
    kind = load p+16 as i64
    act = sge kind, 0
    br act -> L_M, L_N
L_M:
    clos = load p+8 as i64
    call @ocaml_gc_mark_value(st, clos)
L_N:
    i = add i, 1
    jmp L_C
L_ALARMS:
    i = 0
L_AC:
    n = load st+248 as i64
    more = slt i, n
    br more -> L_A1, L_PEND
L_A1:
    base = load st+240 as i64
    off = mul i, 16
    p = add base, 16
    p = add p, off
    id = load p+8 as i64
    act = sgt id, 0
    br act -> L_AM, L_AN
L_AM:
    clos = load p+0 as i64
    call @ocaml_gc_mark_value(st, clos)
L_AN:
    i = add i, 1
    jmp L_AC
L_PEND:
    base = load st+224 as i64
    i = load base+8 as i64
L_PC:
    n = load st+232 as i64
    more = slt i, n
    br more -> L_P1, L_SIG
L_P1:
    base = load st+224 as i64
    off = mul i, 32
    p = add base, 32
    p = add p, off
    clos = load p+0 as i64
    call @ocaml_gc_mark_value(st, clos)
    arg = load p+8 as i64
    call @ocaml_gc_mark_value(st, arg)
    i = add i, 1
    jmp L_PC
L_SIG:
    i = 0
L_SC:
    more = slt i, 64
    br more -> L_S1, L_DONE
L_S1:
    base = load st+1112 as i64
    off = mul i, 16
    p = add base, off
    clos = load p+0 as i64
    z = eq clos, 0
    br z -> L_SN, L_SM
L_SM:
    call @ocaml_gc_mark_value(st, clos)
L_SN:
    i = add i, 1
    jmp L_SC
L_DONE:
    return

// One pass over the registry, newest first, for entries of one
// kind whose value nobody marked. Kind 0 marks the value before
// queueing (resurrection); kind 1 runs after that pass and a fresh
// fixpoint, so it only fires when the value is really going.
@ocaml_gc_fin_scan(st: i64, want: i64) -> void:
L_ENTRY:
    i = load st+216 as i64
L_C:
    more = sgt i, 0
    br more -> L_ONE, L_DONE
L_ONE:
    i = sub i, 1
    base = load st+208 as i64
    off = mul i, 32
    p = add base, off
    kind = load p+16 as i64
    mine = eq kind, want
    br mine -> L_CHK, L_C
L_CHK:
    v = load p+0 as i64
    ok = call @ocaml_gc_is_obj(st, v)
    br ok -> L_OBJ, L_C
L_OBJ:
    hdr = load v-8 as i64
    marked = and hdr, 256
    br marked -> L_C, L_FIRE
L_FIRE:
    store p+16, -1 as i64
    clos = load p+8 as i64
    z = eq want, 0
    br z -> L_KEEP, L_LAST
L_KEEP:
    // Queue only. Marking here would make the value look live to
    // its other finalisers, and three finalisers on one value
    // would run one per cycle; the caller marks the queued values
    // once the scan is done.
    call @ocaml_gc_queue(st, clos, v, 0)
    jmp L_C
L_LAST:
    call @ocaml_gc_queue(st, clos, 1, 1)
    jmp L_C
L_DONE:
    return

@ocaml_gc_queue_alarms(st: i64) -> void:
L_ENTRY:
    i = 0
L_C:
    n = load st+248 as i64
    more = slt i, n
    br more -> L_ONE, L_DONE
L_ONE:
    base = load st+240 as i64
    off = mul i, 16
    p = add base, 16
    p = add p, off
    id = load p+8 as i64
    act = sgt id, 0
    br act -> L_Q, L_N
L_Q:
    clos = load p+0 as i64
    call @ocaml_gc_queue(st, clos, 1, 2)
L_N:
    i = add i, 1
    jmp L_C
L_DONE:
    return

// Run the queued calls, if this is a place user code can run. The
// bounce buffer says: a pending bounce or argument count means the
// trampoline is holding a call in its argument area, and a pending
// exception means nobody has dealt with the last failure yet. The
// running flag keeps a finaliser that allocates (and collects)
// from re-entering the queue underneath itself; the outer loop
// picks up whatever the inner collection added.
@ocaml_gc_run_pending() -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    base = load st+224 as i64
    z = eq base, 0
    br z -> L_NO, L_1
L_1:
    running = load base+0 as i64
    br running -> L_NO, L_2
L_2:
    idx = load base+8 as i64
    n = load st+232 as i64
    any = slt idx, n
    br any -> L_3, L_NO
L_3:
    b = load st+24 as i64
    z2 = eq b, 0
    br z2 -> L_NO, L_4
L_4:
    flag = load b+0 as i64
    br flag -> L_NO, L_5
L_5:
    cnt = load b+16 as i64
    br cnt -> L_NO, L_6
L_6:
    pend = load b+24 as i64
    br pend -> L_NO, L_GO
L_NO:
    return 1
L_GO:
    store base+0, 1 as i64
    fr = call @ocaml_gc_shadow_push(2)
    buf = stack_alloc 8
L_C:
    idx = load base+8 as i64
    n = load st+232 as i64
    more = slt idx, n
    br more -> L_ONE, L_DONE
L_ONE:
    off = mul idx, 32
    p = add base, 32
    p = add p, off
    clos = load p+0 as i64
    arg = load p+8 as i64
    idx = add idx, 1
    store base+8, idx as i64
    store fr+0, clos as i64
    store fr+8, arg as i64
    store buf+0, arg as i64
    r = call @ocaml_apply(clos, buf, 1, b)
    pend2 = load b+24 as i64
    br pend2 -> L_DONE, L_C
L_DONE:
    idx = load base+8 as i64
    n = load st+232 as i64
    all = sge idx, n
    br all -> L_CLEAR, L_OUT
L_CLEAR:
    store st+232, 0 as i64
    store base+8, 0 as i64
L_OUT:
    store base+0, 0 as i64
    !buf
    call @ocaml_gc_shadow_restore(fr)
    return 1

// Register a finaliser. Answers 0 for a value stock refuses (an
// immediate or an atom, probed), 1 when the entry is in. The
// registry compacts its dead entries when it fills, and only a
// registry full of live entries is a fatal.
@ocaml_gc_finalise_register(kind: i64, clos: i64, v: i64) -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    ok = call @ocaml_gc_is_obj(st, v)
    br ok -> L_1, L_NO
L_1:
    hdr = load v-8 as i64
    words = lshr hdr, 10
    z = eq words, 0
    br z -> L_NO, L_GO
L_NO:
    return 0
L_GO:
    n = load st+216 as i64
    full = sge n, 524280
    br full -> L_COMPACT, L_PUT
L_COMPACT:
    base = load st+208 as i64
    i = 0
    w = 0
L_CC:
    more = slt i, n
    br more -> L_C1, L_CD
L_C1:
    off = mul i, 32
    p = add base, off
    k = load p+16 as i64
    act = sge k, 0
    br act -> L_KEEP, L_CN
L_KEEP:
    off2 = mul w, 32
    q = add base, off2
    a = load p+0 as i64
    store q+0, a as i64
    a = load p+8 as i64
    store q+8, a as i64
    store q+16, k as i64
    w = add w, 1
L_CN:
    i = add i, 1
    jmp L_CC
L_CD:
    store st+216, w as i64
    n = add w, 0
    full2 = sge n, 524280
    br full2 -> L_FULL, L_PUT
L_FULL:
    r = call @ocaml_gc_fatal(&OCAML_GC_FINQ, 102)
    return 0
L_PUT:
    base = load st+208 as i64
    off = mul n, 32
    p = add base, off
    store p+0, v as i64
    store p+8, clos as i64
    store p+16, kind as i64
    n = add n, 1
    store st+216, n as i64
    return 1

@ocaml_gc_alarm_create(clos: i64) -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    base = load st+240 as i64
    id = load base+0 as i64
    id = add id, 1
    store base+0, id as i64
    n = load st+248 as i64
    full = sge n, 65530
    br full -> L_FULL, L_PUT
L_FULL:
    r = call @ocaml_gc_fatal(&OCAML_GC_FINQ, 102)
    return 0
L_PUT:
    off = mul n, 16
    p = add base, 16
    p = add p, off
    store p+0, clos as i64
    store p+8, id as i64
    n = add n, 1
    store st+248, n as i64
    return id

@ocaml_gc_alarm_delete(id: i64) -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    i = 0
L_C:
    n = load st+248 as i64
    more = slt i, n
    br more -> L_ONE, L_DONE
L_ONE:
    base = load st+240 as i64
    off = mul i, 16
    p = add base, 16
    p = add p, off
    got = load p+8 as i64
    mine = eq got, id
    br mine -> L_DEL, L_N
L_DEL:
    store p+8, 0 as i64
    store p+0, 1 as i64
L_N:
    i = add i, 1
    jmp L_C
L_DONE:
    return 1

// The ephemeron block operations under Obj.Ephemeron and Weak.
// Bounds were already checked by the vendored OCaml layer, which
// owns the stock messages; these only move words and build options.
@ocaml_ephe_create(n: i64) -> i64:
L_ENTRY:
    total = add n, 2
    e = call @ocaml_alloc(total, 251)
    return e

@ocaml_ephe_some(v: i64) -> i64:
L_ENTRY:
    z = eq v, 0
    br z -> L_NONE, L_SOME
L_NONE:
    return 1
L_SOME:
    b = call @ocaml_alloc(1, 0)
    store b+0, v as i64
    return b

// A shallow copy for get_copy: a custom block is not copied (stock
// says so in the .mli, and the probe agreed), an immediate is
// itself, and everything else is a fresh block with the same header
// shape and words. The copy allocates once, so the caller's frame
// holding the original is enough.
@ocaml_ephe_copy(v: i64) -> i64:
L_ENTRY:
    odd = and v, 1
    br odd -> L_SAME, L_1
L_1:
    z = eq v, 0
    br z -> L_SAME, L_2
L_2:
    hdr = load v-8 as i64
    tag = and hdr, 255
    cust = eq tag, 255
    br cust -> L_SAME, L_3
L_3:
    words = lshr hdr, 10
    z2 = eq words, 0
    br z2 -> L_SAME, L_GO
L_GO:
    b = call @ocaml_alloc(words, tag)
    call @ocaml_copy_words(b, v, words)
    return b
L_SAME:
    return v

@ocaml_ephe_get(e: i64, i: i64, copy: i64) -> i64:
L_ENTRY:
    fr = call @ocaml_gc_shadow_push(1)
    off = mul i, 8
    p = add e, off
    v = load p+0 as i64
    store fr+0, v as i64
    z = eq v, 0
    br z -> L_NONE, L_1
L_NONE:
    call @ocaml_gc_shadow_restore(fr)
    return 1
L_1:
    br copy -> L_COPY, L_SOME
L_COPY:
    v = call @ocaml_ephe_copy(v)
    store fr+0, v as i64
L_SOME:
    r = call @ocaml_ephe_some(v)
    call @ocaml_gc_shadow_restore(fr)
    return r

@ocaml_ephe_blit(e1: i64, o1: i64, e2: i64, o2: i64, n: i64) -> i64:
L_ENTRY:
    // Through memmove, so an overlapping blit inside one array
    // behaves the way the vendored layer promises.
    a = mul o1, 8
    src = add e1, a
    b = mul o2, 8
    dst = add e2, b
    nb = mul n, 8
    r = call @memmove(&dst, &src, nb)
    return 1

// Shrink a block in place. The sweep walks by header, so the
// remainder has to become a real free block (its size in the first
// word, no object bit) or the walk would read an old field as a
// size. Growing is not a thing truncate can do, and stock leaves
// it undefined; here it simply does nothing past the old size.
@ocaml_obj_truncate(x: i64, n: i64) -> i64:
L_ENTRY:
    hdr = load x-8 as i64
    tag = and hdr, 255
    words = lshr hdr, 10
    neg = slt n, 0
    br neg -> L_NO, L_1
L_1:
    bigger = sge n, words
    br bigger -> L_NO, L_GO
L_NO:
    return 1
L_GO:
    total = add words, 2
    total = and total, -2
    ntotal = add n, 2
    ntotal = and ntotal, -2
    sz = shl n, 10
    h = or sz, tag
    store x-8, h as i64
    rem = sub total, ntotal
    z = eq rem, 0
    br z -> L_DONE, L_FREE
L_FREE:
    off = mul ntotal, 8
    p = sub x, 8
    p = add p, off
    store p+0, rem as i64
    store p+8, 0 as i64
L_DONE:
    return 1


// ---------- threads: one runtime lock, a FIFO queue ----------
//
// 4.14.1 runs one thread of OCaml at a time, so this does too. The
// heap, the collector and every OCaml queue stay single-threaded
// code; what changes is who holds the lock, and that question is
// answered here and nowhere else. Mutex, Condition, Event and the
// channel locks are ordinary OCaml data structures in the runtime
// unit, because the lock makes their operations atomic for free.
// This core only knows how to stop a thread, start one, and hand
// the lock to whoever has waited longest.
//
// The fixed entry points, which other lines write against:
//
//   ocaml_thr_current() -> i64
//     The calling thread's descriptor (layout below). The
//     descriptor travels in bear's one TLS word, so this answers
//     correctly even for a thread that does not hold the lock.
//   ocaml_thr_release() -> i64
//     Before a blocking system call. Answers a token: the
//     descriptor, or 0 when this process has one live thread and
//     there was nobody to hand the lock to, in which case nothing
//     was saved and nothing needs restoring.
//   ocaml_thr_acquire(token: i64) -> void
//     After the call, with release's token. Capture errno before
//     this, not after: the queue may run other threads first.
//     A 0 token does nothing.
//   ocaml_thr_tick() -> void
//     The preemption budget ran out. Switches only when a quantum
//     has passed and somebody is actually queued; otherwise it
//     refills the budget in the shared buffer and returns.
//   ocaml_thr_park() -> void
//     Stop the calling thread until ocaml_thr_wake names it. The
//     OCaml side enqueues itself on a mutex or condition first,
//     with no switching point in between, so a waker cannot slip
//     into the gap -- it would need the lock, and the parker still
//     has it.
//   ocaml_thr_wake(id: i64) -> void
//     Move a parked thread, named by its Thread.id, to the tail
//     of the lock queue, and grant the lock if it happens to be
//     free. Naming a thread that is not parked does nothing.
//
// A descriptor is its own mmap, never an OCaml block, because the
// collector scans what it points at and must not wait for it to be
// collected itself: id at +0, the OS handle at +8, the state at
// +16 (0 running, 1 runnable, 2 parked, 3 blocked, 4 done), the
// shadow stack base/top/end at +24/+32/+40, the startup thunk at
// +48 (a root until the thread finishes, since collections may
// run many times before the thread does), the lock queue link at
// +56, the all-threads link at +64, and from +1024 a copy of the
// shared buffer's transient area at the buffer's own offsets.
//
// That transient copy is the whole switching trick. The buffer
// itself stays single, because globals live in its back half and a
// clone would hide later initialization from threads born early;
// what belongs to a thread is words 0..4 (the bounce, the closure,
// the count, the exception channel) and the argument headroom and
// area plus the tick budget, bytes 184 up to where globals start.
// About 16.4KiB each way per switch, which is the fixed tax this
// version pays openly. The frontend does not change at all, and a
// global load is still one instruction.
//
// Scheduler state sits in GC state past the free-list buckets:
// owner +1024, queue head/tail +1032/+1040, all threads +1048,
// next id +1056, live count +1064, last switch +1072, the main
// descriptor +1080, the custom-token counter +1088, and bear's
// futex mutex and condition at +1536 and +1568. One global
// condition with a broadcast, rather than a semaphore each: the
// FIFO queue decides who the owner is, waiters just re-check
// whether it is them, and there is no wakeup to lose. A bare OS
// mutex as the lock itself was the tempting shortcut and it is
// wrong here, because yield could hand the lock straight back to
// the thread that yielded and starve everyone else.

@const VT_OCAML_THR_ENTRY = vtable { call = @ocaml_thr_entry }
@const OCAML_THR_KILLED = utf8:" killed on uncaught exception "
@const OCAML_THR_HANDLER = utf8:" uncaught exception handler raised "
@const OCAML_THR_WORD = utf8:"Thread "

@ocaml_thr_os_lock(st: i64) -> void:
L_ENTRY:
    m = add st, 1536
    r = call @sa_thr_mutex_lock(&m)
    return

@ocaml_thr_os_unlock(st: i64) -> void:
L_ENTRY:
    m = add st, 1536
    r = call @sa_thr_mutex_unlock(&m)
    return

// The main thread's descriptor, built when the shared buffer is.
// Its shadow stack is the one the collector already made; only the
// top ever moves, and every save writes the current top back.
@ocaml_thr_ensure() -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    d = load st+1080 as i64
    z = eq d, 0
    br z -> L_MK, L_OK
L_MK:
    d = call @ocaml_gc_mmap(32768, 3)
    b = load st+32 as i64
    t = load st+40 as i64
    e = load st+48 as i64
    store d+24, b as i64
    store d+32, t as i64
    store d+40, e as i64
    store st+1080, d as i64
    store st+1024, d as i64
    store st+1048, d as i64
    store st+1056, 1 as i64
    store st+1064, 1 as i64
    now = call @sa_time_instant_ns()
    store st+1072, now as i64
    r = call @sa_thr_tls_set(d)
L_OK:
    return d

@ocaml_thr_current() -> i64:
L_ENTRY:
    d = call @sa_thr_tls_get()
    z = eq d, 0
    br z -> L_MAIN, L_OK
L_MAIN:
    d = call @ocaml_thr_ensure()
L_OK:
    return d

@ocaml_thr_current_id() -> i64:
L_ENTRY:
    d = call @ocaml_thr_current()
    i = load d+0 as i64
    return i

@ocaml_thr_live() -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    n = load st+1064 as i64
    return n

// The transient area out to the descriptor, before the lock goes.
// Words 5..22 stay where they are: the identifier counter, the
// builtin identifiers and the shared empty array belong to the
// process, and the lock is what makes the counter atomic.
@ocaml_thr_save(me: i64) -> void:
L_ENTRY:
    st = call @ocaml_gc_state()
    top = load st+40 as i64
    store me+32, top as i64
    b = load st+24 as i64
    z = eq b, 0
    br z -> L_NO, L_GO
L_GO:
    dst = add me, 1024
    r = call @memmove(&dst, &b, 40)
    src = add b, 184
    dst2 = add me, 1208
    r2 = call @memmove(&dst2, &src, 16392)
L_NO:
    return

// And back, once the lock is ours and before any OCaml runs. The
// shadow stack words in GC state become this thread's, which is
// the entire per-thread root story: mirroring, frame discipline
// and the trampoline only ever ask about the current top.
@ocaml_thr_restore(me: i64) -> void:
L_ENTRY:
    st = call @ocaml_gc_state()
    b0 = load me+24 as i64
    t = load me+32 as i64
    e = load me+40 as i64
    store st+32, b0 as i64
    store st+40, t as i64
    store st+48, e as i64
    b = load st+24 as i64
    z = eq b, 0
    br z -> L_NO, L_GO
L_GO:
    src = add me, 1024
    r = call @memmove(&b, &src, 40)
    dst = add b, 184
    src2 = add me, 1208
    r2 = call @memmove(&dst, &src2, 16392)
    store b+16568, 20000 as i64
L_NO:
    now = call @sa_time_instant_ns()
    store st+1072, now as i64
    return

@ocaml_thr_enqueue(st: i64, me: i64) -> void:
L_ENTRY:
    store me+56, 0 as i64
    tail = load st+1040 as i64
    z = eq tail, 0
    br z -> L_EMPTY, L_TAIL
L_EMPTY:
    store st+1032, me as i64
    store st+1040, me as i64
    return
L_TAIL:
    store tail+56, me as i64
    store st+1040, me as i64
    return

// The OS lock is held. The head of the queue becomes the owner
// and everyone waiting re-checks; only the owner leaves the wait,
// so the broadcast cannot wake the wrong thread into OCaml.
@ocaml_thr_grant(st: i64) -> void:
L_ENTRY:
    o = load st+1024 as i64
    nz = ne o, 0
    br nz -> L_NO, L_GO
L_GO:
    h = load st+1032 as i64
    z = eq h, 0
    br z -> L_NO, L_HAVE
L_HAVE:
    nxt = load h+56 as i64
    store st+1032, nxt as i64
    z2 = eq nxt, 0
    br z2 -> L_T0, L_T1
L_T0:
    store st+1040, 0 as i64
L_T1:
    store h+56, 0 as i64
    store h+16, 0 as i64
    store st+1024, h as i64
    c = add st, 1568
    r = call @sa_thr_cond_broadcast(&c)
L_NO:
    return

@ocaml_thr_wait_gil(me: i64) -> void:
L_ENTRY:
    st = call @ocaml_gc_state()
    call @ocaml_thr_os_lock(st)
L_C:
    o = load st+1024 as i64
    mine = eq o, me
    br mine -> L_OK, L_W
L_W:
    c = add st, 1568
    m = add st, 1536
    r = call @sa_thr_cond_wait(&c, &m, -1)
    jmp L_C
L_OK:
    call @ocaml_thr_os_unlock(st)
    call @ocaml_thr_restore(me)
    return

// Save, publish the new state, hand the lock on. Runnable means
// the caller goes to the tail of the queue first, which is what
// keeps yield and tick from taking the lock straight back.
@ocaml_thr_switch_out(me: i64, state: i64) -> void:
L_ENTRY:
    call @ocaml_thr_save(me)
    st = call @ocaml_gc_state()
    call @ocaml_thr_os_lock(st)
    store me+16, state as i64
    store st+1024, 0 as i64
    run = eq state, 1
    br run -> L_Q, L_G
L_Q:
    call @ocaml_thr_enqueue(st, me)
L_G:
    call @ocaml_thr_grant(st)
    call @ocaml_thr_os_unlock(st)
    return

@ocaml_thr_park() -> void:
L_ENTRY:
    me = call @ocaml_thr_current()
    call @ocaml_thr_switch_out(me, 2)
    call @ocaml_thr_wait_gil(me)
    return

@ocaml_thr_wake(id: i64) -> void:
L_ENTRY:
    st = call @ocaml_gc_state()
    call @ocaml_thr_os_lock(st)
    d = load st+1048 as i64
L_C:
    z = eq d, 0
    br z -> L_DONE, L_B
L_B:
    i = load d+0 as i64
    mine = eq i, id
    br mine -> L_FOUND, L_NX
L_NX:
    d = load d+64 as i64
    jmp L_C
L_FOUND:
    s = load d+16 as i64
    parked = eq s, 2
    br parked -> L_WAKE, L_DONE
L_WAKE:
    store d+16, 1 as i64
    call @ocaml_thr_enqueue(st, d)
    call @ocaml_thr_grant(st)
L_DONE:
    call @ocaml_thr_os_unlock(st)
    return

// Blocking sections. The single-thread fast path is the only one
// that is safe to take: with anybody else alive, a thread coming
// back from its own system call during ours needs the lock to be
// really free, however empty the queue looked a moment ago.
@ocaml_thr_release() -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    n = load st+1064 as i64
    one = sle n, 1
    br one -> L_FAST, L_GO
L_FAST:
    return 0
L_GO:
    me = call @ocaml_thr_current()
    call @ocaml_thr_switch_out(me, 3)
    return me

@ocaml_thr_acquire(token: i64) -> void:
L_ENTRY:
    z = eq token, 0
    br z -> L_NO, L_GO
L_GO:
    st = call @ocaml_gc_state()
    call @ocaml_thr_os_lock(st)
    store token+16, 1 as i64
    call @ocaml_thr_enqueue(st, token)
    call @ocaml_thr_grant(st)
    call @ocaml_thr_os_unlock(st)
    call @ocaml_thr_wait_gil(token)
L_NO:
    return

// Preemption. Loop back edges, self tail calls and the trampoline
// share one budget word and only land here when it runs out, so a
// spin that never allocates still gets switched -- stock preempts
// it, probed, and an allocation-only tick would hang it for good.
// The quantum is 10ms, which is finer than stock's tens of
// milliseconds and still far above the switching tax. With one
// live thread the budget becomes astronomical, and spawning resets
// it, so a program without threads pays the decrement and nothing
// else.
@ocaml_thr_tick() -> void:
L_ENTRY:
    st = call @ocaml_gc_state()
    b = load st+24 as i64
    n = load st+1064 as i64
    one = sle n, 1
    br one -> L_ALONE, L_GO
L_ALONE:
    store b+16568, 1099511627776 as i64
    return
L_GO:
    now = call @sa_time_instant_ns()
    last = load st+1072 as i64
    dt = sub now, last
    early = slt dt, 10000000
    br early -> L_REFILL, L_CHECK
L_CHECK:
    call @ocaml_thr_os_lock(st)
    q = load st+1032 as i64
    call @ocaml_thr_os_unlock(st)
    z = eq q, 0
    br z -> L_NOBODY, L_SWITCH
L_NOBODY:
    store st+1072, now as i64
L_REFILL:
    store b+16568, 20000 as i64
    return
L_SWITCH:
    me = call @ocaml_thr_current()
    call @ocaml_thr_switch_out(me, 1)
    call @ocaml_thr_wait_gil(me)
    return

// Yield is the unconditional tick: no clock, but still nobody to
// yield to means no switch and no tax.
@ocaml_thr_yield_now() -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    n = load st+1064 as i64
    one = sle n, 1
    br one -> L_NO, L_GO
L_GO:
    call @ocaml_thr_os_lock(st)
    q = load st+1032 as i64
    call @ocaml_thr_os_unlock(st)
    z = eq q, 0
    br z -> L_NO, L_SWITCH
L_SWITCH:
    me = call @ocaml_thr_current()
    call @ocaml_thr_switch_out(me, 1)
    call @ocaml_thr_wait_gil(me)
L_NO:
    return 0

// A custom block nobody can marshal or structurally equate: kind
// 84, which Marshal does not know, and a counter word, so two
// fresh mutexes never compare equal. Thread, Mutex and Condition
// records each carry one, the way stock's custom blocks behave.
@ocaml_thr_token() -> i64:
L_ENTRY:
    p = call @ocaml_alloc(2, 255)
    st = call @ocaml_gc_state()
    n = load st+1088 as i64
    n = add n, 1
    store st+1088, n as i64
    store p+0, 84 as i64
    store p+8, n as i64
    return p

// Birth. A finished descriptor gets reused whole -- shadow stack
// included -- because thousands of short threads must not leak
// 32MiB of virtual space each; ids still only ever go up. The
// thunk lands in the descriptor before the OS thread exists, so
// it is rooted from the first moment a collection could ask. The
// machine stack is ocaml_stack_bytes, the same 512MiB main gets
// below and for the same reason: a generated frame runs about
// 1.1KB against stock's 16 bytes, so 64MiB only ever bought some
// sixty thousand non-tail frames, well short of stock's hundred
// thousand and short of our own shadow stack too. Failure answers the
// negative errno and the OCaml side raises Sys_error with it;
// nothing here falls back to running the thunk synchronously.
@ocaml_thr_spawn(thunk: i64) -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    me = call @ocaml_thr_current()
    d = load st+1048 as i64
L_FIND:
    z = eq d, 0
    br z -> L_NEW, L_CHK
L_CHK:
    s = load d+16 as i64
    done = eq s, 4
    br done -> L_REUSE, L_NX
L_NX:
    d = load d+64 as i64
    jmp L_FIND
L_NEW:
    d = call @ocaml_gc_mmap(32768, 3)
    shadow = call @ocaml_gc_mmap(33554432, 3)
    store d+24, shadow as i64
    shend = add shadow, 33554432
    store d+40, shend as i64
    all = load st+1048 as i64
    store d+64, all as i64
    store st+1048, d as i64
L_REUSE:
    base = load d+24 as i64
    store d+32, base as i64
    id = load st+1056 as i64
    nxt = add id, 1
    store st+1056, nxt as i64
    store d+0, id as i64
    store d+16, 1 as i64
    store d+48, thunk as i64
    store d+56, 0 as i64
    tr = add d, 1024
    trn = add 16392, 184
    r = call @memset(&tr, 0, trn)
    store d+17592, 20000 as i64
    n = load st+1064 as i64
    n = add n, 1
    store st+1064, n as i64
    out = stack_alloc 8
    store out+0, 0 as i64
    stk = call @ocaml_stack_bytes()
    c = call @ocaml_thr_create_os(&d, &out, stk)
    bad = ne c, 0
    br bad -> L_FAIL, L_OK
L_FAIL:
    store d+16, 4 as i64
    store d+48, 0 as i64
    n2 = load st+1064 as i64
    n2 = sub n2, 1
    store st+1064, n2 as i64
    !out
    return c
L_OK:
    h = load out+0 as i64
    store d+8, h as i64
    z2 = call @sa_thr_detach(h)
    b = load st+24 as i64
    store b+16568, 20000 as i64
    now = call @sa_time_instant_ns()
    store st+1072, now as i64
    !out
    return id

@ffi_wrapper ocaml_thr_create_os(&blk: ptr, &slot: ptr, stack: u64) -> i32:
L_E:
    vt = &VT_OCAML_THR_ENTRY
    fn = load vt+0 as ptr
    safe = assume_safe fn
    c = call @sa_thr_create(*safe, blk, stack, &slot)
    !safe
    !fn
    !vt
    !blk
    !slot
    !stack
    return c

// The OS thread's first and last steps. It queues for the lock
// like everybody else -- the creator still holds it, so the record
// the OCaml side is finishing cannot be seen half-built -- then
// runs the thunk through the ordinary trampoline on its own shadow
// stack. Whatever the thunk left pending is dropped here: the
// OCaml wrapper already turned uncaught exceptions into the
// handler's business, and a dying thread's channel is its own.
@ocaml_thr_entry(&blk: ptr) -> u64:
L_ENTRY:
    d = add blk, 0
    r = call @sa_thr_tls_set(d)
    st = call @ocaml_gc_state()
    call @ocaml_thr_os_lock(st)
    call @ocaml_thr_enqueue(st, d)
    call @ocaml_thr_grant(st)
    call @ocaml_thr_os_unlock(st)
    call @ocaml_thr_wait_gil(d)
    thunk = load d+48 as i64
    b = load st+24 as i64
    args = stack_alloc 8
    store args+0, 1 as i64
    res = call @ocaml_apply(thunk, args, 1, b)
    !args
    z = call @ocaml_thr_finish()
    return 0

// Death, for a worker. The OCaml side has already marked the
// record done and woken the joiners; this publishes DONE, grants
// the lock, and leaves through bear's exit, which is also why
// Thread.exit runs no finally -- there is no return to run it on.
@ocaml_thr_finish() -> i64:
L_ENTRY:
    me = call @ocaml_thr_current()
    st = call @ocaml_gc_state()
    call @ocaml_thr_os_lock(st)
    store me+16, 4 as i64
    store me+48, 0 as i64
    n = load st+1064 as i64
    n = sub n, 1
    store st+1064, n as i64
    store st+1024, 0 as i64
    call @ocaml_thr_grant(st)
    call @ocaml_thr_os_unlock(st)
    call @sa_thr_exit(0)
    return 0

// Leaving the process, which is not the same as leaving a thread.
// This used to need two routes, because the backend's exits issued
// syscall 60 and a worker calling exit ended only itself, losing
// the code. Bear's fc548aa made every process exit exit_group (231),
// so one call now ends the whole process from any thread, and the
// worker half that granted the lock first is gone with it: granting
// it would let a survivor run between at_exit and the exit, which
// stock never allows.
@ocaml_thr_exit_process(code: i64) -> void:
L_ENTRY:
    call @sys_exit(code)
    return

// ---------- main's own stack ----------
//
// Main does not run on the stack the kernel gave it. That stack is
// whatever ulimit -s said, 8MiB by default, and generated frames
// are nothing like stock's: a plain non-tail recursion measured
// about 1.1KB a frame here against stock native's 16 bytes, so
// 8MiB buys some 7,700 frames where stock gets 522,000 and then a
// catchable Stack_overflow. Ordinary programs walk into that. The
// ococ 0.1.48 deep test found `ococ run` segfaulting while it
// assembled the model request on the main thread, three times out
// of three, while the same work on a serve handler thread passed,
// because threads already had a stack of their own.
//
// So the first line of generated main calls ocaml_main_bootstrap,
// which moves the whole program onto a thread with a real stack
// and re-enters main there. Re-entering main, rather than renaming
// the generated body and calling it from here, keeps main the
// shape the elimination and the splitter already know: the runtime
// chunk holds the hand-written functions, the segments and main
// together, and the bounce scan still finds the buffer where it
// always was. A sentinel in bear's TLS word says which entry this
// is, and the bootstrap clears it before any OCaml runs, so
// ocaml_thr_ensure still builds the main descriptor exactly as it
// did and the collector's shadow stack is the same 32MiB either
// way. Nothing above this line has run yet -- no heap, no buffer,
// no descriptor -- which is what makes the move cheap to reason
// about.
//
// Raising RLIMIT_STACK instead was measured before it was dropped.
// On this Linux the main stack really does grow to a raised soft
// limit, 64MiB and 1GiB both, even with the collector's 2GiB
// reservation already mapped, because the mmap area lands hundreds
// of gigabytes below the stack. But the backend has no rlimit exit
// at all, so that route waits on bear for a fix this one needs
// nobody for, and it would also hand every child process the
// raised limit, where a shell or a compiler we spawn has no
// business inheriting a 512MiB stack. A thread's stack is ours
// alone. The price is one extra OS thread that spends its life
// parked in the join, visible in ps, and the backend's heap
// multithreaded flag going on at startup instead of at the first
// Thread.create.
//
// The size is 512MiB, and the number comes from the shadow stack
// rather than from ococ, which needed somewhere between 8 and
// 32MiB. Roots are checked on every push, so a recursion that
// exhausts the 32MiB of shadow dies with a sentence saying so,
// while one that exhausts the machine stack first dies as a bare
// SIGSEGV on a guard page. Measured across plain, allocating,
// wide, mutual, try-wrapped, indirect and JSON-shaped recursion,
// the machine frame runs at most about twelve times the shadow
// frame, so 512MiB puts the checked limit first for every shape we
// tried and leaves a quarter again in hand. That does not pay the
// Stack_overflow debt -- stock raises a catchable exception and
// we still exit 2 with a message, and at 381,000 plain frames
// against stock's 522,000 we also stop sooner -- but it turns a
// segfault into an explanation, and a real exception wants a flag
// check after every shadow push plus headroom for the handler,
// which is its own section. The stack is one mmap with a guard
// page and only the pages recursion actually touches become
// resident, so 128 parked threads cost address space and nothing
// else; 512 such mappings at once measured fine on an 8GB machine
// with heuristic overcommit.
//
// Signals are the part that needs care. The backend's handler only
// sets a pending bit, which any thread could do, but there is no
// SA_RESTART, so a blocking read comes back EINTR only when the
// signal lands on the thread that is blocked in it. A parked main
// thread left unmasked would sometimes take the SIGALRM or SIGINT
// itself and leave the read asleep, and a program that never
// created a thread would have gained that race from us. So the
// bootstrap blocks everything before the clone and stays blocked,
// and the entry restores the inherited mask on the thread that
// runs the program, which leaves process-directed signals exactly
// the audience they had before. Without the sigmask capability
// there is no exit to do this with and the program keeps the race,
// which is one more reason that capability is on by default.
//
// Fork and exit need nothing. Every way out of generated main goes
// through sys_exit, which is exit_group, so the program ends from
// its own thread and the join below normally never returns; it
// exits with main's code if it ever does. A fork child keeps only
// the forking thread, which is now always one with a real stack,
// and the backend's reset puts FS back on the main TCB with the
// TLS word cleared whoever forked, so the survivor story above is
// unchanged. Thread.exit from main still drains the registry and
// calls raw_exit, because main is still descriptor 0.
//
// ulimit -s therefore stops meaning anything for OCaml code, in
// both directions: a small limit no longer constrains recursion
// and a huge one no longer extends it. Threads already behaved
// that way, and honouring the limit would mean honouring 8MiB for
// almost everybody, which is the bug. OCAML_SA_STACK_KB is the
// control instead, for main and workers together, read through
// the collector's environment reader so a typo dies loudly with
// the variable's name. Setting it small really does set it small,
// guard page and all.

@const OCAML_STACK_KB = utf8:"OCAML_SA_STACK_KB"
@const OCAML_STACK_RANGE = utf8:"OCAML_SA_STACK_KB out of range (256 to 1048576 KiB), got "
@const OCAML_STACK_WARN = utf8:"ocaml-sa: could not create the main stack thread, errno "
@const OCAML_STACK_WARN2 = utf8:"; running on the inherited stack"
@const VT_OCAML_MAIN_ENTRY = vtable { call = @ocaml_main_entry }

@ocaml_stack_bytes() -> i64:
L_ENTRY:
    kb = call @ocaml_gc_env(&OCAML_STACK_KB, 17)
    missing = slt kb, 0
    br missing -> L_DFL, L_CHK
L_DFL:
    return 536870912
L_CHK:
    lo = slt kb, 256
    br lo -> L_BAD, L_1
L_1:
    hi = sgt kb, 1048576
    br hi -> L_BAD, L_OK
L_BAD:
    r = call @ocaml_gc_fatal_num(&OCAML_STACK_RANGE, 57, kb)
    return 0
L_OK:
    b = mul kb, 1024
    return b

// The program thread's first steps: say which entry this is, take
// back the signal mask the process was started with, and run main
// for real. blk is the parked thread's stack slot, which stays
// alive for exactly as long as the join does.
@ocaml_main_entry(&blk: ptr) -> u64:
L_ENTRY:
    z = call @sa_thr_tls_set(1)
    how = 2
    mask = load blk+0 as i64
    out = stack_alloc 8
    store out+0, 0 as i64
    r = call @sa_sigprocmask(how, mask, &out)
    !out
    c = call @main()
    return c

@ffi_wrapper ocaml_main_create_os(&blk: ptr, &slot: ptr, stack: u64) -> i32:
L_E:
    vt = &VT_OCAML_MAIN_ENTRY
    fn = load vt+0 as ptr
    safe = assume_safe fn
    c = call @sa_thr_create(*safe, blk, stack, &slot)
    !safe
    !fn
    !vt
    !blk
    !slot
    !stack
    return c

// Failure to clone is not fatal, and it is not quiet either. A
// process limit or an address-space limit can refuse the mmap or
// the clone, and a program that would have run on the inherited
// stack should not start dying at startup over headroom it may
// never need; but running with 8MiB after asking for 512 is
// exactly the kind of thing somebody debugging a segfault deserves
// to be told. The mask goes back before the warning, since this
// thread is about to be the program after all.
@ocaml_main_bootstrap() -> void:
L_ENTRY:
    t = call @sa_thr_tls_get()
    mine = eq t, 1
    br mine -> L_GO, L_1
L_GO:
    z = call @sa_thr_tls_set(0)
    return
L_1:
    other = ne t, 0
    br other -> L_RET, L_SPAWN
L_RET:
    return
L_SPAWN:
    blk = stack_alloc 16
    store blk+0, 0 as i64
    store blk+8, 0 as i64
    how = 0
    mask = sub 0, 1
    out = add blk, 0
    r = call @sa_sigprocmask(how, mask, &out)
    stk = call @ocaml_stack_bytes()
    slot = add blk, 8
    c = call @ocaml_main_create_os(&blk, &slot, stk)
    bad = ne c, 0
    br bad -> L_FAIL, L_WAIT
L_WAIT:
    h = load blk+8 as i64
    res = stack_alloc 8
    store res+0, 0 as i64
    j = call @sa_thr_join(h, &res)
    code = load res+0 as i64
    call @sys_exit(code)
    return
L_FAIL:
    how2 = 2
    saved = load blk+0 as i64
    out2 = stack_alloc 8
    store out2+0, 0 as i64
    how = add how2, 0
    mask = add saved, 0
    out = add out2, 0
    r = call @sa_sigprocmask(how, mask, &out)
    e = sub 0, c
    a = call @sa_io_write_all(3, &OCAML_STACK_WARN, 56)
    call @ocaml_eprint_i64(e)
    b = call @sa_io_write_all(3, &OCAML_STACK_WARN2, 32)
    g = call @sa_io_write_all(3, &OCAML_NL, 1)
    return

// The fork child's fresh start. This was written with the threads
// section and then left uncalled, and the ococ 0.1.48 deep test
// found what that costs: a handler thread forked a shell, the
// child kept the parent's scheduler whole, and its first blocking
// call -- the open inside exec_format's precheck -- released the
// runtime lock to the head of a queue of threads that do not exist
// in the child and then waited on a futex for one of them to hand
// it back. The collector was never the problem, since it marks
// other descriptors rather than stopping the world; the lock was.
// A preemption tick with anybody queued does the same thing, which
// is why create_process children were only ever lucky.
//
// The survivor arrives as an argument, captured before the fork,
// and that is the part the first version got wrong. The backend's
// child reset puts FS back on the main TCB with the TLS word
// cleared whoever forked, so asking ocaml_thr_current afterwards
// answers "main". A worker's child would then run as main's
// descriptor while GC state still names the worker's shadow stack,
// and the first save would write the worker's top into main's
// descriptor beside main's base. Stock keeps the forking thread's
// id in the child, probed, and so does this.
//
// What each line is for. The queue goes empty and the live count
// goes to one, which together are the fix: release and tick both
// take their single-thread paths until the child creates a thread
// of its own. Every other descriptor is done and its thunk dropped,
// so the collector stops rooting locals of threads that are gone --
// their values become ordinary garbage, finalisers included, which
// is what stock does with them too -- and spawn can reuse the
// descriptor and its shadow stack whole, as it already does for a
// thread that finished. Ids are not touched, so a thread born in
// the child cannot collide with a vanished one. The survivor's
// descriptor takes the current shadow top, because GC state holds
// the live one and the descriptor only had last switch's. The OS
// mutex and condition go back to zeroed blocks, their initialized
// state: the fork held the mutex across the call, below, so the
// child inherits it locked by a tid that no longer exists, and
// condition waiters in the parent are not waiters here. The tick
// budget goes astronomical the way tick itself leaves it for a
// lone thread.
//
// The backend's own reset already ran inside sa_unix_fork -- heap
// lock, thread globals, rand, errno, the pending signal mask, FS
// on the main TCB with the child's tid -- so sa_thr_after_fork_child
// is not called again here; it is the same reset minus the signal
// mask. Two consequences are worth keeping in mind. FS on the main
// TCB is what makes sa_thr_exit exit_group for the survivor, so a
// worker's child that simply returns ends the process instead of
// leaving it threadless. And signal dispositions and our handler
// table stay inherited while pending signals do not, which is
// exactly POSIX and needs nothing here.
//
// What this deliberately does not repair is OCaml-level state:
// a mutex a vanished thread held stays locked and joining one
// hangs, both probed against stock, which behaves the same. The
// runtime unit records which ids vanished, for the two places
// stock does not hang -- main's Thread.exit drain and the channel
// locks.
@ocaml_thr_after_fork_child(me: i64) -> i64:
L_ENTRY:
    z = call @sa_thr_tls_set(me)
    st = call @ocaml_gc_state()
    store st+1024, me as i64
    store st+1032, 0 as i64
    store st+1040, 0 as i64
    store st+1064, 1 as i64
    now = call @sa_time_instant_ns()
    store st+1072, now as i64
    store me+16, 0 as i64
    store me+56, 0 as i64
    top = load st+40 as i64
    store me+32, top as i64
    d = load st+1048 as i64
L_C:
    zz = eq d, 0
    br zz -> L_DONE, L_B
L_B:
    mine = eq d, me
    br mine -> L_NX, L_KILL
L_KILL:
    store d+16, 4 as i64
    store d+48, 0 as i64
    store d+56, 0 as i64
L_NX:
    d = load d+64 as i64
    jmp L_C
L_DONE:
    m = add st, 1536
    q = call @memset(&m, 0, 64)
    b = load st+24 as i64
    zb = eq b, 0
    br zb -> L_OUT, L_BUDGET
L_BUDGET:
    store b+16568, 1099511627776 as i64
L_OUT:
    return 0

// Roots of every thread that is not running. The owner's live
// copies are the buffer and the shadow stack the collector already
// scanned, so its descriptor holds only last switch's old account
// and gets skipped. A thread blocked in a read has the kernel
// writing into its bytes while this runs, and that is safe for one
// plain reason: bytes are leaves, the marker never reads them, and
// the block is rooted by that thread's shadow stack so poison
// never touches it either. Non-moving is what makes the address
// the kernel holds stay true.
@ocaml_thr_mark(st: i64) -> void:
L_ENTRY:
    owner = load st+1024 as i64
    d = load st+1048 as i64
L_C:
    z = eq d, 0
    br z -> L_DONE, L_B
L_B:
    mine = eq d, owner
    br mine -> L_NX, L_CHK
L_CHK:
    s = load d+16 as i64
    done = eq s, 4
    br done -> L_NX, L_GO
L_GO:
    base = load d+24 as i64
    top = load d+32 as i64
    n = sub top, base
    n = sdiv n, 8
    pos = sgt n, 0
    br pos -> L_SH, L_TR
L_SH:
    call @ocaml_gc_mark_range(st, base, n)
L_TR:
    tr = add d, 1024
    clos = load tr+8 as i64
    call @ocaml_gc_mark_value(st, clos)
    pend = load tr+24 as i64
    br pend -> L_EXN, L_1
L_EXN:
    e = load tr+32 as i64
    call @ocaml_gc_mark_value(st, e)
L_1:
    cnt = load tr+16 as i64
    lo = slt cnt, 0
    br lo -> L_C0, L_2
L_C0:
    cnt = 0
L_2:
    hi = sgt cnt, 1024
    br hi -> L_C1, L_3
L_C1:
    cnt = 1024
L_3:
    args = add tr, 8376
    call @ocaml_gc_mark_range(st, args, cnt)
    thunk = load d+48 as i64
    call @ocaml_gc_mark_value(st, thunk)
L_NX:
    d = load d+64 as i64
    jmp L_C
L_DONE:
    return

// Stock's two stderr lines for a thread nobody caught, spelled
// the way the probes read them. kind 0 is the death itself, kind 1
// is the handler raising on top of it.
@ocaml_thr_print_uncaught(id: i64, exn: i64, kind: i64) -> i64:
L_ENTRY:
    a = call @sa_io_write_all(3, &OCAML_THR_WORD, 7)
    call @ocaml_eprint_i64(id)
    k = ne kind, 0
    br k -> L_H, L_K
L_K:
    b = call @sa_io_write_all(3, &OCAML_THR_KILLED, 30)
    jmp L_P
L_H:
    b2 = call @sa_io_write_all(3, &OCAML_THR_HANDLER, 35)
L_P:
    st = call @ocaml_gc_state()
    bounce = load st+24 as i64
    call @ocaml_print_exn(exn, bounce)
    z = call @sa_io_write_all(3, &OCAML_NL, 1)
    return 0


@ocaml_gc_collect(st: i64) -> void:
L_ENTRY:
    t0 = call @sa_time_instant_ns()
    c0 = call @sa_time_cpu_ns()
    store st+72, 0 as i64
    store st+200, 0 as i64
    call @ocaml_gc_mark_bounce(st)
    shb = load st+32 as i64
    sht = load st+40 as i64
    shn = sub sht, shb
    shn = sdiv shn, 8
    call @ocaml_gc_mark_range(st, shb, shn)
    call @ocaml_thr_mark(st)
    call @ocaml_gc_mark_registry(st)
    call @ocaml_gc_drain(st)
    call @ocaml_gc_ephe_fixpoint(st)
    call @ocaml_gc_fin_scan(st, 0)
    call @ocaml_gc_mark_registry(st)
    call @ocaml_gc_drain(st)
    call @ocaml_gc_ephe_fixpoint(st)
    call @ocaml_gc_fin_scan(st, 1)
    call @ocaml_gc_ephe_clean(st)
    call @ocaml_gc_queue_alarms(st)
L_SWEEP:
    slots = add st, 256
    m = call @memset(&slots, 0, 520)
    store st+136, 0 as i64
    store st+776, 0 as i64
    base = load st+0 as i64
    bump = load st+16 as i64
    limit = add base, bump
    flags = load st+128 as i64
    poison = and flags, 2
    bm = load st+56 as i64
    p = add base, 0
    run = 0
    run_words = 0
    live = 0
    live_b = 0
    free_w = 0
    free_b = 0
    largest = 0
    carve = 0
    carve_w = 0
L_C:
    more = slt p, limit
    br more -> L_ONE, L_FLUSH_END
L_ONE:
    // ocaml_gc_bit, inlined: the sweep asks once per block, and a
    // call per block was a visible slice of every pause. The byte
    // and the bit stay in registers so L_KILL can clear the bit
    // without walking back to the bitmap either.
    boff = sub p, base
    bword = lshr boff, 3
    bbyte = lshr bword, 3
    bq = add bm, bbyte
    bv = load bq+0 as u8
    bsh = and bword, 7
    bone = shl 1, bsh
    isobj = and bv, bone
    br isobj -> L_OBJ, L_FREEBLK
L_FREEBLK:
    total = load p+0 as i64
    jmp L_DEAD
L_OBJ:
    hdr = load p+0 as i64
    words = lshr hdr, 10
    total = add words, 2
    total = and total, -2
    marked = and hdr, 256
    br marked -> L_LIVE, L_KILL
L_KILL:
    bmask = not bone
    bv2 = and bv, bmask
    store bq+0, bv2 as u8
    br poison -> L_POISON, L_DEAD
L_POISON:
    nb = mul total, 8
    q = call @memset(&p, 90, nb)
L_DEAD:
    z = eq run, 0
    br z -> L_RUN0, L_RUN1
L_RUN0:
    run = add p, 0
    run_words = 0
L_RUN1:
    run_words = add run_words, total
    step = mul total, 8
    p = add p, step
    jmp L_C
L_LIVE:
    h2 = and hdr, -257
    store p+0, h2 as i64
    z2 = eq run, 0
    br z2 -> L_NORUN, L_FLUSH
L_FLUSH:
    // The largest internal run never reaches a free list: it
    // becomes the carve block the next small allocations cut
    // from, and a run that beats it pushes the old candidate
    // onto the lists instead. That one choice is what stops the
    // allocator scanning buckets for a splittable block on every
    // allocation after a collection.
    win = sgt run_words, carve_w
    br win -> L_WIN, L_LOSE
L_LOSE:
    call @ocaml_gc_push_free(st, run, run_words)
    jmp L_F0
L_WIN:
    zc = eq carve, 0
    br zc -> L_W1, L_W0
L_W0:
    call @ocaml_gc_push_free(st, carve, carve_w)
L_W1:
    carve = add run, 0
    carve_w = add run_words, 0
    store carve+0, carve_w as i64
L_F0:
    free_w = add free_w, run_words
    free_b = add free_b, 1
    big = sgt run_words, largest
    br big -> L_BIG, L_F1
L_BIG:
    largest = add run_words, 0
L_F1:
    run = 0
L_NORUN:
    live = add live, total
    live_b = add live_b, 1
    step = mul total, 8
    p = add p, step
    jmp L_C
L_FLUSH_END:
    // A dead run at the very end is not a free block at all, it is
    // virgin space again: the bump pointer retreats over it, so
    // the next sweep walks only what the mutator refilled and a
    // large request finds one contiguous stretch instead of a
    // coalesced run the free lists have to be searched for. It
    // does not count as free words, exactly as the virgin space
    // past the bump never did.
    z3 = eq run, 0
    br z3 -> L_CARVE, L_FE
L_FE:
    nbump = sub run, base
    store st+16, nbump as i64
L_CARVE:
    store st+776, carve as i64
    // Hand back committed pages the live set cannot justify. The
    // heap keeps the bump region plus twice the live set and
    // 16 MiB; anything past another 32 MiB goes back to the
    // kernel with PROT_NONE, because 641 MiB of RSS for 20 MiB
    // of live data is not a reading anyone should have to
    // explain. A refused mprotect simply keeps the pages.
    bump2 = load st+16 as i64
    liveb = mul live, 8
    keep = add bump2, liveb
    keep = add keep, liveb
    keep = add keep, 16777216
    keep = add keep, 4095
    keep = and keep, -4096
    committed0 = load st+8 as i64
    excess = sub committed0, keep
    much = sgt excess, 33554432
    br much -> L_SHRINK, L_STATS
L_SHRINK:
    sp = add base, keep
    sr = call @mprotect(sp, excess, 0)
    sbad = slt sr, 0
    br sbad -> L_STATS, L_SHRUNK
L_SHRUNK:
    store st+8, keep as i64
L_STATS:
    store st+96, live as i64
    store st+152, live_b as i64
    store st+160, free_w as i64
    store st+168, free_b as i64
    store st+176, largest as i64
    awc = load st+88 as i64
    store st+800, awc as i64
    n = load st+80 as i64
    n = add n, 1
    store st+80, n as i64
    t1 = call @sa_time_instant_ns()
    pause = sub t1, t0
    tot = load st+104 as i64
    tot = add tot, pause
    store st+104, tot as i64
    mx = load st+112 as i64
    bigger = sgt pause, mx
    br bigger -> L_MX, L_1
L_MX:
    store st+112, pause as i64
L_1:
    c1 = call @sa_time_cpu_ns()
    cpu = sub c1, c0
    ct = load st+184 as i64
    ct = add ct, cpu
    store st+184, ct as i64
    verbose = and flags, 4
    br verbose -> L_V, L_E
L_V:
    a = call @sa_io_write_all(3, &OCAML_GC_PREFIX, 13)
    b = call @sa_io_write_all(3, &OCAML_GC_V1, 8)
    call @ocaml_eprint_i64(n)
    d = call @sa_io_write_all(3, &OCAML_GC_V2, 13)
    call @ocaml_eprint_i64(live)
    e = call @sa_io_write_all(3, &OCAML_GC_V3, 13)
    committed = load st+8 as i64
    hw = lshr committed, 3
    call @ocaml_eprint_i64(hw)
    g = call @sa_io_write_all(3, &OCAML_GC_V4, 11)
    call @ocaml_eprint_i64(pause)
    h = call @sa_io_write_all(3, &OCAML_NL, 1)
L_E:
    return

// Try to satisfy total words without collecting. An exact bucket
// first, because that pop is as cheap as allocation gets; then the
// carve block at state+776, one free block small allocations cut
// pieces from until it is spent; only a spent carve block goes
// looking for a refill, to the large list, then the largest
// non-empty bucket, then the bump pointer in 64 KiB chunks. The
// shape this replaced scanned the buckets from the request size
// upward on every allocation whose exact bucket was empty and
// whose bump pointer was at the end, which is the steady state of
// a long-running TUI: the profile put 31% of a typing frame in
// that one loop, splitting a block and then searching for the next
// one from scratch. Refilling from the largest end instead means
// one search pays for hundreds of allocations, and free space is
// reused before virgin space, so live data stops spreading into
// fresh pages the sweep then has to walk. A carve remainder too
// small for the request goes back on the lists first, and the
// remainder of a large split becomes the carve block rather than
// a list entry, for the same reason. Answers the header address
// or 0.
@ocaml_gc_try(st: i64, total: i64) -> i64:
L_ENTRY:
    small = sle total, 128
    br small -> L_B, L_CARVE
L_B:
    idx = lshr total, 1
    off = mul idx, 8
    slot = add st, 256
    slot = add slot, off
    head = load slot+0 as i64
    z = eq head, 0
    br z -> L_CARVE, L_POP
L_POP:
    nxt = load head+8 as i64
    store slot+0, nxt as i64
    return head
L_CARVE:
    c = load st+776 as i64
    zc = eq c, 0
    br zc -> L_LARGE, L_CCHK
L_CCHK:
    size = load c+0 as i64
    fits = sge size, total
    br fits -> L_CTAKE, L_CDROP
L_CTAKE:
    rem = sub size, total
    zr = eq rem, 0
    br zr -> L_CNONE, L_CREM
L_CREM:
    off2 = mul total, 8
    q = add c, off2
    store q+0, rem as i64
    store st+776, q as i64
    return c
L_CNONE:
    store st+776, 0 as i64
    return c
L_CDROP:
    store st+776, 0 as i64
    call @ocaml_gc_push_free(st, c, size)
L_LARGE:
    prev = 0
    cur = load st+136 as i64
L_C:
    z2 = eq cur, 0
    br z2 -> L_BUCKETS, L_ONE
L_ONE:
    size = load cur+0 as i64
    ok = sge size, total
    br ok -> L_TAKE, L_NEXT
L_NEXT:
    prev = add cur, 0
    cur = load cur+8 as i64
    jmp L_C
L_TAKE:
    nxt = load cur+8 as i64
    z3 = eq prev, 0
    br z3 -> L_HEAD, L_MID
L_HEAD:
    store st+136, nxt as i64
    jmp L_REFILL
L_MID:
    store prev+8, nxt as i64
L_REFILL:
    store st+776, cur as i64
    jmp L_CARVE
L_BUCKETS:
    small2 = sle total, 128
    br small2 -> L_BS, L_BUMP
L_BS:
    k = 64
    lo = lshr total, 1
    lo = add lo, 1
L_BC:
    more = sge k, lo
    br more -> L_BONE, L_BUMP
L_BONE:
    off = mul k, 8
    slot = add st, 256
    slot = add slot, off
    head = load slot+0 as i64
    z5 = eq head, 0
    br z5 -> L_BNEXT, L_BTAKE
L_BNEXT:
    k = sub k, 1
    jmp L_BC
L_BTAKE:
    nxt = load head+8 as i64
    store slot+0, nxt as i64
    size = mul k, 2
    store head+0, size as i64
    store st+776, head as i64
    jmp L_CARVE
L_BUMP:
    bump = load st+16 as i64
    committed = load st+8 as i64
    avail = sub committed, bump
    availw = lshr avail, 3
    fits2 = sge availw, total
    br fits2 -> L_BUMPHIT, L_NONE
L_BUMPHIT:
    base = load st+0 as i64
    p = add base, bump
    small3 = sle total, 128
    br small3 -> L_CHUNK, L_BEXACT
L_BEXACT:
    bytes = mul total, 8
    nt = add bump, bytes
    store st+16, nt as i64
    return p
L_CHUNK:
    chunk = 8192
    big = sgt chunk, availw
    br big -> L_CH1, L_CH2
L_CH1:
    chunk = add availw, 0
L_CH2:
    chunk = and chunk, -2
    bytes = mul chunk, 8
    nt = add bump, bytes
    store st+16, nt as i64
    store p+0, chunk as i64
    store st+776, p as i64
    jmp L_CARVE
L_NONE:
    return 0

// Grow the committed heap by what the live set justifies. The old
// rule doubled the committed size, and doubling is exactly wrong
// when the live set is small: a fragmented heap with 20 MiB live
// doubled its way to 591 MiB in the catalog profile, because each
// large request that found no contiguous run bought as much fresh
// space as the whole heap already had, and every sweep then walked
// the result. Now a crowded heap grows to four times its
// live bytes, which is where doubling would have put a genuinely
// full heap anyway, and a heap that is merely fragmented grows by
// the request plus a live-sized headroom, at least 16 MiB. The
// multiplier is four rather than stock's two-and-a-bit because
// every collection here is a full stop-the-world mark of the live
// set: room is the only thing that amortizes it, and a tighter
// heap measured more pauses for less memory than the trade was
// worth. With the collector off there is no live reading to trust,
// so that path keeps doubling. Physical pages arrive on first
// touch, and the sweep hands back what the live set no longer
// justifies, so the two rules meet in the middle.
@ocaml_gc_grow(st: i64, need_words: i64) -> i64:
L_ENTRY:
    committed = load st+8 as i64
    cap = load st+120 as i64
    bump = load st+16 as i64
    nb = mul need_words, 8
    req = add bump, nb
    flags = load st+128 as i64
    off = and flags, 1
    br off -> L_DOUBLE, L_LIVE
L_DOUBLE:
    want = mul committed, 2
    jmp L_REQ
L_LIVE:
    live = load st+96 as i64
    liveb = mul live, 8
    want = mul liveb, 4
    slack = add liveb, 0
    small = slt slack, 16777216
    br small -> L_SL1, L_SL2
L_SL1:
    slack = 16777216
L_SL2:
    floor = add req, slack
    bigger = sgt floor, want
    br bigger -> L_F, L_REQ
L_F:
    want = add floor, 0
L_REQ:
    more = sgt req, want
    br more -> L_R1, L_1
L_R1:
    want = add req, 0
L_1:
    want = add want, 4095
    want = and want, -4096
    over = sgt want, cap
    br over -> L_CAP, L_2
L_CAP:
    want = add cap, 0
L_2:
    same = sle want, committed
    br same -> L_NO, L_GO
L_NO:
    return 0
L_GO:
    base = load st+0 as i64
    p = add base, committed
    len = sub want, committed
    r = call @mprotect(p, len, 3)
    bad = slt r, 0
    br bad -> L_BAD, L_OK
L_BAD:
    e = sub 0, r
    q = call @ocaml_gc_fatal_num(&OCAML_GC_MPROTECT, 46, e)
    return 0
L_OK:
    store st+8, want as i64
    return 1

@ocaml_gc_oom(st: i64, total: i64) -> i64:
L_ENTRY:
    a = call @sa_io_write_all(3, &OCAML_GC_PREFIX, 13)
    b = call @sa_io_write_all(3, &OCAML_GC_OOM, 31)
    call @ocaml_eprint_i64(total)
    c = call @sa_io_write_all(3, &OCAML_GC_OOM2, 13)
    committed = load st+8 as i64
    hw = lshr committed, 3
    call @ocaml_eprint_i64(hw)
    d = call @sa_io_write_all(3, &OCAML_GC_OOM3, 30)
    live = load st+96 as i64
    call @ocaml_eprint_i64(live)
    e = call @sa_io_write_all(3, &OCAML_GC_OOM4, 14)
    n = load st+80 as i64
    call @ocaml_eprint_i64(n)
    g = call @sa_io_write_all(3, &OCAML_GC_OOM5, 12)
    cap = load st+120 as i64
    cw = sdiv cap, 8
    call @ocaml_eprint_i64(cw)
    h = call @sa_io_write_all(3, &OCAML_GC_OOM6, 54)
    i = call @sa_io_write_all(3, &OCAML_NL, 1)
    call @sys_exit(2)
    return 0

// Readings for the Gc module, by index, so the frontend builds the
// stock record shape without knowing the state layout. Every number
// is measured: 0 collections, 1 allocated words (headers included),
// 2 heap words, 3 live words, 4 live blocks, 5 free words, 6 free
// blocks, 7 largest free, 8 total pause ns, 9 longest pause ns,
// 10 allocations, 11 collector cpu ns, 12 verbose.
// The control record, words st+1120..1200, zero until first set.
// ococ tunes space_overhead at startup, and refusing that refused
// the whole program over a hint. The record is stored and reported
// faithfully; what this collector cannot honor (a minor heap size,
// an allocation policy) it also cannot pretend to, so get answers
// zeros there and the deviation is written down.
@ocaml_gc_control_word(i: i64, v: i64, set: i64) -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    off = mul i, 8
    p = add st, 1120
    p = add p, off
    z = eq set, 0
    br z -> L_GET, L_SET
L_SET:
    store p+0, v as i64
    return v
L_GET:
    r = load p+0 as i64
    return r

@ocaml_gc_stat_word(i: i64) -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    a = eq i, 0
    br a -> L_0, L_1c
L_0:
    r = load st+80 as i64
    return r
L_1c:
    a = eq i, 1
    br a -> L_1, L_2c
L_1:
    r = load st+88 as i64
    return r
L_2c:
    a = eq i, 2
    br a -> L_2, L_3c
L_2:
    c = load st+8 as i64
    r = sdiv c, 8
    return r
L_3c:
    a = eq i, 3
    br a -> L_3, L_4c
L_3:
    r = load st+96 as i64
    return r
L_4c:
    a = eq i, 4
    br a -> L_4, L_5c
L_4:
    r = load st+152 as i64
    return r
L_5c:
    a = eq i, 5
    br a -> L_5, L_6c
L_5:
    r = load st+160 as i64
    return r
L_6c:
    a = eq i, 6
    br a -> L_6, L_7c
L_6:
    r = load st+168 as i64
    return r
L_7c:
    a = eq i, 7
    br a -> L_7, L_8c
L_7:
    r = load st+176 as i64
    return r
L_8c:
    a = eq i, 8
    br a -> L_8, L_9c
L_8:
    r = load st+104 as i64
    return r
L_9c:
    a = eq i, 9
    br a -> L_9, L_10c
L_9:
    r = load st+112 as i64
    return r
L_10c:
    a = eq i, 10
    br a -> L_10, L_11c
L_10:
    r = load st+144 as i64
    return r
L_11c:
    a = eq i, 11
    br a -> L_11, L_12
L_11:
    r = load st+184 as i64
    return r
L_12:
    flags = load st+128 as i64
    v = and flags, 4
    r = sdiv v, 4
    return r

@ocaml_gc_collect_now() -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    call @ocaml_gc_collect(st)
    r = call @ocaml_gc_run_pending()
    return 1

// ---------- signals ----------
//
// The frontend half of docs/SIGNALS-BEAR.md. The backend's sigaction
// handler does exactly one thing -- set bit (signum-1) in a pending
// mask, the sigset_t numbering -- and everything with OCaml meaning
// happens here, at safe points, because an OCaml handler is
// ordinary code that allocates and raises. The handler table lives
// in the collector's state (st+1112, 64 entries of closure plus the
// tagged argument the handler will see, which OCaml computed: the
// negative abstract number when the signal has one, the operating
// system's otherwise, probed against stock) so the marker can root
// the closures beside the finalisers. Both words sit past the
// free-list buckets at state+256, which run to 776 and were the
// first thing this section collided with, and past the scheduler
// words at 1024..1096, which the threads merge collided with next:
// a nonzero owner read as a watched mask, and the queue head read
// as the handler table. st+1104 is the watched
// mask,
// and it is also the fast path: zero means no handler exists, and
// ocaml_alloc pays one load and one branch for signals in a program
// that never installs one.
//
// Delivery queues handlers into the collector's pending queue (kind
// 3) and lets ocaml_gc_run_pending decide whether this is a place
// user code can run. That reuse is the point. The bounce guards,
// the pending-exception guard and the running flag are exactly the
// rules a signal handler needs too, and a signal that lands while
// the trampoline holds a call in its argument area waits in the
// queue for the next safe point instead of running underneath it.
// Taking the mask before knowing whether the queue can run is safe
// for the same reason: the queue is where pending work lives, and
// the outer run_pending loop picks up whatever an inner allocation
// added. Handlers queue in ascending operating-system number, the
// order stock walks its table. A bit whose handler has been cleared
// since the signal landed is dropped, because the disposition at
// delivery time is the one that means something.

// Install a handler: backend first, so a refusal (SIGKILL and
// SIGSTOP answer EINVAL from the kernel, and stock surfaces exactly
// that) leaves whatever handler was there alone. A signal that
// lands between the watch and the table only sets its pending bit,
// and the next poll finds the table filled in.
@ocaml_signal_install(sig: i64, clos: i64, arg: i64) -> i64:
L_ENTRY:
    r = call @sa_signal_watch(sig)
    bad = slt r, 0
    br bad -> L_OUT, L_GO
L_GO:
    st = call @ocaml_gc_state()
    base = load st+1112 as i64
    idx = sub sig, 1
    off = mul idx, 16
    p = add base, off
    store p+0, clos as i64
    store p+8, arg as i64
    bit = shl 1, idx
    w = load st+1104 as i64
    w = or w, bit
    store st+1104, w as i64
L_OUT:
    return r

@ocaml_signal_clear(sig: i64) -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    base = load st+1112 as i64
    idx = sub sig, 1
    off = mul idx, 16
    p = add base, off
    store p+0, 0 as i64
    bit = shl 1, idx
    nb = not bit
    w = load st+1104 as i64
    w = and w, nb
    store st+1104, w as i64
    return 0

// how: 0 ignore, 1 default. Answers 0 or the negated errno.
@ocaml_signal_dispose(how: i64, sig: i64) -> i64:
L_ENTRY:
    z = eq how, 0
    br z -> L_IGN, L_DFL
L_IGN:
    r = call @sa_signal_ignore(sig)
    return r
L_DFL:
    r2 = call @sa_signal_default(sig)
    return r2

// Take the pending mask, queue the handlers it names, run what can
// run, and answer how many handlers were queued. The count is what
// lets select tell an interruption from a timeout when the backend
// folds EINTR into zero events, and what pause waits on.
@ocaml_signal_poll() -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    w = load st+1104 as i64
    z = eq w, 0
    br z -> L_NONE, L_GO
L_NONE:
    return 0
L_GO:
    mask = call @sa_signal_pending()
    z2 = eq mask, 0
    br z2 -> L_NONE2, L_WALK
L_NONE2:
    return 0
L_WALK:
    n = 0
    i = 0
L_C:
    more = slt i, 64
    br more -> L_ONE, L_RUN
L_ONE:
    bit = shl 1, i
    hit = and mask, bit
    br hit -> L_HIT, L_N
L_HIT:
    base = load st+1112 as i64
    off = mul i, 16
    p = add base, off
    clos = load p+0 as i64
    z3 = eq clos, 0
    br z3 -> L_N, L_Q
L_Q:
    arg = load p+8 as i64
    call @ocaml_gc_queue(st, clos, arg, 3)
    n = add n, 1
L_N:
    i = add i, 1
    jmp L_C
L_RUN:
    z4 = eq n, 0
    br z4 -> L_OUT, L_DO
L_DO:
    r = call @ocaml_gc_run_pending()
L_OUT:
    return n

// The mask exits. Masks cross to OCaml as two 32-bit halves, since
// bit 63 does not fit an OCaml int; here they are one word again,
// bit (signum-1), the kernel's own sigset_t first word.
@ocaml_sigprocmask(how: i64, lo: i64, hi: i64) -> i64:
L_ENTRY:
    h = shl hi, 32
    mask = or lo, h
    out = stack_alloc 8
    store out+0, 0 as i64
    r = call @sa_sigprocmask(how, mask, &out)
    old = load out+0 as i64
    olo = and old, 4294967295
    ohi = lshr old, 32
    a = call @ocaml_alloc(3, 0)
    t0 = call @ocaml_raw_tag(r)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(olo)
    store a+8, t1 as i64
    t2 = call @ocaml_raw_tag(ohi)
    store a+16, t2 as i64
    !out
    return a

@ocaml_sigpending() -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, 0 as i64
    r = call @sa_sigpending(&out)
    m = load out+0 as i64
    lo = and m, 4294967295
    hi = lshr m, 32
    a = call @ocaml_alloc(3, 0)
    t0 = call @ocaml_raw_tag(r)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(lo)
    store a+8, t1 as i64
    t2 = call @ocaml_raw_tag(hi)
    store a+16, t2 as i64
    !out
    return a

// op: 0 set, 1 get. Times are nanoseconds, which is finer than the
// kernel's timeval and loses nothing on the way back; unix.ml owns
// the float and the alarm rounding. Answers [|status; interval;
// value|], the previous setting for a set.
@ocaml_itimer(op: i64, which: i64, iv: i64, v: i64) -> i64:
L_ENTRY:
    out = stack_alloc 16
    store out+0, 0 as i64
    store out+8, 0 as i64
    o2 = add out, 8
    z = eq op, 0
    br z -> L_SET, L_GET
L_SET:
    r = call @sa_setitimer(which, iv, v, &out, &o2)
    jmp L_MK
L_GET:
    r = call @sa_getitimer(which, &out, &o2)
L_MK:
    a1 = load out+0 as i64
    a2 = load out+8 as i64
    a = call @ocaml_alloc(3, 0)
    t0 = call @ocaml_raw_tag(r)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(a1)
    store a+8, t1 as i64
    t2 = call @ocaml_raw_tag(a2)
    store a+16, t2 as i64
    !out
    return a

// The raw syscall shape, result or negated errno. The third word is
// a buffer for TCGETS and a plain value for TCFLSH, which is why
// the exit takes a word and the primitive table carries two rows.
@ocaml_ioctl(fd: i64, req: i64, arg: i64) -> i64:
L_ENTRY:
    r = call @sa_ioctl(fd, req, arg)
    return r

// Bear's shape (fcfeaee): a status code and an out slot, and the
// descriptor is borrowed -- the session owns it, and closing it
// directly would leave a stale registry entry that can hit a reused
// number. unix.ml dups it at once and closes through the handle, so
// this wrapper only has to turn a bad handle into a negative word.
@ocaml_pty_master_fd(h: i64) -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, -1 as i64
    r = call @sa_pty_master_fd(h, &out)
    fd = load out+0 as i32
    z = eq r, 0
    br z -> L_OK, L_BAD
L_BAD:
    fd = -9
L_OK:
    !out
    return fd

@ocaml_alarm_ms(ms: i64) -> i64:
L_ENTRY:
    r = call @sa_alarm(ms)
    return r

// The one allocation entry for every OCaml heap block, now over the
// collector's own heap. The fast path is a bucket pop or a carve;
// failure collects, grows when the live set is most of the heap or
// the request still does not fit, and only then gives up, loudly.
// ocaml_alloc hands back zeroed fields, which the arena never
// promised and the marker depends on wherever a block is filled
// in pieces: a half-built block that meets a collection has to be
// a legal shape, and zero is a word the marker skips. The zero
// argument of ocaml_alloc_st is the caller's claim about itself,
// and only a caller that stores every field before anything can
// collect may pass 0 -- alloc_block in the emitter, which carries
// the full argument, and the handful of runtime sites read for the
// same property where they stand. Everyone else keeps the zeros
// by coming through ocaml_alloc.
@ocaml_alloc(n: i64, tag: i64) -> i64:
L_ENTRY:
    st = call @ocaml_gc_state()
    r = call @ocaml_alloc_st(st, n, tag, 1)
    return r

@ocaml_alloc_st(st: i64, n: i64, tag: i64, zero: i64) -> i64:
L_ENTRY:
    wm = load st+1104 as i64
    br wm -> L_SIGC, L_PQ
L_SIGC:
    // Signals are polled once per 1024 allocations, not once per
    // allocation. sa_signal_pending is a locked exchange, so the
    // old shape put an atomic read-modify-write on every block any
    // program with a handler allocated, and a TUI always has a
    // handler. 1024 blocks is well under a millisecond of ordinary
    // allocation, far inside the latency stock itself promises
    // (its poll rides the minor collection and the allocation
    // quantum), and every blocking exit in unix.ml still polls
    // explicitly, so an interrupted read or select hears its
    // signal at once. The countdown is state+792.
    sc = load st+792 as i64
    sc = sub sc, 1
    store st+792, sc as i64
    due = sle sc, 0
    br due -> L_SIG, L_PQ
L_SIG:
    store st+792, 1024 as i64
    sr = call @ocaml_signal_poll()
L_PQ:
    pq = load st+232 as i64
    br pq -> L_PEND, L_0
L_PEND:
    pr = call @ocaml_gc_run_pending()
L_0:
    neg = slt n, 0
    br neg -> L_OOM0, L_1
L_1:
    total = add n, 2
    total = and total, -2
    cap = load st+120 as i64
    cw = lshr cap, 3
    huge = sgt total, cw
    br huge -> L_OOM, L_2
L_2:
    eflags = load st+128 as i64
    every = and eflags, 8
    br every -> L_EVERY, L_2b
L_EVERY:
    call @ocaml_gc_collect(st)
L_2b:
    // The bucket pop and the carve, written out here: they answer
    // nearly every allocation, and the call to ocaml_gc_try was
    // most of what the fast path cost once the collector stopped
    // collecting so often. A large request skips the buckets and
    // still tries the carve block here, because try would ask it
    // first anyway and a catalog parse makes thousands of strings
    // past the bucket size. A miss still goes to the full try,
    // which rechecks them for a handful of instructions and then
    // does the refills.
    small = sle total, 128
    br small -> L_FB, L_FC
L_FB:
    idx = lshr total, 1
    offb = mul idx, 8
    slotb = add st, 256
    slotb = add slotb, offb
    p = load slotb+0 as i64
    z = eq p, 0
    br z -> L_FC, L_FPOP
L_FPOP:
    nxtb = load p+8 as i64
    store slotb+0, nxtb as i64
    jmp L_HAVE
L_FC:
    c = load st+776 as i64
    zc = eq c, 0
    br zc -> L_FT, L_FCHK
L_FCHK:
    csize = load c+0 as i64
    fits = sge csize, total
    br fits -> L_FTAKE, L_FT
L_FTAKE:
    rem = sub csize, total
    zr = eq rem, 0
    br zr -> L_FNONE, L_FREM
L_FREM:
    off2 = mul total, 8
    q = add c, off2
    store q+0, rem as i64
    store st+776, q as i64
    p = add c, 0
    jmp L_HAVE
L_FNONE:
    store st+776, 0 as i64
    p = add c, 0
    jmp L_HAVE
L_FT:
    p = call @ocaml_gc_try(st, total)
    z = eq p, 0
    br z -> L_SLOW, L_HAVE
L_SLOW:
    flags = load st+128 as i64
    off = and flags, 1
    br off -> L_GROW, L_PACE
L_PACE:
    // A failed allocation is not by itself a reason to mark the
    // whole live set. The catalog parse showed why: eleven full
    // collections at one heap size with the live set under 40% of
    // it, each one triggered by a Hashtbl array that found no
    // contiguous run because small allocations had carved the
    // large free blocks up, and each pause cost more than the
    // garbage it reclaimed. Stock never faces the question -- its
    // minor heap absorbs the churn and the major cycle is paced by
    // allocation -- so pace this collector the same way: until the
    // mutator has allocated a live set's worth of words since the
    // last collection (state+800, at least a million words so a
    // small program keeps its old behaviour), a failure grows the
    // heap instead, and the growth rule already sizes that by the
    // live set. Past the budget, or when growth cannot help, the
    // collection runs exactly as before, which is also what keeps
    // a long-running program bounded: every live-sized round of
    // allocation still pays one full mark, no more.
    aw = load st+88 as i64
    last = load st+800 as i64
    since = sub aw, last
    live0 = load st+96 as i64
    budget = add live0, 0
    bsmall = slt budget, 1048576
    br bsmall -> L_P1, L_P2
L_P1:
    budget = 1048576
L_P2:
    young = slt since, budget
    br young -> L_PGROW, L_COLLECT
L_PGROW:
    g0 = call @ocaml_gc_grow(st, total)
    br g0 -> L_PRETRY, L_COLLECT
L_PRETRY:
    p = call @ocaml_gc_try(st, total)
    zp = eq p, 0
    br zp -> L_COLLECT, L_HAVE
L_COLLECT:
    call @ocaml_gc_collect(st)
    live = load st+96 as i64
    committed = load st+8 as i64
    hw = lshr committed, 3
    t = mul live, 10
    u = mul hw, 7
    crowded = sgt t, u
    br crowded -> L_GROWFIRST, L_RETRY
L_GROWFIRST:
    g = call @ocaml_gc_grow(st, total)
L_RETRY:
    p = call @ocaml_gc_try(st, total)
    z2 = eq p, 0
    br z2 -> L_GROW, L_HAVE
L_GROW:
    g2 = call @ocaml_gc_grow(st, total)
    br g2 -> L_RETRY2, L_OOM
L_RETRY2:
    p = call @ocaml_gc_try(st, total)
    z3 = eq p, 0
    br z3 -> L_OOM, L_HAVE
L_OOM0:
    total = 0
L_OOM:
    r = call @ocaml_gc_oom(st, total)
    return 0
L_HAVE:
    sz = shl n, 10
    hdr = or sz, tag
    store p+0, hdr as i64
    // ocaml_gc_bit_set with the bit going on, inlined, and the
    // zeroing written out for blocks up to 64 words: a call each
    // was most of what was left of the fast path once the bucket
    // scan went away, and memset of a few words spends its time
    // deciding how to memset. Large blocks keep memset, whose
    // wide stores a word loop in SA cannot match.
    base = load st+0 as i64
    boff = sub p, base
    bword = lshr boff, 3
    bbyte = lshr bword, 3
    bm = load st+56 as i64
    bq = add bm, bbyte
    bv = load bq+0 as u8
    bsh = and bword, 7
    bone = shl 1, bsh
    bv = or bv, bone
    store bq+0, bv as u8
    fields = add p, 8
    br zero -> L_ZCHK, L_COUNT
L_ZCHK:
    zsmall = sle total, 64
    br zsmall -> L_Z, L_ZBIG
L_ZBIG:
    nb = sub total, 1
    nb = mul nb, 8
    m = call @memset(&fields, 0, nb)
    jmp L_COUNT
L_Z:
    zb = mul total, 8
    zend = add p, zb
    zq = add fields, 0
L_ZC:
    zmore = slt zq, zend
    br zmore -> L_ZB, L_COUNT
L_ZB:
    store zq+0, 0 as i64
    zq = add zq, 8
    jmp L_ZC
L_COUNT:
    aw = load st+88 as i64
    aw = add aw, total
    store st+88, aw as i64
    ac = load st+144 as i64
    ac = add ac, 1
    store st+144, ac as i64
    return fields

// A note on the many small helpers below that allocate exactly
// once and take heap parameters: they need no frame of their own,
// because the caller's shadow frame (or the bounce roots) already
// holds every argument for the whole call. That is only true while
// they allocate once and never run user code. test/gc_gate.py keeps
// the list honest by refusing a runtime function that allocates
// twice, or calls ocaml_apply or lazy_force, without pushing a
// frame.
//
// Strings and bytes, the real 4.14.1 block: String_tag 252 from
// caml/mlvalues.h, the bytes themselves from offset 0, zero padding,
// and the very last byte holding the padding count, so the length is
// wosize*8 - last_byte - 1. Bytes are the same block, mutable.
// A bounds failure returns a sentinel, and the generated call site
// raises Invalid_argument with the stock message for that primitive.
@ocaml_str_len(s: i64) -> i64:
L_ENTRY:
    hdr = load s-8 as i64
    w = lshr hdr, 10
    nb = mul w, 8
    last = sub nb, 1
    p = add s, last
    pad = load p+0 as u8
    t = sub nb, pad
    r = sub t, 1
    return r

@ocaml_bytes_alloc(n: i64) -> i64:
L_ENTRY:
    neg = slt n, 0
    br neg -> L_BAD, L_1
L_1:
    big = sgt n, 144115188075855863
    br big -> L_BAD, L_OK
L_BAD:
    return 0
L_OK:
    t = add n, 8
    w = lshr t, 3
    // ocaml_alloc hands back zeroed fields, which the marker
    // depends on, so a second zeroing loop here was pure tax on
    // every string and bytes block in the program.
    s = call @ocaml_alloc(w, 252)
L_PAD:
    nb = mul w, 8
    last = sub nb, 1
    p2 = add s, last
    a = sub nb, n
    pad = sub a, 1
    store p2+0, pad as u8
    return s

@ocaml_copy_bytes(dst: i64, doff: i64, src: i64, soff: i64, n: i64) -> void:
L_ENTRY:
    d = add dst, doff
    s = add src, soff
    r = call @memmove(&d, &s, n)
    return

@ocaml_str_of_const(src: ptr, n: i64) -> i64:
L_ENTRY:
    s = call @ocaml_bytes_alloc(n)
    r = call @memmove(&s, &src, n)
    return s

// A string against a @const: length first, then the bytes. The
// caller knows the scrutinee is a string from its type, so there
// is no tag to check and no literal to build.
@ocaml_str_eq_const(s: i64, src: ptr, n: i64) -> i64:
L_ENTRY:
    len = call @ocaml_str_len(s)
    same = eq len, n
    br same -> L_CMP, L_NO
L_NO:
    return 0
L_CMP:
    c = call @memcmp(&s, &src, n)
    z = eq c, 0
    return z

// One literal site's block, built on first evaluation. The slot
// starts as the immediate every slot starts as, so an odd word is
// exactly "not built yet"; the marker roots the slot by layout.
// These allocate at most once and run no user code, and their
// arguments are a buffer, an offset and constants, so no frame.
// The float and sized boxes store every field in the instructions
// after the allocation, so they take the no-zero entry; the string
// comes through ocaml_bytes_alloc and keeps its zeroed padding.
@ocaml_lit_string(bounce: i64, off: i64, src: ptr, n: i64) -> i64:
L_ENTRY:
    p = add bounce, off
    v = load p+0 as i64
    odd = and v, 1
    br odd -> L_MK, L_OK
L_OK:
    return v
L_MK:
    v = call @ocaml_str_of_const(&src, n)
    store p+0, v as i64
    return v

@ocaml_lit_float(bounce: i64, off: i64, bits: i64) -> i64:
L_ENTRY:
    p = add bounce, off
    v = load p+0 as i64
    odd = and v, 1
    br odd -> L_MK, L_OK
L_OK:
    return v
L_MK:
    st = load bounce+16576 as i64
    v = call @ocaml_alloc_st(st, 1, 253, 0)
    store v+0, bits as i64
    store p+0, v as i64
    return v

@ocaml_lit_sized(bounce: i64, off: i64, kind: i64, n: i64) -> i64:
L_ENTRY:
    p = add bounce, off
    v = load p+0 as i64
    odd = and v, 1
    br odd -> L_MK, L_OK
L_OK:
    return v
L_MK:
    st = load bounce+16576 as i64
    v = call @ocaml_alloc_st(st, 2, 255, 0)
    store v+0, kind as i64
    store v+8, n as i64
    store p+0, v as i64
    return v

@ocaml_str_cat(a: i64, b: i64) -> i64:
L_ENTRY:
    la = call @ocaml_str_len(a)
    lb = call @ocaml_str_len(b)
    n = add la, lb
    s = call @ocaml_bytes_alloc(n)
    call @ocaml_copy_bytes(s, 0, a, 0, la)
    call @ocaml_copy_bytes(s, la, b, 0, lb)
    return s

@ocaml_str_copy(a: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(a)
    s = call @ocaml_bytes_alloc(n)
    call @ocaml_copy_bytes(s, 0, a, 0, n)
    return s

@ocaml_check_range(total: i64, off: i64, n: i64) -> i64:
L_ENTRY:
    a = slt off, 0
    br a -> L_BAD, L_1
L_1:
    b = slt n, 0
    br b -> L_BAD, L_2
L_2:
    e = add off, n
    c = sgt e, total
    br c -> L_BAD, L_OK
L_BAD:
    return 1
L_OK:
    return 0

@ocaml_str_sub(a: i64, off: i64, n: i64) -> i64:
L_ENTRY:
    total = call @ocaml_str_len(a)
    bad = call @ocaml_check_range(total, off, n)
    br bad -> L_BAD, L_OK
L_BAD:
    return 0
L_OK:
    s = call @ocaml_bytes_alloc(n)
    call @ocaml_copy_bytes(s, 0, a, off, n)
    return s

@ocaml_str_get(a: i64, i: i64) -> i64:
L_ENTRY:
    total = call @ocaml_str_len(a)
    bad = call @ocaml_check_range(total, i, 1)
    br bad -> L_BAD, L_OK
L_BAD:
    return -1
L_OK:
    p = add a, i
    v = load p+0 as u8
    return v

@ocaml_bytes_set(a: i64, i: i64, c: i64) -> i64:
L_ENTRY:
    total = call @ocaml_str_len(a)
    bad = call @ocaml_check_range(total, i, 1)
    br bad -> L_BAD, L_OK
L_BAD:
    return 1
L_OK:
    p = add a, i
    store p+0, c as u8
    return 0

@ocaml_bytes_make(n: i64, c: i64) -> i64:
L_ENTRY:
    s = call @ocaml_bytes_alloc(n)
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    p = add s, i
    store p+0, c as u8
    i = add i, 1
    jmp L_C
L_E:
    return s

@ocaml_bytes_fill(a: i64, off: i64, n: i64, c: i64) -> i64:
L_ENTRY:
    total = call @ocaml_str_len(a)
    bad = call @ocaml_check_range(total, off, n)
    br bad -> L_BAD, L_OK
L_BAD:
    return 1
L_OK:
    d = add a, off
    r = call @memset(&d, c, n)
    return 0

@ocaml_blit(src: i64, soff: i64, dst: i64, doff: i64, n: i64) -> i64:
L_ENTRY:
    ts = call @ocaml_str_len(src)
    bad = call @ocaml_check_range(ts, soff, n)
    br bad -> L_BAD, L_1
L_1:
    td = call @ocaml_str_len(dst)
    bad2 = call @ocaml_check_range(td, doff, n)
    br bad2 -> L_BAD, L_OK
L_BAD:
    return 1
L_OK:
    call @ocaml_copy_bytes(dst, doff, src, soff, n)
    return 0

@ocaml_char_of_int(n: i64) -> i64:
L_ENTRY:
    a = slt n, 0
    br a -> L_BAD, L_1
L_1:
    b = sgt n, 255
    br b -> L_BAD, L_OK
L_BAD:
    return -1
L_OK:
    return n


// Multi-byte little-endian access for the Bytes/String int16/32/64
// family (this target is little-endian, so _ne is the plain load and
// the vendored source byte-swaps for _be itself), plus the swap.
// Bounds live at the call site, because every word is a real answer
// here and no sentinel exists.
@ocaml_bytes_get_ne(s: i64, i: i64, n: i64) -> i64:
L_ENTRY:
    v = 0
    k = add n, 0
L_C:
    more = sgt k, 0
    br more -> L_B, L_E
L_B:
    k = sub k, 1
    sh = mul k, 8
    t = add i, k
    p = add s, t
    b = load p+0 as u8
    w = shl b, sh
    v = or v, w
    jmp L_C
L_E:
    return v

@ocaml_bytes_set_ne(s: i64, i: i64, v: i64, n: i64) -> void:
L_ENTRY:
    k = 0
L_C:
    more = slt k, n
    br more -> L_B, L_E
L_B:
    sh = mul k, 8
    w = lshr v, sh
    t = add i, k
    p = add s, t
    store p+0, w as u8
    k = add k, 1
    jmp L_C
L_E:
    return

@ocaml_bswap(v: i64, n: i64) -> i64:
L_ENTRY:
    r = 0
    k = 0
L_C:
    more = slt k, n
    br more -> L_B, L_E
L_B:
    sh = mul k, 8
    w = lshr v, sh
    b = and w, 255
    m = sub n, 1
    m2 = sub m, k
    sh2 = mul m2, 8
    w2 = shl b, sh2
    r = or r, w2
    k = add k, 1
    jmp L_C
L_E:
    return r

// Channels and Sys, the raw layer. Every OCaml decision -- the
// 65536-byte buffer, flush timing, End_of_file, Sys_error text --
// lives in the OCaml runtime unit the compiler builds first; what
// sits here is only what has to touch sa_std's shapes: descriptor
// strings, out slots, argv pairs, directory records. The exits
// were probed before they were trusted (komodo-evidence/io-sys-
// 2026-12-17), and the traps matter: sa_fs_file_read throws its
// byte count away, so channels read through sa_fd_read; the fs
// family eats bare fds as happily as handles, so a channel stores
// one bare fd; compressed status codes lose the errno, so every
// wrapper here reads sa_last_errno the moment a call fails and
// hands the real number up.
@ocaml_raw_tag(n: i64) -> i64:
L_ENTRY:
    a = mul n, 2
    r = add a, 1
    return r

@ocaml_raw_pair(a: i64, b: i64) -> i64:
L_ENTRY:
    p = call @ocaml_alloc(2, 0)
    store p+0, a as i64
    t = call @ocaml_raw_tag(b)
    store p+8, t as i64
    return p

@ocaml_raw_read(fd: i64, buf: i64, ofs: i64, n: i64) -> i64:
L_ENTRY:
    d = add buf, ofs
    thr_tok = call @ocaml_thr_release()
    r = call @sa_fd_read(fd, &d, n)
    thr_e = call @sa_last_errno()
    call @ocaml_thr_acquire(thr_tok)
    bad = slt r, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = add thr_e, 0
    r2 = sub 0, e
    return r2
L_OK:
    return r

@ocaml_raw_write(fd: i64, buf: i64, ofs: i64, n: i64) -> i64:
L_ENTRY:
    d = add buf, ofs
    thr_tok = call @ocaml_thr_release()
    r = call @sa_fd_write(fd, &d, n)
    thr_e = call @sa_last_errno()
    call @ocaml_thr_acquire(thr_tok)
    bad = slt r, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = add thr_e, 0
    r2 = sub 0, e
    return r2
L_OK:
    return r

@ocaml_raw_close(fd: i64) -> i64:
L_ENTRY:
    r = call @sa_fd_close(fd)
    bad = slt r, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    r2 = sub 0, e
    return r2
L_OK:
    return 0

// The one open worth using. sa_fs_file_open folds handle and error
// into one word and cannot spell excl or cloexec; open_options
// takes real mode bits and Linux custom flags, answers a status,
// and leaves the raw errno behind.
@ocaml_raw_open(path: i64, flags: i64, perm: i64, custom: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    out = stack_alloc 8
    store out+0, 0 as i64
    thr_tok = call @ocaml_thr_release()
    st = call @sa_std_fs_open_options(&path, n, flags, perm, custom, &out)
    thr_e = call @sa_last_errno()
    call @ocaml_thr_acquire(thr_tok)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = add thr_e, 0
    t = call @ocaml_raw_tag(-1)
    p = call @ocaml_raw_pair(t, e)
    !out
    return p
L_OK:
    h = load out+0 as i64
    fd = sub h, 1000000
    t = call @ocaml_raw_tag(fd)
    p = call @ocaml_raw_pair(t, 0)
    !out
    return p

// A failed seek answers position -1 with the errno, because stock
// compares the answer against the target and seeking to -1 fakes
// success that way. The OCaml side keeps the same comparison.
@ocaml_raw_seek(fd: i64, whence: i64, off: i64) -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, 0 as i64
    st = call @sa_std_fs_file_seek(fd, whence, off, &out)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    t = call @ocaml_raw_tag(-1)
    p = call @ocaml_raw_pair(t, e)
    !out
    return p
L_OK:
    pos = load out+0 as i64
    t = call @ocaml_raw_tag(pos)
    p = call @ocaml_raw_pair(t, 0)
    !out
    return p

@ocaml_raw_unlink(path: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    st = call @sa_std_fs_remove(&path, n)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    return e
L_OK:
    return 0

@ocaml_raw_rmdir(path: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    st = call @sa_fs_remove_dir(&path, n)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    return e
L_OK:
    return 0

@ocaml_raw_mkdir(path: i64, perm: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    st = call @sa_fs_create_dir_mode(&path, n, perm)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    return e
L_OK:
    return 0

@ocaml_raw_rename(src: i64, dst: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(src)
    m = call @ocaml_str_len(dst)
    st = call @sa_fs_rename(&src, n, &dst, m)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    return e
L_OK:
    return 0

@ocaml_raw_chdir(path: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    st = call @sa_env_set_current_dir(&path, n)
    return st

@ocaml_raw_exists(path: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    st = call @sa_std_fs_exists(&path, n)
    return st

// A sa_std string descriptor -- length at +0, bytes at +16 --
// copied into a real tag-252 block. Null becomes the empty string,
// which the OCaml side reads as failure where empty is impossible.
@ocaml_raw_desc(d: i64) -> i64:
L_ENTRY:
    missing = eq d, 0
    br missing -> L_NO, L_OK
L_NO:
    s = call @ocaml_bytes_alloc(0)
    return s
L_OK:
    len = load d+0 as i64
    s2 = call @ocaml_bytes_alloc(len)
    src = add d, 16
    call @ocaml_copy_bytes(s2, 0, src, 0, len)
    return s2

@ocaml_raw_getcwd() -> i64:
L_ENTRY:
    d = call @sa_env_current_dir()
    s = call @ocaml_raw_desc(d)
    return s

@ocaml_raw_exe() -> i64:
L_ENTRY:
    d = call @sa_env_current_exe()
    s = call @ocaml_raw_desc(d)
    return s

// uname(2) fields without forking: 0=sysname and 2=release come
// from the /proc files the kernel fills from the same utsname,
// 1=machine is the one architecture this backend emits, and every
// other kind or any failure answers the empty string, matching
// ococ's C stub. The trailing newline /proc adds is trimmed.
@ocaml_uname_field(kind: i64) -> i64:
L_ENTRY:
    is_machine = eq kind, 1
    br is_machine -> L_MACHINE, L_FILE
L_MACHINE:
    m = call @ocaml_str_of_const(&OCAML_UNAME_MACHINE, 6)
    return m
L_FILE:
    is_sys = eq kind, 0
    br is_sys -> L_SYS, L_REL_CHECK
L_SYS:
    path = call @ocaml_str_of_const(&OCAML_UNAME_OSTYPE, 23)
    plen = 23
    jmp L_OPEN
L_REL_CHECK:
    is_rel = eq kind, 2
    br is_rel -> L_REL, L_EMPTY
L_REL:
    path = call @ocaml_str_of_const(&OCAML_UNAME_OSRELEASE, 26)
    plen = 26
    jmp L_OPEN
L_OPEN:
    out = stack_alloc 8
    store out+0, 0 as i64
    thr_tok = call @ocaml_thr_release()
    st = call @sa_std_fs_open_options(&path, plen, 0, 0, 524288, &out)
    call @ocaml_thr_acquire(thr_tok)
    bad = ne st, 0
    br bad -> L_OPEN_BAD, L_READ
L_OPEN_BAD:
    !out
    jmp L_EMPTY
L_READ:
    h = load out+0 as i64
    !out
    fd = sub h, 1000000
    fr = call @ocaml_gc_shadow_push(1)
    buf = call @ocaml_bytes_alloc(256)
    store fr+0, buf as i64
    thr_tok2 = call @ocaml_thr_release()
    n = call @sa_fd_read(fd, &buf, 256)
    call @ocaml_thr_acquire(thr_tok2)
    closed = call @sa_fd_close(fd)
    got = sgt n, 0
    br got -> L_SCAN, L_EMPTY_FR
L_SCAN:
    i = 0
L_SCAN_C:
    more = slt i, n
    br more -> L_SCAN_B, L_CUT
L_SCAN_B:
    q = add buf, i
    b = load q+0 as u8
    is_nl = eq b, 10
    br is_nl -> L_CUT, L_SCAN_N
L_SCAN_N:
    is_nul = eq b, 0
    br is_nul -> L_CUT, L_SCAN_I
L_SCAN_I:
    i = add i, 1
    jmp L_SCAN_C
L_CUT:
    s = call @ocaml_bytes_alloc(i)
    buf2 = load fr+0 as i64
    call @ocaml_copy_bytes(s, 0, buf2, 0, i)
    call @ocaml_gc_shadow_restore(fr)
    return s
L_EMPTY_FR:
    call @ocaml_gc_shadow_restore(fr)
    jmp L_EMPTY
L_EMPTY:
    e = call @ocaml_bytes_alloc(0)
    return e

@ocaml_raw_cstr(p: i64) -> i64:
L_ENTRY:
    n = 0
L_C:
    q = add p, n
    b = load q+0 as u8
    more = ne b, 0
    br more -> L_B, L_E
L_B:
    n = add n, 1
    jmp L_C
L_E:
    s = call @ocaml_bytes_alloc(n)
    call @ocaml_copy_bytes(s, 0, p, 0, n)
    return s

// sys_argc and sys_argv are the bare startup arguments. The JSON
// family swallows empty arguments whole, probed, so Sys.argv is
// built here one C string at a time.
@ocaml_raw_argv() -> i64:
L_ENTRY:
    n = call @sys_argc()
    neg = slt n, 0
    br neg -> L_ZERO, L_OK
L_ZERO:
    n = 0
L_OK:
    fr = call @ocaml_gc_shadow_push(1)
    a = call @ocaml_alloc(n, 0)
    store fr+0, a as i64
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    p = call @sys_argv(i)
    s = call @ocaml_raw_cstr(p)
    off = mul i, 8
    q = add a, off
    store q+0, s as i64
    i = add i, 1
    jmp L_C
L_E:
    call @ocaml_gc_shadow_restore(fr)
    return a

// getdents64 underneath, dot and dotdot already skipped, order the
// directory's own. max is a hard cap that truncates silently, so
// it gets a number no real directory reaches. Names carry no NUL,
// which is why every one is copied by length.
@ocaml_raw_readdir(path: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    out = stack_alloc 8
    store out+0, 0 as i64
    thr_tok = call @ocaml_thr_release()
    st = call @sa_std_fs_read_dir_entries(&path, n, 1000000, &out)
    thr_e = call @sa_last_errno()
    call @ocaml_thr_acquire(thr_tok)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = add thr_e, 0
    fr = call @ocaml_gc_shadow_push(1)
    a0 = call @ocaml_alloc(0, 0)
    store fr+0, a0 as i64
    p0 = call @ocaml_raw_pair(a0, e)
    call @ocaml_gc_shadow_restore(fr)
    !out
    return p0
L_OK:
    h = load out+0 as i64
    count = call @sa_fs_dir_entries_len(h)
    fr = call @ocaml_gc_shadow_push(1)
    a = call @ocaml_alloc(count, 0)
    store fr+0, a as i64
    slot = stack_alloc 24
    i = 0
L_C:
    more = slt i, count
    br more -> L_B, L_E
L_B:
    p1 = add slot, 0
    p2 = add slot, 8
    p3 = add slot, 16
    st2 = call @sa_fs_dir_entries_entry(h, i, &p1, &p2, &p3)
    name = load slot+0 as i64
    len = load slot+8 as i64
    s = call @ocaml_bytes_alloc(len)
    call @ocaml_copy_bytes(s, 0, name, 0, len)
    off = mul i, 8
    q = add a, off
    store q+0, s as i64
    i = add i, 1
    jmp L_C
L_E:
    p = call @ocaml_raw_pair(a, 0)
    call @ocaml_gc_shadow_restore(fr)
    !slot
    !out
    return p

// Sys.command through spawn plus wait_raw, the only process route
// that does not deadlock: run and exec_capture pipe the child and
// then wait without draining, probed with 200000 bytes. The argv
// vector is (ptr, len) pairs; stdio is inherited whole. wait_raw
// matters because the decoded code cannot tell exit 143 from death
// by TERM, and stock answers 255 for every signal.
@ocaml_raw_command(cmd: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(cmd)
    av = stack_alloc 64
    store av+0, &OCAML_SH as i64
    store av+8, 2 as i64
    store av+16, &OCAML_SH_C as i64
    store av+24, 2 as i64
    store av+32, &OCAML_SH_DASH as i64
    store av+40, 2 as i64
    store av+48, cmd as i64
    store av+56, n as i64
    out = stack_alloc 16
    store out+0, 0 as i64
    store out+8, 0 as i64
    st = call @sa_std_process_spawn(&av, 4, &out)
    bad = ne st, 0
    br bad -> L_FAIL, L_OK
L_FAIL:
    !out
    !av
    return 32512
L_OK:
    h = load out+0 as i64
    slot = add out, 8
    thr_tok = call @ocaml_thr_release()
    st2 = call @sa_std_process_wait_raw(h, &slot)
    call @ocaml_thr_acquire(thr_tok)
    raw = load out+8 as i32
    !out
    !av
    return raw



// Unix, the raw layer. Same division as channels: every OCaml
// decision -- Unix_error shape, the cloexec registry, process
// bookkeeping, time zones, the socket state machine -- lives in
// stdlib/unix.ml, and what sits here only touches sa_std shapes
// that OCaml cannot spell: out slots, handle blocks whose first
// word is a bare fd, argv pair vectors, epoll event records, the
// raw struct stat at metadata handle+16. Every exit below was
// probed against backend 4f3e917 before it was trusted
// (test/unix_probes/, readings in the .out files), because three
// of the neighbours lie quietly: sa_fs_mkfifo issues chdir,
// read_link truncates at 512 bytes without saying so, and
// canonicalize hands a broken link back unchanged with status 0.
// The fs family writes sa_last_errno, so those wrappers return the
// real errno; the net and process families only compress to small
// status codes, so those wrappers return the status and the OCaml
// side maps it in context, openly, until bear's raw exits land.

// The stat family on bear's real exits (fc548aa): sa_stat follows
// links, sa_lstat does not, sa_fstat sees any descriptor at all, and
// all three fill the raw 144-byte kernel struct stat. The routes
// this replaces were honest but narrow -- stat went O_PATH,
// canonicalize, metadata, with a race between the calls, and fstat
// could only name a descriptor through /proc, so a pipe or a deleted
// file got a loud Failure instead of a record. kind: 0 lstat, 1 stat.
@ocaml_u_stat_block(m: i64) -> i64:
L_ENTRY:
    fr = call @ocaml_gc_shadow_push(1)
    a = call @ocaml_alloc(14, 0)
    store fr+0, a as i64
    v = load m+0 as i64
    t = call @ocaml_raw_tag(v)
    store a+0, t as i64
    v = load m+8 as i64
    t = call @ocaml_raw_tag(v)
    store a+8, t as i64
    v = load m+16 as i64
    t = call @ocaml_raw_tag(v)
    store a+16, t as i64
    v = load m+24 as i32
    t = call @ocaml_raw_tag(v)
    store a+24, t as i64
    v = load m+28 as i32
    t = call @ocaml_raw_tag(v)
    store a+32, t as i64
    v = load m+32 as i32
    t = call @ocaml_raw_tag(v)
    store a+40, t as i64
    v = load m+40 as i64
    t = call @ocaml_raw_tag(v)
    store a+48, t as i64
    v = load m+48 as i64
    t = call @ocaml_raw_tag(v)
    store a+56, t as i64
    v = load m+72 as i64
    t = call @ocaml_raw_tag(v)
    store a+64, t as i64
    v = load m+80 as i64
    t = call @ocaml_raw_tag(v)
    store a+72, t as i64
    v = load m+88 as i64
    t = call @ocaml_raw_tag(v)
    store a+80, t as i64
    v = load m+96 as i64
    t = call @ocaml_raw_tag(v)
    store a+88, t as i64
    v = load m+104 as i64
    t = call @ocaml_raw_tag(v)
    store a+96, t as i64
    v = load m+112 as i64
    t = call @ocaml_raw_tag(v)
    store a+104, t as i64
    call @ocaml_gc_shadow_restore(fr)
    return a

@ocaml_u_stat(kind: i64, path: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    out = stack_alloc 144
    isf = eq kind, 1
    br isf -> L_ST, L_LS
L_LS:
    r = call @sa_lstat(&path, n, &out)
    jmp L_CHK
L_ST:
    r = call @sa_stat(&path, n, &out)
L_CHK:
    bad = slt r, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = sub 0, r
    fr = call @ocaml_gc_shadow_push(1)
    a0 = call @ocaml_alloc(0, 0)
    store fr+0, a0 as i64
    p0 = call @ocaml_raw_pair(a0, e)
    call @ocaml_gc_shadow_restore(fr)
    !out
    return p0
L_OK:
    fr = call @ocaml_gc_shadow_push(1)
    a = call @ocaml_u_stat_block(out)
    store fr+0, a as i64
    p = call @ocaml_raw_pair(a, 0)
    call @ocaml_gc_shadow_restore(fr)
    !out
    return p

@ocaml_u_fstat(fd: i64) -> i64:
L_ENTRY:
    out = stack_alloc 144
    r = call @sa_fstat(fd, &out)
    bad = slt r, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = sub 0, r
    fr = call @ocaml_gc_shadow_push(1)
    a0 = call @ocaml_alloc(0, 0)
    store fr+0, a0 as i64
    p0 = call @ocaml_raw_pair(a0, e)
    call @ocaml_gc_shadow_restore(fr)
    !out
    return p0
L_OK:
    fr = call @ocaml_gc_shadow_push(1)
    a = call @ocaml_u_stat_block(out)
    store fr+0, a as i64
    p = call @ocaml_raw_pair(a, 0)
    call @ocaml_gc_shadow_restore(fr)
    !out
    return p

// Descriptor basics and permissions, bear's fc548aa batch. The exits
// answer 0 or the negated errno and these wrappers keep that shape,
// because unix.ml raises Unix_error in context and a compressed
// status code would only make it guess. mkfifo is the odd one: it
// lives in the fs family, which answers a status and writes
// sa_last_errno, so its wrapper translates to the same shape.
@ocaml_u_pipe(flags: i64) -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, -1 as i32
    store out+4, -1 as i32
    r = call @sa_pipe(&out, flags)
    a1 = load out+0 as i32
    a2 = load out+4 as i32
    a = call @ocaml_alloc(3, 0)
    t0 = call @ocaml_raw_tag(a1)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(a2)
    store a+8, t1 as i64
    t2 = call @ocaml_raw_tag(r)
    store a+16, t2 as i64
    !out
    return a

@ocaml_u_dup2(src: i64, dst: i64, flags: i64) -> i64:
L_ENTRY:
    r = call @sa_dup2(src, dst, flags)
    return r

@ocaml_u_fcntl(fd: i64, cmd: i64, arg: i64) -> i64:
L_ENTRY:
    r = call @sa_fcntl(fd, cmd, arg)
    return r

@ocaml_u_umask(mask: i64) -> i64:
L_ENTRY:
    r = call @sa_umask(mask)
    return r

@ocaml_u_access(path: i64, mode: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    r = call @sa_access(&path, n, mode)
    return r

@ocaml_u_fchmod(fd: i64, mode: i64) -> i64:
L_ENTRY:
    r = call @sa_fchmod(fd, mode)
    return r

@ocaml_u_mkfifo(path: i64, mode: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    st = call @sa_fs_mkfifo(&path, n, mode)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    z = eq e, 0
    br z -> L_E5, L_E
L_E5:
    e = 5
L_E:
    r = sub 0, e
    return r
L_OK:
    return 0

@ocaml_u_path_str(kind: i64, path: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    out = stack_alloc 8
    store out+0, 0 as i64
    isc = eq kind, 1
    br isc -> L_CAN, L_LNK
L_LNK:
    st = call @sa_std_fs_read_link(&path, n, &out)
    jmp L_CHK
L_CAN:
    st = call @sa_std_fs_canonicalize(&path, n, &out)
L_CHK:
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    fr = call @ocaml_gc_shadow_push(1)
    s0 = call @ocaml_bytes_alloc(0)
    store fr+0, s0 as i64
    p0 = call @ocaml_raw_pair(s0, e)
    call @ocaml_gc_shadow_restore(fr)
    !out
    return p0
L_OK:
    d = load out+0 as i64
    fr = call @ocaml_gc_shadow_push(1)
    s = call @ocaml_raw_desc(d)
    store fr+0, s as i64
    p = call @ocaml_raw_pair(s, 0)
    call @ocaml_gc_shadow_restore(fr)
    !out
    return p

@ocaml_u_link2(kind: i64, a: i64, b: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(a)
    m = call @ocaml_str_len(b)
    iss = eq kind, 1
    br iss -> L_SYM, L_HARD
L_HARD:
    st = call @sa_fs_hard_link(&a, n, &b, m)
    jmp L_CHK
L_SYM:
    st = call @sa_fs_symlink(&a, n, &b, m)
L_CHK:
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    return e
L_OK:
    return 0

@ocaml_u_chmod(path: i64, mode: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    r = call @sa_chmod(&path, n, mode)
    return r

@ocaml_u_chown(path: i64, uid: i64, gid: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    hu = sge uid, 0
    hg = sge gid, 0
    st = call @sa_fs_chown(&path, n, uid, gid, hu, hg)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    return e
L_OK:
    return 0

@ocaml_u_fchown(fd: i64, uid: i64, gid: i64) -> i64:
L_ENTRY:
    hu = sge uid, 0
    hg = sge gid, 0
    st = call @sa_fs_fchown(fd, uid, gid, hu, hg)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    return e
L_OK:
    return 0

@ocaml_u_set_times(path: i64, ams: i64, mms: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    st = call @sa_fs_set_times_ms(&path, n, ams, mms)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    return e
L_OK:
    return 0

@ocaml_u_ftruncate(fd: i64, size: i64) -> i64:
L_ENTRY:
    st = call @sa_fs_file_truncate(fd, size)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    return e
L_OK:
    return 0

@ocaml_u_fsync(fd: i64) -> i64:
L_ENTRY:
    thr_tok = call @ocaml_thr_release()
    st = call @sa_fs_file_sync(fd)
    thr_e = call @sa_last_errno()
    call @ocaml_thr_acquire(thr_tok)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = add thr_e, 0
    return e
L_OK:
    return 0

@ocaml_u_chroot(path: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(path)
    st = call @sa_fs_chroot(&path, n)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    return e
L_OK:
    return 0

@ocaml_u_dup(fd: i64) -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, 0 as i64
    st = call @sa_std_fd_dup_raw(fd, &out)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    e = call @sa_last_errno()
    z = eq e, 0
    br z -> L_E9, L_E
L_E9:
    e = 9
L_E:
    r = sub 0, e
    !out
    return r
L_OK:
    h = load out+0 as i64
    d = sub h, 1000000
    !out
    return d

@ocaml_u_isatty(fd: i64) -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, 0 as i64
    v = add fd, 1000000
    st = call @sa_std_fd_is_terminal(v, &out)
    t = load out+0 as i64
    !out
    return t

@ocaml_u_pair() -> i64:
L_ENTRY:
    out = stack_alloc 16
    store out+0, 0 as i64
    store out+8, 0 as i64
    o2 = add out, 8
    st = call @sa_std_net_unix_pair(&out, &o2)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    r = -1
    q = -1
    jmp L_MK
L_OK:
    b1 = load out+0 as i64
    r = load b1+0 as i64
    b2 = load out+8 as i64
    q = load b2+0 as i64
L_MK:
    a = call @ocaml_alloc(3, 0)
    t0 = call @ocaml_raw_tag(r)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(q)
    store a+8, t1 as i64
    t2 = call @ocaml_raw_tag(st)
    store a+16, t2 as i64
    !out
    return a

@ocaml_u_nonblock(fd: i64, on: i64) -> i64:
L_ENTRY:
    v = add fd, 1000000
    st = call @sa_std_net_tcp_stream_set_nonblocking(v, on)
    return st

@ocaml_u_shutdown(fd: i64, how: i64) -> i64:
L_ENTRY:
    v = add fd, 1000000
    st = call @sa_net_tcp_stream_shutdown(v, how)
    return st

@ocaml_u_sleep_ns(ns: i64) -> i64:
L_ENTRY:
    thr_tok = call @ocaml_thr_release()
    st = call @sa_time_sleep_ns(ns)
    call @ocaml_thr_acquire(thr_tok)
    return st

@ocaml_u_raw_leave(s: i64) -> i64:
L_ENTRY:
    st = call @sa_term_raw_leave(s)
    return st

@ocaml_u_now_ns() -> i64:
L_ENTRY:
    v = call @sa_time_unix_ns()
    return v

@ocaml_u_ids() -> i64:
L_ENTRY:
    a1 = call @sa_std_process_id()
    a2 = call @sa_std_process_parent_id()
    a3 = call @sa_std_process_user_id()
    a4 = call @sa_std_process_group_id()
    a = call @ocaml_alloc(4, 0)
    t0 = call @ocaml_raw_tag(a1)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(a2)
    store a+8, t1 as i64
    t2 = call @ocaml_raw_tag(a3)
    store a+16, t2 as i64
    t3 = call @ocaml_raw_tag(a4)
    store a+24, t3 as i64
    return a

@ocaml_u_raw_enter(fd: i64) -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, 0 as i64
    v = add fd, 1000000
    st = call @sa_term_raw_enter(v, &out)
    s = load out+0 as i64
    a = call @ocaml_alloc(2, 0)
    t0 = call @ocaml_raw_tag(s)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(st)
    store a+8, t1 as i64
    !out
    return a

// notty's one C stub, caml_notty_winsize, in its exact shape: the
// kernel's struct winsize packed as (col << 16) + ((row & 0x7fff)
// << 1), and 0 when the ioctl fails, which notty_unix.ml reads as
// None. The backend already had sa_term_winsize when the Unix
// section asked bear for a generic ioctl with TIOCGWINSZ riding
// along, so this half of that request is simply answered; termios
// is the half that remains. Probed on a pty set to 123x41 (status 0,
// row 41, col 123 on all three standard descriptors) and on pipes
// (status 8) and a bad descriptor (status 2), so any nonzero status
// is the failure the C stub collapses to 0. A pty nobody sized
// answers 0x0 successfully, packs to 0, and notty calls that None
// too, exactly as stock does.
@ocaml_notty_winsize(fd: i64) -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, 0 as i64
    v = add fd, 1000000
    st = call @sa_term_winsize(v, &out)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    !out
    return 0
L_OK:
    row = load out+0 as u16
    p = add out, 2
    col = load p+0 as u16
    !out
    a = shl col, 16
    m = and row, 32767
    b = shl m, 1
    r = add a, b
    return r

@ocaml_u_env_set(name: i64, val: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(name)
    m = call @ocaml_str_len(val)
    st = call @sa_env_set_var(&name, n, &val, m)
    return st

// Terminal restore on fatal signals (bear a9b027e). The backend
// copies the sequence (255-byte cap), saves stdin's termios and
// the owner pid at install, and its handler writes the sequence to
// stdout and restores termios only while active and in the owner
// process, then re-raises. Both exits answer 0 always; the
// wrappers pass that through and unix.ml ignores it, matching the
// C stubs, which return unit whatever sigaction did.
@ocaml_u_term_restore_install(seq: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(seq)
    st = call @sa_term_restore_install(&seq, n)
    return st

@ocaml_u_term_restore_set_active(active: i64) -> i64:
L_ENTRY:
    st = call @sa_term_restore_set_active(active)
    return st

@ocaml_u_env_unset(name: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(name)
    st = call @sa_env_remove_var(&name, n)
    return st

// spawn_command_ext is the process exit worth building on: the
// program is argv[0], the child sees arg0 when one is given, and
// cwd, process group and setsid are real (spawn2 probe). What it
// does not have is an environment or stdio parameters, so unix.ml
// redirects in the parent around the call and routes a changed
// environment through /usr/bin/env. The staging area for argv is
// about 7.9KB and unchecked, so unix.ml counts bytes and refuses
// before anything reaches here. The cap here is on the pair vector
// itself; a longer argv than the byte count allows cannot occur,
// but the guard keeps the stack slot honest if that ever changes.
@ocaml_u_spawn(argv: i64, arg0: i64, setsid: i64) -> i64:
L_ENTRY:
    hdr = sub argv, 8
    h = load hdr+0 as i64
    n = lshr h, 10
    big = sgt n, 512
    br big -> L_BIG, L_GO
L_BIG:
    z = 0
    zp = -1
    st = 7
    jmp L_MK
L_GO:
    av = stack_alloc 8192
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    off = mul i, 8
    q = add argv, off
    s = load q+0 as i64
    ln = call @ocaml_str_len(s)
    po = mul i, 16
    d = add av, po
    store d+0, s as i64
    store d+8, ln as i64
    i = add i, 1
    jmp L_C
L_E:
    out = stack_alloc 16
    store out+0, 0 as i64
    store out+8, 0 as i64
    an = call @ocaml_str_len(arg0)
    has = sgt an, 0
    st = call @sa_std_process_spawn_command_ext(&av, n, &av, 0, 0, &arg0, an, has, 0, 0, setsid, &out)
    bad = ne st, 0
    br bad -> L_FAIL, L_OK
L_FAIL:
    z = 0
    zp = -1
    !out
    !av
    jmp L_MK
L_OK:
    z = load out+0 as i64
    o2 = add out, 8
    st2 = call @sa_std_process_child_id(z, &o2)
    zp = load out+8 as i32
    !out
    !av
L_MK:
    a = call @ocaml_alloc(3, 0)
    t0 = call @ocaml_raw_tag(z)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(zp)
    store a+8, t1 as i64
    t2 = call @ocaml_raw_tag(st)
    store a+16, t2 as i64
    return a

// The pid-shaped process exits, bear's sa_unix family (ada3181,
// alarm and signal dispositions in dbd7e1a). Failures come back as
// the negated errno, which is why these wrappers can be this thin:
// there is no status code to map in context and no handle table to
// consult, so unix.ml raises the kernel's own name. The backend
// resets its own state in the child -- heap lock, thread globals,
// rand, errno, pending signals, FS -- and unix.ml's
// after_fork_child forgets the parent's children above this layer,
// but the scheduler between them is ours, and forgetting it hung
// every multithreaded fork child on a futex. So the reset sits
// here, in the exit itself, where Unix.fork and the fork underneath
// create_process both pass through it before any OCaml runs in the
// child; ocaml_thr_after_fork_child carries the reasoning.
//
// The caller holds the runtime lock, because this wrapper never
// releases it, so the heap, the collector's registries and every
// OCaml queue are at a consistent instant. What can still move is
// the scheduler's own lock: a thread returning from a system call
// takes it to enqueue itself, and forking inside that window would
// copy a queue mid-splice and a mutex locked by somebody else.
// Taking the OS lock across the fork is the atfork prepare step --
// threads coming back wait for the length of one fork, the parent
// hands the lock straight back, and the child zeroes it along with
// the condition. Nothing else needs preparing, because nobody else
// can be inside OCaml. The one lock we cannot take is the backend's
// heap lock, which has no exit; a thread caught mid-allocation in a
// blocking wrapper could still leave backend heap metadata torn in
// the child, and that one belongs to bear.
// setpgid, getpgid and getsid ride along in one wrapper
// even though 4.14.1's Unix has no surface for them, because the
// pty engine will want them and the exit costs nothing to carry.
@ocaml_u_fork() -> i64:
L_ENTRY:
    me = call @ocaml_thr_current()
    st = call @ocaml_gc_state()
    call @ocaml_thr_os_lock(st)
    r = call @sa_unix_fork()
    kid = eq r, 0
    br kid -> L_CHILD, L_PARENT
L_CHILD:
    z = call @ocaml_thr_after_fork_child(me)
    return 0
L_PARENT:
    call @ocaml_thr_os_unlock(st)
    return r

@ocaml_u_waitpid(pid: i64, opts: i64) -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, 0 as i64
    thr_tok = call @ocaml_thr_release()
    r = call @sa_unix_waitpid(pid, &out, opts)
    call @ocaml_thr_acquire(thr_tok)
    raw = load out+0 as i32
    a = call @ocaml_alloc(2, 0)
    t0 = call @ocaml_raw_tag(r)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(raw)
    store a+8, t1 as i64
    !out
    return a

@ocaml_u_kill(pid: i64, sg: i64) -> i64:
L_ENTRY:
    r = call @sa_unix_kill(pid, sg)
    return r

// op: 0 setsid  1 setpgid(pid, pgid)  2 getpgid(pid)  3 getsid(pid)
// A blocking lock is a blocking call, so the runtime lock drops
// around it like around a read.
@ocaml_u_lockf(fd: i64, cmd: i64, len: i64) -> i64:
L_ENTRY:
    thr_tok = call @ocaml_thr_release()
    r = call @sa_unix_lockf(fd, cmd, len)
    call @ocaml_thr_acquire(thr_tok)
    return r

@ocaml_u_session(op: i64, x: i64, y: i64) -> i64:
L_ENTRY:
    c0 = eq op, 0
    br c0 -> L_SID, L_N0
L_SID:
    r = call @sa_unix_setsid()
    return r
L_N0:
    c1 = eq op, 1
    br c1 -> L_SPG, L_N1
L_SPG:
    r = call @sa_unix_setpgid(x, y)
    return r
L_N1:
    c2 = eq op, 2
    br c2 -> L_GPG, L_GSID
L_GPG:
    r = call @sa_unix_getpgid(x)
    return r
L_GSID:
    r = call @sa_unix_getsid(x)
    return r

// Signal dispositions and the alarm clock. The pending-bit handler
// exit exists in the backend too, but nothing here watches a signal
// yet: delivering a handler needs a safe point the collector and the
// trampoline agree on, and that is its own section rather than a
// side effect of the fork family.
@ocaml_signal_disp(sg: i64, ign: i64) -> i64:
L_ENTRY:
    c = ne ign, 0
    br c -> L_IGN, L_DFL
L_IGN:
    r = call @sa_signal_ignore(sg)
    return r
L_DFL:
    r = call @sa_signal_default(sg)
    return r

@ocaml_u_alarm_ms(ms: i64) -> i64:
L_ENTRY:
    r = call @sa_alarm(ms)
    return r

// Exec in place, on the true execve now. The previous route ran
// through exec_command_ext, which worked but kept the original
// environ, folded every failure into 127 and staged argv in the
// same unchecked 7.9KB the spawn family suffers from -- so a forked
// child execing with ococ's full environment, secrets included, met
// a byte budget and put that environment on /usr/bin/env's command
// line where /proc could read it. sa_unix_execve takes argv and
// envp as pair vectors, answers the negated errno, and stages up to
// a megabyte, which deletes the budget, the wrappers and the
// guessing in one move. has_env 0 inherits, has_env 1 with an empty
// array is an empty environment, and the two are different programs.
// The caps here are on the vectors themselves, a thousand entries
// each; past that the answer is E2BIG, which is also what the kernel
// says about an argument list it will not carry.
@ocaml_u_execve(path: i64, argv: i64, env: i64, has_env: i64) -> i64:
L_ENTRY:
    hdr = sub argv, 8
    h = load hdr+0 as i64
    n = lshr h, 10
    big = sgt n, 1024
    br big -> L_BIG, L_GO
L_BIG:
    return -7
L_GO:
    av = stack_alloc 16384
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    off = mul i, 8
    q = add argv, off
    str = load q+0 as i64
    ln = call @ocaml_str_len(str)
    po = mul i, 16
    d = add av, po
    store d+0, str as i64
    store d+8, ln as i64
    i = add i, 1
    jmp L_C
L_E:
    ev = 0
    m = 0
    have = ne has_env, 0
    br have -> L_ENV, L_CALL
L_ENV:
    hdr2 = sub env, 8
    h2 = load hdr2+0 as i64
    m = lshr h2, 10
    big2 = sgt m, 1024
    br big2 -> L_BIG2, L_EV
L_BIG2:
    !av
    return -7
L_EV:
    ev = stack_alloc 16384
    i = 0
L_EC:
    more = slt i, m
    br more -> L_EB, L_CALL
L_EB:
    off = mul i, 8
    q = add env, off
    str = load q+0 as i64
    ln = call @ocaml_str_len(str)
    po = mul i, 16
    d = add ev, po
    store d+0, str as i64
    store d+8, ln as i64
    i = add i, 1
    jmp L_EC
L_CALL:
    pn = call @ocaml_str_len(path)
    r = call @sa_unix_execve(&path, pn, &av, n, &ev, m)
    return r

// PTY, as far as the backend lets it go today. sa_pty_spawn_cwd
// (bear 3ead3ad) is a real forkpty shape -- controlling terminal,
// the child in its own session, chdiring to the requested cwd
// before exec (an empty cwd, length 0, inherits; a bad one exits
// 127 in the child, so the parent never moves), with the winsize
// it was asked for, echo and exit status
// all probed in test/unix_probes/pty.out -- but the handle it returns
// is a registry number, not the master descriptor, and that one fact
// is what keeps ococ's pty engine out of reach: lib/pty.ml sets the
// master nonblocking, selects on it, reads and writes it as a
// Unix.file_descr and closes it. These prims expose the handle layer
// exactly as it is, status codes and all, so the shape is ready and
// smoked; when bear exports the master fd (it sits at +8 in his
// handle entry), only the mapping above this layer changes. Known
// readings to keep: the child inherits the original environ and
// every open descriptor, pty_read folds EIO and EINTR into a zero
// read, and winsize writes u16s into slots it does not clear first.
@ocaml_pty_spawn(file: i64, argv: i64, cols: i64, rows: i64, cwd: i64) -> i64:
L_ENTRY:
    hdr = sub argv, 8
    h = load hdr+0 as i64
    n = lshr h, 10
    av = stack_alloc 8192
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    off = mul i, 8
    q = add argv, off
    str = load q+0 as i64
    ln = call @ocaml_str_len(str)
    po = mul i, 16
    d = add av, po
    store d+0, str as i64
    store d+8, ln as i64
    i = add i, 1
    jmp L_C
L_E:
    out = stack_alloc 32
    store out+0, 0 as i64
    store out+8, 0 as i64
    fn = call @ocaml_str_len(file)
    cn = call @ocaml_str_len(cwd)
    st = call @sa_pty_spawn_cwd(&file, fn, &av, n, cols, rows, &cwd, cn, &out)
    hd = load out+0 as i64
    o2 = add out, 8
    st2 = call @sa_pty_pid(hd, &o2)
    pid = load out+8 as i64
    bad = ne st, 0
    br bad -> L_Z, L_MK
L_Z:
    pid = -1
    hd = -1
L_MK:
    a = call @ocaml_alloc(3, 0)
    t0 = call @ocaml_raw_tag(st)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(hd)
    store a+8, t1 as i64
    t2 = call @ocaml_raw_tag(pid)
    store a+16, t2 as i64
    !out
    !av
    return a

@ocaml_pty_read(h: i64, buf: i64, ofs: i64, n: i64) -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, 0 as i64
    d = add buf, ofs
    thr_tok = call @ocaml_thr_release()
    st = call @sa_pty_read(h, &d, n, &out)
    call @ocaml_thr_acquire(thr_tok)
    got = load out+0 as i64
    a = call @ocaml_alloc(2, 0)
    t0 = call @ocaml_raw_tag(st)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(got)
    store a+8, t1 as i64
    !out
    return a

@ocaml_pty_write(h: i64, buf: i64, ofs: i64, n: i64) -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, 0 as i64
    d = add buf, ofs
    thr_tok = call @ocaml_thr_release()
    st = call @sa_pty_write(h, &d, n, &out)
    call @ocaml_thr_acquire(thr_tok)
    got = load out+0 as i64
    a = call @ocaml_alloc(2, 0)
    t0 = call @ocaml_raw_tag(st)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(got)
    store a+8, t1 as i64
    !out
    return a

// op: 0 poll(timeout_ms) 1 resize(cols,rows) 2 winsize 3 try_wait
//     4 kill(sig) 5 close. Answers [|status; x; y|].
@ocaml_pty_op(op: i64, h: i64, x: i64, y: i64) -> i64:
L_ENTRY:
    out = stack_alloc 32
    store out+0, 0 as i64
    store out+8, 0 as i64
    o2 = add out, 8
    a1 = 0
    a2 = 0
    c0 = eq op, 0
    br c0 -> L_POLL, L_N0
L_POLL:
    thr_tok = call @ocaml_thr_release()
    st = call @sa_pty_poll(h, x, &out)
    call @ocaml_thr_acquire(thr_tok)
    a1 = load out+0 as i64
    jmp L_MK
L_N0:
    c1 = eq op, 1
    br c1 -> L_RSZ, L_N1
L_RSZ:
    st = call @sa_pty_resize(h, x, y)
    jmp L_MK
L_N1:
    c2 = eq op, 2
    br c2 -> L_WIN, L_N2
L_WIN:
    st = call @sa_pty_winsize(h, &out, &o2)
    a1 = load out+0 as u16
    a2 = load out+8 as u16
    jmp L_MK
L_N2:
    c3 = eq op, 3
    br c3 -> L_TW, L_N3
L_TW:
    st = call @sa_pty_try_wait(h, &out, &o2)
    a1 = load out+0 as i64
    a2 = load out+8 as i64
    jmp L_MK
L_N3:
    c4 = eq op, 4
    br c4 -> L_KILL, L_CLOSE
L_KILL:
    st = call @sa_pty_kill(h, x)
    jmp L_MK
L_CLOSE:
    st = call @sa_pty_close(h)
L_MK:
    a = call @ocaml_alloc(3, 0)
    t0 = call @ocaml_raw_tag(st)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(a1)
    store a+8, t1 as i64
    t2 = call @ocaml_raw_tag(a2)
    store a+16, t2 as i64
    !out
    return a

// select through epoll, which the probe showed is the honest
// route: the timeout is accurate, a bad fd answers status 2, and
// the files epoll refuses (regular, directory, /dev/null) answer
// 6, which is exactly the set stock select calls ready at once.
// unix.ml owns that reading; here each fd gets its event mask, or
// the negated ctl status, in the order it arrived. EINTR never
// surfaces because the backend folds it into zero events.
@ocaml_u_epoll(fds: i64, wants: i64, tms: i64) -> i64:
L_ENTRY:
    hdr = sub fds, 8
    h = load hdr+0 as i64
    n = lshr h, 10
    fr = call @ocaml_gc_shadow_push(1)
    a = call @ocaml_alloc(n, 0)
    store fr+0, a as i64
    i = 0
L_Z:
    more = slt i, n
    br more -> L_ZB, L_ZE
L_ZB:
    off = mul i, 8
    q = add a, off
    store q+0, 1 as i64
    i = add i, 1
    jmp L_Z
L_ZE:
    out = stack_alloc 16
    store out+0, 0 as i64
    store out+8, 0 as i64
    st = call @sa_term_epoll_create(524288, &out)
    bad = ne st, 0
    br bad -> L_RET, L_EP
L_EP:
    ep = load out+0 as i64
    i = 0
    live = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    off = mul i, 8
    q = add fds, off
    tv = load q+0 as i64
    fd = ashr tv, 1
    q2 = add wants, off
    tw = load q2+0 as i64
    want = ashr tw, 1
    v = add fd, 1000000
    st = call @sa_term_epoll_ctl(ep, 1, v, want, i)
    z = eq st, 0
    br z -> L_LIVE, L_DEAD
L_LIVE:
    live = add live, 1
    jmp L_NX
L_DEAD:
    neg = sub 0, st
    t = call @ocaml_raw_tag(neg)
    q3 = add a, off
    store q3+0, t as i64
L_NX:
    i = add i, 1
    jmp L_C
L_E:
    any = sgt live, 0
    br any -> L_WAIT, L_CLOSE
L_WAIT:
    ev = stack_alloc 8192
    o2 = add out, 8
    mx = 512
    lt = slt n, 512
    br lt -> L_MN, L_MX
L_MN:
    mx = add n, 0
L_MX:
    thr_tok = call @ocaml_thr_release()
    st = call @sa_term_epoll_wait(ep, &ev, mx, tms, &o2)
    call @ocaml_thr_acquire(thr_tok)
    cnt = load out+8 as i64
    i = 0
L_W:
    more = slt i, cnt
    br more -> L_WB, L_WE
L_WB:
    off = mul i, 16
    q = add ev, off
    mask = load q+0 as i32
    idx = load q+8 as i64
    t = call @ocaml_raw_tag(mask)
    o3 = mul idx, 8
    d = add a, o3
    store d+0, t as i64
    i = add i, 1
    jmp L_W
L_WE:
    !ev
L_CLOSE:
    st = call @sa_term_epoll_close(ep)
L_RET:
    call @ocaml_gc_shadow_restore(fr)
    !out
    return a

// The socket exits are high-level and combined -- tcp_listen is
// socket, SO_REUSEADDR, bind and listen in one breath, and
// raw_socket refuses SOCK_STREAM outright -- so unix.ml keeps a
// small state machine and materializes the real fd at bind or
// connect time. Errors here are compressed statuses with no
// errno: EADDRINUSE and ECONNREFUSED both arrive as 6, probed.
// That loss is the strongest argument in the bear note for raw
// socket/bind/listen/accept/connect exits with sa_last_errno.
@ocaml_u_tcp_listen(host: i64, port: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(host)
    out = stack_alloc 16
    store out+0, 0 as i64
    store out+8, 0 as i64
    o2 = add out, 8
    st = call @sa_std_net_tcp_listen(&host, n, port, &out, &o2)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    fd = -1
    bp = 0
    jmp L_MK
L_OK:
    b = load out+0 as i64
    fd = load b+0 as i64
    bp = load out+8 as i32
L_MK:
    a = call @ocaml_alloc(3, 0)
    t0 = call @ocaml_raw_tag(fd)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(bp)
    store a+8, t1 as i64
    t2 = call @ocaml_raw_tag(st)
    store a+16, t2 as i64
    !out
    return a

@ocaml_u_tcp_connect(host: i64, port: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(host)
    out = stack_alloc 16
    store out+0, 0 as i64
    thr_tok = call @ocaml_thr_release()
    st = call @sa_std_net_tcp_connect(&host, n, port, &out)
    call @ocaml_thr_acquire(thr_tok)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    fd = -1
    jmp L_MK
L_OK:
    b = load out+0 as i64
    fd = load b+0 as i64
L_MK:
    a = call @ocaml_alloc(2, 0)
    t0 = call @ocaml_raw_tag(fd)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(st)
    store a+8, t1 as i64
    !out
    return a

@ocaml_u_unix_listen(host: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(host)
    out = stack_alloc 16
    store out+0, 0 as i64
    st = call @sa_std_net_unix_listen(&host, n, &out)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    fd = -1
    jmp L_MK
L_OK:
    b = load out+0 as i64
    fd = load b+0 as i64
L_MK:
    a = call @ocaml_alloc(2, 0)
    t0 = call @ocaml_raw_tag(fd)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(st)
    store a+8, t1 as i64
    !out
    return a

@ocaml_u_unix_connect(host: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(host)
    out = stack_alloc 16
    store out+0, 0 as i64
    thr_tok = call @ocaml_thr_release()
    st = call @sa_std_net_unix_connect(&host, n, &out)
    call @ocaml_thr_acquire(thr_tok)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    fd = -1
    jmp L_MK
L_OK:
    b = load out+0 as i64
    fd = load b+0 as i64
L_MK:
    a = call @ocaml_alloc(2, 0)
    t0 = call @ocaml_raw_tag(fd)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(st)
    store a+8, t1 as i64
    !out
    return a

@ocaml_u_accept(kind: i64, fd: i64) -> i64:
L_ENTRY:
    out = stack_alloc 16
    store out+0, 0 as i64
    store out+8, 0 as i64
    o2 = add out, 8
    v = add fd, 1000000
    isu = eq kind, 1
    thr_tok = call @ocaml_thr_release()
    br isu -> L_UN, L_TCP
L_TCP:
    st = call @sa_std_net_tcp_accept_addr(v, &out, &o2)
    jmp L_CHK
L_UN:
    st = call @sa_std_net_unix_accept(v, &out)
L_CHK:
    call @ocaml_thr_acquire(thr_tok)
    fr = call @ocaml_gc_shadow_push(2)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    cfd = -1
    peer = call @ocaml_bytes_alloc(0)
    store fr+8, peer as i64
    jmp L_MK
L_OK:
    b = load out+0 as i64
    cfd = load b+0 as i64
    ad = load out+8 as i64
    z = eq ad, 0
    br z -> L_NP, L_FP
L_NP:
    peer = call @ocaml_bytes_alloc(0)
    store fr+8, peer as i64
    jmp L_MK
L_FP:
    buf = stack_alloc 128
    sl = stack_alloc 8
    store sl+0, 0 as i64
    st2 = call @sa_std_net_addr_format(ad, &buf, 128, &sl)
    ln = load sl+0 as i64
    peer = call @ocaml_bytes_alloc(ln)
    store fr+8, peer as i64
    call @ocaml_copy_bytes(peer, 0, buf, 0, ln)
    !sl
    !buf
L_MK:
    a = call @ocaml_alloc(2, 0)
    t0 = call @ocaml_raw_tag(cfd)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(st)
    store a+8, t1 as i64
    store fr+0, a as i64
    p = call @ocaml_alloc(2, 0)
    store p+0, a as i64
    peer2 = load fr+8 as i64
    store p+8, peer2 as i64
    call @ocaml_gc_shadow_restore(fr)
    !out
    return p

@ocaml_u_peek(fd: i64, buf: i64, ofs: i64, n: i64) -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, 0 as i64
    v = add fd, 1000000
    d = add buf, ofs
    thr_tok = call @ocaml_thr_release()
    st = call @sa_std_net_tcp_stream_peek(v, &d, n, &out)
    call @ocaml_thr_acquire(thr_tok)
    bad = ne st, 0
    br bad -> L_ERR, L_OK
L_ERR:
    r = add 1000, st
    r2 = sub 0, r
    !out
    return r2
L_OK:
    r = load out+0 as i64
    !out
    return r

@ocaml_u_sockopt_int(set: i64, fd: i64, level: i64, opt: i64, val: i64) -> i64:
L_ENTRY:
    out = stack_alloc 8
    store out+0, 0 as i64
    v = add fd, 1000000
    iss = ne set, 0
    br iss -> L_SET, L_GET
L_SET:
    st = call @sa_std_net_socket_setsockopt_int(v, level, opt, val)
    got = val
    jmp L_MK
L_GET:
    st = call @sa_std_net_socket_getsockopt_int(v, level, opt, &out)
    got = load out+0 as i32
L_MK:
    a = call @ocaml_alloc(2, 0)
    t0 = call @ocaml_raw_tag(st)
    store a+0, t0 as i64
    t1 = call @ocaml_raw_tag(got)
    store a+8, t1 as i64
    !out
    return a

@ocaml_u_sockopt_time(fd: i64, opt: i64, sec: i64, usec: i64) -> i64:
L_ENTRY:
    tv = stack_alloc 16
    store tv+0, sec as i64
    store tv+8, usec as i64
    v = add fd, 1000000
    st = call @sa_std_net_socket_setsockopt(v, 1, opt, &tv, 16)
    !tv
    return st

// DNS through the backend resolver, which reads /etc/hosts and
// speaks to the nameserver itself. The probe's wildcard resolver
// answered even nosuch.invalid.example, so failure shape still
// wants a differential run; what is pinned here is only that each
// address formats as "a.b.c.d:port" or "[v6]:port", and unix.ml
// parses that back rather than trusting handle offsets.
@ocaml_u_resolve(host: i64, port: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(host)
    out = stack_alloc 32
    store out+0, 0 as i64
    thr_tok = call @ocaml_thr_release()
    st = call @sa_std_net_to_socket_addr_list(&host, n, port, &out)
    call @ocaml_thr_acquire(thr_tok)
    fr = call @ocaml_gc_shadow_push(1)
    a = call @ocaml_alloc(64, 0)
    store fr+0, a as i64
    cnt = 0
    bad = ne st, 0
    br bad -> L_DONE, L_GO
L_GO:
    lst = load out+0 as i64
    buf = stack_alloc 128
L_C:
    more = slt cnt, 64
    br more -> L_B, L_E
L_B:
    o2 = add out, 8
    o3 = add out, 16
    store out+8, 0 as i64
    store out+16, 0 as i64
    st2 = call @sa_std_net_addr_list_next(lst, &o2, &o3)
    ok = load out+8 as i64
    z = eq ok, 0
    br z -> L_E, L_HAVE
L_HAVE:
    ad = load out+16 as i64
    o4 = add out, 24
    store out+24, 0 as i64
    st3 = call @sa_std_net_addr_format(ad, &buf, 128, &o4)
    ln = load out+24 as i64
    s = call @ocaml_bytes_alloc(ln)
    call @ocaml_copy_bytes(s, 0, buf, 0, ln)
    off = mul cnt, 8
    q = add a, off
    store q+0, s as i64
    cnt = add cnt, 1
    jmp L_C
L_E:
    !buf
L_DONE:
    p = call @ocaml_raw_pair(a, cnt)
    call @ocaml_gc_shadow_restore(fr)
    !out
    return p


// Lexicographic over unsigned bytes, then length, which is what
// caml_compare does for tag 252. A string is never compared field by
// field, because its words are bytes and padding, not values.
@ocaml_str_compare(a: i64, b: i64) -> i64:
L_ENTRY:
    la = call @ocaml_str_len(a)
    lb = call @ocaml_str_len(b)
    smaller = slt la, lb
    br smaller -> L_NA, L_NB
L_NA:
    n = add la, 0
    jmp L_0
L_NB:
    n = add lb, 0
L_0:
    c = call @memcmp(&a, &b, n)
    nz = ne c, 0
    br nz -> L_C, L_TAIL
L_C:
    lt = slt c, 0
    br lt -> L_LT, L_GT
L_TAIL:
    lt2 = slt la, lb
    br lt2 -> L_LT, L_GE
L_GE:
    gt = sgt la, lb
    br gt -> L_GT, L_EQ
L_LT:
    return -1
L_GT:
    return 1
L_EQ:
    return 0


// Ordinary arrays, the real 4.14.1 shape probed with Obj: tag 0,
// the length is the header wosize, elements sit from offset 0. A
// float array is tag 254 with unboxed doubles and never reaches
// here, because the frontend refuses a known float array by name
// and no float can be built to smuggle one in through a polymorphic
// function. Every path that makes an empty array returns the one
// shared [||] in the buffer at +176, because stock says all of
// those results are physically equal. Bounds failures return a
// sentinel and the call site raises, as with strings.
@ocaml_array_len(a: i64) -> i64:
L_ENTRY:
    hdr = load a-8 as i64
    n = lshr hdr, 10
    return n

// Sys.max_array_length on 64-bit 4.14.1 is 18014398509481983,
// probed; beyond it stock Array.make raises Invalid_argument, and
// the sentinel here lets the call site say exactly that. Lengths
// inside the limit can still exhaust the 16MB arena, which is the
// known heap debt, not an array semantics choice.
@ocaml_array_make(n: i64, v: i64, bounce: i64) -> i64:
L_ENTRY:
    neg = slt n, 0
    br neg -> L_BAD, L_1
L_1:
    big = sgt n, 18014398509481983
    br big -> L_BAD, L_2
L_2:
    zero = eq n, 0
    br zero -> L_EMPTY, L_OK
L_BAD:
    return 0
L_EMPTY:
    e = load bounce+176 as i64
    return e
L_OK:
    tag = 0
    w = add v, 0
    imm = and v, 1
    br imm -> L_ALLOC, L_CHK
L_CHK:
    t = call @ocaml_block_tag(v)
    isf = eq t, 253
    br isf -> L_FLOAT, L_ALLOC
L_FLOAT:
    tag = 254
    w = load v+0 as i64
L_ALLOC:
    a = call @ocaml_alloc(n, tag)
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    off = mul i, 8
    p = add a, off
    store p+0, w as i64
    i = add i, 1
    jmp L_C
L_E:
    return a

// Word copy that survives overlap in both directions, the way
// caml_array_blit behaves when source and destination are one array.
@ocaml_array_copy_words(dst: i64, doff: i64, src: i64, soff: i64, n: i64) -> void:
L_ENTRY:
    db = mul doff, 8
    d = add dst, db
    sb = mul soff, 8
    s = add src, sb
    gt = sgt d, s
    br gt -> L_BACK, L_FWD0
L_FWD0:
    i = 0
L_FWD:
    more = slt i, n
    br more -> L_FB, L_DONE
L_FB:
    off = mul i, 8
    sp = add s, off
    v = load sp+0 as i64
    dp = add d, off
    store dp+0, v as i64
    i = add i, 1
    jmp L_FWD
L_BACK:
    i = add n, 0
L_BCOND:
    more = sgt i, 0
    br more -> L_BB, L_DONE
L_BB:
    i = sub i, 1
    off = mul i, 8
    sp = add s, off
    v = load sp+0 as i64
    dp = add d, off
    store dp+0, v as i64
    jmp L_BCOND
L_DONE:
    return

@ocaml_array_sub(a: i64, off: i64, n: i64, bounce: i64) -> i64:
L_ENTRY:
    zero = eq n, 0
    br zero -> L_EMPTY, L_OK
L_EMPTY:
    e = load bounce+176 as i64
    return e
L_OK:
    t = call @ocaml_block_tag(a)
    r = call @ocaml_alloc(n, t)
    call @ocaml_array_copy_words(r, 0, a, off, n)
    return r

@ocaml_array_sub_checked(a: i64, off: i64, n: i64, bounce: i64) -> i64:
L_ENTRY:
    total = call @ocaml_array_len(a)
    bad = call @ocaml_check_range(total, off, n)
    br bad -> L_BAD, L_OK
L_BAD:
    return 0
L_OK:
    r = call @ocaml_array_sub(a, off, n, bounce)
    return r

@ocaml_array_fill(a: i64, off: i64, n: i64, v: i64) -> i64:
L_ENTRY:
    total = call @ocaml_array_len(a)
    bad = call @ocaml_check_range(total, off, n)
    br bad -> L_BAD, L_OK
L_BAD:
    return 1
L_OK:
    w = add v, 0
    t = call @ocaml_block_tag(a)
    isf = eq t, 254
    br isf -> L_UNBOX, L_GO
L_UNBOX:
    w = load v+0 as i64
L_GO:
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    t = add off, i
    bo = mul t, 8
    p = add a, bo
    store p+0, w as i64
    i = add i, 1
    jmp L_C
L_E:
    return 0

@ocaml_array_blit(src: i64, soff: i64, dst: i64, doff: i64, n: i64) -> i64:
L_ENTRY:
    ts = call @ocaml_array_len(src)
    bad = call @ocaml_check_range(ts, soff, n)
    br bad -> L_BAD, L_1
L_1:
    td = call @ocaml_array_len(dst)
    bad2 = call @ocaml_check_range(td, doff, n)
    br bad2 -> L_BAD, L_OK
L_BAD:
    return 1
L_OK:
    call @ocaml_array_copy_words(dst, doff, src, soff, n)
    return 0

// Stock append copies even when one side is empty, so a plain
// allocate-and-copy is already exact, with the shared empty array
// for the both-empty case.
@ocaml_array_append(a: i64, b: i64, bounce: i64) -> i64:
L_ENTRY:
    la = call @ocaml_array_len(a)
    lb = call @ocaml_array_len(b)
    n = add la, lb
    zero = eq n, 0
    br zero -> L_EMPTY, L_OK
L_EMPTY:
    e = load bounce+176 as i64
    return e
L_OK:
    t = call @ocaml_block_tag(a)
    za = eq la, 0
    br za -> L_TB, L_ALLOC
L_TB:
    t = call @ocaml_block_tag(b)
L_ALLOC:
    r = call @ocaml_alloc(n, t)
    call @ocaml_array_copy_words(r, 0, a, 0, la)
    call @ocaml_array_copy_words(r, la, b, 0, lb)
    return r

// Concat walks the list twice: once for the total, once to copy.
// The empty list and a list of empties both give the shared [||],
// and a single array still gets copied, all probed.
@ocaml_array_concat(l0: i64, bounce: i64) -> i64:
L_ENTRY:
    total = 0
    tag = 0
    l = add l0, 0
L_COUNT:
    imm = and l, 1
    br imm -> L_MADE, L_ONE
L_ONE:
    a = load l+0 as i64
    n = call @ocaml_array_len(a)
    nz = sgt n, 0
    br nz -> L_TAG, L_ADD
L_TAG:
    tag = call @ocaml_block_tag(a)
L_ADD:
    total = add total, n
    l = load l+8 as i64
    jmp L_COUNT
L_MADE:
    zero = eq total, 0
    br zero -> L_EMPTY, L_OK
L_EMPTY:
    e = load bounce+176 as i64
    return e
L_OK:
    r = call @ocaml_alloc(total, tag)
    pos = 0
    l = add l0, 0
L_COPY:
    imm2 = and l, 1
    br imm2 -> L_DONE, L_STEP
L_STEP:
    a2 = load l+0 as i64
    n2 = call @ocaml_array_len(a2)
    call @ocaml_array_copy_words(r, pos, a2, 0, n2)
    pos = add pos, n2
    l = load l+8 as i64
    jmp L_COPY
L_DONE:
    return r

// The installed array.ml shape: rows are created one by one, so
// they never share, zero rows succeed even with a negative width
// because the row loop never runs, and a bad dimension that does
// run fails as Array.make.
@ocaml_array_matrix(sx: i64, sy: i64, v: i64, bounce: i64) -> i64:
L_ENTRY:
    fr = call @ocaml_gc_shadow_push(2)
    store fr+0, v as i64
    e = load bounce+176 as i64
    res = call @ocaml_array_make(sx, e, bounce)
    store fr+8, res as i64
    bad = eq res, 0
    br bad -> L_BAD, L_ROWS
L_BAD:
    call @ocaml_gc_shadow_restore(fr)
    return 0
L_ROWS:
    i = 0
L_C:
    more = slt i, sx
    br more -> L_B, L_E
L_B:
    row = call @ocaml_array_make(sy, v, bounce)
    badrow = eq row, 0
    br badrow -> L_BAD, L_STORE
L_STORE:
    off = mul i, 8
    p = add res, off
    store p+0, row as i64
    i = add i, 1
    jmp L_C
L_E:
    call @ocaml_gc_shadow_restore(fr)
    return res


// Closures are tag-247 blocks: code, closinfo, a block of arguments
// supplied so far, then captures. SA names a function as a value
// only through a @const vtable; emit_closure writes the address-of
// and the one load out at the site, because a helper whose whole
// body was that load cost a call per closure built. A closure with
// nothing supplied names the shared empty array at bounce+176, and
// the loop below is why that is safe: it reads a supplied block's
// header and copies out of it, and it never stores into one.

// The whole block starts as immediate 1s. It used to keep arena
// garbage in most words, which was fine while nothing scanned it;
// now the collector reads the global slots and the argument area,
// and garbage there would be roots nobody chose. Registering the
// buffer in GC state before the empty-array allocation is what
// keeps the buffer itself alive across that allocation.
//
// The shared buffer main allocates once: bounce flag, closure,
// count, exception pending flag and value, the identifier counter,
// the builtin exception identifiers, 1024 words of headroom, then
// 1024 argument words. The headroom lets the trampoline prepend
// earlier arguments in place, and it starts after the exception
// state so prepending can never overwrite a pending exception.
// The identifier counter at +40 starts at 6, past every fixed
// nonnegative builtin number (Exit 0, Sys.Break 1,
// CamlinternalLazy.Undefined 2, Fun.Finally_raised 5), so
// Printexc.exn_slot_id never hands two constructors one number.
@ocaml_make_bounce() -> i64:
L_ENTRY:
    p = call @ocaml_alloc(2073, 0)
    st = call @ocaml_gc_state()
    store st+24, p as i64
    hdr = load p-8 as i64
    words = lshr hdr, 10
    i = 0
L_FILL:
    more = slt i, words
    br more -> L_FB, L_SET
L_FB:
    off = mul i, 8
    q = add p, off
    store q+0, 1 as i64
    i = add i, 1
    jmp L_FILL
L_SET:
    store p+0, 0 as i64
    store p+16, 0 as i64
    store p+24, 0 as i64
    store p+40, 6 as i64
    store p+16568, 20000 as i64
    store p+16576, st as i64
    thr = call @ocaml_thr_ensure()
    e = call @ocaml_alloc(0, 0)
    store p+176, e as i64
    return p

@ocaml_copy_words(dst: i64, src: i64, n: i64) -> void:
L_ENTRY:
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    off = mul i, 8
    sp = add src, off
    v = load sp+0 as i64
    dp = add dst, off
    store dp+0, v as i64
    i = add i, 1
    jmp L_C
L_E:
    return

// One loop for under-, exact and over-application, and the
// trampoline for tail calls. A code entry that bounces has written
// its next closure and arguments into the buffer and set the flag;
// this loop picks them up instead of growing the stack. Exact calls
// with nothing supplied earlier allocate nothing, and a bounce
// allocates nothing either, so deep tail loops stay flat in both
// stack and arena. Over-application copies the leftover arguments
// to the heap first, because they have to survive the call that
// consumes the first part, bounces included.
//
// This loop also owns frame discipline for the whole program. It
// pushes its own small root frame (closure, arguments, leftover,
// completed arguments, the partial-application pair, the result),
// and around the one call_indirect it remembers the shadow top and
// puts it back the moment the callee returns. That single restore
// pops every generated frame below it, which is why generated
// functions need no epilogue: an ordinary return, a tail bounce
// and an exception on the return channel all arrive here the same
// way. A self tail call keeps its frame and its parameter slots
// simply follow the reassignment; temporaries from the previous
// turn retain their objects for one extra turn, which this version
// accepts and RESULT records. The argument count is cleared once
// the arguments are consumed, so the bounce area does not retain
// the last call's arguments for the rest of the program.
@ocaml_apply(clos0: i64, args0: i64, n0: i64, bounce: i64) -> i64:
L_ENTRY:
    // The common call -- nothing supplied earlier, exactly the
    // arity -- allocates nothing and runs no user code but the
    // callee, so it needs no root frame of its own: the caller's
    // shadow frame holds the closure and every argument register
    // for the whole call, which is the same argument the small
    // allocating helpers below already rely on. That one check
    // removes a shadow push (a modstate scan and a memset), a
    // shadow top and two restores from every ordinary call, and
    // the state pointer comes out of the shared buffer in one
    // load. Anything else -- partial, over, supplied words, or a
    // callee that bounces -- falls into the general loop below,
    // frame and all, exactly as before.
    // No preemption tick here any more: every generated function
    // spends the budget in its own entry, which is the one place a
    // direct call, this indirect one and a bounce all pass. The
    // runtime's own closures (a lazy blackhole, a reraising thunk)
    // run no user code and return at once, and the general loop
    // below keeps its tick per turn for the bounces it drives.
    st = load bounce+16576 as i64
    fsup = load clos0+16 as i64
    fhdr = load fsup-8 as i64
    fs = lshr fhdr, 10
    br fs -> L_GENERAL0, L_F1
L_F1:
    finfo = load clos0+8 as i64
    farity = ashr finfo, 56
    fexact = eq n0, farity
    br fexact -> L_FCALL, L_GENERAL0
L_FCALL:
    store bounce+0, 0 as i64
    store bounce+16, 0 as i64
    fcode = load clos0+0 as i64
    ftop = load st+40 as i64
    fraw = call_indirect fcode(clos0, args0, bounce)
    store st+40, ftop as i64
    fres = add fraw, 0
    !fraw
    fpend = load bounce+24 as i64
    br fpend -> L_FRET, L_F2
L_F2:
    fflag = load bounce+0 as i64
    br fflag -> L_FBOUNCE, L_FRET
L_FRET:
    return fres
L_FBOUNCE:
    store bounce+0, 0 as i64
    clos = load bounce+8 as i64
    n = load bounce+16 as i64
    args = add bounce, 8376
    r = call @ocaml_apply_general(clos, args, n, bounce, 1024, st)
    return r
L_GENERAL0:
    r = call @ocaml_apply_general(clos0, args0, n0, bounce, 0, st)
    return r

// The trampoline a direct call meets when its callee tail-bounced:
// the same pickup ocaml_apply's L_FBOUNCE makes, as an entry of its
// own so a known-code call site stays a flag test and a call rather
// than a copy of the general loop's argument plumbing. A frameless
// exact-arity loop here was measured and dropped: the general loop
// already turns a whole bounce chain inside one frame, so the fast
// loop saved a shadow push per chain and paid its own checks per
// turn, and a 20M-turn mutual tail loop came out no faster.
@ocaml_run_bounce(bounce: i64) -> i64:
L_ENTRY:
    store bounce+0, 0 as i64
    clos = load bounce+8 as i64
    n = load bounce+16 as i64
    args = add bounce, 8376
    st = load bounce+16576 as i64
    r = call @ocaml_apply_general(clos, args, n, bounce, 1024, st)
    return r

// The general loop in its own function, so the fast path above
// does not carry this one's frame: the backend gives every
// variable a stack slot, and one function holding both shapes
// paid the loop's prologue on every ordinary call. Its four
// allocations take the no-zero entry, each read for the property:
// the new supplied block, the copied closure, the leftover
// arguments and the completed arguments are every one of them
// filled to the last field by copy_words, which neither allocates
// nor polls, before the next call that could collect -- the
// closure copy's field 2 included, since the copy covers the
// whole block and the store after it only replaces a legal word
// with another one.
@ocaml_apply_general(clos: i64, args: i64, n: i64, bounce: i64, head: i64, st: i64) -> i64:
L_ENTRY:
L_FRAME:
    // ocaml_gc_shadow_push(8), written out against the state
    // pointer already in hand, with the zeroing as stores: the
    // loop fills the first two words itself.
    fr = load st+40 as i64
    fnt = add fr, 64
    fend = load st+48 as i64
    fover = sgt fnt, fend
    br fover -> L_FOVER, L_FOK
L_FOVER:
    fx = call @ocaml_gc_fatal(&OCAML_GC_SHADOW, 113)
    return 0
L_FOK:
    store st+40, fnt as i64
    store fr+16, 0 as i64
    store fr+24, 0 as i64
    store fr+32, 0 as i64
    store fr+40, 0 as i64
    store fr+48, 0 as i64
    store fr+56, 0 as i64
    store fr+0, clos as i64
    store fr+8, args as i64
L_LOOP:
    store fr+0, clos as i64
    store fr+8, args as i64
    thr_b = load bounce+16568 as i64
    thr_b = sub thr_b, 1
    store bounce+16568, thr_b as i64
    thr_z = sle thr_b, 0
    br thr_z -> L_TICK, L_NOTICK
L_TICK:
    call @ocaml_thr_tick()
L_NOTICK:
    supplied = load clos+16 as i64
    shdr = load supplied-8 as i64
    s = lshr shdr, 10
    info = load clos+8 as i64
    arity = ashr info, 56
    want = sub arity, s
    lt = slt n, want
    br lt -> L_PARTIAL, L_NOTPART
L_NOTPART:
    gt = sgt n, want
    br gt -> L_OVER, L_EXACT
L_PARTIAL:
    total = add s, n
    newsup = call @ocaml_alloc_st(st, total, 0, 0)
    store fr+32, newsup as i64
    call @ocaml_copy_words(newsup, supplied, s)
    off = mul s, 8
    dst = add newsup, off
    call @ocaml_copy_words(dst, args, n)
    hdr = load clos-8 as i64
    size = lshr hdr, 10
    newclos = call @ocaml_alloc_st(st, size, 247, 0)
    call @ocaml_copy_words(newclos, clos, size)
    store newclos+16, newsup as i64
    store bounce+16, 0 as i64
    store st+40, fr as i64
    return newclos
L_OVER:
    remn = sub n, want
    rem = call @ocaml_alloc_st(st, remn, 0, 0)
    store fr+16, rem as i64
    off = mul want, 8
    src = add args, off
    call @ocaml_copy_words(rem, src, remn)
    res = call @ocaml_apply(clos, args, want, bounce)
    store fr+48, res as i64
    pend = load bounce+24 as i64
    br pend -> L_RET, L_OVEROK
L_OVEROK:
    clos = add res, 0
    args = add rem, 0
    n = add remn, 0
    head = 0
    jmp L_LOOP
L_EXACT:
    eqs = eq s, 0
    br eqs -> L_CALL0, L_PREP
L_CALL0:
    complete = add args, 0
    jmp L_CALL
L_PREP:
    fits = sle s, head
    br fits -> L_INPLACE, L_ALLOCC
L_INPLACE:
    off = mul s, 8
    complete = sub args, off
    call @ocaml_copy_words(complete, supplied, s)
    jmp L_CALL
L_ALLOCC:
    complete = call @ocaml_alloc_st(st, arity, 0, 0)
    store fr+24, complete as i64
    call @ocaml_copy_words(complete, supplied, s)
    off = mul s, 8
    dst = add complete, off
    call @ocaml_copy_words(dst, args, n)
    jmp L_CALL
L_CALL:
    store fr+24, complete as i64
    store bounce+0, 0 as i64
    store bounce+16, 0 as i64
    code = load clos+0 as i64
    top = load st+40 as i64
    raw = call_indirect code(clos, complete, bounce)
    store st+40, top as i64
    res = add raw, 0
    store fr+48, res as i64
    !raw
    pend = load bounce+24 as i64
    br pend -> L_RET, L_NOEXN
L_NOEXN:
    flag = load bounce+0 as i64
    br flag -> L_BOUNCE, L_RET
L_BOUNCE:
    store bounce+0, 0 as i64
    clos = load bounce+8 as i64
    n = load bounce+16 as i64
    args = add bounce, 8376
    head = 1024
    jmp L_LOOP
L_RET:
    store st+40, fr as i64
    return res


// Lazy values, in the shape of the installed lazy.ml and
// camlinternalLazy.ml, with every transition probed through Obj
// first. A suspension is tag 246 holding a unit closure, a forward
// is tag 250 holding the value, and anything else already is the
// value. Forcing a suspension swaps the closure for one that raises
// Lazy.Undefined before it runs anything, which is the whole of
// blackholing: a computation that forces itself meets that closure,
// and one that catches its own Undefined can still produce a value.
// Success stores the result in the same block and rewrites only the
// tag bits of the header, so the block keeps its identity and every
// alias sees the value; the closure reference is simply dropped,
// which costs nothing in an arena and is exactly what a later GC
// wants to find. An exception is remembered by storing a closure
// that re-raises that same exception value, physically the same
// block, so the computation runs once and is_val stays false.
// The original closure needs a root slot of its own here: forcing
// reads it into a local and then writes the blackhole over its only
// heap reference, so during the computation the local is all that
// keeps it alive. That was the sharpest missed root in the survey.
// force_val passes remember=0 and leaves the blackhole in place,
// which is why stock answers Undefined on the second call.
@ocaml_lazy_undefined_fn(clos: i64, args: i64, bounce: i64) -> i64:
L_ENTRY:
    id = load bounce+168 as i64
    store bounce+32, id as i64
    store bounce+24, 1 as i64
    return 1

@ocaml_lazy_reraise_fn(clos: i64, args: i64, bounce: i64) -> i64:
L_ENTRY:
    e = load clos+24 as i64
    store bounce+32, e as i64
    store bounce+24, 1 as i64
    return 1

// Lazy.map's thunk: captures are the function and the source, in
// that order. A pending exception from the source stays pending, so
// the outer suspension remembers the source's exception itself.
@ocaml_lazy_map_fn(clos: i64, args: i64, bounce: i64) -> i64:
L_ENTRY:
    fr = call @ocaml_gc_shadow_push(3)
    fn = load clos+24 as i64
    src = load clos+32 as i64
    store fr+0, fn as i64
    store fr+8, src as i64
    v = call @ocaml_lazy_force(src, bounce, 1)
    store fr+16, v as i64
    pend = load bounce+24 as i64
    br pend -> L_PEND, L_OK
L_PEND:
    call @ocaml_gc_shadow_restore(fr)
    return 1
L_OK:
    buf = stack_alloc 8
    store buf+0, v as i64
    r = call @ocaml_apply(fn, buf, 1, bounce)
    !buf
    call @ocaml_gc_shadow_restore(fr)
    return r

@const VT_OCAML_LAZY_UNDEFINED = vtable { call = @ocaml_lazy_undefined_fn }
@const VT_OCAML_LAZY_RERAISE = vtable { call = @ocaml_lazy_reraise_fn }
@const VT_OCAML_LAZY_MAP = vtable { call = @ocaml_lazy_map_fn }

// A runtime closure of arity one: code, closinfo(1, 3), nothing
// supplied, then two capture words whether both are used or not.
// Nothing supplied is the shared empty array, as it is for a
// generated closure and for the same read of the apply loop, and
// the five fields land in the instructions after the allocation,
// so the block needs no zeroing either. The frame shrinks to the
// two captures, which are all that still has to survive a call.
@ocaml_lazy_closure(vt: ptr, a: i64, b: i64) -> i64:
L_ENTRY:
    fr = call @ocaml_gc_shadow_push(2)
    store fr+0, a as i64
    store fr+8, b as i64
    code = load vt+0 as i64
    st = call @ocaml_gc_state()
    bounce = load st+24 as i64
    supplied = load bounce+176 as i64
    c = call @ocaml_alloc_st(st, 5, 247, 0)
    store c+0, code as i64
    store c+8, 72057594037927943 as i64
    store c+16, supplied as i64
    store c+24, a as i64
    store c+32, b as i64
    call @ocaml_gc_shadow_restore(fr)
    return c

@ocaml_lazy_force(v: i64, bounce: i64, remember: i64) -> i64:
L_ENTRY:
    fr = call @ocaml_gc_shadow_push(4)
    store fr+0, v as i64
    imm = and v, 1
    br imm -> L_SELF, L_BLK
L_SELF:
    call @ocaml_gc_shadow_restore(fr)
    return v
L_BLK:
    hdr = load v-8 as i64
    tag = and hdr, 255
    isf = eq tag, 250
    br isf -> L_FWD, L_CHK
L_FWD:
    r = load v+0 as i64
    call @ocaml_gc_shadow_restore(fr)
    return r
L_CHK:
    isl = eq tag, 246
    br isl -> L_RUN, L_SELF2
L_SELF2:
    call @ocaml_gc_shadow_restore(fr)
    return v
L_RUN:
    clos = load v+0 as i64
    store fr+8, clos as i64
    hole = call @ocaml_lazy_closure(&VT_OCAML_LAZY_UNDEFINED, 1, 1)
    store v+0, hole as i64
    buf = stack_alloc 8
    store buf+0, 1 as i64
    res = call @ocaml_apply(clos, buf, 1, bounce)
    store fr+16, res as i64
    !buf
    pend = load bounce+24 as i64
    br pend -> L_EXN, L_OK
L_EXN:
    br remember -> L_KEEP, L_PEND
L_KEEP:
    e = load bounce+32 as i64
    store fr+24, e as i64
    again = call @ocaml_lazy_closure(&VT_OCAML_LAZY_RERAISE, e, 1)
    store v+0, again as i64
L_PEND:
    call @ocaml_gc_shadow_restore(fr)
    return 1
L_OK:
    store v+0, res as i64
    old = load v-8 as i64
    cleared = and old, -256
    fwd = or cleared, 250
    store v-8, fwd as i64
    call @ocaml_gc_shadow_restore(fr)
    return res

// Lazy.from_val decides at runtime, as lazy.ml does: a float, a
// suspension and a forward all need the wrapper, and everything
// else is the value itself. is_val is the same tag test read the
// other way, so an exception-remembering suspension answers false.
@ocaml_lazy_from_val(v: i64) -> i64:
L_ENTRY:
    imm = and v, 1
    br imm -> L_SELF, L_BLK
L_SELF:
    return v
L_BLK:
    hdr = load v-8 as i64
    tag = and hdr, 255
    a = eq tag, 246
    br a -> L_WRAP, L_2
L_2:
    b = eq tag, 250
    br b -> L_WRAP, L_3
L_3:
    c = eq tag, 253
    br c -> L_WRAP, L_SELF2
L_SELF2:
    return v
L_WRAP:
    f = call @ocaml_alloc(1, 250)
    store f+0, v as i64
    return f

@ocaml_lazy_is_val(v: i64) -> i64:
L_ENTRY:
    imm = and v, 1
    br imm -> L_YES, L_BLK
L_YES:
    return 1
L_BLK:
    hdr = load v-8 as i64
    tag = and hdr, 255
    isl = eq tag, 246
    br isl -> L_NO, L_YES2
L_NO:
    return 0
L_YES2:
    return 1

@ocaml_lazy_map(fn: i64, src: i64) -> i64:
L_ENTRY:
    fr = call @ocaml_gc_shadow_push(1)
    clos = call @ocaml_lazy_closure(&VT_OCAML_LAZY_MAP, fn, src)
    store fr+0, clos as i64
    s = call @ocaml_alloc(1, 246)
    store s+0, clos as i64
    call @ocaml_gc_shadow_restore(fr)
    return s

// map_val applies the function now when the source is already a
// value, exception included, and suspends otherwise. The call site
// checks the exception channel, as everywhere else.
@ocaml_lazy_map_val(fn: i64, src: i64, bounce: i64) -> i64:
L_ENTRY:
    fr = call @ocaml_gc_shadow_push(4)
    store fr+0, fn as i64
    store fr+8, src as i64
    isv = call @ocaml_lazy_is_val(src)
    br isv -> L_NOW, L_LATER
L_LATER:
    s = call @ocaml_lazy_map(fn, src)
    call @ocaml_gc_shadow_restore(fr)
    return s
L_NOW:
    v = call @ocaml_lazy_force(src, bounce, 1)
    store fr+16, v as i64
    buf = stack_alloc 8
    store buf+0, v as i64
    r = call @ocaml_apply(fn, buf, 1, bounce)
    store fr+24, r as i64
    !buf
    pend = load bounce+24 as i64
    br pend -> L_PEND, L_OK
L_PEND:
    call @ocaml_gc_shadow_restore(fr)
    return 1
L_OK:
    w = call @ocaml_lazy_from_val(r)
    call @ocaml_gc_shadow_restore(fr)
    return w


// Structural compare as 4.14.1 defines it. The total order answers
// 0 for the same word before anything else, even a closure, which
// is what lets a closure be a Hashtbl key in stock; the relational
// compares get no such shortcut, because a = a must still find the
// NaN inside. Past that, two blocks where either
// is a closure stop here: stock raises
// Invalid_argument "compare: functional value"; this returns the
// sentinel 2 and the call site raises it. A closure
// against an immediate still orders normally, as stock does.
// Otherwise identical words are equal,
// an immediate sorts before any block, blocks order by tag, then by
// fields left to right, then by size. Returns a raw -1/0/1.
@ocaml_compare(a: i64, b: i64, total: i64) -> i64:
L_ENTRY:
    ai9 = and a, 1
    br ai9 -> L_BFWD, L_AFWD
L_AFWD:
    ha9 = load a-8 as i64
    ta9 = and ha9, 255
    fa9 = eq ta9, 250
    br fa9 -> L_ASTEP, L_BFWD
L_ASTEP:
    a = load a+0 as i64
    jmp L_ENTRY
L_BFWD:
    bi9 = and b, 1
    br bi9 -> L_GO, L_BCHK9
L_BCHK9:
    hb9 = load b-8 as i64
    tb9 = and hb9, 255
    fb9 = eq tb9, 250
    br fb9 -> L_BSTEP, L_GO
L_BSTEP:
    b = load b+0 as i64
    jmp L_BFWD
L_GO:
    same9 = eq a, b
    br same9 -> L_SAME9, L_GO2
L_SAME9:
    br total -> L_EQ, L_GO2
L_GO2:
    aimm = and a, 1
    br aimm -> L_SAMECHK, L_ACHK
L_ACHK:
    bimm = and b, 1
    br bimm -> L_SAMECHK, L_TAGS
L_TAGS:
    ha0 = load a-8 as i64
    ta0 = and ha0, 255
    isc = eq ta0, 247
    br isc -> L_FUNC, L_BCHK
L_BCHK:
    hb0 = load b-8 as i64
    tb0 = and hb0, 255
    isc2 = eq tb0, 247
    br isc2 -> L_FUNC, L_SAMECHK
L_FUNC:
    return 2
L_SAMECHK:
    same = eq a, b
    br same -> L_SAME, L_NE
L_SAME:
    br total -> L_EQ, L_SAME2
L_SAME2:
    ai0 = and a, 1
    br ai0 -> L_EQ, L_NE
L_EQ:
    return 0
L_NE:
    ai = and a, 1
    bi = and b, 1
    br ai -> L_AIMM, L_ABLK
L_AIMM:
    br bi -> L_BOTHIMM, L_LT
L_BOTHIMM:
    lt = slt a, b
    br lt -> L_LT, L_GT
L_LT:
    return -1
L_GT:
    return 1
L_ABLK:
    br bi -> L_GT, L_BLKS
L_BLKS:
    ha = load a-8 as i64
    hb = load b-8 as i64
    ta = and ha, 255
    tb = and hb, 255
    teq = eq ta, tb
    br teq -> L_SAMETAG, L_TAG
L_SAMETAG:
    isstr = eq ta, 252
    br isstr -> L_STRCMP, L_CHKF
L_STRCMP:
    r = call @ocaml_str_compare(a, b)
    return r
L_CHKF:
    isf = eq ta, 253
    br isf -> L_FCMP, L_CHKS
L_FCMP:
    fa = load a+0 as i64
    fb = load b+0 as i64
    r = call @ocaml_float_compare(fa, fb, total)
    return r
L_CHKS:
    iss = eq ta, 255
    br iss -> L_SCMP, L_SIZE
L_SCMP:
    ka = load a+0 as i64
    kb = load b+0 as i64
    keq = eq ka, kb
    br keq -> L_SDATA, L_SKD
L_SKD:
    r = call @ocaml_i64_compare(ka, kb)
    return r
L_SDATA:
    da = load a+8 as i64
    db = load b+8 as i64
    r = call @ocaml_i64_compare(da, db)
    return r
L_TAG:
    lt = slt ta, tb
    br lt -> L_LT, L_GT
L_SIZE:
    sa = lshr ha, 10
    sb = lshr hb, 10
    smaller = slt sa, sb
    br smaller -> L_NA, L_NB
L_NA:
    n = add sa, 0
    jmp L_LOOP0
L_NB:
    n = add sb, 0
L_LOOP0:
    i = 0
L_COND:
    more = slt i, n
    br more -> L_BODY, L_TAIL
L_BODY:
    off = mul i, 8
    pa = add a, off
    pb = add b, off
    fa = load pa+0 as i64
    fb = load pb+0 as i64
    isfa = eq ta, 254
    br isfa -> L_FELEM, L_ELEM
L_FELEM:
    r = call @ocaml_float_compare(fa, fb, total)
    jmp L_GOT
L_ELEM:
    r = call @ocaml_compare(fa, fb, total)
L_GOT:
    nz = ne r, 0
    br nz -> L_RET, L_NEXT
L_RET:
    return r
L_NEXT:
    i = add i, 1
    jmp L_COND
L_TAIL:
    lt = slt sa, sb
    br lt -> L_LT, L_GE
L_GE:
    gt = sgt sa, sb
    br gt -> L_GT, L_EQ
// Floats. The bit pattern is the value everywhere in here, because
// SA's float instructions take f64 bits in i64 slots and the backend
// moves them through XMM registers, which a hand-written probe
// verified instruction by instruction. The probe also showed why
// the backend's fcmp family cannot answer OCaml comparisons on its
// own: fcmp_eq, fcmp_lt and fcmp_le all answer 1 against NaN, since
// ucomisd sets the unordered flags and a plain setcc reads them as
// equal. fcmp_gt does answer 0, so the compare below tests NaN from
// the bits first and then asks fcmp_gt in both directions.
//
// A relational compare returns 3 for unordered, because stock says
// every ordering against NaN is false while <> is true. compare
// passes total=1 instead, and NaN sorts before everything, even
// neg_infinity, probed.
@ocaml_float_is_nan(x: i64) -> i64:
L_ENTRY:
    sh = lshr x, 52
    e = and sh, 2047
    ismax = eq e, 2047
    br ismax -> L_CHK, L_NO
L_CHK:
    m = and x, 4503599627370495
    nz = ne m, 0
    return nz
L_NO:
    return 0

@ocaml_float_compare(x: i64, y: i64, total: i64) -> i64:
L_ENTRY:
    xn = call @ocaml_float_is_nan(x)
    yn = call @ocaml_float_is_nan(y)
    either = or xn, yn
    br either -> L_NAN, L_ORD
L_NAN:
    br total -> L_TOTAL, L_UNORD
L_UNORD:
    return 3
L_TOTAL:
    br xn -> L_XN, L_YN
L_XN:
    br yn -> L_EQ, L_LT
L_YN:
    return 1
L_ORD:
    gt = fcmp_gt x, y
    br gt -> L_GT, L_1
L_1:
    lt = fcmp_gt y, x
    br lt -> L_LT, L_EQ
L_LT:
    return -1
L_GT:
    return 1
L_EQ:
    return 0

@ocaml_fabs(x: i64) -> i64:
L_ENTRY:
    r = and x, 9223372036854775807
    return r

@ocaml_copysign(x: i64, y: i64) -> i64:
L_ENTRY:
    a = and x, 9223372036854775807
    b = and y, -9223372036854775808
    r = or a, b
    return r

@ocaml_classify_float(x: i64) -> i64:
L_ENTRY:
    sh = lshr x, 52
    e = and sh, 2047
    m = and x, 4503599627370495
    ismax = eq e, 2047
    br ismax -> L_MAX, L_1
L_MAX:
    nz = ne m, 0
    br nz -> L_NAN, L_INF
L_NAN:
    return 4
L_INF:
    return 3
L_1:
    zero_e = eq e, 0
    br zero_e -> L_SMALL, L_NORMAL
L_SMALL:
    nz2 = ne m, 0
    br nz2 -> L_SUB, L_ZERO
L_SUB:
    return 1
L_ZERO:
    return 2
L_NORMAL:
    return 0

// 0 is_nan, 1 is_infinite, 2 is_finite, 3 is_integer, 4 sign_bit
@ocaml_float_pred(x: i64, which: i64) -> i64:
L_ENTRY:
    c = call @ocaml_classify_float(x)
    w0 = eq which, 0
    br w0 -> L_NAN, L_1
L_NAN:
    r = eq c, 4
    return r
L_1:
    w1 = eq which, 1
    br w1 -> L_INF, L_2
L_INF:
    r = eq c, 3
    return r
L_2:
    w2 = eq which, 2
    br w2 -> L_FIN, L_3
L_FIN:
    r = slt c, 3
    return r
L_3:
    w3 = eq which, 3
    br w3 -> L_INT, L_SIGN
L_INT:
    fin = slt c, 3
    br fin -> L_INT2, L_NO
L_INT2:
    t = call @ocaml_trunc(x)
    k = call @ocaml_float_compare(x, t, 0)
    r = eq k, 0
    return r
L_NO:
    return 0
L_SIGN:
    r = slt x, 0
    return r

@ocaml_trunc(x: i64) -> i64:
L_ENTRY:
    sh = lshr x, 52
    e0 = and sh, 2047
    e = sub e0, 1023
    neg = slt e, 0
    br neg -> L_ZERO, L_1
L_ZERO:
    r = and x, -9223372036854775808
    return r
L_1:
    big = sge e, 52
    br big -> L_SAME, L_MASK
L_SAME:
    return x
L_MASK:
    n = sub 52, e
    one = shl 1, n
    low = sub one, 1
    inv = not low
    r = and x, inv
    return r

// Round half away from zero, which is Float.round, probed. The
// fraction comes from an exact subtraction: past 2^52 the trunc is
// the value itself, and below that the difference fits.
@ocaml_round(x: i64) -> i64:
L_ENTRY:
    c = call @ocaml_classify_float(x)
    fin = slt c, 3
    br fin -> L_GO, L_SAME
L_SAME:
    return x
L_GO:
    a = call @ocaml_fabs(x)
    t = call @ocaml_trunc(a)
    d = fsub a, t
    half = 4602678819172646912
    k = call @ocaml_float_compare(d, half, 0)
    up = sge k, 0
    br up -> L_UP, L_DOWN
L_UP:
    one = 4607182418800017408
    r = fadd t, one
    jmp L_SIGN
L_DOWN:
    r = add t, 0
L_SIGN:
    s = call @ocaml_copysign(r, x)
    return s

@ocaml_fsucc(x: i64) -> i64:
L_ENTRY:
    c = call @ocaml_classify_float(x)
    isnan = eq c, 4
    br isnan -> L_SAME, L_1
L_1:
    isinf = eq c, 3
    br isinf -> L_INF, L_2
L_INF:
    pos = sgt x, 0
    br pos -> L_SAME, L_STEP
L_2:
    iszero = eq c, 2
    br iszero -> L_TINY, L_STEP
L_TINY:
    return 1
L_STEP:
    pos2 = sgt x, 0
    br pos2 -> L_ADD, L_SUB
L_ADD:
    r = add x, 1
    return r
L_SUB:
    r = sub x, 1
    return r
L_SAME:
    return x

@ocaml_fpred(x: i64) -> i64:
L_ENTRY:
    n = fneg x
    s = call @ocaml_fsucc(n)
    r = fneg s
    return r

// 0 min, 1 max, 2 min_num, 3 max_num. Float.min and max propagate
// NaN, the _num pair returns the number, and -0. counts as smaller
// than 0. for all four, probed.
@ocaml_float_minmax(x: i64, y: i64, which: i64) -> i64:
L_ENTRY:
    xn = call @ocaml_float_is_nan(x)
    yn = call @ocaml_float_is_nan(y)
    either = or xn, yn
    br either -> L_NAN, L_ORD
L_NAN:
    num = sge which, 2
    br num -> L_NUM, L_PROP
L_PROP:
    return 9221120237041090560
L_NUM:
    br xn -> L_Y, L_X
L_ORD:
    k = call @ocaml_float_compare(x, y, 0)
    eqv = eq k, 0
    br eqv -> L_ZEROS, L_CMP
L_ZEROS:
    same = eq x, y
    br same -> L_X, L_DIFFZERO
L_DIFFZERO:
    wantmin = and which, 1
    br wantmin -> L_POSZERO, L_NEGZERO
L_NEGZERO:
    return -9223372036854775808
L_POSZERO:
    return 0
L_CMP:
    wantmax = and which, 1
    lt = slt k, 0
    br wantmax -> L_MAX, L_MIN
L_MIN:
    br lt -> L_X, L_Y
L_MAX:
    br lt -> L_Y, L_X
L_X:
    return x
L_Y:
    return y

@ocaml_ldexp(x0: i64, n0: i64) -> i64:
L_ENTRY:
    x = add x0, 0
    n = add n0, 0
L_LOOP:
    pos = sgt n, 0
    br pos -> L_UP, L_CHKDN
L_UP:
    step = 500
    small = slt n, 500
    br small -> L_UPS, L_UPGO
L_UPS:
    step = add n, 0
L_UPGO:
    e = add step, 1023
    fac = shl e, 52
    x = fmul x, fac
    n = sub n, step
    jmp L_LOOP
L_CHKDN:
    neg = slt n, 0
    br neg -> L_DN, L_DONE
L_DN:
    step = -500
    small = sgt n, -500
    br small -> L_DNS, L_DNGO
L_DNS:
    step = add n, 0
L_DNGO:
    e = add step, 1023
    fac = shl e, 52
    x = fmul x, fac
    n = sub n, step
    jmp L_LOOP
L_DONE:
    return x

// frexp splits at the bits. A subnormal scales up by 2^64 first so
// it has an exponent field to read, and the exponent pays that back.
@ocaml_frexp_exp(x: i64) -> i64:
L_ENTRY:
    c = call @ocaml_classify_float(x)
    normal = eq c, 0
    br normal -> L_N, L_1
L_N:
    sh = lshr x, 52
    e = and sh, 2047
    r = sub e, 1022
    return r
L_1:
    sub_ = eq c, 1
    br sub_ -> L_SUB, L_ZERO
L_SUB:
    y = call @ocaml_ldexp(x, 64)
    sh = lshr y, 52
    e = and sh, 2047
    t = sub e, 1022
    r = sub t, 64
    return r
L_ZERO:
    return 0

@ocaml_frexp_mant(x: i64) -> i64:
L_ENTRY:
    c = call @ocaml_classify_float(x)
    normal = eq c, 0
    br normal -> L_N, L_1
L_1:
    sub_ = eq c, 1
    br sub_ -> L_SUB, L_SAME
L_SUB:
    y = call @ocaml_ldexp(x, 64)
    r = call @ocaml_frexp_mant(y)
    return r
L_SAME:
    return x
L_N:
    a = and x, -4503599627370496
    b = and x, 4503599627370495
    sign = and x, -9223372036854775808
    t = or sign, b
    r = or t, 4602678819172646912
    return r

@ocaml_modf_frac(x: i64, i: i64) -> i64:
L_ENTRY:
    c = call @ocaml_classify_float(x)
    fin = slt c, 3
    br fin -> L_GO, L_NAN
L_NAN:
    isnan = eq c, 4
    br isnan -> L_SAME, L_NEGNAN
L_SAME:
    return x
L_NEGNAN:
    r = and x, -9223372036854775808
    return r
L_GO:
    d = fsub x, i
    r = call @ocaml_copysign(d, x)
    return r

// fmod by scaled subtraction. Each step subtracts the divisor scaled
// by a power of two to just under the remainder, so every subtraction
// is exact and a huge ratio like 1e30 mod 3 still lands exactly,
// where trunc(x/y)*y would round twice.
@ocaml_fmod(x: i64, y: i64) -> i64:
L_ENTRY:
    cx = call @ocaml_classify_float(x)
    cy = call @ocaml_classify_float(y)
    xn = eq cx, 4
    br xn -> L_X, L_1
L_1:
    yn = eq cy, 4
    br yn -> L_NEGNAN, L_2
L_2:
    yz = eq cy, 2
    br yz -> L_NEGNAN, L_3
L_3:
    xi = eq cx, 3
    br xi -> L_NEGNAN, L_4
L_4:
    yi = eq cy, 3
    br yi -> L_X, L_5
L_5:
    xz = eq cx, 2
    br xz -> L_X, L_GO
L_X:
    return x
L_NEGNAN:
    return -2251799813685248
L_GO:
    r = call @ocaml_fabs(x)
    d = call @ocaml_fabs(y)
L_LOOP:
    k = call @ocaml_float_compare(r, d, 0)
    lt = slt k, 0
    br lt -> L_DONE, L_STEP
L_STEP:
    er = call @ocaml_frexp_exp(r)
    ed = call @ocaml_frexp_exp(d)
    n = sub er, ed
    t = call @ocaml_ldexp(d, n)
    k2 = call @ocaml_float_compare(t, r, 0)
    gt = sgt k2, 0
    br gt -> L_HALF, L_SUB
L_HALF:
    n1 = sub n, 1
    t = call @ocaml_ldexp(d, n1)
L_SUB:
    r = fsub r, t
    jmp L_LOOP
L_DONE:
    s = call @ocaml_copysign(r, x)
    return s

// The backend's sa_math_pow feeds f2xm1 a value outside its range
// and answers 1.48 for 2.25 ** 1.5, probed, so pow lives here.
// Integer exponents square and multiply, everything else goes
// through exp and log, and the special cases follow what stock
// 4.14.1 does, probed: 0 ** 0 is 1, a negative base with a
// fractional exponent is -nan, an odd integer keeps the sign.
@ocaml_pow_int(x: i64, n0: i64) -> i64:
L_ENTRY:
    n = add n0, 0
    neg = slt n, 0
    br neg -> L_NEG, L_GO
L_NEG:
    n = sub 0, n
L_GO:
    r = 4607182418800017408
    b = add x, 0
L_LOOP:
    more = sgt n, 0
    br more -> L_STEP, L_DONE
L_STEP:
    odd = and n, 1
    br odd -> L_MUL, L_SQ
L_MUL:
    r = fmul r, b
L_SQ:
    b = fmul b, b
    n = ashr n, 1
    jmp L_LOOP
L_DONE:
    br neg -> L_INV, L_RET
L_INV:
    one = 4607182418800017408
    r = fdiv one, r
L_RET:
    return r

@ocaml_pow(x: i64, y: i64) -> i64:
L_ENTRY:
    xn0 = call @ocaml_float_is_nan(x)
    br xn0 -> L_X, L_0
L_0:
    yn0 = call @ocaml_float_is_nan(y)
    br yn0 -> L_Y, L_00
L_Y:
    return y
L_00:
    cy = call @ocaml_classify_float(y)
    yz = eq cy, 2
    br yz -> L_ONE, L_1
L_ONE:
    return 4607182418800017408
L_1:
    isone = eq x, 4607182418800017408
    br isone -> L_ONE, L_2
L_2:
    cx = call @ocaml_classify_float(x)
    xn = eq cx, 4
    br xn -> L_X, L_3
L_3:
    yn = eq cy, 4
    br yn -> L_NEGNAN, L_4
L_X:
    return x
L_NEGNAN:
    return -2251799813685248
L_4:
    yint = call @ocaml_float_pred(y, 3)
    negbase = slt x, 0
    xz = eq cx, 2
    br xz -> L_ZERO, L_5
L_ZERO:
    pos = sgt y, 0
    br yint -> L_ZEROINT, L_ZEROGEN
L_ZEROGEN:
    br pos -> L_POSZERO, L_POSINF
L_POSZERO:
    return 0
L_POSINF:
    return 9218868437227405312
L_ZEROINT:
    t = call @ocaml_trunc(y)
    half = call @ocaml_ldexp(t, -1)
    h = call @ocaml_float_pred(half, 3)
    odd = eq h, 0
    br pos -> L_ZP, L_ZN
L_ZP:
    br odd -> L_X, L_POSZERO
L_ZN:
    br odd -> L_ZNODD, L_POSINF
L_ZNODD:
    s = call @ocaml_copysign(9218868437227405312, x)
    return s
L_5:
    br negbase -> L_NEGBASE, L_POSBASE
L_NEGBASE:
    br yint -> L_INT, L_NEGNAN
L_POSBASE:
    br yint -> L_INTCHK, L_GEN
L_INTCHK:
    a = call @ocaml_fabs(y)
    k = call @ocaml_float_compare(a, 4666723172467343360, 0)
    small = sle k, 0
    br small -> L_INT, L_GEN
L_INT:
    a2 = call @ocaml_fabs(y)
    k2 = call @ocaml_float_compare(a2, 4666723172467343360, 0)
    small2 = sle k2, 0
    br small2 -> L_DOSQ, L_GENNEG
L_DOSQ:
    n = fptosi y
    r = call @ocaml_pow_int(x, n)
    return r
L_GENNEG:
    ax = call @ocaml_fabs(x)
    lg = call @sa_math_log(ax)
    p = fmul y, lg
    r = call @sa_math_exp(p)
    half = call @ocaml_ldexp(y, -1)
    h = call @ocaml_float_pred(half, 3)
    odd = eq h, 0
    br odd -> L_FLIP, L_RET
L_FLIP:
    r = fneg r
L_RET:
    return r
L_GEN:
    lg = call @sa_math_log(x)
    p = fmul y, lg
    r = call @sa_math_exp(p)
    return r

@ocaml_sized_of_float(x: i64, kind: i64) -> i64:
L_ENTRY:
    r = fptosi x
    is32 = eq kind, 32
    br is32 -> L_32, L_RET
L_32:
    lo = slt r, -2147483648
    br lo -> L_MIN, L_1
L_1:
    hi = sgt r, 2147483647
    br hi -> L_MIN, L_RET
L_MIN:
    return -2147483648
L_RET:
    return r

@ocaml_i64_abs(x: i64) -> i64:
L_ENTRY:
    neg = slt x, 0
    br neg -> L_NEG, L_POS
L_NEG:
    r = sub 0, x
    return r
L_POS:
    return x

@ocaml_i64_compare(x: i64, y: i64) -> i64:
L_ENTRY:
    lt = slt x, y
    br lt -> L_LT, L_1
L_1:
    gt = sgt x, y
    br gt -> L_GT, L_EQ
L_LT:
    return -1
L_GT:
    return 1
L_EQ:
    return 0

@ocaml_sized_ucompare(x0: i64, y0: i64, kind: i64) -> i64:
L_ENTRY:
    x = add x0, 0
    y = add y0, 0
    is32 = eq kind, 32
    br is32 -> L_32, L_GO
L_32:
    x = and x, 4294967295
    y = and y, 4294967295
L_GO:
    lt = ult x, y
    br lt -> L_LT, L_1
L_1:
    gt = ult y, x
    br gt -> L_GT, L_EQ
L_LT:
    return -1
L_GT:
    return 1
L_EQ:
    return 0

@ocaml_i64_minmax(x: i64, y: i64, wantmax: i64) -> i64:
L_ENTRY:
    lt = slt x, y
    br wantmax -> L_MAX, L_MIN
L_MIN:
    br lt -> L_X, L_Y
L_MAX:
    br lt -> L_Y, L_X
L_X:
    return x
L_Y:
    return y

// Sized-int to_string. The magnitude works unsigned, because
// Int64.min_int has no positive twin to negate into.
@ocaml_i64_to_string(n: i64) -> i64:
L_ENTRY:
    buf = stack_alloc 32
    neg = slt n, 0
    br neg -> L_NEG, L_POS
L_NEG:
    m = sub 0, n
    jmp L_GO
L_POS:
    m = add n, 0
L_GO:
    i = 32
L_LOOP:
    i = sub i, 1
    q = udiv m, 10
    r = urem m, 10
    c = add r, 48
    p = add buf, i
    store p+0, c as u8
    m = add q, 0
    more = ne m, 0
    br more -> L_LOOP, L_SIGN
L_SIGN:
    br neg -> L_MINUS, L_COPY
L_MINUS:
    i = sub i, 1
    p = add buf, i
    store p+0, 45 as u8
L_COPY:
    len = sub 32, i
    s = call @ocaml_bytes_alloc(len)
    j = 0
L_C:
    more = slt j, len
    br more -> L_B, L_E
L_B:
    t = add i, j
    sp = add buf, t
    v = load sp+0 as u8
    dp = add s, j
    store dp+0, v as u8
    j = add j, 1
    jmp L_C
L_E:
    !buf
    return s

// List append, iterative with a tail pointer so a long left list
// does not eat stack; the right list is shared, as stock shares it.
@ocaml_list_append(a: i64, b: i64) -> i64:
L_ENTRY:
    fr = call @ocaml_gc_shadow_push(3)
    store fr+0, a as i64
    store fr+8, b as i64
    odd = and a, 1
    br odd -> L_EMPTY, L_GO
L_EMPTY:
    call @ocaml_gc_shadow_restore(fr)
    return b
L_GO:
    head = 0
    tail = 0
    cur = add a, 0
L_LOOP:
    cell = call @ocaml_alloc(2, 0)
    v = load cur+0 as i64
    store cell+0, v as i64
    store cell+8, b as i64
    first = eq head, 0
    br first -> L_FIRST, L_LINK
L_FIRST:
    head = add cell, 0
    store fr+16, head as i64
    jmp L_NEXT
L_LINK:
    store tail+8, cell as i64
L_NEXT:
    tail = add cell, 0
    cur = load cur+8 as i64
    odd = and cur, 1
    br odd -> L_DONE, L_LOOP
L_DONE:
    call @ocaml_gc_shadow_restore(fr)
    return head

@ocaml_obj_tag(x: i64) -> i64:
L_ENTRY:
    odd = and x, 1
    br odd -> L_IMM, L_BLK
L_IMM:
    return 1000
L_BLK:
    h = load x-8 as i64
    t = and h, 255
    return t

// Float arrays. The tag decision lives here and not in the type,
// because stock makes [|x|] a float array when a type variable turns
// out to hold a float, and a polymorphic get has to box a tag-254
// element either way. All of that was probed before this section
// chose the runtime as the place that knows.
@ocaml_block_tag(a: i64) -> i64:
L_ENTRY:
    h = load a-8 as i64
    t = and h, 255
    return t

@ocaml_array_get_word(a: i64, i: i64) -> i64:
L_ENTRY:
    off = mul i, 8
    p = add a, off
    v = load p+0 as i64
    t = call @ocaml_block_tag(a)
    isf = eq t, 254
    br isf -> L_BOX, L_PLAIN
L_BOX:
    b = call @ocaml_alloc(1, 253)
    store b+0, v as i64
    return b
L_PLAIN:
    return v

@ocaml_array_set_word(a: i64, i: i64, v0: i64) -> void:
L_ENTRY:
    v = add v0, 0
    t = call @ocaml_block_tag(a)
    isf = eq t, 254
    br isf -> L_UNBOX, L_GO
L_UNBOX:
    v = load v0+0 as i64
L_GO:
    off = mul i, 8
    p = add a, off
    store p+0, v as i64
    return

@ocaml_array_maybe_float(a: i64) -> i64:
L_ENTRY:
    n = call @ocaml_array_len(a)
    zero = eq n, 0
    br zero -> L_SAME, L_CHK
L_CHK:
    v = load a+0 as i64
    imm = and v, 1
    br imm -> L_SAME, L_TAG
L_TAG:
    t = call @ocaml_block_tag(v)
    isf = eq t, 253
    br isf -> L_CONV, L_SAME
L_SAME:
    return a
L_CONV:
    r = call @ocaml_alloc(n, 254)
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    off = mul i, 8
    sp = add a, off
    b = load sp+0 as i64
    bits = load b+0 as i64
    dp = add r, off
    store dp+0, bits as i64
    i = add i, 1
    jmp L_C
L_E:
    return r

@ocaml_array_create_float(n: i64, bounce: i64) -> i64:
L_ENTRY:
    neg = slt n, 0
    br neg -> L_BAD, L_1
L_1:
    big = sgt n, 18014398509481983
    br big -> L_BAD, L_2
L_2:
    zero = eq n, 0
    br zero -> L_EMPTY, L_OK
L_BAD:
    return 0
L_EMPTY:
    e = load bounce+176 as i64
    return e
L_OK:
    a = call @ocaml_alloc(n, 254)
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    off = mul i, 8
    p = add a, off
    store p+0, 0 as i64
    i = add i, 1
    jmp L_C
L_E:
    return a


// string_of_float, exact. Stock 4.14.1 is caml_format_float with
// "%.12g": correctly rounded to 12 significant digits, ties to
// even, then a trailing dot when the result has no '.', 'e' or 'n'
// (so integers read as floats, and nan/inf keep their names). We
// don't approximate any of that. A finite nonzero double is m*2^e
// with m a 53-bit integer, and its exact decimal expansion is a
// finite integer times a power of ten: for e >= 0 that's m*2^e, and
// for e < 0 it's m*5^(-e) * 10^e. Building that integer digit by
// digit in base 10 costs at most 1074 multiplications by 5 over a
// few hundred digits, which is nothing, and once the exact digits
// are in hand the rounding is a plain look at the 13th digit and
// whether anything below it is nonzero. An exact tie only happens
// when the expansion ends in a lone 5, and that case rounds to
// even, matching glibc printf under the default rounding mode.
//
// Dependencies on the existing runtime: @ocaml_bytes_alloc only
// (which brings @ocaml_alloc with it). No @const, no externs.

@ocaml_fmt_put(out: i64, pos: i64, c: i64) -> i64:
L_ENTRY:
    p = add out, pos
    store p+0, c as u8
    r = add pos, 1
    return r

@ocaml_fmt_zeros(out: i64, pos: i64, n: i64) -> i64:
L_ENTRY:
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    pos = call @ocaml_fmt_put(out, pos, 48)
    i = add i, 1
    jmp L_C
L_E:
    return pos

// Write sig[lo..hi) as ASCII digits.
@ocaml_fmt_sig(out: i64, pos: i64, sig: i64, lo: i64, hi: i64) -> i64:
L_ENTRY:
    i = add lo, 0
L_C:
    more = slt i, hi
    br more -> L_B, L_E
L_B:
    p = add sig, i
    d = load p+0 as u8
    c = add d, 48
    pos = call @ocaml_fmt_put(out, pos, c)
    i = add i, 1
    jmp L_C
L_E:
    return pos

// Base-1e9 limbs times a factor up to about 1.2e9: a limb times
// the factor plus the carry stays inside i64 with room to spare,
// and one pass covers nine decimal digits a limb.
@ocaml_fmt_mul_limb(limbs: i64, nl: i64, k: i64) -> i64:
L_ENTRY:
    carry = 0
    i = 0
L_C:
    more = slt i, nl
    br more -> L_B, L_CARRY
L_B:
    off = mul i, 8
    p = add limbs, off
    d = load p+0 as i64
    t = mul d, k
    t = add t, carry
    q = sdiv t, 1000000000
    r = srem t, 1000000000
    store p+0, r as i64
    carry = add q, 0
    i = add i, 1
    jmp L_C
L_CARRY:
    some = sgt carry, 0
    br some -> L_CB, L_E
L_CB:
    off = mul nl, 8
    p = add limbs, off
    r = srem carry, 1000000000
    store p+0, r as i64
    carry = sdiv carry, 1000000000
    nl = add nl, 1
    jmp L_CARRY
L_E:
    return nl

// The exact decimal expansion of m * 2^e2 for a finite nonzero
// double, as little-endian base-ten digits (values, not ASCII) in
// dig, answering the digit count. m*5^1074 is the longest case at
// well under 800 digits, so dig wants 1100 bytes and the limbs
// never pass ninety. Chunked factors cut the passes by an order of
// magnitude -- 5^13 and 2^30 both keep a limb times the factor
// inside i64 -- and base 1e9 cuts what a pass touches by another,
// which is the whole point: the shape this replaces multiplied
// base-ten digits through OCaml refs for %.15g and unchunked SA
// digits for string_of_float, and a program that serializes a
// model catalog felt both. The value is digits * 10^q with q = e2
// when e2 is negative and 0 otherwise, which the callers already
// know, so it is not answered here.
@ocaml_fmt_exact_digits(dig: i64, m0: i64, e2: i64) -> i64:
L_ENTRY:
    limbs = stack_alloc 1024
    nl = 0
    m = add m0, 0
L_MDIG:
    more = sgt m, 0
    br more -> L_MDB, L_SCALE
L_MDB:
    off = mul nl, 8
    p = add limbs, off
    r = srem m, 1000000000
    store p+0, r as i64
    m = sdiv m, 1000000000
    nl = add nl, 1
    jmp L_MDIG
L_SCALE:
    neg = slt e2, 0
    br neg -> L_NEG, L_POS
L_NEG:
    base = 5
    chunk = 13
    chunk_pow = 1220703125
    n = sub 0, e2
    jmp L_CHUNKS
L_POS:
    base = 2
    chunk = 30
    chunk_pow = 1073741824
    n = add e2, 0
L_CHUNKS:
    big = sge n, chunk
    br big -> L_CHUNK, L_REST
L_CHUNK:
    nl = call @ocaml_fmt_mul_limb(limbs, nl, chunk_pow)
    n = sub n, chunk
    jmp L_CHUNKS
L_REST:
    some = sgt n, 0
    br some -> L_ONE, L_EXPAND
L_ONE:
    nl = call @ocaml_fmt_mul_limb(limbs, nl, base)
    n = sub n, 1
    jmp L_REST
L_EXPAND:
    nd = 0
    i = 0
    last = sub nl, 1
L_LIMBS:
    more = slt i, last
    br more -> L_LIMB, L_TOP
L_LIMB:
    off = mul i, 8
    p = add limbs, off
    v = load p+0 as i64
    j = 0
L_NINE:
    more9 = slt j, 9
    br more9 -> L_DIGIT, L_NEXT
L_DIGIT:
    q = add dig, nd
    r = srem v, 10
    store q+0, r as u8
    v = sdiv v, 10
    nd = add nd, 1
    j = add j, 1
    jmp L_NINE
L_NEXT:
    i = add i, 1
    jmp L_LIMBS
L_TOP:
    off = mul last, 8
    p = add limbs, off
    v = load p+0 as i64
L_TOPC:
    some = sgt v, 0
    br some -> L_TOPD, L_E
L_TOPD:
    q = add dig, nd
    r = srem v, 10
    store q+0, r as u8
    v = sdiv v, 10
    nd = add nd, 1
    jmp L_TOPC
L_E:
    return nd

@ocaml_string_of_float_bits(bits: i64) -> i64:
L_ENTRY:
    out = stack_alloc 64
    dig = stack_alloc 1024
    sig = stack_alloc 16
    pos = 0
    sign = lshr bits, 63
    t = lshr bits, 52
    exp = and t, 2047
    frac = and bits, 4503599627370495
    br sign -> L_SIGN, L_CLASS
L_SIGN:
    pos = call @ocaml_fmt_put(out, pos, 45)
    jmp L_CLASS
L_CLASS:
    special = eq exp, 2047
    br special -> L_SPECIAL, L_FINITE
L_SPECIAL:
    isnan = ne frac, 0
    br isnan -> L_NAN, L_INF
L_NAN:
    pos = call @ocaml_fmt_put(out, pos, 110)
    pos = call @ocaml_fmt_put(out, pos, 97)
    pos = call @ocaml_fmt_put(out, pos, 110)
    jmp L_FINISH
L_INF:
    pos = call @ocaml_fmt_put(out, pos, 105)
    pos = call @ocaml_fmt_put(out, pos, 110)
    pos = call @ocaml_fmt_put(out, pos, 102)
    jmp L_FINISH
L_FINITE:
    sub0 = eq exp, 0
    br sub0 -> L_SUB, L_NORM
L_SUB:
    m = add frac, 0
    e2 = -1074
    jmp L_ZERO
L_NORM:
    m = add frac, 4503599627370496
    e2 = sub exp, 1075
    jmp L_ZERO
L_ZERO:
    iszero = eq m, 0
    br iszero -> L_ISZERO, L_DIGITS
L_ISZERO:
    pos = call @ocaml_fmt_put(out, pos, 48)
    jmp L_FINISH
L_DIGITS:
    nd = call @ocaml_fmt_exact_digits(dig, m, e2)
    neg = slt e2, 0
    br neg -> L_QNEG, L_QPOS
L_QNEG:
    q = add e2, 0
    jmp L_EXACT
L_QPOS:
    q = 0
L_EXACT:
    a = sub nd, 1
    x = add a, q
    big = sgt nd, 12
    br big -> L_NS12, L_NSSMALL
L_NS12:
    ns = 12
    jmp L_COPY0
L_NSSMALL:
    ns = add nd, 0
    jmp L_COPY0
L_COPY0:
    i = 0
L_COPY:
    more = slt i, ns
    br more -> L_COPYB, L_ROUNDQ
L_COPYB:
    a = sub nd, 1
    j = sub a, i
    p = add dig, j
    d = load p+0 as u8
    sp = add sig, i
    store sp+0, d as u8
    i = add i, 1
    jmp L_COPY
L_ROUNDQ:
    big = sgt nd, 12
    br big -> L_ROUND, L_STRIP
L_ROUND:
    j = sub nd, 13
    p = add dig, j
    rd = load p+0 as u8
    gt5 = sgt rd, 5
    br gt5 -> L_UP, L_LE5
L_LE5:
    lt5 = slt rd, 5
    br lt5 -> L_STRIP, L_HALFQ
L_HALFQ:
    i = 0
L_REST:
    more = slt i, j
    br more -> L_RESTB, L_TIE
L_RESTB:
    p = add dig, i
    d = load p+0 as u8
    nz = ne d, 0
    br nz -> L_UP, L_RESTN
L_RESTN:
    i = add i, 1
    jmp L_REST
L_TIE:
    p = add sig, 11
    d = load p+0 as u8
    odd = and d, 1
    br odd -> L_UP, L_STRIP
L_UP:
    i = 11
L_INC:
    done = slt i, 0
    br done -> L_CARRY, L_INCB
L_INCB:
    p = add sig, i
    d = load p+0 as u8
    d1 = add d, 1
    is10 = eq d1, 10
    br is10 -> L_INCZ, L_INCD
L_INCZ:
    store p+0, 0 as u8
    i = sub i, 1
    jmp L_INC
L_INCD:
    store p+0, d1 as u8
    jmp L_STRIP
L_CARRY:
    store sig+0, 1 as u8
    x = add x, 1
    jmp L_STRIP
L_STRIP:
    many = sgt ns, 1
    br many -> L_STRIPB, L_LAYOUT
L_STRIPB:
    a = sub ns, 1
    p = add sig, a
    d = load p+0 as u8
    isz = eq d, 0
    br isz -> L_STRIP1, L_LAYOUT
L_STRIP1:
    ns = sub ns, 1
    jmp L_STRIP
L_LAYOUT:
    lo = slt x, -4
    br lo -> L_SCI, L_LAYOUT2
L_LAYOUT2:
    hi = sge x, 12
    br hi -> L_SCI, L_FIXED
L_FIXED:
    negx = slt x, 0
    br negx -> L_SMALL, L_BIG
L_SMALL:
    pos = call @ocaml_fmt_put(out, pos, 48)
    pos = call @ocaml_fmt_put(out, pos, 46)
    a = sub 0, x
    z = sub a, 1
    pos = call @ocaml_fmt_zeros(out, pos, z)
    pos = call @ocaml_fmt_sig(out, pos, sig, 0, ns)
    jmp L_FINISH
L_BIG:
    intlen = add x, 1
    enough = sge ns, intlen
    br enough -> L_INT, L_INTPAD
L_INTPAD:
    pos = call @ocaml_fmt_sig(out, pos, sig, 0, ns)
    z = sub intlen, ns
    pos = call @ocaml_fmt_zeros(out, pos, z)
    jmp L_FINISH
L_INT:
    pos = call @ocaml_fmt_sig(out, pos, sig, 0, intlen)
    fracq = sgt ns, intlen
    br fracq -> L_FRAC, L_FINISH
L_FRAC:
    pos = call @ocaml_fmt_put(out, pos, 46)
    pos = call @ocaml_fmt_sig(out, pos, sig, intlen, ns)
    jmp L_FINISH
L_SCI:
    pos = call @ocaml_fmt_sig(out, pos, sig, 0, 1)
    many = sgt ns, 1
    br many -> L_SCIFRAC, L_EXP
L_SCIFRAC:
    pos = call @ocaml_fmt_put(out, pos, 46)
    pos = call @ocaml_fmt_sig(out, pos, sig, 1, ns)
    jmp L_EXP
L_EXP:
    pos = call @ocaml_fmt_put(out, pos, 101)
    negx = slt x, 0
    br negx -> L_EXPNEG, L_EXPPOS
L_EXPNEG:
    pos = call @ocaml_fmt_put(out, pos, 45)
    ax = sub 0, x
    jmp L_EXPDIG
L_EXPPOS:
    pos = call @ocaml_fmt_put(out, pos, 43)
    ax = add x, 0
    jmp L_EXPDIG
L_EXPDIG:
    hundreds = sge ax, 100
    br hundreds -> L_EXPH, L_EXPT
L_EXPH:
    d = sdiv ax, 100
    c = add d, 48
    pos = call @ocaml_fmt_put(out, pos, c)
    jmp L_EXPT
L_EXPT:
    a = sdiv ax, 10
    d = srem a, 10
    c = add d, 48
    pos = call @ocaml_fmt_put(out, pos, c)
    d = srem ax, 10
    c = add d, 48
    pos = call @ocaml_fmt_put(out, pos, c)
    jmp L_FINISH
L_FINISH:
    i = 0
L_SCAN:
    more = slt i, pos
    br more -> L_SCANB, L_DOT
L_SCANB:
    p = add out, i
    c = load p+0 as u8
    a = eq c, 46
    br a -> L_MAKE, L_SCAN2
L_SCAN2:
    a = eq c, 101
    br a -> L_MAKE, L_SCAN3
L_SCAN3:
    a = eq c, 110
    br a -> L_MAKE, L_SCANN
L_SCANN:
    i = add i, 1
    jmp L_SCAN
L_DOT:
    pos = call @ocaml_fmt_put(out, pos, 46)
    jmp L_MAKE
L_MAKE:
    s = call @ocaml_bytes_alloc(pos)
    i = 0
L_CPY:
    more = slt i, pos
    br more -> L_CPYB, L_DONE
L_CPYB:
    p = add out, i
    c = load p+0 as u8
    dp = add s, i
    store dp+0, c as u8
    i = add i, 1
    jmp L_CPY
L_DONE:
    !out
    !dig
    !sig
    return s

// The uncaught-exception printer, shaped by what compiled stock
// 4.14.1 actually prints, which I probed rather than guessed:
// Fatal error: exception NAME, then arguments in parentheses where
// an immediate prints as an integer, a string prints quoted with
// its raw bytes, and any other block prints as an underscore.
// Match_failure and Assert_failure are the special case stock also
// makes, because their one argument is a location tuple and stock
// expands it. Script mode prints a different shape; a compiled
// program should match a compiled program, so the stderr corpus
// takes ocamlc as its referee.
// Stock prints the fatal error through C strings, so a NUL in the
// message truncates it there even though the exception value itself
// kept the whole string.
@ocaml_eprint_str(s: i64) -> void:
L_ENTRY:
    total = call @ocaml_str_len(s)
    n = 0
L_C:
    more = slt n, total
    br more -> L_CHK, L_E
L_CHK:
    p = add s, n
    b = load p+0 as u8
    nz = ne b, 0
    br nz -> L_B, L_E
L_B:
    n = add n, 1
    jmp L_C
L_E:
    st = call @sa_io_write_all(3, &s, n)
    return

@ocaml_eprint_i64(n: i64) -> void:
L_ENTRY:
    neg = slt n, 0
    br neg -> L_NEG, L_POS
L_NEG:
    st = call @sa_io_write_all(3, &OCAML_MINUS, 1)
    m = sub 0, n
    call @ocaml_eprint_i64(m)
    return
L_POS:
    big = sge n, 10
    br big -> L_REC, L_DIG
L_REC:
    q = sdiv n, 10
    call @ocaml_eprint_i64(q)
    jmp L_DIG
L_DIG:
    r = srem n, 10
    c = add r, 48
    buf = stack_alloc 8
    store buf+0, c as u8
    st2 = call @sa_io_write_all(3, &buf, 1)
    !buf
    return

@ocaml_print_exn_arg(v: i64) -> void:
L_ENTRY:
    imm = and v, 1
    br imm -> L_IMM, L_BLK
L_IMM:
    n = ashr v, 1
    call @ocaml_eprint_i64(n)
    return
L_BLK:
    hdr = load v-8 as i64
    tag = and hdr, 255
    isstr = eq tag, 252
    br isstr -> L_STR, L_UNDER
L_STR:
    a = call @sa_io_write_all(3, &OCAML_QUOTE, 1)
    call @ocaml_eprint_str(v)
    b = call @sa_io_write_all(3, &OCAML_QUOTE, 1)
    return
L_UNDER:
    c = call @sa_io_write_all(3, &OCAML_UNDER, 1)
    return

// One exception value, recursively, because Fun.Finally_raised
// registers a custom printer in stock 4.14.1: it prints as
// Fun.Finally_raised: Failure("fin") rather than under its stored
// Stdlib name with an underscore argument. Its identifier is the
// fifteenth builtin, at bounce+160.
@ocaml_print_exn(exn: i64, bounce: i64) -> void:
L_ENTRY:
    hdr = load exn-8 as i64
    tag = and hdr, 255
    isid = eq tag, 248
    br isid -> L_CONST, L_ARGS0
L_CONST:
    id = add exn, 0
    nargs = 0
    jmp L_HEAD
L_ARGS0:
    id = load exn+0 as i64
    size = lshr hdr, 10
    nargs = sub size, 1
L_HEAD:
    fid = load bounce+160 as i64
    isf = eq id, fid
    br isf -> L_FIN, L_NAME
L_FIN:
    a0 = call @sa_io_write_all(3, &OCAML_FINALLY, 20)
    inner = load exn+8 as i64
    call @ocaml_print_exn(inner, bounce)
    return
L_NAME:
    name = load id+0 as i64
    call @ocaml_eprint_str(name)
    has = sgt nargs, 0
    br has -> L_SOME, L_DONE
L_SOME:
    mid = load bounce+48 as i64
    ism = eq id, mid
    br ism -> L_LOC, L_CHKA
L_CHKA:
    aid = load bounce+56 as i64
    isa = eq id, aid
    br isa -> L_LOC, L_PLAIN
L_LOC:
    tup = load exn+8 as i64
    b = call @sa_io_write_all(3, &OCAML_LPAREN, 1)
    file = load tup+0 as i64
    call @ocaml_print_exn_arg(file)
    c = call @sa_io_write_all(3, &OCAML_COMMA, 2)
    line = load tup+8 as i64
    call @ocaml_print_exn_arg(line)
    d = call @sa_io_write_all(3, &OCAML_COMMA, 2)
    col = load tup+16 as i64
    call @ocaml_print_exn_arg(col)
    e = call @sa_io_write_all(3, &OCAML_RPAREN, 1)
    jmp L_DONE
L_PLAIN:
    b2 = call @sa_io_write_all(3, &OCAML_LPAREN, 1)
    i = 0
L_LOOP:
    more = slt i, nargs
    br more -> L_ONE, L_END
L_ONE:
    first = eq i, 0
    br first -> L_ARG, L_SEP
L_SEP:
    c2 = call @sa_io_write_all(3, &OCAML_COMMA, 2)
L_ARG:
    w = add i, 1
    off = mul w, 8
    p = add exn, off
    v = load p+0 as i64
    call @ocaml_print_exn_arg(v)
    i = add i, 1
    jmp L_LOOP
L_END:
    e2 = call @sa_io_write_all(3, &OCAML_RPAREN, 1)
L_DONE:
    return

@ocaml_uncaught(bounce: i64) -> void:
L_ENTRY:
    a = call @sa_io_write_all(3, &OCAML_FATAL, 23)
    exn = load bounce+32 as i64
    call @ocaml_print_exn(exn, bounce)
    z = call @sa_io_write_all(3, &OCAML_NL, 1)
    return

// Digest's hex face, in the shape of the installed digest.ml: the
// digest is a 16-byte string, to_hex doubles it in lowercase, and
// from_hex takes both cases back. A bad length or digit answers the
// null word and the call site raises Invalid_argument with stock's
// message, because only the call site knows which name stock used.
@ocaml_digest_to_hex(d: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(d)
    bad = ne n, 16
    br bad -> L_BAD, L_OK
L_BAD:
    return 0
L_OK:
    r = call @ocaml_bytes_alloc(32)
    i = 0
L_C:
    more = slt i, 16
    br more -> L_B, L_E
L_B:
    p = add d, i
    x = load p+0 as u8
    hi = lshr x, 4
    lo = and x, 15
    j = mul i, 2
    c = call @ocaml_hex_digit(hi)
    q = add r, j
    store q+0, c as u8
    c2 = call @ocaml_hex_digit(lo)
    q2 = add q, 1
    store q2+0, c2 as u8
    i = add i, 1
    jmp L_C
L_E:
    return r

@ocaml_hex_digit(n: i64) -> i64:
L_ENTRY:
    small = slt n, 10
    br small -> L_D, L_A
L_D:
    r = add n, 48
    return r
L_A:
    r = add n, 87
    return r

@ocaml_digest_from_hex(s: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(s)
    bad = ne n, 32
    br bad -> L_BAD, L_OK
L_BAD:
    return 0
L_OK:
    r = call @ocaml_bytes_alloc(16)
    i = 0
L_C:
    more = slt i, 16
    br more -> L_B, L_E
L_B:
    j = mul i, 2
    p = add s, j
    a = load p+0 as u8
    p2 = add p, 1
    b = load p2+0 as u8
    da = call @ocaml_hex_value(a)
    bad2 = slt da, 0
    br bad2 -> L_BAD, L_1
L_1:
    db = call @ocaml_hex_value(b)
    bad3 = slt db, 0
    br bad3 -> L_BAD, L_2
L_2:
    hi = shl da, 4
    v = add hi, db
    q = add r, i
    store q+0, v as u8
    i = add i, 1
    jmp L_C
L_E:
    return r

@ocaml_hex_value(c: i64) -> i64:
L_ENTRY:
    d0 = sge c, 48
    br d0 -> L_D1, L_NO
L_D1:
    d1 = sle c, 57
    br d1 -> L_DIG, L_U0
L_DIG:
    r = sub c, 48
    return r
L_U0:
    u0 = sge c, 65
    br u0 -> L_U1, L_NO
L_U1:
    u1 = sle c, 70
    br u1 -> L_UP, L_L0
L_UP:
    r = sub c, 55
    return r
L_L0:
    l0 = sge c, 97
    br l0 -> L_L1, L_NO
L_L1:
    l1 = sle c, 102
    br l1 -> L_LO, L_NO
L_LO:
    r = sub c, 87
    return r
L_NO:
    return -1

// Environment, MD5 and entropy map onto sa_std, probed first (the
// readings live in komodo-evidence/sa-std-probes-3). sa_env_get
// answers the null word for an unset name and a real descriptor,
// length at +0 and bytes at +16, for one set to the empty string,
// which is exactly the distinction Sys.getenv needs for Not_found.
// Names compare by pointer and length, so a tag-252 string goes in
// without a NUL copy. One wrinkle to remember: a full arena also
// answers null, and nothing here can tell that from unset.
@ocaml_getenv(name: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(name)
    d = call @sa_env_get(&name, n)
    missing = eq d, 0
    br missing -> L_NO, L_OK
L_NO:
    return 0
L_OK:
    len = load d+0 as i64
    s = call @ocaml_bytes_alloc(len)
    src = add d, 16
    call @ocaml_copy_bytes(s, 0, src, 0, len)
    return s

// sa_md5 writes the raw sixteen bytes into the caller's buffer and
// nothing else, checked with sentinels on both sides, so the output
// can be the tag-252 digest string itself. Twenty-eight vectors
// matched hashlib, padding boundaries and a megabyte included. The
// incremental hash_new/update/digest family is a canned stub, so
// Digest.file in the IO section will read the file whole.
@ocaml_md5_string(s: i64, ofs: i64, len: i64) -> i64:
L_ENTRY:
    d = call @ocaml_bytes_alloc(16)
    src = add s, ofs
    st = call @sa_md5(&src, len, &d)
    return d

// caml_sys_random_seed: an int array of real entropy.
// sa_crypto_random_bytes issues getrandom and loops over partial
// reads, but it does not retry EINTR and can answer 6 with the
// buffer half full, so the loop here checks the status and asks
// again. If entropy never arrives the seed falls back to the clock
// and the pid, because self_init must not fail.
@ocaml_random_seed() -> i64:
L_ENTRY:
    buf = stack_alloc 64
    tries = 0
L_TRY:
    st = call @sa_crypto_random_bytes(&buf, 64)
    ok = eq st, 0
    br ok -> L_HAVE, L_AGAIN
L_AGAIN:
    tries = add tries, 1
    more = slt tries, 16
    br more -> L_TRY, L_FALL
L_FALL:
    t = call @sa_time_unix_ns()
    pid = call @sa_std_process_id()
    i = 0
L_FC:
    fmore = slt i, 8
    br fmore -> L_FB, L_HAVE
L_FB:
    t = mul t, 6364136223846793005
    t = add t, pid
    off = mul i, 8
    p = add buf, off
    store p+0, t as i64
    i = add i, 1
    jmp L_FC
L_HAVE:
    a = call @ocaml_alloc(16, 0)
    i = 0
L_C:
    cmore = slt i, 16
    br cmore -> L_B, L_E
L_B:
    off = mul i, 4
    p = add buf, off
    w = load p+0 as i64
    v = and w, 1073741823
    tagged = shl v, 1
    tagged = add tagged, 1
    o2 = mul i, 8
    q = add a, o2
    store q+0, tagged as i64
    i = add i, 1
    jmp L_C
L_E:
    !buf
    return a

// caml_hash, exact. The hash value is observable, and the bucket
// array in the vendored hashtbl.ml only gives stock iteration order
// if this agrees with stock word for word, so the algorithm was
// recovered against the installed 4.14.1 rather than remembered:
// MIX and the finalizer are invertible, which let single-value
// hashes be read backwards to the word that was mixed, and the
// result then matched stock on thousands of directed and random
// cases (komodo-evidence/caml-hash/SPEC.md). The corners that
// matter: a 64-bit integer folds to one word before one MIX, with
// a sign term for intnat that Int64 does not have; count is tested
// at the loop head, so count <= 0 mixes nothing at all, not even a
// header; limit below zero or past 256 becomes 256 while 0 stays
// 0, and the root always takes a slot; a header is tag | size<<10
// truncated to 32 bits, never the word in memory.
//
// One shape differs from stock on purpose. Stock tells a code
// pointer from a block by address class, and we have no heap range
// to test against, so queue entries carry a raw flag and a
// closure's code field enters the queue marked raw. The observable
// result is the same kind of thing stock does: closures are not
// special, every field queues, the environment counts, and the
// concrete value depends on a code address either way.
@ocaml_hash_mix(h: i64, w0: i64) -> i64:
L_ENTRY:
    w = mul w0, 3432918353
    w = and w, 4294967295
    a = shl w, 15
    b = lshr w, 17
    w = or a, b
    w = and w, 4294967295
    w = mul w, 461845907
    w = and w, 4294967295
    h = xor h, w
    a = shl h, 13
    b = lshr h, 19
    h = or a, b
    h = and h, 4294967295
    h = mul h, 5
    h = add h, 3864292196
    h = and h, 4294967295
    return h

@ocaml_hash_final(h: i64) -> i64:
L_ENTRY:
    a = lshr h, 16
    h = xor h, a
    h = mul h, 2246822507
    h = and h, 4294967295
    a = lshr h, 13
    h = xor h, a
    h = mul h, 3266489909
    h = and h, 4294967295
    a = lshr h, 16
    h = xor h, a
    return h

// intnat folds with a sign term; Int64 folds without one, so the
// two disagree on every negative value and must not share code.
@ocaml_hash_intnat(h: i64, d: i64) -> i64:
L_ENTRY:
    lo = and d, 4294967295
    hi = lshr d, 32
    v = xor lo, hi
    neg = slt d, 0
    br neg -> L_NEG, L_GO
L_NEG:
    v = xor v, 4294967295
L_GO:
    r = call @ocaml_hash_mix(h, v)
    return r

@ocaml_hash_int64(h: i64, d: i64) -> i64:
L_ENTRY:
    lo = and d, 4294967295
    hi = lshr d, 32
    v = xor lo, hi
    r = call @ocaml_hash_mix(h, v)
    return r

@ocaml_hash_double(h: i64, bits: i64) -> i64:
L_ENTRY:
    mz = eq bits, -9223372036854775808
    br mz -> L_ZERO, L_CHK
L_ZERO:
    bits = 0
    jmp L_GO
L_CHK:
    nan = call @ocaml_float_is_nan(bits)
    br nan -> L_NAN, L_GO
L_NAN:
    bits = 9218868437227405313
L_GO:
    lo = and bits, 4294967295
    h = call @ocaml_hash_mix(h, lo)
    hi = lshr bits, 32
    h = call @ocaml_hash_mix(h, hi)
    return h

// Murmur shape: whole little-endian words, then the tail packed the
// same way, then the length xored in without a MIX. No truncation,
// a long string mixes all of itself.
@ocaml_hash_string(h: i64, s: i64) -> i64:
L_ENTRY:
    n = call @ocaml_str_len(s)
    i = 0
L_C:
    j = add i, 4
    more = sle j, n
    br more -> L_B, L_TAIL
L_B:
    w = 0
    k = 0
L_W:
    wmore = slt k, 4
    br wmore -> L_WB, L_WE
L_WB:
    t = add i, k
    p = add s, t
    c = load p+0 as u8
    sh = mul k, 8
    c = shl c, sh
    w = or w, c
    k = add k, 1
    jmp L_W
L_WE:
    h = call @ocaml_hash_mix(h, w)
    i = add i, 4
    jmp L_C
L_TAIL:
    left = sub n, i
    none = eq left, 0
    br none -> L_LEN, L_TB
L_TB:
    w = 0
    k = 0
L_TW:
    wmore = slt k, left
    br wmore -> L_TWB, L_TWE
L_TWB:
    t = add i, k
    p = add s, t
    c = load p+0 as u8
    sh = mul k, 8
    c = shl c, sh
    w = or w, c
    k = add k, 1
    jmp L_TW
L_TWE:
    h = call @ocaml_hash_mix(h, w)
L_LEN:
    nn = and n, 4294967295
    h = xor h, nn
    return h

@ocaml_hash(count: i64, limit: i64, seed: i64, x: i64) -> i64:
L_ENTRY:
    h = and seed, 4294967295
    neg = slt limit, 0
    br neg -> L_CAP, L_CHKCAP
L_CHKCAP:
    big = sgt limit, 256
    br big -> L_CAP, L_GO
L_CAP:
    limit = 256
L_GO:
    q = stack_alloc 4096
    store q+0, x as i64
    store q+8, 0 as i64
    head = 0
    tail = 1
    limit = sub limit, 1
L_LOOP:
    have = slt head, tail
    br have -> L_CHKC, L_DONE
L_CHKC:
    pos = sgt count, 0
    br pos -> L_POP, L_DONE
L_POP:
    off = mul head, 16
    p = add q, off
    v = load p+0 as i64
    raw = load p+8 as i64
    head = add head, 1
    br raw -> L_RAW, L_FWD
L_RAW:
    h = call @ocaml_hash_intnat(h, v)
    count = sub count, 1
    jmp L_LOOP
L_FWD:
    odd = and v, 1
    br odd -> L_IMM, L_BLK
L_IMM:
    h = call @ocaml_hash_intnat(h, v)
    count = sub count, 1
    jmp L_LOOP
L_BLK:
    hdr = load v-8 as i64
    tag = and hdr, 255
    isf = eq tag, 250
    br isf -> L_STEP, L_DISP
L_STEP:
    v = load v+0 as i64
    jmp L_FWD
L_DISP:
    size = lshr hdr, 10
    t = eq tag, 252
    br t -> L_STR, L_D1
L_STR:
    h = call @ocaml_hash_string(h, v)
    count = sub count, 1
    jmp L_LOOP
L_D1:
    t = eq tag, 253
    br t -> L_FLT, L_D2
L_FLT:
    bits = load v+0 as i64
    h = call @ocaml_hash_double(h, bits)
    count = sub count, 1
    jmp L_LOOP
L_D2:
    t = eq tag, 254
    br t -> L_FARY, L_D3
L_FARY:
    i = 0
L_FC:
    more = slt i, size
    br more -> L_FCHK, L_LOOP
L_FCHK:
    pos = sgt count, 0
    br pos -> L_FB, L_LOOP
L_FB:
    off = mul i, 8
    p = add v, off
    bits = load p+0 as i64
    h = call @ocaml_hash_double(h, bits)
    count = sub count, 1
    i = add i, 1
    jmp L_FC
L_D3:
    t = eq tag, 248
    br t -> L_OBJ, L_D4
L_OBJ:
    idw = load v+8 as i64
    id = ashr idw, 1
    h = call @ocaml_hash_intnat(h, id)
    count = sub count, 1
    jmp L_LOOP
L_D4:
    t = eq tag, 255
    br t -> L_CUS, L_D5
L_CUS:
    kind = load v+0 as i64
    data = load v+8 as i64
    t = eq kind, 32
    br t -> L_C32, L_C1
L_C32:
    w = and data, 4294967295
    h = call @ocaml_hash_mix(h, w)
    jmp L_CDONE
L_C1:
    t = eq kind, 64
    br t -> L_C64, L_CNAT
L_C64:
    h = call @ocaml_hash_int64(h, data)
    jmp L_CDONE
L_CNAT:
    h = call @ocaml_hash_intnat(h, data)
L_CDONE:
    count = sub count, 1
    jmp L_LOOP
L_D5:
    t = eq tag, 251
    br t -> L_LOOP, L_ORD
L_ORD:
    hw = shl size, 10
    hw = or hw, tag
    hw = and hw, 4294967295
    h = call @ocaml_hash_mix(h, hw)
    i = 0
L_QC:
    more = slt i, size
    br more -> L_QCHK, L_LOOP
L_QCHK:
    room = sgt limit, 0
    br room -> L_QB, L_LOOP
L_QB:
    off = mul i, 8
    p = add v, off
    fld = load p+0 as i64
    israw = 0
    isc = eq tag, 247
    br isc -> L_QCLO, L_QPUT
L_QCLO:
    first = eq i, 0
    br first -> L_QRAW, L_QPUT
L_QRAW:
    israw = 1
L_QPUT:
    o2 = mul tail, 16
    p2 = add q, o2
    store p2+0, fld as i64
    store p2+8, israw as i64
    tail = add tail, 1
    limit = sub limit, 1
    i = add i, 1
    jmp L_QC
L_DONE:
    h = call @ocaml_hash_final(h)
    r = and h, 1073741823
    !q
    return r

|}

(* Exits that do not exist yet must not even be declared: separate
   linking refuses an exit-99 stub, rightly, and a no-DCE build
   keeps every runtime wrapper. Off, the wrapper answers -38
   (ENOSYS) and unix.ml's capability check has already refused by
   name before anyone gets here. *)
let runtime_for_exits () =
  let s = ref runtime in
  let sub a b =
    let buf = Buffer.create (String.length !s) in
    let n = String.length a in
    let rec go i =
      if i + n <= String.length !s && String.sub !s i n = a then begin
        Buffer.add_string buf b; go (i + n)
      end else if i < String.length !s then begin
        Buffer.add_char buf !s.[i]; go (i + 1)
      end
    in
    go 0; s := Buffer.contents buf
  in
  if not (has_exit "sigmask") then begin
    sub "@extern sa_sigprocmask(how: i32, set: u64, &old: ptr) -> i32\n" "";
    sub "@extern sa_sigpending(&out: ptr) -> i32\n" "";
    sub "r = call @sa_sigprocmask(how, mask, &out)" "r = -38";
    sub "r = call @sa_sigpending(&out)" "r = -38"
  end;
  if not (has_exit "itimer") then begin
    sub "@extern sa_setitimer(which: i64, interval_ns: i64, value_ns: i64, &old_interval: ptr, &old_value: ptr) -> i64\n" "";
    sub "@extern sa_getitimer(which: i64, &interval: ptr, &value: ptr) -> i64\n" "";
    sub "r = call @sa_setitimer(which, iv, v, &out, &o2)" "r = -38";
    sub "r = call @sa_getitimer(which, &out, &o2)" "r = -38"
  end;
  !s

(* One structure the initialization chunker is partway through: the
   unit itself, or a submodule, include or open it descended into.
   A chunk boundary can fall anywhere in the stack, which is the
   whole point -- ococ's Pty.Persistent is one structure item of
   2,861 instructions, and a chunker that only cuts between a
   unit's own items cannot cut it at all. Nothing about the order
   changes: the stack runs items in exactly the sequence
   gen_structure would have, effects, exception declarations and
   module registration included, and a frame's finish is the code
   gen_structure runs after the nested structure (the constraint,
   bind_module, registration, or an include's bind_signature),
   deferred until the frame empties, in whichever chunk that is.

   What makes a boundary inside a submodule cheap is Flatten mode
   itself. Every value a finished item produced already sits in a
   global slot, so the module tables on the stack hold slots and
   never registers -- table_has_reg below refuses loudly if that
   ever stops being true, rather than emitting a register name from
   a chunk that no longer exists. The only registers that travel
   are the environment entries the remaining items still mention
   by identifier, and free_of_items answers that for the whole
   stack at once: identifiers are unique across nesting, the
   innermost remainder runs first, and a parent item reaches a
   submodule through its slots, never through the submodule's own
   identifiers. An include's fresh names do not exist until its
   finish binds them, and the finish loads them from slots, so a
   boundary inside the included structure owes them nothing. *)
type init_frame = {
  mutable fr_items : structure_item list;
  fr_structure : structure;
  fr_prefix : string option;
  mutable fr_m : module_runtime;
  fr_finish : func -> env -> module_runtime -> env;
}

let rec table_has_reg m =
  let reg = function LReg _ -> true | LField _ -> false in
  List.exists (fun (_, l, _) -> reg l) m.mr_values
  || List.exists (fun (_, l) -> reg l) m.mr_exns
  || List.exists (fun (_, sub) -> table_has_reg sub) m.mr_modules
  || (match m.mr_functor with Some i -> reg i.fn_clos | None -> false)
  || (match m.mr_self with Some l -> reg l | None -> false)

(* A module expression the chunker can walk into: a structure, with
   any signature constraints around it turned into a finish step.
   Constraining a signature emits no code in Flatten mode -- hidden
   values keep their slots and only stop being reachable by name --
   so it is safe in whichever chunk the structure ends. Functors,
   applications, aliases and unpacks stay single items for
   gen_structure: a functor body is its own closure with its own
   budget, and an application is a call. *)
let rec structure_of_module me =
  match me.mod_desc with
  | Tmod_structure s -> Some (s, fun _f env m -> (env, m))
  | Tmod_constraint (inner, mty, _, _) ->
      Option.map
        (fun (s, fin) ->
          ( s,
            fun f env m ->
              let env, m = fin f env m in
              ( env,
                constrain_module f env me.mod_loc m
                  (layout_of me.mod_loc me.mod_env mty) ) ))
        (structure_of_module inner)
  | _ -> None

(* ---------- one unit at a time, then a link ---------- *)

(* What a unit's generation produces, as plain data. The text sits
   in the four sections the linked file prints, because the backend
   and DCE read sections in that order and a fragment should not
   have to know why. Slots inside the text are still symbolic, the
   table is what later units consult, and nothing here holds a
   closure or a Typedtree, so Marshal can carry it to a cache file
   or back from a worker process. bin/dce.ml's fragment was shaped
   for this; this is the generator's side of the same cut, and DCE
   still runs on the linked program, because liveness is a property
   of the program and not of a unit. *)
type unit_fragment = {
  uf_key : string;
  uf_name : string;
  uf_slots : int;
  uf_inits : string list; (* init chunks, in the order main calls them *)
  uf_fn_names : string list;
  uf_vtables : string;
  uf_consts : string;
  uf_bodies : string;
  uf_init_text : string;
  (* The four sections' digests, in that order, computed where the
     fragment is finished -- in a worker, in parallel, on the build
     that generates the unit -- and carried through the unit cache.
     DCE keys its summaries on section digests; without these an edit
     build re-hashed every unchanged unit's text to learn that. *)
  uf_digests : string * string * string * string;
  uf_table : module_runtime;
  uf_consulted : (string * string option) list;
  uf_vqueries : (string * bool) list;
}

(* A bundle child still running while the user phase type-checks
   around it. The scheduler in the driver owns the protocol; this is
   only the handle, at top level because OCaml has no local record
   types. *)
type bundle_job = {
  bj_pid : int;
  bj_key : string;
  bj_result : string option;
  bj_tables_file : string;
  bj_started : float;
  mutable bj_status : Unix.process_status option;
  mutable bj_fragments : unit_fragment list option;
}

(* Each unit initializes in its own functions, never in main. That is
   the size fix that mattered most: every vendored unit used to land
   in one main, and the sweep's main had reached 8896 lines against
   sci's 2000 warning and 5000 wall. A unit still splits further at
   structure-item boundaries when a chunk passes the budget, with
   the live environment spilled to a block the next chunk reloads;
   flattened values already sit in slots, so the block only carries
   registers. An exception leaves the chunk on the return channel
   and main checks the flag after every call, which keeps the
   uncaught diagnostic exactly where it was. *)
let gen_unit_init ~vendored_here ctx unit_name structure =
  let init_funcs = ref [] in
  let init_names = ref [] in
  (* A vendored standard library unit's exceptions carry the
     Stdlib prefix stock stores in them: Queue.Empty is
     Stdlib.Queue.Empty and Scan_failure is
     Stdlib.Scanf.Scan_failure, both probed. Unix and the
     Camlinternal units really are top-level --
     CamlinternalFormat.Type_mismatch escapes through the
     ignored-reader ambiguity scanf.ml describes, and an
     uncaught Unix_error must not grow a prefix either --
     libraries keep their own names, and so does a user unit.
     Vendored units come first, so the first unit with a name
     the closure included is the vendored one and a later
     namesake is the user's, which is the lone buffer.ml case. *)
  let unit_prefix =
    if
      vendored_here
      && not (List.mem_assoc unit_name library_units)
      && unit_name <> "Unix"
      && not (String.starts_with ~prefix:"Camlinternal" unit_name)
    then "Stdlib." ^ unit_name
    else unit_name
  in
  let root =
    { fr_items = structure.str_items; fr_structure = structure;
      fr_prefix = Some unit_prefix; fr_m = empty_module;
      fr_finish = (fun _f env _m -> env) }
  in
  let stack = ref (if structure.str_items = [] then [] else [ root ]) in
  let env = ref [] in
  let carry = ref None in
  (* One step of the stack: finish an emptied frame, descend
     into a nested structure, or generate one ordinary item
     through gen_structure exactly as before. Descending emits
     nothing, so the caller does not count it as progress; a
     finish can emit an include's whole signature binding, so
     it counts, and the budget check before it means a large
     finish starts a fresh chunk rather than overrunning the
     one the structure ended in. *)
  let step g =
    let fr = List.hd !stack in
    match fr.fr_items with
    | [] ->
        stack := List.tl !stack;
        env := fr.fr_finish g !env fr.fr_m;
        true
    | item :: rest ->
        fr.fr_items <- rest;
        let descend sub_structure prefix finish =
          stack :=
            { fr_items = sub_structure.str_items;
              fr_structure = sub_structure; fr_prefix = prefix;
              fr_m = empty_module; fr_finish = finish }
            :: !stack;
          false
        in
        let leaf () =
          let env', m' =
            gen_structure ~m0:fr.fr_m g !env ~prefix:fr.fr_prefix
              ~mode:Flatten
              { fr.fr_structure with str_items = [ item ] }
          in
          env := env'; fr.fr_m <- m';
          true
        in
        (match item.str_desc with
         | Tstr_module mb
           when stdlib_alias_of_module mb.mb_expr = None -> (
             match structure_of_module mb.mb_expr with
             | None -> leaf ()
             | Some (sub, constrain) ->
                 let name = mb.mb_name.txt in
                 let sub_prefix =
                   match (fr.fr_prefix, name) with
                   | Some p, Some n -> Some (p ^ "." ^ n)
                   | None, _ -> None
                   | Some _, None -> fr.fr_prefix
                 in
                 descend sub sub_prefix (fun g env m ->
                     let env, sub = constrain g env m in
                     let env, sub =
                       bind_module g env Flatten mb.mb_loc mb.mb_id
                         mb.mb_expr.mod_type mb.mb_expr.mod_env sub
                     in
                     (match mb.mb_id with
                      | Some id ->
                          module_idents := (id, sub) :: !module_idents
                      | None -> ());
                     (match name with
                      | Some n ->
                          fr.fr_m <-
                            { fr.fr_m with
                              mr_modules = (n, sub) :: fr.fr_m.mr_modules }
                      | None -> ());
                     env))
         | Tstr_include incl -> (
             match structure_of_module incl.incl_mod with
             | None -> leaf ()
             | Some (sub, constrain) ->
                 descend sub fr.fr_prefix (fun g env m ->
                     let env, src = constrain g env m in
                     let env, included =
                       bind_signature g env Flatten item.str_loc
                         incl.incl_mod.mod_env src incl.incl_type
                     in
                     fr.fr_m <-
                       { fr.fr_m with
                         mr_values =
                           included.mr_values @ fr.fr_m.mr_values;
                         mr_exns = included.mr_exns @ fr.fr_m.mr_exns;
                         mr_modules =
                           included.mr_modules @ fr.fr_m.mr_modules };
                     env))
         | Tstr_open od -> (
             match structure_of_module od.open_expr with
             | None -> leaf ()
             | Some (sub, constrain) ->
                 descend sub None (fun g env m ->
                     let env, src = constrain g env m in
                     let env, _ =
                       bind_signature g env Flatten item.str_loc
                         od.open_expr.mod_env src od.open_bound_items
                     in
                     env))
         | _ -> leaf ())
  in
  while !stack <> [] do
    ctx.uc_init <- ctx.uc_init + 1;
    let name =
      Printf.sprintf "ocaml_init_%s_%d" ctx.uc_key ctx.uc_init
    in
    let gb = rename "bounce" in
    let g = new_func gb in
    let carry_param = rename "carry" in
    (match !carry with
     | None -> ()
     | Some ids ->
         (* The carry block roots everything in it, so the loads
            need no mirrors of their own: ococ's machine_link
            carries hundreds of registers between chunks, and a
            mirror each pushed a chunk past 2,000 lines on
            bookkeeping alone. One copy roots the block. *)
         let root = rename "carry_root" in
         emit g "%s = add %s, 0" root carry_param;
         g.shadow_on <- false;
         env :=
           List.mapi
             (fun i id ->
               let v = rename (Ident.name id) in
               emit g "%s = load %s+%d as i64" v carry_param (8 * i);
               (id, Reg v))
             ids;
         g.shadow_on <- true);
    let progressed = ref false in
    while
      !stack <> []
      && ((not !progressed)
          || g.lines
             <= line_budget
                - (match !carry with
                   | Some ids -> List.length ids
                   | None -> 0))
    do
      if step g then progressed := true
    done;
    let result =
      if !stack = [] then imm_reg g 0L
      else begin
        (* Only the registers the remaining items still mention
           travel. Carrying the whole environment was quadratic
           in a way small units never showed: the loads and their
           mirrors count toward the line budget, so a unit with
           five hundred top-level bindings reached a chunk per
           binding, each chunk reloading and restoring everything
           before it -- 187,000 lines for five hundred one-line
           functions, measured. The real target has a 17,800-line
           cli.ml. Free-variable analysis already knows exactly
           what a structure mentions from outside itself, because
           functor captures depend on it; a register it misses
           would fail loudly at the lookup, not silently. Values
           the remaining items reach through slots need no
           register at all, which is most of them. *)
        (* The tables on the stack cross the boundary as they
           are, which is only honest while they hold slots. *)
        if List.exists (fun fr -> table_has_reg fr.fr_m) !stack then
          unsupported Location.none
            "initialization of %s needs a chunk boundary, but a \
             module table on the stack holds a register rather \
             than a slot (Flatten mode slots everything a \
             finished item produced, so this is a compiler bug \
             or a shape that needs slotting first)"
            unit_name;
        let wanted =
          free_of_items (List.concat_map (fun fr -> fr.fr_items) !stack)
        in
        let ids =
          List.fold_left
            (fun a (id, _) ->
              if
                List.exists (Ident.same id) a
                || not (List.exists (Ident.same id) wanted)
              then a
              else a @ [ id ])
            [] !env
        in
        carry := Some ids;
        alloc_block g 0
          (List.map
             (fun id ->
               match lookup !env id with Some (Reg r) -> r | None -> assert false)
             ids)
      end
    in
    return_chunk g result;
    init_funcs := (name, gb, carry_param, g) :: !init_funcs;
    init_names := name :: !init_names
  done;
  (List.rev !init_names, List.rev !init_funcs, root.fr_m)

(* Which bodies in a group can return with the bounce flag set, and
   what that answer is good for once the bodies exist.

   A caller is often generated before its callee: init chunks run
   before any body drains, a recursive group registers all its
   members before generating one, a body registers the inner
   function it is about to call, and the vendored bundle drains only
   after every vendored init. Those sites therefore carry the flag
   test on the assumption that the callee bounces, and this pass
   takes the test back out where the drained body proves otherwise.
   Generating the group twice would learn the same fact at the price
   of the frontend's whole cold bill, and predicting it from the
   Typedtree would have to re-derive the outlining budget, which
   bounces a big tail expression for reasons no syntax walk can see;
   the emitted text is the only exact witness, and [emit_bounce]
   already marks it as it writes.

   The shape removed is the one [apply_known] writes and nothing
   looser: the direct call, its shadow mirror and the shadow-top
   restore stay, and the six lines after them go only when they are
   the flag load, the branch, both labels, the trampoline call on
   the same buffer into the same register, and its mirror. A
   L_BOUNCE_ branch in any other shape refuses loudly rather than
   being kept quietly, because that would mean the emission moved
   and this pass is reading a compiler that no longer exists. A
   callee the group did not drain keeps its test: an earlier unit's
   table already said whether it bounces, so a test still standing
   for one is a test its body earned.

   The table gets the same answers, which is what carries the fact
   across units. Entries naming code this group drained take the
   drained answer; entries naming an earlier unit's code -- an
   alias, an include, a re-export -- keep the answer they arrived
   with, because that unit's group already patched it. The digest
   of the table therefore moves when a body starts or stops
   bouncing, and a dependent unit's cache entry refuses the hit and
   regenerates its sites, which is exactly the correctness the fact
   needs: a site without a test is only right while the callee
   really cannot bounce. *)
let patch_bounce_facts facts table =
  let rec go m =
    { m with
      mr_values =
        List.map
          (fun (n, l, c) ->
            ( n, l,
              Option.map
                (fun (name, arity, bounces) ->
                  ( name, arity,
                    Option.value (Hashtbl.find_opt facts name)
                      ~default:bounces ))
                c ))
          m.mr_values;
      mr_modules = List.map (fun (n, sub) -> (n, go sub)) m.mr_modules }
  in
  go table

let drop_settled_bounce_tests facts text =
  let contains p =
    let n = String.length p in
    let rec go i =
      match String.index_from_opt text i p.[0] with
      | None -> false
      | Some i -> (i + n <= String.length text && starts_at text i p) || go (i + 1)
    in
    go 0
  in
  if Hashtbl.length facts = 0 || not (contains "L_BOUNCE_") then text
  else begin
    let find s p =
      let n = String.length p in
      let rec go i =
        match String.index_from_opt s i p.[0] with
        | None -> None
        | Some i when i + n <= String.length s && starts_at s i p -> Some i
        | Some i -> if i + n > String.length s then None else go (i + 1)
      in
      go 0
    in
    let ends s p =
      String.length s >= String.length p
      && starts_at s (String.length s - String.length p) p
    in
    (* "    t4 = call @ocaml_fn_...(clos, v_argbuf, bounce)":
       the register written and the code named. *)
    let direct_call s =
      match find s " = call @ocaml_fn_" with
      | Some i when starts_at s 0 "    " -> (
          let j = i + String.length " = call @" in
          match String.index_from_opt s j '(' with
          | Some k ->
              Some (String.sub s 4 (i - 4), String.sub s j (k - j))
          | None -> None)
      | _ -> None
    in
    let flag_load s =
      match find s " = load " with
      | Some i when starts_at s 0 "    " && ends s "+0 as i64" ->
          let j = i + String.length " = load " in
          Some
            ( String.sub s 4 (i - 4),
              String.sub s j (String.length s - String.length "+0 as i64" - j) )
      | _ -> None
    in
    let bounce_branch s =
      match find s " -> L_BOUNCE_" with
      | Some i when starts_at s 0 "    br " -> (
          let j = i + String.length " -> " in
          match String.index_from_opt s j ',' with
          | Some k ->
              Some
                ( String.sub s 7 (i - 7), String.sub s j (k - j),
                  String.sub s (k + 2) (String.length s - k - 2) )
          | None -> None)
      | _ -> None
    in
    let shadow s = starts_at s 0 "    store v_shadow+" in
    (* The branches are found by offset and the text between the
       deletions is copied in spans, because splitting a unit into
       lines to delete a few hundred of them cost more frontend CPU
       on ococ than the backend saved reading the shorter text:
       the worker pool went from 31.9 to 35.1s, and a compile-time
       section cannot pay that toll at the first gate it meets. *)
    let n = String.length text in
    let line_start i =
      if i = 0 then 0
      else
        match String.rindex_from_opt text (i - 1) '\n' with
        | Some j -> j + 1
        | None -> 0
    in
    let line_end i =
      match String.index_from_opt text i '\n' with Some j -> j | None -> n
    in
    let line a = String.sub text a (line_end a - a) in
    let before a = if a = 0 then None else Some (line_start (a - 1)) in
    let after a =
      let e = line_end a in
      if e >= n then None else Some (e + 1)
    in
    let deletions = ref [] in
    (* The B, not the L: labels are a sixth of the text and every
       one starts with L_, while a capital B outside a bounce
       branch is a module name in a function name. The same pass
       over the same text, with an order of magnitude fewer false
       starts for [starts_at] to refuse. *)
    let rec scan i =
      if i >= n then ()
      else
      match String.index_from_opt text i 'B' with
      | None -> ()
      | Some j when j < 2 || not (starts_at text (j - 2) "L_BOUNCE_") ->
          scan (j + 1)
      | Some j ->
          let i = j - 2 in
          let br = line_start i in
          (match bounce_branch (line br) with
           | None -> scan (line_end br + 1)
           | Some (tested, lb, lo) ->
               let shape =
                 match before br with
                 | Some l3 -> (
                     match before l3 with
                     | Some l2 -> (
                         match before l2 with
                         | Some l1 -> (
                             match before l1 with
                             | Some l0 -> Some (l0, l1, l2, l3)
                             | None -> None)
                         | None -> None)
                     | None -> None)
                 | None -> None
               in
               let rest =
                 match after br with
                 | Some l5 -> (
                     match after l5 with
                     | Some l6 -> (
                         match after l6 with
                         | Some l7 -> (
                             match after l7 with
                             | Some l8 -> Some (l5, l6, l7, l8)
                             | None -> None)
                         | None -> None)
                     | None -> None)
                 | None -> None
               in
               (match (shape, rest) with
                | Some (l0, l1, l2, l3), Some (l5, l6, l7, l8) -> (
                    match (direct_call (line l0), flag_load (line l3)) with
                    | Some (reg, callee), Some (flag, bounce)
                      when shadow (line l1)
                           && starts_at (line l2) 0 "    store "
                           && find (line l2) "+40, " <> None
                           && tested = flag && line l5 = lb ^ ":"
                           && line l8 = lo ^ ":"
                           && starts_at (line l6) 0
                                (Printf.sprintf
                                   "    %s = call @ocaml_run_bounce(%s)" reg
                                   bounce)
                           && shadow (line l7) ->
                        if Hashtbl.find_opt facts callee = Some false then
                          deletions :=
                            (l3, min n (line_end l8 + 1)) :: !deletions;
                        scan (line_end l8 + 1)
                    | _ ->
                        failwith
                          ("ocaml-sa: a bounce branch stands in a shape \
                            apply_known does not write (" ^ line br
                           ^ "), so the settled-test pass refuses to \
                              guess at it"))
                | _ ->
                    failwith
                      ("ocaml-sa: a bounce branch stands where the text \
                        around it runs out (" ^ line br
                       ^ "), so the settled-test pass refuses to guess \
                          at it")))
    in
    scan 0;
    match List.rev !deletions with
    | [] -> text
    | deletions ->
        let b = Buffer.create n in
        let pos =
          List.fold_left
            (fun pos (a, z) ->
              Buffer.add_substring b text pos (a - pos);
              z)
            0 deletions
        in
        Buffer.add_substring b text pos (n - pos);
        Buffer.contents b
  end

(* Drain the code queue into one buffer per unit. A function body can
   register further functions, and they belong to the unit whose
   body found them, which the context on the code definition already
   says. The bundle of vendored units drains after all of them have
   initialized, exactly as the whole-program driver did, because a
   vendored body may consult a vendored table its declared
   dependencies do not list; a user unit drains alone, because
   ocamldep's order means everything it can name is already done. *)
let drain_bodies () =
  let bufs = ref [] in
  let facts = Hashtbl.create 1024 in
  while not (Queue.is_empty code_queue) do
    let cd = Queue.pop code_queue in
    current_ctx := cd.cd_ctx;
    let bodies =
      match List.assoc_opt cd.cd_ctx.uc_key !bufs with
      | Some b -> b
      | None ->
          let b = Buffer.create 262144 in
          bufs := (cd.cd_ctx.uc_key, b) :: !bufs;
          b
    in
    let clos = rename "clos" and argp = rename "args" in
    let bounce = rename "bounce" in
    let g = new_func bounce in
    let env =
      List.mapi
        (fun i id ->
          let v = rename (Ident.name id) in
          emit g "%s = load %s+%d as i64" v clos (8 * (3 + i));
          (id, Reg v))
        cd.cd_captures
    in
    let regs = List.map (fun p -> rename p.p_name) cd.cd_params in
    List.iteri
      (fun i r -> emit g "%s = load %s+%d as i64" r argp (8 * i))
      regs;
    let env =
      List.filter_map
        (fun (p, r) -> Option.map (fun i -> (i, Reg r)) p.p_id)
        (List.combine cd.cd_params regs)
      @ env
    in
    (* The preemption budget is spent here, at the one place every
       entry into generated code passes, however the caller reached
       it -- a direct call, ocaml_apply's indirect call, a bounce
       the general loop picked up. It used to sit in ocaml_apply,
       which a direct call would have had to copy to every call
       site; once per function is the same accounting for a
       fraction of the text, and the captures and parameters are
       already mirrored in this frame when a switch can happen.
       The self tail call keeps its own tick before the jump,
       because a loop that never re-enters never passes here. The
       tick itself waits until the body exists, below: a function
       that calls no generated code returns in bounded time
       whatever it does -- a tail bounce included, since the
       trampoline that picks the bounce up ticks per turn -- so
       ococ's nine thousand leaves neither pay the budget at
       runtime nor carry its eight lines. *)
    let tick_at = Buffer.length g.buf in
    g.lines <- g.lines + 8 (* the tick, counted whether or not it lands *);
    recur_label g;
    (* Patterns and defaults run in parameter order, which is
       observable when both can fail: stock runs a default written
       before a failing pattern first, and the pattern first when
       the pattern comes first. Probed both ways. *)
    let env =
      List.fold_left2
        (fun env p r ->
          let env =
            match p.p_pat with
            | None -> env
            | Some pat ->
                let lp = fresh_label g "PARAMFAIL" in
                let lo = fresh_label g "PARAMOK" in
                let bs = gen_pat g env r pat ~lfail:lp in
                let env = bind_pat g env bs in
                if label_referenced g lp then begin
                  emit g "jmp %s" lo;
                  label g lp;
                  raise_loc_exn g "Match_failure" pat.pat_loc;
                  label g lo
                end;
                env
          in
          match p.p_default with
          | None -> env
          | Some vb -> gen_binding g env env vb)
        env cd.cd_params regs
    in
    let self = Option.map (fun id -> (id, regs)) cd.cd_self in
    (match cd.cd_body with
     | Expr e -> gen_tail g env self e
     | Custom gen_body -> gen_body g env regs
     | Apply_row (fn_id, row) ->
         let reg_of id =
           match lookup env id with
           | Some (Reg r) -> r
           | None -> failwith "label wrapper word not bound"
         in
         emit_bounce g (reg_of fn_id) (List.map reg_of row)
     | Match_param (pid, mloc, cases) ->
         let s =
           match lookup env pid with
           | Some (Reg r) -> r
           | _ -> failwith "match parameter not bound"
         in
         gen_cases g env s (fst (split_cases cases))
           ~cont:(tail_cont g self)
           ~fallthrough:(fun h _ -> raise_loc_exn h "Match_failure" mloc));
    (* The shared exception exit closes the body when some check
       wanted one, and a body that already ends in a terminator
       needs nothing after it. Only a body left standing on a label
       or an instruction gets the dummy return SA requires. *)
    finish_body g;
    Hashtbl.replace facts cd.cd_name g.bounced;
    if g.lines > fn_limit then
      unsupported Location.none
        "generated function %s still has %d lines after outlining \
         (sci warns past 2000 and refuses past 5000; this shape \
         needs a finer split than the frontend has yet, and it \
         refuses here rather than handing the backend a function \
         it must reject)"
        cd.cd_name g.lines;
    Printf.bprintf bodies "\n@%s(%s: i64, %s: i64, %s: i64) -> i64:\nL_ENTRY:\n"
      cd.cd_name clos argp bounce;
    if g.max_args > 0 then
      Printf.bprintf bodies "    v_argbuf = stack_alloc %d\n" (8 * g.max_args);
    if g.shadow_n > 0 then
      Printf.bprintf bodies
        "    v_shadow_st = load %s+16576 as i64\n    v_shadow = call @ocaml_gc_shadow_push_st(v_shadow_st, %d)\n"
        bounce g.shadow_n;
    Buffer.add_string bodies (entry_invariants g);
    let text = func_text g in
    (* The emitter recorded this while the calls were written; asking
       the finished text meant four character-by-character scans of
       every leaf, because a leaf is exactly the function that
       answers no to all four. *)
    let calls_generated = g.calls_generated in
    if not calls_generated then Buffer.add_string bodies text
    else begin
         let b = fresh g and z = fresh g in
         let lt = fresh_label g "TICK" and lo = fresh_label g "TICKOK" in
         let tick =
           Printf.sprintf
             "    %s = load %s+16568 as i64\n\
              \    %s = sub %s, 1\n\
              \    store %s+16568, %s as i64\n\
              \    %s = sle %s, 0\n\
              \    br %s -> %s, %s\n\
              %s:\n\
              \    call @ocaml_thr_tick()\n\
              %s:\n"
             b bounce b b bounce b z b z lt lo lt lo
         in
         (* Spans into the unit buffer, not a rebuilt function:
            the concatenation copied every calling function's text
            twice more on its way to the same buffer. *)
         Buffer.add_substring bodies text 0 tick_at;
         Buffer.add_string bodies tick;
         Buffer.add_substring bodies text tick_at
           (String.length text - tick_at)
    end
  done;
  current_ctx := main_ctx;
  (List.map (fun (k, b) -> (k, Buffer.contents b)) !bufs, facts)

let print_init_func out (name, gb, carry_param, g) =
  if g.lines > fn_limit then
    unsupported Location.none
      "initialization chunk %s still has %d lines after splitting \
       (sci warns past 2000 and refuses past 5000; the chunker \
       cuts inside submodules, includes and opens, so a single \
       item this large -- a recursive module group, a huge \
       recursive binding group, a functor application whose \
       argument is enormous -- needs a finer split than the \
       frontend has yet)"
      name g.lines;
  Printf.bprintf out "\n@%s(%s: i64, %s: i64) -> i64:\nL_ENTRY:\n" name gb
    carry_param;
  if g.max_args > 0 then
    Printf.bprintf out "    v_argbuf = stack_alloc %d\n" (8 * g.max_args);
  if g.shadow_n > 0 then
    Printf.bprintf out
      "    v_shadow_st = load %s+16576 as i64\n    v_shadow = call @ocaml_gc_shadow_push_st(v_shadow_st, %d)\n"
      gb g.shadow_n;
  Buffer.add_string out (entry_invariants g);
  Buffer.add_string out (func_text g)

let finish_fragment ~facts ctx unit_name init_names init_funcs bodies table =
  let vt = Buffer.create 1024 and cs = Buffer.create 1024 in
  let it = Buffer.create 4096 in
  List.iter
    (fun n -> Printf.bprintf vt "@const VT_%s = vtable { call = @%s }\n" n n)
    (List.rev ctx.uc_code_names_rev);
  List.iter
    (fun (n, s) ->
      Printf.bprintf cs "@const %s = utf8:\"%s\"\n" n (escape_sa s))
    (List.rev ctx.uc_consts_rev);
  List.iter (print_init_func it) init_funcs;
  let vtables = Buffer.contents vt and consts = Buffer.contents cs in
  (* The digests below describe the patched text, because that is
     the text DCE and the backend read; a digest of the unpatched
     bodies would key their caches on a program nobody compiles. *)
  let bodies = drop_settled_bounce_tests facts bodies in
  let init_text = drop_settled_bounce_tests facts (Buffer.contents it) in
  let digest s = Digest.to_hex (Digest.string s) in
  { uf_key = ctx.uc_key; uf_name = unit_name; uf_slots = ctx.uc_slots;
    uf_inits = init_names; uf_fn_names = List.rev ctx.uc_code_names_rev;
    uf_vtables = vtables; uf_consts = consts;
    uf_bodies = bodies; uf_init_text = init_text;
    uf_digests = (digest vtables, digest consts, digest bodies, digest init_text);
    uf_table = table;
    uf_consulted = ctx.uc_consulted; uf_vqueries = ctx.uc_vqueries }

(* Slot regions, assigned at link time. Each unit gets a region with
   slack -- an eighth again, at least eight words -- and a build
   directory remembers where regions landed, so a unit that grows a
   few top-level values keeps its base and every downstream offset
   stands still. That memory is what lets the backend's chunk cache
   hit after an edit that adds a binding; without slack the frontend
   would be incremental and the backend would quietly redo the
   program. A unit that outgrows its region moves to the end, which
   costs its referrers their chunks and nobody else's. The collector
   scans the whole buffer, so the slack stays modest: about an
   eighth of some fifteen thousand words on the big target. *)
let slot_capacity n = n + max 8 (n / 8)

let assign_slots ?layout_file fragments =
  let old =
    match layout_file with
    | Some f when Sys.file_exists f -> (
        try
          let ic = open_in_bin f in
          let v : (string * (int * int)) list = Marshal.from_channel ic in
          close_in ic; v
        with _ -> [])
    | _ -> []
  in
  let regions = ref [] in
  let taken = ref [] in
  let fits base cap =
    List.for_all
      (fun (b, c) -> base + cap <= b || b + c <= base)
      !taken
  in
  (* Kept regions first, in their old places; then the rest fill the
     end in fragment order, which is what makes a cold build and a
     cacheless build land on the same layout. *)
  List.iter
    (fun fr ->
      match List.assoc_opt fr.uf_key old with
      | Some (base, cap) when fr.uf_slots <= cap && fits base cap ->
          regions := (fr.uf_key, (base, cap)) :: !regions;
          taken := (base, cap) :: !taken
      | _ -> ())
    fragments;
  let next =
    ref (List.fold_left (fun a (b, c) -> max a (b + c)) 0 !taken)
  in
  List.iter
    (fun fr ->
      if not (List.mem_assoc fr.uf_key !regions) then begin
        let cap = slot_capacity fr.uf_slots in
        regions := (fr.uf_key, (!next, cap)) :: !regions;
        taken := (!next, cap) :: !taken;
        next := !next + cap
      end)
    fragments;
  let total = List.fold_left (fun a (b, c) -> max a (b + c)) 0 !taken in
  (match layout_file with
   | Some f ->
       let oc = open_out_bin (f ^ ".tmp") in
       Marshal.to_channel oc !regions [];
       close_out oc;
       Sys.rename (f ^ ".tmp") f
   | None -> ());
  (!regions, total)

(* Replace every symbolic slot reference with its byte offset. One
   scan over the linked text; the references are the only control
   characters in it, by construction of the escaper. *)
let slot_resolver regions =
  let bases = Hashtbl.create 64 in
  List.iter (fun (k, (b, _)) -> Hashtbl.add bases k b) regions;
  fun text ->
  let n = String.length text in
  if not (String.contains text '\x01') then text
  else begin
    let b = Buffer.create n in
    let i = ref 0 in
    while !i < n do
      if text.[!i] = '\x01' then begin
        let j = String.index_from text !i '\x02' in
        let inside = String.sub text (!i + 1) (j - !i - 1) in
        let c = String.rindex inside ':' in
        let key = String.sub inside 0 c in
        let idx =
          int_of_string (String.sub inside (c + 1) (String.length inside - c - 1))
        in
        let base =
          match Hashtbl.find_opt bases key with
          | Some b -> b
          | None ->
              failwith ("ocaml-sa: slot reference to unknown unit " ^ key)
        in
        Printf.bprintf b "%d" (8 * (globals_base_word + base + idx));
        i := j + 1
      end
      else begin
        (* Copy a whole run at once; the text is millions of lines
           and a character at a time would show. *)
        let j =
          match String.index_from_opt text !i '\x01' with
          | Some j -> j
          | None -> n
        in
        Buffer.add_substring b text !i (j - !i);
        i := j
      end
    done;
    Buffer.contents b
  end

let resolve_slots regions text = slot_resolver regions text

(* The link: main, the runtime with a buffer big enough for every
   region, the fragments' sections in unit order, and the slot
   numbers. Units initialize in the order the driver hands the
   fragments over, which for a project is ocamldep's dependency
   order: a unit's effects run before anything that mentions it,
   exactly as stock linking runs them. *)
let link ~source_name ?layout_file fragments =
  (* Two units cannot mint the same function name unless a display
     name was crafted to look like another unit's suffix. Say so
     rather than link whichever definition the backend picks. *)
  let seen = Hashtbl.create 1024 in
  List.iter
    (fun fr ->
      List.iter
        (fun n ->
          if Hashtbl.mem seen n then
            unsupported Location.none
              "generated name %s was minted twice (a function name \
               that spells another unit's suffix); rename the \
               function"
              n;
          Hashtbl.add seen n ())
        (fr.uf_fn_names @ fr.uf_inits))
    fragments;
  current_ctx := main_ctx;
  let bounce = rename "bounce" in
  let f = new_func bounce in
  (* Main's root frame can only exist once the collector does, and
     make_bounce is what starts it. The frame size is not known until
     main finishes generating, so the push carries a placeholder the
     printer fills in, and mirroring stays off for the one call
     before it (the bounce buffer is rooted through GC state, not
     through a slot). *)
  f.shadow_on <- false;
  (* Before the collector, the buffer or any descriptor exists, the
     bootstrap moves the program off the inherited stack, which is
     8MiB by default and some 7,700 generated frames deep, onto a
     thread with a stack of its own, and re-enters main there. The
     runtime carries the reasoning and the readings; what matters
     here is only that this stays the first line, because everything
     after it assumes the stack it runs on is the real one. *)
  emit f "call @ocaml_main_bootstrap()";
  emit f "%s = call @ocaml_make_bounce()" bounce;
  f.shadow_on <- true;
  emit f "v_shadow = call @ocaml_gc_shadow_push(OCAML_SA_SHADOW_SLOTS)";
  (* The builtin identifiers live in the shared buffer, and the
     whole of main sits under the uncaught handler, so an exception
     nobody catches prints the stock diagnostic and exits 2. *)
  List.iteri
    (fun i (_, display, unique) ->
      let id = make_exn_id f display (Some unique) in
      emit f "store %s+%d, %s as i64" bounce (builtin_base_off + (8 * i)) id)
    builtins;
  f.handler <- Some "L_UNCAUGHT";
  let segment_funcs = ref [] in
  (* Run the initialization calls, in main when they fit there and
     through segment functions when they do not. A segment has an
     init chunk's own signature, (bounce, carry) to carry, so the
     carry threads through a boundary that falls inside a unit
     exactly as it threads between chunks, and grouping the segment
     calls again costs nothing to write for a program with thousands
     of chunks. An exception returns from the segment on the flag,
     because a segment has no handler of its own, and the caller
     checks the flag after every call either way, so the uncaught
     diagnostic still comes from main. Small programs emit the same
     calls in the same order they always did. *)
  let emit_init_ops g carry ops =
    List.fold_left
      (fun carry -> function
        | `Reset -> imm_reg g 0L
        | `Call name ->
            (* Init chunks do not run under the trampoline, so the
               caller does the trampoline's job here: remember the
               shadow top, and put it back when the chunk returns,
               however it returned. The carry block is mirrored
               into the caller's own frame before the restore, which
               is what keeps it alive between chunks. *)
            let saved_top = fresh g in
            emit g "%s = call @ocaml_gc_shadow_top()" saved_top;
            let r = fresh g in
            emit g "%s = call @%s(%s, %s)" r name g.bounce carry;
            emit g "call @ocaml_gc_shadow_restore(%s)" saved_top;
            check_exn g;
            r)
      carry ops
  in
  let rec segment_init ops =
    if List.length ops <= 64 then ops
    else begin
      let rec groups acc cur n = function
        | [] -> List.rev (if cur = [] then acc else List.rev cur :: acc)
        | op :: rest ->
            if n >= 64 then groups (List.rev cur :: acc) [ op ] 1 rest
            else groups acc (op :: cur) (n + 1) rest
      in
      segment_init
        (List.map
           (fun group ->
             main_ctx.uc_init <- main_ctx.uc_init + 1;
             let name =
               Printf.sprintf "ocaml_init_segment_%d" main_ctx.uc_init
             in
             let gb = rename "bounce" in
             let g = new_func gb in
             let carry_param = rename "carry" in
             return_chunk g (emit_init_ops g carry_param group);
             segment_funcs := (name, gb, carry_param, g) :: !segment_funcs;
             `Call name)
           (groups [] [] 0 ops))
    end
  in
  let ops =
    segment_init
      (List.concat_map
         (fun fr -> `Reset :: List.map (fun n -> `Call n) fr.uf_inits)
         fragments)
  in
  (* Unsegmented calls start with a unit's reset, which is the
     carry; segment calls need one handed in. *)
  let carry0 = match ops with `Reset :: _ -> "" | _ -> imm_reg f 0L in
  let _ = emit_init_ops f carry0 ops in
  (* Normal exit runs the at_exit chain, which ends in flush_all,
     so unclosed files and buffered stdout land. An uncaught
     exception runs it too, before the diagnostic, probed: the
     Fatal error line comes straight after the flushed stderr, and
     handlers that had not run when one of them raised still run on
     this second pass. The cleanup swallows its own exceptions so
     the original one is the one reported. *)
  let _ =
    apply_regs f (runtime_value f Location.none "do_at_exit") [ unit_reg f ]
  in
  emit f "call @ocaml_thr_exit_process(0)";
  emit f "return 0";
  label f "L_UNCAUGHT";
  let saved_exn = fresh f in
  emit f "%s = load %s+%d as i64" saved_exn bounce exn_val_off;
  emit f "store %s+%d, 0 as i64" bounce exn_flag_off;
  f.handler <- None;
  (* Which printer reports an uncaught exception depends on whether
     the program mentions Printexc, because that is what stock does
     and the two printers really do differ, probed on both ocamlc
     and ocamlopt: without Printexc linked the C fallback prints a
     string argument as raw bytes, truncates it at a NUL and calls
     a float an underscore, while a program that mentions Printexc
     gets Printexc.to_string, with %S escaping, real floats,
     Match_failure spelled as a file and line, registered printers
     honoured and set_uncaught_exception_handler in charge. Our SA
     printer is the C fallback and stays exactly that for programs
     that never mention Printexc, so the existing uncaught corpus
     does not drift; a program that does mention it goes through
     the vendored handle_uncaught_exception, which runs do_at_exit
     itself and swallows its own failures by its own source. The
     slot test covers an exception raised before the Printexc unit
     finished initializing, when its slot still holds the immediate
     the buffer starts with and there is no closure to call yet. *)
  let printexc_handler =
    if List.mem "Printexc" !vendored_included then
      Option.bind (List.assoc_opt "Printexc" !unit_modules) (fun t ->
          value_locn "handle_uncaught_exception" t)
    else None
  in
  (match printexc_handler with
   | None ->
       let _ =
         apply_regs f (runtime_value f Location.none "uncaught_cleanup")
           [ unit_reg f ]
       in
       emit f "store %s+%d, %s as i64" bounce exn_val_off saved_exn;
       emit f "call @ocaml_uncaught(%s)" bounce
   | Some l ->
       let clos = load_locn f [] Location.none l in
       let odd = fresh f in
       emit f "%s = and %s, 1" odd clos;
       let l_sa = fresh_label f "UNCAUGHTSA" in
       let l_ml = fresh_label f "UNCAUGHTML" in
       let l_done = fresh_label f "UNCAUGHTDONE" in
       emit f "br %s -> %s, %s" odd l_sa l_ml;
       label f l_ml;
       let _ = apply_regs f clos [ saved_exn; imm_reg f 0L ] in
       emit f "jmp %s" l_done;
       label f l_sa;
       let _ =
         apply_regs f (runtime_value f Location.none "uncaught_cleanup")
           [ unit_reg f ]
       in
       emit f "store %s+%d, %s as i64" bounce exn_val_off saved_exn;
       emit f "call @ocaml_uncaught(%s)" bounce;
       label f l_done);
  emit f "call @ocaml_thr_exit_process(2)";
  emit f "return 2";
  (* The uncaught half runs with no handler, so its checks want the
     shared exit too. *)
  finish_body f;
  (* Main gets the gate every other function already had. Segmented
     initialization should keep it far from the line, so crossing it
     means something else is growing main and deserves to be heard
     about here rather than from the backend. *)
  if f.lines > fn_limit then
    unsupported Location.none
      "generated main still has %d lines after segmenting \
       initialization (sci warns past 2000 and refuses past 5000; \
       something other than the init calls is growing it)"
      f.lines;
  (* Main's own generation registers nothing today, but draining
     here keeps that an observation rather than an assumption. *)
  let drained, facts = drain_bodies () in
  let main_bodies = match drained with [] -> "" | (_, b) :: _ -> b in
  let main_fr =
    finish_fragment ~facts main_ctx "main" [] (List.rev !segment_funcs)
      main_bodies empty_module
  in
  let regions, total_slots =
    assign_slots ?layout_file (fragments @ [ main_fr ]) in
  let out = Buffer.create 8192 in
  Printf.bprintf out
    "// generated by ocaml-sa from %s (Typedtree frontend)\n\
     // 4.14.1 uniform representation: immediates 2n+1, blocks aligned with header at -8\n"
    source_name;
  Buffer.add_string out
    (let runtime = runtime_for_exits () in
     let needle = "call @ocaml_alloc(2073, 0)" in
     match String.index_opt runtime 'c' with
     | _ ->
         let b = Buffer.create (String.length runtime) in
         let rec go i =
           if i + String.length needle <= String.length runtime
              && String.sub runtime i (String.length needle) = needle
           then begin
             Printf.bprintf b "call @ocaml_alloc(%d, 0)" (2073 + total_slots);
             Buffer.add_substring b runtime (i + String.length needle)
               (String.length runtime - i - String.length needle)
           end
           else if i < String.length runtime then begin
             Buffer.add_char b runtime.[i]; go (i + 1)
           end
         in
         go 0; Buffer.contents b);
  let runtime_text = Buffer.contents out in
  let out = Buffer.create 8192 in
  Buffer.add_string out "\n@main() -> i32:\nL_ENTRY:\n";
  if f.max_args > 0 then
    Printf.bprintf out "    v_argbuf = stack_alloc %d\n" (8 * f.max_args);
  (* Fill in main's frame size, now that mirroring has counted it. *)
  let body = func_text f in
  let needle = "OCAML_SA_SHADOW_SLOTS" in
  let rec find i =
    if i + String.length needle <= String.length body
       && String.sub body i (String.length needle) = needle then i
    else find (i + 1)
  in
  let i = find 0 in
  Buffer.add_substring out body 0 i;
  Printf.bprintf out "%d" (max 1 f.shadow_n);
  (* Main's invariants land after the push rather than in a prologue
     of their own, because main is the one function whose shared
     buffer does not exist when it starts: it builds the buffer, then
     the frame, and only then is there a state word to load or a frame
     whose end can be named. Nothing between the push and here uses
     them, by construction -- this is the next line. *)
  let rest = i + String.length needle in
  let eol =
    match String.index_from_opt body rest '\n' with
    | Some j -> j + 1
    | None -> String.length body
  in
  Buffer.add_substring out body rest (eol - rest);
  Buffer.add_string out (entry_invariants f);
  Buffer.add_substring out body eol (String.length body - eol);
  (* The sections stay apart, with the slot references still symbolic.
     Concatenating them here was a 170MB string the elimination then
     split back into lines, and numbering the slots first meant a
     summary of any section died whenever a region moved. The caller
     that really wants one file (--no-dce) joins them itself; the
     order below is the order the joined file always had, and DCE
     checks the boundaries rather than trusting them. *)
  let all = fragments @ [ main_fr ] in
  let section pick = List.map pick all in
  ( runtime_text
    :: (section (fun fr -> fr.uf_vtables)
        @ section (fun fr -> fr.uf_consts)
        @ section (fun fr -> fr.uf_bodies)
        @ section (fun fr -> fr.uf_init_text)
        @ [ Buffer.contents out ]),
    (* Section digests in the same order, for DCE's summary keys.
       The runtime depends on the slot total and main is generated
       here, so those two are [None] and DCE hashes them itself;
       they are the small end of the program. *)
    None
    :: (section (fun fr -> Some (let d, _, _, _ = fr.uf_digests in d))
        @ section (fun fr -> Some (let _, d, _, _ = fr.uf_digests in d))
        @ section (fun fr -> Some (let _, _, d, _ = fr.uf_digests in d))
        @ section (fun fr -> Some (let _, _, _, d = fr.uf_digests in d))
        @ [ None ]),
    regions )

let capitalize base =
  if base = "" then base
  else String.make 1 (Char.uppercase_ascii base.[0]) ^ String.sub base 1 (String.length base - 1)

(* Interfaces come from ocamlc, on purpose. The project driver runs
   the stock compiler over the .mli and .ml files first, in
   ocamldep order, so .cmi files, interface-mismatch diagnostics
   and dependency cycles are all the official ones and cannot drift
   from 4.14.1. Our compiler then type-checks each implementation
   itself through compiler-libs with those .cmi files on the load
   path, because code generation needs the Typedtree, which a .cmi
   does not carry. Writing our own .cmi writer would be a second
   implementation of a format we gain nothing by owning yet. *)
let io_runtime_source = {runtime|(* The IO and Sys runtime, written in OCaml and compiled by ocaml-sa
   itself as the first unit of every program. The layer below is a
   handful of raw fd primitives mapped onto sa_std (sa_fd_read and
   friends, probed before use); everything with OCaml semantics in
   it -- the 65536-byte channel buffer, flush timing, End_of_file,
   Sys_error messages, at_exit -- lives here, where it can be read
   and checked against stock 4.14.1 probes instead of hiding in SA.

   The unit may only use core Stdlib and its own externals. Pulling
   in String or List would vendor half the library into every
   program that prints a line, so loops are written out. *)

external bytes_create : int -> bytes = "caml_create_bytes"
external bytes_length : bytes -> int = "%bytes_length"
external bytes_unsafe_get : bytes -> int -> char = "%bytes_unsafe_get"
external bytes_unsafe_set : bytes -> int -> char -> unit = "%bytes_unsafe_set"
external bytes_blit : bytes -> int -> bytes -> int -> int -> unit = "caml_blit_bytes"
external string_blit : string -> int -> bytes -> int -> int -> unit = "caml_blit_string"
external bytes_to_string : bytes -> string = "%bytes_to_string"
external bytes_of_string : string -> bytes = "%bytes_of_string"
external string_length : string -> int = "%string_length"
external string_unsafe_get : string -> int -> char = "%string_unsafe_get"

external chr : int -> char = "%identity"
external code : char -> int = "%identity"

external raw_read : int -> bytes -> int -> int -> int = "ocaml_sa_raw_read"
external raw_write : int -> bytes -> int -> int -> int = "ocaml_sa_raw_write"
external raw_close : int -> int = "ocaml_sa_raw_close"
external raw_open : string -> int -> int -> int -> int * int = "ocaml_sa_raw_open"
external raw_seek : int -> int -> int -> int * int = "ocaml_sa_raw_seek"
external raw_unlink : string -> int = "ocaml_sa_raw_unlink"
external raw_rmdir : string -> int = "ocaml_sa_raw_rmdir"
external raw_mkdir : string -> int -> int = "ocaml_sa_raw_mkdir"
external raw_rename : string -> string -> int = "ocaml_sa_raw_rename"
external raw_chdir : string -> int = "ocaml_sa_raw_chdir"
external raw_exists : string -> int = "ocaml_sa_raw_exists"
external raw_readdir : string -> string array * int = "ocaml_sa_raw_readdir"
external raw_command : string -> int = "ocaml_sa_raw_command"
external raw_argv : unit -> string array = "ocaml_sa_raw_argv"
external raw_getcwd : unit -> string = "ocaml_sa_raw_getcwd"
external raw_exe : unit -> string = "ocaml_sa_raw_exe"
external raw_exit : int -> 'a = "ocaml_sa_raw_exit"
external raw_md5 : bytes -> int -> int -> string = "ocaml_sa_raw_md5"
external gc_finalise_raw : int -> ('a -> unit) -> 'a -> int
  = "ocaml_sa_gc_finalise"
external raw_dup : int -> int = "ocaml_sa_u_dup"
external raw_dup2 : int -> int -> int -> int = "ocaml_sa_u_dup2"
external raw_fcntl : int -> int -> int -> int = "ocaml_sa_u_fcntl"
external raw_signal_disp : int -> int -> int = "ocaml_sa_signal_disp"
external exits_mask : unit -> int = "ocaml_sa_exits_mask"
external signal_install : int -> (int -> unit) -> int -> int
  = "ocaml_sa_signal_install"
external signal_clear : int -> unit = "ocaml_sa_signal_clear"
external signal_dispose : int -> int -> int = "ocaml_sa_signal_dispose"
external signal_poll : unit -> int = "ocaml_sa_signal_poll"

(* glibc strerror in the C locale, which is what stock prints
   because the OCaml runtime never calls setlocale. Only the errnos
   the Sys and channel surface can produce are spelled out; the rest
   keep glibc's own unknown shape. *)
let strerror = function
  | 1 -> "Operation not permitted"
  | 2 -> "No such file or directory"
  | 3 -> "No such process"
  | 4 -> "Interrupted system call"
  | 5 -> "Input/output error"
  | 6 -> "No such device or address"
  | 7 -> "Argument list too long"
  | 8 -> "Exec format error"
  | 9 -> "Bad file descriptor"
  | 11 -> "Resource temporarily unavailable"
  | 12 -> "Cannot allocate memory"
  | 13 -> "Permission denied"
  | 14 -> "Bad address"
  | 16 -> "Device or resource busy"
  | 17 -> "File exists"
  | 18 -> "Invalid cross-device link"
  | 19 -> "No such device"
  | 20 -> "Not a directory"
  | 21 -> "Is a directory"
  | 22 -> "Invalid argument"
  | 23 -> "Too many open files in system"
  | 24 -> "Too many open files"
  | 26 -> "Text file busy"
  | 27 -> "File too large"
  | 28 -> "No space left on device"
  | 29 -> "Illegal seek"
  | 30 -> "Read-only file system"
  | 31 -> "Too many links"
  | 32 -> "Broken pipe"
  | 36 -> "File name too long"
  | 39 -> "Directory not empty"
  | 40 -> "Too many levels of symbolic links"
  | 122 -> "Disk quota exceeded"
  | n -> "Unknown error " ^ string_of_int n

let sys_error errno = raise (Sys_error (strerror errno))
let sys_error_path path errno =
  raise (Sys_error (path ^ ": " ^ strerror errno))

let has_nul s =
  let n = string_length s in
  let rec go i = i < n && (string_unsafe_get s i = '\000' || go (i + 1)) in
  go 0

(* Stock rejects a path containing NUL before the syscall and
   synthesizes ENOENT, but the message carries the whole string,
   probed: open_in "ab\000cd" says "ab\000cd: No such file or
   directory" even when ab exists. sa_std would silently truncate
   at the NUL, so the check has to live here. A path at or past
   PATH_MAX is ENAMETOOLONG for the same reason: the backend's own
   path buffer is 4095 bytes and its refusal writes no errno. *)
let check_path path =
  if has_nul path then sys_error_path path 2;
  if string_length path >= 4096 then sys_error_path path 36

(* ---------- threads: the OCaml half ----------

   The SA core owns the runtime lock, the queue for it, parking and
   waking; everything with OCaml semantics lives here, for the same
   reason the channels do. The lock is what makes this code simple:
   a queue operation with no switching point inside it is atomic, so
   Mutex gets stock's error messages and a fair FIFO handoff without
   asking a pthread for either, and a thread that enqueues itself
   and then parks cannot lose a wakeup, because the waker would
   need the lock the parker still holds.

   The core sits in the runtime unit rather than in stdlib/thread.ml
   because the channels below need locks too and they compile first.
   The five surface files are thin faces over these functions. *)

external thr_spawn_raw : (unit -> unit) -> int = "ocaml_sa_thr_spawn"
external thr_park_raw : unit -> unit = "ocaml_sa_thr_park"
external thr_wake_raw : int -> unit = "ocaml_sa_thr_wake"
external thr_current_id : unit -> int = "ocaml_sa_thr_current_id"
external thr_yield_raw : unit -> unit = "ocaml_sa_thr_yield"
external thr_finish_raw : unit -> 'a = "ocaml_sa_thr_finish"
external thr_token_raw : unit -> int64 = "ocaml_sa_thr_token"
external thr_sleep_ns : int -> int = "ocaml_sa_u_sleep_ns"
external thr_print_uncaught : int -> exn -> int -> unit
  = "ocaml_sa_thr_print_uncaught"

(* A custom block in an int64's clothing: kind 84, so Marshal
   refuses it the way stock refuses a mutex, and a counter word, so
   two fresh ones never compare equal. *)
type thr_token = int64

let rec thr_map f = function [] -> [] | x :: r -> f x :: thr_map f r
let rec thr_append a b = match a with [] -> b | x :: r -> x :: thr_append r b
let rec thr_iter f = function [] -> () | x :: r -> f x; thr_iter f r
let thr_rev l =
  let rec go acc = function [] -> acc | x :: r -> go (x :: acc) r in
  go [] l

(* ----- mutexes -----

   Ownership transfers straight to the head of the queue on unlock,
   so nobody who arrives later can jump in, and the woken thread
   already holds the mutex when it runs again. [m_depth] exists for
   the channel locks, which nest (input_line over refill over read);
   the public Mutex surface never lets it past one, because a
   recursive lock raises stock's deadlock error first. *)

type thr_mutex = {
  m_token : thr_token;
  mutable m_owner : int;
  mutable m_depth : int;
  mutable m_queue : int list;
}

let thr_mutex_create () =
  { m_token = thr_token_raw (); m_owner = -1; m_depth = 0; m_queue = [] }

let thr_mutex_release m =
  match m.m_queue with
  | [] -> m.m_owner <- -1; m.m_depth <- 0
  | id :: rest ->
      m.m_queue <- rest; m.m_owner <- id; m.m_depth <- 1; thr_wake_raw id

let thr_mutex_lock m =
  let me = thr_current_id () in
  if m.m_owner = me then
    raise (Sys_error "Mutex.lock: Resource deadlock avoided")
  else if m.m_owner < 0 then begin m.m_owner <- me; m.m_depth <- 1 end
  else begin
    m.m_queue <- thr_append m.m_queue [ me ];
    thr_park_raw ()
  end

let thr_mutex_try_lock m =
  if m.m_owner < 0 then begin
    m.m_owner <- thr_current_id (); m.m_depth <- 1; true
  end else false

let thr_mutex_unlock m =
  if m.m_owner <> thr_current_id () then
    raise (Sys_error "Mutex.unlock: Operation not permitted")
  else thr_mutex_release m

(* ----- conditions -----

   A waiter carries the mutex it is waiting with. Signalling moves
   it into that mutex's queue, or hands it the mutex outright when
   the mutex is free, so there are no spurious wakeups to invent:
   a thread that comes back from wait holds the mutex, full stop.
   Predicate loops still belong in user code, because stock asks
   for them, not because this core needs them. *)

type thr_condition = {
  c_token : thr_token;
  mutable c_queue : (int * thr_mutex) list;
}

let thr_condition_create () = { c_token = thr_token_raw (); c_queue = [] }

let thr_condition_wait c m =
  let me = thr_current_id () in
  if m.m_owner <> me then
    raise (Sys_error "Condition.wait: Operation not permitted");
  c.c_queue <- thr_append c.c_queue [ (me, m) ];
  thr_mutex_release m;
  thr_park_raw ()

let thr_condition_wake_one (id, m) =
  if m.m_owner < 0 then begin
    m.m_owner <- id; m.m_depth <- 1; thr_wake_raw id
  end else
    m.m_queue <- thr_append m.m_queue [ id ]

let thr_condition_signal c =
  match c.c_queue with
  | [] -> ()
  | w :: rest -> c.c_queue <- rest; thr_condition_wake_one w

let thr_condition_broadcast c =
  let ws = c.c_queue in
  c.c_queue <- [];
  thr_iter thr_condition_wake_one ws

(* ----- thread records -----

   The registry maps ids to the one physical record per thread, so
   [Thread.self () == Thread.self ()]. It only grows: a dead
   thread's record stays reachable through whatever handle user
   code kept, and join needs the done flag to answer at once the
   second time. The descriptor under it does get reused, in the SA
   core, which is where the 32MiB shadow stack lives. *)

type thr_thread = {
  t_token : thr_token;
  mutable t_id : int;
  mutable t_done : bool;
  mutable t_joiners : int list;
}

let thr_registry : thr_thread list ref = ref []

let thr_main_record =
  let r = { t_token = thr_token_raw (); t_id = 0; t_done = false;
            t_joiners = [] } in
  thr_registry := [ r ];
  r

let thr_self () =
  let me = thr_current_id () in
  let rec go = function
    | [] -> thr_main_record
    | r :: rest -> if r.t_id = me then r else go rest
  in
  go !thr_registry

let thr_thread_id r = r.t_id

let thr_mark_done r =
  r.t_done <- true;
  let js = r.t_joiners in
  r.t_joiners <- [];
  thr_iter thr_wake_raw js

(* The creator still holds the runtime lock when spawn returns, and
   filling in the id and the registry has no switching point in it,
   so the new thread cannot observe its record half-built. *)
let thr_thread_create f =
  let r = { t_token = thr_token_raw (); t_id = -1; t_done = false;
            t_joiners = [] } in
  let id = thr_spawn_raw (fun () -> f (); thr_mark_done r) in
  if id < 0 then
    raise (Sys_error ("Thread.create: " ^ strerror (-id)));
  r.t_id <- id;
  thr_registry := r :: !thr_registry;
  r

let thr_join r =
  if not r.t_done then begin
    r.t_joiners <- thr_current_id () :: r.t_joiners;
    thr_park_raw ()
  end

(* The threads a fork left behind, by id. The SA core has already
   made the child single-threaded before any OCaml ran there, so
   this is only about records. Stock was probed for every case
   here, because the obvious tidy-up -- mark them all done --
   is not what it does: joining a vanished thread hangs in stock,
   and a mutex one held stays locked. Both stay that way here,
   since t_done is left alone and mutexes have no registry to walk
   even if we wanted one. Two places do not hang in stock, and
   those are what this list exists for. Main's Thread.exit drain
   skips the vanished, because stock's thread list is reinitialised
   in the child. And a channel whose lock a vanished thread held
   is usable again, which matters more here than in stock: our
   channel lock covers the blocking read itself, so a thread
   blocked in input_line, or merely preempted inside a flush, would
   otherwise park the child's first print -- including the flush
   at exit -- forever. Ids only ever go up, in the child as in the
   parent, so nothing born later can be mistaken for vanished, and
   a second fork just adds its own. *)
let thr_vanished : int list ref = ref []

let thr_is_vanished id =
  let rec go = function [] -> false | x :: r -> x = id || go r in
  go !thr_vanished

let thr_after_fork_child () =
  let me = thr_current_id () in
  let rec go acc = function
    | [] -> acc
    | r :: rest ->
        if r.t_id <> me && not r.t_done && not (thr_is_vanished r.t_id)
        then go (r.t_id :: acc) rest
        else go acc rest
  in
  thr_vanished := go !thr_vanished !thr_registry

(* Main's exit waits for everybody and skips at_exit, probed; a
   worker's just leaves, finally clauses included, because the SA
   core abandons the stack rather than returning through it. *)
let thr_exit () =
  let me = thr_self () in
  if me.t_id = 0 then begin
    let rec drain () =
      let rec find = function
        | [] -> None
        | r :: rest ->
            if r.t_id <> 0 && not r.t_done && not (thr_is_vanished r.t_id)
            then Some r else find rest
      in
      match find !thr_registry with
      | None -> ()
      | Some r -> thr_join r; drain ()
    in
    drain ();
    raw_exit 0
  end else begin
    thr_mark_done me;
    thr_finish_raw ()
  end

let thr_delay d =
  if d > 0.0 then ignore (thr_sleep_ns (int_of_float (d *. 1e9)))

let thr_yield_fn () = thr_yield_raw ()

(* ----- semaphores -----

   Counting is unbounded above and Binary saturates, both probed.
   A release with waiters queued hands the token straight to the
   head of the queue, so the value never says one thing while a
   waiter could have run. *)

type thr_sem = {
  s_token : thr_token;
  s_binary : bool;
  mutable s_value : int;
  mutable s_queue : int list;
}

let thr_sem_counting_make n =
  if n < 0 then
    invalid_arg "Semaphore.Counting.init: wrong initial value";
  { s_token = thr_token_raw (); s_binary = false; s_value = n; s_queue = [] }

let thr_sem_binary_make b =
  { s_token = thr_token_raw (); s_binary = true;
    s_value = (if b then 1 else 0); s_queue = [] }

let thr_sem_release s =
  match s.s_queue with
  | id :: rest -> s.s_queue <- rest; thr_wake_raw id
  | [] ->
      if s.s_binary then s.s_value <- 1 else s.s_value <- s.s_value + 1

let thr_sem_acquire s =
  if s.s_value > 0 then s.s_value <- s.s_value - 1
  else begin
    s.s_queue <- thr_append s.s_queue [ thr_current_id () ];
    thr_park_raw ()
  end

let thr_sem_try_acquire s =
  if s.s_value > 0 then begin s.s_value <- s.s_value - 1; true end
  else false

let thr_sem_get_value s = s.s_value

(* ----- events -----

   Rendezvous under one runtime lock is much simpler than the
   classic algorithm has to be. Whoever syncs second finds the
   first thread's offer already queued on the channel, so a sync
   only has to try every branch against the queues and, when none
   matches, queue its own offers and park. Registration never
   matches anything, which is also why a send and a receive on one
   channel in one choose cannot meet themselves.

   An offer carries its sync's state, so an offer whose sync
   completed through another branch reads as stale and gets skipped
   where it lies. Committing only stores a thunk: the wrap function
   belongs to the thread that synced, not to the counterpart who
   happened to complete the rendezvous, so it runs when the owner
   wakes up. Abort handlers run the same way, in the owner, for
   every branch that was not taken. *)

type thr_sync_state = {
  sy_id : int;
  mutable sy_done : bool;
  mutable sy_taken : int;
}

type 'a thr_ev_channel = {
  mutable ev_senders : ('a * thr_sync_state * (unit -> unit)) list;
  mutable ev_receivers : (thr_sync_state * ('a -> unit)) list;
}

type 'a thr_branch = {
  br_try : thr_sync_state -> ((unit -> 'a) -> unit) -> bool;
  br_register : thr_sync_state -> ((unit -> 'a) -> unit) -> unit;
  br_aborts : (unit -> unit) list;
}

type 'a thr_event = { ev_make : unit -> 'a thr_branch list }

let thr_event_new_channel () = { ev_senders = []; ev_receivers = [] }

let thr_event_send ch v =
  { ev_make = (fun () -> [ {
      br_try = (fun sy set ->
        let rec find kept = function
          | [] -> ch.ev_receivers <- thr_rev kept; false
          | ((osy, commit) as o) :: rest ->
              if osy.sy_done then find kept rest
              else if osy == sy then find (o :: kept) rest
              else begin
                ch.ev_receivers <- thr_append (thr_rev kept) rest;
                commit v;
                set (fun () -> ());
                true
              end
        in
        find [] ch.ev_receivers);
      br_register = (fun sy set ->
        ch.ev_senders <-
          thr_append ch.ev_senders [ (v, sy, fun () -> set (fun () -> ())) ]);
      br_aborts = [] } ]) }


let thr_event_receive ch =
  { ev_make = (fun () -> [ {
      br_try = (fun sy set ->
        let rec find kept = function
          | [] -> ch.ev_senders <- thr_rev kept; false
          | ((v, osy, commit) as o) :: rest ->
              if osy.sy_done then find kept rest
              else if osy == sy then find (o :: kept) rest
              else begin
                ch.ev_senders <- thr_append (thr_rev kept) rest;
                commit ();
                set (fun () -> v);
                true
              end
        in
        find [] ch.ev_senders);
      br_register = (fun sy set ->
        ch.ev_receivers <-
          thr_append ch.ev_receivers [ (sy, fun v -> set (fun () -> v)) ]);
      br_aborts = [] } ]) }

let thr_event_always v =
  { ev_make = (fun () -> [ {
      br_try = (fun _sy set -> set (fun () -> v); true);
      br_register = (fun _sy _set -> ());
      br_aborts = [] } ]) }

let thr_event_choose evs =
  { ev_make = (fun () ->
      if evs = [] then invalid_arg "Event.choose";
      let rec go = function
        | [] -> []
        | e :: rest -> thr_append (e.ev_make ()) (go rest)
      in
      go evs) }

let thr_event_wrap e f =
  { ev_make = (fun () ->
      thr_map
        (fun b -> {
           br_try = (fun sy set ->
             b.br_try sy (fun th -> set (fun () -> f (th ()))));
           br_register = (fun sy set ->
             b.br_register sy (fun th -> set (fun () -> f (th ()))));
           br_aborts = b.br_aborts })
        (e.ev_make ())) }

let thr_event_wrap_abort e h =
  { ev_make = (fun () ->
      thr_map (fun b -> { b with br_aborts = h :: b.br_aborts })
        (e.ev_make ())) }

let thr_event_guard f = { ev_make = (fun () -> (f ()).ev_make ()) }

(* One sync, blocking or not. The commit closure for a branch knows
   the branch's index, marks the sync done, stores the result thunk
   and wakes the owner; when the counterpart runs it, that wake is
   the rendezvous completing. Poll is the same walk without the
   registration and the park, and its abort handlers fire for every
   branch, the way a sync with an always-None branch would. *)
let thr_event_run e blocking =
  let branches = e.ev_make () in
  let sy = { sy_id = thr_current_id (); sy_done = false; sy_taken = -1 } in
  let result = ref None in
  let commit_for i th =
    sy.sy_taken <- i;
    sy.sy_done <- true;
    result := Some th;
    thr_wake_raw sy.sy_id
  in
  let rec try_all i = function
    | [] -> false
    | b :: rest -> b.br_try sy (commit_for i) || try_all (i + 1) rest
  in
  let finish () =
    let rec aborts i = function
      | [] -> ()
      | b :: rest ->
          if i <> sy.sy_taken then thr_iter (fun h -> h ()) b.br_aborts;
          aborts (i + 1) rest
    in
    aborts 0 branches;
    match !result with Some th -> Some (th ()) | None -> None
  in
  if try_all 0 branches then finish ()
  else if not blocking then finish ()
  else begin
    let rec reg i = function
      | [] -> ()
      | b :: rest -> b.br_register sy (commit_for i); reg (i + 1) rest
    in
    reg 0 branches;
    thr_park_raw ();
    finish ()
  end

let thr_event_sync e =
  match thr_event_run e true with
  | Some v -> v
  | None -> failwith "Event.sync: no branch committed (runtime bug)"

let thr_event_poll e = thr_event_run e false


(* ---------- channels ----------

   One record serves both directions, as in stock's struct channel.
   The buffer is always 65536 bytes, stdout and stderr included:
   stock buffers everything fully, tty or not, and the interactive
   feel comes only from print_endline flushing. [base] is the file
   position of buf.(0), taken from lseek CUR at open time, which
   fails on a pipe and leaves -1 there -- so pos_out on a pipe
   counts from -1, exactly as probed. Input keeps [curr] and [max]
   for the live window; output uses [curr] as the fill level. *)

type chan = {
  mutable fd : int;
  buf : bytes;
  mutable base : int;
  mutable curr : int;
  mutable max : int;
  mutable buffered : bool;
  ch_lock : thr_mutex;
}

(* One lock per channel, held across the blocking read or write
   itself: the runtime lock is released in the system call, so
   without this a second thread would stir curr and max under a
   thread parked in input_line. It covers the whole operation,
   which is safer than stock -- stock locks only the buffer layer
   and loses lines when threads share an input channel unlocked,
   probed -- and the difference shows only where stock already
   races. The lock nests, because input_line reaches refill and
   close reaches flush, and it comes off on the exception path
   too. One output_string call stays whole; a fprintf line is
   several calls and promises no more than stock does. *)
let with_chan c f =
  let m = c.ch_lock in
  let me = thr_current_id () in
  (* A fork child's first touch of a channel a vanished thread was
     inside. The buffer fields are at a consistent instant -- the
     forking thread held the runtime lock, so the owner was either
     blocked in the system call, with curr and max not yet moved, or
     preempted between calls -- though a flush that had already
     written part of the buffer will write that part again, which
     is the same duplication stock's unflushed fork already
     promises. The queue can only hold vanished threads at this
     point, because anybody born in the child takes this same
     branch before it could queue. *)
  if m.m_owner >= 0 && m.m_owner <> me && thr_is_vanished m.m_owner then begin
    m.m_owner <- -1; m.m_depth <- 0; m.m_queue <- []
  end;
  if m.m_owner = me then m.m_depth <- m.m_depth + 1
  else if m.m_owner < 0 then begin m.m_owner <- me; m.m_depth <- 1 end
  else begin
    m.m_queue <- thr_append m.m_queue [ me ];
    thr_park_raw ()
  end;
  let unlock () =
    m.m_depth <- m.m_depth - 1;
    if m.m_depth = 0 then thr_mutex_release m
  in
  match f () with
  | v -> unlock (); v
  | exception e -> unlock (); raise e

let buffer_size = 65536
let out_channels : chan list ref = ref []

let make_chan fd =
  let pos, _ = raw_seek fd 1 0 in
  { fd; buf = bytes_create buffer_size; base = pos; curr = 0; max = 0;
    buffered = true; ch_lock = thr_mutex_create () }

let stdin = make_chan 0
let stdout = make_chan 1
let stderr = make_chan 2
let () = out_channels := [ stderr; stdout ]

(* A single read or write, retrying EINTR and turning EAGAIN into
   Sys_blocked_io, which is what stock does for a nonblocking fd
   with nothing ready. Other errnos come back negative so the
   caller decides the message shape. The retry delivers signals
   first, because a handler that raises has to win over the retry:
   that is the whole mechanism behind Sys.Break interrupting a
   blocked read_line. The poll costs nothing when no handler
   exists, which the watched mask in the collector's state decides
   before any backend call. *)
let rec read_once fd buf ofs n =
  let r = raw_read fd buf ofs n in
  if r = -4 then begin ignore (signal_poll ()); read_once fd buf ofs n end
  else if r = -11 then raise Sys_blocked_io
  else r

let rec write_once fd buf ofs n =
  let r = raw_write fd buf ofs n in
  if r = -4 then begin ignore (signal_poll ()); write_once fd buf ofs n end
  else if r = -11 then raise Sys_blocked_io
  else r

(* Flush keeps whatever the kernel refused. On /dev/full the data
   stays in the buffer, pos_out does not move, and flushing again
   raises again; a partial write shifts the remainder to the front
   before the error goes up. *)
let flush_locked oc =
  if oc.fd < 0 || oc.curr = 0 then ()
  else begin
    let rec go k =
      if k >= oc.curr then k
      else begin
        let r = write_once oc.fd oc.buf k (oc.curr - k) in
        if r < 0 then begin
          if k > 0 then begin
            bytes_blit oc.buf k oc.buf 0 (oc.curr - k);
            oc.base <- oc.base + k;
            oc.curr <- oc.curr - k
          end;
          sys_error (-r)
        end else go (k + r)
      end
    in
    let _ = go 0 in
    oc.base <- oc.base + oc.curr;
    oc.curr <- 0
  end

let flush oc = with_chan oc (fun () -> flush_locked oc)

let write_all oc buf ofs n =
  let rec go k =
    if k < n then begin
      let r = write_once oc.fd buf (ofs + k) (n - k) in
      if r < 0 then sys_error (-r) else go (k + r)
    end
  in
  go 0

(* putblock, in stock's shape: copy through the buffer in pieces and
   flush the moment a piece fills it, so writing exactly 65536
   bytes lands all of them on disk while 65535 lands none. A large
   string never bypasses the buffer. Unbuffered channels write
   straight through instead. *)
let putblock_locked oc buf ofs n =
  if n = 0 then ()
  else if oc.fd < 0 then sys_error 9
  else if not oc.buffered then begin
    write_all oc buf ofs n;
    oc.base <- oc.base + n
  end else begin
    let rec go k =
      if k < n then begin
        let room = buffer_size - oc.curr in
        let m = if room < n - k then room else n - k in
        bytes_blit buf (ofs + k) oc.buf oc.curr m;
        oc.curr <- oc.curr + m;
        if oc.curr >= buffer_size then flush oc;
        go (k + m)
      end
    in
    go 0
  end

let putblock oc buf ofs n = with_chan oc (fun () -> putblock_locked oc buf ofs n)

(* output_char differs from putblock at the boundary, probed: a
   buffer that is exactly full stays put, and the next character is
   what pushes the 65536 out. *)
let output_char_locked oc c =
  if oc.fd < 0 then sys_error 9
  else if not oc.buffered then begin
    let b = bytes_create 1 in
    bytes_unsafe_set b 0 c;
    write_all oc b 0 1;
    oc.base <- oc.base + 1
  end else begin
    if oc.curr >= buffer_size then flush oc;
    bytes_unsafe_set oc.buf oc.curr c;
    oc.curr <- oc.curr + 1
  end

let output_char oc c = with_chan oc (fun () -> output_char_locked oc c)

let output_byte oc n = output_char oc (chr (n land 255))

let output_string oc s =
  putblock oc (bytes_of_string s) 0 (string_length s)

let output_bytes oc s = putblock oc s 0 (bytes_length s)

let output oc s ofs len =
  if ofs < 0 || len < 0 || ofs > bytes_length s - len
  then invalid_arg "output"
  else putblock oc s ofs len

let output_substring oc s ofs len =
  if ofs < 0 || len < 0 || ofs > string_length s - len
  then invalid_arg "output_substring"
  else putblock oc (bytes_of_string s) ofs len

(* Four bytes big-endian, modulo 2^32, one output_char at a time:
   stock does not flush first when fewer than four bytes remain, so
   with three bytes of room the fourth byte is what pushes the whole
   65536 out. *)
let output_binary_int oc n =
  output_char oc (chr ((n lsr 24) land 255));
  output_char oc (chr ((n lsr 16) land 255));
  output_char oc (chr ((n lsr 8) land 255));
  output_char oc (chr (n land 255))

(* Refill once, never more. input gives back only what the buffer
   holds -- one byte if that is all there is -- and an empty buffer
   reads the kernel exactly once, which is why asking a big file
   for 65535 at a time answers 65535, 1, 65535, 1. *)
let refill ic =
  ic.base <- ic.base + ic.curr;
  ic.curr <- 0;
  ic.max <- 0;
  let r = read_once ic.fd ic.buf 0 buffer_size in
  if r < 0 then sys_error (-r);
  ic.max <- r;
  r

let input_locked ic buf ofs len =
  if ofs < 0 || len < 0 || ofs > bytes_length buf - len
  then invalid_arg "input"
  else if len = 0 then 0
  else begin
    if ic.curr >= ic.max then ignore (refill ic);
    let avail = ic.max - ic.curr in
    let n = if avail < len then avail else len in
    bytes_blit ic.buf ic.curr buf ofs n;
    ic.curr <- ic.curr + n;
    n
  end

let input ic buf ofs len = with_chan ic (fun () -> input_locked ic buf ofs len)

let input_char_locked ic =
  if ic.curr >= ic.max then
    if refill ic = 0 then raise End_of_file;
  let c = bytes_unsafe_get ic.buf ic.curr in
  ic.curr <- ic.curr + 1;
  c

let input_char ic = with_chan ic (fun () -> input_char_locked ic)

let input_byte ic = code (input_char ic)

let rec unsafe_really_input ic s ofs len =
  if len > 0 then begin
    let r = input ic s ofs len in
    if r = 0 then raise End_of_file
    else unsafe_really_input ic s (ofs + r) (len - r)
  end

let really_input ic s ofs len =
  if ofs < 0 || len < 0 || ofs > bytes_length s - len
  then invalid_arg "really_input"
  else unsafe_really_input ic s ofs len

let really_input_string ic len =
  let s = bytes_create len in
  really_input ic s 0 len;
  bytes_to_string s

(* Only \n ends a line and \r stays where it was, probed. A last
   line without a newline comes back normally; End_of_file is for
   end of input at the very start of a line. The scan works a
   buffer at a time so a long line does not cost a call per byte. *)
let input_line_locked ic =
  let rec scan chunks total =
    if ic.curr >= ic.max then begin
      if refill ic = 0 then
        match chunks with
        | [] -> raise End_of_file
        | _ -> (chunks, total)
      else scan chunks total
    end else begin
      let rec find i =
        if i >= ic.max then -1
        else if bytes_unsafe_get ic.buf i = '\n' then i
        else find (i + 1)
      in
      match find ic.curr with
      | -1 ->
          let n = ic.max - ic.curr in
          let b = bytes_create n in
          bytes_blit ic.buf ic.curr b 0 n;
          ic.curr <- ic.max;
          scan (b :: chunks) (total + n)
      | i ->
          let n = i - ic.curr in
          let b = bytes_create n in
          bytes_blit ic.buf ic.curr b 0 n;
          ic.curr <- i + 1;
          (b :: chunks, total + n)
    end
  in
  let chunks, total = scan [] 0 in
  let res = bytes_create total in
  let rec build pos = function
    | [] -> ()
    | b :: rest ->
        let n = bytes_length b in
        bytes_blit b 0 res (pos - n) n;
        build (pos - n) rest
  in
  build total chunks;
  bytes_to_string res

let input_line ic = with_chan ic (fun () -> input_line_locked ic)

let input_binary_int ic =
  let a = input_byte ic in
  let b = input_byte ic in
  let c = input_byte ic in
  let d = input_byte ic in
  let v = (a lsl 24) lor (b lsl 16) lor (c lsl 8) lor d in
  if v >= 2147483648 then v - 4294967296 else v

(* ---------- positions ---------- *)

let pos_in ic = ic.base + ic.curr
let pos_out oc = oc.base + oc.curr

(* Stock checks lseek's answer against the target, and a failed
   lseek answers -1, so seeking to -1 fakes success on files and
   pipes alike. We keep the same comparison and inherit the quirk
   rather than fixing it into a difference. A successful lseek that
   lands elsewhere (/dev/null answers 0) has no errno of its own;
   stock throws whatever errno was lying around, we say ESPIPE,
   which is what a fresh stock process says too. *)
let seek_fd fd target =
  let pos, errno = raw_seek fd 0 target in
  if pos <> target then sys_error (if errno = 0 then 29 else errno)

let seek_in_locked ic target =
  if target >= ic.base && target <= ic.base + ic.max then
    ic.curr <- target - ic.base
  else begin
    seek_fd ic.fd target;
    ic.base <- target;
    ic.curr <- 0;
    ic.max <- 0
  end

let seek_in ic target = with_chan ic (fun () -> seek_in_locked ic target)

let seek_out_locked oc target =
  if oc.fd < 0 then sys_error 9;
  flush oc;
  seek_fd oc.fd target;
  oc.base <- target;
  oc.curr <- 0

let seek_out oc target = with_chan oc (fun () -> seek_out_locked oc target)

(* Length is lseek END and back, not fstat, and it does not flush:
   ten buffered bytes still answer 0. The restore goes to where the
   fd really is -- base+max for input, base for output -- and a
   restore that does not land there raises, as stock does. *)
let channel_length c restore =
  let pos, errno = raw_seek c.fd 2 0 in
  if errno <> 0 then sys_error errno;
  seek_fd c.fd restore;
  pos

let in_channel_length ic = with_chan ic (fun () -> channel_length ic (ic.base + ic.max))
let out_channel_length oc = with_chan oc (fun () -> channel_length oc oc.base)

(* ---------- open and close ---------- *)

(* open_flag immediates in declaration order: rdonly wronly append
   creat trunc excl binary text nonblock. sa_std's own flag bits are
   1 read, 2 write, 4 create, 8 truncate, 16 append, and its access
   mode falls out of them the way stock's does, because Open_rdonly
   is O_RDONLY, which is zero: [Open_rdonly; Open_wronly] is plain
   wronly and [] is rdonly. Excl and nonblock ride in custom_flags
   as real Linux bits, and O_CLOEXEC is always there. *)
let open_desc path flags perm =
  check_path path;
  let rec go sa custom = function
    | [] -> (sa, custom)
    | 1 :: r -> go (sa lor 2) custom r
    | 2 :: r -> go (sa lor 16) custom r
    | 3 :: r -> go (sa lor 4) custom r
    | 4 :: r -> go (sa lor 8) custom r
    | 5 :: r -> go sa (custom lor 128) r
    | 8 :: r -> go sa (custom lor 2048) r
    | _ :: r -> go sa custom r
  in
  let sa, custom = go 0 524288 flags in
  let fd, errno = raw_open path sa perm custom in
  if errno <> 0 then sys_error_path path errno;
  fd

let close_desc fd =
  let r = raw_close fd in
  if r < 0 then sys_error (-r)

(* An input channel nobody closes gives its fd back when the
   collector finds it dead, which is the debt the GC section
   recorded. The closure must not capture the channel -- the
   registry marks closures, so a capturing one would keep its own
   channel alive for ever. Output channels stay in out_channels
   for flush_all, as stock keeps its channel list, so they are
   not the leak. *)
let chan_finalise c =
  if c.fd >= 0 then begin
    let fd = c.fd in
    c.fd <- -1;
    ignore (raw_close fd)
  end

let open_in_gen flags perm name =
  let c = make_chan (open_desc name flags perm) in
  ignore (gc_finalise_raw 0 chan_finalise c);
  c
let open_in name = open_in_gen [ 0; 7 ] 0 name
let open_in_bin name = open_in_gen [ 0; 6 ] 0 name

let open_out_gen flags perm name =
  let oc = make_chan (open_desc name flags perm) in
  out_channels := oc :: !out_channels;
  oc

let open_out name = open_out_gen [ 1; 3; 4; 7 ] 0o666 name
let open_out_bin name = open_out_gen [ 1; 3; 4; 6 ] 0o666 name

(* Closing twice is silent, and so is flushing a closed channel.
   Everything else on a closed channel meets fd -1 in the syscall
   and comes back Sys_error "Bad file descriptor", zero-length
   operations excepted because they never reach the fd. The
   positions after close are stock's garbage values, kept: pos_out
   answers offset+65536 and pos_in the end of the buffered window.
   A close_out whose flush fails has not closed anything. *)
let close_in_locked ic =
  if ic.fd >= 0 then begin
    let fd = ic.fd in
    ic.fd <- -1;
    ic.curr <- ic.max;
    let r = raw_close fd in
    if r < 0 then sys_error (-r)
  end

let close_in ic = with_chan ic (fun () -> close_in_locked ic)

let close_out_locked oc =
  if oc.fd >= 0 then begin
    flush oc;
    let fd = oc.fd in
    oc.fd <- -1;
    oc.curr <- buffer_size;
    let r = raw_close fd in
    if r < 0 then sys_error (-r)
  end

let close_out oc = with_chan oc (fun () -> close_out_locked oc)

let close_in_noerr ic = try close_in ic with _ -> ()

let close_out_noerr oc =
  (try flush oc with _ -> ());
  (try
     if oc.fd >= 0 then begin
       let fd = oc.fd in
       oc.fd <- -1;
       oc.curr <- buffer_size;
       ignore (raw_close fd)
     end
   with _ -> ())

let set_binary_mode _c _b = ()

let set_buffered_locked oc b =
  if not b then flush oc;
  oc.buffered <- b

let set_buffered oc b = with_chan oc (fun () -> set_buffered_locked oc b)

let is_buffered oc = oc.buffered

(* Creation order, stdout and stderr first. Each channel's
   Sys_error is swallowed so /dev/full cannot keep the others from
   flushing, but Sys_blocked_io goes through, probed. *)
let flush_all () =
  let rec rev acc = function [] -> acc | x :: r -> rev (x :: acc) r in
  let rec go = function
    | [] -> ()
    | oc :: rest ->
        (try flush oc with Sys_error _ -> ());
        go rest
  in
  go (rev [] !out_channels)

(* ---------- standard streams, at_exit, exit ---------- *)

let print_char c = output_char stdout c
let print_string s = output_string stdout s
let print_bytes s = output_bytes stdout s
let print_int i = output_string stdout (string_of_int i)
let print_float f = output_string stdout (string_of_float f)
let print_endline s = output_string stdout s; output_char stdout '\n'; flush stdout
let print_newline () = output_char stdout '\n'; flush stdout
let prerr_char c = output_char stderr c
let prerr_string s = output_string stderr s
let prerr_bytes s = output_bytes stderr s
let prerr_int i = output_string stderr (string_of_int i)
let prerr_float f = output_string stderr (string_of_float f)
let prerr_endline s = output_string stderr s; output_char stderr '\n'; flush stderr
let prerr_newline () = output_char stderr '\n'; flush stderr

let read_line () = flush stdout; input_line stdin

(* caml_int_of_string, in the shape the stock runtime accepts:
   an optional sign, 0x/0o/0b or decimal, underscores between
   digits, and nothing else -- " 42 " fails, it does not trim.
   Overflow is Failure too, with the 63-bit range. *)
let int_of_string s =
  let fail () = raise (Failure "int_of_string") in
  let n = string_length s in
  if n = 0 then fail ();
  let sign, i0 =
    match string_unsafe_get s 0 with
    | '-' -> (-1, 1)
    | '+' -> (1, 1)
    | _ -> (1, 0)
  in
  let base, unsigned, i0 =
    if i0 + 1 < n && string_unsafe_get s i0 = '0' then
      match string_unsafe_get s (i0 + 1) with
      | 'x' | 'X' -> (16, true, i0 + 2)
      | 'o' | 'O' -> (8, true, i0 + 2)
      | 'b' | 'B' -> (2, true, i0 + 2)
      | 'u' | 'U' -> (10, true, i0 + 2)
      | _ -> (10, false, i0)
    else (10, false, i0)
  in
  let digit c =
    match c with
    | '0' .. '9' -> code c - code '0'
    | 'a' .. 'z' -> code c - code 'a' + 10
    | 'A' .. 'Z' -> code c - code 'A' + 10
    | _ -> -1
  in
  (* The magnitude accumulates in Int64 because the unsigned forms
     reach 2^63-1 and then wrap into the negative half, probed:
     0x7fffffffffffffff is -1 while 0x8000000000000000 fails, and
     plain decimal stops at the signed range instead. *)
  let limit =
    if unsigned then 9223372036854775807L
    else if sign < 0 then 4611686018427387904L
    else 4611686018427387903L
  in
  let rec go i acc seen =
    if i >= n then (if seen then acc else fail ())
    else begin
      let c = string_unsafe_get s i in
      if c = '_' then
        if seen then go (i + 1) acc seen else fail ()
      else begin
        let d = digit c in
        if d < 0 || d >= base then fail ();
        let d = Int64.of_int d in
        if acc > Int64.div (Int64.sub limit d) (Int64.of_int base) then fail ();
        go (i + 1) (Int64.add (Int64.mul acc (Int64.of_int base)) d) true
      end
    end
  in
  let acc = go i0 0L false in
  let acc = if sign < 0 then Int64.neg acc else acc in
  (* Truncate to 63 bits the way tagging does. *)
  Int64.to_int (Int64.shift_right (Int64.shift_left acc 1) 1)

let int_of_string_opt s =
  try Some (int_of_string s) with Failure _ -> None

(* caml_int32_of_string, caml_int64_of_string and
   caml_nativeint_of_string: the three externals the vendored
   scanf.ml declares for itself, because the sized modules are not
   reachable from Scanf in stock either. One parser for the three,
   keyed by width, and it follows the stock runtime's parse_intnat
   step for step rather than the 63-bit shape above -- the magnitude
   accumulates as an unsigned 64-bit word with the runtime's own
   overflow checks (the threshold before the multiply, the wrap
   test after the addition), because a plain limit cannot spell
   2^64-1 in a signed word and a long digit string must fail
   instead of wrapping into range.

   The range rules are the runtime's, probed against 4.14.1 before
   they were written here. A signed spelling (plain decimal) stops
   at the signed range, so Int32.of_string "2147483648" fails while
   "0u4294967295" and "0xffffffff" are both -1; an unsigned spelling
   (0x/0o/0b/0u) reaches the full width and then wraps into the
   negative half, and a minus in front of one is tolerated the same
   way, which is why "-0xffffffffffffffff" is 1. Scanf leans on
   exactly this: it prefixes "0u"/"0x"/"0o"/"0b" onto the token it
   scanned for %u/%x/%o/%b and lets the primitive decide the range,
   so a parser that only knew the signed range would make %Lx
   refuse half its inputs. The Failure message names the module
   function even when Scanf asked, because stock's does --
   sscanf "9223372036854775808" "%Ld" comes back as a Scan_failure
   ending in "Int64.of_string".

   Digits are the runtime's parse_digit, 0-9 and a-f/A-F only, the
   first character after the sign and base must be one of them, and
   underscores may appear anywhere after it, trailing included:
   "42__" is 42, "_42" and "0x_42" fail. Anything else fails too,
   an embedded NUL included, since the runtime checks that it
   stopped at the end of the string. *)
let parse_int_string_bits errmsg nbits s =
  let fail () = raise (Failure errmsg) in
  let n = string_length s in
  if n = 0 then fail ();
  let sign, i0 =
    match string_unsafe_get s 0 with
    | '-' -> (-1, 1)
    | '+' -> (1, 1)
    | _ -> (1, 0)
  in
  let base, signedness, i0 =
    if i0 + 1 < n && string_unsafe_get s i0 = '0' then
      match string_unsafe_get s (i0 + 1) with
      | 'x' | 'X' -> (16, false, i0 + 2)
      | 'o' | 'O' -> (8, false, i0 + 2)
      | 'b' | 'B' -> (2, false, i0 + 2)
      | 'u' | 'U' -> (10, false, i0 + 2)
      | _ -> (10, true, i0)
    else (10, true, i0)
  in
  let digit c =
    match c with
    | '0' .. '9' -> code c - code '0'
    | 'a' .. 'f' -> code c - code 'a' + 10
    | 'A' .. 'F' -> code c - code 'A' + 10
    | _ -> -1
  in
  if i0 >= n then fail ();
  let d0 = digit (string_unsafe_get s i0) in
  if d0 < 0 || d0 >= base then fail ();
  let base64 = Int64.of_int base in
  let threshold = Int64.unsigned_div (-1L) base64 in
  let rec go i acc =
    if i >= n then acc
    else begin
      let c = string_unsafe_get s i in
      if c = '_' then go (i + 1) acc
      else begin
        let d = digit c in
        if d < 0 || d >= base then fail ();
        let d = Int64.of_int d in
        if Int64.unsigned_compare acc threshold > 0 then fail ();
        let acc = Int64.add (Int64.mul acc base64) d in
        if Int64.unsigned_compare acc d < 0 then fail ();
        go (i + 1) acc
      end
    end
  in
  let res = go (i0 + 1) (Int64.of_int d0) in
  if signedness then begin
    let half = Int64.shift_left 1L (nbits - 1) in
    if sign >= 0 then begin
      if Int64.unsigned_compare res half >= 0 then fail ()
    end else if Int64.unsigned_compare res half > 0 then fail ()
  end else if nbits < 64
              && Int64.unsigned_compare res (Int64.shift_left 1L nbits) >= 0
  then fail ();
  if sign < 0 then Int64.neg res else res

let int32_of_string_rt s =
  Int64.to_int32 (parse_int_string_bits "Int32.of_string" 32 s)
let int64_of_string_rt s = parse_int_string_bits "Int64.of_string" 64 s
(* Nativeint is the whole word on this target, as it is everywhere
   else in the compiler; a 32-bit target would change the width
   here and in box_sized together. *)
let nativeint_of_string_rt s =
  Int64.to_nativeint (parse_int_string_bits "Nativeint.of_string" 64 s)

let int32_of_string_opt s =
  try Some (int32_of_string_rt s) with Failure _ -> None
let int64_of_string_opt s =
  try Some (int64_of_string_rt s) with Failure _ -> None
let nativeint_of_string_opt s =
  try Some (nativeint_of_string_rt s) with Failure _ -> None

let read_int () = int_of_string (read_line ())
let read_int_opt () = int_of_string_opt (read_line ())

let bool_of_string = function
  | "true" -> true
  | "false" -> false
  | _ -> invalid_arg "bool_of_string"

let bool_of_string_opt = function
  | "true" -> Some true
  | "false" -> Some false
  | _ -> None

(* Stock's own shape: the exit function is a closure chain, each
   handler runs once, and a pass runs the chain it captured at the
   start -- a handler registered during the pass waits for the next
   one, which at natural exit means it never runs. A handler that
   raises stops this pass; the uncaught path runs do_at_exit again
   and the handlers that had not run yet still do, because their
   once-flags were never cleared. flush_all is the chain's base. *)
let exit_function = ref flush_all
let at_exit f =
  let yet_to_run = ref true in
  let old_exit = !exit_function in
  exit_function :=
    (fun () ->
       if !yet_to_run then begin yet_to_run := false; f () end;
       old_exit ())
let do_at_exit () = !exit_function ()
let exit code =
  do_at_exit ();
  raw_exit code

let uncaught_cleanup () = try do_at_exit () with _ -> ()

(* ---------- Digest over channels ---------- *)

(* Any negative length reads to end of input, probed with -2 and
   -100 as well as -1. A short channel raises End_of_file with the
   bytes already consumed, because the reading goes through input
   exactly as stock's does. sa_std's MD5 is one-shot, so the data
   is gathered whole; the buffer state left behind is stock's. *)
let digest_channel ic len =
  if len = 0 then raw_md5 (bytes_create 0) 0 0
  else if len > 0 then begin
    let b = bytes_create len in
    unsafe_really_input ic b 0 len;
    raw_md5 b 0 len
  end else begin
    let buf = ref (bytes_create buffer_size) in
    let used = ref 0 in
    let rec go () =
      if !used = bytes_length !buf then begin
        let bigger = bytes_create (2 * bytes_length !buf) in
        bytes_blit !buf 0 bigger 0 !used;
        buf := bigger
      end;
      let r = input ic !buf !used (bytes_length !buf - !used) in
      if r > 0 then begin used := !used + r; go () end
    in
    go ();
    raw_md5 !buf 0 !used
  end

let digest_file name =
  let ic = open_in_bin name in
  match digest_channel ic (-1) with
  | d -> close_in ic; d
  | exception e -> close_in ic; raise e

let digest_input ic = really_input_string ic 16


(* ---------- channels for Unix, close-on-exec, signals ----------

   Unix.in_channel_of_descr and friends land here because the
   channel record is this unit's. An output channel made from a
   descriptor joins out_channels, so exit flushes it the way stock
   does; forgetting that would lose the tail of anything written to
   a socket or a pipe. *)

let chan_of_fd_in fd = make_chan fd

let chan_of_fd_out fd =
  let oc = make_chan fd in
  out_channels := oc :: !out_channels;
  oc

let fd_of_chan c = c.fd

(* The close-on-exec registry, with the kernel flag beside it now.
   Bear's sa_fcntl landed in fc548aa, so cloexec_set sets FD_CLOEXEC
   for real and an exec the kernel performs closes the descriptor
   itself. The registry stays anyway, because the backend's spawn
   routes still inherit descriptors the kernel flag would have
   closed only at exec, and a shell closing the registered numbers
   in the child is what covers those. This lives in the runtime
   rather than in Unix because Sys.command spawns too, and a
   registry only Unix consulted would leak descriptors through the
   shell. The fcntl result is ignored here on purpose: internal
   callers clean up numbers that may already be closed, and the
   public Unix functions check their own descriptor first. *)
let cloexec_fds : int list ref = ref []

(* The update retries when the list moved under it. Computing the
   new list calls functions, so another thread can register its
   pipes in the middle, and storing a list computed from the old
   one would erase them -- that is not hypothetical, it is how a
   concurrent gzip child ended up holding its own four pipe ends
   and waiting forever for an EOF only it could deliver. Between
   the physical-equality test and the store there is no call, loop
   or blocking call, which are the scheduler's only switching
   points, so the two are one step. A mutex cannot do this job:
   the list is read between fork and execve, where a lock another
   thread held at the fork would name a thread the child lacks. *)
let rec cloexec_set fd on =
  let old = !cloexec_fds in
  let rec drop = function
    | [] -> []
    | f :: r -> if f = fd then drop r else f :: drop r
  in
  let nw = if on then fd :: drop old else drop old in
  if !cloexec_fds != old then cloexec_set fd on
  else begin
    cloexec_fds := nw;
    ignore (raw_fcntl fd 2 (if on then 1 else 0))
  end

let dup_onto src dst =
  if src <> dst then ignore (raw_dup2 src dst 0)

(* The closings a shell performs before it execs the real program:
   "exec 3>&- 5>&-; ". Closing them in the parent around the spawn
   was the first design and the corpus killed it in an instructive
   way -- the copies duped aside to restore from are themselves open
   descriptors, so the child inherited every secret under a
   different number, and a cat whose stdin pipe's write end came
   along never saw EOF. A shell that closes the numbers and then
   execs leaves nothing behind, and the pid stays the program's. *)
(* The same registry as a list, for exec in place: there is no child
   for a shell to close numbers in, so the caller closes them itself
   once the program has passed its prechecks. *)
let cloexec_list () = !cloexec_fds

let cloexec_closings () =
  match !cloexec_fds with
  | [] -> ""
  | fds ->
      let rec go acc = function
        | [] -> acc
        | fd :: r -> go (acc ^ " " ^ string_of_int fd ^ ">&-") r
      in
      "exec" ^ go "" fds ^ "; "

(* Signals. The backend's sigaction handler only sets a bit in a
   pending mask (docs/SIGNALS-BEAR.md); the collector's state holds
   the closures, and allocation plus the blocking calls poll the
   mask and run handlers at safe points. This unit owns the OCaml
   meaning on top: the number mapping, the previous disposition,
   and stock's exact refusals, all probed against 4.14.1 before
   they were written here.

   The numbers need care, because two systems share one int. Sys.sig*
   are negative abstract numbers in a fixed order; a positive number
   is the operating system's own, which is how notty passes SIGWINCH
   as a plain 28. A handler sees the abstract number when the signal
   has one and the system's otherwise -- install on 14 and the
   handler still hears -2, probed -- so the argument is computed
   once, here, and stored beside the closure. Dispositions key on
   the system number for the same reason: 14 and Sys.sigalrm are one
   signal, and the old recorded-only table keyed on whatever the
   caller spelled, which would have answered "default" for a
   handler installed under the other spelling.

   Without the signal exits the behaviour is what it always was.
   Ignore and default are recorded, so Sys.signal answers the
   previous disposition truthfully and ococ's five SIGPIPE ignores
   compile and run. The recorded initial disposition stays
   "default" whatever the kernel was told, because stock reports
   default there too, probed, even under an inherited ignore --
   and since bear's fc548aa removed the backend's startup ignore,
   an inherited ignore is a real case rather than a masked one. A handler refuses by name, because recording
   one that never runs would hang cli_wire's alarm timer and freeze
   notty's terminal size instead of failing either. *)
type signal_handler =
  | Signal_default
  | Signal_ignore
  | Signal_handle of (int -> unit)

(* Linux numbers for the abstract order, the same table unix.ml
   carries for kill and wait status. *)
let linux_signals =
  [ 6; 14; 8; 1; 4; 2; 9; 13; 3; 11; 15; 10; 12; 17; 18; 19; 20; 21;
    22; 26; 27; 7; 29; 31; 5; 23; 24; 25 ]

let signal_dispositions : (int * signal_handler) list ref = ref []

(* The system number, with stock's refusals: a number outside both
   systems is Invalid_argument, while 0 reaches the kernel and
   comes back EINVAL, so 0 stays a Sys_error here too. Signals 32
   and 33 are the C library's and the kernel refuses them itself;
   nothing here needs to know that. *)
let os_signal n =
  if n < 0 then begin
    let rec go i = function
      | [] -> invalid_arg "Sys.signal: unavailable signal"
      | x :: r -> if i = -n then x else go (i + 1) r
    in
    go 1 linux_signals
  end else if n > 64 then invalid_arg "Sys.signal: unavailable signal"
  else n

let handler_arg os =
  let rec go i = function
    | [] -> os
    | x :: r -> if x = os then -i else go (i + 1) r
  in
  go 1 linux_signals

let sys_signal n h =
  let os = os_signal n in
  if os = 0 then sys_error 22;
  (match h with
   | Signal_handle f ->
       if exits_mask () land 1 = 0 then
         raise
           (Failure
              "Sys.signal: the ocaml-sci backend has no signal handler exit yet (sa_signal_watch and friends, docs/SIGNALS-BEAR.md); refusing rather than recording a handler that would never run");
       let r = signal_install os f (handler_arg os) in
       if r < 0 then sys_error (-r)
   | Signal_ignore | Signal_default ->
       if exits_mask () land 1 <> 0 then begin
         let r = signal_dispose (match h with Signal_ignore -> 0 | _ -> 1) os in
         if r < 0 then sys_error (-r);
         signal_clear os
       end);
  let rec find = function
    | [] -> Signal_default
    | (x, p) :: r -> if x = os then p else find r
  in
  let rec drop = function
    | [] -> []
    | (x, _) :: r when x = os -> drop r
    | e :: r -> e :: drop r
  in
  let prev = find !signal_dispositions in
  signal_dispositions := (os, h) :: drop !signal_dispositions;
  prev

let sys_set_signal n h = ignore (sys_signal n h)

(* Sys.catch_break is a SIGINT handler that raises Sys.Break, and
   turning it off restores the default, probed. The handler runs at
   the next safe point, so a blocked channel read retries only
   after the poll has had its say, which is what makes Break
   interrupt read_line rather than wait for the line. *)
let sys_catch_break on =
  if on then
    sys_set_signal (-6) (Signal_handle (fun _ -> raise Sys.Break))
  else sys_set_signal (-6) Signal_default

(* ---------- Sys ---------- *)

let sys_argv = raw_argv ()
let sys_executable_name = raw_exe ()
let sys_interactive = ref false
let runtime_warnings = ref false

let sys_file_exists path =
  if has_nul path || string_length path >= 4096 then false
  else raw_exists path = 0

(* sa_std's metadata is lstat, so is_directory takes the two-step
   route the probe verified: O_PATH first, whose errno is the one
   stock raises, then O_PATH|O_DIRECTORY to decide. O_PATH needs no
   permissions, so 000 files and directories judge correctly. *)
let sys_is_directory path =
  check_path path;
  let fd, errno = raw_open path 0 0 2097152 in
  if errno <> 0 then sys_error_path path errno;
  ignore (raw_close fd);
  let fd, errno = raw_open path 0 0 (2097152 lor 65536) in
  if errno = 0 then begin ignore (raw_close fd); true end
  else if errno = 20 then false
  else sys_error_path path errno

let sys_remove path =
  check_path path;
  let e = raw_unlink path in
  if e <> 0 then sys_error_path path e

(* rename's message carries neither path, except the NUL check,
   which names the offending one, source first. *)
let sys_rename src dst =
  check_path src;
  check_path dst;
  let e = raw_rename src dst in
  if e <> 0 then sys_error e

let sys_mkdir path perm =
  check_path path;
  let e = raw_mkdir path perm in
  if e <> 0 then sys_error_path path e

let sys_rmdir path =
  check_path path;
  let e = raw_rmdir path in
  if e <> 0 then sys_error_path path e

(* sa_env_set_current_dir writes no errno, and its status cannot
   tell ENOTDIR from EACCES. The O_PATH|O_DIRECTORY probe first
   gives the real errno; chdir itself then only fails in ways the
   probe already covered. *)
let sys_chdir path =
  check_path path;
  let fd, errno = raw_open path 0 0 (2097152 lor 65536) in
  if errno <> 0 then sys_error_path path errno;
  ignore (raw_close fd);
  let st = raw_chdir path in
  if st <> 0 then sys_error_path path 13

let sys_getcwd () =
  let s = raw_getcwd () in
  if s = "" then sys_error 2 else s

let sys_readdir path =
  check_path path;
  let a, errno = raw_readdir path in
  if errno <> 0 then sys_error_path path errno;
  a

(* glibc system() in outcome: /bin/sh -c, stdio inherited, nothing
   flushed first -- buffered stdout really does land after the
   child's output. A shell killed by a signal answers 255 whatever
   the signal was. The backend's spawn staging area is about 7.9KB
   and unchecked, where a 9000-byte command silently answers 127
   and 20000 bytes segfault the parent, so long commands refuse
   loudly here until bear bounds it. *)
let sys_command cmd =
  if has_nul cmd then sys_error_path cmd 22;
  if string_length cmd > 7000 then
    raise
      (Sys_error
         "Sys.command: command longer than the backend spawn staging \
          area (about 7.9KB, unchecked in ocaml-sci; refusing rather \
          than answering 127 or crashing)");
  (* /bin/sh here is dash, which cannot spell a two-digit descriptor
     in a redirection, so Sys.command closes only the single-digit
     ones. Unix's spawn routes go through bash and close them all. *)
  let raw =
    let rec go acc = function
      | [] -> acc
      | fd :: r ->
          go (if fd < 10 then acc ^ " " ^ string_of_int fd ^ ">&-" else acc) r
    in
    let closings =
      match go "" !cloexec_fds with "" -> "" | c -> "exec" ^ c ^ "; "
    in
    raw_command (closings ^ cmd)
  in
  if raw land 127 = 0 then (raw lsr 8) land 255 else 255

let sys_enable_runtime_warnings b = runtime_warnings := b
let sys_runtime_warnings_enabled () = !runtime_warnings

(* ---------- C-shaped format primitives ---------- *)

(* caml_format_int and friends, caml_format_float and
   caml_hexstring_of_float: the handful of C conversions the
   official CamlinternalFormat leans on. The OCaml layer above them
   already does width, padding, %a, %t and the format tree itself,
   so what arrives here is narrow -- one integer conversion, or a
   float conversion with an optional sign flag and a precision --
   and anything outside those shapes refuses by name instead of
   printing something plausible. The integer side keeps width and
   precision anyway, because the vendored Uchar asks for %04X and a
   primitive that only served Printf would break it.

   Float digits are exact, the same construction string_of_float
   uses in the SA runtime: a finite double is m*2^e, its decimal
   expansion is a finite integer times a power of ten, and building
   that integer in base ten makes correct rounding a plain look at
   the dropped digits. Ties go to even, which is what glibc printf
   does under the default rounding mode and therefore what stock
   prints. Output goes through a doubling bytes buffer on the heap,
   so a precision of a hundred thousand is a big string rather than
   a smashed stack buffer. *)

type fmt_buf = { mutable fb_bytes : bytes; mutable fb_len : int }

let fb_create () = { fb_bytes = bytes_create 64; fb_len = 0 }

let fb_ensure b n =
  let cap = bytes_length b.fb_bytes in
  if b.fb_len + n > cap then begin
    let rec grow c = if c >= b.fb_len + n then c else grow (c * 2) in
    let nb = bytes_create (grow (max cap 64)) in
    bytes_blit b.fb_bytes 0 nb 0 b.fb_len;
    b.fb_bytes <- nb
  end

let fb_char b c =
  fb_ensure b 1;
  bytes_unsafe_set b.fb_bytes b.fb_len c;
  b.fb_len <- b.fb_len + 1

let fb_string b s =
  let n = string_length s in
  fb_ensure b n;
  string_blit s 0 b.fb_bytes b.fb_len n;
  b.fb_len <- b.fb_len + n

let fb_repeat b c n =
  if n > 0 then begin
    fb_ensure b n;
    for i = 0 to n - 1 do bytes_unsafe_set b.fb_bytes (b.fb_len + i) c done;
    b.fb_len <- b.fb_len + n
  end

let fb_contents b =
  let s = bytes_create b.fb_len in
  bytes_blit b.fb_bytes 0 s 0 b.fb_len;
  bytes_to_string s

let fmt_bad what fmt =
  invalid_arg
    ("ocaml-sa: " ^ what ^ " format " ^ fmt
     ^ " (outside the conversion shapes CamlinternalFormat sends; "
     ^ "the primitive refuses it rather than guessing)")

let fmt_is_digit c = c >= '0' && c <= '9'

(* A decimal number in a format string, capped so a hostile
   precision cannot wrap the 63-bit int and come out small. The cap
   sits far past anything the 256MiB arena could hold anyway, so a
   capped value still fails loudly at allocation rather than
   printing a short string. *)
let fmt_number fmt i =
  let n = ref 0 in
  while !i < string_length fmt && fmt_is_digit (string_unsafe_get fmt !i) do
    if !n < 1000000000 then
      n := !n * 10 + (code (string_unsafe_get fmt !i) - 48);
    incr i
  done;
  !n

let format_int_w bits fmt n =
  let len = string_length fmt in
  if len < 2 || string_unsafe_get fmt 0 <> '%' then fmt_bad "caml_format_int" fmt;
  let i = ref 1 in
  let fminus = ref false and fplus = ref false and fspace = ref false in
  let fhash = ref false and fzero = ref false in
  let rec flags () =
    if !i < len then
      match string_unsafe_get fmt !i with
      | '-' -> fminus := true; incr i; flags ()
      | '+' -> fplus := true; incr i; flags ()
      | ' ' -> fspace := true; incr i; flags ()
      | '#' -> fhash := true; incr i; flags ()
      | '0' -> fzero := true; incr i; flags ()
      | _ -> ()
  in
  flags ();
  let width = fmt_number fmt i in
  let prec =
    if !i < len && string_unsafe_get fmt !i = '.' then begin
      incr i; fmt_number fmt i
    end else -1
  in
  (* The length letters CamlinternalFormat writes (%ld, %Ld, %nd).
     The width is already known from which primitive was called, so
     the letter only has to be stepped over. *)
  if !i < len
     && (string_unsafe_get fmt !i = 'l' || string_unsafe_get fmt !i = 'L'
         || string_unsafe_get fmt !i = 'n')
  then incr i;
  if !i <> len - 1 then fmt_bad "caml_format_int" fmt;
  let conv = string_unsafe_get fmt !i in
  let base, upper, signed =
    match conv with
    | 'd' | 'i' -> (10, false, true)
    | 'u' -> (10, false, false)
    | 'x' -> (16, false, false)
    | 'X' -> (16, true, false)
    | 'o' -> (8, false, false)
    | _ -> fmt_bad "caml_format_int" fmt
  in
  let masked =
    if bits >= 64 then n
    else
      Int64.logand n
        (Int64.sub (Int64.shift_left 1L bits) 1L)
  in
  let neg = signed && Int64.compare n 0L < 0 in
  let mag =
    if signed then (if neg then Int64.neg n else n) else masked
  in
  (* Digits from the end of a scratch buffer. Int64.neg of min_int
     is min_int itself, whose unsigned reading is exactly the
     magnitude, so unsigned division handles every corner without a
     special case. Precision zero with value zero prints no digits
     at all, as C says. *)
  let dbuf = bytes_create 64 in
  let di = ref 64 in
  let m = ref mag in
  if mag = 0L then begin
    if prec <> 0 then begin
      decr di; bytes_unsafe_set dbuf !di '0'
    end
  end else
    while !m <> 0L do
      let r = Int64.to_int (Int64.unsigned_rem !m (Int64.of_int base)) in
      m := Int64.unsigned_div !m (Int64.of_int base);
      decr di;
      bytes_unsafe_set dbuf !di
        (chr (if r < 10 then 48 + r else if upper then 55 + r else 87 + r))
    done;
  let ndig = 64 - !di in
  let prec_zeros = if prec > ndig then prec - ndig else 0 in
  (* # on octal forces a leading zero, on top of precision padding
     only when the padding did not already supply one: %#.3o of 64
     is 0100, %#.5o of 8 is 00010, and %#.0o of 0 is 0. *)
  let hash_zero =
    if !fhash && base = 8 && prec_zeros = 0
       && (ndig = 0 || bytes_unsafe_get dbuf !di <> '0')
    then 1 else 0
  in
  let prefix =
    if !fhash && base = 16 && mag <> 0L then (if upper then "0X" else "0x")
    else ""
  in
  let sign =
    if neg then "-"
    else if signed && !fplus then "+"
    else if signed && !fspace then " "
    else ""
  in
  let body =
    string_length sign + string_length prefix + hash_zero + prec_zeros + ndig
  in
  let pad = if width > body then width - body else 0 in
  (* The 0 flag pads with zeros after the sign and prefix, and C
     ignores it when a precision or a minus flag is present. *)
  let zero_pad = !fzero && not !fminus && prec < 0 in
  let b = fb_create () in
  if not !fminus && not zero_pad then fb_repeat b ' ' pad;
  fb_string b sign;
  fb_string b prefix;
  if zero_pad then fb_repeat b '0' pad;
  fb_repeat b '0' (hash_zero + prec_zeros);
  fb_ensure b ndig;
  bytes_blit dbuf !di b.fb_bytes b.fb_len ndig;
  b.fb_len <- b.fb_len + ndig;
  if !fminus then fb_repeat b ' ' pad;
  fb_contents b

let format_int63 fmt n = format_int_w 63 fmt (Int64.of_int n)
let format_int32_rt fmt n = format_int_w 32 fmt (Int64.of_int32 n)
let format_int64_rt fmt n = format_int_w 64 fmt n
let format_nativeint_rt fmt n = format_int_w 64 fmt (Int64.of_nativeint n)

(* The plain Printf shapes in one pass, for the compiler's
   fast_printf_plan: literal text, integer conversions with literal
   padding, %s, %b and %c. The specification is the compiler's
   encoding of the typed format tree -- L<len>;<bytes> for text,
   I<conv><sign><hash><padty><width>; for an integer, S and B with
   a padding type and width, C for a character -- so nothing here
   re-reads a format spelling or decides what %05s means. Padding
   is CamlinternalFormat's fix_padding written against the output
   buffer, sign and 0x prefix included, and the integer digits
   follow format_int_w's corners: 63-bit masking for the unsigned
   conversions, %#o forcing a leading zero only when the digits do
   not already start with one, no prefix on zero. Conversion words
   arrive in one block; ints, chars and bools read back as the ints
   they are, and a string is the same word in its own clothing,
   rooted by the block for as long as the buffer can allocate. *)
external fmt_as_string : int -> string = "%identity"
external fmt_as_float : int -> float = "%identity"
external fmt_arg : int array -> int -> int = "%array_unsafe_get"

let fb_padded b padty width src off len =
  let blit o n =
    if n > 0 then begin
      fb_ensure b n;
      bytes_blit src o b.fb_bytes b.fb_len n;
      b.fb_len <- b.fb_len + n
    end
  in
  if width <= len then blit off len
  else
    let pad = width - len in
    match padty with
    | 'L' -> blit off len; fb_repeat b ' ' pad
    | 'Z' when len > 0
               && (bytes_unsafe_get src off = '+'
                   || bytes_unsafe_get src off = '-'
                   || bytes_unsafe_get src off = ' ') ->
        fb_char b (bytes_unsafe_get src off);
        fb_repeat b '0' pad;
        blit (off + 1) (len - 1)
    | 'Z' when len > 1 && bytes_unsafe_get src off = '0'
               && (bytes_unsafe_get src (off + 1) = 'x'
                   || bytes_unsafe_get src (off + 1) = 'X') ->
        blit off 2;
        fb_repeat b '0' pad;
        blit (off + 2) (len - 2)
    | 'Z' -> fb_repeat b '0' pad; blit off len
    | _ -> fb_repeat b ' ' pad; blit off len

let fmt_fast_int b conv signc hash padty width n =
  let base =
    if conv = 'x' || conv = 'X' then 16 else if conv = 'o' then 8 else 10
  in
  let upper = conv = 'X' in
  let dbuf = bytes_create 80 in
  let di = ref 80 in
  let digit r =
    decr di;
    bytes_unsafe_set dbuf !di
      (chr (if r < 10 then 48 + r else if upper then 55 + r else 87 + r))
  in
  (* Digits from the end. An ordinary int stays an int, kept
     negative or zero so min_int needs no special case; only a
     negative value under an unsigned conversion, whose 63-bit
     reading does not fit an int, pays for boxed Int64 work. *)
  if conv <> 'd' && n < 0 then begin
    let m = ref (Int64.logand (Int64.of_int n) 0x7fffffffffffffffL) in
    while !m <> 0L do
      digit (Int64.to_int (Int64.unsigned_rem !m (Int64.of_int base)));
      m := Int64.unsigned_div !m (Int64.of_int base)
    done
  end else begin
    let m = ref (if n > 0 then -n else n) in
    if !m = 0 then digit 0
    else
      while !m <> 0 do
        digit (-(!m mod base));
        m := !m / base
      done
  end;
  if hash = '1' && base = 8 && bytes_unsafe_get dbuf !di <> '0' then
    digit 0;
  if hash = '1' && base = 16 && n <> 0 then begin
    decr di; bytes_unsafe_set dbuf !di (if upper then 'X' else 'x');
    decr di; bytes_unsafe_set dbuf !di '0'
  end;
  if conv = 'd' then begin
    if n < 0 then (decr di; bytes_unsafe_set dbuf !di '-')
    else if signc = '+' then (decr di; bytes_unsafe_set dbuf !di '+')
    else if signc = 's' then (decr di; bytes_unsafe_set dbuf !di ' ')
  end;
  fb_padded b padty width dbuf !di (80 - !di)

(* The exact decimal expansion of a finite nonzero double:
   little-endian base-ten digits in a bytes buffer, the digit count,
   and q with value = digits * 10^q. m*5^1074 is the longest case
   at well under 800 digits. The digits themselves are built in SA
   (ocaml_fmt_exact_digits, base-1e9 limbs and chunked factors),
   because the OCaml spelling multiplied one base-ten digit at a
   time through refs and a %.15g cost 52 microseconds -- fine for a
   program that prints a float, ruinous for one that serializes a
   model catalog. *)
external raw_fmt_exact : bytes -> int64 -> int -> int = "ocaml_sa_fmt_exact"

let fmt_exact m0 e2 =
  let dig = bytes_create 1100 in
  let nd = raw_fmt_exact dig m0 e2 in
  (dig, nd, if e2 < 0 then e2 else 0)

(* Round the exact digits to [keep] significant digits, ties to
   even. The answer is big-endian digits, how many of them are real
   (the rest of the kept positions are zeros, which matters when a
   precision asks for a hundred thousand digits of 1.5), and the
   decimal exponent of the first digit. None means the value rounds
   to zero at this precision, which only %f can ask for. *)
let fmt_round dig nd x keep =
  let digit i = code (bytes_unsafe_get dig (nd - 1 - i)) in
  let rest_nonzero i =
    let rec go j = j < nd && (digit j <> 0 || go (j + 1)) in
    go i
  in
  if keep < 0 then None
  else if keep = 0 then
    (* The unit is ten times the leading digit's place, so only a
       leading digit past five, or five with something below it,
       reaches one unit; a lone five is a tie and zero is even. *)
    if digit 0 > 5 || (digit 0 = 5 && rest_nonzero 1) then
      let sigd = bytes_create 1 in
      bytes_unsafe_set sigd 0 (chr 1);
      Some (sigd, 1, x + 1)
    else None
  else if nd <= keep then begin
    let sigd = bytes_create nd in
    for i = 0 to nd - 1 do bytes_unsafe_set sigd i (chr (digit i)) done;
    Some (sigd, nd, x)
  end else begin
    let sigd = bytes_create keep in
    for i = 0 to keep - 1 do bytes_unsafe_set sigd i (chr (digit i)) done;
    let rd = digit keep in
    let up =
      rd > 5
      || (rd = 5
          && (rest_nonzero (keep + 1)
              || code (bytes_unsafe_get sigd (keep - 1)) mod 2 = 1))
    in
    if not up then Some (sigd, keep, x)
    else begin
      let i = ref (keep - 1) in
      while !i >= 0 && code (bytes_unsafe_get sigd !i) = 9 do
        bytes_unsafe_set sigd !i (chr 0);
        decr i
      done;
      if !i < 0 then begin
        (* 999... rounded up: one, then zeros the layouts supply,
           and the exponent moves. *)
        bytes_unsafe_set sigd 0 (chr 1);
        Some (sigd, 1, x + 1)
      end else begin
        bytes_unsafe_set sigd !i (chr (code (bytes_unsafe_get sigd !i) + 1));
        Some (sigd, keep, x)
      end
    end
  end

let fmt_sig_digit sigd ns i =
  if i < ns then code (bytes_unsafe_get sigd i) else 0

let fmt_sig_range b sigd ns lo hi =
  (* Real digits first, then the zero run in one fill, so a huge
     precision does not pay a call per zero. *)
  let real = min hi ns in
  for i = lo to real - 1 do
    fb_char b (chr (48 + code (bytes_unsafe_get sigd i)))
  done;
  fb_repeat b '0' (hi - max lo real)

(* Fixed layout: [prec] digits after the point, however large the
   integer part or the precision. *)
let fmt_fixed b rounded prec =
  match rounded with
  | None ->
      fb_char b '0';
      if prec > 0 then begin fb_char b '.'; fb_repeat b '0' prec end
  | Some (sigd, ns, x) ->
      let intlen = x + 1 in
      if intlen <= 0 then begin
        fb_string b "0.";
        fb_repeat b '0' (-intlen);
        fmt_sig_range b sigd ns 0 (prec + intlen)
      end else begin
        fmt_sig_range b sigd ns 0 intlen;
        if prec > 0 then begin
          fb_char b '.';
          fmt_sig_range b sigd ns intlen (intlen + prec)
        end
      end

let fmt_exponent b c x =
  fb_char b c;
  fb_char b (if x < 0 then '-' else '+');
  let a = abs x in
  if a < 10 then fb_char b '0';
  fb_string b (string_of_int a)

(* Scientific layout, optionally stripping the mantissa's trailing
   zeros the way %g wants. *)
let fmt_sci b rounded prec ec strip =
  let sigd, ns, x =
    match rounded with
    | Some r -> r
    | None -> (bytes_create 0, 0, 0)
  in
  let last = ref prec in
  if strip then
    while !last > 0 && fmt_sig_digit sigd ns !last = 0 do decr last done;
  fb_char b (chr (48 + fmt_sig_digit sigd ns 0));
  if !last > 0 then begin
    fb_char b '.';
    fmt_sig_range b sigd ns 1 (!last + 1)
  end;
  fmt_exponent b ec x

let rec format_float_rt fmt v =
  let len = string_length fmt in
  if len < 2 || string_unsafe_get fmt 0 <> '%' then fmt_bad "caml_format_float" fmt;
  let i = ref 1 in
  let fplus = ref false and fspace = ref false in
  let rec flags () =
    if !i < len then
      match string_unsafe_get fmt !i with
      | '+' -> fplus := true; incr i; flags ()
      | ' ' -> fspace := true; incr i; flags ()
      | _ -> ()
  in
  flags ();
  let prec =
    if !i < len && string_unsafe_get fmt !i = '.' then begin
      incr i; fmt_number fmt i
    end else 6
  in
  if !i <> len - 1 then fmt_bad "caml_format_float" fmt;
  let conv = string_unsafe_get fmt !i in
  (match conv with
   | 'f' | 'e' | 'E' | 'g' | 'G' -> ()
   | _ -> fmt_bad "caml_format_float" fmt);
  fmt_float_c conv !fplus !fspace prec v

(* One C float conversion, from the pieces rather than a spelling,
   so fmt_fast -- whose specification the compiler already decoded
   -- does not rebuild "%.15g" just to have it parsed back. *)
and fmt_float_c conv fplus fspace prec v =
  let bits = Int64.bits_of_float v in
  let neg = Int64.compare bits 0L < 0 in
  let exp = Int64.to_int (Int64.logand (Int64.shift_right_logical bits 52) 2047L) in
  let frac = Int64.logand bits 4503599627370495L in
  let b = fb_create () in
  (* The sign comes from the bit pattern, not the rounded value:
     %.0f of -0.4 is -0, and a negative NaN keeps its minus even
     under %+f, all probed against stock. *)
  if neg then fb_char b '-'
  else if fplus then fb_char b '+'
  else if fspace then fb_char b ' ';
  let upper = conv = 'E' || conv = 'G' in
  if exp = 2047 then
    fb_string b
      (if frac <> 0L then (if upper then "NAN" else "nan")
       else if upper then "INF" else "inf")
  else begin
    let m, e2 =
      if exp = 0 then (frac, -1074)
      else (Int64.add frac 4503599627370496L, exp - 1075)
    in
    if m = 0L then
      (match conv with
       | 'f' -> fmt_fixed b None prec
       | 'e' | 'E' ->
           fmt_sci b None prec (if upper then 'E' else 'e') false
       | _ -> fb_char b '0')
    else begin
      let dig, nd, q = fmt_exact m e2 in
      let x = nd - 1 + q in
      match conv with
      | 'f' -> fmt_fixed b (fmt_round dig nd x (x + 1 + prec)) prec
      | 'e' | 'E' ->
          fmt_sci b (fmt_round dig nd x (prec + 1)) prec
            (if upper then 'E' else 'e') false
      | _ ->
          (* %g: precision zero counts as one, and the choice between
             fixed and scientific uses the exponent after rounding,
             so %.6g of 999999.5 is 1e+06 rather than 1000000. *)
          let p = max prec 1 in
          (match fmt_round dig nd x p with
           | None -> fb_char b '0'
           | Some (_, _, x') as r ->
               if x' >= -4 && x' < p then begin
                 let start = b.fb_len in
                 fmt_fixed b r (p - 1 - x');
                 let has_dot = ref false in
                 for j = start to b.fb_len - 1 do
                   if bytes_unsafe_get b.fb_bytes j = '.' then has_dot := true
                 done;
                 if !has_dot then begin
                   while bytes_unsafe_get b.fb_bytes (b.fb_len - 1) = '0' do
                     b.fb_len <- b.fb_len - 1
                   done;
                   if bytes_unsafe_get b.fb_bytes (b.fb_len - 1) = '.' then
                     b.fb_len <- b.fb_len - 1
                 end
               end else
                 fmt_sci b r (p - 1) (if upper then 'E' else 'e') true)
    end
  end;
  fb_contents b

let fmt_fast spec args =
  let b = fb_create () in
  let len = string_length spec in
  let i = ref 0 and ai = ref 0 in
  let number () =
    let n = ref 0 in
    while string_unsafe_get spec !i <> ';' do
      n := !n * 10 + (code (string_unsafe_get spec !i) - 48);
      incr i
    done;
    incr i;
    !n
  in
  while !i < len do
    let c = string_unsafe_get spec !i in
    incr i;
    if c = 'L' then begin
      let n = number () in
      fb_ensure b n;
      string_blit spec !i b.fb_bytes b.fb_len n;
      b.fb_len <- b.fb_len + n;
      i := !i + n
    end else if c = 'C' then begin
      fb_char b (chr (fmt_arg args !ai));
      incr ai
    end else if c = 'I' then begin
      let conv = string_unsafe_get spec !i in
      let signc = string_unsafe_get spec (!i + 1) in
      let hash = string_unsafe_get spec (!i + 2) in
      let padty = string_unsafe_get spec (!i + 3) in
      i := !i + 4;
      let width = number () in
      fmt_fast_int b conv signc hash padty width (fmt_arg args !ai);
      incr ai
    end else if c = 'F' then begin
      let conv = string_unsafe_get spec !i in
      let signc = string_unsafe_get spec (!i + 1) in
      let padty = string_unsafe_get spec (!i + 2) in
      i := !i + 3;
      let width = number () in
      let prec = number () in
      let text =
        fmt_float_c conv (signc = '+') (signc = 's') prec
          (fmt_as_float (fmt_arg args !ai))
      in
      incr ai;
      fb_padded b padty width (bytes_of_string text) 0 (string_length text)
    end else begin
      let padty = string_unsafe_get spec !i in
      incr i;
      let width = number () in
      let text =
        if c = 'S' then fmt_as_string (fmt_arg args !ai)
        else if fmt_arg args !ai <> 0 then "true" else "false"
      in
      incr ai;
      fb_padded b padty width (bytes_of_string text) 0 (string_length text)
    end
  done;
  fb_contents b

(* caml_hexstring_of_float, straight from the bit pattern. A
   negative precision means as many digits as necessary (trailing
   zero nibbles trimmed); a stated precision rounds the 52 fraction
   bits to that many hex digits, ties to even, and a carry can take
   the leading digit to 2 without renormalizing, because stock
   prints %.0h of max_float as 0x2p+1023. Subnormals keep exponent
   -1022 with a zero leading digit. Infinity and NaN get their OCaml
   names here, unlike caml_format_float's C spellings, and the sign
   character is '-', '+' or ' ' as CamlinternalFormat passes it. *)
let hexstring_of_float_rt v prec signc =
  let bits = Int64.bits_of_float v in
  let neg = Int64.compare bits 0L < 0 in
  let exp = Int64.to_int (Int64.logand (Int64.shift_right_logical bits 52) 2047L) in
  let frac = Int64.logand bits 4503599627370495L in
  let b = fb_create () in
  if neg then fb_char b '-'
  else if signc = '+' || signc = ' ' then fb_char b signc;
  if exp = 2047 then fb_string b (if frac <> 0L then "nan" else "infinity")
  else begin
    let leading = ref (if exp = 0 then 0 else 1) in
    let e = if exp = 0 then (if frac = 0L then 0 else -1022) else exp - 1023 in
    let dig = bytes_create 13 in
    for i = 0 to 12 do
      bytes_unsafe_set dig i
        (chr
           (Int64.to_int
              (Int64.logand (Int64.shift_right_logical frac (48 - 4 * i)) 15L)))
    done;
    let ndig = ref 13 in
    if prec < 0 then begin
      while !ndig > 0 && code (bytes_unsafe_get dig (!ndig - 1)) = 0 do
        decr ndig
      done
    end else if prec < 13 then begin
      ndig := prec;
      let rd = code (bytes_unsafe_get dig prec) in
      let rec rest j =
        j < 13 && (code (bytes_unsafe_get dig j) <> 0 || rest (j + 1))
      in
      let last =
        if prec = 0 then !leading else code (bytes_unsafe_get dig (prec - 1))
      in
      if rd > 8 || (rd = 8 && (rest (prec + 1) || last mod 2 = 1)) then begin
        let i = ref (prec - 1) in
        while !i >= 0 && code (bytes_unsafe_get dig !i) = 15 do
          bytes_unsafe_set dig !i (chr 0);
          decr i
        done;
        if !i < 0 then leading := !leading + 1
        else
          bytes_unsafe_set dig !i (chr (code (bytes_unsafe_get dig !i) + 1))
      end
    end else ndig := 13;
    fb_string b "0x";
    fb_char b (chr (48 + !leading));
    let shown = if prec < 0 then !ndig else prec in
    if shown > 0 then begin
      fb_char b '.';
      for i = 0 to min shown !ndig - 1 do
        let d = code (bytes_unsafe_get dig i) in
        fb_char b (chr (if d < 10 then 48 + d else 87 + d))
      done;
      fb_repeat b '0' (shown - min shown !ndig)
    end;
    fb_char b 'p';
    fb_char b (if e < 0 then '-' else '+');
    fb_string b (string_of_int (abs e))
  end;
  fb_contents b

(* Stdlib.valid_float_lexem, the system-use helper string_of_float
   is spelled with in stock: a trailing dot when the text is all
   digits and minus signs, the text itself otherwise. *)
let valid_float_lexem s =
  let l = string_length s in
  let rec loop i =
    if i >= l then s ^ "."
    else
      match string_unsafe_get s i with
      | '0' .. '9' | '-' -> loop (i + 1)
      | _ -> s
  in
  loop 0
external array_make : int -> int -> int array = "caml_make_vect"
external array_length : int array -> int = "%array_length"
external ag : int array -> int -> int = "%array_unsafe_get"
external aset : int array -> int -> int -> unit = "%array_unsafe_set"
external fp_get : float array -> int -> float = "%array_unsafe_get"

(* 10^0 through 10^22, every one of them exact in a double:
   10^22 is 2^22 * 5^22 and 5^22 still fits the 53-bit significand,
   while 5^23 does not, which is where the table has to stop. *)
let fp_pow10 =
  [| 1e0; 1e1; 1e2; 1e3; 1e4; 1e5; 1e6; 1e7; 1e8; 1e9; 1e10; 1e11;
     1e12; 1e13; 1e14; 1e15; 1e16; 1e17; 1e18; 1e19; 1e20; 1e21; 1e22 |]

(* caml_float_of_string, correctly rounded. Stock leans on glibc
   strtod after stripping underscores, and glibc rounds to nearest,
   ties to even, so this has to be exact rather than close: the
   decimal digits become a big integer, the power of ten becomes
   another, and one exact division gives enough bits plus a
   remainder that says whether the tail is zero, a tie, or past
   it. Hexadecimal floats are exact by construction. Big integers
   are base 2^30 in an int array, little end first; division is
   bit by bit, which is plenty for the few thousand bits a double
   can ask about, and much easier to trust than Knuth D. *)
type bigint = { mutable bl : int array; mutable bn : int }

let bi_make () = { bl = [|0;0;0;0;0;0;0;0;0;0;0;0;0;0;0;0|]; bn = 0 }
let bi_norm a =
  while a.bn > 0 && (ag a.bl (a.bn - 1)) = 0 do a.bn <- a.bn - 1 done
let bi_push a v =
  if a.bn = array_length a.bl then begin
    let b = array_make (2 * a.bn) 0 in
    for i = 0 to a.bn - 1 do aset b (i) (ag a.bl (i)) done; a.bl <- b
  end;
  aset a.bl (a.bn) v; a.bn <- a.bn + 1
let bi_copy a =
  let b = array_make (array_length a.bl) 0 in for i = 0 to a.bn - 1 do aset b (i) (ag a.bl (i)) done; { bl = b; bn = a.bn }
let bi_mul_small a m =
  let carry = ref 0 in
  for i = 0 to a.bn - 1 do
    let v = (ag a.bl (i)) * m + !carry in
    aset a.bl (i) (v land 0x3fffffff); carry := v lsr 30
  done;
  while !carry > 0 do bi_push a (!carry land 0x3fffffff); carry := !carry lsr 30 done
let bi_add_small a v =
  let carry = ref v and i = ref 0 in
  while !carry > 0 do
    if !i = a.bn then bi_push a 0;
    let x = (ag a.bl (!i)) + !carry in
    aset a.bl (!i) (x land 0x3fffffff); carry := x lsr 30; incr i
  done
let bi_bitlen a =
  if a.bn = 0 then 0
  else
    let top = (ag a.bl (a.bn - 1)) and n = ref 0 in
    while top lsr !n > 0 do incr n done;
    (a.bn - 1) * 30 + !n
let bi_bit a i =
  if i / 30 >= a.bn then 0 else ((ag a.bl (i / 30)) lsr (i mod 30)) land 1
let bi_shl a n =
  let words = n / 30 and bits = n mod 30 in
  let b = bi_make () in
  for _ = 1 to words do bi_push b 0 done;
  let carry = ref 0 in
  for i = 0 to a.bn - 1 do
    let v = ((ag a.bl (i)) lsl bits) lor !carry in
    bi_push b (v land 0x3fffffff); carry := v lsr 30
  done;
  if !carry > 0 then bi_push b !carry;
  bi_norm b; b
let bi_cmp a b =
  if a.bn <> b.bn then compare a.bn b.bn
  else
    let i = ref (a.bn - 1) and r = ref 0 in
    while !i >= 0 && !r = 0 do r := compare (ag a.bl (!i)) (ag b.bl (!i)); decr i done;
    !r
let bi_sub a b =
  let borrow = ref 0 in
  for i = 0 to a.bn - 1 do
    let x = (ag a.bl (i)) - (if i < b.bn then (ag b.bl (i)) else 0) - !borrow in
    if x < 0 then (aset a.bl (i) (x + 0x40000000); borrow := 1)
    else (aset a.bl (i) x; borrow := 0)
  done;
  bi_norm a

(* floor(a / b) as a smallish big integer, with the remainder. *)
let bi_divmod a b =
  let q = bi_make () and r = bi_copy a in
  let shift = bi_bitlen a - bi_bitlen b in
  for i = shift downto 0 do
    let d = bi_shl b i in
    if bi_cmp r d >= 0 then begin
      bi_sub r d;
      while q.bn <= i / 30 do bi_push q 0 done;
      aset q.bl (i / 30) ((ag q.bl (i / 30)) lor (1 lsl (i mod 30)))
    end
  done;
  bi_norm q; (q, r)

let bi_pow10 n =
  let a = bi_make () in
  bi_push a 1;
  let n = ref n in
  while !n >= 9 do bi_mul_small a 1000000000; n := !n - 9 done;
  while !n > 0 do bi_mul_small a 10; decr n done;
  a

(* Round (bits, sticky) where value = bits * 2^e plus a tail that is
   zero when sticky = 0, exactly half of the last kept unit is
   handled by the caller widening bits first. Here bits has at
   least 60 bits or is exact, and tail says: 0 exact below bits,
   1 nonzero below the last bit of bits. *)
let float_of_bits_scaled sign bits e tail =
  let len = bi_bitlen bits in
  if len = 0 then if sign then -0. else 0.
  else
    (* Normalise so the leading bit sits at position 52, keeping
       two guard bits below it in the integer we round. *)
    let want = 55 in
    let shift = len - want in
    let guard_tail = ref tail in
    let m =
      if shift > 0 then begin
        for i = 0 to shift - 1 do
          if bi_bit bits i = 1 then guard_tail := 1
        done;
        let v = ref 0L in
        for i = want - 1 downto 0 do
          v := Int64.logor (Int64.shift_left !v 1)
                 (Int64.of_int (bi_bit bits (shift + i)))
        done; !v
      end else begin
        let v = ref 0L in
        for i = len - 1 downto 0 do
          v := Int64.logor (Int64.shift_left !v 1) (Int64.of_int (bi_bit bits i))
        done;
        Int64.shift_left !v (-shift)
      end
    in
    let e = e + shift in
    (* value = m * 2^e + tail, m has 55 bits (leading at 54), or
       fewer when the input was exact and small -- no, the shift
       above always leaves the leading bit at 54. *)
    let exp = e + 54 in
    if exp > 1023 then if sign then neg_infinity else infinity
    else
      let keep, e2 =
        if exp >= -1022 then (52, exp)
        else (52 - (-1022 - exp), -1022)
      in
      if keep < 0 then
        (* Below half of the smallest subnormal, unless exactly
           the tie cases the widened bits still show. *)
        if keep = -1 && (Int64.logand m (Int64.pred (Int64.shift_left 1L 54)) <> 0L
                         || !guard_tail = 1)
        then Int64.float_of_bits
               (Int64.logor (if sign then Int64.min_int else 0L) 1L)
        else if sign then -0. else 0.
      else
        let drop = 54 - keep in
        let kept = Int64.shift_right_logical m drop in
        let rest = Int64.logand m (Int64.pred (Int64.shift_left 1L drop)) in
        let half = Int64.shift_left 1L (drop - 1) in
        let up =
          rest > half || (rest = half && (!guard_tail = 1 || Int64.logand kept 1L = 1L))
        in
        let kept = if up then Int64.succ kept else kept in
        let kept, e2 =
          if exp >= -1022 && kept = Int64.shift_left 1L 53 then
            (Int64.shift_left 1L 52, e2 + 1)
          else (kept, e2)
        in
        if e2 > 1023 then if sign then neg_infinity else infinity
        else
          let bits64 =
            if exp >= -1022 || kept >= Int64.shift_left 1L 52 then
              Int64.logor
                (Int64.shift_left (Int64.of_int (e2 + 1023)) 52)
                (Int64.logand kept (Int64.pred (Int64.shift_left 1L 52)))
            else kept
          in
          Int64.float_of_bits
            (Int64.logor (if sign then Int64.min_int else 0L) bits64)

let float_of_string_rt orig =
  let fail () = raise (Failure "float_of_string") in
  (* Stock strips underscores first, wherever they are. Almost
     nothing has one, so the copy only happens when a scan finds
     one; the old shape copied every string twice and then copied
     the tail a third time to lowercase it. *)
  let s =
    let n = string_length orig in
    let rec has j =
      j < n && (string_unsafe_get orig j = '_' || has (j + 1))
    in
    if not (has 0) then orig
    else
      let b = bytes_create n and m = ref 0 in
      for j = 0 to n - 1 do
        if (string_unsafe_get orig (j)) <> '_' then (bytes_unsafe_set b !m (string_unsafe_get orig (j)); incr m)
      done;
      (let c = bytes_create !m in bytes_blit b 0 c 0 !m; bytes_to_string c)
  in
  let len = string_length s and i = ref 0 in
  while !i < len && ((string_unsafe_get s (!i)) = ' ' || (string_unsafe_get s (!i)) = '\t' || (string_unsafe_get s (!i)) = '\n' || (string_unsafe_get s (!i)) = '\011' || (string_unsafe_get s (!i)) = '\012' || (string_unsafe_get s (!i)) = '\r') do incr i done;
  let sign = ref false in
  if !i < len && ((string_unsafe_get s (!i)) = '-' || (string_unsafe_get s (!i)) = '+') then (sign := (string_unsafe_get s (!i)) = '-'; incr i);
  (* inf, infinity, nan and the hex prefix, matched in place and
     case-insensitively, the way the lowercased copy matched them. *)
  let lower c = if c >= 'A' && c <= 'Z' then chr (code c + 32) else c in
  let at j = lower (string_unsafe_get s (!i + j)) in
  let rest_is w =
    let n = string_length w in
    len - !i = n
    && (let rec go j = j >= n || (at j = string_unsafe_get w j && go (j + 1)) in
        go 0)
  in
  if rest_is "inf" || rest_is "infinity" then
    if !sign then neg_infinity else infinity
  else if rest_is "nan" || (len - !i > 5 && ((at (0)) = 'n' && (at (1)) = 'a' && (at (2)) = 'n' && (at (3)) = '(')
                           && (string_unsafe_get s (len - 1)) = ')') then
    Int64.float_of_bits
      (Int64.logor (if !sign then Int64.min_int else 0L) 0x7ff8000000000000L)
  else if len - !i >= 2 && ((string_unsafe_get s (!i)) = '0' && (at (1)) = 'x') then begin
    (* Hexadecimal: digits are exact bits, p gives the power of two. *)
    i := !i + 2;
    let digits = bi_make () and ndig = ref 0 and frac = ref 0 in
    let seen_dot = ref false in
    let hexval c =
      if c >= '0' && c <= '9' then code c - 48
      else if c >= 'a' && c <= 'f' then code c - 87
      else if c >= 'A' && c <= 'F' then code c - 55
      else -1
    in
    while !i < len && (hexval (string_unsafe_get s (!i)) >= 0 || ((string_unsafe_get s (!i)) = '.' && not !seen_dot)) do
      if (string_unsafe_get s (!i)) = '.' then seen_dot := true
      else begin
        bi_mul_small digits 16; bi_add_small digits (hexval (string_unsafe_get s (!i)));
        incr ndig; if !seen_dot then incr frac
      end;
      incr i
    done;
    if !ndig = 0 then fail ();
    let p = ref 0 in
    if !i < len && ((string_unsafe_get s (!i)) = 'p' || (string_unsafe_get s (!i)) = 'P') then begin
      incr i;
      let ps = ref 1 in
      if !i < len && ((string_unsafe_get s (!i)) = '-' || (string_unsafe_get s (!i)) = '+') then
        (if (string_unsafe_get s (!i)) = '-' then ps := -1; incr i);
      let start = !i in
      while !i < len && (string_unsafe_get s (!i)) >= '0' && (string_unsafe_get s (!i)) <= '9' do
        if !p < 100000 then p := !p * 10 + (code (string_unsafe_get s (!i)) - 48);
        incr i
      done;
      if !i = start then fail ();
      p := !ps * !p
    end;
    if !i <> len then fail ();
    float_of_bits_scaled !sign digits (!p - 4 * !frac) 0
  end else begin
    (* The decimal fast path, Clinger's: when the mantissa fits a
       double exactly and the decimal exponent sits in [-22, 22],
       the power of ten is exact too, so one IEEE multiply or
       divide is already the correctly rounded answer and no big
       integer ever exists. The backend lowers fmul and fdiv to
       mulsd and divsd, which is what makes that sentence true
       here rather than hopeful. This was half the catalog decode
       in the TUI profile -- "0.05" used to shift 5 left 84 bits
       and divide by 100 a bit at a time, allocating a bigint a
       round -- and prices, rates and timestamps all land on the
       fast side. Trailing zeros ride in a counter instead of the
       mantissa, so 128000 and 1.2500000000000000000 stay fast,
       and the bound is 2^53 inclusive because 2^53 itself is
       exact. Anything wider falls through to the exact big
       integer below, which rescans the digit span rather than
       making the common case build a bigint it will throw away. *)
    let dig_start = !i in
    let ndig = ref 0 and frac = ref 0 in
    let seen_dot = ref false in
    let fm = ref 0 and fz = ref 0 and fover = ref false in
    while !i < len && (((string_unsafe_get s (!i)) >= '0' && (string_unsafe_get s (!i)) <= '9')
                       || ((string_unsafe_get s (!i)) = '.' && not !seen_dot)) do
      if (string_unsafe_get s (!i)) = '.' then seen_dot := true
      else begin
        let d = code (string_unsafe_get s (!i)) - 48 in
        incr ndig;
        if !seen_dot then incr frac;
        if d = 0 then (if !fm <> 0 then incr fz)
        else begin
          if not !fover then begin
            let z = ref !fz in
            while !z > 0 && not !fover do
              fm := !fm * 10;
              if !fm > 9007199254740992 then fover := true;
              decr z
            done;
            if not !fover then begin
              fm := !fm * 10 + d;
              if !fm > 9007199254740992 then fover := true
            end
          end;
          fz := 0
        end
      end;
      incr i
    done;
    if !ndig = 0 then fail ();
    let dig_end = !i in
    let e10 = ref 0 in
    if !i < len && ((string_unsafe_get s (!i)) = 'e' || (string_unsafe_get s (!i)) = 'E') then begin
      incr i;
      let es = ref 1 in
      if !i < len && ((string_unsafe_get s (!i)) = '-' || (string_unsafe_get s (!i)) = '+') then
        (if (string_unsafe_get s (!i)) = '-' then es := -1; incr i);
      let start = !i in
      while !i < len && (string_unsafe_get s (!i)) >= '0' && (string_unsafe_get s (!i)) <= '9' do
        if !e10 < 100000 then e10 := !e10 * 10 + (code (string_unsafe_get s (!i)) - 48);
        incr i
      done;
      if !i = start then fail ();
      e10 := !es * !e10
    end;
    if !i <> len then fail ();
    if !fm = 0 then (if !sign then -0. else 0.)
    else
      let k = !e10 - !frac + !fz in
      if not !fover && k >= -22 && k <= 22 then
        let v = float_of_int !fm in
        let v =
          if k >= 0 then v *. fp_get fp_pow10 k
          else v /. fp_get fp_pow10 (-k)
        in
        if !sign then -. v else v
      else begin
        (* The exact path, unchanged: the digits become a big
           integer, the power of ten another, and one exact
           division says whether the tail is zero, a tie, or past
           it. Two thousand significant digits decide every
           double; past that only whether the tail is nonzero
           matters. *)
        let digits = bi_make () and nsig = ref 0 and sticky = ref 0 in
        let dropped = ref 0 in
        for j = dig_start to dig_end - 1 do
          let c = string_unsafe_get s j in
          if c <> '.' then begin
            let d = code c - 48 in
            if digits.bn = 0 && d = 0 then ()
            else if !nsig < 2000 then (bi_mul_small digits 10; bi_add_small digits d; incr nsig)
            else (incr dropped; if d <> 0 then sticky := 1)
          end
        done;
        let k = !e10 - !frac + !dropped in
        let approx = !nsig + k in
        if approx > 400 then (if !sign then neg_infinity else infinity)
        else if approx < -400 then (if !sign then -0. else 0.)
        else if k >= 0 then begin
          let n = bi_copy digits in
          let p = bi_pow10 k in
          (* n * p by schoolbook, base 2^30 keeps products in int *)
          let r = bi_make () in
          for a = 0 to n.bn + p.bn do bi_push r 0 done;
          for a = 0 to n.bn - 1 do
            let carry = ref 0 in
            for b = 0 to p.bn - 1 do
              let v = (ag r.bl (a + b)) + (ag n.bl (a)) * (ag p.bl (b)) + !carry in
              aset r.bl (a + b) (v land 0x3fffffff); carry := v lsr 30
            done;
            let j = ref (a + p.bn) in
            while !carry > 0 do
              let v = (ag r.bl (!j)) + !carry in
              aset r.bl (!j) (v land 0x3fffffff); carry := v lsr 30; incr j
            done
          done;
          bi_norm r;
          float_of_bits_scaled !sign r 0 !sticky
        end else begin
          let den = bi_pow10 (-k) in
          (* Scale so the quotient carries well past 55 bits. *)
          let t = bi_bitlen den - bi_bitlen digits + 80 in
          let num, e = if t >= 0 then (bi_shl digits t, -t) else (digits, 0) in
          let den = if t >= 0 then den else bi_shl den (-t) in
          let e = if t >= 0 then e else -t in
          let q, r = bi_divmod num den in
          float_of_bits_scaled !sign q e (if r.bn > 0 || !sticky = 1 then 1 else 0)
        end
      end
  end

let float_of_string_opt s =
  try Some (float_of_string_rt s) with Failure _ -> None
let read_float () = float_of_string_rt (read_line ())
let read_float_opt () = float_of_string_opt (read_line ())

(* ---------- Marshal: the stock 4.14.1 wire format ----------

   The format is the one in caml/intext.h (small model: a 20-byte
   header, then compact codes), and every boundary below was probed
   against the installed 4.14.1 before it was written down here:
   small ints stop at 63, INT32 covers exactly the 31-bit range,
   small blocks need size < 8 and tag < 16, atoms are not counted
   as objects, strings switch shape at 32 and 256, double arrays at
   256, shared offsets are obj_counter - position in one, two or
   four bytes, and a block header past 32 bits goes out as BLOCK64.
   That is what makes the bytes interchangeable with stock in both
   directions for ordinary data, which the interop harness checks
   by having each side read what the other wrote, not just by
   round-tripping our own output.

   The traversal is an explicit stack on both sides, because a deep
   list is ordinary data and recursion over it would eat the machine
   stack. Sharing uses a hash table keyed by address (the collector
   does not move anything, so an address is an identity for the
   whole walk, allocations for the output buffer included). A
   forward block is shortcut to its value, exactly as stock does, so
   a forced lazy marshals as what it forced to; an unforced one
   still holds a closure and fails as a functional value.

   Closures are the one place the bytes cannot cross. With the
   Closures flag we write a code pointer in stock's shape (code
   0x10, a four-byte offset, a sixteen-byte digest), but the digest
   carries our own code address, so the same program can read its
   closure back while stock refuses it by name as an unknown code
   module -- which is also what stock does with a closure from a
   different program. Without the flag a closure raises the stock
   Invalid_argument. Abstract blocks (weak arrays included) raise
   the stock message too, and custom blocks are the three sized
   ints, byte for byte; an unknown custom identifier on the way in
   is the stock Failure. *)

type rawv
external raw_of : 'a -> rawv = "%identity"
external raw_to : rawv -> 'a = "%identity"
external val_is_block : rawv -> bool = "ocaml_sa_val_is_block"
external val_tag : rawv -> int = "ocaml_sa_val_tag"
external val_size : rawv -> int = "ocaml_sa_val_size"
external val_field : rawv -> int -> rawv = "ocaml_sa_val_field"
external val_set_field : rawv -> int -> rawv -> unit = "ocaml_sa_val_set_field"
external val_raw_word : rawv -> int -> int64 = "ocaml_sa_val_raw_word"
external val_set_raw_word : rawv -> int -> int64 -> unit
  = "ocaml_sa_val_set_raw_word"
external val_new_block : int -> int -> rawv = "ocaml_sa_val_new_block"
external val_addr : rawv -> int = "ocaml_sa_val_addr"
external val_int : rawv -> int = "%identity"
external val_of_int : int -> rawv = "%identity"
external arr_length : 'a array -> int = "%array_length"
external arr_make : int -> 'a -> 'a array = "caml_make_vect"
(* Array indexing as externals, not syntax: this unit is built
   first, before any vendored unit exists to resolve Array.get in,
   and a program that only prints a line should not vendor Array
   for the marshal tables. *)
external aget : 'a array -> int -> 'a = "%array_unsafe_get"
external aset : 'a array -> int -> 'a -> unit = "%array_unsafe_set"

(* Atoms are singletons in stock, and unmarshalling has to hand back
   the same physical block every time or [a == [||]] stops being
   true. Tag 0 is the compiler's shared empty array itself. *)
let m_atoms : rawv array = arr_make 256 (val_of_int 0)
let () = aset m_atoms 0 (raw_of [||])
let m_atom tag =
  let a = aget m_atoms tag in
  if val_is_block a then a
  else begin
    let a = val_new_block tag 0 in
    aset m_atoms tag a;
    a
  end

type mout = {
  mutable mo_buf : bytes;
  mutable mo_len : int;
  mo_sharing : bool;
  mo_closures : bool;
  mo_compat32 : bool;
  mutable mo_objs : int;
  mutable mo_size32 : int;
  mutable mo_size64 : int;
  mutable mo_table : (int * int) list array;
  mutable mo_entries : int;
}

let mo_byte o n =
  if o.mo_len >= bytes_length o.mo_buf then begin
    let bigger = bytes_create (2 * bytes_length o.mo_buf) in
    bytes_blit o.mo_buf 0 bigger 0 o.mo_len;
    o.mo_buf <- bigger
  end;
  bytes_unsafe_set o.mo_buf o.mo_len (chr (n land 255));
  o.mo_len <- o.mo_len + 1

let mo_bytes o b ofs len =
  for i = 0 to len - 1 do
    mo_byte o (code (bytes_unsafe_get b (ofs + i)))
  done

(* Big-endian, the way every multi-byte number in the format goes
   out except the doubles themselves. *)
let mo_be o nbytes (n : int64) =
  for i = nbytes - 1 downto 0 do
    mo_byte o
      (Int64.to_int
         (Int64.logand (Int64.shift_right_logical n (8 * i)) 255L))
  done

let mo_int o n =
  if o.mo_compat32 && (n < -1073741824 || n > 1073741823) then
    failwith "output_value: integer cannot be read back on 32-bit platform";
  if 0 <= n && n < 64 then mo_byte o (0x40 lor n)
  else if -128 <= n && n < 128 then begin
    mo_byte o 0x00; mo_byte o n
  end else if -32768 <= n && n < 32768 then begin
    mo_byte o 0x01; mo_be o 2 (Int64.of_int n)
  end else if -1073741824 <= n && n < 1073741824 then begin
    mo_byte o 0x02; mo_be o 4 (Int64.of_int n)
  end else begin
    mo_byte o 0x03; mo_be o 8 (Int64.of_int n)
  end

let mo_lookup o addr =
  let t = o.mo_table in
  let i = (addr lsr 4) land (arr_length t - 1) in
  let rec go = function
    | [] -> -1
    | (a, pos) :: _ when a = addr -> pos
    | _ :: r -> go r
  in
  go (aget t i)

let mo_remember o addr pos =
  o.mo_entries <- o.mo_entries + 1;
  if o.mo_entries > 2 * arr_length o.mo_table then begin
    let old = o.mo_table in
    let t = arr_make (2 * arr_length old) [] in
    for i = 0 to arr_length old - 1 do
      let rec put = function
        | [] -> ()
        | (a, p) :: r ->
            let j = (a lsr 4) land (arr_length t - 1) in
            aset t j ((a, p) :: aget t j);
            put r
      in
      put (aget old i)
    done;
    o.mo_table <- t
  end;
  let t = o.mo_table in
  let i = (addr lsr 4) land (arr_length t - 1) in
  aset t i ((addr, pos) :: aget t i)

let mo_shared o pos =
  let d = o.mo_objs - pos in
  if d < 256 then begin mo_byte o 0x04; mo_byte o d end
  else if d < 65536 then begin mo_byte o 0x05; mo_be o 2 (Int64.of_int d) end
  else if d <= 0xffffffff then begin
    mo_byte o 0x06; mo_be o 4 (Int64.of_int d)
  end else begin mo_byte o 0x14; mo_be o 8 (Int64.of_int d) end

let mo_count o s32 s64 =
  o.mo_objs <- o.mo_objs + 1;
  o.mo_size32 <- o.mo_size32 + s32;
  o.mo_size64 <- o.mo_size64 + s64

let mo_double o (bits : int64) =
  (* Little-endian, CODE_DOUBLE_LITTLE's payload, which is what
     stock on x86-64 writes. *)
  for i = 0 to 7 do
    mo_byte o
      (Int64.to_int
         (Int64.logand (Int64.shift_right_logical bits (8 * i)) 255L))
  done

let mo_block_header o tag size =
  if size < 8 && tag < 16 then mo_byte o (0x80 lor (size lsl 4) lor tag)
  else if size < 4194304 then begin
    mo_byte o 0x08;
    mo_be o 4 (Int64.of_int ((size lsl 10) lor tag))
  end else begin
    mo_byte o 0x13;
    mo_be o 8
      (Int64.logor (Int64.shift_left (Int64.of_int size) 10)
         (Int64.of_int tag))
  end

type mwork = MW_val of rawv | MW_code of int64

let marshal_to_bytes v flags =
  let has n =
    let rec go = function [] -> false | x :: r -> x = n || go r in
    go flags
  in
  let o =
    { mo_buf = bytes_create 256; mo_len = 20;
      mo_sharing = not (has 0); mo_closures = has 1;
      mo_compat32 = has 2; mo_objs = 0; mo_size32 = 0; mo_size64 = 0;
      mo_table = arr_make 64 []; mo_entries = 0 }
  in
  let stack = ref [ MW_val (raw_of v) ] in
  let push_fields b size =
    for i = size - 1 downto 0 do
      stack := MW_val (val_field b i) :: !stack
    done
  in
  while (match !stack with [] -> false | _ -> true) do
    let item = match !stack with x :: r -> stack := r; x | [] -> assert false in
    match item with
    | MW_code addr ->
        (* Stock's code-pointer shape with our own digest: the code
           address in the first eight bytes, a marker after it. *)
        mo_byte o 0x10;
        mo_be o 4 0L;
        mo_be o 8 addr;
        mo_be o 8 0x6f63616d6c2d7361L (* "ocaml-sa" *)
    | MW_val v0 ->
        (* Shortcut forwards before anything else, sharing included:
           the lazy block itself never goes out. *)
        let v = ref v0 in
        while val_is_block !v && val_tag !v = 250 && val_size !v >= 1 do
          v := val_field !v 0
        done;
        let v = !v in
        if not (val_is_block v) then mo_int o (val_int v)
        else begin
          let tag = val_tag v in
          let size = val_size v in
          if size = 0 then
            (* Atoms are not objects and carry no size, whatever
               their tag. *)
            mo_block_header o tag 0
          else begin
            let addr = val_addr v in
            let seen = if o.mo_sharing then mo_lookup o addr else -1 in
            if seen >= 0 then mo_shared o seen
            else begin
              if o.mo_sharing then mo_remember o addr o.mo_objs;
              if tag = 252 then begin
                let b : bytes = raw_to v in
                let len = bytes_length b in
                mo_count o (1 + ((len + 4) / 4)) (1 + ((len + 8) / 8));
                if len < 32 then mo_byte o (0x20 lor len)
                else if len < 256 then begin mo_byte o 0x09; mo_byte o len end
                else begin mo_byte o 0x0a; mo_be o 4 (Int64.of_int len) end;
                mo_bytes o b 0 len
              end else if tag = 253 then begin
                mo_count o 3 2;
                mo_byte o 0x0c;
                mo_double o (val_raw_word v 0)
              end else if tag = 254 then begin
                mo_count o (1 + (2 * size)) (1 + size);
                if size < 256 then begin mo_byte o 0x0e; mo_byte o size end
                else begin mo_byte o 0x07; mo_be o 4 (Int64.of_int size) end;
                for i = 0 to size - 1 do mo_double o (val_raw_word v i) done
              end else if tag = 255 then begin
                (* The sized ints, in stock's custom-fixed shape.
                   Our kind word (32, 64, 65) is where stock keeps
                   its operations pointer. *)
                let kind = Int64.to_int (val_raw_word v 0) in
                let n = val_raw_word v 1 in
                mo_byte o 0x19;
                if kind = 32 then begin
                  mo_count o 3 3;
                  mo_byte o (code '_'); mo_byte o (code 'i'); mo_byte o 0;
                  mo_be o 4 n
                end else if kind = 64 then begin
                  mo_count o 4 3;
                  mo_byte o (code '_'); mo_byte o (code 'j'); mo_byte o 0;
                  mo_be o 8 n
                end else if kind = 65 then begin
                  mo_count o 3 3;
                  mo_byte o (code '_'); mo_byte o (code 'n'); mo_byte o 0;
                  if -2147483648L <= n && n <= 2147483647L then begin
                    mo_byte o 1; mo_be o 4 n
                  end else begin
                    mo_byte o 2; mo_be o 8 n
                  end
                end else
                  invalid_arg "output_value: abstract value (Custom)"
              end else if tag = 251 then
                invalid_arg "output_value: abstract value (Abstract)"
              else if tag = 247 || tag = 249 then begin
                if not o.mo_closures then
                  invalid_arg "output_value: functional value";
                mo_count o (1 + size) (1 + size);
                mo_block_header o tag size;
                (* Field 0 is a code address, not a value; the rest
                   (closinfo looks like an immediate, then supplied
                   arguments and captures) walks normally. *)
                for i = size - 1 downto 1 do
                  stack := MW_val (val_field v i) :: !stack
                done;
                stack := MW_code (val_raw_word v 0) :: !stack
              end else begin
                mo_count o (1 + size) (1 + size);
                mo_block_header o tag size;
                push_fields v size
              end
            end
          end
        end
  done;
  (* The small-model header. A value whose data or counts pass 32
     bits wants the big model; that is past anything this heap can
     hold today, so it refuses by name instead of truncating. *)
  let data_len = o.mo_len - 20 in
  if data_len > 0xffffffff || o.mo_objs > 0xffffffff
     || o.mo_size32 > 0xffffffff || o.mo_size64 > 0xffffffff
  then
    failwith
      "output_value: value too large for the small marshal model \
       (ocaml-sa does not write the big model yet)";
  let put32 ofs n =
    for i = 0 to 3 do
      bytes_unsafe_set o.mo_buf (ofs + i)
        (chr ((n lsr (8 * (3 - i))) land 255))
    done
  in
  put32 0 0x8495a6be;
  put32 4 data_len;
  put32 8 (if o.mo_sharing then o.mo_objs else 0);
  put32 12 o.mo_size32;
  put32 16 o.mo_size64;
  let out = bytes_create o.mo_len in
  bytes_blit o.mo_buf 0 out 0 o.mo_len;
  out

let marshal_to_string v flags = bytes_to_string (marshal_to_bytes v flags)

let marshal_to_buffer buff ofs len v flags =
  let b = marshal_to_bytes v flags in
  let n = bytes_length b in
  if n > len then failwith "Marshal.to_buffer: buffer overflow";
  bytes_blit b 0 buff ofs n;
  n

let marshal_to_channel oc v flags = output_bytes oc (marshal_to_bytes v flags)

(* ---------- reading ---------- *)

let mi_bad () = failwith "input_value: ill-formed message"

type min_ = {
  mi_buf : bytes;
  mutable mi_pos : int;
  mi_end : int;
  mi_objs : rawv array;
  mutable mi_nobjs : int;
}

let mi_byte i =
  if i.mi_pos >= i.mi_end then mi_bad ();
  let c = code (bytes_unsafe_get i.mi_buf i.mi_pos) in
  i.mi_pos <- i.mi_pos + 1;
  c

let mi_be i nbytes =
  let n = ref 0L in
  for _ = 1 to nbytes do
    n := Int64.logor (Int64.shift_left !n 8) (Int64.of_int (mi_byte i))
  done;
  !n

let mi_be_signed i nbytes =
  let n = mi_be i nbytes in
  let sh = 64 - (8 * nbytes) in
  Int64.shift_right (Int64.shift_left n sh) sh

let mi_double i little =
  let n = ref 0L in
  if little then
    for k = 0 to 7 do
      n := Int64.logor !n
             (Int64.shift_left (Int64.of_int (mi_byte i)) (8 * k))
    done
  else n := mi_be i 8;
  !n

let mi_register i v =
  if i.mi_nobjs < arr_length i.mi_objs then begin
    aset i.mi_objs i.mi_nobjs v;
    i.mi_nobjs <- i.mi_nobjs + 1
  end

let mi_shared i d =
  let pos = i.mi_nobjs - d in
  if d <= 0 || pos < 0 || pos >= i.mi_nobjs then mi_bad ();
  aget i.mi_objs pos

let mi_string i len =
  if len < 0 || len > i.mi_end - i.mi_pos then mi_bad ();
  let b = bytes_create len in
  bytes_blit i.mi_buf i.mi_pos b 0 len;
  i.mi_pos <- i.mi_pos + len;
  let v = raw_of b in
  mi_register i v;
  v

let mi_custom i fixed =
  (* The identifier, NUL-terminated. *)
  let id = ref "" in
  let c = ref (mi_byte i) in
  while !c <> 0 do
    id := !id ^ bytes_to_string (let b = bytes_create 1 in
                                 bytes_unsafe_set b 0 (chr !c); b);
    if string_length !id > 64 then mi_bad ();
    c := mi_byte i
  done;
  if not fixed then ignore (mi_be i 4);
  let make kind n =
    let v = val_new_block 255 2 in
    val_set_raw_word v 0 (Int64.of_int kind);
    val_set_raw_word v 1 n;
    mi_register i v;
    v
  in
  if !id = "_i" then make 32 (mi_be_signed i 4)
  else if !id = "_j" then make 64 (mi_be i 8)
  else if !id = "_n" then begin
    let k = mi_byte i in
    if k = 1 then make 65 (mi_be_signed i 4)
    else if k = 2 then make 65 (mi_be i 8)
    else mi_bad ()
  end else
    failwith "input_value: unknown custom block identifier"

(* One value's head: either a finished value (or a raw code word),
   or a fresh block whose fields still have to arrive. The block is
   registered and delivered to its parent before its fields are
   read, which is the whole reason cycles work. *)
type mhead = MH_val of rawv | MH_raw of int64 | MH_block of rawv * int

let mi_head i =
  let c = mi_byte i in
  if c >= 0x80 then begin
    let tag = c land 15 in
    let size = (c lsr 4) land 7 in
    if size = 0 then MH_val (m_atom tag)
    else begin
      let v = val_new_block tag size in
      mi_register i v;
      MH_block (v, size)
    end
  end else if c >= 0x40 then MH_val (val_of_int (c land 63))
  else if c >= 0x20 then MH_val (mi_string i (c land 31))
  else if c = 0x00 then
    MH_val (val_of_int (Int64.to_int (mi_be_signed i 1)))
  else if c = 0x01 then
    MH_val (val_of_int (Int64.to_int (mi_be_signed i 2)))
  else if c = 0x02 then
    MH_val (val_of_int (Int64.to_int (mi_be_signed i 4)))
  else if c = 0x03 then begin
    (* Stock truncates an out-of-range 64-bit integer to the int it
       can hold, probed: 2^62 and friends come back wrapped, not
       refused. The shift pair does the same 63-bit truncation. *)
    let n = mi_be i 8 in
    MH_val (val_of_int (Int64.to_int (Int64.shift_right (Int64.shift_left n 1) 1)))
  end
  else if c = 0x04 then MH_val (mi_shared i (mi_byte i))
  else if c = 0x05 then MH_val (mi_shared i (Int64.to_int (mi_be i 2)))
  else if c = 0x06 then MH_val (mi_shared i (Int64.to_int (mi_be i 4)))
  else if c = 0x14 then MH_val (mi_shared i (Int64.to_int (mi_be i 8)))
  else if c = 0x08 || c = 0x13 then begin
    let h = if c = 0x08 then mi_be i 4 else mi_be i 8 in
    let tag = Int64.to_int (Int64.logand h 255L) in
    let size = Int64.to_int (Int64.shift_right_logical h 10) in
    if size < 0 || size > i.mi_end - i.mi_pos then mi_bad ();
    if size = 0 then MH_val (m_atom tag)
    else if tag >= 251 then mi_bad ()
    else begin
      let v = val_new_block tag size in
      mi_register i v;
      MH_block (v, size)
    end
  end else if c = 0x09 then MH_val (mi_string i (mi_byte i))
  else if c = 0x0a then MH_val (mi_string i (Int64.to_int (mi_be i 4)))
  else if c = 0x15 then MH_val (mi_string i (Int64.to_int (mi_be i 8)))
  else if c = 0x0b || c = 0x0c then begin
    let bits = mi_double i (c = 0x0c) in
    let v = val_new_block 253 1 in
    val_set_raw_word v 0 bits;
    mi_register i v;
    MH_val v
  end else if c = 0x0d || c = 0x0e || c = 0x0f || c = 0x07
              || c = 0x16 || c = 0x17 then begin
    let little = c = 0x0e || c = 0x07 || c = 0x17 in
    let n =
      if c = 0x0d || c = 0x0e then mi_byte i
      else if c = 0x16 || c = 0x17 then Int64.to_int (mi_be i 8)
      else Int64.to_int (mi_be i 4)
    in
    if n < 0 || n > (i.mi_end - i.mi_pos) / 8 then mi_bad ();
    if n = 0 then MH_val (m_atom 0)
    else begin
      let v = val_new_block 254 n in
      mi_register i v;
      for k = 0 to n - 1 do val_set_raw_word v k (mi_double i little) done;
      MH_val v
    end
  end else if c = 0x10 then begin
    ignore (mi_be i 4);
    let addr = mi_be i 8 in
    let marker = mi_be i 8 in
    if marker <> 0x6f63616d6c2d7361L then
      failwith
        "input_value: unknown code module (a closure marshalled by \
         another program, or by stock OCaml, cannot run here)";
    MH_raw addr
  end else if c = 0x11 then begin
    (* An infix pointer points inside a closure we already read.
       Stock programs produce these for mutual recursion; ours never
       does, and the closure under it would have been refused above,
       so this is ill-formed here rather than something to guess. *)
    mi_bad ()
  end else if c = 0x19 then MH_val (mi_custom i true)
  else if c = 0x18 || c = 0x12 then MH_val (mi_custom i false)
  else mi_bad ()

let mi_parse buf start data_len nobjs =
  let i =
    { mi_buf = buf; mi_pos = start; mi_end = start + data_len;
      mi_objs = arr_make nobjs (val_of_int 0); mi_nobjs = 0 }
  in
  let root = ref (val_of_int 0) in
  let have_root = ref false in
  (* Frames awaiting fields: block, next index, size. *)
  let stack : (rawv * int * int) list ref = ref [] in
  let deliver_val v =
    match !stack with
    | [] -> root := v; have_root := true
    | (b, k, size) :: r ->
        val_set_field b k v;
        stack := if k + 1 >= size then r else (b, k + 1, size) :: r
  in
  let deliver_raw n =
    match !stack with
    | [] -> mi_bad ()
    | (b, k, size) :: r ->
        val_set_raw_word b k n;
        stack := if k + 1 >= size then r else (b, k + 1, size) :: r
  in
  while not !have_root || (match !stack with [] -> false | _ -> true) do
    match mi_head i with
    | MH_val v -> deliver_val v
    | MH_raw n -> deliver_raw n
    | MH_block (v, size) ->
        deliver_val v;
        stack := (v, 0, size) :: !stack
  done;
  !root

let mi_u32 buf ofs =
  let n = ref 0 in
  for k = 0 to 3 do
    n := (!n lsl 8) lor code (bytes_unsafe_get buf (ofs + k))
  done;
  !n

let mi_u64 buf ofs =
  let n = ref 0L in
  for k = 0 to 7 do
    n := Int64.logor (Int64.shift_left !n 8)
           (Int64.of_int (code (bytes_unsafe_get buf (ofs + k))))
  done;
  !n

(* (header bytes, data length, object count), or None for a magic
   that is not marshal at all. Both models read; we only write the
   small one. *)
let mi_header buf ofs =
  let magic = mi_u32 buf ofs in
  if magic = 0x8495a6be then
    Some (20, mi_u32 buf (ofs + 4), mi_u32 buf (ofs + 8))
  else if magic = 0x8495a6bf then
    Some (32, Int64.to_int (mi_u64 buf (ofs + 8)),
          Int64.to_int (mi_u64 buf (ofs + 16)))
  else None

let marshal_data_size buf ofs =
  match mi_header buf ofs with
  | Some (_, len, _) -> len
  | None -> failwith "Marshal.data_size: bad object"

let marshal_from_bytes buf ofs =
  match mi_header buf ofs with
  | None -> failwith "input_value: bad object"
  | Some (hlen, len, nobjs) ->
      if len < 0 || nobjs < 0 || nobjs > len + 1
         || ofs + hlen + len > bytes_length buf
      then mi_bad ();
      raw_to (mi_parse buf (ofs + hlen) len nobjs)

let marshal_from_channel ic =
  (* Stock's three failures, kept apart: nothing at all is
     End_of_file, a partial header or partial data is a truncated
     object, and a wrong magic is a bad object. *)
  let read_exact buf ofs len =
    let got = ref 0 in
    let stop = ref false in
    while !got < len && not !stop do
      let n = input ic buf (ofs + !got) (len - !got) in
      if n = 0 then stop := true else got := !got + n
    done;
    !got
  in
  let head = bytes_create 32 in
  let n = read_exact head 0 20 in
  if n = 0 then raise End_of_file;
  if n < 20 then failwith "input_value: truncated object";
  let magic = mi_u32 head 0 in
  let hlen =
    if magic = 0x8495a6be then 20
    else if magic = 0x8495a6bf then 32
    else failwith "input_value: bad object"
  in
  if hlen = 32 && read_exact head 20 12 < 12 then
    failwith "input_value: truncated object";
  match mi_header head 0 with
  | None -> failwith "input_value: bad object"
  | Some (_, len, nobjs) ->
      if len < 0 || nobjs < 0 || nobjs > len + 1 then mi_bad ();
      let buf = bytes_create len in
      if read_exact buf 0 len < len then
        failwith "input_value: truncated object";
      raw_to (mi_parse buf 0 len nobjs)

let output_value oc v = marshal_to_channel oc v []
let input_value ic = marshal_from_channel ic

(* ---------- Obj shapes and Gc.print_stat ---------- *)

let obj_block_rt tag size =
  if size < 0 then raise Out_of_memory;
  let v = val_new_block (tag land 255) size in
  for i = 0 to size - 1 do val_set_field v i (val_of_int 0) done;
  v

let obj_dup_rt v =
  if not (val_is_block v) || val_size v = 0 then v
  else begin
    let b = val_new_block (val_tag v) (val_size v) in
    for i = 0 to val_size v - 1 do
      val_set_raw_word b i (val_raw_word v i)
    done;
    b
  end

let obj_with_tag_rt tag v =
  if not (val_is_block v) then v
  else if val_size v = 0 then m_atom (tag land 255)
  else begin
    let b = val_new_block (tag land 255) (val_size v) in
    for i = 0 to val_size v - 1 do
      val_set_raw_word b i (val_raw_word v i)
    done;
    b
  end

(* Words reachable from a value, headers included, shared blocks
   counted once. The walk follows the marker's own rules: a
   closure's code word is not a value, strings and doubles are
   leaves, and an ephemeron's keys and data are not followed,
   because they are not kept alive by it either. *)
let obj_reachable_rt root =
  let seen : int list array = arr_make 64 [] in
  let seen_ref = ref seen in
  let entries = ref 0 in
  let fresh addr =
    entries := !entries + 1;
    if !entries > 2 * arr_length !seen_ref then begin
      let old = !seen_ref in
      let t = arr_make (2 * arr_length old) [] in
      for i = 0 to arr_length old - 1 do
        let rec put = function
          | [] -> ()
          | a :: r ->
              let j = (a lsr 4) land (arr_length t - 1) in
              aset t j (a :: aget t j);
              put r
        in
        put (aget old i)
      done;
      seen_ref := t
    end;
    let t = !seen_ref in
    let i = (addr lsr 4) land (arr_length t - 1) in
    let rec go = function [] -> false | a :: r -> a = addr || go r in
    if go (aget t i) then false
    else begin aset t i (addr :: aget t i); true end
  in
  let total = ref 0 in
  let stack = ref [ root ] in
  while (match !stack with [] -> false | _ -> true) do
    let v = match !stack with x :: r -> stack := r; x | [] -> assert false in
    if val_is_block v && fresh (val_addr v) then begin
      let tag = val_tag v in
      let size = val_size v in
      total := !total + 1 + size;
      if tag < 251 then begin
        let first = if tag = 247 then 2 else 0 in
        let last = if tag = 246 || tag = 248 || tag = 250 then 0 else size - 1 in
        for i = first to last do
          if i < size then stack := val_field v i :: !stack
        done
      end
    end
  done;
  !total

external gc_stat_word : int -> int = "ocaml_sa_gc_stat_word"

let gc_print_stat oc =
  (* Stock's layout, our readings. One heap means the minor and
     promoted lines are zero and there is one chunk; the numbers
     that exist come from the last sweep, as Gc.quick_stat's do. *)
  let line name n =
    output_string oc name;
    let pad = 24 - string_length name in
    for _ = 1 to (if pad < 1 then 1 else pad) do output_char oc ' ' done;
    output_string oc (string_of_int n);
    output_char oc '\n'
  in
  line "minor_collections:" 0;
  line "major_collections:" (gc_stat_word 0);
  line "compactions:" 0;
  line "forced_major_collections:" 0;
  output_char oc '\n';
  line "minor_words:" 0;
  line "promoted_words:" 0;
  line "major_words:" (gc_stat_word 1);
  output_char oc '\n';
  line "top_heap_words:" (gc_stat_word 2);
  line "heap_words:" (gc_stat_word 2);
  line "live_words:" (gc_stat_word 3);
  line "free_words:" (gc_stat_word 5);
  line "largest_free:" (gc_stat_word 7);
  line "fragments:" 0;
  output_char oc '\n';
  line "live_blocks:" (gc_stat_word 4);
  line "free_blocks:" (gc_stat_word 6);
  line "heap_chunks:" 1;
  flush oc
|runtime}

(* Unix is not a Stdlib unit, and stock keeps its .cmi in a unix
   subdirectory of the standard library that a program reaches with
   -I +unix or through ocamlfind. Our driver has no package flags,
   so it adds the directory itself when it exists, which is what
   makes a bare [open Unix] or [Unix.stat] resolve against the stock
   signature. The deviation is deliberate and one-directional: a
   program stock would reject for a missing -I compiles here, and no
   program that compiles under stock changes meaning, because the
   .cmi found is the same file. Distributions disagree about the
   exact layout, so the candidates are tried in order and only
   existing directories go on the path.

   Our own units type-check without it. stdlib/unix.ml is the unit
   being built, and putting the stock unix.cmi on its load path
   would invite the type checker to check it against a signature it
   deliberately does not fill. *)
let unix_include_dirs () =
  let std = Config.standard_library in
  (* Debian keeps unix.cmi flat in the standard library and the
     threads .cmi files in a subdirectory, probed; other installs
     move both. Every candidate that exists goes on the path. *)
  List.filter Sys.file_exists
    [ Filename.concat std "unix";
      Filename.concat (Filename.dirname std) "unix";
      Filename.concat std "../ocaml/unix";
      Filename.concat std "threads";
      Filename.concat (Filename.dirname std) "threads";
      Filename.concat std "../ocaml/threads" ]

(* Stock interfaces loaded once, in the parent, before any worker
   forks. Every worker used to unmarshal Stdlib.cmi and Unix.cmi
   for itself and redo the component substitution behind them --
   about a twentieth of worker CPU on ococ, for bytes that never
   move during a build. The parent still never type-checks: loading
   a persistent signature mints no local stamps a unit could carry
   differently depending on which worker it drew, because every
   worker inherits the same loaded state, pool or no pool, first
   attempt or widening retry (the load happens once a process).
   Project .cmi files are not preloaded -- most do not exist yet,
   and a unit that shadows a stock name keeps its own, because a
   shadowed name is left out of the list below. Workers re-init the
   load path as before, so directories are rescanned and a .cmi a
   neighbour just wrote is seen; only the Env cache reset goes. *)
let stock_preloaded = ref false
let env_reset_cache () =
  if not !stock_preloaded then Env.reset_cache ()
let preload_stock ~includes ~shadowed =
  if not !stock_preloaded && not (List.mem "Stdlib" shadowed) then begin
    stock_preloaded := true;
    Env.reset_cache ();
    Load_path.init (includes @ unix_include_dirs () @ [ Config.standard_library ]);
    let env =
      Typemod.initial_env ~loc:Location.none ~safe_string:true
        ~initially_opened_module:(Some "Stdlib") ~open_implicit_modules:[]
    in
    List.iter
      (fun m ->
        if not (List.mem m shadowed) then
          try ignore (Env.open_pers_signature m env) with _ -> ())
      [ "Unix"; "UnixLabels"; "Thread"; "Mutex"; "Condition"; "Event";
        "Semaphore"; "CamlinternalFormat"; "CamlinternalFormatBasics";
        "CamlinternalAtomic"; "Notty"; "Notty_unix"; "Uutf" ];
    (* Opening a signature only unmarshals it. The expensive part --
       the component substitution behind Stdlib.List and friends,
       each an alias to its own .cmi -- waits for the first value
       looked up inside the module, and it lands in a global cache
       the workers inherit. One value a module, looked up with
       use:false so no alert or usage warning thinks the program
       wrote these names; a module this install does not have, or a
       value a version renamed, simply is not preloaded. *)
    List.iter
      (fun q ->
        let m = List.hd (String.split_on_char '.' q) in
        if not (List.mem m shadowed) then
          try
            ignore
              (Env.lookup_value ~use:false ~loc:Location.none
                 (Longident.unflatten (String.split_on_char '.' q)
                  |> Option.get)
                 env)
          with _ -> ())
      [ "List.map"; "String.length"; "Hashtbl.create"; "Printf.sprintf";
        "Array.make"; "Buffer.create"; "Format.fprintf"; "Char.code";
        "Bytes.create"; "Filename.concat"; "Random.int"; "Queue.create";
        "Stack.create"; "Scanf.sscanf"; "Marshal.to_string";
        "Printexc.to_string"; "Seq.map"; "Option.map"; "Result.map";
        "Int.max_int"; "Float.pi"; "Sys.argv"; "Gc.minor"; "Obj.magic";
        "Lazy.force"; "Digest.string"; "Arg.parse"; "Weak.create";
        "Atomic.make"; "Fun.id"; "Bool.not"; "Uchar.of_int";
        "In_channel.stdin"; "Out_channel.stdout"; "Complex.zero";
        "Int32.zero"; "Int64.zero"; "Nativeint.zero"; "Lexing.from_string";
        "Callback.register"; "Unix.openfile"; "Thread.create";
        "Mutex.create"; "Condition.create"; "Event.new_channel";
        "Semaphore.Binary.make"; "Notty.I.empty"; "Uutf.decoder" ]
  end

(* Project .cmi files shared through a forkserver, and why the
   bytes do not move when they are.

   Every worker used to load its dependencies' .cmi files for
   itself: on ococ 271 units made about 1,400 project loads of 271
   files, Json alone 160 times, and the loading is not the
   unmarshal -- Cmi_format.read_cmi over all 271 files is 0.05s,
   while Env's refresh of the signature's identifiers and the
   component substitution behind the first lookup inside a module
   are the seconds. A forkserver can hold that work across the
   tasks it serves, but only once reproducibility is settled,
   because the history is in the bytes in three places, all of
   them probed:

   - Loading refreshes a signature's identifiers with fresh local
     stamps, in signature order, so a cached signature carries the
     stamps of whoever loaded it first and a unit that includes it
     writes those stamps into its own .cmi. Aligning the stamp
     counter before a check cannot fix that; the cached signature
     itself is the history.
   - cmi_crcs records every persistent unit loaded in the process
     and the imports those units recorded, so an unrelated unit a
     server happened to serve earlier appears in the .cmi of a
     unit that never mentions it.
   - Declaration uids come from a process counter, and lazy
     component work during a check mints a few of them, so even a
     worker that resets the counter writes different uids
     depending on what its server had already touched. The ococ
     matrix caught exactly four of those in Skill_discovery.

   What does not move is just as important: Subst.for_saving
   already renumbers type_expr ids when a signature is saved (they
   land in the file as small negative numbers, a function of the
   signature alone), levels are generic, and expansion scopes are
   cleared. So the fix is three small pieces rather than a new
   signature format. The worker resets the uid counter and names
   its unit before it checks anything, which is what stock's
   Compile_common does for a fresh process. After the check the
   worker rewrites the .cmi it just wrote, renumbering local and
   scoped identifier stamps by first occurrence in a typed
   traversal of the signature and keeping exactly the imports
   this build guarantees -- the stock universe the parent
   preloaded and the unit's transitive dependencies in the graph,
   all of which the worker loaded before checking, so every kept
   name is present or the rewrite says so loudly. Cmi_format
   recomputes the unit's own CRC over the canonical signature.

   The result is that a .cmi is a function of the unit's source
   and the .cmi files it depends on, and of nothing else: not the
   pairing of tasks to servers, not the job count, not whether the
   cache was cold or hot, and not an unrelated unit's interface
   edit, which a stage-snapshot design would have let invalidate
   every later stage. The cache keys downstream therefore do not
   change at all. test/cmi_repro.py holds the property across job
   counts, pool and cache switches, and cold against hot, with the
   shapes that could tell the difference.

   The traversal below has to see every identifier a saved
   signature can hold, because a missed block would keep its
   historical stamp and could even collide with a canonical one.
   It walks Types.signature by hand for that reason: attributes
   and locations carry no identifiers, and the abstract pieces
   (row descriptions, field kinds, commutable flags) are reached
   through their accessors. Canonical stamps start at 1000, clear
   of the predef range. *)
let canonicalise_cmi ~keep path =
  let open Types in
  let stamps : (int, int) Hashtbl.t = Hashtbl.create 256 in
  let next = ref 1000 in
  let ident id =
    let o = Obj.repr id in
    (* Ident.t in 4.14: tag 0 is a local (name, stamp), tag 1 a
       scoped ident (name, stamp, scope), and the persistent and
       predef tags carry no stamp this process chose. The stamp is
       field 1 in both renumbered shapes, probed against the
       installed compiler-libs; there is no API that mints an
       ident with a chosen stamp, which is why this reaches in. *)
    match Obj.tag o with
    | 0 | 1 ->
        let old : int = Obj.obj (Obj.field o 1) in
        let n =
          match Hashtbl.find_opt stamps old with
          | Some n -> n
          | None ->
              let n = !next in
              incr next;
              Hashtbl.replace stamps old n;
              n
        in
        Obj.set_field o 1 (Obj.repr n)
    | _ -> ()
  in
  (* This unit's own declaration uids, renumbered by first
     occurrence. A dependency's uids keep their values, because
     cross-unit uid identity is the point of them and the
     dependency's own .cmi already canonicalised them; the unit
     name the worker set before checking is what tells the two
     apart. *)
  let uids : (int, int) Hashtbl.t = Hashtbl.create 64 in
  let next_uid = ref 0 in
  let own = ref "" in
  let uid u =
    match u with
    | Shape.Uid.Item r when r.comp_unit = !own ->
        let n =
          match Hashtbl.find_opt uids r.id with
          | Some n -> n
          | None ->
              let n = !next_uid in
              incr next_uid;
              Hashtbl.replace uids r.id n;
              n
        in
        Obj.set_field (Obj.repr u) 1 (Obj.repr n)
    | _ -> ()
  in
  let rec cpath = function
    | Path.Pident id -> ident id
    | Path.Pdot (p, _) -> cpath p
    | Path.Papply (a, b) -> cpath a; cpath b
  in
  (* Type nodes are visited once by their saved id, which is unique
     in the signature and is what keeps a recursive object or row
     type from walking forever. *)
  let seen_ty : (int, unit) Hashtbl.t = Hashtbl.create 1024 in
  let rec ty t =
    let id = get_id t in
    if not (Hashtbl.mem seen_ty id) then begin
      Hashtbl.replace seen_ty id ();
      match get_desc t with
      | Tvar _ | Tnil | Tunivar _ -> ()
      | Tarrow (_, a, b, _) -> ty a; ty b
      | Ttuple l -> List.iter ty l
      | Tconstr (p, l, memo) -> cpath p; List.iter ty l; abbrev !memo
      | Tobject (a, name) ->
          ty a;
          Option.iter (fun (p, l) -> cpath p; List.iter ty l) !name
      | Tfield (_, _, a, b) -> ty a; ty b
      | Tlink a -> ty a
      | Tsubst (a, b) -> ty a; Option.iter ty b
      | Tvariant row ->
          List.iter
            (fun (_, f) ->
              match row_field_repr f with
              | Rpresent a -> Option.iter ty a
              | Reither (_, l, _) -> List.iter ty l
              | Rabsent -> ())
            (row_fields row);
          ty (row_more row);
          Option.iter (fun (p, l) -> cpath p; List.iter ty l) (row_name row);
          (match row_fixed row with
           | Some (Univar a) -> ty a
           | Some (Reified p) -> cpath p
           | _ -> ())
      | Tpoly (a, l) -> ty a; List.iter ty l
      | Tpackage (p, l) -> cpath p; List.iter (fun (_, a) -> ty a) l
    end
  and abbrev = function
    | Mnil -> ()
    | Mcons (_, p, a, b, r) -> cpath p; ty a; ty b; abbrev r
    | Mlink r -> abbrev !r
  in
  let class_sig c =
    ty c.csig_self;
    ty c.csig_self_row;
    Vars.iter (fun _ (_, _, t) -> ty t) c.csig_vars;
    Meths.iter (fun _ (_, _, t) -> ty t) c.csig_meths
  in
  let rec class_type = function
    | Cty_constr (p, l, c) -> cpath p; List.iter ty l; class_type c
    | Cty_signature c -> class_sig c
    | Cty_arrow (_, t, c) -> ty t; class_type c
  in
  let label_decl d = ident d.ld_id; uid d.ld_uid; ty d.ld_type in
  let cstr_args = function
    | Cstr_tuple l -> List.iter ty l
    | Cstr_record l -> List.iter label_decl l
  in
  let rec signature sg = List.iter item sg
  and item = function
    | Sig_value (id, d, _) ->
        ident id;
        uid d.val_uid;
        ty d.val_type;
        (match d.val_kind with
         | Val_reg | Val_prim _ | Val_ivar _ -> ()
         | Val_self (c, meths, vars, _) ->
             class_sig c;
             (match meths with
              | Self_concrete m | Self_virtual { contents = m } ->
                  Meths.iter (fun _ i -> ident i) m);
             Vars.iter (fun _ i -> ident i) vars
         | Val_anc (c, meths, _) ->
             class_sig c;
             Meths.iter (fun _ i -> ident i) meths)
    | Sig_type (id, d, _, _) ->
        ident id;
        uid d.type_uid;
        List.iter ty d.type_params;
        (match d.type_kind with
         | Type_abstract | Type_open -> ()
         | Type_record (l, r) ->
             List.iter label_decl l;
             (match r with Record_extension p -> cpath p | _ -> ())
         | Type_variant (l, _) ->
             List.iter
               (fun c ->
                 ident c.cd_id;
                 uid c.cd_uid;
                 cstr_args c.cd_args;
                 Option.iter ty c.cd_res)
               l);
        Option.iter ty d.type_manifest
    | Sig_typext (id, d, _, _) ->
        ident id;
        uid d.ext_uid;
        cpath d.ext_type_path;
        List.iter ty d.ext_type_params;
        cstr_args d.ext_args;
        Option.iter ty d.ext_ret_type
    | Sig_module (id, _, d, _, _) -> ident id; uid d.md_uid; modtype d.md_type
    | Sig_modtype (id, d, _) -> ident id; uid d.mtd_uid; Option.iter modtype d.mtd_type
    | Sig_class (id, d, _, _) ->
        ident id;
        uid d.cty_uid;
        List.iter ty d.cty_params;
        class_type d.cty_type;
        cpath d.cty_path;
        Option.iter ty d.cty_new
    | Sig_class_type (id, d, _, _) ->
        ident id;
        uid d.clty_uid;
        List.iter ty d.clty_params;
        class_type d.clty_type;
        cpath d.clty_path
  and modtype = function
    | Mty_ident p -> cpath p
    | Mty_signature sg -> signature sg
    | Mty_functor (Named (id, a), b) ->
        Option.iter ident id; modtype a; modtype b
    | Mty_functor (Unit, b) -> modtype b
    | Mty_alias p -> cpath p
  in
  let c = Cmi_format.read_cmi path in
  own := c.Cmi_format.cmi_name;
  signature c.Cmi_format.cmi_sign;
  (* The kept imports, in the order the caller named them, each
     with the CRC the check recorded. A missing name means the
     preload did not happen, and quietly writing a shorter list
     would make the bytes depend on exactly that accident. *)
  let crcs =
    List.map
      (fun (n, fallback) ->
        match List.assoc_opt n c.Cmi_format.cmi_crcs with
        | Some crc -> (n, crc)
        | None -> (
            (* A dependency ocamldep named but the checker never
               looked inside is not in the recorded union. Its CRC
               still belongs in the list, because the list is a
               function of the graph, and the dependency's own
               .cmi carries it. Reading it here is what lets the
               worker skip preloading anything itself: an earlier
               version loaded and touched every direct dependency
               in the worker to guarantee presence, which cost 3.3s
               on ococ to save the checker 1.5s, since the touch
               does component work the check often never needs. *)
            match fallback with
            | Some dep_path ->
                let d = Cmi_format.read_cmi dep_path in
                (match List.assoc_opt n d.Cmi_format.cmi_crcs with
                 | Some crc -> (n, crc)
                 | None ->
                     failwith
                       (Printf.sprintf
                          "ocaml-sa: %s records no CRC for itself, so %s                            cannot name it as an import"
                          dep_path c.Cmi_format.cmi_name))
            | None ->
                failwith
                  (Printf.sprintf
                     "ocaml-sa: %s was not loaded before %s was checked,                       so its .cmi imports cannot be canonical"
                     n c.Cmi_format.cmi_name)))
      keep
  in
  (* output_cmi digests the named file to make the unit's own CRC,
     so the name has to be the temporary actually being written:
     naming the original would digest the pre-canonical bytes and
     put the history straight back into the one field that still
     moved, which is exactly what the first ococ matrix caught. *)
  let tmp = path ^ ".canon" in
  let oc = open_out_bin tmp in
  ignore (Cmi_format.output_cmi tmp oc { c with Cmi_format.cmi_crcs = crcs });
  close_out oc;
  Unix.rename tmp path

(* Load the named project .cmi files into Env's cache and touch one
   component of each, because the component substitution behind a
   module waits for the first lookup inside it and that, not the
   unmarshal, is most of the money. Names already loaded cost a
   set lookup. Only a forkserver calls this, before the fork, and
   only when the opt-in cache asked for it; the worker preloads
   nothing itself, because touching every direct dependency there
   cost more than the check saved. The load path
   is re-inited first so a .cmi a neighbour just wrote is in the
   directory listing. Lookups use use:false, so no alert or usage
   warning thinks the program wrote these names; a module with no
   values gets a type or a submodule touched instead. *)
let preload_project ~includes names =
  let loaded = Env.used_persistent () in
  let missing =
    List.filter
      (fun n -> not (Misc.Stdlib.String.Set.mem n loaded))
      names
  in
  if missing <> [] then begin
    Load_path.init
      (includes @ unix_include_dirs () @ [ Config.standard_library ]);
    let env =
      Typemod.initial_env ~loc:Location.none ~safe_string:true
        ~initially_opened_module:(Some "Stdlib") ~open_implicit_modules:[]
    in
    List.iter
      (fun m ->
        let dot s = Longident.Ldot (Longident.Lident m, s) in
        try
          let _, md =
            Env.lookup_module ~use:false ~loc:Location.none
              (Longident.Lident m) env
          in
          (match md.Types.md_type with
           | Types.Mty_signature sg ->
               let rec touch = function
                 | [] -> ()
                 | Types.Sig_value (id, _, _) :: _ ->
                     ignore
                       (Env.lookup_value ~use:false ~loc:Location.none
                          (dot (Ident.name id)) env)
                 | Types.Sig_type (id, _, _, _) :: _ ->
                     ignore
                       (Env.lookup_type ~use:false ~loc:Location.none
                          (dot (Ident.name id)) env)
                 | Types.Sig_module (id, _, _, _, _) :: _ ->
                     ignore
                       (Env.lookup_module ~use:false ~loc:Location.none
                          (dot (Ident.name id)) env)
                 | _ :: rest -> touch rest
               in
               (try touch sg with _ -> ())
           | _ -> ())
        with _ ->
          (* A dependency the graph names but the load path cannot
             find is the checker's diagnostic to make, in its own
             words, when the unit actually mentions it. *)
          ())
      missing
  end;
  List.length missing

(* Where a type-check whose .cmi nobody downstream reads puts the
   file Typemod insists on writing. The old answer was
   /tmp/ocaml_sa_<unit>, a name every build on the machine shared:
   inside one build nothing collided, because the shadowed set keeps
   a project's own units out of the vendored bundle, but two builds
   running at once wrote each other's vendored .cmi files, and the
   bundle overlap section would have made that the normal case
   rather than an accident of scheduling. Probing stock 4.14.1
   first: Typemod reads the prefix's .cmi back as an interface only
   when a sibling .mli exists, and the vendored standard library
   ships .ml alone, so the stale files in /tmp were never inputs --
   the hazard was one build truncating a file another had just
   written, plus a lone file with a sibling .mli, whose diagnostic
   quietly depended on whether some earlier build had left a .cmi
   at the shared path. A fresh empty scope makes that case fail the
   same way on every machine.

   One directory per build, created by the parent before anything
   forks, so the bundle child, the forkservers and every worker
   inherit the same scope through the fork rather than minting
   their own. The name carries the parent's pid, which no other
   live build can hold, and a counter walks past a stale directory
   a dead build with a recycled pid left behind; mkdir itself is
   the test, so there is no check-then-create window. The parent
   removes the scope on the way out, guarded by pid because
   at_exit handlers are inherited and a worker's exit must not
   pull the directory from under its siblings. Nothing about the
   path reaches the bytes: a .cmi records its unit's name, not its
   filename, and the acceptance run for this section compared all
   271 project .cmi files, the vendored scope and the final binary
   of a cold ococ build against the same tree before the change.
   OCAML_SA_CMI_SCOPE names the directory explicitly and keeps it,
   which is how that comparison got its files; two builds pointed
   at one directory by hand get the old sharing back, knowingly. *)
let build_pid = Unix.getpid ()
let cmi_scope = ref None
let cmi_scope_dir () =
  match !cmi_scope with
  | Some d -> d
  | None ->
      let d, owned =
        match Sys.getenv_opt "OCAML_SA_CMI_SCOPE" with
        | Some d when d <> "" ->
            (try Unix.mkdir d 0o755
             with Unix.Unix_error (Unix.EEXIST, _, _) -> ());
            (d, false)
        | _ ->
            let base = Filename.get_temp_dir_name () in
            let rec attempt n =
              if n > 999 then begin
                Printf.eprintf
                  "ocaml-sa: cannot create a .cmi scope under %s \
                   for pid %d; a thousand stale directories hold \
                   the names\n"
                  base build_pid;
                exit 1
              end;
              let d =
                Filename.concat base
                  (Printf.sprintf "ocaml_sa_%d_%d" build_pid n)
              in
              try Unix.mkdir d 0o700; d
              with Unix.Unix_error (Unix.EEXIST, _, _) -> attempt (n + 1)
            in
            (attempt 0, true)
      in
      cmi_scope := Some d;
      if owned then
        at_exit (fun () ->
            if Unix.getpid () = build_pid then begin
              (try
                 Array.iter
                   (fun f ->
                     try Sys.remove (Filename.concat d f) with _ -> ())
                   (Sys.readdir d)
               with _ -> ());
              try Unix.rmdir d with _ -> ()
            end);
      d

let typecheck ?source ?(libraries = true) ?(phase = "typecheck") ?cmi_prefix
    ~includes ~unit input =
  time_it (phase ^ ":setup") (fun () ->
      env_reset_cache ();
      Load_path.init
        (includes
         @ (if libraries then unix_include_dirs () else [])
         @ [ Config.standard_library ]));
  let lexbuf =
    match source with
    | Some text -> Lexing.from_string text
    | None ->
        let ic = open_in_bin input in
        let b = Lexing.from_channel ic in
        (* Parse below drains it; the channel closes with the
           process either way, and keeping this shape lets one
           code path serve files and the embedded runtime. *)
        ignore ic; b
  in
  Location.init lexbuf input;
  (* What stock's Compile_common sets around a unit, and the reason
     its diagnostics carry the source line: Location.init alone
     leaves both of these unset, and the printer then has no file to
     quote. *)
  Location.input_name := input;
  Location.input_lexbuf := Some lexbuf;
  let ast =
    with_section (phase ^ ":parse") (fun () ->
        time_it (phase ^ ":parse") (fun () -> Parse.implementation lexbuf))
  in
  let env =
    with_section (phase ^ ":initial-env") (fun () ->
    time_it (phase ^ ":initial-env") (fun () ->
        Typemod.initial_env ~loc:Location.none ~safe_string:true
          ~initially_opened_module:(Some "Stdlib") ~open_implicit_modules:[]))
  in
  (* A unit with an interface type-checks against the stock .cmi
     in the build directory. A unit without one must not write its
     own .cmi over the stock one: a later .mli that mentions this
     unit recorded the stock digest, and overwriting it makes the
     project inconsistent, which the functor project found. *)
  let prefix =
    match cmi_prefix with
    | Some prefix -> prefix
    | None -> (
        match includes with
        | d :: _
          when Sys.file_exists (Filename.remove_extension input ^ ".mli") ->
            Filename.concat d (String.uncapitalize_ascii unit)
        | _ ->
            Filename.concat (cmi_scope_dir ())
              (String.uncapitalize_ascii unit))
  in
  (* Type-segment internal accounting, timing runs only: what the
     checker allocated and collected while it ran, and how many
     persistent units it pulled in (.cmi loads the initial env had
     not already made). Sampling stacks cannot see GC time -- it
     lands on the allocating frame -- so the GC share is priced
     from these counters against space_overhead variants, and the
     .cmi share from the load count against the sampled
     Cmi_format/Persistent_env frames. Counters ride the existing
     count: dump; words are counted in thousands. *)
  let gc0 = if timing_on then Some (Gc.quick_stat ()) else None in
  let cmi0 =
    if timing_on then Misc.Stdlib.String.Set.cardinal (Env.used_persistent ())
    else 0
  in
  let impl =
    with_section (phase ^ ":type") (fun () ->
        time_it (phase ^ ":type") (fun () ->
            Typemod.type_implementation input prefix unit env ast))
  in
  (match gc0 with
   | None -> ()
   | Some a -> begin
       let b = Gc.quick_stat () in
       let kwords x y = int_of_float ((y -. x) /. 1000.) in
       count_add (phase ^ ":type-minor-kwords")
         (kwords a.Gc.minor_words b.Gc.minor_words);
       count_add (phase ^ ":type-promoted-kwords")
         (kwords a.Gc.promoted_words b.Gc.promoted_words);
       count_add (phase ^ ":type-major-kwords")
         (kwords a.Gc.major_words b.Gc.major_words);
       count_add (phase ^ ":type-minor-colls")
         (b.Gc.minor_collections - a.Gc.minor_collections);
       count_add (phase ^ ":type-major-colls")
         (b.Gc.major_collections - a.Gc.major_collections);
       count_add (phase ^ ":type-cmi-new")
         (Misc.Stdlib.String.Set.cardinal (Env.used_persistent ()) - cmi0)
     end);
  (* The disabled spawn transform's census, and the only place the
     compiler touches it. Without OCAML_SA_SPAWN_CENSUS this is one
     environment lookup per unit; with it, the recognizer records
     what it would do at each fork call site and code generation
     proceeds exactly as it would have. See bin/spawn_plan.ml. *)
  Spawn_plan.census ~unit impl.structure;
  impl.structure

(* The interface half of single typing: parse and type-check a .mli
   and save its .cmi, in the shape stock's Compile_common.interface
   uses -- Typemod.type_interface, then Env.save_signature with the
   alerts the signature itself declares, so a deprecated value in an
   interface still warns at its use sites. Clflags.keep_locs is the
   caller's to set; the single-typing worker clears it before it
   checks anything, for the same reason project_cmi.py passed
   -no-keep-locs: a .cmi that records source offsets moves under a
   body edit of any length, and the cache cutoff downstream is
   built on it not moving. *)
let typecheck_interface ~includes ~unit ~cmi_path input =
  env_reset_cache ();
  Load_path.init
    (includes @ unix_include_dirs () @ [ Config.standard_library ]);
  let ic = open_in_bin input in
  let lexbuf = Lexing.from_channel ic in
  Location.init lexbuf input;
  Location.input_name := input;
  Location.input_lexbuf := Some lexbuf;
  let ast =
    with_section "interface:parse" (fun () ->
        time_it "interface:parse" (fun () -> Parse.interface lexbuf))
  in
  Env.set_unit_name unit;
  let env =
    with_section "interface:initial-env" (fun () ->
        time_it "interface:initial-env" (fun () ->
            Typemod.initial_env ~loc:Location.none ~safe_string:true
              ~initially_opened_module:(Some "Stdlib")
              ~open_implicit_modules:[]))
  in
  let sg =
    with_section "interface:type" (fun () ->
        time_it "interface:type" (fun () -> Typemod.type_interface env ast))
  in
  (* The one signature save the driver makes itself, so it times
     directly; the implementation's save hides inside
     type_implementation and the samples price it. *)
  with_section "interface:save" (fun () ->
      time_it "interface:save" (fun () ->
          let alerts = Builtin_attributes.alerts_of_sig ast in
          ignore (Env.save_signature ~alerts sg.sig_type unit cmi_path)))

(* Which vendored standard library units a program mentions. The
   scan is over paths in the Typedtrees, because that is where the
   type checker already decided what every name means: List.map,
   open List, module L = List, Queue.Empty in a pattern and a
   first-class (module List) all arrive as Stdlib.<Module> paths.
   Types alone do not pull a unit in; only value, constructor and
   module references do. *)
let referenced_vendored structures =
  let found = ref [] in
  let note path =
    let m =
      match qualified path with
      | Some [ "Stdlib"; "^^" ] -> Some "CamlinternalFormatBasics"
      | Some ("Stdlib" :: "StdLabels" :: m :: _) ->
          Some (m ^ "Labels" |> fun x ->
            match x with
            | "ListLabels" -> "List" | "StringLabels" -> "String"
            | "BytesLabels" -> "Bytes" | "ArrayLabels" -> "Array"
            | _ -> m)
      | Some ("Stdlib" :: m :: _) ->
          Some
            (match m with
             | "ListLabels" -> "List"
             | "StringLabels" -> "String"
             | "BytesLabels" -> "Bytes"
             | "ArrayLabels" -> "Array"
             | _ -> m)
      | Some ("CamlinternalAtomic" :: _) -> Some "CamlinternalAtomic"
      (* The format units sit at the top level, not under Stdlib:
         CamlinternalFormat.output_acc and the format tree's own
         constructors arrive spelled this way. (^^) needs
         CamlinternalFormatBasics.concat_fmt, and a program that
         only concatenates formats and prints the string would
         otherwise mention no vendored unit at all. *)
      | Some ("CamlinternalFormatBasics" :: _) ->
          Some "CamlinternalFormatBasics"
      | Some ("CamlinternalFormat" :: _) -> Some "CamlinternalFormat"
      (* Unix and UnixLabels are top-level units of their own, so
         their paths arrive spelled that way. Both names pull in the
         one Unix unit; resolve_module maps the labeled name onto
         it, and Unix_error therefore has a single identity, which
         stock also promises. *)
      | Some (("Unix" | "UnixLabels") :: _) -> Some "Unix"
      (* Vendored library units are top-level too. A program that
         only mentions Notty_unix.Term still names Notty_unix here,
         and the closure brings Notty and uutf behind it, so the
         scan does not need to see the library's own references. *)
      | Some (m :: _) when List.mem_assoc m library_units -> Some m
      (* The threads units are top-level too, and their .cmi files
         sit in the threads subdirectory on this install, which the
         include dirs below now know about. *)
      | Some (("Thread" | "Mutex" | "Condition" | "Event" | "Semaphore" as m) :: _) ->
          Some m
      | _ -> None
    in
    match m with
    | Some m
      when List.mem_assoc m vendored_modules && not (List.mem m !found) ->
        found := m :: !found
    | _ -> ()
  in
  let it =
    { Tast_iterator.default_iterator with
      Tast_iterator.expr =
        (fun it e ->
          (match e.exp_desc with
           | Texp_ident (path, _, _) -> note path
           | Texp_construct (_, cstr, _) -> (
               match cstr.Types.cstr_tag with
               | Types.Cstr_extension (path, _) -> note path
               | _ -> ())
           | _ -> ());
          Tast_iterator.default_iterator.Tast_iterator.expr it e);
      pat =
        (fun (type k) it (p : k general_pattern) ->
          (match p.pat_desc with
           | Tpat_construct (_, cstr, _, _) -> (
               match cstr.Types.cstr_tag with
               | Types.Cstr_extension (path, _) -> note path
               | _ -> ())
           | _ -> ());
          Tast_iterator.default_iterator.Tast_iterator.pat it p);
      module_expr =
        (fun it me ->
          (match me.mod_desc with
           | Tmod_ident (path, _) -> note path
           | _ -> ());
          Tast_iterator.default_iterator.Tast_iterator.module_expr it me);
      structure_item =
        (fun it item ->
          (* Extending Format.stag is a use of Format even when the
             program never prints: the stag identifiers have to come
             from the same unit the printer will read them in. *)
          (match item.str_desc with
           | Tstr_typext te -> note te.tyext_path
           | _ -> ());
          Tast_iterator.default_iterator.Tast_iterator.structure_item it
            item) }
  in
  List.iter (it.Tast_iterator.structure it) structures;
  !found

(* Dependency order for the vendored units a program needs, with
   user-shadowed names left out entirely. *)
let vendored_closure ~shadowed referenced =
  let rec visit acc m =
    if List.mem m acc || List.mem m shadowed then acc
    else
      let deps =
        match List.assoc_opt m vendored_modules with
        | Some deps -> deps
        | None -> []
      in
      List.fold_left visit acc deps @ [ m ]
  in
  List.fold_left visit [] referenced

(* Generation order for vendored units: the declaration table's
   order, closed over dependencies. The scan's order was an accident
   of where a program first mentioned a module and the .cmi
   candidate's order is a different accident; Uchar's initialization
   reads Char.unsafe_chr, so a bundle that happened to start Uchar
   first failed outright. Type-checking keeps the order the
   references arrived in, though, because compiler-libs stamps are
   process-global and the old driver already learned that checking
   a vendored unit in a new place can stop a name resolving --
   canonical generation over old-order type-checking is the pair
   that works. *)
let vendored_order names =
  let rank m =
    let rec go i = function
      | [] -> i
      | (n, _) :: _ when n = m -> i
      | _ :: r -> go (i + 1) r
    in
    go 0 vendored_modules
  in
  vendored_closure ~shadowed:[]
    (List.sort (fun x y -> compare (rank x) (rank y)) names)
  |> List.filter (fun m -> List.mem m names)

let vendored_dir () =
  let candidates =
    (match Sys.getenv_opt "OCAML_SA_STDLIB" with
     | Some d -> [ d ]
     | None -> [])
    (* The relative candidate comes first on purpose: vendored file
       paths land in Match_failure locations in the generated SA,
       and an absolute path would make the output depend on which
       machine compiled it (CI caught exactly that). *)
    @ [ "stdlib";
        Filename.concat
          (Filename.dirname Sys.executable_name)
          "../../../stdlib";
        Filename.concat (Filename.dirname Sys.executable_name) "stdlib" ]
  in
  List.find_opt
    (fun d -> Sys.file_exists (Filename.concat d "list.ml"))
    candidates

let libraries_dir () =
  let candidates =
    (match Sys.getenv_opt "OCAML_SA_LIBRARIES" with
     | Some d -> [ d ]
     | None -> [])
    @ [ "libraries";
        Filename.concat
          (Filename.dirname Sys.executable_name)
          "../../../libraries";
        Filename.concat (Filename.dirname Sys.executable_name) "libraries" ]
  in
  List.find_opt
    (fun d ->
      Sys.file_exists (Filename.concat d "notty/notty.ml"))
    candidates

(* Where compile.sh put the .cmi files it built from the vendored
   .mli files. The driver only adds the directory when it exists, so
   a program that never mentions a library compiles exactly as it
   did before, and a user unit with the same name still wins because
   the project's own include directories come first. *)
let library_cmi_dir () =
  let candidates =
    (match Sys.getenv_opt "OCAML_SA_LIBRARY_CMI" with
     | Some d -> [ d ]
     | None -> [])
    @ [ "_build/ocaml-sa-libraries";
        Filename.concat
          (Filename.dirname Sys.executable_name)
          "../../ocaml-sa-libraries" ]
  in
  List.find_opt
    (fun d -> Sys.file_exists (Filename.concat d "notty.cmi"))
    candidates

let () =
  (* The edit build's frontend is a Marshal reader: 262 unit
     fragments and a few thousand DCE summaries land in this heap
     before DCE runs, a few hundred megabytes of mostly long-lived
     blocks, and the stock 2MB minor heap with space_overhead 120
     spent a visible slice of the phase collecting around them.
     Measured on the big target's summaries, a 16MB minor heap and
     space_overhead 200 took the read from about 0.64s of CPU to
     about 0.55, at about 20MB more heap; the workers forked for
     unit compiles inherit the setting, which is the same trade
     there. An explicit OCAMLRUNPARAM is the user's word and is
     left alone. docs/COMPILE-PERF.md carries the readings. *)
  (match Sys.getenv_opt "OCAMLRUNPARAM" with
   | Some _ -> ()
   | None ->
       Gc.set
         { (Gc.get ()) with
           Gc.minor_heap_size = 2_097_152;
           Gc.space_overhead = 200 });
  let inputs = ref [] and output = ref None and includes = ref [] in
  (* Dead-code elimination is on by default, and the default is the
     point: a pass that only runs when someone asks is a pass the
     gate never exercises, and the output nobody tests is the output
     that ships broken. --no-dce (or OCAML_SA_NO_DCE, which is how the
     test harness reaches it through compile.sh) is for bisection and
     for the emission snapshot, whose job is to catch generator drift
     that elimination would otherwise hide. --dce-stats prints the
     readings; guard warnings print either way, because a silent
     fallback to keeping everything is how a program quietly grows
     back to millions of lines. *)
  let env_on name =
    match Sys.getenv_opt name with Some ("" | "0") | None -> false | Some _ -> true
  in
  let dce = ref (not (env_on "OCAML_SA_NO_DCE")) in
  let dce_stats = ref (env_on "OCAML_SA_DCE_STATS") in
  let dce_only = ref false in
  (* Stream the split index and the SA to stdout for the splitter,
     instead of writing the whole .sa beside the binary. On the big
     target that file is 150MB whose only reader was the splitter,
     which then hashed it to check the index and hashed it again
     chunk by chunk; streamed, the index goes straight to chunking
     and the only hashes left are the chunks'. Diagnostics stay on
     stderr, so stdout carries exactly the stream. *)
  let split_stream = ref false in
    let unit_cache = ref None in
    let deps_file = ref None in
    let digests_file = ref None in
    (* Single typing. With --cmi-dir, no stock ocamlc phase ran
       before this process: the driver schedules interfaces and
       implementations on one graph, and the worker that type-checks
       a unit for its Typedtree writes that unit's .cmi on the way
       past, because Typemod.type_implementation always did -- the
       old driver just pointed it at /tmp so it would not overwrite
       the stock file a second type-check had already produced.
       docs/SINGLE-TYPING.md has the design and the readings.
       Without the flag the old path runs untouched, which is what
       makes the two comparable in one tree. *)
    let cmi_dir = ref None in
  let args = Array.to_list Sys.argv |> List.tl in
  let rec parse = function
    | [] -> ()
    | "-o" :: o :: rest -> output := Some o; parse rest
    | "-I" :: d :: rest -> includes := !includes @ [ d ]; parse rest
    | "--no-dce" :: rest -> dce := false; parse rest
    | "--dce" :: rest -> dce := true; parse rest
    | "--dce-stats" :: rest -> dce_stats := true; parse rest
    | "--dce-only" :: rest -> dce_only := true; parse rest
    | "--split-stream" :: rest -> split_stream := true; parse rest
    | "--unit-cache" :: d :: rest -> unit_cache := Some d; parse rest
    | "--deps" :: d :: rest -> deps_file := Some d; parse rest
    | "--digests" :: d :: rest -> digests_file := Some d; parse rest
    | "--cmi-dir" :: d :: rest -> cmi_dir := Some d; parse rest
    | "--exits" :: v :: rest ->
        (* Backend exits this build may call, comma-separated:
           signals, sigmask, itimer, ioctl, pty_fd. See the
           capability comment at the top and docs/SIGNALS-BEAR.md.
           An unknown name is an error, because a typo that silently
           kept the old path would look exactly like a backend that
           never landed the exit. *)
        let names =
          List.filter (fun x -> x <> "") (String.split_on_char ',' v)
        in
        List.iter
          (fun n ->
             if not (List.mem_assoc n exit_capabilities) then begin
               Printf.eprintf
                 "ocaml-sa: unknown backend exit %s (known: %s)\n" n
                 (String.concat ", " (List.map fst exit_capabilities));
               exit 2
             end)
          names;
        exits_enabled := names;
        parse rest
    | ("-h" | "--help") :: _ ->
        print_endline
          "usage: ocaml-sa [-I dir] [--no-dce] [--dce-stats] [--split-stream] [--exits signals,sigmask,itimer,ioctl,pty_fd] <file.ml>... [-o out.sa]";
        exit 0
    | ("-version" | "--version") :: _ ->
        (* Keep in step with VERSION at the repository root: 0.1.0 was
           the GC baseline, and each feature or improvement since
           bumps the last digit. *)
        print_endline "ocaml-sa 0.1.52 (OCaml 4.14.1 to SA)";
        exit 0
    | a :: rest when String.length a > 0 && a.[0] <> '-' ->
        inputs := !inputs @ [ a ]; parse rest
    | a :: _ ->
        Printf.eprintf "ocaml-sa: unknown option %s\n" a;
        exit 2
  in
  parse args;
  let inputs =
    match !inputs with
    | [] -> prerr_endline "usage: ocaml-sa [-I dir] <file.ml>... [-o out.sa]"; exit 2
    | l -> l
  in
  let output =
    match !output with
    | Some o -> o
    | None -> Filename.remove_extension (List.hd (List.rev inputs)) ^ ".sa"
  in
  try
    if !dce_only then begin
      (* Elimination over a .sa that already exists. This is how the
         guard tests splice a runtime helper the pass has not audited
         into a real program, and it is also the fastest way to
         bisect a backend problem against a saved --no-dce file. *)
      let ic = open_in_bin (List.hd inputs) in
      let sa = really_input_string ic (in_channel_length ic) in
      close_in ic;
      let sa, st = Dce.eliminate sa in
      List.iter (fun w -> Printf.eprintf "ocaml-sa: dce: %s\n" w) st.Dce.warnings;
      if !dce_stats then Printf.eprintf "%s\n" (Dce.stats_to_string st);
      let oc = open_out_bin output in
      output_string oc sa;
      close_out oc;
      exit 0
    end;
    (* The build's .cmi scope, created here in the parent so every
       process this build forks inherits it. Creating it lazily in
       whichever worker type-checked first would give the bundle
       child and the user workers scopes of their own, and the
       cleanup would belong to a process that exits long before
       the build does. *)
    ignore (cmi_scope_dir ());
    let project = List.length inputs > 1 || !includes <> [] in
    (* The library .cmi directory joins the load path after the
       project's own directories, and it does not make a lone file
       into a project: a single file that mentions Notty keeps its
       fixed unit name, exactly as one that mentions Unix does. *)
    let library_cmi = library_cmi_dir () in
    let user_includes =
      !includes
      @ (match library_cmi with Some d -> [ d ] | None -> [])
    in
    let typecheck_units ?(phase = "user") () =
      List.map
        (fun input ->
          let base = Filename.remove_extension (Filename.basename input) in
          (* A lone file keeps a fixed unit name, because corpus
             files are called things like 01_arith.ml, which is not
             a legal module name. Project files are real modules. *)
          let unit = if project then capitalize base else "Ocaml_sa_input" in
          let display = if project then unit else capitalize base in
          (display, typecheck ~phase ~includes:user_includes ~unit input))
        inputs
    in
    (* Which vendored units to type-check before the user units.
       The driver used to type-check every user unit twice: once
       only to scan the Typedtrees for references, then again after
       the vendored units, because type-checking a vendored unit
       after the user units disturbs identifier stamps the user
       Typedtrees already hold (a functor parameter stopped
       resolving when Char joined a project). On ococ that first
       pass was 20.7s of CPU thrown away.

       A project already has stock .cmi files, and each one records
       every interface its typing loaded, which is a superset of
       what the value-level scan can find -- it also carries
       type-only mentions. So the driver reads the imports, checks
       that candidate closure first, checks the user units once,
       and then runs the exact scan anyway. Units the scan does not
       need are dropped before code generation and the rest are put
       back in the scan's order, so the .sa is the one the two-pass
       driver produced; the compile-perf evidence compares them
       byte for byte. If the scan ever finds something the imports
       missed -- a (^^) that imports nothing, say -- the driver
       says so under OCAML_SA_TIMING and falls back to checking the
       exact set and the user units again. The candidate is a hint
       about order, never the authority on what the program uses.
       A lone file has no .cmi, so it keeps the two passes. *)
    let user_names =
      List.map
        (fun input ->
          capitalize (Filename.remove_extension (Filename.basename input)))
        inputs
    in
    let shadowed = if project then user_names else [] in
    let cmi_candidate () =
      if not project then None
      else
        let found = ref [] and ok = ref true and cmi_of = ref [] in
        List.iter
          (fun input ->
            let base = Filename.remove_extension (Filename.basename input) in
            let cmi =
              List.find_map
                (fun d ->
                  let f = Filename.concat d (base ^ ".cmi") in
                  if Sys.file_exists f then Some f else None)
                !includes
            in
            match cmi with
            | None -> ok := false
            | Some f -> (
                try
                  let info = Cmi_format.read_cmi f in
                  cmi_of :=
                    (input, (f, List.map fst info.Cmi_format.cmi_crcs))
                    :: !cmi_of;
                  List.iter
                    (fun (name, _) ->
                      let name =
                        if String.starts_with ~prefix:"Stdlib__" name then
                          String.sub name 8 (String.length name - 8)
                        else name
                      in
                      let name =
                        match name with
                        | "ListLabels" -> "List"
                        | "StringLabels" -> "String"
                        | "BytesLabels" -> "Bytes"
                        | "ArrayLabels" -> "Array"
                        | "UnixLabels" -> "Unix"
                        | n -> n
                      in
                      if
                        List.mem_assoc name vendored_modules
                        && not (List.mem name !found)
                      then found := name :: !found)
                    info.Cmi_format.cmi_crcs
                with _ -> ok := false))
          inputs;
        if !ok then
          Some (vendored_closure ~shadowed (List.rev !found), !cmi_of)
        else None
    in
    (* The dependency file, read once. Plain lines are what they
       always were -- a unit and every module name ocamldep saw in
       its body and its interface together. @mli lines carry each
       interface on its own, path included, because single typing
       schedules interfaces as nodes and a lone .mli with no .ml
       behind it (a file of module types other units share) is not
       an input the driver could otherwise find. *)
    let deps_data =
      lazy
        (let mods = Hashtbl.create 512 and mlis = Hashtbl.create 64 in
         (match !deps_file with
          | Some f when Sys.file_exists f ->
              let ic = open_in f in
              (try
                 while true do
                   let line = input_line ic in
                   match String.split_on_char '\t' line with
                   | [ "@mli"; name; path; deps ] ->
                       Hashtbl.replace mlis name
                         (path,
                          List.filter (fun x -> x <> "")
                            (String.split_on_char ' ' deps))
                   | _ -> (
                       match String.index_opt line ':' with
                       | Some i ->
                           Hashtbl.replace mods (String.sub line 0 i)
                             (List.filter (fun x -> x <> "")
                                (String.split_on_char ' '
                                   (String.sub line (i + 1)
                                      (String.length line - i - 1))))
                       | None -> ())
                 done
               with End_of_file -> ());
              close_in ic
          | _ -> ());
         (mods, mlis))
    in
    (* Which vendored units to build before the user units, when no
       .cmi files exist yet to ask. ocamldep's module names are the
       hint this time: it sees List in [List.map], in [module L =
       List] and in a type, and the union over every unit covers a
       library reached only through a neighbour's alias. What it
       cannot see is a name that never appears -- [Stdlib.List.map]
       reports only Stdlib, and [(^^)] reports nothing at all, both
       probed -- so this stays a hint in the same sense the .cmi
       candidate was. The difference is where the correction
       happens: a single-typing worker scans its own Typedtree
       before it generates anything, and a unit that needs a
       vendored unit the bundle does not hold asks the parent for a
       wider bundle instead of generating against a missing table
       and failing. The exact scan still has the last word. *)
    let single_candidate () =
      let mods, mlis = Lazy.force deps_data in
      let found = ref [] in
      let note name =
        let name =
          match name with
          | "ListLabels" -> "List"
          | "StringLabels" -> "String"
          | "BytesLabels" -> "Bytes"
          | "ArrayLabels" -> "Array"
          | "UnixLabels" -> "Unix"
          | n -> n
        in
        if List.mem_assoc name vendored_modules && not (List.mem name !found)
        then found := name :: !found
      in
      List.iter
        (fun name ->
          List.iter note
            (Option.value (Hashtbl.find_opt mods name) ~default:[]))
        user_names;
      Hashtbl.iter (fun _ (_, deps) -> List.iter note deps) mlis;
      vendored_closure ~shadowed (List.rev !found)
    in
    let typecheck_vendored needed =
      match needed with
      | [] -> []
      | _ ->
          let stdlib = vendored_dir () in
          let libraries = libraries_dir () in
          List.map
            (fun m ->
              match List.assoc_opt m library_units with
              | Some sub -> (
                  (* A library unit is checked against the .cmi its
                     own .mli produced, with its siblings and Unix on
                     the path. Without those .cmi files there is no
                     honest way to type-check it, so the driver says
                     what is missing and who builds it rather than
                     letting the type checker report an unbound
                     module somewhere inside notty. *)
                  match (libraries, library_cmi) with
                  | Some dir, Some cmi ->
                      let file =
                        Filename.concat
                          (Filename.concat dir sub)
                          (String.uncapitalize_ascii m ^ ".ml")
                      in
                      (m, typecheck ~phase:"library" ~includes:[ cmi ] ~unit:m file)
                  | None, _ ->
                      Printf.eprintf
                        "ocaml-sa: program uses the vendored library \
                         unit %s but the libraries directory was not \
                         found; set OCAML_SA_LIBRARIES\n"
                        m;
                      exit 1
                  | _, None ->
                      Printf.eprintf
                        "ocaml-sa: program uses the vendored library \
                         unit %s but the library .cmi files have not \
                         been built; compile through compile.sh, \
                         which builds them from libraries/, or set \
                         OCAML_SA_LIBRARY_CMI\n"
                        m;
                      exit 1)
              | None -> (
                  match stdlib with
                  | None ->
                      Printf.eprintf
                        "ocaml-sa: program uses vendored standard \
                         library units (%s) but the stdlib directory \
                         was not found; set OCAML_SA_STDLIB\n"
                        (String.concat ", " needed);
                      exit 1
                  | Some dir ->
                      let file =
                        Filename.concat dir
                          (String.uncapitalize_ascii m ^ ".ml")
                      in
                      (m, typecheck ~phase:"stdlib" ~libraries:false ~includes:[] ~unit:m file)))
            needed
    in
    let typecheck_runtime () =
      (runtime_unit_name,
       typecheck ~phase:"runtime" ~source:io_runtime_source ~libraries:false
         ~includes:[] ~unit:runtime_unit_name "ocaml_sa_runtime.ml")
    in
    let exact_needed units =
      vendored_closure ~shadowed
        (time_it "scan-references" (fun () ->
             referenced_vendored (List.map snd units)))
    in
    (* ---------- fragments, the unit cache, and workers ---------- *)

    (* A group of units generated together: every init in order, with
       tables installed as units finish, then one drain of the code
       queue. The vendored bundle is a group, because a vendored body
       may consult a vendored table its declared dependencies do not
       list and the whole-program driver always let it. A user unit
       is a group of one, because ocamldep's order means everything
       it can name is already done. The serial path keeps every user
       unit in one group, which is the old driver exactly, only with
       unit-scoped names. *)
    (* Generation reads module layouts through Env, and Env loads
       .cmi files from the current load path. The old driver
       generated after the user units type-checked, so the path it
       saw was the user's, library directory included; generating
       the bundle right after the runtime type-checked left a
       stdlib-only path behind, and notty's let module Uuseg =
       Notty_grapheme_cluster quietly got an empty layout. Restore
       the user's path before every group. *)
    let restore_load_path () =
      env_reset_cache ();
      Load_path.init
        (user_includes @ unix_include_dirs () @ [ Config.standard_library ])
    in
    let gen_group units =
      time_it "gen:restore-path" restore_load_path;
      let pending =
        time_it "gen:init" (fun () -> List.map
          (fun (ctx, name, vendored_here, structure) ->
            let init_names, init_funcs, table =
              with_ctx ctx (fun () ->
                  gen_unit_init ~vendored_here ctx name structure)
            in
            (* A lone buffer.ml keeps Buffer as its display prefix but
               must not take the vendored unit's place in the table;
               project unit names are unique, so first registration
               winning costs nothing there. *)
            if not (List.mem_assoc name !unit_modules) then begin
              unit_modules := (name, table) :: !unit_modules;
              Hashtbl.remove table_digests name
            end;
            (ctx, name, init_names, init_funcs, table))
          units)
      in
      let bodies, facts = time_it "gen:drain" drain_bodies in
      (* The bodies have answered the bounce question the tables
         could not when the inits installed them, so the tables take
         the real answers before anything else reads them: the
         fragments carry them to later units and to the cache, the
         installed copies serve the next group in this process (the
         serial driver's user units after its bundle), and the
         consulted digests are rewritten to the patched tables,
         because the patched text is what this group generated and a
         digest of the table as first installed would refuse every
         cache hit a unit that consulted itself or a neighbour ever
         earned. A table that never took its name's place -- the
         lone buffer.ml -- stays uninstalled. *)
      let pending =
        List.map
          (fun (ctx, name, init_names, init_funcs, table) ->
            let installed =
              match List.assoc_opt name !unit_modules with
              | Some t -> t == table
              | None -> false
            in
            ( ctx, name, init_names, init_funcs,
              patch_bounce_facts facts table, installed ))
          pending
      in
      List.iter
        (fun (_, name, _, _, table, installed) ->
          if installed then begin
            unit_modules :=
              List.map
                (fun (n, t) -> if n = name then (n, table) else (n, t))
                !unit_modules;
            Hashtbl.remove table_digests name
          end)
        pending;
      List.iter
        (fun (ctx, _, _, _, _, _) ->
          ctx.uc_consulted <-
            List.map
              (fun (n, d) ->
                match
                  ( d,
                    List.find_map
                      (fun (_, name, _, _, table, installed) ->
                        if installed && name = n then Some table else None)
                      pending )
                with
                | Some _, Some table ->
                    ( n,
                      Some
                        (Digest.to_hex
                           (Digest.string (Marshal.to_string table []))) )
                | _ -> (n, d))
              ctx.uc_consulted)
        pending;
      time_it "gen:finish" (fun () -> List.map
        (fun (ctx, name, init_names, init_funcs, table, _) ->
          finish_fragment ~facts ctx name init_names init_funcs
            (Option.value (List.assoc_opt ctx.uc_key bodies) ~default:"")
            table)
        pending)
    in
    let fresh_key taken name =
      let base = sanitize name in
      let rec go k = if List.mem k taken then go (k ^ "_unit") else k in
      go base
    in
    let cache_dir =
      match !unit_cache with
      | Some d when not (env_on "OCAML_SA_NO_CACHE") ->
          (try Unix.mkdir d 0o755 with Unix.Unix_error _ -> ());
          if Sys.is_directory d then Some d else None
      | _ -> None
    in
    let jobs =
      match Sys.getenv_opt "OCAML_SA_JOBS" with
      | Some v -> (match int_of_string_opt v with Some n when n > 0 -> n | _ -> 4)
      | None -> 4
    in

    (* Elimination summaries live beside the unit cache, because they
       have the same lifetime: a build directory that remembers its
       units should remember what their text means. OCAML_SA_NO_CACHE
       already took the directory away; OCAML_SA_NO_DCE_CACHE is for
       the test that proves the cached output is the uncached one.
       The directory is settled here rather than beside the DCE call
       because the warmer below needs it while the units are still
       compiling. *)
    let dce_cache_dir =
      match cache_dir with
      | Some d when not (env_on "OCAML_SA_NO_DCE_CACHE") ->
          let d = Filename.concat d "dce" in
          (try Unix.mkdir d 0o755 with Unix.Unix_error _ -> ());
          if Sys.is_directory d then Some d else None
      | _ -> None
    in
    (* ---- DCE summaries, warmed as fragments arrive ----

       bin/dce.ml carries why a section's summaries are known the
       moment its fragment is, and why predicting the carry chain
       cannot move the output. This side is only scheduling, and the
       scheduling question is whose CPU the summaries may spend.
       They are not on any unit's critical path -- nothing waits for
       a summary until DCE -- while a unit worker often has the
       graph behind it, so the first version, which ran warmers
       beside the workers and merely niced them, measured as a
       clear loss on a CPU-limited machine: nice does not help
       against a quota the whole build shares, the user phase
       stretched by half, and forty-odd children each sweeping the
       parent's inherited heap added seconds of CPU the summaries
       themselves never cost. Jobs is a budget, so warmers live
       inside it. A warmer starts only in a slot the dependency
       graph could not fill -- the tail where one large unit drains
       alone, the depth where eight slots hold three ready units --
       it takes everything queued, split across the free slots, so
       forks stay few, and it runs niced for the moment a unit
       becomes ready while it is still working. What the graph
       cannot hide is warmed at the end, where one child parsing
       and classifying a fragment in a single pass still beats the
       two summary phases forking separately.

       The bundle goes in first, before the user units start, because
       it is the one set of fragments known whole at the beginning
       and its summaries have the entire user phase to hide in. A
       fragment whose summaries are already on disk is never queued,
       which is what keeps a hot edit from forking warmers to learn
       that three hundred unchanged units are still unchanged.
       The warmer is off by default (muse ruling 2026-12-20): on
       this ~1.5-core box jobs=2 already oversubscribes the quota,
       so summary workers steal cycles from user units and the
       overlap is a net loss (dce-bundle A/B readings).  Setting
       OCAML_SA_DCE_WARM to a positive number opts in with that
       many warmers at once, for re-measurement on a true multicore
       machine; unset, zero, or unparsable means off. *)
    let warm_limit =
      if jobs <= 1 then 0
      else
        match Sys.getenv_opt "OCAML_SA_DCE_WARM" with
        | Some v -> max 0 (Option.value (int_of_string_opt v) ~default:0)
        | None -> 0
    in
    let warm_queue : unit_fragment list ref = ref [] in
    let warm_running : int list ref = ref [] in
    let warm_queued = ref 0 and warm_children = ref 0 in
    let fragment_bytes fr =
      String.length fr.uf_vtables + String.length fr.uf_consts
      + String.length fr.uf_bodies + String.length fr.uf_init_text
    in
    let fragment_sections fr =
      let a, b, c, d = fr.uf_digests in
      [ (fr.uf_vtables, a, false); (fr.uf_consts, b, false);
        (fr.uf_bodies, c, false); (fr.uf_init_text, d, true) ]
    in
    let warm_reaped pid =
      let was = List.mem pid !warm_running in
      if was then warm_running := List.filter (fun p -> p <> pid) !warm_running;
      was
    in
    let warm_draining = ref false in
    let warm_free = ref 0 in
    let idle_slot_seconds = ref 0. in
    let warm_at_drain = ref 0 in
    let rec warm_poll () =
      (* Reap whoever finished, then fill the slots. A scheduler's
         own [Unix.wait] may reap a warmer first; it says so through
         [warm_reaped], and a pid that is already gone here is not
         an error worth a build. *)
      warm_running :=
        List.filter
          (fun pid ->
            try
              let reaped, _ = Unix.waitpid [ Unix.WNOHANG ] pid in
              reaped = 0
            with Unix.Unix_error _ -> false)
          !warm_running;
      let slots =
        if !warm_draining then warm_limit else min warm_limit !warm_free
      in
      let queued_bytes =
        List.fold_left (fun a fr -> a + fragment_bytes fr) 0 !warm_queue
      in
      match (dce_cache_dir, !warm_queue) with
      | Some dir, _ :: _
        when warm_limit > 0 && List.length !warm_running < slots
             && (!warm_draining || queued_bytes >= 1_000_000) ->
          (* Largest first, in batches worth a fork: the queue is
             short, and a data module left for last would be the
             tail DCE waits on. *)
          warm_queue :=
            List.sort
              (fun a b -> compare (fragment_bytes b) (fragment_bytes a))
              !warm_queue;
          (* Everything queued, split across the slots still free:
             a child that finishes early cannot be replaced until
             the scheduler comes round again, so small batches
             would leave an idle slot idle twice. *)
          let share =
            queued_bytes / max 1 (slots - List.length !warm_running) + 1
          in
          let rec take acc bytes = function
            | fr :: rest when acc = [] || bytes < share ->
                take (fr :: acc) (bytes + fragment_bytes fr) rest
            | rest -> (List.rev acc, rest)
          in
          let batch, rest = take [] 0 !warm_queue in
          warm_queue := rest;
          incr warm_children;
          flush stderr;
          (match Unix.fork () with
           | 0 ->
               (try ignore (Unix.nice 10) with _ -> ());
               (* No looser heap, for the reason bin/dce.ml gives at
                  its summary workers: it bought no CPU and took
                  the peak RSS past a gigabyte. *)
               (try
                  List.iter
                    (fun fr ->
                      Dce.warm_sections ~cache_dir:dir ~inits:fr.uf_inits
                        (fragment_sections fr))
                    batch;
                  exit 0
                with exn ->
                  (* A summary that would not warm is a summary DCE
                     computes itself, where the same failure gets
                     the diagnostic and the context it deserves. *)
                  if timing_on then
                    Printf.eprintf "ocaml-sa: dce warmer: %s\n"
                      (Printexc.to_string exn);
                  exit 1)
           | pid -> warm_running := pid :: !warm_running);
          warm_poll ()
      | _ -> ()
    in
    let warm_fragment fr =
      match dce_cache_dir with
      | Some dir when warm_limit > 0 && !dce ->
          if
            not
              (Dce.summaries_present ~cache_dir:dir ~inits:fr.uf_inits
                 (fragment_sections fr))
          then begin
            incr warm_queued;
            warm_queue := fr :: !warm_queue
          end;
          warm_poll ()
      | _ -> ()
    in
    let warm_finish () =
      (* Everything queued gets a warmer and every warmer gets
         waited for, because a summary half written when DCE looks
         is a miss DCE recomputes beside the child still computing
         it. The wait is the honest residue: what the graph could
         not hide. *)
      let t0 = Unix.gettimeofday () in
      warm_at_drain := List.length !warm_queue;
      (* A small program's summaries are cheaper in the pass than
         in a fork of this parent, which is the same megabyte
         threshold the pass's own workers use. *)
      if
        !warm_running = []
        && List.fold_left (fun a fr -> a + fragment_bytes fr) 0 !warm_queue
           < 1_000_000
      then warm_queue := [];
      warm_draining := true;
      warm_poll ();
      while !warm_running <> [] do
        let pid = List.hd !warm_running in
        (try ignore (Unix.waitpid [] pid) with Unix.Unix_error _ -> ());
        warm_running := List.filter (fun p -> p <> pid) !warm_running;
        warm_poll ()
      done;
      if timing_on && !warm_queued > 0 then
        Printf.eprintf
          "ocaml-sa: timing: dce warmer: %d fragments queued, %d still queued at DCE, %d children, %.2fs wall left to wait at DCE, %.2f idle slot-seconds in the graph\n"
          !warm_queued !warm_at_drain !warm_children
          (Unix.gettimeofday () -. t0) !idle_slot_seconds
    in
    let digest_of_string s = Digest.to_hex (Digest.string s) in
    (* Memoised for the run: a unit's key digests its dependencies'
       .cmi files, so a popular interface was read and hashed once
       per dependent -- on the big target, thousands of times for
       the same few hundred files. Nothing the driver digests moves
       under it: the .cmi phase finished before it started, and the
       vendored sources are read-only inputs. *)
    let file_digests = Hashtbl.create 512 in
    (* Digests the driver already computed this run, when it hands
       them over (--digests, a TSV of path and sha256 that
       scripts/project_cmi.py writes beside its JSON). Building the
       unit specs used to re-read and re-hash every source and .cmi
       -- 14.5MB on the big target, about 0.05s of the parent's
       0.06s specs phase -- for answers the .cmi phase was holding.
       The file is a driver contract like --deps: compile.sh
       regenerates it in the same run, before this process starts,
       and the frontend cache key already trusts the same digests
       the same way. A path the file does not name, or a line that
       does not spell a sha256, falls back to hashing the file, so
       a stale or partial file costs time on the paths it misses
       rather than correctness there; a path it names wrongly is
       the driver's word, exactly as a wrong deps edge is. *)
    (match !digests_file with
     | Some f when Sys.file_exists f ->
         (try
            let ic = open_in f in
            (try
               while true do
                 match String.split_on_char '\t' (input_line ic) with
                 | [ path; digest ]
                   when String.length digest = 64 ->
                     Hashtbl.replace file_digests path digest
                 | _ -> ()
               done
             with End_of_file -> ());
            close_in ic
          with _ -> ())
     | _ -> ());
    let file_digest f =
      match Hashtbl.find_opt file_digests f with
      | Some d -> d
      | None ->
          let d = try Digest.to_hex (Digest.file f) with _ -> "missing" in
          Hashtbl.add file_digests f d;
          d
    in
    (* Everything that changes generation without changing a source:
       this binary, the backend exits, the function-size gate, and
       the stock library the .cmi files come from. *)
    let flags_key =
      String.concat "\n"
        [ file_digest Sys.executable_name; Config.version;
          Config.standard_library;
          (* The stock interfaces on disk, by their hub: single
             typing keys .cmi files on this string, and a stock
             library swapped without a version change moves
             stdlib.cmi if it moves anything a unit can read. *)
          file_digest (Filename.concat Config.standard_library "stdlib.cmi");
          String.concat "," !exits_enabled;
          Option.value (Sys.getenv_opt "OCAML_SA_FN_LIMIT") ~default:"";
          String.concat ":" user_includes;
          (match library_cmi with
           | Some d when Sys.file_exists d ->
               String.concat "\n"
                 (List.map
                    (fun f -> f ^ " " ^ file_digest (Filename.concat d f))
                    (List.sort compare (Array.to_list (Sys.readdir d))))
           | _ -> "-") ]
    in
    (* Read whole with Unix into a reused buffer and decode from
       the bytes, the shape bin/dce.ml's summary reader landed on:
       on the big target's steady edit the parent reads 261 unit
       fragments back, and Marshal.from_channel over a fresh
       open_in_bin a file was 0.22-0.27s of its user-units CPU,
       ahead of specs and validity together. The header length is
       checked against the file's size before decoding, because
       the reused buffer still holds the previous fragment past a
       torn file's end and the decoder would otherwise read into
       a neighbour's facts; a torn or missing entry is a miss and
       a recompute, exactly as before. *)
    let cache_read_buf = ref (Bytes.create 65536) in
    let cache_read name =
      match cache_dir with
      | None -> None
      | Some d -> (
          try
            let fd =
              Unix.openfile (Filename.concat d name) [ Unix.O_RDONLY ] 0
            in
            Fun.protect
              ~finally:(fun () -> Unix.close fd)
              (fun () ->
                let size = (Unix.fstat fd).Unix.st_size in
                if size < Marshal.header_size then None
                else begin
                  if Bytes.length !cache_read_buf < size then
                    cache_read_buf := Bytes.create size;
                  let rec fill off =
                    if off < size then begin
                      let r =
                        Unix.read fd !cache_read_buf off (size - off)
                      in
                      if r = 0 then failwith "short unit cache entry";
                      fill (off + r)
                    end
                  in
                  fill 0;
                  if
                    Marshal.header_size
                    + Marshal.data_size !cache_read_buf 0
                    <> size
                  then None
                  else Some (Marshal.from_bytes !cache_read_buf 0)
                end)
          with _ -> None)
    in
    let cache_write name v =
      match cache_dir with
      | None -> ()
      | Some d ->
          let f = Filename.concat d name in
          let tmp = Printf.sprintf "%s.tmp%d" f (Unix.getpid ()) in
          let oc = open_out_bin tmp in
          Marshal.to_channel oc v [];
          close_out oc;
          Sys.rename tmp f
    in
    (* The runtime and the vendored units, cached as a bundle keyed
       by the set. They are a second and a half of type-checking and
       a few seconds of generation, their bodies may consult each
       other's tables beyond the declared dependencies, and a user
       edit almost never moves the set, so one entry is the honest
       shape and per-unit entries would buy little for real risk.
       Fragments inside the bundle are still per unit, which is what
       lets the driver drop a unit the exact scan did not need. *)
    let bundle_stats = ref "no bundle" in
    (* ---- the bundle as a job, not a serial segment ----

       On a bundle miss the parent used to sit in waitpid for about
       2.2s of ococ's cold build while one core worked and the rest
       of the budget idled, and nothing in that wait was load-bearing:
       user type-checking reads stock and project .cmi files and
       never touches the bundle, which only generation and cache
       validation consult. So a miss now returns a handle with the
       child still running, and the scheduler in [run_user_single]
       spends the remaining slots on type-checking. The child keeps
       a job slot while it runs (muse's ruling, and the honest
       budget: jobs is what the build may spend, not what the user
       phase alone may spend), so jobs=1 has nothing to overlap with
       and stays serial, as do bundle hits, which are a cache read,
       and the old no-cmi-dir path.

       What crosses to a worker that forked too early to inherit the
       bundle is the tables alone. Measured on ococ's bundle before
       any of this was written: 13.6MB of fragments, almost all SA
       text, against 174KB of tables that marshal in about 0.7ms and
       read back in 0.6ms. The alternative shape -- splitting typing
       from generation into separate nodes -- would have had to move
       a Typedtree between them or type-check twice, and typing is
       the expensive half; a table is not a discussion in that
       league. The child writes the tables to a temporary file by
       rename, so the file existing means the tables are whole, and
       the taken keys need no channel at all: they are the sanitized
       runtime name and the vendored order, known before the fork,
       and the join checks the fragments agree.

       OCAML_SA_NO_BUNDLE_OVERLAP=1 joins in [gen_bundle] exactly as
       the old driver did, so an A/B runs one binary against itself. *)
    let bundle_tables_of fragments =
      List.map (fun fr -> (fr.uf_name, fr.uf_table)) fragments
    in
    let bundle_load_fragments job =
      match job.bj_fragments with
      | Some fragments -> fragments
      | None ->
          let fragments =
            match job.bj_result with
            | Some f ->
                let ic = open_in_bin f in
                let fragments : unit_fragment list = Marshal.from_channel ic in
                close_in ic;
                (try Sys.remove f with _ -> ());
                fragments
            | None -> (
                match (cache_read job.bj_key : unit_fragment list option) with
                | Some fragments -> fragments
                | None ->
                    Printf.eprintf
                      "ocaml-sa: the bundle worker finished but its cache \
                       entry would not read back\n";
                    exit 1)
          in
          job.bj_fragments <- Some fragments;
          fragments
    in
    (* One poll of the child. [Failed] is the caller's to act on,
       because the scheduler has workers in flight to kill before it
       exits and a serial join has nobody. *)
    let bundle_poll job =
      match job.bj_status with
      | Some (Unix.WEXITED 0) -> `Ready
      | Some _ -> `Failed
      | None -> (
          match Unix.waitpid [ Unix.WNOHANG ] job.bj_pid with
          | 0, _ -> `Running
          | _, status ->
              job.bj_status <- Some status;
              if status = Unix.WEXITED 0 then `Ready else `Failed
          | exception Unix.Unix_error (Unix.ECHILD, _, _) ->
              (* A bare [Unix.wait] in the unpooled scheduler may have
                 reaped it first; that path records the status
                 itself, so arriving here with none recorded means
                 the child is gone in a way nobody can account for. *)
              job.bj_status <- Some (Unix.WEXITED 1);
              `Failed)
    in
    let bundle_wait job =
      (match job.bj_status with
       | Some _ -> ()
       | None -> (
           try
             let _, status = Unix.waitpid [] job.bj_pid in
             job.bj_status <- Some status
           with Unix.Unix_error (Unix.ECHILD, _, _) ->
             if job.bj_status = None then
               job.bj_status <- Some (Unix.WEXITED 1)));
      job.bj_status = Some (Unix.WEXITED 0)
    in
    let bundle_join job =
      if bundle_wait job then bundle_load_fragments job else exit 1
    in
    let gen_bundle vendored =
      let sources =
        let files = ref [] in
        let add_dir d =
          match d with
          | None -> ()
          | Some d ->
              if Sys.file_exists d then
                Array.iter
                  (fun f ->
                    if Filename.check_suffix f ".ml"
                       || Filename.check_suffix f ".mli"
                       || Filename.check_suffix f ".cmi"
                    then files := Filename.concat d f :: !files)
                  (Sys.readdir d)
        in
        add_dir (vendored_dir ());
        (match libraries_dir () with
         | Some d ->
             add_dir (Some d);
             List.iter
               (fun sub -> add_dir (Some (Filename.concat d sub)))
               [ "notty"; "uutf" ]
         | None -> ());
        add_dir library_cmi;
        String.concat "\n"
          (List.map (fun f -> f ^ " " ^ file_digest f) (List.sort compare !files))
      in
      let key =
        "bundle-"
        ^ digest_of_string
            (flags_key ^ "\n" ^ String.concat "," (vendored_order vendored) ^ "\n" ^ sources)
        ^ ".unit"
      in
      match (cache_read key : unit_fragment list option) with
      | Some fragments ->
          bundle_stats := "bundle hit";
          `Ready fragments
      | None ->
          bundle_stats := "bundle miss";
          let compute () =
          vendored_included := vendored;
          install_unit_modules [];
          (* Vendored first, runtime second, as the old driver had
             it: type-checking CamlinternalFormatBasics after the
             runtime has loaded the stock Int64 makes compiler-libs
             report inconsistent assumptions over the interface it
             just wrote. Generation still puts the runtime first. *)
          let checked = typecheck_vendored vendored in
          let runtime = typecheck_runtime () in
          let stdlib_units =
            List.map (fun m -> (m, List.assoc m checked))
              (vendored_order vendored)
          in
          let fragments =
            gen_group
              ((make_ctx (sanitize runtime_unit_name), fst runtime, false,
                snd runtime)
               :: List.map
                    (fun (m, st) -> (make_ctx (sanitize m), m, true, st))
                    stdlib_units)
          in
          fragments
          in
          if !cmi_dir = None then begin
            let fragments = compute () in
            cache_write key fragments;
            `Ready fragments
          end
          else begin
            (* Single typing asks the parent never to type-check
               anything. A .cmi records real identifier stamps and
               compiler-libs has no way to rewind the stamp counter
               (Ident.reinit does not touch it, probed), so a unit
               checked after the bundle would write different .cmi
               bytes from the same unit checked on a bundle hit --
               and a body-only edit, whose whole promise is that
               the .cmi does not move, would rebuild every
               downstream unit whenever the bundle's cache state
               had changed since the last build. Forking the bundle
               keeps the parent's counter where the process started,
               and every unit worker then forks from the same place:
               stamps become a function of the unit and the .cmi
               files it reads, which is what a fresh ocamlc process
               gave the old pipeline for free. *)
            let result_file =
              match cache_dir with
              | Some _ -> None
              | None -> Some (Filename.temp_file "ocaml_sa_bundle" ".marshal")
            in
            let overlap =
              jobs >= 2 && not (env_on "OCAML_SA_NO_BUNDLE_OVERLAP")
            in
            let tables_file =
              if not overlap then ""
              else begin
                let f =
                  Filename.temp_file "ocaml_sa_bundle_tables" ".marshal"
                in
                (* The name is ours; the file must not exist until
                   the child's rename puts the whole tables there. *)
                Sys.remove f;
                f
              end
            in
            let started = Unix.gettimeofday () in
            flush stderr;
            match Unix.fork () with
            | 0 ->
                timing_clear ();
                profile_start ();
                (* The bundle child is a worker too -- one bundle,
                   then exit -- so it gets the worker's heap setting
                   rather than the parent's, which docs/WORKER-POOL.md
                   left on the table. *)
                (match Sys.getenv_opt "OCAML_SA_WORKER_SPACE_OVERHEAD" with
                 | Some v -> (
                     match int_of_string_opt v with
                     | Some n -> Gc.set { (Gc.get ()) with Gc.space_overhead = n }
                     | None -> ())
                 | None ->
                     if Sys.getenv_opt "OCAMLRUNPARAM" = None then
                       Gc.set { (Gc.get ()) with Gc.space_overhead = 1000 });
                if timing_on then
                  at_exit (fun () ->
                      let st = Gc.quick_stat () in
                      Printf.eprintf
                        "ocaml-sa: timing: bundle child CPU %.2fs in %d major collections, heap %.0fMiB\n"
                        (Sys.time ()) st.Gc.major_collections
                        (float st.Gc.top_heap_words *. 8. /. 1048576.);
                      Hashtbl.iter
                        (fun l (t, w, n) ->
                          Printf.eprintf
                            "ocaml-sa: timing: bundle stage %-24s %8.3fs cpu %8.3fs wall  (%d calls)\n"
                            l !t !w !n)
                        timing_tbl;
                      sub_report "bundle");
                (try
                   let fragments = compute () in
                   if tables_file <> "" then begin
                     let tmp =
                       Printf.sprintf "%s.tmp%d" tables_file (Unix.getpid ())
                     in
                     let oc = open_out_bin tmp in
                     Marshal.to_channel oc (bundle_tables_of fragments) [];
                     close_out oc;
                     Sys.rename tmp tables_file
                   end;
                   (match result_file with
                    | Some f ->
                        let oc = open_out_bin f in
                        Marshal.to_channel oc fragments [];
                        close_out oc
                    | None -> cache_write key fragments);
                   exit 0
                 with
                 | Unsupported (loc, msg) ->
                     let pos = loc.Location.loc_start in
                     Printf.eprintf "%s:%d:%d: ocaml-sa: unsupported: %s\n"
                       pos.Lexing.pos_fname pos.Lexing.pos_lnum
                       (pos.Lexing.pos_cnum - pos.Lexing.pos_bol + 1) msg;
                     exit 1
                 | exn ->
                     Location.report_exception Format.err_formatter exn;
                     exit 1)
            | pid ->
                let job =
                  { bj_pid = pid; bj_key = key; bj_result = result_file;
                    bj_tables_file = tables_file; bj_started = started;
                    bj_status = None; bj_fragments = None }
                in
                if overlap then `Running job
                else `Ready (bundle_join job)
          end
    in
    (* Does a cached fragment still describe this program? Its own
       source is in the cache key; this checks the rest of what its
       generation read -- every unit table it consulted, by digest,
       and every vendored-membership answer it got. A neighbour
       whose body changed but whose table did not (the ordinary
       edit) therefore costs its dependents nothing, while a table
       that really moved, a slot renumbered inside the neighbour
       included, refuses the hit. *)
    (* Table digests memoised on the table itself, by physical
       identity: every fragment that consulted List was marshalling
       and hashing List's table again to check its cache entry.
       The same table object reaches every consulter -- bundle and
       finished units hand out the one they hold -- and a different
       object under the same name misses and recomputes, so an
       attempt against a different vendored set cannot read the
       previous attempt's answer. *)
    let table_digest_memo = Hashtbl.create 256 in
    let table_digest name t =
      match Hashtbl.find_opt table_digest_memo name with
      | Some (t', d) when t' == t -> d
      | _ ->
          let d = digest_of_string (Marshal.to_string t []) in
          Hashtbl.replace table_digest_memo name (t, d);
          d
    in
    let fragment_valid ~tables fr =
      let digest name =
        if name = fr.uf_name && not (Hashtbl.mem tables name) then
          Some (table_digest name fr.uf_table)
        else
          Option.map (table_digest name) (Hashtbl.find_opt tables name)
      in
      List.for_all (fun (n, d) -> digest n = d) fr.uf_consulted
      && List.for_all
           (fun (m, r) -> List.mem m !vendored_included = r)
           fr.uf_vqueries
    in
    let stats_hits = ref 0 and stats_compiled = ref 0 in
    let project_build candidate0 cmi_of =
      (* One pass over the user units against a vendored set. Units
         run when their .cmi imports are done, in forked workers
         when there is more than one job: a worker type-checks its
         own unit, so identifier stamps never leave the process
         that minted them, and the tables it consults arrived by
         fork as plain data. Cache hits are checked in the parent
         as units become ready, because only then are the tables a
         hit has to match actually known. *)
      (* The .cmi index lives across vendored attempts and across
         builds: entry name to the key it was checked under and the
         digest of the file that check wrote. A wider-bundle retry
         keeps every .cmi the narrow pass already produced, which
         is most of why the retry is cheap. *)
      let cmi_index = Hashtbl.create 512 in
      let cmi_compiled = ref 0 and cmi_cached = ref 0 in
      let cmi_index_path =
        Option.map (fun d -> Filename.concat d ".cmi-cache.marshal") !cmi_dir
      in
      (match cmi_index_path with
       | Some f when Sys.file_exists f && not (env_on "OCAML_SA_NO_CACHE") ->
           (try
              let ic = open_in_bin f in
              let entries : (string * (string * string)) list =
                Marshal.from_channel ic
              in
              close_in ic;
              List.iter
                (fun (k, v) -> Hashtbl.replace cmi_index k v)
                entries
            with _ -> ())
       | _ -> ());
      let save_cmi_index () =
        match cmi_index_path with
        | None -> ()
        | Some f ->
            let tmp = Printf.sprintf "%s.tmp%d" f (Unix.getpid ()) in
            let oc = open_out_bin tmp in
            Marshal.to_channel oc
              (Hashtbl.fold (fun k v acc -> (k, v) :: acc) cmi_index [])
              [];
            close_out oc;
            Sys.rename tmp f
      in
      let run_user vendored bundle =
        vendored_included := vendored;
        let bundle_tables =
          List.map (fun fr -> (fr.uf_name, fr.uf_table)) bundle
        in
        let taken = List.map (fun fr -> fr.uf_key) bundle in
        (* Implementation dependencies, from ocamldep through
           project_cmi.py when compile.sh drives, because .cmi
           imports only record what an interface loaded. Without a
           deps file a unit depends on everything before it, which
           is correct and serial, and the cache still works. *)
        let deps_map =
          match !deps_file with
          | Some f when Sys.file_exists f ->
              let ic = open_in f in
              let tbl = Hashtbl.create 512 in
              (try
                 while true do
                   let line = input_line ic in
                   match String.index_opt line ':' with
                   | Some i ->
                       Hashtbl.replace tbl (String.sub line 0 i)
                         (List.filter (fun x -> x <> "")
                            (String.split_on_char ' '
                               (String.sub line (i + 1)
                                  (String.length line - i - 1))))
                   | None -> ()
                 done
               with End_of_file -> ());
              close_in ic; Some tbl
          | _ -> None
        in
        (* Name lookups are hash tables, not assoc lists: building
           the specs used to walk the 262-name list once per
           dependency edge, and checking a cache hit walked the
           table list once per consulted table, which together were
           a visible slice of the parent's CPU on an edit build --
           the serial part every incremental build pays. *)
        let user_name_set = Hashtbl.create 512 in
        List.iter (fun n -> Hashtbl.replace user_name_set n ()) user_names;
        let cmi_of_tbl = Hashtbl.create 512 in
        List.iter (fun (i, v) -> Hashtbl.replace cmi_of_tbl i v) cmi_of;
        let cmi_by_name = Hashtbl.create 512 in
        List.iter2
          (fun input name ->
            Hashtbl.replace cmi_by_name name
              (fst (Hashtbl.find cmi_of_tbl input)))
          inputs user_names;
        let user_names_arr = Array.of_list user_names in
        let specs =
          time_it "user:specs" (fun () -> List.mapi
            (fun i input ->
              let name = user_names_arr.(i) in
              let cmi, _imports = Hashtbl.find cmi_of_tbl input in
              let deps =
                match deps_map with
                | Some m ->
                    List.filter
                      (fun d -> d <> name && Hashtbl.mem user_name_set d)
                      (Option.value (Hashtbl.find_opt m name) ~default:[])
                | None ->
                    List.filteri (fun j _ -> j < i) user_names
              in
              let mli = Filename.remove_extension input ^ ".mli" in
              let key1 =
                digest_of_string
                  (String.concat "\n"
                     [ flags_key; input; file_digest input; cmi;
                       file_digest cmi;
                       (if Sys.file_exists mli then file_digest mli else "-");
                       (* The dependencies' .cmi files, because this
                          unit's own .cmi does not record them when
                          an interface hides the body: Config's
                          interface can move under Stream without
                          Stream's .cmi or source moving at all. *)
                       String.concat "\n"
                         (List.map
                            (fun d ->
                              d ^ " "
                              ^ file_digest (Hashtbl.find cmi_by_name d))
                            (List.sort compare deps)) ])
              in
              (input, name, fresh_key taken name, deps, key1))
            inputs)
        in
        let done_tbl = Hashtbl.create 512 in
        (* Every table finished so far, bundle first. A cache hit is
           checked against this rather than a per-unit bundle-plus-
           deps list: a consulted name that is neither bundle nor a
           dependency was absent when the fragment was generated, so
           finding it here now can only refuse a hit the list would
           have taken, never take one it would have refused. *)
        let tables_tbl = Hashtbl.create 512 in
        List.iter
          (fun (n, t) -> Hashtbl.replace tables_tbl n t)
          bundle_tables;
        let tables_for deps =
          bundle_tables
          @ List.filter_map
              (fun d ->
                Option.map
                  (fun (fr, _) -> (d, fr.uf_table))
                  (Hashtbl.find_opt done_tbl d))
              deps
        in
        let generate (input, name, key, deps, _) =
          install_unit_modules (tables_for deps);
          let structure =
            typecheck ~phase:"user" ~includes:user_includes ~unit:name input
          in
          let referenced = referenced_vendored [ structure ] in
          let ctx = make_ctx key in
          let fr =
            match gen_group [ (ctx, name, false, structure) ] with
            | [ fr ] -> fr
            | _ -> assert false
          in
          (fr, referenced)
        in
        let cache_name (_, _, key, _, key1) = key ^ "-" ^ key1 ^ ".unit" in
        let try_cache spec =
          match time_it "user:cache-read" (fun () ->
                  (cache_read (cache_name spec)
                   : (unit_fragment * string list) option)) with
          | Some (fr, referenced)
            when time_it "user:valid" (fun () ->
                   fragment_valid ~tables:tables_tbl fr) ->
              Some (fr, referenced)
          | _ -> None
        in
        (* Adjacency scheduling, as in the .cmi phase: a unit is
           ready when its last dependency finishes, a cache hit is
           answered inline however many workers are busy (the old
           sweep made hits queue behind compiles for a worker slot,
           then rescanned every pending unit to find the next ready
           one), and a compile starts when a slot is free. *)
        let spec_by_name = Hashtbl.create 512 in
        List.iter
          (fun ((_, name, _, _, _) as spec) ->
            Hashtbl.replace spec_by_name name spec)
          specs;
        let dependents = Hashtbl.create 512 in
        let remaining = Hashtbl.create 512 in
        List.iter
          (fun (_, name, _, deps, _) ->
            Hashtbl.replace remaining name (List.length deps);
            List.iter
              (fun d ->
                Hashtbl.replace dependents d
                  (name
                   :: Option.value (Hashtbl.find_opt dependents d)
                        ~default:[]))
              deps)
          specs;
        let ready =
          ref
            (List.filter
               (fun (_, name, _, _, _) -> Hashtbl.find remaining name = 0)
               specs)
        in
        let queued = ref [] in
        let running = ref [] in
        let ndone = ref 0 in
        let finish spec result =
          let _, name, _, _, _ = spec in
          warm_fragment (fst result);
          Hashtbl.add done_tbl name result;
          Hashtbl.replace tables_tbl name (fst result).uf_table;
          incr ndone;
          List.iter
            (fun g ->
              let r = Hashtbl.find remaining g - 1 in
              Hashtbl.replace remaining g r;
              if r = 0 then
                ready := Hashtbl.find spec_by_name g :: !ready)
            (Option.value (Hashtbl.find_opt dependents name) ~default:[])
        in
        let failed = ref false in
        let start_worker spec =
          (* The worker writes the unit cache itself and the parent
             reads the entry back: the old shape marshalled the
             fragment to a temp file in the worker, read it in the
             parent, and marshalled it again into the cache, so a
             cold build paid two serialisations of every unit's
             text in the parent. Without a cache directory the temp
             file is still the way back. *)
          let result_file =
            match cache_dir with
            | Some _ -> None
            | None -> Some (Filename.temp_file "ocaml_sa_unit" ".marshal")
          in
          flush stderr;
          match Unix.fork () with
          | 0 ->
              (* The worker. Diagnostics keep the shape the serial
                 driver prints, because a type error in a worker is
                 still the user's type error. *)
              (try
                 let result = generate spec in
                 (match result_file with
                  | Some f ->
                      let oc = open_out_bin f in
                      Marshal.to_channel oc result [];
                      close_out oc
                  | None -> cache_write (cache_name spec) result);
                 exit 0
               with
               | Unsupported (loc, msg) ->
                   let pos = loc.Location.loc_start in
                   Printf.eprintf "%s:%d:%d: ocaml-sa: unsupported: %s\n"
                     (if pos.Lexing.pos_fname = "" then
                        let input, _, _, _, _ = spec in input
                      else pos.Lexing.pos_fname)
                     pos.Lexing.pos_lnum
                     (pos.Lexing.pos_cnum - pos.Lexing.pos_bol + 1)
                     msg;
                   exit 1
               | exn ->
                   Location.report_exception Format.err_formatter exn;
                   exit 1)
          | pid -> running := (pid, spec, result_file) :: !running
        in
        while (!ndone < List.length specs || !running <> [])
              && not !failed do
          let rec drain_ready () =
            match !ready with
            | [] -> ()
            | spec :: rest ->
                ready := rest;
                (match try_cache spec with
                 | Some result -> incr stats_hits; finish spec result
                 | None ->
                     incr stats_compiled;
                     if jobs <= 1 then begin
                       let result = generate spec in
                       cache_write (cache_name spec) result;
                       finish spec result
                     end
                     else if List.length !running < jobs then
                       start_worker spec
                     else queued := spec :: !queued);
                drain_ready ()
          in
          drain_ready ();
          while !queued <> [] && List.length !running < jobs do
            match !queued with
            | spec :: rest -> queued := rest; start_worker spec
            | [] -> ()
          done;
          warm_free := jobs - List.length !running;
          warm_poll ();
          if !running <> [] then begin
            let pid, status = Unix.wait () in
            (* A DCE warmer may be the child that finished; it is
               not a unit, and the loop simply comes round again. *)
            ignore (warm_reaped pid);
            warm_poll ();
            let mine, others =
              List.partition (fun (p, _, _) -> p = pid) !running
            in
            running := others;
            List.iter
              (fun (_, spec, result_file) ->
                match status with
                | Unix.WEXITED 0 -> (
                    let result =
                      match result_file with
                      | Some f ->
                          let ic = open_in_bin f in
                          let r : unit_fragment * string list =
                            Marshal.from_channel ic
                          in
                          close_in ic;
                          (try Sys.remove f with _ -> ());
                          Some r
                      | None ->
                          (cache_read (cache_name spec)
                           : (unit_fragment * string list) option)
                    in
                    match result with
                    | Some result -> finish spec result
                    | None ->
                        (* The worker computed it and the cache
                           would not take it; compute it here rather
                           than fail a build for a cache directory. *)
                        finish spec (generate spec))
                | _ ->
                    Option.iter
                      (fun f -> try Sys.remove f with _ -> ())
                      result_file;
                    failed := true)
              mine
          end
          else if !ndone < List.length specs && not !failed then begin
            (* Nothing running and nothing ready: the .cmi imports
               say there is a cycle ocamldep did not, or a dependency
               is missing from the inputs. Name the units rather
               than hang. *)
            Printf.eprintf
              "ocaml-sa: units %s never became ready (their .cmi \
               imports name each other or a unit that is not an \
               input)\n"
              (String.concat ", "
                 (List.filter
                    (fun n -> not (Hashtbl.mem done_tbl n))
                    user_names));
            failed := true
          end
        done;
        if !failed then begin
          List.iter
            (fun (pid, _, _) -> try Unix.kill pid Sys.sigkill with _ -> ())
            !running;
          exit 1
        end;
        List.map (fun name -> Hashtbl.find done_tbl name) user_names
      in
      (* ---------- single typing: one graph, one check a unit ---------- *)

      (* Interfaces and implementations on one graph, and the worker
         that checks a unit for its Typedtree writes the unit's .cmi
         in the same breath. This replaces two phases that each
         type-checked every unit -- stock ocamlc for the .cmi,
         because a .cmi holds no Typedtree, then this driver for the
         Typedtree, throwing its own .cmi into /tmp. What the .cmi
         phase knew has to live here now, and most of it is the
         cache: a unit's .cmi key is its source plus the digests of
         the .cmi files it reads, locations never go into a .cmi, and
         a body-only edit therefore recompiles to the same .cmi
         bytes and stops at the edited unit, exactly as it did when
         scripts/project_cmi.py owned that argument.

         Two things make the bytes reproducible. The parent never
         type-checks (the bundle forks too), so every worker starts
         from the stamp counter the process started with; and every
         worker forks, a serial build included, because a unit
         checked in the parent after its neighbours would carry
         their stamps into its .cmi. The bytes are not stock
         ocamlc's -- the two processes mint different stamps before
         they reach the unit, and nothing normalises that away -- but
         they are stable for a given frontend binary, stock ocamlc
         reads them happily, and the frontend binary's digest is in
         every key, so a new binary rechecks rather than mixing. *)
      let run_user_single vendored bundle =
        let dir = match !cmi_dir with Some d -> d | None -> assert false in
        vendored_included := vendored;
        let mods_tbl, mlis_tbl = Lazy.force deps_data in
        with_section "parent:preload" (fun () ->
            time_it "parent:preload" (fun () ->
                preload_stock ~includes:user_includes
                  ~shadowed:(shadowed
                             @ Hashtbl.fold (fun n _ acc -> n :: acc)
                                 mlis_tbl [])));
        (* The bundle may still be running. Its tables arrive in a
           ref the scheduler fills at the join -- a forkserver's copy
           of that ref is its own, which is why the server also knows
           the tables file and loads it once itself -- and its keys
           are known already, because the bundle's contexts are the
           sanitized runtime name and the vendored order and nothing
           the child computes can move them. The join checks that
           claim against the fragments rather than trusting it. *)
        let bundle_job =
          match bundle with `Ready _ -> None | `Running job -> Some job
        in
        let bundle_tables =
          ref
            (match bundle with
             | `Ready fragments -> bundle_tables_of fragments
             | `Running _ -> [])
        in
        let bundle_ready = ref (bundle_job = None) in
        let bundle_tables_file =
          Option.map (fun job -> job.bj_tables_file) bundle_job
        in
        let load_bundle_tables () =
          match bundle_tables_file with
          | Some f when !bundle_tables = [] && Sys.file_exists f ->
              let ic = open_in_bin f in
              let tables : (string * module_runtime) list =
                Marshal.from_channel ic
              in
              close_in ic;
              bundle_tables := tables
          | _ -> ()
        in
        let taken =
          match bundle with
          | `Ready fragments -> List.map (fun fr -> fr.uf_key) fragments
          | `Running _ ->
              sanitize runtime_unit_name
              :: List.map sanitize (vendored_order vendored)
        in
        let user_name_set = Hashtbl.create 512 in
        List.iter (fun n -> Hashtbl.replace user_name_set n ()) user_names;
        let input_of = Hashtbl.create 512 in
        List.iter2
          (fun input name -> Hashtbl.replace input_of name input)
          inputs user_names;
        let base_of name =
          match Hashtbl.find_opt input_of name with
          | Some input -> Filename.remove_extension (Filename.basename input)
          | None ->
              let path, _ = Hashtbl.find mlis_tbl name in
              Filename.remove_extension (Filename.basename path)
        in
        let cmi_path name = Filename.concat dir (base_of name ^ ".cmi") in
        let fresh_digest f =
          try Digest.to_hex (Digest.file f) with _ -> "missing"
        in
        (* Nodes are strings, I:Name for an interface and M:Name for
           an implementation, because the scheduler only ever asks
           who waits for whom. An interface waits for the .cmi files
           it reads, whoever produces them. An implementation waits
           for its own interface, for the implementations whose
           tables its generation may consult (ocamldep's names for
           body and interface together, as before), and for any lone
           interface it names. *)
        let producer_names names =
          List.filter
            (fun m -> Hashtbl.mem user_name_set m || Hashtbl.mem mlis_tbl m)
            names
        in
        let iface_names =
          Hashtbl.fold (fun n _ acc -> n :: acc) mlis_tbl []
        in
        let nodes =
          List.map (fun n -> "I:" ^ n) iface_names
          @ List.map (fun n -> "M:" ^ n) user_names
        in
        let impl_deps name =
          List.filter
            (fun d -> d <> name && Hashtbl.mem user_name_set d)
            (Option.value (Hashtbl.find_opt mods_tbl name) ~default:[])
        in
        let node_deps node =
          let name = String.sub node 2 (String.length node - 2) in
          if node.[0] = 'I' then
            let _, deps = Hashtbl.find mlis_tbl name in
            List.filter_map
              (fun m ->
                if m = name then None
                else if Hashtbl.mem mlis_tbl m then Some ("I:" ^ m)
                else if Hashtbl.mem user_name_set m then Some ("M:" ^ m)
                else None)
              deps
          else
            (if Hashtbl.mem mlis_tbl name then [ "I:" ^ name ] else [])
            @ List.map (fun d -> "M:" ^ d) (impl_deps name)
            @ List.filter_map
                (fun m ->
                  if m <> name && not (Hashtbl.mem user_name_set m)
                     && Hashtbl.mem mlis_tbl m
                  then Some ("I:" ^ m)
                  else None)
                (Option.value (Hashtbl.find_opt mods_tbl name) ~default:[])
        in
        (* The imports a canonical .cmi records: the stock universe
           the parent preloaded, which is the same for every worker
           because the parent loads it once and never loads a
           project .cmi, and the node's transitive dependencies in
           the graph. The transitive set rather than the direct one
           is what a forkserver preloads, because the checker looks
           inside a transitive dependency whenever a type leads it
           there, and it is also what makes the kept list a function
           of the graph alone. An implementation with an interface
           names itself here through its own I node; the worker
           preloads that .cmi and leaves its bytes to the interface
           task that wrote them. *)
        let stock_names =
          Misc.Stdlib.String.Set.elements (Env.used_persistent ())
        in
        (* What the server actually loads is only the direct set.
           The checker averages about five project loads a unit on
           ococ, close to its direct degree and far from the 27
           transitive names, and loading the transitive set grew
           the server heap to 80MiB for the worker's major GC to
           sweep. The kept list still names the transitive set,
           because a direct dependency's canonical .cmi already
           records its own transitive imports, so every kept name
           is in the union the check recorded. *)
        let direct_names node =
          node_deps node
          |> List.map (fun d -> String.sub d 2 (String.length d - 2))
          |> List.sort_uniq compare
        in
        (* Only the hot dependencies earn a place in a server's
           cache. The first version cached every direct dependency
           and lost money: the server heap grew from 40 to 70MiB,
           every worker inherited some twenty megabytes of live
           Env cache for its major GC to sweep, and worker CPU rose
           about 4s while the preload itself cost only 1.1s. The
           duplicate work is concentrated, though -- on ococ the 43
           units with eight or more dependents carry most of the
           repeated .cmi bytes -- so the server keeps those and the
           worker loads the rest itself, exactly as it did before.
           Even the hottest threshold tried still lost to the GC
           sweeping the inherited cache, which is why the cache is
           opt-in; docs/CMI-REPRO.md has the table.
           OCAML_SA_CMI_HOT moves the threshold for a machine or a
           graph where the balance differs. *)
        let dependent_count = Hashtbl.create 512 in
        List.iter
          (fun node ->
            List.iter
              (fun n ->
                Hashtbl.replace dependent_count n
                  (1
                   + Option.value (Hashtbl.find_opt dependent_count n)
                       ~default:0))
              (direct_names node))
          nodes;
        let hot_threshold =
          match Sys.getenv_opt "OCAML_SA_CMI_HOT" with
          | Some v -> Option.value (int_of_string_opt v) ~default:8
          | None -> 8
        in
        let hot_names node =
          List.filter
            (fun n ->
              Option.value (Hashtbl.find_opt dependent_count n) ~default:0
              >= hot_threshold)
            (direct_names node)
        in
        let transitive_tbl = Hashtbl.create 512 in
        let transitive_names node =
          match Hashtbl.find_opt transitive_tbl node with
          | Some names -> names
          | None ->
              let seen = Hashtbl.create 64 in
              let rec visit n =
                List.iter
                  (fun d ->
                    if not (Hashtbl.mem seen d) then begin
                      Hashtbl.replace seen d ();
                      visit d
                    end)
                  (node_deps n)
              in
              visit node;
              let names =
                Hashtbl.fold
                  (fun d () acc ->
                    let n = String.sub d 2 (String.length d - 2) in
                    if List.mem n acc then acc else n :: acc)
                  seen []
                |> List.sort compare
              in
              Hashtbl.replace transitive_tbl node names;
              names
        in
        let sizes = Hashtbl.create 512 in
        List.iter
          (fun node ->
            let name = String.sub node 2 (String.length node - 2) in
            let path =
              if node.[0] = 'I' then fst (Hashtbl.find mlis_tbl name)
              else Hashtbl.find input_of name
            in
            Hashtbl.replace sizes node
              (try (Unix.stat path).Unix.st_size with _ -> 0))
          nodes;
        let size_of node = Hashtbl.find sizes node in
        let done_tbl = Hashtbl.create 512 in
        let cmi_digests = Hashtbl.create 512 in
        let tables_tbl = Hashtbl.create 512 in
        List.iter
          (fun (n, t) -> Hashtbl.replace tables_tbl n t)
          !bundle_tables;
        (* Only the direct dependencies' tables travel with a task.
           The bundle's tables are the same for every unit in the
           pass, and a forkserver forked before the scheduling starts
           already holds them by inheritance; sending them again a
           task would be 89KB of Marshal a unit on the big target
           against 9KB average for the dependencies themselves
           (2.4MB for all 262 tasks, measured on the ococ cache,
           about 0.03s of Marshal both ways). *)
        let dep_tables_for deps =
          List.filter_map
            (fun d ->
              Option.map
                (fun (fr, _) -> (d, fr.uf_table))
                (Hashtbl.find_opt done_tbl d))
            deps
        in
        let dep_cmi_part names =
          String.concat "\n"
            (List.map
               (fun n -> n ^ " " ^ Hashtbl.find cmi_digests n)
               (List.sort compare names))
        in
        (* A .cmi cache hit is an index entry whose key matches and
           whose file still hashes to the recorded digest, which is
           what catches a worker killed mid-write and a build
           directory someone pruned by hand. *)
        let cmi_hit entry key name =
          match Hashtbl.find_opt cmi_index entry with
          | Some (k, d)
            when k = key && Sys.file_exists (cmi_path name)
                 && fresh_digest (cmi_path name) = d ->
              incr cmi_cached;
              Some d
          | _ -> None
        in
        let record_cmi entry key name =
          let d = fresh_digest (cmi_path name) in
          Hashtbl.replace cmi_index entry (key, d);
          Hashtbl.replace cmi_digests name d
        in
        (* What a ready node needs, decided when it becomes ready,
           because only then are the .cmi digests its keys are built
           from actually known. [Inline] is a cache answer, [Work]
           is a worker: an interface to check, a unit whose .cmi
           went missing under a good fragment (check it, generate
           nothing), or the ordinary unit, checked and generated by
           the one process that minted its stamps. *)
        let plan node =
          let name = String.sub node 2 (String.length node - 2) in
          if node.[0] = 'I' then
            let path, deps = Hashtbl.find mlis_tbl name in
            let key =
              digest_of_string
                (String.concat "\n"
                   [ flags_key; "mli"; path; file_digest path;
                     dep_cmi_part
                       (List.filter (fun m -> m <> name)
                          (producer_names deps)) ])
            in
            match cmi_hit (name ^ ".mli") key name with
            | Some d -> `Inline (fun () -> Hashtbl.replace cmi_digests name d)
            | None -> `Work (`Iface (name, path, key))
          else
            let input = Hashtbl.find input_of name in
            let deps = impl_deps name in
            let producers =
              List.filter (fun m -> m <> name)
                (producer_names
                   (Option.value (Hashtbl.find_opt mods_tbl name)
                      ~default:[]))
            in
            let has_mli = Hashtbl.mem mlis_tbl name in
            let cmi_key =
              digest_of_string
                (String.concat "\n"
                   [ flags_key; "ml"; input; file_digest input;
                     (if has_mli then Hashtbl.find cmi_digests name
                      else "-");
                     dep_cmi_part producers ])
            in
            (* The fragment key drops the unit's own .cmi digest the
               old driver carried: with reproducible stamps that
               digest is a function of the source, the dependency
               .cmi files and the binary, and all three are already
               here. An interface's .cmi stays, because the .mli
               source alone does not say what its dependencies made
               of it. *)
            let key1 =
              digest_of_string
                (String.concat "\n"
                   [ flags_key; input; file_digest input;
                     (match Hashtbl.find_opt mlis_tbl name with
                      | Some (path, _) ->
                          file_digest path ^ " "
                          ^ Hashtbl.find cmi_digests name
                      | None -> "-");
                     dep_cmi_part producers ])
            in
            let cache_name = fresh_key taken name ^ "-" ^ key1 ^ ".unit" in
            (* Cache validation consults the bundle's tables by
               digest, so a unit with an entry on disk cannot be
               planned until the bundle lands; planning it against
               an empty table set would refuse every hit and quietly
               recompile the world. A cold build has no entries and
               defers nothing. The entry is not even read here, and
               no counter moves, so the deferred plan is the same
               plan the serial driver would have made. *)
            if
              (not !bundle_ready)
              && (match cache_dir with
                  | Some d -> Sys.file_exists (Filename.concat d cache_name)
                  | None -> false)
            then `Defer
            else
            let fragment =
              match
                (cache_read cache_name
                 : (unit_fragment * string list) option)
              with
              | Some (fr, refs) when fragment_valid ~tables:tables_tbl fr ->
                  Some (fr, refs)
              | _ -> None
            in
            let cmi_ok =
              if has_mli then Some (Hashtbl.find cmi_digests name)
              else cmi_hit (name ^ ".ml") cmi_key name
            in
            match (fragment, cmi_ok) with
            | Some result, Some d ->
                `Inline
                  (fun () ->
                    incr stats_hits;
                    warm_fragment (fst result);
                    Hashtbl.replace cmi_digests name d;
                    Hashtbl.replace done_tbl name result;
                    Hashtbl.replace tables_tbl name (fst result).uf_table)
            | Some result, None ->
                incr stats_hits;
                `Work (`Type_only (name, input, deps, cmi_key, result))
            | None, _ ->
                incr stats_compiled;
                `Work (`Full (name, input, deps, cmi_key, cache_name))
        in
        let run_worker (_, _, dep_names) job result_file need_file =
          (* Stock's own settings for the check the user sees:
             locations stay out of the .cmi, and a diagnostic carries
             the source line ocamlc would have shown. Warnings print
             once now; the two-phase pipeline printed each one twice
             on a cold build, once a phase. *)
          Clflags.keep_locs := false;
          Clflags.error_style := Some Misc.Error_style.Contextual;
          (* The uid counter this check starts with. The worker
             preloads nothing itself: a forkserver may have the hot
             dependencies in cache, the checker loads whatever else
             it actually looks inside, and canonicalise_cmi above
             explains why the bytes do not depend on who loaded
             what first. *)
          Shape.Uid.reinit ();
          let finish_cmi name =
            (* An implementation with an interface names itself in
               its dependencies, and its .cmi belongs to the
               interface task; only the task that wrote a .cmi
               canonicalises it. *)
            if not (List.mem name dep_names) then
              time_it "worker:cmi-canon" (fun () ->
                  canonicalise_cmi
                    ~keep:
                      (List.map (fun n -> (n, None)) stock_names
                       @ List.filter_map
                           (fun n ->
                             if List.mem n stock_names then None
                             else Some (n, Some (cmi_path n)))
                           dep_names)
                    (cmi_path name))
          in
          match job with
          | `Iface (name, path) ->
              Env.set_unit_name name;
              typecheck_interface ~includes:user_includes ~unit:name
                ~cmi_path:(cmi_path name) path;
              cmi_trace ("I:" ^ name);
              finish_cmi name;
              exit 0
          | `Type_only (name, input) ->
              Env.set_unit_name name;
              ignore
                (typecheck ~phase:"user"
                   ~cmi_prefix:(Filename.concat dir (base_of name))
                   ~includes:user_includes ~unit:name input);
              cmi_trace name;
              finish_cmi name;
              exit 0
          | `Full (name, input, dep_tables, cache_name, gated) ->
              Env.set_unit_name name;
              (* Typing, the vendored scan and the missing-bundle
                 check consult no unit table at all -- compiler-libs
                 reads .cmi files, and the scan walks the Typedtree
                 -- so a gated worker installs its dependencies'
                 tables alone and does the expensive half of its
                 unit while the bundle is still running. *)
              install_unit_modules
                ((if gated then [] else !bundle_tables) @ dep_tables);
              let structure =
                typecheck ~phase:"user"
                  ~cmi_prefix:(Filename.concat dir (base_of name))
                  ~includes:user_includes ~unit:name input
              in
              cmi_trace name;
              finish_cmi name;
              let referenced =
                time_it "worker:scan" (fun () -> referenced_vendored [ structure ])
              in
              let missing =
                List.filter
                  (fun m -> not (List.mem m vendored))
                  (vendored_closure ~shadowed referenced)
              in
              if missing <> [] then begin
                (* ocamldep could not see a name that never appears
                   -- [Stdlib.List], [(^^)] -- so the bundle is too
                   narrow for this unit. The .cmi is already written
                   and good; generation waits for a wider bundle
                   rather than consulting a table that is not there. *)
                let oc = open_out need_file in
                List.iter (fun m -> output_string oc (m ^ "\n")) missing;
                close_out oc;
                exit 3
              end;
              if gated then begin
                (* Typed, and holding the one Typedtree generation
                   needs. The marker tells the scheduler this worker
                   stopped spending CPU, so its slot goes to the next
                   unit's typing instead of to a sleeping process;
                   the scheduler, not the tables file, decides when
                   generation may start, because ten waiters waking
                   on the file at once would spend a budget nobody
                   granted. A marker file rather than a pipe because
                   the worker is a forkserver's child and OCaml's
                   Unix has no descriptor passing; a 2ms poll on a
                   process that is waiting anyway costs nothing the
                   build can measure. *)
                let oc = open_out (need_file ^ ".typed") in
                close_out oc;
                while not (Sys.file_exists (need_file ^ ".go")) do
                  Unix.sleepf 0.002
                done;
                load_bundle_tables ();
                if !bundle_tables = [] then begin
                  Printf.eprintf
                    "ocaml-sa: the worker for %s was released to \
                     generate but the bundle tables would not read\n"
                    name;
                  exit 1
                end;
                install_unit_modules (!bundle_tables @ dep_tables)
              end;
              let ctx = make_ctx (fresh_key taken name) in
              let fr =
                match gen_group [ (ctx, name, false, structure) ] with
                | [ fr ] -> fr
                | _ -> assert false
              in
              let result = (fr, referenced) in
              time_it "worker:write" (fun () ->
                  match result_file with
                  | Some f ->
                      let oc = open_out_bin f in
                      Marshal.to_channel oc result [];
                      close_out oc
                  | None -> cache_write cache_name result);
              exit 0
        in
        let dependents = Hashtbl.create 512 in
        let remaining = Hashtbl.create 512 in
        List.iter
          (fun node ->
            let deps = node_deps node in
            Hashtbl.replace remaining node (List.length deps);
            List.iter
              (fun d ->
                Hashtbl.replace dependents d
                  (node
                   :: Option.value (Hashtbl.find_opt dependents d)
                        ~default:[]))
              deps)
          nodes;
        let ready =
          ref (List.filter (fun n -> Hashtbl.find remaining n = 0) nodes)
        in
        (* The longest chain behind a node, which is what a slot
           should be spent on. Largest-ready-first sounds like the
           same thing and is not: a small unit three large ones wait
           for loses every slot to a large unit nothing waits for,
           and the pool then drains its tail one worker at a time
           with the other slots idle. On ococ's graph (271 units,
           depth 26, the biggest files at the back) a simulation
           over source sizes puts largest-first about 4% behind
           critical-path at two jobs, 12% at four and 15-19% at
           eight, and the gap grows exactly where the machine gets
           better. A node's own cost is its source size plus a fixed
           worker charge -- fork, setup, the stock interfaces every
           worker inherits but still walks -- because 271 workers
           are not free however small their files are; the ranking
           barely moves over a wide range of that constant, which
           the simulation checked before this shipped. Cycles cannot
           reach here (ocamldep refused them), but a graph that
           somehow carries one must not hang the scheduler before
           the scheduler itself can name the units, so a node met
           again on its own chain contributes nothing further. *)
        let critical = Hashtbl.create 512 in
        let rec critical_of seen node =
          match Hashtbl.find_opt critical node with
          | Some n -> n
          | None ->
              if List.mem node seen then 0
              else begin
                let behind =
                  List.fold_left
                    (fun a d -> max a (critical_of (node :: seen) d))
                    0
                    (Option.value (Hashtbl.find_opt dependents node)
                       ~default:[])
                in
                let n = 20000 + size_of node + behind in
                Hashtbl.replace critical node n;
                n
              end
        in
        List.iter (fun n -> ignore (critical_of [] n)) nodes;
        let priority node =
          Option.value (Hashtbl.find_opt critical node) ~default:0
        in
        let queued = ref [] in
        let running = ref [] in
        let ndone = ref 0 in
        let failed = ref false in
        let missing_acc = ref [] in
        let finish node =
          incr ndone;
          List.iter
            (fun g ->
              let r = Hashtbl.find remaining g - 1 in
              Hashtbl.replace remaining g r;
              if r = 0 then ready := g :: !ready)
            (Option.value (Hashtbl.find_opt dependents node) ~default:[])
        in
        let slots = max 1 jobs in
        (* ---- forkservers, or why the workers stop paying for the
           parent's heap ----

           A worker forked straight from the parent inherits every
           fragment the parent has finished, and its major GC sweeps
           them for the whole check. The first CPU account put
           that tax at 9+-3s on ococ, about as much as code generation itself,
           and the biggest units sit at the back of the dependency
           graph, so they fork when the heap is fattest. How much
           that actually cost is in docs/WORKER-POOL.md, and it
           isn't what the first estimate said: the parent's fork
           sys time is real, but a worker's GC mostly sweeps its
           own Typedtree either way, because fragment text is a
           few large no-scan strings rather than the million small
           blocks the estimate pictured.

           The obvious cure -- a few long-lived workers checking unit
           after unit -- is the one shape stamps forbid. A .cmi
           records real identifier stamps and compiler-libs cannot
           rewind the counter (the probe is in docs/SINGLE-TYPING.md),
           so the second unit a resident worker checked would carry
           the first unit's stamps, and a body-only edit would
           rebuild every downstream unit whenever the pairing of
           units to workers had moved. What a resident process may
           do is fork: the servers below start before the first
           fragment is read or made, they never type-check anything
           themselves, and each task runs in a one-shot child forked
           from a small, stamp-clean heap. Stamps stay a function of
           the unit and the .cmi files it reads, exactly as they
           were when the parent did the forking, and the .cmi and
           .sa bytes do not move.

           A server forked here still holds the bundle: 12.2MiB of
           fragment text and its tables, in a heap of 38MiB all in
           on ococ, against the several hundred the parent reaches.
           Forking before the bundle would shave that text and cost
           a per-attempt config channel for the vendored set, the
           keys and the bundle tables, because a widening retry
           changes all three. The tables a task actually needs
           beyond the bundle are its direct dependencies', 2.4MB of
           Marshal for all 262 ococ tasks, so they ride the pipe
           with the task and the pipe never gets near eating the
           saving. The one big thing a server can simply drop is
           the cache reader's reused buffer, 13MB of bytes the
           bundle read left behind; a server clears it on arrival,
           and compacts only when the heap it inherited is genuinely
           fat, which on a first pass it isn't -- a widening retry,
           where the parent is holding the previous pass's discarded
           fragments as garbage, is the case that earns it.

           OCAML_SA_NO_WORKER_POOL=1 goes back to forking each worker
           from the parent, through the same task shape and the same
           worker code, so an A/B or a bisection compares the fork
           source and nothing else. *)
        let pool_on = not (env_on "OCAML_SA_NO_WORKER_POOL") in
        let pool_tasks = ref 0 in
        let pool_bytes = ref 0 in
        let pool_heap0 = ref 0 in
        let pool_heap_max = ref 0 in
        let worker_cpu = ref 0. in
        let worker_majors = ref 0 in
        let worker_heap_max = ref 0 in
        let server_cmi_cpu = ref 0. in
        let server_cmi_loads = ref 0 in
        let worker_stages : (string, float ref * float ref * int ref) Hashtbl.t =
          Hashtbl.create 32
        in
        (* Length-prefixed Marshal over the raw descriptor, never a
           channel: the parent selects on these descriptors, and a
           channel buffer holding a completion the descriptor no
           longer shows would hang the scheduler on a worker that
           had already finished. *)
        let write_all fd b =
          let n = Bytes.length b in
          let rec go off =
            if off < n then go (off + Unix.write fd b off (n - off))
          in
          go 0
        in
        let send_msg fd v =
          let payload = Marshal.to_bytes v [] in
          let header = Bytes.create 4 in
          Bytes.set_int32_be header 0 (Int32.of_int (Bytes.length payload));
          write_all fd header;
          write_all fd payload;
          Bytes.length payload + 4
        in
        let recv_msg fd =
          let header = Bytes.create 4 in
          let rec fill b off n =
            if off = n then `Ok
            else
              let r = Unix.read fd b off (n - off) in
              if r = 0 then if off = 0 then `Eof else `Torn
              else fill b (off + r) n
          in
          match fill header 0 4 with
          | `Eof -> None
          | `Torn -> failwith "ocaml-sa: a forkserver message arrived torn"
          | `Ok ->
              let n = Int32.to_int (Bytes.get_int32_be header 0) in
              let payload = Bytes.create n in
              (match fill payload 0 n with
               | `Ok -> Some (Marshal.from_bytes payload 0)
               | `Eof | `Torn ->
                   failwith "ocaml-sa: a forkserver message arrived torn")
        in
        let encode_status = function
          | Unix.WEXITED n -> (0, n)
          | Unix.WSIGNALED s -> (1, s)
          | Unix.WSTOPPED s -> (2, s)
        in
        let decode_status = function
          | 0, n -> Unix.WEXITED n
          | 1, s -> Unix.WSIGNALED s
          | _, s -> Unix.WSTOPPED s
        in
        (* The task as it travels. The scheduler's job also carries
           cache keys and, for a missing .cmi under a good fragment,
           the whole fragment; none of that is the worker's business,
           and sending the fragment would hand the server exactly
           the text this design keeps out of it. *)
        let wire_of_job gated = function
          | `Iface (name, path, _) -> `Iface (name, path)
          | `Type_only (name, input, _, _, _) -> `Type_only (name, input)
          | `Full (name, input, deps, _, cache_name) ->
              `Full (name, input, dep_tables_for deps, cache_name, gated)
        in
        let worker_entry node dep_names wire result_file need_file =
          timing_clear ();
          profile_start ();
          (* A worker lives for one unit and then exits, so most of
             what its major GC collects is a Typedtree the exit was
             about to throw away anyway. Letting the heap run looser
             (space_overhead 1000 against the parent's 200) cut the
             24 largest ococ units from 152 major collections to 105
             and about 0.6s off their 11s of worker CPU in each of
             three interleaved rounds, with the largest worker heap
             at 223MiB -- still well under the 358MiB a worker forked
             from the full parent started near. This, not the fork
             source, turned out to be most of the GC money on the
             table; docs/WORKER-POOL.md has the readings. An explicit
             OCAMLRUNPARAM stays the user's word, as in the parent,
             and OCAML_SA_WORKER_SPACE_OVERHEAD overrides the number
             for a machine where memory is the tighter budget. *)
          (match Sys.getenv_opt "OCAML_SA_WORKER_SPACE_OVERHEAD" with
           | Some v -> (
               match int_of_string_opt v with
               | Some n -> Gc.set { (Gc.get ()) with Gc.space_overhead = n }
               | None -> ())
           | None ->
               if Sys.getenv_opt "OCAMLRUNPARAM" = None then
                 Gc.set { (Gc.get ()) with Gc.space_overhead = 1000 });
          (* Under timing, the worker leaves its own CPU beside the
             need file on the way out. The parent's Sys.time never
             saw a worker's CPU, which is how the fork tax stayed out
             of every profile until someone compared rusage; exit 3
             and the diagnostics keep their shape because at_exit
             runs on all of those paths alike. *)
          if timing_on then
            at_exit (fun () ->
                try
                  let oc = open_out (need_file ^ ".cpu") in
                  let st = Gc.quick_stat () in
                  Printf.fprintf oc "%.4f %d %d\n" (Sys.time ())
                    st.Gc.major_collections st.Gc.top_heap_words;
                  timing_dump oc;
                  close_out oc
                with _ -> ());
          (* Diagnostics keep the shape the serial driver prints,
             because a type error in a worker is still the user's
             type error, and exit 3 still means the bundle was too
             narrow. *)
          try run_worker dep_names wire result_file need_file
          with
          | Unsupported (loc, msg) ->
              let pos = loc.Location.loc_start in
              Printf.eprintf "%s:%d:%d: ocaml-sa: unsupported: %s\n"
                (if pos.Lexing.pos_fname = "" then
                   let name =
                     String.sub node 2 (String.length node - 2)
                   in
                   Option.value (Hashtbl.find_opt input_of name)
                     ~default:node
                 else pos.Lexing.pos_fname)
                pos.Lexing.pos_lnum
                (pos.Lexing.pos_cnum - pos.Lexing.pos_bol + 1)
                msg;
              exit 1
          | exn ->
              Location.report_exception Format.err_formatter exn;
              exit 1
        in
        (* One server a slot, one task a server at a time. A single
           server forking every worker would save three forks at
           startup and buy a SIGCHLD protocol; a server a slot lets
           each one simply wait for its own child, and the parent's
           select says which slot finished. The server answers a
           task with the worker's pid before it waits, because the
           failure path has to be able to kill workers in flight,
           and they are the server's children now, not the parent's. *)
        let servers = ref [] in
        let spawn_server () =
          let req_r, req_w = Unix.pipe () in
          let resp_r, resp_w = Unix.pipe () in
          flush stderr;
          match Unix.fork () with
          | 0 ->
                    (* The server. It closes every pipe end that
                       isn't its own pair -- its elder siblings'
                       included, or a parent closing a request pipe
                       would never read as end of file -- drops the
                       cache buffer, and then loads each task's
                       project .cmi dependencies into Env's cache,
                       forks the worker, and reports how it ended.
                       It still never type-checks, never generates,
                       and never reads a fragment. The .cmi cache is
                       the one piece of history a server is allowed
                       to accumulate, and only because the worker
                       canonicalises what it writes, so the pairing
                       of tasks to servers cannot reach the bytes;
                       The sharing is off unless OCAML_SA_CMI_CACHE=1
                       asks for it, because on ococ it measured as a
                       loss at every threshold tried: the preload
                       itself is cheap, but every worker inherits the
                       live Env cache and its major GC sweeps it
                       through parsing, checking and generation, and
                       that cost more than the duplicate loads it
                       saved (docs/CMI-REPRO.md has the readings).
                       The canonical bytes are what this section
                       ships; the cache stays as the lever the
                       reproducibility test pulls, and for a graph
                       or a GC where the balance differs. *)
                    Unix.close req_w;
                    Unix.close resp_r;
                    List.iter
                      (fun (_, w, r) -> Unix.close w; Unix.close r)
                      !servers;
                    cache_read_buf := Bytes.create 0;
                    if (Gc.quick_stat ()).Gc.heap_words > 8_388_608 then
                      Gc.compact ();
                    ignore (send_msg resp_w (Gc.quick_stat ()).Gc.heap_words);
                    let rec loop () =
                      match recv_msg req_r with
                      | None -> exit 0
                      | Some (node, dep_names, wire, result_file, need_file) ->
                          flush stderr;
                          let t0 = Sys.time () in
                          let loads =
                            if not (env_on "OCAML_SA_CMI_CACHE") then 0
                            else
                              preload_project ~includes:user_includes
                                (let h, _, _ = dep_names in h)
                          in
                          let preload_cpu = Sys.time () -. t0 in
                          (* The bundle tables, once, when the file
                             appears: workers forked after this
                             inherit them exactly as they used to
                             inherit the whole bundle, minus its
                             text. *)
                          load_bundle_tables ();
                          (match Unix.fork () with
                           | 0 ->
                               Unix.close req_r;
                               Unix.close resp_w;
                               worker_entry node dep_names wire result_file
                                 need_file
                           | pid ->
                               ignore (send_msg resp_w pid);
                               let _, status = Unix.waitpid [] pid in
                               ignore
                                 (send_msg resp_w
                                    ( encode_status status,
                                      (Gc.quick_stat ()).Gc.heap_words,
                                      preload_cpu, loads ));
                               loop ())
                    in
                    loop ()
          | pid ->
              Unix.close req_r;
              Unix.close resp_w;
              let server = (pid, req_w, resp_r) in
              servers := server :: !servers;
              (match (recv_msg resp_r : int option) with
               | Some w ->
                   pool_heap0 := max !pool_heap0 w;
                   pool_heap_max := max !pool_heap_max w
               | None ->
                   Printf.eprintf
                     "ocaml-sa: a forkserver died before it was ready\n";
                   exit 1);
              server
        in
        (* One server a slot to start. A worker waiting for the
           bundle holds its server while spending no CPU, so the
           scheduler forks another server only when waiters actually
           pile up -- early, while the parent is still small -- and
           the cap keeps a pathological graph from turning waiting
           Typedtrees into a memory problem: past it, a free slot
           simply stays free until a waiter is released. *)
        let server_cap = slots + 32 in
        if pool_on then
          for _ = 1 to min slots (max 1 (List.length nodes)) do
            ignore (spawn_server ())
          done;
        let idle = ref !servers in
        let shutdown_pool () =
          List.iter
            (fun (pid, req_w, resp_r) ->
              (try Unix.close req_w with _ -> ());
              (try ignore (Unix.waitpid [] pid) with _ -> ());
              try Unix.close resp_r with _ -> ())
            !servers;
          if timing_on then
            if pool_on then
              Printf.eprintf
                "ocaml-sa: timing: worker pool: %d forkservers, %d tasks, %d bytes of tasks, server heap %.1fMiB at start and %.1fMiB at its largest, worker CPU %.2fs in %d major collections, largest worker heap %.0fMiB, server .cmi preload %.2fs CPU for %d loads\n"
                (List.length !servers) !pool_tasks !pool_bytes
                (float !pool_heap0 *. 8. /. 1048576.)
                (float !pool_heap_max *. 8. /. 1048576.)
                !worker_cpu !worker_majors (float !worker_heap_max *. 8. /. 1048576.)
                !server_cmi_cpu !server_cmi_loads
            else
              Printf.eprintf
                "ocaml-sa: timing: worker pool off, %d workers forked from the parent, worker CPU %.2fs in %d major collections, largest worker heap %.0fMiB\n"
                !pool_tasks !worker_cpu !worker_majors (float !worker_heap_max *. 8. /. 1048576.);
            let rows =
              Hashtbl.fold (fun l (t, w, n) acc -> (l, !t, !w, !n) :: acc)
                worker_stages []
            in
            List.iter
              (fun (l, t, w, n) ->
                Printf.eprintf
                  "ocaml-sa: timing: worker stage %-32s %8.3fs cpu %8.3fs wall  (%d calls)\n"
                  l t w n)
              (List.sort (fun (_, a, _, _) (_, b, _, _) -> compare b a) rows)
        in
        (* Workers dispatched before the bundle landed, and the
           subset that has typed and is waiting for a generation
           slot. A waiter is in [running] -- its server is busy, its
           Typedtree is alive -- but it spends no CPU, so the budget
           counts active workers plus the bundle child, never
           waiters. *)
        let gated_pids = ref [] in
        let waiting = ref [] in
        let deferred = ref [] in
        let overlap_typed = ref 0 in
        let overlap_waited = ref 0 in
        let bundle_wall = ref 0. in
        let active () =
          List.length !running - List.length !waiting
          + (if !bundle_ready then 0 else 1)
        in
        let start_worker node job =
          let result_file =
            match (job, cache_dir) with
            | `Full _, None ->
                Some (Filename.temp_file "ocaml_sa_unit" ".marshal")
            | _ -> None
          in
          let need_file = Filename.temp_file "ocaml_sa_need" ".txt" in
          let gated =
            (match job with `Full _ -> true | _ -> false)
            && not !bundle_ready
          in
          let wire = wire_of_job gated job in
          let note pid =
            if gated then begin
              gated_pids := pid :: !gated_pids;
              incr overlap_typed
            end
          in
          incr pool_tasks;
          flush stderr;
          if pool_on then begin
            if !idle = [] && List.length !servers < server_cap then
              idle := [ spawn_server () ];
            match !idle with
            | server :: rest ->
                idle := rest;
                let _, req_w, resp_r = server in
                pool_bytes :=
                  !pool_bytes
                  + time_it "user:pool-send" (fun () ->
                        send_msg req_w
                          ( node, (hot_names node, direct_names node, transitive_names node), wire, result_file,
                            need_file ));
                (match (recv_msg resp_r : int option) with
                 | Some pid ->
                     note pid;
                     running :=
                       (pid, Some server, node, job, result_file, need_file)
                       :: !running;
                     true
                 | None ->
                     Printf.eprintf
                       "ocaml-sa: a forkserver died taking the task for %s\n"
                       node;
                     exit 1)
            | [] ->
                (* Every server holds a waiter and the cap says no
                   more. The slot stays free until a waiter is
                   released, which is a bounded loss; the old code
                   called this a dead server, and it was right to,
                   because waiters are the only new way to get here
                   and they are counted. *)
                if !waiting = [] then begin
                  Printf.eprintf
                    "ocaml-sa: no forkserver idle for %s, though a slot was free\n"
                    node;
                  exit 1
                end;
                (try Sys.remove need_file with _ -> ());
                decr pool_tasks;
                false
          end
          else
            match Unix.fork () with
            | 0 ->
                worker_entry node (hot_names node, direct_names node, transitive_names node) wire result_file
                  need_file
            | pid ->
                note pid;
                running :=
                  (pid, None, node, job, result_file, need_file)
                  :: !running;
                true
        in
        (* The next worker to finish, whoever forked it. Direct
           workers are the parent's children and wait says so; pooled
           ones belong to their server, so the parent selects on the
           servers' answer pipes and reads the status the server
           reaped. A server that dies mid-task is a failure with the
           unit named, and its worker gets killed rather than left
           writing a cache entry nobody is waiting for. *)
        (* [timeout] is finite while the bundle runs or a gated
           worker has yet to type, because the scheduler has markers
           and a child to poll; it is infinite again the moment
           neither can change anything, so an ordinary build never
           pays a poll. *)
        let wait_one timeout =
          if not pool_on then begin
            (* Warmers and the bundle child are the parent's children
               too, so a bare wait can answer with one of them; the
               bundle's status gets recorded where [bundle_poll]
               looks for it, and the wait keeps looking for a unit. *)
            let bundle_reaped pid status =
              match bundle_job with
              | Some job when job.bj_pid = pid ->
                  job.bj_status <- Some status;
                  true
              | _ -> false
            in
            if timeout < 0. then begin
              let rec go () =
                let pid, status = Unix.wait () in
                if warm_reaped pid then begin warm_poll (); go () end
                else if bundle_reaped pid status then go ()
                else
                  Some
                    ( List.find (fun (p, _, _, _, _, _) -> p = pid) !running,
                      status )
              in
              go ()
            end
            else begin
              let rec poll () =
                match Unix.waitpid [ Unix.WNOHANG ] (-1) with
                | 0, _ -> None
                | pid, status ->
                    if warm_reaped pid then begin warm_poll (); poll () end
                    else if bundle_reaped pid status then poll ()
                    else
                      Some
                        ( List.find
                            (fun (p, _, _, _, _, _) -> p = pid)
                            !running,
                          status )
                | exception Unix.Unix_error (Unix.ECHILD, _, _) -> None
              in
              match poll () with
              | Some _ as r -> r
              | None ->
                  Unix.sleepf timeout;
                  poll ()
            end
          end
          else begin
            let fds =
              List.filter_map
                (fun (_, s, _, _, _, _) ->
                  Option.map (fun (_, _, r) -> r) s)
                !running
            in
            let ready_fds, _, _ = Unix.select fds [] [] timeout in
            match ready_fds with
            | [] -> None
            | fd :: _ ->
            let entry =
              List.find
                (fun (_, s, _, _, _, _) ->
                  match s with Some (_, _, r) -> r = fd | None -> false)
                !running
            in
            let pid, server, node, _, _, _ = entry in
            match
              (recv_msg fd : ((int * int) * int * float * int) option)
            with
            | Some (enc, heap, preload_cpu, loads) ->
                pool_heap_max := max !pool_heap_max heap;
                server_cmi_cpu := !server_cmi_cpu +. preload_cpu;
                server_cmi_loads := !server_cmi_loads + loads;
                Option.iter (fun s -> idle := s :: !idle) server;
                Some (entry, decode_status enc)
            | None ->
                Printf.eprintf
                  "ocaml-sa: the forkserver running %s died mid-task; killing its worker\n"
                  node;
                (try Unix.kill pid Sys.sigkill with _ -> ());
                Some (entry, Unix.WEXITED 1)
          end
        in
        while
          (!ndone < List.length nodes || !running <> [])
          && not !failed
          && not (!missing_acc <> [] && !running = [])
        do
          (* Cache answers stay inline however many workers are
             busy, and every real compile goes through one queue
             ranked by the chain behind it. The old shape drained
             the newly ready straight into free slots and left the
             queued in arrival order, so a unit freed a moment ago
             jumped units that had been waiting with far more
             behind them, and no ranking of the ready list alone
             could fix a queue it never looked at. Once a worker
             has asked for a wider bundle nothing new starts, but
             the workers in flight finish and cache what they made,
             so the wider pass recompiles only what actually
             disagrees. *)
          (* The bundle first: its arrival un-defers the units whose
             cache entries need its tables and lets waiters generate.
             A failure sets [failed] rather than exiting here, so the
             workers in flight get killed by the path that already
             knows how. *)
          if not !bundle_ready then
            (match bundle_job with
             | None -> bundle_ready := true
             | Some job -> (
                 match bundle_poll job with
                 | `Running -> ()
                 | `Failed -> failed := true
                 | `Ready ->
                     load_bundle_tables ();
                     if !bundle_tables = [] then begin
                       Printf.eprintf
                         "ocaml-sa: the bundle worker finished but its \
                          tables would not read back\n";
                       failed := true
                     end
                     else begin
                       bundle_ready := true;
                       bundle_wall :=
                         Unix.gettimeofday () -. job.bj_started;
                       List.iter
                         (fun (n, t) -> Hashtbl.replace tables_tbl n t)
                         !bundle_tables;
                       ready := !deferred @ !ready;
                       deferred := []
                     end));
          (* Typed markers: a gated worker that stopped spending CPU
             hands its slot back. *)
          List.iter
            (fun (pid, _, _, _, _, need_file) ->
              if
                List.mem pid !gated_pids
                && (not (List.mem pid !waiting))
                && Sys.file_exists (need_file ^ ".typed")
              then begin
                waiting := pid :: !waiting;
                incr overlap_waited
              end)
            !running;
          (* Waiters generate before anything new types, in critical
             order: their dependents are the ones actually blocked,
             and a fresh unit's typing can always wait a slot. This
             runs even after a missing-bundle report, because the
             work in flight still belongs in the cache. *)
          if !bundle_ready && !waiting <> [] then
            List.iter
              (fun (pid, _, _, _, _, need_file) ->
                if active () < slots then begin
                  waiting := List.filter (fun p -> p <> pid) !waiting;
                  (* No longer gated, or the typed marker still on
                     disk would hand its slot back a second time
                     while it generates. *)
                  gated_pids :=
                    List.filter (fun p -> p <> pid) !gated_pids;
                  let oc = open_out (need_file ^ ".go") in
                  close_out oc
                end)
              (List.sort
                 (fun (_, _, a, _, _, _) (_, _, b, _, _, _) ->
                   compare (priority b) (priority a))
                 (List.filter
                    (fun (pid, _, _, _, _, _) -> List.mem pid !waiting)
                    !running));
          if !missing_acc = [] && not !failed then begin
            let rec drain () =
              match !ready with
              | [] -> ()
              | node :: rest ->
                  ready := rest;
                  (match plan node with
                   | `Defer -> deferred := node :: !deferred
                   | `Inline apply -> apply (); finish node
                   | `Work job -> queued := (node, job) :: !queued);
                  drain ()
            in
            drain ();
            queued :=
              List.sort
                (fun (a, _) (b, _) -> compare (priority b) (priority a))
                !queued;
            let blocked = ref false in
            while !queued <> [] && active () < slots && not !blocked do
              match !queued with
              | (node, job) :: rest ->
                  queued := rest;
                  if not (start_worker node job) then begin
                    queued := (node, job) :: !queued;
                    blocked := true
                  end
              | [] -> ()
            done
          end;
          (* Slots the graph could not fill go to DCE summaries. *)
          warm_free := max 0 (slots - active ());
          warm_poll ();
          if !running <> [] then begin
            let wait_t0 = Unix.gettimeofday () in
            let timeout =
              if
                (not !bundle_ready)
                || List.exists
                     (fun (pid, _, _, _, _, need_file) ->
                       List.mem pid !gated_pids
                       && not (Sys.file_exists (need_file ^ ".typed")))
                     !running
              then 0.005
              else -1.
            in
            match wait_one timeout with
            | None -> ()
            | Some (((pid, _, _, _, _, _) as entry), status) ->
            idle_slot_seconds :=
              !idle_slot_seconds
              +. float !warm_free *. (Unix.gettimeofday () -. wait_t0);
            running :=
              List.filter (fun (p, _, _, _, _, _) -> p <> pid) !running;
            List.iter
              (fun (_, _, node, job, result_file, need_file) ->
                let name = String.sub node 2 (String.length node - 2) in
                (match (status, job) with
                 | Unix.WEXITED 0, `Iface (_, _, key) ->
                     incr cmi_compiled;
                     record_cmi (name ^ ".mli") key name;
                     finish node
                 | Unix.WEXITED 0, `Type_only (_, _, _, key, result) ->
                     incr cmi_compiled;
                     record_cmi (name ^ ".ml") key name;
                     warm_fragment (fst result);
                     Hashtbl.replace done_tbl name result;
                     Hashtbl.replace tables_tbl name (fst result).uf_table;
                     finish node
                 | Unix.WEXITED 0, `Full (_, _, _, key, cache_name) -> (
                     if not (Hashtbl.mem mlis_tbl name) then begin
                       incr cmi_compiled;
                       record_cmi (name ^ ".ml") key name
                     end;
                     let result =
                       match result_file with
                       | Some f ->
                           let ic = open_in_bin f in
                           let r : unit_fragment * string list =
                             Marshal.from_channel ic
                           in
                           close_in ic;
                           Some r
                       | None ->
                           (cache_read cache_name
                            : (unit_fragment * string list) option)
                     in
                     match result with
                     | Some result ->
                         warm_fragment (fst result);
                         Hashtbl.replace done_tbl name result;
                         Hashtbl.replace tables_tbl name
                           (fst result).uf_table;
                         finish node
                     | None ->
                         Printf.eprintf
                           "ocaml-sa: the worker for %s finished but its \
                            cache entry would not read back\n"
                           name;
                         failed := true)
                 | Unix.WEXITED 3, `Full (_, _, _, key, _) ->
                     (* The .cmi is written and worth keeping; only
                        generation is owed a wider bundle. *)
                     if not (Hashtbl.mem mlis_tbl name) then
                       record_cmi (name ^ ".ml") key name;
                     let ic = open_in need_file in
                     (try
                        while true do
                          let m = input_line ic in
                          if m <> "" && not (List.mem m !missing_acc) then
                            missing_acc := m :: !missing_acc
                        done
                      with End_of_file -> ());
                     close_in ic
                 | _ -> failed := true);
                (if timing_on then begin
                   let f = need_file ^ ".cpu" in
                   (try
                      let ic = open_in f in
                      let line = input_line ic in
                      (match String.split_on_char ' ' line with
                       | [ c; m; h ] ->
                           worker_cpu := !worker_cpu +. float_of_string c;
                           worker_majors := !worker_majors + int_of_string m;
                           worker_heap_max :=
                             max !worker_heap_max (int_of_string h)
                       | _ -> ());
                      (try
                         while true do
                           match String.split_on_char ' ' (input_line ic) with
                           | [ label; t; w; n ] ->
                               let cell =
                                 match Hashtbl.find_opt worker_stages label with
                                 | Some c -> c
                                 | None ->
                                     let c = (ref 0., ref 0., ref 0) in
                                     Hashtbl.add worker_stages label c; c
                               in
                               let ct, cw, cn = cell in
                               ct := !ct +. float_of_string t;
                               cw := !cw +. float_of_string w;
                               cn := !cn + int_of_string n
                           | _ -> ()
                         done
                       with End_of_file -> ());
                      close_in ic
                    with _ -> ());
                   try Sys.remove f with _ -> ()
                 end);
                Option.iter (fun f -> try Sys.remove f with _ -> ()) result_file;
                List.iter
                  (fun suffix ->
                    try Sys.remove (need_file ^ suffix) with _ -> ())
                  [ ""; ".typed"; ".go" ])
              [ entry ];
            gated_pids := List.filter (fun p -> p <> pid) !gated_pids;
            waiting := List.filter (fun p -> p <> pid) !waiting
          end
          else if not !bundle_ready then
            (* Nothing running and nothing dispatchable: every ready
               unit has a cache entry the bundle's tables have to
               validate. Wait for the child rather than calling the
               graph a cycle. *)
            Unix.sleepf 0.005
          else if !missing_acc = [] && !ndone < List.length nodes then begin
            Printf.eprintf
              "ocaml-sa: units %s never became ready (their interfaces \
               and bodies name each other in a cycle ocamldep did not \
               refuse, or a dependency is not an input)\n"
              (String.concat ", "
                 (List.filter
                    (fun n -> Hashtbl.find remaining n > 0)
                    nodes));
            failed := true
          end
        done;
        save_cmi_index ();
        if !failed then begin
          (* Workers in flight die first, whoever forked them; a
             pooled worker's server then reports the kill, and that
             answer gets read so the server is idle and can be shut
             down by closing its request pipe rather than by signal. *)
          List.iter
            (fun (pid, _, _, _, _, _) ->
              try Unix.kill pid Sys.sigkill with _ -> ())
            !running;
          List.iter
            (fun (_, server, _, _, _, _) ->
              Option.iter
                (fun (_, _, resp_r) ->
                  try ignore (recv_msg resp_r : ((int * int) * int * float * int) option)
                  with _ -> ())
                server)
            !running;
          (* The bundle child dies with the build too: a failure
             must not leave it writing a cache entry for a build that
             already exited. *)
          Option.iter
            (fun job ->
              if job.bj_status = None then begin
                (try Unix.kill job.bj_pid Sys.sigkill with _ -> ());
                ignore (bundle_wait job)
              end;
              try Sys.remove job.bj_tables_file with _ -> ())
            bundle_job;
          shutdown_pool ();
          exit 1
        end;
        shutdown_pool ();
        (* Collect the child before any retry, however the pass
           ended: a wider attempt must not race the narrow bundle's
           cache write, and an orphaned child would hold its slot
           against nobody's budget. *)
        Option.iter
          (fun job ->
            if not (bundle_wait job) then exit 1;
            if !bundle_wall = 0. then
              bundle_wall := Unix.gettimeofday () -. job.bj_started;
            (try Sys.remove job.bj_tables_file with _ -> ());
            if timing_on then
              Printf.eprintf
                "ocaml-sa: timing: bundle overlap: child %.2fs wall holding one of %d slots, %d units typed before it landed, %d waited for a generation slot, %d forkservers at the end\n"
                !bundle_wall slots !overlap_typed !overlap_waited
                (List.length !servers))
          bundle_job;
        if !missing_acc <> [] then raise (Need_more_vendored !missing_acc);
        List.map (fun name -> Hashtbl.find done_tbl name) user_names
      in
      (* The candidate set is a hint, never the authority. User units
         generate against it, each one scans its own Typedtree, and
         the exact set comes back with the fragments. If the scan
         found something the imports missed, or if dropping the
         units nobody needed would change an answer some unit
         actually got -- a table it consulted, a membership it
         asked about -- the driver runs the pass again against the
         exact set, where the cache keeps every unit whose answers
         did not move. Usually the second pass never happens, and
         when it does it recompiles the disagreeing units and no
         others. *)
      let rec attempt n vendored =
        if timing_on then
          Printf.eprintf "ocaml-sa: timing: vendored attempt %d: %s\n" n
            (String.concat "," vendored);
        let bundle = time_it "bundle" (fun () -> gen_bundle vendored) in
        (* A ready bundle's summaries have the whole user phase to
           hide in, so they are queued before a single user unit
           starts. A running bundle's fragments are not read into
           the parent until the user phase is done -- 13MB of text
           the scheduler has no use for, and forkservers forked
           under it would inherit it -- so an opted-in warmer gets
           the bundle's summaries late on a miss. The warmer is off
           by default, and the trade is stated rather than hidden. *)
        (match bundle with
         | `Ready fragments -> List.iter warm_fragment fragments
         | `Running _ -> ());
        let bundle_fragments () =
          match bundle with
          | `Ready fragments -> fragments
          | `Running job ->
              let fragments = bundle_join job in
              let expected =
                sanitize runtime_unit_name
                :: List.map sanitize (vendored_order vendored)
              in
              if List.map (fun fr -> fr.uf_key) fragments <> expected
              then begin
                Printf.eprintf
                  "ocaml-sa: the bundle's keys are not the ones the \
                   user phase planned against\n";
                exit 1
              end;
              List.iter warm_fragment fragments;
              fragments
        in
        match
          try
            `Ok
              (time_it "user-units" (fun () ->
                   if !cmi_dir <> None then run_user_single vendored bundle
                   else
                     run_user vendored
                       (match bundle with
                        | `Ready fragments -> fragments
                        | `Running job -> bundle_join job)))
          with Need_more_vendored missing -> `Narrow missing
        with
        | `Narrow missing ->
            if timing_on then
              Printf.eprintf
                "ocaml-sa: timing: the bundle was too narrow (%s not in \
                 it, and ocamldep could not see the names); widening \
                 and running the pass again, .cmi files and cached \
                 units kept\n"
                (String.concat "," missing);
            attempt n (vendored_closure ~shadowed (vendored @ missing))
        | `Ok user ->
        let bundle = bundle_fragments () in
        let referenced =
          let seen = ref [] in
          List.iter
            (fun (_, refs) ->
              List.iter
                (fun m -> if not (List.mem m !seen) then seen := !seen @ [ m ])
                (List.rev refs))
            user;
          List.rev !seen
        in
        let exact = vendored_closure ~shadowed referenced in
        if exact = vendored || n >= 3 then (bundle, user, exact)
        else begin
          let dropped = List.filter (fun m -> not (List.mem m exact)) vendored in
          let added = List.filter (fun m -> not (List.mem m vendored)) exact in
          let disagrees fr =
            List.exists
              (fun (name, d) -> d <> None && List.mem name dropped)
              fr.uf_consulted
            || List.exists
                 (fun (m, r) ->
                   (r && List.mem m dropped) || ((not r) && List.mem m added))
                 fr.uf_vqueries
          in
          let bundle_kept =
            List.filter
              (fun fr -> fr.uf_name = runtime_unit_name || List.mem fr.uf_name exact)
              bundle
          in
          if
            added = []
            && not (List.exists disagrees bundle_kept)
            && not (List.exists (fun (fr, _) -> disagrees fr) user)
          then begin
            (* The exact set is a subset and nobody's answers move:
               drop the spare fragments and put the rest back in the
               scan's order, exactly as the serial driver did. *)
            vendored_included := exact;
            let runtime_fr =
              List.find (fun fr -> fr.uf_name = runtime_unit_name) bundle
            in
            let ordered =
              runtime_fr
              :: List.map
                   (fun m -> List.find (fun fr -> fr.uf_name = m) bundle)
                   (vendored_order exact)
            in
            (ordered, user, exact)
          end
          else begin
            if timing_on then
              Printf.eprintf
                "ocaml-sa: timing: vendored set %s -> exact (%s added, \
                 %s dropped with answers in use); running the pass \
                 again, cache keeping the rest\n"
                (String.concat "," vendored) (String.concat "," added)
                (String.concat "," dropped);
            attempt (n + 1) exact
          end
        end
      in
      let bundle, user, _exact = attempt 0 candidate0 in
      if timing_on && !cmi_dir <> None then
        Printf.eprintf
          "ocaml-sa: timing: single typing: %d .cmi written, %d .cmi \
           cache hits\n"
          !cmi_compiled !cmi_cached;
      bundle @ List.map fst user
    in
    let fragments =
      match !cmi_dir with
      | Some _ when project ->
          let mods_tbl, _ = Lazy.force deps_data in
          if Hashtbl.length mods_tbl = 0 then begin
            Printf.eprintf
              "ocaml-sa: --cmi-dir needs the dependency graph                (--deps, which scripts/project_cmi.py --graph-only                writes); without it there is no honest order to check                the units in\n";
            exit 2
          end;
          project_build (time_it "deps-candidate" single_candidate) []
      | _ -> (
      match time_it "cmi-candidate" cmi_candidate with
      | Some (candidate, cmi_of) -> project_build candidate cmi_of
      | None ->
          (* A lone file, or a project with no stock .cmi files: the
             two-pass serial driver, because there are no imports to
             schedule or cache against. Names are unit-scoped here
             too, so the output shape does not depend on the path. *)
          let scanned = typecheck_units ~phase:"user-pass1-scan" () in
          let needed = exact_needed scanned in
          vendored_included := needed;
          let checked = typecheck_vendored needed in
          let runtime = typecheck_runtime () in
          let stdlib_units =
            List.map (fun m -> (m, List.assoc m checked))
              (vendored_order needed)
          in
          let user = typecheck_units ~phase:"user-pass2" () in
          install_unit_modules [];
          let bundle =
            gen_group
              ((make_ctx (sanitize runtime_unit_name), fst runtime, false,
                snd runtime)
               :: List.map
                    (fun (m, st) -> (make_ctx (sanitize m), m, true, st))
                    stdlib_units)
          in
          let taken = ref (List.map (fun fr -> fr.uf_key) bundle) in
          bundle
          @ gen_group
              (List.map
                 (fun (name, st) ->
                   let k = fresh_key !taken name in
                   taken := k :: !taken;
                   (make_ctx k, name, false, st))
                 user))
    in
    if timing_on then
      Printf.eprintf
        "ocaml-sa: timing: units: %s, %d cache hits, %d compiled, %d \
         jobs\n"
        !bundle_stats !stats_hits !stats_compiled jobs;
    let texts, text_digests, regions =
      time_it "link" (fun () ->
          install_unit_modules
            (List.map (fun fr -> (fr.uf_name, fr.uf_table)) fragments);
          link
            ~source_name:(String.concat " " (List.map Filename.basename inputs))
            ?layout_file:
              (Option.map (fun d -> Filename.concat d "slot-layout") cache_dir)
            fragments)
    in
    let dce_cache = dce_cache_dir in
    if !dce then time_it "dce-warm-wait" warm_finish;
    let sa, split_index =
      if not !dce then
        (let text = resolve_slots regions (String.concat "" texts) in
         let b = Buffer.create (String.length text) in
         Buffer.add_string b text;
         (b, None))
      else
        (* Streamed, DCE hands the splitter its partition (index
           version 4) under the same budgets the splitter reads:
           OCAML_SA_UNIT_LINES / OCAML_SA_UNIT_FUNCS, defaults
           60000/800. A budget the splitter was given some other
           way disagrees with the index header and it falls back
           to reading the text, loudly in its stats. *)
        let partition_budgets =
          if not !split_stream then None
          else
            let budget name default =
              match Sys.getenv_opt name with
              | Some s -> (try int_of_string s with _ -> default)
              | None -> default
            in
            Some
              ( budget "OCAML_SA_UNIT_LINES" 60000,
                budget "OCAML_SA_UNIT_FUNCS" 800 )
        in
        let sa, st, index =
          time_it "dce" (fun () ->
              Dce.eliminate_texts ?cache_dir:dce_cache ~digests:text_digests
                ~sa_digest:(not !split_stream) ?partition_budgets ~jobs
                ~resolve:(slot_resolver regions) texts)
        in
        List.iter (fun w -> Printf.eprintf "ocaml-sa: dce: %s\n" w) st.Dce.warnings;
        if !dce_stats then Printf.eprintf "%s\n" (Dce.stats_to_string st);
        (sa, index)
    in
    if !split_stream then
      time_it "write-stream" (fun () ->
          (* One header line, then the index, then the SA, lengths
             first so the splitter slices rather than scans. An
             index DCE could not spell travels as length zero and
             the splitter reads the text, slow and correct, exactly
             as a missing .idx did. *)
          let index = Option.value split_index ~default:"" in
          Printf.printf "ocaml-sa-split-stream 1 %d %d\n"
            (String.length index) (Buffer.length sa);
          output_string stdout index;
          Buffer.output_buffer stdout sa;
          flush stdout)
    else
      time_it "write-sa" (fun () ->
          let oc = open_out_bin output in
          Buffer.output_buffer oc sa;
          close_out oc;
          (* The split index travels with the .sa it describes, and a
             build that cannot spell one removes the last build's
             rather than leaving the splitter a stale map. The splitter
             checks the digest either way. *)
          let idx = output ^ ".idx" in
          match split_index with
          | Some index ->
              let oc = open_out_bin idx in
              output_string oc index;
              close_out oc
          | None -> (try Sys.remove idx with _ -> ()));
    timing_report ();
    sub_report "parent"
  with
  | Unsupported (loc, msg) ->
      let pos = loc.Location.loc_start in
      Printf.eprintf "%s:%d:%d: ocaml-sa: unsupported: %s\n"
        (if pos.Lexing.pos_fname = "" then List.hd inputs else pos.Lexing.pos_fname)
        pos.Lexing.pos_lnum
        (pos.Lexing.pos_cnum - pos.Lexing.pos_bol + 1)
        msg;
      exit 1
  | exn ->
      Location.report_exception Format.err_formatter exn;
      exit 1
