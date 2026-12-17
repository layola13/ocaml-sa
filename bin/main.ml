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

let unsupported loc fmt =
  Printf.ksprintf (fun s -> raise (Unsupported (loc, s))) fmt

(* ---------- types ---------- *)

(* What a type means for code generation. Scalars and type variables
   live in one i64 word. A type variable is safe to erase here only
   because heap and function values cannot enter the subset: every
   boundary (call argument, let binding, function signature) refuses
   them, so an opaque word always holds an int, bool, char or unit. *)
type ty =
  | TInt
  | TBool
  | TUnit
  | TChar
  | TOpaque
  | TString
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
  | TFloat -> "float"
  | TArrow -> "a function"
  | THeap s | TOther s -> s

let classify env t =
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
      else THeap (Path.name p)
  | Types.Tobject _ -> TOther "object"
  | Types.Tvariant _ -> THeap "polymorphic variant"
  | Types.Tpackage _ -> TOther "first-class module"
  | _ -> TOther (Format.asprintf "%a" Printtyp.type_expr t)

let is_word = function
  | TInt | TBool | TUnit | TChar | TOpaque -> true
  | _ -> false

(* Refuse a type that does not fit in a word, with a diagnostic that
   names the actual reason. [what] says where the value sits. *)
let require_word loc what env t =
  let c = classify env t in
  if is_word c then c
  else
    match c with
    | TString ->
        unsupported loc
          "string value in %s (dynamic strings need the heap-value section)"
          what
    | TArrow ->
        unsupported loc
          "higher-order functions need closures: %s has a function type" what
    | TFloat -> unsupported loc "float in %s (floats are not in this slice)" what
    | THeap s ->
        unsupported loc "%s in %s (heap values are not in this slice)" s what
    | _ -> unsupported loc "%s in %s" (ty_name c) what

(* ---------- emitter state ---------- *)

type func = { buf : Buffer.t; mutable tmp : int; mutable lab : int }

let new_func () = { buf = Buffer.create 1024; tmp = 0; lab = 0 }

let fresh f =
  f.tmp <- f.tmp + 1;
  Printf.sprintf "t%d" f.tmp

let fresh_label f base =
  f.lab <- f.lab + 1;
  Printf.sprintf "L_%s_%d" base f.lab

let emit f fmt =
  Printf.ksprintf (fun s -> Buffer.add_string f.buf ("    " ^ s ^ "\n")) fmt

let label f l = Buffer.add_string f.buf (l ^ ":\n")

let consts : (string * string) list ref = ref []

let add_const s =
  match List.find_opt (fun (_, v) -> v = s) !consts with
  | Some (n, _) -> n
  | None ->
      let n = Printf.sprintf "OCAML_STR_%d" (List.length !consts) in
      consts := !consts @ [ (n, s) ];
      n

let escape_sa s =
  let b = Buffer.create (String.length s * 2) in
  String.iter
    (fun c ->
      match c with
      | '\n' -> Buffer.add_string b "\\n"
      | '\t' -> Buffer.add_string b "\\t"
      | '\r' -> Buffer.add_string b "\\r"
      | '"' -> Buffer.add_string b "\\\""
      | '\\' -> Buffer.add_string b "\\\\"
      | c when Char.code c >= 0x20 && Char.code c < 0x7f -> Buffer.add_char b c
      | c -> Printf.bprintf b "\\x%02x" (Char.code c))
    s;
  Buffer.contents b

