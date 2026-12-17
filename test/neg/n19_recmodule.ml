module F (X : sig end) = struct external f : int -> int = "caml_f" end
