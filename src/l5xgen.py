"""Generador de proyectos .L5X para RSLogix 5000 / Studio 5000 (laboratorio EE621M, CompactLogix L32E).

Toma ecuaciones de mando al estilo PITXIN (las mismas que disena el nivel `seq` de pc1 (FluidSIM)):
    K1 = (KM S1 | K1) K2'        memoria: rung con OTE
    T1 2s = K2 S4                temporizador TON (preset en ms en el tag)
    Z1 3 = K1 B7                 contador CTU;   Z1.r = K4   ->  RES(Z1)
    K5.s = ...  /  K5.r = ...    enclavar / desenclavar (OTL / OTU)
    Y1 = K1 | K2 S2'             bobina de electrovalvula (alias a la salida del PLC)
y escribe un .L5X que RSLogix importa, sobre la plantilla de hardware real del laboratorio
(1769-L32E + IQ16 slot 1 + OW16 slot 2 + IF8 + OF8C + HSC).

Contactos: `X` = examinar si cerrado (XIC), `X'` = examinar si abierto (XIO). Para entradas cableadas NC
(S10 = pulsador de paro NC en el laboratorio) se invierte: en el PLC la entrada vale 1 en reposo, asi que
"S10 sin pulsar" (S10' en el circuito de reles) es XIC(S10).
Contacto de temporizador/contador: `T1` -> T1.DN.

(c) 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.
"""
import datetime
import os
import re
from xml.sax.saxutils import escape

AQUI = os.path.dirname(os.path.abspath(__file__))
PLANTILLAS = {17: os.path.join(AQUI, "plantillas", "lab_L32E_v17.L5X")}

# Laboratorio L2 FIEE-UNI (Material de laboratorio para la PC2)
LAB = {
    "S1": ("Local:1:I.Data.0", "Cilindro A retraido (final de carrera mecanico)", "NA"),
    "S2": ("Local:1:I.Data.1", "Cilindro A extendido (final de carrera mecanico)", "NA"),
    "S3": ("Local:1:I.Data.2", "Cilindro B retraido (final de carrera mecanico)", "NA"),
    "S4": ("Local:1:I.Data.3", "Cilindro B extendido (final de carrera mecanico)", "NA"),
    "B5": ("Local:1:I.Data.4", "Cilindro C retraido (sensor magnetico)", "NA"),
    "B6": ("Local:1:I.Data.5", "Cilindro C extendido (sensor inductivo)", "NA"),
    "B7": ("Local:1:I.Data.6", "Sensor de proximidad B7", "NA"),
    "B8": ("Local:1:I.Data.7", "Sensor de proximidad B8", "NA"),
    "S9": ("Local:1:I.Data.9", "Pulsador de marcha (NA)", "NA"),
    "S10": ("Local:1:I.Data.10", "Pulsador de paro (NC)", "NC"),
    "Y1": ("Local:2:O.Data.1", "Electrovalvula 5/2 monoestable del cilindro A", None),
    "Y2": ("Local:2:O.Data.3", "Electrovalvula 5/2 monoestable del cilindro B", None),
    "Y3": ("Local:2:O.Data.5", "Electrovalvula 5/2 monoestable del cilindro C", None),
    "Y4": ("Local:2:O.Data.7", "Electrovalvula 3/2 NC del cilindro D", None),
}


class ErrorL5X(Exception):
    pass


# ---------------------------------------------------------------- ecuaciones -> texto neutro
def _tokens(expr):
    toks = re.findall(r"\(|\)|\||[A-Za-z_][\w.]*'?|\S", expr)
    for t in toks:
        if not re.fullmatch(r"\(|\)|\||[A-Za-z_][\w.]*'?", t):
            raise ErrorL5X(f"simbolo no valido '{t}' en: {expr}")
    return toks


def _parse(expr):
    """expr -> arbol: ('o', [terminos]) | ('y', [factores]) | ('lit', nombre, negado)"""
    toks = _tokens(expr)
    pos = 0

    def o():
        nonlocal pos
        ramas = [y()]
        while pos < len(toks) and toks[pos] == "|":
            pos += 1
            ramas.append(y())
        return ramas[0] if len(ramas) == 1 else ("o", ramas)

    def y():
        nonlocal pos
        fs = []
        while pos < len(toks) and toks[pos] not in ("|", ")"):
            if toks[pos] == "(":
                pos += 1
                fs.append(o())
                if pos >= len(toks) or toks[pos] != ")":
                    raise ErrorL5X(f"falta ')' en: {expr}")
                pos += 1
            else:
                t = toks[pos]
                pos += 1
                fs.append(("lit", t.rstrip("'"), t.endswith("'")))
        if not fs:
            raise ErrorL5X(f"termino vacio en: {expr}")
        return fs[0] if len(fs) == 1 else ("y", fs)

    arbol = o()
    if pos != len(toks):
        raise ErrorL5X(f"sobra '{toks[pos]}' en: {expr}")
    return arbol


