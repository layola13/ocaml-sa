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
      else if Path.same p Predef.path_array then
        TOther "array (arrays come with the mutable-state section)"
      else if Path.same p Predef.path_bytes then TBytes
      else if Path.same p Predef.path_int32 || Path.same p Predef.path_int64
              || Path.same p Predef.path_nativeint then
        TOther "sized int (floats and sized ints are not in this slice)"
      else if Path.same p Predef.path_lazy_t then TOther "lazy"
      else if Path.same p Predef.path_exn then
        TOther "exception (exceptions are not in this slice)"
      else THeap (Path.name p)
  | Types.Tobject _ -> TOther "object"
  | Types.Tvariant _ -> TOther "polymorphic variant"
  | Types.Tpackage _ -> TOther "first-class module"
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
  | TInt | TBool | TUnit | TChar | TOpaque | THeap _ | TString | TBytes -> c
  | TArrow ->
      unsupported loc
        "higher-order functions need closures: %s has a function type" what
  | TFloat -> unsupported loc "float in %s (floats are not in this slice)" what
  | TOther _ -> unsupported loc "%s in %s" (ty_name c) what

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

type binding = Reg of string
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
  | _ -> None

(* ---------- constant strings ---------- *)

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

(* Every heap block in the program comes through this one runtime
   entry, which is the seam where a later GC replaces the arena
   without the frontend changing at all. *)
let alloc_block f tag fields =
  let r = fresh f in
  emit f "%s = call @ocaml_alloc(%d, %d)" r (List.length fields) tag;
  List.iteri (fun i v -> emit f "store %s+%d, %s as i64" r (8 * i) v) fields;
  r

(* OCaml 4.14.1 evaluates constructor fields, tuple components and
   call arguments right to left, in both bytecode and native code; I
   probed the installed toolchain before writing this. The manual
   leaves the order unspecified, but matching the referee costs
   nothing and the corpus locks it in. *)
let gen_right_to_left gen f env exprs =
  List.rev (List.map (gen f env) (List.rev exprs))

(* A string literal allocates a fresh tag-252 block at every
   evaluation and copies its bytes out of a @const. Fresh each time
   is the 4.14.1 bytecode behaviour I probed: two spellings of the
   same literal are not physically equal, while a variable is equal
   to itself. *)
