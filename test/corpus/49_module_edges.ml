module M = struct let x=1 let y=2 end
module N = struct include M let x=10 end
module type S = sig type t val v:t val show:t->int end
module C : S with type t=int = struct type t=int let v=7 let show n=n end
let () = print_int N.x; print_char ' '; print_int N.y; print_char ' '; print_int 100; print_char ' '; print_int (C.show (C.v+1)); print_newline()
