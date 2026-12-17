module Make (Key : Ordered.S) = struct
  type 'a t = (Key.t * 'a) list
  let empty = []
  let add k v m = (k, v) :: m
  let rec find k = function
    | [] -> raise Not_found
    | (k', v) :: r -> if Key.compare k k' = 0 then v else find k r
  let keys m =
    let rec go acc = function
      | [] -> acc
      | (k, _) :: r -> go (Key.show k ^ acc) r
    in
    go "" m
  let counter = ref 0
  let fresh () = incr counter; !counter
  let hidden = 99
end
