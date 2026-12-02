"""Escalera con rieles para ctgen: riel +24V arriba, riel 0V abajo, un peldano por bobina.

Contactos (texto):  'K1' NA de rele/temporizador · '/K2' NC · 'S:S3' sensor mecanico (rodillo)
                    'B:B1' sensor de proximidad · 'P:S1' pulsador NA · '/P:S2' pulsador NC
                    'I:S5' interruptor NA enclavado · '/I:S0' interruptor NC enclavado (emergencia)
Bobinas:            ('rele','K1') · ('Ton','T1',{'delay':2}) · ('Toff',...) · ('Y','Y1') · ('lampara','EM')

    f = Fila(c, x=80, y=300)
    f.peldano([['K1', 'S:S4'], ['K2']], ['/K3'], ('rele', 'K2'))   # (K1·S4 ∥ K2)·¬K3 -> K2
    y_siguiente = f.colocar()
Ramas en paralelo arriba, contactos de cola en serie justo encima de la bobina, bobinas alineadas
sobre el riel 0V y hueco debajo para la tabla de contactos que FluidSIM dibuja bajo cada rele.

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import itertools
_n = itertools.count(1)


def _contacto(txt):
    nc = txt.startswith('/'); t = txt.lstrip('/')
    kind, _, lab = t.rpartition(':')
    if kind in ('S', 'B'):                     # S = rodillo (tipo 2), B = proximidad (tipo 1)
        st = [(r'^ S SWITCH_TYPE I ', '2' if kind == 'S' else '1')]
        return (('NC', '1', '2') if nc else ('NA', '3', '4')) + (st, lab)
    if kind == 'P': return (('pulsNC', '1', '2') if nc else ('pulsNA', '3', '4')) + ([], lab)
    if kind == 'I': return (('interNC', '1', '2') if nc else ('interNA', '3', '4')) + ([], lab)
    return (('NC', '1', '2') if nc else ('NA', '3', '4')) + ([], lab)


BOB = {'rele': ('A1', 'A2'), 'Ton': ('A1', 'A2'), 'Toff': ('A1', 'A2'), 'Y': ('1', '2'), 'lampara': ('1', '2')}


class Fila:
    def __init__(self, c, x, y, paso=60, dy=45, hueco_tabla=190):
        self.c, self.x, self.y, self.paso, self.dy, self.hueco = c, x, y, paso, dy, hueco_tabla
        self.rungs = []

    def peldano(self, ramas, cola=(), bobina=('rele', 'K1')):
        self.rungs.append((ramas, list(cola), bobina)); return self

    def _ancho(self, typ):
        h = self.c.lib.t[typ]['objs'][str(self.c.lib.t[typ]['order'][0])][0].split()
        return (int(h[4]) - int(h[2])) / 1024

    def _poner(self, txt, x, y):
        typ, a, b, subs, lab = _contacto(txt); n = f'c{next(_n)}'
        self.c.add(n, typ, x, y, label=lab, subs=subs); return f'{n}.{a}', f'{n}.{b}'

    def colocar(self):
        c, dy = self.c, self.dy
        alto_ramas = max(len(r) for ramas, _, _ in self.rungs for r in ramas)
        yj = self.y + 22 + dy * alto_ramas + 4                     # fila de empalmes que unen ramas
        cola_max = max(len(cola) for _, cola, _ in self.rungs)
        ybob = yj + 18 + dy * cola_max                             # todas las bobinas a la misma altura
        yriel = ybob + 48
        tops, bots, col = [], [], 0
        for ramas, cola, bob in self.rungs:
            fin = []
            for r in ramas:
                x = self.x + self.paso * col; col += 1; prev = None
                for k, txt in enumerate(r):
                    a, b = self._poner(txt, x, self.y + 22 + dy * k)
                    if prev: c.wire((prev, a))
                    else: tops.append((x, a))
                    prev = b
                fin.append((x, prev))
            xc, prev = fin[-1][0], fin[0][1]
            for i in range(1, len(fin)):
                n = f'j{next(_n)}'; c.add(n, 'nodo', fin[i][0] - 1, yj)
                c.wire((prev, f'{n}.a'), (fin[i][1], f'{n}.b')); prev = f'{n}.c'
            for k, txt in enumerate(cola):
                a, b = self._poner(txt, xc, ybob - dy * (len(cola) - k)); c.wire((prev, a)); prev = b
            typ, lab = bob[0], bob[1]; kw = dict(bob[2]) if len(bob) > 2 else {}
            n = f'b{next(_n)}'; c.add(n, typ, xc + round((11 - self._ancho(typ)) / 2), ybob, label=lab, **kw)
            c.wire((prev, f'{n}.{BOB[typ][0]}')); bots.append((xc, f'{n}.{BOB[typ][1]}'))
        for fuente, lst, y in (('+24V', tops, self.y), ('0V', bots, yriel)):
            n = f'f{next(_n)}'; c.add(n, fuente, self.x - 45, y - 6); prev = f'{n}.p'
            for i, (x, p) in enumerate(lst):
                if i == len(lst) - 1: c.wire((prev, p)); break
                j = f'r{next(_n)}'; c.add(j, 'nodo', x - 1, y)
                c.wire((prev, f'{j}.a'), (f'{j}.b', p)); prev = f'{j}.c'
        return yriel + self.hueco
