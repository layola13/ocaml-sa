(* ocaml-sa: OCaml -> SA compiler, first honest slice.

   Parsing is done by the official OCaml 4.14.1 compiler-libs
   (Parse.implementation), so the input is real OCaml syntax, not a toy
   dialect. Code generation walks the Parsetree for now; see
   docs/DESIGN.md for when Typedtree becomes mandatory.

   Anything outside the supported subset fails loudly with a source
   location. There is no silent fallback anywhere in this file. *)

open Parsetree
open Asttypes

exception Unsupported of Location.t * string

let unsupported loc fmt =
  Printf.ksprintf (fun s -> raise (Unsupported (loc, s))) fmt

(* ---------- emitter state ---------- *)

type func = {
  buf : Buffer.t;
  mutable tmp : int;
  mutable lab : int;
}

let new_func () = { buf = Buffer.create 1024; tmp = 0; lab = 0 }

let fresh f =
  f.tmp <- f.tmp + 1;
  Printf.sprintf "t%d" f.tmp

let fresh_label f base =
  f.lab <- f.lab + 1;
  Printf.sprintf "L_%s_%d" base f.lab

let emit f fmt = Printf.ksprintf (fun s -> Buffer.add_string f.buf ("    " ^ s ^ "\n")) fmt
let label f l = Buffer.add_string f.buf (l ^ ":\n")

(* String literals collected as @const globals. *)
let consts : (string * string) list ref = ref [] (* name, raw bytes *)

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

(* OCaml identifiers may contain primes; SA registers may not. *)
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

type env = (string * string) list (* OCaml name -> SA register *)

(* Top-level functions: name -> arity. Filled before any body is compiled,
   so recursion and mutual recursion both resolve. *)
let functions : (string, int) Hashtbl.t = Hashtbl.create 32

let sa_func_name n = "ocaml_" ^ sanitize n

let ident_name loc = function
  | Longident.Lident s -> s
  | Longident.Ldot (Longident.Lident "Stdlib", s) -> s
  | lid ->
      unsupported loc "qualified name %s (modules are not in this slice)"
        (String.concat "." (Longident.flatten lid))

(* ---------- constant strings ---------- *)

let rec const_string e =
  match e.pexp_desc with
  | Pexp_constant (Pconst_string (s, _, _)) -> Some s
  | Pexp_apply
      ( { pexp_desc = Pexp_ident { txt = Longident.Lident "^"; _ }; _ },
        [ (Nolabel, a); (Nolabel, b) ] ) -> (
      match (const_string a, const_string b) with
      | Some x, Some y -> Some (x ^ y)
      | _ -> None)
  | _ -> None

(* ---------- code generation ---------- *)

(* OCaml int is 63-bit; SA gives us i64. Truncate after arithmetic so
   overflow matches the reference implementation exactly. *)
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