let sanitize s =
  String.map
    (fun c ->
      if (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
         || (c >= '0' && c <= '9') || c = '_'
      then c else '_')
    s

let var_counter = ref 0

let rename name =
  incr var_counter;
  Printf.sprintf "v_%s_%d" (sanitize name) !var_counter

(* ---------- environment ---------- *)

(* A local ref is a stack slot, not a register, and it may not escape:
   its type is a heap type, so function signatures already refuse it. *)
type binding = Reg of string | Slot of string
type env = (Ident.t * binding) list

let lookup env id =
  List.find_map (fun (i, b) -> if Ident.same i id then Some b else None) env

(* Top-level functions keyed by Ident, never by name. Two functions can
   share a spelling after shadowing, and Stdlib values have different
   Paths altogether, so this table cannot confuse them. *)
type func_sig = { sa_name : string; arity : int; display : string }

let functions : (Ident.t * func_sig) list ref = ref []

let find_func id =
  List.find_map
    (fun (i, s) -> if Ident.same i id then Some s else None)
    !functions

let stdlib_name = function
  | Path.Pdot (Path.Pident id, s) when Ident.name id = "Stdlib" -> Some s
  | _ -> None

(* ---------- constant strings ---------- *)

let rec const_string e =
  match e.exp_desc with
  | Texp_constant (Const_string (s, _, _)) -> Some s
  | Texp_apply
      ( { exp_desc = Texp_ident (p, _, _); _ },
        [ (Nolabel, Some a); (Nolabel, Some b) ] )
    when stdlib_name p = Some "^" -> (
      match (const_string a, const_string b) with
      | Some x, Some y -> Some (x ^ y)
      | _ -> None)
  | _ -> None

let trunc63 f r =
  let a = fresh f in
  emit f "%s = shl %s, 1" a r;
  let b = fresh f in
  emit f "%s = ashr %s, 1" b a;
  b

let const_reg f n =
  let r = fresh f in
  emit f "%s = %Ld" r n;
  r

let unit_pat pat =
  match pat.pat_desc with
  | Tpat_construct (_, cstr, [], _) -> cstr.Types.cstr_name = "()"
  | _ -> false

(* ---------- patterns, scalar match ---------- *)

(* A pattern test is either always true, or a register holding 0/1.
   Bindings are collected, not emitted, so the caller can emit them
   only on the path where the pattern matched. *)
type pat_test = Always | Test of string

let rec pat_test f scrut pat : pat_test * (Ident.t * string) list =
  let loc = pat.pat_loc in
  match pat.pat_desc with
  | Tpat_any -> (Always, [])
  | Tpat_var (id, _) ->
      let _ = require_word loc "a pattern variable" pat.pat_env pat.pat_type in
      (Always, [ (id, scrut) ])
  | Tpat_alias (p, id, _) ->
      let t, bs = pat_test f scrut p in
      (t, (id, scrut) :: bs)
  | Tpat_constant (Const_int n) ->
      let r = fresh f in
      emit f "%s = eq %s, %d" r scrut n;
      (Test r, [])
  | Tpat_constant (Const_char c) ->
      let r = fresh f in
      emit f "%s = eq %s, %d" r scrut (Char.code c);
      (Test r, [])
  | Tpat_constant (Const_string _) ->
      unsupported loc
        "string value in a pattern (dynamic strings need the heap-value section)"
  | Tpat_constant _ ->
      unsupported loc "this literal pattern (floats and sized ints are not in this slice)"
  | Tpat_construct (_, cstr, [], _) -> (
      match (cstr.Types.cstr_name, classify pat.pat_env pat.pat_type) with
      | "()", TUnit -> (Always, [])
      | "true", TBool ->
          let r = fresh f in
          emit f "%s = eq %s, 1" r scrut;
          (Test r, [])
      | "false", TBool ->
          let r = fresh f in
          emit f "%s = eq %s, 0" r scrut;
          (Test r, [])
      | name, _ ->
          unsupported loc
            "constructor %s in a pattern (variants and lists are not in this slice)"
            name)
  | Tpat_or (a, b, _) ->
      let ta, ba = pat_test f scrut a in
      let tb, bb = pat_test f scrut b in
      if ba <> [] || bb <> [] then
        unsupported loc "bindings in an or-pattern (not in this slice)";
      (match (ta, tb) with
       | Always, _ | _, Always -> (Always, [])
       | Test x, Test y ->
           let r = fresh f in
           emit f "%s = or %s, %s" r x y;
           (Test r, []))
  | Tpat_tuple _ -> unsupported loc "tuple pattern (heap values are not in this slice)"
  | Tpat_record _ -> unsupported loc "record pattern (heap values are not in this slice)"
  | Tpat_array _ -> unsupported loc "array pattern"
  | Tpat_variant _ -> unsupported loc "polymorphic variant pattern"
  | Tpat_lazy _ -> unsupported loc "lazy pattern"
  | Tpat_construct (_, cstr, _, _) ->
      unsupported loc
        "constructor %s in a pattern (variants and lists are not in this slice)"
        cstr.Types.cstr_name

(* Register copies go through add 0, never a plain assignment.
   The Referee treats a plain assignment as consuming its source, so
   a match guard that binds n and then falls through would find the
   scrutinee already moved. An op result is an ephemeral scalar and
   leaves the source alone. We learned this from a UseAfterMove on
   the guard corpus, not from the docs. *)
let bind_pat f env bs =
  List.fold_left
    (fun env (id, r) ->
      let v = rename (Ident.name id) in
      emit f "%s = add %s, 0" v r;
      (id, Reg v) :: env)
    env bs

(* ---------- code generation ---------- *)

let rec gen f (env : env) e : string =
  let loc = e.exp_loc in
  match e.exp_desc with
  | Texp_constant (Const_int n) -> const_reg f (Int64.of_int n)
  | Texp_constant (Const_char c) -> const_reg f (Int64.of_int (Char.code c))
  | Texp_constant (Const_string _) ->
      unsupported loc
        "string value (only literal arguments to print_string/print_endline \
         are in this slice; dynamic strings need the heap-value section)"
  | Texp_constant _ ->
      unsupported loc "this literal (floats and sized ints are not in this slice)"
  | Texp_construct (_, cstr, []) -> (
      match (cstr.Types.cstr_name, classify e.exp_env e.exp_type) with
      | "true", TBool -> const_reg f 1L
      | "false", TBool -> const_reg f 0L
      | "()", TUnit -> const_reg f 0L
      | name, _ ->
          unsupported loc "constructor %s (variants and lists are not in this slice)" name)
  | Texp_construct (_, cstr, _) ->
      unsupported loc "constructor %s (variants and lists are not in this slice)"
        cstr.Types.cstr_name
  | Texp_ident (path, _, _) -> (
      match path with
      | Path.Pident id -> (
          match lookup env id with
          | Some (Reg r) -> r
          | Some (Slot _) ->
              unsupported loc
                "ref %s used as a value (local refs may not escape in this slice)"
                (Ident.name id)
          | None ->
              if find_func id <> None then
                unsupported loc
                  "function %s used as a value (closures are not in this slice)"
                  (Ident.name id)
              else
                unsupported loc
                  "value %s from an outer scope (globals and closures are not in this slice)"
                  (Ident.name id))
      | _ -> (
          match stdlib_name path with
          | Some "max_int" -> const_reg f 4611686018427387903L
          | Some "min_int" -> const_reg f (-4611686018427387904L)
          | Some s ->
              unsupported loc
                "Stdlib.%s used as a value (closures are not in this slice)" s
          | None ->
              unsupported loc "qualified name %s (modules are not in this slice)"
                (Path.name path)))
  | Texp_let (Nonrecursive, bindings, body) ->
      let env = List.fold_left (gen_binding f) env bindings in
      gen f env body
  | Texp_let (Recursive, _, _) ->
      unsupported loc "local let rec (needs closure conversion; top-level let rec works)"
  | Texp_ifthenelse (cond, then_e, else_e) ->
      let c = gen f env cond in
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
      let b = match else_e with Some e -> gen f env e | None -> const_reg f 0L in
      emit f "%s = add %s, 0" r b;
      emit f "jmp %s" lj;
      label f lj;
      r
  | Texp_match (scrut, cases, _) ->
      let _ =
        require_word scrut.exp_loc "a match scrutinee" scrut.exp_env scrut.exp_type
      in
      let s = gen f env scrut in
      let r = fresh f in
      let lj = fresh_label f "MJOIN" in
      gen_cases f env s cases
        ~branch:(fun env e ->
          let v = gen f env e in
          emit f "%s = add %s, 0" r v;
          emit f "jmp %s" lj);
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
      let c = gen f env cond in
      emit f "br %s -> %s, %s" c lb le;
      label f lb;
      let _ = gen f env body in
      emit f "jmp %s" lc;
      label f le;
      const_reg f 0L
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
      emit f "%s = %s %s, 1" n (match dir with Upto -> "add" | Downto -> "sub") i;
      emit f "%s = add %s, 0" i n;
      emit f "jmp %s" lc;
      label f le;
      const_reg f 0L
  | Texp_assert e ->
      let c = gen f env e in
      let lo = fresh_label f "AOK" in
      let lp = fresh_label f "AFAIL" in
      emit f "br %s -> %s, %s" c lo lp;
      label f lp;
      emit f "panic(3)";
      label f lo;
      const_reg f 0L
  | Texp_open (_, e) -> gen f env e
  | Texp_apply (fn, args) -> gen_apply f env loc fn args
  | Texp_function _ ->
      unsupported loc "anonymous function (closures are not in this slice)"
  | Texp_tuple _ -> unsupported loc "tuple (heap values are not in this slice)"
  | Texp_record _ -> unsupported loc "record (heap values are not in this slice)"
  | Texp_field _ -> unsupported loc "record field access (heap values are not in this slice)"
  | Texp_try _ -> unsupported loc "try/with (exceptions are not in this slice)"
  | Texp_array _ -> unsupported loc "array literal (heap values are not in this slice)"
  | Texp_lazy _ -> unsupported loc "lazy"
  | Texp_object _ -> unsupported loc "object"
  | Texp_new _ -> unsupported loc "new"
  | Texp_send _ -> unsupported loc "method call"
  | Texp_setfield _ -> unsupported loc "record field assignment"
  | Texp_override _ -> unsupported loc "object override"
  | Texp_letmodule _ -> unsupported loc "let module (modules are not in this slice)"
  | Texp_letexception _ -> unsupported loc "let exception"
  | Texp_pack _ -> unsupported loc "first-class module"
  | Texp_letop _ -> unsupported loc "let operator"
  | Texp_unreachable -> unsupported loc "unreachable"
  | Texp_variant _ -> unsupported loc "polymorphic variant"
  | Texp_instvar _ | Texp_setinstvar _ -> unsupported loc "instance variable"
  | Texp_extension_constructor _ -> unsupported loc "extension constructor"

and gen_cases f env scrut cases ~branch =
  match cases with
  | [] ->
      (* Guards can make an exhaustive match fall through. OCaml
         raises Match_failure; until exceptions land we stop loudly
         with panic, and RESULT records the difference. *)
      emit f "panic(4)"
  | case :: rest -> (
      (* Or-patterns, including char ranges like 'a'..'z', stay at
         the computation level after type checking. Push them back
         down to value patterns; a real exception pattern refuses. *)
      let rec value_pat (p : computation general_pattern) : pattern =
        match p.pat_desc with
        | Tpat_value v -> (v :> pattern)
        | Tpat_or (a, b, row) ->
            { p with pat_desc = Tpat_or (value_pat a, value_pat b, row) }
        | _ ->
            unsupported p.pat_loc
              "exception pattern (exceptions are not in this slice)"
      in
      let pat = value_pat case.c_lhs in
      let test, bs = pat_test f scrut pat in
      match (test, case.c_guard, rest) with
      | Always, None, _ ->
          let env = bind_pat f env bs in
          branch env case.c_rhs
      | _ ->
          let lcase = fresh_label f "CASE" in
          let lnext = fresh_label f "NEXT" in
          (match test with
           | Always -> emit f "jmp %s" lcase
           | Test r -> emit f "br %s -> %s, %s" r lcase lnext);
          label f lcase;
          let env' = bind_pat f env bs in
          (match case.c_guard with
           | None -> branch env' case.c_rhs
           | Some g ->
               let c = gen f env' g in
               let lbody = fresh_label f "GUARD" in
               emit f "br %s -> %s, %s" c lbody lnext;
               label f lbody;
               branch env' case.c_rhs);
          label f lnext;
          gen_cases f env scrut rest ~branch)

and gen_binding f env vb =
  let pat = vb.vb_pat in
  (* A local scalar ref becomes a stack slot. Anything else is a
     plain word binding, and heap types were already refused by the
     expression itself or by require_word below. *)
  match (pat.pat_desc, vb.vb_expr.exp_desc) with
  | ( Tpat_var (id, _),
      Texp_apply
        ( { exp_desc = Texp_ident (p, _, _); _ }, [ (Nolabel, Some init) ] ) )
    when stdlib_name p = Some "ref" ->
      let _ =
        require_word init.exp_loc "a ref cell" init.exp_env init.exp_type
      in
      let v = gen f env init in
      let slot = rename (Ident.name id ^ "_ref") in
      emit f "%s = stack_alloc 8" slot;
      emit f "store %s+0, %s as i64" slot v;
      (id, Slot slot) :: env
  | Tpat_var (id, _), _ ->
      let r = gen f env vb.vb_expr in
      let _ =
        require_word pat.pat_loc "a let binding" pat.pat_env pat.pat_type
      in
      let v = rename (Ident.name id) in
      emit f "%s = add %s, 0" v r;
      (id, Reg v) :: env
  | Tpat_any, _ ->
      let _ = gen f env vb.vb_expr in
      env
  | _ when unit_pat pat ->
      let _ = gen f env vb.vb_expr in
      env
  | Tpat_tuple _, _ ->
      unsupported pat.pat_loc "tuple pattern in let (heap values are not in this slice)"
  | _ ->
      (* A refutable scalar pattern in let, like let 0 = e. Compile it
         as a match so failure stops loudly instead of binding junk. *)
      let s = gen f env vb.vb_expr in
      let test, bs = pat_test f s pat in
      (match test with
       | Always -> ()
       | Test r ->
           let lo = fresh_label f "LETOK" in
           let lp = fresh_label f "LETFAIL" in
           emit f "br %s -> %s, %s" r lo lp;
           label f lp;
           emit f "panic(4)";
           label f lo);
      bind_pat f env bs

and plain_args loc args =
  List.map
    (fun (lab, a) ->
      match (lab, a) with
      | Nolabel, Some e -> e
      | _ -> unsupported loc "labelled or optional argument (not in this slice)")
    args

and gen_apply f env loc fn args =
  let args = plain_args loc args in
  match fn.exp_desc with
  | Texp_ident (path, _, _) -> (
      match path with
      | Path.Pident id -> (
          match find_func id with
          | Some sig_ ->
              if List.length args <> sig_.arity then
                unsupported loc
                  "%s applied to %d arguments but defined with %d (partial \
                   application needs closures)"
                  sig_.display (List.length args) sig_.arity;
              let regs = List.map (gen f env) args in
              let r = fresh f in
              emit f "%s = call @%s(%s)" r sig_.sa_name
                (String.concat ", " regs);
              r
          | None ->
              unsupported loc
                "calling variable %s (higher-order functions need closures)"
                (Ident.name id))
      | _ -> (
          match stdlib_name path with
          | Some s -> gen_stdlib f env loc s args
          | None ->
              unsupported loc "qualified name %s (modules are not in this slice)"
                (Path.name path)))
  | _ ->
      unsupported loc
        "calling an expression that is not a name (closures are not in this slice)"

and slot_of env loc what e =
  match e.exp_desc with
  | Texp_ident (Path.Pident id, _, _) -> (
      match lookup env id with
      | Some (Slot s) -> s
      | _ ->
          unsupported loc "%s of something that is not a local ref" what)
  | _ -> unsupported loc "%s of something that is not a local ref" what

and gen_stdlib f env loc name args =
  let binop op trunc =
    match args with
    | [ a; b ] ->
        let x = gen f env a in
        let y = gen f env b in
        let r = fresh f in
        emit f "%s = %s %s, %s" r op x y;
        if trunc then trunc63 f r else r
    | _ -> unsupported loc "operator %s with %d arguments" name (List.length args)
  in
  (* Comparisons are where the type earns its keep. Words compare in
     one instruction, bool and char included, because their OCaml
     ordering is their word ordering. Anything else is structural
     comparison over heap values, and we refuse it by name. *)
  let compare_op op =
    match args with
    | [ a; _ ] ->
        let c = classify a.exp_env a.exp_type in
        if not (is_word c) then
          unsupported loc
            "comparison on %s (structural comparison needs the heap-value section)"
            (ty_name c);
        binop op false
    | _ -> unsupported loc "comparison %s with %d arguments" name (List.length args)
  in
  let divmod op =
    match args with
    | [ a; b ] ->
        let x = gen f env a in
        let y = gen f env b in
        let z = fresh f in
        emit f "%s = eq %s, 0" z y;
        let lp = fresh_label f "DIVZERO" in
        let lo = fresh_label f "DIVOK" in
        emit f "br %s -> %s, %s" z lp lo;
        label f lp;
        emit f "panic(2)";
        label f lo;
        let r = fresh f in
        emit f "%s = %s %s, %s" r op x y;
        trunc63 f r
    | _ -> unsupported loc "operator %s with %d arguments" name (List.length args)
  in
  let short_circuit is_and =
    match args with
    | [ a; b ] ->
        let x = gen f env a in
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
        emit f "%s = %d" r (if is_and then 0 else 1);
        emit f "jmp %s" l_join;
        label f l_join;
        r
    | _ -> unsupported loc "operator %s with %d arguments" name (List.length args)
  in
  let choose cmp =
    match args with
    | [ a; b ] ->
        let c = classify a.exp_env a.exp_type in
        if not (is_word c) then
          unsupported loc "%s on %s (heap values are not in this slice)" name
            (ty_name c);
        let x = gen f env a in
        let y = gen f env b in
        let k = fresh f in
        emit f "%s = %s %s, %s" k cmp x y;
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
    | _ -> unsupported loc "%s" name
  in
  let one k =
    match args with [ a ] -> k a | _ -> unsupported loc "%s with %d arguments" name (List.length args)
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
  | "lsr" -> (
      match args with
      | [ a; b ] ->
          let x = gen f env a in
          let y = gen f env b in
          let s = fresh f in
          emit f "%s = shl %s, 1" s x;
          let n = fresh f in
          emit f "%s = add %s, 1" n y;
          let r = fresh f in
          emit f "%s = lshr %s, %s" r s n;
          r
      | _ -> unsupported loc "lsr with %d arguments" (List.length args))
  | "=" | "==" -> compare_op "eq"
  | "<>" | "!=" -> compare_op "ne"
  | "<" -> compare_op "slt"
  | "<=" -> compare_op "sle"
  | ">" -> compare_op "sgt"
  | ">=" -> compare_op "sge"
  | "compare" -> (
      match args with
      | [ a; b ] ->
          let c = classify a.exp_env a.exp_type in
          if not (is_word c) then
            unsupported loc
              "comparison on %s (structural comparison needs the heap-value section)"
              (ty_name c);
          let x = gen f env a in
          let y = gen f env b in
          let lt_ = fresh f in
          emit f "%s = slt %s, %s" lt_ x y;
          let r = fresh f in
          let l1 = fresh_label f "CLT" in
          let l2 = fresh_label f "CGE" in
          let l3 = fresh_label f "CGT" in
          let l4 = fresh_label f "CEQ" in
          let lj = fresh_label f "JOIN" in
          emit f "br %s -> %s, %s" lt_ l1 l2;
          label f l1;
          emit f "%s = -1" r;
          emit f "jmp %s" lj;
          label f l2;
          let gt = fresh f in
          emit f "%s = sgt %s, %s" gt x y;
          emit f "br %s -> %s, %s" gt l3 l4;
          label f l3;
          emit f "%s = 1" r;
          emit f "jmp %s" lj;
          label f l4;
          emit f "%s = 0" r;
          emit f "jmp %s" lj;
          label f lj;
          r
      | _ -> unsupported loc "compare")
  | "min" -> choose "sle"
  | "max" -> choose "sge"
  | "&&" -> short_circuit true
  | "||" -> short_circuit false
  | "not" ->
      one (fun a ->
          let x = gen f env a in
          let r = fresh f in
          emit f "%s = eq %s, 0" r x;
          r)
  | "~-" ->
      one (fun a ->
          let x = gen f env a in
          let r = fresh f in
          emit f "%s = sub 0, %s" r x;
          trunc63 f r)
  | "~+" -> one (gen f env)
  | "succ" ->
      one (fun a ->
          let x = gen f env a in
          let r = fresh f in
          emit f "%s = add %s, 1" r x;
          trunc63 f r)
  | "pred" ->
      one (fun a ->
          let x = gen f env a in
          let r = fresh f in
          emit f "%s = sub %s, 1" r x;
          trunc63 f r)
  | "lnot" ->
      one (fun a ->
          let x = gen f env a in
          let r = fresh f in
          emit f "%s = not %s" r x;
          trunc63 f r)
  | "abs" ->
      one (fun a ->
          let x = gen f env a in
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
          r)
  | "int_of_char" -> one (gen f env)
  | "ignore" ->
      one (fun a ->
          let _ = gen f env a in
          const_reg f 0L)
  | "!" ->
      one (fun a ->
          let s = slot_of env loc "dereference" a in
          let r = fresh f in
          emit f "%s = load %s+0 as i64" r s;
          r)
  | ":=" -> (
      match args with
      | [ a; b ] ->
          let s = slot_of env loc "assignment" a in
          let v = gen f env b in
          emit f "store %s+0, %s as i64" s v;
          const_reg f 0L
      | _ -> unsupported loc ":=")
  | "incr" | "decr" ->
      one (fun a ->
          let s = slot_of env loc name a in
          let v = fresh f in
          emit f "%s = load %s+0 as i64" v s;
          let n = fresh f in
          emit f "%s = %s %s, 1" n (if name = "incr" then "add" else "sub") v;
          let n = trunc63 f n in
          emit f "store %s+0, %s as i64" s n;
          const_reg f 0L)
  | "ref" ->
      unsupported loc
        "ref outside a let binding (local refs may not escape in this slice)"
  | "print_int" ->
      one (fun a ->
          let x = gen f env a in
          emit f "call @ocaml_print_i64(%s)" x;
          const_reg f 0L)
  | "print_char" ->
      one (fun a ->
          let x = gen f env a in
          emit f "call @ocaml_print_char(%s)" x;
          const_reg f 0L)
  | "print_string" | "print_endline" ->
      one (fun a ->
          match const_string a with
          | Some s ->
              let s = if name = "print_endline" then s ^ "\n" else s in
              if String.length s > 0 then begin
                let c = add_const s in
                emit f "call @sa_print_bytes(&%s, %d)" c (String.length s)
              end;
              const_reg f 0L
          | None ->
              unsupported a.exp_loc
                "%s of a non-literal string (dynamic strings need the \
                 heap-value section)"
                name)
  | "print_newline" ->
      one (fun _ ->
          let c = add_const "\n" in
          emit f "call @sa_print_bytes(&%s, 1)" c;
          const_reg f 0L)
  | "^" ->
      unsupported loc
        "string value from ^ (dynamic strings need the heap-value section)"
  | s -> unsupported loc "Stdlib.%s (not in this slice; the standard library comes after basic syntax)" s

(* Tail position. Self tail calls still become parameter reassignment
   plus a jump, now including tail calls under match, which is how
   people actually write loops. *)
let rec gen_tail f env (self : (Ident.t * string list) option) e =
  match e.exp_desc with
  | Texp_ifthenelse (cond, then_e, else_e) ->
      let c = gen f env cond in
      let lt = fresh_label f "TTHEN" in
      let le = fresh_label f "TELSE" in
      emit f "br %s -> %s, %s" c lt le;
      label f lt;
      gen_tail f env self then_e;
      label f le;
      (match else_e with
       | Some e -> gen_tail f env self e
       | None -> emit f "return 0")
  | Texp_match (scrut, cases, _) ->
      let _ =
        require_word scrut.exp_loc "a match scrutinee" scrut.exp_env scrut.exp_type
      in
      let s = gen f env scrut in
      gen_cases f env s cases ~branch:(fun env e -> gen_tail f env self e)
  | Texp_sequence (a, b) ->
      let _ = gen f env a in
      gen_tail f env self b
  | Texp_let (Nonrecursive, bindings, body) ->
      let env = List.fold_left (gen_binding f) env bindings in
      gen_tail f env self body
  | Texp_open (_, e) -> gen_tail f env self e
  | Texp_apply ({ exp_desc = Texp_ident (Path.Pident id, _, _); _ }, args)
    when (match self with
          | Some (n, ps) -> Ident.same n id && List.length ps = List.length args
          | None -> false) ->
      let _, params = Option.get self in
      let args = plain_args e.exp_loc args in
      let regs = List.map (gen f env) args in
      let temps =
        List.map (fun r -> let t = fresh f in emit f "%s = add %s, 0" t r; t) regs
      in
      List.iter2 (fun p t -> emit f "%s = add %s, 0" p t) params temps;
      emit f "jmp L_ENTRY"
  | _ ->
      let r = gen f env e in
      emit f "return %s" r

(* ---------- top level ---------- *)

type param = { p_id : Ident.t option; p_name : string; p_loc : Location.t }

(* The body of a top-level function is either a plain expression or a
   match on the last parameter, which is what [function] with several
   cases means after type checking. *)
type body = Expr of expression | Match_param of Ident.t * computation case list

let rec collect_params acc e =
  match e.exp_desc with
  | Texp_function { arg_label = Nolabel; param; cases; _ } -> (
      match cases with
      | [ { c_lhs; c_guard = None; c_rhs } ] -> (
          match c_lhs.pat_desc with
          | Tpat_var (id, _) ->
              collect_params
                (acc @ [ { p_id = Some id; p_name = Ident.name id; p_loc = c_lhs.pat_loc } ])
                c_rhs
          | Tpat_any ->
              collect_params
                (acc @ [ { p_id = None; p_name = "unit"; p_loc = c_lhs.pat_loc } ])
                c_rhs
          | _ when unit_pat c_lhs ->
              collect_params
                (acc @ [ { p_id = None; p_name = "unit"; p_loc = c_lhs.pat_loc } ])
                c_rhs
          | _ ->
              (* One refutable case, like [fun 0 -> 1] is not legal, but
                 [fun (x : int) -> ...] is a var; what lands here is a
                 real pattern parameter. Treat it as a match. *)
              let p = { p_id = Some param; p_name = "arg"; p_loc = c_lhs.pat_loc } in
              ( acc @ [ p ],
                Match_param
                  ( param,
                    [ { c_lhs = as_computation_pattern c_lhs; c_guard = None; c_rhs } ] ) ))
      | _ ->
          let p = { p_id = Some param; p_name = "arg"; p_loc = e.exp_loc } in
          ( acc @ [ p ],
            Match_param
              ( param,
                List.map
                  (fun c -> { c with c_lhs = as_computation_pattern c.c_lhs })
                  cases ) ))
  | Texp_function _ ->
      unsupported e.exp_loc "labelled or optional parameter (not in this slice)"
  | _ -> (acc, Expr e)

let rec arrows env n t =
  if n = 0 then ([], t)
  else
    match Types.get_desc (Ctype.expand_head env t) with
    | Types.Tarrow (_, a, b, _) ->
        let rest, r = arrows env (n - 1) b in
        (a :: rest, r)
    | _ -> ([], t)

type top =
  | Func of Ident.t * param list * body
  | Init of expression

let classify structure =
  List.concat_map
    (fun item ->
      match item.str_desc with
      | Tstr_value (_, bindings) ->
          List.map
            (fun vb ->
              match vb.vb_pat.pat_desc with
              | Tpat_var (id, _) -> (
                  let params, body = collect_params [] vb.vb_expr in
                  match params with
                  | [] ->
                      unsupported vb.vb_loc
                        "top-level value %s (globals are not in this slice; \
                         make it a function or a local let)"
                        (Ident.name id)
                  | _ ->
                      (* The signature comes from the Typedtree, not
                         from syntax. *)
                      let pts, rt =
                        arrows vb.vb_expr.exp_env (List.length params)
                          vb.vb_expr.exp_type
                      in
                      List.iter2
                        (fun p t ->
                          let _ =
                            require_word p.p_loc
                              (Printf.sprintf "parameter %s of %s" p.p_name
                                 (Ident.name id))
                              vb.vb_expr.exp_env t
                          in
                          ())
                        params pts;
                      let _ =
                        require_word vb.vb_loc
                          (Printf.sprintf "the result of %s" (Ident.name id))
                          vb.vb_expr.exp_env rt
                      in
                      Func (id, params, body))
              | Tpat_any -> Init vb.vb_expr
              | _ when unit_pat vb.vb_pat -> Init vb.vb_expr
              | _ -> unsupported vb.vb_pat.pat_loc "this top-level pattern")
            bindings
      | Tstr_eval (e, _) -> [ Init e ]
      | Tstr_type (_, decls) ->
          (* Abbreviations are free now: the type checker expands
             them before we ever classify a type. Real definitions
             still wait for heap values. *)
          List.iter
            (fun d ->
              match (d.typ_kind, d.typ_manifest) with
              | Ttype_abstract, Some _ -> ()
              | _ ->
                  unsupported d.typ_loc
                    "type definition (variants/records are not in this slice; \
                     abbreviations work)")
            decls;
          []
      | Tstr_open _ -> []
      | Tstr_module _ | Tstr_recmodule _ | Tstr_modtype _ | Tstr_include _ ->
          unsupported item.str_loc "modules (not in this slice)"
      | Tstr_exception _ | Tstr_typext _ ->
          unsupported item.str_loc "exception definition (exceptions are not in this slice)"
      | Tstr_primitive _ -> unsupported item.str_loc "external primitive"
      | Tstr_class _ | Tstr_class_type _ -> unsupported item.str_loc "classes"
      | Tstr_attribute _ -> [])
    structure.str_items

let runtime = {|
@extern sa_print_bytes(&msg: ptr, len: u64) -> void
@const OCAML_MINUS = utf8:"-"

@ocaml_print_char(c: i64) -> void:
L_ENTRY:
    buf = stack_alloc 8
    store buf+0, c as u8
    call @sa_print_bytes(&buf, 1)
    !buf
    return

@ocaml_print_i64(n: i64) -> void:
L_ENTRY:
    neg = slt n, 0
    br neg -> L_NEG, L_POS
L_NEG:
    call @sa_print_bytes(&OCAML_MINUS, 1)
    m = sub 0, n
    call @ocaml_print_i64(m)
    return
L_POS:
    big = sge n, 10
    br big -> L_REC, L_DIG
L_REC:
    q = sdiv n, 10
    call @ocaml_print_i64(q)
    jmp L_DIG
L_DIG:
    r = srem n, 10
    c = add r, 48
    buf = stack_alloc 8
    store buf+0, c as u8
    call @sa_print_bytes(&buf, 1)
    !buf
    return
|}

let compile ~source_name structure =
  let tops = classify structure in
  List.iter
    (function
      | Func (id, params, _) ->
          functions :=
            ( id,
              { sa_name =
                  "ocaml_" ^ sanitize (Ident.unique_name id);
                arity = List.length params;
                display = Ident.name id } )
            :: !functions
      | Init _ -> ())
    tops;
  let bodies = Buffer.create 4096 in
  List.iter
    (function
      | Func (id, params, body) ->
          let sig_ = Option.get (find_func id) in
          let f = new_func () in
          let regs = List.map (fun p -> rename p.p_name) params in
          let env =
            List.filter_map
              (fun (p, r) -> Option.map (fun i -> (i, Reg r)) p.p_id)
              (List.combine params regs)
          in
          Printf.bprintf bodies "\n@%s(%s) -> i64:\nL_ENTRY:\n" sig_.sa_name
            (String.concat ", " (List.map (fun r -> r ^ ": i64") regs));
          (match body with
           | Expr e -> gen_tail f env (Some (id, regs)) e
           | Match_param (pid, cases) ->
               let s =
                 match lookup env pid with
                 | Some (Reg r) -> r
                 | _ -> failwith "match parameter not bound"
               in
               gen_cases f env s cases
                 ~branch:(fun env e -> gen_tail f env (Some (id, regs)) e));
          Buffer.add_buffer bodies f.buf
      | Init _ -> ())
    tops;
  let f = new_func () in
  List.iter
    (function Init e -> let _ = gen f [] e in () | Func _ -> ())
    tops;
  emit f "return 0";
  let out = Buffer.create 8192 in
  Printf.bprintf out
    "// generated by ocaml-sa from %s (Typedtree frontend)\n\
     // OCaml int/bool/char/unit all live in i64; arithmetic truncates to 63 bits\n"
    source_name;
  Buffer.add_string out runtime;
  List.iter
    (fun (n, s) -> Printf.bprintf out "@const %s = utf8:\"%s\"\n" n (escape_sa s))
    !consts;
  Buffer.add_buffer out bodies;
  Buffer.add_string out "\n@main() -> i32:\nL_ENTRY:\n";
  Buffer.add_buffer out f.buf;
  Buffer.contents out

let typecheck input =
  Load_path.init [ Config.standard_library ];
  let ic = open_in_bin input in
  let lexbuf = Lexing.from_channel ic in
  Location.init lexbuf input;
  let ast = Parse.implementation lexbuf in
  close_in ic;
  let env =
    Typemod.initial_env ~loc:Location.none ~safe_string:true
      ~initially_opened_module:(Some "Stdlib") ~open_implicit_modules:[]
  in
  (* A fixed unit name: input files are often called 01_arith.ml,
     which is not a legal module name, and nothing here writes .cmi. *)
  let impl =
    Typemod.type_implementation input "/tmp/ocaml_sa_unit" "Ocaml_sa_input" env ast
  in
  impl.structure

let () =
  let input = ref None and output = ref None in
  let args = Array.to_list Sys.argv |> List.tl in
  let rec parse = function
    | [] -> ()
    | "-o" :: o :: rest -> output := Some o; parse rest
    | ("-h" | "--help") :: _ ->
        print_endline "usage: ocaml-sa <file.ml> [-o out.sa]";
        exit 0
    | a :: rest when String.length a > 0 && a.[0] <> '-' ->
        input := Some a; parse rest
    | a :: _ ->
        Printf.eprintf "ocaml-sa: unknown option %s\n" a;
        exit 2
  in
  parse args;
  let input =
    match !input with
    | Some i -> i
    | None ->
        prerr_endline "usage: ocaml-sa <file.ml> [-o out.sa]";
        exit 2
  in
  let output =
    match !output with
    | Some o -> o
    | None -> Filename.remove_extension input ^ ".sa"
  in
  try
    let structure = typecheck input in
    let sa = compile ~source_name:(Filename.basename input) structure in
    let oc = open_out_bin output in
    output_string oc sa;
    close_out oc
  with
  | Unsupported (loc, msg) ->
      let pos = loc.Location.loc_start in
      Printf.eprintf "%s:%d:%d: ocaml-sa: unsupported: %s\n"
        (if pos.Lexing.pos_fname = "" then input else pos.Lexing.pos_fname)
        pos.Lexing.pos_lnum
        (pos.Lexing.pos_cnum - pos.Lexing.pos_bol + 1)
        msg;
      exit 1
  | exn ->
      (* Syntax and type errors keep the official OCaml diagnostic. *)
      Location.report_exception Format.err_formatter exn;
      exit 1