let gen_string_literal f str =
  let c = add_const str in
  let r = fresh f in
  emit f "%s = call @ocaml_str_of_const(&%s, %d)" r c (String.length str);
  r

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
let rec gen_pat f scrut pat ~lfail : (Ident.t * string) list =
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
  | Tpat_alias (p, id, _) -> (id, scrut) :: gen_pat f scrut p ~lfail
  | Tpat_constant (Const_int n) ->
      jump_if_false (test_eq f scrut (val_long (Int64.of_int n)));
      []
  | Tpat_constant (Const_char c) ->
      jump_if_false (test_eq f scrut (val_long (Int64.of_int (Char.code c))));
      []
  | Tpat_constant (Const_string (str, _, _)) ->
      let lit = gen_string_literal f str in
      let k = fresh f in
      emit f "%s = call @ocaml_compare(%s, %s)" k scrut lit;
      jump_if_false (test_eq f k 0L);
      []
  | Tpat_constant _ ->
      unsupported loc "this literal pattern (floats and sized ints are not in this slice)"
  | Tpat_construct (_, cstr, args, _) -> (
      match cstr.Types.cstr_tag with
      | Types.Cstr_constant i ->
          jump_if_false (test_eq f scrut (val_long (Int64.of_int i)));
          []
      | Types.Cstr_unboxed -> (
          match args with
          | [ p ] -> gen_pat f scrut p ~lfail
          | _ -> unsupported loc "unboxed constructor %s with %d arguments"
                   cstr.Types.cstr_name (List.length args))
      | Types.Cstr_extension _ ->
          unsupported loc "extension constructor %s (exceptions are not in this slice)"
            cstr.Types.cstr_name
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
            List.concat_map (fun p -> gen_pat f scrut p ~lfail) args
          else
            List.concat
              (List.mapi
                 (fun i p ->
                   let v = fresh f in
                   emit f "%s = load %s+%d as i64" v scrut (8 * i);
                   gen_pat f v p ~lfail)
                 args))
  | Tpat_tuple pats ->
      List.concat
        (List.mapi
           (fun i p ->
             let v = fresh f in
             emit f "%s = load %s+%d as i64" v scrut (8 * i);
             gen_pat f v p ~lfail)
           pats)
  | Tpat_record (fields, _) -> (
      match fields with
      | (_, { Types.lbl_repres = Types.Record_unboxed _; _ }, p) :: _ ->
          gen_pat f scrut p ~lfail
      | _ ->
          List.concat_map
            (fun (_, lbl, p) ->
              (match lbl.Types.lbl_repres with
               | Types.Record_float ->
                   unsupported loc "float record (floats are not in this slice)"
               | _ -> ());
              let v = fresh f in
              emit f "%s = load %s+%d as i64" v scrut (8 * lbl.Types.lbl_pos);
              gen_pat f v p ~lfail)
            fields)
  | Tpat_or (a, b, _) ->
      let lb = fresh_label f "OR" in
      let lsucc = fresh_label f "ORSUCC" in
      let ba = gen_pat f scrut a ~lfail:lb in
      let shared = List.map (fun (id, _) -> (id, fresh f)) ba in
      List.iter
        (fun (id, r) ->
          let dst = List.assoc id shared in
          emit f "%s = add %s, 0" dst r)
        ba;
      emit f "jmp %s" lsucc;
      label f lb;
      let bb = gen_pat f scrut b ~lfail in
      List.iter
        (fun (id, r) ->
          match List.find_opt (fun (i, _) -> Ident.same i id) shared with
          | Some (_, dst) -> emit f "%s = add %s, 0" dst r
          | None -> ())
        bb;
      label f lsucc;
      shared
  | Tpat_array _ -> unsupported loc "array pattern (arrays come with the mutable-state section)"
  | Tpat_variant _ -> unsupported loc "polymorphic variant pattern"
  | Tpat_lazy _ -> unsupported loc "lazy pattern"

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
  | Texp_constant (Const_int n) -> imm_reg f (Int64.of_int n)
  | Texp_constant (Const_char c) -> imm_reg f (Int64.of_int (Char.code c))
  | Texp_constant (Const_string (str, _, _)) -> gen_string_literal f str
  | Texp_constant _ ->
      unsupported loc "this literal (floats and sized ints are not in this slice)"
  | Texp_construct (_, cstr, args) -> (
      match cstr.Types.cstr_tag with
      | Types.Cstr_constant i -> imm_reg f (Int64.of_int i)
      | Types.Cstr_unboxed -> (
          match args with
          | [ a ] -> gen f env a
          | _ -> unsupported loc "unboxed constructor %s" cstr.Types.cstr_name)
      | Types.Cstr_extension _ ->
          unsupported loc "extension constructor %s (exceptions are not in this slice)"
            cstr.Types.cstr_name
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
          | Some "max_int" -> imm_reg f 4611686018427387903L
          | Some "min_int" -> imm_reg f (-4611686018427387904L)
          | Some s ->
              unsupported loc
                "Stdlib.%s used as a value (closures are not in this slice)" s
          | None -> (
              match stdlib_module path with
              | Some (m, s) ->
                  unsupported loc
                    "Stdlib.%s.%s used as a value (closures are not in this slice)"
                    m s
              | None ->
                  unsupported loc "qualified name %s (modules are not in this slice)"
                    (Path.name path))))
  | Texp_let (Nonrecursive, bindings, body) ->
      let env = List.fold_left (gen_binding f) env bindings in
      gen f env body
  | Texp_let (Recursive, _, _) ->
      unsupported loc "local let rec (needs closure conversion; top-level let rec works)"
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
      let c = untag f (gen f env cond) in
      emit f "br %s -> %s, %s" c lb le;
      label f lb;
      let _ = gen f env body in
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
      emit f "jmp %s" lc;
      label f le;
      unit_reg f
  | Texp_assert e ->
      let c = untag f (gen f env e) in
      let lo = fresh_label f "AOK" in
      let lp = fresh_label f "AFAIL" in
      emit f "br %s -> %s, %s" c lo lp;
      label f lp;
      emit f "panic(3)";
      label f lo;
      unit_reg f
  | Texp_open (_, e) -> gen f env e
  | Texp_apply (fn, args) -> gen_apply f env loc fn args
  | Texp_function _ ->
      unsupported loc "anonymous function (closures are not in this slice)"
  | Texp_tuple exprs ->
      List.iter
        (fun a ->
          let _ = require_value a.exp_loc "a tuple component" a.exp_env a.exp_type in ())
        exprs;
      alloc_block f 0 (gen_right_to_left gen f env exprs)
  | Texp_record { fields; representation; extended_expression } -> (
      match representation with
      | Types.Record_float ->
          unsupported loc "float record (floats are not in this slice)"
      | Types.Record_extension _ ->
          unsupported loc "extension record (exceptions are not in this slice)"
      | Types.Record_unboxed _ -> (
          match Array.to_list fields with
          | [ (_, Overridden (_, e)) ] -> gen f env e
          | _ -> (
              match extended_expression with
              | Some r -> gen f env r
              | None -> unsupported loc "unboxed record shape"))
      | Types.Record_regular | Types.Record_inlined _ ->
          let tag =
            match representation with Types.Record_inlined t -> t | _ -> 0
          in
          (* Overrides evaluate right to left, then the extended
             record itself, which matches the 4.14.1 probe. *)
          let overrides =
            List.fold_left
              (fun acc (lbl, def) ->
                match def with
                | Overridden (_, e) -> (lbl.Types.lbl_pos, gen f env e) :: acc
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
      | Types.Record_float -> unsupported loc "float record field"
      | _ ->
          let p = gen f env r in
          let v = fresh f in
          emit f "%s = load %s+%d as i64" v p (8 * lbl.Types.lbl_pos);
          v)
  | Texp_setfield (r, _, lbl, e) ->
      (* The value evaluates before the target, as in 4.14.1. *)
      let v = gen f env e in
      let p = gen f env r in
      emit f "store %s+%d, %s as i64" p (8 * lbl.Types.lbl_pos) v;
      unit_reg f
  | Texp_try _ -> unsupported loc "try/with (exceptions are not in this slice)"
  | Texp_array _ -> unsupported loc "array literal (arrays come with the mutable-state section)"
  | Texp_lazy _ -> unsupported loc "lazy"
  | Texp_object _ -> unsupported loc "object"
  | Texp_new _ -> unsupported loc "new"
  | Texp_send _ -> unsupported loc "method call"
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
  | case :: rest ->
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
      let lnext = fresh_label f "NEXT" in
      let bs = gen_pat f scrut pat ~lfail:lnext in
      let env' = bind_pat f env bs in
      (match case.c_guard with
       | None -> branch env' case.c_rhs
       | Some g ->
           let c = untag f (gen f env' g) in
           let lbody = fresh_label f "GUARD" in
           emit f "br %s -> %s, %s" c lbody lnext;
           label f lbody;
           branch env' case.c_rhs);
      label f lnext;
      gen_cases f env scrut rest ~branch

and gen_binding f env vb =
  let pat = vb.vb_pat in
  match pat.pat_desc with
  | Tpat_var (id, _) ->
      let r = gen f env vb.vb_expr in
      let _ =
        require_value pat.pat_loc "a let binding" pat.pat_env pat.pat_type
      in
      let v = rename (Ident.name id) in
      emit f "%s = add %s, 0" v r;
      (id, Reg v) :: env
  | Tpat_any ->
      let _ = gen f env vb.vb_expr in
      env
  | _ when unit_pat pat ->
      let _ = gen f env vb.vb_expr in
      env
  | _ ->
      (* Tuple, record and refutable patterns all compile through
         the same pattern code as match; failure stops loudly. *)
      let s = gen f env vb.vb_expr in
      let lp = fresh_label f "LETFAIL" in
      let lo = fresh_label f "LETOK" in
      let bs = gen_pat f s pat ~lfail:lp in
      let env = bind_pat f env bs in
      emit f "jmp %s" lo;
      label f lp;
      emit f "panic(4)";
      label f lo;
      env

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
              let regs = gen_right_to_left gen f env args in
              let r = fresh f in
              emit f "%s = call @%s(%s)" r sig_.sa_name
                (String.concat ", " regs);
              r
          | None ->
              unsupported loc
                "calling variable %s (higher-order functions need closures)"
                (Ident.name id))
      | _ -> (
          match stdlib_name path, stdlib_module path with
          | Some s, _ -> gen_stdlib f env loc s args
          | None, Some (m, s) -> gen_stdlib_module f env loc m s args
          | None, None ->
              unsupported loc "qualified name %s (modules are not in this slice)"
                (Path.name path)))
  | _ ->
      unsupported loc
        "calling an expression that is not a name (closures are not in this slice)"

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
  let runtime_cmp x y =
    let r = fresh f in
    emit f "%s = call @ocaml_compare(%s, %s)" r x y;
    r
  in
  let compare_op op =
    let a, x, y = two () in
    let c = classify a.exp_env a.exp_type in
    (match c with
     | TFloat -> unsupported loc "comparison on float"
     | TArrow -> unsupported loc "comparison on a function"
     | TOther _ -> unsupported loc "comparison on %s" (ty_name c)
     | _ -> ());
    if is_word c then begin
      let r = fresh f in
      emit f "%s = %s %s, %s" r op x y;
      bool_reg f r
    end else begin
      let k = runtime_cmp x y in
      let r = fresh f in
      emit f "%s = %s %s, 0" r op k;
      bool_reg f r
    end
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
    emit f "panic(2)";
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
     | TFloat | TArrow | TOther _ ->
         unsupported loc "%s on %s" name (ty_name c)
     | _ -> ());
    let k = fresh f in
    if is_word c then
      emit f "%s = %s %s, %s" k (if is_min then "sle" else "sge") x y
    else begin
      let d = runtime_cmp x y in
      emit f "%s = %s %s, 0" k (if is_min then "sle" else "sge") d
    end;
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
         | TFloat | TArrow | TOther _ -> unsupported loc "comparison on %s" (ty_name c)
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
        tag_int f (runtime_cmp x y)
  | "min" -> choose true
  | "max" -> choose false
  | "&&" -> short_circuit true
  | "||" -> short_circuit false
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
  | "print_int" ->
      one (fun a ->
          let x = untag f (gen f env a) in
          emit f "call @ocaml_print_i64(%s)" x;
          unit_reg f)
  | "print_char" ->
      one (fun a ->
          let x = untag f (gen f env a) in
          emit f "call @ocaml_print_char(%s)" x;
          unit_reg f)
  | "print_string" | "print_endline" ->
      one (fun a ->
          let x = gen f env a in
          emit f "call @ocaml_print_str(%s)" x;
          if name = "print_endline" then begin
            let c = add_const "\n" in
            emit f "call @sa_print_bytes(&%s, 1)" c
          end;
          unit_reg f)
  | "print_newline" ->
      one (fun _ ->
          let c = add_const "\n" in
          emit f "call @sa_print_bytes(&%s, 1)" c;
          unit_reg f)
  | "^" ->
      let _, x, y = two () in
      let r = fresh f in
      emit f "%s = call @ocaml_str_cat(%s, %s)" r x y;
      r
  | "char_of_int" ->
      one (fun a ->
          let x = untag f (gen f env a) in
          let r = fresh f in
          emit f "%s = call @ocaml_char_of_int(%s)" r x;
          tag_int f r)
  | s -> unsupported loc "Stdlib.%s (not in this slice; the standard library comes after basic syntax)" s


