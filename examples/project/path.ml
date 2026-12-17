(* 一串点连成的折线，建在 Geom 上。 *)

let length points =
  let rec go acc = function
    | a :: (b :: _ as rest) -> go (acc +. Geom.distance a b) rest
    | _ -> acc
  in
  go 0. points

let bounds points =
  match points with
  | [] -> None
  | first :: rest ->
      let lo, hi =
        List.fold_left
          (fun (lo, hi) p ->
            ( Geom.make (min lo.Geom.x p.Geom.x) (min lo.Geom.y p.Geom.y),
              Geom.make (max hi.Geom.x p.Geom.x) (max hi.Geom.y p.Geom.y) ))
          (first, first) rest
      in
      Some (lo, hi)
