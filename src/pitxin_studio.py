"""PITXIN Studio: editor, compilador y decompilador de circuitos FluidSIM-P escritos en PITXIN.

    python pitxin_studio.py [archivo.pitxin | archivo.ct]

F5 compila (y corre los test) · F6 compila y abre en FluidSIM · F7 simula con los eventos de la barra ·
F8 expande el nivel seq a PITXIN editable · Ctrl+E exporta al PLC Allen-Bradley (.L5X) · Ctrl+D decompila un .ct ·
F1 referencia del lenguaje. La pestana Circuito en vivo dibuja el .ct y lo simula con los pulsadores.

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import os, sys, re, io, json, glob, queue, threading, subprocess, contextlib, traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

HERE = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True                      # sin __pycache__ junto a las herramientas
import ctgen, ctlz, ctsim, pitxin, secuencia, decompilar          # noqa: F401  (todo va dentro del .exe)
import studio_vistas as V
import studio_circuito as VC
import studio_plc as VP

APP = 'PITXIN Studio'
VERSION = '2.6.2'
AUTOR = 'Manuel Inocencio Pusma Jurado'
DERECHOS = f'© 2026 {AUTOR}. Todos los derechos reservados.'
CFG = os.path.join(os.environ.get('APPDATA', os.path.expanduser('~')), 'PITXIN', 'config.json')
DOCS = os.path.join(os.path.expanduser('~'), 'Documents', 'PITXIN')
FLUIDSIM = r'D:\FLUIDSIM\fl_sim_p4.es\bin\fl_sim_p.exe'
CLAVES = ('cil diag puls inter sel presion lienzo txt test reg pres presostato seq metodo marcha paro emergencia '
          'ciclo memorias plc rele ton toff cont lamp boc y fila').split()
TIPOS = 'bi mono 53 53c 53p se sena minimo maximo cascada continuo unico n-1 n nc off in out'.split()
BOBKW = ('rele', 'ton', 'toff', 'cont', 'lamp', 'boc', 'y')
NUEVO = """# Programa nuevo.  F5 compila y muestra los resultados · F6 abre en FluidSIM · F1 ayuda
#
# 1) Neumatica: un cilindro por linea (nombre, valvula, final de carrera adentro, afuera, solenoides)
cil A bi A0 A1 Y1 Y2
cil B bi B0 B1 Y3 Y4
diag A B 20s