and gen_stdlib_module f env loc m name args =
  (* Language-level string/bytes primitives only. Systematic String,
     Bytes and Char coverage is standard-library work and refuses
     here by name, so nobody mistakes this for the finished module.
     Arguments evaluate right to left, as everywhere else. *)
  let regs () = gen_right_to_left gen f env args in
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
  match (m, name) with
  | ("String", "length") | ("Bytes", "length") ->
      arity 1; tag_int f (call "ocaml_str_len" (regs ()))
  | ("String", "get") | ("Bytes", "get") ->
      arity 2;
      (match regs () with
       | [ s; i ] -> tag_int f (call "ocaml_str_get" [ s; untag f i ])
       | _ -> assert false)
  | ("String", "sub") | ("Bytes", "sub") ->
      arity 3;
      (match regs () with
       | [ s; o; n ] -> call "ocaml_str_sub" [ s; untag f o; untag f n ]
       | _ -> assert false)
  | ("String", "make") | ("Bytes", "make") ->
      arity 2;
      (match regs () with
       | [ n; c ] -> call "ocaml_bytes_make" [ untag f n; untag f c ]
       | _ -> assert false)
  | ("Bytes", "create") ->
      arity 1;
      (match regs () with [ n ] -> call "ocaml_bytes_alloc" [ untag f n ] | _ -> assert false)
  | ("Bytes", "set") ->
      arity 3;
      (match regs () with
       | [ s; i; c ] ->
           emit f "call @ocaml_bytes_set(%s, %s, %s)" s (untag f i) (untag f c);
           unit_reg f
       | _ -> assert false)
  | ("Bytes", ("of_string" | "to_string" | "copy")) | ("String", "copy") ->
      arity 1; call "ocaml_str_copy" (regs ())
  | ("Bytes", ("blit" | "blit_string")) ->
      arity 5;
      (match regs () with
       | [ src; so; dst; do_; n ] ->
           emit f "call @ocaml_blit(%s, %s, %s, %s, %s)" src (untag f so) dst
             (untag f do_) (untag f n);
           unit_reg f
       | _ -> assert false)
  | ("Bytes", "fill") ->
      arity 4;
      (match regs () with
       | [ s; o; n; c ] ->
           emit f "call @ocaml_bytes_fill(%s, %s, %s, %s)" s (untag f o)
             (untag f n) (untag f c);
           unit_reg f
       | _ -> assert false)
  | ("Char", "code") -> arity 1; (match regs () with [ x ] -> x | _ -> assert false)
  | ("Char", "chr") ->
      arity 1;
      (match regs () with
       | [ n ] -> tag_int f (call "ocaml_char_of_int" [ untag f n ])
       | _ -> assert false)
  | _ when m <> "String" && m <> "Bytes" && m <> "Char" ->
      unsupported loc
        "Stdlib.%s.%s (modules and the standard library come after basic syntax)"
        m name
  | _ ->
      unsupported loc
        "Stdlib.%s.%s (the standard library comes after basic syntax; \
         string and bytes primitives in this slice are length, get, set, \
         create, make, sub, copy, blit, fill and the of/to conversions)"
        m name

