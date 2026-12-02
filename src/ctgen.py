"""Generador de circuitos FluidSIM-P 4 (.ct) por codigo.

Las plantillas son bloques copiados tal cual de circuitos reales (plantillas.json):
componente + sus puertos + dibujos SYM + tubos internos. Uso minimo:

    import ctgen
    c = ctgen.Circuit()
    c.add('A', 'grupo_biestable', 60, 60, marks=('A0', 'A1'), solenoids=('Y1', 'Y2'))
    c.add('P1', '+24V', 300, 60).add('S1', 'pulsNA', 330, 110, label='S1')
    c.add('Y1', 'Y', 322, 190, label='Y1').add('N1', '0V', 300, 260)
    c.wire(('P1.p', 'S1.3'), ('S1.4', 'Y1.1'), ('Y1.2', 'N1.p'))
    c.save(r'C:\\ruta\\circuito.ct')

Coordenadas en pixeles de pantalla al 100 % (1 px = 1024 unidades).

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import json, os, re, glob, sys

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))   # dentro del .exe: carpeta temporal
HDR = re.compile(r'^(\S+) O(\d+) (-?\d+) (-?\d+) (-?\d+) (-?\d+) (-?\d+) (-?\d+) (-?\d+)$')
U = 1024


def syms(text):
    """Bloques SYM (dibujos referidos por ' S dxf_prim_list V k') -> {k: [lineas]}"""
    out, cur = {}, None
    sec = text.split('\nBEGINSYM\n', 1)[1].split('\nENDSYM', 1)[0] if '\nBEGINSYM\n' in text else ''
    for l in sec.split('\n'):
        if l.startswith('SYM '): cur = int(l.split()[1]); out[cur] = []
        elif cur is not None and l: out[cur].append(l)
    return out


def parse(text):
    """Texto de circuito -> objs {idx: [cabecera, props...]}, gates {comp: [puertos]}, cons [(tipo, a, b)]"""
    objs, gates, cons, cur, tail = {}, {}, [], None, False
    for l in text.split('\n'):
        if l.startswith('0 0 0 #'): tail = True; continue
        if not tail:
            m = HDR.match(l)
            if m: cur = len(objs); objs[cur] = [l]   # gate/CON usan la POSICION del objeto, no su numero O
            elif cur is not None and not l.startswith('L '): objs[cur].append(l)
        elif l.startswith('gate') or l.startswith('CON '):
            v = l.split()[:4]
            if len(v) < 4 or not (v[2].isdigit() and v[3].isdigit()): continue      # linea corrupta: se ignora
            if l.startswith('gate'): gates.setdefault(int(v[2]), []).append(int(v[3]))
            else: cons.append((v[1], int(v[2]), int(v[3])))
        elif l == 'ENDCT': break
    return objs, gates, cons


class Lib:
    """Plantillas: grupos de objetos de un circuito real, relativos a la esquina del primero."""
    def __init__(self, path=None):
        self.t = {}
        if path: self.t = json.load(open(path, encoding='utf-8'))

    def add(self, name, text, members, ports=None):
        objs, gates, cons = parse(text); sy = syms(text); ids = []
        for c in members: ids += [c] + gates.get(c, [])
        m = HDR.match(objs[members[0]][0])
        refs = {int(x) for i in ids for l in objs[i] for x in re.findall(r'^ S dxf_prim_list\d* V (\d+)$', l)}
        self.t[name] = dict(objs={str(i): objs[i] for i in ids}, order=ids,
                            gates={str(c): gates[c] for c in ids if c in gates},
                            cons=[(k, a, b) for k, a, b in cons if a in ids and b in ids],
                            origin=(int(m.group(3)) & ~255, int(m.group(4))), ports=ports or {},
                            syms={str(k): sy.get(k, []) for k in refs})

    def dump(self, path):
        json.dump(self.t, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)


def relabel(lines, subs):
    out = []
    for l in lines:
        for pat, val in subs:
            m = re.match(pat, l)
            if m: l = m.group(0) + val
        out.append(l)
    return out


class Circuit:
    def __init__(self, lib=None):
        self.lib = lib or Lib(os.path.join(HERE, 'plantillas.json'))
        self.lines, self.gates, self.cons, self.sym, self.port = [], [], [], [], {}
        self.n, self.uid = 0, 1
        self.main, self.dg = {}, []   # nombre -> posicion del objeto principal; filas del diagrama de estado
        self.hdr, self.via = {}, {}   # objeto -> linea de su cabecera; conexion -> puntos de paso (unidades)

    def add(self, name, typ, x, y, **kw):
        """Coloca la plantilla `typ` con la esquina de su objeto principal en (x, y) px (admite 1/4 px).
        kw: label='K1' | delay=3.0 (s, temporizadores) | marks=('A0','A1') y solenoids=('Y1','Y2') (grupos)
            | subs=[(regex_prefijo, valor)] para cualquier otra propiedad."""
        T = self.lib.t[typ]                       # rejilla de 256 unidades: conserva los bits de estado de x1
        dx = int(round(x * U / 256)) * 256 - T['origin'][0]; dy = int(round(y * U / 256)) * 256 - T['origin'][1]
        new = {i: self.n + k for k, i in enumerate(T['order'])}; self.n += len(T['order'])
        subs, first = list(kw.get('subs', [])), []
        if 'label' in kw: first.append((r'^ S label S ', kw['label']))
        if 'delay' in kw: first.append((r'^ S DELAY_TIME F ', str(int(round(kw['delay'] * 10)))))
        if 'count' in kw: first += [(r'^ S J F ', str(kw['count'])), (r'^ S N F ', str(kw['count']))]
        if 'marks' in kw: subs += [(r'^ S label0 S ', kw['marks'][0]), (r'^ S label1 S ', kw['marks'][1])]
        sol = list(kw['solenoids']) if 'solenoids' in kw else None
        rot, caja = kw.get('rot', 0), None
        for i in T['order']:
            g = list(HDR.match(T['objs'][str(i)][0]).groups())
            g[2], g[4] = str(int(g[2]) + dx), str(int(g[4]) + dx)
            g[3], g[5] = str(int(g[3]) + dy), str(int(g[5]) + dy)
            if rot == 180:                        # giro de media vuelta: la caja no cambia, los puertos se reflejan
                if caja is None: caja = [int(v) for v in g[2:6]]; g[6] = '180'
                else:
                    x1, y1, x2, y2 = (int(v) for v in g[2:6]); X1, Y1, X2, Y2 = caja
                    g[2], g[3], g[4], g[5] = str(X1 + X2 - x2), str(Y1 + Y2 - y2), str(X1 + X2 - x1), str(Y1 + Y2 - y1)
            g[8] = str((self.uid << 8) | (int(g[8]) & 255)); self.uid += 1
            body = relabel([l for l in T['objs'][str(i)][1:] if not l.startswith('DG ')],
                           subs + (first if i == T['order'][0] else []) + kw.get('part_subs', {}).get(g[0], []))
            body += kw.get('part_add', {}).get(g[0], [])
            if i == T['order'][0] and 'label' in kw and not any(l.startswith(' S label S ') for l in body):
                body.append(' S label S ' + kw['label'])
            if g[0] == 'UEConnection' and sol is not None:
                if any(l.startswith(' S label S ') for l in body):
                    body = relabel(body, [(r'^ S label S ', sol.pop(0) if sol else '')])
                elif sol:
                    body.append(' S label S ' + sol.pop(0))
            for j, l in enumerate(body):
                m = re.match(r'^( S dxf_prim_list\d* V )(\d+)$', l)
                if m:
                    sym = T['syms'].get(m.group(2), [])
                    if not sym and g[0] == 'CylDGPPAB' and m.group(1) == ' S dxf_prim_list V ' \
                            and ' S piston S CP_CA' in body:
                        sym = CAMISA_DOBLE_EFECTO          # sin esto FluidSIM dibuja el cilindro sin su camisa
                    body[j] = m.group(1) + str(len(self.sym)); self.sym.append(sym)
            self.hdr[new[i]] = len(self.lines)
            self.lines += [f'{g[0]} O{new[i]} ' + ' '.join(g[2:])] + body
        for c, ps in T['gates'].items():
            self.gates += [(new[int(c)], k + 1, new[p]) for k, p in enumerate(ps)]
        k0 = len(self.cons)
        self.cons += [(k, new[a], new[b]) for k, a, b in T['cons']]
        self._rutas_tubos(range(k0, len(self.cons)))
        for pn, i in T['ports'].items():
            self.port[f'{name}.{pn}'] = new[i]
        self.main[name] = new[T['order'][0]]
        return self

    def centro(self, i):
        """Centro (unidades) del objeto de posicion i."""
        h = [int(v) for v in self.lines[self.hdr[i]].split()[2:6]]
        return ((h[0] + h[2]) // 2, (h[1] + h[3]) // 2)

    def pc(self, puerto):
        """Centro (unidades) de un puerto 'Nombre.puerto'."""
        return self.centro(self.port[puerto])

    def tipo(self, i):
        return self.lines[self.hdr[i]].split()[0]

    def caja(self, i):
        """Rectangulo (px) del objeto de posicion i."""
        return [int(v) / U for v in self.lines[self.hdr[i]].split()[2:6]]

    def puertos(self, i):
        return [p for c, _, p in sorted(self.gates) if c == i]

    def trasladar(self, idxs, cis, dx, dy):
        """Desplaza objetos (px) junto con los puntos de paso de las conexiones indicadas."""
        ux, uy = self.mover(idxs, dx, dy)
        for ci in cis:
            if self.via.get(ci): self.via[ci] = [(x + ux, y + uy) for x, y in self.via[ci]]

    def mover(self, idxs, dx, dy):
        """Desplaza objetos ya colocados (px, en pasos de 1/4 px para no tocar los bits de estado).
        Hay que volver a trazar los tubos que los tocan (rutas_z). -> desplazamiento en unidades."""
        ux, uy = int(round(dx * 4)) * 256, int(round(dy * 4)) * 256
        for i in idxs:
            g = self.lines[self.hdr[i]].split()
            g[2], g[4] = str(int(g[2]) + ux), str(int(g[4]) + ux)
            g[3], g[5] = str(int(g[3]) + uy), str(int(g[5]) + uy)
            self.lines[self.hdr[i]] = ' '.join(g)
        return ux, uy

    def rutas_z(self, cis, hechos=None):
        """Traza de nuevo (codo vertical-horizontal-vertical sin tocarse) las conexiones indicadas."""
        self._rutas_tubos(cis, hechos)

    def _rutas_tubos(self, cis, hechos=None):
        """Tubos internos de un grupo: tramos vertical-horizontal-vertical, cada uno a una altura que no toque
        a los ya trazados (asi los tubos del cilindro a la valvula nunca se cruzan)."""
        hechos = list(hechos or [])
        for ci in sorted(cis, key=lambda c: min(self.centro(self.cons[c][1])[0], self.centro(self.cons[c][2])[0])):
            _, a, b = self.cons[ci]; pa, pb = self.centro(a), self.centro(b)
            if pa[0] == pb[0] or pa[1] == pb[1]:
                self.via[ci] = []; hechos += _segs([pa, pb]); continue
            arr, aba = (pa, pb) if pa[1] < pb[1] else (pb, pa)
            elegido = None
            for f in (0.5, 0.35, 0.65, 0.25, 0.75, 0.15, 0.85):
                ym = int(round((arr[1] + (aba[1] - arr[1]) * f) / 256)) * 256
                pts = [arr, (arr[0], ym), (aba[0], ym), aba]
                if not any(_toca(s, t) for s in _segs(pts) for t in hechos): elegido = pts; break
            elegido = elegido or pts
            via = elegido[1:-1] if arr == pa else elegido[1:-1][::-1]
            self.via[ci] = via; hechos += _segs(elegido)

    COLORES = [255, 16711680, 65280, 16711935, 8388736, 16776960]

    def diagrama(self, diag, cilindros):
        """Muestra el desplazamiento de cada cilindro (nombres usados en add) en el diagrama de estado `diag`."""
        d = self.main[diag]
        for k, cn in enumerate(cilindros):
            p = self.main[cn]
            self.dg.append(f'DG {d} {p} 0002O{p} {self.COLORES[k % len(self.COLORES)]} 1 0 0 0 0 0 0')
        return self

    def wire(self, *pairs, kind='ELine'):
        """Cables entre puertos 'Comp.puerto'. Cada par puede llevar un 3.er elemento: puntos de paso (unidades,
        en orden de a hacia b). Si los puertos estan alineados sale recto; si no y no hay puntos, FluidSIM lo traza."""
        for pr in pairs:
            self.cons.append((kind, self.port[pr[0]], self.port[pr[1]]))
            if len(pr) > 2: self.via[len(self.cons) - 1] = list(pr[2])
        return self

    def rutas(self):
        """{puerto: [lineas L]} con el trazado exacto de cada conexion (se guarda en su puerto de menor indice)."""
        out = {}
        # Los tres puertos de un empalme estan en el mismo punto: si un cable recto entre dos empalmes lleva su L,
        # FluidSIM se la atribuye a otro cable del empalme y traza este por su cuenta (un tramo si y otro no del riel
        # +24V / 0V salia en escalon). FluidSIM mismo los guarda sin L y los dibuja rectos: igual aqui.
        emp = {p for c, _, p in self.gates if self.tipo(c) == 'ETriconnection'}
        for ci, (_, a, b) in enumerate(self.cons):
            ca, cb = self.centro(a), self.centro(b); via = self.via.get(ci)
            if not via and a in emp and b in emp and (ca[0] == cb[0] or ca[1] == cb[1]): continue
            if via is None:
                if ca[0] != cb[0] and ca[1] != cb[1]: continue
                via = []
            pts = _ortogonal([ca] + [tuple(p) for p in via] + [cb])
            if a > b: pts = pts[::-1]
            x0, y0 = pts[0]
            out[min(a, b)] = [f'L {xs - x0 + 5120} {ys - y0 + 5120} {xe - x0 - 5120} {ye - y0 - 5120}'
                              for (xs, ys), (xe, ye) in zip(pts, pts[1:])]
        return out

    def text(self):
        tail, done = ['0 0 0 # 0 0 0 0 0 0'], set()
        for c in sorted({c for c, _, _ in self.gates}):
            mine = [p for cc, _, p in self.gates if cc == c]
            tail += [f'gate{k} # {c} {p}' for cc, k, p in self.gates if cc == c]
            for j, (kind, a, b) in enumerate(self.cons):
                if j not in done and (a in mine or b in mine):
                    tail += [f'CON {kind} {min(a, b)} {max(a, b)}', ' S COLOR I 0']; done.add(j)
        rt = self.rutas(); linea_obj = {v: k for k, v in self.hdr.items()}; cuerpo = []
        for i, l in enumerate(self.lines):
            cuerpo.append(l)
            if i in linea_obj and linea_obj[i] in rt: cuerpo += rt[linea_obj[i]]
        sym = [x for k, b in enumerate(self.sym) for x in [f'SYM {k}'] + b]
        return '\n'.join(cuerpo + self.dg + tail + ['ENDCT', 'BEGINDSD', 'ENDDSD', 'BEGINSYM'] + sym + ['ENDSYM', ''])

    def marco(self):
        """(x0, y0, x1, y1) px de todo lo dibujado; los textos con su largo estimado (su caja de plantilla no
        cambia con el texto: Arial, ~0.5 x alto por letra)."""
        x0 = y0 = 1e9; x1 = y1 = -1e9
        for i, k in self.hdr.items():
            g = self.lines[k].split(); a = [int(v) / U for v in g[2:6]]
            if g[0] == 'text':
                cuerpo = self.lines[k + 1:k + 12]
                tx = next((l[len(' S text S '):] for l in cuerpo if l.startswith(' S text S ')), '')
                h = next((int(l.split()[-1]) for l in cuerpo if l.startswith(' S height I ')), 16)
                a[2] = max(a[2], a[0] + 0.5 * h * len(tx))
            x0, y0, x1, y1 = min(x0, a[0]), min(y0, a[1]), max(x1, a[2]), max(y1, a[3])
        return x0, y0, x1, y1

    def encuadrar(self, papel=None, margen=18):
        """Elige la hoja horizontal mas chica donde entra el dibujo con margen (o usa `papel`) y lo centra en
        ella: margenes iguales a izquierda y derecha, y arriba y abajo. -> clave de la hoja."""
        if not self.hdr: return papel or 'A3h'
        x0, y0, x1, y1 = self.marco(); w, h = x1 - x0, y1 - y0
        if not papel:
            papel = next((k for k in ('A3h', 'A2h', 'A1h')
                          if w + 2 * margen <= PAPELES[k][1] * PX_MM and h + 2 * margen <= PAPELES[k][2] * PX_MM), 'A1h')
        W, H = PAPELES[papel][1] * PX_MM, PAPELES[papel][2] * PX_MM
        dx = max(round((W - w) / 2 - x0), round(margen - x0))
        dy = max(round((H - h) / 2 - y0), round(margen - y0))
        if dx or dy: self.trasladar(list(self.hdr), range(len(self.cons)), dx, dy)
        return papel

    def extension(self):
        """(ancho, alto) en px de todo lo dibujado."""
        xs = ys = 0
        for l in self.lines:
            m = HDR.match(l)
            if m: xs, ys = max(xs, int(m.group(5)) / U), max(ys, int(m.group(6)) / U)
        return xs, ys

    def save(self, path, papel=None):
        """Escribe el .ct (flujo solo-literales, sin vista previa; FluidSIM lo abre y re-comprime al guardar).
        papel: 'A3h', 'A2h'... (tamano del dibujo = area de diseno). Por defecto, la hoja horizontal mas chica que alcance."""
        hdr = open(os.path.join(HERE, 'cabecera.bin'), 'rb').read()
        papel = self.encuadrar(papel)
        i = hdr.find(PAPER_KEY); j = hdr.find(bytes([13, 10]), i)
        hdr = hdr[:i] + PAPER_KEY + PAPELES[papel][0] + hdr[j:]
        self.papel = papel
        s = bytearray(b'\x01\x00\x00\x02\x40\x00'); t = self.text().encode('latin-1')
        for i in range(0, len(t), 127):
            ch = t[i:i+127]; s.append(0x80 | len(ch)); s += ch
        open(path, 'wb').write(hdr + bytes(b ^ 0x9a for b in s))
        return path


def _ortogonal(pts):
    """Quita puntos repetidos y mete una esquina (primero vertical) donde dos puntos no esten alineados."""
    out = [pts[0]]
    for p in pts[1:]:
        q = out[-1]
        if p == q: continue
        if p[0] != q[0] and p[1] != q[1]: out.append((q[0], p[1]))
        out.append(p)
    return out


def _segs(pts):
    return [(p, q) for p, q in zip(pts, pts[1:]) if p != q]


def _toca(s, t, tol=3 * U):
    """Dos tramos ortogonales se tocan si sus rectangulos (engordados tol) se cortan."""
    (a, b), (c, d) = s, t
    ax0, ax1 = sorted((a[0], b[0])); ay0, ay1 = sorted((a[1], b[1]))
    bx0, bx1 = sorted((c[0], d[0])); by0, by1 = sorted((c[1], d[1]))
    return ax0 - tol < bx1 and bx0 - tol < ax1 and ay0 - tol < by1 and by0 - tol < ay1


def cruces(src, tol=2):
    """Cables que se tocan o pasan por encima de un componente ajeno (usa los trazados L guardados).
    Los cables que se juntan en el mismo empalme o puerto no cuentan. -> lista de avisos."""
    import ctlz
    text = ctlz.read(src) if os.path.exists(str(src)) else src
    objs, gates, cons = parse(text)
    owner = {p: c for c, ps in gates.items() for p in ps}
    cen = {}; rutas = {}; pos = -1
    for l in text.split('\n'):
        if l.startswith('0 0 0 #'): break
        m = HDR.match(l)
        if m:
            pos += 1; h = [int(v) for v in l.split()[2:6]]; cen[pos] = ((h[0] + h[2]) // 2, (h[1] + h[3]) // 2)
        elif l.startswith('L ') and pos >= 0:
            v = [int(x) for x in l.split()[1:]]; c0 = cen[pos]
            rutas.setdefault(pos, []).append(((c0[0] + v[0] - 5120, c0[1] + v[1] - 5120), (c0[0] + v[2] + 5120, c0[1] + v[3] + 5120)))
    nodo = lambda p: owner.get(p, p)
    segs, sin_ruta = [], []
    for ci, (k, a, b) in enumerate(cons):
        r = rutas.get(min(a, b))
        if r is None and (cen[a][0] == cen[b][0] or cen[a][1] == cen[b][1]): r = [(cen[a], cen[b])]  # recto: FluidSIM lo traza recto
        if r is None: sin_ruta.append(f'{k} {a}-{b} sin trazado (lo dibuja FluidSIM)'); continue
        extremos = {nodo(a), nodo(b)}
        for s in r:
            if s[0] != s[1]: segs.append((ci, s, extremos, (cen[a], cen[b])))
    out = []
    T = tol * U
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            ci, s, ea, pa = segs[i]; cj, t, eb, pb = segs[j]
            if ci == cj or not _toca(s, t, T): continue
            comunes = [p for p in pa for q in pb if _cerca(p, q, T)] if ea & eb else []
            if comunes and not _toca(_recorta(s, comunes, 3 * T), _recorta(t, comunes, 3 * T), T):
                continue                                   # solo se juntan en el empalme que comparten
            out.append(f'cable {cons[ci][1]}-{cons[ci][2]} toca cable {cons[cj][1]}-{cons[cj][2]}')
    puertos = set(owner)
    for ci, s, extremos, _ in segs:
        for i, b in objs.items():
            if i in puertos or i in extremos: continue
            h = b[0].split(); t = h[0]
            if t in ('DIAGRAM', 'text', 'R_SCHALT') or t.endswith('Connection'): continue
            x1, y1, x2, y2 = (int(v) for v in h[2:6])
            if _toca(s, ((x1 + T, y1 + T), (x2 - T, y2 - T)), 0):
                out.append(f'cable {cons[ci][1]}-{cons[ci][2]} pasa sobre {t} O{i}')
    return out + sin_ruta


def _cerca(p, q, tol):
    return abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol


def _recorta(s, puntos, d):
    """Acorta el tramo d unidades por el extremo que cae en alguno de `puntos`."""
    a, b = s
    for p in puntos:
        for ext, otro in ((a, b), (b, a)):
            if _cerca(ext, p, d // 3):
                L = abs(otro[0] - ext[0]) + abs(otro[1] - ext[1])
                if L <= d: return (otro, otro)
                sx = (otro[0] > ext[0]) - (otro[0] < ext[0]); sy = (otro[1] > ext[1]) - (otro[1] < ext[1])
                nuevo = (ext[0] + sx * d, ext[1] + sy * d)
                a, b = (nuevo, otro) if ext is a else (otro, nuevo)
                break
    return (a, b)


# Camisa (cuerpo) del cilindro de doble efecto de 56 x 32 px: las lineas que FluidSIM escribe al configurarlo. Algunas
# plantillas la traian vacia y FluidSIM no la rehace al abrir: el cilindro salia sin su "cajita" hasta editarlo.
CAMISA_DOBLE_EFECTO = ['1 4096 24576 4096 32768', '1 53248 24576 53248 32768', '1 57344 0 57344 9216',
                       '1 57344 15360 57344 24576', '1 0 0 0 24576', '1 0 0 57344 0', '1 0 24576 57344 24576']


# Linea PAPER_SIZE de la cabecera (texto con sustitucion letra a letra): valores copiados de circuitos reales.
# Digitos: 0=1c 1=82 2=W 4=a8 5=ca 7=a7 8=b8 9=I. Campos: ? orientacion(0 vertical, 1 horizontal) mm mm ?
PAPER_KEY = bytes.fromhex('b3d1b37f55ddce305a7f20')
PAPELES = {'A4v': (bytes.fromhex('57201c2057821c205749a72082'), 210, 297),
           'A4h': (bytes.fromhex('5720822057821c205749a72082'), 297, 210),
           'A3v': (bytes.fromhex('09201c205749a720a8571c2082'), 297, 420),
           'A3h': (bytes.fromhex('092082205749a720a8571c2082'), 420, 297),
           'A2v': (bytes.fromhex('09201c20a8571c20ca49a82082'), 420, 594),
           'A2h': (bytes.fromhex('09208220a8571c20ca49a82082'), 594, 420),
           'A1v': (bytes.fromhex('09201c20ca49a820b8a8822082'), 594, 841),
           'A1h': (bytes.fromhex('09208220ca49a820b8a8822082'), 841, 594)}
PX_MM = 3.78     # px del lienzo por mm de hoja (medido: A3 vertical = 1138 px de ancho)


def hoja_para(ancho, alto, margen=40):
    for k in ('A3h', 'A2h', 'A1h'):
        w, h = PAPELES[k][1:]
        if ancho + margen <= w * PX_MM and alto + margen <= h * PX_MM: return k
    return 'A1h'


def build_lib(files, out=os.path.join(HERE, 'plantillas.json')):
    """Reconstruye plantillas.json desde circuitos reales (.ct) que contengan los componentes."""
    import ctlz
    texts = {os.path.basename(f): ctlz.read(f) for f in files}
    L = Lib()
    def first(typ, pred):
        for t in texts.values():
            objs, gates, _ = parse(t)
            for i, blk in objs.items():
                if blk[0].startswith(typ + ' ') and pred(blk): return t, i, gates.get(i, [])
        raise KeyError(typ)
    has = lambda s: (lambda blk: any(s in l for l in blk))
    E = {'+24V': ('pol2', None, ['p']), '0V': ('pol1', None, ['p']), 'rele': ('E_K001', None, ['A1', 'A2']),
         'NA': ('E_S001', has('SWITCH_TYPE I 0'), ['3', '4']), 'FC': ('E_S001', has('SWITCH_TYPE I 2'), ['3', '4']),
         'NC': ('E_S002', None, ['1', '2']), 'pulsNA': ('E_S011', None, ['3', '4']), 'pulsNC': ('E_S012', None, ['1', '2']),
         'Ton': ('E_K008', None, ['A1', 'A2']), 'Toff': ('E_K007', None, ['A1', 'A2']),
         'contador': ('E_P010', None, ['A1', 'A2', 'R1', 'R2']), 'Y': ('E_Y001', None, ['1', '2']),
         'selector': ('E_S033', None, ['1', '2', '4']), 'nodo': ('ETriconnection', None, ['a', 'b', 'c']),
         'diagrama': ('DIAGRAM', None, []), 'texto': ('text', None, [])}
    for name, (typ, pred, pn) in E.items():
        try: t, i, ps = first(typ, pred or (lambda b: True))
        except KeyError: print('falta plantilla', name); continue
        L.add(name, t, [i], dict(zip(pn, ps)))
    def group(t, spring):
        """Valvula 5/2 unida directamente a cilindro y fuente -> [cil, regla, valvula, fuente] o None."""
        objs, gates, cons = parse(t)
        link = lambda ps: [b if a in ps else a for k, a, b in cons if k == 'PLine' and (a in ps or b in ps)]
        for v in [i for i, b in objs.items() if b[0].startswith('WV_5 ') and f' S SPRING_R S {spring}' in b]:
            near = link(gates[v])
            cyl = [c for c, ps in gates.items() if objs[c][0].startswith('CylDGPPAB ') and any(p in ps for p in near)]
            sup = [c for c, ps in gates.items() if objs[c][0].startswith('PPE1 ') and any(p in ps for p in near)]
            rules = [i for i, b in objs.items() if b[0].startswith('R_SCHALT ')]
            if cyl and sup and rules:
                cx = int(HDR.match(objs[cyl[0]][0]).group(3))
                rule = min(rules, key=lambda i: abs(int(HDR.match(objs[i][0]).group(3)) - cx))
                return [cyl[0], rule, v, sup[0]]
    for name, spring in (('grupo_biestable', 'FALSE'), ('grupo_monoestable', 'TRUE')):
        for t in texts.values():
            g = group(t, spring)
            if g: L.add(name, t, g); break
        else: print('falta plantilla', name)
    build_extra(L)
    L.dump(out)
    return L


SYM_LIB = 'D:/FLUIDSIM/fl_sim_p4.es/sym/'
# Regulador de caudal unidireccional (DRSV2_pneu): el aire que entra por el puerto REG_ESTRANGULA (0 = 'a', 1 = 'b')
# y sale por el otro pasa estrangulado; en sentido contrario pasa libre por la antirretorno.
REG_ESTRANGULA = 0


def _unico(path, prefijo, puertos):
    import ctlz
    t = ctlz.read(SYM_LIB + path); objs, gates, _ = parse(t)
    i = next(k for k, b in objs.items() if b[0].startswith(prefijo + ' '))
    return t, i, dict(zip(puertos, gates.get(i, [])))


def _componer(L, name, base, cil=None, val=None, fix=lambda l: l):
    """Grupo nuevo = cilindro + regla + valvula + fuente de `base`, cambiando cilindro y/o valvula por piezas
    de la biblioteca de FluidSIM (alineadas a la esquina de la pieza que reemplazan) y recableando los tubos."""
    import ctlz
    G = L.t[base]; O = G['objs']; tipo = lambda i: O[str(i)][0].split()[0]
    cyl = G['order'][0]; rule = next(i for i in G['order'] if tipo(i) == 'R_SCHALT')
    V = next(i for i in G['order'] if tipo(i).startswith('WV_')); sup = next(i for i in G['order'] if tipo(i) == 'PPE1')
    def de_base(i):
        return [O[str(k)] for k in [i] + G['gates'].get(str(i), [])], G['syms'], 0, 0, (lambda l: l)
    def de_lib(path, pref, ref, f=lambda l: l):
        t = ctlz.read(SYM_LIB + path); objs, gates, _ = parse(t); sy = syms(t)
        m = next(k for k, b in objs.items() if b[0].startswith(pref + ' '))
        gr, gm = HDR.match(O[str(ref)][0]).groups(), HDR.match(objs[m][0]).groups()
        return ([objs[k] for k in [m] + gates.get(m, [])], {str(k): v for k, v in sy.items()},
                int(gr[2]) - int(gm[2]), int(gr[3]) - int(gm[3]), f)
    piezas = [de_lib(*cil, cyl) if cil else de_base(cyl), de_base(rule),
              de_lib(*val, V, fix) if val else de_base(V), de_base(sup)]
    objs, order, gates, sy, idx = {}, [], {}, {}, 0
    firsts = []
    for blks, psy, dx, dy, f in piezas:
        ids = []
        for b in blks:
            g = list(HDR.match(b[0]).groups())
            g[2], g[4] = str(int(g[2]) + dx), str(int(g[4]) + dx); g[3], g[5] = str(int(g[3]) + dy), str(int(g[5]) + dy)
            body = []
            for l in b[1:]:
                l = f(l); m = re.match(r'^( S dxf_prim_list\d* V )(\d+)$', l)
                if m:
                    k = str(900 + len(sy)); sy[k] = psy.get(m.group(2), []); l = m.group(1) + k
                body.append(l)
            objs[str(idx)] = [f'{g[0]} O{idx} ' + ' '.join(g[2:])] + body; ids.append(idx); order.append(idx); idx += 1
        if len(ids) > 1: gates[str(ids[0])] = ids[1:]
        firsts.append(ids)
    c, r, v, s_ = firsts
    vt = objs[str(v[0])][0].split()[0]
    cons = [('PLine', c[1], v[1]), ('PLine', v[2], s_[1])] if vt == 'WV_3' else            [('PLine', c[1], v[1]), ('PLine', c[2], v[2]), ('PLine', v[4], s_[1])]
    h = HDR.match(objs[str(c[0])][0])
    L.t[name] = dict(objs=objs, order=order, gates=gates, cons=cons, ports={}, syms=sy,
                     origin=(int(h.group(3)) & ~255, int(h.group(4))))


def build_extra(L):
    """Plantillas que salen de la biblioteca de FluidSIM (no de circuitos del curso)."""
    for name, path, pref, pn in [('lampara', 'electr/sensor/si1.ct', 'lampe', ['1', '2']),
                                 ('bocina', 'electr/sensor/si2.ct', 'hupe', ['1', '2']),
                                 ('interNA', 'electr/switch/Manually/ms1.ct', 'E_S031', ['3', '4']),
                                 ('interNC', 'electr/switch/Manually/ms2.ct', 'E_S032', ['1', '2'])]:
        t, i, ports = _unico(path, pref, pn); L.add(name, t, [i], ports)
    el5 = ('pneu/valve/fuvalve/evalve/el5.ct', 'WV_5')
    esc = lambda l: l.replace('	C5B)', '	C5PBP)').replace('5B5CPB', '5PBP5CPB').replace('OFFSET_(2tC5B)', 'OFFSET_(2tC5PBP)')
    _componer(L, 'grupo_53', 'grupo_biestable', val=el5, fix=esc)          # 5/3 centro a escape
    _componer(L, 'grupo_53c', 'grupo_biestable', val=el5)                  # 5/3 centro cerrado
    _componer(L, 'grupo_se', 'grupo_monoestable', cil=('pneu/actuator/fuact/a1.ct', 'CylDGPPAB'),
              val=('pneu/valve/fuvalve/evalve/el2.ct', 'WV_3'))           # simple efecto + 3/2 NC
    _componer(L, 'grupo_sena', 'grupo_monoestable', cil=('pneu/actuator/fuact/a1.ct', 'CylDGPPAB'),
              val=('pneu/valve/fuvalve/evalve/el1.ct', 'WV_3'))           # simple efecto + 3/2 NA
    pres = lambda l: l.replace('\tC5B)', '\tC5BTB)').replace('5B5CPB', '5BTB5CPB').replace('OFFSET_(2tC5B)', 'OFFSET_(2tC5BTB)')
    _componer(L, 'grupo_53p', 'grupo_biestable', val=el5, fix=pres)        # 5/3 centro a presion
    for g in ('grupo_se', 'grupo_sena'):                                   # carrera 100 mm como su regla
        for b in L.t[g]['objs'].values():
            b[:] = [' S HUB F 100' if l == ' S HUB F 50' else l for l in b]
    t, i, ports = _unico('pneu/valve/sfcvalve/sf4.ct', 'DRSV2_pneu', ['a', 'b'])   # a: abajo, b: arriba (sin girar)
    L.add('regulador', t, [i], ports)
    t, i, ports = _unico('pneu/sensor/ps1.ct', 'PSW1', ['p'])
    L.add('presostato', t, [i], ports)
    import ctlz
    t = ctlz.read(SYM_LIB + '../ct/demo_01.ct'); objs, gates, _ = parse(t)
    i = next(k for k, b in objs.items() if b[0].startswith('PTriconnection '))
    L.add('teep', t, [i], dict(zip('abc', gates[i])))


def revisar(src):
    """Chequeo estatico de un .ct (ruta) o texto: marcas huerfanas y bornes sin cable. -> lista de avisos."""
    import ctlz
    text = ctlz.read(src) if os.path.exists(str(src)) else src
    objs, gates, cons = parse(text)
    typ = lambda i: objs[i][0].split()[0]
    def labs(b, key=r'label'):
        return [l.split(' ', 4)[4] if len(l.split(' ', 4)) > 4 else '' for l in b if re.match(rf'^ S {key} S ', l)]
    lab = lambda b: (labs(b) or [''])[0]
    fuentes = {lab(b) for i, b in objs.items() if typ(i) in ('E_K001', 'E_K008', 'E_K007', 'E_P010') or typ(i).startswith('E_B')}
    fuentes |= {x for i, b in objs.items() if typ(i) == 'R_SCHALT' for x in labs(b, r'label\d+')}
    fuentes |= {lab(b) for i, b in objs.items() if typ(i) in ('PSW1', 'E_S011', 'E_S012', 'E_S013', 'E_S031', 'E_S032', 'E_S033')}
    yb = {lab(b) for i, b in objs.items() if typ(i) == 'E_Y001'}
    solen = set()
    for v, b in objs.items():
        if typ(v) in ('WV_5', 'WV_3'):
            ue = [lab(objs[p]) for p in gates.get(v, []) if typ(p) == 'UEConnection']
            mono = ' S SPRING_R S TRUE' in b and ' S SPRING_L S TRUE' not in b
            solen |= set(ue[:1] if mono else ue) - {''}
    out, wired = [], {x for _, a, b in cons for x in (a, b)}
    for i, b in objs.items():
        t, l = typ(i), lab(b)
        if t in ('E_S001', 'E_S002', 'E_S003'):
            if not l: out.append(f'O{i} {t}: contacto sin marca (nunca conmuta)')
            elif l not in fuentes: out.append(f'O{i} contacto {l}: no existe bobina/temporizador/contador/marca de regla {l}')
        if t == 'E_Y001' and l not in solen: out.append(f'O{i} bobina {l}: ninguna valvula tiene solenoide {l}')
        libres = [p for p in gates.get(i, []) if p not in wired]
        if t == 'ETriconnection': libres = libres if len(libres) > 1 else []
        elif not (t in ('pol1', 'pol2') or t.startswith('E_')): libres = []
        out += [f'O{i} {t} {l}: borne O{p} sin cable' for p in libres]
    out += [f'solenoide {s}: ninguna bobina E_Y001 {s} lo manda' for s in sorted(solen - yb)]
    return out


def solapes(src, margen=4):
    """Pares de componentes cuyos rectangulos (con sitio para su etiqueta) se pisan. -> lista de avisos."""
    import ctlz
    text = ctlz.read(src) if os.path.exists(str(src)) else src
    objs, gates, _ = parse(text)
    puertos = {p for ps in gates.values() for p in ps}
    caja = []
    for i, b in objs.items():
        h = b[0].split(); t = h[0]
        if i in puertos or t in ('ETriconnection', 'PTriconnection') or t.endswith('Connection'): continue
        x1, y1, x2, y2 = (int(v) / U for v in h[2:6])
        if t == 'text':                                   # la caja de plantilla no cambia con el texto: su tamano real
            tx = next((l[len(' S text S '):] for l in b if l.startswith(' S text S ')), '')
            hh = next((int(l.split()[-1]) for l in b if l.startswith(' S height I ')), 16)
            x2, y2 = max(x2, x1 + 0.5 * hh * len(tx)), y1 + 1.3 * hh
        izq = 18 if t.startswith(('E_S', 'E_K', 'E_Y', 'E_P', 'lampe')) else 22 if t == 'WV_5' else 0
        der = 22 if t == 'WV_5' else 0
        caja.append((t, i, x1 - izq - margen, y1 - margen, x2 + der + margen, y2 + margen))
    out = []
    for a in range(len(caja)):
        for b in range(a + 1, len(caja)):
            A, B = caja[a], caja[b]
            if A[2] < B[4] and B[2] < A[4] and A[3] < B[5] and B[3] < A[5]:
                out.append(f'{A[0]} O{A[1]} pisa a {B[0]} O{B[1]}')
    return out
