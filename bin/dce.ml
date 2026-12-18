(* Dead-code elimination over the generated SA, as a post-pass.
 *
 * The compiler links a whole program into one file: the hand-written
 * runtime, the embedded OCaml runtime unit, every vendored unit the
 * program mentions, and the user units. Mentioning List therefore
 * dragged in all of List, and hello came out around fifty thousand
 * lines. That started as an examples problem and is not one any
 * more: the real target is a few hundred thousand lines of OCaml
 * flattened the same way, where the .sa runs to millions of lines
 * and the backend's time and memory go before anything semantic
 * does. This pass is what makes the output proportional to the
 * program that actually runs.
 *
 * Why here and not in the Typedtree. A Typedtree liveness pass would
 * have to re-derive what the generator already decided: aliases,
 * includes, first-class packages, outlined helpers, capture
 * registers, primitive rows, the runtime unit looked up by name.
 * Every one of those is a place to be wrong, and being wrong here is
 * silent -- the program compiles and then crashes or, worse, answers
 * differently. The generated SA has none of that ambiguity. It is
 * the program, and every reference in it is spelled out: a closure
 * names its code through a vtable const, a cross-module value is a
 * load from a numbered slot in the shared buffer, a runtime helper
 * is a direct call. So the pass reads the SA, and the things that
 * look indirect in OCaml turn out to be ordinary edges.
 *
 * What the pass is allowed to remove, stated narrowly because the
 * narrowness is the correctness argument:
 *
 * - Whole items nobody reaches from main: functions, vtable and
 *   string consts, extern declarations.
 * - Inside a generated function, pure definitions whose register
 *   nothing kept needs, and three kinds of store that can be proved
 *   dead (below). Control flow always stays. Every label, branch,
 *   jump and return is a root, which is what keeps this from being
 *   a dataflow problem: removing a pure instruction whose result is
 *   unused is safe on every path at once, so the pass never has to
 *   know which paths are real.
 * - An initialization chunk that is left with nothing but its shadow
 *   frame and its return. The call in main becomes the immediate
 *   the chunk would have answered with, so a vendored unit the
 *   program never really uses leaves no init behind at all.
 *
 * Everything else is a root. A call is a root unless it is one of
 * three named allocations, because a call may print, raise, register
 * a finaliser, or run user code, and this pass does not try to prove
 * otherwise. That one rule is what preserves initialization
 * effects: a top-level value computed by a call keeps its call even
 * when nobody reads the slot it landed in, exactly as stock linking
 * runs it. A store is a root unless it matches a proved shape. An
 * instruction shape the classifier has not met is a root. The
 * hand-written runtime is kept whole or not at all, because it
 * contains stack_alloc, releases, and address-of-local extern calls
 * whose discipline this pass has no business re-deriving.
 *
 * The three dead stores, and why each is safe:
 *
 * 1. A store to a global slot (shared buffer past word 2072) that no
 *    kept instruction loads. The buffer starts as immediate 1s and
 *    the collector scans the slots by layout, so an unstored slot is
 *    a legal word the marker skips, not garbage. This is the edge
 *    that matters most: init stores every closure it builds, so
 *    plain reachability from main would keep all of List forever.
 * 2. A store into a block this function just allocated, when the
 *    block itself is not needed. The base register must have exactly
 *    one definition and it must be ocaml_alloc, so a mutation
 *    through a copy, a loaded record, or a parameter never matches.
 *    Closure construction, recursive-group backpatching, lazy
 *    suspensions and recursive-module fields all have this shape,
 *    and they all die together with the block they were filling.
 * 3. A field of an init carry block that the next chunk does not
 *    read. Chunks carry their whole environment forward in one
 *    block, so without this the returned block would keep every
 *    register of every earlier chunk alive. Fields arrive zeroed
 *    from ocaml_alloc, and the dead load on the other side is gone
 *    too, so nobody ever sees the zero.
 *
 * Shadow-stack mirrors are the fourth case and the easiest: a mirror
 * roots a register, so it stays exactly when the register is needed
 * for some other reason, and it never makes a register needed by
 * itself. Frame sizes are not renumbered. A smaller frame is a
 * separate, riskier change, and the lines are the problem here.
 *
 * Scale, because the target is millions of lines. The analysis is a
 * worklist over monotone facts, not rounds to a fixpoint: each
 * function activates once, each instruction is kept once, each
 * register becomes needed once, and each edge is followed when its
 * source first becomes true. A function nobody reaches is never even
 * classified -- its lines sit in the parse and cost nothing more --
 * which is the common case for a large program linking a large
 * library. Rounds would have re-scanned every live function once per
 * link in the longest dependency chain, and that is the quadratic
 * this design exists to avoid. What remains linear-but-large is
 * memory: the input arrives as one string and the parse holds its
 * lines. The fragment interface below is where that gets fixed, and
 * RESULT records what per-unit compilation still needs.
 *
 * Two assumptions carry the slot argument, and both are guarded at
 * run time rather than trusted. The shared buffer must only be read
 * at constant offsets by generated code and by a named handful of
 * runtime helpers, and no other runtime function may reach into the
 * global area. If a guard trips -- a new runtime helper taking the
 * buffer, a Marshal code table scanning globals, anything this pass
 * has not audited -- every slot counts as live, the pass says so on
 * stderr, and the program still gets its unreachable functions
 * removed. Conservative and loud beats clever and silent. *)

(* ---------- small string helpers (no Str; the binary does not
   link it, and these shapes are regular enough not to want it) ---- *)

(* The compile-perf pass found this allocating a substring on every
   call, and classification calls it several times per line over
   millions of lines. The stdlib version compares in place. *)
let starts_with s p = String.starts_with ~prefix:p s

let trim s =
  let n = String.length s in
  let i = ref 0 and j = ref n in
  while !i < n && (s.[!i] = ' ' || s.[!i] = '\t') do incr i done;
  while !j > !i && (s.[!j - 1] = ' ' || s.[!j - 1] = '\t') do decr j done;
  if !i = 0 && !j = n then s else String.sub s !i (!j - !i)