(* Tail position. Self tail calls still become parameter reassignment
   plus a jump, now including tail calls under match, which is how
   people actually write loops. *)
let rec gen_tail f env (self : (Ident.t * string list) option) e =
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
      let regs = gen_right_to_left gen f env args in
      let temps =
        List.map (fun r -> let t = fresh f in emit f "%s = add %s, 0" t r; t) regs
      in
      List.iter2 (fun p t -> emit f "%s = add %s, 0" p t) params temps;
      emit f "jmp L_ENTRY"
  | _ ->
      let r = gen f env e in
      emit f "return %s" r

(* ---------- top level ---------- *)

type param = { p_id : Ident.t option; p_name : string; p_loc : Location.t;
               p_pat : pattern option }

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
                (acc @ [ { p_id = Some id; p_name = Ident.name id; p_loc = c_lhs.pat_loc; p_pat = None } ])
                c_rhs
          | Tpat_any ->
              collect_params
                (acc @ [ { p_id = None; p_name = "unit"; p_loc = c_lhs.pat_loc; p_pat = None } ])
                c_rhs
          | _ when unit_pat c_lhs ->
              collect_params
                (acc @ [ { p_id = None; p_name = "unit"; p_loc = c_lhs.pat_loc; p_pat = None } ])
                c_rhs
          | _ ->
              (* A pattern parameter anywhere in the list, like
                 [let f (a, b) c = ...]. The pattern compiles at
                 function entry, so self tail calls re-run it. *)
              collect_params
                (acc @ [ { p_id = Some param; p_name = "arg";
                           p_loc = c_lhs.pat_loc; p_pat = Some c_lhs } ])
                c_rhs)
      | _ ->
          let p = { p_id = Some param; p_name = "arg"; p_loc = e.exp_loc; p_pat = None } in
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
  | Init_binding of value_binding

