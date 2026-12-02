"""Simulador logico de un .ct de FluidSIM (valida por codigo, sin abrir FluidSIM).

Lee la netlist real del archivo y avanza en el tiempo:
- electrica: contactos NA/NC/conmutados (reles, temporizadores, contadores, marcas, presostatos, pulsadores e
  interruptores; un contacto con la etiqueta de un pulsador lo sigue), bobinas, lamparas y bocinas;
- neumatica: tubos, T neumaticas y reguladores de caudal entre cilindro y valvula; valvulas 5/2 (biestable y
  monoestable), 5/3 (centro cerrado, a escape o a presion), 3/2 NC y NA; cilindros con su carrera (HUB),
  marcas de la regla en cualquier posicion y presion en cada camara (para los presostatos);
- bloques OPC FluidSIM Out / FluidSIM In: con un PLC enganchado (sim.plc, ver plcsim.acoplar) cada paso lee los
  puertos con tension de FluidSIM Out, barre el PLC y da tension a los puertos de FluidSIM In que este encienda.
Uso:
    import ctsim
    s = ctsim.Sim(r'C:\\ruta\\circuito.ct')
    s.run(40, eventos=[(0.5, 'S1', True), (0.8, 'S1', False)])   # pulsar S1 0.3 s
    print(s.secuencia())      # ['A+', 'A-', 'B+ C+', ...]

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import os, re
import ctgen, ctlz

NA_T = {'E_S001', 'E_S011', 'E_S031'}                  # cierran al accionarse
NC_T = {'E_S002', 'E_S012', 'E_S032'}                  # abren al accionarse
CONM_T = {'E_S003', 'E_S013', 'E_S033'}                # conmutados: puertos 1 comun, 2 (NC), 4 (NA)
MAN_T = {'E_S011', 'E_S012', 'E_S031', 'E_S032', 'E_S013', 'E_S033'}   # accionados por el usuario
CARGA_T = {'E_K001', 'E_K008', 'E_K007', 'E_Y001', 'lampe', 'hupe'}
V0 = 600.0          # mm/s de un cilindro sin estrangular (medido en FluidSIM: 100 mm en ~0,15 s; con regulador,
                    # la velocidad es casi proporcional a su apertura: 5 % -> ~2,7 s)
P_MOV = 1.0         # bar en la camara que empuja mientras el cilindro se mueve sin carga
ETIQUETA_MANUAL = False  # FluidSIM rechaza contactos genericos con la etiqueta de un pulsador ("etiquetas dobles")


class Sim:
    def __init__(self, src, v0=V0):
        text = ctlz.read(src) if os.path.exists(str(src)) else src
        self.objs, self.gates, cons = ctgen.parse(text)
        typ = lambda i: self.objs[i][0].split()[0]
        self.typ = typ
        self.lab = lambda i, k='label': next((l.split(' ', 4)[4] for l in self.objs[i]
                                             if re.match(rf'^ S {k} S ', l) and len(l.split(' ', 4)) > 4), '')
        prop = lambda i, k, d: float(next((l.split()[-1] for l in self.objs[i] if l.startswith(f' S {k} F ')), d))
        find, union = _uf()
        for k, a, b in cons:
            if k == 'ELine': union(a, b)
        for i in self.objs:
            if typ(i) == 'ETriconnection':
                ps = self.gates.get(i, [])
                for p in ps[1:]: union(ps[0], p)
        self.node = find
        self.fuentes = [find(p) for i in self.objs if typ(i) == 'pol2' for p in self.gates.get(i, [])]
        self.masas = [find(p) for i in self.objs if typ(i) == 'pol1' for p in self.gates.get(i, [])]
        self.contactos = []                                  # (obj, tipo, etiqueta, nodo, nodo, cierra_al_accionar)
        for i in self.objs:
            t, g = typ(i), self.gates.get(i, [])
            if t in NA_T | NC_T and len(g) == 2:
                self.contactos.append((i, t, self.lab(i), find(g[0]), find(g[1]), t in NA_T))
            elif t in ('E_B001', 'E_B002', 'E_B008') and len(g) == 3:     # sensor de 3 hilos: BN -> BK
                self.contactos.append((i, t, self.lab(i), find(g[0]), find(g[2]), True))
            elif t in CONM_T and len(g) == 3:
                self.contactos += [(i, t, self.lab(i), find(g[0]), find(g[1]), False),
                                   (i, t, self.lab(i), find(g[0]), find(g[2]), True)]
        self.manual = {self.lab(i) for i in self.objs if typ(i) in MAN_T} - {''}
        self.cargas = [(i, typ(i), self.lab(i), find(self.gates[i][0]), find(self.gates[i][1]))
                       for i in self.objs if typ(i) in CARGA_T and len(self.gates.get(i, [])) == 2]
        self.preset = {}
        for i in self.objs:
            if typ(i) == 'E_P010' and len(self.gates.get(i, [])) == 4:
                g = [find(p) for p in self.gates[i]]; l = self.lab(i)
                self.cargas += [(i, 'CNT', l, g[0], g[1]), (i, 'RST', l, g[2], g[3])]
                self.preset[l] = int(prop(i, 'N', 1))
        self.cnt = {}
        self.delay = {self.lab(i): prop(i, 'DELAY_TIME', 0) / 10 for i in self.objs if typ(i) in ('E_K008', 'E_K007')}
        # ---- bloques OPC (FluidSIM Out lee sus puertos; FluidSIM In da tension a los suyos) y el PLC que los une
        tag = lambda i: re.sub(r'^\[[^\]]*\]', '', self.lab(i, 'OPC_ITEM'))
        self.dde_out = [(i, tag(i), [find(p) for p in self.gates.get(i, [])]) for i in self.objs if typ(i) == 'DDEOutput']
        self.dde_in = [(i, tag(i), [find(p) for p in self.gates.get(i, [])]) for i in self.objs if typ(i) == 'DDEInput']
        self.plc, self.bits_out, self.bits_in = None, set(), {}
        # ---- neumatica
        self.owner = {p: c for c, ps in self.gates.items() for p in ps}
        pf, pu = _uf()
        for k, a, b in cons:
            if k == 'PLine': pu(a, b)
        for i in self.objs:
            if typ(i) == 'PTriconnection':
                ps = self.gates.get(i, [])
                for p in ps[1:]: pu(ps[0], p)
        self.pmiembros = {}
        for p in self.owner: self.pmiembros.setdefault(pf(p), []).append(p)
        self.pf = pf
        fuentes_p = [i for i in self.objs if typ(i) == 'PPE1']
        self.p_red = prop(fuentes_p[0], 'P_LIM', 6) if fuentes_p else 6.0
        H = lambda i: [int(v) for v in self.objs[i][0].split()[2:4]]
        reglas = [i for i in self.objs if typ(i) == 'R_SCHALT']
        self.cil = []
        for c in [i for i in self.objs if typ(i) == 'CylDGPPAB']:
            ps = self.gates.get(c, [])
            lc = self._linea(ps[0], c) if ps else None
            if lc is None: continue
            redc = set(self._ult_vistos)
            lr = self._linea(ps[1], c) if len(ps) > 1 else None
            redr = set(self._ult_vistos) if lr else set()
            v, vport, regc, pswc = lc
            vb = self.objs[v]; vp = self.gates[v]
            ue = [self.lab(p) for p in vp if typ(p) == 'UEConnection']
            reset = next((l for l in vb if l.startswith(' S POS_RESET S ')), '')
            sl, sr = ' S SPRING_L S TRUE' in vb, ' S SPRING_R S TRUE' in vb
            centro = 'presion' if 'C5BTB' in reset else 'escape' if 'C5PBP' in reset else 'cerrado'
            if typ(v) == 'WV_3':
                clase = 'na' if 'C3P' in reset else 'nc'; ymas, ymenos = (ue + [''])[0], ''
            else:
                clase = '53' if sl and sr else 'mono' if sr else 'bi'
                ymas, ymenos = (ue + ['', ''])[:2]
                if vport != vp[0]: ymas, ymenos = ymenos, ymas          # capa unida a la via 2: se invierte
            hub = prop(c, 'HUB', 100)
            x, y = H(c)
            marcas = []
            if reglas:
                r = min(reglas, key=lambda i: abs(H(i)[0] - x) + abs(H(i)[1] - y))
                for l in self.objs[r]:
                    m = re.match(r'^ S label(\d+) S (\S.*)$', l)
                    if m:
                        k = m.group(1); ps = prop(r, f'pos{k}', 0)
                        lo, hi = prop(r, f'pos_l_{k}', ps), prop(r, f'pos_r_{k}', ps)
                        marcas.append((m.group(2), (min(lo, hi, ps), max(lo, hi, ps)) if lo or hi else (ps, ps)))
            regr, pswr = (lr[2], lr[3]) if lr else ([], [])
            self.cil.append(dict(nombre=self.lab(c) or f'O{c}', clase=clase, centro=centro, ymas=ymas, ymenos=ymenos,
                                 hub=hub, marcas=marcas, regc=regc, regr=regr, pswc=pswc, pswr=pswr,
                                 x=0.0 if clase != 'na' else hub, barrido=(0.0, 0.0), v=0, estado='-' if clase != 'na' else '+',
                                 pc=0.0, pr=0.0, obj=c, valv=v, redc=redc, redr=redr))
        for c in self.cil: c['barrido'] = (c['x'], c['x'])
        clase = {'E_K001': 'rele', 'E_K008': 'temporizador', 'E_K007': 'temporizador', 'E_P010': 'contador',
                 'E_Y001': 'solenoide', 'lampe': 'lampara', 'hupe': 'bocina', 'PSW1': 'presostato'}
        self.tipos_senal = {self.lab(i): clase[typ(i)] for i in self.objs if typ(i) in clase and self.lab(i)}
        self.v0 = v0
        self.rel, self.tim, self.inp, self.t, self.psw = {}, {}, {}, 0.0, {}
        self.log, self.cargas_on = [], {}

    def _linea(self, p0, cil):
        """Desde el puerto p0 del cilindro hasta la valvula, cruzando T y reguladores.
        -> (valvula, su puerto, [(nivel %, estrangula_lo_que_sale_del_cilindro)], [(etiqueta, bar)]) o None"""
        regs, psw, vistos, p = [], [], set(), p0
        self._ult_vistos = vistos                          # redes que recorre (para colorear los tubos con presion)
        while True:
            n = self.pf(p)
            if n in vistos: return None
            vistos.add(n); sig = valv = None
            for q in self.pmiembros.get(n, []):
                o = self.owner[q]; t = self.typ(o)
                if o == cil or q == p: continue
                if t in ('WV_5', 'WV_3'): valv = valv or (o, q)
                elif t == 'PSW1':
                    psw.append((self.lab(o), float(next((l.split()[-1] for l in self.objs[o] if l.startswith(' S P_SOLL F ')), 3))))
                elif t == 'DRSV2_pneu' and sig is None:
                    g = self.gates[o]
                    nivel = float(next((l.split()[-1] for l in self.objs[o] if l.startswith(' S LEVEL F ')), 100))
                    regs.append((nivel, q == g[ctgen.REG_ESTRANGULA])); sig = g[1] if q == g[0] else g[0]
            if valv: return valv + (regs, psw)
            if sig is None: return None
            p = sig

    def _accionado(self, t, l):
        if t in MAN_T or (ETIQUETA_MANUAL and l in self.manual): return self.inp.get(l, False)
        if self.rel.get(l): return True
        if l in self.tim: return self.tim[l]['out']
        if l in self.cnt: return self.cnt[l]['n'] >= self.preset.get(l, 1)
        if l in self.psw: return self.psw[l]
        for c in self.cil:
            tol = max(1.0, 0.02 * c['hub']); lo, hi = c['barrido']
            for m, (a, b) in c['marcas']:
                if l and l == m and lo - tol <= b and a <= hi + tol: return True
        return False

    def _resolver(self):
        for _ in range(60):
            edges = {}
            for i, t, l, a, b, na in self.contactos:
                if self._accionado(t, l) == na:
                    edges.setdefault(a, []).append(b); edges.setdefault(b, []).append(a)
            def bfs(start):
                seen, st = set(start), list(start)
                while st:
                    n = st.pop()
                    for m in edges.get(n, []):
                        if m not in seen: seen.add(m); st.append(m)
                return seen
            plc = [ns[k] for _, tg, ns in self.dde_in for k in range(len(ns)) if (tg, k) in self.bits_out]
            viva, masa = bfs(self.fuentes + plc), bfs(self.masas)
            if viva & masa: raise RuntimeError(f't={self.t:.1f}s: cortocircuito')
            on = {}
            for i, t, l, a, b in self.cargas:
                on[(t, l)] = on.get((t, l), False) or (a in viva and b in masa) or (b in viva and a in masa)
            rel = {l: v for (t, l), v in on.items() if t == 'E_K001'}
            if rel == {k: self.rel.get(k, False) for k in rel}:
                self.viva, self.on = viva, on               # para dibujar: nodos con tension y cargas encendidas
                return on
            self.rel.update(rel)
        raise RuntimeError(f't={self.t:.1f}s: los reles oscilan')

    def _factor(self, c, d):
        """Estrangulamiento (0..1) del movimiento d (+1 sale, -1 entra) por los reguladores de sus tubos."""
        sale_capa = d < 0                       # al entrar, el aire sale por la capa (lado del embolo)
        nv = [n for n, out in c['regc'] if out == sale_capa] + [n for n, out in c['regr'] if out != sale_capa]
        return max(0.02, min(nv + [100.0]) / 100)

    def run(self, t_fin, eventos=(), dt=0.05, registrar=False):
        """Avanza hasta t_fin. Con registrar=True guarda en self.hist (t, posiciones 0..1, senales encendidas)."""
        ev = sorted(eventos)
        if registrar and not hasattr(self, 'hist'): self.hist = []
        while self.t < t_fin:
            while ev and ev[0][0] <= self.t:
                _, l, v = ev.pop(0); self.inp[l] = v
            on = self._resolver()
            if self.plc:                                   # un barrido del PLC con lo que leen los FluidSIM Out
                self.bits_in = {(tg, k): n in self.viva for _, tg, ns in self.dde_out for k, n in enumerate(ns)}
                salidas = self.plc(self.bits_in, dt)
                if salidas != self.bits_out:
                    self.bits_out = salidas; on = self._resolver()
            for (t, l), v in on.items():
                if t in ('E_K008', 'E_K007'):
                    # a la desconexion: si nunca se energizo, arranca en reposo (contacto abierto)
                    T = self.tim.setdefault(l, dict(acc=float('inf') if t == 'E_K007' else 0.0, out=False))
                    if t == 'E_K008':
                        T['acc'] = T['acc'] + dt if v else 0.0; T['out'] = v and T['acc'] >= self.delay.get(l, 0)
                    else:
                        T['acc'] = 0.0 if v else T['acc'] + dt; T['out'] = v or T['acc'] < self.delay.get(l, 0)
                if t in ('CNT', 'RST'):
                    C = self.cnt.setdefault(l, dict(n=0, prev=False))
                    if t == 'RST' and v: C['n'] = 0
                    if t == 'CNT':
                        if v and not C['prev'] and not on.get(('RST', l)): C['n'] += 1
                        C['prev'] = v
                if t in ('lampe', 'hupe', 'E_K001') and self.cargas_on.get(l) != v:
                    self.cargas_on[l] = v; self.log.append((round(self.t, 2), f'{l}={"ON" if v else "off"}'))
            y = {l for (t, l), v in on.items() if t == 'E_Y001' and v}
            for c in self.cil:
                p, m, cl = c['ymas'] in y, c['ymenos'] in y, c['clase']
                if cl == 'bi': c['estado'] = '+' if p and not m else '-' if m and not p else c['estado']
                elif cl in ('mono', 'nc'): c['estado'] = '+' if p else '-'
                elif cl == 'na': c['estado'] = '-' if p else '+'
                else: c['estado'] = '+' if p and not m else '-' if m and not p else 'c'
                if c['estado'] == 'c':
                    d, f = (1, 0.3) if c['centro'] == 'presion' else (0, 0)
                else:
                    d = 1 if c['estado'] == '+' else -1; f = 1.0
                x0, hub = c['x'], c['hub']
                if (d > 0 and x0 >= hub) or (d < 0 and x0 <= 0): d = 0
                if d != c['v'] and d != 0:
                    self.log.append((round(self.t, 2), c['nombre'] + ('+' if d > 0 else '-')))
                c['v'] = d
                x1 = min(hub, max(0.0, x0 + d * self.v0 * f * self._factor(c, d) * dt))
                c['x'], c['barrido'] = x1, (min(x0, x1), max(x0, x1))
                # presion en las camaras (capa: la que hace salir; anular: la que hace entrar)
                P, tol = self.p_red, max(1.0, 0.02 * hub)
                pm = P if self._factor(c, d or 1) < 1 else P_MOV    # con el escape estrangulado la camara que empuja sube
                if c['estado'] == '+': c['pc'], c['pr'] = (P if x1 >= hub - tol else pm), 0.0
                elif c['estado'] == '-': c['pc'], c['pr'] = 0.0, (P if x1 <= tol else pm)
                elif c['centro'] == 'presion': c['pc'] = c['pr'] = P
                elif c['centro'] == 'escape': c['pc'] = c['pr'] = 0.0
                for (l, ps), pr in [(s, c['pc']) for s in c['pswc']] + [(s, c['pr']) for s in c['pswr']]:
                    self.psw[l] = pr >= ps
            if registrar:
                sen = {l for l, v in self.rel.items() if v} | {l for l, T in self.tim.items() if T['out']}
                sen |= {l for l, C in self.cnt.items() if C['n'] >= self.preset.get(l, 1)} | y
                sen |= {l for (t, l), v in on.items() if v and t in ('lampe', 'hupe')} | {l for l, v in self.psw.items() if v}
                self.hist.append((round(self.t, 3), {c['nombre']: c['x'] / c['hub'] for c in self.cil}, frozenset(sen)))
            self.t += dt
        return self

    def secuencia(self, ventana=0.075):
        """Movimientos agrupados (los que arrancan a la vez van juntos: 'B+ C+')."""
        mov = [(t, e) for t, e in self.log if e[-1] in '+-']
        out = []
        for t, e in mov:
            if out and t - out[-1][0] <= ventana: out[-1][1].append(e)
            else: out.append((t, [e]))
        return [' '.join(sorted(g)) for _, g in out]


def _uf():
    par = {}
    def find(a):
        while par.get(a, a) != a: a = par[a]
        return a
    def union(a, b): par[find(a)] = find(b)
    return find, union
