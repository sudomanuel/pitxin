"""Decompilador: circuito de FluidSIM (.ct) -> programa PITXIN.

    python decompilar.py circuito.ct [-o circuito.pitxin]

Neumatica: cada cilindro con su valvula (bi, mono, 53, 53c, 53p, se, sena), marcas de la regla (tipo de sensor
por el contacto que las usa), marcas extra, reguladores, presostatos, carrera y presion. Mando: la red de
contactos de cada bobina se reduce a serie/paralelo (espacio, |, '), con reles, temporizadores, contadores
(y su reset), solenoides, lamparas y bocinas; las filas siguen la altura de las bobinas en el dibujo.
Lo que PITXIN no puede escribir queda como comentario '# no soportado: ...'.
Circuito con bloques OPC (FluidSIM Out / FluidSIM In, sin reles): el mando esta en el PLC, asi que se lee del .L5X
que esta junto al .ct (mismo nombre, o _v20/_v17): cada rung vuelve a ser un peldano, las E/S quedan como lineas
`plc NOMBRE Inputs.n [nc]` / `plc Y Ouputs.n` y los test salen del _prueba.txt del flujo OPC si esta.

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import glob, os, re, sys
sys.dont_write_bytecode = True                      # sin __pycache__ junto a las herramientas
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import ctgen, ctlz, ctsim

NA = {'E_S001': 'G', 'E_S011': 'P', 'E_S031': 'I'}
NC = {'E_S002': 'G', 'E_S012': 'P', 'E_S032': 'I'}
CONM = {'E_S003': 'G', 'E_S013': 'P', 'E_S033': 'I'}       # puertos: 1 comun, 2 (NC), 4 (NA)
SENSOR3 = {'E_B001', 'E_B002', 'E_B008'}                    # sensores de 3 hilos: BN (+), BU (0 V), BK (salida)
CARGA = {'E_K001': 'rele', 'E_K008': 'Ton', 'E_K007': 'Toff', 'E_Y001': 'Y', 'lampe': 'lampara', 'hupe': 'bocina'}
PREF = {'rele': 'K', 'Ton': 'T', 'Toff': 'T', 'contador': 'Z', 'Y': 'Y', 'lampara': 'H'}
KW = {'rele': 'rele', 'Ton': 'ton', 'Toff': 'toff', 'contador': 'cont', 'Y': 'y', 'lampara': 'lamp', 'bocina': 'boc'}
VALV = {'bi': 'bi', 'mono': 'mono', 'nc': 'se', 'na': 'sena'}
CENTRO = {'escape': '53', 'cerrado': '53c', 'presion': '53p'}
OPC = {'DDEOutput', 'DDEInput'}         # FluidSIM Out: contactos -> PLC; FluidSIM In: PLC -> solenoides y lamparas
CONOCIDOS = {'DIAGRAM', 'text', 'R_SCHALT', 'CylDGPPAB', 'WV_5', 'WV_3', 'PPE1', 'pol1', 'pol2', 'DRSV2_pneu',
             'PSW1', 'E_P010', 'ETriconnection', 'PTriconnection'} | set(NA) | set(NC) | set(CONM) | set(CARGA) | SENSOR3 | OPC
VENTANA = 5.0
MARCA_OPC = 'FluidSIM con PLC por OPC'      # va en la cabecera: el Studio la usa para elegir la salida OPC


def _num(x):
    return f'{x:g}'


def _nombre(x):
    return re.sub(r'\W', '_', x.strip())


# ---------------------------------------------------------------- reduccion serie-paralelo
def _inv(e):
    if e[0] == 's': return ('s', [_inv(x) for x in reversed(e[1])])
    if e[0] == 'p': return ('p', [_inv(x) for x in e[1]])
    return e


def _x(e):
    """Columna (px) del contacto mas a la izquierda de un bloque."""
    return e[3] if e[0] == 'c' else min(_x(x) for x in e[1])


def _une(tipo, a, b):
    xs = []
    for e in (a, b):
        xs += e[1] if e[0] == tipo else [e]
    return (tipo, xs)


def reducir(aristas, S, T):
    """aristas: [(u, v, expr)] (expr orientada de u a v). Red de dos terminales S-T -> expr o None."""
    A = [[u, v, e] for u, v, e in aristas if u != v]
    while True:
        grado = {}
        for u, v, _ in A:
            grado[u] = grado.get(u, 0) + 1; grado[v] = grado.get(v, 0) + 1
        muertos = {n for n, g in grado.items() if g == 1 and n not in (S, T)}
        if muertos:                                         # ramas que no llevan a ningun lado
            A = [a for a in A if a[0] not in muertos and a[1] not in muertos]; continue
        par, cambio = {}, False
        for a in A:                                         # contactos en paralelo
            k = (a[0], a[1]) if (a[0], a[1]) in par or (a[1], a[0]) not in par else (a[1], a[0])
            if k in par:
                b = par[k]; ea = a[2] if (a[0], a[1]) == (b[0], b[1]) else _inv(a[2])
                b[2] = _une('p', b[2], ea); a[0] = None; cambio = True
            else: par[k] = a
        A = [a for a in A if a[0] is not None]
        if cambio: continue
        for n, g in grado.items():                          # contactos en serie
            if g != 2 or n in (S, T): continue
            x, y = [a for a in A if n in a[:2]]
            ex, ux = (x[2], x[0]) if x[1] == n else (_inv(x[2]), x[1])
            ey, vy = (y[2], y[1]) if y[0] == n else (_inv(y[2]), y[0])
            A = [a for a in A if a is not x and a is not y] + [[ux, vy, _une('s', ex, ey)]]
            cambio = True; break
        A = [a for a in A if a[0] != a[1]]
        if not cambio: break
    if len(A) == 1 and {A[0][0], A[0][1]} == {S, T}:
        return A[0][2] if A[0][0] == S else _inv(A[0][2])
    return _caminos(A, S, T) if A else None


def _caminos(A, S, T, limite=64):
    """Red que no es serie-paralelo (puente): suma de caminos simples."""
    ady = {}
    for u, v, e in A:
        ady.setdefault(u, []).append((v, e)); ady.setdefault(v, []).append((u, _inv(e)))
    out = []
    def dfs(n, vis, cam):
        if len(out) >= limite: return
        if n == T: out.append(('s', list(cam)) if len(cam) > 1 else cam[0]); return
        for m, e in ady.get(n, []):
            if m not in vis: dfs(m, vis | {m}, cam + [e])
    dfs(S, {S}, [])
    return ('p', out) if len(out) > 1 else (out[0] if out else None)


def texto(e):
    if e[0] == 'c': return e[1] + ("'" if e[2] else '')
    if e[0] == 's': return ' '.join(f'({texto(x)})' if x[0] == 'p' else texto(x) for x in e[1])
    return ' | '.join(texto(x) for x in sorted(e[1], key=_x))          # ramas de izquierda a derecha


# ---------------------------------------------------------------- mando en el PLC (circuitos con bloques OPC)
SALIDAS_PLC = {'OTE', 'OTL', 'OTU', 'TON', 'TOF', 'RTO', 'CTU', 'CTD', 'RES'}


def _cdata(x):
    return ''.join(re.findall(r'<!\[CDATA\[(.*?)\]\]>', x or '', re.S)).strip()


def leer_l5x(ruta):
    """Proyecto .L5X (texto neutro de Rockwell) -> dict(nombre, alias {tag: 'Inputs.0'}, pre {tag: PRE},
    rungs [(texto, comentario)])."""
    t = open(ruta, encoding='utf-8-sig', errors='replace').read()
    alias, pre = {}, {}
    for m in re.finditer(r'<Tag Name="([^"]+)"([^>]*?)(?:/>|>(.*?)</Tag>)', t, re.S):
        n, attrs, cuerpo = m.groups()
        a = re.search(r'AliasFor="([^"]+)"', attrs)
        if a: alias[n] = a.group(1)
        p = re.search(r'Name="PRE"[^>]*Value="(-?\d+)"', cuerpo or '')
        if p: pre[n] = int(p.group(1))
    rungs = []
    for m in re.finditer(r'<Rung [^>]*>(.*?)</Rung>', t, re.S):
        c = re.search(r'<Comment>(.*?)</Comment>', m.group(1), re.S)
        x = re.search(r'<Text>(.*?)</Text>', m.group(1), re.S)
        rungs.append((_cdata(x and x.group(1)), _cdata(c and c.group(1))))
    ctl = re.search(r'<Controller [^>]*Name="([^"]+)"', t)
    return dict(nombre=ctl.group(1) if ctl else '', alias=alias, pre=pre, rungs=rungs)


def _rung(txt):
    """Texto neutro de un rung -> serie de ('i', instruccion, [operandos]) y ('r', [ramas])."""
    pos, ins = 0, re.compile(r'(\w+)\(([^()]*)\)')
    def serie(fin):
        nonlocal pos
        out = []
        while pos < len(txt):
            ch = txt[pos]
            if ch.isspace(): pos += 1; continue
            if ch in fin: return out
            if ch == '[':
                pos += 1; ramas = [serie(',]')]
                while pos < len(txt) and txt[pos] == ',':
                    pos += 1; ramas.append(serie(',]'))
                pos += 1; out.append(('r', ramas)); continue
            m = ins.match(txt, pos)
            if not m: raise ValueError(f'no entiendo "{txt[pos:pos + 24]}"')
            out.append(('i', m.group(1), [a.strip() for a in m.group(2).split(',')])); pos = m.end()
        return out
    return serie(';')


def _es_salida(e):
    return e[1] in SALIDAS_PLC if e[0] == 'i' else all(len(r) == 1 and _es_salida(r[0]) for r in e[1])


def mando_plc(l5x, nombre_bit, nc, tipo_salida):
    """Rungs del .L5X -> lineas de peldanos PITXIN. nombre_bit('Inputs.0') -> nombre del .ct; nc: entradas cableadas
    NC (en el PLC XIC = sin pulsar, en PITXIN S'); tipo_salida: {nombre: 'Y'|'lampara'|'bocina'}. -> (lineas, notas)"""
    k, lineas, notas, potencia = [0], [], [], False
    def nombre(op):
        m = re.fullmatch(r'(\w+)\.(DN|EN|TT|CU|CD)', op)
        if m and m.group(2) != 'DN': raise ValueError(f'{op}: PITXIN solo usa el .DN de temporizadores y contadores')
        op = m.group(1) if m else op
        op = nombre_bit(l5x['alias'].get(op, op)) or op
        if re.fullmatch(r'\w+\.\d+', op): op = nombre_bit(op) or op.replace('.', '_')
        return op
    def cond(serie):
        partes = []
        for e in serie:
            if e[0] == 'r':
                ramas = [cond(r) for r in e[1]]
                if any(r is None for r in ramas): raise ValueError('una rama vacia (siempre conduce)')
                partes.append(('p', ramas) if len(ramas) > 1 else ramas[0])
            elif e[1] in ('XIC', 'XIO'):
                n = nombre(e[2][0]); k[0] += 1
                partes.append(('c', n, (e[1] == 'XIO') != (n in nc), k[0]))
            else: raise ValueError(f'{e[1]} no tiene equivalente en PITXIN')
        if not partes: return None
        x = partes[0]
        for p in partes[1:]: x = _une('s', x, p)
        return x
    for i, (txt, com) in enumerate(l5x['rungs']):
        try:
            s = _rung(txt)
            corte = next((j for j in range(len(s)) if all(_es_salida(e) for e in s[j:])), len(s))
            outs = [e for x in s[corte:] for e in ([x] if x[0] == 'i' else [r[0] for r in x[1]])]
            if not outs: raise ValueError('sin instruccion de salida')
            e = cond(s[:corte])
            if e is None: raise ValueError('sin condiciones')
        except ValueError as err:
            notas.append(f'rung {i} ({txt}): {err}'); continue
        com = [c for c in com.splitlines() if c.strip() and c.strip() != l5x['nombre']
               and not re.fullmatch(r'Rel[eé] \w+', c.strip())]
        for o in outs:
            ins, ops = o[1], o[2]
            nom = nombre(ops[0])
            if ins in ('OTL', 'OTU', 'RTO', 'CTD'):
                notas.append(f'rung {i}: {ins}({nom}) no tiene equivalente en PITXIN'); continue
            if ins == 'RES': cab = f'{nom}.r'
            else:
                tipo = {'TON': 'Ton', 'TOF': 'Toff', 'CTU': 'contador'}.get(ins) or tipo_salida.get(nom, 'rele')
                par = ''
                if tipo in ('Ton', 'Toff'): par = f" {_num(l5x['pre'].get(nom, 0) / 1000)}s" + (' off' if tipo == 'Toff' else '')
                if tipo == 'contador': par = f" {l5x['pre'].get(nom, 1)}"
                simple = re.sub(r'^\d+', '', nom)[:1] == PREF.get(tipo) and tipo != 'bocina'
                cab = (nom if simple else f'{KW[tipo]} {nom}') + par
                if tipo in ('Y', 'lampara', 'bocina') and not potencia:
                    if lineas: lineas.append('---')     # como en el mando por reles: abajo la potencia
                    potencia = True
            l = f'{cab} = {texto(e)}'
            lineas.append(f'{l:<42} # {com[0]}' if com and len(l) < 80 else l)
    return lineas, notas


def _l5x_junto(ct):
    """El .L5X del PLC que acompana al .ct OPC: mismo nombre, o la variante _v33/_v20/_v17."""
    base = os.path.splitext(ct)[0]
    return [base + '.L5X'] + sorted(glob.glob(glob.escape(base) + '_v*.L5X'), reverse=True)


def _tests_opc(ct):
    """Los test del flujo OPC (<base>_prueba.txt): `test 'S4'` ... `esperado: B+ A+ ...`."""
    f = os.path.splitext(ct)[0] + '_prueba.txt'
    if not os.path.exists(f): return []
    t = open(f, encoding='utf-8', errors='replace').read()
    vistos = dict.fromkeys(f'test {ev} -> {esp.strip()}'
                           for ev, esp in re.findall(r"test '([^']+)'.*?esperado:\s*([^\n]+)", t, re.S))
    return list(vistos)


# ---------------------------------------------------------------- decompilar
def decompilar(src):
    text = ctlz.read(src) if os.path.exists(str(src)) else src
    objs, gates, cons = ctgen.parse(text)
    typ = lambda i: objs[i][0].split()[0]
    lab = lambda i, k='label': _nombre(next((l.split(' ', 4)[4] for l in objs[i] if re.match(rf'^ S {k} S ', l)
                                              and len(l.split(' ', 4)) > 4), ''))
    prop = lambda i, k, d=None: next((float(l.split()[-1]) for l in objs[i] if l.startswith(f' S {k} F ')), d)
    caja = lambda i: [int(v) / 1024 for v in objs[i][0].split()[2:6]]
    out, notas = [], []
    S = ctsim.Sim(text)
    # ---- tipo de sensor de cada marca: el del contacto que la usa
    stipo = {lab(i): 'p' for i in objs if typ(i) in SENSOR3}
    for i in objs:
        if typ(i) in ('E_S001', 'E_S002', 'E_S003'):
            st = next((l.split()[-1] for l in objs[i] if 'SWITCH_TYPE' in l), '0')
            stipo.setdefault(lab(i), {'1': 'p', '2': 'r'}.get(st, 'd'))
    defecto = lambda nom: 'p' if re.match(r'^\d*B', nom) else 'r'
    marca = lambda nom: nom if stipo.get(nom, defecto(nom)) == defecto(nom) else f'{stipo[nom]}:{nom}'
    # ---- neumatica
    pres = {prop(i, 'P_LIM', 6.0) for i in objs if typ(i) == 'PPE1'}
    if len(pres) == 1 and pres != {6.0}: out.append(f'presion {_num(pres.pop())}')
    nombres = {}
    todas = {_nombre(l.split(' ', 4)[4]) for b in objs.values() for l in b
             if re.match(r'^ S label\d* S ', l) and len(l.split(' ', 4)) > 4}
    for k, c in enumerate(S.cil):
        n = _nombre(c['nombre'])
        if re.fullmatch(r'O\d+', c['nombre']):
            pre = os.path.commonprefix([_nombre(m[0]) for m in c['marcas']]).rstrip('_')
            n = pre if pre and not pre[-1].isdigit() and pre not in todas else f'CIL{k + 1}'
            while n in todas or n in nombres.values(): n += '_'
        nombres[c['nombre']] = n
        if not c['ymas'] and not c['ymenos']: notas.append(f'la valvula de {n} no tiene etiquetas en sus solenoides')
        v = VALV.get(c['clase']) or CENTRO[c['centro']]
        hub = c['hub']; ms = sorted(c['marcas'], key=lambda m: m[1])
        m0 = next((m for m in ms if m[1][1] <= 0.5), None)
        m1 = next((m for m in reversed(ms) if m[1][0] >= hub - 0.5 and m is not m0), None)
        n0, n1 = _nombre(m0[0]) if m0 else f'{n}_0', _nombre(m1[0]) if m1 else f'{n}_1'
        sol = [_nombre(c['ymas']) or f'{n}_Y1'] + ([_nombre(c['ymenos']) or f'{n}_Y2'] if v not in ('mono', 'se', 'sena') else [])
        linea = f"cil {n} {v} {marca(n0)} {marca(n1)} {' '.join(sol)}"
        for nom, (lo, hi) in [m for m in ms if m is not m0 and m is not m1]:
            pos = _num((lo + hi) / 2) if abs(hi - lo - 2 * VENTANA) < 0.01 else f'{_num(lo)}-{_num(hi)}'
            linea += f' +{marca(_nombre(nom))}@{pos}'
        out.append(linea)
        if hub != 100: out.append(f'{n}.carrera={_num(hub)}')
        simple = v in ('se', 'sena')
        for nivel, sale in c['regc']:
            out.append(f'reg {n}- {_num(nivel)}' if sale else f'reg {n}+ {_num(nivel)}' + ('' if simple else ' in'))
        for nivel, sale in c['regr']:
            out.append(f'reg {n}+ {_num(nivel)}' if sale else f'reg {n}- {_num(nivel)} in')
        for l, bar in c['pswc']: out.append(f'pres {_nombre(l)} {n}+ {_num(bar)}')
        for l, bar in c['pswr']: out.append(f'pres {_nombre(l)} {n}- {_num(bar)}')
    ncil = sum(1 for i in objs if typ(i) == 'CylDGPPAB')
    if len(S.cil) < ncil: notas.append(f'{ncil - len(S.cil)} cilindro(s) sin valvula reconocible')
    dgs = [l.split() for l in text.split('\n') if re.match(r'^DG \d+ \d+ ', l)]
    if dgs:
        cn = [nombres.get(next((l.split(' ', 4)[4] for l in objs.get(int(d[2]), [])
                                if l.startswith(' S label S ') and len(l.split(' ', 4)) > 4), ''), '') for d in dgs]
        cn = [x for x in dict.fromkeys(cn) if x]
        d = next((i for i in objs if typ(i) == 'DIAGRAM'), None)
        if cn: out.append(f"diag {' '.join(cn)} {_num(prop(d, 'diag_scroll_range', 30) if d is not None else 30)}s")
    # ---- red electrica: nodos (cables y empalmes), contactos = aristas, bobinas = cargas
    find, union = ctsim._uf()
    for k, a, b in cons:
        if k == 'ELine': union(a, b)
    for i in objs:
        if typ(i) == 'ETriconnection':
            ps = gates.get(i, [])
            for p in ps[1:]: union(ps[0], p)
    mas = {find(p) for i in objs if typ(i) == 'pol2' for p in gates.get(i, [])}
    menos = {find(p) for i in objs if typ(i) == 'pol1' for p in gates.get(i, [])}
    N = lambda p: 'V+' if find(p) in mas else 'V0' if find(p) in menos else find(p)
    aristas, manual, auto = [], {}, [0]
    def nuevo(pref):
        auto[0] += 1; return f'{pref}_{auto[0]}'
    for i in objs:
        t, g = typ(i), gates.get(i, [])
        if t in SENSOR3 and len(g) == 3:
            aristas.append((N(g[0]), N(g[2]), ('c', lab(i) or nuevo('B'), False, caja(i)[0]))); continue
        if t not in NA and t not in NC and t not in CONM: continue
        clase, nom = NA.get(t) or NC.get(t) or CONM.get(t), lab(i)
        if not nom: nom = nuevo('S'); notas.append(f'{t} O{i} sin etiqueta: se llamo {nom}')
        if clase != 'G': manual[nom] = clase
        x = caja(i)[0]
        if t in CONM and len(g) == 3:
            aristas += [(N(g[0]), N(g[1]), ('c', nom, True, x)), (N(g[0]), N(g[2]), ('c', nom, False, x))]
        elif len(g) == 2: aristas.append((N(g[0]), N(g[1]), ('c', nom, t in NC, x)))
    # ---- bloques OPC: cada bit de FluidSIM Out es una entrada del PLC, cada bit de FluidSIM In manda una carga
    item = lambda i: next((l.split(' ', 4)[4].strip() for l in objs[i] if l.startswith(' S OPC_ITEM S ')
                           and len(l.split(' ', 4)) > 4), '')
    bit_in, bit_out, nc_in = {}, {}, set()           # 'Inputs.0' -> S1 ; nodo -> 'Ouputs.0'
    for i in objs:
        if typ(i) not in OPC: continue
        tag = item(i).split(']', 1)[-1] or f'DDE{i}'
        for bit, p in enumerate(gates.get(i, [])):
            if typ(i) == 'DDEInput': bit_out[N(p)] = f'{tag}.{bit}'; continue
            e = reducir(aristas, 'V+', N(p)) if N(p) != 'V+' else None
            if e is None: continue
            if e[0] != 'c': notas.append(f'{tag}.{bit}: le llegan varios contactos ({texto(e)}): se toma el primero')
            while e[0] != 'c': e = e[1][0]
            bit_in[f'{tag}.{bit}'] = e[1]
            if e[2]: nc_in.add(e[1])
    salidas_opc = {}                                  # nombre -> ('Ouputs.0', tipo)
    cargas = []
    for i in objs:
        t, g = typ(i), gates.get(i, [])
        if t in CARGA and len(g) == 2 and (N(g[0]) in bit_out or N(g[1]) in bit_out):
            salidas_opc[lab(i) or nuevo(PREF.get(CARGA[t], 'X'))] = (bit_out.get(N(g[0])) or bit_out[N(g[1])], CARGA[t])
            continue
        if t in CARGA and len(g) == 2: cargas.append((i, CARGA[t], g[0], g[1], False))
        if t == 'E_P010' and len(g) == 4: cargas += [(i, 'contador', g[0], g[1], False), (i, 'contador', g[2], g[3], True)]
    nomb = {}
    peld = []
    for i, tipo, a, b, reset in cargas:
        nom = nomb.get(i) or lab(i) or nuevo(PREF.get(tipo, 'X')); nomb[i] = nom
        na, nb = N(a), N(b)
        if nb == 'V+' or na == 'V0': na, nb = nb, na
        arriba = reducir(aristas, 'V+', na) if na != 'V+' else ('ok',)
        abajo = reducir(aristas, nb, 'V0') if nb != 'V0' else ('ok',)
        if arriba is None or abajo is None:
            notas.append(f'{tipo} {nom} (O{i}): no le llega corriente (queda fuera del programa)'); continue
        partes = [e for e in (arriba, abajo) if e[0] != 'ok']
        if not partes: notas.append(f'{tipo} {nom} (O{i}): va directo de +24V a 0V (siempre activa)'); continue
        e = partes[0] if len(partes) == 1 else _une('s', *partes)
        if reset: cab = f'{nom}.r'
        else:
            simple = re.sub(r'^\d+', '', nom)[:1] == PREF.get(tipo) and tipo != 'bocina'
            par = ''
            if tipo in ('Ton', 'Toff'): par = f" {_num(prop(i, 'DELAY_TIME', 0) / 10)}s" + (' off' if tipo == 'Toff' else '')
            if tipo == 'contador': par = f" {int(prop(i, 'N', 1))}"
            cab = (nom if simple else f'{KW[tipo]} {nom}') + par
        x1, y1, x2, y2 = caja(i)
        previo = next((p for p in peld if p[4] == (nom, reset)), None)
        if previo:                                        # otra bobina con la misma etiqueta: van en paralelo
            previo[5] = _une('p', previo[5], e); previo[3] = f'{previo[6]} = {texto(previo[5])}'
            notas.append(f'{nom} aparece dos veces: sus peldanos se unieron en paralelo'); continue
        peld.append([(y1 + y2) / 2, (x1 + x2) / 2, reset, f'{cab} = {texto(e)}', (nom, reset), e, cab, tipo])
    marcas_ = {_nombre(m[0]) for c in S.cil for m in c['marcas']}
    fuentes = set(manual) | {p[4][0] for p in peld} | marcas_ | {_nombre(l) for c in S.cil for l, _ in c['pswc'] + c['pswr']}
    muertos = sorted({a[2][1] for a in aristas} - fuentes)
    for x in muertos:
        notas.append(f'contacto {x}: ninguna bobina, marca ni pulsador lo acciona (se declaro como interruptor)')
        manual[x] = 'I'
    sols = {_nombre(c['ymas']) for c in S.cil} | {_nombre(c['ymenos']) for c in S.cil}
    for p in peld:
        if p[7] == 'Y' and p[4][0] not in sols:
            notas.append(f'bobina {p[4][0]}: ninguna valvula tiene ese solenoide (se omitio)'); p[3] = '# ' + p[3]
    pl = [n for n, c in manual.items() if c == 'P']; it = [n for n, c in manual.items() if c == 'I']
    if pl: out.append('puls ' + ' '.join(pl))
    if it: out.append('inter ' + ' '.join(it))
    filas = []
    for p in sorted(peld, key=lambda p: (p[0], p[1])):  # filas por la altura de las bobinas
        if filas and abs(p[0] - filas[-1][0][0]) <= 40: filas[-1].append(p)
        else: filas.append([p])
    for k, f in enumerate(filas):
        if k: out.append('---')
        out += [p[3] for p in sorted(f, key=lambda p: (p[1], p[2]))]
    for t in sorted({typ(i) for i in objs} - CONOCIDOS):
        if t.endswith(('Connection', 'connection')): continue
        notas.append(f'componente {t} x{sum(1 for i in objs if typ(i) == t)}')
    nombre = os.path.basename(str(src)) if os.path.exists(str(src)) else 'texto'
    cab = [f'# decompilado de {nombre}']
    if bit_in or bit_out:                             # FluidSIM con PLC por OPC: el mando esta en el .L5X
        ok = None
        for f in (_l5x_junto(src) if os.path.exists(str(src)) else []):
            if not os.path.exists(f): continue
            l5x = leer_l5x(f)
            if not any(a in bit_in or a in bit_out.values() for a in l5x['alias'].values()): continue
            tipos = {n: t for n, (_, t) in salidas_opc.items()}
            lineas, n2 = mando_plc(l5x, bit_in.get, nc_in, tipos)
            otros = {n: a for n, a in l5x['alias'].items() if re.fullmatch(r'\w+\.\d+', a)
                     and bit_in.get(a, n) != n and a not in bit_out.values()}
            notas += n2 + [f'{n} es {a} en el PLC, pero en el .ct ese bit es {bit_in[a]}' for n, a in otros.items()]
            ok = (f, lineas, len(l5x['rungs']))
            break
        cab = [f'# decompilado de {nombre}: {MARCA_OPC}; el mando sale del PLC'
               + (f' ({os.path.basename(ok[0])}, {ok[2]} rungs)' if ok else '')]
        if ok:
            out += [''] + ok[1]
        else:
            notas.append(f'el mando esta en el PLC y no hay un .L5X junto al .ct ({os.path.basename(_l5x_junto(src)[0])});'
                         ' exporta el .ACD a .L5X (Studio 5000: Save As .L5X, o pc2 vm.py exportar) y vuelve a abrirlo')
        out += _tests_opc(src) if ok and os.path.exists(str(src)) else []
        out += ['', '# ---- E/S del PLC por OPC (RSLinx, FluidSIM Out -> Inputs, Ouputs -> FluidSIM In)']
        out += [f'plc {n} {a}' + (' nc' if n in nc_in else '') for a, n in bit_in.items()]
        out += [f'plc {n} {a}' for n, (a, _) in salidas_opc.items()]
    return '\n'.join(cab + [f'# no soportado: {x}' for x in notas] + out) + '\n'


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description='FluidSIM .ct -> PITXIN')
    ap.add_argument('src'); ap.add_argument('-o')
    a = ap.parse_args(argv)
    txt = decompilar(a.src)
    if a.o:
        open(a.o, 'w', encoding='utf-8').write(txt); print('OK', a.o)
    else: print(txt, end='')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
