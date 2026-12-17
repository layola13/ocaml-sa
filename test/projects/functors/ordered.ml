module type S = sig type t val compare : t -> t -> int val show : t -> string end
module Int = struct type t = int let compare = compare let show n = String.make 1 (Char.chr (48 + n)) end
module Str = struct type t = string let compare = compare let show s = s end