let rec gen f (env : env) e : string =
  let loc = e.pexp_loc in
  match e.pexp_desc with
  | Pexp_constant (Pconst_integer (s, None)) ->
      let n =
        try Int64.of_string s
        with _ -> unsupported loc "integer literal %s" s
      in
      if n < -4611686018427387904L || n > 4611686018427387903L then
        unsupported loc "integer literal %s is outside OCaml's 63-bit int" s;
      const_reg f n
  | Pexp_constant (Pconst_string _) ->
      unsupported loc
        "string value (only literal arguments to print_string/print_endline \
         are in this slice; dynamic strings need the heap-value section)"
  | Pexp_constant _ ->
      unsupported loc "this literal (floats, chars and sized ints are not in this slice)"
  | Pexp_construct ({ txt = Longident.Lident "true"; _ }, None) -> const_reg f 1L
  | Pexp_construct ({ txt = Longident.Lident "false"; _ }, None) -> const_reg f 0L
  | Pexp_construct ({ txt = Longident.Lident "()"; _ }, None) -> const_reg f 0L
  | Pexp_construct ({ txt; _ }, _) ->
      unsupported loc "constructor %s (variants and lists are not in this slice)"
        (String.concat "." (Longident.flatten txt))
  | Pexp_ident { txt; _ } -> (
      let name = ident_name loc txt in
      match List.assoc_opt name env with
      | Some r -> r
      | None -> (
          match name with
          | "max_int" -> const_reg f 4611686018427387903L
          | "min_int" -> const_reg f (-4611686018427387904L)
          | _ when Hashtbl.mem functions name ->
              unsupported loc
                "function %s used as a value (closures are not in this slice)" name
          | _ -> unsupported loc "unbound name %s" name))
  | Pexp_let (Nonrecursive, bindings, body) ->
      let env =
        List.fold_left
          (fun env vb ->
            match vb.pvb_pat.ppat_desc with
            | Ppat_var { txt = name; _ } ->
                let r = gen f env vb.pvb_expr in
                let v = rename name in
                emit f "%s = %s" v r;
                (name, v) :: env
            | Ppat_any ->
                let _ = gen f env vb.pvb_expr in
                env
            | Ppat_construct ({ txt = Longident.Lident "()"; _ }, None) ->
                let _ = gen f env vb.pvb_expr in
                env
            | _ ->
                unsupported vb.pvb_pat.ppat_loc
                  "this pattern in let (only variables, _ and () are in this slice)")
          env bindings
      in
      gen f env body
  | Pexp_let (Recursive, _, _) ->
      unsupported loc
        "local let rec (needs closure conversion; top-level let rec works)"
  | Pexp_ifthenelse (cond, then_e, else_e) ->
      let c = gen f env cond in
      let r = fresh f in
      let lt = fresh_label f "THEN" in
      let le = fresh_label f "ELSE" in
      let lj = fresh_label f "JOIN" in
      emit f "br %s -> %s, %s" c lt le;
      label f lt;
      let a = gen f env then_e in
      emit f "%s = %s" r a;
      emit f "jmp %s" lj;
      label f le;
      let b = match else_e with Some e -> gen f env e | None -> const_reg f 0L in
      emit f "%s = %s" r b;
      emit f "jmp %s" lj;
      label f lj;
      r
  | Pexp_sequence (a, b) ->
      let _ = gen f env a in
      gen f env b
  | Pexp_apply (fn, args) -> gen_apply f env loc fn args
  | Pexp_fun _ | Pexp_function _ ->
      unsupported loc "anonymous function (closures are not in this slice)"
  | Pexp_tuple _ -> unsupported loc "tuple (heap values are not in this slice)"
  | Pexp_record _ -> unsupported loc "record (heap values are not in this slice)"
  | Pexp_field _ -> unsupported loc "record field access"
  | Pexp_match _ -> unsupported loc "match (variants are not in this slice)"
  | Pexp_try _ -> unsupported loc "try/with (exceptions are not in this slice)"
  | Pexp_while _ -> unsupported loc "while loop (needs mutable refs; not in this slice)"
  | Pexp_for _ -> unsupported loc "for loop (needs mutable refs; not in this slice)"
  | Pexp_array _ -> unsupported loc "array literal"
  | Pexp_assert _ -> unsupported loc "assert"
  | Pexp_lazy _ -> unsupported loc "lazy"
  | Pexp_object _ -> unsupported loc "object"
  | Pexp_new _ -> unsupported loc "new"
  | Pexp_send _ -> unsupported loc "method call"
  | Pexp_setfield _ -> unsupported loc "record field assignment"
  | Pexp_override _ -> unsupported loc "object override"
  | Pexp_letmodule _ -> unsupported loc "let module"
  | Pexp_letexception _ -> unsupported loc "let exception"
  | Pexp_open _ -> unsupported loc "open in expression"
  | Pexp_pack _ -> unsupported loc "first-class module"
  | Pexp_letop _ -> unsupported loc "let operator"
  | Pexp_extension _ -> unsupported loc "extension node"
  | Pexp_unreachable -> unsupported loc "unreachable"
  | Pexp_variant _ -> unsupported loc "polymorphic variant"
  | Pexp_poly _ -> unsupported loc "polymorphic annotation"
  | Pexp_constraint (e, _) -> gen f env e
  | Pexp_coerce _ -> unsupported loc "coercion"
  | Pexp_newtype _ -> unsupported loc "newtype"
  | Pexp_setinstvar _ -> unsupported loc "instance variable assignment"

