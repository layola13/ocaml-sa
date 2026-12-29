#!/usr/bin/env python3
"""Audit: the OCaml blockchain-library surface.

The crypto audit pins the mirage-crypto/digestif/TLS
absence and the database/serialization audits pin
Caqti/Yojson, but nothing pinned the established
OCaml blockchain library surface (found 2026-12-29):
Tezos and related ledger/wallet bindings are how
OCaml programs reach chains, and a user project
written against one of them has no step here.
Census: all 443 tracked .ml name none of the
blockchain library words below (blockchain/bitcoin/
ethereum/tezos/solidity/wallet/cryptocurrency/
mining/satoshi/web3/defi/nft/staking/merkle etc.),
quoted or bare; ledger/token/Token/contract/
validator/proof appear only exactly as censused --
frontend bookkeeping, lexer and contract-word
senses, not a blockchain library -- and no tracked
path carries a blockchain-library token besides
this audit.
The surface here is the vendored stdlib Digest core
plus the SA extern host contract; chain access is
the host side of the contract, deliberately.
That shape should change only deliberately, not
drift in unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent blockchain-library names appear nowhere
  in any tracked .ml, quoted names included;
- the words ledger/token/Token/contract/validator/
  proof count exactly as censused;
- no tracked blockchain-library-token path besides
  this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_blockchain_library_surface_audit.py
"""
import collections
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAILS = []
CHECKS = [0]
BIN_ML = ["bin/dce.ml", "bin/main.ml", "bin/spawn_plan.ml"]
STDLIB_ML = [
    "stdlib/arg.ml", "stdlib/array.ml", "stdlib/atomic.ml",
    "stdlib/bool.ml", "stdlib/buffer.ml", "stdlib/bytes.ml",
    "stdlib/camlinternalAtomic.ml", "stdlib/camlinternalFormat.ml", "stdlib/camlinternalFormatBasics.ml",
    "stdlib/char.ml", "stdlib/condition.ml", "stdlib/ephemeron.ml",
    "stdlib/event.ml", "stdlib/filename.ml", "stdlib/format.ml",
    "stdlib/fun.ml", "stdlib/hashtbl.ml", "stdlib/in_channel.ml",
    "stdlib/int.ml", "stdlib/list.ml", "stdlib/map.ml",
    "stdlib/marshal.ml", "stdlib/mutex.ml", "stdlib/obj.ml",
    "stdlib/option.ml", "stdlib/out_channel.ml", "stdlib/printexc.ml",
    "stdlib/printf.ml", "stdlib/queue.ml", "stdlib/random.ml",
    "stdlib/result.ml", "stdlib/scanf.ml", "stdlib/semaphore.ml",
    "stdlib/seq.ml", "stdlib/set.ml", "stdlib/stack.ml",
    "stdlib/string.ml", "stdlib/thread.ml", "stdlib/uchar.ml",
    "stdlib/unix.ml", "stdlib/weak.ml",
]

ZERO_WORDS = ['blockchain', 'Blockchain', 'bitcoin', 'Bitcoin', 'ethereum', 'Ethereum', 'tezos', 'Tezos', 'solidity', 'Solidity', 'wallet', 'Wallet', 'cryptocurrency', 'Cryptocurrency', 'mining', 'Mining', 'miner', 'Miner', 'satoshi', 'Satoshi', 'web3', 'Web3', 'defi', 'DeFi', 'nft', 'NFT', 'staking', 'Staking', 'merkle', 'Merkle', 'hashchain', 'consensus', 'Consensus', 'smart_contract', 'dapp', 'Dapp', 'mainnet', 'Mainnet', 'testnet', 'Testnet', 'gasfee', 'mempool', 'Mempool', 'hodl', 'altcoin', 'Altcoin', 'binance', 'Binance', 'coinbase', 'Coinbase', 'metamask', 'MetaMask']
QUOTED_ZERO = ['"blockchain"', '"bitcoin"', '"ethereum"', '"tezos"', '"wallet"', '"solidity"']
WORD_COUNTS = {'ledger': {'bin/main.ml': 2}, 'token': {'bin/dce.ml': 7, 'bin/main.ml': 15, 'bin/spawn_plan.ml': 1, 'stdlib/format.ml': 37, 'stdlib/scanf.ml': 38, 'test/corpus/95_scanf.ml': 6, 'test/corpus/96_scanf_buffers.ml': 1, 'test/gc/scanf_gc.ml': 1, 'test/io/54_scanf_file.ml': 2}, 'Token': {'test/corpus/56_polyvariant_rows.ml': 4}, 'contract': {'bin/dce.ml': 4, 'bin/main.ml': 12, 'stdlib/unix.ml': 2, 'test/corpus/99_printexc.ml': 2}, 'validator': {'bin/main.ml': 1}, 'proof': {'bin/dce.ml': 1, 'bin/main.ml': 1, 'bin/spawn_plan.ml': 2, 'stdlib/camlinternalFormatBasics.ml': 1}}
SELF = "scripts/ocaml_blockchain_library_surface_audit.py"


def check(name, ok, detail=""):
    CHECKS[0] += 1
    print("%s %s%s" % ("ok  " if ok else "FAIL", name,
                       (" -- " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(name)


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8",
              errors="ignore") as f:
        return f.read()


out = subprocess.run(["git", "ls-files"], cwd=ROOT,
                     capture_output=True, text=True, timeout=30)
tracked = out.stdout.splitlines()
check("tracked census at least 750", len(tracked) >= 750,
      "%d tracked" % len(tracked))
bin_ml = sorted(p for p in tracked
                if p.startswith("bin/") and p.endswith(".ml"))
check("bin .ml set is exactly the known three",
      bin_ml == BIN_ML, str(bin_ml))
stdlib_ml = sorted(p for p in tracked
                   if p.startswith("stdlib/")
                   and p.endswith(".ml"))
check("vendored stdlib .ml set exactly as censused",
      stdlib_ml == STDLIB_ML, str(stdlib_ml))
all_ml = [p for p in tracked if p.endswith(".ml")]
texts = {p: read_text(p) for p in all_ml}
zero_hits = collections.Counter()
for word in ZERO_WORDS:
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            zero_hits[p + " " + word] += n
check("absent blockchain-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent blockchain-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_COUNTS.items()):
    counts = {}
    pattern = r"\b" + re.escape(word) + r"\b"
    for p in all_ml:
        n = len(re.findall(pattern, texts[p]))
        if n:
            counts[p] = n
    check("word count %s exactly as censused" % word,
          counts == expected, str(counts))
paths = sorted(
    p for p in tracked
    if re.search(r"blockchain|bitcoin|ethereum|tezos|solidity|cryptocurrency", p.lower())
    and p != SELF)
check("no tracked blockchain-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
