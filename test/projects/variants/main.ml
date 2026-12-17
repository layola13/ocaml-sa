let p n = print_int n; print_string " "
let () =
  p (Eval.total Tok.sample);
  p (Eval.value `Eof);
  p (Eval.value (Tok.one :> Eval.wide));
  p (if (Tok.one :> Eval.wide) == (Tok.one :> Eval.wide) then 1 else 0);
  (* A tag spelled here, matched in Eval, and an exception declared
     in Tok carrying one across both. *)
  p (Eval.value (`Int 9));
  (try raise (Tok.Bad (`Name "wxyz"))
   with Tok.Bad (`Name s) -> p (String.length s) | Tok.Bad _ -> p (-1));
  (try raise (Tok.Bad `Plus) with Tok.Bad `Plus -> p 1 | Tok.Bad _ -> p 0);
  print_newline ()
