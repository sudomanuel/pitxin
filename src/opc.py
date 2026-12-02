"""OPC (EE621M): el PLC Allen-Bradley manda el circuito de FluidSIM por OPC (RSLinx Classic), sin reles.

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.

Del mismo programa PITXIN (con `seq` o escrito a mano) salen:
  <base>_OPC.ct     FluidSIM: neumatica igual; +24V -> un contacto por sensor/pulsador -> FluidSIM Out
                    ([topico]Inputs); FluidSIM In ([topico]Ouputs) -> solenoides/lamparas -> 0V. Sin reles.
  <base>_OPC.L5X    Studio 5000 / RSLogix 5000 para Logix Emulate (v33 por defecto, como la imagen del curso;
                    con --version 20 o 17 sale <base>_OPC_v20.L5X): tags globales Inputs/Ouputs (INT),
                    alias S1 = Inputs.0 ... Y1 = Ouputs.0 ..., y el ladder del mando (el mismo de los reles).
  <base>_OPC.txt    tabla bit OPC <-> senal y pasos de RSLinx / FluidSIM.

Uso: python opc.py programa.pitxin [--salida CARPETA] [--nombre PROYECTO] [--topico comunica] [--version 33] [--ranura 2]
"""
import argparse
import copy
import json
import os
import re
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
PC1 = os.path.normpath(os.path.join(AQUI, "..", "..", "pc1", "tools"))
sys.path.insert(0, PC1)
import ctgen  # noqa: E402
import pitxin  # noqa: E402

SERVIDOR = "RSLinx OPC Server"
TOPICO = "comunica"
TAG_IN, TAG_OUT = "Inputs", "Ouputs"            # nombres de la guia del curso (asi, "Ouputs")
BITS = 8                                        # un bloque FluidSIM In/Out = 8 bits
PLANTILLAS_OPC = os.path.join(AQUI, "plantillas", "fluidsim_opc.json")
SYM_DDE = "D:/FLUIDSIM/fl_sim_p4.es/sym/dde/"
# Plantillas del controlador emulado (Emulate 5570 en la ranura 2 del chasis virtual): v33 = la de la imagen del
# curso (Studio 5000 Logix Emulate, como en la guia), v20 = RSLogix 5000 Emulator, v17 = la del corpus.
EMU = {v: os.path.join(AQUI, "plantillas", f"emu_v{v}.L5X") for v in (17, 20, 33)}
VERSION = 33
RANURA = 2


class ErrorOPC(Exception):
    pass


# ---------------------------------------------------------------- bloques de FluidSIM
def biblioteca():
    """Plantillas de pc1 mas los bloques FluidSIM Out (DDEOutput) y FluidSIM In (DDEInput) de FluidSIM."""
    L = ctgen.Lib(os.path.join(os.path.dirname(os.path.abspath(pitxin.__file__)), "plantillas.json"))  # tambien en el .exe
    if not os.path.exists(PLANTILLAS_OPC):
        import ctlz
        extra = ctgen.Lib()
        for nombre, archivo, pref in (("opc_out", "fs_out.ct", "DDEOutput"), ("opc_in", "fs_in.ct", "DDEInput")):
            t = ctlz.read(SYM_DDE + archivo)
            objs, gates, _ = ctgen.parse(t)
            i = next(k for k, b in objs.items() if b[0].startswith(pref + " "))
            extra.add(nombre, t, [i], {str(k): p for k, p in enumerate(gates[i])})
        extra.dump(PLANTILLAS_OPC)
    L.t.update(json.load(open(PLANTILLAS_OPC, encoding="utf-8")))
    return L


# ---------------------------------------------------------------- senales
def cargar(src):
    """-> (P original, P expandido, marcas)"""
    txt, res, mapa = pitxin.expandir(src)
    P0, P = pitxin.parse(src), pitxin.parse(txt)
    pitxin.multiuso(P)
    err, _, marcas = pitxin.chequear(P)
    if err:
        raise ErrorOPC("\n".join(pitxin.lineas_originales(e, mapa) for e in err))
    return P0, P, marcas, res


