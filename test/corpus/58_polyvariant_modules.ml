(* Tags across module boundaries in one file. A tag has no module in
   its identity, only its hash, so the interesting cases are the
   ones where two modules spell the same tag independently, a
   signature narrows or widens a row, and include or an alias hands
   the same value through another name. *)
let p n = print_int n; print_string " "

module Lexer : sig
  type tok = [ `Int of int | `Plus | `Name of string ]
  val sample : tok list
  val one : tok
end = struct
  type tok = [ `Int of int | `Plus | `Name of string ]
  let sample = [ `Int 1; `Plus; `Name "x"; `Int 2 ]
  let one = `Int 41
end

module Parser = struct
  (* The same spellings, declared again from scratch. *)
  type tok = [ `Int of int | `Plus | `Name of string | `Eof ]
  let value = function
    | `Int n -> n | `Plus -> 0 | `Name s -> String.length s | `Eof -> -1
end

let () =
  let rec go = function
    | [] -> ()
    | x :: rest -> p (Parser.value (x :> Parser.tok)); go rest in
  go Lexer.sample;
  p (if (Lexer.one :> Parser.tok) == (Lexer.one :> Parser.tok) then 1 else 0);
  (* A value built here, matched in the module. *)
  p (Parser.value (`Int 9));
  p (Parser.value `Eof);
  print_newline ()

(* A signature that widens the row it exposes, an abstract type whose
   insides are tags, and a module whose hidden tag still has to match
   its own wildcard outside. *)
module Wide : sig
  type t = [ `A | `B of int | `C ]
  val x : t
  val make : int -> t
end = struct
  type t = [ `A | `B of int | `C ]
  let x = `B 3
  let make n = if n = 0 then `A else `B n
end

module Secret : sig
  type t
  val make : int -> t
  val read : t -> int
  val combine : t -> t -> t
end = struct
  type t = [ `None | `Some of int ]
  let make n = if n < 0 then `None else `Some n
  let read = function `None -> -1 | `Some n -> n
  let combine a b = match (a, b) with
    | (`Some x, `Some y) -> `Some (x + y)
    | (`Some _ as v, `None) -> v
    | (`None, v) -> v
end

let () =
  (match Wide.x with `B n -> p n | _ -> p (-1));
  (match Wide.make 0 with `A -> p 1 | _ -> p 0);
  p (Secret.read (Secret.combine (Secret.make 3) (Secret.make 4)));
  p (Secret.read (Secret.combine (Secret.make (-1)) (Secret.make 4)));
  p (Secret.read (Secret.make (-2)));
  print_newline ()

(* Aliases, include, open, submodules, and shared mutable state
   holding tags, where the sharing is the thing under test. *)
module State = struct
  let current : [ `Idle | `Busy of int ] ref = ref `Idle
  let start n = current := `Busy n
  module Inner = struct
    let read () = match !current with `Idle -> 0 | `Busy n -> n
  end
end

module Alias = State
module Extended = struct
  include State
  let stop () = current := `Idle
end

let () =
  State.start 7;
  p (Alias.Inner.read ());
  p (Extended.Inner.read ());
  Extended.stop ();
  p (State.Inner.read ());
  let open State in
  start 9;
  p (Inner.read ());
  print_newline ()

(* A result-shaped interface in tags, the way real code writes it,
   with the error row growing in the caller. *)
module Div = struct
  let run a b = if b = 0 then `Error `Div_zero else `Ok (a / b)
end

let () =
  let show = function
    | `Ok n -> n
    | `Error `Div_zero -> -1
    | `Error (`Other s) -> String.length s in
  let widen = function
    | `Ok n -> `Ok n
    | `Error `Div_zero -> `Error `Div_zero in
  p (show (widen (Div.run 10 2)));
  p (show (widen (Div.run 1 0)));
  p (show (`Error (`Other "abcd")));
  (* Nested tags several deep, matched in one pattern. *)
  (match `Ok (`Some (`B (3, `C))) with
   | `Ok (`Some (`B (n, `C))) -> p n
   | _ -> p (-1));
  print_newline ()
