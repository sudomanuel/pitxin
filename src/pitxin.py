"""PITXIN -> FluidSIM-P (.ct): lenguaje compacto para circuitos electroneumaticos.

    python pitxin.py circuito.pitxin [-o salida.ct] [--sim "S4, S0=1@5"]
    python pitxin.py circuito.pitxin --l5x PROYECTO.L5X [--nombre PROYECTO]   # ademas, el ladder del PLC

Referencia del lenguaje: PITXIN.md (misma carpeta).
Dibujo: rejilla uniforme, rieles rectos, bobinas alineadas y el trazado de cada cable guardado en el
archivo, de modo que ningun cable toque a otro (lo comprueba ctgen.cruces).

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import os, re, sys
sys.dont_write_bytecode = True                      # sin __pycache__ junto a las herramientas
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import ctgen

GRUPO = {'bi': ('grupo_biestable', 2), 'mono': ('grupo_monoestable', 1), '53': ('grupo_53', 2),
         '53c': ('grupo_53c', 2), '53p': ('grupo_53p', 2), 'se': ('grupo_se', 1), 'sena': ('grupo_sena', 1)}
SIMPLE = {'se', 'sena'}          # simple efecto: un solo tubo (capa)
VENTANA = 5.0                    # mm a cada lado de una marca extra puntual (+A2@50 -> leva de 45 a 55 mm)
TIPO_KW = {'rele': 'rele', 'ton': 'Ton', 'toff': 'Toff', 'cont': 'contador', 'lamp': 'lampara', 'boc': 'bocina', 'y': 'Y'}
PREFIJO = {'K': 'rele', 'T': 'Ton', 'Z': 'contador', 'Y': 'Y', 'H': 'lampara'}
CON_CONTACTOS = {'rele', 'Ton', 'Toff', 'contador'}
PARTE = {'cil': ['CylDGPPAB'], 'val': ['WV_5', 'WV_3'], 'fuente': ['PPE1'], 'regla': ['R_SCHALT']}
BOB = {'rele': ('A1', 'A2'), 'Ton': ('A1', 'A2'), 'Toff': ('A1', 'A2'), 'Y': ('1', '2'),
       'lampara': ('1', '2'), 'bocina': ('1', '2'), 'contador': ('A1', 'A2')}
COL, CH, JG = 72, 45, 22         # columna, alto de un contacto, alto de una fila de empalmes (px)
X0, ANCHO_FILA = 110, 1440       # primera columna del mando; ancho maximo de una fila de escalera (px)
ALTO_LETRA = 1.6                 # alto de la caja de un texto, en veces su altura de letra
ANCHO_LETRA = 0.50               # ancho medio de una letra de texto, en veces su alto (Arial)


class PitxinError(Exception):
    pass


def _tipo_marca(nom):
    return 'p' if re.match(r'^\d*B', nom) else 'r'


def _pos(tok):
    m = re.fullmatch(r'@(-?\d+),(-?\d+)', tok)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _num(tok, n):
    m = re.fullmatch(r'x?(\d+(?:\.\d+)?)s?', tok)
    if not m: raise PitxinError(f'linea {n}: "{tok}" no es un numero')
    return float(m.group(1))


# ---------------------------------------------------------------- expresiones: espacio serie, | paralelo, ' NC
def _expr(txt, n):
    toks, i = [], 0
    for m in re.finditer(r"\s*(?:(\()|(\))|(\|)|([A-Za-z0-9_]+'?))", txt):
        if m.start() != i: break
        toks.append(m.group(1) or m.group(2) or m.group(3) or m.group(4)); i = m.end()
    if txt[i:].strip(): raise PitxinError(f'linea {n}: no entiendo "{txt[i:].strip()}"')
    if not toks: raise PitxinError(f'linea {n}: expresion vacia')
    p = [0]
    def ver(): return toks[p[0]] if p[0] < len(toks) else None
    def o():
        t = [y()]
        while ver() == '|': p[0] += 1; t.append(y())
        return t[0] if len(t) == 1 else ('p', [b for x in t for b in (x[1] if x[0] == 'p' else [x])])
    def y():
        t = []
        while ver() not in (None, '|', ')'): t.append(a())
        if not t: raise PitxinError(f'linea {n}: falta un contacto antes de "{ver() or "fin"}"')
        return t[0] if len(t) == 1 else ('s', [b for x in t for b in (x[1] if x[0] == 's' else [x])])
    def a():
        t = ver(); p[0] += 1
        if t == '(':
            e = o()
            if ver() != ')': raise PitxinError(f'linea {n}: falta ")"')
            p[0] += 1; return e
        return ('c', t.rstrip("'"), t.endswith("'"))
    e = o()
    if p[0] != len(toks): raise PitxinError(f'linea {n}: sobra "{toks[p[0]]}"')
    return e


def _hojas(e):
    return [e] if e[0] == 'c' else [h for x in e[1] for h in _hojas(x)]


# ---------------------------------------------------------------- lectura del programa
def parse(src):
    P = dict(cils=[], diag=None, manual={}, filas=[dict(pos=None, peld=[])], props=[], presion=None,
             tests=[], textos=[], lienzo=None, regs=[], pres=[], seq=None, cfg={}, plc={}, titulos=True)
    for n, raw in enumerate(src.splitlines(), 1):
        q = re.search(r'"[^"]*"', raw); texto = q.group(0)[1:-1] if q else None
        linea = (raw[:q.start()] + '""' + raw[q.end():]) if q else raw
        linea = linea.split('#', 1)[0].strip()
        if not linea: continue
        t = linea.split(); k = t[0]
        if k in ('---', 'fila'):
            P['filas'].append(dict(pos=_pos(t[-1]) if len(t) > 1 else None, peld=[]))
        elif k == 'cil':
            pos = _pos(t[-1]); t = t[:-1] if pos else t
            ext = [x for x in t if x.startswith('+')]; t = [x for x in t if not x.startswith('+')]
            if len(t) < 5 or t[2] not in GRUPO:
                raise PitxinError(f'linea {n}: cil NOMBRE {{{"|".join(GRUPO)}}} MARCA0 MARCA1 Y+ [Y-] [+MARCA@mm] [@x,y]')
            ns = GRUPO[t[2]][1]
            if len(t) != 5 + ns: raise PitxinError(f'linea {n}: la valvula {t[2]} lleva {ns} solenoide(s)')
            marcas, extra = [], []
            for m in t[3:5]:
                tp, _, nom = m.rpartition(':')
                marcas.append((nom, tp or _tipo_marca(nom)))
            for x in ext:
                m = re.fullmatch(r'\+((?:[prd]:)?\w+)@(\d+(?:\.\d+)?)(?:-(\d+(?:\.\d+)?))?', x)
                if not m: raise PitxinError(f'linea {n}: marca extra "{x}": +NOMBRE@mm o +NOMBRE@desde-hasta (ej. +A2@50)')
                tp, _, nom = m.group(1).rpartition(':')
                lo = float(m.group(2)); hi = float(m.group(3)) if m.group(3) else lo
                if not m.group(3): lo, hi = max(0.0, lo - VENTANA), lo + VENTANA    # leva de 10 mm: a velocidad real
                                                                                    # FluidSIM se salta una marca puntual
                extra.append((nom, tp or _tipo_marca(nom), (lo, hi)))
            P['cils'].append(dict(nombre=t[1], valv=t[2], marcas=marcas, extra=extra, sol=t[5:5 + ns], pos=pos, n=n))
        elif k == 'reg':
            m = re.fullmatch(r'reg\s+(\w+)([+-])\s+(\d+(?:\.\d+)?)\s*%?(?:\s+(in|out))?', linea)
            if not m: raise PitxinError(f'linea {n}: reg CIL+|CIL- APERTURA% [in|out]  (ej. reg A+ 30)')
            P['regs'].append(dict(cil=m.group(1), mov=m.group(2), nivel=float(m.group(3)), modo=m.group(4), n=n))
        elif k in ('pres', 'presostato'):
            m = re.fullmatch(r'\w+\s+(\w+)\s+(\w+)([+-])\s+(\d+(?:\.\d+)?)\s*(?:bar)?', linea)
            if not m: raise PitxinError(f'linea {n}: pres NOMBRE CIL+|CIL- BAR  (ej. pres PS1 A+ 4)')
            P['pres'].append(dict(nombre=m.group(1), cil=m.group(2), mov=m.group(3), bar=float(m.group(4)), n=n))
        elif k == 'seq':
            P['seq'] = dict(txt=((P['seq']['txt'] + ' ') if P['seq'] else '') + linea[3:].strip(), n=n)
        elif k in ('metodo', 'marcha', 'paro', 'emergencia', 'ciclo', 'memorias'):
            if len(t) % 2: raise PitxinError(f'linea {n}: {k} VALOR (ej. marcha S1 paro S2, metodo minimo, ciclo continuo)')
            for a_, b_ in zip(t[0::2], t[1::2]):
                if a_ not in ('metodo', 'marcha', 'paro', 'emergencia', 'ciclo', 'memorias'): raise PitxinError(f'linea {n}: no entiendo "{a_}"')
                P['cfg'][a_] = (b_, n)
        elif k == 'diag':
            pos = _pos(t[-1]); t = t[:-1] if pos else t
            seg = [x for x in t[1:] if re.fullmatch(r'\d+s', x)]
            P['diag'] = dict(cils=[x for x in t[1:] if x not in seg], seg=int(seg[0][:-1]) if seg else 30, pos=pos, n=n)
        elif k in ('puls', 'inter', 'sel'):
            for x in t[1:]: P['manual'][x] = ('P' if k == 'puls' else 'I', n)
        elif k == 'presion':
            P['presion'] = _num(t[1], n)
        elif k == 'lienzo':
            if len(t) != 2 or t[1] not in ctgen.PAPELES: raise PitxinError(f'linea {n}: lienzo {{A4|A3|A2|A1}}{{h|v}}')
            P['lienzo'] = t[1]
        elif k == 'titulos':                              # titulos si|no: rotulos de zona y secuencia en el dibujo
            if len(t) != 2 or t[1] not in ('si', 'no'): raise PitxinError(f'linea {n}: titulos si|no')
            P['titulos'] = t[1] == 'si'
        elif k == 'plc':                                  # plc NOMBRE DIRECCION [nc]  (E/S del PLC Allen-Bradley)
            if len(t) not in (3, 4) or (len(t) == 4 and t[3] != 'nc'):
                raise PitxinError(f'linea {n}: plc NOMBRE DIRECCION [nc]  (ej. plc S0 Local:1:I.Data.8 nc)')
            P['plc'][t[1]] = (t[2], len(t) == 4)
        elif k == 'txt':
            if texto is None: raise PitxinError(f'linea {n}: txt "texto" [@x,y] [h16]')
            hh = [int(x[1:]) for x in t if re.fullmatch(r'h\d+', x)]
            P['textos'].append(dict(texto=texto, pos=_pos(t[-1]), h=hh[0] if hh else 16))
        elif k == 'test':
            if '->' not in linea: raise PitxinError(f'linea {n}: test EVENTOS -> SECUENCIA')
            ev, esp = linea[4:].split('->', 1)
            P['tests'].append(dict(ev=ev.strip(), esp=esp.strip(), n=n))
        elif '=' in linea:
            izq, der = [x.strip() for x in linea.split('=', 1)]
            mp = re.fullmatch(r'(\w+)\.(\w+)(?:\.(\w+))?(?::(\w))?', izq)
            if mp and mp.group(2) != 'r':
                P['props'].append(dict(obj=mp.group(1), a=mp.group(2), b=mp.group(3), tipo=mp.group(4), val=der, n=n))
                continue
            ti = izq.split(); reset = False
            tipo = TIPO_KW.get(ti[0]) if len(ti) > 1 and ti[0] in TIPO_KW else None
            if tipo: ti = ti[1:]
            nom = ti[0]
            if nom.endswith('.r'): nom, reset = nom[:-2], True
            if not tipo and not reset:
                tipo = PREFIJO.get(re.sub(r'^\d+', '', nom)[:1])
                if not tipo: raise PitxinError(f'linea {n}: no se que es {nom}; usa rele|ton|toff|cont|lamp|boc|y {nom} = ...')
            par = {}
            for x in ti[1:]:
                if x == 'off': tipo = 'Toff'
                elif tipo in ('Ton', 'Toff'): par['delay'] = _num(x, n)
                elif tipo == 'contador': par['count'] = int(_num(x, n))
                else: raise PitxinError(f'linea {n}: parametro "{x}" no aplica a {nom}')
            if tipo in ('Ton', 'Toff') and 'delay' not in par: raise PitxinError(f'linea {n}: {nom} necesita tiempo (ej. {nom} 2s = ...)')
            P['filas'][-1]['peld'].append(dict(nombre=nom, tipo=tipo, par=par, reset=reset, expr=_expr(der, n), n=n))
        else:
            raise PitxinError(f'linea {n}: no entiendo "{linea}"')
    return P


# ---------------------------------------------------------------- chequeos
def _renombrar(e, viejo, nuevo):
    if e[0] == 'c': return ('c', nuevo, e[2]) if e[1] == viejo else e
    return (e[0], [_renombrar(x, viejo, nuevo) for x in e[1]])


def multiuso(P):
    """FluidSIM no deja que dos contactos compartan la etiqueta de un pulsador/interruptor: si uno se usa en
    varios sitios, se le pone un rele auxiliar (KS1 = S1) y los demas usan contactos de ese rele. -> avisos"""
    usos, primera, av = {}, {}, []
    for fi, f in enumerate(P['filas']):
        for r in f['peld']:
            for _, nom, _ in _hojas(r['expr']):
                if nom in P['manual']:
                    usos[nom] = usos.get(nom, 0) + 1; primera.setdefault(nom, (fi, r['n']))
    nombres = {r['nombre'] for f in P['filas'] for r in f['peld']} | set(P['manual'])
    for x in [x for x, k in usos.items() if k > 1]:
        k = 'K' + x
        while k in nombres: k += '_'
        nombres.add(k)
        for f in P['filas']:
            for r in f['peld']: r['expr'] = _renombrar(r['expr'], x, k)
        fi, n = primera[x]
        P['filas'][fi]['peld'].insert(0, dict(nombre=k, tipo='rele', par={}, reset=False, expr=('c', x, False), n=n))
        av.append(f'{x} se usa en {usos[x]} sitios: se agrego el rele {k} = {x} y sus contactos')
    return av


def chequear(P):
    err, av = [], []
    marcas = {nom: tp for c in P['cils'] for nom, tp in c['marcas']}
    marcas.update({nom: tp for c in P['cils'] for nom, tp, _ in c['extra']})
    marcas.update({s['nombre']: 'd' for s in P['pres']})
    cils = {c['nombre']: c for c in P['cils']}
    lineas = set()
    for r in P['regs'] + P['pres']:
        cl = cils.get(r['cil'])
        if cl is None: err.append(f"linea {r['n']}: {r['cil']} no es un cil"); continue
        if 'nivel' in r and not 0 <= r['nivel'] <= 100: err.append(f"linea {r['n']}: la apertura va de 0 a 100 %")
        if 'bar' in r and cl['valv'] in SIMPLE and r['mov'] == '-':
            err.append(f"linea {r['n']}: {r['cil']} es de simple efecto: su presostato va en {r['cil']}+")
        clave = (r['cil'], r['mov'], 'nivel' in r)
        if clave in lineas: err.append(f"linea {r['n']}: repetido para {r['cil']}{r['mov']}")
        lineas.add(clave)
    bobinas = {}
    for f in P['filas']:
        for r in f['peld']:
            if r['reset']: continue
            if r['nombre'] in bobinas: err.append(f"linea {r['n']}: {r['nombre']} ya tiene bobina (linea {bobinas[r['nombre']]['n']})")
            bobinas[r['nombre']] = r
    sol = {s: c['nombre'] for c in P['cils'] for s in c['sol']}
    vistos = {}
    for grupo, noms in (('cilindro', [c['nombre'] for c in P['cils']]), ('marca/presostato', list(marcas)),
                        ('pulsador/interruptor', list(P['manual'])), ('bobina', list(bobinas))):
        for x in noms:
            if x in vistos: err.append(f'{x} esta repetido ({vistos[x]} y {grupo})')
            vistos.setdefault(x, grupo)
    usos = {}
    for f in P['filas']:
        for r in f['peld']:
            if r['reset'] and (r['nombre'] not in bobinas or bobinas[r['nombre']]['tipo'] != 'contador'):
                err.append(f"linea {r['n']}: {r['nombre']}.r necesita un contador {r['nombre']} = ...")
            if r['tipo'] == 'Y' and not r['reset'] and r['nombre'] not in sol:
                err.append(f"linea {r['n']}: {r['nombre']} no es solenoide de ningun cil")
            for _, nom, nc in _hojas(r['expr']):
                usos[nom] = usos.get(nom, 0) + 1
                if nom in marcas or nom in P['manual']: continue
                if nom in bobinas:
                    if bobinas[nom]['tipo'] not in CON_CONTACTOS: err.append(f"linea {r['n']}: {nom} ({bobinas[nom]['tipo']}) no tiene contactos")
                    continue
                err.append(f"linea {r['n']}: {nom} no esta definido (cil, puls, inter o bobina {nom} = ...)")
    for x, (tp, n) in P['manual'].items():
        if usos.get(x, 0) == 0: av.append(f'{x} declarado pero no usado')
    for s, c in sol.items():
        if s not in bobinas: av.append(f'solenoide {s} de {c} sin bobina ({s} = ...)')
    for pr in P['props']:
        if pr['obj'] not in {c['nombre'] for c in P['cils']} and pr['obj'] not in bobinas:
            err.append(f"linea {pr['n']}: {pr['obj']} no es un cil ni una bobina")
    if P['diag']:
        for x in P['diag']['cils']:
            if x not in {c['nombre'] for c in P['cils']}: err.append(f"linea {P['diag']['n']}: diag {x} no es un cil")
    return err, av, marcas


# ---------------------------------------------------------------- dibujo
class Dibujo:
    def __init__(self, c):
        self.c, self.k, self.anc, self.usados = c, 0, {}, set()

    def nom(self, p):
        self.k += 1; return f'{p}{self.k}'

    def ancla(self, typ, puerto, giro=0):
        """Centro del puerto respecto del punto de insercion (px), con el componente girado `giro` grados."""
        if (typ, puerto, giro) not in self.anc:
            T = self.c.lib.t[typ]; ox, oy = T['origin']
            h = [int(v) for v in T['objs'][str(T['ports'][puerto])][0].split()[2:6]]
            x, y = (h[0] + h[2]) / 2, (h[1] + h[3]) / 2
            if giro == 180:
                m = [int(v) for v in T['objs'][str(T['order'][0])][0].split()[2:6]]
                x, y = m[0] + m[2] - x, m[1] + m[3] - y
            self.anc[(typ, puerto, giro)] = ((x - ox) / 1024, (y - oy) / 1024)
        return self.anc[(typ, puerto, giro)]

    def lados(self, typ, puerto, giro=0):
        """(px del puerto al borde izquierdo, px del puerto al borde derecho) del componente."""
        T = self.c.lib.t[typ]; ox = T['origin'][0]
        m = [int(v) for v in T['objs'][str(T['order'][0])][0].split()[2:6]]
        ax = self.ancla(typ, puerto, giro)[0]
        return ax - (m[0] - ox) / 1024, (m[2] - ox) / 1024 - ax

    def poner(self, typ, puerto, cx, cy, **kw):
        """Inserta `typ` con el centro de `puerto` en (cx, cy) px."""
        ax, ay = self.ancla(typ, puerto, kw.get('rot', 0)); n = self.nom('o')
        self.c.add(n, typ, cx - ax, cy - ay, **kw); return n

    def nodo(self, cx, cy):
        return self.poner('nodo', 'a', cx, cy)

    def codo(self, desde, hasta, via_px=None):
        """Cable con un codo: desde `desde` hasta la columna de `hasta` por la altura de `desde` (o via_px)."""
        pa, pb = self.c.pc(desde), self.c.pc(hasta)
        via = via_px if via_px is not None else [(pb[0], pa[1])]
        self.c.wire((desde, hasta, via))


def _contacto(D, nom, nc, marcas, manual):
    """(plantilla, puerto de entrada, de salida, sustituciones)."""
    if nom in manual:
        if manual[nom][0] == 'P': return (('pulsNC', '1', '2') if nc else ('pulsNA', '3', '4')) + ([],)
        return (('interNC', '1', '2') if nc else ('interNA', '3', '4')) + ([],)
    st = [] if nom not in marcas else [(r'^ S SWITCH_TYPE I ', {'r': '2', 'p': '1', 'd': '0'}[marcas[nom]])]
    return (('NC', '1', '2') if nc else ('NA', '3', '4')) + (st,)


def _tam(e, arriba):
    """(columnas, alto px) de un bloque."""
    if e[0] == 'c': return 1, CH
    if e[0] == 's':
        w = h = 0
        for k, x in enumerate(e[1]):
            a, b = _tam(x, arriba and k == 0); w, h = max(w, a), h + b
        return w, h
    ts = [_tam(b, arriba) for b in e[1]]
    return sum(t[0] for t in ts), max(t[1] for t in ts) + JG + (0 if arriba else JG)


def _cabeza(e):
    """Bloque en paralelo con que empieza un peldano (la malla que se cierra arriba), o None."""
    if e[0] == 'p': return e
    if e[0] == 's' and e[1][0][0] == 'p': return e[1][0]
    return None


def _alto_fila(e, H):
    """Alto (px) del peldano si su malla de arriba se estira hasta H (todas las mallas de la fila iguales)."""
    cab = _cabeza(e)
    if cab is None or not H: return _tam(e, True)[1]
    return _tam(e, True)[1] - _tam(cab, True)[1] + max(H, _tam(cab, True)[1])


def _colocar(D, e, cx, y, arriba, marcas, manual, H=None):
    """Coloca el bloque con su columna izquierda en cx. Devuelve (entrada, salida); si `arriba`,
    entrada = lista de puertos que van al riel +24V. Todo cable queda recto o con un solo codo.
    H: alto comun de la malla de arriba en la fila: todas sus ramas se cierran a la misma altura."""
    c = D.c
    if e[0] == 'c':
        typ, a, b, subs = _contacto(D, e[1], e[2], marcas, manual)
        n = D.poner(typ, a, cx, y + 4, label=e[1], subs=subs)
        return ([f'{n}.{a}'] if arriba else f'{n}.{a}'), f'{n}.{b}'
    if e[0] == 's':
        ent = sal = None; yy = y
        for k, x in enumerate(e[1]):
            h = H if k == 0 and arriba and x[0] == 'p' else None
            i, o = _colocar(D, x, cx, yy, arriba and k == 0, marcas, manual, h)
            if k == 0: ent = i
            else: c.wire((sal, i, []))                       # misma columna: recto
            sal = o; yy += max(_tam(x, arriba and k == 0)[1], h or 0)
        return ent, sal
    yb = y if arriba else y + JG
    xs, ents, sals = [], [], []; x = cx
    for b in e[1]:
        i, o = _colocar(D, b, x, yb, arriba, marcas, manual)
        xs.append(x); ents.append(i); sals.append(o); x += _tam(b, arriba)[0] * COL
    n = len(sals)
    alto = max(_tam(b, arriba)[1] for b in e[1])
    if H and arriba: alto = max(alto, H - JG)                 # malla igual a las de los otros peldanos
    yj = yb + alto + JG / 2 - 6
    prev = None
    for k in range(n - 2, -1, -1):                            # union de ramas hacia la columna izquierda
        j = D.nodo(xs[k], yj); c.wire((sals[k], f'{j}.a', []))
        if k == n - 2: D.codo(sals[-1], f'{j}.b', [(c.pc(sals[-1])[0], c.pc(f'{j}.b')[1])])
        else: c.wire((prev, f'{j}.b', []))
        prev = f'{j}.c'
    if arriba: return [p for i in ents for p in i], prev
    ys = y + JG / 2 - 6; nxt = None
    for k in range(n - 2, -1, -1):                            # derivacion desde la columna izquierda
        j = D.nodo(xs[k], ys); c.wire((f'{j}.b', ents[k], []))
        if k == n - 2: D.codo(f'{j}.c', ents[-1], [(c.pc(ents[-1])[0], c.pc(f'{j}.c')[1])])
        else: c.wire((f'{j}.c', nxt, []))
        nxt = f'{j}.a'
    return nxt, prev


def _riel(D, fuente, puertos, x_fuente, y):
    """Riel recto a la altura y: fuente a la izquierda y un empalme sobre (o bajo) cada columna."""
    c = D.c; pts = sorted(puertos, key=lambda p: c.pc(p)[0])
    f = D.poner(fuente, 'p', x_fuente, y); prev = f'{f}.p'
    for k, p in enumerate(pts):
        if k == len(pts) - 1:
            D.codo(prev, p, [(c.pc(p)[0], c.pc(prev)[1])]); break
        j = D.nodo(c.pc(p)[0] / 1024, y)
        c.wire((prev, f'{j}.a', []), (f'{j}.b', p, [])); prev = f'{j}.c'


def _hueco(lib, typ):
    """(px del puerto del cilindro al de su valvula, alto de ese puerto en el cilindro, tope del grupo) del modelo."""
    T = lib.t[typ]; O = T['objs']; cyl = T['order'][0]; cap = T['gates'][str(cyl)][0]; oy = T['origin'][1] / 1024
    cy = lambda i: (lambda h: (int(h[3]) + int(h[5])) / 2048)(O[str(i)][0].split())
    _, a, b = next(x for x in T['cons'] if cap in x[1:])
    tope = min(int(O[str(i)][0].split()[3]) / 1024 for i in T['order']) - oy
    return cy(b if a == cap else a) - cy(cap), cy(cap) - oy, tope


def _extras(P, cl):
    """Reguladores y presostatos del cilindro por tubo: 'capa' (lado del embolo) o 'anular' (lado del vastago)."""
    simple, regs, pres = cl['valv'] in SIMPLE, {}, {}
    for r in P['regs']:
        if r['cil'] != cl['nombre']: continue
        modo = r['modo'] or ('in' if simple and r['mov'] == '+' else 'out')   # por defecto se estrangula el escape
        if simple and (r['mov'] == '+') != (modo == 'in'):
            raise PitxinError(f"linea {r['n']}: {r['cil']} es de simple efecto: reg {r['cil']}+ estrangula la entrada y reg {r['cil']}- la salida")
        if simple: tubo = 'capa'
        else: tubo = ('capa' if r['mov'] == '+' else 'anular') if modo == 'in' else ('anular' if r['mov'] == '+' else 'capa')
        if tubo in regs: raise PitxinError(f"linea {r['n']}: ese tubo de {r['cil']} ya tiene regulador")
        regs[tubo] = dict(nivel=r['nivel'], sale=(modo == 'out'), n=r['n'])
    for s in P['pres']:
        if s['cil'] == cl['nombre']: pres['capa' if s['mov'] == '+' else 'anular'] = s
    return regs, pres


Y_T, Y_R0, Y_RP, H_REG, Y_V = 22, 30, 66, 60, 35   # bajo el puerto del cilindro: T, regulador (sin/con presostato)...


def _necesita(regs, pres):
    """px que hacen falta entre el puerto del cilindro y el de la valvula."""
    nec = 0
    for tubo in ('capa', 'anular'):
        if tubo in regs: nec = max(nec, (Y_RP if pres else Y_R0) + H_REG + Y_V)
        elif tubo in pres: nec = max(nec, Y_T + 30)
    return nec


def _grupo(c, D, cl, typ, gx, gy, dH, regs, pres, kw):
    """Grupo neumatico; con reguladores/presostatos sube el cilindro dH px y los intercala en sus tubos.
    -> (objetos, conexiones) del grupo."""
    U = ctgen.U; n0, k0 = c.n, len(c.cons)
    c.add(cl['nombre'], typ, gx, gy, **kw)
    cyl = c.main[cl['nombre']]; cps = c.puertos(cyl)
    regla = next(i for i in range(n0, c.n) if c.tipo(i) == 'R_SCHALT')
    if dH: c.mover([cyl] + cps + [regla], 0, -dH)
    fijos = []
    for tubo, p in zip(('capa', 'anular'), cps):
        r, s = regs.get(tubo), pres.get(tubo)
        if not r and not s: continue
        ci = next(k for k in range(k0, len(c.cons)) if p in c.cons[k][1:])
        q = c.cons[ci][2] if c.cons[ci][1] == p else c.cons[ci][1]
        px, py = (v / U for v in c.centro(p))
        cadena = [p]
        if s:                                                   # T en el tubo y presostato a un lado
            yt = py + Y_T; t = D.poner('teep', 'a', px, yt)
            cadena += [c.port[f'{t}.a'], c.port[f'{t}.b']]
            kp = dict(label=s['nombre'], subs=[(r'^ S P_SOLL F ', f"{s['bar']:g}")])
            if tubo == 'anular':
                w = D.poner('presostato', 'p', px + 30, yt, **kp); c.wire((f'{t}.c', f'{w}.p', []), kind='PLine')
            else:                                               # a la izquierda: el tubo lo rodea y entra por su borde
                xp, yp = px - 75, yt - 24; w = D.poner('presostato', 'p', xp, yp, **kp)
                xl = int((xp - 14) * U)
                c.wire((f'{t}.c', f'{w}.p', [(xl, int(yt * U)), (xl, int(yp * U))]), kind='PLine')
            fijos.append(len(c.cons) - 1)
        if r:                                                   # regulador girado para estrangular el escape
            est = 'ab'[ctgen.REG_ESTRANGULA]
            sup = est if r['sale'] else ('b' if est == 'a' else 'a')      # puerto hacia el cilindro (arriba)
            inf = 'b' if sup == 'a' else 'a'; giro = 180 if sup == 'a' else 0
            el, er = D.lados('regulador', sup, giro)
            if tubo == 'capa': xr = px if er <= 12 else px - er - 6
            else: xr = px if el <= 12 else px + el + 6
            g = D.poner('regulador', sup, xr, py + (Y_RP if pres else Y_R0), rot=giro,
                        subs=[(r'^ S LEVEL F ', f"{r['nivel']:g}")])
            cadena += [c.port[f'{g}.{sup}'], c.port[f'{g}.{inf}']]
        cadena.append(q)
        pares = list(zip(cadena[0::2], cadena[1::2]))
        c.cons[ci] = ('PLine',) + pares[0]; c.via.pop(ci, None)
        c.cons += [('PLine', a, b) for a, b in pares[1:]]
    hechos = []
    for k in fijos:
        _, a, b = c.cons[k]
        hechos += ctgen._segs(ctgen._ortogonal([c.centro(a)] + [tuple(v) for v in c.via[k]] + [c.centro(b)]))
    c.rutas_z([k for k in range(k0, len(c.cons)) if k not in fijos], hechos)
    return list(range(n0, c.n)), list(range(k0, len(c.cons)))


def _caja(c, objs, cis):
    """Rectangulo (px) de un grupo, con sitio para etiquetas de solenoides y el vastago extendido."""
    x0 = y0 = 1e9; x1 = y1 = -1e9
    for i in objs:
        t = c.tipo(i)
        if t.endswith(('Connection', 'connection')): continue
        a = c.caja(i)
        izq = 26 if t.startswith('WV_') else 0; der = 26 if t.startswith('WV_') else 70 if t == 'CylDGPPAB' else 0
        x0, x1, y0, y1 = min(x0, a[0] - izq), max(x1, a[2] + der), min(y0, a[1]), max(y1, a[3])
    for k in cis:
        for x, _ in c.via.get(k) or []: x0, x1 = min(x0, x / ctgen.U), max(x1, x / ctgen.U)
    return x0, y0, x1, y1


def _props_grupo(P, cl, lib, typ):
    ps, pa, pres = {}, {}, P['presion']
    for pr in P['props']:
        if pr['obj'] != cl['nombre']: continue
        if pr['b'] is None and pr['a'] == 'carrera':
            ps.setdefault('CylDGPPAB', []).append((r'^ S HUB F ', pr['val']))
            ps.setdefault('R_SCHALT', []).extend((rf'^ S {k} F ', pr['val']) for k in ('pos1', 'pos_l_1', 'pos_r_1'))
        elif pr['b'] is None and pr['a'] == 'presion': pres = pr['val']
        elif pr['b'] is not None and pr['a'] in PARTE:
            objs = [b for b in lib.t[typ]['objs'].values() if b[0].split()[0] in PARTE[pr['a']]]
            existe = any(re.match(rf'^ S {re.escape(pr["b"])} \S+ ', l) for b in objs for l in b)
            for t in PARTE[pr['a']]:
                if existe: ps.setdefault(t, []).append((rf'^ S {re.escape(pr["b"])} \S+ ', pr['val']))
                elif pr['tipo']: pa.setdefault(t, []).append(f" S {pr['b']} {pr['tipo']} {pr['val']}")
                else: raise PitxinError(f"linea {pr['n']}: {pr['a']} de {cl['nombre']} no tiene {pr['b']}; "
                                        f"para crearla usa {cl['nombre']}.{pr['a']}.{pr['b']}:TIPO=valor (F, I, S o B)")
        else:
            raise PitxinError(f"linea {pr['n']}: propiedad desconocida; usa carrera, presion o PARTE.PROP (cil, val, fuente, regla)")
    if pres is not None: ps.setdefault('PPE1', []).append((r'^ S P_LIM F ', f'{pres:g}' if isinstance(pres, float) else str(pres)))
    for k, (nom, _, (lo, hi)) in enumerate(cl['extra'], 2):        # marcas extra de la regla (punto o ventana)
        pa.setdefault('R_SCHALT', []).extend([f' S label{k} S {nom}', f' S pos{k} F {(lo + hi) / 2:g}',
                                              f' S pos_l_{k} F {lo:g}', f' S pos_r_{k} F {hi:g}'])
    return ps, pa


def compilar(P, marcas):
    c = ctgen.Circuit(); D = Dibujo(c); lib = c.lib
    # --- neumatica: grupos con las reglas, los cilindros y las valvulas a la misma altura en todos
    #     (el hueco cilindro-valvula es el mayor que pida algun grupo) y separados por el mismo espacio
    specs = []
    for cl in P['cils']:
        typ = GRUPO[cl['valv']][0]; hueco, pcy, tope = _hueco(lib, typ); regs, pres = _extras(P, cl)
        specs.append((cl, typ, hueco, pcy, tope, regs, pres))
    G = max([max(s[2], _necesita(s[5], s[6])) for s in specs] or [0])
    tit = P.get('titulos', True)
    # renglon de titulo sobre la neumatica, debajo de los txt que el usuario haya puesto arriba de la hoja
    YT = max([tx['pos'][1] + int(1.3 * tx['h']) + 10 for tx in P['textos'] if tx['pos'] and tx['pos'][1] < 40] or [24])
    TT = YT + 3 if tit and specs else 0                     # lo de abajo empieza en 24 + TT
    fondo, cursor = 0, 40
    for cl, typ, hueco, pcy, tope, regs, pres in specs:
        ps, pa = _props_grupo(P, cl, lib, typ)
        kw = dict(label=cl['nombre'], marks=tuple(m for m, _ in cl['marcas']), solenoids=tuple(cl['sol']),
                  part_subs=ps, part_add=pa)
        if cl['pos']: (gx, gy), dH = cl['pos'], max(0, _necesita(regs, pres) - hueco)
        else: gx, gy, dH = cursor, 24 + TT - tope + G - hueco, G - hueco
        objs, cis = _grupo(c, D, cl, typ, gx, gy, dH, regs, pres, kw)
        x0, _, x1, y1 = _caja(c, objs, cis)
        if not cl['pos']: c.trasladar(objs, cis, cursor - x0, 0); x1 += cursor - x0
        cursor = max(cursor, x1 + 40); fondo = max(fondo, y1)
    x_diag = cursor + 10
    if P['diag']:
        dx, dy = P['diag']['pos'] or (cursor + 10, 24 + TT)
        x_diag = dx
        c.add('DG', 'diagrama', dx, dy, subs=[(r'^ S diag_scroll_range F ', str(P['diag']['seg']))]).diagrama('DG', P['diag']['cils'])
        cursor = max(cursor, dx + 380); fondo = max(fondo, dy + 220)
    if TT:                                                     # como las laminas de clase: zona y secuencia
        _rotulo(c, D, 'CIRCUITO NEUMÁTICO DE FUERZA', 40, YT, 14)
        sec = _secuencia(P)
        if sec: _rotulo(c, D, 'SECUENCIA DE VÁSTAGOS:  ' + sec, x_diag, YT, 14)
    for k, tx in enumerate(P['textos']):
        x, y = tx['pos'] or (cursor, 30 + TT + 26 * k)
        _rotulo(c, D, tx['texto'], x, y, tx['h'])
    # --- mando: filas de escalera
    props_bob = {}
    for pr in P['props']:
        if pr['obj'] not in {cl['nombre'] for cl in P['cils']}:
            props_bob.setdefault(pr['obj'], []).append((rf'^ S {re.escape(pr["a"])} \S+ ', pr['val']))
    usos = {}
    for f in P['filas']:
        for r in f['peld']:
            for h in _hojas(r['expr']): usos[h[1]] = usos.get(h[1], 0) + 1
    y0 = fondo + 56
    for f in P['filas']:
        if not f['peld']: continue
        unidades = []                                         # el reset del contador va pegado a su contador
        for r in f['peld']:
            if r['reset']:
                u = next((u for u in unidades if u[0]['nombre'] == r['nombre'] and u[0]['tipo'] == 'contador'), None)
                if u is None: raise PitxinError(f"linea {r['n']}: pon {r['nombre']}.r en la misma fila que {r['nombre']}")
                u.append(r)
            else: unidades.append([r])
        subfilas, act, cols = [], [], 0
        for u in unidades:
            w = sum(_tam(r['expr'], True)[0] for r in u)
            if act and (cols + w) * COL > ANCHO_FILA - X0 and not f['pos']: subfilas.append(act); act, cols = [], 0
            act.append(u); cols += w
        subfilas.append(act)
        for sub in subfilas:
            xr, yr = f['pos'] if f['pos'] and sub is subfilas[0] else (X0, y0)
            # todas las mallas de arriba de la fila se cierran a la misma altura (cuadricula pareja)
            H = max([_tam(_cabeza(r['expr']), True)[1] for u in sub for r in u if _cabeza(r['expr'])] or [0])
            hmax = max(_alto_fila(r['expr'], H) for u in sub for r in u)
            ybob = yr + 10 + hmax + 16
            if tit and sub is subfilas[0]:
                salidas = [r['tipo'] in ('Y', 'lampara', 'bocina') for u in sub for r in u if not r['reset']]
                nombre = ('ZONA DE OPERACIÓN' if all(salidas) else 'ZONA DE MANDO' if not any(salidas)
                          else 'CIRCUITO DE MANDO ELÉCTRICO')          # fila con reles y solenoides juntos
                _rotulo(c, D, nombre, xr - 70, yr - 42, 14)
            tops, bots, col, extra, prev = [], [], 0, 0, None   # prev: (x, px a la derecha) de la bobina anterior
            for u in sub:
                cont = None
                for r in u:
                    if not r['reset']:                        # bobina ancha (temporizador tras solenoide): mas sitio
                        el, er = D.lados(r['tipo'], BOB[r['tipo']][0])
                        if prev:
                            hueco = xr + col * COL + extra - prev[0]
                            if hueco < prev[1] + el + 27: extra += int(prev[1] + el + 27 - hueco + 0.999)
                    cx = xr + col * COL + extra
                    if not r['reset']: prev = (cx, er)
                    ent, sal = _colocar(D, r['expr'], cx, yr + 10, True, marcas, P['manual'], H)
                    tops += ent
                    if r['reset']:                            # baja, pasa por encima del contador y entra en R1
                        pr1 = c.pc(f'{cont}.R1'); ps_ = c.pc(sal); yv = pr1[1] - 14 * 1024
                        c.wire((sal, f'{cont}.R1', [(ps_[0], yv), (pr1[0], yv)]))
                    else:
                        typ = r['tipo']; a, b = BOB[typ]
                        kw = dict(label=r['nombre'], subs=props_bob.get(r['nombre'], []))
                        if 'delay' in r['par']: kw['delay'] = r['par']['delay']
                        if 'count' in r['par']: kw['count'] = r['par']['count']
                        n = D.poner(typ, a, cx, ybob, **kw)
                        c.wire((sal, f'{n}.{a}', []))
                        bots.append(f'{n}.{b}')
                        if typ == 'contador': cont = n; bots.append(f'{n}.R2')
                    col += _tam(r['expr'], True)[0]
            dh = D.ancla('rele', 'A2')[1] - D.ancla('rele', 'A1')[1]
            ybot = ybob + dh + 16
            _riel(D, '+24V', tops, xr - 50, yr); _riel(D, '0V', bots, xr - 50, ybot)
            nmax = max([usos.get(r['nombre'], 0) for u in sub for r in u if r['tipo'] in CON_CONTACTOS] or [0])
            y0 = ybot + (50 + 13 * nmax if nmax else 40) + (8 if tit else 0)
    return c


def _rotulo(c, D, texto, x, y, h):
    """Texto en (x, y) px. FluidSIM encoge el texto hasta que quepa en la caja del objeto (la de la plantilla mide
    32 x 23 px: un titulo largo salia como una raya), asi que la caja se ajusta al largo y alto del texto."""
    n = D.nom('t')
    c.add(n, 'texto', x, y, subs=[(r'^ S text S ', texto), (r'^ S height I ', str(h))])
    k = c.hdr[c.main[n]]; g = c.lines[k].split()
    g[4] = str(int(g[2]) + int(round(ANCHO_LETRA * h * len(texto) * ctgen.U / 256)) * 256)
    g[5] = str(int(g[3]) + int(round(ALTO_LETRA * h * ctgen.U / 256)) * 256)
    c.lines[k] = ' '.join(g)


def _secuencia(P):
    """Secuencia de vastagos para el rotulo: la del primer test, sin la vuelta al comienzo del ciclo siguiente."""
    if not P['tests']: return None
    t = P['tests'][0]['esp'].split()
    for k in range(1, len(t)):                                # B+ A+ ... B+ -> el ciclo es lo que va antes de repetir
        if t[k:] == t[:len(t) - k]: return ' '.join(t[:k])
    return ' '.join(t)


# ---------------------------------------------------------------- nivel seq
def expandir(src):
    """Si el programa tiene `seq`, lo convierte en PITXIN normal (secuencia.py).
    -> (texto, resumen o None, mapa: linea del texto -> linea del archivo original, o None)"""
    if not re.search(r'^\s*seq\b', src, re.M): return src, None, None
    import secuencia
    try: return secuencia.expandir(src, parse)
    except secuencia.SeqError as e: raise PitxinError(str(e))


# ---------------------------------------------------------------- exportar al PLC Allen-Bradley (Studio 5000)
def _l5xgen():
    """Generador .L5X de la skill pc2 (plantilla del laboratorio, alias de E/S, texto neutro de Rockwell)."""
    try:
        import l5xgen
    except ImportError:
        sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', '..', 'pc2', 'tools')))
        import l5xgen
    return l5xgen


def _texto(e):
    if e[0] == 'c': return e[1] + ("'" if e[2] else '')
    if e[0] == 's': return ' '.join(f'({_texto(x)})' if x[0] == 'p' else _texto(x) for x in e[1])
    return ' | '.join(_texto(x) for x in e[1])


def exportar_l5x(src, salida, nombre=None, version=17, **kw_l5x):
    """Programa PITXIN (con seq o escrito a mano) -> proyecto .L5X para Studio 5000 / RSLogix 5000 del laboratorio.
    Cada peldano es un rung: contacto NA -> XIC, NC -> XIO (las entradas cableadas NC, como el paro S10, se
    invierten), rele -> OTE, T1 2s -> TON (T1.DN), T1 2s off -> TOF, Z1 3 -> CTU y Z1.r -> RES.
    -> (rungs [(texto, comentario)], avisos, resumen)"""
    g = _l5xgen()
    d = programa_plc(src)
    if not nombre:                                        # nombre valido en RSLogix: letra inicial, sin '__' ni '_' final
        nombre = re.sub(r'_+', '_', re.sub(r'\W', '_', os.path.splitext(os.path.basename(salida))[0])).strip('_') or 'PITXIN'
        if not re.match(r'[A-Za-z]', nombre): nombre = 'P_' + nombre
        nombre = nombre[:40].rstrip('_')
    comentario = nombre + (f"\nSecuencia: {d['seq']}" if d['seq'] else '') + (f"\n{d['res']}" if d['res'] else '')
    try:
        g.escribir(salida, nombre, d['rungs'], d['internos'], alias=d['alias'], descripciones=d['desc'],
                   version=version, comentario_proyecto=comentario, **kw_l5x)   # kw_l5x: plantilla, tags_controlador (opc)
    except g.ErrorL5X as e:
        raise PitxinError(str(e))
    return d['rungs'], d['avisos'], d['res']


def programa_plc(src):
    """El programa del PLC sin escribir archivos (lo usan exportar_l5x y las pestanas Ladder / Tabla de E/S del
    Studio). -> dict(rungs [(texto neutro, comentario)], internos {nombre: (tipo, preset)}, alias {nombre:
    direccion}, desc {nombre: descripcion}, coment, avisos, res, seq)"""
    g = _l5xgen()
    txt, res, mapa = expandir(src)
    try: P0, P = parse(src), parse(txt)
    except PitxinError as e: raise PitxinError(lineas_originales(str(e), mapa))
    lineas, tof, origen = [], set(), []
    for f in P['filas']:
        for r in f['peld']:
            e = _texto(r['expr'])
            n = r.get('n')                                 # linea del archivo del usuario (para enlazar rung <-> editor)
            origen.append(mapa[n] if mapa and n is not None and n < len(mapa) else n)
            if r['reset']: lineas.append(f"{r['nombre']}.r = {e}")
            elif r['tipo'] in ('Ton', 'Toff'):
                lineas.append(f"{r['nombre']} {r['par']['delay']:g}s = {e}")
                if r['tipo'] == 'Toff': tof.add(r['nombre'])
            elif r['tipo'] == 'contador': lineas.append(f"{r['nombre']} {r['par']['count']} = {e}")
            else: lineas.append(f"{r['nombre']} = {e}")
    nc = {n for n, v in g.LAB.items() if v[2] == 'NC'} | {n for n, (_, x) in P['plc'].items() if x}
    rungs, internos = g.ecuaciones_a_rungs(lineas, entradas_nc=sorted(nc))
    rungs = [(re.sub(r'TON\((\w+),', lambda m: f"{'TOF' if m.group(1) in tof else 'TON'}({m.group(1)},", t), c)
             for t, c in rungs]
    # descripciones y comentarios: lo que se sabe del diseno y de los cilindros
    desc = {}
    for c in P['cils']:
        for (m_, _), pos in zip(c['marcas'], ('adentro', 'afuera')): desc[m_] = f"Cilindro {c['nombre']} {pos}"
        for s, mov in zip(c['sol'], (['+', '-'] if len(c['sol']) == 2 else ['+' if c['valv'] != 'sena' else '-'])):
            desc[s] = f"Electrovalvula del cilindro {c['nombre']}: {c['nombre']}{mov}"
    info = None
    if res:
        import secuencia
        info = secuencia.analizar(src, parse)
        for gr in info['grupos']:
            if gr['memoria'].startswith('K'): desc[gr['memoria']] = f"Memoria de grupo: {' '.join(gr['pasos'])}"
        for t in info['timers']: desc[t['nombre']] = f"Espera de {t['segundos']:g} s"
        for b in info['bobinas']: desc[b['bobina']] = f"Solenoide: {b['hace']}"
        for k, txt in (('marcha', 'Pulsador de marcha'), ('paro', 'Pulsador de paro'),
                       ('emergencia', 'Emergencia (interruptor enclavado)')):
            if info.get(k): desc[info[k]] = txt
    desc.setdefault('KM', 'Marcha (enclavada)'); desc.setdefault('KE', 'Sin emergencia')
    for f in P['filas']:                                  # lo demas, por su tipo
        for r in f['peld']:
            n, tp = r['nombre'], r['tipo']
            if tp in ('Ton', 'Toff'):
                desc.setdefault(n, f"Temporizador a la {'conexion' if tp == 'Ton' else 'desconexion'} de {r['par']['delay']:g} s")
            elif tp == 'contador': desc.setdefault(n, f"Contador hasta {r['par']['count']}")
            elif tp in ('lampara', 'bocina', 'rele'): desc.setdefault(n, f"{tp.capitalize()} {n}")
    for n, (tp, _) in P['manual'].items(): desc.setdefault(n, ('Pulsador ' if tp == 'P' else 'Interruptor ') + n)
    for n, (_, nc) in P['plc'].items():
        if nc and n in desc: desc[n] += ' (cableado NC)'
    coment = dict(desc)                                   # comentario del rung: lo que hace la bobina
    for n in list(desc):
        if n in g.LAB and n not in P['plc']: del desc[n]  # las E/S del laboratorio llevan su descripcion oficial
    def destino(t):
        m = re.findall(r'(?:OTE|TON|TOF|CTU|RES|OTL|OTU)\((\w+)', t)
        return m[-1] if m else ''
    rungs = [(t, c or coment.get(destino(t))) for t, c in rungs]
    usados = set(re.findall(r'\((\w+)', ' '.join(t for t, _ in rungs)))
    alias = {n: g.LAB[n][0] for n in usados if n in g.LAB}
    alias.update({n: d for n, (d, _) in P['plc'].items() if n in usados})
    bobinas = {r['nombre'] for f in P['filas'] for r in f['peld']}
    avisos = []
    for n in sorted(usados - set(alias) - bobinas):
        avisos.append(f'{n} no es una entrada del laboratorio: queda como BOOL interno (no cambia). '
                      f'Asignala con "plc {n} Local:1:I.Data.n"')
    for c in P['cils']:
        for s in c['sol']:
            if s in bobinas and s not in alias:
                avisos.append(f'{s} no es una salida del laboratorio: queda como BOOL interno. '
                              f'Asignala con "plc {s} Local:2:O.Data.n"')
    return dict(rungs=rungs, internos=internos, alias=alias, desc=desc, coment=coment, avisos=avisos, res=res,
                seq=P0['seq']['txt'] if P0['seq'] else None, lineas=origen if len(origen) == len(rungs) else None)


def lineas_originales(msg, mapa):
    """Cambia 'linea N' del texto expandido por la linea del archivo que escribio el usuario."""
    if not mapa: return msg
    return re.sub(r'linea (\d+)', lambda m: f'linea {mapa[int(m.group(1))]}' if int(m.group(1)) < len(mapa) else m.group(0), msg)


# ---------------------------------------------------------------- pruebas con el simulador
def _eventos(txt):
    ev, t = [], 0.5
    for tok in re.split(r'[,\s]+', txt.strip()):
        if not tok: continue
        m = re.fullmatch(r'(\w+)(?:=([01]))?(?:@(\d+(?:\.\d+)?))?', tok)
        if not m: raise PitxinError(f'evento "{tok}" no valido (S4, S4@12, S1=1, S0=1@5)')
        nom, val, at = m.group(1), m.group(2), m.group(3)
        if val is None:
            t0 = float(at) if at else t; ev += [(t0, nom, True), (t0 + 0.3, nom, False)]; t = t0 + 0.8
        else:
            ev.append((float(at) if at else 0.2, nom, val == '1'))
    return ev


def _esperada(txt):
    out = []
    for m in re.finditer(r'\(([^)]*)\)|(\S+)', txt):
        s = m.group(1) if m.group(1) is not None else m.group(2)
        mv = re.findall(r'[A-Za-z0-9_]+[+-]', s)
        if mv and not s.startswith('['): out.append(' '.join(sorted(mv)))
    return out


def simular(ct, ev_txt, t_fin=120):
    import ctsim
    s = ctsim.Sim(ct); s.run(t_fin, _eventos(ev_txt)); return s.secuencia()


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description='PITXIN -> FluidSIM .ct')
    ap.add_argument('src'); ap.add_argument('-o'); ap.add_argument('--sim')
    ap.add_argument('--expandir', action='store_true', help='imprime el PITXIN que genera el nivel seq')
    ap.add_argument('--l5x', help='exporta el mando al PLC Allen-Bradley (Studio 5000 / RSLogix 5000)')
    ap.add_argument('--nombre', help='nombre del proyecto del PLC (por defecto, el del archivo .L5X)')
    ap.add_argument('--version', type=int, default=17, help='version de RSLogix de la plantilla (17)')
    a = ap.parse_args(argv)
    mapa = None
    try:
        original = open(a.src, encoding='utf-8').read()
        src, res, mapa = expandir(original)
        if a.expandir: print(src, end=''); return 0
        if a.l5x:
            rungs, av_plc, _ = exportar_l5x(original, a.l5x, a.nombre, a.version)
            print(f'OK {a.l5x}  [PLC CompactLogix, {len(rungs)} rungs]')
            for t, c in rungs: print(f'   {t}' + (f'    ; {c.splitlines()[0]}' if c else ''))
            for x in av_plc: print('   aviso:', x)
        P = parse(src)
        av0 = multiuso(P)
        err, av, marcas = chequear(P); av = av0 + av
        if err: raise PitxinError('\n'.join(err))
        c = compilar(P, marcas)
        out = a.o or os.path.splitext(a.src)[0] + '.ct'
        c.save(out, P['lienzo'])
    except PitxinError as e:
        print('ERROR\n' + lineas_originales(str(e), mapa)); return 1
    if res: print(f'   seq -> {res}')
    w, h = c.extension(); pw, ph = ctgen.PAPELES[c.papel][1:]
    rv, so, cr = ctgen.revisar(out), ctgen.solapes(out), ctgen.cruces(out)
    nb = sum(len(f['peld']) for f in P['filas']); nc = sum(len(_hojas(r['expr'])) for f in P['filas'] for r in f['peld'])
    print(f'OK {out}  [lienzo {c.papel}]')
    print(f'   {len(P["cils"])} cilindros, {nb} bobinas, {nc} contactos | avisos {len(av) + len(rv)}, solapes {len(so)}, cruces {len(cr)}')
    if w > pw * ctgen.PX_MM or h > ph * ctgen.PX_MM: print(f'   aviso: el dibujo ({w:.0f}x{h:.0f} px) no cabe en {c.papel}')
    for x in av + rv + so + cr: print('   aviso:', lineas_originales(x, mapa))
    ok = True
    for t in P['tests']:
        esp = _esperada(t['esp']); obt = simular(out, t['ev'])
        bien = obt[:len(esp)] == esp; ok &= bien
        print(f"   test {t['ev']} -> {'OK' if bien else 'FALLA'} ({len(esp)} pasos)")
        if not bien:
            k = next((i for i, (x, y) in enumerate(zip(esp, obt)) if x != y), min(len(esp), len(obt)))
            print(f"      esperado: {' | '.join(esp[max(0, k - 2):k + 3])}\n      obtenido: {' | '.join(obt[max(0, k - 2):k + 3])}  (paso {k + 1})")
    if a.sim: print('   sim:', ' | '.join(simular(out, a.sim)))
    return 0 if ok else 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
