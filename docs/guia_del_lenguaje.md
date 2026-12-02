# Guía de PITXIN y PITXIN Studio

PITXIN y PITXIN Studio 2.0 · © 2026 Manuel Inocencio Pusma Jurado. Todos los derechos reservados.

## 1. Qué es PITXIN

PITXIN es un lenguaje de texto para describir circuitos **electroneumáticos** de FluidSIM-P 4.5 (Festo).
Un programa PITXIN es un archivo `.pitxin` de pocas líneas; el compilador lo convierte en un circuito `.ct`
listo para abrir en FluidSIM, con:

- los cilindros, sus válvulas, fuentes de aire, reglas con los finales de carrera y los tubos;
- el mando eléctrico en escalera: rieles de +24 V y 0 V, contactos, relés, temporizadores, contadores y bobinas;
- el diagrama de estado con una onda por cilindro;
- **cada cable trazado y guardado en el archivo**, de modo que ningún cable toca a otro ni pasa sobre un componente;
- el tamaño de hoja justo para que todo quepa.

Además, el compilador **simula** el circuito por código (para comprobar la secuencia antes de abrir FluidSIM),
el **decompilador** hace el camino inverso (lee cualquier `.ct` y lo escribe en PITXIN) y el mismo programa se
**exporta al PLC Allen-Bradley** como proyecto `.L5X` de Studio 5000 / RSLogix 5000 (sección 9).

## 2. ¿Se escribe la secuencia o se escribe PITXIN?

Todo lo que se escribe es PITXIN. La secuencia es **una instrucción más** del lenguaje (`seq`), la de más alto
nivel: con ella el compilador diseña solo el mando eléctrico. Hay cuatro maneras de trabajar, de la más
corta a la más detallada:

| Forma | Qué escribes | Qué hace el compilador |
|---|---|---|
| 1. Solo la secuencia | `seq A+ B+ A- B-` | Declara los cilindros, crea el pulsador de marcha y diseña todo el mando |
| 2. Secuencia + declaraciones | cilindros, `seq`, marcha, paro, emergencia... | Usa tus nombres y tus válvulas y diseña el mando |
| 3. Mando escrito a mano | cilindros y un peldaño por bobina | Dibuja exactamente tu mando |
| 4. Mezcla | `seq` + algunos peldaños tuyos | Tus peldaños reemplazan o se suman a los generados |

- Usa la **forma 1** para probar una secuencia en segundos (archivo de prueba 01).
- La **forma 2** es la habitual: fijas los nombres de sensores y solenoides y el tipo de válvula de cada
  cilindro (archivo 02).
- La **forma 3** sirve cuando quieres tu propia lógica: memorias auxiliares, contadores, condiciones
  especiales (archivos 03 y 04).
- En la **forma 4**, una línea escrita a mano con el mismo nombre de bobina que una generada la
  reemplaza, y las líneas nuevas (lámparas, contadores...) se agregan. F8 muestra el programa completo en
  PITXIN para que lo edites.

## 3. Cómo se trabaja en PITXIN Studio

1. **Escribe** el programa, o abre uno de los archivos de prueba (al inicio de esta guía, F1, o en el menú
   *Ayuda > Archivos de prueba*).
2. **Compila con F5**. El archivo se guarda y se crea el `.ct` al lado, con el mismo nombre.
3. Mira la **Consola**, que se abre sola con el resultado ordenado: si salió bien o qué falló, la **secuencia**,
   **en cifras** (pruebas, circuito, entradas/salidas y PLC) y los **archivos generados**, cada uno con
   *abrir en FluidSIM* / *mostrar en la carpeta* (se pulsan). Debajo, el **detalle del compilador**: si hay un error,
   haz clic en `linea N` y el editor salta a esa línea. La barra de estado repite el resultado en color
   (✓ Compilado · tests · PLC emulado).