and gen_apply f env loc fn args =
  let args =
    List.map
      (fun (lab, a) ->
        match lab with
        | Nolabel -> a
        | _ -> unsupported a.pexp_loc "labelled or optional argument")
      args
  in
  match fn.pexp_desc with
  | Pexp_ident { txt; _ } ->
      let name = ident_name loc txt in
      gen_call f env loc name args
  | _ ->
      unsupported loc
        "calling an expression that is not a name (closures are not in this slice)"

and gen_call f env loc name args =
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
  let divmod op =
    match args with
    | [ a; b ] ->
        let x = gen f env a in
        let y = gen f env b in
        (* Division by zero must stop loudly, not produce a value.
           OCaml raises Division_by_zero; SA panic exits 130 (measured),
           so the message and code differ until exceptions land. *)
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
        emit f "%s = %s" r y;
        emit f "jmp %s" l_join;
        label f l_short;
        emit f "%s = %d" r (if is_and then 0 else 1);
        emit f "jmp %s" l_join;
        label f l_join;
        r
    | _ -> unsupported loc "operator %s with %d arguments" name (List.length args)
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
      (* Logical shift of a 63-bit value: push the sign bit out first. *)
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
  | "=" -> binop "eq" false
  | "<>" -> binop "ne" false
  | "<" -> binop "slt" false
  | "<=" -> binop "sle" false
  | ">" -> binop "sgt" false
  | ">=" -> binop "sge" false
  | "&&" -> short_circuit true
  | "||" -> short_circuit false
  | "not" -> (
      match args with
      | [ a ] ->
          let x = gen f env a in
          let r = fresh f in
          emit f "%s = eq %s, 0" r x;
          r
      | _ -> unsupported loc "not with %d arguments" (List.length args))
  | "~-" | "~+" -> (
      match args with
      | [ a ] ->
          let x = gen f env a in
          if name = "~+" then x
          else begin
            let r = fresh f in
            emit f "%s = sub 0, %s" r x;
            trunc63 f r
          end
      | _ -> unsupported loc "unary %s" name)
  | "lnot" -> (
      match args with
      | [ a ] ->
          let x = gen f env a in
          let r = fresh f in
          emit f "%s = not %s" r x;
          trunc63 f r
      | _ -> unsupported loc "lnot")
  | "abs" -> (
      match args with
      | [ a ] ->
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
          emit f "%s = %s" r m;
          emit f "jmp %s" lj;
          label f le;
          emit f "%s = %s" r x;
          emit f "jmp %s" lj;
          label f lj;
          r
      | _ -> unsupported loc "abs")
  | "print_int" -> (
      match args with
      | [ a ] ->
          let x = gen f env a in
          emit f "call @ocaml_print_i64(%s)" x;
          const_reg f 0L
      | _ -> unsupported loc "print_int")
  | "print_string" | "print_endline" -> (
      match args with
      | [ a ] -> (
          match const_string a with
          | Some s ->
              let s = if name = "print_endline" then s ^ "\n" else s in
              if String.length s > 0 then begin
                let c = add_const s in
                emit f "call @sa_print_bytes(&%s, %d)" c (String.length s)
              end;
              const_reg f 0L
          | None ->
              unsupported a.pexp_loc
                "%s of a non-literal string (dynamic strings need the \
                 heap-value section)"
                name)
      | _ -> unsupported loc "%s" name)
  | "print_newline" -> (
      match args with
      | [ _ ] ->
          let c = add_const "\n" in
          emit f "call @sa_print_bytes(&%s, 1)" c;
          const_reg f 0L
      | _ -> unsupported loc "print_newline")
  | _ -> (
      match Hashtbl.find_opt functions name with
      | Some arity ->
          if List.length args <> arity then
            unsupported loc
              "%s applied to %d arguments but defined with %d (partial \
               application needs closures)"
              name (List.length args) arity;
          let regs = List.map (gen f env) args in
          let r = fresh f in
          emit f "%s = call @%s(%s)" r (sa_func_name name) (String.concat ", " regs);
          r
      | None ->
          if List.mem_assoc name env then
            unsupported loc
              "calling variable %s (higher-order functions need closures)" name
          else unsupported loc "call to unknown name %s" name)


