"""PLC emulado para PITXIN Studio: barre el ladder generado (texto neutro de Rockwell) como un controlador Logix y lo
une al simulador del circuito por los bloques FluidSIM Out / FluidSIM In (como el puente OPC del curso), sin VM.

Barrido: los rungs en orden; en serie AND, ramas OR; XIC/XIO, OTE/OTL/OTU, TON/TOF (ACC en ms, EN/TT/DN), CTU
(CU/DN) y RES. Al arrancar (paso a RUN) todo en cero, como el preescaneo.

    plc = PLC(pitxin.programa_plc(src_opc))
    acoplar(sim, plc, a_in, a_out)          # sim = ctsim.Sim(<base>_OPC.ct)
    sim.run(30, eventos)                     # FluidSIM + PLC

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import re

SALIDAS = ('OTE', 'OTL', 'OTU', 'TON', 'TOF', 'CTU', 'RES')


def parsear(texto):
    """'[XIC(A) XIC(B) ,XIC(C) ]XIO(K2)OTE(K1);' -> ('s', [('r', [serie, serie]), ('i', 'XIO', ['K2']), ...])"""
    crudo = re.findall(r'\[|\]|,|\w+\([^)]*\)', texto)
    k = 0

    def serie():
        nonlocal k
        nodos = []
        while k < len(crudo) and crudo[k] not in (',', ']'):
            t = crudo[k]
            if t == '[':
                k += 1; ramas = [serie()]
                while k < len(crudo) and crudo[k] == ',':
                    k += 1; ramas.append(serie())
                k += 1                                   # ']'
                nodos.append(('r', ramas))
            else:
                m = re.match(r'(\w+)\(([^)]*)\)', t); nodos.append(('i', m.group(1), m.group(2).split(',')))
                k += 1
        return ('s', nodos)
    return serie()


class PLC:
    def __init__(self, prog):
        """prog: dict de pitxin.programa_plc (rungs, internos {nombre: (tipo, preset)})."""
        self.rungs = [parsear(t) for t, _ in prog['rungs']]
        self.internos = prog['internos']
        self.reiniciar()

    def reiniciar(self):
        """Paso a RUN: bits, temporizadores y contadores en cero."""
        self.bits, self.t, self.barridos = {}, 0.0, 0
        self.tim = {n: dict(PRE=p or 0, ACC=0.0, EN=False, TT=False, DN=False)
                    for n, (tp, p) in self.internos.items() if tp == 'TIMER'}
        self.cnt = {n: dict(PRE=p or 0, ACC=0, CU=False, DN=False) for n, (tp, p) in self.internos.items() if tp == 'COUNTER'}

    def valor(self, ref):
        """Valor de un operando: 'S1', 'K2', 'T1.DN', 'Z1.DN'..."""
        n, _, mb = ref.partition('.')
        if mb and n in self.tim: return bool(self.tim[n].get(mb, False))
        if mb and n in self.cnt: return bool(self.cnt[n].get(mb, False))
        return bool(self.bits.get(ref, False))

    def escanear(self, entradas, dt):
        """Un barrido: copia las entradas {nombre: bool}, ejecuta los rungs; dt en segundos."""
        self.bits.update(entradas)
        for r in self.rungs: self._eval(r, True, dt)
        self.t += dt; self.barridos += 1

    def _eval(self, n, c, dt):
        if n[0] == 's':
            for x in n[1]: c = self._eval(x, c, dt)
            return c
        if n[0] == 'r':
            return any([self._eval(s, c, dt) for s in n[1]])        # lista: se ejecutan todas las ramas
        op, tag = n[1], n[2][0]
        if op == 'XIC': return c and self.valor(tag)
        if op == 'XIO': return c and not self.valor(tag)
        if op == 'OTE': self.bits[tag] = c
        elif op == 'OTL':
            if c: self.bits[tag] = True
        elif op == 'OTU':
            if c: self.bits[tag] = False
        elif op == 'TON':
            T = self.tim[tag]
            if c:
                T['EN'] = True; T['ACC'] = min(T['PRE'], T['ACC'] + dt * 1000)
                T['DN'] = T['ACC'] >= T['PRE']; T['TT'] = not T['DN']
            else:
                T.update(EN=False, TT=False, DN=False, ACC=0.0)
        elif op == 'TOF':
            T = self.tim[tag]
            if c: T.update(EN=True, DN=True, TT=False, ACC=0.0)
            else:
                T['EN'] = False
                if T['DN']:
                    T['ACC'] = min(T['PRE'], T['ACC'] + dt * 1000)
                    T['TT'] = T['ACC'] < T['PRE']; T['DN'] = T['TT']
        elif op == 'CTU':
            C = self.cnt[tag]
            if c and not C['CU']: C['ACC'] += 1
            C['CU'] = c; C['DN'] = C['ACC'] >= C['PRE']
        elif op == 'RES':
            if c:
                if tag in self.tim: self.tim[tag].update(ACC=0.0, EN=False, TT=False, DN=False)
                if tag in self.cnt: self.cnt[tag].update(ACC=0, DN=False)
        return c


BARRIDOS = 20       # barridos del PLC por paso del simulador (50 ms -> 2,5 ms por barrido, como una tarea continua)


def acoplar(sim, plc, a_in, a_out, barridos=BARRIDOS):
    """Une el PLC al simulador (ctsim) del circuito OPC: cada paso, los bits de FluidSIM Out (puertos con tension)
    entran por nombre (S1 = Inputs.0...), el PLC barre varias veces y sus salidas encienden los puertos de FluidSIM In.
    Varios barridos por paso, como el PLC real: un pulso de un solo barrido (p. ej. al pasar de una memoria a la
    siguiente, que se apaga en el barrido de despues) dura milisegundos y no llega a las valvulas."""
    entrada = {tb: n for n, tb in a_in.items()}

    def paso(bits_in, dt):
        ent = {n: bits_in.get(tb, False) for tb, n in entrada.items()}
        for _ in range(barridos): plc.escanear(ent, dt / barridos)
        return {tb for n, tb in a_out.items() if plc.valor(n)}
    sim.plc = paso
    return paso


def probar(ct_opc, prog, a_in, a_out, eventos, t_max=60.0):
    """Corre el circuito OPC con el PLC emulado y los eventos de un `test`. -> (secuencia, sim, plc)"""
    import ctsim
    s = ctsim.Sim(ct_opc)
    plc = PLC(prog)
    acoplar(s, plc, a_in, a_out)
    s.run(t_max, eventos)
    return s.secuencia(), s, plc
