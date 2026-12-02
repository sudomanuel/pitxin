"""Vistas de resultados de PITXIN Studio: diagrama de pasos, diseno del mando, simulacion y visor de ayuda.

`analizar()` corre sin Tk (en el hilo de trabajo); las demas funciones dibujan en el hilo de la ventana.

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import glob, os, re, sys
import tkinter as tk
from tkinter import ttk
import ctsim, pitxin, secuencia

PALETA = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd', '#8c564b', '#e377c2', '#17becf', '#bcbd22', '#7f7f7f']
BANDA = ['#eaf1fb', '#fdf1e2']
FILA_PAR = '#f4f7fb'                                       # filas alternadas de las tablas
ACENTO = '#1f5fbf'
TIPO_TXT = {'rele': 'relé', 'Ton': 'temporizador (conexión)', 'Toff': 'temporizador (desconexión)', 'contador': 'contador',
            'Y': 'solenoide', 'lampara': 'lámpara', 'bocina': 'bocina'}
CICLO = {'continuo': 'continuo', 'unico': 'único'}
METODO = {'minimo': 'paso a paso mínimo', 'maximo': 'paso a paso máximo', 'cascada': 'cascada'}
ORDEN_SENAL = ['rele', 'temporizador', 'contador', 'presostato', 'solenoide', 'lampara', 'bocina']


def expr_texto(e):
    if e[0] == 'c': return e[1] + ("'" if e[2] else '')
    if e[0] == 's': return ' '.join(f'({expr_texto(x)})' if x[0] == 'p' else expr_texto(x) for x in e[1])
    return ' | '.join(expr_texto(x) for x in e[1])


# ---------------------------------------------------------------- calculo (sin Tk)
def analizar(texto, ct, eventos='', t_max=60.0):
    """Todo lo que muestran las pestanas de resultados. -> dict"""
    r = dict(info=None, pasos=None, peld=[], hist=None, tipos={}, sec=[], eventos='', aviso='')
    txt, res, _ = pitxin.expandir(texto)
    P = pitxin.parse(txt); pitxin.multiuso(P)
    for f in P['filas']:
        for x in f['peld']:
            tipo = 'reset del contador' if x['reset'] else TIPO_TXT.get(x['tipo'], x['tipo'])
            par = f" {x['par']['delay']:g} s" if 'delay' in x['par'] else f" ({x['par']['count']})" if 'count' in x['par'] else ''
            r['peld'].append((x['nombre'] + ('.r' if x['reset'] else ''), tipo + par, expr_texto(x['expr'])))
    cils = {c['nombre']: c for c in P['cils']}
    if res:
        info = secuencia.analizar(texto, pitxin.parse); r['info'] = info
        m, n_g = info['metodo'], info.get('grupos_n', info['memorias'])
        cascada = info.get('estilo') == 'cascada'
        for p in info['pasos']:                            # franja de cada grupo: su memoria o, en cascada, su linea
            p['banda'] = info['lineas'][p['grupo']] if cascada else p['memoria']
        tit = (f"Método {METODO.get(m, m)} · {info['memorias']} memorias"
               + (f" para {n_g} grupos" if n_g != info['memorias'] else '')
               + (f" · el último grupo se une al primero ({info['fusion']} paso(s))" if info['fusion'] else '')
               + f" · ciclo {CICLO[info['ciclo']]} · marcha {info['marcha']}" + (f" · paro {info['paro']}" if info['paro'] else '')
               + (f" · emergencia {info['emergencia']}" if info['emergencia'] else ''))
        r['pasos'] = dict(titulo=tit, cils=info['cils'], inicial=info['inicial'], pasos=info['pasos'], fila3='lo habilita',
                          rotulo='línea' if cascada else 'memoria')
    elif P['tests']:
        try:
            st, _ = secuencia.pasos(P['tests'][0]['esp'])
            usados = [c for c in cils if any(x == c for s in st for x, _ in s['movs'])]
            ini = {c: (1 if cils[c]['valv'] == 'sena' else 0) for c in usados}
            ps = []
            for k, s in enumerate(st):
                prev = st[k - 1]['movs'] if k else []
                hab = ' '.join(cils[c]['marcas'][1 if sg == '+' else 0][0] for c, sg in prev if c in cils) or 'inicio'
                ps.append(dict(n=k + 1, texto=secuencia.texto_paso(s), movs=s['movs'], espera=s['espera'], habilita=hab))
            r['pasos'] = dict(titulo=f"Secuencia esperada por el primer test ({P['tests'][0]['ev']}); "
                                     'el mando está escrito a mano', cils=usados, inicial=ini, pasos=ps,
                              fila3='sensor previo')
        except Exception as e:
            r['aviso'] = f'no pude leer la secuencia del test: {e}'
    ev = eventos.strip() or (r['info']['marcha'] if r['info'] else (P['tests'][0]['ev'] if P['tests'] else ''))
    r['eventos'] = ev
    if ct:
        s = ctsim.Sim(ct); s.run(t_max, pitxin._eventos(ev) if ev else [], registrar=True)
        movs = [t for t, e in s.log if e[-1] in '+-']
        n = len(r['pasos']['pasos']) if r['pasos'] else 0
        grupos_t = []
        for t in movs:
            if not grupos_t or t - grupos_t[-1] > 0.075: grupos_t.append(t)
        fin = grupos_t[2 * n] if n and len(grupos_t) > 2 * n else (grupos_t[-1] + 2.5 if grupos_t else 8.0)
        fin = min(t_max, max(fin, 3.0))
        r['hist'] = [h for h in s.hist if h[0] <= fin]
        r['tipos'] = s.tipos_senal
        r['sec'] = s.secuencia()
    return r


# ---------------------------------------------------------------- lienzo con barras
class Lienzo(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.c = tk.Canvas(self, bg='#ffffff', highlightthickness=0)
        ys = ttk.Scrollbar(self, orient='vertical', command=self.c.yview)
        xs = ttk.Scrollbar(self, orient='horizontal', command=self.c.xview)
        self.c.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.c.grid(row=0, column=0, sticky='nsew'); ys.grid(row=0, column=1, sticky='ns'); xs.grid(row=1, column=0, sticky='ew')
        self.rowconfigure(0, weight=1); self.columnconfigure(0, weight=1)
        self.c.bind('<MouseWheel>', lambda e: self.c.yview_scroll(-int(e.delta / 120), 'units'))
        self.c.bind('<Shift-MouseWheel>', lambda e: self.c.xview_scroll(-int(e.delta / 120), 'units'))

    def escala(self):
        """Pixeles reales por pixel de diseno (1,25 en una pantalla al 125 %): el dibujo se hace en pixeles de
        diseno y al final se agranda con este factor, igual que las letras."""
        try: return max(1.0, self.c.winfo_fpixels('1i') / 96.0)
        except tk.TclError: return 1.0

    def ancho(self):
        w = self.c.winfo_width()
        return (w if w > 50 else 1100 * self.escala()) / self.escala()

    def alto(self):
        h = self.c.winfo_height()
        return (h if h > 50 else 420 * self.escala()) / self.escala()

    def mensaje(self, txt, f):
        self.c.delete('all')
        self.c.create_text(24, 24, anchor='nw', text=txt, fill='#777777', font=f['n'], width=900)
        self.escalar()

    def escalar(self):
        E = self.escala()
        if E != 1.0: self.c.scale('all', 0, 0, E, E)
        self.ajustar()

    def ajustar(self):
        b = self.c.bbox('all')
        if not b: return
        W, H = self.c.winfo_width(), self.c.winfo_height()
        x0, y0 = min(0, b[0]), min(0, b[1])
        # la region nunca es menor que la ventana: si lo fuera, Tk no frena el desplazamiento (Shift+rueda, touchpad o
        # la flecha de la barra) y el dibujo se iba hacia la derecha sin limite
        self.c.configure(scrollregion=(x0, y0, max(b[2] + 24, x0 + W), max(b[3] + 24, y0 + H)))
        if b[2] + 24 - x0 <= W: self.c.xview_moveto(0)
        if b[3] + 24 - y0 <= H: self.c.yview_moveto(0)


# ---------------------------------------------------------------- diagrama de pasos
def dibujar_pasos(L, d, f):
    """Una fila por cilindro (0 adentro, 1 afuera) en cada paso, con los grupos/memorias de fondo y debajo la
    tabla: paso, movimiento, lo que lo habilita y la espera."""
    c = L.c; c.delete('all')
    ps, cils = d['pasos'], d['cils']; N = len(ps)
    # ocupa todo el panel: columnas y filas crecen hasta llenarlo (con un tope para que no se deforme) y lo que
    # sobre se reparte igual a los dos lados (centrado)
    X0 = 110; dx = max(58, min(240, (L.ancho() - X0 - 40) / max(1, N)))
    FILA = max(40, min(120, (L.alto() - 70 - 120) / max(1, len(cils)))); AMP = FILA / 2
    Y0 = 70
    yfin = Y0 + FILA * len(cils)
    c.create_text(14, 12, anchor='nw', text=d['titulo'], font=f['b'], fill='#222222')
    hay_mem = any('memoria' in p for p in ps)
    E = L.escala()                                         # 'lo habilita' largo: baja en dos lineas y la espera cede sitio
    extra = 18 if any(f['s'].measure(str(p.get('habilita', ''))) > (dx - 6) * E for p in ps) else 0
    ytab = yfin + 12
    if hay_mem:                                            # fondo de cada grupo con el nombre de su memoria
        k = 0
        while k < N:
            j = k
            while j + 1 < N and ps[j + 1]['memoria'] == ps[k]['memoria']: j += 1
            x1, x2 = X0 + k * dx, X0 + (j + 1) * dx
            c.create_rectangle(x1, Y0 - 30, x2, ytab + 78 + extra, fill=BANDA[ps[k]['grupo'] % 2], outline='')
            c.create_text((x1 + x2) / 2, Y0 - 17, text=f"{ps[k].get('banda', ps[k]['memoria'])}", font=f['b'],
                          fill='#1f4fd6')
            k = j + 1
        c.create_text(X0 - 12, Y0 - 17, text=d.get('rotulo', 'memoria'), anchor='e', font=f['s'], fill='#1f4fd6')
    for k in range(N + 1):
        x = X0 + k * dx
        c.create_line(x, Y0 - 4, x, yfin + 4, fill='#cfcfcf', dash=(2, 3))
    est = dict(d['inicial']); serie = {cn: [est.get(cn, 0)] for cn in cils}
    for p in ps:
        for cn, sg in p['movs']: est[cn] = 1 if sg == '+' else 0
        for cn in cils: serie[cn].append(est.get(cn, 0))
    for i, cn in enumerate(cils):
        col = PALETA[i % len(PALETA)]
        yb = Y0 + FILA * i + FILA - FILA * 0.28; yt = yb - AMP
        c.create_text(X0 - 44, (yb + yt) / 2, text=cn, font=f['g'], fill=col, anchor='e')
        c.create_text(X0 - 10, yt, text='1', anchor='e', font=f['s'], fill='#777777')
        c.create_text(X0 - 10, yb, text='0', anchor='e', font=f['s'], fill='#777777')
        c.create_line(X0, yb, X0 + N * dx, yb, fill='#9a9a9a'); c.create_line(X0, yt - 6, X0, yb, fill='#9a9a9a')
        pts = [(X0 + k * dx, yb - AMP * v) for k, v in enumerate(serie[cn])]
        c.create_line(*[z for p in pts for z in p], fill=col, width=2)
        for x, y in pts: c.create_oval(x - 3.5, y - 3.5, x + 3.5, y + 3.5, fill=col, outline=col)
    filas = [('paso', lambda p: str(p['n']), f['s'], '#8a8a8a'), ('movimiento', lambda p: p['texto'], f['b'], '#111111'),
             (d.get('fila3', 'lo habilita'), lambda p: p.get('habilita', ''), f['s'], '#333333'),
             ('espera', lambda p: f"{p['espera']:g} s" if p.get('espera') else '', f['s'], '#b36b00')]
    for r, (nom, val, fu, col) in enumerate(filas):
        y = ytab + 8 + r * 18 + (extra if r == 3 else 0)
        c.create_text(X0 - 12, y, text=nom, anchor='e', font=f['s'], fill='#555555')
        for k, p in enumerate(ps):
            c.create_text(X0 + (k + 0.5) * dx, y - 7 if r == 2 else y, text=val(p), font=fu, fill=col,
                          width=(dx - 6) * E, anchor='n' if r == 2 else 'center', justify='center')
    c.create_line(X0, ytab - 2, X0 + N * dx, ytab - 2, fill='#bdbdbd')
    _centrar(L)
    L.escalar()


def _centrar(L):
    """Lo que sobre del panel se reparte igual a izquierda y derecha, y arriba y abajo (dibujo simetrico)."""
    c = L.c; b = c.bbox('all')
    if not b: return
    sx = (L.ancho() - (b[2] - b[0])) / 2 - b[0]
    sy = (L.alto() - (b[3] - b[1])) / 2 - b[1]
    c.move('all', max(0.0, sx), max(0.0, sy))


# ---------------------------------------------------------------- simulacion en el tiempo
def dibujar_simulacion(L, r, f):
    c = L.c; c.delete('all')
    hist = r['hist']
    if not hist: return L.mensaje('Sin datos de simulación.', f)
    T = hist[-1][0]; cils = list(hist[0][1])
    X0 = 120; pxs = max(22, (L.ancho() - X0 - 40) / max(T, 1.0))   # el tiempo ocupa todo el ancho
    Y0 = 58
    n_sen = len({s for _, _, on in hist for s in on})
    disp = L.alto() - Y0 - 50                              # el alto se reparte: cilindros y senales entran enteros
    DIG = max(12, min(20, (disp - 40 * len(cils)) / max(1, n_sen)))
    FILA = max(40, min(110, (disp - DIG * n_sen) / max(1, len(cils)))); AMP = FILA * 0.6
    sec = ' | '.join(r['sec'][:14]) + (' ...' if len(r['sec']) > 14 else '')
    c.create_text(14, 10, anchor='nw', font=f['b'], fill='#222222',
                  text=f"Simulación por código ({T:.1f} s) con eventos: {r['eventos'] or '(ninguno)'}")
    c.create_text(14, 30, anchor='nw', font=f['s'], fill='#555555', text=f'Secuencia obtenida: {sec}',
                  width=(L.ancho() - 30) * L.escala())
    senales = {}
    for t, _, on in hist:
        for s in on: senales.setdefault(s, []).append(t)
    orden = sorted(senales, key=lambda s: (ORDEN_SENAL.index(r['tipos'].get(s, 'rele')) if r['tipos'].get(s) in ORDEN_SENAL
                                           else 9, s))
    alto = FILA * len(cils) + DIG * len(orden)
    paso = next(p for p in (0.5, 1, 2, 5, 10, 20) if p * pxs >= 40)
    t = 0.0
    while t <= T + 1e-6:
        x = X0 + t * pxs
        c.create_line(x, Y0 - 4, x, Y0 + alto + 4, fill='#e1e1e1')
        c.create_text(x, Y0 + alto + 8, text=f'{t:g}', anchor='n', font=f['s'], fill='#777777')
        t += paso
    c.create_text(X0 + T * pxs / 2, Y0 + alto + 26, text='tiempo (s)', font=f['s'], fill='#777777')
    for i, cn in enumerate(cils):
        col = PALETA[i % len(PALETA)]
        yb = Y0 + FILA * i + FILA - FILA * 0.22; yt = yb - AMP
        c.create_text(X0 - 40, (yb + yt) / 2, text=cn, font=f['g'], fill=col, anchor='e')
        c.create_text(X0 - 8, yt, text='1', anchor='e', font=f['s'], fill='#777777')
        c.create_text(X0 - 8, yb, text='0', anchor='e', font=f['s'], fill='#777777')
        c.create_line(X0, yb, X0 + T * pxs, yb, fill='#9a9a9a')
        pts, ult, tp = [], None, None                      # tramos quietos horizontales: se agrega la muestra previa
        for t, pos, _ in hist:
            v = round(pos.get(cn, 0), 3)
            if ult is None: pts += [X0 + t * pxs, yb - AMP * v]
            elif v != ult:
                if pts[-2] != X0 + tp * pxs: pts += [X0 + tp * pxs, yb - AMP * ult]
                pts += [X0 + t * pxs, yb - AMP * v]
            ult, tp = v, t
        pts += [X0 + tp * pxs, yb - AMP * ult]
        if len(pts) >= 4: c.create_line(*pts, fill=col, width=2)
    y = Y0 + FILA * len(cils)
    for s in orden:
        tp = r['tipos'].get(s, '')
        col = {'rele': '#1f4fd6', 'temporizador': '#b36b00', 'contador': '#8a2be2', 'solenoide': '#1d8a3a',
               'lampara': '#c9a400', 'bocina': '#c0392b', 'presostato': '#17becf'}.get(tp, '#555555')
        c.create_text(X0 - 8, y + DIG / 2, text=s, anchor='e', font=f['s'], fill=col)
        c.create_line(X0, y + DIG - 3, X0 + T * pxs, y + DIG - 3, fill='#e6e6e6')
        ts = senales[s]; a = ts[0]; b = ts[0]
        for t in ts[1:] + [None]:
            if t is not None and t - b <= 0.051: b = t; continue
            c.create_rectangle(X0 + a * pxs, y + 4, X0 + (b + 0.05) * pxs, y + DIG - 3, fill=col, outline='')
            if t is not None: a = b = t
        y += DIG
    b0 = c.bbox('all'); _centrar(L); b1 = c.bbox('all')
    dx0, dy0 = (b1[0] - b0[0], b1[1] - b0[1]) if b0 and b1 else (0, 0)
    L.escalar()
    # cursor de tiempo: al pasar el raton, una linea vertical con la posicion de cada cilindro y lo que esta encendido
    L.mapa_t = dict(X0=X0 + dx0, pxs=pxs, T=T, Y0=Y0 + dy0, alto=alto, hist=hist, cils=cils, f=f)
    c.bind('<Motion>', lambda e: _cursor_tiempo(L, e))
    c.bind('<Leave>', lambda e: c.delete('cursor'))


def _cursor_tiempo(L, e):
    m, c = getattr(L, 'mapa_t', None), L.c
    c.delete('cursor')
    if not m: return
    E = L.escala()
    xd = c.canvasx(e.x) / E
    t = (xd - m['X0']) / m['pxs']
    if t < 0 or t > m['T']: return
    h = min(m['hist'], key=lambda s: abs(s[0] - t))
    pos = '   '.join(f"{cn} {round(h[1].get(cn, 0) * 100):d} %" for cn in m['cils'])
    on = ' '.join(sorted(h[2])) or '(nada encendido)'
    x = (m['X0'] + t * m['pxs']) * E
    y0, y1 = (m['Y0'] - 6) * E, (m['Y0'] + m['alto'] + 4) * E
    c.create_line(x, y0, x, y1, fill=ACENTO, width=1.5, dash=(4, 3), tags='cursor')
    txt = c.create_text(x + 8, y0 + 2, anchor='nw', tags='cursor', font=m['f']['s'], fill='#0b2b5c',
                        text=f't = {h[0]:.2f} s\n{pos}\nencendido: {on}')
    b = c.bbox(txt)
    if b and b[2] > c.canvasx(c.winfo_width()) - 4:          # cerca del borde derecho: la etiqueta va a la izquierda
        c.itemconfigure(txt, anchor='ne'); c.coords(txt, x - 8, y0 + 2); b = c.bbox(txt)
    if b:
        fondo = c.create_rectangle(b[0] - 4, b[1] - 2, b[2] + 4, b[3] + 2, fill='#eef4ff', outline='#c3d4f0', tags='cursor')
        c.tag_lower(fondo, txt)


# ---------------------------------------------------------------- tablas del diseno
class Diseno(ttk.Frame):
    def __init__(self, master, f):
        super().__init__(master)
        self.f = f
        self.resumen = ttk.Label(self, anchor='w', padding=(10, 6), font=f['b'], wraplength=1100, justify='left')
        self.resumen.pack(fill='x')
        self.sub = ttk.Notebook(self); self.sub.pack(fill='both', expand=True, padx=4, pady=(0, 4))
        self.t1 = self._tabla('Movimientos', 'Qué memoria manda cada movimiento, qué lo habilita y qué solenoide activa',
                              [('paso', 50), ('movimiento', 100), ('memoria', 95), ('lo habilita', 220), ('espera', 70),
                               ('solenoide', 180), ('condición de la bobina', 420)])
        self.t2 = self._tabla('Memorias', 'Los relés de memoria de los grupos: con qué se activan, cuándo se desactivan y la '
                              'línea (contactos en serie) que da tensión a cada grupo',
                              [('memoria', 80), ('movimientos del grupo', 200), ('línea del grupo', 120),
                               ('se activa con', 300), ('se desactiva', 320)])
        self.t3 = self._tabla('Peldaños', "Todos los peldaños del mando (espacio = serie, | = paralelo, ' = contacto NC)",
                              [('bobina', 90), ('tipo', 220), ('condición', 760)])

    def _tabla(self, pestana, titulo, cols):
        fr = ttk.Frame(self.sub, padding=(4, 4))
        ttk.Label(fr, text=titulo, foreground='#555555').pack(anchor='w', pady=(0, 3))
        cuerpo = ttk.Frame(fr); cuerpo.pack(fill='both', expand=True)
        tv = ttk.Treeview(cuerpo, columns=[c for c, _ in cols], show='headings', height=8)
        E = max(1.0, self.winfo_fpixels('1i') / 96.0)       # anchos en pixeles de diseno (pantallas al 125 %...)
        for k, (cname, w) in enumerate(cols):
            tv.heading(cname, text=cname); tv.column(cname, width=int(w * E), anchor='w', stretch=k == len(cols) - 1)
        ys = ttk.Scrollbar(cuerpo, orient='vertical', command=tv.yview); tv.configure(yscrollcommand=ys.set)
        tv.pack(side='left', fill='both', expand=True); ys.pack(side='right', fill='y')
        tv.tag_configure('par', background=FILA_PAR)
        self.sub.add(fr, text=pestana)
        return fr, tv

    def mostrar(self, r):
        for _, tv in (self.t1, self.t2, self.t3): tv.delete(*tv.get_children())
        info, pasos = r['info'], r['pasos']
        tv1 = self.t1[1]                                   # sin nivel seq no hay memorias ni solenoides: columnas fuera
        vis = list(tv1['columns']) if info else ['paso', 'movimiento', 'lo habilita', 'espera']
        tv1['displaycolumns'] = vis
        for cn in tv1['columns']:                          # la ultima columna visible ocupa el ancho que sobre
            tv1.column(cn, stretch=(cn == vis[-1]) if info else (cn == 'lo habilita'))
        if info:
            estilo = info.get('estilo')
            nota = ('Cascada: una memoria menos que grupos. Cada grupo tiene su línea (contactos de las memorias en serie): '
                    'solo una línea tiene tensión a la vez y el último grupo es el reposo, con todas las memorias apagadas.'
                    if estilo == 'cascada' else
                    'Memorias n-1: el último grupo trabaja sin memoria (su condición es tener todas las memorias apagadas); '
                    'así se ahorra un relé.' if estilo == 'n1' else
                    'Cada grupo no repite cilindro; su memoria manda sus movimientos y se desactiva cuando se activa la '
                    'siguiente.' if info['metodo'] == 'minimo' else
                    'Cada paso tiene su propia memoria; el ciclo arranca con marcha y todo en reposo.')
            self.resumen.configure(text=pasos['titulo'] + '.   ' + nota)
            for p in info['pasos']:
                hab = p['habilita'] + (f" + {p['espera']:g} s ({p['timer']})" if p['timer'] else '')
                self.t1[1].insert('', 'end', values=(p['n'], p['texto'], p.get('banda', p['memoria']), hab,
                                                     f"{p['espera']:g} s" if p['espera'] else '', p['solenoides'], p['cond']))
            for g in info['grupos']:
                self.t2[1].insert('', 'end', values=(g['memoria'], '  '.join(g['pasos']), g.get('linea', g['memoria']),
                                                     g['activa'], g['desactiva']))
            for t in info['timers']:
                self.t2[1].insert('', 'end', values=(t['nombre'], f"temporizador de {t['segundos']:g} s", '', t['entrada'],
                                                     'al activarse la memoria siguiente'))
        else:
            self.resumen.configure(text=(pasos['titulo'] if pasos else 'Este programa no tiene seq ni test: '
                                         'se muestran sus peldaños.') + '   (Las memorias solo se muestran con el nivel seq.)')
            self.sub.select(2 if not pasos else 0)
            if pasos:
                for p in pasos['pasos']:
                    self.t1[1].insert('', 'end', values=(p['n'], p['texto'], '', p['habilita'],
                                                         f"{p['espera']:g} s" if p['espera'] else '', '', ''))
        for b in r['peld']: self.t3[1].insert('', 'end', values=b)
        for _, tv in (self.t1, self.t2, self.t3):          # filas alternadas
            for k, it in enumerate(tv.get_children()): tv.item(it, tags=('par',) if k % 2 else ())


# ---------------------------------------------------------------- colores del resultado y archivos de prueba
EJEMPLOS = os.path.join(getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__))), 'ejemplos')
TONO = dict(ok=('#e6f4ea', '#1e7a3c'), err=('#fdecea', '#b42318'), av=('#fff4e0', '#8a5300'),
            neutro=('#eef1f5', '#44546a'))


# ---------------------------------------------------------------- ayuda (markdown sencillo con indice)
class Ayuda(ttk.Frame):
    def __init__(self, master, md, f, abrir_ejemplo=None):
        super().__init__(master)
        pan = ttk.PanedWindow(self, orient='horizontal'); pan.pack(fill='both', expand=True)
        izq = ttk.Frame(pan); der = ttk.Frame(pan)
        pan.add(izq, weight=1); pan.add(der, weight=5)
        ttk.Label(izq, text='Contenido', font=f['b'], padding=(8, 6)).pack(anchor='w')
        self.lista = tk.Listbox(izq, borderwidth=0, highlightthickness=0, font=f['s'], activestyle='none',
                                selectbackground='#cce4ff', selectforeground='#000000')
        self.lista.pack(fill='both', expand=True, padx=(6, 0))
        self.t = tk.Text(der, wrap='word', borderwidth=0, padx=22, pady=14, font=f['n'], bg='#fcfcfa', cursor='arrow')
        ys = ttk.Scrollbar(der, orient='vertical', command=self.t.yview); self.t.configure(yscrollcommand=ys.set)
        self.t.pack(side='left', fill='both', expand=True); ys.pack(side='right', fill='y')
        T = self.t
        T.tag_configure('h1', font=f['h1'], foreground='#1f4fd6', spacing1=6, spacing3=10)
        T.tag_configure('h2', font=f['h2'], foreground='#1f4fd6', spacing1=16, spacing3=6)
        T.tag_configure('h3', font=f['h3'], foreground='#222222', spacing1=10, spacing3=4)
        T.tag_configure('code', font=f['m'], background='#f0f2f5', lmargin1=18, lmargin2=18, rmargin=10)
        T.tag_configure('icode', font=f['m'], background='#eef0f3', foreground='#b00020')
        T.tag_configure('b', font=f['b'])
        T.tag_configure('tabla', font=f['m'], lmargin1=12, lmargin2=12)
        T.tag_configure('li', lmargin1=14, lmargin2=30)
        T.tag_configure('li2', lmargin1=34, lmargin2=50)
        T.tag_configure('p', spacing3=4)
        self.marcas = []
        if abrir_ejemplo and md.startswith('# '):              # titulo, luego los archivos de prueba y la guia
            primera, _, md = md.partition('\n')
            self._render(primera)
            self._ejemplos(abrir_ejemplo)
        self._render(md)
        T.configure(state='disabled')
        self.lista.bind('<<ListboxSelect>>', self._ir)

    def _ejemplos(self, abrir):
        """Seccion con los archivos de prueba: clic en uno lo abre en una pestana nueva."""
        T = self.t
        T.tag_configure('ej', foreground='#1f4fd6', underline=True)
        ini = T.index('end-1c')
        T.insert('end', 'Archivos de prueba\n', ('h2',))
        self.marcas.append(ini); self.lista.insert('end', 'Archivos de prueba')
        T.insert('end', 'Haz clic en uno para abrirlo en una pestaña nueva; compílalo con F5 para ver cómo funciona.\n', ('p',))
        for k, f in enumerate(sorted(glob.glob(os.path.join(EJEMPLOS, '*.pitxin')))):
            try: desc = open(f, encoding='utf-8').readline().lstrip('# ').strip()
            except OSError: desc = ''
            desc = re.sub(r'^Archivo de prueba \d+\s*-\s*', '', desc)
            tag = f'ej{k}'
            T.insert('end', '•  ', ('li',))
            T.insert('end', os.path.basename(f)[:2] + '  ' + desc, ('li', 'ej', tag))
            T.insert('end', '\n')
            T.tag_bind(tag, '<Button-1>', lambda e, f=f: abrir(f))
            T.tag_bind(tag, '<Enter>', lambda e: T.configure(cursor='hand2'))
            T.tag_bind(tag, '<Leave>', lambda e: T.configure(cursor='arrow'))
        T.insert('end', '\n')

    def _inline(self, s, base=()):
        for parte in re.split(r'(\*\*[^*]+\*\*|`[^`]+`)', s):
            if not parte: continue
            if parte.startswith('**'): self.t.insert('end', parte[2:-2], base + ('b',))
            elif parte.startswith('`'): self.t.insert('end', parte[1:-1], base + ('icode',))
            else: self.t.insert('end', parte, base)

    def _render(self, md):
        T = self.t; lineas = md.splitlines(); i = 0
        while i < len(lineas):
            l = lineas[i]
            if l.startswith('```'):
                i += 1; bloque = []
                while i < len(lineas) and not lineas[i].startswith('```'): bloque.append(lineas[i]); i += 1
                T.insert('end', '\n'.join(bloque) + '\n', ('code',)); T.insert('end', '\n'); i += 1; continue
            if l.startswith('|'):
                filas = []
                while i < len(lineas) and lineas[i].startswith('|'):
                    fila = lineas[i].strip().replace('\\|', '\x00').strip('|')     # \| = barra dentro de una celda
                    celdas = [x.strip().replace('\x00', '|') for x in fila.split('|')]
                    if not all(re.fullmatch(r':?-+:?', x) for x in celdas): filas.append(celdas)
                    i += 1
                anchos = [max(len(re.sub(r'[`*]', '', f_[k])) for f_ in filas if k < len(f_)) for k in range(max(map(len, filas)))]
                for n, f_ in enumerate(filas):
                    txt = '  '.join(re.sub(r'[`*]', '', x).ljust(anchos[k]) for k, x in enumerate(f_))
                    T.insert('end', txt + '\n', ('tabla', 'b') if n == 0 else ('tabla',))
                T.insert('end', '\n'); continue
            m = re.match(r'^(#{1,3}) (.*)', l)
            if m:
                nivel = len(m.group(1)); ini = T.index('end-1c'); titulo = re.sub(r'[`*]', '', m.group(2))
                T.insert('end', titulo + '\n', (f'h{nivel}',))
                if nivel > 1: self.marcas.append(ini); self.lista.insert('end', ('' if nivel == 2 else '     ') + titulo)
                i += 1; continue
            sigue = lambda j: (j < len(lineas) and lineas[j].strip() and not re.match(r'^(\s*[-*] |#|\||```)', lineas[j]))
            m = re.match(r'^(\s*)[-*] (.*)', l)
            if m:
                txt = m.group(2); i += 1
                while sigue(i) and lineas[i].startswith('  '): txt += ' ' + lineas[i].strip(); i += 1
                tag = 'li2' if m.group(1) else 'li'
                T.insert('end', '•  ', (tag,)); self._inline(txt, (tag,)); T.insert('end', '\n'); continue
            if l.strip():
                txt = l.strip(); i += 1
                while sigue(i) and not re.match(r'^\d+\. ', lineas[i]): txt += ' ' + lineas[i].strip(); i += 1
                self._inline(txt, ('p',)); T.insert('end', '\n'); continue
            T.insert('end', '\n'); i += 1

    def _ir(self, e=None):
        s = self.lista.curselection()
        if s: self.t.yview(self.marcas[s[0]])