4. Mira las pestañas de resultados (cada botón de la barra explica lo que hace si dejas el ratón encima). Todas las
   gráficas se ajustan solas al tamaño del panel, centradas.
   - **Diagrama de pasos**: una fila por cilindro (0 = adentro, 1 = afuera) en cada paso de la secuencia; de fondo,
     el grupo y la memoria que manda cada paso; debajo, el movimiento, lo que lo habilita y las esperas.
   - **Diseño del mando**: tabla de movimientos (memoria, sensor que lo habilita, solenoide y condición de su
     bobina), tabla de memorias (con qué se activa y con qué se desactiva cada una) y todos los peldaños.
   - **Simulación**: la posición de cada cilindro en el tiempo y, debajo, cuándo está encendido cada relé,
     temporizador, contador, solenoide y lámpara.
   - **Circuito en vivo**: el circuito compilado dibujado sin abrir FluidSIM (la neumática y cada bloque de la
     escalera, con los cables tal como quedaron trazados) y su simulación en vivo (sección 3.1).
   - **Ladder (PLC)**: el mismo mando como programa del PLC, dibujado como en Studio 5000 (rieles, contactos,
     bobinas, cajas TON/CTU con su preset, el nombre de cada tag con su descripción encima y su dirección `<...>`
     debajo, y el comentario de cada rung). Arriba se elige cuál ver: el del **PLC CompactLogix** (L32E) o el
     de **FluidSIM + PLC por OPC** (Logix Emulate, tags `Inputs`/`Ouputs`).
   - **Tabla de E/S**: cada sensor, pulsador, solenoide y lámpara con su descripción, su dirección en el PLC del
     tablero (`Local:1:I.Data.n`), su bit OPC para FluidSIM (`Inputs.n`) y si va cableado NC; en otra pestaña,
     los internos (memorias, temporizadores y contadores) que solo existen en el PLC.
   - **Consola**: el resultado de la compilación (punto 3) y el detalle del compilador.
   Enlaces entre vistas: **clic en un rung** del Ladder marca su línea en el editor (y al poner el cursor en una
   línea del mando se marca su rung); **doble clic en una señal** de la Tabla de E/S lleva a donde se declara; en
   **Simulación**, al pasar el ratón por la gráfica se ve el instante, la posición de cada cilindro y lo encendido.
   El panel de abajo se cierra con su botón **✕** (o **Ctrl+J**) para escribir con más espacio, y se vuelve a
   abrir con **Ctrl+J**, con el botón *Mostrar consola* de la barra o con *Ver > Consola y resultados*.
   Al compilar se abre solo.
5. **F6** compila y abre el circuito en FluidSIM para simularlo allí.
6. **Ctrl+E** exporta el mando al PLC Allen-Bradley (`.L5X`, sección 9).
7. **Salida** (en la barra) decide qué archivos deja F5 junto al programa:
   - *FluidSIM con relés*: el `.ct` (como siempre).
   - *PLC CompactLogix (L32E)*: el `.ct` y además el `.L5X` del CompactLogix.
   - *FluidSIM + PLC (OPC)*: además, el paquete del puente OPC: `_OPC.ct` (FluidSIM sin relés: los
     sensores entran al bloque **FluidSIM Out** y el **FluidSIM In** maneja los solenoides), `_OPC.L5X` (Studio
     5000 / Logix Emulate, tags `Inputs`/`Ouputs`) y `_OPC.txt` (qué bit es cada señal y los pasos de RSLinx y
     FluidSIM). Con este destino F6 abre el `_OPC.ct`.
   El destino elegido se recuerda la próxima vez.
8. Para traer un circuito hecho en FluidSIM: **Ctrl+D** (decompilar), edítalo y compila.

### 3.1 Circuito en vivo

- **▶ Simular en vivo** arranca el reloj de la simulación (**⏸** la pausa y **⟲ Reiniciar** vuelve al reposo). La
  velocidad se elige en la lista (0,25x a 4x); 1x es tiempo real.
- Los **pulsadores** se accionan con el ratón: en la barra (*Pulsar: S1 S2...*) o en el dibujo, sobre el pulsador
  (el fondo celeste). Se mantienen pulsados mientras se aprieta el botón; un clic corto dura 0,3 s. Los
  **interruptores y selectores** cambian de estado con cada clic. Pulsar con la simulación en pausa la arranca.
- Colores: **rojo** = cable con tensión (unido a +24 V), **azul** = tubo con presión, **amarillo** = bobina activa
  (relé, solenoide, lámpara), **naranja** = temporizador contando (muestra `1.2/2 s`); los contadores muestran
  `cuenta/preset`; la etiqueta de un final de carrera se pone roja cuando está accionado.
- Los contactos se abren y cierran, los cilindros se mueven y las válvulas cambian de posición como en FluidSIM.
- La rueda del ratón desplaza el dibujo, **Ctrl + rueda** o los botones **−/+** cambian el zoom, **Ajustar** lo
  encaja en la pestaña y arrastrar con el ratón lo mueve. Al elegir esta pestaña el panel se agranda; al salir de
  ella la simulación se pausa.
- **Mando: PLC (ladder)** cambia los relés por el **PLC emulado**, como con un PLC real por OPC, pero sin VM ni
  FluidSIM: se simula el circuito con los bloques **FluidSIM Out** (cada sensor y pulsador es un bit; rojo = 1) y
  **FluidSIM In** (cada bit que enciende el PLC da tensión a su solenoide), y a la derecha aparece el **ladder en
  vivo**, como Studio 5000 en línea: contacto que cierra y bobina activa en verde, temporizadores y contadores con
  su acumulado. El PLC barre el programa cada 2,5 ms (como una tarea continua): un pulso de un solo barrido no
  llega a las válvulas, igual que en el PLC real. Con **Mando: relés** se vuelve al circuito con relés.