class Traductor:
    def __init__(self, entradas_nc=(), temporizadores=(), contadores=()):
        self.nc = set(entradas_nc)
        self.tiempos = set(temporizadores)
        self.cuentas = set(contadores)

    def contacto(self, nombre, negado):
        base = nombre
        if nombre in self.tiempos or nombre in self.cuentas:
            base = nombre + ".DN"
        if nombre in self.nc:
            negado = not negado
        return f"{'XIO' if negado else 'XIC'}({base})"

    def texto(self, arbol, dentro=False):
        """Formato de RSLogix: en serie sin espacios; dentro de una rama, separado por espacios."""
        tipo = arbol[0]
        if tipo == "lit":
            return self.contacto(arbol[1], arbol[2])
        if tipo == "y":
            sep = " " if dentro else ""
            return sep.join(self.texto(f, dentro) for f in arbol[1])
        return "[" + " ,".join(self.texto(r, True) for r in arbol[1]) + " ]"


def ecuaciones_a_rungs(lineas, entradas_nc=("S10",)):
    """Lineas PITXIN de mando -> (rungs [(texto, comentario)], tags internos {nombre: (tipo, preset)})."""
    limpias = []
    for l in lineas:
        l = l.split("#", 1)[0].strip()
        if l and l != "---" and "=" in l:
            limpias.append(l)
    tim, cnt = {}, {}
    for l in limpias:
        izq = l.split("=", 1)[0].split()
        if len(izq) == 2 and re.fullmatch(r"[\d.]+(ms|s|min)?", izq[1]):
            m = re.fullmatch(r"([\d.]+)(ms|s|min)?", izq[1])
            n, u = float(m.group(1)), m.group(2)
            if u in ("s", "min", "ms"):
                tim[izq[0]] = int(round(n * {"ms": 1, "s": 1000, "min": 60000}[u]))
            else:
                cnt[izq[0]] = int(n)
    tr = Traductor(entradas_nc, tim, cnt)
    rungs, internos = [], {}
    for l in limpias:
        izq, der = [s.strip() for s in l.split("=", 1)]
        partes = izq.split()
        nombre = partes[0]
        cond = tr.texto(_parse(der))
        if nombre in tim and len(partes) == 2:
            rungs.append((f"{cond}TON({nombre},?,?);", f"{nombre}: {tim[nombre] / 1000:g} s"))
            internos[nombre] = ("TIMER", tim[nombre])
        elif nombre in cnt and len(partes) == 2:
            rungs.append((f"{cond}CTU({nombre},?,?);", f"{nombre}: cuenta {cnt[nombre]}"))
            internos[nombre] = ("COUNTER", cnt[nombre])
        elif nombre.endswith(".r") and nombre[:-2] in cnt:
            rungs.append((f"{cond}RES({nombre[:-2]});", None))
        elif nombre.endswith(".s") or nombre.endswith(".r"):
            base = nombre[:-2]
            rungs.append((f"{cond}{'OTL' if nombre.endswith('.s') else 'OTU'}({base});", None))
            internos.setdefault(base, ("BOOL", None))
        else:
            rungs.append((f"{cond}OTE({nombre});", None))
            internos.setdefault(nombre, ("BOOL", None))
    usados = set(re.findall(r"\((\w+)", " ".join(t for t, _ in rungs)))
    for u in usados:
        if u not in internos and u not in LAB and not u.startswith("Local"):
            internos[u] = ("BOOL", None)
    return rungs, internos


# ---------------------------------------------------------------- escritura del L5X
def _cdata(t):
    return "<![CDATA[" + t.replace("]]>", "]]]]><![CDATA[>") + "]]>"


PID_BITS = ("EN", "CT", "CL", "PVT", "DOE", "SWM", "CA", "MO", "PE", "NDF", "NOBC", "NOZC", "INI", "SPOR", "OLL", "OLH",
            "EWD", "DVNA", "DVPA", "PVLA", "PVHA")
