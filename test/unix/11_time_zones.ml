let show label t =
  Printf.printf "%s %04d-%02d-%02d %02d:%02d:%02d wd=%d yd=%d dst=%b\n" label
    (t.Unix.tm_year + 1900) (t.Unix.tm_mon + 1) t.Unix.tm_mday t.Unix.tm_hour
    t.Unix.tm_min t.Unix.tm_sec t.Unix.tm_wday t.Unix.tm_yday t.Unix.tm_isdst
let () =
  show "gmt epoch" (Unix.gmtime 0.);
  show "gmt neg" (Unix.gmtime (-1.));
  show "gmt 2023" (Unix.gmtime 1700000000.);
  show "gmt leap" (Unix.gmtime 1709164800.);
  List.iter (fun tz ->
    Unix.putenv "TZ" tz;
    show ("local " ^ tz ^ " summer") (Unix.localtime 1720000000.);
    show ("local " ^ tz ^ " winter") (Unix.localtime 1704000000.))
    ["UTC"; "America/New_York"; "Europe/Paris"; "Asia/Shanghai";
     "Australia/Sydney"; "EST5EDT,M3.2.0/2,M11.1.0/2"; "CST-8"; "<+05>-5"];
  Unix.putenv "TZ" "America/New_York";
  let gap = { Unix.tm_sec=0; tm_min=30; tm_hour=2; tm_mday=10; tm_mon=2;
              tm_year=124; tm_wday=0; tm_yday=0; tm_isdst=false } in
  let secs, t = Unix.mktime gap in
  Printf.printf "gap %.0f " secs; show "gap" t;
  let amb = { gap with Unix.tm_mday=3; tm_mon=10; tm_hour=1 } in
  let secs, t = Unix.mktime amb in
  Printf.printf "amb %.0f " secs; show "amb" t;
  let odd = { gap with Unix.tm_mday=40; tm_mon=9; tm_hour=25; tm_min=90 } in
  let secs, t = Unix.mktime odd in
  Printf.printf "normalize %.0f " secs; show "normalize" t;
  Unix.putenv "TZ" "Asia/Shanghai";
  let secs, _ = Unix.mktime (Unix.localtime 1720000000.) in
  Printf.printf "roundtrip %.0f\n" secs