- Al compilar con el destino *FluidSIM + PLC (OPC)* la consola también muestra `test PLC emulado ... OK`: cada
  `test` del programa corrido con el PLC emulado mandando el circuito OPC.

| Tecla | Acción |
|---|---|
| F5 | Compilar (y correr los test) |
| F6 | Compilar y abrir en FluidSIM |
| F7 | Simular con lo escrito en *Simular con* (por ejemplo `S1` o `S4, S0=1@5`); abre la pestaña Simulación |
| F8 | Expandir `seq`: ver el programa completo que se genera |
| Ctrl+J | Ocultar o mostrar el panel de consola y resultados (también el botón ✕ del panel y el botón de la barra) |
| F9 | Agrandar o achicar el panel de resultados |
| Ctrl+E | Exportar al PLC Allen-Bradley (`.L5X` de Studio 5000 / RSLogix 5000) |
| Ctrl+D | Decompilar un `.ct` |
| Ctrl+K | Comentar o descomentar las líneas elegidas |
| Ctrl+F / Ctrl+G | Buscar / ir a una línea |
| F1 | Esta guía |

## 4. Estructura de un programa

- Una instrucción por línea. `#` comenta hasta el fin de la línea.
- Los nombres llevan letras, números y `_` (`A`, `S4`, `1B2`, `K_aux`). Mayúsculas y minúsculas son distintas.
- Un nombre no se repite entre cilindros, finales de carrera, pulsadores, presostatos y bobinas.
- El orden recomendado, que es el que siguen los archivos de prueba:

```
# 1. neumática
cil A bi A0 A1 Y1 Y2
cil B mono B0 B1 Y3
reg A+ 30
diag A B 20s
# 2. dispositivos manuales
puls S1 S2
inter S0
# 3. mando: la secuencia (nivel seq) o los peldaños escritos a mano
seq A+ B+ A- B-
marcha S1 paro S2
emergencia S0
# 4. pruebas
test S1 -> A+ B+ A- B-
```

## 5. Neumática

### 5.1 Cilindros y válvulas: `cil`

```
cil NOMBRE VALVULA MARCA_ADENTRO MARCA_AFUERA SOLENOIDE_1 [SOLENOIDE_2] [+MARCA@mm] [@x,y]
```

Cada `cil` dibuja un grupo completo: cilindro, regla con sus finales de carrera, válvula, fuente de aire y tubos.

| Válvula | Cilindro | Solenoides | Sin señal |
|---|---|---|---|
| `bi` | doble efecto | 2: `Y+` `Y-` | 5/2 biestable: se queda como estaba |
| `mono` | doble efecto | 1: `Y+` | 5/2 monoestable: el muelle lo hace entrar |
| `53` | doble efecto | 2 | 5/3 centro a escape: se detiene sin presión |
| `53c` | doble efecto | 2 | 5/3 centro cerrado: se bloquea donde esté |
| `53p` | doble efecto | 2 | 5/3 centro a presión: sale despacio |
| `se` | simple efecto | 1: `Y+` | 3/2 NC: el muelle lo hace entrar |
| `sena` | simple efecto | 1: `Y-` | 3/2 NA: queda afuera; el solenoide lo hace entrar |

- La marca adentro (0) y la marca afuera (1) son los finales de carrera: sus nombres se usan como contactos.
- `@x,y` fija la posición del grupo en píxeles (normalmente no hace falta: los grupos se alinean solos).

### 5.2 Finales de carrera y marcas intermedias

- El **tipo de sensor** sale del nombre: si empieza con `B` (o número + `B`, como `1B2`) es de **proximidad**;
  si no, es un **final de carrera de rodillo**. Para forzarlo: `p:X` (proximidad), `r:X` (rodillo), `d:X` (genérico).
- **Marcas intermedias**: `+A2@50` pone la marca `A2` a 50 mm. Es una leva de 10 mm (de 45 a 55 mm) porque a velocidad
  real FluidSIM no detecta una marca de un solo punto. Para un tramo exacto: `+A2@40-60`.

```
cil A bi A0 A1 Y1 Y2 +A2@50 +B7@20-30
```

### 5.3 Velocidad: reguladores de caudal `reg`

```
reg A+ 30        # A sale más lento: regulador al 30 %
reg A- 60        # A entra más lento
reg A+ 30 in     # estrangula el aire que entra (en vez del que sale)
```

- Por defecto se estrangula el **aire que sale** del cilindro (lo correcto en doble efecto): `reg A+` va en el
  tubo del vástago y `reg A-` en el tubo del émbolo.
