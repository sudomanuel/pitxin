"""Nivel `seq` de PITXIN: disena el mando electrico a partir de la secuencia de movimientos.

    seq A+ B+ [2s] (C+ D+) A- (B- C- D-)      # ( ) o C+D+ simultaneos, [2s] espera, ( ... )x3 repite
    metodo minimo          # minimo (grupos, por defecto), maximo (una memoria por paso) o cascada (n-1 reles,
                           # una linea por grupo: K1 K2', K2..., el ultimo grupo es el reposo)
    memorias n-1           # opcional: el ultimo grupo trabaja sin memoria (ahorra un rele); por defecto n
    marcha S1 paro S2      # pulsadores (paro opcional; sin marcha se usa S1)
    emergencia S0          # interruptor enclavado (opcional)
    ciclo continuo         # continuo (por defecto si hay paro) o unico

Un programa puede ser solo la linea `seq`: los cilindros que no esten declarados se declaran solos
(5/2 biestable, finales de carrera X0/X1 de rodillo, solenoides Y libres) y la marcha es S1.
El resultado es PITXIN normal (lo imprime `pitxin.py archivo --expandir`): cualquier linea escrita a mano con
el mismo nombre de bobina reemplaza a la generada, y las lineas extra (lamparas, contadores...) conviven.

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import re

FMT = re.compile(r"\s*(\[\s*\d+(?:\.\d+)?\s*s\s*\]|\d+(?:\.\d+)?s\b|\(|\)(?:x\d+)?|\w+[+-](?:\w+[+-])*)")
CLAVES = {'cil', 'diag', 'puls', 'inter', 'sel', 'presion', 'lienzo', 'txt', 'test', 'reg', 'pres', 'presostato',
          'seq', 'metodo', 'marcha', 'paro', 'emergencia', 'ciclo', 'memorias', 'plc'}


class SeqError(Exception):
    pass


# ---------------------------------------------------------------- lectura de la secuencia
def pasos(txt):
    """'A+ [2s] (B+ C+) (A- B-)x2' -> ([{'movs': [('A', '+')], 'espera': 0.0}, ...], espera_final)"""
    toks, i = [], 0
    for m in FMT.finditer(txt):
        if m.start() != i: break
        toks.append(m.group(1)); i = m.end()
    if txt[i:].strip(): raise SeqError(f'seq: no entiendo "{txt[i:].strip()}"')

    def lista(k):
        items = []
        while k < len(toks) and not toks[k].startswith(')'):
            t = toks[k]
            if t == '(':
                sub, k = lista(k + 1)
                if k >= len(toks): raise SeqError('seq: falta ")"')
                rep = re.fullmatch(r'\)x(\d+)', toks[k]); k += 1
                if rep: items += sub * int(rep.group(1))
                else:
                    if not sub or any(tp != 'mov' for tp, v in sub):
                        raise SeqError('seq: entre ( ) van movimientos simultaneos (A+ B+); para repetir usa ( ... )x3')
                    items.append(('mov', [x for _, v in sub for x in v]))
            elif t[-1] in '+-':                        # A+  o  C+D+ pegados (simultaneos)
                items.append(('mov', [(a, b) for a, b in re.findall(r'(\w+?)([+-])', t)])); k += 1
            else: items.append(('esp', float(re.sub(r'[\[\]s\s]', '', t)))); k += 1
        return items, k

    items, k = lista(0)
    if k != len(toks): raise SeqError(f'seq: sobra "{toks[k]}"')
    out, espera = [], 0.0
    for tp, v in items:
        if tp == 'esp': espera += v
        else: out.append(dict(movs=list(v), espera=espera)); espera = 0.0
    if not out: raise SeqError('seq: no hay movimientos')
    return out, espera


def validar(st, cils):
    """Cada cilindro existe, no se mueve dos veces en un paso, alterna + y - y termina donde empezo."""
    estado = {c: (1 if v['valv'] == 'sena' else 0) for c, v in cils.items()}
    inicio = dict(estado)
    for k, s in enumerate(st, 1):
        vistos = set()
        for c, sg in s['movs']:
            if c not in cils: raise SeqError(f'seq: {c} no es un cil')
            if c in vistos: raise SeqError(f'seq: {c} se mueve dos veces en el paso {k}')
            vistos.add(c)
            if (sg == '+') == bool(estado[c]):
                raise SeqError(f"seq: paso {k}: {c}{sg} pero {c} ya esta {'afuera' if estado[c] else 'adentro'}")
            estado[c] = 1 - estado[c]
    for c in cils:
        if estado[c] != inicio[c]: raise SeqError(f"seq: la secuencia no vuelve al reposo: {c} queda {'afuera' if estado[c] else 'adentro'}")


def texto_paso(s):
    return ('(' + ' '.join(c + sg for c, sg in s['movs']) + ')') if len(s['movs']) > 1 else s['movs'][0][0] + s['movs'][0][1]


# ---------------------------------------------------------------- diseno
def agrupar(st, metodo, fusionar=True):
    """Grupos sin letra repetida (minimo) o un paso por grupo (maximo). -> (grupos, pasos fusionados al inicio)"""
    if metodo == 'maximo': return [[s] for s in st], 0
    grupos, act, letras = [], [], set()
    for s in st:
        ls = {c for c, _ in s['movs']}
        if act and ls & letras: grupos.append(act); act, letras = [], set()
        act.append(s); letras |= ls
    grupos.append(act)
    le = lambda g: {c for s in g for c, _ in s['movs']}
    if fusionar and len(grupos) >= 4 and not le(grupos[-1]) & le(grupos[0]):   # el ultimo grupo se funde con el primero
        n = len(grupos[-1]); grupos[0] = grupos.pop() + grupos[0]
        return grupos, n
    return grupos, 0


def _y(*lits):
    return ' '.join(l for l in lits if l)


def _o(terms):
    terms = [t for t in terms if t]
    return ' | '.join(terms)


def _par(t):
    return f'({t})' if '|' in t else t


def disenar(P):
    """-> (lineas PITXIN generadas, texto del test, resumen, pulsadores, info para mostrar el diseno)"""
    cfg = {k: v[0] for k, v in P['cfg'].items()}
    cils = {c['nombre']: c for c in P['cils']}
    st, espera_final = pasos(P['seq']['txt'])
    validar(st, cils)
    metodo = cfg.get('metodo', 'minimo')
    if metodo not in ('minimo', 'maximo', 'cascada'): raise SeqError('metodo minimo | maximo | cascada')
    memorias = cfg.get('memorias', 'n')
    if memorias not in ('n', 'n-1'): raise SeqError('memorias n | n-1  (n-1: el ultimo grupo trabaja sin memoria)')
    if 'marcha' not in cfg: raise SeqError('seq necesita "marcha NOMBRE" (pulsador de arranque, ej. marcha S1)')
    SM, SP, SE = cfg['marcha'], cfg.get('paro'), cfg.get('emergencia')
    ciclo = cfg.get('ciclo', 'continuo' if SP else 'unico')
    if ciclo not in ('continuo', 'unico'): raise SeqError('ciclo continuo | unico')
    if espera_final: st[0]['espera'] += espera_final
    if metodo == 'cascada' or memorias == 'n-1':
        # n-1 memorias: el ultimo grupo no lleva memoria y esta activo cuando todas estan apagadas (linea de
        # reposo). Sin fusion: el ciclo termina en reposo y la marcha arranca el primer grupo.
        grupos, nf = agrupar(st, 'maximo' if metodo == 'maximo' else 'minimo', fusionar=False)
        m = len(grupos)
        if m < 2: raise SeqError('seq: hacen falta al menos dos grupos')
        estilo = 'cascada' if metodo == 'cascada' else 'n1'
    else:
        grupos, nf = agrupar(st, metodo)
        m = len(grupos)
        estilo = 'dos' if m == 2 else 'anillo' if metodo == 'minimo' else 'reposo'
        # Valvulas de muelle (mono, 3/2) en el primer paso: en el anillo ese paso se dispara con memoria + sensor
        # del final del ciclo + KM, y la bobina (que debe quedar retenida) caeria al soltar el sensor o al pulsar
        # paro. Se usa el arranque en reposo sin fusion: K1 = (KM reposo | K1) K2' y el primer paso lo manda K1.
        if estilo == 'anillo' and any(cils[c]['valv'] in ('mono', 'se', 'sena') for c, _ in st[0]['movs']):
            grupos, nf = agrupar(st, metodo, fusionar=False)
            m = len(grupos)
            estilo = 'dos' if m == 2 else 'reposo'
    if estilo in ('cascada', 'n1'):
        K = [f'K{i + 1}' for i in range(m - 1)]            # una memoria por grupo, menos el ultimo
        apagadas = _y(*[f"{k}'" for k in K])
        if estilo == 'cascada':                             # lineas de grupo: K1 K2' | K2 K3' | ... | K(n-1) | todas '
            A = [_y(K[g], f"{K[g + 1]}'" if g + 1 < len(K) else '') for g in range(m - 1)] + [apagadas]
        else:
            A = K[:] + [apagadas]
    else:
        K = [f'K{i + 1}' for i in range(m)]
        A = K[:]                                            # condicion de "grupo activo"
    KE = 'KE' if SE else ''
    grupo_de = [g for g in range(m) for _ in grupos[g]] if nf == 0 else None   # paso -> grupo (sin fusion)
    sens = lambda s: [cils[c]['marcas'][1 if sg == '+' else 0][0] for c, sg in s['movs']]
    orden = [(g, k) for g in range(m) for k in range(len(grupos[g]))]       # pasos en orden de ejecucion
    paso = lambda gk: grupos[gk[0]][gk[1]]
    primero = (0, nf)                                                      # primer paso real de la secuencia
    ult = orden[-1] if nf == 0 else (0, nf - 1)                            # ultimo paso real (antes de volver)
    # ---- disparo de cada paso: memoria + sensores del paso anterior del grupo (+ KM si es el primero real)
    tim, disparo, habilita = {}, {}, {}
    for g, k in orden:
        s = grupos[g][k]
        lits = sens(grupos[g][k - 1]) if k else []
        if (g, k) == primero and estilo == 'anillo':
            lits = (sens(paso(ult)) if not k else lits) + ['KM']
        habilita[(g, k)] = list(lits)
        if s['espera']:
            libres = [t for t in tim.get(s['espera'], []) if g not in t['grupos']]
            if libres: t = libres[0]
            else:
                t = dict(nombre=f'T{sum(len(v) for v in tim.values()) + 1}', grupos=set(), entradas=[])
                tim.setdefault(s['espera'], []).append(t)
            t['grupos'].add(g); t['entradas'].append(_y(A[g], *lits))
            disparo[(g, k)] = (A[g], [t['nombre']], t['nombre'])
        else:
            disparo[(g, k)] = (A[g], lits, '')
    cond = lambda gk: _y(disparo[gk][0], *disparo[gk][1])
    def niega(gk):
        _, lits, _ = disparo[gk]
        return _o([l + "'" if not l.endswith("'") else l[:-1] for l in lits])
    # ---- memorias
    L, info_g = [], []
    if SE: L.append(f"KE = {SE}'")
    km_reset = [f"{SP}'" if SP else '', KE, f"{K[1] if len(K) > 1 else K[0]}'" if ciclo == 'unico' else '']
    L.append(f'KM = {_y(f"({SM} | KM)", *km_reset)}')
    fin = lambda g: sens(grupos[g][-1])
    reposo = [cils[c]['marcas'][1 if v['valv'] == 'sena' else 0][0] for c, v in cils.items()
              if any(c == x for s in st for x, _ in s['movs'])]
    txt_corta = lambda corta: (lambda lits: (f'al activarse {lits[0]}' if len(lits) == 1 and re.fullmatch(r'K\d+', lits[0])
                               else 'al llegar a ' + ' y '.join(lits) if lits else corta))(re.findall(r"(\w+)'", corta))
    if estilo in ('cascada', 'n1'):
        n = len(K)
        for i in range(n):
            if i == 0:
                activa = [_y('KM', *reposo, *[f"{K[j]}'" for j in range(2, n)])]
            else:
                activa = [_y(K[i - 1], *fin(i - 1))]
            corta = f"{K[i + 1]}'" if i + 1 < n else _par(_o([s + "'" for s in fin(i)]))
            L.append(f"{K[i]} = {_y(_par(_o(activa + [K[i]])), corta, KE)}")
            info_g.append(dict(memoria=K[i], pasos=[texto_paso(s) for s in grupos[i]], activa=' | '.join(activa),
                               desactiva=txt_corta(corta) + (f'  (o en emergencia: cae {KE})' if KE else ''),
                               linea=A[i]))
        info_g.append(dict(memoria='(ninguna)', pasos=[texto_paso(s) for s in grupos[m - 1]],
                           activa=f'todas las memorias apagadas ({apagadas})', desactiva='al activarse K1 (ciclo siguiente)',
                           linea=A[m - 1]))
    for i in (range(m) if estilo not in ('cascada', 'n1') else ()):
        sig = f"{K[(i + 1) % m]}'"
        if estilo == 'anillo':
            if i == 0:
                arr = _y('KM', *[f"{K[j]}'" for j in range(2, m)])
                activa, corta = [_y(K[m - 1], *fin(m - 1)), arr], sig
            else:
                activa, corta = [_y(K[i - 1], *fin(i - 1))], sig
        else:
            reposo = [cils[c]['marcas'][1 if v['valv'] == 'sena' else 0][0] for c, v in cils.items()
                      if any(c == x for s in st for x, _ in s['movs'])]
            if i == 0:
                bloq = []
                if estilo == 'reposo':                 # memorias activas cuando el reposo se repite a mitad de ciclo
                    est = {c: (1 if v['valv'] == 'sena' else 0) for c, v in cils.items()}; ini = dict(est)
                    for j, s in enumerate(st[:-1]):
                        for c, sg in s['movs']: est[c] = 1 if sg == '+' else 0
                        if est == ini: bloq += [f"{K[grupo_de[j]]}'", f"{K[grupo_de[j + 1]]}'"]
                activa, corta = [_y('KM', *reposo, *dict.fromkeys(bloq))], sig
            elif estilo == 'dos':
                activa, corta = [_y(K[0], *fin(0))], _par(_o([s + "'" for s in fin(1)]))
            else:
                activa, corta = [_y(K[i - 1], *fin(i - 1))], f"{K[0]}'" if i == m - 1 else sig
        L.append(f"{K[i]} = {_y(_par(_o(activa + [K[i]])), corta, KE)}")
        lits = re.findall(r"(\w+)'", corta)
        txt_c = (f'al activarse {lits[0]}' if len(lits) == 1 and re.fullmatch(r'K\d+', lits[0])
                 else 'al llegar a ' + ' y '.join(lits) if lits else corta)
        info_g.append(dict(memoria=K[i], pasos=[texto_paso(s) for s in grupos[i]], activa=' | '.join(activa),
                           desactiva=txt_c + (f'  (o en emergencia: cae {KE})' if KE else '')))
    info_t = []
    for d, v in tim.items():
        for t in v:
            L.append(f"{t['nombre']} {d:g}s = {_o(t['entradas'])}")
            info_t.append(dict(nombre=t['nombre'], segundos=d, entrada=_o(t['entradas'])))
    L.append('---')
    # ---- bobinas
    def ocurr(c, sg):
        return [gk for gk in orden if (c, sg) in paso(gk)['movs']]
    def sostener(c, desde, hasta):
        """Terminos que mantienen la senal desde cada `desde` hasta el siguiente `hasta` (ciclico)."""
        ts = []
        # el grupo sin memoria (n-1 / cascada) tambien esta activo en reposo: ahi se retiene solo mientras el
        # cilindro siga en la posicion retenida (su propio sensor), si no la bobina actuaria al encender
        pos = cils[c]['marcas'][1 if desde == '+' else 0][0]
        extra = lambda g: pos if estilo in ('cascada', 'n1') and g == m - 1 else ''
        for a in ocurr(c, desde):
            ia = orden.index(a); b = next(orden[(ia + j) % len(orden)] for j in range(1, len(orden) + 1)
                                          if (c, hasta) in paso(orden[(ia + j) % len(orden)])['movs'])
            ts.append(cond(a))
            g = (a[0] + 1) % m
            while g != b[0]:
                ts.append(_y(A[g], extra(g))); g = (g + 1) % m
            # en el grupo del movimiento de vuelta, retener hasta que se cumpla su disparo (sensores o espera)
            if b[0] != a[0] and disparo[b][1]: ts.append(_y(A[b[0]], _par(niega(b)), extra(b[0])))
        return list(dict.fromkeys(ts))
    info_b = []
    for c, v in cils.items():
        if not any(x == c for s in st for x, _ in s['movs']): continue
        sol, tv = v['sol'], v['valv']
        if tv in ('mono', 'se'):
            e = _o(sostener(c, '+', '-')); L.append(f'{sol[0]} = {e}')
            info_b.append(dict(bobina=sol[0], cil=c, hace=f'{c}+ (retenida hasta {c}-; {c}- por muelle)', expr=e))
        elif tv == 'sena':
            e = _o(sostener(c, '-', '+')); L.append(f'{sol[0]} = {e}')
            info_b.append(dict(bobina=sol[0], cil=c, hace=f'{c}- (retenida hasta {c}+; {c}+ por muelle)', expr=e))
        else:
            mas = _o(list(dict.fromkeys(cond(gk) for gk in ocurr(c, '+'))))
            menos = _o(list(dict.fromkeys(cond(gk) for gk in ocurr(c, '-'))) + ([f"{KE}'"] if SE and tv == 'bi' else []))
            L.append(f'{sol[0]} = {mas}'); L.append(f'{sol[1]} = {menos}')
            info_b += [dict(bobina=sol[0], cil=c, hace=f'{c}+', expr=mas), dict(bobina=sol[1], cil=c, hace=f'{c}-', expr=menos)]
    uno = ' '.join(x for i, s in enumerate(st) for x in ([f"[{s['espera']:g}s]"] if s['espera'] and i else []) + [texto_paso(s)])
    test = f"test {SM} -> {uno}" + (f" {uno}" if ciclo == 'continuo' else '')
    res = (f"metodo {metodo}: {len(K)} memorias" + (f" para {m} grupos" if len(K) != m else '')
           + f" ({', '.join('{' + ' '.join(texto_paso(s) for s in g) + '}' for g in grupos)})"
           + (f", fusion ciclica de {nf} paso(s)" if nf else '') + f", ciclo {ciclo}")
    # ---- info para el Studio: pasos en el orden escrito, con su memoria y lo que los habilita
    donde = {id(s): (g, k) for g in range(m) for k, s in enumerate(grupos[g])}
    def solenoide(c, sg):
        v = cils[c]; tv, sol = v['valv'], v['sol']
        if tv in ('mono', 'se'): return sol[0] if sg == '+' else f"{sol[0]} se suelta (muelle)"
        if tv == 'sena': return sol[0] if sg == '-' else f"{sol[0]} se suelta (muelle)"
        return sol[0] if sg == '+' else sol[1]
    def activacion(g):
        """Sensor(es) con que se activa la memoria del grupo g (para mostrar 'K2 (S2)')."""
        if g: return ' '.join(fin(g - 1))
        return ' '.join(fin(m - 1)) if estilo == 'anillo' else 'marcha y reposo'
    info_p = []
    for j, s in enumerate(st):
        g, k = donde[id(s)]
        mem = K[g] if g < len(K) else 'sin memoria'
        info_p.append(dict(n=j + 1, texto=texto_paso(s), movs=s['movs'], espera=s['espera'], grupo=g, memoria=mem,
                           habilita=' '.join(habilita[(g, k)]) or (f'{mem} ({activacion(g)})' if g < len(K)
                                                                   else f'reposo ({apagadas})'), timer=disparo[(g, k)][2],
                           cond=cond((g, k)),
                           solenoides=', '.join(solenoide(c, sg) for c, sg in s['movs'])))
    usados_c = [c for c in cils if any(x == c for s in st for x, _ in s['movs'])]
    info = dict(metodo=metodo, estilo=estilo, ciclo=ciclo, memorias=len(K), grupos_n=m, lineas=A, fusion=nf,
                ahorro=memorias == 'n-1' or metodo == 'cascada', marcha=SM, paro=SP, emergencia=SE,
                cils=usados_c, inicial={c: (1 if cils[c]['valv'] == 'sena' else 0) for c in usados_c},
                marcas={c: [cils[c]['marcas'][0][0], cils[c]['marcas'][1][0]] for c in usados_c},
                pasos=info_p, grupos=info_g, timers=info_t, bobinas=info_b, resumen=res)
    return L, test, res, dict(SM=SM, SP=SP, SE=SE), info


# ---------------------------------------------------------------- programa completo
def completar(src, parse):
    """Lo que falte para que `seq` funcione solo: cilindros no declarados (5/2 biestable, finales de carrera X0/X1
    de rodillo, solenoides Y libres) y el pulsador de marcha. -> lineas nuevas (se agregan al final)"""
    P = parse(src)
    if not P['seq']: return []
    st, _ = pasos(P['seq']['txt'])
    usados = {c['nombre'] for c in P['cils']} | set(P['manual'])
    usados |= {m for c in P['cils'] for m, _ in c['marcas']} | {m for c in P['cils'] for m, _, _ in c['extra']}
    usados |= {s for c in P['cils'] for s in c['sol']} | {s['nombre'] for s in P['pres']}
    usados |= {r['nombre'] for f in P['filas'] for r in f['peld']}
    usados |= {v[0] for v in P['cfg'].values()}
    nuevas, ny = [], 1
    for c in dict.fromkeys(c for s in st for c, _ in s['movs']):
        if c in {x['nombre'] for x in P['cils']}: continue
        m0, m1 = f'{c}0', f'{c}1'
        while m0 in usados or m1 in usados: m0, m1 = m0 + '_', m1 + '_'
        pref = 'r:' if re.match(r'^\d*B', c) else ''
        ys = []
        for _ in range(2):
            while f'Y{ny}' in usados: ny += 1
            ys.append(f'Y{ny}'); usados.add(f'Y{ny}')
        usados |= {c, m0, m1}
        nuevas.append(f'cil {c} bi {pref}{m0} {pref}{m1} {ys[0]} {ys[1]}    # declarado automaticamente')
    if 'marcha' not in P['cfg']:
        sm = next(x for x in ('S1', 'SM', 'MARCHA', 'MARCHA_') if x not in usados)
        nuevas.append(f'marcha {sm}    # pulsador de arranque por defecto')
    return nuevas


def expandir(src, parse):
    """Texto PITXIN con `seq` -> (texto PITXIN normal, resumen, mapa de lineas al archivo original).
    Las lineas escritas a mano mandan: una bobina definida a mano reemplaza a la generada."""
    P0 = parse(src)
    if not P0['seq']: return src, None, None
    lineas = src.splitlines(); nseq = P0['seq']['n']
    extra = completar(src, parse)
    base = src + ('\n' if src and not src.endswith('\n') else '') + '\n'.join(extra)
    P = parse(base)
    L, test, res, pb, _ = disenar(P)
    manual = {r['nombre'] for f in P['filas'] for r in f['peld'] if not r['reset']}
    gen = []
    decl_p = [x for x in (pb['SM'], pb['SP']) if x and x not in P['manual']]
    if decl_p: gen.append('puls ' + ' '.join(decl_p))
    if pb['SE'] and pb['SE'] not in P['manual']: gen.append(f"inter {pb['SE']}")
    for l in L:
        nom = l.split('=')[0].split()[0] if '=' in l else None
        if nom and nom in manual: gen.append(f'# {l}    <- reemplazada por la linea escrita a mano'); continue
        gen.append(l)
    clave = re.compile(r'^\s*(seq|metodo|marcha|paro|emergencia|ciclo|memorias)\b')
    salida, mapa, puesto = [], [0], False               # mapa[k] = linea original de la linea k de la salida
    comentar = lambda ls: [('# ' + l) if l.startswith('marcha') else l for l in ls]
    def poner(l, n): salida.append(l); mapa.append(n)
    for n, l in enumerate(lineas, 1):
        cuerpo = l.split('#', 1)[0].strip()
        pal = cuerpo.split()[0] if cuerpo else ''
        es_peld = pal in ('---', 'fila') or (pal not in CLAVES and '=' in cuerpo and not re.match(r'^\w+\.\w', cuerpo))
        if es_peld and not puesto:
            for g in comentar(extra) + [f'# ---- generado por seq: {res}'] + gen + ['---', '# ---- escrito a mano']: poner(g, nseq)
            puesto = True
        poner(('# ' + l) if clave.match(l) else l, n)
    if not puesto:
        for g in comentar(extra) + [f'# ---- generado por seq: {res}'] + gen: poner(g, nseq)
    poner(test, nseq)                                    # prueba automatica de la secuencia
    return '\n'.join(salida) + '\n', res, mapa


def analizar(src, parse):
    """Diseno del nivel seq de un programa (para mostrarlo): dict o None si no hay seq."""
    P0 = parse(src)
    if not P0['seq']: return None
    extra = completar(src, parse)
    P = parse(src + ('\n' if src and not src.endswith('\n') else '') + '\n'.join(extra))
    return disenar(P)[4]
