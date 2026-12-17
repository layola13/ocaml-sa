module S = Store
module Extra = struct
  include Store.Stats
  let label = "puts"
end
open Store
let () =
  let t = create () in
  put t "a" 1; S.put t "b" 2; put t "a" 3;
  let show k = match get t k with Some n -> print_int n | None -> print_string "none" in
  show "a"; print_char ' '; show "b"; print_char ' '; show "z"; print_newline ();
  print_string Extra.label; print_char ' '; print_int (Extra.puts ()); print_newline ();
  (try raise (Missing "z") with S.Missing k -> print_endline ("missing " ^ k))