let classify structure =
  List.concat_map
    (fun item ->
      match item.str_desc with
      | Tstr_value (rec_flag, bindings) ->
          List.map
            (fun vb ->
              match vb.vb_pat.pat_desc with
              | Tpat_var (id, _) -> (
                  let params, body = collect_params [] vb.vb_expr in
                  match params with
                  | [] ->
                      if rec_flag = Recursive then
                        unsupported vb.vb_loc
                          "recursive value %s (cyclic values need backpatching; \
                           recursive functions work)"
                          (Ident.name id)
                      else Init_binding vb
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
                            require_value p.p_loc
                              (Printf.sprintf "parameter %s of %s" p.p_name
                                 (Ident.name id))
                              vb.vb_expr.exp_env t
                          in
                          ())
                        params pts;
                      let _ =
                        require_value vb.vb_loc
                          (Printf.sprintf "the result of %s" (Ident.name id))
                          vb.vb_expr.exp_env rt
                      in
                      Func (id, params, body))
              | Tpat_any -> Init vb.vb_expr
              | _ when unit_pat vb.vb_pat -> Init vb.vb_expr
              | _ ->
                  if rec_flag = Recursive then
                    unsupported vb.vb_pat.pat_loc "recursive value pattern"
                  else Init_binding vb)
            bindings
      | Tstr_eval (e, _) -> [ Init e ]
      | Tstr_type (_, decls) ->
          (* Constructors and labels arrive fully resolved in the
             Typedtree with their 4.14.1 tags and positions, so a
             definition itself emits nothing. Open types are the
             exception mechanism, which has its own section. *)
          List.iter
            (fun d ->
              match d.typ_kind with
              | Ttype_open ->
                  unsupported d.typ_loc "open type (exceptions are not in this slice)"
              | _ -> ())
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