# 2) Mando: escribe la secuencia y el compilador disena los reles (F8 lo muestra en PITXIN)
seq A+ B+ [2s] A- B-
marcha S1 paro S2
# metodo minimo | maximo | cascada  ·  memorias n-1 ahorra un rele  ·  Ctrl+E exporta al PLC Allen-Bradley
"""
COLOR = dict(clave=('#1f4fd6', 'bold'), tipo=('#8a2be2', ''), cabeza=('#b00020', 'bold'), mov=('#1d8a3a', 'bold'),
             num=('#0b7f86', ''), op=('#d2691e', 'bold'), cad=('#a0522d', ''), com=('#8a8a8a', 'italic'))


def cabeza(cuerpo):
    """(inicio, fin) del nombre de la bobina de un peldano 'NOMBRE ... = expr', o None."""
    if '=' not in cuerpo: return None
    izq = cuerpo.split('=', 1)[0]; ws = izq.split()
    if not ws or (ws[0] in CLAVES and ws[0] not in BOBKW): return None
    if re.fullmatch(r'\w+\.\w+(\.\w+)?(:\w)?', ws[0]) and not ws[0].endswith('.r'): return None   # propiedad A.carrera=
    nom = ws[1] if ws[0] in BOBKW and len(ws) > 1 else ws[0]
    k = izq.find(nom, izq.find(ws[0]) + (len(ws[0]) if ws[0] in BOBKW else 0))
    return k, k + len(nom)


def config():
    try: return json.load(open(CFG, encoding='utf-8'))
    except Exception: return {}


def guardar_config(c):
    try:
        os.makedirs(os.path.dirname(CFG), exist_ok=True); json.dump(c, open(CFG, 'w', encoding='utf-8'), indent=1)
    except Exception: pass


# ---------------------------------------------------------------- pestana de edicion
class Editor(ttk.Frame):
    def __init__(self, master, app, path=None, texto='', sugerido=None, solo_lectura=False):
        super().__init__(master)
        self.app, self.path, self.sugerido, self._job = app, path, sugerido, None
        self.nums = tk.Canvas(self, width=46, bg='#f2f2f2', highlightthickness=0)
        self.text = tk.Text(self, wrap='none', undo=True, maxundo=-1, font=app.fuente, bg='#ffffff', fg='#1e1e1e',
                            insertbackground='#000000', selectbackground='#cce4ff', borderwidth=0, padx=8, pady=6,
                            tabs=(app.fuente.measure('    '),))
        ys = ttk.Scrollbar(self, orient='vertical', command=self._yview)
        xs = ttk.Scrollbar(self, orient='horizontal', command=self.text.xview)
        self.text.configure(yscrollcommand=lambda a, b: (ys.set(a, b), self.numeros()), xscrollcommand=xs.set)
        self.nums.grid(row=0, column=0, sticky='ns'); self.text.grid(row=0, column=1, sticky='nsew')
        ys.grid(row=0, column=2, sticky='ns'); xs.grid(row=1, column=1, sticky='ew')
        self.rowconfigure(0, weight=1); self.columnconfigure(1, weight=1)
        for tag, (col, estilo) in COLOR.items():
            f = app.fuente_b if estilo == 'bold' else app.fuente_i if estilo == 'italic' else app.fuente
            self.text.tag_configure(tag, foreground=col, font=f)
        self.text.tag_configure('error', background='#ffe1e1')
        self.text.tag_configure('buscado', background='#fff2a8')
        self.text.tag_configure('enlace', background='#dbe8fb')   # linea que corresponde a lo elegido en el ladder/tabla
        self.text.insert('1.0', texto)
        self.text.edit_reset(); self.text.edit_modified(False)
        if solo_lectura: self.text.configure(state='disabled', bg='#fbfbf7')
        self.text.bind('<<Modified>>', self._modificado)
        self.text.bind('<KeyRelease>', self._tecla)
        self.text.bind('<ButtonRelease-1>', lambda e: self.app.estado_cursor())
        self.text.bind('<Configure>', lambda e: self.numeros())
        self.text.bind('<Tab>', self._tab)
        self.text.bind('<Return>', self._enter)
        for k, f in app.atajos.items():
            self.text.bind(k, lambda e, f=f: (f(), 'break')[1])
        self.resaltar()

    # ---- apariencia
    def _yview(self, *a):
        self.text.yview(*a); self.numeros()

    def numeros(self):
        c = self.nums; c.delete('all'); i = self.text.index('@0,0'); ult = None
        while i != ult:
            d = self.text.dlineinfo(i)
            if d is None: break
            c.create_text(40, d[1] + d[3] / 2, anchor='e', text=i.split('.')[0], font=self.app.fuente_chica, fill='#9a9a9a')
            ult, i = i, self.text.index(f'{i}+1line')

    def _tecla(self, e=None):
        if self._job: self.after_cancel(self._job)
        self._job = self.after(180, self.resaltar)
        self.numeros(); self.app.estado_cursor()

    def _tab(self, e):
        self.text.insert('insert', '    '); return 'break'

    def _enter(self, e):
        linea = self.text.get('insert linestart', 'insert')
        sangria = re.match(r'[ \t]*', linea).group(0)
        self.text.insert('insert', '\n' + sangria); self.text.see('insert'); self._tecla(); return 'break'

    def _modificado(self, e=None):
        self.app.titulos()

    def modificado(self):
        return bool(self.text.edit_modified())

    def contenido(self):
        return self.text.get('1.0', 'end-1c')

    def nombre(self):
        return os.path.basename(self.path or self.sugerido or 'sin_titulo.pitxin')

    def resaltar(self):
        t = self.text
        for tag in COLOR: t.tag_remove(tag, '1.0', 'end')
        for n, linea in enumerate(t.get('1.0', 'end-1c').split('\n'), 1):
            cuerpo, com = linea, None
            q = [m.span() for m in re.finditer(r'"[^"]*"', linea)]
            for k, ch in enumerate(linea):
                if ch == '#' and not any(a <= k < b for a, b in q): cuerpo, com = linea[:k], k; break
            ponga = lambda tag, a, b: t.tag_add(tag, f'{n}.{a}', f'{n}.{b}')
            pal = cuerpo.split()
            if pal and (pal[0] in CLAVES or pal[0] == '---'):
                m = re.match(r'\s*\S+', cuerpo); ponga('clave', m.start() + len(m.group(0)) - len(pal[0]), m.end())
            cab = cabeza(cuerpo)
            if cab: ponga('cabeza', *cab)
            if pal and pal[0] in ('seq', 'test', 'reg', 'pres', 'presostato'):
                for m in re.finditer(r'\b\w+[+-]', cuerpo): ponga('mov', *m.span())
            for m in re.finditer(r'@-?\d+(?:,-?\d+)?(?:-\d+)?|\[\s*\d+(?:\.\d+)?\s*s\s*\]|\b\d+(?:\.\d+)?(?:s|%|bar|mm)?\b(?![+-])',
                                 cuerpo):
                ponga('num', *m.span())
            for m in re.finditer(r"[|()']|\bx\d+|->", cuerpo): ponga('op', *m.span())
            for m in re.finditer(r'\b(' + '|'.join(TIPOS) + r')\b', cuerpo):      # despues de los numeros (53, 53c...)
                if pal and pal[0] in ('cil', 'metodo', 'ciclo', 'reg', 'memorias', 'plc') or m.group(1) == 'off':
                    t.tag_remove('num', f'{n}.{m.start()}', f'{n}.{m.end()}'); ponga('tipo', *m.span())
            for a, b in q: ponga('cad', a, b)
            if com is not None: ponga('com', com, len(linea))

    def ir_a(self, n, marcar=True):
        self.text.see(f'{n}.0'); self.text.mark_set('insert', f'{n}.0'); self.text.focus_set()
        if marcar: self.text.tag_add('error', f'{n}.0', f'{n}.0 lineend+1c')
        self.app.estado_cursor()


# ---------------------------------------------------------------- consola
class Consola(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app, self.k = app, 0
        self.text = tk.Text(self, height=11, font=app.fuente_chica, bg='#1b1d23', fg='#d6d6d6', borderwidth=0,
                            padx=8, pady=6, wrap='word', state='disabled', insertbackground='#d6d6d6')
        ys = ttk.Scrollbar(self, orient='vertical', command=self.text.yview); self.text.configure(yscrollcommand=ys.set)
        self.text.grid(row=0, column=0, sticky='nsew'); ys.grid(row=0, column=1, sticky='ns')
        self.rowconfigure(0, weight=1); self.columnconfigure(0, weight=1)
        for tag, col in dict(ok='#4ec97b', err='#ff6b6b', av='#e5c07b', dim='#7f848e', info='#61afef', seq='#c678dd').items():
            self.text.tag_configure(tag, foreground=col)
        self.text.tag_configure('link', underline=True)
        # resultado de la compilacion (arriba de la consola): titulo, secciones, valores y acciones con clic
        self.text.tag_configure('titulo', foreground='#ffffff', font=app.fuente_b, spacing1=4, spacing3=2)
        self.text.tag_configure('seccion', foreground='#61afef', font=app.fuente_b, spacing1=8, spacing3=2)
        self.text.tag_configure('valor', foreground='#ffffff')
        self.text.tag_configure('accion', foreground='#61afef', underline=True)
        self.text.tag_configure('grande', font=app.fuente_b)

    def limpiar(self):
        self.text.configure(state='normal'); self.text.delete('1.0', 'end'); self.text.configure(state='disabled')

    def partes(self, *trozos):
        """Una linea hecha de trozos (texto, estilos, accion): con accion, el trozo se pulsa como un enlace."""
        self.text.configure(state='normal')
        for texto, estilos, accion in trozos:
            tg = tuple(estilos or ())
            if accion:
                self.k += 1; nom = f'a{self.k}'; tg += ('accion', nom)
                self.text.tag_bind(nom, '<Button-1>', lambda e, a=accion: a())
                self.text.tag_bind(nom, '<Enter>', lambda e: self.text.configure(cursor='hand2'))
                self.text.tag_bind(nom, '<Leave>', lambda e: self.text.configure(cursor=''))
            self.text.insert('end', texto, tg)
        self.text.insert('end', '\n'); self.text.configure(state='disabled')

    def escribir(self, s, editor=None, tag=None):
        self.text.configure(state='normal')
        for linea in s.splitlines():
            t = tag or ('err' if re.search(r'ERROR|FALLA|Traceback|Error', linea) else
                        'ok' if re.match(r'\s*(OK|test .* OK)', linea) else 'av' if 'aviso' in linea else
                        'seq' if re.match(r'\s*(seq|sim)\b', linea) else None)
            ini = self.text.index('end-1c')
            self.text.insert('end', linea + '\n', (t,) if t else ())
            for m in re.finditer(r'linea (\d+)', linea):
                if editor is None: continue
                self.k += 1; nom = f'l{self.k}'
                self.text.tag_add(nom, f'{ini}+{m.start()}c', f'{ini}+{m.end()}c'); self.text.tag_add('link', f'{ini}+{m.start()}c', f'{ini}+{m.end()}c')
                self.text.tag_bind(nom, '<Button-1>', lambda e, ed=editor, n=int(m.group(1)): self.app.ir_a(ed, n))
                self.text.tag_bind(nom, '<Enter>', lambda e: self.text.configure(cursor='hand2'))
                self.text.tag_bind(nom, '<Leave>', lambda e: self.text.configure(cursor=''))
        self.text.see('end'); self.text.configure(state='disabled')


class Pista:
    """Explicacion corta que aparece al dejar el raton sobre un control."""
    def __init__(self, w, texto, fuente=None):
        self.w, self.texto, self.fuente, self.tip, self.job = w, texto, fuente, None, None
        w.bind('<Enter>', self._programar, add='+'); w.bind('<Leave>', self._ocultar, add='+')
        w.bind('<ButtonPress>', self._ocultar, add='+')

    def _programar(self, e=None):
        self._ocultar(); self.job = self.w.after(450, self._mostrar)

    def _mostrar(self):
        self.job = None
        x, y = self.w.winfo_rootx() + 6, self.w.winfo_rooty() + self.w.winfo_height() + 4
        self.tip = t = tk.Toplevel(self.w); t.wm_overrideredirect(True); t.wm_geometry(f'+{x}+{y}')
        tk.Label(t, text=self.texto, bg='#ffffe8', fg='#24292f', relief='solid', borderwidth=1, padx=7, pady=4,
                 justify='left', wraplength=420, font=self.fuente).pack()

    def _ocultar(self, e=None):
        if self.job: self.w.after_cancel(self.job); self.job = None
        if self.tip: self.tip.destroy(); self.tip = None


# ---------------------------------------------------------------- aplicacion
class Studio(tk.Tk):
    def __init__(self, archivos=()):
        super().__init__()
        self.cfg = config()
        self.title(APP); self.geometry(self._geometria(self.cfg.get('geometria', '1180x780')))
        if self.cfg.get('maximizada', True): self.after(10, lambda: self.state('zoomed'))
        try: self.iconbitmap(os.path.join(HERE, 'pitxin.ico'))
        except Exception: pass
        from tkinter import font as tkfont
        base = 'Consolas' if 'Consolas' in tkfont.families() else 'Courier New'
        self.fuente = tkfont.Font(family=base, size=11)
        self.fuente_b = tkfont.Font(family=base, size=11, weight='bold')
        self.fuente_i = tkfont.Font(family=base, size=11, slant='italic')
        self.fuente_chica = tkfont.Font(family=base, size=10)
        ui = 'Segoe UI' if 'Segoe UI' in tkfont.families() else 'Arial'
        self.f = dict(n=tkfont.Font(family=ui, size=10), b=tkfont.Font(family=ui, size=10, weight='bold'),
                      s=tkfont.Font(family=ui, size=9), g=tkfont.Font(family=ui, size=13, weight='bold'),
                      m=tkfont.Font(family=base, size=10), h1=tkfont.Font(family=ui, size=18, weight='bold'),
                      h2=tkfont.Font(family=ui, size=14, weight='bold'), h3=tkfont.Font(family=ui, size=11, weight='bold'))
        st = ttk.Style(self)
        if 'vista' in st.theme_names(): st.theme_use('vista')
        self._menu(); self._barra()
        pie = ttk.Frame(self); pie.pack(fill='x', side='bottom')     # barra de estado: resultado en color + mensaje
        self.resultado = tk.Label(pie, anchor='w', padx=8, font=self.f['b'], bg=pie.winfo_toplevel()['bg'])
        self.resultado.pack(side='left')
        self.estado = ttk.Label(pie, anchor='w', padding=(8, 2)); self.estado.pack(side='left', fill='x', expand=True)
        self.panel = ttk.PanedWindow(self, orient='vertical')
        self.tabs = ttk.Notebook(self.panel)
        self.abajo = ttk.Notebook(self.panel)                  # resultados: diagrama, diseno, simulacion... y consola
        self.consola = Consola(self.abajo, self)
        self.v_pasos, self.v_diseno, self.v_sim = V.Lienzo(self.abajo), V.Diseno(self.abajo, self.f), V.Lienzo(self.abajo)
        self.v_circ = VC.Circuito(self.abajo, self.f)
        self.v_ladder, self.v_tabla = VP.Ladder(self.abajo, self.f), VP.TablaES(self.abajo, self.f)
        self.v_ladder.al_elegir = self.enlazar_linea       # clic en un rung -> su linea en el editor
        self.v_tabla.al_elegir = self.ir_a_senal           # doble clic en una senal -> donde se declara
        self.v_circ.al_elegir_rung = self.enlazar_linea    # tambien el ladder en vivo del circuito
        self.vistas = [('pasos', self.v_pasos, 'Diagrama de pasos'),
                       ('diseno', self.v_diseno, 'Diseño del mando'), ('sim', self.v_sim, 'Simulación'),
                       ('circuito', self.v_circ, 'Circuito en vivo'), ('ladder', self.v_ladder, 'Ladder (PLC)'),
                       ('tabla', self.v_tabla, 'Tabla de E/S'), ('consola', self.consola, 'Consola')]
        for _, w, t in self.vistas:
            self.abajo.add(w, text=t)
        self.v_pasos.mensaje('Compila (F5) para ver el diagrama de pasos: la posición de cada cilindro en cada paso '
                             'de la secuencia y lo que habilita cada movimiento.', self.f)
        self.v_sim.mensaje('Compila (F5) para ver la simulación: posición de cada cilindro y señales en el tiempo. '
                           'Pasa el ratón por la gráfica para ver el estado en cada instante.', self.f)
        self.abajo.bind('<<NotebookTabChanged>>', lambda e: self._pestana_resultados())
        for L in (self.v_pasos, self.v_sim): L.c.bind('<Configure>', lambda e: self._programar_redibujo())
        self._job_redibujo = None
        cerrar = ttk.Button(self.abajo, text='✕  Cerrar panel', command=lambda: self.panel_resultados(False))
        cerrar.place(relx=1.0, x=-4, y=-1, anchor='ne')          # cierra el panel (se reabre con Ctrl+J)
        self.panel.add(self.tabs, weight=3); self.panel.add(self.abajo, weight=2)
        self.panel.pack(fill='both', expand=True)
        self.resultados = None
        self.tabs.bind('<<NotebookTabChanged>>', lambda e: (self.titulos(), self.estado_cursor()))
        self.protocol('WM_DELETE_WINDOW', self.salir)
        self.ocupado, self.cola = False, queue.Queue()
        self.after(100, self._revisar_cola)
        for a in archivos: self.abrir(a)
        if not self.tabs.tabs(): self.nuevo()
        self.consola.escribir(f'{APP} {VERSION}: F5 compilar · F6 abrir en FluidSIM · F7 simular · F8 expandir seq · '
                              'Ctrl+E exportar al PLC (.L5X) · Ctrl+D decompilar .ct · F1 ayuda y archivos de prueba',
                              tag='dim')
        self.consola.escribir(DERECHOS, tag='dim')
        self.abajo.select(self.consola)                    # al abrir se ve la consola

    # ---- menus y barra
    def _menu(self):
        m = tk.Menu(self); self.config(menu=m)
        a = tk.Menu(m, tearoff=0); m.add_cascade(label='Archivo', menu=a)
        a.add_command(label='Nuevo', accelerator='Ctrl+N', command=self.nuevo)
        a.add_command(label='Abrir...', accelerator='Ctrl+O', command=self.abrir_dialogo)
        a.add_command(label='Decompilar .ct...', accelerator='Ctrl+D', command=self.decompilar_dialogo)
        a.add_command(label='Exportar al PLC Allen-Bradley (.L5X)...', accelerator='Ctrl+E', command=self.exportar_plc)
        self.recientes = tk.Menu(a, tearoff=0); a.add_cascade(label='Recientes', menu=self.recientes)
        a.add_separator()
        a.add_command(label='Guardar', accelerator='Ctrl+S', command=lambda: self.guardar(self.actual()))
        a.add_command(label='Guardar como...', accelerator='Ctrl+Mayus+S', command=lambda: self.guardar(self.actual(), como=True))
        a.add_command(label='Cerrar pestaña', accelerator='Ctrl+W', command=self.cerrar)
        a.add_separator(); a.add_command(label='Salir', command=self.salir)
        e = tk.Menu(m, tearoff=0); m.add_cascade(label='Editar', menu=e)
        e.add_command(label='Deshacer', accelerator='Ctrl+Z', command=lambda: self._txt('edit_undo'))
        e.add_command(label='Rehacer', accelerator='Ctrl+Y', command=lambda: self._txt('edit_redo'))
        e.add_separator(); e.add_command(label='Buscar...', accelerator='Ctrl+F', command=self.buscar)
        e.add_command(label='Ir a la línea...', accelerator='Ctrl+G', command=self.ir_linea)
        e.add_command(label='Comentar / descomentar', accelerator='Ctrl+K', command=self.comentar)
        x = tk.Menu(m, tearoff=0); m.add_cascade(label='Ejecutar', menu=x)
        x.add_command(label='Compilar', accelerator='F5', command=self.compilar)
        x.add_command(label='Compilar y abrir en FluidSIM', accelerator='F6', command=lambda: self.compilar(abrir=True))
        x.add_command(label='Simular (eventos de la barra)', accelerator='F7', command=self.simular)
        x.add_command(label='Expandir seq a PITXIN', accelerator='F8', command=self.expandir)
        x.add_separator(); x.add_command(label='Ruta de FluidSIM...', command=self.ruta_fluidsim)
        v = tk.Menu(m, tearoff=0); m.add_cascade(label='Ver', menu=v)
        self.var_panel = tk.BooleanVar(value=True)
        v.add_checkbutton(label='Consola y resultados', accelerator='Ctrl+J', variable=self.var_panel,
                          command=lambda: self.panel_resultados(self.var_panel.get()))
        v.add_command(label='Resultados grandes / normales', accelerator='F9', command=self.agrandar)
        v.add_separator()
        for clave, t in (('pasos', 'Diagrama de pasos'), ('diseno', 'Diseño del mando'), ('sim', 'Simulación'),
                         ('circuito', 'Circuito en vivo'), ('ladder', 'Ladder (PLC)'), ('tabla', 'Tabla de E/S'),
                         ('consola', 'Consola')):
            v.add_command(label=t, command=lambda k=clave: self.ir(k))
        h = tk.Menu(m, tearoff=0); m.add_cascade(label='Ayuda', menu=h)   # los archivos de prueba viven en la ayuda
        h.add_command(label='Guía de PITXIN', accelerator='F1', command=self.ayuda)
        ej = tk.Menu(h, tearoff=0); h.add_cascade(label='Archivos de prueba', menu=ej)
        for f in sorted(glob.glob(os.path.join(HERE, 'ejemplos', '*.pitxin'))):
            ej.add_command(label=os.path.splitext(os.path.basename(f))[0].replace('_', ' '),
                           command=lambda f=f: self.abrir_ejemplo(f))
        h.add_separator(); h.add_command(label='Acerca de', command=self.acerca_de)
        self.atajos = {'<Control-n>': self.nuevo, '<Control-o>': self.abrir_dialogo, '<Control-d>': self.decompilar_dialogo,
                       '<Control-s>': lambda: self.guardar(self.actual()), '<Control-S>': lambda: self.guardar(self.actual(), como=True),
                       '<Control-w>': self.cerrar, '<F5>': self.compilar, '<F6>': lambda: self.compilar(abrir=True),
                       '<F7>': self.simular, '<F8>': self.expandir, '<F1>': self.ayuda, '<Control-f>': self.buscar,
                       '<Control-g>': self.ir_linea, '<Control-k>': self.comentar,
                       '<Control-y>': lambda: self._txt('edit_redo'), '<F9>': self.agrandar,
                       '<Control-j>': lambda: self.panel_resultados(None), '<Control-e>': self.exportar_plc}
        for k, f in self.atajos.items():
            self.bind_all(k, lambda e, f=f: (f(), 'break')[1])
        self._recientes()

    def _barra(self):
        b = ttk.Frame(self, padding=(6, 4)); b.pack(fill='x')
        self.botones = []
        fp = self.f['s']
        sep = lambda: ttk.Separator(b, orient='vertical').pack(side='left', fill='y', padx=6)
        for txt, f, pista in (
                ('Nuevo', self.nuevo, 'Programa nuevo  (Ctrl+N)'),
                ('Abrir', self.abrir_dialogo, 'Abrir un programa .pitxin o un circuito .ct de FluidSIM  (Ctrl+O)'),
                ('Guardar', lambda: self.guardar(self.actual()), 'Guardar el programa  (Ctrl+S)'),
                (None, None, None),
                ('Compilar  F5', self.compilar,
                 'Crea el circuito, corre los test y muestra los resultados abajo. Los archivos que deja dependen de '
                 '"Salida".  (F5)'),
                ('Abrir en FluidSIM  F6', lambda: self.compilar(abrir=True), 'Compila y abre el circuito en FluidSIM  (F6)'),
                ('Expandir seq  F8', self.expandir,
                 'Muestra en una pestaña nueva el mando completo que el compilador diseña desde la secuencia  (F8)'),
                ('Exportar .L5X  Ctrl+E', self.exportar_plc,
                 'Guarda el programa del PLC del laboratorio (.L5X de Studio 5000) donde tú elijas  (Ctrl+E)'),
                ('Decompilar .ct', self.decompilar_dialogo,
                 'Convierte un circuito .ct de FluidSIM en PITXIN para editarlo  (Ctrl+D)')):
            if txt is None: sep(); continue
            w = ttk.Button(b, text=txt, command=f); w.pack(side='left', padx=2); self.botones.append(w)
            Pista(w, pista, fp)
        sep()
        # salida: que archivos deja F5 (FluidSIM con reles; + .L5X del laboratorio; o el paquete OPC sin reles)
        ttk.Label(b, text='Salida:').pack(side='left')
        nombres = [t for _, t in VP.DESTINOS]
        actual = dict(VP.DESTINOS).get(self.cfg.get('destino', 'reles'), nombres[0])
        self.destino = ttk.Combobox(b, values=nombres, state='readonly', width=25); self.destino.set(actual)
        self.destino.pack(side='left', padx=3)
        self.destino.bind('<<ComboboxSelected>>', lambda e: self._cambio_destino())
        Pista(self.destino, 'Qué archivos deja Compilar junto a tu programa:\n'
                            '• FluidSIM con relés: el .ct (PC1).\n'
                            '• PLC del laboratorio: además el .L5X para Studio 5000 con las E/S del L32E (PC2).\n'
                            '• FluidSIM + PLC (OPC): además _OPC.ct, _OPC.L5X y _OPC.txt de la guía OPC, y prueba los '
                            'test con el PLC emulado.\nLas pestañas de abajo se ven igual con cualquier salida.', fp)
        sep()
        ttk.Label(b, text='Simular con:').pack(side='left')
        self.eventos = ttk.Entry(b, width=22); self.eventos.pack(side='left', padx=3)
        Pista(self.eventos, 'Qué se pulsa en la simulación (F7):\n'
                            '• S1  pulsa S1 un momento\n• S1=1  deja S1 encendido (interruptor)\n'
                            '• S4, S0=1@5  pulsa S4 y a los 5 s acciona S0\n'
                            'Vacío: usa los eventos de tu primera línea test (o la marcha).', fp)
        w = ttk.Button(b, text='Simular  F7', command=self.simular); w.pack(side='left', padx=2); self.botones.append(w)
        Pista(w, 'Simula el circuito con los eventos escritos y muestra la gráfica en la pestaña Simulación  (F7)', fp)
        self.btn_panel = ttk.Button(b, text='Ocultar resultados  Ctrl+J', command=lambda: self.panel_resultados(None))
        self.btn_panel.pack(side='right', padx=2)
        Pista(self.btn_panel, 'Oculta o muestra el panel de resultados para escribir con más espacio  (Ctrl+J)', fp)

    def destino_actual(self):
        t = self.destino.get()
        return next((k for k, n in VP.DESTINOS if n == t), 'reles')

    def _cambio_destino(self):
        d = self.destino_actual()
        self.cfg['destino'] = d; guardar_config(self.cfg)
        self.estado.configure(text={'reles': 'Salida: FluidSIM con relés (Compilar deja el .ct)',
                                    'lab': 'Salida: PLC del laboratorio (Compilar deja el .ct y el .L5X del L32E)',
                                    'opc': 'Salida: FluidSIM + PLC por OPC (Compilar deja _OPC.ct, _OPC.L5X y la tabla '
                                           '_OPC.txt)'}[d])
        if self.v_ladder.datos: self.v_ladder.mostrar(self.v_ladder.datos, d)

    def _recientes(self):
        self.recientes.delete(0, 'end')
        for f in self.cfg.get('recientes', []):
            self.recientes.add_command(label=f, command=lambda f=f: self.abrir(f))

    def _txt(self, metodo):
        ed = self.actual()
        if ed:
            try: getattr(ed.text, metodo)()
            except tk.TclError: pass
            ed.resaltar()

    # ---- pestanas
    def actual(self):
        t = self.tabs.select()
        w = self.nametowidget(t) if t else None
        return w if isinstance(w, Editor) else None

    def editores(self):
        return [w for w in (self.nametowidget(t) for t in self.tabs.tabs()) if isinstance(w, Editor)]

    def agrandar(self):
        """Alterna el panel de resultados entre normal y grande."""
        self.panel_resultados(True)
        alto = self.panel.winfo_height()
        pos = self.panel.sashpos(0)
        self.panel.sashpos(0, int(alto * 0.22) if pos > alto * 0.3 else int(alto * 0.55))

    def panel_resultados(self, mostrar=None):
        """Muestra u oculta el panel de consola y resultados (None = alternar)."""
        visible = str(self.abajo) in [str(p) for p in self.panel.panes()]
        if mostrar is None: mostrar = not visible
        if mostrar and not visible:
            self.panel.add(self.abajo, weight=2); self.update_idletasks()
            self.panel.sashpos(0, int(self.panel.winfo_height() * 0.58))
        elif not mostrar and visible:
            self.panel.forget(self.abajo)
        self.var_panel.set(mostrar)
        self.btn_panel.configure(text=('Ocultar' if mostrar else 'Mostrar') + ' resultados  Ctrl+J')

    def ir(self, clave):
        """Muestra una vista de resultados por su nombre (pasos, diseno, sim, circuito, ladder, tabla, consola)."""
        self.panel_resultados(True)
        w = next(w for k, w, _ in self.vistas if k == clave)
        self.abajo.select(w)

    def vista_actual(self):
        sel = self.abajo.select()
        return next((k for k, w, _ in self.vistas if str(w) == sel), None)

    def _pestana(self, ed):
        self.tabs.add(ed, text=ed.nombre()); self.tabs.select(ed); ed.text.focus_set(); self.titulos()
        return ed

    def titulos(self):
        for ed in self.editores():
            self.tabs.tab(ed, text=ed.nombre() + (' *' if ed.modificado() else ''))
        ed = self.actual()
        self.title(f'{APP} - {ed.path or ed.nombre()}' if ed else APP)

    def estado_cursor(self):
        ed = self.actual()
        if not ed: return
        l, c = ed.text.index('insert').split('.')
        self.estado.configure(text=f'Línea {l}, columna {int(c) + 1}   ·   '
                                   f'{os.path.basename(ed.path) if ed.path else "(sin guardar)"}')
        self.v_ladder.resaltar_linea(int(l))               # el rung de esa linea se marca en el ladder

    def enlazar_linea(self, n):
        """Marca en el editor la linea n (la del rung o la senal elegida) y la trae a la vista."""
        ed = self.actual()
        if not ed or not n: return
        t = ed.text
        t.tag_remove('enlace', '1.0', 'end'); t.tag_add('enlace', f'{n}.0', f'{n}.0 lineend+1c')
        t.see(f'{n}.0'); t.mark_set('insert', f'{n}.0')
        self.estado.configure(text=f'Línea {n} del programa')

    def ir_a_senal(self, nombre):
        """Doble clic en la tabla de E/S: la linea donde se declara la senal (cil, puls, inter, sel, pres o su bobina)."""
        ed = self.actual()
        if not ed: return
        lineas = ed.contenido().splitlines()
        pal = re.compile(rf'(?<![\w.]){re.escape(nombre)}(?![\w])')
        for patron in (r'^\s*(cil|puls|inter|sel|pres|presostato|marcha|paro|emergencia)\b', r'^\s*(\w+\s+)?\w+.*='):
            for k, l in enumerate(lineas, 1):
                cuerpo = l.split('#', 1)[0]
                if re.match(patron, cuerpo) and pal.search(cuerpo.split('=', 1)[0] if '=' in cuerpo else cuerpo):
                    self.enlazar_linea(k); return
        for k, l in enumerate(lineas, 1):
            if pal.search(l.split('#', 1)[0]): self.enlazar_linea(k); return
        self.estado.configure(text=f'{nombre} no aparece escrito en el programa (lo agrega el nivel seq)')

    def mostrar_en_carpeta(self, ruta):
        try: subprocess.Popen(['explorer', '/select,', os.path.normpath(ruta)])
        except Exception as e: self.consola.escribir(f'no pude abrir la carpeta: {e}', tag='err')

    def abrir_archivo(self, ruta):
        try: os.startfile(ruta)
        except Exception as e: self.consola.escribir(f'no pude abrir {ruta}: {e}', tag='err')

    def nuevo(self, texto=NUEVO, sugerido=None):
        return self._pestana(Editor(self.tabs, self, texto=texto, sugerido=sugerido))

    def abrir_dialogo(self):
        f = filedialog.askopenfilename(title='Abrir', filetypes=[('PITXIN o FluidSIM', '*.pitxin *.ct'), ('PITXIN', '*.pitxin'),
                                                                ('FluidSIM', '*.ct'), ('Todos', '*.*')],
                                       initialdir=self.cfg.get('carpeta', DOCS if os.path.isdir(DOCS) else None))
        if f: self.abrir(f)

    def abrir(self, f):
        f = os.path.abspath(f)
        if not os.path.exists(f): self.consola.escribir(f'no existe {f}', tag='err'); return
        if f.lower().endswith('.ct'): return self.decompilar(f)
        for ed in self.editores():
            if ed.path and os.path.normcase(ed.path) == os.path.normcase(f): self.tabs.select(ed); return ed
        try: texto = open(f, encoding='utf-8').read()
        except UnicodeDecodeError: texto = open(f, encoding='latin-1').read()
        self._reciente(f)
        return self._pestana(Editor(self.tabs, self, path=f, texto=texto))

    def abrir_ejemplo(self, f):
        self.nuevo(open(f, encoding='utf-8').read(), sugerido=os.path.basename(f))

    def _reciente(self, f):
        r = [f] + [x for x in self.cfg.get('recientes', []) if os.path.normcase(x) != os.path.normcase(f)]
        self.cfg['recientes'] = r[:10]; self.cfg['carpeta'] = os.path.dirname(f); guardar_config(self.cfg); self._recientes()

    def guardar(self, ed, como=False):
        if ed is None: return False
        if ed.text.cget('state') == 'disabled': return False
        if como or not ed.path:
            os.makedirs(DOCS, exist_ok=True)
            f = filedialog.asksaveasfilename(title='Guardar como', defaultextension='.pitxin',
                                             filetypes=[('PITXIN', '*.pitxin')], initialfile=ed.nombre(),
                                             initialdir=self.cfg.get('carpeta', DOCS))
            if not f: return False
            ed.path = os.path.abspath(f)
        open(ed.path, 'w', encoding='utf-8', newline='\n').write(ed.contenido())
        ed.text.edit_modified(False); self._reciente(ed.path); self.titulos(); self.estado_cursor()
        return True

    def cerrar(self, ed=None):
        if ed is None:
            t = self.tabs.select()
            if not t: return True
            ed = self.nametowidget(t)
            if not isinstance(ed, Editor):                     # pestana de ayuda
                self.tabs.forget(ed); ed.destroy(); self.titulos(); return True
        if ed.modificado():
            r = messagebox.askyesnocancel(APP, f'{ed.nombre()} tiene cambios. ¿Guardar antes de cerrar?')
            if r is None or (r and not self.guardar(ed)): return False
        self.tabs.forget(ed); ed.destroy(); self.titulos()
        return True

    def salir(self):
        for ed in self.editores():
            if not self.cerrar(ed): return
        self.cfg['maximizada'] = self.state() == 'zoomed'
        if not self.cfg['maximizada']: self.cfg['geometria'] = self.geometry()
        guardar_config(self.cfg); self.destroy()

    def _geometria(self, g):
        """Tamano y posicion guardados, recortados para que la ventana quepa en la pantalla."""
        m = re.fullmatch(r'(\d+)x(\d+)(?:([+-]-?\d+)([+-]-?\d+))?', g or '')
        if not m: return '1180x780'
        W, H = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(int(m.group(1)), W - 40), min(int(m.group(2)), H - 80)
        x = min(max(int(m.group(3) or 40), 0), max(0, W - w)); y = min(max(int(m.group(4) or 30), 0), max(0, H - h - 40))
        return f'{w}x{h}+{x}+{y}'

    # ---- edicion
    def ir_a(self, ed, n):
        if ed in self.editores(): self.tabs.select(ed); ed.ir_a(n)

    def buscar(self):
        ed = self.actual()
        if not ed: return
        w = tk.Toplevel(self); w.title('Buscar'); w.transient(self); w.resizable(False, False)
        e = ttk.Entry(w, width=34); e.pack(side='left', padx=6, pady=6); e.focus_set()
        if ed.text.tag_ranges('sel'): e.insert(0, ed.text.get('sel.first', 'sel.last'))
        def sig(ev=None):
            s = e.get()
            if not s: return
            ed.text.tag_remove('buscado', '1.0', 'end')
            i = ed.text.search(s, 'insert+1c', nocase=True, stopindex='end') or ed.text.search(s, '1.0', nocase=True, stopindex='end')
            if i:
                fin = f'{i}+{len(s)}c'; ed.text.tag_add('buscado', i, fin); ed.text.mark_set('insert', i); ed.text.see(i)
                self.estado_cursor()
        ttk.Button(w, text='Siguiente', command=sig).pack(side='left', padx=4); e.bind('<Return>', sig)
        w.bind('<Escape>', lambda ev: w.destroy())

    def ir_linea(self):
        ed = self.actual()
        if not ed: return
        from tkinter import simpledialog
        n = simpledialog.askinteger(APP, 'Ir a la línea:', parent=self, minvalue=1)
        if n: ed.ir_a(n, marcar=False)

    def comentar(self):
        ed = self.actual()
        if not ed: return
        t = ed.text
        a, b = (t.index('sel.first'), t.index('sel.last')) if t.tag_ranges('sel') else (t.index('insert'), t.index('insert'))
        l0, l1 = int(a.split('.')[0]), int(b.split('.')[0])
        lineas = [t.get(f'{n}.0', f'{n}.end') for n in range(l0, l1 + 1)]
        quitar = all(re.match(r'\s*#', l) or not l.strip() for l in lineas)
        for n, l in zip(range(l0, l1 + 1), lineas):
            if quitar: nuevo = re.sub(r'^(\s*)# ?', r'\1', l)
            elif l.strip(): nuevo = '# ' + l
            else: continue
            t.delete(f'{n}.0', f'{n}.end'); t.insert(f'{n}.0', nuevo)
        ed.resaltar()

    # ---- compilar, simular, expandir, decompilar
    def _ocupar(self, si):
        self.ocupado = si
        for b in self.botones: b.configure(state='disabled' if si else 'normal')
        self.configure(cursor='watch' if si else '')

    def _limpiar_errores(self, ed):
        ed.text.tag_remove('error', '1.0', 'end')

    def compilar(self, abrir=False, eventos=None):
        ed = self.actual()
        if not ed or self.ocupado: return
        if ed.text.cget('state') == 'disabled': return
        if (ed.modificado() or not ed.path) and not self.guardar(ed): return
        self.panel_resultados(True)                            # al compilar el panel siempre se ve
        self._limpiar_errores(ed); self.consola.limpiar()
        self._cabecera = (f'> compilar {os.path.basename(ed.path)}   (carpeta: {os.path.dirname(ed.path)})'
                          + (f'   (eventos: {eventos})' if eventos else ''))
        self.consola.escribir(self._cabecera, tag='dim')
        self.resultado.configure(text='Compilando…', fg='#44546a'); self.estado.configure(text='')
        args = [ed.path] + (['--sim', eventos] if eventos else [])
        texto, barra, destino = ed.contenido(), self.eventos.get(), self.destino_actual()
        self._ocupar(True)
        def trabajo():
            buf, res, plc = io.StringIO(), None, None
            try:
                with contextlib.redirect_stdout(buf): rc = pitxin.main(args)
            except BaseException:
                buf.write(traceback.format_exc()); rc = 99
            if rc in (0, 2):                                   # datos para las pestanas de resultados
                try: res = V.analizar(texto, os.path.splitext(ed.path)[0] + '.ct', barra)
                except Exception: buf.write('\n(no pude preparar las graficas)\n' + traceback.format_exc())
                try: plc = VP.analizar(texto)                  # Ladder y Tabla de E/S (sin escribir archivos)
                except Exception: buf.write('\n(no pude preparar el ladder)\n' + traceback.format_exc())
                if destino != 'reles': self._exportar_destino(destino, ed.path, texto, buf)
                if plc and plc['opc']: plc['ct_plc'] = self._circuito_plc(ed.path, plc, destino, buf)
            self.cola.put((ed, buf.getvalue(), rc, abrir, res, plc, destino))
        threading.Thread(target=trabajo, daemon=True).start()

    def _circuito_plc(self, path, plc, destino, buf):
        """Circuito OPC para el modo PLC del Circuito en vivo: el _OPC.ct del destino OPC o uno temporal."""
        import tempfile
        ct = os.path.splitext(path)[0] + '_OPC.ct'
        if destino == 'opc' and os.path.exists(ct): return ct
        try:
            d = os.path.join(tempfile.gettempdir(), 'PITXIN_plc'); os.makedirs(d, exist_ok=True)
            return VP.modulo_opc().circuito(plc['opc'], os.path.join(d, os.path.basename(ct)))
        except Exception as e:
            buf.write(f'\n(sin modo PLC en el circuito en vivo: {e})\n'); return None

    def _exportar_destino(self, destino, path, texto, buf):
        """Junto al .ct de reles: el .L5X del laboratorio, o el paquete OPC (_OPC.ct, _OPC.L5X, _OPC.txt)."""
        base = os.path.splitext(path)[0]
        try:
            if destino == 'lab':
                f = base + '.L5X'
                rungs, avisos, _ = pitxin.exportar_l5x(texto, f)
                buf.write(f'\nPLC del laboratorio: OK {f}  [{len(rungs)} rungs, CompactLogix 1769-L32E]\n')
                for a in avisos: buf.write(f'   aviso: {a}\n')
            else:
                o = io.StringIO()
                with contextlib.redirect_stdout(o):
                    VP.modulo_opc().main([path, '--salida', os.path.dirname(path)])
                buf.write('\nFluidSIM + PLC (OPC):\n' + '\n'.join(l for l in o.getvalue().splitlines()
                                                                if not l.startswith('   [') and not re.match(r'\s+X', l)) + '\n')
        except Exception as e:
            buf.write(f'\nno pude exportar para el destino {destino}: {e}\n')

    def _revisar_cola(self):
        try:
            while True:
                x = self.cola.get_nowait()
                x() if callable(x) else self._fin(*x)
        except queue.Empty: pass
        self.after(100, self._revisar_cola)

    def _fin(self, ed, salida, rc, abrir, res=None, plc=None, destino='reles'):
        self._ocupar(False)
        if plc:
            self.v_ladder.mostrar(plc, destino); self.v_tabla.mostrar(plc)
        for m in re.finditer(r'linea (\d+)', salida if rc == 1 else ''):
            n = int(m.group(1)); ed.text.tag_add('error', f'{n}.0', f'{n}.0 lineend+1c')
        ct = os.path.splitext(ed.path)[0] + '.ct'
        d = self._datos_resumen(ed, salida, rc, res, plc)
        self.resultado.configure(text=d['corto'], fg=V.TONO[d['tono']][1])
        self._escribir_resultado(ed, d, salida)            # la consola: resultado ordenado y debajo el detalle
        if rc in (1, 99):
            self.estado.configure(text='Haz clic en "linea N" de la consola para ir al error' if rc == 1 else
                                  'Fallo interno: el detalle está en la consola')
            self.ir('consola')
        else:
            self.estado.configure(text=os.path.basename(ed.path))
            if res:
                alto = self.panel.winfo_height()
                if self.panel.sashpos(0) > alto * 0.36: self.panel.sashpos(0, int(alto * 0.34))  # mas sitio para ver
                self.mostrar_resultados(res)
            self.v_circ.preparar_plc((plc or {}).get('ct_plc'), plc)
            if os.path.exists(ct): self.v_circ.cargar(ct)
            self.ir(getattr(self, '_ver_al_terminar', None) or 'consola'); self._ver_al_terminar = None
            ct_opc = os.path.splitext(ed.path)[0] + '_OPC.ct'
            if abrir: self.abrir_fluidsim(ct_opc if destino == 'opc' and os.path.exists(ct_opc) else ct)

    def _escribir_resultado(self, ed, d, salida):
        """Consola tras compilar: arriba el resultado ordenado (estado, secuencia, cifras y archivos con acciones de un
        clic) y debajo el detalle del compilador, con los nombres de archivo cortos."""
        C = self.consola
        C.limpiar()
        tono = {'ok': 'ok', 'err': 'err', 'av': 'av'}.get(d['tono'], 'info')
        C.partes((f"━━  {d['nombre']}  " + '━' * max(6, 70 - len(d['nombre'])), ('titulo',), None))
        C.partes(('  ' + d['estado'], (tono, 'grande'), None))
        if d['titulo']: C.partes(('  ' + d['titulo'], ('dim',), None))
        if d['secuencia']:
            C.partes(('Secuencia', ('seccion',), None))
            C.partes(('  ' + d['secuencia'], ('seq', 'grande'), None))
        if d['cifras']:
            C.partes(('En cifras', ('seccion',), None))
            for et, valor, det in d['cifras']:
                C.partes(('  ' + f'{et} '.ljust(22, '·') + ' ', ('dim',), None), (valor.ljust(16), ('valor',), None),
                         (det, ('dim',), None))
        if d['archivos']:
            C.partes(('Archivos generados', ('seccion',), None))
            an = max(len(os.path.basename(r)) for r, _ in d['archivos']) + 3
            ad = max(len(x) for _, x in d['archivos']) + 3
            for ruta, desc in d['archivos']:
                trozos = [('  ' + os.path.basename(ruta).ljust(an), ('valor',), None), (desc.ljust(ad), ('dim',), None)]
                if ruta.lower().endswith('.ct'):
                    trozos += [('abrir en FluidSIM', (), lambda r=ruta: self.abrir_fluidsim(r)), ('   ', (), None)]
                if ruta.lower().endswith('.txt'):
                    trozos += [('abrir', (), lambda r=ruta: self.abrir_archivo(r)), ('   ', (), None)]
                trozos.append(('mostrar en la carpeta', (), lambda r=ruta: self.mostrar_en_carpeta(r)))
                C.partes(*trozos)
        C.partes(('Detalle del compilador', ('seccion',), None))
        C.escribir(getattr(self, '_cabecera', ''), tag='dim')
        carpeta = os.path.dirname(ed.path) + os.sep            # solo el nombre de cada archivo
        C.escribir(salida.replace(carpeta, ''), editor=ed)
        C.text.see('1.0')

    def _datos_resumen(self, ed, salida, rc, res, plc):
        """El resultado de la compilacion para la consola y la barra de estado, leido de la salida del compilador."""
        tests = re.findall(r'^\s*test (?!PLC emulado)(.+?) -> (OK|FALLA)', salida, re.M)   # los del compilador
        emul = re.findall(r'^test PLC emulado (.+?) -> (OK|DISTINTO)', salida, re.M)
        cir = re.search(r'(\d+) cilindros, (\d+) bobinas, (\d+) contactos \| avisos (\d+), solapes (\d+), cruces (\d+)', salida)
        malos = sum(1 for _, r in tests if r != 'OK') + sum(1 for _, r in emul if r != 'OK')
        problemas = sum(int(x) for x in cir.groups()[3:]) if cir else 0
        if rc == 1: tono, estado, corto = 'err', 'Hay un error en el programa: la consola dice en qué línea.', '✕ Error'
        elif rc == 99: tono, estado, corto = 'err', 'Fallo interno del compilador (detalle en la consola).', '✕ Fallo'
        elif malos: tono, estado, corto = 'err', f'Compilado, pero {malos} prueba(s) no dan la secuencia esperada.', \
            f'✕ {malos} test falla'
        elif problemas: tono, estado, corto = 'av', f'Compilado con {problemas} aviso(s) de dibujo: revisa la consola.', \
            '⚠ Con avisos'
        else:
            tono, corto = 'ok', '✓ Compilado'
            estado = 'Compilado sin problemas' + (f': {len(tests)} test OK' if tests else '') + \
                     (f', y {len(emul)} con el PLC emulado' if emul else '') + '.'
        if tests: corto += f'   ·   tests {len(tests) - sum(1 for _, r in tests if r != "OK")}/{len(tests)}'
        if emul: corto += f'   ·   PLC emulado {len(emul) - sum(1 for _, r in emul if r != "OK")}/{len(emul)}'
        pasos = (res or {}).get('pasos')
        d = dict(nombre=os.path.splitext(os.path.basename(ed.path))[0], tono=tono, estado=estado, corto=corto,
                 titulo=pasos['titulo'] if pasos else '',
                 secuencia='  '.join(p['texto'] for p in pasos['pasos']) if pasos else '', cifras=[], archivos=[])
        if tests or emul:
            d['cifras'].append(('Pruebas', f"{len(tests) - sum(1 for _, r in tests if r != 'OK')} / {len(tests)}",
                                f"con el PLC emulado: {len(emul) - sum(1 for _, r in emul if r != 'OK')} / {len(emul)}"
                                if emul else 'líneas test del programa'))
        if cir:
            d['cifras'].append(('Circuito', f'{cir.group(1)} cilindros',
                                f'{cir.group(2)} bobinas · {cir.group(3)} contactos · cruces {cir.group(6)}'))
        if plc and plc.get('filas'):
            ent = sum(1 for r in plc['filas'] if r['tipo'] == 'entrada')
            nc = sum(1 for r in plc['filas'] if r['nc'])
            d['cifras'].append(('Entradas / salidas', f"{ent} / {len(plc['filas']) - ent}",
                                f'{nc} cableada(s) NC' if nc else 'ninguna cableada NC'))
        prog = (plc or {}).get('lab') or ((plc or {}).get('opc') or {}).get('plc')
        if prog:
            tags = sorted({r['opc'].split('.')[0] for r in plc['filas'] if r['opc']})
            d['cifras'].append(('PLC', f"{len(prog['rungs'])} rungs",
                                ('OPC: ' + ', '.join(tags)) if tags else 'CompactLogix L32E'))
        base = os.path.splitext(ed.path)[0]
        for suf, desc in (('.ct', 'FluidSIM con el mando de relés'), ('.L5X', 'PLC del laboratorio (Studio 5000)'),
                          ('_OPC.ct', 'FluidSIM con el PLC (bloques FluidSIM Out / In)'),
                          ('_OPC.L5X', 'programa para Logix Emulate (OPC)'), ('_OPC.txt', 'qué bit es cada señal y los pasos '
                                                                          'de RSLinx y FluidSIM')):
            if os.path.exists(base + suf): d['archivos'].append((base + suf, desc))
        return d

    def _pestana_resultados(self):
        """Al elegir Circuito en vivo el panel se agranda; al salir de ella la simulacion en vivo se pausa."""
        if self.vista_actual() == 'circuito':
            alto = self.panel.winfo_height()
            if self.panel.sashpos(0) > alto * 0.3: self.panel.sashpos(0, int(alto * 0.2))
        else:
            self.v_circ.detener()
        self._redibujar()

    def _programar_redibujo(self):
        if self._job_redibujo: self.after_cancel(self._job_redibujo)
        self._job_redibujo = self.after(150, self._redibujar)

    def _redibujar(self):
        """Vuelve a dibujar la grafica visible con el tamano real del panel."""
        r = self.resultados
        if not r: return
        v = self.vista_actual()
        if v == 'pasos' and r['pasos']: V.dibujar_pasos(self.v_pasos, r['pasos'], self.f)
        elif v == 'sim': V.dibujar_simulacion(self.v_sim, r, self.f)

    def mostrar_resultados(self, r):
        self.resultados = r
        if r['pasos']: V.dibujar_pasos(self.v_pasos, r['pasos'], self.f)
        else: self.v_pasos.mensaje('Este programa no tiene seq ni test: no hay secuencia que dibujar. Escribe una linea '
                                   '"seq ..." o "test EVENTOS -> SECUENCIA" para verla aqui.', self.f)
        self.v_diseno.mostrar(r)
        V.dibujar_simulacion(self.v_sim, r, self.f)

    def simular(self):
        ed = self.actual()
        if not ed: return
        ev = self.eventos.get().strip()
        if not ev:
            m = re.search(r'^\s*test\s+(.*?)\s*->', ed.contenido(), re.M)
            src = ed.contenido()
            ev = m.group(1) if m else ''
            if not ev:
                ms = re.search(r'^\s*marcha\s+(\w+)', src, re.M) or re.search(r'^\s*puls\s+(\w+)', src, re.M)
                ev = ms.group(1) if ms else ''
            self.eventos.delete(0, 'end'); self.eventos.insert(0, ev)
        if not ev: messagebox.showinfo(APP, 'Escribe en "Simular con" qué se pulsa (ej.  S1   o   S4, S0=1@5)'); return
        self._ver_al_terminar = 'sim'                       # al terminar se abre la grafica, no la consola
        self.compilar(eventos=ev)

    def expandir(self):
        ed = self.actual()
        if not ed: return
        self.ir('consola')
        try: txt, res, _ = pitxin.expandir(ed.contenido())
        except pitxin.PitxinError as e:
            self.consola.limpiar(); self.consola.escribir('ERROR\n' + str(e), editor=ed); return
        if res is None:
            self.consola.escribir('Este programa no usa seq: no hay nada que expandir.', tag='av'); return
        base = os.path.splitext(ed.nombre())[0]
        self.nuevo(txt, sugerido=f'{base}_expandido.pitxin')
        self.consola.limpiar(); self.consola.escribir(f'seq -> {res}\nPITXIN expandido en una pestaña nueva: '
                                                      'edítalo libremente (las líneas escritas a mano mandan).')

    def decompilar_dialogo(self):
        f = filedialog.askopenfilename(title='Decompilar circuito de FluidSIM', filetypes=[('FluidSIM', '*.ct')],
                                       initialdir=self.cfg.get('carpeta', None))
        if f: self.decompilar(f)

    def decompilar(self, f):
        self.ir('consola')
        self.consola.limpiar(); self.consola.escribir(f'> decompilar {f}', tag='dim')
        try: txt = decompilar.decompilar(f)
        except Exception:
            self.consola.escribir(traceback.format_exc(), tag='err'); return
        es_opc = decompilar.MARCA_OPC in txt.split('\n', 1)[0]
        base = os.path.splitext(f)[0]
        if es_opc: base = re.sub(r'_OPC(_v\d+)?$', '', base, flags=re.I)   # P2_OPC.ct -> P2.pitxin (compilar rehace P2_OPC.*)
        ed = self.nuevo(txt, sugerido=os.path.basename(base) + '.pitxin')
        ed.sugerido = base + '.pitxin'
        notas = [l for l in txt.splitlines() if l.startswith('# no soportado')]
        self.consola.escribir(f'OK: {len(txt.splitlines())} lineas de PITXIN' + (f', {len(notas)} nota(s):' if notas else ''))
        for n in notas: self.consola.escribir('   ' + n[2:], tag='av')
        if es_opc:
            m = re.search(r'\((.+?\.L5X), (\d+) rungs\)', txt.split('\n', 1)[0])
            self.consola.escribir(('Circuito con PLC por OPC: la neumatica sale del .ct y el mando, de los '
                                   f'{m.group(2)} rungs de {m.group(1)}.') if m else
                                  'Circuito con PLC por OPC, pero sin el .L5X del PLC: solo se recupero la neumatica.')
            self.destino.set(dict(VP.DESTINOS)['opc']); self._cambio_destino()
            self.consola.escribir(f'Salida: FluidSIM + PLC (OPC). Guarda (Ctrl+S) y compila (F5): rehace '
                                  f'{os.path.basename(base)}_OPC.ct, .L5X y .txt y los simula con el PLC emulado.', tag='dim')
        else:
            self.consola.escribir('Guarda (Ctrl+S) y compila (F5) para regenerarlo con cables sin cruces.', tag='dim')

    def exportar_plc(self):
        """Genera el proyecto .L5X (RSLogix 5000 / Studio 5000) del PLC CompactLogix del laboratorio: cada peldano
        del mando es un rung; las E/S del laboratorio quedan como alias."""
        ed = self.actual()
        if not ed or self.ocupado or ed.text.cget('state') == 'disabled': return
        if (ed.modificado() or not ed.path) and not self.guardar(ed): return
        base = os.path.splitext(ed.path)[0]
        f = filedialog.asksaveasfilename(title='Exportar al PLC Allen-Bradley (Studio 5000 / RSLogix 5000)',
                                         defaultextension='.L5X', filetypes=[('Proyecto de RSLogix 5000', '*.L5X')],
                                         initialfile=os.path.basename(base) + '.L5X', initialdir=os.path.dirname(ed.path))
        if not f: return
        self.ir('consola'); self._limpiar_errores(ed); self.consola.limpiar()
        self.consola.escribir(f'> exportar al PLC {f}', tag='dim')
        texto = ed.contenido(); self._ocupar(True)
        def trabajo():
            buf, rc = io.StringIO(), 0
            try:
                rungs, avisos, res = pitxin.exportar_l5x(texto, f)
                buf.write(f'OK {f}\n   CompactLogix 1769-L32E, RSLogix 5000 v17: {len(rungs)} rungs en MainProgram / '
                          'MainRoutine\n')
                if res: buf.write(f'   seq -> {res}\n')
                for n, (r, c) in enumerate(rungs):
                    buf.write(f'   {n:>2}  {r}' + (f'      {c.splitlines()[0]}' if c else '') + '\n')
                for a in avisos: buf.write(f'   aviso: {a}\n')
                buf.write('   Abrelo en RSLogix 5000 / Studio 5000 con File > Open (tipo .L5X): se importa, se verifica '
                          '(Logic > Verify > Controller) y se guarda como .ACD.\n')
            except pitxin.PitxinError as e:
                buf.write('ERROR\n' + str(e)); rc = 1
            except BaseException:
                buf.write(traceback.format_exc()); rc = 99
            self.cola.put(lambda: self._fin_plc(ed, buf.getvalue(), rc))
        threading.Thread(target=trabajo, daemon=True).start()

    def _fin_plc(self, ed, salida, rc):
        self._ocupar(False)
        self.consola.escribir(salida, editor=ed)
        for m in re.finditer(r'linea (\d+)', salida if rc == 1 else ''):
            n = int(m.group(1)); ed.text.tag_add('error', f'{n}.0', f'{n}.0 lineend+1c')
        self.estado.configure(text='Exportado al PLC (.L5X)' if rc == 0 else 'No se pudo exportar al PLC (ver consola)')

    def acerca_de(self):
        messagebox.showinfo(APP, f'{APP} {VERSION}\n\nEditor, compilador y decompilador de PITXIN: circuitos '
                                 'electroneumaticos para FluidSIM-P 4.5 (.ct), simulacion en vivo y exportacion del mando '
                                 f'al PLC Allen-Bradley (Studio 5000 / RSLogix 5000, .L5X).\n\n{DERECHOS}')

    def ruta_fluidsim(self):
        f = filedialog.askopenfilename(title='fl_sim_p.exe de FluidSIM', filetypes=[('Programa', '*.exe')],
                                       initialfile='fl_sim_p.exe')
        if f: self.cfg['fluidsim'] = f; guardar_config(self.cfg)
        return f

    def abrir_fluidsim(self, ct):
        exe = self.cfg.get('fluidsim', FLUIDSIM)
        if not os.path.exists(exe): exe = self.ruta_fluidsim()
        if not exe: return
        try:
            subprocess.Popen([exe, ct])
            self.consola.escribir(f'FluidSIM abre {os.path.basename(ct)} (si ya lo tenia abierto, cierralo con Ctrl+F4 '
                                  'y vuelve a pulsar F6 para ver la version nueva).', tag='info')
        except Exception as e:
            self.consola.escribir(f'no pude abrir FluidSIM: {e}', tag='err')

    def ayuda(self):
        for t in self.tabs.tabs():
            if isinstance(self.nametowidget(t), V.Ayuda): self.tabs.select(t); return
        f = os.path.join(HERE, 'PITXIN.md')
        txt = open(f, encoding='utf-8').read() if os.path.exists(f) else '# Falta PITXIN.md'
        w = V.Ayuda(self.tabs, txt, self.f, abrir_ejemplo=self.abrir_ejemplo)   # con los archivos de prueba
        self.tabs.add(w, text='Ayuda'); self.tabs.select(w); self.titulos()


def prueba(salida, imagenes=None):
    """Autoprueba sin mostrar la ventana: por cada archivo de prueba lo compila, arma las pestanas de resultados,
    lo expande y decompila; con `imagenes` guarda las graficas en PostScript. -> archivo de texto"""
    import tempfile
    app = Studio(); app.withdraw(); log = []
    d = tempfile.mkdtemp(prefix='pitxin_')
    for f0 in sorted(glob.glob(os.path.join(HERE, 'ejemplos', '*.pitxin'))):
        nom = os.path.basename(f0)
        f = os.path.join(d, nom); open(f, 'w', encoding='utf-8').write(open(f0, encoding='utf-8').read())
        ed = app.abrir(f)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): rc = pitxin.main([f])
        log.append(f'{nom}: rc={rc}\n{buf.getvalue()}')
        r = V.analizar(ed.contenido(), os.path.splitext(f)[0] + '.ct')
        app.mostrar_resultados(r); app.update_idletasks()
        app.v_circ.cargar(os.path.splitext(f)[0] + '.ct'); app.update_idletasks()
        n_obj = len(app.v_circ.c.find_all())
        ok_sim = True
        try:
            for l in [x for x in re.split(r'[,\s]+', r['eventos']) if re.fullmatch(r'\w+', x)]:
                app.v_circ.pulsar(l, True); app.v_circ.sim.run(app.v_circ.sim.t + 0.4); app.v_circ.pulsar(l, False)
            app.v_circ.sim.run(app.v_circ.sim.t + 8); app.v_circ.actualizar()
        except Exception as e:
            ok_sim = f'falla: {e}'
        app.v_circ.detener()
        log.append(f"  circuito: {n_obj} trazos, {len(app.v_circ.bloq)} bloques, mandos "
                   f"{[k['l'] for k in app.v_circ.din['mandos'].values()]}, en vivo {ok_sim}: "
                   f"{' | '.join(app.v_circ.sim.secuencia()[:8])}")
        try:
            rungs, avisos, _ = pitxin.exportar_l5x(ed.contenido(), os.path.splitext(f)[0] + '.L5X')
            log.append(f'  plc: {len(rungs)} rungs, {len(avisos)} avisos')
        except pitxin.PitxinError as e:
            log.append(f'  plc: ERROR {e}')
        plc = VP.analizar(ed.contenido())                  # pestanas Ladder (los dos programas) y Tabla de E/S
        trazos = []
        for dst in ('lab', 'opc'):
            app.v_ladder.mostrar(plc, dst); app.update_idletasks(); trazos.append(len(app.v_ladder.L.c.find_all()))
        app.v_tabla.mostrar(plc)
        log.append(f"  ladder: lab {trazos[0]} trazos, opc {trazos[1]} trazos"
                   + (f" (opc: {plc['error_opc']})" if plc['error_opc'] else '')
                   + f"; tabla E/S: {len(plc['filas'])} senales, {len(plc['internos'])} internos")
        try:                                               # Circuito en vivo en modo PLC: el ladder manda FluidSIM Out/In
            sec_reles = app.v_circ.sim.secuencia()[:8] if app.v_circ.sim else []
            ctp = VP.modulo_opc().circuito(plc['opc'], os.path.splitext(f)[0] + '_vivo_plc.ct')
            app.v_circ.preparar_plc(ctp, plc); app.v_circ.modo.set('PLC (ladder)'); app.v_circ._cambiar_mando()
            app.update_idletasks()
            for l in [x for x in re.split(r'[,\s]+', r['eventos']) if re.fullmatch(r'\w+', x)]:
                app.v_circ.pulsar(l, True); app.v_circ.sim.run(app.v_circ.sim.t + 0.4); app.v_circ.pulsar(l, False)
            app.v_circ.sim.run(app.v_circ.sim.t + 8); app.v_circ.actualizar()
            sec_plc = app.v_circ.sim.secuencia()[:8]
            iguales = [g.replace(' ', '') for g in sec_plc] == [g.replace(' ', '') for g in sec_reles]
            log.append(f"  en vivo con PLC emulado: {app.v_circ.plc.barridos} barridos, bits OPC "
                       f"{len(app.v_circ.din['dde'])}, ladder {len(app.v_circ.lad.vivos)} instrucciones, "
                       f"{'misma secuencia que con reles' if iguales else 'DISTINTA: ' + ' | '.join(sec_plc)}")
            app.v_circ.detener(); app.v_circ.modo.set('relés'); app.v_circ._cambiar_mando()
        except Exception as e:
            log.append(f'  en vivo con PLC emulado: ERROR {e}\n{traceback.format_exc()}')
        try:                                               # destino FluidSIM + PLC: el paquete OPC (plantillas incluidas)
            o = io.StringIO()
            with contextlib.redirect_stdout(o): rc_opc = VP.modulo_opc().main([f, '--salida', d])
            hechos = [x for x in ('_OPC.ct', '_OPC.L5X', '_OPC.txt') if os.path.exists(os.path.splitext(f)[0] + x)]
            cr = re.search(r'avisos \d+, solapes \d+, cruces \d+, conexiones OPC \w+', o.getvalue())
            log.append(f"  paquete OPC: rc={rc_opc} {' '.join(hechos)}  ({cr.group(0) if cr else '?'})")
        except Exception as e:
            log.append(f'  paquete OPC: ERROR {e}')
        try:                                               # abrir ese FluidSIM OPC: .ct + .L5X -> PITXIN -> el mismo PLC
            b_opc = os.path.splitext(f)[0]
            t_opc = decompilar.decompilar(b_opc + '_OPC.ct')
            r1 = [t for t, _ in decompilar.leer_l5x(b_opc + '_OPC.L5X')['rungs']]
            r2 = [t for t, _ in VP.modulo_opc().paquete(t_opc)['plc']['rungs']]
            n_opc = sum(1 for l in t_opc.splitlines() if l.startswith('# no soportado'))
            log.append(f"  abrir el .ct OPC: {len(r1)} rungs del .L5X -> "
                       f"{'el mismo PLC' if r1 == r2 else 'PLC DISTINTO'}, {n_opc} notas")
        except Exception as e:
            log.append(f'  abrir el .ct OPC: ERROR {e}')
        log.append(f"  resultados: pasos={len(r['pasos']['pasos']) if r['pasos'] else 0} peldanos={len(r['peld'])} "
                   f"muestras={len(r['hist'] or [])} secuencia={' | '.join(r['sec'][:6])}")
        if imagenes:
            os.makedirs(imagenes, exist_ok=True); base = os.path.join(imagenes, os.path.splitext(nom)[0])
            for L, suf in ((app.v_pasos, 'pasos'), (app.v_sim, 'sim')):
                x0, y0, x1, y1 = L.c.bbox('all') or (0, 0, 10, 10)
                L.c.postscript(file=f'{base}_{suf}.ps', x=x0, y=y0, width=x1 - x0, height=y1 - y0, colormode='color')
        txt, res, _ = pitxin.expandir(ed.contenido()); log.append(f'  expandir: {res}')
        log.append('  decompilar: ' + str(len(decompilar.decompilar(os.path.splitext(f)[0] + '.ct').splitlines())) + ' lineas')
    app.ayuda(); app.update_idletasks(); log.append('ayuda: ' + str(len(app.nametowidget(app.tabs.select()).marcas)) + ' secciones')
    open(salida, 'w', encoding='utf-8').write('\n'.join(log))
    app.destroy()


def alta_resolucion():
    """Dibujo nitido en pantallas con escala (125 %, 150 %...): la ventana usa los pixeles reales."""
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == '--prueba':
        prueba(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None); sys.exit(0)
    alta_resolucion()
    Studio(sys.argv[1:]).mainloop()
