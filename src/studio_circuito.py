"""Pestana Circuito de PITXIN Studio: dibuja el .ct compilado (neumatica y escalera) y lo simula en vivo.

Cilindros, valvulas y reguladores se dibujan con los trazos que el propio .ct guarda (bloques SYM); contactos,
pulsadores, bobinas, temporizadores, contadores, lamparas y fuentes, con simbolos propios. Los cables siguen el
trazado guardado en el archivo. La simulacion usa ctsim paso a paso: pulsadores e interruptores se accionan con el
raton (en el dibujo o en la barra), los cilindros se mueven, las bobinas activas se pintan de amarillo, los cables con
tension de rojo y los tubos con presion de azul.

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import math, re
import tkinter as tk
from tkinter import ttk
import ctgen, ctlz, ctsim, plcsim

U = 1024.0
PUERTOS = {'EConnection', 'PConnection', 'UEConnection', 'UMConnection'}
PULSADORES = {'E_S011', 'E_S012', 'E_S013'}             # accionados mientras se mantienen pulsados
INTERRUPTORES = {'E_S031', 'E_S032', 'E_S033'}          # enclavados: cada clic cambia su estado
CONMUTADOS = {'E_S003', 'E_S013', 'E_S033'}
CONTACTOS = {'E_S001', 'E_S002', 'E_S011', 'E_S012', 'E_S031', 'E_S032'}
BOBINAS = {'E_K001', 'E_K008', 'E_K007', 'E_Y001'}
SENSORES = {'E_B001', 'E_B002', 'E_B008'}
COL = dict(linea='#262626', tension='#e0301e', tubo='#5d6f85', presion='#1565e0', cuerpo='#ffffff', activa='#ffd23f',
           tiempo='#ffb347', etiqueta='#1f4fd6', sensor='#c62828', mando='#eef3fb', mando_on='#ffab91', gris='#9a9a9a',
           cil='#f3f6fa', vastago='#7b8794', nombre='#b00020')
VELOCIDADES = ('0,25x', '0,5x', '1x', '2x', '4x')
DT = 0.05                                               # paso del simulador (s)
MARGEN, SEPARA = 14, 36                                 # px de pantalla / px del .ct entre bloques


# ---------------------------------------------------------------- lectura del .ct
class Modelo:
    """Lo necesario para dibujar un .ct: caja de cada objeto, propiedades, puertos, trazos SYM y cables."""

    def __init__(self, ruta):
        texto = ctlz.read(ruta)
        self.objs, self.gates, self.cons = ctgen.parse(texto)
        self.sym = ctgen.syms(texto)
        self.duenio = {p: c for c, ps in self.gates.items() for p in ps}
        self.caja, self.rutas, pos = {}, {}, -1
        for l in texto.split('\n'):
            if l.startswith('0 0 0 #'): break
            if ctgen.HDR.match(l):
                pos += 1; v = [int(x) for x in l.split()[2:9]]
                self.caja[pos] = tuple(x / U for x in v[:4]) + (v[4], v[5] / U)
            elif l.startswith('L ') and pos >= 0:
                v = [int(x) for x in l.split()[1:5]]; cx, cy = self.centro(pos)
                self.rutas.setdefault(pos, []).append(((cx + (v[0] - 5120) / U, cy + (v[1] - 5120) / U),
                                                       (cx + (v[2] + 5120) / U, cy + (v[3] + 5120) / U)))

    def tipo(self, i):
        return self.objs[i][0].split()[0]

    def centro(self, i):
        x1, y1, x2, y2 = self.caja[i][:4]
        return ((x1 + x2) / 2, (y1 + y2) / 2)

    def prop(self, i, k, d=''):
        for l in self.objs[i][1:]:
            p = l.split(' ', 4)
            if len(p) >= 4 and p[1] in ('S', 'F') and p[2] == k: return p[4] if len(p) > 4 else ''
        return d

    def num(self, i, k, d=0.0):
        try: return float(self.prop(i, k, d))
        except ValueError: return d

    def etiqueta(self, i):
        return self.prop(i, 'label')

    def puertos(self, i, tipo=None):
        return [p for p in self.gates.get(i, []) if tipo is None or self.tipo(p) == tipo]

    def cable(self, a, b):
        """Tramos de un cable: el trazado guardado en el .ct o, si no lo hay, una L entre los dos puertos."""
        r = self.rutas.get(min(a, b))
        if r: return [s for s in r if s[0] != s[1]]
        p, q = self.centro(a), self.centro(b)
        if p[0] == q[0] or p[1] == q[1]: return [(p, q)]
        return [(p, (p[0], q[1])), ((p[0], q[1]), q)]

    def bloques(self):
        """Partes del dibujo separadas en vertical (la neumatica y cada bloque de la escalera): se unen los objetos
        conectados por cables y luego los grupos que quedan a menos de SEPARA px. -> [(objetos, (x1, y1, x2, y2))]"""
        comps = [i for i in self.objs if self.tipo(i) not in PUERTOS and self.tipo(i) != 'DIAGRAM']
        par = {i: i for i in comps}
        def raiz(i):
            while par[i] != i: par[i] = par[par[i]]; i = par[i]
            return i
        for _, a, b in self.cons:
            ca, cb = self.duenio.get(a), self.duenio.get(b)
            if ca in par and cb in par: par[raiz(ca)] = raiz(cb)
        grupos = {}
        for i in comps: grupos.setdefault(raiz(i), []).append(i)
        cajas = []
        for ids in grupos.values():
            pts = [(x, y) for i in ids for x, y in (self.caja[i][:2], self.caja[i][2:4])]
            miembros = set(ids)
            for _, a, b in self.cons:
                if self.duenio.get(a) in miembros: pts += [p for s in self.cable(a, b) for p in s]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            cajas.append([ids, [min(xs), min(ys), max(xs), max(ys)]])
        cajas.sort(key=lambda g: g[1][1])
        out = []
        for ids, c in cajas:
            if out and c[1] - out[-1][1][3] < SEPARA:
                o = out[-1]; o[0] += ids
                o[1] = [min(o[1][0], c[0]), min(o[1][1], c[1]), max(o[1][2], c[2]), max(o[1][3], c[3])]
            else:
                out.append([list(ids), list(c)])
        return [(ids, tuple(c)) for ids, c in out]


# ---------------------------------------------------------------- vista
class Circuito(ttk.Frame):
    def __init__(self, master, f):
        super().__init__(master)
        self.f, self.m, self.sim, self.ct = f, None, None, None
        self.z, self.corriendo, self._job, self.columnas = 1.0, False, None, None
        self.soltar, self.t_pulso, self.t_obj, self._en_mando, self.var = {}, {}, 0.0, False, {}
        self._zoom_manual, self._job_ajuste, self._o, self._tags, self.din = False, None, (0, 0), (), None
        barra = ttk.Frame(self, padding=(6, 3)); barra.pack(fill='x')
        self.b_play = ttk.Button(barra, text='▶  Simular en vivo', command=self.alternar, width=18)
        self.b_play.pack(side='left', padx=2)
        ttk.Button(barra, text='⟲  Reiniciar', command=self.reiniciar).pack(side='left', padx=2)
        ttk.Label(barra, text='Velocidad').pack(side='left', padx=(10, 3))
        self.vel = ttk.Combobox(barra, width=6, state='readonly', values=VELOCIDADES); self.vel.set('1x')
        self.vel.pack(side='left')
        self.reloj = ttk.Label(barra, text='t = 0,0 s', width=10); self.reloj.pack(side='left', padx=8)
        # mando: los reles del .ct, o el PLC emulado (ladder) mandando el circuito OPC por FluidSIM Out / In
        ttk.Label(barra, text='Mando').pack(side='left', padx=(4, 3))
        self.modo = ttk.Combobox(barra, width=13, state='disabled', values=('relés', 'PLC (ladder)'))
        self.modo.set('relés'); self.modo.pack(side='left')
        self.modo.bind('<<ComboboxSelected>>', lambda e: self._cambiar_mando())
        self.ct_reles = self.ct_plc = self.datos_plc = self.plc = self.lad = None
        ttk.Separator(barra, orient='vertical').pack(side='left', fill='y', padx=6)
        self.mandos = ttk.Frame(barra); self.mandos.pack(side='left')
        ttk.Button(barra, text='Ajustar', width=8, command=lambda: self.ajustar_zoom(True)).pack(side='right', padx=2)
        ttk.Button(barra, text='+', width=3, command=lambda: self.zoom(1.25)).pack(side='right', padx=1)
        ttk.Button(barra, text='−', width=3, command=lambda: self.zoom(0.8)).pack(side='right', padx=1)
        self.div = ttk.PanedWindow(self, orient='horizontal'); self.div.pack(fill='both', expand=True)
        cuerpo = ttk.Frame(self.div); self.div.add(cuerpo, weight=3)   # a la derecha, el ladder en modo PLC
        self.c = tk.Canvas(cuerpo, bg='#ffffff', highlightthickness=0)
        ys = ttk.Scrollbar(cuerpo, orient='vertical', command=self.c.yview)
        xs = ttk.Scrollbar(cuerpo, orient='horizontal', command=self.c.xview)
        self.c.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.c.grid(row=0, column=0, sticky='nsew'); ys.grid(row=0, column=1, sticky='ns'); xs.grid(row=1, column=0, sticky='ew')
        cuerpo.rowconfigure(0, weight=1); cuerpo.columnconfigure(0, weight=1)
        pie = ttk.Frame(self, padding=(8, 2)); pie.pack(fill='x')
        self.pie = ttk.Label(pie, anchor='w', foreground='#555555'); self.pie.pack(side='left', fill='x', expand=True)
        ley = ttk.Frame(pie); ley.pack(side='right')       # leyenda de colores
        for color, t in ((COL['tension'], 'con tensión'), (COL['presion'], 'con presión'), (COL['activa'], 'bobina activa'),
                         (COL['tiempo'], 'temporizando'), ('#16a34a', 'conduce (ladder)')):
            tk.Label(ley, text='■', fg=color, font=self.f['b']).pack(side='left')
            ttk.Label(ley, text=t, foreground='#555555').pack(side='left', padx=(1, 10))
        c = self.c
        c.bind('<MouseWheel>', lambda e: c.yview_scroll(-int(e.delta / 120), 'units'))
        c.bind('<Shift-MouseWheel>', lambda e: c.xview_scroll(-int(e.delta / 120), 'units'))
        c.bind('<Control-MouseWheel>', lambda e: self.zoom(1.15 if e.delta > 0 else 1 / 1.15))
        for b in ('<ButtonPress-1>', '<ButtonPress-2>', '<ButtonPress-3>'):
            c.bind(b, self._arrastre_ini)
        for b in ('<B1-Motion>', '<B2-Motion>', '<B3-Motion>'):
            c.bind(b, self._arrastre)
        c.tag_bind('mando', '<ButtonPress-1>', lambda e: self._clic_mando(True))
        c.tag_bind('mando', '<ButtonRelease-1>', lambda e: self._clic_mando(False))
        c.tag_bind('mando', '<Enter>', lambda e: c.configure(cursor='hand2'))
        c.tag_bind('mando', '<Leave>', lambda e: c.configure(cursor=''))
        c.bind('<Configure>', lambda e: self._redimensionado())
        self.mensaje('Compila (F5) para ver aquí el circuito: la neumática y la escalera, y simularlo en vivo.')

    # ---- carga y disposicion
    def mensaje(self, txt):
        self.c.delete('all')
        self.c.create_text(24, 24, anchor='nw', text=txt, fill='#777777', font=self.f['n'], width=900)
        self.pie.configure(text='')

    def cargar(self, ct):
        """Lee el .ct compilado (con reles) y prepara la simulacion; en modo PLC carga el circuito OPC."""
        self.ct_reles = ct
        self._cargar(self.ct_plc if self.en_plc() and self.ct_plc else ct)

    def preparar_plc(self, ct_plc, datos):
        """Circuito OPC (FluidSIM Out / In en vez de reles) y programa del PLC (studio_plc.analizar) para el modo PLC."""
        self.ct_plc, self.datos_plc = ct_plc, datos
        ok = bool(ct_plc and datos and datos.get('opc'))
        self.modo.configure(state='readonly' if ok else 'disabled')
        if not ok: self.modo.set('relés'); self._mostrar_ladder(False)

    def en_plc(self):
        return self.modo.get().startswith('PLC')

    def _cambiar_mando(self):
        self._mostrar_ladder(self.en_plc())
        ct = self.ct_plc if self.en_plc() else self.ct_reles
        if ct: self._cargar(ct)

    def _mostrar_ladder(self, si):
        import studio_plc as VP
        if si and not self.lad:
            self.lad = VP.Ladder(self.div, self.f, cabecera=False, compacto=True)
            self.lad.al_elegir = getattr(self, 'al_elegir_rung', None)
        if not self.lad: return
        dentro = str(self.lad) in self.div.panes()
        if si and not dentro: self.div.add(self.lad, weight=2)
        elif not si and dentro: self.div.forget(self.lad)

    def _cargar(self, ct):
        self.detener()
        try:
            self.m, self.ct = Modelo(ct), ct
            self._nueva_sim()
        except Exception as e:                            # noqa: BLE001 - se muestra en la pestana
            self.m = self.sim = None; self.mensaje(f'No pude leer el circuito {ct}:\n{e}'); return
        self.bloq = self.m.bloques()
        self._crear_mandos()
        self.columnas = None
        self.ajustar_zoom(True)
        if self.en_plc() and self.lad: self.lad.mostrar(self.datos_plc, 'opc', self.plc)

    def _nueva_sim(self):
        self.sim = ctsim.Sim(self.ct)
        self.plc = None
        if self.en_plc() and self.datos_plc and self.datos_plc.get('opc'):
            pq = self.datos_plc['opc']                    # el PLC emulado barre el ladder y manda FluidSIM In
            self.plc = plcsim.PLC(pq['plc']); plcsim.acoplar(self.sim, self.plc, pq['a_in'], pq['a_out'])
        self.sim.run(DT)                                  # un paso: resuelve el estado de reposo
        self.t_obj, self.soltar, self.t_pulso = self.sim.t, {}, {}
        for v in self.var.values(): v.set(False)
        if self.lad and self.plc: self.lad.plc = self.plc

    def _redimensionado(self):
        """Al cambiar el tamano del panel se vuelve a encajar el dibujo, salvo que el usuario haya hecho zoom."""
        if not self.m: return
        if self._zoom_manual: self._region(); return
        if self._job_ajuste: self.after_cancel(self._job_ajuste)
        self._job_ajuste = self.after(150, lambda: self.ajustar_zoom(True))

    def _disponer(self, cols):
        """Coloca los bloques en filas de `cols` bloques -> ({objeto: desplazamiento}, ancho, alto) en px del .ct."""
        desp, x, y, alto_fila, ancho = {}, 0.0, 0.0, 0.0, 0.0
        for k, (ids, (x1, y1, x2, y2)) in enumerate(self.bloq):
            x1, y1 = x1 - 22, y1 - 6                          # sitio para las etiquetas de la izquierda
            if k and k % cols == 0: x, y, alto_fila = 0.0, y + alto_fila + SEPARA, 0.0
            for i in ids: desp[i] = (x - x1, y - y1)
            x += x2 - x1 + SEPARA * 1.2; alto_fila = max(alto_fila, y2 - y1); ancho = max(ancho, x - SEPARA * 1.2)
        return desp, ancho, y + alto_fila

    def ajustar_zoom(self, elegir=False):
        """Escala para que todo quepa; con varios bloques elige cuantos van por fila (lo que deje la letra mas grande)."""
        if not self.m: return
        self._job_ajuste = None
        if elegir: self._zoom_manual = False
        W, H = self.c.winfo_width(), self.c.winfo_height()
        if W < 60 or H < 60: W, H = 1100, 500
        mejor = None
        for cols in (range(1, len(self.bloq) + 1) if elegir or not self.columnas else [self.columnas]):
            _, w, h = self._disponer(cols)
            z = min((W - 2 * MARGEN) / max(w, 1), (H - 2 * MARGEN) / max(h, 1))
            if mejor is None or z > mejor[0] * 1.02: mejor = (z, cols)
        self.columnas = mejor[1]
        self.z = min(2.5, max(0.3, mejor[0]))
        self.dibujar()

    def zoom(self, k):
        if not self.m: return
        self.z = min(4.0, max(0.2, self.z * k)); self._zoom_manual = True; self.dibujar()

    # ---- primitivas en coordenadas del .ct (px) desplazadas al bloque del objeto
    def p(self, x, y):
        cx, cy = getattr(self, '_c', (0, 0))               # el sobrante del panel, repartido a los dos lados
        return ((x + self._o[0]) * self.z + MARGEN + cx, (y + self._o[1]) * self.z + MARGEN + cy)

    def g(self, px):
        return max(1.0, px * self.z)

    def fuente(self, px=8.5, negrita=False):
        return ('Segoe UI', -max(7, round(px * self.z)), 'bold' if negrita else 'normal')

    def _kw(self, kw):
        kw['tags'] = tuple(kw.get('tags', ())) + self._tags     # cada trazo lleva la marca de su objeto
        return kw

    def linea(self, pts, color=None, ancho=1.2, **kw):
        return self.c.create_line(*[v for x, y in pts for v in self.p(x, y)], fill=color or COL['linea'],
                                  width=self.g(ancho), capstyle='round', joinstyle='round', **self._kw(kw))

    def rect(self, x1, y1, x2, y2, relleno='', borde=None, ancho=1.2, **kw):
        return self.c.create_rectangle(*self.p(x1, y1), *self.p(x2, y2), fill=relleno, outline=borde or COL['linea'],
                                       width=self.g(ancho), **self._kw(kw))

    def ovalo(self, cx, cy, r, relleno='', borde=None, ancho=1.2, **kw):
        return self.c.create_oval(*self.p(cx - r, cy - r), *self.p(cx + r, cy + r), fill=relleno,
                                  outline=borde or COL['linea'], width=self.g(ancho), **self._kw(kw))

    def texto(self, x, y, s, px=8.5, negrita=False, color=None, **kw):
        return self.c.create_text(*self.p(x, y), text=s, font=self.fuente(px, negrita), fill=color or COL['etiqueta'],
                                  **self._kw(kw))

    def poligono(self, pts, relleno, borde=None, **kw):
        return self.c.create_polygon(*[v for x, y in pts for v in self.p(x, y)], fill=relleno, outline=borde or relleno,
                                     width=self.g(1), **self._kw(kw))

    # ---- dibujo completo
    def dibujar(self):
        c, m = self.c, self.m
        c.delete('all')
        if not m: return
        self.desp, w, h = self._disponer(self.columnas or 1)
        W, H = c.winfo_width(), c.winfo_height()           # centrado: dibujo simetrico en el panel
        self._c = (max(0.0, (W - 2 * MARGEN - w * self.z) / 2), max(0.0, (H - 2 * MARGEN - h * self.z) / 2)) \
            if W > 60 and H > 60 else (0.0, 0.0)
        self.din = dict(cables=[], contactos=[], cargas=[], cil={}, valv={}, marcas=[], mandos={}, textos=[], dde=[])
        self.red_aire = {self.sim.pf(p) for i in m.objs if m.tipo(i) == 'PPE1' for p in m.gates.get(i, [])}
        self._tags = ()
        for k, a, b in m.cons:                            # cables debajo de los simbolos
            self._o = self.desp.get(m.duenio.get(a), (0, 0))
            electrico = k == 'ELine'
            ids = [self.linea([s[0], s[1]], COL['linea'] if electrico else COL['tubo'], 1.2 if electrico else 1.4)
                   for s in m.cable(a, b)]
            nodo = self.sim.node(a) if electrico else self.sim.pf(a)
            self.din['cables'].append(dict(ids=ids, electrico=electrico, nodo=nodo, est=None))
        for i in m.objs:
            t = m.tipo(i)
            if t in PUERTOS or t == 'DIAGRAM' or i not in self.desp: continue
            self._o, self._tags = self.desp[i], (f'o{i}',)
            try: self._componente(i, t)
            except Exception:                              # noqa: BLE001 - un simbolo raro no tumba la vista
                x1, y1, x2, y2 = m.caja[i][:4]
                self.rect(x1, y1, x2, y2, borde=COL['gris'], dash=(2, 2))
            if t in PULSADORES | INTERRUPTORES:            # todo el simbolo responde al raton
                c.addtag_withtag('mando', f'o{i}'); c.addtag_withtag(f'man{i}', f'o{i}')
        self._tags = ()
        self.actualizar(True)
        self._region()

    def _region(self):
        """Region de desplazamiento >= ventana: si fuera menor, Tk no frena el desplazamiento (Shift+rueda, touchpad o
        la barra) y el dibujo se iria hacia un lado sin limite."""
        c = self.c; b = c.bbox('all')
        if not b: return
        W, H = c.winfo_width(), c.winfo_height()
        c.configure(scrollregion=(0, 0, max(b[2] + MARGEN, W, 10), max(b[3] + MARGEN, H, 10)))
        if b[2] + MARGEN <= W: c.xview_moveto(0)
        if b[3] + MARGEN <= H: c.yview_moveto(0)

    def _componente(self, i, t):
        if t == 'CylDGPPAB': self._cilindro(i)
        elif t in ('WV_5', 'WV_3'): self._valvula(i)
        elif t == 'R_SCHALT': self._regla(i)
        elif t == 'PPE1': self._fuente_aire(i)
        elif t in ('ETriconnection', 'PTriconnection'):
            cx, cy = self.m.centro(i)
            self.ovalo(cx, cy, 2.2, relleno=COL['linea'] if t[0] == 'E' else COL['tubo'], borde='')
        elif t in CONMUTADOS: self._conmutado(i, t)
        elif t in CONTACTOS: self._contacto(i, t)
        elif t in BOBINAS: self._bobina(i, t)
        elif t == 'E_P010': self._contador(i)
        elif t in SENSORES: self._sensor(i, t)
        elif t == 'lampe': self._lampara(i)
        elif t == 'hupe': self._bocina(i)
        elif t in ('pol1', 'pol2'): self._polo(i, t)
        elif t == 'PSW1': self._presostato(i)
        elif t == 'text': self._texto_libre(i)
        elif t in ('DDEOutput', 'DDEInput'): self._dde(i, t)
        elif self.m.prop(i, 'dxf_prim_list'): self._sym(i)
        else:
            x1, y1, x2, y2 = self.m.caja[i][:4]
            self.rect(x1, y1, x2, y2, borde=COL['gris'], dash=(2, 2))

    # ---- trazos guardados en el .ct (cilindros, valvulas, reguladores)
    def _sym(self, i, dx=0.0, tag=None, clave='dxf_prim_list'):
        m = self.m; x1, y1, x2, y2, rot = m.caja[i][:5]
        k = m.prop(i, clave)
        if not k.strip().lstrip('-').isdigit(): return
        gira = rot == 180
        T = (lambda x, y: (x2 - x - dx, y2 - y)) if gira else (lambda x, y: (x1 + x + dx, y1 + y))
        kw = dict(tags=(tag,)) if tag else {}
        for l in m.sym.get(int(k), []):
            v = l.split()
            if not v: continue
            n = [int(a) / U for a in v[1:]]
            if v[0] == '1' and len(n) >= 4: self.linea([T(n[0], n[1]), T(n[2], n[3])], ancho=1.1, **kw)
            elif v[0] == '5' and len(n) >= 8: self.poligono([T(n[j], n[j + 1]) for j in range(0, 8, 2)], COL['linea'], **kw)
            elif v[0] == '3' and len(n) >= 3: self.ovalo(*T(n[0], n[1]), n[2], ancho=1.1, **kw)
            elif v[0] == '6' and len(n) >= 3: self.ovalo(*T(n[0], n[1]), max(n[2], 1.2), relleno=COL['linea'], borde='', **kw)
            elif v[0] == '4' and len(n) >= 5:
                cx, cy = T(n[0], n[1]); r = n[2]
                a1, a2 = int(v[4]) / 1000.0, int(v[5]) / 1000.0
                if gira: a1, a2 = a1 + 180, a2 + 180
                self.c.create_arc(*self.p(cx - r, cy - r), *self.p(cx + r, cy + r), start=a1, extent=(a2 - a1) % 360,
                                  style='arc', outline=COL['linea'], width=self.g(1.1), **kw)

    def _cilindro(self, i):
        m = self.m; x1, y1 = m.caja[i][:2]
        if m.sym.get(int(m.prop(i, 'dxf_prim_list') or -1)): self._sym(i)
        else: self.rect(x1, y1, x1 + 56, y1 + 24)
        simple = len(m.puertos(i, 'PConnection')) == 1
        d = dict(x1=x1, y1=y1, o=self._o, frac=None, simple=simple)
        d['vastago'] = self.rect(x1 + 10, y1 + 10, x1 + 80, y1 + 14, relleno=COL['vastago'], borde=COL['linea'], ancho=1)
        d['piston'] = self.rect(x1 + 7, y1 + 1.5, x1 + 10, y1 + 22.5, relleno=COL['linea'], borde=COL['linea'], ancho=1)
        d['muelle'] = self.linea([(x1, y1), (x1, y1)], ancho=1) if simple else None
        self.texto(x1 - 5, y1 + 12, m.etiqueta(i), px=12, negrita=True, color=COL['nombre'], anchor='e')
        self.din['cil'][i] = d

    def _valvula(self, i):
        m = self.m; x1, y1, x2, y2 = m.caja[i][:4]
        tag = f'valv{i}'
        self._sym(i, tag=tag)
        for p in m.puertos(i, 'PConnection'):              # tomas de trabajo, presion y escape (no se mueven)
            px, py = m.centro(p)
            if abs(py - y1) < 1.5: self.conductor([(px, py), (px, py + 6)], p, False, 1.4)
            elif abs(py - y2) < 1.5:
                self.conductor([(px, py), (px, py - 6)], p, False, 1.4)
                if m.prop(p, 'ex_type') == 'EX3': self.poligono([(px - 3, py + 1), (px + 3, py + 1), (px, py + 5)], '',
                                                                COL['linea'])
        ue = sorted(m.puertos(i, 'UEConnection'), key=lambda p: m.centro(p)[0])
        for p in ue:
            l = m.etiqueta(p)
            if l:
                ux, uy = m.centro(p)
                self.texto(ux - 3, uy - 7, l, px=8.5, negrita=True, anchor='e', tags=(tag,))
        def desplaz(clave):
            pos = m.prop(i, clave)
            try: return float(m.prop(i, 'OFFSET_' + pos.replace('\t', 't')))
            except ValueError: return None
        self.din['valv'][i] = dict(tag=tag, dx=0.0, gira=m.caja[i][4] == 180, guardado=m.caja[i][5],
                                   pos={k: desplaz(k) for k in ('SWITCHED_POS', 'SWITCHED_POS_R', 'POS_RESET')},
                                   izq=m.etiqueta(ue[0]) if ue else '', der=m.etiqueta(ue[1]) if len(ue) > 1 else '',
                                   muelle=m.prop(i, 'SPRING_R') == 'TRUE' or m.prop(i, 'SPRING_L') == 'TRUE',
                                   o=self._o, actual=None)

    def _regla(self, i):
        m = self.m; x1, y1, x2, y2 = m.caja[i][:4]
        cils = [c for c in m.objs if m.tipo(c) == 'CylDGPPAB']
        if not cils: return
        cil = min(cils, key=lambda c: abs(m.caja[c][0] - x1) + abs(m.caja[c][1] - y1))
        cx, hub = m.caja[cil][0], m.num(cil, 'HUB', 100.0) or 100.0
        marcas = []
        for l in m.objs[i]:
            p = l.split(' ', 4)
            if len(p) > 4 and p[2].startswith('label') and p[2][5:].isdigit():
                k = p[2][5:]; pos = m.num(i, f'pos{k}')
                lo, hi = m.num(i, f'pos_l_{k}', pos), m.num(i, f'pos_r_{k}', pos)
                marcas.append((p[4], min(lo, hi, pos), max(lo, hi, pos)))
        if not marcas: return
        X = lambda mm: cx + 8.5 + max(0.0, min(1.0, mm / hub)) * 38
        ym = y2 - 1
        self.linea([(X(0) - 3, ym), (X(hub) + 3, ym)], COL['gris'], 1)
        for l, lo, hi in marcas:
            if hi > lo: self.linea([(X(lo), ym), (X(hi), ym)], COL['sensor'], 2.2)
            self.linea([(X((lo + hi) / 2), ym - 3), (X((lo + hi) / 2), ym + 3)], COL['gris'], 1)
            it = self.texto(X((lo + hi) / 2), ym - 4, l, px=8, negrita=True, color=COL['linea'], anchor='s')
            self.din['marcas'].append(dict(l=l, item=it, est=None))

    def _fuente_aire(self, i):
        m = self.m; x1, y1, x2, y2 = m.caja[i][:4]
        cx, cy, r = (x1 + x2) / 2, (y1 + y2) / 2 + 1, min(x2 - x1, y2 - y1) / 2 - 1.5
        for p in m.puertos(i):
            px, py = m.centro(p); self.conductor([(px, py), (px, cy - r)], p, False, 1.4)
        self.ovalo(cx, cy, r, ancho=1.1)
        self.poligono([(cx, cy - r * 0.55), (cx - r * 0.5, cy + r * 0.35), (cx + r * 0.5, cy + r * 0.35)], '', COL['linea'])

    # ---- simbolos electricos (dibujados alrededor de la linea de sus puertos)
    def _vertical(self, i):
        ps = sorted(self.m.puertos(i), key=lambda p: self.m.centro(p)[1])
        (x, ya), (_, yb) = self.m.centro(ps[0]), self.m.centro(ps[-1])
        self._pa, self._pb = ps[0], ps[-1]
        return x, ya, yb

    def conductor(self, pts, puerto, electrico=True, ancho=1.2):
        """Tramo de un simbolo que se pinta como el cable de su puerto (rojo con tension, azul con presion)."""
        it = self.linea(pts, None if electrico else COL['tubo'], ancho)
        nodo = self.sim.node(puerto) if electrico else self.sim.pf(puerto)
        self.din['cables'].append(dict(ids=[it], electrico=electrico, nodo=nodo, est=None))
        return it

    def _patas(self, x, ya, yb, y1, y2):
        self.conductor([(x, ya), (x, y1)], self._pa); self.conductor([(x, yb), (x, y2)], self._pb)

    def _contacto(self, i, t):
        m = self.m; x, ya, yb = self._vertical(i)
        y1, y2, ym = ya + 9, yb - 9, (ya + yb) / 2
        na = t in ('E_S001', 'E_S011', 'E_S031')
        self._patas(x, ya, yb, y1, y2)
        if not na: self.conductor([(x, y1), (x + 6, y1)], self._pa)
        cuchilla = self.linea([(x, y2), (x, y2)], ancho=1.4)
        nodos = (self.sim.node(self._pa), self.sim.node(self._pb))
        mando = t in PULSADORES | INTERRUPTORES
        if mando:
            fondo = self.rect(x - 16, ya + 4, x + 3, yb - 4, relleno=COL['mando'], borde='')
            self.c.tag_lower(fondo)
            self.linea([(x - 3, ym), (x - 12, ym)], ancho=1, dash=(2, 2))
            self.linea([(x - 12, ym - 4), (x - 12, ym + 4)], ancho=1.4)
            if t in INTERRUPTORES: self.linea([(x - 12, ym - 4), (x - 15, ym - 4), (x - 15, ym - 1)], ancho=1)
            self.din['mandos'][i] = dict(l=m.etiqueta(i), fondo=fondo, t=t, est=None)
        elif m.prop(i, 'SWITCH_TYPE') == '2':               # final de carrera: rodillo
            self.linea([(x - 3, ym), (x - 8, ym)], ancho=1); self.ovalo(x - 10, ym, 2, ancho=1)
        self.texto(x + 8, ym, m.etiqueta(i), anchor='w', negrita=True)
        self.din['contactos'].append(dict(t=t, l=m.etiqueta(i), item=cuchilla, na=na, x=x, y1=y1, y2=y2, o=self._o,
                                          nodos=nodos, est=None))

    def _conmutado(self, i, t):
        m = self.m; g = [m.centro(p) for p in m.puertos(i)]
        if len(g) < 3: return self._contacto(i, 'E_S001')
        com, nc, na = g[0], g[1], g[2]
        hacia = lambda a, b, d: (a[0], a[1] + (d if b[1] > a[1] else -d)) if abs(b[1] - a[1]) > 1 else a
        piv = hacia(com, nc, 9); e_nc, e_na = hacia(nc, com, 9), hacia(na, com, 9)
        self.linea([com, piv]); self.linea([nc, e_nc]); self.linea([na, e_na])
        cuchilla = self.linea([piv, e_nc], ancho=1.4)
        if t in PULSADORES | INTERRUPTORES:
            x0, y0 = min(p[0] for p in g), (min(p[1] for p in g) + max(p[1] for p in g)) / 2
            fondo = self.rect(x0 - 16, y0 - 7, x0 + 2, y0 + 7, relleno=COL['mando'], borde='')
            self.c.tag_lower(fondo)
            self.linea([(x0 - 12, y0 - 4), (x0 - 12, y0 + 4)], ancho=1.4)
            self.din['mandos'][i] = dict(l=m.etiqueta(i), fondo=fondo, t=t, est=None)
        self.texto(max(p[0] for p in g) + 6, (piv[1] + e_na[1]) / 2, m.etiqueta(i), anchor='w', negrita=True)
        self.din['contactos'].append(dict(t=t, l=m.etiqueta(i), item=cuchilla, conm=(piv, e_nc, e_na), o=self._o, est=None))

    def _bobina(self, i, t):
        m = self.m; x, ya, yb = self._vertical(i)
        y1, y2, ym = ya + 9, yb - 9, (ya + yb) / 2
        self._patas(x, ya, yb, y1, y2)
        caja = self.rect(x - 8, y1, x + 8, y2, relleno=COL['cuerpo'])
        if t == 'E_Y001': self.linea([(x - 8, y2), (x + 8, y1)], ancho=1)
        l = m.etiqueta(i); txt = l
        if t in ('E_K008', 'E_K007'):                      # rele temporizado: casilla extra (X = conexion, llena = desconexion)
            self.rect(x - 15, y1, x - 8, y2, relleno=COL['linea'] if t == 'E_K007' else COL['cuerpo'])
            if t == 'E_K008': self.linea([(x - 15, y1), (x - 8, y2)], ancho=1); self.linea([(x - 15, y2), (x - 8, y1)], ancho=1)
            txt = f"{l}  {m.num(i, 'DELAY_TIME') / 10:g} s"
        it = self.texto(x + 11, ym, txt, anchor='w', negrita=True)
        self.din['cargas'].append(dict(clave=(t, l), item=caja, texto=it, t=t, l=l, base=txt, est=None,
                                       retardo=m.num(i, 'DELAY_TIME') / 10))

    def _contador(self, i):
        m = self.m; g = [m.centro(p) for p in m.puertos(i)]
        if len(g) < 4: return self._bobina(i, 'E_K001')
        (xc, ya), (_, yb), (xr, _) = g[0], g[1], g[2]
        y1, y2 = ya + 9, yb - 9
        for p, (px, py) in zip(m.puertos(i), g): self.conductor([(px, py), (px, y1 if py < y1 else y2)], p)
        caja = self.rect(min(xc, xr) - 7, y1, max(xc, xr) + 7, y2, relleno=COL['cuerpo'])
        l = m.etiqueta(i); n = int(m.num(i, 'N', 1))
        cuenta = self.texto((xc + xr) / 2, (y1 + y2) / 2, f'0/{n}', px=7.5, color=COL['linea'])
        self.texto(max(xc, xr) + 10, (ya + yb) / 2, l, anchor='w', negrita=True)
        self.din['cargas'].append(dict(clave=('CNT', l), item=caja, texto=cuenta, t='CNT', l=l, base='', est=None, n=n))

    def _sensor(self, i, t):
        m = self.m; x1, y1, x2, y2 = m.caja[i][:4]
        for p in m.puertos(i):
            px, py = m.centro(p); self.linea([(px, py), (px, min(max(py, y1 + 6), y2 - 6))])
        self.rect(x1 + 1, y1 + 6, x2 - 1, y2 - 6, relleno=COL['cuerpo'])
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        rombo = self.poligono([(cx, cy - 5), (cx + 5, cy), (cx, cy + 5), (cx - 5, cy)], COL['cuerpo'], COL['linea'])
        self.texto(x2 + 4, cy, m.etiqueta(i), anchor='w', negrita=True)
        self.din['contactos'].append(dict(t=t, l=m.etiqueta(i), item=rombo, sensor=True, o=self._o, est=None))

    def _lampara(self, i):
        m = self.m; x, ya, yb = self._vertical(i); ym = (ya + yb) / 2
        self._patas(x, ya, yb, ym - 6, ym + 6)
        bulbo = self.ovalo(x, ym, 6, relleno=COL['cuerpo'])
        k = 6 / math.sqrt(2)
        self.linea([(x - k, ym - k), (x + k, ym + k)], ancho=1); self.linea([(x - k, ym + k), (x + k, ym - k)], ancho=1)
        l = m.etiqueta(i); it = self.texto(x + 9, ym, l, anchor='w', negrita=True)
        self.din['cargas'].append(dict(clave=('lampe', l), item=bulbo, texto=it, t='lampe', l=l, base=l, est=None))

    def _bocina(self, i):
        m = self.m; x, ya, yb = self._vertical(i); ym = (ya + yb) / 2
        self._patas(x, ya, yb, ym - 5, ym + 5)
        cuerpo = self.poligono([(x - 4, ym - 5), (x + 4, ym - 5), (x + 8, ym + 5), (x - 8, ym + 5)], COL['cuerpo'], COL['linea'])
        l = m.etiqueta(i); it = self.texto(x + 11, ym, l, anchor='w', negrita=True)
        self.din['cargas'].append(dict(clave=('hupe', l), item=cuerpo, texto=it, t='hupe', l=l, base=l, est=None))

    def _polo(self, i, t):
        for p in self.m.puertos(i):
            px, py = self.m.centro(p)
            self.ovalo(px, py, 2.4, relleno=COL['cuerpo'], ancho=1.2)
            self.texto(px - 5, py, '+24 V' if t == 'pol2' else '0 V', px=8.5, negrita=True,
                       color=COL['tension'] if t == 'pol2' else COL['linea'], anchor='e')

    def _presostato(self, i):
        m = self.m; x1, y1, x2, y2 = m.caja[i][:4]
        for p in m.puertos(i):
            px, py = m.centro(p); self.linea([(px, py), (min(max(px, x1 + 8), x2 - 2), py)], ancho=1.1)
        self.rect(x1 + 8, y1 + 2, x2 - 2, y2 - 2, relleno=COL['cuerpo'])
        cy = (y1 + y2) / 2
        self.texto((x1 + x2) / 2 + 3, cy, f"{m.etiqueta(i)}  {m.num(i, 'P_SOLL', 3):g} bar", px=7.5, color=COL['linea'])

    def _dde(self, i, t):
        """Bloque FluidSIM Out (puertos arriba: lo que lee el PLC) o FluidSIM In (puertos abajo: lo que manda el PLC),
        como lo dibuja FluidSIM; cada bit se pinta de rojo cuando vale 1."""
        m = self.m; x1, y1, x2, y2 = m.caja[i][:4]
        sale = t == 'DDEOutput'
        tag = re.sub(r'^\[[^\]]*\]', '', m.prop(i, 'OPC_ITEM'))
        cy0, cy1 = (y1 + 19, y1 + 34) if sale else (y2 - 34, y2 - 19)
        self.rect(x1, y1 + 19 if sale else y1, x2, y2 if sale else y2 - 19, relleno=COL['cuerpo'])
        for k, p in enumerate(m.gates.get(i, [])):
            px, py = m.centro(p)
            self.linea([(px, py), (px, cy0 if sale else cy1)])
            it = self.rect(px - 8, cy0, px + 8, cy1, relleno=COL['cuerpo'])
            self.texto(px, (cy0 + cy1) / 2, str(k), px=7.5, color=COL['linea'])
            self.din['dde'].append(dict(item=it, sale=sale, tag=tag, k=k, est=None))
        yt = y1 + 44 if sale else y1 + 10
        self.texto((x1 + x2) / 2, yt, m.prop(i, 'OPC_SERVER') or 'OPC', px=6.5, color=COL['linea'])
        self.texto((x1 + x2) / 2, yt + 16, 'FluidSIM Out' if sale else 'FluidSIM In', px=13, color=COL['linea'])
        self.texto((x1 + x2) / 2, yt + 31, m.prop(i, 'OPC_ITEM'), px=6.5, color=COL['linea'])

    def _texto_libre(self, i):
        m = self.m; x1, y1 = m.caja[i][:2]
        alto = m.num(i, 'height', 12) or 12
        self.texto(x1, y1, m.prop(i, 'text'), px=alto * 0.75, color=COL['linea'], anchor='nw')

    # ---- estado en vivo
    def actualizar(self, forzar=False):
        """Pinta el estado actual de la simulacion (solo lo que cambio, salvo forzar)."""
        s, c, d = self.sim, self.c, self.din
        if not s or not self.m or not self.din: return
        viva, on = getattr(s, 'viva', set()), getattr(s, 'on', {})
        pres = set(self.red_aire)
        for cc in s.cil:
            if cc['pc'] > 0.5: pres |= cc['redc']
            if cc['pr'] > 0.5: pres |= cc['redr']
        for w in d['cables']:
            e = (w['nodo'] in viva) if w['electrico'] else (w['nodo'] in pres)
            if e != w['est'] or forzar:
                w['est'] = e
                col = (COL['tension'] if e else COL['linea']) if w['electrico'] else (COL['presion'] if e else COL['tubo'])
                for it in w['ids']: c.itemconfigure(it, fill=col, width=self.g((1.8 if e else 1.2) if w['electrico'] else (2.2 if e else 1.4)))
        for k in d['contactos']:
            e = s._accionado(k['t'], k['l'])
            if e != k['est'] or forzar:
                k['est'] = e; self._o = k['o']
                if k.get('sensor'): c.itemconfigure(k['item'], fill=COL['sensor'] if e else COL['cuerpo'])
                elif 'conm' in k:
                    piv, a, b = k['conm']; c.coords(k['item'], *self.p(*piv), *self.p(*(b if e else a)))
                else:
                    x, y1, y2 = k['x'], k['y1'], k['y2']
                    cerrado = e == k['na']
                    fin = ((x, y1) if k['na'] else (x + 7, y1 - 2)) if cerrado else (x - 6, y1 + 1)
                    c.coords(k['item'], *self.p(x, y2), *self.p(*fin))
            if 'nodos' in k:                               # cuchilla cerrada y con tension: roja
                roja = e == k['na'] and any(n in viva for n in k['nodos'])
                if roja != k.get('roja') or forzar:
                    k['roja'] = roja; c.itemconfigure(k['item'], fill=COL['tension'] if roja else COL['linea'])
        for k in d['cargas']:
            t, l = k['t'], k['l']
            if t == 'CNT':
                n = s.cnt.get(l, {}).get('n', 0); e = (n >= k['n'], n)
                if e != k['est'] or forzar:
                    k['est'] = e; c.itemconfigure(k['item'], fill=COL['activa'] if e[0] else COL['cuerpo'])
                    c.itemconfigure(k['texto'], text=f"{n}/{k['n']}")
                continue
            e = bool(on.get(k['clave']))
            txt = k['base']
            if t in ('E_K008', 'E_K007'):
                T = s.tim.get(l)
                if T and 0 < T['acc'] < k['retardo'] and (e if t == 'E_K008' else not e):
                    txt = f"{l}  {T['acc']:.1f}/{k['retardo']:g} s"; e = 'tiempo'
            if (e, txt) != k['est'] or forzar:
                k['est'] = (e, txt)
                rel = COL['tiempo'] if e == 'tiempo' else COL['activa'] if e else COL['cuerpo']
                c.itemconfigure(k['item'], fill=rel)
                c.itemconfigure(k['texto'], text=txt)
        for cc in s.cil:
            dc = d['cil'].get(cc.get('obj'))
            if not dc: continue
            frac = round(cc['x'] / max(cc['hub'], 1e-6), 3)
            if frac == dc['frac'] and not forzar: continue
            dc['frac'] = frac; self._o = dc['o']
            x1, y1 = dc['x1'], dc['y1']; px = x1 + 7 + frac * 38
            c.coords(dc['piston'], *self.p(px, y1 + 1.5), *self.p(px + 3, y1 + 22.5))
            c.coords(dc['vastago'], *self.p(px + 3, y1 + 10), *self.p(px + 73, y1 + 14))
            if dc['muelle']:
                a, b, n = px + 4, x1 + 55, 7
                pts = [(a, y1 + 12)] + [(a + (b - a) * (j + 0.5) / n, y1 + (4 if j % 2 else 20)) for j in range(n)] + [(b, y1 + 12)]
                c.coords(dc['muelle'], *[v for q in pts for v in self.p(*q)])
        ys = {l for (t, l), v in on.items() if t == 'E_Y001' and v}
        for dv in d['valv'].values():
            eL, eR = dv['izq'] in ys, dv['der'] in ys
            pos = 'SWITCHED_POS' if eL and not eR else 'SWITCHED_POS_R' if eR and not eL else \
                  'POS_RESET' if not eL and not eR and dv['muelle'] else dv['actual']
            off = dv['pos'].get(pos) if pos else None
            if off is None: continue
            dv['actual'] = pos
            dx = (off - dv['guardado']) * (-1 if dv['gira'] else 1)
            if dx != dv['dx']:
                c.move(dv['tag'], (dx - dv['dx']) * self.z, 0); dv['dx'] = dx
        for k in d['marcas']:
            e = s._accionado('E_S001', k['l'])
            if e != k['est'] or forzar:
                k['est'] = e; c.itemconfigure(k['item'], fill=COL['sensor'] if e else COL['linea'])
        for i, k in d['mandos'].items():
            e = bool(s.inp.get(k['l']))
            if e != k['est'] or forzar:
                k['est'] = e; c.itemconfigure(k['fondo'], fill=COL['mando_on'] if e else COL['mando'])
        for k in d.get('dde', []):                        # bits de FluidSIM Out (leidos) y FluidSIM In (del PLC)
            e = s.bits_in.get((k['tag'], k['k']), False) if k['sale'] else (k['tag'], k['k']) in s.bits_out
            if e != k['est'] or forzar:
                k['est'] = e; c.itemconfigure(k['item'], fill=COL['tension'] if e else COL['cuerpo'])
        if self.lad and self.plc and str(self.lad) in self.div.panes(): self.lad.refrescar(self.plc)
        self.reloj.configure(text=f"t = {s.t:.1f} s".replace('.', ','))
        sec = s.secuencia()
        self.pie.configure(text=('Secuencia: ' + ' | '.join(sec[-12:]) if sec else
                                 'En reposo: haz clic en un pulsador (en el dibujo o en la barra) para accionarlo.') +
                           (f'      ·  PLC emulado: {self.plc.barridos} barridos' if self.plc else ''))

    # ---- mandos (pulsadores e interruptores)
    def _crear_mandos(self):
        for w in self.mandos.winfo_children(): w.destroy()
        self.var = {}
        vistos = []
        for i in sorted(self.m.objs, key=lambda i: self.m.caja[i][0]):
            t = self.m.tipo(i); l = self.m.etiqueta(i)
            if t in PULSADORES | INTERRUPTORES and l and l not in [x for x, _ in vistos]: vistos.append((l, t))
        if not vistos: return
        ttk.Label(self.mandos, text='Pulsar:').pack(side='left', padx=(0, 4))
        for l, t in vistos:
            if t in PULSADORES:
                b = tk.Button(self.mandos, text=l, width=5, relief='raised', bg='#eef3fb', activebackground='#ffab91')
                b.bind('<ButtonPress-1>', lambda e, l=l, b=b: (b.configure(relief='sunken'), self.pulsar(l, True)))
                b.bind('<ButtonRelease-1>', lambda e, l=l, b=b: (b.configure(relief='raised'), self.pulsar(l, False)))
            else:
                v = tk.BooleanVar(value=False); self.var[l] = v
                b = tk.Checkbutton(self.mandos, text=l, width=5, indicatoron=False, variable=v, bg='#eef3fb',
                                   selectcolor='#ffab91', command=lambda l=l, v=v: self.pulsar(l, v.get(), fijo=True))
            b.pack(side='left', padx=2)

    def _clic_mando(self, abajo):
        self._en_mando = abajo
        ids = self.c.find_withtag('current')
        if not ids: return
        for tag in self.c.gettags(ids[0]):
            if tag.startswith('man') and tag[3:].isdigit():
                i = int(tag[3:]); k = self.din['mandos'].get(i)
                if not k: return
                if k['t'] in PULSADORES: self.pulsar(k['l'], abajo)
                elif abajo:
                    nuevo = not self.sim.inp.get(k['l'], False)
                    if k['l'] in self.var: self.var[k['l']].set(nuevo)
                    self.pulsar(k['l'], nuevo, fijo=True)
                return

    def pulsar(self, l, v, fijo=False):
        """Acciona (v=True) o suelta un pulsador/interruptor; un clic corto dura al menos 0,3 s de simulacion."""
        s = self.sim
        if not s: return
        if v and not self.corriendo: self.iniciar()
        if fijo or v:
            s.inp[l] = v
            if v: self.t_pulso[l] = s.t
            self.soltar.pop(l, None)
        else:
            t0 = self.t_pulso.get(l, s.t)
            if s.t - t0 < 0.3: self.soltar[l] = t0 + 0.3
            else: s.inp[l] = False
        self.actualizar()

    # ---- reloj de la simulacion
    def factor(self):
        return float(self.vel.get().replace('x', '').replace(',', '.') or 1)

    def alternar(self):
        if self.corriendo: self.detener()
        else: self.iniciar()

    def iniciar(self):
        if not self.sim or self.corriendo: return
        self.corriendo = True; self.t_obj = self.sim.t
        self.b_play.configure(text='⏸  Pausar')
        self._job = self.after(50, self._tick)

    def detener(self):
        self.corriendo = False
        if self._job: self.after_cancel(self._job); self._job = None
        self.b_play.configure(text='▶  Simular en vivo')

    def reiniciar(self):
        if not self.ct: return
        corria = self.corriendo; self.detener()
        try: self._nueva_sim()
        except Exception as e:                            # noqa: BLE001
            self.mensaje(f'No pude reiniciar la simulación: {e}'); return
        self.dibujar()
        if self.lad and self.plc: self.lad.mostrar(self.datos_plc, 'opc', self.plc)
        if corria: self.iniciar()

    def _tick(self):
        self._job = None
        if not self.corriendo or not self.sim: return
        s = self.sim
        self.t_obj += 0.05 * self.factor()
        try:
            while s.t < self.t_obj - 1e-9:
                for l, t in list(self.soltar.items()):
                    if s.t >= t: s.inp[l] = False; del self.soltar[l]
                s.run(s.t + DT)
        except RuntimeError as e:
            self.detener(); self.actualizar(); self.pie.configure(text=f'Simulación detenida: {e}'); return
        self.actualizar()
        self._job = self.after(50, self._tick)

    # ---- arrastrar para mover la vista
    def _arrastre_ini(self, e):
        self.c.scan_mark(e.x, e.y)

    def _arrastre(self, e):
        if not self._en_mando: self.c.scan_dragto(e.x, e.y, gain=1)
