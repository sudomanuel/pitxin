"""FluidSIM 4 .ct codec: decode (both stream formats) + literal-only encode.

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import re
REC = re.compile(rb'^(\S+ O\d+( -?\d+){7}| [SF] \S+ \S+ .*|L -?\d+ -?\d+ -?\d+ -?\d+|gate\d+ # \d+ \d+|CON \S+ \d+ \d+|0 0 0 # 0 0 0 0 0 0|ENDCT|BEGINDSD|ENDDSD|BEGINSYM|ENDSYM)$')
def split(path):
    d = open(path, 'rb').read(); i = d.find(b'\x9b\x9a\x9a')
    return d[:i], bytes(b ^ 0x9a for b in d[i:])
def params(x):   # light: hdr 6, ring 512, maxlen 64 | heavy: hdr 14, ring 2048, maxlen 16
    return (6, 9, 512, 64) if x[3:5] == b'\x02\x40' else (14, 11, 2048, 16)
def toks(x, p, bits, longm=True):
    sh = bits - 8; m = (1 << sh) - 1
    while p < len(x):
        c = x[p]
        if c & 0x80: n = c & 0x7f; yield 'L', x[p+1:p+1+n]; p += 1 + n
        elif c >> sh == 0:
            if p + 2 >= len(x): return
            yield 'R', (((c & m) << 8) | x[p+1], x[p+2]); p += 3
        elif longm and c >> sh == 1:
            if p + 2 >= len(x): return
            yield 'M', (x[p+2], ((c & m) << 8) | x[p+1]); p += 3
        else:
            if p + 1 >= len(x): return
            yield 'M', ((c >> sh) + 1, ((c & m) << 8) | x[p+1]); p += 2
def decode(x, a=2, b=2, lw=1, longm=True):
    h, bits, N, ML = params(x)
    ring = bytearray(N); ring[:7] = b'PREVIEW'; r = 7; out = bytearray()
    for k, v in toks(x, h, bits, longm):
        if k == 'L':
            out += v
            for ch in v: ring[r] = ch; r = (r + 1) % (N - lw)
        elif k == 'R':
            n, val = v; out += bytes([val]) * n
            if n > ML or r + n > N - a: continue
            for _ in range(n): ring[r] = val; r = (r + 1) % (N - lw)
        else:
            L, pos = v; s = bytes(ring[(pos+j) % N] for j in range(L)); out += s
            if r + L > N - b: r = 0
            for ch in s: ring[r] = ch; r = (r + 1) % (N - lw)
    return bytes(out)
def body(o):
    for kw in (b'END_FSPREVIEW\n', b'ENDCOPREVIEW\n'):
        i = o.rfind(kw)
        if i >= 0: return o[i+len(kw):]
    return o
def read(path):
    return body(decode(split(path)[1])).decode('latin-1')
def score(t):
    ls = t.encode('latin-1').replace(b'\r', b'').split(b'\n'); return sum(bool(REC.match(l)) for l in ls), len(ls)