let is_ident_start c =
  (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c = '_'

let is_ident c = is_ident_start c || (c >= '0' && c <= '9')

let ident_at s i =
  let n = String.length s in
  if i >= n || not (is_ident_start s.[i]) then None
  else begin
    let j = ref i in
    while !j < n && is_ident s.[!j] do incr j done;
    Some (String.sub s i (!j - i), !j)
  end

let tokens s =
  let n = String.length s and acc = ref [] and i = ref 0 in
  while !i < n do
    match ident_at s !i with
    | Some (t, j) -> acc := t :: !acc; i := j
    | None -> incr i
  done;
  List.rev !acc

(* References spelled @name (functions and externs) and &name
   (consts, but also address-of-local in the hand-written runtime,
   which is why the caller filters &name against the const table). *)
let refs_in s =
  let n = String.length s and at = ref [] and amp = ref [] in
  for i = 0 to n - 1 do
    if s.[i] = '@' || s.[i] = '&' then
      match ident_at s (i + 1) with
      | Some (t, _) -> if s.[i] = '@' then at := t :: !at else amp := t :: !amp
      | None -> ()
  done;
  (!at, !amp)

let int_of_digits s =
  (* Offsets and small constants only; a number that does not fit an
     OCaml int is a hash constant or a closinfo, never an offset. *)
  match int_of_string_opt s with Some n -> Some n | None -> None

(* ---------- the parse: items in order, trivia attached ---------- *)

type kind = Extern | Const | Func | Unknown

type item = {
  kind : kind;
  name : string;
  trivia : string list; (* comments and blanks that preceded it *)
  head : string;
  body : string list;
}

(* A fragment is one stretch of SA that was generated together: the
   whole program today, one compilation unit plus its share of the
   runtime once per-unit compilation exists. It is plain data on
   purpose -- strings and lists, nothing with a closure or a table in
   it -- so a build cache can Marshal it to disk and hand it back
   later. The analysis state is rebuilt from fragments every time,
   because liveness is a property of the linked program, not of a
   unit. Names inside a fragment must be unique across the program;
   today the compiler's global counters guarantee that, and making
   them unit-scoped is part of the per-unit work, recorded in
   RESULT rather than assumed here. *)
type fragment = {
  fr_preamble : string list;
  fr_items : item list;
  fr_tail : string list;
}

let item_head line =
  if starts_with line "@extern " then
    Option.map (fun (n, _) -> (Extern, n)) (ident_at line 8)
  else if starts_with line "@const " then
    Option.map (fun (n, _) -> (Const, n)) (ident_at line 7)
  else if starts_with line "@ffi_wrapper " then
    (* The thread entry's spawn wrapper. It is an ordinary function
       to liveness, and saying so is what keeps a program without
       threads from carrying the entry, the trampoline edge and
       bear's thread exits as an unknown item's roots. *)
    Option.map (fun (n, _) -> (Func, n)) (ident_at line 13)
  else if starts_with line "@" then
    match ident_at line 1 with
    | Some (n, j) when j < String.length line && line.[j] = '(' ->
        Some (Func, n)
    | Some (n, _) -> Some (Unknown, n)
    | None -> Some (Unknown, line)
  else None

let parse sa =
  let preamble = ref None and items = ref [] and pending = ref [] in
  let cur = ref None in
  let flush_cur () =
    match !cur with
    | Some (kind, name, trivia, head, body) ->
        items :=
          { kind; name; trivia; head; body = List.rev body } :: !items;
        cur := None
    | None -> ()
  in
  List.iter
    (fun line ->
      let t = trim line in
      if t = "" || starts_with line "//" then pending := line :: !pending
      else
        match item_head line with
        | Some (kind, name) ->
            flush_cur ();
            let trivia = List.rev !pending in
            pending := [];
            (* The comments before the very first item are the file
               header, not that item's documentation, and they stay
               even when the item under them does not. *)
            let trivia =
              match !preamble with
              | None -> preamble := Some trivia; []
              | Some _ -> trivia
            in
            cur := Some (kind, name, trivia, line, [])
        | None -> (
            match !cur with
            | Some (kind, name, trivia, head, body) ->
                (* Trivia between body lines belongs to the body;
                   only trivia that turns out to precede an item
                   travels with that item. *)
                let body = List.fold_left (fun b l -> l :: b) body !pending in
                pending := [];
                cur := Some (kind, name, trivia, head, line :: body)
            | None ->
                (* A line before any item that is not a comment: the
                   compiler does not emit one, so keep it verbatim
                   in the preamble rather than dropping it. *)
                let pre = Option.value !preamble ~default:[] in
                preamble := Some (pre @ List.rev !pending @ [ line ]);
                pending := []))
    (String.split_on_char '\n' sa);
  flush_cur ();
  { fr_preamble = Option.value !preamble ~default:[];
    fr_items = List.rev !items;
    fr_tail = List.rev !pending }

(* ---------- what an instruction is ---------- *)

(* Word 2072 of the shared buffer, in bytes: globals_base_off in
   main.ml. The buffer's own layout (bounce, exception channel,
   identifier counter, builtin identifiers, shared empty array,
   argument area) lives below it and is always a root. *)
let globals_base = 8 * 2072

type iclass =
  | Trivia
  | Root
  | Pure of string (* defines this register, no other effect *)
  | Shadow of string (* mirror store rooting this register *)
  | Slot_store of int
  | Carry_store of int
  | Fresh_store of string (* into a block this function allocated *)

(* The only calls a generated function may lose. All three allocate
   and do nothing else observable to the program: ocaml_alloc zeroes
   a fresh block, ocaml_code_of loads a code pointer out of a vtable,
   ocaml_str_of_const copies a const into a fresh string. Removing a
   dead one does move the collector's own readings -- allocated
   words, collection counts, the verbose log -- and RESULT says so
   plainly, because a program printing Gc.allocated_bytes can see
   the difference even though no OCaml semantics changed. The list
   stays this short on purpose. ocaml_compare, ocaml_hash and the
   length helpers look pure and mostly are, but each addition is an
   audit someone has to redo when the runtime changes, and none of
   them is what makes a program large. ocaml_array_maybe_float
   earned its place the other way: it reads a fresh literal's first
   field and either answers the same block or copies it unboxed, it
   is generated nowhere else, and while it counted as a root every
   dead data table in a program survived whole behind it. *)
let pure_calls =
  [ "ocaml_alloc"; "ocaml_code_of"; "ocaml_str_of_const";
    "ocaml_array_maybe_float" ]

