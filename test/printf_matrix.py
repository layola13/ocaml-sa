#!/usr/bin/env python3
"""Printf format matrix against stock 4.14.1, byte for byte.

A format string has to be a literal for the type checker to build
its tree, so this generates the program: every conversion against
its flags, widths and precisions, run over boundary values, and
the float conversions run over bit patterns instead of hand-picked
decimals -- every seventh exponent with eight fraction shapes, a
deterministic LCG run, and the specials. Stock and ours run the
same generated program and the outputs must be identical bytes;
the reading gives the counts, because a green tick over an unknown
number of cases is not a reading.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work", "printf_matrix")

# Pinned totals (2026-12-31): stock and ours run the same
# generated program, so a shrinking generator stays byte
# identical and green with far fewer cases unless the counts
# are pinned.  Any intentional matrix change updates these
# in the same commit.
EXPECTED_CASES = 6774
EXPECTED_SWEEP_FORMATS = 27
EXPECTED_CHUNKS = 33
EXPECTED_BITS = 7700

INT_VALS = "[0; 1; -1; 5; -5; 42; -42; 255; -255; 64; 8; 1000000; \
-1234567; 123456789; max_int; min_int]"
SIZED = [
    ("l", "[0l; 1l; -1l; 255l; -255l; 64l; Int32.max_int; Int32.min_int]"),
    ("L", "[0L; 1L; -1L; 255L; 64L; Int64.max_int; Int64.min_int; \
4611686018427387904L]"),
    ("n", "[0n; -1n; 255n; Nativeint.max_int; Nativeint.min_int]"),
]


def program():
    out = []
    cases = 0
    out.append("""
let ivals = %s
let fvals =
  [0.; -0.; 1.5; -1.5; 0.5; 2.5; 0.25; 12345.; 1e20; 1e-5; 999999.5;
   0.0001; 0.00001; 1. /. 3.; 0.1; 9.5; 99.5; 1e308; 5e-324;
   infinity; neg_infinity;
   Int64.float_of_bits 0x7ff8000000000000L;
   Int64.float_of_bits 0xfff8000000000000L]
""" % INT_VALS)
    # Integer conversions: flags x width x precision, kept to the
    # combinations that can actually differ. %#d groups with
    # underscores in the OCaml layer, which is exactly the sort of
    # thing only the official source gets right for free.
    fmts = []
    for conv in "diuxXo":
        for flags in ["", "-", "+", " ", "#", "0", "-#", "+0", "#0", "+#"]:
            fmts.append(f"%{flags}12{conv}")
        for prec in ["0", "1", "3", "10", "20"]:
            fmts.append(f"%.{prec}{conv}")
            fmts.append(f"%#. {prec}{conv}".replace(" ", ""))
            fmts.append(f"%-14.{prec}{conv}")
        fmts += [f"%{conv}", f"%1{conv}", f"%030{conv}"]
    for f in fmts:
        out.append(f'List.iter (fun n -> print_endline '
                   f'(Printf.sprintf "{f}|" n)) ivals')
        cases += 16
    for letter, vals in SIZED:
        out.append(f"let vals{letter} = {vals}")
        for conv in "diuxXo":
            for shape in ["", "#", "+", "0", "20", "-20", ".10", "#.10", "020"]:
                f = f"%{shape}{letter}{conv}"
                out.append(f'List.iter (fun n -> print_endline '
                           f'(Printf.sprintf "{f}|" n)) vals{letter}')
                cases += 8
    # Float conversions over the boundary values.
    ffmts = []
    for conv in "feEgGFhH":
        for flags in ["", "-", "+", " ", "#", "0", "+#", "+0"]:
            ffmts.append(f"%{flags}16.3{conv}")
        for prec in ["0", "1", "6", "12", "17", "20"]:
            ffmts.append(f"%.{prec}{conv}")
        ffmts.append(f"%{conv}")
    for f in ffmts:
        out.append(f'List.iter (fun x -> print_endline '
                   f'(Printf.sprintf "{f}|" x)) fvals')
        cases += 23
    # Star width and precision, negative ones included: a negative
    # width flips to left-justified and a negative precision counts
    # as its absolute value in the OCaml layer.
    out.append("""
  List.iter
    (fun (w, p, x) ->
      print_endline (Printf.sprintf "[%*.*f|%*d|%.*d|%*s|%.*h]"
                       w p x w 42 p (-42) w "hi" p x))
    [(10, 3, 1.5); (-10, 3, 1.5); (0, 0, 0.5); (20, 10, 1. /. 3.);
     (5, -3, 1.23456); (-5, -1, -2.5); (1, 30, 5e-324); (30, 0, 1e20)];
  List.iter (fun n -> print_endline (Printf.sprintf "%.*f" n (1. /. 3.)))
    [100; 324; 1074];
  print_endline (string_of_int (String.length (Printf.sprintf "%.*f" 100000 1.5)));
  print_endline (string_of_int (String.length (Printf.sprintf "%.*e" 100000 1.5)));
  print_endline (string_of_int (String.length (Printf.sprintf "%.*h" 100000 1.5)));
  print_endline (Printf.sprintf "%.1000g" (1. /. 3.))
