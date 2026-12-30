#!/usr/bin/env python3
"""Scanf matrix against stock 4.14.1, byte for byte.

The corpus locks the shapes a person would write; this generates
the ones nobody would. Integer spellings run every boundary value
through every conversion and width, including the spellings that
have to fail, because the range rules live in our parsers and a
hand-picked sample could miss the width where they disagree.
Floats come from bit patterns, printed by Printf and scanned back,
so the exact parser has to land on stock's double for decimals it
did not choose. %S and %C round-trip every byte.

Every case prints its answer or the exception it raised, message
included, and stock and ours run the same generated program. The
reading gives the counts, because a green tick over an unknown
number of cases is not a reading.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(HERE, "test", "_work", "scanf_matrix")

# Pinned totals, not derived ones: stock and ours run the same
# generated program, so a generator that shrinks (a spelling
# list trimmed, a format family dropped) stays byte-identical
# and green unless the totals themselves are pinned.  Any
# intentional matrix change updates these in the same commit.
EXPECTED_CASES = 2866
EXPECTED_CHUNKS = 6
EXPECTED_BITS = 1423

# Spellings, not values: the same number in decimal, hex, octal,
# binary and unsigned decimal reaches different range rules, and
# the junk at the end is where the token scanner and the parser
# divide the blame between Scan_failure and End_of_file.
INT_STRINGS = [
    "0", "-0", "+0", "1", "-1", "+42", "007", "1_000_000", "42__",
    "4611686018427387903", "-4611686018427387904", "4611686018427387904",
    "9223372036854775807", "-9223372036854775808", "9223372036854775808",
    "18446744073709551615", "18446744073709551616",
    "2147483647", "-2147483648", "2147483648", "4294967295", "4294967296",
    "ff", "FF", "ffffffff", "ffffffffffffffff", "10000000000000000",
    "7fffffffffffffff", "8000000000000000", "deadbeefcafe",
    "777", "1777777777777777777777", "101", "1" * 64, "1" * 65,
    "0x2a", "0X2A", "-0x10", "0o17", "0b101", "0u42", "0O17",
    "42junk", "-x", "x", "", "-", "0x", "0xZ", "0b2", " 42", "42 ",
    "99999999999999999999999999", "0xg",
]
FLOAT_STRINGS = [
    "0", "-0", "1", "1.", ".5", "0.1", "1e3", "1E+3", "1e-3",
    "1_000.5", "1e999", "1e-999", "5e-324", "2.5e-324",
    "1.7976931348623157e308", "1.7976931348623159e308",
    "0.500000000000000055511151231257827021181583404541015625",
    "3.141592653589793238462643383279502884197169399375105820974944",
    "0x1.8p1", "0X1.8P1", "0x1.fffffffffffffp1023", "0x1p1024",
    "0x0.0000000000001p-1022", "inf", "infinity", "nan", "-inf",
    "1e", "1e+", ".e3", "x", "", "-", "1.5x", "1.5e3x", "123.456789",
    "9007199254740993", "1e23", "1e-23", "0.30000000000000004",
]
TEXT_STRINGS = [
    "abc123", "123abc", "a,b;c", "  spaced  out  ", "]x[", "-a-",
    "%@x", "truefalse", "falsex", "0x2a", "a" * 40,
]


def ocaml_strings(items):
    return "[" + "; ".join(
        '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        for s in items) + "]"


def program():
    out = [r'''
[@@@warning "-3"]
let show f =
  try f ()
  with Scanf.Scan_failure m -> "Scan_failure:" ^ m
  | End_of_file -> "End_of_file"
  | Failure m -> "Failure:" ^ m
  | Invalid_argument m -> "Invalid:" ^ m
let ss = Scanf.sscanf
let istrs = %s
let fstrs = %s
let tstrs = %s
''' % (ocaml_strings(INT_STRINGS), ocaml_strings(FLOAT_STRINGS),
       ocaml_strings(TEXT_STRINGS))]
    cases = 0
    body = []
    # Every integer spelling through every conversion, plain and
    # sized. The widths are the ones that cut a token at a sign, at
    # a base prefix and inside the digits.
    for fmt, show in [
            ("%d", "string_of_int"), ("%i", "string_of_int"),
            ("%u", "string_of_int"), ("%x", "string_of_int"),
            ("%X", "string_of_int"), ("%o", "string_of_int"),
            ("%ld", "Int32.to_string"), ("%li", "Int32.to_string"),
            ("%lu", "Int32.to_string"), ("%lx", "Int32.to_string"),
            ("%lo", "Int32.to_string"), ("%Ld", "Int64.to_string"),
            ("%Li", "Int64.to_string"), ("%Lu", "Int64.to_string"),
            ("%Lx", "Int64.to_string"), ("%Lo", "Int64.to_string"),
            ("%nd", "Nativeint.to_string"), ("%ni", "Nativeint.to_string"),
            ("%nu", "Nativeint.to_string"), ("%nx", "Nativeint.to_string"),
            ("%no", "Nativeint.to_string"),
            ("%1d", "string_of_int"), ("%2d", "string_of_int"),
            ("%3i", "string_of_int"), ("%4i", "string_of_int"),
            ("%5Lx", "Int64.to_string"), ("%10Ld", "Int64.to_string"),
            ("%19Ld", "Int64.to_string"), ("%20Lu", "Int64.to_string"),
            ("%0d", "string_of_int"), ("%_d%n", "string_of_int")]:
        body.append(
            f'List.iter (fun s -> print_endline ("{fmt} [" ^ s ^ "] " '
            f'^ show (fun () -> ss s "{fmt}" {show}))) istrs')
        cases += len(INT_STRINGS)
    # Float spellings, bits printed rather than decimals, since a
    # decimal could hide the last bit the parser got wrong.
    for fmt in ["%f", "%e", "%E", "%g", "%G", "%F", "%h", "%H",
                "%3f", "%8f", "%.0f", "%.2f", "%.6f", "%10.3f", "%0f"]:
        body.append(
            f'List.iter (fun s -> print_endline ("{fmt} [" ^ s ^ "] " '
            f'^ show (fun () -> ss s "{fmt}" '
            f'(fun x -> Int64.to_string (Int64.bits_of_float x))))) fstrs')
        cases += len(FLOAT_STRINGS)
    # Ranges, widths and stoppers over the text spellings.
    for fmt in ["%[0-9]", "%[a-z]", "%[^,;]", "%[]x[]", "%[a-]", "%[-a]",
                "%[%%%@]", "%3[a-z0-9]", "%0[a-z]", "%[a-z]@,",
                "%s", "%3s", "%s@,", "%s@;", "%c", "%0c", "%B", "%b"]:
        show = ("string_of_bool" if fmt in ("%B", "%b")
                else "(fun c -> String.make 1 c)" if fmt in ("%c", "%0c")
                else "(fun s -> \"[\" ^ s ^ \"]\")")
        body.append(
            f'List.iter (fun s -> print_endline ("{fmt} [" ^ s ^ "] " '
            f'^ show (fun () -> ss s "{fmt}" {show}))) tstrs')
        cases += len(TEXT_STRINGS)
    # Counters and suppression after each spelling, which is where
    # a buffer that miscounts lookahead shows up.
    body.append(r'''
  List.iter
    (fun s ->
      print_endline
        ("counters [" ^ s ^ "] "
         ^ show (fun () ->
               ss s "%s%n%l%N"
                 (fun w n l t -> Printf.sprintf "[%s] %d %d %d" w n l t))))
    (istrs @ tstrs);
  List.iter
    (fun s ->
      print_endline
        ("two [" ^ s ^ "] "
         ^ show (fun () ->
               let ib = Scanf.Scanning.from_string s in
               let a = Scanf.bscanf ib "%3s" (fun x -> x) in
               let b = Scanf.bscanf ib "%s%n" (fun x n -> x ^ "@" ^ string_of_int n) in
               "[" ^ a ^ "][" ^ b ^ "]")))
    (istrs @ tstrs)
''')
    cases += 2 * (len(INT_STRINGS) + len(TEXT_STRINGS))
    # %S and %C over every byte, and the strings whose escapes are
    # the interesting part.
    body.append(r'''
  for i = 0 to 255 do
    let c = Char.chr i in
    print_endline
      (Printf.sprintf "%%C %d %s %s" i
         (show (fun () -> ss (Printf.sprintf "%C" c) "%C"
                   (fun d -> string_of_int (Char.code d))))
         (show (fun () -> ss (Printf.sprintf "%S" (String.make 1 c)) "%S"
                   (fun s -> string_of_int (Char.code s.[0])))))
  done;
  List.iter
    (fun s ->
      print_endline
        ("%S " ^ show (fun () -> ss (Printf.sprintf "%S" s) "%S" String.escaped)))
    [""; "hi"; "a\"b"; "tab\there"; "\000\001\255"; "back\\slash";
     String.init 256 Char.chr; String.make 3000 'a']
''')
    cases += 256 + 8
    # The bit-pattern run: Printf spells the double three ways and
    # the scanner has to come back to the same bits, or say why not
    # in the same words stock does. Every twenty-third exponent with
    # four fraction shapes, plus an LCG run, plus the specials.
    body.append(r'''
  let bits =
    let acc = ref [0L; 0x8000000000000000L; 0x7ff0000000000000L;
                   0xfff0000000000000L; 0x7ff8000000000000L; 1L; 2L; 3L;
                   0x000fffffffffffffL; 0x0010000000000000L;
                   0x7fefffffffffffffL] in
    for e = 0 to 2046 do
      if e mod 23 = 0 then
        List.iter
          (fun fr ->
            let b = Int64.logor (Int64.shift_left (Int64.of_int e) 52) fr in
            acc := b :: Int64.logor 0x8000000000000000L b :: !acc)
          [0L; 1L; 0xfffffffffffffL; 0x123456789abcdL]
    done;
    let st = ref 0x123456789abcdefL in
    for _ = 1 to 700 do
      st := Int64.add (Int64.mul !st 6364136223846793005L) 1442695040888963407L;
      acc := !st :: !acc
    done;
    !acc in
  print_endline ("bit patterns: " ^ string_of_int (List.length bits));
  List.iter
    (fun b ->
      let x = Int64.float_of_bits b in
      let back fmt_spelling scan =
        show (fun () -> scan fmt_spelling) in
      print_endline
        (Int64.to_string b ^ " "
         ^ back (Printf.sprintf "%.17g" x)
             (fun s -> ss s "%f" (fun y -> Int64.to_string (Int64.bits_of_float y)))
         ^ " "
         ^ back (Printf.sprintf "%h" x)
             (fun s -> ss s "%h" (fun y -> Int64.to_string (Int64.bits_of_float y)))
         ^ " "
         ^ back (Printf.sprintf "%F" x)
             (fun s -> ss s "%F" (fun y -> Int64.to_string (Int64.bits_of_float y)))
         ^ " "
         ^ back (Printf.sprintf "%.6e" x)
             (fun s -> ss s "%e" (fun y -> Int64.to_string (Int64.bits_of_float y)))))
    bits
''')
    # Chunks, so no generated function runs into the frontend's
    # splitting budget with the whole matrix in one body.
    chunks = [body[i:i + 12] for i in range(0, len(body), 12)]
    for i, chunk in enumerate(chunks):
        out.append(f"let chunk{i} () =\n" + ";\n".join(c.strip() for c in chunk))
    out.append("let () = " + "; ".join(f"chunk{i} ()"
                                       for i in range(len(chunks))))
    return "\n".join(out) + "\n", cases, len(chunks)


def main():
    os.makedirs(WORK, exist_ok=True)
    src_text, cases, nchunks = program()
    if (cases, nchunks) != (EXPECTED_CASES, EXPECTED_CHUNKS):
        print("FAIL scanf-matrix case total %d/%d != %d/%d"
              % (cases, nchunks, EXPECTED_CASES, EXPECTED_CHUNKS))
        return 1
    src = os.path.join(WORK, "matrix.ml")
    open(src, "w").write(src_text)
    build = subprocess.run(
        [os.path.join(HERE, "compile.sh"), src, "-o", os.path.join(WORK, "matrix")],
        capture_output=True, text=True)
    if build.returncode != 0:
        print("scanf matrix build failed:", build.stdout[-1000:], build.stderr[-1000:])
        return 1
    subprocess.run(["ocamlc", "-o", os.path.join(WORK, "matrix.ref"), src],
                   check=True, capture_output=True)
    ref = subprocess.run([os.path.join(WORK, "matrix.ref")],
                         capture_output=True, timeout=1800)
    env = dict(os.environ, OCAML_SA_GC_VERBOSE="1")
    got = subprocess.run([os.path.join(WORK, "matrix")],
                         capture_output=True, timeout=1800, env=env)
    if ref.returncode != 0:
        print("scanf matrix: stock failed", ref.stderr[-500:])
        return 1
    nbits = int(ref.stdout.split(b"bit patterns: ")[1].split(b"\n")[0])
    if nbits != EXPECTED_BITS:
        print("FAIL scanf-matrix bit total %d != %d"
              % (nbits, EXPECTED_BITS))
        return 1
    collections = got.stderr.decode().count("collect ")
    if got.stdout == ref.stdout and got.returncode == 0:
        print(f"scanf matrix: {len(ref.stdout)} bytes identical to stock "
              f"4.14.1 ({cases} spelling cases, plus {nbits} float bit "
              f"patterns x 4 spellings = {nbits * 4}, one process, "
              f"{collections} collections)")
        return 0
    a, b = ref.stdout.split(b"\n"), got.stdout.split(b"\n")
    shown = 0
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y and shown < 20:
            print(f"  line {i}: stock {x!r} ours {y!r}")
            shown += 1
    print(f"scanf matrix FAILED: stock {len(a)} lines, ours {len(b)}, "
          f"exit {got.returncode}, stderr {got.stderr[-300:]!r}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