def senales(P0, P):
    """Entradas (sensores, presostatos y pulsadores que usa el mando), salidas (solenoides y lamparas) y las
    cableadas NC."""
    usados = {h[1] for f in P["filas"] for r in f["peld"] for h in pitxin._hojas(r["expr"])}
    entradas = []
    for c in P["cils"]:
        for m in [m for m, _ in c["marcas"]] + [m for m, _, _ in c["extra"]]:
            if m in usados and m not in entradas:
                entradas.append(m)
    for p in P.get("pres") or []:                         # presostatos: su contacto tambien va al PLC
        if p["nombre"] in usados and p["nombre"] not in entradas:
            entradas.append(p["nombre"])
    for n in P["manual"]:
        if n in usados and n not in entradas:
            entradas.append(n)
    bobinas = {r["nombre"]: r for f in P["filas"] for r in f["peld"] if not r["reset"]}
    salidas = [(s, "Y") for c in P["cils"] for s in c["sol"] if s in bobinas]
    salidas += [(n, r["tipo"]) for n, r in bobinas.items() if r["tipo"] in ("lampara", "bocina")]
    nc = {n for n, (_, x) in P0["plc"].items() if x}
    for k in ("paro", "emergencia"):                      # nivel seq: paro y emergencia van NC
        if k in P0["cfg"]:
            nc.add(P0["cfg"][k][0])
    if "S10" in entradas:                                 # paro del laboratorio, NC por norma
        nc.add("S10")
    return entradas, salidas, nc & set(entradas)


def tag_bloque(base, b):
    return base if b == 0 else f"{base}{b + 1}"