""")
    cases += 12
    # Strings, chars, bools, and the escapes %S and %C owe.
    out.append(r"""
  (let strs = [""; "hi"; "a\"b"; "tab\there"; "nl\n"; "\000\001\255";
              "back\\slash"; "longer than the width allows"] in
  List.iter (fun s ->
    print_endline (Printf.sprintf "[%s|%8s|%-8s|%S|%12S|%-12S]" s s s s s s)) strs;
  List.iter (fun c -> print_endline (Printf.sprintf "%C|%5C|%-5C|" c c c))
    ['a'; '\n'; '\t'; '\''; '\\'; '\000'; '\255'; ' '];
  List.iter (fun b -> print_endline (Printf.sprintf "%B|%8B|%-8B|" b b b))
    [true; false])
""")
    cases += 18
    # The bit-pattern sweep. Formats are the ones whose rounding
    # can disagree; hex precisions cover the tie cases at every
    # nibble boundary that matters.
    sweep_fmts = ["%.6f", "%.0f", "%.2f", "%.20f", "%.6e", "%.0e", "%.17e",
                  "%.6g", "%.0g", "%.1g", "%.12g", "%.17g", "%.3g",
                  "%+.2f", "%.6E", "%.6G", "%F", "%.3F", "%h", "%.0h",
                  "%.1h", "%.3h", "%.12h", "%.13h", "%.20h", "%H", "%#F"]
    out.append("""
let bits =
  let acc = ref [0L; 0x8000000000000000L; 0x7ff0000000000000L;
                 0xfff0000000000000L; 0x7ff8000000000000L;
                 0xfff8000000000000L; 1L; 2L; 3L; 0x000fffffffffffffL;
                 0x0010000000000000L; 0x7fefffffffffffffL] in
  for e = 0 to 2046 do
    if e mod 7 = 0 then
      List.iter
        (fun fr ->
          let b = Int64.logor (Int64.shift_left (Int64.of_int e) 52) fr in
          acc := b :: Int64.logor 0x8000000000000000L b :: !acc)
        [0L; 1L; 0x8000000000000L; 0xfffffffffffffL; 0x5555555555555L;
         0x123456789abcdL; 0x0008000000000L; 0x7ffffffffffffL]
  done;
  let st = ref 0x123456789abcdefL in
  for _ = 1 to 3000 do
    st := Int64.add (Int64.mul !st 6364136223846793005L) 1442695040888963407L;
    acc := !st :: !acc
  done;
  !acc