// The one allocation entry for every OCaml heap block. SA alloc is a
// bump arena in the backend (16MB static heap, release is a machine
// no-op), and its heap base is not aligned, so we over-allocate and
// align here: immediates are odd, blocks must be even. Layout is the
// real 4.14.1 one, header at -8 (wosize lsl 10, white, tag), fields
// from offset 0. A later GC replaces this function, not the frontend.
@ocaml_alloc(n: i64, tag: i64) -> i64:
L_ENTRY:
    words = add n, 1
    bytes = mul words, 8
    over = add bytes, 15
    p = alloc over
    a1 = add p, 15
    base = and a1, -16
    sz = shl n, 10
    hdr = or sz, tag
    store base+0, hdr as i64
    v = add base, 8
    !p
    return v

// Strings and bytes, the real 4.14.1 block: String_tag 252 from
// caml/mlvalues.h, the bytes themselves from offset 0, zero padding,
// and the very last byte holding the padding count, so the length is
// wosize*8 - last_byte - 1. Bytes are the same block, mutable.
// Bounds failures panic(5) for now. Stock OCaml raises
// Invalid_argument and an uncaught one exits 2; the exception
// section replaces every panic here, and a deviation test locks the
// current behaviour so it cannot pass for agreement.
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
    br neg -> L_BAD, L_OK
L_BAD:
    panic(5)
L_OK:
    t = add n, 8
    w = sdiv t, 8
    s = call @ocaml_alloc(w, 252)
    i = 0
L_ZERO:
    more = slt i, w
    br more -> L_ZB, L_PAD
L_ZB:
    off = mul i, 8
    p = add s, off
    store p+0, 0 as i64
    i = add i, 1
    jmp L_ZERO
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
    gt = sgt d, s
    br gt -> L_BACK, L_FWD0
L_FWD0:
    i = 0
L_FWD:
    more = slt i, n
    br more -> L_FB, L_DONE
L_FB:
    sp = add s, i
    v = load sp+0 as u8
    dp = add d, i
    store dp+0, v as u8
    i = add i, 1
    jmp L_FWD
L_BACK:
    i = add n, 0
L_BCOND:
    more = sgt i, 0
    br more -> L_BB, L_DONE
L_BB:
    i = sub i, 1
    sp = add s, i
    v = load sp+0 as u8
    dp = add d, i
    store dp+0, v as u8
    jmp L_BCOND
L_DONE:
    return

@ocaml_str_of_const(src: ptr, n: i64) -> i64:
L_ENTRY:
    s = call @ocaml_bytes_alloc(n)
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    sp = add src, i
    v = load sp+0 as u8
    dp = add s, i
    store dp+0, v as u8
    i = add i, 1
    jmp L_C
L_E:
    return s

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

@ocaml_check_range(total: i64, off: i64, n: i64) -> void:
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
    panic(5)
L_OK:
    return