let pure_ops =
  [ "add"; "sub"; "mul"; "sdiv"; "srem"; "udiv"; "urem"; "and"; "or";
    "xor"; "shl"; "lshr"; "ashr"; "eq"; "ne"; "slt"; "sle"; "sgt"; "sge";
    "ult"; "ule"; "ugt"; "uge"; "not"; "fadd"; "fsub"; "fmul"; "fdiv";
    "fneg"; "fptosi"; "sitofp"; "fcmp_gt"; "fcmp_lt"; "fcmp_le"; "fcmp_eq" ]

(* Runtime helpers generated code may hand the shared buffer to.
   Each was read: they touch the bounce flag and argument area, the
   exception channel, and the shared empty array at +176, and none
   of them reads a global slot. ocaml_apply also passes the buffer
   to the closure it calls, which is generated code again, and to
   the lazy closure entries, which touch the exception channel only.
   A new name here is a claim that someone read the helper. *)
let bounce_receivers =
  [ "ocaml_apply"; "ocaml_lazy_force"; "ocaml_lazy_map_val";
    "ocaml_array_make"; "ocaml_array_create_float"; "ocaml_array_sub";
    "ocaml_array_append"; "ocaml_array_concat"; "ocaml_uncaught" ]

(* The two runtime functions allowed to know where the globals start.
   The marker reads every slot to root it, which is exactly why an
   unstored slot has to be a legal immediate; make_bounce fills the
   whole buffer with immediate 1s. Neither makes a slot's value
   observable to the program. *)
let globals_aware = [ "ocaml_gc_mark_bounce"; "ocaml_make_bounce" ]

let generated_name n =
  n = "main" || starts_with n "ocaml_fn_" || starts_with n "ocaml_init_"

let params_of head =
  match (String.index_opt head '(', String.index_opt head ')') with
  | Some i, Some j when j > i + 1 ->
      String.sub head (i + 1) (j - i - 1)
      |> String.split_on_char ','
      |> List.filter_map (fun p ->
             let p = trim p in
             let p =
               if starts_with p "&" then String.sub p 1 (String.length p - 1)
               else p
             in
             Option.map fst (ident_at p 0))
  | _ -> []

(* "r = rhs", when the line has that shape. *)
let definition line =
  let s = trim line in
  match ident_at s 0 with
  | Some (r, j)
    when j + 3 <= String.length s && s.[j] = ' ' && s.[j + 1] = '='
         && s.[j + 2] = ' ' ->
      Some (r, String.sub s (j + 3) (String.length s - j - 3))
  | _ -> None

(* "store base+off, value as ty" and the negative-offset spelling. *)
let store_shape line =
  let s = trim line in
  if not (starts_with s "store ") then None
  else
    match ident_at s 6 with
    | Some (base, j) when j < String.length s && (s.[j] = '+' || s.[j] = '-') ->
        let sign = if s.[j] = '-' then -1 else 1 in
        let k = ref (j + 1) in
        while !k < String.length s && s.[!k] >= '0' && s.[!k] <= '9' do
          incr k
        done;
        if !k = j + 1 then None
        else
          Option.map
            (fun off -> (base, sign * off))
            (int_of_digits (String.sub s (j + 1) (!k - j - 1)))
    | _ -> None

(* "load base+off as ty" as a right-hand side. *)
let load_shape rhs =
  if not (starts_with rhs "load ") then None
  else
    match ident_at rhs 5 with
    | Some (base, j)
      when j < String.length rhs && (rhs.[j] = '+' || rhs.[j] = '-') ->
        let sign = if rhs.[j] = '-' then -1 else 1 in
        let k = ref (j + 1) in
        while !k < String.length rhs && rhs.[!k] >= '0' && rhs.[!k] <= '9' do
          incr k
        done;
        if
          !k = j + 1
          || not
               (!k + 4 <= String.length rhs && rhs.[!k] = ' '
               && rhs.[!k + 1] = 'a' && rhs.[!k + 2] = 's'
               && rhs.[!k + 3] = ' ')
        then None
        else
          Option.map
            (fun off -> (base, sign * off))
            (int_of_digits (String.sub rhs (j + 1) (!k - j - 1)))
    | _ -> None

let call_target rhs =
  (* "call @name(args)" at the start of a right-hand side or a line *)
  let s = if starts_with rhs "call @" then Some rhs else None in
  Option.bind s (fun s -> Option.map fst (ident_at s 6))

let is_integer s =
  let s = trim s in
  let n = String.length s in
  n > 0
  &&
  let i = if s.[0] = '-' then 1 else 0 in
  i < n
  &&
  let ok = ref true in
  for k = i to n - 1 do
    if s.[k] < '0' || s.[k] > '9' then ok := false
  done;
  !ok

type instr = {
  cls : iclass;
  operands : string list; (* registers this line reads *)
  fn_refs : string list;
  const_refs : string list;
  slot_load : int option;
  carry_load : int option;
}

type finfo = {
  f_item : item;
  f_params : string list;
  mutable f_bounce : string option;
  mutable f_instrs : instr array option; (* None until activated *)
  mutable f_kept : bool array;
  f_needed : (string, unit) Hashtbl.t;
  (* Edges out of a register, built at classification: the pure
     definitions, mirrors and fresh-block stores that wake up when
     the register becomes needed. *)
  f_by_reg : (string, int list) Hashtbl.t;
}

type stats = {
  lines_before : int;
  lines_after : int;
  funcs_before : int;
  funcs_after : int;
  consts_before : int;
  consts_after : int;
  externs_before : int;
  externs_after : int;
  slots_live : int;
  slots_total : int;
  init_removed : string list;
  warnings : string list;
}

let stats_to_string s =
  Printf.sprintf
    "dce: %d -> %d lines, functions %d -> %d, consts %d -> %d, \
     externs %d -> %d, global slots %d of %d live, %d init chunks removed%s"
    s.lines_before s.lines_after s.funcs_before s.funcs_after
    s.consts_before s.consts_after s.externs_before s.externs_after
    s.slots_live s.slots_total (List.length s.init_removed)
    (match s.warnings with
     | [] -> ""
     | ws -> "; warnings: " ^ String.concat "; " ws)

(* ---------- the analysis ---------- *)

type action =
  | AFunc of string
  | AConst of string
  | ASlot of int
  | ACarry of string * int (* source chunk, field offset *)
  | AInstr of finfo * int
  | AReg of finfo * string

