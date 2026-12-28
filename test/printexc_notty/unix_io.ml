(* The Notty_unix surface that works today, differential against
   stock on pipes and a file: winsize answers None where the ioctl
   fails, output_image picks the dumb cap for a non-terminal, and
   the explicit-cap forms write their escape bytes. The pty half of
   winsize lives in the harness, which can set a real size, and
   Term.create itself is covered by deviations.ml, which expects it
   to succeed now that the signal exit is default-on. *)
open Notty

let show_ws label fd =
  Printf.printf "%s winsize: %s\n" label
    (match Notty_unix.winsize fd with
     | None -> "None"
     | Some (w, h) -> Printf.sprintf "Some (%d,%d)" w h)

let () =
  show_ws "stdin" Unix.stdin;
  show_ws "stdout" Unix.stdout;
  show_ws "stderr" Unix.stderr;
  let r, w = Unix.pipe () in
  show_ws "pipe" r;
  Unix.close r;
  Unix.close w;
  let oc = open_out_bin "img.out" in
  Notty_unix.output_image ~fd:oc
    (Notty_unix.eol (I.string A.(fg red ++ st bold) "hi 中文"));
  Notty_unix.output_image_size ~cap:Cap.ansi ~fd:oc (fun (w, h) ->
      I.string A.empty (Printf.sprintf "size %dx%d" w h));
  Notty_unix.show_cursor ~cap:Cap.ansi ~fd:oc true;
  Notty_unix.move_cursor ~cap:Cap.ansi ~fd:oc (`To (2, 1));
  close_out oc;
  let ic = open_in_bin "img.out" in
  let s = really_input_string ic (in_channel_length ic) in
  close_in ic;
  Printf.printf "img.out %d bytes: " (String.length s);
  String.iter (fun c -> Printf.printf "%02x" (Char.code c)) s;
  print_newline ()
