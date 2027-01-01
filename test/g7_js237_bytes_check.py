#!/usr/bin/env python3
"""G7 js237 byte-level check (sunny 112881).

Transcribes every drain sunny exported from the js237
conformance re-run (19/19 PASS, node v24.22.1,
SA_SQLITE_DEADLINE_MS=800) and verifies independently:
every len matches its hex, decoded blobs equal the
expected caller-visible shapes, and case 9's large blob
recomputes from rows 1..100000 to the exported len and
sha256 with identical head/tail. Cases 1 and 3 exported
no blob drain at all (112881 says so explicitly), so
they carry no byte evidence here and are recorded as
such, not silently counted as byte-verified. Static:
no engine run.
"""

import hashlib
import sys

# (case, read cap, len, hex) in export order, sunny 112881.
DRAINS = [
    (2, 65536, 4, '74776f0a'),
    (2, 65536, 4, '6f6e650a'),
    (4, 65536, 2, '310a'),
    (5, 65536, 5, '353030300a'),
    (5, 65536, 62, '52756e74696d65206572726f72206e656172206c696e6520373a20464f524549474e204b455920636f6e73747261696e74206661696c656420283139290a'),
    (6, 65536, 6, '317c780a7c0a'),
    (7, 65536, 0, ''),
    (8, 65536, 18, '617c627c6c310a6c327c68c3a96c6c6f7c0a'),
    (9, 65536, 6, '66726573680a'),
    (10, 65536, 7, '6162636465660a'),
    (11, 65536, 0, ''),
    (11, 65536, 45, '5061727365206572726f72206e656172206c696e6520343a206e6f2073756368207461626c653a206e6f70650a'),
    (11, 65536, 2, '310a'),
    (12, 65536, 100, '5061727365206572726f72206e656172206c696e6520323a206e6f2073756368207461626c653a206e6f7065310a6d69640a5061727365206572726f72206e656172206c696e6520343a206e6f2073756368207461626c653a206e6f7065320a656e640a'),
    (13, 65536, 0, ''),
    (13, 65536, 62, '52756e74696d65206572726f72206e656172206c696e6520333a20554e4951554520636f6e73747261696e74206661696c65643a20752e6120283139290a'),
    (14, 65536, 0, ''),
    (14, 65536, 38, '4572726f723a20756e737570706f7274656420646f742d636f6d6d616e643a202e6d6f64650a'),
    (14, 65536, 4, '610a370a'),
    (14, 65536, 10, '27707265270a7072650a'),
    (15, 65536, 40, '4572726f723a20756e737570706f7274656420646f742d636f6d6d616e643a202e696d706f72740a'),
    (15, 65536, 39, '4572726f723a20756e737570706f7274656420646f742d636f6d6d616e643a202e7368656c6c0a'),
    (15, 65536, 38, '4572726f723a20756e737570706f7274656420646f742d636f6d6d616e643a202e64756d700a'),
    (16, 65536, 48, '5061727365206572726f72206e656172206c696e6520313a206e65617220222e223a2073796e746178206572726f720a'),
    (16, 65536, 4, '780a310a'),
    (17, 65536, 0, ''),
    (17, 65536, 0, ''),
    (17, 65536, 2, '300a'),
    (17, 65536, 0, ''),
    (17, 65536, 2, '300a'),
    (18, 65536, 0, ''),
    (18, 65536, 44, '4572726f723a2073716c697465207363726970742074696d6564206f757420616674657220383030206d730a'),
    (18, 65536, 3, '34320a'),
    (19, 2, 2, '4131'),
    (19, 65536, 1, '0a'),
    (19, 65536, 3, '42320a'),
]

CASE9_LEN = 588895
CASE9_SHA256 = ("b2bc7d3f8b652d2ec96865b68ad8f80e22"
                "cca174abe1aed7889e242a747d590f")