(* Tail position. A self-recursive tail call becomes parameter
   reassignment plus a jump, because OCaml guarantees constant stack
   for tail recursion and SA has no tail-call instruction. Mutual tail
   calls still grow the stack; that needs a trampoline or backend
   support, and RESULT says so. *)
let rec gen_tail f env (self : (string * string list) option) e =
  match e.pexp_desc with
  | Pexp_ifthenelse (cond, then_e, else_e) ->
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
  | Pexp_sequence (a, b) ->
      let _ = gen f env a in
      gen_tail f env self b
  | Pexp_let (Nonrecursive, bindings, body) ->
      let env =
        List.fold_left
          (fun env vb ->
            match vb.pvb_pat.ppat_desc with
            | Ppat_var { txt = name; _ } ->
                let r = gen f env vb.pvb_expr in
                let v = rename name in
                emit f "%s = %s" v r;
                (name, v) :: env
            | Ppat_any | Ppat_construct ({ txt = Longident.Lident "()"; _ }, None) ->
                let _ = gen f env vb.pvb_expr in
                env
            | _ -> unsupported vb.pvb_pat.ppat_loc "this pattern in let")
          env bindings
      in
      gen_tail f env self body
  | Pexp_constraint (e, _) -> gen_tail f env self e
  | Pexp_apply
      ({ pexp_desc = Pexp_ident { txt = Longident.Lident name; _ }; _ }, args)
    when (match self with
          | Some (n, ps) -> n = name && List.length ps = List.length args
          | None -> false) ->
      let _, params = Option.get self in
      let args =
        List.map
          (fun (lab, a) ->
            match lab with
            | Nolabel -> a
            | _ -> unsupported a.pexp_loc "labelled or optional argument")
          args
      in
      (* Evaluate every argument before touching any parameter. *)
      let regs = List.map (gen f env) args in
      let temps =
        List.map
          (fun r -> let t = fresh f in emit f "%s = %s" t r; t)
          regs
      in
      List.iter2 (fun p t -> emit f "%s = %s" p t) params temps;
      emit f "jmp L_ENTRY"
  | _ ->
      let r = gen f env e in
      emit f "return %s" r

(* ---------- top level ---------- *)

let rec collect_params acc e =
  match e.pexp_desc with
  | Pexp_fun (Nolabel, None, pat, body) ->
      let p =
        match pat.ppat_desc with
        | Ppat_var { txt; _ } -> txt
        | Ppat_any -> "_"
        | Ppat_construct ({ txt = Longident.Lident "()"; _ }, None) -> "()"
        | _ ->
            unsupported pat.ppat_loc
              "this parameter pattern (only variables, _ and () are in this slice)"
      in
      collect_params (acc @ [ p ]) body
  | Pexp_fun _ -> unsupported e.pexp_loc "labelled or optional parameter"
  | Pexp_function [ { pc_lhs; pc_guard = None; pc_rhs } ] ->
      collect_params acc
        { e with
          pexp_desc = Pexp_fun (Nolabel, None, pc_lhs, pc_rhs) }
  | Pexp_function _ ->
      unsupported e.pexp_loc "function with several cases (match is not in this slice)"
  | Pexp_constraint (e, _) -> collect_params acc e
  | _ -> (acc, e)