""")
    for f in sweep_fmts:
        out.append(f'List.iter (fun b -> print_endline '
                   f'(Printf.sprintf "{f}" (Int64.float_of_bits b))) bits')
    # One program. It used to run in chunks, one process per sweep
    # format, because two hundred thousand formatted floats
    # exhausted the 256MiB arena. The collector retired that
    # limit, so the gate now runs every chunk in one process --
    # the matrix is GC evidence as well as conversion evidence,
    # and the chunk mode stays only for bisecting a failure.
    head, rest = out[0], out[1:]
    defs = [x for x in rest if x.startswith("let vals")]
    rest = [x for x in rest if not x.startswith("let vals")]
    bits_at = next(i for i, x in enumerate(rest) if x.startswith("\nlet bits"))
    boundary, sweep = rest[:bits_at], rest[bits_at:]
    chunks = [boundary[i:i+80] for i in range(0, len(boundary), 80)]
    chunks += [[f] for f in sweep[1:]]
    lines = [head] + defs + [sweep[0],
             'let () = print_endline ("bit patterns: " ^ string_of_int (List.length bits))']
    for i, chunk in enumerate(chunks):
        body = ";\n".join(c.strip() for c in chunk)
        lines.append(f"let chunk{i} () =\n{body}")
    lines.append("let run = function")
    for i in range(len(chunks)):
        lines.append(f'  | "{i}" -> chunk{i} ()')
    lines.append('  | n -> failwith ("chunk " ^ n)')
    lines.append('let () = match Sys.argv.(1) with "all" -> '
                 f'for i = 0 to {len(chunks)-1} do run (string_of_int i) done '
                 '| n -> run n')
    return "\n".join(lines) + "\n", cases, len(sweep_fmts), len(chunks)


def main():
    os.makedirs(WORK, exist_ok=True)
    src_text, cases, nfmts, nchunks = program()
    if (cases, nfmts, nchunks) != (EXPECTED_CASES,
                                    EXPECTED_SWEEP_FORMATS,
                                    EXPECTED_CHUNKS):
        print("FAIL printf-matrix case total %d/%d/%d != %d/%d/%d"
              % (cases, nfmts, nchunks, EXPECTED_CASES,
                 EXPECTED_SWEEP_FORMATS, EXPECTED_CHUNKS))
        return 1
    src = os.path.join(WORK, "matrix.ml")
    open(src, "w").write(src_text)
    class R: pass
    ref = R(); ref.stdout = b""; ref.returncode = 0; ref.stderr = b""
    build = subprocess.run(
        [os.path.join(HERE, "compile.sh"), src, "-o", os.path.join(WORK, "matrix")],
        capture_output=True, text=True)
    if build.returncode != 0:
        print("matrix build failed:", build.stdout[-1000:], build.stderr[-1000:])
        return 1
    got = R(); got.stdout = b""; got.returncode = 0; got.stderr = b""
    subprocess.run(["ocamlc", "-o", os.path.join(WORK, "matrix.ref"), src],
                   check=True, capture_output=True)
    env = dict(os.environ, OCAML_SA_GC_VERBOSE="1")
    r = subprocess.run([os.path.join(WORK, "matrix.ref"), "all"],
                       capture_output=True, timeout=1800)
    g = subprocess.run([os.path.join(WORK, "matrix"), "all"],
                       capture_output=True, timeout=1800, env=env)
    ref.stdout = r.stdout; got.stdout = g.stdout
    got.collections = g.stderr.decode().count("collect ")
    if r.returncode != 0:
        print("matrix: stock failed", r.stderr[-500:]); return 1
    if g.returncode != 0:
        got.returncode = g.returncode; got.stderr = g.stderr
    nbits = int(ref.stdout.split(b"bit patterns: ")[1].split(b"\n")[0])
    if nbits != EXPECTED_BITS:
        print("FAIL printf-matrix bit total %d != %d"
              % (nbits, EXPECTED_BITS))
        return 1
    if got.stdout == ref.stdout and got.returncode == 0:
        print(f"printf matrix: {len(ref.stdout)} bytes identical to stock "
              f"4.14.1 ({cases} conversion cases, plus {nbits} float bit "
              f"patterns x {nfmts} formats = {nbits * nfmts}, one process, "
              f"{got.collections} collections)")
        return 0
    a, b = ref.stdout.split(b"\n"), got.stdout.split(b"\n")
    shown = 0
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y and shown < 20:
            print(f"  line {i}: stock {x!r} ours {y!r}")
            shown += 1
    print(f"printf matrix FAILED: stock {len(a)} lines, ours {len(b)}, "
          f"exit {got.returncode}, stderr {got.stderr[-300:]!r}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