@ocaml_str_sub(a: i64, off: i64, n: i64) -> i64:
L_ENTRY:
    total = call @ocaml_str_len(a)
    call @ocaml_check_range(total, off, n)
    s = call @ocaml_bytes_alloc(n)
    call @ocaml_copy_bytes(s, 0, a, off, n)
    return s

@ocaml_str_get(a: i64, i: i64) -> i64:
L_ENTRY:
    total = call @ocaml_str_len(a)
    call @ocaml_check_range(total, i, 1)
    p = add a, i
    v = load p+0 as u8
    return v

@ocaml_bytes_set(a: i64, i: i64, c: i64) -> void:
L_ENTRY:
    total = call @ocaml_str_len(a)
    call @ocaml_check_range(total, i, 1)
    p = add a, i
    store p+0, c as u8
    return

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

@ocaml_bytes_fill(a: i64, off: i64, n: i64, c: i64) -> void:
L_ENTRY:
    total = call @ocaml_str_len(a)
    call @ocaml_check_range(total, off, n)
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    t = add off, i
    p = add a, t
    store p+0, c as u8
    i = add i, 1
    jmp L_C
L_E:
    return

@ocaml_blit(src: i64, soff: i64, dst: i64, doff: i64, n: i64) -> void:
L_ENTRY:
    ts = call @ocaml_str_len(src)
    call @ocaml_check_range(ts, soff, n)
    td = call @ocaml_str_len(dst)
    call @ocaml_check_range(td, doff, n)
    call @ocaml_copy_bytes(dst, doff, src, soff, n)
    return

@ocaml_char_of_int(n: i64) -> i64:
L_ENTRY:
    a = slt n, 0
    br a -> L_BAD, L_1
L_1:
    b = sgt n, 255
    br b -> L_BAD, L_OK
L_BAD:
    panic(5)
L_OK:
    return n

@ocaml_print_str(s: i64) -> void:
L_ENTRY:
    n = call @ocaml_str_len(s)
    call @sa_print_bytes(&s, n)
    return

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
    i = 0
L_C:
    more = slt i, n
    br more -> L_B, L_TAIL
L_B:
    pa = add a, i
    va = load pa+0 as u8
    pb = add b, i
    vb = load pb+0 as u8
    eqb = eq va, vb
    br eqb -> L_NEXT, L_DIFF
L_DIFF:
    lt = slt va, vb
    br lt -> L_LT, L_GT
L_NEXT:
    i = add i, 1
    jmp L_C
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

// Structural compare as 4.14.1 defines it: identical words are equal,
// an immediate sorts before any block, blocks order by tag, then by
// fields left to right, then by size. Returns a raw -1/0/1.
@ocaml_compare(a: i64, b: i64) -> i64:
L_ENTRY:
    same = eq a, b
    br same -> L_EQ, L_NE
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
    br isstr -> L_STRCMP, L_SIZE
L_STRCMP:
    r = call @ocaml_str_compare(a, b)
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
    r = call @ocaml_compare(fa, fb)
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
      | Init _ | Init_binding _ -> ())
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
          let env =
            List.fold_left2
              (fun env p r ->
                match p.p_pat with
                | None -> env
                | Some pat ->
                    let lp = fresh_label f "PARAMFAIL" in
                    let lo = fresh_label f "PARAMOK" in
                    let bs = gen_pat f r pat ~lfail:lp in
                    let env = bind_pat f env bs in
                    emit f "jmp %s" lo;
                    label f lp;
                    emit f "panic(4)";
                    label f lo;
                    env)
              env params regs
          in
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
      | Init _ | Init_binding _ -> ())
    tops;
  let f = new_func () in
  (* Top-level values run in main in source order and later
     initialization sees them. SA has no mutable globals, so a
     function cannot close over a top-level value yet; that refuses
     loudly at the use, and the question is with muse. *)
  let _ =
    List.fold_left
      (fun env top ->
        match top with
        | Init e -> let _ = gen f env e in env
        | Init_binding vb -> gen_binding f env vb
        | Func _ -> env)
      [] tops
  in
  emit f "return 0";
  let out = Buffer.create 8192 in
  Printf.bprintf out
    "// generated by ocaml-sa from %s (Typedtree frontend)\n\
     // 4.14.1 uniform representation: immediates 2n+1, blocks aligned with header at -8\n"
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