PID_REALES = {"SP": 0.0, "KP": 1.0, "KI": 0.0, "KD": 0.0, "BIAS": 0.0, "MAXS": 0.0, "MINS": 0.0, "DB": 0.0, "SO": 0.0,
              "MAXO": 100.0, "MINO": 0.0, "UPD": 1.0, "PV": 0.0, "ERR": 0.0, "OUT": 0.0, "PVH": 0.0, "PVL": 0.0, "DVP": 0.0,
              "DVN": 0.0, "PVDB": 0.0, "DVDB": 0.0, "MAXI": 0.0, "MINI": 0.0, "TIE": 0.0, "MAXCV": 0.0, "MINCV": 0.0,
              "MINTIE": 0.0, "MAXTIE": 0.0}


def _tag_pid(nombre, valores, desc=""):
    """Tag PID con el formato Decorated que exporta RSLogix. valores: miembros REAL (SP, KP, MAXI...) o bits (SWM...)."""
    malos = set(valores) - set(PID_REALES) - set(PID_BITS)
    if malos:
        raise ErrorL5X(f"{nombre}: miembros de PID desconocidos: {sorted(malos)}")
    m = ['<DataValueMember Name="CTL" DataType="DINT" Radix="Decimal" Value="0"/>']
    m += [f'<DataValueMember Name="{b}" DataType="BOOL" Value="{int(bool(valores.get(b, 0)))}"/>' for b in PID_BITS]
    m += [f'<DataValueMember Name="{r}" DataType="REAL" Radix="Float" Value="{float(valores.get(r, d))!r}"/>'
          for r, d in PID_REALES.items()]
    m.append('<ArrayMember Name="DATA" DataType="REAL" Dimensions="17" Radix="Float">\n'
             + "\n".join(f'<Element Index="[{i}]" Value="0.0"/>' for i in range(17)) + "\n</ArrayMember>")
    return (f'<Tag Name="{nombre}" TagType="Base" DataType="PID">{desc}\n<Data Format="Decorated">'
            '<Structure DataType="PID">\n' + "\n".join(m) + "\n</Structure>\n</Data>\n</Tag>")


def _tag_xml(nombre, tipo, preset=None, descripcion=None, alias=None):
    desc = f"\n<Description>\n{_cdata(descripcion)}\n</Description>" if descripcion else ""
    if alias:
        return f'<Tag Name="{nombre}" TagType="Alias" Radix="Decimal" AliasFor="{alias}">{desc}\n</Tag>'
    if tipo == "BOOL":
        return (f'<Tag Name="{nombre}" TagType="Base" DataType="BOOL" Radix="Decimal">{desc}\n<Data>00</Data>\n'
                '<Data Format="Decorated"><DataValue DataType="BOOL" Radix="Decimal" Value="0"/>\n</Data>\n</Tag>')
    if tipo in ("SINT", "INT", "DINT"):
        n = {"SINT": 1, "INT": 2, "DINT": 4}[tipo]
        return (f'<Tag Name="{nombre}" TagType="Base" DataType="{tipo}" Radix="Decimal">{desc}\n'
                f'<Data>{" ".join(["00"] * n)}</Data>\n'
                f'<Data Format="Decorated"><DataValue DataType="{tipo}" Radix="Decimal" Value="0"/>\n</Data>\n</Tag>')
    if tipo == "REAL":
        return (f'<Tag Name="{nombre}" TagType="Base" DataType="REAL" Radix="Float">{desc}\n'
                f'<Data Format="Decorated"><DataValue DataType="REAL" Radix="Float" Value="{float(preset or 0)!r}"/>\n'
                '</Data>\n</Tag>')
    if tipo == "PID":                                   # preset: {miembro: valor}, p. ej. {"SP": 100.0, "KP": 1.5}
        return _tag_pid(nombre, preset or {}, desc)
    if tipo in ("TIMER", "COUNTER"):
        pre = int(preset or 0)
        crudo = " ".join(f"{b:02X}" for b in (b"\0\0\0\0" + pre.to_bytes(4, "little", signed=True) + b"\0\0\0\0"))
        bits = ("EN", "TT", "DN") if tipo == "TIMER" else ("CU", "CD", "DN", "OV", "UN")
        miembros = "\n".join(f'<DataValueMember Name="{b}" DataType="BOOL" Value="0"/>' for b in bits)
        return (f'<Tag Name="{nombre}" TagType="Base" DataType="{tipo}">{desc}\n<Data>{crudo}</Data>\n'
                f'<Data Format="Decorated"><Structure DataType="{tipo}">\n'
                f'<DataValueMember Name="PRE" DataType="DINT" Radix="Decimal" Value="{pre}"/>\n'
                f'<DataValueMember Name="ACC" DataType="DINT" Radix="Decimal" Value="0"/>\n{miembros}\n'
                '</Structure>\n</Data>\n</Tag>')
    raise ErrorL5X(f"tipo de tag no soportado: {tipo}")


