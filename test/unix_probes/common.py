# Shared .sa probe builder: consts, printing helpers, main assembly.
import os

HELPERS = r'''
@extern sa_print_bytes(&msg: ptr, len: u64) -> void
@const C_NL = utf8:"\n"
@const C_MINUS = utf8:"-"
@const C_HEXD = utf8:"0123456789abcdef"
@const C_NULL = utf8:"NULL"
@const C_LEN = utf8:"len="
@const C_LB = utf8:" ["
@const C_RB = utf8:"]"

@p_i64(n: i64) -> void:
L_ENTRY:
    neg = slt n, 0
    br neg -> L_NEG, L_POS
L_NEG:
    call @sa_print_bytes(&C_MINUS, 1)
    m = sub 0, n
    call @p_i64(m)
    return
L_POS:
    big = sge n, 10
    br big -> L_REC, L_DIG
L_REC:
    q = sdiv n, 10
    call @p_i64(q)
    jmp L_DIG
L_DIG:
    r = srem n, 10
    c = add r, 48
    buf = stack_alloc 8
    store buf+0, c as u8
    call @sa_print_bytes(&buf, 1)
    !buf
    return

@p_nl() -> void:
L_ENTRY:
    call @sa_print_bytes(&C_NL, 1)
    return

@p_hex(p: i64, n: i64) -> void:
L_ENTRY:
    i = 0
L_L:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    a = add p, i
    v = load a+0 as u8
    hi = lshr v, 4
    lo = and v, 15
    buf = stack_alloc 8
    h1 = add &C_HEXD, hi
    c1 = load h1+0 as u8
    store buf+0, c1 as u8
    h2 = add &C_HEXD, lo
    c2 = load h2+0 as u8
    store buf+1, c2 as u8
    call @sa_print_bytes(&buf, 2)
    !buf
    i = add i, 1
    jmp L_L
L_E:
    return

// descriptor buffer: [b]=len, bytes at b+16 (env/fs/proc families)
@p_buf(b: i64) -> void:
L_ENTRY:
    z = eq b, 0
    br z -> L_N, L_Y
L_N:
    call @sa_print_bytes(&C_NULL, 4)
    return
L_Y:
    call @sa_print_bytes(&C_LEN, 4)
    n = load b+0 as i64
    call @p_i64(n)
    call @sa_print_bytes(&C_LB, 2)
    d = add b, 16
    small = slt n, 400
    br small -> L_P, L_SKIP
L_P:
    call @sa_print_bytes(&d, n)
L_SKIP:
    call @sa_print_bytes(&C_RB, 1)
    return

@strlen(p: i64) -> i64:
L_ENTRY:
    i = 0
L_L:
    a = add p, i
    v = load a+0 as u8
    z = eq v, 0
    br z -> L_E, L_B
L_B:
    i = add i, 1
    jmp L_L
L_E:
    return i

@fill(p: i64, n: i64, v: i64) -> void:
L_ENTRY:
    i = 0
L_L:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    a = add p, i
    store a+0, v as u8
    i = add i, 1
    jmp L_L
L_E:
    return

@burn(n: i64) -> i64:
L_ENTRY:
    i = 0
    s = 0
L_L:
    more = slt i, n
    br more -> L_B, L_E
L_B:
    s = add s, i
    s = xor s, 2654435769
    i = add i, 1
    jmp L_L
L_E:
    return s
'''

class Prog:
    def __init__(self, name, externs):
        self.name = name; self.externs = externs
        self.consts = []; self.body = []; self.k = 0
    def C(self, data):
        if isinstance(data, str): data = data.encode()
        self.k += 1; nm = f"S{self.k}"
        if data and all(32 <= b < 127 and b not in (34, 92) for b in data):
            self.consts.append(f'@const {nm} = utf8:"{data.decode()}"')
        elif not data:
            self.consts.append(f'@const {nm} = utf8:""')
        else:
            self.consts.append(f"@const {nm} = hex:" + "".join(f"\\x{b:02x}" for b in data))
        return nm, len(data)
    def w(self, *lines):
        for l in lines: self.body.append(l if l.startswith("L_") or l.endswith(":") else "    " + l)
    def pr(self, s):
        nm, n = self.C(s); self.w(f"call @sa_print_bytes(&{nm}, {n})")
    def kv(self, label, var):
        self.pr(f"{label}="); self.w(f"call @p_i64({var})"); self.pr(" ")
    def kvn(self, label, var):
        self.pr(f"{label}="); self.w(f"call @p_i64({var})", "call @p_nl()")
    def line(self, s): self.pr(s); self.w("call @p_nl()")
    def nl(self): self.w("call @p_nl()")
    def errno(self, label="errno"):
        self.w("en = call @sa_last_errno()"); self.kv(label, "en")
    def st(self, label, call):
        """label=<ret> errno=<en> then newline; ret in r"""
        self.pr(label + " ")
        self.w(f"r = call {call}")
        self.kv("ret", "r"); self.errno(); self.nl()
    def render(self, path):
        out = [f"// probe {self.name}"] + self.externs + [HELPERS] + self.consts
        out += ["", "@main() -> i32:", "L_ENTRY:"] + self.body + ["    return 0", ""]
        open(path, "w").write("\n".join(out))
        print("wrote", path)
