#!/usr/bin/env python3
"""Audit: the OCaml finance-library surface.

The blockchain audit pins the on-chain/crypto
absence, the database audit pins DB libraries, and
the email audit pins mail libraries, but nothing
pinned the established OCaml finance library
surface (found 2026-12-29): Jane Street-style
trading systems, FIX protocol feeds,
Bloomberg/Reuters market data, Stripe/PayPal
payments, QuantLib pricing and double-entry
accounting/invoicing/payroll are how OCaml is used
in finance, and a user project written against one
of them has no step here. Census: all 443 tracked
.ml name none of the finance library words below
(finance/trading/bloomberg/reuters/nasdaq/forex/
portfolio/dividend/invoice/billing/payment/stripe/
paypal/quantlib/orderbook/backtest/arbitrage/
derivative/futures/mortgage/actuarial/payroll/
revenue etc.), quoted or bare;
ledger/accounting/ticker/credit/insurance/tax/loss/
shares/swap/budget appear only exactly as censused
-- frontend and probe senses, not a finance
library -- and no tracked path carries a
finance-library token besides this audit (the five
ledger-claim audits are claim ledgers, not finance).
The surface here is the vendored stdlib core plus
the SA extern host contract; money movement is the
host side of the contract, deliberately. That shape
should change only deliberately, not drift in
unnoticed.

Pinned, 2026-12-29:
- tracked census at least 750, bin .ml set exactly
  the known three;
- vendored stdlib .ml set exactly as censused (41
  units);
- absent finance-library names appear nowhere in
  any tracked .ml, quoted included;
- ledger/accounting/ticker/credit/insurance/tax/
  loss/shares/swap/budget totals exactly as
  censused;
- no tracked finance-library-token path besides
  this audit;
- README's scripts index lists this audit; ci.yml
  runs it.

Run: python3 scripts/ocaml_finance_library_surface_audit.py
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

ZERO_WORDS = ['finance', 'Finance', 'financial', 'Financial', 'trading', 'Trading', 'trader', 'Trader', 'bloomberg', 'Bloomberg', 'reuters', 'Reuters', 'nasdaq', 'Nasdaq', 'nyse', 'NYSE', 'forex', 'Forex', 'cryptocurrency', 'stocks', 'dividend', 'Dividend', 'portfolio', 'Portfolio', 'Ledger', 'Accounting', 'invoice', 'Invoice', 'billing', 'Billing', 'payment', 'Payment', 'payments', 'stripe', 'Stripe', 'paypal', 'PayPal', 'quickbooks', 'xero', 'quant', 'Quant', 'quantlib', 'QuantLib', 'orderbook', 'OrderBook', 'order_book', 'candlestick', 'ohlc', 'OHLC', 'backtest', 'Backtest', 'arbitrage', 'Arbitrage', 'hedging', 'Hedging', 'derivative', 'Derivative', 'derivatives', 'futures', 'Futures', 'yield_curve', 'interest_rate', 'debit', 'Debit', 'loan', 'Loan', 'mortgage', 'Mortgage', 'actuarial', 'Actuarial', 'vat', 'VAT', 'payroll', 'Payroll', 'expense', 'Expense', 'revenue', 'Revenue', 'profit', 'Profit', 'balance_sheet', 'cashflow', 'cash_flow']
QUOTED_ZERO = ['"finance"', '"trading"', '"bloomberg"', '"stripe"', '"quantlib"', '"backtest"']
WORD_TOTALS = {'ledger': 2, 'accounting': 6, 'ticker': 11, 'credit': 1, 'insurance': 1, 'tax': 7, 'loss': 5, 'shares': 10, 'swap': 9, 'budget': 98}
SELF = "scripts/ocaml_finance_library_surface_audit.py"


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
check("absent finance-library names nowhere in tracked .ml",
      not zero_hits, str(dict(zero_hits)))
quoted_hits = collections.Counter()
for token in QUOTED_ZERO:
    for p in all_ml:
        n = texts[p].count(token)
        if n:
            quoted_hits[p + " " + token] += n
check("quoted absent finance-library names nowhere in tracked .ml",
      not quoted_hits, str(dict(quoted_hits)))
for word, expected in sorted(WORD_TOTALS.items()):
    pattern = r"\b" + re.escape(word) + r"\b"
    total = sum(len(re.findall(pattern, texts[p])) for p in all_ml)
    check("word total %s exactly as censused" % word,
          total == expected, "%d != %d" % (total, expected))
paths = sorted(
    p for p in tracked
    if re.search(r"finance|trading|bloomberg|accounting|invoice|billing|payment|stripe|quantlib|ticker|backtest|portfolio", p.lower())
    and p != SELF)
check("no tracked finance-library-token path besides this audit",
      not paths, str(paths))
readme = read_text("README.md")
ci = read_text(".github/workflows/ci.yml")
check("README scripts index lists this audit",
      SELF in readme)
check("ci.yml runs this audit",
      "python3 " + SELF in ci)
print("%d checks, %d failures" % (CHECKS[0], len(FAILS)))
sys.exit(1 if FAILS else 0)