def escribir(ruta, nombre, rungs, internos, alias=None, descripciones=None, version=17,
             comentario_proyecto=None, rutina="MainRoutine", programa="MainProgram",
             plantilla=None, tags_controlador=None, tarea_ms=None):
    """rungs: [(texto_neutro, comentario|None)]; internos: {nombre: (tipo, preset)};
    alias: {nombre: direccion} (por defecto, los del laboratorio que se usen en los rungs).
    plantilla: otro .L5X de hardware (p. ej. el PLC virtual de Logix Emulate) en vez del laboratorio.
    tags_controlador: [(nombre, tipo, descripcion)] tags globales (p. ej. Inputs/Ouputs INT para el puente OPC)."""
    if plantilla is None and version not in PLANTILLAS:
        raise ErrorL5X(f"no hay plantilla para la version {version}")
    if not re.fullmatch(r"[A-Za-z_]\w{0,39}", nombre):
        raise ErrorL5X("nombre de proyecto: letras, numeros y _ (max 40), sin empezar con numero")
    texto = open(plantilla or PLANTILLAS[version], encoding="utf-8").read()
    if tags_controlador:
        globales = "<Tags>\n" + "\n".join(_tag_xml(n, t, descripcion=d) for n, t, d in tags_controlador) + "\n</Tags>"
        i = texto.index("<Programs>")
        cab = re.sub(r"<Tags/>|<Tags>.*?</Tags>", lambda m: globales, texto[:i], count=1, flags=re.S)
        if cab == texto[:i]:
            raise ErrorL5X("la plantilla no tiene seccion <Tags> del controlador")
        texto = cab + texto[i:]
    usados = set(re.findall(r"\((\w+)", " ".join(t for t, _ in rungs)))
    if alias is None:
        alias = {n: LAB[n][0] for n in sorted(usados) if n in LAB}
    descripciones = dict(descripciones or {})
    for n in alias:
        if n in LAB and n not in descripciones:
            descripciones[n] = LAB[n][1]
    tags = [_tag_xml(n, None, descripcion=descripciones.get(n), alias=d) for n, d in sorted(alias.items())]
    tags += [_tag_xml(n, t, p, descripciones.get(n)) for n, (t, p) in sorted(internos.items()) if n not in alias]
    xr = []
    for i, (t, c) in enumerate(rungs):
        if i == 0 and comentario_proyecto:
            c = comentario_proyecto + (("\n" + c) if c else "")
        com = f"<Comment>\n{_cdata(c)}\n</Comment>\n" if c else ""
        xr.append(f'<Rung Number="{i}" Type="N">\n{com}<Text>\n{_cdata(t)}\n</Text>\n</Rung>')
    prog = (f'<Programs>\n<Program Name="{programa}" TestEdits="false" MainRoutineName="{rutina}" Disabled="false">\n'
            f'<Tags>\n' + "\n".join(tags) + '\n</Tags>\n<Routines>\n'
            f'<Routine Name="{rutina}" Type="RLL">\n<RLLContent>\n' + "\n".join(xr) + '\n</RLLContent>\n</Routine>\n'
            '</Routines>\n</Program>\n</Programs>')
    tipo_tarea = f'Type="PERIODIC" Rate="{tarea_ms}"' if tarea_ms else 'Type="CONTINUOUS"'   # tarea_ms: tarea periodica
    tareas = (f'<Tasks>\n<Task Name="MainTask" {tipo_tarea} Priority="10" Watchdog="500" '
              'DisableUpdateOutputs="false" InhibitTask="false">\n<ScheduledPrograms>\n'
              f'<ScheduledProgram Name="{programa}"/>\n</ScheduledPrograms>\n</Task>\n</Tasks>')
    texto = re.sub(r"<Programs>.*?</Programs>", lambda m: prog, texto, count=1, flags=re.S)
    texto = re.sub(r"<Tasks>.*?</Tasks>", lambda m: tareas, texto, count=1, flags=re.S)
    texto = re.sub(r'TargetName="[^"]*"', f'TargetName="{nombre}"', texto, count=1)
    texto = re.sub(r'(<Controller Use="Target" Name=")[^"]*"', lambda m: m.group(1) + nombre + '"', texto, count=1)
    ahora = datetime.datetime.now().strftime("%a %b %d %H:%M:%S %Y")
    texto = re.sub(r'ExportDate="[^"]*"', f'ExportDate="{ahora}"', texto, count=1)
    with open(ruta, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(texto)
    return ruta