type top = Func of string * string list * expression | Init of expression

let classify structure =
  List.concat_map
    (fun item ->
      match item.pstr_desc with
      | Pstr_value (_, bindings) ->
          List.map
            (fun vb ->
              match vb.pvb_pat.ppat_desc with
              | Ppat_var { txt = name; _ } -> (
                  let params, body = collect_params [] vb.pvb_expr in
                  match params with
                  | [] ->
                      (* A top-level value runs in order, like OCaml. Only
                         functions get their own SA function; a plain
                         value would need a global, which SA does not
                         give us directly. Refuse rather than inline it
                         and change evaluation order. *)
                      unsupported vb.pvb_loc
                        "top-level value %s (globals are not in this slice; \
                         make it a function or a local let)"
                        name
                  | _ -> Func (name, params, body))
              | Ppat_any | Ppat_construct ({ txt = Longident.Lident "()"; _ }, None) ->
                  Init vb.pvb_expr
              | _ -> unsupported vb.pvb_pat.ppat_loc "this top-level pattern")
            bindings
      | Pstr_eval (e, _) -> [ Init e ]
      | Pstr_type _ ->
          unsupported item.pstr_loc "type definition (variants/records are not in this slice)"
      | Pstr_module _ | Pstr_open _ | Pstr_modtype _ | Pstr_recmodule _
      | Pstr_include _ ->
          unsupported item.pstr_loc "modules (not in this slice)"
      | Pstr_exception _ -> unsupported item.pstr_loc "exception definition"
      | Pstr_primitive _ -> unsupported item.pstr_loc "external primitive"
      | Pstr_attribute _ -> []
      | _ -> unsupported item.pstr_loc "this top-level item")
    structure

let runtime = {|
@extern sa_print_bytes(&msg: ptr, len: u64) -> void
@const OCAML_MINUS = utf8:"-"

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
      | Func (name, params, _) ->
          if Hashtbl.mem functions name then
            unsupported Location.none "duplicate top-level function %s" name;
          Hashtbl.add functions name (List.length params)
      | Init _ -> ())
    tops;
  let bodies = Buffer.create 4096 in
  List.iter
    (function
      | Func (name, params, body) ->
          let f = new_func () in
          let env =
            List.map
              (fun p -> if p = "()" || p = "_" then (p, rename "unit") else (p, rename p))
              params
          in
          Printf.bprintf bodies "\n@%s(%s) -> i64:\nL_ENTRY:\n"
            (sa_func_name name)
            (String.concat ", " (List.map (fun (_, r) -> r ^ ": i64") env));
          gen_tail f env (Some (name, List.map snd env)) body;
          Buffer.add_buffer bodies f.buf
      | Init _ -> ())
    tops;
  let f = new_func () in
  let inits = List.filter_map (function Init e -> Some e | Func _ -> None) tops in
  List.iter (fun e -> let _ = gen f [] e in ()) inits;
  emit f "return 0";
  let out = Buffer.create 8192 in
  Printf.bprintf out "// generated by ocaml-sa from %s\n// OCaml int/bool/unit all live in i64; arithmetic truncates to 63 bits\n"
    source_name;
  Buffer.add_string out runtime;
  List.iter
    (fun (n, s) -> Printf.bprintf out "@const %s = utf8:\"%s\"\n" n (escape_sa s))
    !consts;
  Buffer.add_buffer out bodies;
  Buffer.add_string out "\n@main() -> i32:\nL_ENTRY:\n";
  Buffer.add_buffer out f.buf;
  Buffer.contents out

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
    let ic = open_in_bin input in
    let lexbuf = Lexing.from_channel ic in
    Location.init lexbuf input;
    let structure = Parse.implementation lexbuf in
    close_in ic;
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
  | Syntaxerr.Error _ as exn ->
      Location.report_exception Format.err_formatter exn;
      exit 1
