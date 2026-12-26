#!/usr/bin/env python3
"""Streaming census of load/store copy chains by delta (doff-soff).

Reuses the fieldcopy census chain definition (consecutive mov load/store
pairs, same src/dst/tmp, soff step +-8, delta constant) but streams objdump
without storing disassembly, and breaks chains down by delta so the
delta=+-8 shifted-copy residual pool can be sized on the v0.1.85 binary.
"""
import re, subprocess, sys, collections

BIN = sys.argv[1]
line_re = re.compile(r'^\s*([0-9a-f]+):\t(\S+(?: \S+)?)\s*(.*?)\s*$')
load_re = re.compile(r'^(-?0x[0-9a-f]+|-?\d+)?\((%[a-z0-9]+)\),(%[a-z0-9]+)$')
store_re = re.compile(r'^(%[a-z0-9]+),(-?0x[0-9a-f]+|-?\d+)?\((%[a-z0-9]+)\)$')

def parse():
    p = subprocess.Popen(['objdump', '-d', '--no-show-raw-insn', BIN],
                         stdout=subprocess.PIPE, text=True, bufsize=1 << 20)
    prev = None
    for line in p.stdout:
        m = line_re.match(line)
        if not m:
            continue
        addr = int(m.group(1), 16)
        ops = m.group(3).split('#')[0].strip()
        cur = [addr, m.group(2).strip(), ops, 0]
        if prev is not None:
            prev[3] = addr - prev[0]
            yield prev
        prev = cur
    if prev is not None:
        prev[3] = 1
        yield prev
    p.wait()

insns = list(parse())
print('insns', len(insns))

pairs = []  # (idx, addr, bytes, src, soff, dst, doff, tmp)
for i in range(len(insns) - 1):
    a1, m1, o1, l1 = insns[i]
    a2, m2, o2, l2 = insns[i + 1]
    if m1 not in ('mov', 'movq') or m2 not in ('mov', 'movq'):
        continue
    lm = load_re.match(o1); sm = store_re.match(o2)
    if not lm or not sm:
        continue
    soff = int(lm.group(1), 0) if lm.group(1) else 0
    src, tmp = lm.group(2), lm.group(3)
    if sm.group(1) != tmp:
        continue
    doff = int(sm.group(2), 0) if sm.group(2) else 0
    dst = sm.group(3)
    pairs.append((i, a1, l1 + l2, src, soff, dst, doff, tmp))
print('load-store pairs', len(pairs), 'bytes', sum(p[2] for p in pairs))
print('delta pairs top', collections.Counter(p[6] - p[4] for p in pairs).most_common(15))

chains = []
cur = [pairs[0]] if pairs else []
for p in pairs[1:]:
    q = cur[-1]
    if (p[0] == q[0] + 2 and p[3] == q[3] and p[5] == q[5] and p[7] == q[7]
            and abs(p[4] - q[4]) == 8 and (p[6] - p[4]) == (q[6] - q[4])):
        if len(cur) >= 2 and (cur[-1][4] - cur[-2][4]) != (p[4] - q[4]):
            chains.append(cur); cur = [p]
        else:
            cur.append(p)
    else:
        chains.append(cur); cur = [p]
if cur:
    chains.append(cur)

def cbytes(c):
    return sum(p[2] for p in c)

for minw in (2, 3, 4, 5, 6, 8, 10, 16):
    sel = [c for c in chains if len(c) >= minw]
    print(f'chain >={minw}w: segs={len(sel)} words={sum(len(c) for c in sel)} bytes={sum(cbytes(c) for c in sel)}')

# Per-delta breakdown at several thresholds.
for minw in (4, 8, 16):
    by = collections.defaultdict(lambda: [0, 0, 0])  # delta -> segs, words, bytes
    for c in chains:
        if len(c) >= minw:
            d = c[0][6] - c[0][4]
            by[d][0] += 1; by[d][1] += len(c); by[d][2] += cbytes(c)
    top = sorted(by.items(), key=lambda kv: -kv[1][2])[:15]
    print(f'-- delta breakdown chain >={minw}w (delta segs words bytes):')
    for d, (s, w, b) in top:
        print(f'   delta={d} segs={s} words={w} bytes={b}')