- En simple efecto, `reg C+` estrangula la entrada y `reg C-` la salida.
- La velocidad es casi proporcional a la apertura: 100 mm tardan ~0,15 s sin regulador y ~2,7 s al 5 %.

### 5.4 Presostatos `pres`

```
pres PS1 A+ 4    # presostato de 4 bar en el tubo que hace salir a A
pres PS2 A- 3    # en el tubo que hace entrar a A (lado del vástago)
```

`PS1` se usa como contacto en el mando (`K2 = (PS1 | K2) ...`). Se cierra cuando la cámara llega a la presión.
Ojo: si el escape de ese movimiento está estrangulado, la cámara sube a la presión de red al arrancar y el
presostato salta antes de terminar la carrera.

### 5.5 Propiedades

| Escritura | Efecto |
|---|---|
| `A.carrera=200` | carrera de A en mm (cilindro y regla) |
| `A.presion=4` | presión de la fuente de A (bar) |
| `presion 6` | presión de todas las fuentes |
| `A.cil.HUB=150` | cualquier propiedad del cilindro |
| `A.val.NN_FLOW=80` | cualquier propiedad de la válvula |
| `A.fuente.FLOW=500` | cualquier propiedad de la fuente |
| `A.regla.pos1=100` | cualquier propiedad de la regla |
| `A.cil.NOMBRE:F=valor` | crea una propiedad que no existe (tipo F, I, S o B) |

### 5.6 Diagrama de estado, textos y hoja

- `diag A B C 30s`: diagrama de estado de FluidSIM con una onda por cilindro y una ventana de 30 s.
- `txt "texto" @x,y h16`: un texto en el dibujo (h = alto de letra; 14 o 16 se leen bien en FluidSIM).
- `lienzo A2h`: tamaño de hoja (A4, A3, A2, A1; h horizontal, v vertical). Si no se escribe, se elige la hoja
  horizontal más chica en la que cabe todo (casi siempre A3).
