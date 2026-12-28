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
 * 1. A store to a global slot (shared buffer past word 2073) that no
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
 * Shadow-stack mirrors are the fourth case: a mirror roots a
 * register, so it never makes a register needed by itself, and
 * classification also drops the mirrors the control-flow graph
 * proves no collection can need -- collection runs only inside a
 * call, so a value that dies before the next call, on every path
 * including the back edges, was never in danger. That analysis
 * lives beside the classifier, with the call-argument and
 * argument-buffer cases it has to respect. Emission then shrinks
 * each frame to the mirrors that actually survived: the frame was
 * sized for every register the function touched before this pass
 * ran, and on ococ 0.1.42 only 556,522 of its 875,821 slots still
 * had a mirror, while 2,927 functions had none and still paid a
 * push call and a memset at every entry. The shrink is described
 * where it happens, including why the kept digest needs a version
 * bump rather than a record of every rewritten line.
 *
 * Scale, because the target is millions of lines. The analysis is a
 * worklist over monotone facts, not rounds to a fixpoint: each
 * function activates once, each instruction is kept once, each
 * register becomes needed once, and each edge is followed when its
 * source first becomes true. Rounds would have re-scanned every live
 * function once per link in the longest dependency chain, and that
 * is the quadratic this design exists to avoid.
 *
 * Two assumptions carry the slot argument, and both are guarded at
 * run time rather than trusted. The shared buffer must only be read
 * at constant offsets by generated code and by a named handful of
 * runtime helpers, and no other runtime function may reach into the
 * global area. If a guard trips -- a new runtime helper taking the
 * buffer, a Marshal code table scanning globals, anything this pass
 * has not audited -- every slot counts as live, the pass says so on
 * stderr, and the program still gets its unreachable functions
 * removed. Conservative and loud beats clever and silent.
 *
 * ---------- what the cache may remember, and what it may not ----
 *
 * Once the unit cache landed, this pass was the incremental build:
 * about 17s of CPU over 5.8M lines to answer a one-line edit, and
 * profiling put nearly all of it in parsing and classifying text
 * that had not moved, not in the reachability itself. Liveness is a
 * property of the linked program, though. An edit that drops the
 * last reference to a library function makes a whole subtree dead
 * in units nobody touched, and an edit that adds a reference makes
 * dead code live again, so a cache that stored what was kept would
 * link a program nobody compiled. That is the whole invalidation
 * argument, and it cuts the pass in a specific place:
 *
 * - A fragment summary may remember only facts about its own text.
 *   Where its items and lines sit, what each instruction is, which
 *   registers it reads, which names it mentions, which slot or carry
 *   field it touches, and which guards its own lines would trip.
 *   The summary is keyed by the text itself (and this binary), so
 *   an edited unit simply has a different summary and its
 *   neighbours' summaries still describe their own text exactly.
 * - Anything that depends on the rest of the program stays out of
 *   the summary and is decided again on every build. Reachability
 *   is recomputed from main over the summaries. A [&name] is stored
 *   raw and only becomes a const reference if this program defines
 *   that const. Whether an outlined helper in another fragment is
 *   pure is stored as a named question, not an answer. Slot numbers
 *   stay symbolic ([key:index]) until the output is printed, so a
 *   region that moves does not invalidate a single summary. The one
 *   piece of outside context classification really needs -- which
 *   init chunk carries into which, which main's calls decide -- is
 *   spelled out in the cache key, so a program that chains its
 *   chunks differently gets different summaries rather than wrong
 *   ones.
 *
 * The worklist that remains runs over integers: registers are
 * numbers inside a function, functions and slots are numbers
 * inside the program, and the stack is an array rather than a list
 * of variants. Printing copies contiguous kept runs straight out
 * of the fragment text, because most lines survive and a line at a
 * time was measurable. Summaries that miss the cache are computed
 * in forked workers, which is what makes the cold build cheaper
 * too; a function nobody reaches is classified now, where the old
 * pass could skip it, and parallelism plus the cache is the trade
 * that pays for that. docs/DCE-INCREMENTAL.md carries the readings
 * and the split index this pass hands the splitter, so Python does
 * not have to re-lex five million lines to learn what this pass
 * already knows. *)

(* ---------- small string helpers (no Str; the binary does not
   link it, and these shapes are regular enough not to want it) ---- *)

(* Content identity for cache keys and chunk stamps: 128 bits, 32
   hex chars, the shape the MD5 it replaces had, so every consumer
   that spells a digest keeps its spelling. MD5 was the wrong tool
   twice over -- cryptographic strength nobody here needs (the text
   is our own generator's output, and a collision costs a stale
   cache entry, not a forgery), at a price the summary workers
   measured: about 0.60s of CPU hashing every function span on
   ococ 0.1.42, plus the section digests hashing the whole
   fragment text again in the unit workers. Two 64-bit FNV-style
   lanes over eight-byte words, the second lane reading each word
   rotated so the lanes do not track, length mixed in, and a
   splitmix64 avalanche on each lane at the end: on this machine
   100MB hashes in about 0.04s against MD5's 0.28s. The summary
   and kept-digest versions move with the change, so a cache or a
   chunk stamp written by the MD5 spelling is never read as this
   one. *)
let content_digest_substring s start len =
  let open Int64 in
  let rotl v r = logor (shift_left v r) (shift_right_logical v (64 - r)) in
  let avalanche h =
    let h = mul (logxor h (shift_right_logical h 30)) 0xbf58476d1ce4e5b9L in
    let h = mul (logxor h (shift_right_logical h 27)) 0x94d049bb133111ebL in
    logxor h (shift_right_logical h 31)
  in
  let h1 = ref 0xcbf29ce484222325L in
  let h2 = ref 0x84222325cbf29ce4L in
  let stop = start + len in
  let i = ref start in
  while !i + 8 <= stop do
    let v = String.get_int64_ne s !i in
    h1 := mul (logxor !h1 v) 0x100000001b3L;
    h2 := mul (logxor !h2 (rotl v 29)) 0x100000001b3L;
    i := !i + 8
  done;
  if !i < stop then begin
    let v = ref 0L in
    for k = stop - 1 downto !i do
      v := logor (shift_left !v 8) (of_int (Char.code s.[k]))
    done;
    h1 := mul (logxor !h1 !v) 0x100000001b3L;
    h2 := mul (logxor !h2 (rotl !v 29)) 0x100000001b3L
  end;
  let n = of_int len in
  Printf.sprintf "%016Lx%016Lx"
    (avalanche (logxor !h1 n))
    (avalanche (logxor !h2 (mul n 0x9e3779b97f4a7c15L)))

let content_digest s = content_digest_substring s 0 (String.length s)

(* One fragment section, lazy: length, digest and last byte are
   meta the splice and the summary keys read without the text;
   the text itself is inline for a fragment this build generated
   and a slice of its unit-cache file for one read back. The
   parent used to Marshal-decode all 207MB of section text on
   every edit build (cache-read 0.941s of a 1.017s plan) though
   a splice hit touches only the changed fragments' text. The
   record is plain data -- no closure -- so Marshal carries the
   slice through worker results and cache meta alike; forcing
   reads the slice back and checks it against the digest, so a
   torn or foreign cache file fails loudly instead of emitting
   somebody else's text. *)
type section_source =
  | Inline of string
  | Slice of string * int (* cache file, offset; length is below *)

type section = {
  sec_len : int;
  sec_digest : string option;
  sec_last : char option;
  sec_source : section_source;
  mutable sec_forced : string option;
}

let section_of_string ?digest text =
  { sec_len = String.length text;
    sec_digest =
      (match digest with
       | Some _ -> digest
       | None -> Some (content_digest text));
    sec_last =
      (if text = "" then None else Some text.[String.length text - 1]);
    sec_source = Inline text; sec_forced = Some text }

let section_slice ~len ~digest ~last path off =
  { sec_len = len; sec_digest = Some digest; sec_last = last;
    sec_source = Slice (path, off); sec_forced = None }

let section_length s = s.sec_len
let section_digest s = s.sec_digest
let section_last s = s.sec_last

let section_force s =
  match s.sec_forced with
  | Some text -> text
  | None -> (
      match s.sec_source with
      | Inline text -> text
      | Slice (path, off) ->
          let fd = Unix.openfile path [ Unix.O_RDONLY ] 0 in
          let text =
            Fun.protect
              ~finally:(fun () -> Unix.close fd)
              (fun () ->
                ignore (Unix.lseek fd off Unix.SEEK_SET);
                let buf = Bytes.create s.sec_len in
                let rec fill got =
                  if got < s.sec_len then begin
                    let r = Unix.read fd buf got (s.sec_len - got) in
                    if r = 0 then
                      failwith
                        ("ocaml-sa: unit cache section shrank in " ^ path);
                    fill (got + r)
                  end
                in
                fill 0;
                Bytes.unsafe_to_string buf)
          in
          (match s.sec_digest with
           | Some d when content_digest text <> d ->
               failwith
                 ("ocaml-sa: unit cache section digest mismatch in "
                  ^ path)
           | _ -> ());
          s.sec_forced <- Some text;
          text)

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
    if s.[!i] = '\x01' then begin
      (* A symbolic slot reference, \x01key:index\x02. The key is a
         unit name, not a register, and resolved text spelled digits
         here, so the tokeniser steps over the whole span. *)
      while !i < n && s.[!i] <> '\x02' do incr i done;
      if !i < n then incr i
    end
    else
      match ident_at s !i with
      | Some (t, j) -> acc := t :: !acc; i := j
      | None -> incr i
  done;
  List.rev !acc

(* References spelled @name (functions and externs) and &name
   (consts, but also address-of-local in the hand-written runtime,
   which is why the caller filters &name against the const table).
   An @name that a [call] introduces is marked, because the splitter
   needs direct calls and this scan is where the line is already in
   hand; its rule was the regex \bcall @ident, and the boundary
   check below is that rule spelled out. Kinds: 0 = @, 1 = call @,
   2 = &. *)
let refs_in s =
  let n = String.length s and acc = ref [] in
  for i = 0 to n - 1 do
    if s.[i] = '@' || s.[i] = '&' then
      match ident_at s (i + 1) with
      | Some (t, _) ->
          let kind =
            if s.[i] = '&' then 2
            else if
              i >= 5
              && s.[i - 5] = 'c' && s.[i - 4] = 'a' && s.[i - 3] = 'l'
              && s.[i - 2] = 'l' && s.[i - 1] = ' '
              && (i = 5 || not (is_ident s.[i - 6]))
            then 1
            else 0
          in
          acc := (kind, t) :: !acc
      | None -> ()
  done;
  List.rev !acc

let int_of_digits s =
  (* Offsets and small constants only; a number that does not fit an
     OCaml int is a hash constant or a closinfo, never an offset. *)
  int_of_string_opt s

(* Phase timing inside the pass, OCAML_SA_DCE_TIMING=1. The driver's
   own timing says DCE as a lump; this says which part of it a build
   actually paid for, which is the difference between a cache that
   works and one that only looks like it does. *)
(* Boolean knobs: unset, empty, or "0" is off, anything else on --
   the same spelling as bin/main.ml env_flag and compile.sh
   (env-knob audit 2026-12-28).  OCAML_SA_SHAPE_DCE below is the one
   default-on knob and keeps its =0-off spelling. *)
let env_flag name =
  match Sys.getenv_opt name with Some ("" | "0") | None -> false | Some _ -> true

let dce_timing = env_flag "OCAML_SA_DCE_TIMING"

(* DCE modes, user-set 2026-12-25: [Full] is the default and is
   the pass described at the top of this file whole -- unreachable
   items, dead pure/store/mirror/exception-check lines inside live
   functions, empty-init removal and the shadow-frame emission
   rewrites. [Std] is standard item reachability only: a live
   function, const or extern is kept whole, line for line, and only
   items nobody reaches from main (or an unknown root) go. [No]
   never reaches this pass from the driver; it exists so the mode
   has one spelling everywhere. OCAML_SA_DCE=full|std|no picks the
   default, --dce=full|std|no overrides it, and an unknown value
   is a loud error rather than a silent tier. Classification
   summaries are facts about a fragment's own text and stay valid
   across modes; the shape/splice state and kept digests carry the
   mode, because their saved answers do not. *)
type mode = Full | Std | No

let mode_to_string = function Full -> "full" | Std -> "std" | No -> "no"

let mode_of_string = function
  | "full" -> Some Full
  | "std" -> Some Std
  | "no" -> Some No
  | _ -> None

let current_mode =
  ref
    (match Sys.getenv_opt "OCAML_SA_DCE" with
     | None | Some "" -> Full
     | Some v -> (
         match mode_of_string v with
         | Some m -> m
         | None ->
             failwith
               ("OCAML_SA_DCE is not a DCE mode (full, std, no): " ^ v)))

let set_mode m = current_mode := m
let mode () = !current_mode

(* Shadow frames shrink to their surviving mirrors at emission,
   below. OCAML_SA_NO_SHADOW_SHRINK=1 keeps the frame the generator
   sized, which is how the two sides of the measurement ran out of
   one binary; the kept digest carries the switch, because the two
   settings emit different text from the same span and bitmap. *)
let shadow_shrink = not (env_flag "OCAML_SA_NO_SHADOW_SHRINK")

(* Slots whose lifetimes never overlap share one slot, on top of the
   shrink. The classifier colours them where the danger sets are
   already in hand and the summary carries the colouring;
   OCAML_SA_NO_SHADOW_REUSE=1 makes emission ignore it and compact
   alone, which is how the two sides of that measurement ran out of
   one binary with the same summaries. *)
let shadow_reuse = not (env_flag "OCAML_SA_NO_SHADOW_REUSE")

(* The push itself, written out at the entry for frames up to a
   threshold. Compaction and reuse narrowed ococ's frames 60% and
   settle only moved about 5%, which priced what was left plainly:
   the call is the bill, not the scan or the zeroed bytes. Every
   generated entry paid a call to ocaml_gc_shadow_push_st -- a
   backend frame of its own, every variable round-tripping a stack
   slot -- and inside it a memset call for what is now usually
   five words. Emission is the one place that knows the final
   width, so emission writes the bump, the bound check and the
   zeroing out where the width is small enough for fixed stores to
   beat memset, and leaves wider frames on the call they always
   made. OCAML_SA_NO_SHADOW_INLINE=1 keeps the call everywhere,
   which is how the two sides of the measurement ran out of one
   binary; OCAML_SA_SHADOW_INLINE_MAX moves the threshold for the
   same reason, and the kept digest carries both. *)
let shadow_inline = not (env_flag "OCAML_SA_NO_SHADOW_INLINE")

let shadow_inline_max =
  match Sys.getenv_opt "OCAML_SA_SHADOW_INLINE_MAX" with
  | None -> 16
  | Some v -> (
      match int_of_string_opt v with
      | Some n when n >= 0 -> n
      | _ ->
          failwith
            ("OCAML_SA_SHADOW_INLINE_MAX is not a frame width: " ^ v))

(* The inlined entry's check segment, outlined back into the helper
   it came from. Inlining bought settle time with binary size, and
   the size audit priced that trade from the other side at 6.4MB
   gross for the bump, the bound check and the overflow branch.
   The default entry is the helper again, but not quite the entry
   inlining replaced: the call carries a negative width, which is
   ocaml_gc_shadow_push_st's contract for "bump and bound-check, do
   not zero", and the zeroing stays written out after the
   Stack_overflow check, one store a slot, because the memset call
   inside the old push was part of the bill inlining removed and a
   store a slot is not. What comes back is one call a function
   entry; what stays gone is the second call and the wide zeroing.
   Measured on ococ 0.1.187 at the density defaults, one binary and
   the switch alternating: 26,963 entries outline, the SA loses
   269,987 lines and the stripped binary 1.66MB of 88.70MB, less
   than the audit's 3-4MB because a density-default entry line is
   some six bytes and the zeroing stores stay; backend batch falls
   about 1.8s, frame CPU rises about 3% over two interleaved
   rounds, and startup readings sit inside their noise.
   OCAML_SA_NO_SHADOW_OUTLINE=1 restores the inlined entry whole,
   which is how the two sides of the measurement ran out of one
   binary, and OCAML_SA_SHADOW_OUTLINE_MAX moves the width past
   which the zeroing is wide enough to go back to memset inside
   the helper, the same pricing the inline threshold already
   carried. *)
let shadow_outline = not (env_flag "OCAML_SA_NO_SHADOW_OUTLINE")

let shadow_outline_max =
  match Sys.getenv_opt "OCAML_SA_SHADOW_OUTLINE_MAX" with
  | None -> 16
  | Some v -> (
      match int_of_string_opt v with
      | Some n when n >= 0 -> n
      | _ ->
          failwith
            ("OCAML_SA_SHADOW_OUTLINE_MAX is not a frame width: " ^ v))

(* A frame with no surviving mirror that still names a top -- the
   leaf that makes direct calls and roots nothing across them --
   keeps no frame at all now, only the top itself. It used to load
   the top into v_sh, run the Stack_overflow check on a value that
   cannot be zero, and add zero to name the top; the entry is the
   one load that names it, straight into v_sht. The census behind
   this cut found no such frame on ococ 0.1.187 or in the gate
   corpus -- a direct call mirrors its closure and reloads it, so
   the shape is unreachable in generated code today -- and the
   entry is kept exact and checked rather than claimed as a
   saving. OCAML_SA_NO_SHADOW_LEAF=1 keeps the older entry for the
   same one-binary measurement. *)
let shadow_leaf = not (env_flag "OCAML_SA_NO_SHADOW_LEAF")

(* The entry zeroing, minus the slots the prologue itself mirrors.
   The outlined and inlined entries zero every slot after the push,
   then the invariants mirror closure, environment and arguments
   straight-line into some of those slots before the first label,
   branch or call -- 91,802 of 144,808 zero stores on ococ 0.1.187
   are overwritten before any safepoint. Collection runs only
   inside ocaml_alloc or an explicit Gc call, stop-the-world, so
   between the push and the first call nothing scans the frame:
   the outlined entry already publishes the bumped top inside the
   helper and zeroes after it returns, which is the same window.
   A slot mirrored in that straight-line window therefore needs
   no zero; a slot first mirrored later keeps it, because a call
   may intervene. The scan stops at the first label, branch,
   return, call or trapping division, and only kept mirror stores
   count. OCAML_SA_NO_SHADOW_ZERO_ELIDE=1 keeps every zero store,
   which is how the two sides of the measurement run out of one
   binary; the kept digest carries the switch. *)
let shadow_zero_elide =
  not (env_flag "OCAML_SA_NO_SHADOW_ZERO_ELIDE")

(* The outlined entry's remaining zero stores, handed back to the
   helper. Census of ococ 194's final SA (2026-12-26): 46,312
   zero stores, 46,043 of them prologue zeroing after the outlined
   push, only 269 dead-slot stores elsewhere; 28,520 entries push
   a negative width and zero in the caller, 2,510 already push
   positive and let the helper memset. A positive width is the
   same push with the memset included, so an outlined entry whose
   kept zero stores reach the threshold can flip its width sign
   and drop the stores whole -- the helper zeroes slots the
   prologue would have mirrored anyway, which is wasted work but
   no correctness question, and the top is published before the
   memset exactly as the caller-zeroing window already allows.
   What it costs is a memset call inside the helper at every such
   entry, against one store a slot in the caller; the threshold
   is where that trade is priced. A hot recursive entry with one
   kept zero store measured about 13% slower flipped (memset of
   the whole frame against the one store), so the default starts
   at three kept stores: on ococ 194 that flips 6,058 entries and
   deletes 26,286 stores, against 20,312 entries and 46,312
   stores at one. OCAML_SA_SHADOW_ZERO_HELPER_MIN moves the
   threshold; 0 keeps the caller stores, which is how the two
   sides of the measurement run out of one binary. The kept
   digest and the shape switches carry the value. *)
let shadow_zero_helper_min =
  match Sys.getenv_opt "OCAML_SA_SHADOW_ZERO_HELPER_MIN" with
  | None -> 3
  | Some v -> (
      match int_of_string_opt v with
      | Some n when n >= 0 -> n
      | _ ->
          failwith
            ("OCAML_SA_SHADOW_ZERO_HELPER_MIN is not a store count: " ^ v))

(* The shadow rewrites are part of [Full]; [Std] keeps a live
   function's entry exactly as generated. *)
let shadow_shrink_on () = !current_mode = Full && shadow_shrink
let shadow_reuse_on () = !current_mode = Full && shadow_reuse
let shadow_inline_on () = !current_mode = Full && shadow_inline
let shadow_outline_on () = !current_mode = Full && shadow_outline
let shadow_leaf_on () = !current_mode = Full && shadow_leaf
let shadow_zero_elide_on () = !current_mode = Full && shadow_zero_elide
(* A field argument of an alloc helper needs no caller mirror for
   that call. The mirror walk below endangers every operand of a
   collecting call, because a helper may allocate before it roots
   what it was handed; ocaml_blk1..12 are the audited exception,
   generated in bin/main.ml to push every field on the shadow
   stack before ocaml_alloc_st and reload it into the fresh block
   after, so the helper roots the fields itself and the caller's
   spill is redundant exactly when nothing past the call still
   needs the value in updated form. That second half is not a new
   question: a value live after the call enters danger when the
   walk crosses the call backward, and a reload after the call
   endangers its register outright, so exempting the operand use
   alone drops only mirrors whose value the blk call consumes for
   good. The 2026-12-25 residual census counted 86,996 spills
   immediately before a blk call naming the spilled value, 73,889
   of them linear-dead; the walk is the liveness-correct form of
   that count. OCAML_SA_NO_DEAD_SPILL_BLK=1 endangers blk operands
   like any other call's, which is how the two sides of the
   measurement run out of one binary; the switch changes
   classification itself, so the classify cache key and the shape
   switches carry it, not only the kept digest. *)
let dead_spill_blk = not (env_flag "OCAML_SA_NO_DEAD_SPILL_BLK")

let dce_t0 = ref 0.
let dce_a0 = ref 0.
let dce_w0 = ref 0.
let dce_mark label =
  if dce_timing then begin
    let t = Sys.time () in
    let w = Unix.gettimeofday () in
    let a = Gc.allocated_bytes () in
    (* Wall beside CPU, for the reason bin/main.ml's timing carries
       both: the summary phases fork workers and then wait, so the
       parent's CPU there is the cache read-back and nothing about
       how long the build stood in the phase. *)
    Printf.eprintf
      "ocaml-sa: dce-phase: %-18s %8.3fs cpu %8.3fs wall alloc %.1fMB\n" label
      (t -. !dce_t0) (w -. !dce_w0) ((a -. !dce_a0) /. 1048576.);
    dce_t0 := t;
    dce_w0 := w;
    dce_a0 := a
  end

(* Sub-phase accounting inside a summary worker,
   OCAML_SA_DCE_SUBTIMING=1. The worker line says how long its
   summaries took as a lump, and SIGPROF samples blur that lump
   across the collector, so this splits it where the work actually
   is: parse offsets/walk/build/digest/assemble, classify
   shape/closure/main/pure/mirror/exn/blob, and the cache write.
   Off, a lap is one boolean read a function. *)
let dce_subtiming = env_flag "OCAML_SA_DCE_SUBTIMING"
let dce_sub = Array.make 16 0.
let dce_sub_n = Array.make 16 0
let dce_lap t i =
  if dce_subtiming then begin
    let now = Sys.time () in
    dce_sub.(i) <- dce_sub.(i) +. (now -. !t);
    t := now
  end
let dce_sub_report () =
  if dce_subtiming then begin
    let names =
      [| "parse-offsets"; "parse-walk"; "parse-build"; "parse-digest";
         "parse-assemble"; "cls-shape"; "cls-closure"; "cls-main";
         "cls-pure"; "cls-mirror"; "cls-exn"; "cls-blob"; "cache-write";
         "nfuncs/body/checks"; "region-lines"; "cls-other" |]
    in
    Array.iteri
      (fun i v ->
        if v > 0. || dce_sub_n.(i) > 0 then
          Printf.eprintf "ocaml-sa: dce sub: %-18s %8.3fs cpu n=%d\n"
            names.(i) v dce_sub_n.(i))
      dce_sub
  end

(* ---------- the summary: one fragment's own facts ---------- *)

type kind = Extern | Const | Func | Unknown

(* An offset in a load or a store. Generated code reaches a global
   slot through a symbolic reference the link has not numbered yet,
   a saved .sa spells the number, and everything else is a number
   too. Keeping the symbolic spelling is what lets a summary outlive
   a slot region moving. *)
type offset = Num of int | Slot of string (* "key:index" *)

(* The big integer tables a summary carries -- line offsets, ref
   starts, operands, edges -- are packed into a bytes, not int
   arrays. An int array marshals element by element and lands in
   the heap at eight bytes an entry plus a header per array; on
   the big target the summaries held about 400MB of heap that way
   and reading them back was the largest single slice of an edit
   build's DCE, ahead of the worklist itself. A bytes marshals as
   one block copy, and the decode below is byte loads and shifts
   with no allocation, which the worklist pays per access and
   still comes out ahead.

   The entry width is the table's own, spelled in its first byte:
   most tables' values are small -- a function's operand count, a
   register number, a slot index -- and four bytes an entry made
   the summaries 186MB on the big target, more than the .sa they
   describe, read back through Marshal on every edit. Widths run
   one to four bytes, chosen by the largest value the table
   actually holds; line offsets in a large fragment still take
   three or four. Every packed value is a count, an offset or an
   index, so it fits a signed 32-bit word with room to spare;
   [pack_ints] says so loudly rather than truncating, because a
   fragment past two gigabytes is a shape this pass has not
   audited. [c_load], [c_arg] and [c_carry_loads] are signed,
   because a carry field offset is spelled with its sign in the
   text; a signed table's width is chosen for its range, and the
   decode sign-extends from that width. *)
let pack_width_upto signed a len =
  let lo = ref 0 and hi = ref 0 in
  for i = 0 to len - 1 do
    let v = a.(i) in
    if v < !lo then lo := v;
    if v > !hi then hi := v
  done;
  if (not signed && !lo < 0) || !lo < -0x80000000 || !hi > 0x7fffffff then
    invalid_arg
      (Printf.sprintf
         "dce summary value range %d..%d does not pack into 32 bits" !lo
         !hi);
  let fits w =
    if signed then
      !lo >= -(1 lsl (8 * w - 1)) && !hi < 1 lsl (8 * w - 1)
    else !hi < 1 lsl (8 * w)
  in
  if fits 1 then 1 else if fits 2 then 2 else if fits 3 then 3 else 4

let pack_ints_upto signed a len =
  let w = pack_width_upto signed a len in
  let b = Bytes.create (1 + w * len) in
  Bytes.unsafe_set b 0 (Char.unsafe_chr w);
  (* By width, because the inner loop over a width the table has
     already settled ran once an entry of every summary. *)
  (match w with
   | 1 ->
       for i = 0 to len - 1 do
         Bytes.unsafe_set b (1 + i) (Char.unsafe_chr (a.(i) land 0xff))
       done
   | 2 ->
       for i = 0 to len - 1 do
         let v = a.(i) and o = 1 + 2 * i in
         Bytes.unsafe_set b o (Char.unsafe_chr (v land 0xff));
         Bytes.unsafe_set b (o + 1) (Char.unsafe_chr ((v lsr 8) land 0xff))
       done
   | 3 ->
       for i = 0 to len - 1 do
         let v = a.(i) and o = 1 + 3 * i in
         Bytes.unsafe_set b o (Char.unsafe_chr (v land 0xff));
         Bytes.unsafe_set b (o + 1) (Char.unsafe_chr ((v lsr 8) land 0xff));
         Bytes.unsafe_set b (o + 2) (Char.unsafe_chr ((v lsr 16) land 0xff))
       done
   | _ ->
       for i = 0 to len - 1 do
         let v = a.(i) and o = 1 + 4 * i in
         Bytes.unsafe_set b o (Char.unsafe_chr (v land 0xff));
         Bytes.unsafe_set b (o + 1) (Char.unsafe_chr ((v lsr 8) land 0xff));
         Bytes.unsafe_set b (o + 2) (Char.unsafe_chr ((v lsr 16) land 0xff));
         Bytes.unsafe_set b (o + 3) (Char.unsafe_chr ((v lsr 24) land 0xff))
       done);
  b

let pack_ints a = pack_ints_upto false a (Array.length a)
let pack_ints_signed a = pack_ints_upto true a (Array.length a)

let[@inline] packed_get b i =
  let w = Char.code (Bytes.unsafe_get b 0) in
  let o = 1 + i * w in
  if w = 2 then
    Char.code (Bytes.unsafe_get b o)
    lor (Char.code (Bytes.unsafe_get b (o + 1)) lsl 8)
  else if w = 1 then Char.code (Bytes.unsafe_get b o)
  else if w = 4 then
    Char.code (Bytes.unsafe_get b o)
    lor (Char.code (Bytes.unsafe_get b (o + 1)) lsl 8)
    lor (Char.code (Bytes.unsafe_get b (o + 2)) lsl 16)
    lor (Char.code (Bytes.unsafe_get b (o + 3)) lsl 24)
  else
    Char.code (Bytes.unsafe_get b o)
    lor (Char.code (Bytes.unsafe_get b (o + 1)) lsl 8)
    lor (Char.code (Bytes.unsafe_get b (o + 2)) lsl 16)

let[@inline] packed_get_signed b i =
  let w = Char.code (Bytes.unsafe_get b 0) in
  let v = packed_get b i in
  if v >= 1 lsl (8 * w - 1) then v - (1 lsl (8 * w)) else v

let packed_len b =
  (Bytes.length b - 1) / Char.code (Bytes.unsafe_get b 0)

(* The same packed table at an offset inside a larger blob. A
   classification's eight tables and a function parse's three used
   to be eight and three separate bytes blocks; on the big target
   that was about 270k small blocks for the summary reader to
   allocate and the collector to scan on every edit, for tables
   that are always read together. They now travel concatenated in
   one blob per function, offsets in the record, and these
   accessors read a table where it sits. The width byte is at the
   table's own start, exactly as before. *)
let[@inline] packed_get_at b base i =
  let w = Char.code (Bytes.unsafe_get b base) in
  let o = base + 1 + i * w in
  if w = 2 then
    Char.code (Bytes.unsafe_get b o)
    lor (Char.code (Bytes.unsafe_get b (o + 1)) lsl 8)
  else if w = 1 then Char.code (Bytes.unsafe_get b o)
  else if w = 4 then
    Char.code (Bytes.unsafe_get b o)
    lor (Char.code (Bytes.unsafe_get b (o + 1)) lsl 8)
    lor (Char.code (Bytes.unsafe_get b (o + 2)) lsl 16)
    lor (Char.code (Bytes.unsafe_get b (o + 3)) lsl 24)
  else
    Char.code (Bytes.unsafe_get b o)
    lor (Char.code (Bytes.unsafe_get b (o + 1)) lsl 8)
    lor (Char.code (Bytes.unsafe_get b (o + 2)) lsl 16)

let[@inline] packed_get_signed_at b base i =
  let w = Char.code (Bytes.unsafe_get b base) in
  let v = packed_get_at b base i in
  if v >= 1 lsl (8 * w - 1) then v - (1 lsl (8 * w)) else v

(* The same decode with the width already in hand. The worklist
   reads a function's tables tens of millions of times on the big
   target -- operand starts, operands, loads, ref starts, refs,
   by-register starts and lines -- and every read used to load the
   width byte from the table's head, in a cache line the burst of
   instructions from that function had no other reason to touch.
   Census put 99% of instruction/register pops in the same
   function as the pop before, so the widths ride on the function
   record the worklist already holds, read once where the tables
   are built. Doubling the operand reads in an experiment cost
   about 0.2s of the worklist's 0.45; this is the cheap half of
   that loop. *)
let[@inline] packed_width b base = Char.code (Bytes.unsafe_get b base)

let[@inline] packed_get_w b base w i =
  let o = base + 1 + i * w in
  if w = 2 then
    Char.code (Bytes.unsafe_get b o)
    lor (Char.code (Bytes.unsafe_get b (o + 1)) lsl 8)
  else if w = 1 then Char.code (Bytes.unsafe_get b o)
  else if w = 4 then
    Char.code (Bytes.unsafe_get b o)
    lor (Char.code (Bytes.unsafe_get b (o + 1)) lsl 8)
    lor (Char.code (Bytes.unsafe_get b (o + 2)) lsl 16)
    lor (Char.code (Bytes.unsafe_get b (o + 3)) lsl 24)
  else
    Char.code (Bytes.unsafe_get b o)
    lor (Char.code (Bytes.unsafe_get b (o + 1)) lsl 8)
    lor (Char.code (Bytes.unsafe_get b (o + 2)) lsl 16)

let[@inline] packed_get_signed_w b base w i =
  let v = packed_get_w b base w i in
  if v >= 1 lsl (8 * w - 1) then v - (1 lsl (8 * w)) else v

(* Concatenate table bytes into one blob, answering each part's
   offset. Parts are never empty: a packed table carries at least
   its width byte, and the raw class/kind tables are sized by the
   body, so an offset always names a table start. *)
let blob_of parts =
  let total = List.fold_left (fun a b -> a + Bytes.length b) 0 parts in
  let blob = Bytes.create total in
  let offsets = Array.make (List.length parts) 0 in
  let pos = ref 0 in
  List.iteri
    (fun i part ->
      offsets.(i) <- !pos;
      Bytes.blit part 0 blob !pos (Bytes.length part);
      pos := !pos + Bytes.length part)
    parts;
  (blob, offsets)

(* Instruction classes, as tags in a bytes so a summary stays small
   on disk and the worklist stays in integers.
     0 trivia       1 root          2 pure definition (arg: register)
     3 shadow mirror (arg: register) 4 slot store (arg: fragment slot)
     5 carry store (arg: field offset) 6 fresh-block store (arg: register)
     7 outlined apply (arg: index into c_pa; pure exactly when the
       named helper is, which only the linked program can say)
     8 proved dead by classification itself (an exception check
       the graph shows a later check, or the return, already makes;
       the worklist never keeps it)
     9 shadow reload (arg: register; the generator's lazy reload of
       a value a collection point may have moved. It waits on its
       register like a pure definition, but it is not one: the
       mirror walk reads it as a danger use of the slot, the
       exception-check pass steps over it, and emission renumbers
       its slot with the mirrors) *)
let cls_trivia = 0 and cls_root = 1 and cls_pure = 2 and cls_shadow = 3
and cls_slot_store = 4 and cls_carry_store = 5 and cls_fresh = 6
and cls_apply = 7 and cls_dead = 8 and cls_reload = 9 and cls_clear = 10

type classification = {
  c_blob : bytes;
    (* The nine tables below, concatenated: class tags first
       (raw, one byte a body line, so its length is [c_arg_off]),
       then arg, op_start, operands, load, carry_loads,
       by_reg_start, by_reg and the shadow colouring, each
       packed at its own width.
       arg is signed (a carry store's offset), op_start has body
       lines + 1 entries, operands are register numbers flat,
       load is signed -- per line 0, or a fragment slot + 1, or
       -(carry index + 1), because a load reads the shared buffer
       or the carry block, never both -- and carry_loads are
       signed field offsets. *)
  c_arg_off : int;
  c_op_start_off : int;
  c_operands_off : int;
  c_load_off : int;
  c_carry_loads_off : int;
  c_by_reg_start_off : int;
  c_by_reg_off : int;
  c_shadow_off : int;
    (* The shadow colouring, last in the blob so its length is
       where the blob ends: one entry an original slot up to the
       largest mirrored one, the slot's colour plus one, or zero
       for a slot no surviving mirror uses. Empty when the
       classifier could not colour the frame -- no collection
       point, a graph it cannot spell, a mirror shape outside the
       licence -- and emission then compacts alone, which is what
       it did before the colouring existed. *)
  c_pa : (int * string) array; (* register, outlined helper *)
  c_nregs : int;
    (* Edges out of a register: the pure definitions, mirrors and
       fresh-block stores that wake up when it becomes needed. An
       outlined apply sits here too; if its helper turns out not to
       be pure the line is a root as well, and the kept check absorbs
       the duplicate. *)
  c_slot_guard : string option;
  c_carry_guards : (string * string) list;
    (* Guards this function's own lines would trip, recorded rather
       than tripped. The old pass classified a function when the
       program reached it, so a dead function's guard never fired;
       applying these on activation, and on a purity probe, keeps
       exactly that meaning now that classification runs early. *)
  c_pure_base : bool;
  c_pure_deps : string list;
    (* For an outlined helper: whether its own lines pass the purity
       criteria, and the helpers its applies name. Purity itself is
       a question about the program, so it is not stored. *)
}

type func_parse = {
  fp_blob : bytes;
    (* Ref starts (packed, body lines + 1), refs (packed) and ref
       kinds (raw), concatenated like a classification's tables.
       Refs are indexes into the fragment's [p_ref_names]: a name
       like ocaml_alloc occurs hundreds of thousands of times and
       the worklist used to hash the string at every occurrence to
       learn which function, extern or const it meant; the
       fragment's distinct names are resolved once per build
       instead, and an occurrence is an array read. The parameter
       names and the bounce register are not stored at all: they
       are spelled in the head line (and, for main, found by one
       scan), and storing them cost about 270k small blocks of
       cons cells and register-name strings on the big target,
       read back on every edit to answer questions only the
       classifier asks, on the build that computes the summary.
       [bounce_of] re-derives them there. *)
  fp_refs_off : int;
  fp_kind_off : int;
  fp_emit_off : int;
    (* Body lines emit has to look at one by one: a line carrying a
       call/address reference (kinds 1 and 2, the ones the index
       collects) or a symbolic slot reference. Every other kept
       line is copied as part of a run, and emit used to scan all
       five million body lines of the big target to learn that,
       about 0.12s of its 0.33 in a frontend-only round; the lines
       it actually examines are about a tenth of that. Packed line
       indexes in body order, at the end of [fp_blob]. *)
  fp_init_calls : (int * string * string * string) list;
    (* In main and its segments only: line, result, callee, carry. *)
  fp_return_reg : string option;
    (* Segments only: the carry chain follows a segment's return
       register, and nobody else's is ever asked. *)
  fp_globals_line : int;
    (* First body line mentioning where the globals start, for the
       runtime guard, or -1. *)
  fp_init_tags : bytes;
    (* Init chunks only, one byte a body line: the init-removal
       criteria read literal spellings the classification tables
       deliberately drop -- a load ending in +16576 is harmless,
       +16577 is not, and both classify the same -- so the
       projection hashes this tag per line instead of trusting
       the tables to say whether an emptied chunk may vanish.
       Empty for every other function. *)
}

type item = {
  i_kind : kind;
  i_name : string;
  i_trivia : int; (* first trivia line *)
  i_head : int;
  i_end : int; (* one past the last body line *)
  i_body_refs : (int * string) list; (* unknown items only *)
  i_vtable : int;
    (* Consts: the splitter's regex, answered as an index into
       [p_ref_names], or -1. The name is already interned there --
       the head spells it after an @ -- so the option and the
       second copy of the string were two blocks a const for a
       fact the fragment already held. Head references travel the
       same way, packed at fragment level in [p_head_refs]: 120k
       (kind, name) tuples and cons cells on the big target, for
       lists only const activation and unknown items ever read. *)
  i_func : func_parse option;
}

(* Lines are offsets into the fragment text, which the caller keeps.
   Items, trivia, the preamble and the tail are contiguous ranges of
   lines, because the parse partitions the text; that is what lets
   the printer copy runs instead of lines, and what keeps a summary
   from carrying a second copy of the program. *)
type parsed = {
  p_off : bytes; (* packed line offsets *)
  p_nlines : int;
  p_ends_nl : bool;
  p_slot_ref : bytes; (* per line: contains a symbolic slot reference *)
  p_preamble : int * int;
  p_preamble_digest : string;
    (* Digest of the preamble text itself. The preamble is the
       one emitted range no item digest covers, and the partition
       identity folds it in, so a same-length preamble edit --
       a comment digit is enough -- must move the projection or
       the reused index keeps the old chunk identity. *)
  p_items : item array;
  p_head_ref_start : bytes; (* packed; items + 1 *)
  p_head_refs : bytes;
    (* Packed, one entry a head reference: ref-name index * 4 +
       kind, the kinds [refs_in] spells. *)
  p_digests : bytes;
    (* Functions only, 32 hex chars each in item order: the digest
       of the item's whole original span in its fragment, trivia
       through last body line, symbolic slots still symbolic. It is
       computed where the summary is, in a worker on the build that
       generates the unit, and carried in the summary, so an edit
       build never re-hashes unchanged text to name it. The emit
       loop combines it with the kept bitmap and everything
       emission changed -- resolved slot lines, a rewritten init
       call, trivia inherited from an earlier fragment -- into the
       kept digest the split index carries, which is what lets a
       chunk's identity be composed from its items instead of
       hashed out of 150MB of text. Consts and externs have no
       entry: the splitter places only their head line, short
       enough to hash where it stands. One blob rather than a
       string a function, for the block-count reasons above. *)
  p_ref_names : string array; (* the fragment's distinct @/& names *)
  p_tail : int * int;
  p_lead_body : bool;
  p_projection : string;
    (* Shape projection of this fragment's parse facts, computed
       where the summary is so an edit build reads it instead of
       re-hashing the tables. See [parse_projection]. *)
    (* Lines before the first item that are neither trivia nor an
       item. In a whole file they join the preamble; in a later
       fragment they would have been the previous item's body, so
       the caller falls back to one fragment rather than guess. *)
}

type classified = {
  cl_slots : string array; (* "key:index", or "#<byte offset>" *)
  cl_funcs : classification option array; (* per item *)
  cl_projection : string;
}

type shape_hash = { mutable sh1 : int; mutable sh2 : int }

let sh_new () = { sh1 = 0x2545F491; sh2 = 0x9E3779B9 }

(* Native ints, not Int64: the projection hashes tens of megabytes
   of summary tables and boxed 64-bit arithmetic allocated about a
   gigabyte doing it, more than the worklist it saves. *)
let sh_word h w =
  h.sh1 <- (h.sh1 lxor w) * 0x1000193;
  h.sh2 <- (h.sh2 lxor (w lxor (h.sh1 lsr 29))) * 0x1000193

let sh_int h n = sh_word h n

let sh_bytes h b =
  let n = Bytes.length b in
  sh_int h n;
  let i = ref 0 in
  while !i + 8 <= n do
    let j = !i in
    sh_word h
      (Char.code (Bytes.unsafe_get b j)
       lor (Char.code (Bytes.unsafe_get b (j + 1)) lsl 8)
       lor (Char.code (Bytes.unsafe_get b (j + 2)) lsl 16)
       lor (Char.code (Bytes.unsafe_get b (j + 3)) lsl 24)
       lor (Char.code (Bytes.unsafe_get b (j + 4)) lsl 32)
       lor (Char.code (Bytes.unsafe_get b (j + 5)) lsl 40)
       lor (Char.code (Bytes.unsafe_get b (j + 6)) lsl 48));
    i := !i + 8
  done;
  if !i < n then begin
    let w = ref 0 in
    for k = n - 1 downto !i do
      w := (!w lsl 8) lor Char.code (Bytes.unsafe_get b k)
    done;
    sh_word h !w
  end

let sh_string h s = sh_bytes h (Bytes.unsafe_of_string s)

let sh_opt_string h = function
  | None -> sh_int h (-1)
  | Some s ->
      sh_int h 1;
      sh_string h s

let sh_hex h = Printf.sprintf "%016x%016x" h.sh1 h.sh2

let parse_projection (p : parsed) =
  let h = sh_new () in
  sh_int h p.p_nlines;
  sh_int h (fst p.p_preamble);
  sh_int h (snd p.p_preamble);
  sh_int h (fst p.p_tail);
  sh_int h (snd p.p_tail);
  sh_int h (if p.p_lead_body then 1 else 0);
  sh_string h p.p_preamble_digest;
  sh_bytes h p.p_slot_ref;
  sh_bytes h p.p_head_ref_start;
  sh_bytes h p.p_head_refs;
  Array.iter (sh_string h) p.p_ref_names;
  Array.iter
    (fun it ->
      sh_int h
        (match it.i_kind with
         | Extern -> 0
         | Const -> 1
         | Func -> 2
         | Unknown -> 3);
      sh_string h it.i_name;
      sh_int h (it.i_head - it.i_trivia);
      sh_int h (it.i_end - it.i_head);
      sh_int h it.i_vtable;
      List.iter
        (fun (k, name) ->
          sh_int h k;
          sh_string h name)
        it.i_body_refs;
      match it.i_func with
      | None -> sh_int h (-1)
      | Some fp ->
          sh_bytes h fp.fp_blob;
          sh_int h fp.fp_refs_off;
          sh_int h fp.fp_kind_off;
          sh_int h fp.fp_emit_off;
          List.iter
            (fun (k, res, callee, carry) ->
              sh_int h k;
              sh_string h res;
              sh_string h callee;
              sh_string h carry)
            fp.fp_init_calls;
          sh_opt_string h fp.fp_return_reg;
          sh_int h fp.fp_globals_line;
          sh_bytes h fp.fp_init_tags)
    p.p_items;
  sh_hex h

let classify_projection (cl : classified) =
  let h = sh_new () in
  Array.iter (sh_string h) cl.cl_slots;
  Array.iter
    (function
      | None -> sh_int h (-1)
      | Some c ->
          sh_bytes h c.c_blob;
          sh_int h c.c_arg_off;
          sh_int h c.c_op_start_off;
          sh_int h c.c_operands_off;
          sh_int h c.c_load_off;
          sh_int h c.c_carry_loads_off;
          sh_int h c.c_by_reg_start_off;
          sh_int h c.c_by_reg_off;
          sh_int h c.c_shadow_off;
          Array.iter
            (fun (r, name) ->
              sh_int h r;
              sh_string h name)
            c.c_pa;
          sh_int h c.c_nregs;
          sh_opt_string h c.c_slot_guard;
          List.iter
            (fun (a, b) ->
              sh_string h a;
              sh_string h b)
            c.c_carry_guards;
          sh_int h (if c.c_pure_base then 1 else 0);
          List.iter (sh_string h) c.c_pure_deps)
    cl.cl_funcs;
  sh_hex h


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

let call_target rhs =
  let s = if starts_with rhs "call @" then Some rhs else None in
  Option.bind s (fun s -> Option.map fst (ident_at s 6))

let generated_name n =
  n = "main" || starts_with n "ocaml_fn_" || starts_with n "ocaml_init_"

let is_segment name = starts_with name "ocaml_init_segment_"

(* Where the shared buffer sits in a generated function. A closure
   body takes (closure, args, bounce), an init chunk takes (bounce,
   carry), and main is the one that allocates it, found by scanning
   its body for the allocation. A generated function whose head
   does not match answers None and is kept whole, because a changed
   calling convention is not something to guess at. Derived from
   the head line wherever it is asked -- parse, to decide whether
   the globals guard applies, and classification, which is the
   only other reader -- rather than stored in the summary; see
   [func_parse]. [body_line] answers body line k. *)
let bounce_of name params body_line nbody =
  if starts_with name "ocaml_fn_" then
    match params with [ _; _; b ] -> Some b | _ -> None
  else if starts_with name "ocaml_init_" then
    match params with [ b; _ ] -> Some b | _ -> None
  else if name = "main" then begin
    let found = ref None in
    for k = 0 to nbody - 1 do
      if !found = None then
        match definition (body_line k) with
        | Some (r, rhs) when rhs = "call @ocaml_make_bounce()" ->
            found := Some r
        | _ -> ()
    done;
    !found
  end
  else None

(* Word 2073 of the shared buffer, in bytes: globals_base_word in
   main.ml. The buffer's own layout (bounce, exception channel,
   identifier counter, builtin identifiers, shared empty array,
   argument area, tick budget, GC state pointer) lives below it
   and is always a root. *)
let globals_base = 8 * 2073

(* Where a line sits in its fragment, and the line itself. *)
let line_range text p i =
  let start = packed_get p.p_off i in
  let stop =
    if i + 1 < p.p_nlines then packed_get p.p_off (i + 1) - 1
    else if p.p_ends_nl then String.length text - 1
    else String.length text
  in
  (start, stop)

let line_string text p i =
  let a, b = line_range text p i in
  String.sub text a (b - a)

(* The splitter asks a const head for its vtable target with a regex
   search, string literals included, so the summary answers that
   same question rather than a tidier one: the first
   [vtable { call = @name }] anywhere in the line. *)
let vtable_target head =
  let needle = "vtable { call = @" in
  let n = String.length head and m = String.length needle in
  let rec go i =
    if i + m > n then None
    else if head.[i] = 'v' && String.sub head i m = needle then
      match ident_at head (i + m) with
      | Some (name, j)
        when j + 2 <= n && head.[j] = ' ' && head.[j + 1] = '}' ->
          Some name
      | _ -> go (i + 1)
    else go (i + 1)
  in
  go 0

(* Names by span, shared by the parse below and the classifier
   further down: the table hashes and compares the bytes where
   they sit, so a name the pass has met before costs no string
   at all. The classifier's section carries why its entries
   hold a register number and a label line; the parse uses the
   same table only to number a fragment's distinct reference
   names, which is the same question with fewer facts. *)

(* The byte readers below skip the bounds check, as the packed
   table readers above do. Every span they are handed was cut from
   line offsets the parse summary recorded for this same text, or
   narrowed from one of those, so the check would only ever
   re-prove what the offsets already say -- tens of millions of
   times a cold build. *)
let rec span_matches text i b s j =
  i = b
  || (String.unsafe_get text i = String.unsafe_get s j
     && span_matches text (i + 1) b s (j + 1))

(* The last byte asked first, because the names these compare
   differ mostly at the end -- registers in a bucket share their
   prefix and their length, [ocaml_init_] and [ocaml_fn_] share
   six bytes -- and a left-to-right walk paid for every shared
   byte before it reached the one that settles the question. *)
let[@inline] span_eq text a b s =
  let m = String.length s in
  b - a = m
  && (m = 0
      || (String.unsafe_get text (b - 1) = String.unsafe_get s (m - 1)
          && span_matches text a b s 0))

let[@inline] span_starts text a b s =
  let m = String.length s in
  b - a >= m
  && (m = 0
      || (String.unsafe_get text (a + m - 1) = String.unsafe_get s (m - 1)
          && span_matches text a (a + m) s 0))

(* [is_ident] and [is_ident_start] as a table, because the token
   scanner asks about every byte of every line and the predicates
   are six comparisons each. 2 starts an identifier, 1 continues
   one. *)
let ident_class =
  Bytes.init 256 (fun i ->
      let c = Char.chr i in
      if is_ident_start c then '\x02'
      else if is_ident c then '\x01'
      else '\x00')

let rec ident_end text i b =
  if
    i < b
    && Bytes.unsafe_get ident_class (Char.code (String.unsafe_get text i))
       <> '\x00'
  then ident_end text (i + 1) b
  else i

(* Where the identifier at [i] ends, or -1 when there is not one.
   [ident_at] for spans, without the string. *)
let[@inline] ident_span text i b =
  if
    i < b
    && Bytes.unsafe_get ident_class (Char.code (String.unsafe_get text i))
       = '\x02'
  then ident_end text (i + 1) b
  else -1

(* The name hash, a word at a time. It used to be FNV-1a over the
   bytes in place, one xor and multiply a byte; the summary workers
   hash every token they look up, and on name-shaped spans (32,000
   register, label and function names, 1.28M hashes) the byte loop
   reads 0.047-0.056s of CPU against 0.023s for this shape. The hash
   is internal to a run -- bucket placement and the probe's first
   comparison, never stored -- so its values may move freely; what
   may not move is that it is a pure function of the span's bytes,
   because the same name arrives both as a span of a fragment and
   as a whole string cut out of one, and the two spellings must
   land in the same bucket. That is why the short form masks a
   little-endian word read past the span's end down to the span's
   own bytes (and builds the same word byte by byte when the span
   ends too near the string's end to read past it), why the tail
   of a long span re-reads its last eight bytes instead of the
   bytes after it, and why the length is mixed in: a trailing zero
   byte is a different name. The splitmix64 avalanche at the end
   is load-bearing, not decoration: the bucket index takes the
   low bits, one multiply leaves those a function of a name's
   first bytes alone, and register names share their prefixes --
   measured on 30,000 register, label and function names in a
   65,536-bucket table, the plain fold probes 53 buckets a name on
   average where the byte loop probed 0.42 and the avalanche
   probes 0.41, at the same 0.021s against the byte loop's 0.050
   for 1.28M hashes. *)
let span_hash text a b =
  let open Int64 in
  let len = b - a in
  let prime = 0x100000001b3L in
  let rec words i h =
    if i + 8 <= b then
      words (i + 8) (mul (logxor h (String.get_int64_le text i)) prime)
    else h
  in
  let h =
    if len < 8 then begin
      let w =
        if a + 8 <= String.length text then
          logand (String.get_int64_le text a)
            (sub (shift_left 1L (8 * len)) 1L)
        else begin
          let w = ref 0L in
          for k = b - 1 downto a do
            w := logor (shift_left !w 8) (of_int (Char.code text.[k]))
          done;
          !w
        end
      in
      mul (logxor 0xcbf29ce484222325L (logxor w (of_int len))) prime
    end
    else begin
      let h = words a 0xcbf29ce484222325L in
      let h =
        if len land 7 = 0 then h
        else mul (logxor h (String.get_int64_le text (b - 8))) prime
      in
      mul (logxor h (of_int len)) prime
    end
  in
  let h = mul (logxor h (shift_right_logical h 30)) 0xbf58476d1ce4e5b9L in
  let h = mul (logxor h (shift_right_logical h 27)) 0x94d049bb133111ebL in
  Int64.to_int (logxor h (shift_right_logical h 31))

type span_name = {
  sn_name : string;
  sn_hash : int; (* so a probe and a rehash need not read the name *)
  mutable sn_reg : int; (* register number, -1 until something assigns one *)
  mutable sn_label : int; (* body line of this label, -1 for none *)
}

type name_table = {
  mutable nt_buckets : int array; (* entry index + 1, 0 for empty *)
  mutable nt_entries : span_name array;
  mutable nt_count : int;
  nt_first : bytes;
    (* Which bytes any name in the table starts with. Most tokens
       are not names at all -- operators, "as", "i64", "store",
       labels, function names -- and a function's registers start
       with two or three letters between them, so this one byte
       read settles most lookups before the hash. It is the table's
       own record, not an assumption about generated names: a
       function whose registers start with every letter simply
       stops benefiting. *)
}

let no_name = { sn_name = ""; sn_hash = 0; sn_reg = -1; sn_label = -1 }

let nt_create hint =
  (* Sized from the body, because most functions are a few hundred
     lines and a table that has to grow twice on the way there pays
     for its own rehashing in the loop this section is trying to
     make cheap. The growth path below is still there for the
     functions whose name count the line count does not predict. *)
  let rec pow2 c = if c >= hint then c else pow2 (2 * c) in
  let cap = pow2 64 in
  { nt_buckets = Array.make cap 0;
    nt_entries = Array.make (max 16 (cap / 2)) no_name; nt_count = 0;
    nt_first = Bytes.make 256 '\x00' }

let rec nt_probe buckets entries mask text a b h i =
  let e = buckets.(i) in
  if e = 0 then -1
  else if
    entries.(e - 1).sn_hash = h && span_eq text a b entries.(e - 1).sn_name
  then e - 1
  else nt_probe buckets entries mask text a b h ((i + 1) land mask)

let[@inline] nt_find tbl text a b =
  if
    a < b
    && Bytes.unsafe_get tbl.nt_first (Char.code (String.unsafe_get text a))
       = '\x00'
  then -1
  else
    let mask = Array.length tbl.nt_buckets - 1 in
    let h = span_hash text a b in
    nt_probe tbl.nt_buckets tbl.nt_entries mask text a b h (h land mask)

let rec nt_place buckets mask i e =
  if buckets.(i) = 0 then buckets.(i) <- e + 1
  else nt_place buckets mask ((i + 1) land mask) e

let nt_add tbl name h =
  if (tbl.nt_count + 1) * 2 > Array.length tbl.nt_buckets then begin
    let buckets = Array.make (2 * Array.length tbl.nt_buckets) 0 in
    let mask = Array.length buckets - 1 in
    for e = 0 to tbl.nt_count - 1 do
      nt_place buckets mask (tbl.nt_entries.(e).sn_hash land mask) e
    done;
    tbl.nt_buckets <- buckets
  end;
  if tbl.nt_count = Array.length tbl.nt_entries then begin
    let bigger = Array.make (2 * tbl.nt_count) no_name in
    Array.blit tbl.nt_entries 0 bigger 0 tbl.nt_count;
    tbl.nt_entries <- bigger
  end;
  let e = tbl.nt_count in
  tbl.nt_count <- e + 1;
  tbl.nt_entries.(e) <- { sn_name = name; sn_hash = h; sn_reg = -1; sn_label = -1 };
  if name <> "" then
    Bytes.unsafe_set tbl.nt_first (Char.code name.[0]) '\x01';
  let mask = Array.length tbl.nt_buckets - 1 in
  nt_place tbl.nt_buckets mask (h land mask) e;
  e

(* One hash a name, however the question ends: the lookup used to
   hash the span, miss, and then hash the string it had just cut
   out of that span to place it, and on ococ most interned names
   are new -- 3.4M of them across the classifier's functions. *)
let nt_intern_span tbl text a b =
  let h = span_hash text a b in
  let found =
    if
      a < b
      && Bytes.unsafe_get tbl.nt_first (Char.code (String.unsafe_get text a))
         = '\x00'
    then -1
    else
      let mask = Array.length tbl.nt_buckets - 1 in
      nt_probe tbl.nt_buckets tbl.nt_entries mask text a b h (h land mask)
  in
  if found >= 0 then found else nt_add tbl (String.sub text a (b - a)) h

let nt_intern_string tbl s =
  match nt_find tbl s 0 (String.length s) with
  | -1 -> nt_add tbl s (span_hash s 0 (String.length s))
  | e -> e

let rec trim_left text i b =
  if
    i < b
    && (String.unsafe_get text i = ' ' || String.unsafe_get text i = '\t')
  then trim_left text (i + 1) b
  else i

let rec trim_right text a j =
  if
    j > a
    && (String.unsafe_get text (j - 1) = ' '
       || String.unsafe_get text (j - 1) = '\t')
  then trim_right text a (j - 1)
  else j

(* The four bytes the parse's one scan cares about, as a table:
   1 ends a line, 2 starts a symbolic slot, 3 may introduce a
   reference. Everything else in a quarter gigabyte is 0. *)
let parse_byte_class =
  let b = Bytes.make 256 '\x00' in
  Bytes.set b (Char.code '\n') '\x01';
  Bytes.set b 1 '\x02';
  Bytes.set b (Char.code '@') '\x03';
  Bytes.set b (Char.code '&') '\x03';
  b

let parse_fragment ~first text =
  let __t = ref (if dce_subtiming then Sys.time () else 0.) in
  let n = String.length text in
  let ends_nl = n > 0 && text.[n - 1] = '\n' in
  (* Line offsets, slot-reference flags and reference positions in
     one scan. The old parse split the text into a string per line,
     which on the big target is 5.8M strings before the analysis
     starts; the version after that scanned the fragment for lines
     here and then walked every byte of every body line again in
     the build, behind a closure allocated a line, to find the
     [@] and [&] bytes -- on ococ 0.1.181 that second walk was
     7.1M closures over a quarter gigabyte to find some 760,000
     references, one line in nine. [String.index_from] does not
     rescue this, because in OCaml 4.14 it is the same byte loop
     with a call a line on top, which a microbenchmark on the
     captured 181 texts priced plainly: 0.67s against the plain
     loop's 0.62, and 0.55 for this table-driven scan finding
     lines and references together. So the fragment is read once,
     and everything below merges against positions instead of
     re-reading bytes. *)
  let offs = ref [||] and count = ref 0 in
  let slot_ref = ref (Bytes.create 0) in
  let ref_pos = ref (Array.make (max 256 (n / 192)) 0) and nref_pos = ref 0 in
  if n > 0 then begin
    let cap = ref (max 1024 (n / 24)) in
    offs := Array.make !cap 0;
    slot_ref := Bytes.make !cap '\x00';
    let push o =
      if !count = !cap then begin
        let bigger = Array.make (2 * !cap) 0 in
        Array.blit !offs 0 bigger 0 !cap;
        offs := bigger;
        let b = Bytes.make (2 * !cap) '\x00' in
        Bytes.blit !slot_ref 0 b 0 !cap;
        slot_ref := b;
        cap := 2 * !cap
      end;
      !offs.(!count) <- o;
      incr count
    in
    let push_ref o =
      if !nref_pos = Array.length !ref_pos then begin
        let bigger = Array.make (2 * !nref_pos) 0 in
        Array.blit !ref_pos 0 bigger 0 !nref_pos;
        ref_pos := bigger
      end;
      !ref_pos.(!nref_pos) <- o;
      incr nref_pos
    in
    push 0;
    (* A comment line's @name is not a reference: counting it kept
       dead externs alive in the index's call table, which then
       named an item the program never emitted and refused the
       partition -- and the shape state with it -- over a comment.
       The trivia and classification readers already spell comment
       as the two bytes at the line's start; this scan does too. *)
    let comment_line = ref (n >= 2 && text.[0] = '/' && text.[1] = '/') in
    for i = 0 to n - 1 do
      let k =
        Bytes.unsafe_get parse_byte_class
          (Char.code (String.unsafe_get text i))
      in
      if k <> '\x00' then
        if k = '\x01' then begin
          if i + 1 < n then push (i + 1);
          comment_line :=
            i + 3 <= n && text.[i + 1] = '/' && text.[i + 2] = '/'
        end
        else if !comment_line then ()
        else if k = '\x02' then
          Bytes.unsafe_set !slot_ref (!count - 1) '\x01'
        else push_ref i
    done
  end;
  let ref_pos = !ref_pos and nref_pos = !nref_pos in
  let p_off = Array.sub !offs 0 !count in
  let p_slot_ref = Bytes.sub !slot_ref 0 !count in
  if dce_subtiming then begin dce_sub_n.(0) <- dce_sub_n.(0) + !count; dce_sub_n.(1) <- dce_sub_n.(1) + n end;
  dce_lap __t 0;
  (* A line's bounds as two integers asked separately, because the
     pair was a tuple for every line in the program -- the walk
     below allocated two thirds of a gigabyte on ococ 0.1.181 just
     to learn where lines sit, between this tuple, the blank check's
     fresh closure a line, and asking both questions twice. *)
  let line_stop i =
    if i + 1 < !count then p_off.(i + 1) - 1
    else if ends_nl then n - 1
    else n
  in
  let line i =
    let start = p_off.(i) in
    String.sub text start (line_stop i - start)
  in
  let rec blank j b =
    j >= b
    || ((String.unsafe_get text j = ' ' || String.unsafe_get text j = '\t')
       && blank (j + 1) b)
  in
  (* Trivia and item heads are settled on the span. Every line used
     to be cut out of the text twice before its body was even read
     -- once to learn it was not a comment, once to learn it was
     not a head -- and almost every line is neither: a comment
     starts with the two bytes [starts_with] asked for, an empty
     line is spaces and tabs, and every head [item_head] knows
     starts with [@]. Only a line that could be a head is cut. *)
  let is_trivia a b =
    (b - a >= 2 && text.[a] = '/' && text.[a + 1] = '/') || blank a b
  in
  (* The same walk the whole-file parse did, over line numbers. Only
     the first fragment may have a preamble; a later fragment's
     leading trivia belongs to its first item, exactly as it would
     have in the concatenated file, and trailing trivia is left for
     the caller to stitch onto whatever comes next. *)
  let preamble_end = ref 0 and lead_body = ref false in
  let items = ref [] and pending = ref 0 (* first pending trivia line *) in
  let cur = ref None in
  let seen_item = ref false in
  let preamble_set = ref (not first) in
  let flush upto =
    match !cur with
    | Some (kind, name, trivia, head) ->
        items := (kind, name, trivia, head, upto) :: !items;
        cur := None
    | None -> ()
  in
  for i = 0 to !count - 1 do
    let a = p_off.(i) and b = line_stop i in
    if is_trivia a b then ()
    else begin
      match (if a < b && text.[a] = '@' then item_head (line i) else None) with
      | Some (kind, name) ->
          flush !pending;
          let trivia =
            if not !preamble_set then begin
              (* The comments before the very first item are the file
                 header, not that item's documentation, and they stay
                 even when the item under them does not. *)
              preamble_set := true;
              preamble_end := i;
              i
            end
            else !pending
          in
          cur := Some (kind, name, trivia, i);
          seen_item := true;
          pending := i + 1
      | None -> (
          match !cur with
          | Some _ -> pending := i + 1
          | None ->
              (* A line before any item that is not a comment. The
                 compiler does not emit one, so a whole file keeps it
                 verbatim in the preamble; a later fragment reports
                 it, because there it would have been body. *)
              if not first then lead_body := true;
              preamble_set := true;
              preamble_end := i + 1;
              pending := i + 1)
    end
  done;
  flush !pending;
  dce_lap __t 1;
  let tail = (!pending, !count) in
  ignore seen_item;
  (* Intern reference names inside the fragment, as small integers.
     ocaml_alloc alone appears hundreds of thousands of times; the
     summary carries each distinct name once, in [p_ref_names], and
     occurrences are indexes into it. *)
  let intern_tbl = nt_create 512 in
  let intern_id_span a b = nt_intern_span intern_tbl text a b in
  let globals_text = string_of_int globals_base in
  let mentions_globals a b =
    let m = String.length globals_text in
    let rec go i =
      i + m <= b
      && ((String.unsafe_get text i = globals_text.[0]
           && span_matches text i (i + m) globals_text 0)
          || go (i + 1))
    in
    go a
  in
  (* An item binary searches the scan's reference positions for
     its own span and its lines merge against the positions they
     actually contain, so a line without a reference costs a
     comparison. The rule for what a position means is
     [refs_in]'s, byte for byte: a reference cannot cross
     the line, and the [call] boundary check looks no further
     back than the line starts. [ref_kind] answers the kind, or -1
     for a byte that introduces no identifier, and leaves the
     name's span in the two cells beside it. *)
  let ref_lower x =
    let lo = ref 0 and hi = ref nref_pos in
    while !lo < !hi do
      let mid = (!lo + !hi) / 2 in
      if ref_pos.(mid) < x then lo := mid + 1 else hi := mid
    done;
    !lo
  in
  let ref_name_a = ref 0 and ref_name_b = ref 0 in
  let ref_kind i a b =
    let j = ident_span text (i + 1) b in
    if j < 0 then -1
    else begin
      ref_name_a := i + 1;
      ref_name_b := j;
      if String.unsafe_get text i = '&' then 2
      else if
        i - a >= 5
        && String.unsafe_get text (i - 5) = 'c'
        && String.unsafe_get text (i - 4) = 'a'
        && String.unsafe_get text (i - 3) = 'l'
        && String.unsafe_get text (i - 2) = 'l'
        && String.unsafe_get text (i - 1) = ' '
        && (i - a = 5 || not (is_ident (String.unsafe_get text (i - 6))))
      then 1
      else 0
    end
  in
  (* One item's references and emit lines, in buffers the fragment
     reuses. Lists consed backwards and then reversed into arrays
     were three copies of every reference; the packed table at the
     end is the only copy the summary keeps. *)
  let refs_buf = ref (Array.make 256 0) in
  let kinds_buf = ref (Bytes.make 256 '\x00') in
  let emit_buf = ref (Array.make 256 0) in
  let grow_ints buf len =
    if len = Array.length !buf then begin
      let bigger = Array.make (2 * len) 0 in
      Array.blit !buf 0 bigger 0 len;
      buf := bigger
    end
  in
  let build_item (kind, name, trivia, head, upto) =
    let head_text = line head in
    let head_refs =
      let a = p_off.(head) and b = line_stop head in
      let acc = ref [] in
      let r = ref (ref_lower a) in
      while !r < nref_pos && ref_pos.(!r) < b do
        let k = ref_kind ref_pos.(!r) a b in
        if k >= 0 then
          acc := intern_id_span !ref_name_a !ref_name_b * 4 + k :: !acc;
        incr r
      done;
      List.rev !acc
    in
    let nbody = upto - head - 1 in
    let func =
      if kind <> Func then None
      else begin
        let params = params_of head_text in
        let bounce =
          bounce_of name params (fun k -> line (head + 1 + k)) nbody
        in
        let ref_start = Array.make (nbody + 1) 0 in
        let total = ref 0 and nemit = ref 0 and interesting = ref false in
        let globals_line = ref (-1) in
        let whole = not (generated_name name && bounce <> None) in
        let r =
          ref (if nbody = 0 then nref_pos else ref_lower p_off.(head + 1))
        in
        for k = 0 to nbody - 1 do
          let a = p_off.(head + 1 + k) and b = line_stop (head + 1 + k) in
          ref_start.(k) <- !total;
          interesting :=
            Bytes.unsafe_get p_slot_ref (head + 1 + k) <> '\x00';
          while !r < nref_pos && ref_pos.(!r) < b do
            let kind = ref_kind ref_pos.(!r) a b in
            if kind >= 0 then begin
              if kind = 1 || kind = 2 then interesting := true;
              grow_ints refs_buf !total;
              if !total = Bytes.length !kinds_buf then begin
                let bigger = Bytes.make (2 * !total) '\x00' in
                Bytes.blit !kinds_buf 0 bigger 0 !total;
                kinds_buf := bigger
              end;
              !refs_buf.(!total) <- intern_id_span !ref_name_a !ref_name_b;
              Bytes.unsafe_set !kinds_buf !total (Char.unsafe_chr kind);
              incr total
            end;
            incr r
          done;
          if !interesting then begin
            grow_ints emit_buf !nemit;
            !emit_buf.(!nemit) <- k;
            incr nemit
          end;
          if whole && !globals_line < 0 && mentions_globals a b then
            globals_line := k
        done;
        ref_start.(nbody) <- !total;
        let init_calls =
          if name <> "main" && not (is_segment name) then []
          else begin
            let acc = ref [] in
            for k = 0 to nbody - 1 do
              match definition (line (head + 1 + k)) with
              | Some (res, rhs) -> (
                  match call_target rhs with
                  | Some callee when starts_with callee "ocaml_init_" -> (
                      match
                        (String.index_opt rhs '(', String.index_opt rhs ')')
                      with
                      | Some i, Some j ->
                          let args =
                            String.sub rhs (i + 1) (j - i - 1)
                            |> String.split_on_char ',' |> List.map trim
                          in
                          (match args with
                           | [ _; carry ] ->
                               acc := (k, res, callee, carry) :: !acc
                           | _ -> ())
                      | _ -> ())
                  | _ -> ())
              | None -> ()
            done;
            List.rev !acc
          end
        in
        let return_reg =
          if not (is_segment name) then None
          else begin
            let found = ref None and k = ref (nbody - 1) in
            while !found = None && !k >= 0 do
              let s = trim (line (head + 1 + !k)) in
              if starts_with s "return " then
                found := Some (trim (String.sub s 7 (String.length s - 7)));
              decr k
            done;
            !found
          end
        in
        let init_tags =
          if not (starts_with name "ocaml_init_") then Bytes.empty
          else begin
            (* The init-removal criteria, spelled per line at parse
               time so the projection can hash them: 4 is a line
               the criteria skip (blank or a label), otherwise
               twice whether the line counts as a return plus
               whether it is harmless. This mirrors the scan in
               the worklist pass exactly, literal +16576 and all;
               the two must move together. *)
            let tags = Bytes.make nbody '\x00' in
            for k = 0 to nbody - 1 do
              let s = trim (line (head + 1 + k)) in
              let label =
                String.length s > 1
                && s.[String.length s - 1] = ':'
                && Option.map snd (ident_at s 0)
                   = Some (String.length s - 1)
              in
              let tag =
                if s = "" || label then 4
                else begin
                  let is_int t =
                    let t = trim t in
                    let m = String.length t in
                    m > 0
                    &&
                    let i = if t.[0] = '-' then 1 else 0 in
                    i < m
                    &&
                    let ok = ref true in
                    for j = i to m - 1 do
                      if t.[j] < '0' || t.[j] > '9' then ok := false
                    done;
                    !ok
                  in
                  let store_vsh =
                    starts_with s "store "
                    &&
                    match ident_at s 6 with
                    | Some ("v_sh", j) ->
                        j < String.length s
                        && (s.[j] = '+' || s.[j] = '-')
                    | _ -> false
                  in
                  let harmless =
                    (match definition s with
                     | Some ("v_sh", rhs) ->
                         call_target rhs = Some "ocaml_gc_shadow_push"
                         || call_target rhs
                            = Some "ocaml_gc_shadow_push_st"
                     | Some (_, rhs) ->
                         is_int rhs
                         || call_target rhs = Some "ocaml_alloc"
                         || call_target rhs = Some "ocaml_alloc_st"
                         || (match call_target rhs with
                             | Some n ->
                                 List.mem n
                                   [ "ocaml_blk1"; "ocaml_blk2"; "ocaml_blk3";
                                     "ocaml_blk4"; "ocaml_blk5"; "ocaml_blk6"; "ocaml_blk7";
                                     "ocaml_blk8"; "ocaml_blk9"; "ocaml_blk10";
                                     "ocaml_blk11"; "ocaml_blk12";
                                     "ocaml_blk1_t0"; "ocaml_blk2_t0";
                                     "ocaml_blk3_t0"; "ocaml_blk3_t247";
                                     "ocaml_blk4_t247"; "ocaml_blk5_t247";
                                     "ocaml_blk6_t247"; "ocaml_blk7_t247";
                                     "ocaml_blk8_t247"; "ocaml_blk9_t247";
                                     "ocaml_blk10_t247"; "ocaml_blk11_t247";
                                     "ocaml_blk12_t247";
    "ocaml_blk1_t1"; "ocaml_blk1_t2"; "ocaml_blk1_t253"; "ocaml_blk1_t4"; "ocaml_blk1_t3"; "ocaml_blk1_t5"; "ocaml_blk2_t11"; "ocaml_blk2_t255"; "ocaml_blk2_t2"; "ocaml_blk2_t3"; "ocaml_blk2_t1"; "ocaml_blk4_t0"; "ocaml_blk5_t0"; "ocaml_blk6_t0"; "ocaml_blk7_t0"; "ocaml_blk8_t0"; "ocaml_blk9_t0"; "ocaml_blk10_t0"; "ocaml_blk11_t0"; "ocaml_blk12_t0" ]
                             | None -> false)
                         || (starts_with rhs "load "
                             && String.length rhs > 6
                             && String.sub rhs
                                  (String.length rhs - 6) 6
                                = "+16576")
                         || starts_with rhs "add v_sh, "
                     | None -> false)
                    || store_vsh
                    || starts_with s "return "
                  in
                  (if starts_with s "return" then 2 else 0)
                  + (if harmless then 1 else 0)
                end
              in
              Bytes.unsafe_set tags k (Char.chr tag)
            done;
            tags
          end
        in
        let fp_blob, fp_offsets =
          blob_of
            [ pack_ints ref_start;
              pack_ints_upto false !refs_buf !total;
              Bytes.sub !kinds_buf 0 !total;
              pack_ints_upto false !emit_buf !nemit ]
        in
        Some
          { fp_blob; fp_refs_off = fp_offsets.(1);
            fp_kind_off = fp_offsets.(2);
            fp_emit_off = fp_offsets.(3);
            fp_init_calls = init_calls; fp_return_reg = return_reg;
            fp_globals_line = !globals_line; fp_init_tags = init_tags }
      end
    in
    let body_refs =
      if kind = Func || nbody = 0 then []
      else begin
        let acc = ref [] in
        let r = ref (ref_lower p_off.(head + 1)) in
        for k = 0 to nbody - 1 do
          let a = p_off.(head + 1 + k) and b = line_stop (head + 1 + k) in
          while !r < nref_pos && ref_pos.(!r) < b do
            let kind = ref_kind ref_pos.(!r) a b in
            if kind >= 0 then begin
              let id = intern_id_span !ref_name_a !ref_name_b in
              acc := (kind, intern_tbl.nt_entries.(id).sn_name) :: !acc
            end;
            incr r
          done
        done;
        List.rev !acc
      end
    in
    let digest =
      if kind <> Func then ""
      else begin
        let start = p_off.(trivia) in
        let stop = if upto < !count then p_off.(upto) else n in
        (let __d = if dce_subtiming then Sys.time () else 0. in
         let v = content_digest_substring text start (stop - start) in
         if dce_subtiming then
           dce_sub.(3) <- dce_sub.(3) +. (Sys.time () -. __d);
         v)
      end
    in
    let vtable =
      if kind <> Const then -1
      else
        match vtable_target head_text with
        | Some target -> nt_intern_string intern_tbl target
        | None -> -1
    in
    ( { i_kind = kind; i_name = name; i_trivia = trivia; i_head = head;
        i_end = upto; i_body_refs = body_refs; i_vtable = vtable;
        i_func = func },
      head_refs, digest )
  in
  (* [items] is newest first; rev_map builds in that order and
     answers oldest first, which is item order. The interned names
     are numbered in build order either way, and every reader
     resolves them through [p_ref_names], so the numbering itself
     is not a fact anything downstream can see. *)
  let built = List.rev_map build_item !items in
  dce_lap __t 2;
  let p_items = Array.of_list (List.map (fun (it, _, _) -> it) built) in
  let head_ref_start = Array.make (List.length built + 1) 0 in
  let head_refs_all = ref [] and head_refs_total = ref 0 in
  List.iteri
    (fun i (_, refs, _) ->
      head_ref_start.(i) <- !head_refs_total;
      head_refs_all := List.rev_append refs !head_refs_all;
      head_refs_total := !head_refs_total + List.length refs)
    built;
  head_ref_start.(List.length built) <- !head_refs_total;
  let digests = Buffer.create 1024 in
  List.iter
    (fun (it, _, digest) ->
      if it.i_kind = Func then Buffer.add_string digests digest)
    built;
  let __r =
  { p_off = pack_ints p_off; p_nlines = !count;
    p_ends_nl = ends_nl; p_slot_ref;
    p_preamble = (0, !preamble_end);
    p_preamble_digest =
      content_digest_substring text 0
        (if !preamble_end < !count then p_off.(!preamble_end) else n);
    p_items;
    p_head_ref_start = pack_ints head_ref_start;
    p_head_refs =
      pack_ints (Array.of_list (List.rev !head_refs_all));
    p_digests = Buffer.to_bytes digests;
    p_ref_names =
      Array.init intern_tbl.nt_count (fun i -> intern_tbl.nt_entries.(i).sn_name);
    p_tail = tail; p_lead_body = !lead_body; p_projection = "" }
  in
  dce_lap __t 4;
  { __r with p_projection = parse_projection __r }

(* ---------- classification: what each instruction is ---------- *)

(* The only calls a generated function may lose. They allocate and
   do nothing else observable to the program: ocaml_alloc zeroes a
   fresh block, ocaml_alloc_st is the same allocator with the state
   in hand and, where the emitter proves the fields land before
   anything can collect, without the zeroing, and ocaml_str_of_const
   copies a const into a fresh string. Removing a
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
   dead data table in a program survived whole behind it. The
   literal helpers are the same audit: each builds one site's
   constant into that site's own slot on first evaluation, and a
   dead call means nobody reads the block, so the slot staying an
   immediate is exactly what an unevaluated literal looks like. *)
let pure_calls =
  [ "ocaml_alloc"; "ocaml_alloc_st"; "ocaml_str_of_const";
    "ocaml_array_maybe_float"; "ocaml_lit_string"; "ocaml_lit_string_h";
    "ocaml_lit_float";
    "ocaml_lit_sized";
    (* The alloc helpers are alloc_st with the field stores folded
       in: they push the fields, allocate, store them into the
       fresh block and restore the shadow top, and nothing else
       observable. Without them here a dead block's helper call is
       a root and every dead data table behind it survives. *)
    "ocaml_blk1"; "ocaml_blk2"; "ocaml_blk3"; "ocaml_blk4";
    "ocaml_blk5"; "ocaml_blk6"; "ocaml_blk7"; "ocaml_blk8";
    "ocaml_blk9"; "ocaml_blk10"; "ocaml_blk11"; "ocaml_blk12";
    "ocaml_blk1_t0"; "ocaml_blk2_t0"; "ocaml_blk3_t0";
    "ocaml_blk3_t247"; "ocaml_blk4_t247"; "ocaml_blk5_t247"; "ocaml_blk6_t247"; "ocaml_blk7_t247"; "ocaml_blk8_t247";
    "ocaml_blk9_t247"; "ocaml_blk10_t247"; "ocaml_blk11_t247"; "ocaml_blk12_t247";
    "ocaml_blk1_t1"; "ocaml_blk1_t2"; "ocaml_blk1_t253"; "ocaml_blk1_t4"; "ocaml_blk1_t3"; "ocaml_blk1_t5"; "ocaml_blk2_t11"; "ocaml_blk2_t255"; "ocaml_blk2_t2"; "ocaml_blk2_t3"; "ocaml_blk2_t1"; "ocaml_blk4_t0"; "ocaml_blk5_t0"; "ocaml_blk6_t0"; "ocaml_blk7_t0"; "ocaml_blk8_t0"; "ocaml_blk9_t0"; "ocaml_blk10_t0"; "ocaml_blk11_t0"; "ocaml_blk12_t0" ]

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
  [ "ocaml_apply"; "ocaml_run_bounce"; "ocaml_lazy_force"; "ocaml_lazy_map_val";
    "ocaml_array_make"; "ocaml_array_create_float"; "ocaml_array_sub";
    "ocaml_array_append"; "ocaml_array_concat"; "ocaml_uncaught";
    "ocaml_lit_string"; "ocaml_lit_string_h"; "ocaml_lit_float";
    "ocaml_lit_sized" ]

(* The two runtime functions allowed to know where the globals start.
   The marker reads every slot to root it, which is exactly why an
   unstored slot has to be a legal immediate; make_bounce fills the
   whole buffer with immediate 1s. Neither makes a slot's value
   observable to the program. *)
let globals_aware =
  [ "ocaml_gc_mark_bounce"; "ocaml_gc_minor_bounce"; "ocaml_make_bounce" ]

let offset_at s j =
  (* Just past a + or a -, at j - 1. Answers the offset and where it
     ends. A symbolic slot only ever appears added; subtracted, it
     is a shape this pass has not audited and the caller treats the
     line as unrecognised, which makes it a root and trips the
     buffer guard if the buffer is involved. *)
  let n = String.length s in
  if j < n && s.[j] = '\x01' then
    match String.index_from_opt s j '\x02' with
    | Some e when s.[j - 1] = '+' ->
        Some (Slot (String.sub s (j + 1) (e - j - 1)), e + 1)
    | _ -> None
  else begin
    let sign = if s.[j - 1] = '-' then -1 else 1 in
    let k = ref j in
    while !k < n && s.[!k] >= '0' && s.[!k] <= '9' do incr k done;
    if !k = j then None
    else
      Option.map
        (fun off -> (Num (sign * off), !k))
        (int_of_digits (String.sub s j (!k - j)))
  end

(* "store base+off, value as ty" and the negative-offset spelling. *)
let store_shape line =
  let s = trim line in
  if not (starts_with s "store ") then None
  else
    match ident_at s 6 with
    | Some (base, j) when j < String.length s && (s.[j] = '+' || s.[j] = '-') ->
        Option.map (fun (off, _) -> (base, off)) (offset_at s (j + 1))
    | _ -> None

(* "load base+off" as a right-hand side, with the width spelled
   ("as ty") only where it is not the default i64, which the
   frontend no longer writes; recorded text may still carry it. *)
let load_shape rhs =
  if not (starts_with rhs "load ") then None
  else
    match ident_at rhs 5 with
    | Some (base, j)
      when j < String.length rhs && (rhs.[j] = '+' || rhs.[j] = '-') -> (
        match offset_at rhs (j + 1) with
        | Some (off, k)
          when k = String.length rhs
               || (k + 4 <= String.length rhs && rhs.[k] = ' '
                   && rhs.[k + 1] = 'a' && rhs.[k + 2] = 's'
                   && rhs.[k + 3] = ' ') ->
            Some (base, off)
        | _ -> None)
    | _ -> None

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

let slot_name = function
  | Slot s -> Some s
  | Num off when off >= globals_base -> Some ("#" ^ string_of_int off)
  | Num _ -> None

(* ---------- classification in place, by offset ----------
 *
 * The classifier used to be the cold build's largest single slice of
 * frontend CPU after type-checking, and almost none of that time
 * was classification. Measured on the big target (ococ 0.1.24, cold
 * summaries, one job), it spent about 9s of CPU and allocated
 * 7.2GB to describe about 170MB of text -- forty-two times the
 * text. Reading the same text in place takes that segment to
 * about 3.3s and 2.0GB in interleaved rounds against the old
 * binary, with all 2394 summaries, the .sa and its index matching
 * byte for byte; the evidence is in the frontend-cold readings.
 * The
 * shape of the waste is easy to see in hindsight. Each function
 * first copied its body into an array of line strings, then
 * [definition] and [store_shape] each walked that array cutting
 * substrings out of every line, and the main loop cut each line
 * again for [trim], [tokens], [refs_in] and [call_target], with
 * [load_shape] re-derived up to four times for one instruction.
 * The parse half shows what the same text should cost: it scans
 * the fragment once for line offsets, hashes each function where
 * it sits with [Digest.substring], and never re-derives a fact it
 * already holds, so it does its half -- per-function MD5 and
 * writing the summary included -- in under a third of the time,
 * even though it still cuts a line string here and there. This
 * section is the classifier brought to that discipline and a step
 * past it, because classification asks so many more questions of
 * each line that cutting the line out at all is what it cannot
 * afford.
 *
 * Nothing about what the classifier decides changes here, and that
 * is a constraint, not a hope. The summary format and
 * [summary_version] stay exactly as they are, because a faster
 * classifier that answers differently is a different pass, and
 * the check that keeps this honest is that the summaries the new
 * binary writes for the same corpus match the old binary's byte
 * for byte, .sa included. That check reaches further than it
 * sounds: Marshal preserves sharing, so the bytes also pin down
 * things like a helper name in [c_pure_deps] being the same string
 * object as the one in [c_pa], and a slot table numbered in the
 * order the classifier first met each slot. The code below
 * therefore keeps the old pass's order of discovery everywhere --
 * registers numbered params first, then definitions in line order,
 * then shadow mirrors as the main loop meets them; slot ids taken
 * where the old code took them; edges by register filled in reverse
 * line order, because the old code built them as a list and walked
 * it as it stood.
 *
 * The mechanics, briefly. A line is a span of the fragment text,
 * two offsets, and the shape readers below are [definition],
 * [store_shape], [load_shape], [call_target], [tokens] and the
 * rest spelled against spans instead of strings -- same shapes,
 * same refusals (a subtracted symbolic slot is still unrecognised,
 * a digit string that does not fit an OCaml int still makes the
 * shape not match), with the string versions kept above for the
 * cold paths that still want them, parse's init calls and the
 * init-removal rewrite. One pass over the body reads every line's
 * shapes into integer tables, so no later question re-reads a line
 * to learn what it is. A string is cut out of the text only when
 * the summary or a guard message actually keeps it: a distinct
 * name the first time it matters, a symbolic slot that turned out
 * to be a slot store or load, a vtable target, a line a guard is
 * complaining about.
 *
 * Names need a table of their own, because the obvious move --
 * hashing the span's substring -- is the allocation this section
 * exists to remove. The table below hashes and compares the bytes
 * where they sit, and an entry carries everything the classifier
 * knows about one spelling: its register number if it has one, and
 * its label's line in the helper check. Register numbers are
 * assigned on demand rather than on insertion, since a name can
 * enter the table long before anything makes it a register (the
 * shadow stack is in there from the start, so a store through it
 * compares as an integer), and the numbering has to follow the
 * old pass's [reg_id] calls, not the table's. A lookup that misses
 * stays a miss: most tokens are operators, types and function
 * names, and interning them all would grow the table to no purpose. *)


(* The classifier's fixed vocabularies as span sets, built once.
   Asking [pure_ops] as a list meant up to thirty-four comparisons
   for every arithmetic line in the program, and the lines that
   miss -- the roots, which are the ones that matter -- always paid
   for all of them. The lists above stay the audited statement of
   what is in each set; these are only how a span asks. *)
let span_set words =
  let tbl = nt_create (4 * List.length words) in
  List.iter (fun w -> ignore (nt_intern_string tbl w)) words;
  tbl

let pure_ops_set = span_set pure_ops
let pure_calls_set = span_set pure_calls
let bounce_receivers_set = span_set bounce_receivers

(* Classify one generated function. The context is exactly what the
   function cannot know from its own text and the cache key spells
   out: which chunk carries into it, if any, and whether its own
   carry has a reader. Everything else the old classifier asked the
   program -- is this const defined, is that helper pure -- became
   data the worklist resolves, for the invalidation reasons at the
   top of the file. *)
(* The classifier's scratch, reused from function to function.
   One function asks for some forty tables sized by its body, its
   registers or its blocks, and ococ has 35,578 functions of at
   most 1,798 lines: allocating the tables fresh was billions of
   bytes of minor heap for the collector to walk past, which the
   profile showed as time in the caller, where the collection a
   finished function triggered landed. A table here is grown to
   the largest function that has needed it and filled to the
   length this function asks for, so no fact survives the function
   that wrote it. Classification is not reentrant -- a worker
   classifies one function at a time, and workers are processes --
   and nothing the summary keeps points into this scratch: the
   packed tables copy what they keep, to the length they keep.
   Each index below is one table's own, in the order the function
   first asks for them. *)
let cls_ints = Array.make 48 [||]
let cls_bytes = Array.make 16 (Bytes.create 0)
let cls_bools = Array.make 4 [||]
let cls_str_opts = Array.make 2 [||]
let cls_modify = ref [||]
let cls_preds = ref [||]
let cls_operands = ref (Array.make 256 0)
let cls_toks = Array.init 3 (fun _ -> Array.make 32 0)

let scratch_int i n v =
  let a = cls_ints.(i) in
  let a =
    if Array.length a >= n then a
    else begin
      let a = Array.make (max n (2 * Array.length a + 64)) v in
      cls_ints.(i) <- a;
      a
    end
  in
  Array.fill a 0 n v;
  a

let scratch_bytes i n v =
  let a = cls_bytes.(i) in
  let a =
    if Bytes.length a >= n then a
    else begin
      let a = Bytes.make (max n (2 * Bytes.length a + 64)) v in
      cls_bytes.(i) <- a;
      a
    end
  in
  Bytes.fill a 0 n v;
  a

let scratch_bools i n v =
  let a = cls_bools.(i) in
  let a =
    if Array.length a >= n then a
    else begin
      let a = Array.make (max n (2 * Array.length a + 64)) v in
      cls_bools.(i) <- a;
      a
    end
  in
  Array.fill a 0 n v;
  a

let classify_function text p it ~params ~bounce ~edge_in ~edge_out ~slot_id =
  let __t = ref (if dce_subtiming then Sys.time () else 0.) in
  let nbody = it.i_end - it.i_head - 1 in
  if dce_subtiming then begin dce_sub_n.(13) <- dce_sub_n.(13) + 1; dce_sub_n.(5) <- dce_sub_n.(5) + nbody end;
  (* The body's lines as offsets into the fragment. They are
     contiguous, so one array of starts plus the last line's end
     says where every line sits, which is what [line_range] answers
     a line at a time from the parse summary's packed offsets. *)
  let starts = scratch_int 0 nbody 0 in
  for k = 0 to nbody - 1 do
    starts.(k) <- packed_get p.p_off (it.i_head + 1 + k)
  done;
  let comment = scratch_bytes 0 nbody '\x00' in
  let last_stop =
    if nbody = 0 then 0 else snd (line_range text p (it.i_head + nbody))
  in
  let names = nt_create nbody in
  let entry e = names.nt_entries.(e) in
  (* Spellings the classifier compares against constantly go into
     the table before anything else, register number or not, so
     those comparisons are integer comparisons for the rest of the
     function. A missing bounce stays -1: the old code compared
     against "\000none", which no identifier can equal either. *)
  let shadow_e = nt_intern_string names "v_sh" in
  let argbuf_e = nt_intern_string names "v_ab" in
  let bounce_e =
    match bounce with Some b -> nt_intern_string names b | None -> -1
  in
  let nregs = ref 0 in
  let reg_of e =
    let n = entry e in
    if n.sn_reg < 0 then begin
      n.sn_reg <- !nregs;
      incr nregs
    end;
    n.sn_reg
  in
  List.iter (fun r -> ignore (reg_of (nt_intern_string names r))) params;
  (* What each line is, read once. [ta]/[tb] bound the trimmed line,
     and the rest are the old shape readers' answers in integers:
     an entry index or -1 where a shape did not match, spans for the
     names, and an offset as a number with [slot_b] -1, or as the
     span of a symbolic slot's "key:index" with [slot_b] its end.
     The slot's string is cut only if the line turns out to store or
     load that slot, which most symbolic references -- a mirror's
     base is never one, but a fresh block's offsets are numbers and
     the buffer below the globals is a root -- never ask for. *)
  let ta = scratch_int 1 nbody 0 and tb = scratch_int 2 nbody 0 in
  let def_e = scratch_int 3 nbody (-1) and rhs_a = scratch_int 4 nbody 0 in
  let st_a = scratch_int 5 nbody (-1) and st_b = scratch_int 6 nbody 0 in
  let st_off = scratch_int 7 nbody 0 and st_slot_b = scratch_int 8 nbody (-1) in
  let st_e = scratch_int 9 nbody (-1) in
  let ld_a = scratch_int 10 nbody (-1) and ld_b = scratch_int 11 nbody 0 in
  let ld_off = scratch_int 12 nbody 0 and ld_slot_b = scratch_int 13 nbody (-1) in
  let ld_e = scratch_int 14 nbody (-1) in
  let call_a = scratch_int 15 nbody (-1) and call_b = scratch_int 16 nbody 0 in
  let trim_span a b =
    let i = trim_left text a b in
    (i, trim_right text i b)
  in
  (* [offset_span]'s answer, in cells the function reuses: the
     option, the tuple and three fresh cells a store or load were
     most of what the shape loop allocated past its tables. *)
  let off_v = ref 0 and off_slot_b = ref (-1) and off_end = ref 0 in
  let offset_span j b =
    (* [offset_at] against a span: just past a + or a -, at j - 1.
       Answers whether the shape matched, leaving the offset, the
       symbolic slot's end or -1, and where the offset itself ends
       in the cells above. The refusals are the string version's,
       including the quiet one -- [int_of_string_opt] said no to a
       digit string past an OCaml int, so a hash constant spelled
       as an offset made the shape not match, and it still does
       not. *)
    if j < b && String.unsafe_get text j = '\x01' then begin
      let rec find e =
        if e < b && String.unsafe_get text e <> '\x02' then find (e + 1)
        else e
      in
      let e = find j in
      if e < b && String.unsafe_get text (j - 1) = '+' then begin
        off_v := j + 1;
        off_slot_b := e;
        off_end := e + 1;
        true
      end
      else false
    end
    else begin
      let rec digits k v bad =
        if
          k < b
          && String.unsafe_get text k >= '0'
          && String.unsafe_get text k <= '9'
        then
          let d = Char.code (String.unsafe_get text k) - 48 in
          if v > (max_int - d) / 10 then digits (k + 1) v true
          else digits (k + 1) (v * 10 + d) bad
        else (k, v, bad)
      in
      let k, v, bad = digits j 0 false in
      if k = j || bad then false
      else begin
        off_v := (if String.unsafe_get text (j - 1) = '-' then -v else v);
        off_slot_b := -1;
        off_end := k;
        true
      end
    end
  in
  for k = 0 to nbody - 1 do
    let a0 = starts.(k) in
    let b0 = if k + 1 < nbody then starts.(k + 1) - 1 else last_stop in
    if
      b0 - a0 >= 2 && String.unsafe_get text a0 = '/'
      && String.unsafe_get text (a0 + 1) = '/'
    then Bytes.unsafe_set comment k '\x01';
    let a = trim_left text a0 b0 in
    let b = trim_right text a b0 in
    ta.(k) <- a;
    tb.(k) <- b;
    (* "r = rhs". Registering the definition here, in line order
       after the parameters, is what keeps the register numbering
       the old pass's. *)
    let j = ident_span text a b in
    if
      j >= 0 && j + 3 <= b && text.[j] = ' ' && text.[j + 1] = '='
      && text.[j + 2] = ' '
    then begin
      let e = nt_intern_span names text a j in
      def_e.(k) <- e;
      ignore (reg_of e);
      rhs_a.(k) <- j + 3
    end;
    (* "store base+off, value as ty", read whether or not the line
       was a definition. No line is both -- a definition wants '='
       where a store wants its base -- but the shape tables should
       not have to know that. *)
    if a < b && String.unsafe_get text a = 's' && span_starts text a b "store "
    then begin
      let j = ident_span text (a + 6) b in
      if
        j >= 0 && j < b
        && (String.unsafe_get text j = '+' || String.unsafe_get text j = '-')
        && offset_span (j + 1) b
      then begin
        st_a.(k) <- a + 6;
        st_b.(k) <- j;
        st_off.(k) <- !off_v;
        st_slot_b.(k) <- !off_slot_b
      end
    end;
    (* The text the rest of the pass reads tokens and calls out of:
       the right-hand side of a definition, the whole trimmed line
       otherwise, exactly the old code's [text_rhs]. *)
    let x = if def_e.(k) >= 0 then rhs_a.(k) else a in
    if
      def_e.(k) >= 0 && x < b && String.unsafe_get text x = 'l'
      && span_starts text x b "load "
    then begin
      let j = ident_span text (x + 5) b in
      if
        j >= 0 && j < b
        && (String.unsafe_get text j = '+' || String.unsafe_get text j = '-')
        && offset_span (j + 1) b
        && (!off_end = b
            || (!off_end + 4 <= b
                && String.unsafe_get text !off_end = ' '
                && String.unsafe_get text (!off_end + 1) = 'a'
                && String.unsafe_get text (!off_end + 2) = 's'
                && String.unsafe_get text (!off_end + 3) = ' '))
      then begin
        ld_a.(k) <- x + 5;
        ld_b.(k) <- j;
        ld_off.(k) <- !off_v;
        ld_slot_b.(k) <- !off_slot_b
      end
    end;
    if x < b && String.unsafe_get text x = 'c' && span_starts text x b "call @"
    then begin
      let j = ident_span text (x + 6) b in
      if j >= 0 then begin
        call_a.(k) <- x + 6;
        call_b.(k) <- j
      end
    end
  done;
  let call_is k s = call_a.(k) >= 0 && span_eq text call_a.(k) call_b.(k) s in
  let call_in k set =
    call_a.(k) >= 0 && nt_find set text call_a.(k) call_b.(k) >= 0
  in
  (* Registers the function really has. A mirror of an immediate
     names "as" where a register would sit, and that word gets a
     number below so the line can wait on it forever, exactly as it
     waited on the string; it must not join the operand sets, or
     every store in the function would need it. *)
  let nregs0 = !nregs in
  (* The one definition of each register, -1 for none and -2 for
     several, because "exactly one definition and it is ocaml_alloc"
     is the only question anyone asks of the old definitions table.
     Bases resolve to names in the same walk, and only now that
     every definition is in the table, because a store may name a
     register defined below it. A base nothing defined stays -1,
     which compares unequal to everything the classifier asks
     about, as an unknown string did. *)
  let def_k = scratch_int 17 nregs0 (-1) in
  for k = 0 to nbody - 1 do
    if st_a.(k) >= 0 then st_e.(k) <- nt_find names text st_a.(k) st_b.(k);
    if ld_a.(k) >= 0 then ld_e.(k) <- nt_find names text ld_a.(k) ld_b.(k);
    if def_e.(k) >= 0 && ld_e.(k) <> shadow_e then begin
      (* A shadow reload is not a second definition in the sense
         this table asks about: it hands back the same block the
         allocation made, so a fresh block stays fresh and a carry
         block stays the carry block however often a call in between
         made the generator read the slot again. *)
      let r = (entry def_e.(k)).sn_reg in
      def_k.(r) <- if def_k.(r) = -1 then k else -2
    end
  done;
  let alloc_reg e =
    if e < 0 then false
    else
      let r = (entry e).sn_reg in
      r >= 0 && r < nregs0 && def_k.(r) >= 0
      && (call_is def_k.(r) "ocaml_alloc"
          || call_is def_k.(r) "ocaml_alloc_st"
          || call_is def_k.(r) "ocaml_blk1"
          || call_is def_k.(r) "ocaml_blk2"
          || call_is def_k.(r) "ocaml_blk3"
          || call_is def_k.(r) "ocaml_blk4"
          || call_is def_k.(r) "ocaml_blk5"
          || call_is def_k.(r) "ocaml_blk6"
          || call_is def_k.(r) "ocaml_blk7"
          || call_is def_k.(r) "ocaml_blk8"
          || call_is def_k.(r) "ocaml_blk9"
          || call_is def_k.(r) "ocaml_blk10"
          || call_is def_k.(r) "ocaml_blk11"
          || call_is def_k.(r) "ocaml_blk12"
          || call_is def_k.(r) "ocaml_blk2_t0"
          || call_is def_k.(r) "ocaml_blk3_t0"
          || call_is def_k.(r) "ocaml_blk3_t247"
          || call_is def_k.(r) "ocaml_blk1_t0"
          || call_is def_k.(r) "ocaml_blk4_t247"
          || call_is def_k.(r) "ocaml_blk5_t247"
          || call_is def_k.(r) "ocaml_blk6_t247"
          || call_is def_k.(r) "ocaml_blk7_t247"
          || call_is def_k.(r) "ocaml_blk8_t247"
          || call_is def_k.(r) "ocaml_blk9_t247"
          || call_is def_k.(r) "ocaml_blk10_t247"
          || call_is def_k.(r) "ocaml_blk11_t247"
          || call_is def_k.(r) "ocaml_blk12_t247"
          || call_is def_k.(r) "ocaml_blk1_t1"
          || call_is def_k.(r) "ocaml_blk1_t2"
          || call_is def_k.(r) "ocaml_blk1_t253"
          || call_is def_k.(r) "ocaml_blk1_t4"
          || call_is def_k.(r) "ocaml_blk1_t3"
          || call_is def_k.(r) "ocaml_blk1_t5"
          || call_is def_k.(r) "ocaml_blk2_t11"
          || call_is def_k.(r) "ocaml_blk2_t255"
          || call_is def_k.(r) "ocaml_blk2_t2"
          || call_is def_k.(r) "ocaml_blk2_t3"
          || call_is def_k.(r) "ocaml_blk2_t1"
          || call_is def_k.(r) "ocaml_blk4_t0"
          || call_is def_k.(r) "ocaml_blk5_t0"
          || call_is def_k.(r) "ocaml_blk6_t0"
          || call_is def_k.(r) "ocaml_blk7_t0"
          || call_is def_k.(r) "ocaml_blk8_t0"
          || call_is def_k.(r) "ocaml_blk9_t0"
          || call_is def_k.(r) "ocaml_blk10_t0"
          || call_is def_k.(r) "ocaml_blk11_t0"
          || call_is def_k.(r) "ocaml_blk12_t0")
  in
  dce_lap __t 5;
  (* Tokens of one span, in buffers the function reuses. This is
     [tokens] with the list and the strings left out: each token is
     its span and the name it turned out to be, -1 for the
     operators, types and function names that are nobody's
     register. Symbolic slot references are stepped over whole, for
     the reason [tokens] gives. *)
  let tok_a = ref cls_toks.(0) in
  let tok_b = ref cls_toks.(1) in
  let tok_e = ref cls_toks.(2) in
  let rec scan_loop limit b i n =
    if i >= b || (limit <> 0 && n >= limit) then n
    else
      let c = String.unsafe_get text i in
      if c = '\x01' then begin
        let rec skip j =
          if j < b && String.unsafe_get text j <> '\x02' then skip (j + 1)
          else j
        in
        let j = skip i in
        scan_loop limit b (if j < b then j + 1 else j) n
      end
      else if Bytes.unsafe_get ident_class (Char.code c) = '\x02' then begin
        let j = ident_end text (i + 1) b in
        if n = Array.length !tok_a then begin
          let grow arr v =
            let bigger = Array.make (2 * n) v in
            Array.blit !arr 0 bigger 0 n;
            arr := bigger
          in
          grow tok_a 0;
          grow tok_b 0;
          grow tok_e (-1)
        end;
        !tok_a.(n) <- i;
        !tok_b.(n) <- j;
        !tok_e.(n) <- nt_find names text i j;
        scan_loop limit b j (n + 1)
      end
      else scan_loop limit b (i + 1) n
  in
  let scan_tokens ?(limit = 0) a b = scan_loop limit b a 0 in
  (* The carry block this chunk answers with: the final return, when
     it returns a block this chunk allocated. Anything else and the
     chunk simply has no carry stores to reason about. The returned
     spelling is looked up as it stands, spaces and all, so a return
     of anything but a register's name finds nothing. *)
  let carry_out_e =
    if not edge_out then -1
    else
      let rec last k =
        if k < 0 then -1
        else if
          ta.(k) = tb.(k)
          || Bytes.unsafe_get comment k <> '\x00'
        then last (k - 1)
        else if span_starts text ta.(k) tb.(k) "return " then begin
          let a, b = trim_span (ta.(k) + 7) tb.(k) in
          let e = if a < b then nt_find names text a b else -1 in
          if alloc_reg e then e else -1
        end
        else -1
      in
      last (nbody - 1)
  in
  let carry_param_e =
    match edge_in with
    | Some _ -> (
        match params with [ _; c ] -> nt_intern_string names c | _ -> -1)
    | None -> -1
  in
  (* Closures this function builds, by register: the code pointer
     comes out of a vtable and lands in field 0, so a call through
     ocaml_apply on that register has a known target after all.
     Only the outlined-helper question below uses this; an ordinary
     closure call stays a root whatever its target is. *)
  (* A definition whose whole right-hand side is [&name], answered
     as the name's span. emit_closure is the only site that writes
     one in generated code -- the vtable whose code pointer the next
     line loads -- and the shape is kept exact (one address-of, one
     identifier, nothing after it) so a future spelling this pass
     has not read stays a root instead of borrowing the proof. The
     line is pure where the classifier asks below: taking a const's
     address allocates nothing, reads no memory and cannot trap,
     and the reference it carries keeps the const, and through it
     the code, exactly as long as some kept line needs the register.
     That last part is why the pass had to learn it before the
     emitter could write it. As a root it would have survived every
     dead closure in the program and held each one's function
     alive behind it, which is the opposite of what the cheaper
     closure was for. *)
  let addr_of k =
    if def_e.(k) < 0 then None
    else
      let a = trim_left text rhs_a.(k) tb.(k) in
      if a < tb.(k) && String.unsafe_get text a = '&' then
        let b = trim_right text a tb.(k) in
        if ident_span text (a + 1) b = b then Some (a + 1, b) else None
      else None
  in
  let closure_targets = Hashtbl.create 8 in
  let vt_regs =
    if Array.length cls_str_opts.(0) < nregs0 then
      cls_str_opts.(0) <- Array.make nregs0 None;
    Array.fill cls_str_opts.(0) 0 nregs0 None;
    cls_str_opts.(0)
  in
  let code_regs =
    if Array.length cls_str_opts.(1) < nregs0 then
      cls_str_opts.(1) <- Array.make nregs0 None;
    Array.fill cls_str_opts.(1) 0 nregs0 None;
    cls_str_opts.(1)
  in
  for k = 0 to nbody - 1 do
    match addr_of k with
    | Some (a, b) when span_starts text a b "VT_" ->
        (* The target string is one of the few the summary keeps,
           and it is cut once and shared by every closure and apply
           that names it, as it was when it came out of a copied
           line. *)
        vt_regs.((entry def_e.(k)).sn_reg) <-
          Some (String.sub text (a + 3) (b - a - 3))
    | _ ->
    if
      def_e.(k) >= 0 && ld_a.(k) >= 0 && ld_e.(k) >= 0 && ld_off.(k) = 0
      && ld_slot_b.(k) < 0
      &&
      let r = (entry ld_e.(k)).sn_reg in
      r >= 0 && r < nregs0 && vt_regs.(r) <> None
    then
      code_regs.((entry def_e.(k)).sn_reg) <-
        vt_regs.((entry ld_e.(k)).sn_reg)
    else if st_a.(k) >= 0 && st_slot_b.(k) < 0 && st_off.(k) = 0 then begin
      let n = scan_tokens ~limit:3 ta.(k) tb.(k) in
      if n >= 3 && !tok_e.(2) >= 0 then begin
        let r = (entry !tok_e.(2)).sn_reg in
        if r >= 0 && r < nregs0 then
          Option.iter
            (fun target ->
              let base =
                if st_e.(k) >= 0 then st_e.(k)
                else nt_intern_span names text st_a.(k) st_b.(k)
              in
              Hashtbl.replace closure_targets base target)
            code_regs.(r)
      end
    end
  done;
  let outlined_apply k =
    (* call @ocaml_apply(clos, v_ab, n, bounce) on a closure
       built here, whose code is an outlined helper. Whether the
       helper only allocates is the program's question; the summary
       records which helper to ask about. *)
    if not (call_is k "ocaml_apply") then None
    else begin
      let i = ref rhs_a.(k) in
      while !i < tb.(k) && text.[!i] <> '(' do incr i done;
      if !i >= tb.(k) then None
      else
        let j = ident_span text (!i + 1) tb.(k) in
        if j < 0 then None
        else
          match nt_find names text (!i + 1) j with
          | -1 -> None
          | e -> (
              match Hashtbl.find_opt closure_targets e with
              | Some target
                when starts_with target "ocaml_fn_part_"
                     || starts_with target "ocaml_fn_array_fill_" ->
                  Some target
              | _ -> None)
    end
  in
  (* The write barrier, read as the store it is. ocaml_modify_st(st,
     slot, val) stores val at slot and may note the slot in the
     remembered set; the note is invisible to the program, and the
     store is exactly the bare store the generator used to emit, so
     the line takes that store's class: a carry field stays a carry
     store, a fresh block's field stays fresh, anything else stays
     a root. The slot is a register, usually one line of [add base,
     off] above; a slot defined twice, or by anything else, is a
     shape this pass has not audited and the line stays a root.
     ocaml_gc_remember_block only notes, so on a fresh block it is
     fresh -- dropping the block drops the note with it, which is
     safe because the note names slots of a block nobody built. *)
  (* By name-table entry, not by hash: every definition in the
     program used to pay two hash-table operations on an integer
     that was already a dense index, which the profile put at the
     top of this segment. [def_line] is -1 for no definition, -2
     for several, and the line itself otherwise. The table cannot
     grow between here and the readers below -- the modify loop
     only looks names up, and a mirror the main loop interns later
     is never a definition -- so the entry count here bounds every
     index either loop can produce. *)
  let def_line = scratch_int 18 names.nt_count (-1) in
  let add_regs = scratch_bytes 1 names.nt_count '\x00' in
  for k = 0 to nbody - 1 do
    let e = def_e.(k) in
    if e >= 0 then begin
      if
        rhs_a.(k) < tb.(k) && String.unsafe_get text rhs_a.(k) = 'a'
        && span_starts text rhs_a.(k) tb.(k) "add "
      then Bytes.unsafe_set add_regs e '\x01';
      def_line.(e) <- (if def_line.(e) = -1 then k else -2)
    end
  done;
  (* The modify and remember calls' arguments, as spans. This used
     to cut the argument list out of the line, split it into
     strings and trim each into another, then hash the strings to
     find their entries -- several allocations a call, on lines the
     generator writes by the hundred thousand. The spans answer
     the same questions where they stand: the split is the commas
     between the first '(' and the last ')', the trim is
     String.trim's own character set, and an empty argument is no
     entry, exactly as the empty string was. A '(' with no ')'
     after it raised out of String.sub before and raises the same
     here, because a malformed call line is not this loop's to
     forgive quietly. *)
  let trim_span a b =
    let is_trim c =
      c = ' ' || c = '\t' || c = '\n' || c = '\r' || c = '\012'
    in
    let a = ref a and b = ref b in
    while !a < !b && is_trim text.[!a] do incr a done;
    while !b > !a && is_trim text.[!b - 1] do decr b done;
    (!a, !b)
  in
  let call_args k =
    let i = ref ta.(k) in
    while !i < tb.(k) && text.[!i] <> '(' do incr i done;
    if !i >= tb.(k) then []
    else begin
      let j = ref (tb.(k) - 1) in
      while !j > !i && text.[!j] <> ')' do decr j done;
      if !j <= !i then invalid_arg "String.sub / Bytes.sub";
      let rec split a acc =
        let c = ref a in
        while !c < !j && text.[!c] <> ',' do incr c done;
        let acc = trim_span a !c :: acc in
        if !c >= !j then List.rev acc else split (!c + 1) acc
      in
      split (!i + 1) []
    end
  in
  let entry_of_span (a, b) =
    if a >= b then -1 else nt_find names text a b
  in
  (* int_of_string_opt over a span: the decimal shape the generator
     writes is read in place, and anything else -- a radix prefix,
     an underscore, a magnitude that might overflow -- goes back
     through the string function so its answer, None included, is
     the one this loop always got. *)
  let int_of_span (a, b) =
    let i = ref a in
    let neg =
      if !i < b && (text.[!i] = '-' || text.[!i] = '+') then begin
        let n = text.[!i] = '-' in
        incr i;
        n
      end
      else false
    in
    if !i >= b || b - !i > 18 then
      int_of_string_opt (String.sub text a (b - a))
    else begin
      let v = ref 0 and ok = ref true in
      while !i < b do
        let c = text.[!i] in
        if c >= '0' && c <= '9' then
          v := (!v * 10) + Char.code c - Char.code '0'
        else ok := false;
        incr i
      done;
      if !ok then Some (if neg then - !v else !v)
      else int_of_string_opt (String.sub text a (b - a))
    end
  in
  let modify_info =
    if Array.length !cls_modify < nbody then
      cls_modify := Array.make nbody None;
    Array.fill !cls_modify 0 nbody None;
    !cls_modify
  in
  let slot_regs = scratch_bytes 2 names.nt_count '\x00' in
  for k = 0 to nbody - 1 do
    if call_is k "ocaml_modify_st" then begin
      match call_args k with
      | [ _st; slot; _val ] -> begin
          let se = entry_of_span slot in
          if se >= 0 then
            match def_line.(se) with
            | d when d >= 0 -> begin
                (* The definition's right-hand side as two spans:
                   exactly one comma, an "add " head, the base name
                   and the offset -- the split the string version
                   made, without cutting the line out to make it. *)
                let ra = rhs_a.(d) and rb = tb.(d) in
                let comma = ref ra in
                while !comma < rb && text.[!comma] <> ',' do
                  incr comma
                done;
                let second = ref (!comma + 1) in
                while !second < rb && text.[!second] <> ',' do
                  incr second
                done;
                if
                  !comma < rb && !second >= rb && !comma - ra > 4
                  && span_starts text ra !comma "add "
                then begin
                  let be = entry_of_span (trim_span (ra + 4) !comma) in
                  match int_of_span (trim_span (!comma + 1) rb) with
                  | Some off when be >= 0 && off >= 0 ->
                      modify_info.(k) <- Some (be, off);
                      Bytes.unsafe_set slot_regs se '\x01'
                  | _ -> ()
                end
                else modify_info.(k) <- Some (se, 0)
              end
            | -2 ->
                (* A register defined more than once is a value the
                   reload pass keeps refreshing, never a slot
                   temporary (those are fresh), so a modify through
                   it writes offset 0 of the value itself -- unless
                   some definition of it is an add, which is the
                   one shape that could make it a derived address. *)
                if Bytes.unsafe_get add_regs se = '\x00' then
                  modify_info.(k) <- Some (se, 0)
            | _ -> modify_info.(k) <- Some (se, 0)
        end
      | _ -> ()
    end
    else if call_is k "ocaml_modify_off" then begin
      match call_args k with
      | [ _st; base; off; _val ] -> begin
          let be = entry_of_span base in
          match int_of_span off with
          | Some o when be >= 0 && o >= 0 -> modify_info.(k) <- Some (be, o)
          | _ -> ()
        end
      | _ -> ()
    end
    else if call_is k "ocaml_gc_remember_block" then begin
      match call_args k with
      | [ _st; blk ] ->
          let be = entry_of_span blk in
          if be >= 0 then modify_info.(k) <- Some (be, -1)
      | _ -> ()
    end
  done;
  dce_lap __t 6;
  let slot_guard = ref None and carry_guards = ref [] in
  let trip_slot why =
    if !slot_guard = None then slot_guard := Some (why ())
  in
  let trip_carry chunk why =
    if not (List.mem_assoc chunk !carry_guards) then
      carry_guards := (chunk, why ()) :: !carry_guards
  in
  (* A line's text, for a guard message. Guards trip rarely and
     their messages are the one place a whole line is worth cutting
     out, which is also why the message is built behind a function
     above: a second trip on a guard that already fired should not
     pay for a message nobody will read. *)
  let line_text k = String.sub text ta.(k) (tb.(k) - ta.(k)) in
  (* "add cp, 0" and "return co", where the name in the middle is
     one the table holds. *)
  let span_is_name_between a b before e after =
    let name = (entry e).sn_name in
    let m = String.length before and n = String.length name in
    b - a = m + n + String.length after
    && span_matches text a (a + m) before 0
    && span_eq text (a + m) (a + m + n) name
    && span_eq text (a + m + n) b after
  in
  let slot_name_of off slot_b =
    if slot_b >= 0 then Some (String.sub text off (slot_b - off))
    else if off >= globals_base then Some ("#" ^ string_of_int off)
    else None
  in
  let cls = scratch_bytes 3 nbody '\x01' in
  let arg = scratch_int 19 nbody 0 in
  let load = scratch_int 20 nbody 0 in
  let carry_loads = ref [] in
  let pa = ref [] in
  let op_start = scratch_int 21 (nbody + 1) 0 in
  let operands = cls_operands and nop = ref 0 in
  if Array.length !operands < 2 * nbody then
    operands := Array.make (max 16 (2 * nbody)) 0;
  let by_r = scratch_int 22 nbody 0 and by_k = scratch_int 23 nbody 0 in
  let nby = ref 0 and flags = ref 0 in
  for k = 0 to nbody - 1 do
    let x = if def_e.(k) >= 0 then rhs_a.(k) else ta.(k) in
    let ntok = scan_tokens x tb.(k) in
    (* One walk over the tokens answers the guards and collects the
       operands. The operands go in before the line's class is
       known and trivia rolls the count back below, because the
       alternative was walking the tokens again for the one line
       in six that turns out to be a label. A register a shadow
       mirror is about to number cannot be an operand either way:
       its number is past [nregs0] by construction. *)
    flags := 0;
    op_start.(k) <- !nop;
    for i = 0 to ntok - 1 do
      let e = !tok_e.(i) in
      if e >= 0 then begin
        if e = bounce_e then flags := !flags lor 1;
        if e = carry_param_e then flags := !flags lor 2;
        if e = carry_out_e then flags := !flags lor 4;
        let r = (entry e).sn_reg in
        if r >= 0 && r < nregs0 then begin
          if !nop = Array.length !operands then begin
            let bigger = Array.make (2 * !nop) 0 in
            Array.blit !operands 0 bigger 0 !nop;
            operands := bigger
          end;
          !operands.(!nop) <- r;
          incr nop
        end
      end
    done;
    (* Guards first, while the line is in hand. The buffer may be
       loaded and stored at constant offsets, and it may be handed
       to an audited helper or an init chunk. Any other appearance
       -- arithmetic on it, a copy, a store of it into memory, a call
       this pass has not read -- means someone could reach a slot
       this analysis cannot see. Membership in the line's tokens
       includes the register a definition writes, as it did when
       the tokens were a list with that register at its head. *)
    (if
       bounce_e >= 0
       && (def_e.(k) = bounce_e || !flags land 1 <> 0)
     then
       let allowed =
         st_e.(k) = bounce_e
         || def_e.(k) = bounce_e (* main's make_bounce *)
         || ld_e.(k) = bounce_e
         || call_in k bounce_receivers_set
         || (call_a.(k) >= 0
             && (span_starts text call_a.(k) call_b.(k) "ocaml_init_"
                 (* A direct call to known generated code hands the
                    buffer to exactly the code ocaml_apply would
                    have entered indirectly, and the closure and
                    argument registers are operands of the line, so
                    the callee's own summary still says what it
                    reads. The outlined helpers keep the apply shape
                    the pure-helper rule below reads; the generator
                    does not direct-call those. *)
                 || span_starts text call_a.(k) call_b.(k) "ocaml_fn_"))
       in
       if not allowed then
         trip_slot (fun () ->
             Printf.sprintf
               "%s uses the shared buffer in a shape the pass has not \
                audited (%s)"
               it.i_name (line_text k)));
    (* The carry guards are the same idea at a smaller scale: the
       incoming block is only loaded field by field, and the outgoing
       one is only filled, mirrored and returned. Both blocks are
       rooted values, so each may also be mirrored into its slot and
       reloaded from it; the slot is the frame's own, which is not an
       escape in any sense the field liveness cares about. *)
    (match edge_in with
     | Some src
       when carry_param_e >= 0
            && (def_e.(k) = carry_param_e || !flags land 2 <> 0) ->
         let ok =
           (st_a.(k) >= 0 && st_e.(k) = shadow_e)
           || (def_e.(k) >= 0
               && (span_is_name_between rhs_a.(k) tb.(k) "add " carry_param_e
                     ", 0"
                  || (ld_e.(k) = carry_param_e && ld_slot_b.(k) < 0)
                  || (def_e.(k) = carry_param_e && ld_e.(k) = shadow_e)))
         in
         if not ok then
           trip_carry src (fun () ->
               Printf.sprintf "%s uses its carry block as a whole (%s)"
                 it.i_name (line_text k))
     | _ -> ());
    (if carry_out_e >= 0 && !flags land 4 <> 0 then
       let ok =
         if st_a.(k) >= 0 then st_e.(k) = carry_out_e || st_e.(k) = shadow_e
         else if def_e.(k) = carry_out_e && ld_e.(k) = shadow_e then true
         else if def_e.(k) >= 0 && Bytes.unsafe_get slot_regs def_e.(k) <> '\x00' then true
         else
           span_is_name_between ta.(k) tb.(k) "return " carry_out_e ""
       in
       if not ok then
         trip_carry it.i_name (fun () ->
             Printf.sprintf "its carry block escapes (%s)" (line_text k)));
    let tag, a =
      if
        ta.(k) = tb.(k)
        || Bytes.unsafe_get comment k <> '\x00'
      then (cls_trivia, 0)
      else if
        tb.(k) - ta.(k) > 1
        && text.[tb.(k) - 1] = ':'
        && ident_span text ta.(k) tb.(k) = tb.(k) - 1
      then (cls_trivia, 0) (* labels always stay *)
      else if st_a.(k) >= 0 then
        if st_e.(k) = shadow_e then
          (* The third token of the line, the register a definition
             would have put at the head counted if there were one. *)
          let i = if def_e.(k) >= 0 then 1 else 2 in
          if
            (* The constant is no token at all: with the width
               spelled, the register's place holds "as"; without
               it, the place is simply absent. Either spelling
               settles it. *)
            ntok <= i
            || (!tok_b.(i) = !tok_a.(i) + 2
                && text.[!tok_a.(i)] = 'a' && text.[!tok_a.(i) + 1] = 's')
          then
            (* A slot clear before an explicit collection, the
               generator saying this root is dead. It keeps the
               own class so the worklist roots it and renumbering
               rewrites its offset with the mirrors, and it refuses the
               colouring: a clear landing on a slot another live
               register shares would erase that mirror, so a frame
               that collects explicitly keeps one slot a register. *)
            (cls_clear, -1)
          else
            ( cls_shadow,
              reg_of
                (if !tok_e.(i) >= 0 then !tok_e.(i)
                 else nt_intern_span names text !tok_a.(i) !tok_b.(i)) )
        else if
          st_e.(k) = bounce_e && bounce_e >= 0
          && (st_slot_b.(k) >= 0 || st_off.(k) >= globals_base)
        then
          ( cls_slot_store,
            slot_id (Option.get (slot_name_of st_off.(k) st_slot_b.(k))) )
        else if
          carry_out_e >= 0 && st_e.(k) = carry_out_e && st_slot_b.(k) < 0
        then (cls_carry_store, st_off.(k))
        else if alloc_reg st_e.(k) then (cls_fresh, reg_of st_e.(k))
        else (cls_root, 0)
      else if modify_info.(k) <> None then begin
        let be, off = Option.get modify_info.(k) in
        if carry_out_e >= 0 && be = carry_out_e && off >= 0 then
          (cls_carry_store, off)
        else if alloc_reg be then (cls_fresh, reg_of be)
        else (cls_root, 0)
      end
      else if def_e.(k) >= 0 then
        if call_a.(k) >= 0 then
          if call_in k pure_calls_set then (cls_pure, reg_of def_e.(k))
          else (
            match outlined_apply k with
            | Some target ->
                let i = List.length !pa in
                pa := (reg_of def_e.(k), target) :: !pa;
                (cls_apply, i)
            | None -> (cls_root, 0))
        else if ld_e.(k) = shadow_e && ld_slot_b.(k) < 0 then
          (cls_reload, reg_of def_e.(k))
        else if ld_a.(k) >= 0 || addr_of k <> None || begin
                  (* [is_integer] on the right-hand side, trimmed
                     again because a definition may spell extra
                     spaces after its '='. *)
                  let a, b = trim_span rhs_a.(k) tb.(k) in
                  let i = if a < b && text.[a] = '-' then a + 1 else a in
                  let rec digits j =
                    j = b
                    || (text.[j] >= '0' && text.[j] <= '9'
                       && digits (j + 1))
                  in
                  i < b && digits i
                end
        then (cls_pure, reg_of def_e.(k))
        else
          let e = ref rhs_a.(k) in
          while !e < tb.(k) && text.[!e] <> ' ' do incr e done;
          (* Division is on the pure list because the generator
             guards it: the branch that raises Division_by_zero is a
             root and stays, so dropping an unused quotient cannot
             drop the exception. Loads are pure for a related reason
             -- generated loads read blocks a test already validated,
             and a checked recursive-module field keeps its null
             test, which needs the loaded word. *)
          if nt_find pure_ops_set text rhs_a.(k) !e >= 0 then
            (cls_pure, reg_of def_e.(k))
          else (cls_root, 0)
      else (cls_root, 0)
    in
    Bytes.set cls k (Char.chr tag);
    arg.(k) <- a;
    if tag = cls_trivia then nop := op_start.(k);
    (* The load this line makes, if it reads a slot or a carry field.
       Recorded whatever the class is, as the old pass did, though a
       load is a pure definition in every shape the generator emits. *)
    (if ld_a.(k) >= 0 then
       if bounce_e >= 0 && ld_e.(k) = bounce_e then
         (match slot_name_of ld_off.(k) ld_slot_b.(k) with
          | Some name -> load.(k) <- slot_id name + 1
          | None -> ())
       else if
         carry_param_e >= 0 && ld_e.(k) = carry_param_e && ld_slot_b.(k) < 0
       then begin
         let i = List.length !carry_loads in
         carry_loads := ld_off.(k) :: !carry_loads;
         load.(k) <- -(i + 1)
       end);
    if tag = cls_pure || tag = cls_shadow || tag = cls_fresh || tag = cls_reload then begin
      by_r.(!nby) <- a;
      by_k.(!nby) <- k;
      incr nby
    end
    else if tag = cls_apply then begin
      by_r.(!nby) <- fst (List.hd !pa);
      by_k.(!nby) <- k;
      incr nby
    end
  done;
  op_start.(nbody) <- !nop;
  dce_lap __t 7;
  let pa = Array.of_list (List.rev !pa) in
  (* Whether this helper's own lines only allocate. Outlining is how
     the generator keeps functions under sci's limit, and it hides
     pure data behind an ordinary call: a thousand string literals
     in a list become a tree of helpers, each called through
     ocaml_apply, so without this question an unused data table
     survives whole while an unused function does not. The criteria
     stay literal. Every instruction must be pure, a mirror, a store
     into its own fresh block, an apply of another helper (whose
     answer the worklist supplies), or the frame and control plumbing
     around those, and every jump must go forward -- a backward jump
     is a loop, and a dead [while true] is a program that does not
     terminate, not dead code. Anything that can raise fails on its
     own: raising stores into the exception channel, and that store
     is a root this list does not allow. An array_fill helper is the
     same question with one more allowed store: the block it was
     handed, which the generator only ever passes fresh and threads
     back through the call's result. *)
  let pure_base, pure_deps =
    if
      not
        (starts_with it.i_name "ocaml_fn_part_"
        || starts_with it.i_name "ocaml_fn_array_fill_")
    then (false, [])
    else begin
      for k = 0 to nbody - 1 do
        if
          tb.(k) - ta.(k) > 1
          && text.[tb.(k) - 1] = ':'
          && ident_span text ta.(k) tb.(k) = tb.(k) - 1
        then
          (entry (nt_intern_span names text ta.(k) (tb.(k) - 1))).sn_label <-
            k
      done;
      let forward k =
        let n = scan_tokens ta.(k) tb.(k) in
        let ok = ref true in
        for i = 0 to n - 1 do
          if !tok_e.(i) >= 0 then begin
            let j = (entry !tok_e.(i)).sn_label in
            if j >= 0 && j <= k then ok := false
          end
        done;
        !ok
      in
      let array_regs = scratch_bools 0 nregs0 false in
      if starts_with it.i_name "ocaml_fn_array_fill_" then begin
        let clos_e =
          match params with [ c; _; _ ] -> nt_intern_string names c | _ -> -1
        in
        for k = 0 to nbody - 1 do
          if def_e.(k) >= 0 then
            if
              (clos_e >= 0 && ld_e.(k) = clos_e && ld_slot_b.(k) < 0
              && ld_off.(k) = 24)
              || call_is k "ocaml_apply"
            then array_regs.((entry def_e.(k)).sn_reg) <- true
        done
      end;
      let ok = ref true in
      for k = 0 to nbody - 1 do
        let tag = Char.code (Bytes.get cls k) in
        if tag = cls_slot_store || tag = cls_carry_store then ok := false
        else if tag = cls_root then begin
          let allowed =
            span_starts text ta.(k) tb.(k) "return"
            || ((span_starts text ta.(k) tb.(k) "jmp "
                || span_starts text ta.(k) tb.(k) "br ")
               && forward k)
            || (st_a.(k) >= 0
               && (st_e.(k) = argbuf_e
                  || (st_e.(k) >= 0
                     &&
                     let r = (entry st_e.(k)).sn_reg in
                     r >= 0 && r < nregs0 && array_regs.(r))))
            || (match modify_info.(k) with
                | Some (be, _) ->
                    let r = (entry be).sn_reg in
                    r >= 0 && r < nregs0 && array_regs.(r)
                | None -> false)
            || (def_e.(k) = shadow_e && (call_is k "ocaml_gc_shadow_push" || call_is k "ocaml_gc_shadow_push_st"))
            || (def_e.(k) = argbuf_e
               && span_starts text rhs_a.(k) tb.(k) "stack_alloc ")
          in
          if not allowed then ok := false
        end
      done;
      (!ok, Array.to_list (Array.map snd pa))
    end
  in
  dce_lap __t 8;
  (* The control-flow facts both passes below read, read once.
     The mirror pass and the exception-check pass each used to
     derive the whole graph for themselves: intern every label,
     ask every line whether it was a label and what terminator it
     was, scan every terminator's tokens for its targets. The
     questions were the same questions, and the answers cannot
     differ, because neither pass moves the text -- the mirror
     pass only drops edges, and the check pass marks lines dead
     after its graph is built. Worse than the duplication was the
     repetition inside each pass. [collects] re-audited a call's
     name against the shadow pushes on every fixpoint walk that
     crossed it, about seventeen million times on ococ for 5.6
     million body lines, and [term] re-read a line's first bytes
     for the block walk, the successor walk, every region a check
     walked and every line the safety question asked about. Sub-
     timing put the two passes at about 1.4 and 1.2 seconds of
     worker CPU, two of classify's four large bills, and a good
     share of both was re-deriving facts the other had just had
     in hand. So labels, terminators, collection points, line
     successors and label reference counts are tables now, and
     the passes read bytes.

     One validity flag serves both, and that takes a sentence to
     justify. A label that is also a register refused both passes
     already. A terminator whose targets are not all labels in
     this function refused the check pass for every terminator,
     and the mirror pass for every block's last line -- but blocks
     start after terminators, so a terminator is always its
     block's last line, and the two sets were always the same set.
     The mirror pass keeps its own block successors below, built
     from these line successors in the order its token scan used
     to cons them, so its queues walk exactly as they did. *)
  let cfg_label = scratch_bytes 4 nbody '\x00' in
  let cfg_term = scratch_bytes 5 nbody '\x00' in
  let cfg_collects = scratch_bytes 6 nbody '\x00' in
  let cfg_blk = scratch_bytes 15 nbody '\x00' in
  let cfg_ok = ref true in
  for k = 0 to nbody - 1 do
    if
      tb.(k) - ta.(k) > 1
      && text.[tb.(k) - 1] = ':'
      && ident_span text ta.(k) tb.(k) = tb.(k) - 1
    then begin
      Bytes.set cfg_label k '\x01';
      let e = nt_intern_span names text ta.(k) (tb.(k) - 1) in
      if (entry e).sn_reg >= 0 then cfg_ok := false;
      (entry e).sn_label <- k
    end;
    (* The first byte settles which terminator a line could be;
       most lines are definitions and stores, and they used to be
       asked about all three spellings. *)
    if ta.(k) < tb.(k) then
      (match String.unsafe_get text ta.(k) with
       | 'j' ->
           if span_starts text ta.(k) tb.(k) "jmp " then
             Bytes.unsafe_set cfg_term k '\x01'
       | 'b' ->
           if span_starts text ta.(k) tb.(k) "br " then
             Bytes.unsafe_set cfg_term k '\x02'
       | 'r' ->
           if
             span_starts text ta.(k) tb.(k) "return"
             && (tb.(k) - ta.(k) = 6
                || String.unsafe_get text (ta.(k) + 6) = ' ')
           then Bytes.unsafe_set cfg_term k '\x03'
       | _ -> ());
    if
      if call_a.(k) >= 0 then
        not
          (call_is k "ocaml_gc_shadow_push"
          || call_is k "ocaml_gc_shadow_push_st"
          || call_is k "ocaml_modify_st"
          || call_is k "ocaml_modify_off"
          || call_is k "ocaml_gc_remember_block"
          || call_is k "ocaml_gc_remember_range"
          || call_is k "ocaml_ephe_set"
          || span_starts text call_a.(k) call_b.(k) "sa_math_")
      else
        (* Generated code calls through names today, but an indirect
           call is a call whatever the generator learns next. *)
        let x = if def_e.(k) >= 0 then rhs_a.(k) else ta.(k) in
        x < tb.(k) && String.unsafe_get text x = 'c'
        && (span_starts text x tb.(k) "call_indirect "
           || span_starts text x tb.(k) "call ")
    then Bytes.set cfg_collects k '\x01';
    if
      call_a.(k) >= 0
      && (call_is k "ocaml_blk1" || call_is k "ocaml_blk2"
         || call_is k "ocaml_blk3" || call_is k "ocaml_blk4"
         || call_is k "ocaml_blk5" || call_is k "ocaml_blk6"
         || call_is k "ocaml_blk7" || call_is k "ocaml_blk8"
         || call_is k "ocaml_blk9" || call_is k "ocaml_blk10"
         || call_is k "ocaml_blk11" || call_is k "ocaml_blk12"
         || call_is k "ocaml_blk2_t0" || call_is k "ocaml_blk3_t0"
         || call_is k "ocaml_blk3_t247"
         || call_is k "ocaml_blk1_t0"
         || call_is k "ocaml_blk4_t247"
         || call_is k "ocaml_blk5_t247"
         || call_is k "ocaml_blk6_t247"
         || call_is k "ocaml_blk7_t247"
         || call_is k "ocaml_blk8_t247"
         || call_is k "ocaml_blk9_t247"
         || call_is k "ocaml_blk10_t247"
         || call_is k "ocaml_blk11_t247"
         || call_is k "ocaml_blk12_t247"
         || call_is k "ocaml_blk1_t1"
         || call_is k "ocaml_blk1_t2"
         || call_is k "ocaml_blk1_t253"
         || call_is k "ocaml_blk1_t4"
         || call_is k "ocaml_blk1_t3"
         || call_is k "ocaml_blk1_t5"
         || call_is k "ocaml_blk2_t11"
         || call_is k "ocaml_blk2_t255"
         || call_is k "ocaml_blk2_t2"
         || call_is k "ocaml_blk2_t3"
         || call_is k "ocaml_blk2_t1"
         || call_is k "ocaml_blk4_t0"
         || call_is k "ocaml_blk5_t0"
         || call_is k "ocaml_blk6_t0"
         || call_is k "ocaml_blk7_t0"
         || call_is k "ocaml_blk8_t0"
         || call_is k "ocaml_blk9_t0"
         || call_is k "ocaml_blk10_t0"
         || call_is k "ocaml_blk11_t0"
         || call_is k "ocaml_blk12_t0")
    then Bytes.set cfg_blk k '\x01'
  done;
  let is_label k = Bytes.get cfg_label k <> '\x00' in
  let term k = Char.code (Bytes.get cfg_term k) in
  let collects k = Bytes.get cfg_collects k <> '\x00' in
  let blk_call k = Bytes.get cfg_blk k <> '\x00' in
  (* Successors and label references. A terminator whose targets
     are not all labels in this function turns the whole function
     back to keeping every mirror and every check, for the reason
     above. *)
  let succ_a = scratch_int 24 nbody (-1) and succ_b = scratch_int 25 nbody (-1) in
  let refs = scratch_int 26 nbody 0 in
  for k = 0 to nbody - 1 do
    match term k with
    | 1 | 2 as t ->
        let n = scan_tokens ta.(k) tb.(k) in
        let ntgt = ref 0 and t0 = ref (-1) and t1 = ref (-1) in
        for i = 0 to n - 1 do
          if !tok_e.(i) >= 0 then begin
            let j = (entry !tok_e.(i)).sn_label in
            if j >= 0 then begin
              if !ntgt = 0 then t0 := j else if !ntgt = 1 then t1 := j;
              incr ntgt
            end
          end
        done;
        if t = 1 && !ntgt = 1 then begin
          succ_a.(k) <- !t0;
          refs.(!t0) <- refs.(!t0) + 1
        end
        else if t = 2 && !ntgt = 2 then begin
          succ_a.(k) <- !t0;
          succ_b.(k) <- !t1;
          refs.(!t0) <- refs.(!t0) + 1;
          refs.(!t1) <- refs.(!t1) + 1
        end
        else cfg_ok := false
    | 3 -> ()
    | _ -> if k + 1 < nbody then succ_a.(k) <- k + 1
  done;
  (* Shadow mirrors that no collection can ever need. The generator
     mirrors every register that might hold a heap value the moment
     it is defined, because the emitter cannot know what the rest of
     the function does with it; on ococ that is 883,939 lines, and a
     census in text order put a third of them dead before the next
     call. Text order is not the program, though -- a back edge
     carries a value past calls the text puts above it -- so the
     question gets asked of the control-flow graph, and only a
     mirror the graph proves useless loses its edge below. The line
     keeps its class and its slot; without the edge nothing wakes
     it, and frames are not renumbered, for the reason the header
     gives.

     What a mirror is for, stated as narrowly as the runtime allows.
     Collection runs only inside ocaml_alloc or an explicit Gc call,
     one thread of OCaml runs at a time under the runtime lock, and
     signals wait for the tick, so between two calls in generated
     code nothing can collect and nobody else can run. A call is
     therefore the only collection point this analysis needs, and
     it counts every call as one except the shapes that were read
     and cannot allocate, switch or poll: the sa_math_ externs
     compute on f64 words while this
     thread holds the lock, and the shadow pushes bump a
     pointer and memsets. A value needs its mirror exactly when a
     collection point can meet it still mattering:

     - it is live after the call, so the code past the call reads
       the register again;
     - it is an operand of the call, because a runtime helper may
       allocate before it roots what it was handed, and the
       trampoline says outright that the caller's frame holds the
       closure for the whole call -- ocaml_blk1..12 excepted, the
       one audited shape that roots its field arguments on the
       shadow stack before allocating, so a field the call
       consumes for good needs no caller mirror (the switch and
       its census are at [dead_spill_blk] above);
     - it was stored into v_ab with a call still ahead of it,
       which is the same argument one step earlier: the argument
       buffer is stack, nothing scans it, and ocaml_apply's general
       loop copies closures before the callee mirrors its
       parameters.

     A store anywhere else hands the duty over rather than keeping
     it. The shared buffer is scanned by its layout, and a heap
     block either is reachable from roots already -- a capture
     through its closure, a global through its slot -- or it lives
     only in registers, in which case the block's own mirror faces
     this same question at every call where the block still
     matters, and keeps the contents with it. A return hands the
     duty to the caller, who mirrors the call's result before
     anything can collect; the callee's frame is popped by then in
     any case, so its mirror could not have helped.

     The analysis is one backward walk of the graph carrying two
     bitsets: which registers are live, and which of those a
     collection point ahead can still catch mattering. Crossing a
     call backward moves everything live after it into the second
     set, a definition clears both bits for the value it replaces,
     and an ordinary use makes a register live without endangering
     it. A mirror stays exactly when its register is in the second
     set just after the mirror. Everything the graph cannot spell
     -- a jump to a label that is not here, a branch without its
     two targets, a label that is also a register -- turns the
     whole function back to keeping every mirror, because a shape
     this pass has not met is a reason to stop pruning, not to
     guess. The fact is about this function's own text alone, so
     the summary may remember it; DCE only ever deletes lines after
     this point, and deleting a use or a call cannot make a proved
     mirror necessary again.

     The same walk colours the slots for reuse, because it is the
     one place the danger sets exist and emission would have to
     re-derive the whole graph to ask again. Compaction alone left
     most of the width on the table: on ococ 0.1.42 the shrunk
     frames still pushed 552,748 slots, and pricing this analysis
     on the emitted text put the coloured width at 219,193, with
     Json's loop going from 30 slots to 10 and scan_spans from 24
     to 11. A frame is sized for every value a collection can
     catch somewhere in the function, while any one collection
     catches only the handful in danger at that call, and the gap
     between those two numbers is the whole cut. It is not just
     memset bytes either: the collector marks the shadow stack
     word by word at every pause, so a narrower frame is a shorter
     stack to walk, and a reused slot also stops rooting the value
     it overwrote, which compaction never did.

     The licence, stated as narrowly as the shrink's. Two slots
     interfere when a mirror store to one of them can land while
     the other's register is in danger just after the store. If
     two slots never interfere, neither store can clobber a value
     a future collection still needs: danger propagates backward
     until a definition clears it, so a value some call ahead
     needs is in danger at every store before that call, and a
     redefinition gets a fresh mirror of its own. That is the
     whole argument, and it leans on nothing the mirror analysis
     has not already proved -- call operands and argument-buffer
     stores are in danger for exactly the reasons above, back
     edges and handler branches are ordinary edges of the graph,
     and the exception-check pass and the worklist only ever
     delete lines afterwards, which cannot create a path or a
     need this walk did not see. What the walk cannot spell keeps
     its frame uncoloured: a graph [cfg_ok] refused, a mirror of
     a register past the numbered ones, a mirror that is not a
     whole slot at a constant offset, a slot two registers share
     or a register with two slots. The generator writes one slot
     a register name, so those shapes should not occur; if one
     does, the answer is compaction alone, not a guess, because a
     missed root is silent corruption.

     Colouring is greedy in degree order. The pricing replay found
     the greedy width equal to the widest danger set at a store in
     every one of ococ's 24,999 frames, so a cleverer colouring
     has nothing left to win here. *)
  let shadow_colors = ref [||] in
  let () =
    let nmirror = ref 0 and ncall = ref 0 in
    for k = 0 to nbody - 1 do
      if Char.code (Bytes.get cls k) = cls_shadow then incr nmirror;
      if collects k then incr ncall
    done;
    if !nmirror > 0 && nregs0 > 0 then begin
      let dead = scratch_bytes 7 nbody '\x00' in
      if !ncall = 0 then begin
        (* No collection point anywhere in the function: every
           mirror roots a value nothing can take away. *)
        for k = 0 to nbody - 1 do
          if
            Char.code (Bytes.get cls k) = cls_shadow && arg.(k) >= 0
            && arg.(k) < nregs0
          then Bytes.set dead k '\x01'
        done
      end
      else begin
        let ok = cfg_ok in
        (* Blocks start at labels and after terminators, so a
           terminator is always its block's last real line and
           fallthrough is the next block. *)
        let block_of = scratch_int 27 nbody 0 in
        let starts_rev = ref [ 0 ] and nblocks = ref 1 in
        for k = 1 to nbody - 1 do
          if is_label k || term (k - 1) <> 0 then begin
            starts_rev := k :: !starts_rev;
            incr nblocks
          end;
          block_of.(k) <- !nblocks - 1
        done;
        let nblocks = !nblocks in
        let bstart = scratch_int 44 nblocks 0 in
        List.iteri (fun i v -> bstart.(nblocks - 1 - i) <- v) !starts_rev;
        let bstop b = if b + 1 < nblocks then bstart.(b + 1) else nbody in
        (* At most two successors, so two arrays rather than a list
           a block: the walk below runs once a fixpoint step and
           used to build a closure to iterate a list of one. *)
        let succ0 = scratch_int 28 nblocks (-1) in
        let succ1 = scratch_int 29 nblocks (-1) in
        for b = 0 to nblocks - 1 do
          let last = bstop b - 1 in
          (* The terminator, when there is one, is the block's last
             line by construction; trivia after it would have
             started a block of its own. *)
          match term last with
          | 1 ->
              if succ_a.(last) >= 0 then succ0.(b) <- block_of.(succ_a.(last))
          | 2 ->
              (* Reverse text order, the order the old token scan
                 consed its targets in. A terminator the shared
                 graph refused has no successors here, and [ok]
                 already says the pass will not run. *)
              if succ_a.(last) >= 0 && succ_b.(last) >= 0 then begin
                succ0.(b) <- block_of.(succ_b.(last));
                succ1.(b) <- block_of.(succ_a.(last))
              end
          | 3 -> ()
          | _ -> if b + 1 < nblocks then succ0.(b) <- b + 1
        done;
        if !ok then begin
          let preds =
            if Array.length !cls_preds < nblocks then
              cls_preds := Array.make nblocks [];
            Array.fill !cls_preds 0 nblocks [];
            !cls_preds
          in
          for b = 0 to nblocks - 1 do
            if succ0.(b) >= 0 then preds.(succ0.(b)) <- b :: preds.(succ0.(b));
            if succ1.(b) >= 0 then preds.(succ1.(b)) <- b :: preds.(succ1.(b))
          done;
          (* Whether a collection point is reachable from a block's
             entry, which is what an argument-buffer store asks:
             with no call ahead of it the buffer is never read by
             anyone who could collect first. *)
          let call_in = scratch_bools 1 nblocks false in
          let queue = ref [] in
          for b = 0 to nblocks - 1 do
            let rec has k =
              k < bstop b && (collects k || has (k + 1))
            in
            if has bstart.(b) then begin
              call_in.(b) <- true;
              queue := b :: !queue
            end
          done;
          while !queue <> [] do
            match !queue with
            | b :: rest ->
                queue := rest;
                List.iter
                  (fun p ->
                    if not call_in.(p) then begin
                      call_in.(p) <- true;
                      queue := p :: !queue
                    end)
                  preds.(b)
            | [] -> ()
          done;
          let words = (nregs0 + 59) / 60 in
          let live_in = scratch_int 30 (nblocks * words) 0 in
          let danger_in = scratch_int 31 (nblocks * words) 0 in
          let live = scratch_int 32 words 0 and danger = scratch_int 33 words 0 in
          let set a r = a.(r / 60) <- a.(r / 60) lor (1 lsl (r mod 60)) in
          let clear a r =
            a.(r / 60) <- a.(r / 60) land lnot (1 lsl (r mod 60))
          in
          let has a r = a.(r / 60) land (1 lsl (r mod 60)) <> 0 in
          (* One block backward from the sets its successors start
             with. [note] sees each mirror with the sets standing
             just after it, which is the whole question; the
             fixpoint passes a note that does nothing and the final
             walk records the answer. *)
          let call_ahead = ref false in
          let argbuf_reg = (entry argbuf_e).sn_reg in
          let walk b note =
            Array.fill live 0 words 0;
            Array.fill danger 0 words 0;
            let join s =
              if s >= 0 then
                for w = 0 to words - 1 do
                  live.(w) <- live.(w) lor live_in.(s * words + w);
                  danger.(w) <- danger.(w) lor danger_in.(s * words + w)
                done
            in
            join succ0.(b);
            join succ1.(b);
            call_ahead :=
              (succ0.(b) >= 0 && call_in.(succ0.(b)))
              || (succ1.(b) >= 0 && call_in.(succ1.(b)));
            for k = bstop b - 1 downto bstart.(b) do
              let tag = Char.code (Bytes.get cls k) in
              if tag = cls_shadow then note k
              else if tag = cls_reload then begin
                (* A reload reads the slot, so the register is in
                   danger just before it however the danger set
                   stood: that one sentence keeps the mirror the
                   reload needs, and it is also the whole of the new
                   colouring licence. A register live and stale but
                   past its last call is not in danger under the old
                   definition, so a mirror store between the call
                   and its reload saw no interference and the two
                   could share a slot, with the reload reading the
                   other register's value. The reload line in the
                   text makes the register dangerous at that store,
                   and the greedy colouring needs no second analysis
                   to agree with the generator's. *)
                let r = arg.(k) in
                if r >= 0 && r < nregs0 then begin
                  set live r;
                  set danger r
                end;
                for i = op_start.(k) to op_start.(k + 1) - 1 do
                  set live !operands.(i)
                done
              end
              else if tag <> cls_trivia then begin
                if def_e.(k) >= 0 then begin
                  let r = (entry def_e.(k)).sn_reg in
                  if r >= 0 && r < nregs0 then begin
                    clear live r;
                    clear danger r
                  end
                end;
                let call = collects k in
                if call then begin
                  call_ahead := true;
                  for w = 0 to words - 1 do
                    danger.(w) <- danger.(w) lor live.(w)
                  done
                end;
                let argbuf =
                  (not call) && !call_ahead && st_a.(k) >= 0
                  && st_e.(k) = argbuf_e
                in
                for i = op_start.(k) to op_start.(k + 1) - 1 do
                  let r = !operands.(i) in
                  set live r;
                  if
                    (call && not (dead_spill_blk && blk_call k))
                    || (argbuf && r <> argbuf_reg)
                  then set danger r
                done
              end
            done
          in
          let inqueue = scratch_bools 2 nblocks true in
          (* The work stack as an array, pushed and popped in exactly
             the list's order, so the fixpoint walks the blocks it
             always walked. A block is in it at most once, which is
             what [inqueue] says, so it never grows. *)
          let stack = scratch_int 41 nblocks 0 in
          for b = 0 to nblocks - 1 do stack.(b) <- b done;
          let sp = ref nblocks in
          let changed = ref false in
          while !sp > 0 do
            decr sp;
            let b = stack.(!sp) in
            inqueue.(b) <- false;
            walk b (fun _ -> ());
            changed := false;
            for w = 0 to words - 1 do
              if
                live_in.(b * words + w) <> live.(w)
                || danger_in.(b * words + w) <> danger.(w)
              then begin
                live_in.(b * words + w) <- live.(w);
                danger_in.(b * words + w) <- danger.(w);
                changed := true
              end
            done;
            if !changed then
              List.iter
                (fun p ->
                  if not inqueue.(p) then begin
                    inqueue.(p) <- true;
                    stack.(!sp) <- p;
                    incr sp
                  end)
                preds.(b)
          done;
          (* The slot a register mirrors to, when the frame is one
             the licence above covers. Read off the mirror lines
             themselves rather than trusted from the generator. *)
          let reuse_ok = ref true in
          let slot_of_reg = scratch_int 34 nregs0 (-1) in
          let max_slot = ref (-1) in
          for k = 0 to nbody - 1 do
            if Char.code (Bytes.get cls k) = cls_clear then reuse_ok := false;
            if Char.code (Bytes.get cls k) = cls_shadow then
              if
                arg.(k) < 0 || arg.(k) >= nregs0 || st_off.(k) < 0
                || st_off.(k) mod 8 <> 0 || st_slot_b.(k) >= 0
              then reuse_ok := false
              else begin
                let sl = st_off.(k) / 8 in
                if sl > !max_slot then max_slot := sl;
                if slot_of_reg.(arg.(k)) >= 0 && slot_of_reg.(arg.(k)) <> sl
                then reuse_ok := false;
                slot_of_reg.(arg.(k)) <- sl
              end
          done;
          let nslots = !max_slot + 1 in
          let reg_of_slot = scratch_int 35 nslots (-1) in
          for r = 0 to nregs0 - 1 do
            let sl = slot_of_reg.(r) in
            if sl >= 0 then begin
              if reg_of_slot.(sl) >= 0 then reuse_ok := false;
              reg_of_slot.(sl) <- r
            end
          done;
          (* The adjacency is a matrix, so a frame past what the
             generator writes -- ococ's widest is under 400 slots --
             keeps compaction alone rather than a quadratic
             allocation in a summary worker. *)
          if nslots > 2048 then reuse_ok := false;
          let adj =
            scratch_bytes 14 (if !reuse_ok then nslots * nslots else 0)
              '\x00'
          in
          let active = scratch_bytes 8 nslots '\x00' in
          let rec danger_bits sl w x bit =
            if x <> 0 then begin
              if x land 1 <> 0 then begin
                let r = (w * 60) + bit in
                if r < nregs0 then begin
                  let o = slot_of_reg.(r) in
                  if o >= 0 && o <> sl then begin
                    Bytes.unsafe_set adj ((sl * nslots) + o) '\x01';
                    Bytes.unsafe_set adj ((o * nslots) + sl) '\x01'
                  end
                end
              end;
              danger_bits sl w (x lsr 1) (bit + 1)
            end
          in
          let note k =
            if
              arg.(k) >= 0 && arg.(k) < nregs0
              && not (has danger arg.(k))
            then
              Bytes.set dead k '\x01'
            else if !reuse_ok && arg.(k) >= 0 && arg.(k) < nregs0 then begin
              (* A surviving mirror: its slot is a node, and it
                 interferes with the slot of every register in
                 danger just after the store. A danger register
                 with no mirror is not rooted by this frame at
                 all, so there is no slot to protect. *)
              let sl = slot_of_reg.(arg.(k)) in
              if sl >= 0 then begin
                Bytes.set active sl '\x01';
                for w = 0 to words - 1 do
                  danger_bits sl w danger.(w) 0
                done
              end
            end
          in
          for b = 0 to nblocks - 1 do walk b note done;
          if !reuse_ok && nslots > 0 then begin
            let nodes = ref [] in
            for sl = nslots - 1 downto 0 do
              if Bytes.get active sl <> '\x00' then nodes := sl :: !nodes
            done;
            match !nodes with
            | [] -> ()
            | nodes ->
                let deg = scratch_int 36 nslots 0 in
                List.iter
                  (fun sl ->
                    List.iter
                      (fun o ->
                        if Bytes.get adj ((sl * nslots) + o) <> '\x00' then
                          deg.(sl) <- deg.(sl) + 1)
                      nodes)
                  nodes;
                (* Degree order, the slot itself breaking ties, so
                   the colouring is a function of the text alone and
                   two workers colouring the same fragment agree. *)
                let order =
                  List.sort
                    (fun a b ->
                      if deg.(a) <> deg.(b) then compare deg.(b) deg.(a)
                      else compare a b)
                    nodes
                in
                let table = Array.make nslots 0 in
                let used = scratch_int 37 (List.length nodes + 1) 0 in
                let stamp = ref 0 in
                List.iter
                  (fun sl ->
                    incr stamp;
                    List.iter
                      (fun o ->
                        if
                          Bytes.get adj ((sl * nslots) + o) <> '\x00'
                          && table.(o) > 0
                        then used.(table.(o) - 1) <- !stamp)
                      nodes;
                    let c = ref 0 in
                    while used.(!c) = !stamp do incr c done;
                    table.(sl) <- !c + 1)
                  order;
                shadow_colors := table
          end
        end
      end;
      (* Drop the proved mirrors' edges, keep every other edge in
         its order: the summary's bytes move only where a mirror
         went. *)
      let w = ref 0 in
      for i = 0 to !nby - 1 do
        if Bytes.get dead by_k.(i) = '\x00' then begin
          by_r.(!w) <- by_r.(i);
          by_k.(!w) <- by_k.(i);
          incr w
        end
      done;
      nby := !w
    end
  in
  dce_lap __t 9;
  (* Exception checks a later check already makes. The generator
     checks the pending flag after every call that can raise and,
     with signals in the program, after every allocation too,
     because a handler can raise inside the allocator; on ococ that
     is 268,196 checks of three lines each, and most of them sit a
     few instructions in front of the next one. Deleting one does
     not make the exception go away -- the flag stays set and the
     next check reads the same flag -- so the whole question is
     what the program might do in between with an exception
     pending, and this pass deletes a check only when every path
     out of it reaches a kept check with the same destination, or
     a return when the destination is the function's own exception
     exit, before anything that could tell the difference. A check
     whose destination is a handler never defers to a return,
     because the handler has to run in this frame.

     What can tell the difference was read out of the runtime, not
     guessed. ocaml_alloc with the flag already set runs no user
     code at all: the pending queue refuses while an exception is
     waiting, so a signal that lands meanwhile only queues, and
     the allocator still answers with a valid block and leaves the
     flag alone. The literal builders, the sa_math_ externs and
     the shadow pushes are the same audit the mirror
     pass above made, plus bounded work and a valid answer; a
     literal built a moment early is the block the handler would
     have built itself, same slot and same bytes. Those calls are
     the only ones a deferred region may contain, and the only
     ones whose result the region may trust. A call that really
     can raise answers with a dummy when it does -- the trampoline
     and every generated exception exit return 1, a partial
     application returns a closure -- so its result is tainted,
     and so is anything computed from it or loaded out of a block
     it was stored into. Tainted words may travel, be mirrored,
     be stored into a block nobody else can see and be branched
     on, since the walk explores both sides anyway; the moment
     one would be dereferenced, handed to a call or fed to an
     operation that can trap, the check stays.

     Stores get the narrowest reading. A store into the shadow
     frame or the argument buffer is scratch the next call owns,
     and a store into a block allocated by the checked call itself
     or inside the region is private: the block has one
     definition, the transparent calls take no heap arguments, and
     the region ends at a check that branches away or at the
     return that hands the flag to the caller, so nothing outside
     can have seen it. A block allocated earlier does not qualify
     however fresh it looks, because an earlier call may have been
     handed it, and a reference cell built at the top of the
     function and mutated after an allocation is exactly the
     shape that would make a handler see a write stock would not
     have made. Every other store -- a global slot, the exception
     channel a raise writes, the tick budget, the bounce area --
     keeps the check, as does division, a back edge, and any line
     shape this pass has not met. The back edge matters twice: a
     loop of pure allocations is the reason allocation checks
     exist, and a cycle in the region would let a check defer to
     itself, so the walk refuses a region it cannot walk as a
     tree of forward progress.

     The return boundary rests on the calling convention. Every
     caller of generated code either checks the flag before it
     trusts the answer -- generated call sites, the trampoline,
     lazy forcing, the pending queue, init segments -- or is
     itself a generated call site whose check this pass deferred,
     in which case the answer is tainted there and treated as
     untrustworthy until a kept check. Returning the block an
     allocation just built instead of the dummy 1 therefore
     changes nothing anyone may look at.

     Two interactions with the rest of this file were worth
     checking. The mirror pass above runs on the original graph,
     whose calls and uses are a superset of what survives here, so
     a mirror it proved necessary stays and one it dropped was
     dropped for every path including the ones this pass merges.
     And the worklist only ever deletes more lines after this
     point -- pure definitions, dead stores, an allocation nobody
     reads -- while the kept check a region defers to is a root,
     so deleting the region's contents cannot delete its exit.
     The fact is about this function's own text alone, so the
     summary may remember it. Checks are tried in text order and a
     removed check is transparent to later walks, which keeps the
     last check of a run; a region past a few hundred lines keeps
     its check rather than making classification quadratic on a
     function with one check and a long body. *)
  let () =
    if bounce_e >= 0 then begin
      let ok = cfg_ok in
      (* How often each register is read, so a flag register with a
         second reader is not a check this pass recognises. *)
      let uses = scratch_int 38 nregs0 0 in
      for i = 0 to !nop - 1 do
        let r = !operands.(i) in
        uses.(r) <- uses.(r) + 1
      done;
      let transparent k =
        call_a.(k) >= 0
        && (call_is k "ocaml_alloc"
           || call_is k "ocaml_alloc_st"
           || call_is k "ocaml_blk1" || call_is k "ocaml_blk2"
           || call_is k "ocaml_blk3" || call_is k "ocaml_blk4"
           || call_is k "ocaml_blk5" || call_is k "ocaml_blk6"
           || call_is k "ocaml_blk7" || call_is k "ocaml_blk8"
           || call_is k "ocaml_blk9" || call_is k "ocaml_blk10"
           || call_is k "ocaml_blk11" || call_is k "ocaml_blk12"
           || call_is k "ocaml_blk2_t0" || call_is k "ocaml_blk3_t0"
           || call_is k "ocaml_blk3_t247"
           || call_is k "ocaml_blk1_t0"
           || call_is k "ocaml_blk4_t247"
           || call_is k "ocaml_blk5_t247"
           || call_is k "ocaml_blk6_t247"
           || call_is k "ocaml_blk7_t247"
           || call_is k "ocaml_blk8_t247"
           || call_is k "ocaml_blk9_t247"
           || call_is k "ocaml_blk10_t247"
           || call_is k "ocaml_blk11_t247"
           || call_is k "ocaml_blk12_t247"
           || call_is k "ocaml_blk1_t1"
           || call_is k "ocaml_blk1_t2"
           || call_is k "ocaml_blk1_t253"
           || call_is k "ocaml_blk1_t4"
           || call_is k "ocaml_blk1_t3"
           || call_is k "ocaml_blk1_t5"
           || call_is k "ocaml_blk2_t11"
           || call_is k "ocaml_blk2_t255"
           || call_is k "ocaml_blk2_t2"
           || call_is k "ocaml_blk2_t3"
           || call_is k "ocaml_blk2_t1"
           || call_is k "ocaml_blk4_t0"
           || call_is k "ocaml_blk5_t0"
           || call_is k "ocaml_blk6_t0"
           || call_is k "ocaml_blk7_t0"
           || call_is k "ocaml_blk8_t0"
           || call_is k "ocaml_blk9_t0"
           || call_is k "ocaml_blk10_t0"
           || call_is k "ocaml_blk11_t0"
           || call_is k "ocaml_blk12_t0"
           || call_is k "ocaml_lit_string"
           || call_is k "ocaml_lit_string_h"
           || call_is k "ocaml_lit_float"
           || call_is k "ocaml_lit_sized"
           || call_is k "ocaml_str_of_const"
           || call_is k "ocaml_gc_shadow_push"
           || call_is k "ocaml_gc_shadow_push_st"
           || span_starts text call_a.(k) call_b.(k) "sa_math_")
      in
      let alloc_call k =
        call_is k "ocaml_alloc" || call_is k "ocaml_alloc_st"
        || call_is k "ocaml_blk1" || call_is k "ocaml_blk2"
        || call_is k "ocaml_blk3" || call_is k "ocaml_blk4"
        || call_is k "ocaml_blk5" || call_is k "ocaml_blk6"
        || call_is k "ocaml_blk7" || call_is k "ocaml_blk8"
        || call_is k "ocaml_blk9" || call_is k "ocaml_blk10"
        || call_is k "ocaml_blk11" || call_is k "ocaml_blk12"
        || call_is k "ocaml_blk2_t0" || call_is k "ocaml_blk3_t0"
        || call_is k "ocaml_blk3_t247"
        || call_is k "ocaml_blk1_t0"
        || call_is k "ocaml_blk4_t247"
        || call_is k "ocaml_blk5_t247"
        || call_is k "ocaml_blk6_t247"
        || call_is k "ocaml_blk7_t247"
        || call_is k "ocaml_blk8_t247"
        || call_is k "ocaml_blk9_t247"
        || call_is k "ocaml_blk10_t247"
        || call_is k "ocaml_blk11_t247"
        || call_is k "ocaml_blk12_t247"
        || call_is k "ocaml_blk1_t1"
        || call_is k "ocaml_blk1_t2"
        || call_is k "ocaml_blk1_t253"
        || call_is k "ocaml_blk1_t4"
        || call_is k "ocaml_blk1_t3"
        || call_is k "ocaml_blk1_t5"
        || call_is k "ocaml_blk2_t11"
        || call_is k "ocaml_blk2_t255"
        || call_is k "ocaml_blk2_t2"
        || call_is k "ocaml_blk2_t3"
        || call_is k "ocaml_blk2_t1"
        || call_is k "ocaml_blk4_t0"
        || call_is k "ocaml_blk5_t0"
        || call_is k "ocaml_blk6_t0"
        || call_is k "ocaml_blk7_t0"
        || call_is k "ocaml_blk8_t0"
        || call_is k "ocaml_blk9_t0"
        || call_is k "ocaml_blk10_t0"
        || call_is k "ocaml_blk11_t0"
        || call_is k "ocaml_blk12_t0"
      in
      (* A register whose one definition is an allocation, answered
         for a definition line rather than a name. *)
      let fresh_def k =
        def_e.(k) >= 0 && alloc_call k
        &&
        let r = (entry def_e.(k)).sn_reg in
        r >= 0 && r < nregs0 && def_k.(r) = k
      in
      (* The checks: a load of the flag, a branch on exactly that
         register, and the ok label the branch names sitting right
         behind it with no other reference. [dest] is the label
         line the branch takes when the flag is set, or -1. *)
      let dest = scratch_int 39 nbody (-1) in
      let ncheck = ref 0 in
      for k = 0 to nbody - 3 do
        if
          def_e.(k) >= 0 && ld_e.(k) = bounce_e && ld_off.(k) = 24
          && ld_slot_b.(k) < 0 && term (k + 1) = 2
          && succ_b.(k + 1) = k + 2 && refs.(k + 2) = 1 && is_label (k + 2)
          && uses.((entry def_e.(k)).sn_reg) = 1
          && op_start.(k + 2) - op_start.(k + 1) = 1
          && !operands.(op_start.(k + 1)) = (entry def_e.(k)).sn_reg
        then begin
          dest.(k) <- succ_a.(k + 1);
          if dce_subtiming then dce_sub_n.(10) <- dce_sub_n.(10) + 1;
          incr ncheck
        end
      done;
      if !ok && !ncheck > 0 then begin
        let removed = scratch_bytes 9 nbody '\x00' in
        (* Scratch the checks share. Each of ococ's 292,508 checks
           used to allocate a colour byte a body line and three
           tables a register, so a function with forty checks paid
           for its whole body forty times to walk regions of a few
           lines; the colour table is cleared by the lines the walk
           actually visited, and the register tables by a fill. *)
        let color = scratch_bytes 10 nbody '\x00' in
        let private_ = scratch_bytes 11 nregs0 '\x00' in
        let tainted = scratch_bytes 12 nregs0 '\x00' in
        let block_taint = scratch_bytes 13 nregs0 '\x00' in
        (* The function's exception exit, by the name the generator
           always spells it with. Only a check aimed there may
           defer to a return. *)
        let exnret =
          match nt_find names "L_XR" 0 4 with
          | -1 -> -1
          | e -> (entry e).sn_label
        in
        for ci = 0 to nbody - 1 do
          if dest.(ci) >= 0 then begin
            (* The call being checked. Only stores may sit between
               it and the check -- field stores, mirrors, the shadow
               top a direct call puts back -- which is what proves
               every path to the check came through that call, since
               jumps land on labels and there is no label here. The
               one labelled shape is the bounce test, read exactly:
               the ok label of the test, mirrors, the trampoline
               call, the bounce label, and the branch that names
               both, each label referenced once. *)
            let src = ref (-1) in
            let j = ref (ci - 1) in
            (* Stores and loads may sit between the call and the
               check now: the generator reloads a fresh block's
               fields from their slots between the allocation and
               the stores, and a load can no more raise or clear the
               flag than a store can. No label can be here either
               way, which is the fact the scan exists to prove. *)
            while !j >= 0 && (st_a.(!j) >= 0 || ld_a.(!j) >= 0) do decr j done;
            if !j >= 0 && call_a.(!j) >= 0 then src := !j
            else if
              !j >= 0 && is_label !j && refs.(!j) = 1
              && span_starts text ta.(!j) tb.(!j) "L_BOUNCEOK"
            then begin
              let lok = !j in
              let j2 = ref (lok - 1) in
              while !j2 >= 0 && (st_a.(!j2) >= 0 || ld_a.(!j2) >= 0) do decr j2 done;
              if
                !j2 >= 2 && call_is !j2 "ocaml_run_bounce"
                && is_label (!j2 - 1) && refs.(!j2 - 1) = 1
                && term (!j2 - 2) = 2
                && succ_a.(!j2 - 2) = !j2 - 1
                && succ_b.(!j2 - 2) = lok
              then src := !j2
            end;
            if !src >= 0 then begin
              (* Walk the region: everything reachable from the ok
                 label before a kept check or a return. A cycle, a
                 check aimed elsewhere, a handler check meeting a
                 return, falling off the end, or simply too much
                 code all keep this check. *)
              let region = ref [] and bad = ref false and nregion = ref 0 in
              let visited = ref [] in
              let rec walk k =
                if !bad then ()
                else if k < 0 || k >= nbody then bad := true
                else if dest.(k) >= 0 && k <> ci && Bytes.get removed k = '\x00'
                then begin
                  if dest.(k) <> dest.(ci) then bad := true
                end
                else if Bytes.get color k = '\x01' then bad := true
                else if Bytes.get color k = '\x02' then ()
                else begin
                  Bytes.set color k '\x01';
                  visited := k :: !visited;
                  if dest.(k) >= 0 then walk (k + 2)
                  else begin
                    region := k :: !region;
                    incr nregion;
                    if !nregion > 512 then bad := true
                    else if term k = 3 then begin
                      if dest.(ci) <> exnret then bad := true
                    end
                    else begin
                      if succ_a.(k) >= 0 then walk succ_a.(k)
                      else bad := true;
                      if succ_b.(k) >= 0 then walk succ_b.(k)
                    end
                  end;
                  Bytes.set color k '\x02'
                end
              in
              walk (ci + 2);
              List.iter (fun k -> Bytes.unsafe_set color k '\x00') !visited;
              if not !bad then begin
                (* Private blocks and tainted words, to a fixpoint
                   over the region because branches merge and a
                   store may sit below the load that reads it in
                   text order. *)
                Bytes.fill private_ 0 nregs0 '\x00';
                Bytes.fill tainted 0 nregs0 '\x00';
                Bytes.fill block_taint 0 nregs0 '\x00';
                let reg_of_line k =
                  if def_e.(k) >= 0 then (entry def_e.(k)).sn_reg else -1
                in
                if fresh_def !src then
                  Bytes.set private_ (reg_of_line !src) '\x01';
                List.iter
                  (fun k ->
                    if fresh_def k then
                      Bytes.set private_ (reg_of_line k) '\x01')
                  !region;
                if not (transparent !src) && reg_of_line !src >= 0 then
                  Bytes.set tainted (reg_of_line !src) '\x01';
                let changed = ref true in
                while !changed do
                  changed := false;
                  List.iter
                    (fun k ->
                      let r = reg_of_line k in
                      if
                        r >= 0 && r < nregs0 && Bytes.get tainted r = '\x00'
                        && call_a.(k) < 0
                      then begin
                        let t =
                          if ld_a.(k) >= 0 then
                            ld_e.(k) >= 0
                            &&
                            let b = (entry ld_e.(k)).sn_reg in
                            b >= 0 && b < nregs0
                            && Bytes.get block_taint b <> '\x00'
                          else begin
                            let any = ref false in
                            for i = op_start.(k) to op_start.(k + 1) - 1 do
                              if Bytes.get tainted !operands.(i) <> '\x00'
                              then any := true
                            done;
                            !any
                          end
                        in
                        if t then begin
                          Bytes.set tainted r '\x01';
                          changed := true
                        end
                      end;
                      if st_a.(k) >= 0 && st_e.(k) >= 0 then begin
                        let b = (entry st_e.(k)).sn_reg in
                        if
                          b >= 0 && b < nregs0
                          && Bytes.get private_ b <> '\x00'
                          && Bytes.get block_taint b = '\x00'
                        then begin
                          (* The base is an operand of its own store,
                             so only the other operands can taint the
                             contents. *)
                          let any = ref false in
                          for i = op_start.(k) to op_start.(k + 1) - 1 do
                            let o = !operands.(i) in
                            if o <> b && Bytes.get tainted o <> '\x00' then
                              any := true
                          done;
                          if !any then begin
                            Bytes.set block_taint b '\x01';
                            changed := true
                          end
                        end
                      end)
                    !region
                done;
                let safe k =
                  let tag = Char.code (Bytes.get cls k) in
                  if tag = cls_trivia || term k <> 0 then true
                  else if st_a.(k) >= 0 then
                    st_e.(k) = shadow_e || st_e.(k) = argbuf_e
                    || (st_e.(k) >= 0
                       &&
                       let b = (entry st_e.(k)).sn_reg in
                       b >= 0 && b < nregs0 && Bytes.get private_ b <> '\x00')
                  else if call_a.(k) >= 0 then
                    transparent k
                    && begin
                         let clean = ref true in
                         for i = op_start.(k) to op_start.(k + 1) - 1 do
                           let o = !operands.(i) in
                           if
                             Bytes.get tainted o <> '\x00'
                             || Bytes.get private_ o <> '\x00'
                           then clean := false
                         done;
                         !clean
                       end
                  else if def_e.(k) >= 0 && (tag = cls_pure || tag = cls_reload) then begin
                    if ld_a.(k) >= 0 then
                      ld_e.(k) >= 0
                      &&
                      let b = (entry ld_e.(k)).sn_reg in
                      b >= 0 && (b >= nregs0 || Bytes.get tainted b = '\x00')
                    else
                      (* Division and remainder stay out even though
                         the generator guards them, because the guard
                         is a raise the region already refused; a
                         float-to-int of a dummy word is the other
                         operation whose trap behaviour nobody here
                         has promised. *)
                      not
                        (span_starts text rhs_a.(k) tb.(k) "sdiv "
                        || span_starts text rhs_a.(k) tb.(k) "udiv "
                        || span_starts text rhs_a.(k) tb.(k) "srem "
                        || span_starts text rhs_a.(k) tb.(k) "urem "
                        || (span_starts text rhs_a.(k) tb.(k) "fptosi "
                           &&
                           let any = ref false in
                           for i = op_start.(k) to op_start.(k + 1) - 1 do
                             if Bytes.get tainted !operands.(i) <> '\x00'
                             then any := true
                           done;
                           !any))
                  end
                  else false
                in
                if List.for_all safe !region then begin
                  Bytes.set removed ci '\x01';
                  Bytes.set cls ci (Char.chr cls_dead);
                  Bytes.set cls (ci + 1) (Char.chr cls_dead);
                  Bytes.set cls (ci + 2) (Char.chr cls_dead)
                end
              end
            end
          end
        done
      end
    end
  in
  dce_lap __t 10;
  let by_reg_start = scratch_int 40 (!nregs + 1) 0 in
  for i = 0 to !nby - 1 do
    by_reg_start.(by_r.(i) + 1) <- by_reg_start.(by_r.(i) + 1) + 1
  done;
  for i = 1 to !nregs do
    by_reg_start.(i) <- by_reg_start.(i) + by_reg_start.(i - 1)
  done;
  let by_reg_flat = scratch_int 42 by_reg_start.(!nregs) 0 in
  let cursor = scratch_int 43 (!nregs + 1) 0 in
  Array.blit by_reg_start 0 cursor 0 (!nregs + 1);
  (* Reverse line order, because the old pass collected these edges
     as a list and filled the table walking it as it stood. The
     worklist does not care which of a register's lines it meets
     first, but the summary's bytes do, and keeping them identical
     is the check this whole section is held to. *)
  for i = !nby - 1 downto 0 do
    by_reg_flat.(cursor.(by_r.(i))) <- by_k.(i);
    cursor.(by_r.(i)) <- cursor.(by_r.(i)) + 1
  done;
  let c_blob, c_offsets =
    blob_of
      [ Bytes.sub cls 0 nbody; pack_ints_upto true arg nbody;
        pack_ints_upto false op_start (nbody + 1);
        pack_ints_upto false !operands !nop;
        pack_ints_upto true load nbody;
        pack_ints_signed (Array.of_list (List.rev !carry_loads));
        pack_ints_upto false by_reg_start (!nregs + 1);
        pack_ints_upto false by_reg_flat by_reg_start.(!nregs);
        pack_ints !shadow_colors ]
  in
  cls_toks.(0) <- !tok_a; cls_toks.(1) <- !tok_b; cls_toks.(2) <- !tok_e;
  dce_lap __t 11;
  { c_blob; c_arg_off = c_offsets.(1); c_op_start_off = c_offsets.(2);
    c_operands_off = c_offsets.(3); c_load_off = c_offsets.(4);
    c_carry_loads_off = c_offsets.(5); c_by_reg_start_off = c_offsets.(6);
    c_by_reg_off = c_offsets.(7); c_shadow_off = c_offsets.(8);
    c_pa = pa; c_nregs = !nregs;
    c_slot_guard = !slot_guard; c_carry_guards = List.rev !carry_guards;
    c_pure_base = pure_base; c_pure_deps = pure_deps }

let classify_fragment text p ~edges =
  (* edges: chunk name -> (predecessor option, has successor) *)
  let slot_tbl = Hashtbl.create 64 and slots = ref [] and nslots = ref 0 in
  let slot_id name =
    match Hashtbl.find_opt slot_tbl name with
    | Some i -> i
    | None ->
        let i = !nslots in
        incr nslots;
        slots := name :: !slots;
        Hashtbl.add slot_tbl name i;
        i
  in
  let funcs =
    Array.map
      (fun it ->
        match it.i_func with
        | Some _ when generated_name it.i_name ->
            let params = params_of (line_string text p it.i_head) in
            let bounce =
              bounce_of it.i_name params
                (fun k -> line_string text p (it.i_head + 1 + k))
                (it.i_end - it.i_head - 1)
            in
            if bounce = None then None
            else begin
              let edge_in, edge_out =
                Option.value (List.assoc_opt it.i_name edges)
                  ~default:(None, false)
              in
              Some
                (classify_function text p it ~params ~bounce ~edge_in
                   ~edge_out ~slot_id)
            end
        | _ -> None)
      p.p_items
  in
  let cl =
    { cl_slots = Array.of_list (List.rev !slots); cl_funcs = funcs;
      cl_projection = "" }
  in
  { cl with cl_projection = classify_projection cl }

(* ---------- the summary cache, and workers for its misses ---------- *)

(* The emitted program as a rope. The full pass emits into one
   buffer; the segment splice instead names slices of the saved
   segment file for the fragments it reuses and holds only the
   re-emitted fragments in memory, so a literal edit no longer
   reads 167MB of segments into the heap and copies them into a
   second 167MB buffer on its way to the splitter. Writing streams
   each slice through one scratch buffer; materialising the whole
   text (readable names, the --dce-only reference) pays the copy
   only when a caller actually asks for a string. *)
type output_piece =
  | Seg_slice of string * int * int (* segment file, offset, length *)
  | Buf_piece of Buffer.t

type output = { o_len : int; o_pieces : output_piece list }

let output_of_buffer b =
  { o_len = Buffer.length b; o_pieces = [ Buf_piece b ] }

let output_length o = o.o_len

let write_all fd buf off len =
  let rec go off len =
    if len > 0 then begin
      let n =
        try Unix.write fd buf off len
        with Unix.Unix_error (Unix.EINTR, _, _) -> 0
      in
      go (off + n) (len - n)
    end
  in
  go off len

let output_write oc o =
  flush oc;
  let fd = Unix.descr_of_out_channel oc in
  let scratch = Bytes.create (1024 * 1024) in
  List.iter
    (function
      | Buf_piece b ->
          let bytes = Buffer.to_bytes b in
          write_all fd bytes 0 (Bytes.length bytes)
      | Seg_slice (path, off, len) ->
          let sfd = Unix.openfile path [ Unix.O_RDONLY ] 0 in
          Fun.protect
            ~finally:(fun () -> Unix.close sfd)
            (fun () ->
              ignore (Unix.lseek sfd off Unix.SEEK_SET);
              let rec go left =
                if left > 0 then begin
                  let want = min left (Bytes.length scratch) in
                  let r =
                    try Unix.read sfd scratch 0 want
                    with Unix.Unix_error (Unix.EINTR, _, _) -> -1
                  in
                  if r = 0 then
                    failwith "ocaml-sa: segment file shrank while writing";
                  if r > 0 then begin
                    write_all fd scratch 0 r;
                    go (left - r)
                  end
                  else go left
                end
              in
              go len))
    o.o_pieces

let output_sub o start len =
  let buf = Buffer.create len in
  let pos = ref 0 in
  List.iter
    (fun piece ->
      let plen =
        match piece with
        | Buf_piece b -> Buffer.length b
        | Seg_slice (_, _, l) -> l
      in
      let a = max start !pos and b = min (start + len) (!pos + plen) in
      if b > a then begin
        match piece with
        | Buf_piece buf' ->
            Buffer.add_substring buf (Buffer.contents buf') (a - !pos)
              (b - a)
        | Seg_slice (path, off, _) ->
            let sfd = Unix.openfile path [ Unix.O_RDONLY ] 0 in
            Fun.protect
              ~finally:(fun () -> Unix.close sfd)
              (fun () ->
                ignore (Unix.lseek sfd (off + a - !pos) Unix.SEEK_SET);
                let bytes = Bytes.create (b - a) in
                let rec fill got =
                  if got < b - a then begin
                    let r = Unix.read sfd bytes got (b - a - got) in
                    if r = 0 then
                      failwith "ocaml-sa: segment file shrank while reading";
                    fill (got + r)
                  end
                in
                fill 0;
                Buffer.add_bytes buf bytes)
      end;
      pos := !pos + plen)
    o.o_pieces;
  Buffer.contents buf

let output_contents o = output_sub o 0 o.o_len

(* Split-stream version 2: when the output is a splice rope, the
   unchanged fragments already sit in the segment file the splitter
   could mmap itself, so streaming them through the pipe only to
   have the splitter drain 167MB into a buffer and slice one stale
   chunk out of it is the write-stream/split wall on an edit build.
   Version 2 sends the partition index, a binary piece manifest
   (kind, SA offset, length, and for a segment slice its file
   offset and path), then only the in-memory pieces' bytes. The
   splitter validates the pieces tile the SA exactly and slices
   stale chunks out of the mmap; anything it cannot place (a
   refused partition index) materialises the rope from the same
   pieces, loudly, and reads the text as before. Version 1 stays
   for a full-pass buffer, readable names, and no index. *)
let output_has_seg o =
  List.exists (function Seg_slice _ -> true | Buf_piece _ -> false)
    o.o_pieces

(* The split index as it leaves the pass. A fresh partition is
   bytes in hand; a reused one is a slice of the shape state file
   plus the handful of 16-byte chunk-digest patches a literal
   edit moved, and forcing its 2.5MB into the heap to patch
   those and write it straight back out was the splice tail's
   biggest block (partition force 0.024s CPU, 3.1MB alloc on
   ococ 187, against scan 0.005-0.010 and counts 0.001).
   Writing streams the slice through one scratch buffer and
   splices the patches in; materialising is for the state save
   and the .idx file, the readers that truly need bytes.
   OCAML_SA_NO_INDEX_STREAM=1 materialises in partition_reuse,
   the same-binary A/B. *)
type index_output =
  | Index_bytes of bytes
  | Index_file of
      { ix_path : string;
        ix_off : int;
        ix_len : int;
        ix_patches : (int * string) list (* offset, 16-byte digest *) }

let index_length = function
  | Index_bytes b -> Bytes.length b
  | Index_file ix -> ix.ix_len

let index_write oc = function
  | Index_bytes b -> output_bytes oc b
  | Index_file ix ->
      let fd = Unix.openfile ix.ix_path [ Unix.O_RDONLY ] 0 in
      Fun.protect
        ~finally:(fun () -> Unix.close fd)
        (fun () ->
          ignore (Unix.lseek fd ix.ix_off Unix.SEEK_SET);
          let scratch = Bytes.create (256 * 1024) in
          let pos = ref 0 in
          let copy_to stop =
            while !pos < stop do
              let want = min (stop - !pos) (Bytes.length scratch) in
              let r =
                try Unix.read fd scratch 0 want
                with Unix.Unix_error (Unix.EINTR, _, _) -> -1
              in
              if r = 0 then
                failwith "ocaml-sa: shape state shrank while writing index";
              if r > 0 then begin
                output oc scratch 0 r;
                pos := !pos + r
              end
            done
          in
          List.iter
            (fun (off, digest) ->
              if off < !pos || off + String.length digest > ix.ix_len then
                failwith "ocaml-sa: index patch out of range";
              copy_to off;
              output_string oc digest;
              ignore
                (Unix.lseek fd
                   (ix.ix_off + off + String.length digest)
                   Unix.SEEK_SET);
              pos := off + String.length digest)
            ix.ix_patches;
          copy_to ix.ix_len)

let index_to_bytes = function
  | Index_bytes b -> b
  | Index_file ix ->
      let b = Bytes.create ix.ix_len in
      let fd = Unix.openfile ix.ix_path [ Unix.O_RDONLY ] 0 in
      Fun.protect
        ~finally:(fun () -> Unix.close fd)
        (fun () ->
          ignore (Unix.lseek fd ix.ix_off Unix.SEEK_SET);
          let rec fill got =
            if got < ix.ix_len then begin
              let r = Unix.read fd b got (ix.ix_len - got) in
              if r = 0 then
                failwith "ocaml-sa: shape state shrank while reading index";
              fill (got + r)
            end
          in
          fill 0);
      List.iter
        (fun (off, digest) ->
          Bytes.blit_string digest 0 b off (String.length digest))
        ix.ix_patches;
      b

let output_write_split_stream oc index o =
  let man = Buffer.create 1024 in
  let add_u32 v =
    let b = Bytes.create 4 in
    Bytes.set_int32_le b 0 (Int32.of_int v);
    Buffer.add_bytes man b
  in
  let add_u64 v =
    let b = Bytes.create 8 in
    Bytes.set_int64_le b 0 (Int64.of_int v);
    Buffer.add_bytes man b
  in
  add_u32 (List.length o.o_pieces);
  let pos = ref 0 in
  List.iter
    (function
      | Buf_piece b ->
          Buffer.add_char man '\000';
          add_u64 !pos;
          add_u64 (Buffer.length b);
          pos := !pos + Buffer.length b
      | Seg_slice (path, off, len) ->
          Buffer.add_char man '\001';
          add_u64 !pos;
          add_u64 len;
          add_u64 off;
          add_u32 (String.length path);
          Buffer.add_string man path;
          pos := !pos + len)
    o.o_pieces;
  Printf.fprintf oc "ocaml-sa-split-stream 2 %d %d %d\n"
    (index_length index) o.o_len (Buffer.length man);
  index_write oc index;
  Buffer.output_buffer oc man;
  flush oc;
  let fd = Unix.descr_of_out_channel oc in
  List.iter
    (function
      | Buf_piece b ->
          let bytes = Buffer.to_bytes b in
          write_all fd bytes 0 (Bytes.length bytes)
      | Seg_slice _ -> ())
    o.o_pieces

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
  summaries_hit : int;
  summaries_missed : int;
}

let stats_to_string s =
  Printf.sprintf
    "dce[%s]: %d -> %d lines, functions %d -> %d, consts %d -> %d, \
     externs %d -> %d, global slots %d of %d live, %d init chunks \
     removed, summaries %d hit / %d computed%s"
    (mode_to_string !current_mode) s.lines_before s.lines_after s.funcs_before s.funcs_after
    s.consts_before s.consts_after s.externs_before s.externs_after
    s.slots_live s.slots_total (List.length s.init_removed)
    s.summaries_hit s.summaries_missed
    (match s.warnings with
     | [] -> ""
     | ws -> "; warnings: " ^ String.concat "; " ws)

(* The binary is in every key, because a classifier that changed must
   not read summaries the old one wrote. The version beside it is for
   the summary shape itself.

   The identity is the ELF GNU build-id when the executable carries
   one: the linker hashes the linked output into that note, so it
   changes exactly when the classifier's code does, and reading it
   is a few hundred bytes at the head of the file. Hashing the whole
   16.5MB frontend with Digest.file cost about 0.044s of CPU on
   every build, which the splice accounting showed as nearly all of
   its 0.050s segments phase -- the state tables it was blamed on
   are a few milliseconds. A binary without a build-id (another
   platform, a linker that writes none) falls back to the full-file
   digest, so the key never gets weaker than it was, only slower.
   Stripping keeps the build-id and does not change classifier
   code, so a stripped copy rightly shares summaries. *)
let summary_version = "dce-summary-12"

let elf_build_id path =
  let fd = Unix.openfile path [ Unix.O_RDONLY ] 0 in
  Fun.protect
    ~finally:(fun () -> Unix.close fd)
    (fun () ->
      let read_at off len =
        let buf = Bytes.create len in
        ignore (Unix.lseek fd off Unix.SEEK_SET);
        let rec fill got =
          if got = len then buf
          else
            let n = Unix.read fd buf got (len - got) in
            if n = 0 then raise End_of_file else fill (got + n)
        in
        fill 0
      in
      let ehdr = read_at 0 64 in
      (* ELF64, little-endian, the only shape this frontend ships
         as; anything else answers None and the caller hashes. *)
      if Bytes.sub_string ehdr 0 4 <> "\x7fELF"
         || Bytes.get ehdr 4 <> '\x02'
         || Bytes.get ehdr 5 <> '\x01'
      then None
      else
        let phoff = Int64.to_int (Bytes.get_int64_le ehdr 32) in
        let phentsize = Bytes.get_uint16_le ehdr 54 in
        let phnum = Bytes.get_uint16_le ehdr 56 in
        if phoff <= 0 || phentsize < 56 || phnum <= 0 || phnum > 256
        then None
        else
          let phdrs = read_at phoff (phentsize * phnum) in
          let found = ref None in
          for i = 0 to phnum - 1 do
            if !found = None then begin
              let base = i * phentsize in
              (* PT_NOTE = 4 *)
              if Bytes.get_int32_le phdrs base = 4l then begin
                let off =
                  Int64.to_int (Bytes.get_int64_le phdrs (base + 8))
                in
                let filesz =
                  Int64.to_int (Bytes.get_int64_le phdrs (base + 32))
                in
                if off > 0 && filesz > 0 && filesz <= 65536 then begin
                  let notes = read_at off filesz in
                  let pos = ref 0 in
                  while !found = None && !pos + 12 <= filesz do
                    let namesz =
                      Int32.to_int (Bytes.get_int32_le notes !pos)
                    in
                    let descsz =
                      Int32.to_int (Bytes.get_int32_le notes (!pos + 4))
                    in
                    let ntype = Bytes.get_int32_le notes (!pos + 8) in
                    let name_at = !pos + 12 in
                    let desc_at = name_at + ((namesz + 3) land lnot 3) in
                    if namesz < 0 || descsz < 0
                       || desc_at + descsz > filesz
                    then pos := filesz
                    else begin
                      (* NT_GNU_BUILD_ID = 3, owner "GNU\0" *)
                      if ntype = 3l && namesz = 4
                         && Bytes.sub_string notes name_at 4 = "GNU\x00"
                         && descsz > 0
                      then
                        found :=
                          Some
                            ("buildid:"
                            ^ Digest.to_hex
                                (Bytes.sub_string notes desc_at descsz));
                      pos := desc_at + ((descsz + 3) land lnot 3)
                    end
                  done
                end
              end
            end
          done;
          !found)

let binary_digest =
  lazy
    (try
       match elf_build_id Sys.executable_name with
       | Some id -> id
       | None -> Digest.to_hex (Digest.file Sys.executable_name)
     with _ -> "nobin")

let cache_key parts =
  Digest.to_hex
    (Digest.string
       (String.concat "\n" (summary_version :: Lazy.force binary_digest :: parts)))

(* Reading a summary off a channel was the expensive way to do it:
   profiling the big target's 2394 summaries (89.9MB) put raw file
   reads at about 0.09-0.13s of CPU and Marshal's decode of the
   bytes at about 0.08, but [Marshal.from_channel] over an
   [open_in_bin] a file at 0.28 -- a channel buffer allocated and
   refilled in pieces for every one of a few thousand files, most
   of them a few tens of kilobytes. So the file is read whole with
   Unix into a buffer the fetch reuses across entries (Marshal
   copies what it keeps out of it), sized by fstat on the open
   descriptor, and decoded from the bytes. No existence check
   first: a stat per file to learn what the open would have said
   is a syscall spent on nothing. A short or torn file decodes as
   an exception and answers None, which is a miss and a recompute,
   exactly as a missing file is. *)
let cache_read buf dir name =
  try
    let fd = Unix.openfile (Filename.concat dir name) [ Unix.O_RDONLY ] 0 in
    Fun.protect
      ~finally:(fun () -> Unix.close fd)
      (fun () ->
        let size = (Unix.fstat fd).Unix.st_size in
        if size < Marshal.header_size then None
        else begin
          if Bytes.length !buf < size then buf := Bytes.create size;
          let rec fill off =
            if off < size then begin
              let r = Unix.read fd !buf off (size - off) in
              if r = 0 then failwith "short summary";
              fill (off + r)
            end
          in
          fill 0;
          (* The buffer is reused, so past [size] it still holds the
             previous summary's bytes, and a torn file would decode
             into a neighbour's facts if the decoder were allowed
             to read into them. The header says how long the value
             is; anything but exactly the file's size is a miss. *)
          if Marshal.header_size + Marshal.data_size !buf 0 <> size then
            None
          else Some (Marshal.from_bytes !buf 0)
        end)
  with _ -> None

let cache_write dir name v =
  let __t = if dce_subtiming then Sys.time () else 0. in
  (try
    let f = Filename.concat dir name in
    let tmp = Printf.sprintf "%s.tmp%d" f (Unix.getpid ()) in
    let oc = open_out_bin tmp in
    Marshal.to_channel oc v [];
    close_out oc;
    Sys.rename tmp f
  with _ -> ());
  if dce_subtiming then dce_sub.(12) <- dce_sub.(12) +. (Sys.time () -. __t)

let summary_hits = ref 0 and summary_misses = ref 0

(* Fetch one summary per entry: the cache where it can, forked workers
   for the misses when there is enough text to be worth forking for,
   and this process otherwise. A worker writes its summaries straight
   into the cache and the parent reads them back, so there is no
   second protocol to keep honest; a summary that still is not there
   afterwards is computed here, because a cache directory that
   cannot be written is a slow build, not a failed one. *)
(* OCAML_SA_DCE_PROFILE=path: SIGPROF sampling inside a summary
   worker, the same shape bin/main.ml uses for unit workers. The
   summary phases run in forked children, so no parent-side timer
   or stack ever saw inside them -- which is how ten seconds of
   worker CPU stood in the profiles as two tenths of parent CPU. *)
let dce_profile_samples : Printexc.raw_backtrace list ref = ref []
let dce_profile_start () =
  match Sys.getenv_opt "OCAML_SA_DCE_PROFILE" with
  | None | Some "" -> ()
  | Some path ->
      Printexc.record_backtrace true;
      Sys.set_signal Sys.sigprof
        (Sys.Signal_handle
           (fun _ ->
             dce_profile_samples :=
               Printexc.get_callstack 12 :: !dce_profile_samples));
      ignore
        (Unix.setitimer Unix.ITIMER_PROF
           { Unix.it_interval = 0.002; Unix.it_value = 0.002 });
      at_exit (fun () ->
          ignore
            (Unix.setitimer Unix.ITIMER_PROF
               { Unix.it_interval = 0.; Unix.it_value = 0. });
          if !dce_profile_samples <> [] then begin
            let oc =
              open_out_gen [ Open_append; Open_creat ] 0o644 path
            in
            List.iter
              (fun bt ->
                output_string oc "===\n";
                output_string oc (Printexc.raw_backtrace_to_string bt))
              !dce_profile_samples;
            close_out oc
          end)


(* A fragment's carry context: the edges its classification reads
   and the string its cache key spells them as. One spelling, asked
   by the pass itself with the program's tables and by the warmer
   below with a unit's own chain, because a warmer that spelled the
   context its own way would write summaries under keys nobody
   reads. Only init chunks carry edges, and most fragments have
   none; building a list of every item to discover that, a few
   thousand fragments at a time, was measurable in this phase. The
   context string is the same bytes the list version spelled, so
   summaries survive. *)
let classify_context p lookup =
  let edges = ref [] in
  let context = Buffer.create 64 in
  Array.iter
    (fun it ->
      if starts_with it.i_name "ocaml_init_" then begin
        let i, o = lookup it.i_name in
        if i <> None || o then begin
          edges := (it.i_name, (i, o)) :: !edges;
          if Buffer.length context > 0 then Buffer.add_char context ';';
          Printf.bprintf context "%s<%s>%b" it.i_name
            (Option.value i ~default:"-") o
        end
      end)
    p.p_items;
  (List.rev !edges, Buffer.contents context)

(* ---------- warming summaries while the units compile ----------

   The summary phases were the largest thing in the frontend that
   no profile could see. They fork, so the parent's CPU there is
   the cache read-back -- two tenths of a second on ococ -- while
   the workers spend about ten seconds of CPU between them and the
   build stands in the two phases for most of that, after every
   unit has finished and nothing else is left to overlap them
   with. A section's summaries do not need the program, though.
   The parse summary is the section's own text, and the
   classification adds only the carry chain, which the link builds
   one unit at a time: a reset, then that unit's init chunks in
   order, with segment functions transparent to the edge walk. So
   the chain a chunk sits in is known the moment its fragment is,
   and the driver warms the cache as fragments arrive instead of
   saving the whole bill for the end.

   Warming is a hint, never an authority, and that is what makes
   it safe to predict. Every summary lands under the content key
   the pass itself would compute -- the parse key is the section
   digest, the classify key adds the context spelled above from
   the parsed items, not from the prediction -- so a chain the
   prediction got wrong (a duplicate name, a chunk the program's
   walk links somewhere else) costs a summary nobody reads, and
   the pass then misses and computes the right one exactly as it
   did before this existed. Nothing here can make the output move;
   it can only make a cache hit arrive early. *)

(* The carry lookup one unit's chain spells: each chunk's
   predecessor inside the unit, and whether a successor reads its
   carry. A name the chain does not hold has no edges, which is
   what a segment or a stray init name gets from the program's
   walk too. *)
let chain_lookup inits =
  let tbl = Hashtbl.create 16 in
  let rec go prev = function
    | [] -> ()
    | name :: rest ->
        Hashtbl.replace tbl name (prev, rest <> []);
        go (Some name) rest
  in
  go None inits;
  fun name -> Option.value (Hashtbl.find_opt tbl name) ~default:(None, false)

let parse_key digest = "parse-" ^ cache_key [ "later"; digest ] ^ ".dce"
let classify_key digest context =
  "cls-"
  ^ cache_key
      [ digest; context; (if dead_spill_blk then "deadspill" else "nodeadspill") ]
  ^ ".dce"

(* The context a section will almost certainly spell, without
   parsing it: the init section holds the unit's chunks in chain
   order and nothing else, and no other section holds an init item.
   This only decides whether a fragment is worth queueing, so a
   section that surprises it costs a queue entry or a missed warm,
   never a wrong summary -- the warmer re-spells the context from
   the parsed items before it writes anything. *)
let predicted_context ~inits ~is_init =
  if not is_init then ""
  else
    let lookup = chain_lookup inits in
    inits
    |> List.filter_map (fun name ->
           if not (starts_with name "ocaml_init_") then None
           else
             let i, o = lookup name in
             if i = None && not o then None
             else
               Some
                 (Printf.sprintf "%s<%s>%b" name
                    (Option.value i ~default:"-") o))
    |> String.concat ";"

(* Sections are [(section, digest, is_init)]; presence reads meta
   only, warming forces a section only on a summary miss. *)
let summaries_present ~cache_dir ~inits sections =
  List.for_all
    (fun (sec, digest, is_init) ->
      section_length sec = 0
      || (Sys.file_exists (Filename.concat cache_dir (parse_key digest))
          && Sys.file_exists
               (Filename.concat cache_dir
                  (classify_key digest
                     (predicted_context ~inits ~is_init)))))
    sections

let warm_sections ~cache_dir ~inits sections =
  let lookup = chain_lookup inits in
  let read_buf = ref (Bytes.create 65536) in
  List.iter
    (fun (sec, digest, _is_init) ->
      if section_length sec > 0 then begin
        let text = section_force sec in
        let pkey = parse_key digest in
        let parsed =
          match cache_read read_buf cache_dir pkey with
          | Some v -> v
          | None ->
              let v = parse_fragment ~first:false text in
              cache_write cache_dir pkey v;
              v
        in
        let edges, context = classify_context parsed lookup in
        let ckey = classify_key digest context in
        if not (Sys.file_exists (Filename.concat cache_dir ckey)) then
          cache_write cache_dir ckey (classify_fragment text parsed ~edges)
      end)
    sections

let fetch ~cache_dir ~jobs entries =
  let n = Array.length entries in
  let out = Array.make n None in
  let misses = ref [] in
  let read_buf = ref (Bytes.create 65536) in
  Array.iteri
    (fun i (key, size, compute) ->
      match cache_dir with
      | Some dir -> (
          match cache_read read_buf dir key with
          | Some v -> out.(i) <- Some v; incr summary_hits
          | None -> misses := (i, key, size, compute) :: !misses)
      | None -> misses := (i, key, size, compute) :: !misses)
    entries;
  summary_misses := !summary_misses + List.length !misses;
  let total = List.fold_left (fun a (_, _, s, _) -> a + s) 0 !misses in
  (match cache_dir with
   | Some dir when jobs > 1 && List.length !misses > 1 && total >= 1_000_000 ->
       (* Longest first into the least loaded worker. Fragment sizes
          run from a vtable section of a few lines to a data module
          of hundreds of thousands, so round-robin would leave one
          worker holding the tail. *)
       let sorted =
         List.sort (fun (_, _, a, _) (_, _, b, _) -> compare b a) !misses
       in
       let groups = Array.make jobs ([], 0) in
       List.iter
         (fun ((_, _, size, _) as m) ->
           let best = ref 0 in
           for g = 1 to jobs - 1 do
             if snd groups.(g) < snd groups.(!best) then best := g
           done;
           let ms, load = groups.(!best) in
           groups.(!best) <- (m :: ms, load + size))
         sorted;
       flush stderr;
       let pids =
         Array.to_list groups
         |> List.filter_map (fun (ms, _) ->
                if ms = [] then None
                else
                  match Unix.fork () with
                  | 0 ->
                      (* No worker heap setting here, though the bundle
                         child and the unit workers both get one. A
                         summary worker inherits the parent's whole
                         heap and a looser major collector mostly lets
                         it grow: measured on ococ, space_overhead 1000
                         cut the major collections from seven to three,
                         moved the worker CPU by nothing anyone could
                         resolve, and took the build's peak RSS from
                         about 600MiB past 750. The summaries are the
                         cost, not the sweeping. *)
                      dce_profile_start ();
                      (try
                         let cpu0 = Sys.time () in
                         let maj0 = (Gc.quick_stat ()).Gc.major_collections in
                         List.iter
                           (fun (_, key, _, compute) ->
                             cache_write dir key (compute ()))
                           ms;
                         if dce_timing then
                           Printf.eprintf
                             "ocaml-sa: dce worker: %d summaries, %.2fs cpu, %d major collections\n"
                             (List.length ms) (Sys.time () -. cpu0)
                             ((Gc.quick_stat ()).Gc.major_collections - maj0);
                         dce_sub_report ();
                         exit 0
                       with exn ->
                         Printf.eprintf "ocaml-sa: dce worker: %s\n"
                           (Printexc.to_string exn);
                         exit 1)
                  | pid -> Some pid)
       in
       List.iter
         (fun pid ->
           let _, status = Unix.waitpid [] pid in
           match status with
           | Unix.WEXITED 0 -> ()
           | _ ->
               (* The worker said why on stderr. Its summaries are
                  recomputed below rather than trusted half-written,
                  and the build does not die for a cache. *)
               ())
         pids;
       List.iter
         (fun (i, key, _, _) ->
           match cache_read read_buf dir key with
           | Some v -> out.(i) <- Some v
           | None -> ())
         !misses
   | _ -> ());
  List.iter
    (fun (i, key, _, compute) ->
      if out.(i) = None then begin
        let v = compute () in
        Option.iter (fun dir -> cache_write dir key v) cache_dir;
        out.(i) <- Some v
      end)
    !misses;
  Array.map Option.get out

(* ---------- reachability, recomputed on every build ---------- *)

type gfunc = {
  g_frag : int;
  g_item : int;
  g_cls : classification option;
  g_fp : func_parse;
  (* The worklist pops millions of instructions and registers, and
     each one used to re-derive its function's classification and
     parse summary through two array indexes and an Option.get.
     They are per-function facts, so they ride on the record the
     worklist already holds. *)
  mutable g_live : bool;
  g_kept : bytes;
  g_needed : bytes;
  mutable g_pa_pure : bool array;
  mutable g_guards : bool;
  (* Hot table widths, for packed_get_w; 0 where the function has
     no classification and the worklist never asks. *)
  g_op_w : int;
  g_operands_w : int;
  g_load_w : int;
  g_byreg_start_w : int;
  g_byreg_w : int;
  g_refstart_w : int;
  g_refs_w : int;
}

let int_scratch = Bytes.create 20

let rec add_int_go n pos =
  Bytes.unsafe_set int_scratch pos (Char.unsafe_chr (48 + (n mod 10)));
  if n >= 10 then add_int_go (n / 10) (pos - 1) else pos

let add_int_buf buf n =
  let first = add_int_go (abs n) 19 in
  if n < 0 then Buffer.add_char buf '-';
  Buffer.add_subbytes buf int_scratch first (20 - first)
let mir = ref (Array.make (6 * 256) 0)
let shadow_rewrites text p it g =
  if not (shadow_shrink_on ()) then [||]
  else
    match g.g_cls with
    | None -> [||]
    | Some c ->
        let n = Bytes.length g.g_kept in
        let span_starts a b pat = span_starts text a b pat in
        let dig_v = ref (-1) and dig_e = ref 0 in
        let rec digits_go i b v =
          if
            i < b
            && String.unsafe_get text i >= '0'
            && String.unsafe_get text i <= '9'
          then
            digits_go (i + 1) b
              ((v * 10) + Char.code (String.unsafe_get text i) - 48)
          else begin
            dig_v := v;
            dig_e := i
          end
        in
        let digits a b =
          (* An integer at [a] in [dig_v], -1 when there is not
             one, and where it ends in [dig_e]. *)
          if
            a < b
            && String.unsafe_get text a >= '0'
            && String.unsafe_get text a <= '9'
          then digits_go a b 0
          else begin
            dig_v := -1;
            dig_e := a
          end
        in
        let push = ref None and state_load = ref (-1) in
        let top = ref None in
        (* The prologue sits at the head of the body in every
           printer: entry label, argument buffer, state load,
           push, then the invariants, whose shadow top comes
           before any constant. Main puts the bootstrap and the
           bounce buffer first and still lands inside this
           window. A push past it is a shape this pass has not
           audited, and the frame stays whole. *)
        for b = 0 to min n 16 - 1 do
          if Bytes.unsafe_get g.g_kept b <> '\x00' then begin
            let a, z = line_range text p (it.i_head + 1 + b) in
            if span_starts a z "    v_sh" then begin
              let st_pat =
                "    v_sh = call @ocaml_gc_shadow_push_st(v_shs, "
              in
              let plain_pat = "    v_sh = call @ocaml_gc_shadow_push(" in
              if span_starts a z st_pat then begin
                digits (a + String.length st_pat) z;
                if !dig_v >= 0 && !dig_e + 1 = z && text.[!dig_e] = ')' then
                  push := Some (b, !dig_v, a, a + String.length st_pat, !dig_e, z, true)
              end
              else if span_starts a z plain_pat then begin
                digits (a + String.length plain_pat) z;
                if !dig_v >= 0 && !dig_e + 1 = z && text.[!dig_e] = ')' then
                  push := Some (b, !dig_v, a, a + String.length plain_pat, !dig_e, z, false)
              end
              else if span_starts a z "    v_shs = load " then
                state_load := b
              else if
                span_starts a z "    v_sht = add v_sh, "
              then begin
                let pat = "    v_sht = add v_sh, " in
                digits (a + String.length pat) z;
                if !dig_v >= 0 && !dig_e = z then
                  top := Some (b, !dig_v, a, a + String.length pat, z)
              end
            end
          end
        done;
        match !push with
        | None -> [||]
        | Some (push_b, size, push_pa, push_pb, push_e, push_z, is_st) ->
            if
              (match !top with
               | Some (_, bytes, _, _, _) -> bytes <> 8 * size
               | None -> false)
              || size = 0
            then [||]
            else begin
              let present = Bytes.make size '\x00' in
              let ok = ref true in
              (* One scan of the kept and class bytes, into the
                 flat buffers above. This was two scans, on the
                 grounds that holding a tuple and a finished
                 string a mirror was most of what the shrink
                 added to emission -- but reloads have since
                 joined mirrors here, some 1.4M kept lines
                 between them on ococ 0.1.181, and the second
                 scan re-read every one, searched each reload's
                 line for its pattern again and cut its prefix
                 out of the text a second time, the first copy
                 having been thrown away unread. Flat integers
                 are not the tuple the old comment refused: a
                 rewrite still carries only what printing it
                 needs, and the prefix is a span of the original
                 line rather than a string. *)
              let nmir = ref 0 in
              let () =
                (* Mirrors and reloads in one scan, because they
                   name the same slots and a renumbering that
                   moved one without the other would have the
                   reload reading a neighbour's value. A slot
                   only a reload names still counts as present:
                   the mirror walk should have kept its mirror,
                   and if some other pass deleted it the frame
                   must not shrink the slot away underneath the
                   load. *)
                let record b slot pa pb e z =
                  if 6 * (!nmir + 1) > Array.length !mir then begin
                    let bigger = Array.make (2 * Array.length !mir) 0 in
                    Array.blit !mir 0 bigger 0 (6 * !nmir);
                    mir := bigger
                  end;
                  let o = 6 * !nmir in
                  !mir.(o) <- b;
                  !mir.(o + 1) <- slot;
                  !mir.(o + 2) <- pa;
                  !mir.(o + 3) <- pb;
                  !mir.(o + 4) <- e;
                  !mir.(o + 5) <- z;
                  incr nmir;
                  Bytes.unsafe_set present slot '\x01'
                in
                for b = 0 to n - 1 do
                  let tag = Char.code (Bytes.unsafe_get c.c_blob b) in
                  if
                    Bytes.unsafe_get g.g_kept b <> '\x00'
                    && (tag = cls_shadow || tag = cls_reload
                        || tag = cls_clear)
                  then begin
                    let li = it.i_head + 1 + b in
                    let a = packed_get p.p_off li in
                    let z =
                      if li + 1 < p.p_nlines then packed_get p.p_off (li + 1) - 1
                      else if p.p_ends_nl then String.length text - 1
                      else String.length text
                    in
                    if tag = cls_shadow || tag = cls_clear then begin
                      let pat = "    store v_sh+" in
                      if not (span_starts a z pat) then ok := false
                      else begin
                        digits (a + String.length pat) z;
                        if
                          !dig_v < 0 || !dig_v mod 8 <> 0
                          || !dig_v / 8 >= size || !dig_e >= z
                          || String.unsafe_get text !dig_e <> ','
                        then ok := false
                        else
                          record b (!dig_v / 8) a
                            (a + String.length pat) !dig_e z
                      end
                    end
                    else begin
                      let pat = " = load v_sh+" in
                      let rec find i =
                        if i + String.length pat > z then -1
                        else if
                          String.unsafe_get text i = ' '
                          && span_starts i z pat
                        then i
                        else find (i + 1)
                      in
                      let i = find a in
                      if i < 0 then ok := false
                      else begin
                        let d = i + String.length pat in
                        digits d z;
                        (* The offset ends the line now that the
                           default i64 width goes unspelled;
                           recorded text still puts a space and
                           the width after it. Either ending is
                           the reload this scan knows. *)
                        if
                          !dig_v < 0 || !dig_v mod 8 <> 0
                          || !dig_v / 8 >= size || !dig_e > z
                          || (!dig_e < z
                              && String.unsafe_get text !dig_e <> ' ')
                        then ok := false
                        else record b (!dig_v / 8) a d !dig_e z
                      end
                    end
                  end
                done
              in
              if not !ok then [||]
              else begin
                let mapping = Array.make size (-1) in
                let next = ref 0 in
                (* Reuse, when the classifier coloured this frame
                   and the colouring covers every slot that
                   survived. The worklist only deleted mirrors
                   since the colouring, so the survivors are a
                   subset of its nodes and their colours still
                   keep interfering slots apart; the colours that
                   remain get recompacted, because a colour whose
                   slots all died would otherwise leave a hole in
                   the frame. A surviving slot the table does not
                   cover -- an empty table, a zero entry -- turns
                   the whole frame back to compaction alone. The
                   licence and the pricing live with the walk that
                   coloured it. *)
                let coloured =
                  if not (shadow_reuse_on ()) then false
                  else begin
                    let off = c.c_shadow_off in
                    let w = packed_width c.c_blob off in
                    let len = (Bytes.length c.c_blob - off - 1) / w in
                    let ok = ref (len > 0) and top_c = ref 0 in
                    for slot = 0 to size - 1 do
                      if Bytes.unsafe_get present slot <> '\x00' then
                        if slot >= len then ok := false
                        else begin
                          let col = packed_get_w c.c_blob off w slot in
                          if col = 0 then ok := false
                          else if col > !top_c then top_c := col
                        end
                    done;
                    if not !ok then false
                    else begin
                      let colour_map = Array.make (!top_c + 1) (-1) in
                      for slot = 0 to size - 1 do
                        if Bytes.unsafe_get present slot <> '\x00' then
                          colour_map.(packed_get_w c.c_blob off w slot) <-
                            0
                      done;
                      for col = 1 to !top_c do
                        if colour_map.(col) = 0 then begin
                          colour_map.(col) <- !next;
                          incr next
                        end
                      done;
                      for slot = 0 to size - 1 do
                        if Bytes.unsafe_get present slot <> '\x00' then
                          mapping.(slot) <-
                            colour_map.(packed_get_w c.c_blob off w slot)
                      done;
                      true
                    end
                  end
                in
                if not coloured then
                  for slot = 0 to size - 1 do
                    if Bytes.unsafe_get present slot <> '\x00' then begin
                      mapping.(slot) <- !next;
                      incr next
                    end
                  done;
                (* The Stack_overflow check the printer wrote right
                   after the push, when it is exactly that shape and
                   all its lines survived. Two spellings: the older
                   private return behind L_SH_RET, and the shared
                   exit, where the branch names L_XR directly and
                   the check is two lines shorter. [check_span]
                   counts the lines from the branch through
                   L_SH_GO in whichever spelling stands, so the
                   rewrites below delete and hang zeroing by span
                   rather than by the older shape's offsets. The
                   leaf entry deletes it with the frame, the
                   outlined entry hangs its zeroing on its tail,
                   and neither may guess at a check some other
                   shape wrote. *)
                let line_is b pat =
                  let a, z = line_range text p (it.i_head + 1 + b) in
                  z - a = String.length pat && span_starts a z pat
                in
                let kept b =
                  b < n && Bytes.unsafe_get g.g_kept b <> '\x00'
                in
                let check_span =
                  if
                    is_st && kept (push_b + 1) && kept (push_b + 2)
                    && line_is (push_b + 1) "    br v_sh -> L_SH_GO, L_XR"
                    && line_is (push_b + 2) "L_SH_GO:"
                  then 2
                  else if
                    is_st && kept (push_b + 1) && kept (push_b + 2)
                    && kept (push_b + 3) && kept (push_b + 4)
                    && line_is (push_b + 1)
                         "    br v_sh -> L_SH_GO, L_SH_RET"
                    && line_is (push_b + 2) "L_SH_RET:"
                    && line_is (push_b + 3) "    return 1"
                    && line_is (push_b + 4) "L_SH_GO:"
                  then 4
                  else 0
                in
                let check_ok = check_span > 0 in
                (* The outlined entry, when this frame earns one:
                   the helper takes the check segment, the zeroing
                   stays here, and the size rule has to afford the
                   zeroing lines past the call it replaces. *)
                let outline =
                  shadow_outline_on () && check_ok && !state_load >= 0
                  && !next > 0 && !next <= shadow_outline_max
                  && n + !next + 2 <= 2000
                in
                (* The leaf entry: no mirror survived, a top is
                   still named, and the whole prologue past the
                   state load is the one load that names it. *)
                let leaf =
                  shadow_leaf_on () && check_ok && !state_load >= 0
                  && !next = 0
                  &&
                  match !top with
                  | Some (top_b, _, _, _, _) ->
                      Bytes.unsafe_get g.g_kept top_b <> '\x00'
                  | None -> false
                in
                (* The inlined entry, when this frame earns one and
                   neither slimmer entry took it. [extra] is what
                   it adds past the line it replaces, which is
                   what the size rule has to afford. *)
                let extra = if !next = 0 then 0 else 10 + !next in
                let inline =
                  (not outline) && (not leaf) && shadow_inline_on () && is_st
                  && !state_load >= 0
                  && !next <= shadow_inline_max
                  && n + extra + 2 <= 2000
                in
                (* Compacted slots the straight-line prologue
                   mirrors before the first label, branch, return,
                   call or trapping division: their zero store is
                   overwritten before any safepoint (see
                   shadow_zero_elide above). *)
                let zero_elided =
                  let elided = Bytes.make !next '\x00' in
                  if shadow_zero_elide_on () && (outline || inline) then begin
                    let b = ref (push_b + 1 + check_span) in
                    let stop = ref false in
                    while (not !stop) && !b < n do
                      if Bytes.unsafe_get g.g_kept !b = '\x00' then
                        incr b
                      else begin
                        let a, z =
                          line_range text p (it.i_head + 1 + !b)
                        in
                        let starts pat = span_starts a z pat in
                        let contains pat =
                          let lp = String.length pat in
                          let rec go i =
                            i + lp <= z
                            && (span_starts i z pat || go (i + 1))
                          in
                          go a
                        in
                        if
                          (z > a && String.unsafe_get text (z - 1) = ':')
                          || starts "    br " || starts "    jmp "
                          || starts "    return" || starts "    call "
                          || contains " call " || contains " = div "
                          || contains " = rem "
                        then stop := true
                        else begin
                          if starts "    store v_sh+" then begin
                            digits (a + 15) z;
                            if
                              !dig_v >= 0 && !dig_v mod 8 = 0
                              && !dig_v / 8 < size
                            then begin
                              let c = mapping.(!dig_v / 8) in
                              if c >= 0 && c < !next then
                                Bytes.unsafe_set elided c '\x01'
                            end
                          end;
                          incr b
                        end
                      end
                    done
                  end;
                  elided
                in
                let zero_kept =
                  let k = ref 0 in
                  for slot = 0 to !next - 1 do
                    if Bytes.unsafe_get zero_elided slot = '\x00' then
                      incr k
                  done;
                  !k
                in
                let zero_stores () =
                  let b = Buffer.create 256 in
                  for slot = 0 to !next - 1 do
                    if Bytes.unsafe_get zero_elided slot = '\x00' then begin
                      Buffer.add_string b "    store v_sh+";
                      add_int_buf b (8 * slot);
                      Buffer.add_string b ", 0\n"
                    end
                  done;
                  Buffer.contents b
                in
                let inline_text () =
                  if !next = 0 then
                    ("    v_sh = load v_shs+40\n", 1)
                  else begin
                    let b = Buffer.create 512 in
                    Buffer.add_string b
                      "    v_sh = load v_shs+40\n    v_shn = add v_sh, ";
                    add_int_buf b (8 * !next);
                    Buffer.add_string b
                      "\n    v_she = load v_shs+48\n    v_sho = sgt v_shn, v_she\n    br v_sho -> L_SH_OVER, L_SH_OK\nL_SH_OVER:\n    v_sh = call @ocaml_gc_shadow_push_st(v_shs, ";
                    add_int_buf b !next;
                    Buffer.add_string b
                      ")\n    jmp L_SH_DONE\nL_SH_OK:\n    store v_shs+40, v_shn\n";
                    Buffer.add_string b (zero_stores ());
                    Buffer.add_string b "L_SH_DONE:\n";
                    (Buffer.contents b, 11 + zero_kept)
                  end
                in
                if leaf then begin
                  (* The push and its check go, and the top line
                     becomes the load that names the top. The push
                     names no call in the index any more, for the
                     reason a deleted push never did. *)
                  match !top with
                  | Some (top_b, _, _, _, _) ->
                      let a =
                        Array.of_list
                          ((top_b, false,
                            `Text ("    v_sht = load v_shs+40\n", 1))
                           :: List.init (1 + check_span) (fun i ->
                                  (push_b + i, false, `Delete)))
                      in
                      Array.sort (fun (x, _, _) (y, _, _) -> compare x y) a;
                      a
                  | None -> [||]
                end
                else if !next = size && not inline && not outline then [||]
                else if !next = 0 && !top = None then begin
                  (* The Stack_overflow check goes with the frame,
                     and only when it is exactly the shape above. *)
                  let check =
                    if check_ok then
                      List.init check_span (fun i -> push_b + 1 + i)
                    else []
                  in
                  let rs =
                    ref
                      ((push_b, false, `Delete)
                      :: List.map (fun b -> (b, false, `Delete)) check)
                  in
                  (* The body names the collector state [v_shs]
                     itself (the frontend's vgc rename), so the
                     prologue load is the body's load too: keep it
                     when a kept line past the prologue still names
                     [v_shs], delete it only when nothing does.
                     The scan stops at the first naming line, which
                     in a collecting body is its first allocation. *)
                  let body_names_state =
                    let found = ref false and b = ref 0 in
                    while not !found && !b < n do
                      if
                        !b <> !state_load && !b <> push_b
                        && Bytes.unsafe_get g.g_kept !b <> '\x00'
                      then begin
                        let a, z =
                          line_range text p (it.i_head + 1 + !b)
                        in
                        let rec scan i =
                          i + 5 <= z
                          && ((span_starts i z "v_shs"
                               && (i = a
                                   || not
                                        (let c = text.[i - 1] in
                                         (c >= 'a' && c <= 'z')
                                         || (c >= 'A' && c <= 'Z')
                                         || (c >= '0' && c <= '9')
                                         || c = '_'))
                               && (i + 5 = z
                                   || not
                                        (let c = text.[i + 5] in
                                         (c >= 'a' && c <= 'z')
                                         || (c >= 'A' && c <= 'Z')
                                         || (c >= '0' && c <= '9')
                                         || c = '_')))
                              || scan (i + 1))
                        in
                        if scan a then found := true
                      end;
                      incr b
                    done;
                    !found
                  in
                  if !state_load >= 0 && not body_names_state then
                    rs := (!state_load, false, `Delete) :: !rs;
                  let a = Array.of_list !rs in
                  Array.sort
                    (fun (x, _, _) (y, _, _) -> compare x y)
                    a;
                  a
                end
                else begin
                  (* The mirrors are already in line order and the
                     prologue contributes at most two lines, so the
                     rewrites merge rather than sort: a list consed
                     backwards, an array of it and a sort a
                     function were a visible slice of emission for
                     an order the scan had in hand. *)
                  (* The helper-zeroing flip: enough kept zero
                     stores and the width goes positive, the
                     memset inside the push does the zeroing and
                     the stores below go whole. *)
                  let zero_helper =
                    outline && shadow_zero_helper_min > 0
                    && zero_kept >= shadow_zero_helper_min
                  in
                  let push_rw =
                    if inline then
                      (* References follow the shape: the overflow
                         branch still calls the push, a frame of no
                         slots calls nothing. *)
                      (push_b, !next > 0, `Text (inline_text ()))
                    else if outline && not zero_helper then
                      (* The negative width is the helper's
                         bump-without-zeroing contract; the zeroing
                         rides the check's tail below, past the
                         branch that keeps a failed push's zero out
                         of the store addresses. *)
                      ( push_b, true,
                        `Pieces (push_pa, push_pb, - !next, push_e, push_z) )
                    else
                      ( push_b, true,
                        `Pieces (push_pa, push_pb, !next, push_e, push_z) )
                  in
                  let go_rw =
                    if outline && not zero_helper then
                      [ ( push_b + check_span, false,
                          `Text ("L_SH_GO:\n" ^ zero_stores (), 1 + zero_kept) )
                      ]
                    else []
                  in
                  (* A frame that kept its width keeps its top and
                     its mirrors exactly as written -- the
                     colouring may have permuted slots it did not
                     narrow, and the original numbering is as
                     correct as the permutation. The outlined
                     zeroing is not the frame's width, so it lands
                     either way. *)
                  if !next = size then Array.of_list (push_rw :: go_rw)
                  else begin
                    let prologue =
                      let top_rw =
                        match !top with
                        | Some (top_b, _, pa, pb, z) ->
                            [ ( top_b, false,
                                `Pieces (pa, pb, 8 * !next, z, z) ) ]
                        | None -> []
                      in
                      List.sort
                        (fun (x, _, _) (y, _, _) -> compare x y)
                        (push_rw :: (go_rw @ top_rw))
                    in
                    let moved = ref 0 in
                    for i = 0 to !nmir - 1 do
                      let slot = !mir.(6 * i + 1) in
                      if mapping.(slot) <> slot then incr moved
                    done;
                    let a =
                      Array.make (List.length prologue + !moved) push_rw
                    in
                    let w = ref 0 and pending = ref prologue in
                    let put rw =
                      a.(!w) <- rw;
                      incr w
                    in
                    for i = 0 to !nmir - 1 do
                      let o = 6 * i in
                      let slot = !mir.(o + 1) in
                      if mapping.(slot) <> slot then begin
                        while
                          match !pending with
                          | (b, _, _) :: _ -> b < !mir.(o)
                          | [] -> false
                        do
                          match !pending with
                          | rw :: rest ->
                              put rw;
                              pending := rest
                          | [] -> ()
                        done;
                        put
                          ( !mir.(o), false,
                            `Pieces
                              ( !mir.(o + 2), !mir.(o + 3),
                                8 * mapping.(slot), !mir.(o + 4),
                                !mir.(o + 5) ) )
                      end
                    done;
                    List.iter put !pending;
                    a
                  end
                end
              end
            end

(* ---------- the partition, handed to the splitter ----------

   Streamed to the splitter, the index used to be item-shaped text
   (version 3): 77k lines, 11.65MB on the big target, which Python
   then split, int-parsed and partitioned -- load_index, partition
   and the chunk identities were about 0.9s of CPU on an edit, the
   largest single slice left in the splitter, for facts this pass
   already holds in tables. So when the caller streams and spells
   the chunk budgets, the partition happens here, where the tables
   are, and the index is chunk-shaped binary (version 4): a chunk
   directory the splitter reads whole (326 records), name and span
   lists it only opens for a stale chunk or the manifest, and each
   chunk's content digest composed below. The splitter's remaining
   work on an edit is comparing 326 stamps and writing the one
   chunk that moved.

   The partition is scripts/split_units.py's, rule for rule: units
   own their init chunks and what they reach through vtables, first
   unit to reach a shared function keeps it (the note says so),
   orphans go to Ocaml_sa_shared, the runtime chunk is the
   hand-written functions plus segments plus main, and size cuts a
   unit into parts. The Python partition stays as the file path's
   and the text fallback's, and the two are held to each other by
   the chunk bytes: a streamed build and a kept-.sa build of the
   same program must cut identical chunks under identical stamps
   (test/chunk_identity.py, and the ococ readings). Anything this
   partition cannot spell exactly -- a duplicate name, a vtable
   naming no function, a call to neither function nor extern, no
   main -- raises [Partition_fallback] and no index travels, so the
   splitter reads the text and dies or succeeds exactly as it did
   before this section existed. Loud and slow beats fast and
   almost.

   Everything here runs on the program's integer ids, the ones the
   worklist already resolved references to: emit collects a kept
   function's calls and const references as ids, not names, so the
   partition hashes a name only where a name is the fact (a unit
   spelled in an init chunk's name, a vtable target, the duplicate
   check). A first version spelled names through hash tables the
   way Python does and cost 0.7s of CPU doing it, most of the win
   handed back.

   A chunk's content digest is the MD5 of the identity lines the
   splitter used to join and sha256 itself: chunk name, preamble,
   extern heads, foreign declarations, const heads and the kept
   digests, counts framing each section (chunk_identity in
   split_units.py spells the list; the two must move together).
   MD5 because that is the digest this pass already composes kept
   identities from, and the splitter wraps it with the stamp inputs
   only it knows -- backend identity, SA_* variables -- under
   sha256, so the stamp still names everything it named. *)

type emitted = {
  e_kind : kind;
  e_id : int; (* index into the program's func/const/extern table *)
  e_name : string;
  e_order : int;
  e_start : int;
  e_head_start : int;
  e_head_end : int;
  e_end : int;
  e_nbody : int;
  e_nlines : int;
  e_calls : int list;
    (* Encoded as the worklist resolved them: a function id, or
       [-extern_id - 2], or -1 for neither, which the partition
       refuses. Order is not kept: sets and validation are the
       only readers. *)
  e_amps : int list;
    (* Const ids, first-occurrence order: the owner walk's stack
       discipline, and with it the shared-function notes, depends
       on it. Address-of-local names never reach here. *)
  e_vt : string option;
  e_digest : string;
}

exception Partition_fallback

let partition_index ~budget_lines ~budget_funcs ~out ~preamble_end ~nfuncs
    ~nconsts ~nexterns ~func_id items =
  let fail () = raise Partition_fallback in
  if Buffer.length out >= 0x40000000 then fail ();
  let func_items = Array.make nfuncs None in
  let const_items = Array.make nconsts None in
  let extern_items = Array.make nexterns None in
  let seen_names = Hashtbl.create 4096 in
  let main_item = ref None in
  let live_funcs = ref 0 in
  let live_extern_ids = ref [] in
  Array.iter
    (fun e ->
      if Hashtbl.mem seen_names e.e_name then fail ();
      Hashtbl.add seen_names e.e_name ();
      match e.e_kind with
      | Func ->
          if e.e_id < 0 || e.e_id >= nfuncs || func_items.(e.e_id) <> None
          then fail ();
          func_items.(e.e_id) <- Some e;
          incr live_funcs;
          if e.e_name = "main" then main_item := Some e
      | Const ->
          if e.e_id < 0 || e.e_id >= nconsts || const_items.(e.e_id) <> None
          then fail ();
          const_items.(e.e_id) <- Some e
      | Extern ->
          if e.e_id < 0 || e.e_id >= nexterns || extern_items.(e.e_id) <> None
          then fail ();
          extern_items.(e.e_id) <- Some e;
          live_extern_ids := e.e_id :: !live_extern_ids
      | Unknown -> fail ())
    items;
  let main_item =
    match !main_item with Some e -> e | None -> fail ()
  in
  let live_extern_ids = List.rev !live_extern_ids in
  let func_item id =
    match func_items.(id) with Some e -> e | None -> fail ()
  in
  (* Vtable targets as function ids, and each function's const
     references filtered to consts this program actually emitted:
     an &name is a const reference only then, the splitter's rule.
     A call must name an emitted function or extern; the splitter
     dies on one that does not, so here it falls back to the path
     that dies. *)
  let vt_target = Array.make nconsts (-1) in
  let func_emitted = ref [] in
  Array.iter
    (fun e ->
      match e.e_kind with
      | Func -> func_emitted := e :: !func_emitted
      | Const -> (
          match e.e_vt with
          | Some target -> (
              match Hashtbl.find_opt func_id target with
              | Some id -> vt_target.(e.e_id) <- id
              | None -> fail ())
          | None -> ())
      | _ -> ())
    items;
  Array.iter
    (fun id -> if id >= 0 && func_items.(id) = None then fail ())
    vt_target;
  let amps_of = Array.make nfuncs [] in
  List.iter
    (fun e ->
      amps_of.(e.e_id) <-
        List.filter
          (fun cid -> cid >= 0 && cid < nconsts && const_items.(cid) <> None)
          e.e_amps;
      List.iter
        (fun c ->
          if c >= 0 then begin
            if c >= nfuncs || func_items.(c) = None then fail ()
          end
          else if c < -1 then begin
            let xid = -c - 2 in
            if xid >= nexterns || extern_items.(xid) = None then fail ()
          end
          else fail ())
        e.e_calls)
    !func_emitted;
  dce_mark "partition-tables";
  let is_digits s =
    let n = String.length s in
    let rec go i = i = n || (s.[i] >= '0' && s.[i] <= '9' && go (i + 1)) in
    n > 0 && go 0
  in
  let is_segment_name n =
    starts_with n "ocaml_init_segment_"
    && is_digits (String.sub n 19 (String.length n - 19))
  in
  let init_unit name =
    if not (starts_with name "ocaml_init_") then None
    else
      let rest = String.sub name 11 (String.length name - 11) in
      match String.rindex_opt rest '_' with
      | None -> None
      | Some i ->
          let unit = String.sub rest 0 i in
          let digits =
            String.sub rest (i + 1) (String.length rest - i - 1)
          in
          if unit = "" || not (is_digits digits) then None else Some unit
  in
  (* One pass for the name-shape classes. Lists come out reversed
     and are reversed where order is a fact. *)
  let segments = ref [] in
  let inits = ref [] in
  let hand = ref [] in
  let fn_funcs = ref [] in
  Array.iter
    (fun e ->
      if e.e_kind = Func then begin
        if is_segment_name e.e_name then segments := e :: !segments
        else if init_unit e.e_name <> None then inits := e :: !inits
        else if starts_with e.e_name "ocaml_fn_" then
          fn_funcs := e :: !fn_funcs
        else if
          (not (starts_with e.e_name "ocaml_init_")) && e.e_name <> "main"
        then hand := e :: !hand
      end)
    items;
  let segments = List.rev !segments in
  let inits = List.rev !inits in
  let hand = List.rev !hand @ segments in
  let fn_funcs = List.rev !fn_funcs in
  (* Units in first-init order, each with its init ids as a stack:
     consed in program order, so the head is the last init, which
     is the splitter's list-and-pop order exactly. *)
  let unit_index = Hashtbl.create 256 in
  let unit_names = ref [] in
  let inits_of = ref [] in
  List.iter
    (fun e ->
      let unit = Option.get (init_unit e.e_name) in
      match Hashtbl.find_opt unit_index unit with
      | Some ui ->
          let arr = Array.of_list !inits_of in
          arr.(ui) <- e.e_id :: arr.(ui);
          inits_of := Array.to_list arr
      | None ->
          Hashtbl.add unit_index unit (List.length !unit_names);
          unit_names := unit :: !unit_names;
          inits_of := !inits_of @ [ [ e.e_id ] ])
    inits;
  let unit_names = Array.of_list (List.rev !unit_names) in
  let inits_of = Array.of_list !inits_of in
  let owner = Array.make nfuncs (-1) in
  let notes = ref [] in
  Array.iteri
    (fun ui stack0 ->
      let stack = ref stack0 in
      while !stack <> [] do
        let fid = List.hd !stack in
        stack := List.tl !stack;
        if owner.(fid) >= 0 then begin
          if owner.(fid) <> ui then
            notes :=
              Printf.sprintf
                "%s is reachable from %s and %s; it stays in %s and \
                 the other unit names it through an extern vtable"
                (func_item fid).e_name unit_names.(owner.(fid))
                unit_names.(ui) unit_names.(owner.(fid))
              :: !notes
        end
        else begin
          owner.(fid) <- ui;
          List.iter
            (fun cid ->
              let target = vt_target.(cid) in
              if
                target >= 0
                && starts_with (func_item target).e_name "ocaml_fn_"
              then stack := target :: !stack)
            amps_of.(fid)
        end
      done)
    inits_of;
  let orphans = List.filter (fun e -> owner.(e.e_id) < 0) fn_funcs in
  let unit_names, n_units =
    if orphans = [] then (unit_names, Array.length unit_names)
    else begin
      let ui = Array.length unit_names in
      List.iter (fun e -> owner.(e.e_id) <- ui) orphans;
      notes :=
        Printf.sprintf
          "%d generated functions are not reachable from any init chunk; \
           they went into Ocaml_sa_shared (%s)"
          (List.length orphans)
          (String.concat ", "
             (List.filteri (fun i _ -> i < 5)
                (List.sort String.compare
                   (List.map (fun e -> e.e_name) orphans))))
        :: !notes;
      (Array.append unit_names [| "Ocaml_sa_shared" |], ui + 1)
    end
  in
  let notes = List.rev !notes in
  dce_mark "partition-owner";
  let owned = Array.make n_units [] in
  Array.iter
    (fun e ->
      if e.e_kind = Func && owner.(e.e_id) >= 0 then
        owned.(owner.(e.e_id)) <- e :: owned.(owner.(e.e_id)))
    items;
  (* Every live function placed exactly once, or no index: the
     runtime chunk takes the hand-written ones, segments and main,
     units take the owned, and the two sets are disjoint by name
     shape. *)
  let placed = Array.make nfuncs false in
  let placed_count = ref 0 in
  let raw_chunks = ref [] in
  let add_chunk name unit runtime chunk_funcs =
    List.iter
      (fun e ->
        if placed.(e.e_id) then fail ();
        placed.(e.e_id) <- true;
        incr placed_count)
      chunk_funcs;
    raw_chunks := (name, unit, runtime, chunk_funcs) :: !raw_chunks
  in
  add_chunk "runtime" None true (hand @ [ main_item ]);
  Array.iteri
    (fun ui unit ->
      let owned = List.rev owned.(ui) in
      let parts = ref [] in
      let cur = ref [] and cur_len = ref 0 and cur_lines = ref 0 in
      List.iter
        (fun e ->
          if
            !cur <> []
            && (!cur_lines + (1 + e.e_nbody) > budget_lines
               || !cur_len >= budget_funcs)
          then begin
            parts := List.rev !cur :: !parts;
            cur := [];
            cur_len := 0;
            cur_lines := 0
          end;
          cur := e :: !cur;
          incr cur_len;
          cur_lines := !cur_lines + (1 + e.e_nbody))
        owned;
      if !cur <> [] then parts := List.rev !cur :: !parts;
      let parts = List.rev !parts in
      List.iteri
        (fun i part ->
          let name =
            if List.length parts = 1 then unit
            else Printf.sprintf "%s.part%d" unit (i + 1)
          in
          add_chunk name (Some unit) false part)
        parts)
    unit_names;
  if !placed_count <> !live_funcs then fail ();
  let raw_chunks = List.rev !raw_chunks in
  dce_mark "partition-chunks";
  let preamble_lines =
    if preamble_end = 0 then []
    else
      let text = Buffer.sub out 0 preamble_end in
      let lines = String.split_on_char '\n' text in
      match List.rev lines with
      | "" :: rest -> List.rev rest
      | _ -> lines
  in
  let head_of e = Buffer.sub out e.e_head_start (e.e_head_end - e.e_head_start) in
  (* Heads repeat across chunks -- a wanted const is placed in
     every chunk that references it -- so each distinct head is
     cut out of the output buffer once and the string reused. *)
  let const_heads = Array.make nconsts None in
  let extern_heads = Array.make nexterns None in
  let foreign_decls = Array.make nfuncs None in
  let cached cache e =
    match cache.(e.e_id) with
    | Some s -> s
    | None ->
        let s = head_of e in
        cache.(e.e_id) <- Some s;
        s
  in
  let preamble_segment =
    let b = Buffer.create 1024 in
    Buffer.add_char b '\n';
    Buffer.add_string b (string_of_int (List.length preamble_lines));
    List.iter
      (fun line ->
        Buffer.add_char b '\n';
        Buffer.add_string b line)
      preamble_lines;
    Buffer.contents b
  in
  (* Per chunk: the header sets, in program order, the content
     digest over the identity lines, and the .sa line count -- the
     three things chunk_identity and chunk_pieces in the splitter
     used to derive from the item index on every edit. Sets are
     stamp arrays over ids, generation-counted per chunk, because
     hashing every name in every chunk was the expensive way to
     learn a set this pass already had as integers. *)
  let wanted_stamp = Array.make nconsts 0 in
  let foreign_stamp = Array.make nfuncs 0 in
  let local_stamp = Array.make nfuncs 0 in
  let used_stamp = Array.make nexterns 0 in
  let generation = ref 0 in
  let chunks =
    List.map
      (fun (name, unit, runtime, chunk_funcs) ->
        incr generation;
        let gen = !generation in
        List.iter (fun e -> local_stamp.(e.e_id) <- gen) chunk_funcs;
        let wanted = ref [] in
        let foreign = ref [] in
        let used = ref [] in
        List.iter
          (fun e ->
            List.iter
              (fun cid ->
                if wanted_stamp.(cid) <> gen then begin
                  wanted_stamp.(cid) <- gen;
                  wanted := cid :: !wanted
                end)
              amps_of.(e.e_id);
            List.iter
              (fun c ->
                if c >= 0 then begin
                  if local_stamp.(c) <> gen && foreign_stamp.(c) <> gen
                  then begin
                    foreign_stamp.(c) <- gen;
                    foreign := c :: !foreign
                  end
                end
                else begin
                  let xid = -c - 2 in
                  if used_stamp.(xid) <> gen then begin
                    used_stamp.(xid) <- gen;
                    used := xid :: !used
                  end
                end)
              e.e_calls)
          chunk_funcs;
        List.iter
          (fun cid ->
            let target = vt_target.(cid) in
            if
              target >= 0 && local_stamp.(target) <> gen
              && foreign_stamp.(target) <> gen
            then begin
              foreign_stamp.(target) <- gen;
              foreign := target :: !foreign
            end)
          !wanted;
        let ordered ids table =
          List.sort
            (fun a b ->
              compare
                (Option.get table.(a)).e_order
                (Option.get table.(b)).e_order)
            ids
          |> List.map (fun id -> Option.get table.(id))
        in
        let used_items =
          if runtime then
            List.map (fun id -> Option.get extern_items.(id)) live_extern_ids
          else ordered !used extern_items
        in
        let foreign_items = ordered !foreign func_items in
        let wanted_items = ordered !wanted const_items in
        let lines_buf = Buffer.create 4096 in
        let first = ref true in
        let add_line s =
          if !first then first := false
          else Buffer.add_char lines_buf '\n';
          Buffer.add_string lines_buf s
        in
        add_line name;
        Buffer.add_string lines_buf preamble_segment;
        add_line (string_of_int (List.length used_items));
        List.iter (fun e -> add_line (cached extern_heads e)) used_items;
        add_line (string_of_int (List.length foreign_items));
        List.iter
          (fun e ->
            match foreign_decls.(e.e_id) with
            | Some decl -> add_line decl
            | None ->
                let head = head_of e in
                let n = String.length head in
                if n = 0 || head.[n - 1] <> ':' then fail ();
                let decl = "@export " ^ String.sub head 1 (n - 2) in
                foreign_decls.(e.e_id) <- Some decl;
                add_line decl)
          foreign_items;
        add_line (string_of_int (List.length wanted_items));
        List.iter (fun e -> add_line (cached const_heads e)) wanted_items;
        add_line (string_of_int (List.length chunk_funcs));
        List.iter (fun e -> add_line e.e_digest) chunk_funcs;
        let content_digest = Digest.string (Buffer.contents lines_buf) in
        let sa_lines =
          1 + List.length preamble_lines + List.length used_items
          + List.length foreign_items + 1 + List.length wanted_items
          + List.fold_left
              (fun acc e -> acc + 2 + (e.e_nlines - 1))
              0 chunk_funcs
        in
        let inits =
          List.filter
            (fun e ->
              starts_with e.e_name "ocaml_init_"
              && not (is_segment_name e.e_name))
            chunk_funcs
        in
        let chunk_segments =
          List.filter (fun e -> is_segment_name e.e_name) chunk_funcs
        in
        ( name,
          unit,
          runtime,
          sa_lines,
          content_digest,
          used_items,
          foreign_items,
          wanted_items,
          chunk_funcs,
          inits,
          chunk_segments ))
      raw_chunks
  in
  dce_mark "partition-sets";
  (* Names interned once: chunk and unit names, foreign names and
     function names are all the splitter spells, and only for the
     manifest and a stale chunk, so they travel as one blob plus
     offsets and decode on demand. Function names intern through
     an id array; every function is placed, so every foreign name
     is already there. *)
  let name_ids = Hashtbl.create 64 in
  let names = ref [] in
  let next_name_id = ref 0 in
  let intern name =
    match Hashtbl.find_opt name_ids name with
    | Some id -> id
    | None ->
        let id = !next_name_id in
        incr next_name_id;
        Hashtbl.add name_ids name id;
        names := name :: !names;
        id
  in
  let func_name_id = Array.make nfuncs (-1) in
  let intern_func e =
    if func_name_id.(e.e_id) >= 0 then func_name_id.(e.e_id)
    else begin
      let id = !next_name_id in
      incr next_name_id;
      func_name_id.(e.e_id) <- id;
      names := e.e_name :: !names;
      id
    end
  in
  List.iter
    (fun (name, unit, _, _, _, _, _, _, chunk_funcs, _, _) ->
      ignore (intern name);
      Option.iter (fun u -> ignore (intern u)) unit;
      List.iter (fun e -> ignore (intern_func e)) chunk_funcs)
    chunks;
  let names = Array.of_list (List.rev !names) in
  let add_u32 b n = Buffer.add_int32_le b (Int32.of_int n) in
  let encode_chunk
      ( name,
        unit,
        runtime,
        sa_lines,
        content_digest,
        used_items,
        foreign_items,
        wanted_items,
        chunk_funcs,
        inits,
        chunk_segments ) =
    let b = Buffer.create 1024 in
    add_u32 b (intern name);
    add_u32 b (match unit with Some u -> intern u | None -> -1);
    add_u32 b (if runtime then 1 else 0);
    add_u32 b sa_lines;
    add_u32 b (List.length wanted_items);
    Buffer.add_string b content_digest;
    add_u32 b (List.length used_items);
    List.iter
      (fun e ->
        add_u32 b e.e_head_start;
        add_u32 b e.e_head_end)
      used_items;
    add_u32 b (List.length foreign_items);
    List.iter
      (fun e ->
        add_u32 b (intern_func e);
        add_u32 b e.e_head_start;
        add_u32 b e.e_head_end)
      foreign_items;
    add_u32 b (List.length wanted_items);
    List.iter
      (fun e ->
        add_u32 b e.e_head_start;
        add_u32 b e.e_head_end)
      wanted_items;
    add_u32 b (List.length chunk_funcs);
    List.iter
      (fun e ->
        add_u32 b (intern_func e);
        add_u32 b e.e_start;
        add_u32 b e.e_end)
      chunk_funcs;
    add_u32 b (List.length inits);
    List.iter (fun e -> add_u32 b (intern_func e)) inits;
    add_u32 b (List.length chunk_segments);
    List.iter (fun e -> add_u32 b (intern_func e)) chunk_segments;
    Buffer.contents b
  in
  let records = List.map encode_chunk chunks in
  let name_blob = Buffer.create 4096 in
  let name_offsets = ref [] in
  Array.iter
    (fun n ->
      name_offsets := Buffer.length name_blob :: !name_offsets;
      Buffer.add_string name_blob n)
    names;
  let name_offsets =
    Array.of_list (List.rev (Buffer.length name_blob :: !name_offsets))
  in
  let header =
    Printf.sprintf "ocaml-sa-split-index 4 %d - %d %d\n" (Buffer.length out)
      budget_lines budget_funcs
  in
  (* Directory offsets are from the first binary byte, after the
     header line, so the splitter slices records without scanning
     the ones before them. *)
  let prefix_len =
    4 (* preamble_end *) + 4 (* chunk count *)
    + 4 + List.fold_left (fun acc n -> acc + 4 + String.length n) 0 notes
    + 4 + Buffer.length name_blob + 4
    + 4 * Array.length name_offsets
    + 4 * List.length records
  in
  let b = Buffer.create (String.length header + prefix_len + 1_000_000) in
  Buffer.add_string b header;
  add_u32 b preamble_end;
  add_u32 b (List.length records);
  add_u32 b (List.length notes);
  List.iter
    (fun n ->
      add_u32 b (String.length n);
      Buffer.add_string b n)
    notes;
  add_u32 b (Buffer.length name_blob);
  Buffer.add_buffer b name_blob;
  add_u32 b (Array.length names);
  Array.iter (add_u32 b) name_offsets;
  let offset = ref prefix_len in
  List.iter
    (fun r ->
      add_u32 b !offset;
      offset := !offset + String.length r)
    records;
  List.iter (Buffer.add_string b) records;
  (* Chunk metadata for the shape-state reuse below: where each
     chunk's content digest sits in the index bytes, and the names
     its identity lines are composed from, so a later build whose
     projection is unchanged can recompose the digest from the new
     heads and kept digests and patch it in place. *)
  let meta =
    let off = ref (String.length header + prefix_len) in
    List.map2
      (fun ( name, _, _, _, _, used_items, foreign_items, wanted_items,
             chunk_funcs, _, _ )
           record ->
        let digest_off = !off + 20 in
        off := !off + String.length record;
        ( digest_off,
          name,
          List.map (fun e -> e.e_name) used_items,
          List.map (fun e -> e.e_name) foreign_items,
          List.map (fun e -> e.e_name) wanted_items,
          List.map (fun e -> e.e_name) chunk_funcs ))
      chunks records
  in
  (Buffer.to_bytes b, meta)

(* ---------- shape-gated reuse of kept and partition ----------

   A literal edit -- a version digit, a buffer size -- moves no
   reference, no classification and no line count, so the worklist
   recomputes the samefixed point it computed last build and the
   partition cuts the same chunks. The projection below is the
   per-fragment shape that decides those answers: items, reference
   names, function parse tables, classification tables, guards and
   slot names, hashed without the text literals themselves and
   without line offsets or original-span digests, which are the
   parts a literal edit moves. When every fragment's projection
   matches the state the last full pass saved beside the summaries,
   the kept bitmaps, live sets, rewrites and partition index are
   that pass's answers to the same equations, and only emission --
   which reads the new text, so the literal lands in the product
   and in every kept digest -- runs again. Anything else is a full
   pass, said out loud with the reason. The state carries the
   binary, the chunk budgets and the shadow switches, because each
   of those changes what the saved answers mean. *)

let shape_enabled = Sys.getenv_opt "OCAML_SA_SHAPE_DCE" <> Some "0"

let shape_switches () =
  Printf.sprintf "%s/%b/%b/%b/%d/%b/%d/%b/%b/%d/%b"
    (mode_to_string !current_mode) shadow_shrink shadow_reuse shadow_inline
    shadow_inline_max shadow_outline shadow_outline_max shadow_leaf
    shadow_zero_elide shadow_zero_helper_min dead_spill_blk

let fragment_projection (p : parsed) (cl : classified) =
  p.p_projection ^ cl.cl_projection

(* A large state table as a raw segment of the state file, not a
   Marshal value: the splice touches most tables at a handful of
   indices (a binary search over the names, the re-emitted items'
   offsets and head digests, one fragment's kept slices), so
   decoding all of them every edit paid for bytes nobody read.
   A blob is either in memory (the save side, or a reader that
   consumes it whole and forced it) or a slice of the state file
   read by seek on demand. Slice reads bounds-check and raise;
   both reuse paths read a raise as a loud miss, never as data. *)
type blob_file = { bf_path : string; mutable bf_ic : in_channel option }

type blob = {
  bl_file : blob_file option;
  bl_off : int;
  bl_len : int;
  mutable bl_data : bytes option;
}

let blob_of_bytes b =
  { bl_file = None; bl_off = 0; bl_len = Bytes.length b; bl_data = Some b }

let blob_len b = b.bl_len

let blob_read b off len =
  if off < 0 || len < 0 || off + len > b.bl_len then
    failwith "shape state blob slice out of range";
  match b.bl_data with
  | Some data -> Bytes.sub_string data off len
  | None -> (
      match b.bl_file with
      | None -> failwith "shape state blob has no file"
      | Some bf ->
          let ic =
            match bf.bf_ic with
            | Some ic -> ic
            | None ->
                let ic = open_in_bin bf.bf_path in
                bf.bf_ic <- Some ic;
                ic
          in
          seek_in ic (b.bl_off + off);
          really_input_string ic len)

(* Whole-blob readers (the partition index, the chunk reference
   scan, the shape path's bulk tables) force once and then read
   the bytes in place; the cache is per load, so the partition
   patch in place still discards with a refused reuse. *)
let blob_force b =
  match b.bl_data with
  | Some data -> data
  | None -> (
      match b.bl_file with
      | None -> failwith "shape state blob has no file"
      | Some bf ->
          let ic =
            match bf.bf_ic with
            | Some ic -> ic
            | None ->
                let ic = open_in_bin bf.bf_path in
                bf.bf_ic <- Some ic;
                ic
          in
          let data = Bytes.create b.bl_len in
          seek_in ic b.bl_off;
          really_input ic data 0 b.bl_len;
          b.bl_data <- Some data;
          data)

let blob_get b i =
  match b.bl_data with
  | Some data -> Bytes.get data i
  | None -> (blob_read b i 1).[0]

let blob_i32 b i =
  match b.bl_data with
  | Some data -> Int32.to_int (Bytes.get_int32_le data (4 * i))
  | None ->
      Int32.to_int
        (Bytes.get_int32_le (Bytes.of_string (blob_read b (4 * i) 4)) 0)

let blob_i32_len b = b.bl_len / 4

type shape_state = {
  ss_version : string;
  ss_binary : string;
  ss_switches : string;
  ss_budgets : (int * int) option;
  ss_projections : string array;
  ss_digests : string array;
  ss_nfuncs : int;
  ss_nconsts : int;
  ss_nexterns : int;
  ss_nslots : int;
  ss_live_funcs : blob;
  ss_live_consts : blob;
  ss_live_externs : blob;
  ss_kept : blob;
  (* One little-endian int32 per function: the int array this
     replaces cost eight heap bytes per entry plus Marshal's
     per-int decode, for values a splice only sums and indexes. *)
  ss_kept_lens : blob;
  ss_slots_live : blob;
  ss_slots_seen : blob;
  ss_slots_all : bool;
  (* Report counts (live funcs/consts/externs, slots live/total)
     precomputed at save: the splice stats used to force the
     slot bitmaps and count five tables byte by byte for a
     report line. *)
  ss_counts : int array;
  ss_init_removed : string list;
  ss_rewrites : (int * int * string) list;
  ss_warnings : string list;
  ss_partition : blob option;
  (* Item names interned once: item offsets, chunk references
     and func digests all name the same emitted items, and
     spelling the name in each table was most of the state's
     bytes after the heads themselves. The flat
     six-ints-per-item [ss_item_offsets] runs parallel to
     [ss_names]; chunk references and func digests carry indices
     into it, digests as raw 16 bytes, not hex. [ss_kept] above
     is the kept bitmaps bit-packed, one bit per 0/1 byte.
     Heads are not spelled at all: [ss_head_digests] is one raw
     16-byte digest per item, enough to tell whether a head
     moved, and the text itself is read back from the segment
     file at the item's head offsets when a chunk identity has
     to be recomposed -- the segment bytes are the same output
     the offsets name, and the digest verifies the slice.
     The integer tables are packed little-endian int32 bytes,
     not int arrays or int lists: Marshal decoding the v5
     tables built a heap graph about 22MB from a 13.7MB file,
     and the chunk reference lists alone were 3.1MB of heap
     for 0.74MB of file. [ss_chunk_heads] is nine int32s per
     chunk -- digest offset, then offset/length pairs for the
     used, foreign, wanted and chunk-func index runs inside
     [ss_chunk_refs]. Func digests are parallel packed tables:
     item index int32s in emitted (ascending) order and the
     raw 16-byte digests. The names themselves are one blob
     with packed int32 offsets (n+1 of them) and a packed
     index of item numbers sorted by name: a string array of
     105k names was 5.1MB of decode heap, and the splice then
     built a 105k-entry hash table over it just to resolve the
     few re-emitted items. Readers materialise only the names
     they touch, compare slices in place, and binary-search
     the sorted index for a name's item number. *)
  ss_names : blob;
  ss_name_offs : blob;
  ss_name_sorted : blob;
  ss_chunk_names : string array;
  ss_chunk_heads : blob;
  ss_chunk_refs : blob;
  ss_item_offsets : blob;
  ss_head_digests : blob;
  ss_func_digest_idx : blob;
  ss_func_digests : blob;
  ss_out_len : int;
  (* Segment splice: the emitted program beside the state, cut at
     fragment boundaries, and the per-fragment tables emission of
     one fragment needs without the program's summaries. The
     layout digest pins slot resolution, which segment bytes have
     already baked in. *)
  ss_layout : string;
  ss_seg_file : string;
  ss_seg_bounds : int array;
  ss_seg_lines : int array;
  ss_frag_nlines : int array;
  ss_frag_emitted_offs : int array;
  (* Per-fragment item tables packed as one int32 blob each with
     element offsets per fragment: as int array arrays they were
     1.6MB of decode heap for the two or three fragments a splice
     re-emits. *)
  ss_item_func : blob;
  ss_item_func_offs : int array;
  ss_item_const : blob;
  ss_item_const_offs : int array;
  ss_item_extern : blob;
  ss_item_extern_offs : int array;
  ss_cls_contexts : string array;
  ss_pending_bytes : string array;
  ss_pending_digests : string list array;
  ss_pending_extras : string array;
  ss_preamble_end : int;
  ss_lines_after : int;
}

let shape_state_version = "shape-state-12"
let shape_state_name = "shape-state.dce"

(* Packed int32 table access. Every value packed this way --
   offsets into a sub-2GB output, item indices, kept lengths --
   fits int32 by construction; the save side checks. *)
let i32_get b i = Int32.to_int (Bytes.get_int32_le b (4 * i))
let i32_set b i v = Bytes.set_int32_le b (4 * i) (Int32.of_int v)
let i32_len b = Bytes.length b / 4

let i32_pack_array a =
  let b = Bytes.create (4 * Array.length a) in
  Array.iteri (fun i v -> i32_set b i v) a;
  b

let item_off st i k = blob_i32 st.ss_item_offsets (6 * i + k)
let kept_len st i = blob_i32 st.ss_kept_lens i

let item_ids_len offs fi = offs.(fi + 1) - offs.(fi)

let item_ids blob offs fi =
  Array.init (item_ids_len offs fi) (fun k -> blob_i32 blob (offs.(fi) + k))

(* Packed per-fragment item tables for the save side. *)
let pack_item_ids (a : int array array) =
  let offs = Array.make (Array.length a + 1) 0 in
  Array.iteri (fun i v -> offs.(i + 1) <- offs.(i) + Array.length v) a;
  let b = Bytes.create (4 * offs.(Array.length a)) in
  Array.iteri
    (fun i v -> Array.iteri (fun k x -> i32_set b (offs.(i) + k) x) v)
    a;
  (blob_of_bytes b, offs)

(* Name blob access. [name_at] is the only materialising
   reader; [name_eq]/[name_find] work on the slice in place.
   [state_shape_ok] has already checked the offsets are
   monotone and land inside the blob before either reuse path
   calls these. *)
let name_count st = blob_i32_len st.ss_name_offs - 1
let name_start st i = blob_i32 st.ss_name_offs i
let name_len st i = blob_i32 st.ss_name_offs (i + 1) - name_start st i

(* The offsets table is no longer scanned whole at load, so the
   slice a reader touches vouches for itself: an offset pair
   outside the blob raises and the reuse path misses. *)
let name_slice st i =
  let a = name_start st i in
  let len = blob_i32 st.ss_name_offs (i + 1) - a in
  if a < 0 || len < 0 || a + len > blob_len st.ss_names then
    failwith "shape state name slice out of range";
  (a, len)

let name_at st i =
  let a, len = name_slice st i in
  blob_read st.ss_names a len

let name_cmp st i s =
  match st.ss_names.bl_data with
  | Some names ->
      let a, la = name_slice st i in
      let lb = String.length s in
      let m = min la lb in
      let r = ref 0 and k = ref 0 in
      while !r = 0 && !k < m do
        let ca = Char.code (Bytes.unsafe_get names (a + !k)) in
        let cb = Char.code (String.unsafe_get s !k) in
        if ca <> cb then r := ca - cb else incr k
      done;
      if !r <> 0 then !r else la - lb
  | None -> String.compare (name_at st i) s

let name_eq st i s = name_cmp st i s = 0

(* Item number for a name, by binary search over the sorted
   index; [None] when the saved state never emitted it, which
   the splice reads as a miss. *)
let name_find st s =
  let lo = ref 0 and hi = ref (blob_i32_len st.ss_name_sorted - 1) in
  let found = ref None in
  while !lo <= !hi && !found = None do
    let mid = (!lo + !hi) / 2 in
    let i = blob_i32 st.ss_name_sorted mid in
    if i < 0 || i >= name_count st then
      failwith "shape state sorted name index out of range";
    let c = name_cmp st i s in
    if c = 0 then found := Some i
    else if c < 0 then lo := mid + 1
    else hi := mid - 1
  done;
  !found

(* Blob, offsets and sorted index for the emitted names, in
   emitted order; the sort runs on the save side only. *)
let pack_names emitted =
  let n = Array.length emitted in
  let total =
    Array.fold_left (fun a e -> a + String.length e.e_name) 0 emitted
  in
  let blob = Bytes.create total in
  let offs = Bytes.create (4 * (n + 1)) in
  let pos = ref 0 in
  Array.iteri
    (fun i e ->
      i32_set offs i !pos;
      Bytes.blit_string e.e_name 0 blob !pos (String.length e.e_name);
      pos := !pos + String.length e.e_name)
    emitted;
  i32_set offs n !pos;
  let sorted = Array.init n (fun i -> i) in
  Array.sort
    (fun a b -> String.compare emitted.(a).e_name emitted.(b).e_name)
    sorted;
  (blob, offs, i32_pack_array sorted)

(* The state file is a header line, the Marshal meta record --
   the small fields plus the blob lengths -- and the blobs raw
   in the order [shape_blobs] spells. Loading decodes the meta
   alone (projections, digests, pending trivia: a few hundred
   kilobytes on the big target against the whole state's
   14.3MB) and hands back blob slices into the file; the exact
   file size is checked against the segment table, so a torn or
   truncated write is a miss before any slice is trusted, and
   the header keeps a pre-blob state file a miss too.
   OCAML_SA_NO_STATE_BLOBS=1 forces every blob at load, the
   eager decode this replaced, for a same-binary A/B. *)
type shape_meta = {
  m_version : string;
  m_binary : string;
  m_switches : string;
  m_budgets : (int * int) option;
  m_projections : string array;
  m_digests : string array;
  m_nfuncs : int;
  m_nconsts : int;
  m_nexterns : int;
  m_nslots : int;
  m_slots_all : bool;
  m_counts : int array;
  m_init_removed : string list;
  m_rewrites : (int * int * string) list;
  m_warnings : string list;
  m_has_partition : bool;
  m_chunk_names : string array;
  m_out_len : int;
  m_layout : string;
  m_seg_file : string;
  m_seg_bounds : int array;
  m_seg_lines : int array;
  m_frag_nlines : int array;
  m_frag_emitted_offs : int array;
  m_item_func_offs : int array;
  m_item_const_offs : int array;
  m_item_extern_offs : int array;
  m_cls_contexts : string array;
  m_pending_bytes : string array;
  m_pending_digests : string list array;
  m_pending_extras : string array;
  m_preamble_end : int;
  m_lines_after : int;
  m_blob_lens : int array;
}

let shape_blobs st =
  [| st.ss_live_funcs; st.ss_live_consts; st.ss_live_externs; st.ss_kept;
     st.ss_kept_lens; st.ss_slots_live; st.ss_slots_seen;
     (match st.ss_partition with
      | Some b -> b
      | None -> blob_of_bytes (Bytes.create 0));
     st.ss_names; st.ss_name_offs; st.ss_name_sorted; st.ss_chunk_heads;
     st.ss_chunk_refs; st.ss_item_offsets; st.ss_head_digests;
     st.ss_func_digest_idx; st.ss_func_digests; st.ss_item_func;
     st.ss_item_const; st.ss_item_extern |]

let shape_state_header = "ocaml-sa-shape-state 12 "

let shape_load cache_dir =
  match cache_dir with
  | None -> None
  | Some dir -> (
      try
        let path = Filename.concat dir shape_state_name in
        let ic = open_in_bin path in
        Fun.protect
          ~finally:(fun () -> close_in_noerr ic)
          (fun () ->
            let header = input_line ic in
            let hlen = String.length shape_state_header in
            if String.length header <= hlen
               || String.sub header 0 hlen <> shape_state_header
            then failwith "shape state header";
            let meta_len =
              int_of_string
                (String.sub header hlen (String.length header - hlen))
            in
            let meta_at = pos_in ic in
            if meta_len < 0 then failwith "shape state meta length";
            let meta : shape_meta =
              Marshal.from_string (really_input_string ic meta_len) 0
            in
            let blobs_at = meta_at + meta_len in
            let lens = meta.m_blob_lens in
            if Array.length lens <> 20
               || Array.exists (fun n -> n < 0) lens
               || (Unix.stat path).Unix.st_size
                  <> blobs_at + Array.fold_left ( + ) 0 lens
            then failwith "shape state segment table";
            let bf = { bf_path = path; bf_ic = None } in
            let off = ref blobs_at in
            let blob k =
              let b =
                { bl_file = Some bf; bl_off = !off; bl_len = lens.(k);
                  bl_data = None }
              in
              off := !off + lens.(k);
              b
            in
            let b = Array.init 20 blob in
            let st =
              { ss_version = meta.m_version; ss_binary = meta.m_binary;
                ss_switches = meta.m_switches; ss_budgets = meta.m_budgets;
                ss_projections = meta.m_projections;
                ss_digests = meta.m_digests; ss_nfuncs = meta.m_nfuncs;
                ss_nconsts = meta.m_nconsts; ss_nexterns = meta.m_nexterns;
                ss_nslots = meta.m_nslots; ss_live_funcs = b.(0);
                ss_live_consts = b.(1); ss_live_externs = b.(2);
                ss_kept = b.(3); ss_kept_lens = b.(4);
                ss_slots_live = b.(5); ss_slots_seen = b.(6);
                ss_slots_all = meta.m_slots_all;
                ss_counts = meta.m_counts;
                ss_init_removed = meta.m_init_removed;
                ss_rewrites = meta.m_rewrites; ss_warnings = meta.m_warnings;
                ss_partition = (if meta.m_has_partition then Some b.(7)
                                else None);
                ss_names = b.(8); ss_name_offs = b.(9);
                ss_name_sorted = b.(10); ss_chunk_names = meta.m_chunk_names;
                ss_chunk_heads = b.(11); ss_chunk_refs = b.(12);
                ss_item_offsets = b.(13); ss_head_digests = b.(14);
                ss_func_digest_idx = b.(15); ss_func_digests = b.(16);
                ss_out_len = meta.m_out_len; ss_layout = meta.m_layout;
                ss_seg_file = meta.m_seg_file;
                ss_seg_bounds = meta.m_seg_bounds;
                ss_seg_lines = meta.m_seg_lines;
                ss_frag_nlines = meta.m_frag_nlines;
                ss_frag_emitted_offs = meta.m_frag_emitted_offs;
                ss_item_func = b.(17);
                ss_item_func_offs = meta.m_item_func_offs;
                ss_item_const = b.(18);
                ss_item_const_offs = meta.m_item_const_offs;
                ss_item_extern = b.(19);
                ss_item_extern_offs = meta.m_item_extern_offs;
                ss_cls_contexts = meta.m_cls_contexts;
                ss_pending_bytes = meta.m_pending_bytes;
                ss_pending_digests = meta.m_pending_digests;
                ss_pending_extras = meta.m_pending_extras;
                ss_preamble_end = meta.m_preamble_end;
                ss_lines_after = meta.m_lines_after }
            in
            if env_flag "OCAML_SA_NO_STATE_BLOBS" then
              Array.iter (fun bl -> ignore (blob_force bl)) b;
            Some st)
      with _ -> None)

let shape_save cache_dir st =
  match cache_dir with
  | None -> ()
  | Some dir ->
      let __t = if dce_subtiming then Sys.time () else 0. in
      (try
         let blobs = shape_blobs st in
         let meta =
           { m_version = st.ss_version; m_binary = st.ss_binary;
             m_switches = st.ss_switches; m_budgets = st.ss_budgets;
             m_projections = st.ss_projections; m_digests = st.ss_digests;
             m_nfuncs = st.ss_nfuncs; m_nconsts = st.ss_nconsts;
             m_nexterns = st.ss_nexterns; m_nslots = st.ss_nslots;
             m_slots_all = st.ss_slots_all; m_counts = st.ss_counts;
             m_init_removed = st.ss_init_removed;
             m_rewrites = st.ss_rewrites; m_warnings = st.ss_warnings;
             m_has_partition = st.ss_partition <> None;
             m_chunk_names = st.ss_chunk_names; m_out_len = st.ss_out_len;
             m_layout = st.ss_layout; m_seg_file = st.ss_seg_file;
             m_seg_bounds = st.ss_seg_bounds; m_seg_lines = st.ss_seg_lines;
             m_frag_nlines = st.ss_frag_nlines;
             m_frag_emitted_offs = st.ss_frag_emitted_offs;
             m_item_func_offs = st.ss_item_func_offs;
             m_item_const_offs = st.ss_item_const_offs;
             m_item_extern_offs = st.ss_item_extern_offs;
             m_cls_contexts = st.ss_cls_contexts;
             m_pending_bytes = st.ss_pending_bytes;
             m_pending_digests = st.ss_pending_digests;
             m_pending_extras = st.ss_pending_extras;
             m_preamble_end = st.ss_preamble_end;
             m_lines_after = st.ss_lines_after;
             m_blob_lens = Array.map blob_len blobs }
         in
         let meta_text = Marshal.to_string meta [] in
         let f = Filename.concat dir shape_state_name in
         let tmp = Printf.sprintf "%s.tmp%d" f (Unix.getpid ()) in
         let oc = open_out_bin tmp in
         output_string oc shape_state_header;
         output_string oc (string_of_int (String.length meta_text));
         output_char oc '\n';
         output_string oc meta_text;
         Array.iter (fun bl -> output_bytes oc (blob_force bl)) blobs;
         close_out oc;
         Sys.rename tmp f
       with _ -> ());
      if dce_subtiming then
        dce_sub.(12) <- dce_sub.(12) +. (Sys.time () -. __t)

(* Kept bitmaps are 0/1 bytes by construction; the state carries
   them bit-packed and only the slices a path actually reads are
   unpacked back to the exact 0/1 bytes their digests name. *)
let kept_packed_len total = (total + 7) / 8

let kept_pack_funcs funcs =
  let total =
    Array.fold_left (fun a g -> a + Bytes.length g.g_kept) 0 funcs
  in
  let packed = Bytes.make (kept_packed_len total) '\x00' in
  let off = ref 0 in
  Array.iter
    (fun g ->
      for i = 0 to Bytes.length g.g_kept - 1 do
        if Bytes.unsafe_get g.g_kept i <> '\x00' then begin
          let k = !off + i in
          Bytes.unsafe_set packed (k / 8)
            (Char.chr
               (Char.code (Bytes.unsafe_get packed (k / 8))
                lor (1 lsl (k mod 8))))
        end
      done;
      off := !off + Bytes.length g.g_kept)
    funcs;
  packed

let kept_unpack_into packed off dst =
  let packed = blob_force packed in
  for i = 0 to Bytes.length dst - 1 do
    let k = off + i in
    Bytes.unsafe_set dst i
      (if Char.code (Bytes.unsafe_get packed (k / 8)) land (1 lsl (k mod 8))
          <> 0
       then '\x01'
       else '\x00')
  done

(* One function's kept slice without forcing the whole bitmap:
   read only the packed bytes the slice spans. *)
let kept_unpack_slice packed off len =
  let dst = Bytes.make len '\x00' in
  if len > 0 then begin
    let first = off / 8 in
    let span = blob_read packed first ((off + len + 7) / 8 - first) in
    for i = 0 to len - 1 do
      let k = off + i in
      Bytes.unsafe_set dst i
        (if Char.code span.[k / 8 - first] land (1 lsl (k mod 8)) <> 0
         then '\x01'
         else '\x00')
    done
  end;
  dst

(* The interned tables must agree with each other before either
   reuse path trusts an index; a torn or foreign state misses
   loudly instead of indexing out of the tables. Lengths are
   checked here; the big tables are no longer scanned whole --
   that scan was part of the decode bill -- so each slice a
   reader touches vouches for itself (name_slice, name_find,
   blob_read bounds), and the chunk heads, small enough to
   force, still have every run checked against the refs blob. *)
let state_shape_ok st =
  let n = name_count st in
  let offs_ok offs blob =
    let ok = ref (Array.length offs >= 1 && offs.(0) = 0) in
    for i = 0 to Array.length offs - 2 do
      if offs.(i + 1) < offs.(i) then ok := false
    done;
    !ok
    && 4 * offs.(Array.length offs - 1) = blob_len blob
  in
  n >= 0
  && blob_len st.ss_name_offs mod 4 = 0
  && blob_len st.ss_name_sorted = 4 * n
  && blob_i32 st.ss_name_offs 0 = 0
  && blob_i32 st.ss_name_offs n = blob_len st.ss_names
  && blob_len st.ss_head_digests = 16 * n
  && blob_len st.ss_item_offsets = 24 * n
  && blob_len st.ss_kept_lens = 4 * st.ss_nfuncs
  && blob_len st.ss_live_funcs = st.ss_nfuncs
  && blob_len st.ss_live_consts = st.ss_nconsts
  && blob_len st.ss_live_externs = st.ss_nexterns
  && blob_len st.ss_slots_live = st.ss_nslots
  && blob_len st.ss_slots_seen = st.ss_nslots
  && Array.length st.ss_counts = 5
  && blob_len st.ss_func_digests = 4 * blob_len st.ss_func_digest_idx
  && blob_len st.ss_chunk_heads = 36 * Array.length st.ss_chunk_names
  && blob_len st.ss_chunk_refs mod 4 = 0
  && offs_ok st.ss_item_func_offs st.ss_item_func
  && offs_ok st.ss_item_const_offs st.ss_item_const
  && offs_ok st.ss_item_extern_offs st.ss_item_extern
  (* Emitted items are the fragments' kept items concatenated
     in fragment order, so [ss_frag_emitted_offs] gives each
     fragment's emitted index range: the [k]-th kept item of
     fragment [fi] is emitted item
     [ss_frag_emitted_offs.(fi) + k]. The splice resolves its
     re-emitted items by that position; the total agreeing with
     the name table is the check that the two describe the
     same items. Monotonicity is vouched per run by the name
     comparison in [splice_changed_idx]. *)
  && Array.length st.ss_frag_emitted_offs >= 1
  && Array.length st.ss_frag_emitted_offs
     = Array.length st.ss_item_func_offs
  && st.ss_frag_emitted_offs.(0) = 0
  && st.ss_frag_emitted_offs.(
       Array.length st.ss_frag_emitted_offs - 1)
     = n
  &&
  let refs = blob_i32_len st.ss_chunk_refs in
  let ok = ref true in
  for c = 0 to Array.length st.ss_chunk_names - 1 do
    for k = 0 to 3 do
      let off = blob_i32 st.ss_chunk_heads (9 * c + 1 + 2 * k) in
      let len = blob_i32 st.ss_chunk_heads (9 * c + 2 + 2 * k) in
      if off < 0 || len < 0 || off + len > refs then ok := false
    done
  done;
  !ok

(* A saved func digest by item index, hex, or [None] when the
   item carried no digest. The packed indices are in emitted
   order, so this is a binary search, not a rebuilt table. *)
let saved_func_digest_hex st i =
  let lo = ref 0 and hi = ref (blob_i32_len st.ss_func_digest_idx - 1) in
  let found = ref None in
  while !lo <= !hi && !found = None do
    let mid = (!lo + !hi) / 2 in
    let v = blob_i32 st.ss_func_digest_idx mid in
    if v = i then
      found :=
        Some (Digest.to_hex (blob_read st.ss_func_digests (16 * mid) 16))
    else if v < i then lo := mid + 1
    else hi := mid - 1
  done;
  !found

let head_digest_eq st i hd =
  Digest.string hd = blob_read st.ss_head_digests (16 * i) 16

(* One saved head's text, read from the segment file at the
   offsets the state names and checked against its digest; a
   short or foreign slice is [None], which the partition reuse
   reads as a loud refusal, never as the head. *)
let seg_head_text st seg_ic i =
  let start = item_off st i 1 in
  let len = item_off st i 2 - start in
  if len < 0 then None
  else
    try
      let ic = Lazy.force seg_ic in
      seek_in ic start;
      let hd = really_input_string ic len in
      if head_digest_eq st i hd then Some hd else None
    with _ -> None

let chunk_meta_of_state st =
  (* Every name is materialised here, so the tables are forced
     rather than seek-read a slice at a time. *)
  ignore (blob_force st.ss_names);
  ignore (blob_force st.ss_name_offs);
  ignore (blob_force st.ss_chunk_heads);
  ignore (blob_force st.ss_chunk_refs);
  let names c k =
    let off = blob_i32 st.ss_chunk_heads (9 * c + 1 + 2 * k) in
    let len = blob_i32 st.ss_chunk_heads (9 * c + 2 + 2 * k) in
    List.init len (fun j -> name_at st (blob_i32 st.ss_chunk_refs (off + j)))
  in
  List.init (Array.length st.ss_chunk_names) (fun c ->
      ( blob_i32 st.ss_chunk_heads (9 * c),
        st.ss_chunk_names.(c),
        names c 0,
        names c 1,
        names c 2,
        names c 3 ))

(* The emitted program, stored raw beside the state under a name
   its own digest spells: a state can never point at a segment
   file another build wrote, and a torn write never lands under
   the final name. Old segment files are removed on save; the
   state is written after the segments, so a crash between the
   two leaves the old state naming a file that may be gone, which
   the splice reads as a miss, not as wrong bytes. *)
let seg_write dir out =
  let text = Buffer.contents out in
  let name = "emit-segments-" ^ content_digest text ^ ".dce" in
  let path = Filename.concat dir name in
  if not (Sys.file_exists path) then begin
    let tmp = Printf.sprintf "%s.tmp%d" path (Unix.getpid ()) in
    let oc = open_out_bin tmp in
    output_string oc text;
    close_out oc;
    Sys.rename tmp path
  end;
  (try
     Array.iter
       (fun f ->
         if f <> name && String.starts_with ~prefix:"emit-segments-" f
         then try Sys.remove (Filename.concat dir f) with _ -> ())
       (Sys.readdir dir)
   with _ -> ());
  name

(* The splice never reads the segment file into the heap: it checks
   the size here and the output rope streams the slices out at
   write time. A file that shrank between the check and the write
   fails loudly there instead of serving short bytes. *)
let seg_check dir name len =
  let path = Filename.concat dir name in
  try
    if (Unix.stat path).Unix.st_size = len then Some path else None
  with _ -> None

let bool_bytes a =
  Bytes.init (Array.length a) (fun i -> if a.(i) then '\x01' else '\x00')


(* [changed] holds the indices into [ss_names] whose head or kept
   digest moved this build; [head_of]/[digest_of] resolve an index
   to this build's head text / hex digest. Only chunks naming a
   changed index recompose their identity; the rest keep the saved
   digest bytes, which is most of the partition saving. *)
let partition_reuse st out_len preamble ~offsets_ok ~changed ~head_of
    ~digest_of =
  match st.ss_partition with
  | None -> None
  | Some saved ->
      if out_len <> st.ss_out_len || not offsets_ok then begin
        Printf.eprintf
          "ocaml-sa: dce shape: partition recomputed (output offsets \
           moved)\n";
        None
      end
      else begin
        let preamble_lines =
          if preamble = "" then []
          else
            let lines = String.split_on_char '\n' preamble in
            match List.rev lines with
            | "" :: rest -> List.rev rest
            | _ -> lines
        in
        let preamble_segment =
          let b = Buffer.create 1024 in
          Buffer.add_char b '\n';
          Buffer.add_string b (string_of_int (List.length preamble_lines));
          List.iter
            (fun line ->
              Buffer.add_char b '\n';
              Buffer.add_string b line)
            preamble_lines;
          Buffer.contents b
        in
        (* The affected scan walks every chunk reference, so the
           heads and refs force whole; the index itself does not:
           it leaves as a state-file slice plus digest patches
           (index_output above), unless the A/B switch or an
           in-memory saved blob asks for bytes. The scan decodes
           int32s by hand -- Bytes.get_int32_le boxes an Int32 per
           reference, 135k boxes and 4.2MB of alloc on ococ 187
           to answer a boolean -- and tests a bool array instead
           of hashing every reference. A reverse item-to-chunk
           index would skip the scan but grows the state by about
           a megabyte to save what is left of it; not taken. *)
        let heads = blob_force st.ss_chunk_heads in
        let refs = blob_force st.ss_chunk_refs in
        let i32_at b i =
          let o = 4 * i in
          let v =
            Char.code (Bytes.unsafe_get b o)
            lor (Char.code (Bytes.unsafe_get b (o + 1)) lsl 8)
            lor (Char.code (Bytes.unsafe_get b (o + 2)) lsl 16)
            lor (Char.code (Bytes.unsafe_get b (o + 3)) lsl 24)
          in
          if v >= 0x80000000 then v - 0x100000000 else v
        in
        let changed_a =
          let hi =
            Hashtbl.fold (fun i () a -> max a (i + 1)) changed 0
          in
          let a = Array.make hi false in
          Hashtbl.iter (fun i () -> if i >= 0 then a.(i) <- true) changed;
          a
        in
        let patches = ref [] in
        dce_mark "partition force";
        let ok = ref true in
        for c = 0 to Array.length st.ss_chunk_names - 1 do
          let digest_off = i32_at heads (9 * c) in
          let name = st.ss_chunk_names.(c) in
          let run k =
            let off = i32_at heads (9 * c + 1 + 2 * k) in
            let len = i32_at heads (9 * c + 2 + 2 * k) in
            (off, len)
          in
          let affected k =
            let off, len = run k in
            let hit = ref false in
            let j = ref 0 in
            while not !hit && !j < len do
              let i = i32_at refs (off + !j) in
              if i >= 0 && i < Array.length changed_a && changed_a.(i)
              then hit := true;
              incr j
            done;
            !hit
          in
          if affected 0 || affected 1 || affected 2 || affected 3 then begin
            let idxs k =
              let off, len = run k in
              List.init len (fun j -> i32_at refs (off + j))
            in
            let used = idxs 0 in
            let foreign = idxs 1 in
            let wanted = idxs 2 in
            let chunk_funcs = idxs 3 in
            let lines = Buffer.create 4096 in
            let first = ref true in
            let add_line s =
              if !first then first := false
              else Buffer.add_char lines '\n';
              Buffer.add_string lines s
            in
            let head i =
              match head_of i with
              | Some hd -> hd
              | None ->
                  ok := false;
                  ""
            in
            add_line name;
            Buffer.add_string lines preamble_segment;
            add_line (string_of_int (List.length used));
            List.iter (fun i -> add_line (head i)) used;
            add_line (string_of_int (List.length foreign));
            List.iter
              (fun i ->
                let hd = head i in
                let len = String.length hd in
                if len = 0 || hd.[len - 1] <> ':' then ok := false
                else add_line ("@export " ^ String.sub hd 1 (len - 2)))
              foreign;
            add_line (string_of_int (List.length wanted));
            List.iter (fun i -> add_line (head i)) wanted;
            add_line (string_of_int (List.length chunk_funcs));
            List.iter
              (fun i ->
                match digest_of i with
                | Some d -> add_line d
                | None ->
                    ok := false;
                    add_line "-")
              chunk_funcs;
            if digest_off >= 0 && digest_off + 16 <= blob_len saved
            then
              patches :=
                (digest_off, Digest.string (Buffer.contents lines))
                :: !patches
            else ok := false
          end
        done;
        dce_mark "partition scan";
        if !ok then
          Some
            (match saved.bl_file, saved.bl_data with
             | Some bf, None
               when not (env_flag "OCAML_SA_NO_INDEX_STREAM") ->
                 Index_file
                   { ix_path = bf.bf_path;
                     ix_off = saved.bl_off;
                     ix_len = saved.bl_len;
                     ix_patches =
                       List.sort
                         (fun (a, _) (b, _) -> compare a b)
                         !patches }
             | _ ->
                 let index_bytes = blob_force saved in
                 List.iter
                   (fun (off, digest) ->
                     Bytes.blit_string digest 0 index_bytes off 16)
                   !patches;
                 Index_bytes index_bytes)
        else begin
          Printf.eprintf
            "ocaml-sa: dce shape: partition recomputed (saved chunk \
             metadata did not resolve)\n";
          None
        end
      end

(* ---------- segment splice emission ----------

   One fragment's emitted segment, reproduced without the
   program's summaries: the kept bitmaps, live sets and rewrites
   come from the saved shape state, the fragment's own parse and
   classification summaries are the only ones read, and the
   pending trivia inherited from the previous fragment travels
   as the bytes the full pass emitted for it plus the digests
   its kept identity hashes. Calls and amps are not collected:
   the partition is reused from the state and only heads, kept
   digests and item offsets are recomposed, so the index facts
   emission usually gathers have no reader here. Anything this
   cannot spell exactly -- an unknown item, a duplicate, a
   const with a body -- raises [Splice_miss] and the caller
   runs the full pass, loudly. The bytes must match the full
   emit loop's for the same fragment; test/shape_dce.py holds
   the two to each other. *)

exception Splice_miss of string

let kept_version_str () =
  "ocaml-sa-kept-8-" ^ mode_to_string !current_mode
  ^ (if not (shadow_shrink_on ()) then "-noshadow"
     else
       (if shadow_reuse_on () then "" else "-noreuse")
       ^ (if shadow_inline_on () then "-inl" ^ string_of_int shadow_inline_max
          else "-noinl")
       ^ (if shadow_outline_on () then "-outl" ^ string_of_int shadow_outline_max
          else "")
       ^ (if shadow_leaf_on () then "-leaf" else "")
       ^ (if shadow_zero_elide_on () then "-zelide" else "")
       ^ (if shadow_zero_helper_min > 0 then
            "-zhelp" ^ string_of_int shadow_zero_helper_min
          else ""))
  ^ "\n"

type splice_item = {
  si_name : string;
  si_start : int;
  si_head_start : int;
  si_head_end : int;
  si_end : int;
  si_nbody : int;
  si_nlines : int;
  si_head : string;
  si_digest : string;
}

let emit_fragment_splice ~resolve ~text ~p ~item_func ~item_const
    ~item_extern ~func_of_id ~live_consts ~live_externs ~rewrites
    ~has_rewrite ~pending_bytes ~pending_digests ~pending_extras
    ~include_preamble ~base ~out =
  let lines = ref 0 in
  let extras = Buffer.create 256 in
  let in_func = ref false in
  let note_extra tag s =
    if !in_func then begin
      Buffer.add_char extras tag;
      add_int_buf extras (String.length s);
      Buffer.add_char extras ':';
      Buffer.add_string extras s
    end
  in
  let emit_line i =
    if Bytes.get p.p_slot_ref i <> '\x00' then begin
      let resolved = resolve (line_string text p i) in
      note_extra 'S' resolved;
      Buffer.add_string out resolved
    end
    else begin
      let a, b = line_range text p i in
      Buffer.add_substring out text a (b - a)
    end;
    Buffer.add_char out '\n';
    incr lines
  in
  let emit_run a b =
    if b > a then begin
      let start = packed_get p.p_off a in
      let stop =
        if b < p.p_nlines then packed_get p.p_off b
        else String.length text
      in
      Buffer.add_substring out text start (stop - start);
      if b = p.p_nlines && not p.p_ends_nl then Buffer.add_char out '\n';
      lines := !lines + (b - a)
    end
  in
  let emit_range (a, b) =
    let run = ref a in
    for i = a to b - 1 do
      if Bytes.get p.p_slot_ref i <> '\x00' then begin
        emit_run !run i;
        emit_line i;
        run := i + 1
      end
    done;
    emit_run !run b
  in
  (* The pending trivia this fragment hands on: its tail, resolved
     the way emission resolves it, and the raw range's digest for
     the next fragment's first kept identity. A fragment with no
     items accumulates instead of replacing. *)
  let tail_pending () =
    let a, b = p.p_tail in
    if b <= a then ("", [], "")
    else begin
      let buf = Buffer.create 256 in
      let saved_lines = !lines in
      let saved_in_func = !in_func in
      in_func := false;
      (* Emit into a side buffer by swapping: emit_range writes to
         [out], so spell the range here directly. *)
      let run = ref a in
      let flush upto =
        if upto > !run then begin
          let start = packed_get p.p_off !run in
          let stop =
            if upto < p.p_nlines then packed_get p.p_off upto
            else String.length text
          in
          Buffer.add_substring buf text start (stop - start);
          if upto = p.p_nlines && not p.p_ends_nl then
            Buffer.add_char buf '\n'
        end
      in
      let textras = Buffer.create 64 in
      for i = a to b - 1 do
        if Bytes.get p.p_slot_ref i <> '\x00' then begin
          flush i;
          let resolved = resolve (line_string text p i) in
          Buffer.add_char textras 'S';
          add_int_buf textras (String.length resolved);
          Buffer.add_char textras ':';
          Buffer.add_string textras resolved;
          Buffer.add_string buf resolved;
          Buffer.add_char buf '\n';
          run := i + 1
        end
      done;
      flush b;
      lines := saved_lines;
      in_func := saved_in_func;
      let start = packed_get p.p_off a in
      let stop =
        if b < p.p_nlines then packed_get p.p_off b
        else String.length text
      in
      ( Buffer.contents buf,
        [ Digest.to_hex (Digest.substring text start (stop - start)) ],
        Buffer.contents textras )
    end
  in
  if include_preamble then emit_range p.p_preamble;
  let items = ref [] in
  let func_seen = ref 0 in
  if Array.length p.p_items = 0 then begin
    let tb, td, te = tail_pending () in
    ( [],
      !lines,
      (pending_bytes ^ tb, pending_digests @ td, pending_extras ^ te) )
  end
  else begin
    Array.iteri
      (fun ii it ->
        let digest_off =
          if it.i_kind = Func then begin
            let off = !func_seen * 32 in
            incr func_seen;
            off
          end
          else -1
        in
        let keep, item_id =
          match it.i_kind with
          | Func ->
              let id = item_func.(ii) in
              if id < 0 then raise (Splice_miss "duplicate function");
              ((func_of_id id).g_live, id)
          | Const when it.i_end = it.i_head + 1 ->
              let id = item_const.(ii) in
              (Bytes.get live_consts id <> '\x00', id)
          | Extern when it.i_end = it.i_head + 1 ->
              let id = item_extern.(ii) in
              (Bytes.get live_externs id <> '\x00', id)
          | _ -> raise (Splice_miss "item shape the splice cannot spell")
        in
        if keep then begin
          let id = item_func.(ii) in
          if it.i_kind = Func && id >= 0 then begin
            Buffer.clear extras;
            if ii = 0 then Buffer.add_string extras pending_extras;
            in_func := true
          end;
          let start = base + Buffer.length out in
          let pending_lines =
            if ii = 0 then begin
              (* Pending trivia is emitted before the first item's
                 own trivia; its line count is the newlines in the
                 bytes the full pass spelled for it. *)
              let n = ref 0 in
              String.iter
                (fun c -> if c = '\n' then incr n)
                pending_bytes;
              Buffer.add_string out pending_bytes;
              lines := !lines + !n;
              !n
            end
            else 0
          in
          emit_range (it.i_trivia, it.i_head);
          let head_start_local = Buffer.length out in
          emit_line it.i_head;
          let head_end_local = Buffer.length out - 1 in
          let head_start = base + head_start_local in
          let head_end = base + head_end_local in
          let head =
            Buffer.sub out head_start_local (head_end_local - head_start_local)
          in
          let nbody = ref 0 in
          if it.i_kind = Func && id >= 0 then begin
            let g = func_of_id id in
            let fp = Option.get it.i_func in
            let run = ref (-1) in
            let flush upto =
              if !run >= 0 then begin
                emit_run (it.i_head + 1 + !run) (it.i_head + 1 + upto);
                run := -1
              end
            in
            let shadow = shadow_rewrites text p it g in
            let sj = ref 0 in
            let emit_shadow (b, _refs, repl) =
              flush b;
              (match repl with
               | `Delete -> decr nbody
               | `Pieces (pa, pb, number, ea, ez) ->
                   Buffer.add_substring out text pa (pb - pa);
                   add_int_buf out number;
                   Buffer.add_substring out text ea (ez - ea);
                   Buffer.add_char out '\n';
                   incr lines
               | `Text (text', lines') ->
                   Buffer.add_string out text';
                   nbody := !nbody + lines' - 1;
                   lines := !lines + lines');
              run := b + 1
            in
            if Hashtbl.mem has_rewrite id then begin
              for b = 0 to Bytes.length g.g_kept - 1 do
                if Bytes.unsafe_get g.g_kept b = '\x00' then flush b
                else begin
                  incr nbody;
                  if !sj < Array.length shadow
                     && (let x, _, _ = shadow.(!sj) in x = b)
                  then begin
                    let r = shadow.(!sj) in
                    incr sj;
                    emit_shadow r;
                    run := -1
                  end
                  else
                    match Hashtbl.find_opt rewrites (id, b) with
                    | Some res ->
                        flush b;
                        note_extra 'R' (string_of_int b ^ ":" ^ res);
                        Printf.bprintf out "    %s = 1\n" res;
                        incr lines
                    | None ->
                        if Bytes.get p.p_slot_ref (it.i_head + 1 + b)
                           <> '\x00'
                        then begin
                          flush b;
                          emit_line (it.i_head + 1 + b)
                        end
                        else if !run < 0 then run := b
                end
              done;
              flush (Bytes.length g.g_kept)
            end
            else begin
              let n = Bytes.length g.g_kept in
              let emit_w = packed_width fp.fp_blob fp.fp_emit_off in
              let nemit =
                (Bytes.length fp.fp_blob - fp.fp_emit_off - 1) / emit_w
              in
              let ej = ref 0 in
              let prev_end = ref 0 in
              let segment s e =
                nbody := !nbody + (e - s);
                if !run >= 0 && s > !prev_end then flush !prev_end;
                if !run < 0 then run := s;
                while
                  !ej < nemit
                  && packed_get_w fp.fp_blob fp.fp_emit_off emit_w !ej < s
                do
                  incr ej
                done;
                let rec events () =
                  let be =
                    if !ej < nemit then
                      packed_get_w fp.fp_blob fp.fp_emit_off emit_w !ej
                    else max_int
                  in
                  let bs =
                    if !sj < Array.length shadow then
                      let x, _, _ = shadow.(!sj) in
                      x
                    else max_int
                  in
                  if bs < e && bs <= be then begin
                    if bs = be then incr ej;
                    let r = shadow.(!sj) in
                    incr sj;
                    emit_shadow r;
                    events ()
                  end
                  else if be < e then begin
                    incr ej;
                    if Bytes.get p.p_slot_ref (it.i_head + 1 + be)
                       <> '\x00'
                    then begin
                      flush be;
                      emit_line (it.i_head + 1 + be);
                      run := be + 1
                    end;
                    events ()
                  end
                in
                events ();
                prev_end := e
              in
              let byte_scan lo hi =
                let b = ref lo in
                while !b < hi do
                  if Bytes.unsafe_get g.g_kept !b = '\x00' then incr b
                  else begin
                    let s = !b in
                    while
                      !b < hi
                      && Bytes.unsafe_get g.g_kept !b <> '\x00'
                    do
                      incr b
                    done;
                    segment s !b
                  end
                done
              in
              let ones = 0x0101010101010101L in
              let b = ref 0 in
              while !b < n do
                if !b + 8 <= n then begin
                  let w = Bytes.get_int64_le g.g_kept !b in
                  if w = 0L then b := !b + 8
                  else if w = ones then begin
                    let s = !b in
                    b := !b + 8;
                    while
                      !b + 8 <= n
                      && Bytes.get_int64_le g.g_kept !b = ones
                    do
                      b := !b + 8
                    done;
                    segment s !b
                  end
                  else begin
                    byte_scan !b (!b + 8);
                    b := !b + 8
                  end
                end
                else begin
                  byte_scan !b n;
                  b := n
                end
              done;
              if !run >= 0 then flush !prev_end
            end
          end
          else begin
            if it.i_kind = Func then
              raise (Splice_miss "function without a table id");
            nbody := it.i_end - it.i_head - 1;
            emit_range (it.i_head + 1, it.i_end)
          end;
          in_func := false;
          let digest =
            if it.i_kind = Func && id >= 0 then begin
              let b = Buffer.create 160 in
              Buffer.add_string b (kept_version_str ());
              Buffer.add_subbytes b p.p_digests digest_off 32;
              Buffer.add_char b '\n';
              if ii = 0 then
                List.iter
                  (fun hex ->
                    Buffer.add_char b 'P';
                    Buffer.add_string b hex;
                    Buffer.add_char b '\n')
                  pending_digests;
              Buffer.add_char b 'K';
              Buffer.add_string b (Digest.to_hex (Digest.bytes (func_of_id id).g_kept));
              Buffer.add_string b "\nE";
              if Buffer.length extras = 0 then Buffer.add_char b '-'
              else
                Buffer.add_string b
                  (Digest.to_hex (Digest.string (Buffer.contents extras)));
              Buffer.add_char b '\n';
              Digest.to_hex (Digest.string (Buffer.contents b))
            end
            else "-"
          in
          ignore item_id;
          items :=
            {
              si_name = it.i_name;
              si_start = start;
              si_head_start = head_start;
              si_head_end = head_end;
              si_end = base + Buffer.length out - 1;
              si_nbody = !nbody;
              si_nlines = pending_lines + (it.i_head - it.i_trivia) + 1 + !nbody;
              si_head = head;
              si_digest = digest;
            }
            :: !items
        end)
      p.p_items;
    (List.rev !items, !lines, tail_pending ())
  end


(* Which re-emitted items actually moved, by emitted index.
   [overrides] is ascending in the index: the splice re-emits
   whole fragments, and a fragment's items are a contiguous
   emitted range (see [state_shape_ok]), so the verification
   reads each contiguous run's saved offsets, head digests,
   names and func digests as four batch slices instead of
   resolving every item by name. The name route cost about
   ninety small seek/read pairs per item -- a binary search
   over the sorted names (each step three blob reads), six
   offset reads, a head digest read, a binary search over the
   func digest indices -- and was the splice's largest phase
   on the ococ 187 leaf edit (0.020-0.023s CPU). The saved
   name at the positional index is still compared, so a state
   whose tables disagree misses loudly instead of verifying
   the wrong item. OCAML_SA_NO_SPLICE_POSITIONAL=1 keeps the
   per-item name lookup, the same-binary A/B. *)
let splice_positional =
  not (env_flag "OCAML_SA_NO_SPLICE_POSITIONAL")

let splice_changed_idx st overrides =
  let changed_idx = Hashtbl.create 64 in
  if not splice_positional then
    List.iter
      (fun (_, si) ->
        match name_find st si.si_name with
        | None ->
            raise (Splice_miss "re-emitted item not in saved state")
        | Some i ->
            if si.si_start <> item_off st i 0
               || si.si_head_start <> item_off st i 1
               || si.si_head_end <> item_off st i 2
               || si.si_end <> item_off st i 3
               || si.si_nbody <> item_off st i 4
               || si.si_nlines <> item_off st i 5
            then raise (Splice_miss "item offsets moved");
            if not (head_digest_eq st i si.si_head) then
              Hashtbl.replace changed_idx i ();
            match saved_func_digest_hex st i with
            | Some d when d = si.si_digest -> ()
            | Some _ -> Hashtbl.replace changed_idx i ()
            | None ->
                if si.si_digest <> "-" then
                  Hashtbl.replace changed_idx i ())
      overrides
  else begin
    (* First func-digest entry at or after an emitted index;
       the packed indices ascend in emitted order. *)
    let fd_lower_bound v =
      let lo = ref 0 and hi = ref (blob_i32_len st.ss_func_digest_idx) in
      while !lo < !hi do
        let mid = (!lo + !hi) / 2 in
        if blob_i32 st.ss_func_digest_idx mid < v then lo := mid + 1
        else hi := mid
      done;
      !lo
    in
    let i32 s o = Int32.to_int (String.get_int32_le s o) in
    let rec runs = function
      | [] -> ()
      | (a, _) :: _ as lst ->
          let rec take b acc = function
            | (i, si) :: rest when i = b -> take (b + 1) ((i, si) :: acc) rest
            | rest -> (List.rev acc, rest)
          in
          let run, rest = take a [] lst in
          let n = List.length run in
          let offs = blob_read st.ss_item_offsets (24 * a) (24 * n) in
          let heads = blob_read st.ss_head_digests (16 * a) (16 * n) in
          let noffs = blob_read st.ss_name_offs (4 * a) (4 * (n + 1)) in
          let name0 = i32 noffs 0 and name1 = i32 noffs (4 * n) in
          if name0 < 0 || name1 < name0 || name1 > blob_len st.ss_names
          then
            raise
              (Splice_miss "re-emitted item name slice out of range");
          let names = blob_read st.ss_names name0 (name1 - name0) in
          let fd_lo = fd_lower_bound a in
          let fd_hi = fd_lower_bound (a + n) in
          let fd_idx =
            blob_read st.ss_func_digest_idx (4 * fd_lo)
              (4 * (fd_hi - fd_lo))
          in
          let fd_dig =
            blob_read st.ss_func_digests (16 * fd_lo)
              (16 * (fd_hi - fd_lo))
          in
          let fd_pos = ref 0 in
          List.iteri
            (fun k (i, si) ->
              let ns = i32 noffs (4 * k) - name0 in
              let ne = i32 noffs (4 * (k + 1)) - name0 in
              let name_ok =
                ne - ns = String.length si.si_name
                &&
                let rec eq j =
                  j = ne - ns
                  || (names.[ns + j] = si.si_name.[j] && eq (j + 1))
                in
                ns >= 0 && ne <= String.length names && eq 0
              in
              if not name_ok then
                raise (Splice_miss "re-emitted item name moved");
              let o = 24 * k in
              if si.si_start <> i32 offs o
                 || si.si_head_start <> i32 offs (o + 4)
                 || si.si_head_end <> i32 offs (o + 8)
                 || si.si_end <> i32 offs (o + 12)
                 || si.si_nbody <> i32 offs (o + 16)
                 || si.si_nlines <> i32 offs (o + 20)
              then raise (Splice_miss "item offsets moved");
              if Digest.string si.si_head
                 <> String.sub heads (16 * k) 16
              then Hashtbl.replace changed_idx i ();
              while
                !fd_pos < fd_hi - fd_lo
                && i32 fd_idx (4 * !fd_pos) < i
              do
                incr fd_pos
              done;
              let saved =
                if
                  !fd_pos < fd_hi - fd_lo
                  && i32 fd_idx (4 * !fd_pos) = i
                then
                  Some
                    (Digest.to_hex
                       (String.sub fd_dig (16 * !fd_pos) 16))
                else None
              in
              match saved with
              | Some d when d = si.si_digest -> ()
              | Some _ -> Hashtbl.replace changed_idx i ()
              | None ->
                  if si.si_digest <> "-" then
                    Hashtbl.replace changed_idx i ())
            run;
          runs rest
    in
    runs overrides
  end;
  changed_idx

(* The splice attempt, before any summary is read: unchanged
   fragments keep the segment bytes the last full pass emitted,
   changed fragments and the fragment after each (whose head
   carries the changed fragment's tail trivia) are re-emitted
   from their own summaries and the saved kept set. Every
   condition that could make a reused segment stale is checked
   -- projections, layout, segment lengths, item offsets, the
   pending trivia handed to the next reused segment -- and any
   failure is a loud miss into the full pass. *)
let parse_cls_context context =
  if context = "" then []
  else
    List.map
      (fun entry ->
        let lt = String.index entry '<' in
        let gt = String.index entry '>' in
        let name = String.sub entry 0 lt in
        let src = String.sub entry (lt + 1) (gt - lt - 1) in
        let succ =
          String.sub entry (gt + 1) (String.length entry - gt - 1) = "true"
        in
        (name, ((if src = "-" then None else Some src), succ)))
      (String.split_on_char ';' context)

let try_splice ~cache_dir ~partition_budgets ~layout ~jobs ~resolve texts
    digests =
  let nfrag = Array.length texts in
  match (cache_dir, partition_budgets) with
  | Some dir, Some _ when shape_enabled && layout <> "" -> (
      let miss why =
        Printf.eprintf "ocaml-sa: dce splice: miss (%s)\n" why;
        None
      in
      try
        let loaded = shape_load cache_dir in
        dce_mark "splice state";
        match loaded with
        | None -> miss "no saved state"
        | Some st ->
            if st.ss_version <> shape_state_version then miss "state version"
            else if st.ss_binary <> Lazy.force binary_digest then
              miss "frontend binary changed"
            else if st.ss_switches <> shape_switches () then
              miss "shadow switches changed"
            else if st.ss_budgets <> partition_budgets then
              miss "chunk budgets changed"
            else if st.ss_layout <> layout then miss "slot layout changed"
            else if Array.length st.ss_seg_bounds <> nfrag + 1
                    || Array.length st.ss_digests <> nfrag
                    || Array.length st.ss_item_func_offs <> nfrag + 1
                    || Array.length st.ss_item_const_offs <> nfrag + 1
                    || Array.length st.ss_item_extern_offs <> nfrag + 1
            then miss "fragment count changed"
            else if not (state_shape_ok st) then
              miss "state tables disagree"
            else begin
              let changed =
                let acc = ref [] in
                for fi = nfrag - 1 downto 0 do
                  if st.ss_digests.(fi) <> digests.(fi) then
                    acc := fi :: !acc
                done;
                !acc
              in
              if List.length changed > 8 then
                miss "too many fragments changed"
              else
                let seg_opt = seg_check dir st.ss_seg_file st.ss_out_len in
                dce_mark "splice segments";
                match seg_opt with
                | None -> miss "segment file missing or wrong size"
                | Some seg_path -> begin
                    (* Re-emit changed fragments and the fragment
                       after each run, extending past item-less
                       fragments whose pending trivia accumulates
                       into the next segment's head. *)
                    let reemit = Array.make nfrag false in
                    List.iter
                      (fun c ->
                        reemit.(c) <- true;
                        let j = ref (c + 1) in
                        while !j < nfrag && not reemit.(!j) do
                          reemit.(!j) <- true;
                          if item_ids_len st.ss_item_func_offs !j > 0 then
                            j := nfrag
                          else incr j
                        done)
                      changed;
                    let reemit_list =
                      let acc = ref [] in
                      for fi = nfrag - 1 downto 0 do
                        if reemit.(fi) then acc := fi :: !acc
                      done;
                      !acc
                    in
                    let parsed_of = Hashtbl.create 16 in
                    let classified_of = Hashtbl.create 16 in
                    (match reemit_list with
                     | [] -> ()
                     | _ ->
                         let idx = Array.of_list reemit_list in
                         let parsed =
                           fetch ~cache_dir ~jobs
                             (Array.map
                                (fun fi ->
                                  ( "parse-"
                                    ^ cache_key
                                        [ (if fi = 0 then "first"
                                           else "later");
                                          digests.(fi) ]
                                    ^ ".dce",
                                    section_length texts.(fi),
                                    fun () ->
                                      parse_fragment ~first:(fi = 0)
                                        (section_force texts.(fi)) ))
                                idx)
                         in
                         Array.iteri
                           (fun k fi ->
                             Hashtbl.replace parsed_of fi parsed.(k))
                           idx;
                         let classified =
                           fetch ~cache_dir ~jobs
                             (Array.map
                                (fun fi ->
                                  let p = Hashtbl.find parsed_of fi in
                                  ( "cls-"
                                    ^ cache_key
                                        [ digests.(fi);
                                          st.ss_cls_contexts.(fi) ]
                                    ^ ".dce",
                                    section_length texts.(fi),
                                    fun () ->
                                      classify_fragment
                                        (section_force texts.(fi)) p
                                        ~edges:
                                          (parse_cls_context
                                             st.ss_cls_contexts.(fi)) ))
                                idx)
                         in
                         Array.iteri
                           (fun k fi ->
                             Hashtbl.replace classified_of fi
                               classified.(k))
                           idx);
                    dce_mark "splice summaries";
                    List.iter
                      (fun fi ->
                        let p = Hashtbl.find parsed_of fi in
                        let cl = Hashtbl.find classified_of fi in
                        if p.p_lead_body && nfrag > 1 then
                          raise (Splice_miss "lead body fragment");
                        if fragment_projection p cl
                           <> st.ss_projections.(fi)
                        then
                          raise
                            (Splice_miss
                               (Printf.sprintf
                                  "projection changed in fragment %d" fi));
                        if Array.length p.p_items
                           <> item_ids_len st.ss_item_func_offs fi
                        then
                          raise (Splice_miss "item count changed"))
                      changed;
                    ignore (blob_force st.ss_kept_lens);
                    let kept_off = Array.make (st.ss_nfuncs + 1) 0 in
                    for i = 0 to st.ss_nfuncs - 1 do
                      kept_off.(i + 1) <-
                        kept_off.(i) + kept_len st i
                    done;
                    let rewrites = Hashtbl.create 16 in
                    let has_rewrite = Hashtbl.create 16 in
                    List.iter
                      (fun (caller, k, res) ->
                        Hashtbl.replace has_rewrite caller ();
                        Hashtbl.replace rewrites (caller, k) res)
                      st.ss_rewrites;
                    (* The output rope: reused fragments are slices
                       of the segment file, re-emitted ones are the
                       only buffers. [out_len] is the virtual length
                       the offsets are spelled against. *)
                    let pieces = ref [] in
                    let out_len = ref 0 in
                    (* Re-emitted items by emitted index, ascending:
                       fragment [fi]'s kept items start at
                       [ss_frag_emitted_offs.(fi)] (see
                       [state_shape_ok]). *)
                    let overrides = ref [] in
                    let overrides_idx = Hashtbl.create 64 in
                    let overrides_name = Hashtbl.create 64 in
                    let seg_lines = Array.copy st.ss_seg_lines in
                    let pending = ref ("", [], "") in
                    for fi = 0 to nfrag - 1 do
                      if not reemit.(fi) then begin
                        let a = st.ss_seg_bounds.(fi) in
                        let b = st.ss_seg_bounds.(fi + 1) in
                        pieces := Seg_slice (seg_path, a, b - a) :: !pieces;
                        out_len := !out_len + (b - a)
                      end
                      else begin
                        if fi = 0 || not reemit.(fi - 1) then
                          pending :=
                            ( st.ss_pending_bytes.(fi),
                              st.ss_pending_digests.(fi),
                              st.ss_pending_extras.(fi) );
                        let pb, pd, pe = !pending in
                        let p = Hashtbl.find parsed_of fi in
                        let cl = Hashtbl.find classified_of fi in
                        let frag_item_func =
                          item_ids st.ss_item_func st.ss_item_func_offs fi
                        in
                        let item_of_func = Hashtbl.create 256 in
                        Array.iteri
                          (fun k v ->
                            if v >= 0 then
                              Hashtbl.replace item_of_func v k)
                          frag_item_func;
                        let func_of_id id =
                          let ii =
                            match Hashtbl.find_opt item_of_func id with
                            | Some ii -> ii
                            | None ->
                                raise
                                  (Splice_miss
                                     "function not in fragment")
                          in
                          let it = p.p_items.(ii) in
                          let cls = cl.cl_funcs.(ii) in
                          let fp = Option.get it.i_func in
                          { g_frag = fi; g_item = ii; g_cls = cls;
                            g_fp = fp;
                            g_live =
                              blob_get st.ss_live_funcs id <> '\x00';
                            g_kept =
                              kept_unpack_slice st.ss_kept kept_off.(id)
                                (kept_len st id);
                            g_needed = Bytes.create 0;
                            g_pa_pure = [||]; g_guards = true;
                            g_op_w =
                              (match cls with
                               | Some c ->
                                   packed_width c.c_blob c.c_op_start_off
                               | None -> 0);
                            g_operands_w =
                              (match cls with
                               | Some c ->
                                   packed_width c.c_blob c.c_operands_off
                               | None -> 0);
                            g_load_w =
                              (match cls with
                               | Some c ->
                                   packed_width c.c_blob c.c_load_off
                               | None -> 0);
                            g_byreg_start_w =
                              (match cls with
                               | Some c ->
                                   packed_width c.c_blob
                                     c.c_by_reg_start_off
                               | None -> 0);
                            g_byreg_w =
                              (match cls with
                               | Some c ->
                                   packed_width c.c_blob c.c_by_reg_off
                               | None -> 0);
                            g_refstart_w = packed_width fp.fp_blob 0;
                            g_refs_w =
                              packed_width fp.fp_blob fp.fp_refs_off }
                        in
                        let seg_start = !out_len in
                        let frag_out =
                          Buffer.create
                            (max 65536
                               (st.ss_seg_bounds.(fi + 1)
                                - st.ss_seg_bounds.(fi)))
                        in
                        let items, lines, pending_out =
                          emit_fragment_splice ~resolve
                            ~text:(section_force texts.(fi)) ~p
                            ~item_func:frag_item_func
                            ~item_const:
                              (item_ids st.ss_item_const
                                 st.ss_item_const_offs fi)
                            ~item_extern:
                              (item_ids st.ss_item_extern
                                 st.ss_item_extern_offs fi)
                            ~func_of_id
                            ~live_consts:(blob_force st.ss_live_consts)
                            ~live_externs:(blob_force st.ss_live_externs)
                            ~rewrites
                            ~has_rewrite ~pending_bytes:pb
                            ~pending_digests:pd ~pending_extras:pe
                            ~include_preamble:(fi = 0) ~base:seg_start
                            ~out:frag_out
                        in
                        let lines =
                          if fi = nfrag - 1 then begin
                            let pb', _, _ = pending_out in
                            Buffer.add_string frag_out pb';
                            let n = ref 0 in
                            String.iter
                              (fun c -> if c = '\n' then incr n)
                              pb';
                            lines + !n
                          end
                          else lines
                        in
                        if Buffer.length frag_out
                           <> st.ss_seg_bounds.(fi + 1)
                              - st.ss_seg_bounds.(fi)
                        then
                          raise
                            (Splice_miss
                               "segment length moved (output offsets \
                                moved)");
                        pieces := Buf_piece frag_out :: !pieces;
                        out_len := seg_start + Buffer.length frag_out;
                        seg_lines.(fi) <- lines;
                        List.iteri
                          (fun k si ->
                            let i = st.ss_frag_emitted_offs.(fi) + k in
                            overrides := (i, si) :: !overrides;
                            Hashtbl.replace overrides_idx i si;
                            if not splice_positional then
                              Hashtbl.replace overrides_name si.si_name
                                si)
                          items;
                        pending := pending_out;
                        if fi + 1 < nfrag && not reemit.(fi + 1) then begin
                          let pb', pd', pe' = pending_out in
                          if pb' <> st.ss_pending_bytes.(fi + 1)
                             || pd' <> st.ss_pending_digests.(fi + 1)
                             || pe' <> st.ss_pending_extras.(fi + 1)
                          then
                            raise
                              (Splice_miss
                                 "pending trivia into reused segment \
                                  moved")
                        end
                      end
                    done;
                    dce_mark "splice emit";
                    if !out_len <> st.ss_out_len then
                      miss "output length moved"
                    else begin
                      (* Only re-emitted items can have moved: verify
                         their offsets against the saved table and
                         mark the ones whose head or digest actually
                         changed, instead of rebuilding three
                         whole-program lists to compare. *)
                      let changed_idx =
                        splice_changed_idx st (List.rev !overrides)
                      in
                      let rope =
                        { o_len = !out_len;
                          o_pieces = List.rev !pieces }
                      in
                      let seg_ic = lazy (open_in_bin seg_path) in
                      dce_mark "splice changed";
                      match
                        partition_reuse st !out_len
                          (output_sub rope 0 st.ss_preamble_end)
                          ~offsets_ok:true ~changed:changed_idx
                          ~head_of:(fun i ->
                            match
                              if splice_positional then
                                Hashtbl.find_opt overrides_idx i
                              else
                                Hashtbl.find_opt overrides_name
                                  (name_at st i)
                            with
                            | Some si -> Some si.si_head
                            | None -> seg_head_text st seg_ic i)
                          ~digest_of:(fun i ->
                            match
                              if splice_positional then
                                Hashtbl.find_opt overrides_idx i
                              else
                                Hashtbl.find_opt overrides_name
                                  (name_at st i)
                            with
                            | Some si ->
                                if si.si_digest = "-" then None
                                else Some si.si_digest
                            | None -> saved_func_digest_hex st i)
                      with
                      | None -> miss "partition reuse refused"
                      | Some index ->
                          Printf.eprintf
                            "ocaml-sa: dce splice: hit (segments \
                             reused, %d fragments changed, %d \
                             re-emitted)\n"
                            (List.length changed)
                            (List.length reemit_list);
                          let stats =
                              { lines_before =
                                  Array.fold_left ( + ) 0
                                    st.ss_frag_nlines;
                                lines_after =
                                  Array.fold_left ( + ) 0 seg_lines;
                                funcs_before = st.ss_nfuncs;
                                funcs_after =
                                  st.ss_counts.(0);
                                consts_before = st.ss_nconsts;
                                consts_after =
                                  st.ss_counts.(1);
                                externs_before = st.ss_nexterns;
                                externs_after =
                                  st.ss_counts.(2);
                                slots_live = st.ss_counts.(3);
                                slots_total = st.ss_counts.(4);
                                init_removed = st.ss_init_removed;
                                warnings = st.ss_warnings;
                                summaries_hit = !summary_hits;
                                summaries_missed = !summary_misses }
                          in
                          dce_mark "splice counts";
                          Some (rope, stats, Some index)
                    end
                  end
            end
      with
      | Splice_miss why -> miss why
      | exn -> miss ("exception: " ^ Printexc.to_string exn))
  | _ -> None


(* Each section carries its digest when the caller already knows
   it. The link's sections are unit
   fragments, and a fragment that came out of the unit cache carries
   its sections' digests with it, so an edit build does not re-hash
   170MB of text that has not moved just to learn which summaries to
   read. [None] for a section (the runtime, main) hashes it here.
   [sa_digest] is false when the output streams straight to the
   splitter: the index header then carries "-" instead of the whole
   file's md5, because nobody downstream is going to check a file
   that was never written, and hashing 150MB to fill a field with no
   reader was one of the two whole-program hashes an edit paid.
   [partition_budgets] is set exactly when the output streams to
   the splitter with those chunk budgets: the index is then the
   version 4 partition above instead of version 3 items, and a
   partition this pass cannot spell travels as no index at all. *)
let rec eliminate_texts ?cache_dir ?(sa_digest = true)
    ?partition_budgets ?(layout = "") ~jobs ~resolve sections =
  let sections = List.filter (fun s -> section_length s > 0) sections in
  let sections =
    if sections = [] then [ section_of_string "" ] else sections
  in
  (* Fragments meet at line boundaries in everything the link emits.
     If one ever does not, the concatenated file has a line no
     fragment has, and the honest move is to analyse that file. *)
  let rec boundaries_ok = function
    | [] | [ _ ] -> true
    | t :: rest -> section_last t = Some '\n' && boundaries_ok rest
  in
  if not (boundaries_ok sections) then
    eliminate_texts ?cache_dir ~sa_digest ?partition_budgets ~layout ~jobs
      ~resolve
      [ section_of_string
          (String.concat "" (List.map section_force sections)) ]
  else begin
    dce_t0 := Sys.time (); dce_w0 := Unix.gettimeofday ();
    dce_a0 := Gc.allocated_bytes ();
    summary_hits := 0;
    summary_misses := 0;
    let texts = Array.of_list sections in
    let nfrag = Array.length texts in
    let digests =
      Array.map
        (fun s ->
          match section_digest s with
          | Some d -> d
          | None -> content_digest (section_force s))
        texts
    in
    dce_mark "digest";
    match
      try_splice ~cache_dir ~partition_budgets ~layout ~jobs ~resolve
        texts digests
    with
    | Some result -> result
    | None ->
    (* The full pass reads every section; forcing here, after the
       splice has had its chance, is what keeps a hit from paying
       for text it never touches. *)
    let texts = Array.map section_force texts in
    let parsed =
      fetch ~cache_dir ~jobs
        (Array.mapi
           (fun i t ->
             ( "parse-"
               ^ cache_key [ (if i = 0 then "first" else "later"); digests.(i) ]
               ^ ".dce",
               String.length t,
               fun () -> parse_fragment ~first:(i = 0) t ))
           texts)
    in
    dce_mark "parse summaries";
    if
      nfrag > 1
      && Array.exists (fun p -> p.p_lead_body) parsed
    then
      eliminate_texts ?cache_dir ~sa_digest ?partition_budgets ~layout
        ~jobs ~resolve
        [ section_of_string (String.concat "" (Array.to_list texts)) ]
    else
      eliminate_parsed ~cache_dir ~sa_digest ?partition_budgets ~layout
        ~jobs ~resolve texts digests parsed
  end

and eliminate_parsed ~cache_dir ~sa_digest ?partition_budgets ~layout
    ~jobs ~resolve texts digests parsed =
  let nfrag = Array.length texts in
  let warnings = ref [] in
  let warn w = if not (List.mem w !warnings) then warnings := w :: !warnings in
  (* The program's tables. A duplicate function keeps the first
     definition in the table and the later one whole as an unknown
     item; duplicate consts and externs keep the last, which is what
     the whole-file pass did and therefore what the output must do. *)
  let func_id = Hashtbl.create 4096 in
  let func_list = ref [] in
  let const_id = Hashtbl.create 4096 in
  let const_list = ref [] in
  let extern_id = Hashtbl.create 64 in
  let extern_list = ref [] in
  let unknowns = ref [] in
  let nfuncs = ref 0 and nconsts = ref 0 and nexterns = ref 0 in
  let item_func =
    Array.map (fun p -> Array.make (Array.length p.p_items) (-1)) parsed
  in
  (* Const and extern ids per item, filled where the tables are
     built: emit used to hash every const's name again to learn the
     id this pass had already assigned it, 60k hash lookups on the
     big target to answer a question the table walk just answered. *)
  let item_const =
    Array.map (fun p -> Array.make (Array.length p.p_items) (-1)) parsed
  in
  let item_extern =
    Array.map (fun p -> Array.make (Array.length p.p_items) (-1)) parsed
  in
  Array.iteri
    (fun fi p ->
      Array.iteri
        (fun ii it ->
          match it.i_kind with
          | Func ->
              if Hashtbl.mem func_id it.i_name then begin
                warn
                  (Printf.sprintf
                     "duplicate function %s; the later one is kept whole \
                      as an unknown item"
                     it.i_name);
                unknowns := (fi, ii) :: !unknowns
              end
              else begin
                let id = !nfuncs in
                incr nfuncs;
                Hashtbl.add func_id it.i_name id;
                item_func.(fi).(ii) <- id;
                func_list := (fi, ii) :: !func_list
              end
          | Const when it.i_end = it.i_head + 1 ->
              (match Hashtbl.find_opt const_id it.i_name with
               | Some id -> item_const.(fi).(ii) <- id
               | None ->
                   item_const.(fi).(ii) <- !nconsts;
                   Hashtbl.add const_id it.i_name !nconsts;
                   incr nconsts;
                   const_list := (fi, ii) :: !const_list)
          | Extern when it.i_end = it.i_head + 1 ->
              (match Hashtbl.find_opt extern_id it.i_name with
               | Some id -> item_extern.(fi).(ii) <- id
               | None ->
                   item_extern.(fi).(ii) <- !nexterns;
                   Hashtbl.add extern_id it.i_name !nexterns;
                   incr nexterns;
                   extern_list := (fi, ii) :: !extern_list)
          | _ -> unknowns := (fi, ii) :: !unknowns)
        p.p_items)
    parsed;
  let funcs_at = Array.of_list (List.rev !func_list) in
  let consts_at = Array.of_list (List.rev !const_list) in
  let externs_at = Array.of_list (List.rev !extern_list) in
  (* Last duplicate wins for consts and externs. *)
  Array.iteri
    (fun fi p ->
      Array.iteri
        (fun ii it ->
          match it.i_kind with
          | Const when it.i_end = it.i_head + 1 ->
              consts_at.(Hashtbl.find const_id it.i_name) <- (fi, ii)
          | Extern when it.i_end = it.i_head + 1 ->
              externs_at.(Hashtbl.find extern_id it.i_name) <- (fi, ii)
          | _ -> ())
        p.p_items)
    parsed;
  let item_of (fi, ii) = parsed.(fi).p_items.(ii) in
  (* Carry edges come from the initialization calls themselves: a
     chunk whose carry argument is the register an earlier chunk
     answered with is that chunk's successor. Nothing about names or
     unit boundaries is assumed, so a unit that splits differently
     still links up. A large program's calls sit in segment functions
     rather than main, and a segment is transparent here: the carry a
     segment answers with is whatever its last call answered with,
     and the carry it was handed is whatever its own call site
     passed, so following a register through those two seams reaches
     the chunk that actually produced the block. A register that is
     neither a call result nor a segment's carry is a unit's fresh
     immediate, which has no producer. *)
  let init_calls = ref [] in
  Array.iteri
    (fun id at ->
      let it = item_of at in
      List.iter
        (fun (k, res, callee, carry) ->
          init_calls := (id, it.i_name, k, res, callee, carry) :: !init_calls)
        (Option.get it.i_func).fp_init_calls)
    funcs_at;
  let init_calls = List.rev !init_calls in
  let by_result = Hashtbl.create 64 and site_of = Hashtbl.create 64 in
  List.iter
    (fun (_, caller, _, res, callee, carry) ->
      Hashtbl.replace by_result (caller, res) callee;
      Hashtbl.replace site_of callee (caller, carry))
    init_calls;
  let func_item name =
    Option.map (fun id -> item_of funcs_at.(id)) (Hashtbl.find_opt func_id name)
  in
  let func_head_params name =
    (* The carry parameter is the second parameter spelled in the
       head line; summaries do not store parameter names. *)
    Option.bind (Hashtbl.find_opt func_id name) (fun id ->
        let fi, ii = funcs_at.(id) in
        let it = parsed.(fi).p_items.(ii) in
        match params_of (line_string texts.(fi) parsed.(fi) it.i_head) with
        | [ _; c ] -> Some c
        | _ -> None)
  in
  let rec carry_source fuel caller reg =
    if fuel <= 0 then None
    else
      match Hashtbl.find_opt by_result (caller, reg) with
      | Some callee when is_segment callee ->
          Option.bind
            (Option.bind (func_item callee) (fun it ->
                 (Option.get it.i_func).fp_return_reg))
            (carry_source (fuel - 1) callee)
      | Some callee -> Some callee
      | None ->
          let carry_param = func_head_params caller in
          if is_segment caller && carry_param = Some reg then
            Option.bind (Hashtbl.find_opt site_of caller) (fun (c, carry) ->
                carry_source (fuel - 1) c carry)
          else None
  in
  let edge_in = Hashtbl.create 64 and edge_out = Hashtbl.create 64 in
  List.iter
    (fun (_, caller, _, _, callee, carry) ->
      if not (is_segment callee) then
        match carry_source 10000 caller carry with
        | Some src when src <> callee ->
            Hashtbl.replace edge_in callee src;
            Hashtbl.replace edge_out src callee
        | _ -> ())
    init_calls;
  dce_mark "tables+edges";
  (* Classification, with the fragment's carry context spelled out in
     the key. A fragment whose chunks chain the same way in another
     program shares its summary; one whose chain moved does not. *)
  let cls_contexts = Array.make nfrag "" in
  let classified =
    fetch ~cache_dir ~jobs
      (Array.mapi
         (fun fi t ->
           let edges, context =
             classify_context parsed.(fi) (fun name ->
                 (Hashtbl.find_opt edge_in name, Hashtbl.mem edge_out name))
           in
           cls_contexts.(fi) <- context;
           ( classify_key digests.(fi) context,
             String.length t,
             fun () -> classify_fragment t parsed.(fi) ~edges ))
         texts)
  in
  dce_mark "classify summaries";
  (* Slots become program numbers here and nowhere earlier. *)
  let slot_id = Hashtbl.create 4096 and nslots = ref 0 in
  let slot_global =
    Array.map
      (fun cl ->
        Array.map
          (fun name ->
            match Hashtbl.find_opt slot_id name with
            | Some i -> i
            | None ->
                let i = !nslots in
                incr nslots;
                Hashtbl.add slot_id name i;
                i)
          cl.cl_slots)
      classified
  in
  let classification_of id =
    let fi, ii = funcs_at.(id) in
    classified.(fi).cl_funcs.(ii)
  in
  (* Each fragment's distinct reference names, resolved against this
     program's tables once. [ref_at] answers an @name: a function id,
     or an extern id encoded as [-id-2], or [-1] for neither.
     [ref_amp] answers an &name: a const id or [-1]. The worklist
     and the index then read integers where they used to hash a
     string per occurrence. *)
  (* One pass over the distinct names for both tables: the two
     maps walked the same arrays and hashed every name twice. *)
  let ref_at = Array.make nfrag [||] and ref_amp = Array.make nfrag [||] in
  Array.iteri
    (fun fi p ->
      let n = Array.length p.p_ref_names in
      let at = Array.make n (-1) and amp = Array.make n (-1) in
      for rid = 0 to n - 1 do
        let name = p.p_ref_names.(rid) in
        (match Hashtbl.find_opt func_id name with
         | Some id -> at.(rid) <- id
         | None ->
             Option.iter
               (fun e -> at.(rid) <- -e - 2)
               (Hashtbl.find_opt extern_id name));
        Option.iter
          (fun c -> amp.(rid) <- c)
          (Hashtbl.find_opt const_id name)
      done;
      ref_at.(fi) <- at;
      ref_amp.(fi) <- amp)
    parsed;
  let is_init_func =
    Array.map
      (fun at -> starts_with (item_of at).i_name "ocaml_init_")
      funcs_at
  in
  let funcs =
    Array.mapi
      (fun id (fi, ii) ->
        let it = parsed.(fi).p_items.(ii) in
        let cls = classification_of id in
        let fp = Option.get it.i_func in
        { g_frag = fi; g_item = ii; g_cls = cls;
          g_fp = fp; g_live = false;
          g_kept = Bytes.make (it.i_end - it.i_head - 1) '\x00';
          g_needed =
            Bytes.make
              (match cls with Some c -> c.c_nregs | None -> 0)
              '\x00';
          g_pa_pure = [||]; g_guards = false;
          g_op_w = (match cls with Some c -> packed_width c.c_blob c.c_op_start_off | None -> 0);
          g_operands_w =
            (match cls with Some c -> packed_width c.c_blob c.c_operands_off | None -> 0);
          g_load_w = (match cls with Some c -> packed_width c.c_blob c.c_load_off | None -> 0);
          g_byreg_start_w =
            (match cls with Some c -> packed_width c.c_blob c.c_by_reg_start_off | None -> 0);
          g_byreg_w =
            (match cls with Some c -> packed_width c.c_blob c.c_by_reg_off | None -> 0);
          g_refstart_w = packed_width fp.fp_blob 0;
          g_refs_w = packed_width fp.fp_blob fp.fp_refs_off })
      funcs_at
  in
  let live_consts = Array.make (Array.length consts_at) false in
  let live_externs = Array.make (Array.length externs_at) false in
  let live_slots = Array.make !nslots false in
  let seen_slots = Array.make !nslots false in
  let slot_stores = Array.make !nslots [] in
  let slots_all = ref false in
  let carry_live = Hashtbl.create 64 in
  let carry_stores = Hashtbl.create 64 in
  let carry_all = Array.make (Array.length funcs) false in
  let init_refs = Hashtbl.create 64 in
  (* The stack is an array of triples rather than a list of variants:
     millions of instructions push millions of actions, and the old
     list allocated a variant and a cons for every one.
     Tags: 0 function, 1 const, 2 slot, 3 carry (chunk, offset),
     4 instruction (function, line), 5 register (function, register). *)
  let stack = ref (Array.make (3 * 4096) 0) and sp = ref 0 in
  let[@inline] push tag a b =
    if !sp + 3 > Array.length !stack then begin
      let bigger = Array.make (2 * Array.length !stack) 0 in
      Array.blit !stack 0 bigger 0 !sp;
      stack := bigger
    end;
    !stack.(!sp) <- tag;
    !stack.(!sp + 1) <- a;
    !stack.(!sp + 2) <- b;
    sp := !sp + 3;
  in
  (* Facts are marked when they are queued, not when they are
     popped, so a fact already known never enters the stack again.
     Census on the big target's steady edit: 435k function pushes
     for 25k activations, 4.80M register pushes for 1.73M needed
     registers, 110k const and 39k slot pushes for 52k and 3.6k --
     the duplicates were about 3.5M of the 9.4M stack triples, each
     pushed, popped and checked to learn nothing. Instruction
     pushes were already almost all firsts (4,027,472 for
     4,026,779 kept), and marking there too is what lets the pop
     side process unconditionally. The closure is the same set of
     monotone facts either way; only the order facts are first
     processed in can move, because a duplicate used to pop ahead
     of the first push it duplicated. *)
  let[@inline] push_func id =
    if not funcs.(id).g_live then begin
      funcs.(id).g_live <- true;
      push 0 id 0
    end
  in
  let[@inline] push_const id =
    if not live_consts.(id) then begin
      live_consts.(id) <- true;
      push 1 id 0
    end
  in
  let[@inline] push_slot id =
    if not live_slots.(id) then begin
      live_slots.(id) <- true;
      push 2 id 0
    end
  in
  let[@inline] push_instr f k =
    let g = funcs.(f) in
    if Bytes.unsafe_get g.g_kept k = '\x00' then begin
      Bytes.unsafe_set g.g_kept k '\x01';
      push 4 f k
    end
  in
  let[@inline] push_reg f r =
    let g = funcs.(f) in
    if Bytes.unsafe_get g.g_needed r = '\x00' then begin
      Bytes.unsafe_set g.g_needed r '\x01';
      push 5 f r
    end
  in
  let trip_slots why =
    if not !slots_all then begin
      slots_all := true;
      warn
        ("every global slot counts as live: " ^ why
       ^ " (unreachable functions still go; read the helper and add \
          it to the audited list in bin/dce.ml if it only touches the \
          buffer's own layout)");
      Array.iter (List.iter (fun (f, k) -> push_instr f k)) slot_stores
    end
  in
  let trip_carry id why =
    if not carry_all.(id) then begin
      carry_all.(id) <- true;
      warn
        (Printf.sprintf "every carry field of %s counts as live: %s"
           (item_of funcs_at.(id)).i_name why);
      Hashtbl.iter
        (fun (c, _) stores ->
          if c = id then List.iter (fun (f, k) -> push_instr f k) stores)
        carry_stores
    end
  in
  let apply_guards id =
    if not funcs.(id).g_guards then begin
      funcs.(id).g_guards <- true;
      match funcs.(id).g_cls with
      | None -> ()
      | Some c ->
          Option.iter trip_slots c.c_slot_guard;
          List.iter
            (fun (chunk, why) ->
              Option.iter
                (fun cid -> trip_carry cid why)
                (Hashtbl.find_opt func_id chunk))
            c.c_carry_guards
    end
  in
  (* Purity over the summaries. A cycle answers false: outline helpers
     form a tree, so a cycle means the shape changed under us. Every
     dependency is probed even when the helper's own lines already
     failed, because the old pass classified them all and their guards
     fired either way. *)
  let pure_state = Array.make (Array.length funcs) 0 in
  let rec pure_part id =
    match pure_state.(id) with
    | 3 -> true
    | 1 | 2 -> false
    | _ -> (
        pure_state.(id) <- 1;
        apply_guards id;
        let r =
          match funcs.(id).g_cls with
          | None -> false
          | Some c ->
              let deps =
                List.map
                  (fun name ->
                    match Hashtbl.find_opt func_id name with
                    | Some d -> pure_part d
                    | None -> false)
                  c.c_pure_deps
              in
              c.c_pure_base && List.for_all (fun x -> x) deps
        in
        pure_state.(id) <- (if r then 3 else 2);
        r)
  in
  let push_ref name =
    match Hashtbl.find_opt func_id name with
    | Some id -> push_func id
    | None ->
        Option.iter
          (fun e -> live_externs.(e) <- true)
          (Hashtbl.find_opt extern_id name)
  in
  let push_amp name =
    Option.iter push_const (Hashtbl.find_opt const_id name)
  in
  let push_ref_id fi rid =
    let v = ref_at.(fi).(rid) in
    if v >= 0 then push_func v
    else if v <= -2 then live_externs.(-v - 2) <- true
  in
  let push_amp_id fi rid =
    let c = ref_amp.(fi).(rid) in
    if c >= 0 then push_const c
  in
  let push_func_refs fi fp =
    for i = 0 to fp.fp_emit_off - fp.fp_kind_off - 1 do
      let rid = packed_get_at fp.fp_blob fp.fp_refs_off i in
      if Char.code (Bytes.unsafe_get fp.fp_blob (fp.fp_kind_off + i)) = 2
      then push_amp_id fi rid
      else push_ref_id fi rid
    done
  in
  let activate id =
    let g = funcs.(id) in
    let fi = g.g_frag and it = item_of funcs_at.(id) in
    match g.g_cls with
    | Some c when !current_mode = Std ->
        (* Standard reachability: the whole live function stays,
           every reference it spells is an edge, and no line,
           slot store, carry store or shadow entry inside it is
           second-guessed. Slot stores are still counted so the
           stats line means the same thing in both modes. *)
        Bytes.fill g.g_kept 0 (Bytes.length g.g_kept) '\x01';
        for k = 0 to c.c_arg_off - 1 do
          if Char.code (Bytes.unsafe_get c.c_blob k) = cls_slot_store then begin
            let s =
              slot_global.(fi).(packed_get_signed_at c.c_blob c.c_arg_off k)
            in
            seen_slots.(s) <- true;
            live_slots.(s) <- true
          end
        done;
        push_func_refs fi g.g_fp
    | Some c ->
        apply_guards id;
        g.g_pa_pure <-
          Array.map
            (fun (_, target) ->
              match Hashtbl.find_opt func_id target with
              | Some d -> pure_part d
              | None -> false)
            c.c_pa;
        for k = 0 to c.c_arg_off - 1 do
          let tag = Char.code (Bytes.unsafe_get c.c_blob k) in
          (* Pure, shadow and fresh lines -- most of a generated
             function -- wait on their register and need nothing
             here; they fall through first so the scan does not
             ask five questions of every line. *)
          if (tag >= cls_pure && tag <= cls_fresh
              && tag <> cls_slot_store && tag <> cls_carry_store)
             || tag = cls_reload then ()
          else if tag = cls_trivia then Bytes.unsafe_set g.g_kept k '\x01'
          else if tag = cls_root || tag = cls_clear then push_instr id k
          else if tag = cls_apply
                  && not g.g_pa_pure.(packed_get_signed_at c.c_blob c.c_arg_off k) then
            push_instr id k
          else if tag = cls_slot_store then begin
            let s = slot_global.(fi).(packed_get_signed_at c.c_blob c.c_arg_off k) in
            seen_slots.(s) <- true;
            slot_stores.(s) <- (id, k) :: slot_stores.(s);
            if !slots_all || live_slots.(s) then push_instr id k
          end
          else if tag = cls_carry_store then begin
            let key = (id, packed_get_signed_at c.c_blob c.c_arg_off k) in
            Hashtbl.replace carry_stores key
              ((id, k)
               :: Option.value (Hashtbl.find_opt carry_stores key)
                    ~default:[]);
            if carry_all.(id) || Hashtbl.mem carry_live key then push_instr id k
          end
        done
    | None ->
        (* Hand-written runtime, or a generated function whose shape
           changed: whole or not at all. A runtime function that
           knows where the globals start and is not one of the two
           audited ones trips the slot guard, because it may be
           reading slots by a computed offset. *)
        Bytes.fill g.g_kept 0 (Bytes.length g.g_kept) '\x01';
        let fp = g.g_fp in
        if fp.fp_globals_line >= 0 && not (List.mem it.i_name globals_aware)
        then
          trip_slots
            (Printf.sprintf "runtime function %s mentions the global area (%s)"
               it.i_name
               (trim
                  (line_string texts.(fi) parsed.(fi)
                     (it.i_head + 1 + fp.fp_globals_line))));
        push_func_refs fi fp
  in
  (* Shape-gated reuse: projections first, then the saved state.
     A hit installs the saved fixed point and skips the roots, the
     worklist and init-removal below; a miss says why and runs
     them. Emission runs either way on the new text. *)
  let projections =
    Array.mapi
      (fun fi p -> fragment_projection p classified.(fi))
      parsed
  in
  dce_mark "shape-projection";
  let removed_init = ref [] in
  let rewrites = Hashtbl.create 16 in
  let has_rewrite = Array.make (Array.length funcs) false in
  let shape_hit =
    if not shape_enabled then begin
      if cache_dir <> None then
        Printf.eprintf "ocaml-sa: dce shape: off (OCAML_SA_SHAPE_DCE=0)\n";
      None
    end
    else if cache_dir = None || partition_budgets = None then None
    else
      match shape_load cache_dir with
      | None ->
          Printf.eprintf "ocaml-sa: dce shape: miss (no saved state)\n";
          None
      | Some st ->
          let miss why =
            Printf.eprintf "ocaml-sa: dce shape: miss (%s)\n" why;
            None
          in
          if st.ss_version <> shape_state_version then miss "state version"
          else if st.ss_binary <> Lazy.force binary_digest then
            miss "frontend binary changed"
          else if st.ss_switches <> shape_switches () then
            miss "shadow switches changed"
          else if st.ss_budgets <> partition_budgets then
            miss "chunk budgets changed"
          else if Array.length st.ss_projections <> nfrag then
            miss "fragment count changed"
          else if st.ss_nfuncs <> Array.length funcs
                  || st.ss_nconsts <> Array.length consts_at
                  || st.ss_nexterns <> Array.length externs_at
                  || st.ss_nslots <> !nslots
          then miss "program tables changed size"
          else begin
            let changed = ref 0 in
            let proj_diff = ref (-1) in
            for fi = 0 to nfrag - 1 do
              if st.ss_digests.(fi) <> digests.(fi) then incr changed;
              if st.ss_projections.(fi) <> projections.(fi)
                 && !proj_diff < 0
              then proj_diff := fi
            done;
            (* The shape path consumes these tables whole; forcing
               them here, inside the guard, turns a torn blob into
               the same loud miss a torn Marshal value was, before
               any of it is installed. *)
            let kept_lens_ok =
              try
                blob_len st.ss_kept_lens = 4 * Array.length funcs
                && Array.length st.ss_digests = nfrag
                && state_shape_ok st
                && begin
                     ignore (blob_force st.ss_kept_lens);
                     ignore (blob_force st.ss_kept);
                     ignore (blob_force st.ss_live_funcs);
                     ignore (blob_force st.ss_live_consts);
                     ignore (blob_force st.ss_live_externs);
                     ignore (blob_force st.ss_slots_live);
                     ignore (blob_force st.ss_slots_seen);
                     true
                   end
                && Array.for_all
                     (fun (i, g) -> Bytes.length g.g_kept = kept_len st i)
                     (Array.mapi (fun i g -> (i, g)) funcs)
                && blob_len st.ss_kept
                   = kept_packed_len
                       (Array.fold_left
                          (fun a g -> a + Bytes.length g.g_kept)
                          0 funcs)
              with _ -> false
            in
            if !proj_diff >= 0 then
              miss
                (Printf.sprintf "projection changed in fragment %d"
                   !proj_diff)
            else if not kept_lens_ok then miss "kept bitmap shape changed"
            else begin
              let off = ref 0 in
              Array.iteri
                (fun id g ->
                  g.g_live <- blob_get st.ss_live_funcs id <> '\x00';
                  kept_unpack_into st.ss_kept !off g.g_kept;
                  off := !off + Bytes.length g.g_kept)
                funcs;
              Array.iteri
                (fun i _ ->
                  live_consts.(i) <- blob_get st.ss_live_consts i <> '\x00')
                live_consts;
              Array.iteri
                (fun i _ ->
                  live_externs.(i) <-
                    blob_get st.ss_live_externs i <> '\x00')
                live_externs;
              Array.iteri
                (fun i _ ->
                  live_slots.(i) <- blob_get st.ss_slots_live i <> '\x00';
                  seen_slots.(i) <- blob_get st.ss_slots_seen i <> '\x00')
                live_slots;
              slots_all := st.ss_slots_all;
              removed_init := st.ss_init_removed;
              List.iter
                (fun (caller, k, res) ->
                  has_rewrite.(caller) <- true;
                  Hashtbl.replace rewrites (caller, k) res)
                st.ss_rewrites;
              List.iter warn st.ss_warnings;
              Printf.eprintf
                "ocaml-sa: dce shape: hit (kept+partition reused, %d \
                 fragments changed)\n"
                !changed;
              Some st
            end
          end
  in
  if shape_hit = None then begin
  (* Unknown items are roots with all their references, so a shape a
     later section adds -- a Marshal code table is the obvious one --
     keeps whatever it names until someone teaches this pass what it
     is. *)
  List.iter
    (fun ((fi, ii) as at) ->
      let it = item_of at in
      let p = parsed.(fi) in
      for i = packed_get p.p_head_ref_start ii
          to packed_get p.p_head_ref_start (ii + 1) - 1 do
        let v = packed_get p.p_head_refs i in
        if v land 3 = 2 then push_amp_id fi (v lsr 2)
        else push_ref_id fi (v lsr 2)
      done;
      List.iter
        (fun (kind, name) -> if kind = 2 then push_amp name else push_ref name)
        it.i_body_refs;
      (* A duplicate function is an unknown item with a function body,
         and its references live in the function summary. *)
      Option.iter (push_func_refs fi) it.i_func)
    !unknowns;
  (match Hashtbl.find_opt func_id "main" with
   | Some id -> push_func id
   | None -> warn "no main in the generated SA; nothing is removed");
  let edge_in_id =
    Array.map
      (fun at ->
        match Hashtbl.find_opt edge_in (item_of at).i_name with
        | Some src -> Option.value (Hashtbl.find_opt func_id src) ~default:(-1)
        | None -> -1)
      funcs_at
  in
  while !sp > 0 do
    sp := !sp - 3;
    let tag = !stack.(!sp) and a = !stack.(!sp + 1) and b = !stack.(!sp + 2) in
    if tag = 0 then activate a
    else if tag = 1 then begin
      (* A vtable const is the only way code becomes a value, so
         this edge is the whole closure story: partial application
         copies a closure that already exists, the trampoline calls
         through field 0, and a functor or a first-class package is
         a block of words whose closures were built somewhere kept. *)
      let fi, ii = consts_at.(a) in
      let p = parsed.(fi) in
      for i = packed_get p.p_head_ref_start ii
          to packed_get p.p_head_ref_start (ii + 1) - 1 do
        let v = packed_get p.p_head_refs i in
        if v land 3 <> 2 then push_ref_id fi (v lsr 2)
      done
    end
    else if tag = 2 then begin
      List.iter (fun (f, k) -> push_instr f k) slot_stores.(a)
    end
    else if tag = 3 then begin
      if not (Hashtbl.mem carry_live (a, b)) then begin
        Hashtbl.add carry_live (a, b) ();
        List.iter
          (fun (f, k) -> push_instr f k)
          (Option.value (Hashtbl.find_opt carry_stores (a, b)) ~default:[])
      end
    end
    else if tag = 5 then begin
      let g = funcs.(a) in
      let c = Option.get g.g_cls in
      for i = packed_get_w c.c_blob c.c_by_reg_start_off g.g_byreg_start_w b
          to packed_get_w c.c_blob c.c_by_reg_start_off g.g_byreg_start_w (b + 1) - 1 do
        push_instr a (packed_get_w c.c_blob c.c_by_reg_off g.g_byreg_w i)
      done
    end
    else begin
      let g = funcs.(a) in
      let c = Option.get g.g_cls in
      for i = packed_get_w c.c_blob c.c_op_start_off g.g_op_w b
          to packed_get_w c.c_blob c.c_op_start_off g.g_op_w (b + 1) - 1 do
        push_reg a (packed_get_w c.c_blob c.c_operands_off g.g_operands_w i)
      done;
      let fp = g.g_fp in
      for i = packed_get_w fp.fp_blob 0 g.g_refstart_w b
          to packed_get_w fp.fp_blob 0 g.g_refstart_w (b + 1) - 1 do
        let rid = packed_get_w fp.fp_blob fp.fp_refs_off g.g_refs_w i in
        if Char.code (Bytes.unsafe_get fp.fp_blob (fp.fp_kind_off + i)) = 2
        then push_amp_id g.g_frag rid
        else begin
          let v = ref_at.(g.g_frag).(rid) in
          if v >= 0 then begin
            if is_init_func.(v) then
              Hashtbl.replace init_refs v
                ((a, b)
                 :: Option.value (Hashtbl.find_opt init_refs v) ~default:[]);
            push_func v
          end
          else if v <= -2 then live_externs.(-v - 2) <- true
        end
      done;
      let load = packed_get_signed_w c.c_blob c.c_load_off g.g_load_w b in
      if load > 0 then push_slot slot_global.(g.g_frag).(load - 1)
      else if load < 0 && edge_in_id.(a) >= 0 then
        push 3 edge_in_id.(a)
          (packed_get_signed_at c.c_blob c.c_carry_loads_off (-load - 1))
    end
  done;
  end;
  dce_mark "worklist";

  (* Initialization chunks with nothing left in them. The criteria are
     deliberately literal: a shadow frame, at most the allocation or
     immediate it answers with, its mirror, and one return. A chunk
     holding an exception declaration does not qualify, because the
     identifier counter is a root -- a dead exception still consumes
     its unique number, so the numbers of the live ones do not move.
     Replacing the call with the immediate is safe because the only
     reader of the result is the next chunk's carry loads, and those
     are dead by the time the chunk is empty. *)
  (* [removed_init], [rewrites] and [has_rewrite] are defined with
     the shape decision above: a hit installs the saved ones, and
     this scan -- which functions contain a rewrite at all, main
     and its segments, a handful -- runs only on a miss. *)
  if shape_hit = None && !current_mode = Full then
  List.iter
    (fun (caller, _, k, res, callee, _) ->
      match Hashtbl.find_opt func_id callee with
      | Some id when funcs.(id).g_live && funcs.(id).g_cls <> None ->
          let fi = funcs.(id).g_frag and it = item_of funcs_at.(id) in
          let returns = ref 0 and harmless = ref true in
          let b = ref 0 in
          while !harmless && !b < Bytes.length funcs.(id).g_kept do
            if Bytes.get funcs.(id).g_kept !b <> '\x00' then begin
              let s =
                trim (line_string texts.(fi) parsed.(fi) (it.i_head + 1 + !b))
              in
              let label =
                String.length s > 1
                && s.[String.length s - 1] = ':'
                && Option.map snd (ident_at s 0) = Some (String.length s - 1)
              in
              if s <> "" && not label then begin
                if starts_with s "return" then incr returns;
                let ok =
                  (match definition s with
                   | Some ("v_sh", rhs) ->
                       (call_target rhs = Some "ocaml_gc_shadow_push"
                        || call_target rhs = Some "ocaml_gc_shadow_push_st")
                   | Some (_, rhs) ->
                       is_integer rhs || call_target rhs = Some "ocaml_alloc"
                       || call_target rhs = Some "ocaml_alloc_st"
                       || (starts_with rhs "load "
                           && String.length rhs > 6
                           && String.sub rhs (String.length rhs - 6) 6
                              = "+16576")
                       (* The end of the chunk's own shadow frame,
                          which the prologue names for direct calls
                          that may not have survived. Arithmetic on a
                          frame the criteria already allow, so it
                          cannot make an empty chunk mean anything. *)
                       || starts_with rhs "add v_sh, "
                   | None -> false)
                  || (match store_shape s with
                      | Some ("v_sh", _) -> true
                      | _ -> false)
                  || starts_with s "return "
                in
                if not ok then harmless := false
              end
            end;
            incr b
          done;
          if
            !harmless && !returns = 1
            && Option.value (Hashtbl.find_opt init_refs id) ~default:[]
               = [ (caller, k) ]
          then begin
            removed_init := callee :: !removed_init;
            funcs.(id).g_live <- false;
            has_rewrite.(caller) <- true;
            Hashtbl.replace rewrites (caller, k) res
          end
      | _ -> ())
    init_calls;
  dce_mark "init-removal";
  (* Printing preserves the original order and the original lines.
     The pass deletes, and it renumbers exactly one thing: a shadow
     frame's slots, for the reasons and under the checks
     [shadow_rewrites] carries below. Global slots, registers and
     consts keep their numbers, because every other renumbering is
     a chance to introduce the bug this pass exists to not have,
     and the backend does not care that those numbers have holes in
     them. Contiguous kept lines copy straight out of the fragment
     text in one piece; a line carrying a symbolic slot, a shrunk
     frame's moved lines, and the one rewrite an emptied init chunk
     leaves behind are the only lines printed alone. *)
  let total_text =
    Array.fold_left (fun a t -> a + String.length t) 0 texts
  in
  (* Sized for the output, not half of it: the kept program is most
     of the input, and a buffer that doubles into 150MB copies the
     program an extra time on the way. *)
  let out = Buffer.create (max 65536 (total_text - (total_text / 16))) in
  let lines_after = ref 0 in
  (* The kept digest's extras, collected while a function item is
     emitted: every line emission changed from the original span
     the item digest names. A slot line is spelled resolved, because
     the offset it lands on is the linked program's, not the
     fragment's -- a unit growing past its slot region moves its
     referrers' text without moving their fragments, and an identity
     that missed that would serve the old offsets silently. A
     rewritten init call is spelled with its line, because which
     call vanished is not in the kept bitmap. Length-prefixed, in
     emission order, so no two different extra sequences spell the
     same bytes. [None] outside a function item: consts and externs
     are placed by head line alone and the splitter hashes that. *)
  let identity_extras : Buffer.t option ref = ref None in
  (* An integer spelled straight into a buffer: [string_of_int]
     allocates a string the buffer then copies, and the index
     spells six integers for each of 77k items. Digits are built
     backwards in a scratch that outlives the emit. *)
  let int_scratch = Bytes.create 20 in
  let rec add_int_go n pos =
    Bytes.unsafe_set int_scratch pos (Char.unsafe_chr (48 + (n mod 10)));
    if n >= 10 then add_int_go (n / 10) (pos - 1) else pos
  in
  let add_int buf n =
    let first = add_int_go (abs n) 19 in
    if n < 0 then Buffer.add_char buf '-';
    Buffer.add_subbytes buf int_scratch first (20 - first)
  in
  let note_extra tag s =
    match !identity_extras with
    | None -> ()
    | Some b ->
        Buffer.add_char b tag;
        add_int b (String.length s);
        Buffer.add_char b ':';
        Buffer.add_string b s
  in

  (* Shadow frames, shrunk to the mirrors that survived.

     The generator sizes a frame for every register a function
     touches, because it writes the prologue before anyone knows
     which values a collection can catch. This pass is the one
     place that knows: the mirror analysis in the classifier and
     the worklist between them decide exactly which mirror lines
     stay, and on ococ 0.1.42 that left 556,522 distinct slots
     inside 875,821 pushed ones, with 2,927 functions keeping no
     mirror at all. A frame that wide is not just memset bytes.
     The push is a call at every entry, the collector walks the
     whole shadow stack word by word at every pause, and the hot
     functions are the wide ones -- Tui_util.decode pushed 46
     slots to use 9, is_control pushed 20 to use none, Char.code
     pushed one slot to return its argument. Truncating to the
     largest surviving slot was priced first and is not worth
     doing alone: the holes are spread through the frame, so the
     tail is only about 6% of the slots against compaction's 36%.

     Compaction is a renumbering, and the comment above this emit
     says the pass does not renumber, so the licence has to be
     exact. [v_sh] is a reserved name in generated code: the
     generator writes it in the prologue (the state load, the push,
     and the end of the frame named as [v_sht]) and in
     mirror stores, and nowhere else -- a direct call restores
     [v_sht], never the frame itself, and hand-written
     runtime functions are not classified and never reach here.
     This function still checks every shape it touches rather than
     trusting that: the push must be one of the two spellings the
     printers write, with an integer size, the top must be exactly
     that size in bytes, and every surviving mirror must store a
     whole slot inside the frame. Anything else keeps its frame
     whole. A function left with no mirror and no top loses the
     push and its state load outright, which is safe for the same
     reason a leaf never had one: the trampoline restores the top
     around an indirect call, a direct callee's caller is the one
     that names a top, and this function names none. A function
     with a top but no mirror pushes zero slots instead, so the
     top it restores after a direct call is still the address the
     push answered with.

     Identity needs no record of the rewritten lines. The shrink
     is a function of the original span and the kept bitmap alone
     -- slot lines never carry a symbolic slot, and a rewritten
     init call is not a mirror -- so the digest that already pins
     those two pins the shrunk text as well, once its version says
     which emission it describes. Spelling 450,000 moved mirrors
     into the extras would have paid a second time for a fact the
     bitmap already holds.

     The answer is the rewrites in line order: the body line,
     whether its references still count, and the pieces its
     replacement prints from, with a negative number deleting
     the line. A deleted push must not name
     ocaml_gc_shadow_push_st in the index, or the splitter would
     declare a call the chunk does not make; a resized push calls
     exactly what it called before.

     A small frame's push is then written out at the entry, for the
     reason priced with the switch: the call and the memset inside
     it are the bill, and this is the one place that knows the
     final width. The shape is ocaml_gc_shadow_push_st's own --
     load the top, bump it by the frame, compare against the end
     of the reservation, store the new top, zero the frame -- with
     the width a constant and the zeroing as one store per slot,
     the way the general apply loop already spells its eight
     words. Overflow keeps the original call, which is not a
     courtesy to the index alone: the runtime's push is the one
     place that knows the fatal message and its length, so the
     cold branch calls it and it never returns, and if it ever
     learned to grow the reservation instead, the frame it
     answered with would already be bumped and zeroed and the
     jump past the fast path would still be right. That call is
     also why the index needs nothing new: an inlined entry names
     exactly the references the line it replaced named. A frame
     of no slots, kept only because the function names a top, is
     the top load alone -- pushing nothing cannot pass the end,
     and the call it replaces would have stored the top it read
     and memset no bytes. Wider frames keep the call, because
     memset's wide stores beat a store per slot once the frame is
     a cache line or two, and so does a function already near
     the 2,000-line rule, whose size the generator checked before
     this pass could add lines to it; the bound here counts the
     whole original body, dead lines included, so it can only
     refuse an entry it might have allowed. Main's plain push
     stays a call too: it runs once, and it holds no state pointer
     this pass can name. The names the shape introduces --
     v_shn and its kin, the L_SHADOW labels -- are reserved
     the way v_sh is, since a user binding always carries its
     unique suffix and a fresh label always carries its number.

     Identity needs no record here either. The inlined text is a
     function of the final width, which the span and the kept
     bitmap already pin, so the digest version and the two
     switches say everything; spelling 25,000 entries into the
     extras would pay again for a fact the bitmap holds.

     The outlined entry and the leaf entry ride the same licence.
     Outlining is the push line respelled with a negative width --
     the helper's bump-without-zeroing contract -- and the zeroing
     stores hung on the check's own L_SH_GO line, after the branch
     that keeps a failed push's zero out of the store addresses.
     It is taken only when the check is exactly the four lines the
     printer writes and all four survived, because the zeroing's
     place in the entry is the check's tail; anything else keeps
     the inlined or plain entry it already had. The index needs
     nothing new for the same reason the inlined entry did not:
     the outlined call names the push the original line named. A
     leaf with a top and no mirror deletes the push and its check
     and rewrites the top line into the load that names the top
     directly; v_sh has no other kept use in such a function,
     because every other use is a mirror, a reload or a clear and
     a frame of no slots has none of the three. The state load
     stays, since the top load reads through it.

     The pre-scan reads the kept
     and class bytes for every body line and touches the text only
     for mirrors and the prologue window, because emission had
     stopped examining ordinary lines on purpose and this change
     should give back as little of that as it can. *)
  (* One function's mirrors and reloads, flat, in buffers the emit
     reuses: line, slot, the prefix span up to the number, and
     where the rest of the line sits. *)
  let emit_line fi i =
    let p = parsed.(fi) in
    if Bytes.get p.p_slot_ref i <> '\x00' then begin
      let resolved = resolve (line_string texts.(fi) p i) in
      note_extra 'S' resolved;
      Buffer.add_string out resolved
    end
    else begin
      let a, b = line_range texts.(fi) p i in
      Buffer.add_substring out texts.(fi) a (b - a)
    end;
    Buffer.add_char out '\n';
    incr lines_after
  in
  let emit_run fi a b =
    if b > a then begin
      let p = parsed.(fi) in
      let start = packed_get p.p_off a in
      let stop =
        if b < p.p_nlines then packed_get p.p_off b
        else String.length texts.(fi)
      in
      Buffer.add_substring out texts.(fi) start (stop - start);
      if b = p.p_nlines && not p.p_ends_nl then
        Buffer.add_char out '\n';
      lines_after := !lines_after + (b - a)
    end
  in
  let emit_range fi (a, b) =
    let p = parsed.(fi) in
    let run = ref a in
    for i = a to b - 1 do
      if Bytes.get p.p_slot_ref i <> '\x00' then begin
        emit_run fi !run i;
        emit_line fi i;
        run := i + 1
      end
    done;
    emit_run fi !run b
  in
  (* The split index, built while the offsets are in hand. The
     splitter used to re-lex the whole .sa in Python to learn where
     the items sit and what they call, which was most of its seven
     seconds on an edit; this pass knows all of it, so it writes it
     down. The format is versioned and item-shaped rather than
     chunk-shaped on purpose: chunking is the splitter's policy, and
     bear's batch cache and direct object mode want the same items
     under a different policy, so nothing here bakes in a budget.
     A shape the index cannot spell -- an unknown item, a const with
     a body -- invalidates the whole index and the splitter falls
     back to reading the text, which is slow and correct. *)
  let index = Buffer.create 4096 in
  let index_ok = ref true in
  (* Calls and amps are collected by the emit loop below, in the
     same pass over kept lines that copies them; a second loop over
     every kept line just to read its references was the index's
     share of emit. Deduplication stamps are per fragment, indexed
     by the reference id, two marks per item (call, amp) -- a name
     both called and taken by address needs both lists, and a repeat
     in a list would cost the splitter nothing, but a missing name
     would cost the link. *)
  let stamp = ref 0 in
  (* A function's kept identity, composed rather than hashed out of
     the emitted bytes: the original span's digest (from the parse
     summary), the trivia inherited from earlier fragments spelled
     by digest -- it is not in the span, and the first item of a
     fragment carries the previous fragment's tail -- the kept
     bitmap, and the extras emission collected. Together they pin
     the emitted span exactly: the span's lines are the original
     lines the bitmap keeps, in order, with slot lines and a
     rewritten call replaced by the extras in the order they were
     emitted. The one inexactness is deliberate and conservative:
     a dead line moving inside the span moves the original digest
     and rebuilds the chunk, where hashing the emitted text would
     have hit. That costs one chunk on a dead-code edit; the other
     direction -- an identity that misses an input and serves a
     stale object -- is the one this composition is audited
     against, input by input, in test/chunk_identity.py. *)
  let digest_scratch = Buffer.create 160 in
  let hex_scratch = Bytes.create 32 in
  let add_hex buf digest =
    let hex = "0123456789abcdef" in
    for i = 0 to String.length digest - 1 do
      let v = Char.code digest.[i] in
      Bytes.unsafe_set hex_scratch (2 * i) hex.[v lsr 4];
      Bytes.unsafe_set hex_scratch (2 * i + 1) hex.[v land 15]
    done;
    Buffer.add_subbytes buf hex_scratch 0 (2 * String.length digest)
  in
  let kept_version = kept_version_str () in
  let kept_digest p digest_off g pending_ranges extras =
    (* Nested digests rather than one buffer holding the bitmap
       and extras: Digest.bytes hashes the bitmap where it stands,
       and emit's heap is already carrying the summaries, so
       copying five megabytes of bitmaps through a scratch buffer
       per build showed up as GC in this phase. Each component is
       fixed-width hex or a tagged line, so the composition is
       unambiguous. *)
    let b = digest_scratch in
    Buffer.clear b;
    (* Version 2 was the shadow shrink, version 3 slot reuse and
       version 4 the inlined entry: the same span and bitmap emit
       different text now, because the colouring and the entry are
       functions of the function's own text, and each switch that
       keeps an older frame has to say so here or the settings
       would share chunk stamps. The thresholds are spelled out
       rather than implied by the version, since they are knobs and
       not shapes, and the outlined and leaf entries spell
       themselves the same way, so a build with both off keeps the
       identity it always had. *)
    Buffer.add_string b kept_version;
    Buffer.add_subbytes b p.p_digests digest_off 32;
    Buffer.add_char b '\n';
    List.iter
      (fun (f, a, bb) ->
        if bb > a then begin
          let p = parsed.(f) in
          let start = packed_get p.p_off a in
          let stop =
            if bb < p.p_nlines then packed_get p.p_off bb
            else String.length texts.(f)
          in
          Buffer.add_char b 'P';
          add_hex b (Digest.substring texts.(f) start (stop - start));
          Buffer.add_char b '\n'
        end)
      pending_ranges;
    Buffer.add_char b 'K';
    add_hex b (Digest.bytes g.g_kept);
    Buffer.add_string b "\nE";
    if Buffer.length extras = 0 then Buffer.add_char b '-'
    else add_hex b (Digest.string (Buffer.contents extras));
    Buffer.add_char b '\n';
    Digest.to_hex (Digest.string (Buffer.contents b))
  in
  (* Streamed with budgets, the emit loop's per-item facts are kept
     as records for the partition instead of spelled as version 3
     text: same facts, no 11MB of decimal for Python to parse back
     into the tables this pass already has. *)
  let emitted_items = ref [] in
  let emitted_order = ref 0 in
  let index_item it vt id start head_start head_end nbody item_lines calls amps
      call_ids amp_ids digest =
    let kind =
      match it.i_kind with
      | Func -> "f"
      | Const -> "c"
      | Extern -> "e"
      | Unknown -> "?"
    in
    if
      it.i_kind = Unknown
      || (it.i_kind <> Func && it.i_end <> it.i_head + 1)
      || String.contains it.i_name ' ' || String.contains it.i_name ','
    then index_ok := false
    else if partition_budgets <> None then begin
      emitted_items :=
        {
          e_kind = it.i_kind;
          e_id = id;
          e_name = it.i_name;
          e_order = !emitted_order;
          e_start = start;
          e_head_start = head_start;
          e_head_end = head_end;
          e_end = Buffer.length out - 1;
          e_nbody = nbody;
          e_nlines = item_lines;
          e_calls = call_ids;
          e_amps = List.rev amp_ids;
          e_vt = vt;
          e_digest = digest;
        }
        :: !emitted_items;
      incr emitted_order
    end
    else begin
      (* Version 2 adds the item's emitted line count (trivia, head
         and kept body) as an eleventh field, so the splitter can
         report a chunk's .sa lines without scanning 150MB for
         newlines. Version 3 adds a twelfth: a function's kept
         digest, composed above, so a chunk's identity is its
         items' digests and header lines rather than a sha256 over
         its 150MB of text; consts and externs spell "-" because
         the splitter places only their head line and hashes that
         where it stands. Everything else is version 1's shape.
         Spelled into the buffer by hand: a Printf per item, 77k of
         them with two list concats each, was a visible slice of
         emit. *)
      let add_int n =
        add_int index n;
        Buffer.add_char index ' '
      in
      let add_names = function
        | [] -> Buffer.add_string index "- "
        | xs ->
            let first = ref true in
            List.iter
              (fun name ->
                if !first then first := false
                else Buffer.add_char index ',';
                Buffer.add_string index name)
              (List.rev xs);
            Buffer.add_char index ' '
      in
      Buffer.add_string index kind;
      Buffer.add_char index ' ';
      Buffer.add_string index it.i_name;
      Buffer.add_char index ' ';
      add_int start;
      add_int head_start;
      add_int head_end;
      add_int (Buffer.length out - 1);
      add_int nbody;
      Buffer.add_string index (Option.value vt ~default:"-");
      Buffer.add_char index ' ';
      add_names calls;
      add_names amps;
      add_int item_lines;
      Buffer.add_string index digest;
      Buffer.add_char index '\n'
    end
  in
  let preamble_end =
    let a, b = parsed.(0).p_preamble in
    emit_range 0 (a, b);
    Buffer.length out
  in
  let pending = ref [] in (* trailing trivia ranges, (fragment, a, b) *)
  (* One extras buffer for the whole emit, cleared per function:
     77k items allocating one each was GC pressure in a phase whose
     heap already carries the summaries. *)
  let extras = Buffer.create 256 in
  (* Segment boundaries for the splice: where each fragment's
     emitted bytes start, the lines snapshot there, and the
     pending trivia spelled the way emission spells it, so a
     later build can reuse every segment it does not re-emit. *)
  let seg_bounds = Array.make (nfrag + 1) 0 in
  (* Emitted index where each fragment's kept items start, for
     the splice's positional verification. *)
  let frag_emitted_offs = Array.make (nfrag + 1) 0 in
  let seg_snap = Array.make (nfrag + 1) 0 in
  let pending_bytes_a = Array.make nfrag "" in
  let pending_digests_a = Array.make nfrag [] in
  let pending_extras_a = Array.make nfrag "" in
  let pending_spell ranges =
    let buf = Buffer.create 256 in
    let xbuf = Buffer.create 64 in
    let digests = ref [] in
    List.iter
      (fun (f, a, b) ->
        if b > a then begin
          let p = parsed.(f) in
          let start = packed_get p.p_off a in
          let stop =
            if b < p.p_nlines then packed_get p.p_off b
            else String.length texts.(f)
          in
          digests :=
            Digest.to_hex
              (Digest.substring texts.(f) start (stop - start))
            :: !digests;
          let run = ref a in
          let flush upto =
            if upto > !run then begin
              let st = packed_get p.p_off !run in
              let sp =
                if upto < p.p_nlines then packed_get p.p_off upto
                else String.length texts.(f)
              in
              Buffer.add_substring buf texts.(f) st (sp - st);
              if upto = p.p_nlines && not p.p_ends_nl then
                Buffer.add_char buf '\n'
            end
          in
          for i = a to b - 1 do
            if Bytes.get p.p_slot_ref i <> '\x00' then begin
              flush i;
              let resolved = resolve (line_string texts.(f) p i) in
              Buffer.add_char xbuf 'S';
              add_int_buf xbuf (String.length resolved);
              Buffer.add_char xbuf ':';
              Buffer.add_string xbuf resolved;
              Buffer.add_string buf resolved;
              Buffer.add_char buf '\n';
              run := i + 1
            end
          done;
          flush b
        end)
      ranges;
    (Buffer.contents buf, List.rev !digests, Buffer.contents xbuf)
  in
  for fi = 0 to nfrag - 1 do
    frag_emitted_offs.(fi) <- !emitted_order;
    seg_bounds.(fi) <- (if fi = 0 then 0 else Buffer.length out);
    seg_snap.(fi) <- (if fi = 0 then 0 else !lines_after);
    let pb, pd, pe = pending_spell !pending in
    pending_bytes_a.(fi) <- pb;
    pending_digests_a.(fi) <- pd;
    pending_extras_a.(fi) <- pe;
    let p = parsed.(fi) in
    let ref_stamp = Array.make (Array.length p.p_ref_names) 0 in
    (* Digests sit in [p_digests] in item order, functions only, so
       the emit walk counts functions as it passes them, kept or
       not, to know where this one's digest sits. *)
    let func_seen = ref 0 in
    if Array.length p.p_items = 0 then begin
      let a, b = p.p_tail in
      if b > a then pending := !pending @ [ (fi, a, b) ]
    end
    else begin
      Array.iteri
        (fun ii it ->
          let digest_off =
            if it.i_kind = Func then begin
              let off = !func_seen * 32 in
              incr func_seen;
              off
            end
            else -1
          in
          let keep, item_id =
            match it.i_kind with
            | Func ->
                let id = item_func.(fi).(ii) in
                ( id < 0 (* duplicate, kept as unknown *)
                  || funcs.(id).g_live,
                  id )
            | Const when it.i_end = it.i_head + 1 ->
                let id = item_const.(fi).(ii) in
                (live_consts.(id), id)
            | Extern when it.i_end = it.i_head + 1 ->
                let id = item_extern.(fi).(ii) in
                (live_externs.(id), id)
            | _ -> (true, -1)
          in
          let pending_ranges = if ii = 0 then !pending else [] in
          let trivia_ranges =
            if ii = 0 then begin
              let rs =
                match !pending with
                | [] -> [ (fi, it.i_trivia, it.i_head) ]
                | ps -> ps @ [ (fi, it.i_trivia, it.i_head) ]
              in
              pending := [];
              rs
            end
            else [ (fi, it.i_trivia, it.i_head) ]
          in
          if keep then begin
            let id = item_func.(fi).(ii) in
            if it.i_kind = Func && id >= 0 then begin
              Buffer.clear extras;
              identity_extras := Some extras
            end;
            let start = Buffer.length out in
            List.iter (fun (f, a, b) -> emit_range f (a, b)) trivia_ranges;
            let head_start = Buffer.length out in
            emit_line fi it.i_head;
            let head_end = Buffer.length out - 1 in
            let nbody = ref 0 in
            let calls = ref [] and amps = ref [] in
            let call_ids = ref [] and amp_ids = ref [] in
            let partitioning = partition_budgets <> None in
            if it.i_kind = Func && id >= 0 then begin
              let g = funcs.(id) in
              let fp = Option.get it.i_func in
              stamp := !stamp + 2;
              let run = ref (-1) in
              let flush upto =
                if !run >= 0 then begin
                  emit_run fi (it.i_head + 1 + !run) (it.i_head + 1 + upto);
                  run := -1
                end
              in
              (* The index's calls and amps for one kept line, in
                 reference order, deduplicated by stamp. *)
              let collect b =
                for i = packed_get_w fp.fp_blob 0 g.g_refstart_w b
                    to packed_get_w fp.fp_blob 0 g.g_refstart_w (b + 1) - 1 do
                  let kind =
                    Char.code
                      (Bytes.unsafe_get fp.fp_blob (fp.fp_kind_off + i))
                  in
                  if kind = 1 || kind = 2 then begin
                    let rid =
                      packed_get_w fp.fp_blob fp.fp_refs_off g.g_refs_w i
                    in
                    let mark = !stamp + (if kind = 2 then 1 else 0) in
                    if ref_stamp.(rid) <> mark then begin
                      ref_stamp.(rid) <- mark;
                      if partitioning then begin
                        (* Ids the worklist already resolved: the
                           partition never hashes a name it can read
                           as an integer. *)
                        if kind = 1 then
                          call_ids := ref_at.(fi).(rid) :: !call_ids
                        else begin
                          let cid = ref_amp.(fi).(rid) in
                          if cid >= 0 then amp_ids := cid :: !amp_ids
                        end
                      end
                      else if kind = 1 then
                        calls := p.p_ref_names.(rid) :: !calls
                      else amps := p.p_ref_names.(rid) :: !amps
                    end
                  end
                done
              in
              let shadow = shadow_rewrites texts.(fi) parsed.(fi) it g in
              let sj = ref 0 in
              (* One shrunk line, wherever the walk meets it: the run
                 ends before it, a replacement prints alone, a
                 deletion prints nothing and the body is a line
                 shorter. References follow the rewrite's own flag,
                 so a deleted push names no call and a resized one
                 keeps the call it always made. *)
              let emit_shadow (b, refs, repl) =
                if refs then collect b;
                flush b;
                (match repl with
                 | `Delete -> decr nbody
                 | `Pieces (pa, pb, number, ea, ez) ->
                     Buffer.add_substring out texts.(fi) pa (pb - pa);
                     add_int out number;
                     Buffer.add_substring out texts.(fi) ea (ez - ea);
                     Buffer.add_char out '\n';
                     incr lines_after
                 | `Text (text, lines) ->
                     (* The walk counted the push as one body line;
                        the entry that replaces it is several, and
                        the index's body and item counts have to
                        describe the text the splitter will read. *)
                     Buffer.add_string out text;
                     nbody := !nbody + lines - 1;
                     lines_after := !lines_after + lines);
                run := b + 1
              in
              if has_rewrite.(id) then begin
                (* A handful of functions carry a rewritten init
                   call; they keep the line-at-a-time walk, where
                   the rewrite sits in line order with everything
                   else. Main is one of them and its frame shrinks
                   like any other, so the shadow rewrites ride the
                   same walk by pointer. The two never name the
                   same line: an init call is neither a prologue
                   line nor a mirror. *)
                for b = 0 to Bytes.length g.g_kept - 1 do
                  if Bytes.unsafe_get g.g_kept b = '\x00' then flush b
                  else begin
                    incr nbody;
                    if !sj < Array.length shadow
                       && (let x, _, _ = shadow.(!sj) in x = b)
                    then begin
                      let r = shadow.(!sj) in
                      incr sj;
                      emit_shadow r;
                      (* [emit_shadow] left the run open past this
                         line; the line-at-a-time walk opens runs
                         itself, so close it again. *)
                      run := -1
                    end
                    else
                      match Hashtbl.find_opt rewrites (id, b) with
                      | Some res ->
                          (* A rewritten line calls nothing any more:
                             the chunk it named is gone, and an index
                             that still named it would send the
                             splitter looking for a function the
                             program does not define. So no references
                             are collected. *)
                          flush b;
                          note_extra 'R' (string_of_int b ^ ":" ^ res);
                          Printf.bprintf out "    %s = 1\n" res;
                          incr lines_after
                      | None ->
                          collect b;
                          if Bytes.get p.p_slot_ref (it.i_head + 1 + b)
                             <> '\x00'
                          then begin
                            flush b;
                            emit_line fi (it.i_head + 1 + b)
                          end
                          else if !run < 0 then run := b
                  end
                done;
                flush (Bytes.length g.g_kept)
              end
              else begin
                (* The ordinary walk: kept segments from the bitmap,
                   eight lines at a time, and the summary's emit
                   lines inside them. A line with neither a
                   collectable reference nor a slot is only ever
                   copied, as part of its segment's run, so it is
                   never examined on its own; the old walk examined
                   every body line to learn that, about 0.12s of
                   emit on the big target. Segment, slot and
                   reference order are the old walk's, so the bytes
                   and the index lists are too. *)
                let n = Bytes.length g.g_kept in
                let emit_w = packed_width fp.fp_blob fp.fp_emit_off in
                let nemit =
                  (Bytes.length fp.fp_blob - fp.fp_emit_off - 1) / emit_w
                in
                let ej = ref 0 in
                let prev_end = ref 0 in
                let segment s e =
                  nbody := !nbody + (e - s);
                  if !run >= 0 && s > !prev_end then flush !prev_end;
                  if !run < 0 then run := s;
                  (* Two sorted streams of lines that cannot just be
                     copied: the summary's emit lines and this
                     frame's shrunk lines. Merging them keeps
                     references in line order, and a line in both --
                     the push, which calls the runtime -- is handled
                     once, by the rewrite. Everything between events
                     still copies as one run, which is the property
                     that made emission cheap in the first place; a
                     moved mirror breaks a run, it does not turn the
                     function line-at-a-time. *)
                  while
                    !ej < nemit
                    && packed_get_w fp.fp_blob fp.fp_emit_off emit_w !ej < s
                  do
                    incr ej
                  done;
                  let rec events () =
                    let be =
                      if !ej < nemit then
                        packed_get_w fp.fp_blob fp.fp_emit_off emit_w !ej
                      else max_int
                    in
                    let bs =
                      if !sj < Array.length shadow then
                        let x, _, _ = shadow.(!sj) in
                        x
                      else max_int
                    in
                    if bs < e && bs <= be then begin
                      if bs = be then incr ej;
                      let r = shadow.(!sj) in
                      incr sj;
                      emit_shadow r;
                      events ()
                    end
                    else if be < e then begin
                      incr ej;
                      collect be;
                      if Bytes.get p.p_slot_ref (it.i_head + 1 + be)
                         <> '\x00'
                      then begin
                        flush be;
                        emit_line fi (it.i_head + 1 + be);
                        run := be + 1
                      end;
                      events ()
                    end
                  in
                  events ();
                  prev_end := e
                in
                let byte_scan lo hi =
                  let b = ref lo in
                  while !b < hi do
                    if Bytes.unsafe_get g.g_kept !b = '\x00' then incr b
                    else begin
                      let s = !b in
                      while
                        !b < hi
                        && Bytes.unsafe_get g.g_kept !b <> '\x00'
                      do
                        incr b
                      done;
                      segment s !b
                    end
                  done
                in
                let ones = 0x0101010101010101L in
                let b = ref 0 in
                while !b < n do
                  if !b + 8 <= n then begin
                    let w = Bytes.get_int64_le g.g_kept !b in
                    if w = 0L then b := !b + 8
                    else if w = ones then begin
                      let s = !b in
                      b := !b + 8;
                      while
                        !b + 8 <= n
                        && Bytes.get_int64_le g.g_kept !b = ones
                      do
                        b := !b + 8
                      done;
                      segment s !b
                    end
                    else begin
                      byte_scan !b (!b + 8);
                      b := !b + 8
                    end
                  end
                  else begin
                    byte_scan !b n;
                    b := n
                  end
                done;
                if !run >= 0 then flush !prev_end
              end
            end
            else begin
              if it.i_kind = Func then index_ok := false;
              nbody := it.i_end - it.i_head - 1;
              emit_range fi (it.i_head + 1, it.i_end)
            end;
            identity_extras := None;
            let trivia_lines =
              List.fold_left (fun a (_, x, y) -> a + (y - x)) 0 trivia_ranges
            in
            let digest =
              if it.i_kind = Func && id >= 0 then
                kept_digest p digest_off funcs.(id) pending_ranges extras
              else "-"
            in
            let vt =
              if it.i_vtable >= 0 then Some p.p_ref_names.(it.i_vtable)
              else None
            in
            index_item it vt item_id start head_start head_end !nbody
              (trivia_lines + 1 + !nbody) !calls !amps !call_ids !amp_ids
              digest
          end)
        p.p_items;
      let a, b = p.p_tail in
      if b > a then pending := [ (fi, a, b) ]
    end
  done;
  List.iter (fun (f, a, b) -> emit_range f (a, b)) !pending;
  frag_emitted_offs.(nfrag) <- !emitted_order;
  seg_bounds.(nfrag) <- Buffer.length out;
  seg_snap.(nfrag) <- !lines_after;
  let seg_lines =
    Array.init nfrag (fun fi -> seg_snap.(fi + 1) - seg_snap.(fi))
  in
  dce_mark "emit";
  (* The program leaves as the buffer it was emitted into. Copying
     it into a string first was another 150MB pass on an edit build,
     and the streamed path's only reader is a pipe; the file path
     writes the buffer out the same way. Only the index digest,
     which a saved .sa still carries, needs the bytes as a string,
     and only that path pays for the copy. *)
  let emitted = Array.of_list (List.rev !emitted_items) in
  (* Partition reuse on a shape hit: the chunk cut is a function of
     the projection and the kept set, both unchanged, so the saved
     index stands once each chunk's content digest is recomposed
     from this build's heads and kept digests -- a literal edit
     moves those, and a digest that missed the move would serve the
     old chunk object. The spans in the saved records name offsets
     in the old output, so reuse also needs this output's item
     offsets to match the saved ones exactly; a literal that
     changed length shifts them and the partition is recomputed,
     said out loud. *)
  let split_index, chunk_meta =
    if not !index_ok then (None, [])
    else
      match partition_budgets with
      | Some (budget_lines, budget_funcs) -> (
          match
            (try
               Option.bind shape_hit (fun st ->
                (* Bulk readers below walk every name, offset and
                   digest; force those tables rather than seek-read
                   them, and let a torn blob fall back to a fresh
                   partition instead of raising out of the pass. *)
                ignore (blob_force st.ss_names);
                ignore (blob_force st.ss_name_offs);
                ignore (blob_force st.ss_item_offsets);
                ignore (blob_force st.ss_head_digests);
                ignore (blob_force st.ss_func_digest_idx);
                ignore (blob_force st.ss_func_digests);
                let head_of_name = Hashtbl.create 4096 in
                let digest_of_name = Hashtbl.create 4096 in
                Array.iter
                  (fun e ->
                    Hashtbl.replace head_of_name e.e_name
                      (Buffer.sub out e.e_head_start
                         (e.e_head_end - e.e_head_start));
                    if e.e_digest <> "-" then
                      Hashtbl.replace digest_of_name e.e_name e.e_digest)
                  emitted;
                let changed_idx = Hashtbl.create 64 in
                for i = 0 to name_count st - 1 do
                  match Hashtbl.find_opt head_of_name (name_at st i) with
                  | Some hd when head_digest_eq st i hd -> ()
                  | _ -> Hashtbl.replace changed_idx i ()
                done;
                for k = 0 to blob_i32_len st.ss_func_digest_idx - 1 do
                  let i = blob_i32 st.ss_func_digest_idx k in
                  match Hashtbl.find_opt digest_of_name (name_at st i) with
                  | Some cur
                    when cur
                         = Digest.to_hex
                             (blob_read st.ss_func_digests (16 * k) 16)
                      ->
                      ()
                  | _ -> Hashtbl.replace changed_idx i ()
                done;
                let offsets_ok =
                  Array.length emitted = name_count st
                  &&
                  let ok = ref true in
                  Array.iteri
                    (fun i e ->
                      if not (name_eq st i e.e_name)
                         || e.e_start <> item_off st i 0
                         || e.e_head_start <> item_off st i 1
                         || e.e_head_end <> item_off st i 2
                         || e.e_end <> item_off st i 3
                         || e.e_nbody <> item_off st i 4
                         || e.e_nlines <> item_off st i 5
                      then ok := false)
                    emitted;
                  !ok
                in
                match
                  partition_reuse st (Buffer.length out)
                    (Buffer.sub out 0 preamble_end) ~offsets_ok
                    ~changed:changed_idx
                    ~head_of:(fun i ->
                      Hashtbl.find_opt head_of_name (name_at st i))
                    ~digest_of:(fun i ->
                      Hashtbl.find_opt digest_of_name (name_at st i))
                with
                | Some index -> Some (index, chunk_meta_of_state st)
                | None -> None)
             with _ -> None)
          with
          | Some (index, meta) -> (Some index, meta)
          | None -> (
              try
                let index, meta =
                  partition_index ~budget_lines ~budget_funcs ~out
                    ~preamble_end ~nfuncs:(Array.length funcs)
                    ~nconsts:(Array.length consts_at)
                    ~nexterns:(Array.length externs_at) ~func_id emitted
                in
                (Some (Index_bytes index), meta)
              with Partition_fallback -> (None, [])))
      | None ->
          ( Some
              (Index_bytes
                 (Bytes.of_string
                 (Printf.sprintf "ocaml-sa-split-index 3 %d %s\npreamble %d\n%s"
                 (Buffer.length out)
                 (if sa_digest then
                    Digest.to_hex (Digest.string (Buffer.contents out))
                  else "-")
                   preamble_end (Buffer.contents index)))),
            [] )
  in
  dce_mark (if partition_budgets = None then "index digest" else "partition");
  (* Save the state the next literal edit reuses. Only the streamed
     partition path saves: the file path's index is item-shaped and
     its offsets are the file's, a different contract. *)
  (* A shape hit re-saves too: it only runs when the splice
     missed (a length moved, the layout moved), and leaving the
     old state in place would make every later edit miss the
     splice against digests that no longer describe the program. *)
  if shape_enabled && cache_dir <> None
     && partition_budgets <> None && split_index <> None
  then begin
    let name_idx = Hashtbl.create 4096 in
    Array.iteri (fun i e -> Hashtbl.replace name_idx e.e_name i) emitted;
    let chunk_meta_idx =
      try
        Some
          (List.map
             (fun (off, name, u, f, w, c) ->
               let conv =
                 List.map (fun n ->
                     match Hashtbl.find_opt name_idx n with
                     | Some i -> i
                     | None -> raise Not_found)
               in
               (off, name, conv u, conv f, conv w, conv c))
             chunk_meta)
      with Not_found -> None
    in
    (match chunk_meta_idx with
     | None ->
         Printf.eprintf
           "ocaml-sa: dce shape: state not saved (chunk metadata \
            names an unknown item)\n"
     | Some chunk_meta_idx ->
    let names_blob, name_offs, name_sorted = pack_names emitted in
    let item_func_b, item_func_o = pack_item_ids item_func in
    let item_const_b, item_const_o = pack_item_ids item_const in
    let item_extern_b, item_extern_o = pack_item_ids item_extern in
    shape_save cache_dir
      {
        ss_version = shape_state_version;
        ss_binary = Lazy.force binary_digest;
        ss_switches = shape_switches ();
        ss_budgets = partition_budgets;
        ss_projections = projections;
        ss_digests = digests;
        ss_nfuncs = Array.length funcs;
        ss_nconsts = Array.length consts_at;
        ss_nexterns = Array.length externs_at;
        ss_nslots = !nslots;
        ss_live_funcs =
          blob_of_bytes
            (Bytes.init (Array.length funcs) (fun i ->
                 if funcs.(i).g_live then '\x01' else '\x00'));
        ss_live_consts = blob_of_bytes (bool_bytes live_consts);
        ss_live_externs = blob_of_bytes (bool_bytes live_externs);
        ss_kept = blob_of_bytes (kept_pack_funcs funcs);
        ss_kept_lens =
          blob_of_bytes
            (i32_pack_array
               (Array.map (fun g -> Bytes.length g.g_kept) funcs));
        ss_slots_live = blob_of_bytes (bool_bytes live_slots);
        ss_slots_seen = blob_of_bytes (bool_bytes seen_slots);
        ss_slots_all = !slots_all;
        ss_counts =
          (let count_true a =
             Array.fold_left (fun n x -> if x then n + 1 else n) 0 a
           in
           [| Array.fold_left
                (fun n g -> if g.g_live then n + 1 else n)
                0 funcs;
              count_true live_consts;
              count_true live_externs;
              (if !slots_all then count_true seen_slots
               else count_true live_slots);
              count_true seen_slots |]);
        ss_init_removed = !removed_init;
        ss_rewrites =
          Hashtbl.fold (fun (c, k) res acc -> (c, k, res) :: acc) rewrites [];
        ss_warnings = List.rev !warnings;
        ss_partition =
          Option.map (fun ix -> blob_of_bytes (index_to_bytes ix))
            split_index;
        ss_names = blob_of_bytes names_blob;
        ss_name_offs = blob_of_bytes name_offs;
        ss_name_sorted = blob_of_bytes name_sorted;
        ss_chunk_names =
          Array.of_list (List.map (fun (_, n, _, _, _, _) -> n) chunk_meta_idx);
        ss_chunk_heads =
          blob_of_bytes
            (let heads = Bytes.create (36 * List.length chunk_meta_idx) in
           let off = ref 0 in
           List.iteri
             (fun c (digest_off, _, u, f, w, cf) ->
               i32_set heads (9 * c) digest_off;
               List.iteri
                 (fun k lst ->
                   i32_set heads (9 * c + 1 + 2 * k) !off;
                   i32_set heads (9 * c + 2 + 2 * k) (List.length lst);
                   off := !off + List.length lst)
                 [ u; f; w; cf ])
             chunk_meta_idx;
           heads);
        ss_chunk_refs =
          blob_of_bytes
            (let total =
             List.fold_left
               (fun a (_, _, u, f, w, cf) ->
                 a + List.length u + List.length f + List.length w
                 + List.length cf)
               0 chunk_meta_idx
           in
           let refs = Bytes.create (4 * total) in
           let off = ref 0 in
           List.iter
             (fun (_, _, u, f, w, cf) ->
               List.iter
                 (fun lst ->
                   List.iter
                     (fun i ->
                       i32_set refs !off i;
                       incr off)
                     lst)
                 [ u; f; w; cf ])
             chunk_meta_idx;
           refs);
        ss_item_offsets =
          blob_of_bytes
            (let a = Bytes.create (24 * Array.length emitted) in
           Array.iteri
             (fun i e ->
               i32_set a (6 * i) e.e_start;
               i32_set a (6 * i + 1) e.e_head_start;
               i32_set a (6 * i + 2) e.e_head_end;
               i32_set a (6 * i + 3) e.e_end;
               i32_set a (6 * i + 4) e.e_nbody;
               i32_set a (6 * i + 5) e.e_nlines)
             emitted;
           a);
        ss_head_digests =
          blob_of_bytes
            (let a = Bytes.make (16 * Array.length emitted) '\x00' in
           Array.iteri
             (fun i e ->
               Bytes.blit_string
                 (Digest.string
                    (Buffer.sub out e.e_head_start
                       (e.e_head_end - e.e_head_start)))
                 0 a (16 * i) 16)
             emitted;
           a);
        ss_func_digest_idx =
          blob_of_bytes
            (let pairs =
             Array.fold_right
               (fun e acc ->
                 if e.e_digest = "-" then acc
                 else
                   (Hashtbl.find name_idx e.e_name,
                    Digest.from_hex e.e_digest)
                   :: acc)
               emitted []
           in
           i32_pack_array (Array.of_list (List.map fst pairs)));
        ss_func_digests =
          blob_of_bytes
            (let pairs =
             Array.fold_right
               (fun e acc ->
                 if e.e_digest = "-" then acc
                 else Digest.from_hex e.e_digest :: acc)
               emitted []
           in
           let b = Bytes.create (16 * List.length pairs) in
           List.iteri
             (fun k d -> Bytes.blit_string d 0 b (16 * k) 16)
             pairs;
           b);
        ss_out_len = Buffer.length out;
        ss_layout = layout;
        ss_seg_file =
          (match cache_dir with
           | Some dir -> seg_write dir out
           | None -> "");
        ss_seg_bounds = seg_bounds;
        ss_seg_lines = seg_lines;
        ss_frag_nlines = Array.map (fun p -> p.p_nlines) parsed;
        ss_frag_emitted_offs = frag_emitted_offs;
        ss_item_func = item_func_b;
        ss_item_func_offs = item_func_o;
        ss_item_const = item_const_b;
        ss_item_const_offs = item_const_o;
        ss_item_extern = item_extern_b;
        ss_item_extern_offs = item_extern_o;
        ss_cls_contexts = cls_contexts;
        ss_pending_bytes = pending_bytes_a;
        ss_pending_digests = pending_digests_a;
        ss_pending_extras = pending_extras_a;
        ss_preamble_end = preamble_end;
        ss_lines_after = !lines_after;
      });
    dce_mark "shape-save"
  end;
  let count_true a = Array.fold_left (fun n x -> if x then n + 1 else n) 0 a in
  ( output_of_buffer out,
    { lines_before =
        Array.fold_left (fun a p -> a + p.p_nlines) 0 parsed;
      lines_after = !lines_after;
      funcs_before = Array.length funcs;
      funcs_after =
        Array.fold_left (fun n g -> if g.g_live then n + 1 else n) 0 funcs;
      consts_before = Array.length consts_at;
      consts_after = count_true live_consts;
      externs_before = Array.length externs_at;
      externs_after = count_true live_externs;
      slots_live = (if !slots_all then count_true seen_slots else count_true live_slots);
      slots_total = count_true seen_slots;
      init_removed = List.rev !removed_init;
      warnings = List.rev !warnings;
      summaries_hit = !summary_hits; summaries_missed = !summary_misses },
    split_index )

(* One saved .sa, no cache and no symbolic slots: the --dce-only path,
   and the reference the fragment path has to match byte for byte. *)
let eliminate sa =
  let out, st, _ =
    eliminate_texts ~jobs:1 ~resolve:(fun s -> s)
      [ section_of_string sa ]
  in
  (output_contents out, st)
