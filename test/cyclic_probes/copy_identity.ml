(* Does stock's dummy update keep a local name's identity when the
   local escapes through a closure inside the block? Our copy does
   not: ys stays the block the right-hand side built, and xs is the
   placeholder it was copied into. *)
type fns = F of (unit -> fns) list
let rec xs = let rec ys = (fun () -> F ys) :: xs in ys
let () =
  Printf.printf "tail is xs %b, closure returns xs %b\n"
    (List.tl xs == xs)
    (match List.hd xs () with F back -> back == xs)