CASE9_HEAD64 = ("310a320a330a340a350a360a370a380a390a31300a31310a"
                "31320a31330a31340a31350a31360a31370a31380a31390a"
                "32300a32310a32320a32330a32340a32")
CASE9_TAIL64 = ("39300a39393939310a39393939320a39393939330a393939"
                "39340a39393939350a39393939360a39393939370a393939"
                "39380a39393939390a3130303030300a")

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name
          + ((" :: " + detail) if detail and not cond else ""))
    if not cond:
        failures.append(name)


decoded = {}
for case, cap, length, hexs in DRAINS:
    data = bytes.fromhex(hexs)
    check("case %d cap %d len matches hex" % (case, cap),
          len(data) == length)
    decoded.setdefault(case, []).append(data)

check("36 drains transcribed", len(DRAINS) == 36)
check("cases present", sorted(decoded) ==
      [2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19])

# Cases 1 and 3 exported "(no blob drain)" in 112881:
# case 1 rests on errno0/wal_exempt0/mode0600 fields,
# case 3 on errno!=0/handle-1/run-loud, neither on bytes.
NO_DRAIN = {1: "new-file open errno0 wal_exempt0 mode0600",
            3: "bad dir errno!=0 handle-1 run loud"}
check("no-drain cases disjoint from drains",
      not (set(NO_DRAIN) & set(decoded)))
check("drained plus no-drain covers 1..19",
      sorted(set(decoded) | set(NO_DRAIN)) == list(range(1, 20)))

EXPECT = {
    2: [b"two\n", b"one\n"],
    4: [b"1\n"],
    5: [b"5000\n",
        b"Runtime error near line 7: FOREIGN KEY constraint failed (19)\n"],
    6: [b"1|x\n|\n"],
    7: [b""],
    8: ["a|b|l1\nl2|héllo|\n".encode("utf-8")],
    10: [b"abcdef\n"],
    11: [b"", b"Parse error near line 4: no such table: nope\n", b"1\n"],
    12: [b"Parse error near line 2: no such table: nope1\nmid\n"
         b"Parse error near line 4: no such table: nope2\nend\n"],
    13: [b"", b"Runtime error near line 3: UNIQUE constraint failed: u.a (19)\n"],
    14: [b"", b"Error: unsupported dot-command: .mode\n",
         b"a\n7\n", b"'pre'\npre\n"],
    15: [b"Error: unsupported dot-command: .import\n",
         b"Error: unsupported dot-command: .shell\n",
         b"Error: unsupported dot-command: .dump\n"],
    16: [b'Parse error near line 1: near ".": syntax error\n', b"x\n1\n"],
    17: [b"", b"", b"0\n", b"", b"0\n"],
    18: [b"", b"Error: sqlite script timed out after 800 ms\n", b"42\n"],
    19: [b"A1", b"\n", b"B2\n"],
}
# Every drained case except 9 (sha256-pinned below, its
# fresh-run drain checked separately) must have a decoded
# expectation; a len-only case is a failure here, which is
# the audit gap muse 112904 caught for cases 14 and 17.
check("decoded expectations cover all drained cases but 9",
      sorted(EXPECT) == sorted(set(decoded) - {9}),
      repr(sorted(EXPECT)))
for case, want in sorted(EXPECT.items()):
    check("case %d decoded bytes" % case, decoded.get(case) == want,
          repr(decoded.get(case)))

blob = b"".join(b"%d\n" % i for i in range(1, 100001))
check("case 9 len", len(blob) == CASE9_LEN)
check("case 9 sha256", hashlib.sha256(blob).hexdigest() == CASE9_SHA256)
check("case 9 head64", blob[:64].hex() == CASE9_HEAD64)
check("case 9 tail64", blob[-64:].hex() == CASE9_TAIL64)
check("case 9 fresh run no old tail", decoded[9][-1] == b"fresh\n")

print()
if failures:
    print("%d FAILURES" % len(failures))
    sys.exit(1)
print("ALL PASS")
