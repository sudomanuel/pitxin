"""Pestanas del PLC en PITXIN Studio: Ladder (los rungs como en Studio 5000) y Tabla de E/S (cada senal con su
direccion en el PLC del laboratorio y su bit OPC para FluidSIM). Se calculan sin escribir archivos ni usar la VM.

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import os, sys
import tkinter as tk
from tkinter import ttk

import pitxin
import studio_vistas as V
from plcsim import parsear, SALIDAS

DESTINOS = [('reles', 'FluidSIM con relés'), ('lab', 'PLC del laboratorio (L32E)'), ('opc', 'FluidSIM + PLC (OPC)')]
CAJAS = ('TON', 'TOF', 'CTU')
CW, RH = 112, 96                                   # celda de una instruccion y alto de una fila (px de diseno)
ARRIBA = 62                                        # sitio sobre la linea: descripcion (2 lineas) y nombre
VERDE, GRIS, AZUL, NEGRO = '#16a34a', '#9aa0a6', '#3b5b8c', '#2b2b2b'


def modulo_opc():
    """El generador del puente OPC (skill opc); dentro del .exe viene junto a los demas modulos."""
    try:
        import opc
    except ImportError:
        sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(pitxin.__file__)),
                                                         '..', '..', 'opc', 'tools')))
        import opc
    return opc


def analizar(src):
    """Programa del PLC para los dos destinos y la tabla de senales. -> dict(lab, opc, filas, internos, error_*)"""
    r = dict(lab=None, opc=None, filas=[], internos=[], error_lab=None, error_opc=None)
    try: r['lab'] = pitxin.programa_plc(src)
    except Exception as e: r['error_lab'] = str(e)
    try: r['opc'] = modulo_opc().paquete(src)
    except Exception as e: r['error_opc'] = str(e)
    lab, op = r['lab'] or {}, r['opc'] or {}
    desc = dict((lab.get('coment') or {}))
    desc.update({k: v for k, v in (op.get('plc') or {}).get('coment', {}).items() if k not in desc})
    alias = lab.get('alias', {})
    nc = op.get('nc', set())
    if op:
        senales = [(n, 'entrada') for n in op['entradas']] + [(n, 'salida' if t == 'Y' else t) for n, t in op['salidas']]
    else:
        senales = [(n, 'entrada' if a.startswith('Local:1') else 'salida') for n, a in sorted(alias.items())]
    for n, tipo in senales:
        bit = op.get('a_in', {}).get(n) or op.get('a_out', {}).get(n)
        r['filas'].append(dict(nombre=n, tipo=tipo, desc=desc.get(n, ''), lab=alias.get(n, ''),
                               opc=f'{bit[0]}.{bit[1]}' if bit else '', nc='NC' if n in nc else ''))
    for n, (tp, pre) in sorted((lab.get('internos') or {}).items()):
        if n in alias: continue
        r['internos'].append(dict(nombre=n, tipo=tp, preset=pre, desc=desc.get(n, '')))
    return r


# ---------------------------------------------------------------- dibujo del ladder (y su estado en vivo)
def _es_salida(n):
    if n[0] == 'i': return n[1] in SALIDAS
    if n[0] == 'r': return all(all(_es_salida(x) for x in s[1]) for s in n[1])
    return all(_es_salida(x) for x in n[1])


def _tam(n):
    """(ancho en celdas, alto en filas)"""
    if n[0] == 'i': return (1.6, 1.35) if n[1] in CAJAS else (1, 1)
    if n[0] == 's':
        if not n[1]: return 0.3, 1
        ts = [_tam(x) for x in n[1]]
        return sum(w for w, _ in ts), max(h for _, h in ts)
    ts = [_tam(s) for s in n[1]]
    return max(w for w, _ in ts), sum(h for _, h in ts)


class Ladder(ttk.Frame):
    """Los rungs como en Studio 5000: rieles, contactos, bobinas y cajas TON/CTU con nombre, alias y descripcion.
    Con un PLC emulado (plcsim) pinta su estado como Studio 5000 en linea: contactos que cierran en verde, bobinas
    activas y el acumulado de temporizadores y contadores (refrescar)."""
    def __init__(self, master, f, cabecera=True, compacto=False):
        super().__init__(master)
        self.f, self.datos, self.cual, self.plc, self.vivos = f, None, tk.StringVar(value='lab'), None, []
        self.al_elegir, self.rangos, self.prog, self.sel = None, [], None, None   # rung -> linea del editor
        self.cw = CW * (0.74 if compacto else 1)        # en el panel del circuito en vivo, celdas mas angostas
        cab = ttk.Frame(self, padding=(8, 4)); cab.pack(fill='x')
        if cabecera:
            ttk.Label(cab, text='Programa:').pack(side='left')
            for v, t in (('lab', 'PLC del laboratorio (L32E)'), ('opc', 'FluidSIM + PLC (OPC, Logix Emulate)')):
                ttk.Radiobutton(cab, text=t, value=v, variable=self.cual, command=self.dibujar).pack(side='left', padx=6)
        self.info = ttk.Label(cab, foreground='#555555'); self.info.pack(side='left', padx=12)
        self.L = V.Lienzo(self); self.L.pack(fill='both', expand=True)
        self.L.mensaje('Compila (F5) para ver el programa del PLC en ladder, como en Studio 5000.', f)
        self._job = None
        self.L.c.bind('<Configure>', lambda e: self._programar())
        self.L.c.bind('<Button-1>', self._clic)

    def _clic(self, e):
        """Clic en un rung: se marca y el editor salta a la linea del programa que lo genera."""
        y = self.L.c.canvasy(e.y) / self.L.escala()
        k = next((k for y0, y1, k in self.rangos if y0 <= y <= y1), None)
        if k is None: return
        self.resaltar(k)
        lineas = (self.prog or {}).get('lineas')
        if self.al_elegir and lineas and lineas[k]: self.al_elegir(lineas[k])

    def resaltar(self, k, ver=False):
        """Fondo celeste detras del rung k (y lo trae a la vista)."""
        c, E = self.L.c, self.L.escala()
        c.delete('sel'); self.sel = k
        r = next(((y0, y1) for y0, y1, kk in self.rangos if kk == k), None)
        if not r: return
        b = c.bbox('all') or (0, 0, 100, 100)
        it = c.create_rectangle(b[0], r[0] * E, b[2], r[1] * E, fill='#e3edfb', outline='#9cbcf0', tags='sel')
        c.tag_lower(it)
        if ver:
            alto = max(1.0, float((c.cget('scrollregion') or '0 0 1 1').split()[3]))
            c.yview_moveto(max(0.0, (r[0] * E - 20) / alto))

    def resaltar_linea(self, n):
        """Desde el editor: el rung que sale de la linea n, si lo hay."""
        lineas = (self.prog or {}).get('lineas') or []
        if n in lineas and lineas.index(n) != self.sel: self.resaltar(lineas.index(n), ver=True)

    def _programar(self):
        if self._job: self.after_cancel(self._job)
        self._job = self.after(150, self.dibujar)

    def mostrar(self, datos, destino='lab', plc=None):
        self.datos, self.plc = datos, plc
        self.cual.set('opc' if destino == 'opc' or plc else 'lab')
        self.dibujar()

    def dibujar(self):
        d, f, L = self.datos, self.f, self.L
        self.vivos = []
        if not d: return
        if self.cual.get() == 'opc':
            prog, err = (d['opc'] or {}).get('plc'), d['error_opc']
            extra = '  ·  tags globales Inputs / Ouputs (INT), topico comunica' if prog else ''
        else:
            prog, err, extra = d['lab'], d['error_lab'], '  ·  CompactLogix 1769-L32E del laboratorio'
        if not prog:
            L.mensaje('No hay programa del PLC para este destino:\n' + (err or ''), f); self.info.configure(text=''); return
        self.info.configure(text=f"{len(prog['rungs'])} rungs en MainProgram / MainRoutine{extra}"
                            + ('  ·  EN VIVO: PLC emulado' if self.plc else ''))
        c = L.c; c.delete('all')
        self.prog, self.rangos, sel, self.sel = prog, [], self.sel, None
        self.alias, self.desc = prog['alias'], prog['desc']
        self.presets = {n: p for n, (_, p) in prog['internos'].items()}
        x0 = 54
        arbol = [parsear(t) for t, _ in prog['rungs']]
        ancho_min = max([self._ancho_rung(a) for a in arbol] + [6]) * self.cw + 60
        x1 = max(x0 + ancho_min, L.ancho() - x0)          # rieles a la misma distancia de cada borde (simetrico)
        y = 16
        for k, ((t, com), a) in enumerate(zip(prog['rungs'], arbol)):
            y_ini = y
            if com:                                      # comentario del rung, en su recuadro
                h = 15 * len(com.splitlines()) + 8
                c.create_rectangle(x0, y, x1, y + h, fill='#fffbe6', outline='#e6d9a2')
                c.create_text(x0 + 8, y + 4, anchor='nw', text=com, font=f['s'], fill='#5b4a00')
                y += h + 6
            ent = ('s', [n for n in a[1] if not _es_salida(n)])
            sal = ('s', [n for n in a[1] if _es_salida(n)])
            we, he = _tam(ent); ws, hs = _tam(sal)
            yl = y + ARRIBA                               # linea de potencia del rung (deja sitio a los textos)
            c.create_text(x0 - 14, yl, anchor='e', text=str(k), font=f['b'], fill='#333333')
            self._nodo(ent, x0, yl, we * self.cw)
            xs = x1 - ws * self.cw
            self._linea(x0 + we * self.cw, xs, yl)
            self._nodo(sal, xs, yl, ws * self.cw)
            y += max(he, hs) * RH + 6
            self.rangos.append((y_ini - 2, y - 2, k))
        c.create_line(x0, 10, x0, y - 10, fill=NEGRO, width=3)          # rieles a todo lo alto
        c.create_line(x1, 10, x1, y - 10, fill=NEGRO, width=3)
        L.escalar()
        if sel is not None and sel < len(self.rangos): self.resaltar(sel)
        if self.plc: self.refrescar()

    def _ancho_rung(self, a):
        return sum(_tam(n)[0] for n in a[1]) + 1

    def _linea(self, xa, xb, y):
        if xb > xa: self.L.c.create_line(xa, y, xb, y, fill=NEGRO, width=1.4)

    # ---- dibujo de un nodo con la esquina izquierda de su linea en (x, y) y ancho w
    def _nodo(self, n, x, y, w):
        c = self.L.c
        if n[0] == 's':
            if not n[1]: self._linea(x, x + w, y); return
            xx = x
            for m in n[1]:
                mw = _tam(m)[0] * self.cw
                self._nodo(m, xx, y, mw); xx += mw
            self._linea(xx, x + w, y)
            return
        if n[0] == 'r':
            yy, ys = y, []
            for s in n[1]:
                self._nodo(s, x, yy, w); ys.append(yy)
                yy += _tam(s)[1] * RH
            c.create_line(x, ys[0], x, ys[-1], fill=NEGRO, width=1.4)
            c.create_line(x + w, ys[0], x + w, ys[-1], fill=NEGRO, width=1.4)
            return
        op, tag = n[1], n[2][0]
        cx = x + w / 2
        if op in CAJAS:
            bx0, bx1, by0, by1 = x + 10, x + w - 10, y - 12, y + 60
            self._linea(x, bx0, y); self._linea(bx1, x + w, y)
            caja = c.create_rectangle(bx0, by0, bx1, by1, outline=NEGRO, width=1.4, fill='#f7f9fc')
            nom = {'TON': 'TON  Timer On Delay', 'TOF': 'TOF  Timer Off Delay', 'CTU': 'CTU  Count Up'}[op]
            pre = self.presets.get(tag)
            u = ' ms' if op != 'CTU' else ''
            c.create_text(bx0 + 6, by0 + 4, anchor='nw', text=nom, font=self.f['b'])
            c.create_text(bx0 + 6, by0 + 22, anchor='nw', text=f"{'Timer' if op != 'CTU' else 'Counter'}  {tag}",
                          font=self.f['s'])
            c.create_text(bx0 + 6, by0 + 37, anchor='nw', text=f"Preset  {'' if pre is None else pre}{u}", font=self.f['s'])
            acc = c.create_text(bx0 + 6, by0 + 52, anchor='nw', text=f'Accum  0{u}', font=self.f['s'])
            en = c.create_text(bx1 - 4, by0 + 4, anchor='ne', text='EN' if op != 'CTU' else 'CU', font=self.f['s'], fill=GRIS)
            dn = c.create_text(bx1 - 4, by0 + 20, anchor='ne', text='DN', font=self.f['s'], fill=GRIS)
            self.vivos.append(dict(op=op, tag=tag, caja=caja, acc=acc, en=en, dn=dn, u=u))
            self._etiquetas(tag, cx, by0 - 2, solo_desc=True)
            return
        s = 9                                              # medio ancho del simbolo
        self._linea(x, cx - s, y); self._linea(cx + s, x + w, y)
        if op in ('XIC', 'XIO'):
            luz = c.create_rectangle(cx - s + 2, y - 10, cx + s - 2, y + 10, fill='#c8f0d2', outline='', state='hidden')
            trazos = [c.create_line(cx - s, y - 12, cx - s, y + 12, fill=NEGRO, width=2),
                      c.create_line(cx + s, y - 12, cx + s, y + 12, fill=NEGRO, width=2)]
            if op == 'XIO': trazos.append(c.create_line(cx - s - 3, y + 12, cx + s + 3, y - 12, fill=NEGRO, width=1.6))
            self.vivos.append(dict(op=op, tag=tag, luz=luz, trazos=trazos))
        else:                                              # bobinas: ( ), (L), (U), (RES)
            luz = c.create_oval(cx - s - 2, y - 11, cx + s + 2, y + 11, fill='#c8f0d2', outline='', state='hidden')
            trazos = [c.create_arc(cx - s - 6, y - 12, cx - s + 10, y + 12, start=100, extent=160, style='arc',
                                   outline=NEGRO, width=2),
                      c.create_arc(cx + s - 10, y - 12, cx + s + 6, y + 12, start=-80, extent=160, style='arc',
                                   outline=NEGRO, width=2)]
            letra = {'OTL': 'L', 'OTU': 'U', 'RES': 'RES'}.get(op)
            if letra: c.create_text(cx, y, text=letra, font=self.f['s'], fill=NEGRO)
            self.vivos.append(dict(op=op, tag=tag, luz=luz, trazos=trazos, arco=True))
        self._etiquetas(tag, cx, y - 14, y + 14)

    def _etiquetas(self, tag, cx, ytop, yalias=None, solo_desc=False):
        """Como Studio 5000: descripcion (gris) y nombre sobre el simbolo; el alias <direccion> justo debajo."""
        c, E = self.L.c, self.L.escala()
        base = tag.split('.')[0]
        if not solo_desc:
            c.create_text(cx, ytop, anchor='s', text=tag, font=self.f['b'])
            al = self.alias.get(base)
            if al: c.create_text(cx, yalias, anchor='n', text=f'<{al}>', font=self.f['s'], fill=AZUL)
            ytop -= 17
        d = self.desc.get(base)
        if d: c.create_text(cx, ytop, anchor='s', text=d, font=self.f['s'], fill='#777777', width=int((self.cw - 6) * E),
                            justify='center')

    # ---- estado en vivo del PLC emulado
    def refrescar(self, plc=None):
        """Pinta el estado del PLC (solo lo que cambio): contacto que cierra y bobina activa en verde, acumulados."""
        plc = plc or self.plc
        if not plc: return
        c = self.L.c
        for v in self.vivos:
            op, tag = v['op'], v['tag']
            if op in CAJAS:
                T = plc.tim.get(tag) or plc.cnt.get(tag) or {}
                est = (int(T.get('ACC', 0)), bool(T.get('EN', T.get('CU', False))), bool(T.get('DN', False)))
                if est != v.get('est'):
                    v['est'] = est
                    c.itemconfigure(v['acc'], text=f"Accum  {est[0]}{v['u']}")
                    c.itemconfigure(v['en'], fill=VERDE if est[1] else GRIS)
                    c.itemconfigure(v['dn'], fill=VERDE if est[2] else GRIS)
                    c.itemconfigure(v['caja'], outline=VERDE if est[1] else NEGRO, width=2.4 if est[1] else 1.4)
                continue
            val = plc.valor(tag)
            cierto = (not val) if op == 'XIO' else val if op != 'RES' else False
            if cierto != v.get('est'):
                v['est'] = cierto
                c.itemconfigure(v['luz'], state='normal' if cierto else 'hidden')
                for it in v['trazos']:
                    c.itemconfigure(it, **({'outline': VERDE if cierto else NEGRO} if v.get('arco') else
                                           {'fill': VERDE if cierto else NEGRO}))


class TablaES(ttk.Frame):
    """Cada senal: que es, su direccion en el PLC del laboratorio y su bit OPC para FluidSIM (+ los internos)."""
    def __init__(self, master, f):
        super().__init__(master)
        self.al_elegir = None                              # doble clic en una senal -> el editor salta a ella
        self.resumen = ttk.Label(self, anchor='w', padding=(10, 6), font=f['b'], wraplength=1100, justify='left',
                                 text='Compila (F5) para ver la tabla de entradas y salidas.  Doble clic en una señal: '
                                      'el editor va a donde se declara.')
        self.resumen.pack(fill='x')
        sub = ttk.Notebook(self); sub.pack(fill='both', expand=True, padx=4, pady=(0, 4))
        self.tv = self._tabla(sub, 'Entradas y salidas',
                              [('señal', 80), ('tipo', 90), ('descripción', 300), ('PLC laboratorio (L32E)', 190),
                               ('bit OPC (FluidSIM)', 150), ('cableado', 70)])
        self.ti = self._tabla(sub, 'Internos (solo en el PLC)',
                              [('nombre', 90), ('tipo de dato', 110), ('preset', 90), ('descripción', 500)])

    def _tabla(self, nb, pestana, cols):
        fr = ttk.Frame(nb, padding=(4, 4)); nb.add(fr, text=pestana)
        tv = ttk.Treeview(fr, columns=[c for c, _ in cols], show='headings', height=8)
        E = max(1.0, self.winfo_fpixels('1i') / 96.0)
        for k, (cn, w) in enumerate(cols):                 # la descripcion es la que crece con el ancho
            tv.heading(cn, text=cn); tv.column(cn, width=int(w * E), anchor='w', stretch=cn == 'descripción')
        ys = ttk.Scrollbar(fr, orient='vertical', command=tv.yview); tv.configure(yscrollcommand=ys.set)
        tv.pack(side='left', fill='both', expand=True); ys.pack(side='right', fill='y')
        tv.tag_configure('par', background=V.FILA_PAR)
        tv.tag_configure('nc', foreground='#9a3412')
        tv.bind('<Double-1>', lambda e, tv=tv: self._doble(tv))
        return tv

    def _doble(self, tv):
        """Doble clic en una senal: el editor salta a donde se declara."""
        it = tv.focus()
        if it and self.al_elegir: self.al_elegir(tv.item(it, 'values')[0])

    def mostrar(self, d):
        for tv in (self.tv, self.ti): tv.delete(*tv.get_children())
        ent = [r for r in d['filas'] if r['tipo'] == 'entrada']
        sal = [r for r in d['filas'] if r['tipo'] != 'entrada']
        sin_lab = [r['nombre'] for r in d['filas'] if not r['lab']]
        txt = f'{len(ent)} entradas y {len(sal)} salidas'
        if d['opc']: txt += f" · OPC: {', '.join(sorted({r['opc'].split('.')[0] for r in d['filas'] if r['opc']}))}"
        if sin_lab: txt += f" · sin dirección del laboratorio: {', '.join(sin_lab)} (asígnalas con  plc NOMBRE Local:1:I.Data.n)"
        self.resumen.configure(text=txt)
        for k, r in enumerate(d['filas']):
            tags = (('par',) if k % 2 else ()) + (('nc',) if r['nc'] else ())
            self.tv.insert('', 'end', values=(r['nombre'], r['tipo'], r['desc'], r['lab'] or '—', r['opc'] or '—', r['nc']),
                           tags=tags)
        for k, r in enumerate(d['internos']):
            self.ti.insert('', 'end', values=(r['nombre'], r['tipo'], '' if r['preset'] is None else r['preset'], r['desc']),
                           tags=('par',) if k % 2 else ())