def asignar(entradas, salidas):
    a_in = {n: (tag_bloque(TAG_IN, k // BITS), k % BITS) for k, n in enumerate(entradas)}
    a_out = {n: (tag_bloque(TAG_OUT, k // BITS), k % BITS) for k, (n, _) in enumerate(salidas)}
    return a_in, a_out


# ---------------------------------------------------------------- FluidSIM con bloques OPC
def generar_ct(P, marcas, entradas, salidas, nc, ruta, topico=TOPICO, servidor=SERVIDOR):
    Pn = copy.deepcopy(P)
    Pn["filas"] = []                                      # neumatica, diagrama y textos; el mando lo hace el PLC
    c = pitxin.compilar(Pn, marcas)
    c.lib = biblioteca()
    D = pitxin.Dibujo(c)
    COL, CH, U = pitxin.COL, pitxin.CH, ctgen.U
    X = pitxin.X0
    y0 = c.extension()[1] + 60
    sub_blk = lambda item, alias: [(r"^ S OPC_SERVER S ", servidor), (r"^ S OPC_ITEM S ", item),
                                   (r"^ S user_name S ", alias)]       # nombre interno unico por bloque
    x_col = lambda k: X + (k // BITS) * BITS * COL + (k % BITS) * COL
    # --- entradas: +24V -> contacto -> FluidSIM Out (cables en escalera: los de la derecha bajan mas)
    tops, sal = [], []
    for k, n in enumerate(entradas):
        typ, a, b, subs = pitxin._contacto(D, n, n in nc, marcas, P["manual"])
        o = D.poner(typ, a, x_col(k), y0 + 14, label=n, subs=subs)
        tops.append(f"{o}.{a}")
        sal.append(f"{o}.{b}")
    y_esc = y0 + 14 + CH + 12
    y_out = y_esc + 6 * BITS + 14
    bloques_out = []
    for bl in range((len(entradas) + BITS - 1) // BITS):
        bloques_out.append(D.poner("opc_out", "0", X + bl * BITS * COL, y_out,
                                   subs=sub_blk(f"[{topico}]{tag_bloque(TAG_IN, bl)}", f"get_{bl}")))
    for k, s in enumerate(sal):
        bl, bit = divmod(k, BITS)
        puerto = f"{bloques_out[bl]}.{bit}"
        h = int((y_esc + 6 * bit) * U)
        c.wire((s, puerto, [(c.pc(s)[0], h), (c.pc(puerto)[0], h)]))
    if tops:
        pitxin._riel(D, "+24V", tops, X - 50, y0)
    # --- salidas: FluidSIM In -> solenoide/lampara -> 0V (los de la izquierda bajan mas)
    y_in = y_out + 84 + 24 + 84
    bloques_in = []
    for bl in range((len(salidas) + BITS - 1) // BITS):
        bloques_in.append(D.poner("opc_in", "0", X + bl * BITS * COL, y_in,
                                  subs=sub_blk(f"[{topico}]{tag_bloque(TAG_OUT, bl)}", f"set_{bl}")))
    y_bob = y_in + 14 + 6 * BITS + 14
    bots = []
    for k, (n, tipo) in enumerate(salidas):
        bl, bit = divmod(k, BITS)
        a, b = pitxin.BOB[tipo]
        o = D.poner(tipo, a, x_col(k), y_bob, label=n)
        puerto = f"{bloques_in[bl]}.{bit}"
        h = int((y_in + 14 + 6 * (BITS - 1 - bit)) * U)
        c.wire((puerto, f"{o}.{a}", [(c.pc(puerto)[0], h), (c.pc(f'{o}.{a}')[0], h)]))
        bots.append(f"{o}.{b}")
    if bots:
        dh = max(D.ancla(t, pitxin.BOB[t][1])[1] - D.ancla(t, pitxin.BOB[t][0])[1] for _, t in salidas)
        pitxin._riel(D, "0V", bots, X - 50, y_bob + dh + 16)
    c.save(ruta, P["lienzo"])
    return c


def verificar_ct(ruta, a_in, a_out, topico=TOPICO):
    """Sigue los cables del .ct: cada contacto llega al bit de FluidSIM Out que le toca y cada bit de FluidSIM In
    a su bobina; los bloques llevan el servidor y el elemento OPC. -> lista de problemas."""
    import ctlz
    t = ctlz.read(ruta)
    objs, gates, cons = ctgen.parse(t)
    duenio = {p: c for c, ps in gates.items() for p in ps}
    vecinos = {}
    for _, a, b in cons:
        vecinos.setdefault(a, []).append(b)
        vecinos.setdefault(b, []).append(a)
    etiqueta = lambda i: next((l.split(" S ", 2)[-1] for l in objs[i] if l.startswith(" S label S ")), None)
    prop = lambda i, k: next((l[len(f" S {k} S "):] for l in objs[i] if l.startswith(f" S {k} S ")), None)
    bloques = {i: prop(i, "OPC_ITEM") for i, b in objs.items() if b[0].split()[0] in ("DDEOutput", "DDEInput")}
    problemas = []
    for i, item in bloques.items():
        if prop(i, "OPC_SERVER") != SERVIDOR:
            problemas.append(f"bloque {item}: servidor {prop(i, 'OPC_SERVER')}")
    hallado = {}
    for blk, item in bloques.items():
        tag = item.split("]", 1)[-1]
        for bit, p in enumerate(gates.get(blk, [])):
            for q in vecinos.get(p, []):
                n = etiqueta(duenio.get(q, -1)) if q in duenio else None
                if n:
                    hallado[n] = (tag, bit)
    for n, esperado in list(a_in.items()) + list(a_out.items()):
        if hallado.get(n) != esperado:
            problemas.append(f"{n}: esperado {esperado[0]}.{esperado[1]}, en el .ct {hallado.get(n)}")
    return problemas


# ---------------------------------------------------------------- PLC (Logix Emulate)
def plantilla_emu(version=VERSION, ranura=RANURA):
    """Plantilla del emulador con el controlador en la ranura pedida y la ruta de RSLinx AB_VBP-1\\ranura
    (asi la descarga va directo al chasis virtual, sin elegir la ruta en Who Active)."""
    p = EMU.get(version)
    if not p or not os.path.exists(p):
        raise ErrorOPC(f"no hay plantilla del emulador v{version} (hay {sorted(EMU)})")
    t = open(p, encoding="utf-8-sig").read()
    t = re.sub(r'(<Port Id="1" Address=")\d+(" Type="ICP")', lambda m: f"{m.group(1)}{ranura}{m.group(2)}", t, count=1)
    t = re.sub(r' CommPath="[^"]*"', "", t, count=1)
    t = t.replace('<Controller Use="Target" Name="PLANTILLA"',
                  f'<Controller Use="Target" Name="PLANTILLA" CommPath="AB_VBP-1\\{ranura}"', 1)
    tmp = os.path.join(tempfile.gettempdir(), f"opc_emu_v{version}_r{ranura}.L5X")
    open(tmp, "w", encoding="utf-8-sig").write(t)
    return tmp


def fuente_opc(src, a_in, a_out, nc):
    """El programa con sus lineas `plc` cambiadas por los bits OPC (S1 -> Inputs.0 ... Y1 -> Ouputs.0)."""
    # las lineas `plc` quedan en blanco (no se quitan): asi cada rung conserva la linea del archivo del usuario
    sin_plc = "\n".join("" if re.match(r"^\s*plc\s", l) else l for l in src.splitlines())
    lineas = [f"plc {n} {t}.{b}" + (" nc" if n in nc else "") for n, (t, b) in a_in.items()]
    lineas += [f"plc {n} {t}.{b}" for n, (t, b) in a_out.items()]
    return sin_plc + "\n" + "\n".join(lineas) + "\n"


def paquete(src):
    """Todo lo del puente OPC sin escribir archivos (para el Studio): senales, bits y programa del PLC.
    -> dict(entradas, salidas, nc, a_in, a_out, src_opc, plc = pitxin.programa_plc(src_opc))"""
    P0, P, marcas, _ = cargar(src)
    entradas, salidas, nc = senales(P0, P)
    a_in, a_out = asignar(entradas, salidas)
    s = fuente_opc(src, a_in, a_out, nc)
    plc = pitxin.programa_plc(s)
    plc["avisos"] = [a for a in plc["avisos"] if "laboratorio" not in a]
    return dict(entradas=entradas, salidas=salidas, nc=nc, a_in=a_in, a_out=a_out, src_opc=s, plc=plc, P=P,
                marcas=marcas)


def circuito(pq, ruta, topico=TOPICO):
    """Solo el .ct de FluidSIM con los bloques OPC (lo usa el Studio para simular con el PLC emulado)."""
    generar_ct(pq["P"], pq["marcas"], pq["entradas"], pq["salidas"], pq["nc"], ruta, topico)
    return ruta


def probar_emulado(src, ct, pq=None):
    """Cada linea `test` del programa con el PLC emulado (plcsim de pc1) mandando el circuito OPC (ctsim): lo mismo
    que la prueba en la VM, sin VM. -> [(eventos, ok, obtenido, esperado)]"""
    import plcsim
    pq = pq or paquete(src)
    res = []
    for t in pitxin.parse(src)["tests"]:
        obt, _, _ = plcsim.probar(ct, pq["plc"], pq["a_in"], pq["a_out"], pitxin._eventos(t["ev"]), 120)
        esp = pitxin._esperada(t["esp"])                 # la misma comparacion que los test del compilador
        res.append((t["ev"], obt[:len(esp)] == esp, " | ".join(obt[:len(esp) + 2]), " | ".join(esp)))
    return res


def generar_l5x(src, ruta, nombre, a_in, a_out, nc, version=VERSION, ranura=RANURA):
    plantilla = plantilla_emu(version, ranura)
    src_opc = fuente_opc(src, a_in, a_out, nc)
    tags = sorted({t for t, _ in a_in.values()})
    tags_out = sorted({t for t, _ in a_out.values()})
    globales = [(t, "INT", f"Desde FluidSIM (FluidSIM Out): sensores y pulsadores, bits 0-{BITS - 1}") for t in tags]
    globales += [(t, "INT", f"Hacia FluidSIM (FluidSIM In): solenoides, bits 0-{BITS - 1}") for t in tags_out]
    rungs, avisos, res = pitxin.exportar_l5x(src_opc, ruta, nombre, version, plantilla=plantilla,
                                             tags_controlador=globales)
    return rungs, [a for a in avisos if "laboratorio" not in a], res, src_opc


def tabla(nombre, entradas, salidas, a_in, a_out, nc, topico=TOPICO, version=VERSION, ranura=RANURA):
    filas = [f"{nombre}: asignacion FluidSIM <-> PLC por OPC (servidor {SERVIDOR}, topico '{topico}')", "",
             "Entradas del PLC (FluidSIM Out -> tag global):"]
    filas += [f"  {n:<6} -> {t}.{b}" + ("   (contacto NC: en el PLC sin pulsar = XIC)" if n in nc else "")
              for n, (t, b) in a_in.items()]
    filas += ["", "Salidas del PLC (tag global -> FluidSIM In):"]
    filas += [f"  {t}.{b} -> {n} ({tp})" for (n, tp), (t, b) in zip(salidas, a_out.values())]
    filas += ["", "Puesta en marcha (guia del curso):",
              f"  1. Logix Emulate: controlador Emulate 5570 v{version} en la ranura {ranura} del chasis virtual; descargar"
              f" el .ACD (ruta AB_VBP-1\\{ranura}) y RUN.",
              f"  2. RSLinx Classic: DDE/OPC > Topic Configuration > New '{topico}' -> el controlador emulado -> Apply, Done.",
              "  3. FluidSIM (en la misma PC que RSLinx): Opciones > Conexion de OPC/DDE > Modo OPC.",
              f"     Los bloques ya vienen con '{SERVIDOR}' y [{topico}]{TAG_IN} / [{topico}]{TAG_OUT}.",
              "  4. Simular en FluidSIM y pulsar la marcha: el PLC manda las electrovalvulas."]
    return "\n".join(filas) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="PITXIN -> FluidSIM con bloques OPC + PLC para Logix Emulate")
    ap.add_argument("src")
    ap.add_argument("--salida")
    ap.add_argument("--nombre")
    ap.add_argument("--topico", default=TOPICO)
    ap.add_argument("--version", type=int, default=VERSION)
    ap.add_argument("--ranura", type=int, default=RANURA)
    a = ap.parse_args(argv)
    src = open(a.src, encoding="utf-8").read()
    base = os.path.splitext(os.path.basename(a.src))[0]
    carpeta = a.salida or os.path.dirname(os.path.abspath(a.src))
    os.makedirs(carpeta, exist_ok=True)
    nombre = a.nombre or re.sub(r"_+", "_", re.sub(r"\W", "_", base)).strip("_")[:36] + "_OPC"
    if not re.match(r"[A-Za-z]", nombre):              # Studio 5000: el nombre empieza con letra (01_x -> P_01_x)
        nombre = ("P_" + nombre)[:40]
    P0, P, marcas, res = cargar(src)
    entradas, salidas, nc = senales(P0, P)
    if not salidas:
        raise ErrorOPC("el programa no tiene solenoides ni lamparas que mande el PLC")
    a_in, a_out = asignar(entradas, salidas)
    ct = os.path.join(carpeta, f"{base}_OPC.ct")
    generar_ct(P, marcas, entradas, salidas, nc, ct, a.topico)
    prob = verificar_ct(ct, a_in, a_out, a.topico)
    av = [x for x in ctgen.revisar(ct) if "DDE" not in x]
    so, cr = ctgen.solapes(ct), ctgen.cruces(ct)
    print(f"OK {ct}  [{len(entradas)} entradas, {len(salidas)} salidas por OPC, sin reles]")
    print(f"   avisos {len(av)}, solapes {len(so)}, cruces {len(cr)}, conexiones OPC {'OK' if not prob else 'MAL'}")
    for x in av + so + cr + prob:
        print("   aviso:", x)
    suf = "" if a.version == VERSION else f"_v{a.version}"
    l5x = os.path.join(carpeta, f"{base}_OPC{suf}.L5X")
    rungs, avisos, _, _ = generar_l5x(src, l5x, nombre, a_in, a_out, nc, a.version, a.ranura)
    print(f"OK {l5x}  [Logix Emulate v{a.version}, ranura {a.ranura}, {len(rungs)} rungs, tags {TAG_IN}/{TAG_OUT}]")
    for t, cm in rungs:
        print(f"   {t}" + (f"    ; {cm.splitlines()[0]}" if cm else ""))
    for x in avisos:
        print("   aviso:", x)
    txt = os.path.join(carpeta, f"{base}_OPC{suf}.txt")
    open(txt, "w", encoding="utf-8").write(tabla(nombre, entradas, salidas, a_in, a_out, nc, a.topico, a.version, a.ranura))
    print(f"OK {txt}")
    malos = 0
    for ev, ok, obt, esp in probar_emulado(src, ct):
        print(f"test PLC emulado {ev} -> {'OK' if ok else 'DISTINTO'}" + ("" if ok else f"\n   obtenido: {obt}\n   esperado: {esp}"))
        malos += not ok
    return 0 if not prob and not malos else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ErrorOPC, pitxin.PitxinError) as e:
        print("ERROR\n" + str(e))
        sys.exit(1)