- **El dibujo queda centrado en la hoja**, con márgenes iguales a izquierda y derecha, y arriba y abajo.
- **Mallas parejas:** en cada fila de la escalera, todas las ramas en paralelo de arriba se cierran a la misma
  altura, así los contactos que siguen (K2', KE…) quedan en una misma línea y la escalera se ve como una cuadrícula.
- **Títulos como en las láminas de clase:** *CIRCUITO NEUMÁTICO DE FUERZA*, *SECUENCIA DE VÁSTAGOS: …* (la del
  primer `test`), *ZONA DE MANDO* sobre la fila de relés, *ZONA DE OPERACIÓN* sobre la de solenoides (y *CIRCUITO
  DE MANDO ELÉCTRICO* si una fila lleva de los dos). `titulos no` los quita.
- La numeración de los circuitos y la tabla de contactos bajo cada bobina las pone FluidSIM: *Ver > Mostrar
  numeración y tabla de elementos de conmutación* (tecla N).

## 6. Mando eléctrico escrito a mano

### 6.1 Pulsadores, interruptores y selectores

```
puls S1 S2     # pulsadores: vuelven solos al soltarlos
inter S0       # interruptores enclavados (emergencia, señales externas)
sel S3         # selector (interruptor enclavado; manual/automático)
```

Cada uno es NA o NC según cómo se use en los peldaños (`S1` o `S2'`).

### 6.2 Peldaños: `BOBINA = contactos`

Cada línea con `=` es un peldaño de la escalera, entre el riel de +24 V y el de 0 V.

| Símbolo | Significado | Ejemplo |
|---|---|---|
| espacio | serie (Y) | `K1 A1` |
| `\|` | paralelo (O) | `S1 \| KM` |
| `( )` | agrupa | `(S1 \| KM) S2'` |
| `'` | contacto cerrado (NC) | `K2'` |

La serie se une antes que el paralelo: `K1 A1 | K3 B0` es `(K1 A1) | (K3 B0)`. Se puede anidar sin límite.
Un contacto es el nombre de una bobina (relé, temporizador, contador), de un final de carrera, de un presostato
o de un pulsador/interruptor.

```
KM = (S1 | KM) S2'          # marcha con enclavamiento y paro
K1 = (KM A0 B0 | K1) K2'    # memoria: se activa, se mantiene y la borra K2
Y1 = K1                     # solenoide que hace salir a A
```

### 6.3 Tipos de bobina

El tipo sale de la **primera letra** del nombre:

| Letra | Bobina | Ejemplo |
|---|---|---|
| `K` | relé | `K1 = ...` |
| `T` | temporizador a la conexión | `T1 2s = ...` |
| `Z` | contador | `Z1 3 = ...` |
| `Y` | solenoide de una válvula | `Y1 = ...` |
| `H` | lámpara | `H1 = ...` |

Si el nombre no empieza con esa letra se escribe el tipo delante: `rele X = ...`, `ton X 2s = ...`,
`toff X 2s = ...`, `cont X 3 = ...`, `lamp EM = ...`, `boc BZ = ...` (bocina), `y 1Y1 = ...`.

### 6.4 Temporizadores y contadores

- `T1 2s = A1` → a la conexión: su contacto `T1` se cierra 2 s después de que A1 se active.
- `T1 2s off = C1` → a la desconexión: su contacto sigue cerrado 2 s después de que C1 se apague.
- `Z1 3 = A1` → cuenta cada vez que A1 se activa; al llegar a 3 su contacto `Z1` se cierra.
- `Z1.r = S3` → reset del contador (va en la misma fila que `Z1`).

### 6.5 Filas de la escalera

`---` empieza una fila nueva (`fila @x,y` además la ubica). Si una fila es muy larga se parte sola.
Lo usual: memorias y temporizadores en la primera fila y solenoides en la segunda.

### 6.6 Reglas del mando

- Cada bobina se define **una sola vez**. Si necesitas otra condición, agrégala con `|` en el mismo peldaño.
- Si un pulsador o interruptor se usa en varios peldaños, el compilador agrega solo un **relé auxiliar**
  (`KS1 = S1`) y usa sus contactos: FluidSIM no permite repetir la etiqueta de un pulsador en otro contacto.
- Un solenoide `Y` tiene que pertenecer a algún `cil`.

## 7. Nivel seq: el compilador diseña el mando

### 7.1 Escribir la secuencia

```
seq B+ A+ B- D+ [2s] A- D- B+ A+ B- (C+ D+) [2s] A- (C- D-)
```

| Escritura | Significado |
|---|---|
| `A+` / `A-` | A sale / A entra |
| `(C+ D+)` o `C+D+` | movimientos simultáneos (un solo paso) |
| `[2s]` | espera de 2 s antes del paso siguiente |
| `(A+ A-)x3` | repetir tres veces lo que está entre paréntesis |

La secuencia se revisa antes de diseñar: un cilindro no puede salir si ya está afuera, no puede moverse dos
veces en el mismo paso y al final todos deben volver a su posición de reposo (adentro; afuera si es `sena`).

### 7.2 Opciones

| Línea | Valores | Si no se escribe |
|---|---|---|
| `marcha S1` | pulsador de arranque | `S1` |
| `paro S2` | pulsador de paro (termina el ciclo y se detiene) | sin paro |
| `emergencia S0` | interruptor enclavado | sin emergencia |
| `metodo minimo` | `minimo`, `maximo` o `cascada` | `minimo` |
| `memorias n-1` | `n` (una memoria por grupo) o `n-1` (el último grupo sin memoria) | `n` |
| `ciclo continuo` | `continuo` o `unico` | `continuo` si hay paro; si no, `unico` |

Se pueden juntar en una línea: `marcha S4 paro S5`.
Los cilindros que la secuencia usa y no están declarados se declaran solos: válvula 5/2 biestable, finales de carrera
`A0`/`A1` de rodillo y solenoides `Y` libres.

### 7.3 Método paso a paso mínimo (por defecto)

1. La secuencia se parte en **grupos** en los que ningún cilindro se repite:
   `B+ A+ | B- D+ A- | D- B+ A+ | B- (C+ D+) A- | (C- D-)`.
2. Si el último grupo no repite cilindros con el primero, **se une a él** (fusión cíclica): así hay una memoria menos.
3. Cada grupo tiene una **memoria** (relé `K1`, `K2`...). La memoria `Ki` se activa con la memoria anterior y el sensor
   del último movimiento del grupo anterior, se mantiene sola y **la desactiva la memoria siguiente**:
   `K2 = (K1 S2 | K2) K3'`.
4. Dentro de un grupo, el primer movimiento lo manda la memoria sola y cada uno de los siguientes la memoria más el
   sensor del movimiento anterior: `Y1 = K1 B2`.
5. El primer movimiento del ciclo espera además la marcha (`KM`), así el paro detiene la máquina al terminar el ciclo.
6. Con solo dos grupos, la segunda memoria se borra con el sensor final del ciclo y la primera arranca con marcha
   y todo en reposo.

### 7.4 Método paso a paso máximo (`metodo maximo`)

Una memoria por paso. La primera arranca con marcha y **todo en reposo** (`K1 = (KM A0 B0 C0 | K1) K2'`); cada una
se activa con la anterior y el sensor de su paso anterior, y la borra la siguiente; la última la borra `K1`.
Usa más relés que el mínimo, pero cada paso queda explícito.

### 7.5 Método cascada (`metodo cascada`)

Los grupos son los del mínimo (sin unir el último con el primero) y con **n grupos se usan n−1 relés**. Cada grupo
tiene una **línea**: los contactos de las memorias en serie que le dan tensión. Solo una línea tiene tensión a la
vez; la del último grupo es el reposo, con todas las memorias apagadas. Con tres grupos:

| Grupo | Línea | Al terminar el grupo |
|---|---|---|
| 1 | `K1 K2'` | se activa `K2` (y apaga a `K1`) |
| 2 | `K2` | se apaga `K2`: todas apagadas |
| 3 (último) | `K1' K2'` | se activa `K1` (ciclo siguiente) |

- `K1` arranca con marcha y todo en reposo; cada memoria se activa con la anterior y el sensor final del grupo
  anterior y la apaga la siguiente; la última se apaga con el sensor final de su propio grupo:
  `K1 = (KM S1 S3 B5 | K1) K2'`, `K2 = (K1 S4 | K2) B6'`.
- Cada movimiento lleva la línea de su grupo en lugar de la memoria: `Y2 = K1 K2' S2`.
- Las esperas y las bobinas retenidas funcionan igual; en el último grupo la retención suma el sensor donde el
  cilindro está afuera, para no activarse en el reposo: `Y1 = K1 K2' | K2 | K1' K2' B5' S2`.

El archivo de prueba 09 es un ejemplo completo (y listo para exportarlo al PLC).

### 7.6 Memorias n−1 (`memorias n-1`)

Con `metodo minimo` o `maximo`, `memorias n-1` deja **el último grupo sin memoria**: su condición es tener todas
las memorias apagadas (`K1' K2'`), y así se ahorra un relé. Las memorias se encadenan como en la cascada, pero cada
grupo con memoria se habilita con su propio relé (`Y2 = K1 S2`). El que queda sin memoria es siempre el último: el
primero tiene que retener los solenoides de muelle desde el arranque.

### 7.7 Esperas, marcha/paro, emergencia y válvulas con muelle

- **Esperas**: `[2s]` crea un temporizador (`T1 2s = memoria sensor`) y su contacto entra en la bobina del
  movimiento siguiente. Las esperas de igual duración en grupos distintos comparten el temporizador.
- **Marcha/paro**: `KM = (S1 | KM) S2'`. En ciclo único `KM` se borra al empezar el segundo grupo.
- **Emergencia**: `KE = S0'` (S0 es un interruptor enclavado que abre al accionarse). `KE` va en serie en todas las
  memorias y en `KM`; las válvulas biestables reciben `KE'` en su solenoide de retorno; las de muelle vuelven solas;
  la 5/3 queda en su centro. Al quitar la emergencia se pulsa marcha y el primer grupo completa lo que falte.
- **Válvulas con muelle** (`mono`, `se`, `sena`): el solenoide se **retiene** desde que el cilindro se mueve hasta que le
  toca volver, porque si se soltara el muelle lo regresaría antes de tiempo: `Y1 = K1 | K2 B0'`.

### 7.8 Cambiar lo que genera `seq`

- **F8** (o `pitxin.py archivo --expandir`) muestra el programa completo que se genera, en PITXIN normal.
- Para cambiar una bobina generada, escríbela a mano en el mismo archivo: `Y3 = K1 A1 S5` reemplaza a la de `Y3`.
- Las líneas nuevas se agregan: `H1 = KM` (lámpara de marcha), contadores, etc.
- Nombres que usa el nivel seq: `K1`, `K2`... memorias; `KM` marcha; `KE` emergencia; `T1`, `T2`... esperas;
  `KS1`... relés auxiliares de pulsadores.

## 8. Pruebas y simulación

```
test S4 -> B+ A+ B- D+ (C+ D+) A-
test S4, S0=1@5, S0=0@12, S4@14 -> B+ A+ B- D+ A- D- B+
```

**Eventos** (antes de `->`, separados por comas o espacios):

| Evento | Significado |
|---|---|
| `S4` | pulsar S4 (a los 0,5 s; los siguientes pulsos 0,8 s después) |
| `S4@12` | pulsar S4 a los 12 s |
| `S1=1` | enclavar S1 (a los 0,2 s) |
| `S0=1@5` / `S0=0@12` | enclavar / soltar S0 a los 5 s / 12 s |

**Secuencia esperada** (después de `->`): los pasos separados por espacios; `(C+ D+)` o `C+D+` para simultáneos;
`[2s]` se ignora. Se compara con el **comienzo** de la secuencia simulada; si no coincide, la consola muestra lo
esperado y lo obtenido desde la primera diferencia. Con `seq` se agrega sola una prueba del ciclo completo.

El simulador modela válvulas 5/2 (biestable y monoestable), 5/3 (tres centros) y 3/2 NC/NA, reguladores, presostatos,
finales de carrera en cualquier posición, relés, temporizadores, contadores, sensores de 3 hilos y contactos conmutados.
Los cilindros van a unos 600 mm/s sin regulador.

## 9. Exportar al PLC Allen-Bradley (Studio 5000 / RSLogix 5000)

**Ctrl+E** (menú *Archivo > Exportar al PLC Allen-Bradley*, o `pitxin.py programa.pitxin --l5x PROYECTO.L5X`) genera
un proyecto `.L5X` de RSLogix 5000 v17 para el PLC **CompactLogix 1769-L32E** (con sus módulos de
entradas y salidas). Sirve cualquier programa: con `seq` o escrito a mano. **Cada peldaño es un rung** de
`MainProgram / MainRoutine`, en el mismo orden, con un comentario que dice qué hace:

| PITXIN | Ladder |
|---|---|
| contacto `K1` / `K1'` | `XIC(K1)` / `XIO(K1)` |
| serie `A B` | `XIC(A)XIC(B)` |
| paralelo `A \| B` | rama `[XIC(A) ,XIC(B) ]` |
| relé, solenoide o lámpara `K1 = ...` | `OTE(K1)` |
| `T1 2s = ...` (su contacto `T1`) | `TON(T1,?,?)` con preset de 2000 ms (`T1.DN`) |
| `T1 2s off = ...` | `TOF(T1,?,?)` (`T1.DN`) |
| `Z1 3 = ...` (su contacto `Z1`) | `CTU(Z1,?,?)` con preset 3 (`Z1.DN`) |
| `Z1.r = ...` | `RES(Z1)` |

**Entradas y salidas del tablero.** Estos nombres se vuelven *alias* de las entradas y salidas del PLC, con su
descripción:

| Nombre | Dirección | Qué es |
|---|---|---|
| `S1` `S2` | `Local:1:I.Data.0` `.1` | A adentro / afuera |
| `S3` `S4` | `Local:1:I.Data.2` `.3` | B adentro / afuera |
| `B5` `B6` | `Local:1:I.Data.4` `.5` | C adentro / afuera (proximidad) |
| `B7` `B8` | `Local:1:I.Data.6` `.7` | sensores de proximidad |
| `S9` | `Local:1:I.Data.9` | marcha (NA) |
| `S10` | `Local:1:I.Data.10` | paro, **cableado NC** |
| `Y1` `Y2` `Y3` | `Local:2:O.Data.1` `.3` `.5` | solenoides de A, B, C (5/2 monoestables) |
| `Y4` | `Local:2:O.Data.7` | solenoide de D (3/2 NC) |

- Una entrada cableada NC vale 1 en reposo, así que se invierte sola: el paro `S10'` de PITXIN queda `XIC(S10)`.
- Para usar otros nombres u otras direcciones, una línea `plc` por señal (`nc` si está cableada NC):

```
plc S0 Local:1:I.Data.8 nc      # emergencia cableada NC
plc H1 Local:2:O.Data.9         # lámpara
```

- Un nombre sin dirección queda como tag BOOL interno y la consola avisa. Las memorias, `KM`, `KE`, temporizadores
  y contadores siempre son tags internos.
- En RSLogix 5000 / Studio 5000: *File > Open*, tipo `.L5X`; se importa como proyecto nuevo, se verifica
  (*Logic > Verify > Controller*) y se guarda como `.ACD`.

## 10. Decompilar un circuito de FluidSIM

**Ctrl+D** (o `decompilar.py circuito.ct`) lee un `.ct` hecho en FluidSIM y escribe su programa PITXIN:
cilindros (tipo de válvula, finales de carrera y su tipo de sensor, marcas intermedias, reguladores, presostatos,
carrera), diagrama de estado y cada peldaño reducido a serie y paralelo, con las filas del dibujo original.
Lo que PITXIN no puede escribir queda como comentario `# no soportado: ...` (componentes ajenos, contactos que nada
acciona, bobinas sin válvula). Al compilarlo de nuevo, el circuito queda redibujado, ordenado y sin cruces.

**Circuitos con PLC por OPC** (`..._OPC.ct`, con los bloques FluidSIM Out / FluidSIM In y sin relés): ahí el mando no
está en el `.ct` sino en el PLC, así que se lee del **`.L5X` que está junto al `.ct`** (mismo nombre, o su variante
`_v20` / `_v17`). Cada rung vuelve a ser un peldaño (`XIC` contacto, `XIO` contacto negado, `TON`/`TOF` temporizador
con su tiempo, `CTU` contador, `RES` su reset, `OTE` bobina); las entradas cableadas NC se escriben como en el
programa original (`XIC(S5)` con S5 NC → `S5'`); los bits quedan como líneas `plc S1 Inputs.0` / `plc Y1 Ouputs.0`,
y si está el `_prueba.txt` del flujo OPC, sus `test` también. El Studio elige solo la salida **FluidSIM + PLC (OPC)**
y propone guardar `P2.pitxin` (sin `_OPC`): al compilar rehace `P2_OPC.ct`, `.L5X` y `.txt` (el mismo PLC, rung por
rung) y los prueba con el PLC emulado. Si solo hay `.ACD`, expórtalo antes a `.L5X` (Studio 5000: *Save As* `.L5X`).

## 11. Mensajes del compilador

La línea `OK` resume el resultado: número de cilindros, bobinas y contactos, **avisos**, **solapes** (componentes que
se pisan) y **cruces** (cables que se tocan); los dos últimos deben ser 0. Debajo va cada `test` con OK o FALLA.

| Mensaje | Causa | Solución |
|---|---|---|
| `no entiendo "..."` | palabra mal escrita o fuera de lugar | revisa la línea |
| `X no esta definido` | un contacto sin origen | declara X en un `cil`, `puls`/`inter` o como bobina `X = ...` |
| `X ya tiene bobina` | dos peldaños para la misma bobina | únelos en uno con `\|` |
| `Y no es solenoide de ningun cil` | un `Y` que ninguna válvula tiene | corrige el nombre en el `cil` |
| `la valvula bi lleva 2 solenoide(s)` | faltan o sobran solenoides | una válvula `bi`, `53*` lleva 2; `mono`, `se`, `sena` 1 |
| `seq: paso 3: A+ pero A ya esta afuera` | la secuencia no alterna | revisa el orden de los movimientos |
| `seq: la secuencia no vuelve al reposo` | falta el regreso de un cilindro | agrega su retorno al final |
| `X se usa en 2 sitios: se agrego el rele KX` | aviso, no error | no hace falta hacer nada |
| `test ... FALLA` | la simulación no da lo esperado | compara lo esperado y lo obtenido que muestra la consola |

## 12. Archivos de prueba incluidos

| Archivo | Qué muestra |
|---|---|
| 01 solo la secuencia | el programa mínimo: una línea `seq` |
| 02 secuencia con marcha, paro y emergencia | 4 cilindros diseñados por el método mínimo, con esperas y 5/3 |
| 03 mando escrito a mano | el mismo circuito del 02, peldaño por peldaño y comentado |
| 04 memoria auxiliar | un diseño propio (memoria KX) con menos relés que el automático |
| 05 método máximo con monoestables | una memoria por paso y solenoides retenidos |
| 06 contador, temporizador y lámparas | contador con reset, temporizador a la desconexión, propiedades |
| 07 neumática avanzada | marca intermedia, reguladores, presostatos, 5/3 a presión, 3/2 NA, selector |
| 08 regulador y marcas intermedias | velocidad con regulador y detección de marcas a media carrera |
| 09 cascada para el PLC | método cascada (2 relés para 3 grupos) con los nombres del tablero, listo para Ctrl+E |

## 13. Ejemplo comentado

El archivo 02 completo:

```
cil A bi S1 S2 Y1 Y2        # A: 5/2 biestable, sensores S1 (adentro) y S2 (afuera)
cil B bi B1 B2 Y3 Y4        # B1 y B2 empiezan con B: sensores de proximidad
cil C bi B3 B4 Y5 Y6
cil D 53 S3 B5 Y7 Y8        # D: 5/3 centro a escape (sin presión en emergencia)
diag A B C D 30s
seq B+ A+ B- D+ [2s] A- D- B+ A+ B- (C+ D+) [2s] A- (C- D-)
marcha S4 paro S5
emergencia S0
```

Lo que genera (F8):

```
KE = S0'
KM = (S4 | KM) S5' KE
K1 = (K4 S1 | KM K3' K4' | K1) K2' KE     # grupo (C- D-) B+ A+  (unido al último)
K2 = (K1 S2 | K2) K3' KE                  # grupo B- D+ [2s] A-
K3 = (K2 S1 | K3) K4' KE                  # grupo D- B+ A+
K4 = (K3 S2 | K4) K1' KE                  # grupo B- (C+ D+) [2s] A-
T1 2s = K2 B5 | K4 B4 B5                  # las dos esperas comparten T1
---
Y1 = K1 B2 | K3 B2                        # A+ tras B+ (B2) en los grupos 1 y 3
Y2 = K2 T1 | K4 T1 | KE'                  # A- tras la espera; y en emergencia
Y3 = K1 B3 S3 KM | K3 S3                  # B+: el del grupo 1 espera C0, D0 y la marcha
Y4 = K2 | K4 | KE'
Y5 = K4 B1
Y6 = K1 | KE'
Y7 = K2 B1 | K4 B1
Y8 = K1 | K3
```