# Focus: delta = +-8 shifted chains.
for d in (8, -8):
    sel = [c for c in chains if len(c) >= 2 and c[0][6] - c[0][4] == d]
    print(f'== delta={d}: chains>=2w segs={len(sel)} bytes={sum(cbytes(c) for c in sel)}')
    for minw in (4, 6, 8, 10, 16, 32):
        s = [c for c in sel if len(c) >= minw]
        print(f'   >={minw}w segs={len(s)} words={sum(len(c) for c in s)} bytes={sum(cbytes(c) for c in s)}')
    big = [c for c in sel if len(c) >= 8]
    print('   words hist >=8w', collections.Counter(len(c) for c in big).most_common(20))
    print('   soff0 hist >=8w', collections.Counter(c[0][4] for c in big).most_common(15))
    print('   doff0 hist >=8w', collections.Counter(c[0][6] for c in big).most_common(15))
    combo = collections.Counter()
    for c in big:
        combo[(c[0][3], c[0][5], c[0][7])] += cbytes(c)
    print('   combos >=8w bytes', combo.most_common(12))
    step = collections.Counter(c[1][4] - c[0][4] for c in big)
    print('   step hist >=8w', step.most_common())
    big.sort(key=lambda c: -cbytes(c))
    for c in big[:15]:
        print(f'   top addr={c[0][1]:#x} words={len(c)} bytes={cbytes(c)} src={c[0][3]} soff={c[0][4]} dst={c[0][5]} doff={c[0][6]} tmp={c[0][7]}')

# Net model: replacing a >=8w chain with one shared-entry call.
# Call site estimate: argument setup (dst/src/n into regs, some already in
# place) + call rel32 5B; use 16B and 24B per site as brackets.
for d in (8, -8, 0):
    for minw in (6, 8, 10):
        sel = [c for c in chains if len(c) >= minw and c[0][6] - c[0][4] == d]
        gross = sum(cbytes(c) for c in sel)
        print(f'model delta={d} >={minw}w segs={len(sel)} gross={gross} '
              f'net@16B/site={gross - 16 * len(sel)} net@24B/site={gross - 24 * len(sel)}')
sel = [c for c in chains if len(c) >= 8 and abs(c[0][6] - c[0][4]) == 8]
gross = sum(cbytes(c) for c in sel)
print(f'model delta=+-8 combined >=8w segs={len(sel)} gross={gross} '
      f'net@16B/site={gross - 16 * len(sel)} net@24B/site={gross - 24 * len(sel)}')

# Residual all-delta model + shape of the largest remaining deltas.
for minw in (4, 6, 8, 10, 16):
    sel = [c for c in chains if len(c) >= minw]
    gross = sum(cbytes(c) for c in sel)
    print(f'model all-delta >={minw}w segs={len(sel)} gross={gross} '
          f'net@16B/site={gross - 16 * len(sel)} net@24B/site={gross - 24 * len(sel)}')
for d in (-24, 24, -32, -40, 16):
    big = [c for c in chains if len(c) >= 8 and c[0][6] - c[0][4] == d]
    print(f'== delta={d} >=8w segs={len(big)} bytes={sum(cbytes(c) for c in big)}')
    print('   soff0 hist', collections.Counter(c[0][4] for c in big).most_common(12))
    print('   doff0 hist', collections.Counter(c[0][6] for c in big).most_common(12))
    print('   words hist', collections.Counter(len(c) for c in big).most_common(12))
    combo = collections.Counter()
    for c in big:
        combo[(c[0][3], c[0][5])] += cbytes(c)
    print('   src/dst bytes', combo.most_common(8))
    prev_m = collections.Counter()
    next_m = collections.Counter()
    for c in big:
        i0 = c[0][0]; i1 = c[-1][0] + 2
        if i0 > 0:
            prev_m[insns[i0 - 1][1]] += 1
        if i1 < len(insns):
            next_m[insns[i1][1]] += 1
    print('   prev insn', prev_m.most_common(10))
    print('   next insn', next_m.most_common(10))