let eliminate_fragments fragments =
  let items = List.concat_map (fun f -> f.fr_items) fragments in
  let funcs = Hashtbl.create 1024 in
  let consts = Hashtbl.create 1024 in
  let externs = Hashtbl.create 64 in
  let unknowns = ref [] in
  let warnings = ref [] in
  let warn w = if not (List.mem w !warnings) then warnings := w :: !warnings in
  List.iter
    (fun it ->
      match it.kind with
      | Func ->
          if Hashtbl.mem funcs it.name then
            warn
              (Printf.sprintf
                 "duplicate function %s; the later one is kept whole as \
                  an unknown item"
                 it.name);
          if Hashtbl.mem funcs it.name then unknowns := it :: !unknowns
          else
            Hashtbl.add funcs it.name
              { f_item = it;
                f_params = params_of it.head;
                f_bounce = None;
                f_instrs = None;
                f_kept = Array.make (List.length it.body) false;
                f_needed = Hashtbl.create 16;
                f_by_reg = Hashtbl.create 16 }
      | Const when it.body = [] -> Hashtbl.replace consts it.name it
      | Extern when it.body = [] -> Hashtbl.replace externs it.name it
      | _ -> unknowns := it :: !unknowns)
    items;
  (* Where the shared buffer sits in a generated function. A closure
     body takes (closure, args, bounce), an init chunk takes (bounce,
     carry), and main is the one that allocates it. A generated
     function whose head does not match is kept whole, because a
     changed calling convention is not something to guess at. *)
  Hashtbl.iter
    (fun name f ->
      let b =
        if starts_with name "ocaml_fn_" then
          match f.f_params with [ _; _; b ] -> Some b | _ -> None
        else if starts_with name "ocaml_init_" then
          match f.f_params with [ b; _ ] -> Some b | _ -> None
        else if name = "main" then
          List.find_map
            (fun l ->
              match definition l with
              | Some (r, rhs) when rhs = "call @ocaml_make_bounce()" -> Some r
              | _ -> None)
            f.f_item.body
        else None
      in
      f.f_bounce <- b)
    funcs;
  (* Carry edges come from the initialization calls themselves: a
     chunk whose carry argument is the register an earlier chunk
     answered with is that chunk's successor. Nothing about names or
     unit boundaries is assumed, so a unit that splits differently
     still links up. A large program's calls sit in segment
     functions rather than main, and a segment is transparent here:
     the carry a segment answers with is whatever its last call
     answered with, and the carry it was handed is whatever its own
     call site passed, so following a register through those two
     seams reaches the chunk that actually produced the block. A
     register that is neither a call result nor a segment's carry
     is a unit's fresh immediate, which has no producer. *)
  let edge_in = Hashtbl.create 16 and edge_out = Hashtbl.create 16 in
  let init_calls = ref [] in
  let is_segment name = starts_with name "ocaml_init_segment_" in
  Hashtbl.iter
    (fun caller f ->
      if caller = "main" || is_segment caller then
        List.iteri
          (fun k l ->
            match definition l with
            | Some (res, rhs) -> (
                match call_target rhs with
                | Some callee when starts_with callee "ocaml_init_" -> (
                    (* call @ocaml_init_X(bounce, carry) *)
                    match (String.index_opt rhs '(', String.index_opt rhs ')') with
                    | Some i, Some j ->
                        let args =
                          String.sub rhs (i + 1) (j - i - 1)
                          |> String.split_on_char ',' |> List.map trim
                        in
                        (match args with
                         | [ _; carry ] ->
                             init_calls :=
                               (caller, k, res, callee, carry) :: !init_calls
                         | _ -> ())
                    | _ -> ())
                | _ -> ())
            | None -> ())
          f.f_item.body)
    funcs;
  let by_result = Hashtbl.create 16 and site_of = Hashtbl.create 16 in
  List.iter
    (fun (caller, _, res, callee, carry) ->
      Hashtbl.replace by_result (caller, res) callee;
      Hashtbl.replace site_of callee (caller, carry))
    !init_calls;
  let return_reg name =
    match Hashtbl.find_opt funcs name with
    | None -> None
    | Some f ->
        List.find_map
          (fun l ->
            let s = trim l in
            if starts_with s "return " then
              Some (trim (String.sub s 7 (String.length s - 7)))
            else None)
          (List.rev f.f_item.body)
  in
  let carry_param name =
    match Hashtbl.find_opt funcs name with
    | Some f -> ( match f.f_params with [ _; c ] -> Some c | _ -> None)
    | None -> None
  in
  let rec carry_source fuel caller reg =
    if fuel <= 0 then None
    else
      match Hashtbl.find_opt by_result (caller, reg) with
      | Some callee when is_segment callee ->
          Option.bind (return_reg callee) (carry_source (fuel - 1) callee)
      | Some callee -> Some callee
      | None ->
          if is_segment caller && carry_param caller = Some reg then
            Option.bind (Hashtbl.find_opt site_of caller) (fun (c, carry) ->
                carry_source (fuel - 1) c carry)
          else None
  in
  List.iter
    (fun (caller, _, _, callee, carry) ->
      if not (is_segment callee) then
        match carry_source 10000 caller carry with
        | Some src when src <> callee ->
            Hashtbl.replace edge_in callee src;
            Hashtbl.replace edge_out src callee
        | _ -> ())
    !init_calls;
  let live_funcs = Hashtbl.create 1024 in
  let live_consts = Hashtbl.create 1024 in
  let live_externs = Hashtbl.create 64 in
  let live_slots = Hashtbl.create 256 in
  let slot_stores = Hashtbl.create 256 in (* offset -> (finfo * int) list *)
  let slots_seen = Hashtbl.create 256 in
  let slots_all = ref false in
  let carry_live = Hashtbl.create 64 in (* (chunk, offset) *)
  let carry_stores = Hashtbl.create 64 in
  let carry_all = Hashtbl.create 16 in
  let work = ref [] in
  let push a = work := a :: !work in
  let trip_slots why =
    if not !slots_all then begin
      slots_all := true;
      warn
        ("every global slot counts as live: " ^ why
       ^ " (unreachable functions still go; read the helper and add \
          it to the audited list in bin/dce.ml if it only touches the \
          buffer's own layout)");
      Hashtbl.iter
        (fun _ stores -> List.iter (fun (f, k) -> push (AInstr (f, k))) stores)
        slot_stores
    end
  in
  let trip_carry chunk why =
    if not (Hashtbl.mem carry_all chunk) then begin
      Hashtbl.add carry_all chunk ();
      warn (Printf.sprintf "every carry field of %s counts as live: %s" chunk why);
      Hashtbl.iter
        (fun (c, _) stores ->
          if c = chunk then List.iter (fun (f, k) -> push (AInstr (f, k))) stores)
        carry_stores
    end
  in
  let register tbl key v =
    Hashtbl.replace tbl key (v :: Option.value (Hashtbl.find_opt tbl key) ~default:[])
  in
  let pure_memo = Hashtbl.create 256 in
  (* Classification happens on activation, never up front, with one
     exception: an outlined helper may be classified early so its
     caller can ask whether calling it is pure. Classification only
     reads, so the store registration that makes a function part of
     the program waits for activation below. *)
  let rec classify f =
    match f.f_instrs with
    | Some instrs -> instrs
    | None ->
    let instrs = classify_here f in
    f.f_instrs <- Some instrs;
    instrs
  and classify_here f =
    let body = Array.of_list f.f_item.body in
    (* One parse of each line's shape, shared by the three walks
       below. Each walk used to re-trim and re-split every line. *)
    let defs_of = Array.map definition body in
    let stores_of = Array.map store_shape body in
    let bounce = Option.value f.f_bounce ~default:"\000none" in
    let regs = Hashtbl.create 64 in
    List.iter (fun p -> Hashtbl.replace regs p ()) f.f_params;
    let defs = Hashtbl.create 64 in
    Array.iteri
      (fun k _ ->
        match defs_of.(k) with
        | Some (r, _) ->
            Hashtbl.replace regs r ();
            register defs r k
        | None -> ())
      body;
    let alloc_reg r =
      match Hashtbl.find_opt defs r with
      | Some [ k ] -> (
          match defs_of.(k) with
          | Some (_, rhs) -> call_target rhs = Some "ocaml_alloc"
          | None -> false)
      | _ -> false
    in
    (* The carry block this chunk answers with: the final return, when
       it returns a block this chunk allocated. Anything else and the
       chunk simply has no carry stores to reason about. *)
    let carry_out =
      if not (Hashtbl.mem edge_out f.f_item.name) then None
      else
        let rec last k =
          if k < 0 then None
          else
            let s = trim body.(k) in
            if s = "" || starts_with body.(k) "//" then last (k - 1)
            else if starts_with s "return " then
              let r = trim (String.sub s 7 (String.length s - 7)) in
              if alloc_reg r then Some r else None
            else None
        in
        last (Array.length body - 1)
    in
    let carry_param =
      if Hashtbl.mem edge_in f.f_item.name then
        match f.f_params with [ _; c ] -> Some c | _ -> None
      else None
    in
    (* Closures this function builds, by register: the code pointer
       comes out of a vtable and lands in field 0, so a call through
       ocaml_apply on that register has a known target after all.
       Only the outlined-helper question below uses this; an ordinary
       closure call stays a root whatever its target is. *)
    let closure_targets = Hashtbl.create 8 in
    let code_regs = Hashtbl.create 8 in
    Array.iteri
      (fun k l ->
        match defs_of.(k) with
        | Some (r, rhs) when call_target rhs = Some "ocaml_code_of" ->
            let _, amp = refs_in rhs in
            List.iter
              (fun vt ->
                if starts_with vt "VT_" then
                  Hashtbl.replace code_regs r
                    (String.sub vt 3 (String.length vt - 3)))
              amp
        | _ -> (
            match stores_of.(k) with
            | Some (base, 0) -> (
                match tokens (trim l) with
                | _ :: _ :: code :: _ ->
                    Option.iter
                      (Hashtbl.replace closure_targets base)
                      (Hashtbl.find_opt code_regs code)
                | _ -> ())
            | _ -> ()))
      body;
    let pure_apply rhs =
      (* call @ocaml_apply(clos, v_argbuf, n, bounce) on a closure
         built here, whose code is an outlined helper that only
         allocates. *)
      call_target rhs = Some "ocaml_apply"
      &&
      match String.index_opt rhs '(' with
      | Some i -> (
          match ident_at rhs (i + 1) with
          | Some (clos, _) -> (
              match Hashtbl.find_opt closure_targets clos with
              | Some target -> pure_part target
              | None -> false)
          | None -> false)
      | None -> false
    in
    Array.mapi
      (fun k l ->
        let s = trim l in
        let def = defs_of.(k) in
        let text = match def with Some (_, rhs) -> rhs | None -> s in
        let fn_refs, amp = refs_in l in
        (* A definition's trimmed line is exactly "r = rhs", so its
           tokens are r in front of the right-hand side's; tokenizing
           both spellings walked every definition twice. *)
        let text_toks = tokens text in
        let toks =
          match def with Some (r, _) -> r :: text_toks | None -> text_toks
        in
        let instr cls =
          { cls;
            operands =
              (match cls with
               | Trivia -> []
               | _ -> List.filter (Hashtbl.mem regs) text_toks);
            fn_refs = (match cls with Trivia -> [] | _ -> fn_refs);
            const_refs =
              (match cls with
               | Trivia -> []
               | _ -> List.filter (Hashtbl.mem consts) amp);
            slot_load =
              (match def with
               | Some (_, rhs) -> (
                   match load_shape rhs with
                   | Some (b, off) when b = bounce && off >= globals_base ->
                       Some off
                   | _ -> None)
               | None -> None);
            carry_load =
              (match (def, carry_param) with
               | Some (_, rhs), Some cp -> (
                   match load_shape rhs with
                   | Some (b, off) when b = cp -> Some off
                   | _ -> None)
               | _ -> None) }
        in
        (* Guards first, while the line is in hand. The buffer may be
           loaded and stored at constant offsets, and it may be
           handed to an audited helper or an init chunk. Any other
           appearance -- arithmetic on it, a copy, a store of it into
           memory, a call this pass has not read -- means someone
           could reach a slot this analysis cannot see. *)
        (if f.f_bounce <> None && List.mem bounce toks then
           let allowed =
             match stores_of.(k) with
             | Some (b, _) when b = bounce -> true
             | _ -> (
                 match def with
                 | Some (r, _) when r = bounce -> true (* main's make_bounce *)
                 | Some (_, rhs) -> (
                     match load_shape rhs with
                     | Some (b, _) when b = bounce -> true
                     | _ -> (
                         match call_target rhs with
                         | Some c ->
                             List.mem c bounce_receivers
                             || starts_with c "ocaml_init_"
                         | None -> false))
                 | None -> (
                     match call_target s with
                     | Some c ->
                         List.mem c bounce_receivers || starts_with c "ocaml_init_"
                     | None -> false))
           in
           if not allowed then
             trip_slots
               (Printf.sprintf "%s uses the shared buffer in a shape the \
                                pass has not audited (%s)"
                  f.f_item.name s));
        (* The carry guards are the same idea at a smaller scale: the
           incoming block is only loaded field by field, and the
           outgoing one is only filled, mirrored and returned. *)
        (match carry_param with
         | Some cp when List.mem cp toks ->
             let ok =
               match def with
               | Some (_, rhs) -> (
                   (* The rooting copy counts too: it keeps the block
                      alive for the collector and reads no field. *)
                   rhs = "add " ^ cp ^ ", 0"
                   || (match load_shape rhs with
                       | Some (b, _) -> b = cp
                       | None -> false))
               | None -> false
             in
             if not ok then
               trip_carry (Hashtbl.find edge_in f.f_item.name)
                 (Printf.sprintf "%s uses its carry block as a whole (%s)"
                    f.f_item.name s)
         | _ -> ());
        (match carry_out with
         | Some co when List.mem co text_toks ->
             let ok =
               match stores_of.(k) with
               | Some (b, _) -> b = co || b = "v_shadow"
               | None -> s = "return " ^ co
             in
             if not ok then
               trip_carry f.f_item.name
                 (Printf.sprintf "its carry block escapes (%s)" s)
         | _ -> ());
        let cls =
          if s = "" || starts_with l "//" then Trivia
          else if
            String.length s > 1
            && s.[String.length s - 1] = ':'
            && ident_at s 0 |> Option.map snd = Some (String.length s - 1)
          then Trivia (* labels always stay; SA wants one after a terminator *)
          else
            match stores_of.(k) with
            | Some ("v_shadow", _) -> (
                (* store v_shadow+off, r as i64 *)
                match toks with
                | _ :: _ :: r :: _ -> Shadow r
                | _ -> Root)
            | Some (base, off) when base = bounce && off >= globals_base ->
                Slot_store off
            | Some (base, off) when Some base = carry_out -> Carry_store off
            | Some (base, _) when alloc_reg base -> Fresh_store base
            | Some _ -> Root
            | None -> (
                match def with
                | Some (r, rhs) -> (
                    match call_target rhs with
                    | Some c ->
                        if List.mem c pure_calls || pure_apply rhs then Pure r
                        else Root
                    | None ->
                        if load_shape rhs <> None || is_integer rhs then Pure r
                        else
                          let first =
                            match String.index_opt rhs ' ' with
                            | Some i -> String.sub rhs 0 i
                            | None -> rhs
                          in
                          (* Division is on the pure list because the
                             generator guards it: the branch that
                             raises Division_by_zero is a root and
                             stays, so dropping an unused quotient
                             cannot drop the exception. Loads are pure
                             for a related reason -- generated loads
                             read blocks a test already validated, and
                             a checked recursive-module field keeps its
                             null test, which needs the loaded word. *)
                          if List.mem first pure_ops then Pure r else Root)
                | None -> Root)
        in
        let ins = instr cls in
        (match cls with
         | Pure r | Shadow r | Fresh_store r -> register f.f_by_reg r k
         | _ -> ());
        ins)
      body
  (* Whether an outlined helper only allocates. Outlining is how the
     generator keeps functions under sci's limit, and it hides pure
     data behind an ordinary call: a thousand string literals in a
     list become a tree of helpers, each called through ocaml_apply,
     so without this question an unused data table survives whole
     while an unused function does not. The criteria stay literal.
     The helper's name must be an outline helper, every instruction
     must be pure, a mirror, a store into its own fresh block, or
     the frame and control plumbing around those, and every jump
     must go forward -- a backward jump is a loop, and a dead
     [while true] is a program that does not terminate, not dead
     code. Anything that can raise fails on its own: raising stores
     into the exception channel, and that store is a root this list
     does not allow. A call inside the helper is pure only by the
     same rule that applies everywhere, so a tree of data helpers
     settles from the leaves, and one real call anywhere in it keeps
     the whole tree. An array_fill helper is the same question with
     one more allowed store: the block it was handed, which the
     generator only ever passes fresh and threads back through the
     call's result, so a fill nobody reads the result of built a
     table nobody can reach. *)
  and pure_part name =
    if
      not
        (starts_with name "ocaml_fn_part_"
        || starts_with name "ocaml_fn_array_fill_")
    then false
    else
      match Hashtbl.find_opt pure_memo name with
      | Some b -> b
      | None ->
          (* A cycle answers false. Outline helpers form a tree, so a
             cycle means the shape changed under us. *)
          Hashtbl.add pure_memo name false;
          let b =
            match Hashtbl.find_opt funcs name with
            | Some f when f.f_bounce <> None ->
                let instrs = classify f in
                let body = Array.of_list f.f_item.body in
                let labels = Hashtbl.create 16 in
                Array.iteri
                  (fun k l ->
                    let s = trim l in
                    if
                      String.length s > 1
                      && s.[String.length s - 1] = ':'
                      && Option.map snd (ident_at s 0)
                         = Some (String.length s - 1)
                    then
                      Hashtbl.replace labels
                        (String.sub s 0 (String.length s - 1)) k)
                  body;
                let forward k l =
                  List.for_all
                    (fun t ->
                      match Hashtbl.find_opt labels t with
                      | Some j -> j > k
                      | None -> true)
                    (tokens l)
                in
                (* The block an array_fill helper may store into: its
                   first capture, and whatever a nested fill answered
                   with, since the generator threads the block
                   through those results. An apply that is not pure
                   fails the root check below on its own, so naming
                   its result here cannot launder an effect. *)
                let array_regs =
                  if not (starts_with name "ocaml_fn_array_fill_") then []
                  else
                    let clos =
                      match f.f_params with [ c; _; _ ] -> Some c | _ -> None
                    in
                    Array.fold_left
                      (fun acc l ->
                        match definition l with
                        | Some (r, rhs) -> (
                            match (load_shape rhs, clos) with
                            | Some (b, 24), Some c when b = c -> r :: acc
                            | _ ->
                                if call_target rhs = Some "ocaml_apply"
                                then r :: acc
                                else acc)
                        | None -> acc)
                      [] body
                in
                let ok = ref true in
                Array.iteri
                  (fun k ins ->
                    match ins.cls with
                    | Trivia | Pure _ | Shadow _ | Fresh_store _ -> ()
                    | Slot_store _ | Carry_store _ -> ok := false
                    | Root ->
                        let s = trim body.(k) in
                        let allowed =
                          starts_with s "return"
                          || ((starts_with s "jmp " || starts_with s "br ")
                              && forward k s)
                          || (match store_shape s with
                              | Some ("v_argbuf", _) -> true
                              | Some (base, _) -> List.mem base array_regs
                              | None -> false)
                          || (match definition s with
                              | Some ("v_shadow", rhs) ->
                                  call_target rhs
                                  = Some "ocaml_gc_shadow_push"
                              | Some ("v_argbuf", rhs) ->
                                  starts_with rhs "stack_alloc "
                              | _ -> false)
                        in
                        if not allowed then ok := false)
                  instrs;
                !ok
            | _ -> false
          in
          Hashtbl.replace pure_memo name b;
          b
  in
  let activate name =
    if not (Hashtbl.mem live_funcs name) then
      match Hashtbl.find_opt funcs name with
      | None -> if Hashtbl.mem externs name then Hashtbl.replace live_externs name ()
      | Some f ->
          Hashtbl.add live_funcs name ();
          if generated_name name && f.f_bounce <> None then begin
            let instrs = classify f in
            Array.iteri
              (fun k ins ->
                match ins.cls with
                | Trivia -> f.f_kept.(k) <- true
                | Root -> push (AInstr (f, k))
                | Slot_store off ->
                    Hashtbl.replace slots_seen off ();
                    register slot_stores off (f, k);
                    if !slots_all || Hashtbl.mem live_slots off then
                      push (AInstr (f, k))
                | Carry_store off ->
                    register carry_stores (f.f_item.name, off) (f, k);
                    if
                      Hashtbl.mem carry_all f.f_item.name
                      || Hashtbl.mem carry_live (f.f_item.name, off)
                    then push (AInstr (f, k))
                | _ -> ())
              instrs
          end
          else begin
            (* Hand-written runtime, or a generated function whose
               shape changed: whole or not at all. A runtime function
               that knows where the globals start and is not one of
               the two audited ones trips the slot guard, because it
               may be reading slots by a computed offset. *)
            Array.fill f.f_kept 0 (Array.length f.f_kept) true;
            List.iter
              (fun l ->
                if
                  (not (List.mem name globals_aware))
                  && (let s = string_of_int globals_base in
                      let n = String.length l and m = String.length s in
                      let rec go i =
                        i + m <= n && (String.sub l i m = s || go (i + 1))
                      in
                      go 0)
                then
                  trip_slots
                    (Printf.sprintf
                       "runtime function %s mentions the global area (%s)"
                       name (trim l));
                let fn_refs, amp = refs_in l in
                List.iter (fun r -> push (AFunc r)) fn_refs;
                List.iter
                  (fun c -> if Hashtbl.mem consts c then push (AConst c))
                  amp)
              f.f_item.body
          end
  in
  (* Unknown items are roots with all their references, so a shape a
     later section adds -- a Marshal code table is the obvious one --
     keeps whatever it names until someone teaches this pass what it
     is. *)
  List.iter
    (fun it ->
      List.iter
        (fun l ->
          let fn_refs, amp = refs_in l in
          List.iter (fun r -> push (AFunc r)) fn_refs;
          List.iter (fun c -> if Hashtbl.mem consts c then push (AConst c)) amp)
        (it.head :: it.body))
    !unknowns;
  if Hashtbl.mem funcs "main" then push (AFunc "main")
  else warn "no main in the generated SA; nothing is removed";
  let rec run () =
    match !work with
    | [] -> ()
    | a :: rest ->
        work := rest;
        (match a with
         | AFunc n -> activate n
         | AConst n ->
             if not (Hashtbl.mem live_consts n) then begin
               Hashtbl.add live_consts n ();
               (* A vtable const is the only way code becomes a value,
                  so this edge is the whole closure story: partial
                  application copies a closure that already exists,
                  the trampoline calls through field 0, and a
                  functor or a first-class package is a block of
                  words whose closures were built somewhere kept. *)
               match Hashtbl.find_opt consts n with
               | Some it ->
                   let fn_refs, _ = refs_in it.head in
                   List.iter (fun r -> push (AFunc r)) fn_refs
               | None -> ()
             end
         | ASlot off ->
             if not (Hashtbl.mem live_slots off) then begin
               Hashtbl.add live_slots off ();
               List.iter
                 (fun (f, k) -> push (AInstr (f, k)))
                 (Option.value (Hashtbl.find_opt slot_stores off) ~default:[])
             end
         | ACarry (chunk, off) ->
             if not (Hashtbl.mem carry_live (chunk, off)) then begin
               Hashtbl.add carry_live (chunk, off) ();
               List.iter
                 (fun (f, k) -> push (AInstr (f, k)))
                 (Option.value
                    (Hashtbl.find_opt carry_stores (chunk, off))
                    ~default:[])
             end
         | AReg (f, r) ->
             if not (Hashtbl.mem f.f_needed r) then begin
               Hashtbl.add f.f_needed r ();
               List.iter
                 (fun k -> push (AInstr (f, k)))
                 (Option.value (Hashtbl.find_opt f.f_by_reg r) ~default:[])
             end
         | AInstr (f, k) ->
             if not f.f_kept.(k) then begin
               f.f_kept.(k) <- true;
               match f.f_instrs with
               | None -> ()
               | Some instrs ->
                   let ins = instrs.(k) in
                   List.iter (fun r -> push (AReg (f, r))) ins.operands;
                   List.iter (fun r -> push (AFunc r)) ins.fn_refs;
                   List.iter (fun c -> push (AConst c)) ins.const_refs;
                   Option.iter (fun off -> push (ASlot off)) ins.slot_load;
                   Option.iter
                     (fun off ->
                       match Hashtbl.find_opt edge_in f.f_item.name with
                       | Some src -> push (ACarry (src, off))
                       | None -> ())
                     ins.carry_load
             end);
        run ()
  in
  run ();
  (* Initialization chunks with nothing left in them. The criteria
     are deliberately literal: a shadow frame, at most the allocation
     or immediate it answers with, its mirror, and one return. A chunk
     holding an exception declaration does not qualify, because the
     identifier counter is a root -- a dead exception still consumes
     its unique number, so the numbers of the live ones do not move.
     Replacing the call with the immediate is safe because the only
     reader of the result is the next chunk's carry loads, and those
     are dead by the time the chunk is empty. *)
  let init_refs = Hashtbl.create 16 in
  Hashtbl.iter
    (fun name f ->
      if Hashtbl.mem live_funcs name then
        match f.f_instrs with
        | Some instrs ->
            Array.iteri
              (fun k ins ->
                if f.f_kept.(k) then
                  List.iter
                    (fun r ->
                      if starts_with r "ocaml_init_" then
                        register init_refs r (name, k))
                    ins.fn_refs)
              instrs
        | None -> ())
    funcs;
  let removed_init = ref [] in
  let main_rewrites = Hashtbl.create 16 in
  List.iter
    (fun (caller, k, res, callee, _) ->
      match Hashtbl.find_opt funcs callee with
      | Some f when Hashtbl.mem live_funcs callee && f.f_instrs <> None ->
          let body = Array.of_list f.f_item.body in
          let kept_lines =
            Array.to_list (Array.mapi (fun i l -> (i, l)) body)
            |> List.filter (fun (i, _) -> f.f_kept.(i))
            |> List.map (fun (_, l) -> trim l)
            |> List.filter (fun s ->
                   s <> ""
                   && not
                        (String.length s > 1
                        && s.[String.length s - 1] = ':'
                        && Option.map snd (ident_at s 0) = Some (String.length s - 1)))
          in
          let harmless s =
            (match definition s with
             | Some ("v_shadow", rhs) -> call_target rhs = Some "ocaml_gc_shadow_push"
             | Some (_, rhs) ->
                 is_integer rhs || call_target rhs = Some "ocaml_alloc"
             | None -> false)
            || (match store_shape s with Some ("v_shadow", _) -> true | _ -> false)
            || starts_with s "return "
          in
          let returns = List.filter (fun s -> starts_with s "return") kept_lines in
          if
            List.length returns = 1 && List.for_all harmless kept_lines
            && Option.value (Hashtbl.find_opt init_refs callee) ~default:[]
               = [ (caller, k) ]
          then begin
            removed_init := callee :: !removed_init;
            Hashtbl.remove live_funcs callee;
            Hashtbl.replace main_rewrites (caller, k) res
          end
      | _ -> ())
    !init_calls;
  (* Printing preserves the original order and the original lines.
     The pass deletes; it does not renumber slots, shadow frames,
     registers or consts, because every renumbering is a chance to
     introduce the bug this pass exists to not have, and the backend
     does not care that the numbers have holes in them. *)
  let out = Buffer.create 65536 in
  let lines_after = ref 0 in
  let emit_line l =
    Buffer.add_string out l;
    Buffer.add_char out '\n';
    incr lines_after
  in
  (* Lines are counted the way wc -l counts the file the caller
     writes, so the final empty tail piece is not a line. *)
  let emit_lines ls = List.iter emit_line ls in
  List.iteri
    (fun fi fr ->
      emit_lines fr.fr_preamble;
      List.iter
        (fun it ->
          let keep =
            match it.kind with
            | Func ->
                (match Hashtbl.find_opt funcs it.name with
                 | Some f when f.f_item == it -> Hashtbl.mem live_funcs it.name
                 | _ -> true (* duplicate, kept as unknown *))
            | Const when it.body = [] -> Hashtbl.mem live_consts it.name
            | Extern when it.body = [] -> Hashtbl.mem live_externs it.name
            | _ -> true
          in
          if keep then begin
            emit_lines it.trivia;
            emit_line it.head;
            match (it.kind, Hashtbl.find_opt funcs it.name) with
            | Func, Some f when f.f_item == it ->
                List.iteri
                  (fun k l ->
                    if f.f_kept.(k) then
                      match
                        Hashtbl.find_opt main_rewrites (it.name, k)
                      with
                      | Some res -> emit_line (Printf.sprintf "    %s = 1" res)
                      | None -> emit_line l)
                  it.body
            | _ -> emit_lines it.body
          end)
        fr.fr_items;
      (* Every fragment but the last contributes its tail as lines;
         the last tail's final empty piece is the file's last newline,
         which emit_line has already written. *)
      let tail =
        if fi = List.length fragments - 1 then
          match List.rev fr.fr_tail with "" :: rest -> List.rev rest | _ -> fr.fr_tail
        else fr.fr_tail
      in
      emit_lines tail)
    fragments;
  let count_lines ls = List.length ls in
  let lines_before =
    List.fold_left
      (fun a fr ->
        a + count_lines fr.fr_preamble
        + List.fold_left
            (fun a it -> a + count_lines it.trivia + 1 + count_lines it.body)
            0 fr.fr_items
        + count_lines fr.fr_tail)
      0 fragments
    - (match List.rev fragments with
       | { fr_tail; _ } :: _ -> (match List.rev fr_tail with "" :: _ -> 1 | _ -> 0)
       | [] -> 0)
  in
  ( Buffer.contents out,
    { lines_before;
      lines_after = !lines_after;
      funcs_before = Hashtbl.length funcs;
      funcs_after = Hashtbl.length live_funcs;
      consts_before = Hashtbl.length consts;
      consts_after = Hashtbl.length live_consts;
      externs_before = Hashtbl.length externs;
      externs_after = Hashtbl.length live_externs;
      slots_live = (if !slots_all then Hashtbl.length slots_seen else Hashtbl.length live_slots);
      slots_total = Hashtbl.length slots_seen;
      init_removed = List.rev !removed_init;
      warnings = List.rev !warnings } )

let eliminate sa = eliminate_fragments [ parse sa ]
