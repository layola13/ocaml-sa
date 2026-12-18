(* Scanf in one unit, its exception caught in another. The scanning
   buffer crosses the unit boundary too, since parse hands the same
   buffer to a %r reader defined here. *)

type config = { host : string; port : int; ratio : float; tags : string list }

let read_tags ib =
  let rec go acc =
    let tag = Scanf.bscanf ib "%[^,]" (fun s -> s) in
    if Scanf.Scanning.end_of_input ib then List.rev (tag :: acc)
    else begin
      Scanf.bscanf ib "," ();
      go (tag :: acc)
    end
  in
  go []

let parse text =
  Scanf.sscanf text "host=%s port=%i ratio=%f tags=%r" read_tags
    (fun host port ratio tags -> { host; port; ratio; tags })

let defaults = parse "host=localhost port=0x1f90 ratio=0.5 tags=dev,local"
