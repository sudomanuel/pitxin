# PITXIN

**A text language, compiler and decompiler for electro-pneumatic circuits in FluidSIM**

![Python](https://img.shields.io/badge/python-3.10%2B-3776AB)
![Target](https://img.shields.io/badge/target-FluidSIM--P%204.5%20(.ct)-0B6E99)
![PLC](https://img.shields.io/badge/export-Allen--Bradley%20L5X-B22222)
![License](https://img.shields.io/badge/license-all%20rights%20reserved-555555)

PITXIN describes an electro-pneumatic system in a few lines of text and turns it into a complete
FluidSIM-P 4.5 circuit file (`.ct`): cylinders, valves, air supply, limit switches, the relay
ladder with its +24 V and 0 V rails, timers, counters, lamps and the state diagram, with **every
wire routed and stored in the file** so that no wire touches another or crosses a component. The
same program can be simulated from code, exported as an Allen-Bradley ladder program for Studio 5000,
and recovered from any existing circuit by the decompiler.

<p align="center">
  <img src="docs/media/live_simulation.gif" width="900" alt="Live simulation of a compiled circuit">
</p>
<p align="center"><sub><b>A compiled circuit running in the built-in simulator.</b> Four cylinders,
sequence <code>B+ A+ B- D+ [2s] A- D- B+ A+ B- (C+ D+) [2s] A- (C- D-)</code>, start/stop and emergency
stop. Energised wires are red, pressurised tubes blue, active coils yellow.</sub></p>

## The problem it solves

In FluidSIM a control circuit is drawn by hand: every contact, coil and wire is placed with the
mouse. A four-cylinder sequence with memories, timers and an emergency stop easily holds sixty
contacts and a few hundred wire segments. Drawing it is slow, changing the sequence means redrawing
most of it, and an error in one contact only shows up when the simulation stalls. The circuit
also lives only in a binary-like drawing format, so it cannot be versioned, compared or generated.

PITXIN moves the circuit into text:

| | Drawing by hand | PITXIN |
|---|---|---|
| Size of the source | one large drawing | 1 to 30 lines |
| Changing the sequence | redraw the ladder | edit one line, recompile |
| Wiring | manual, crossings frequent | routed automatically: 0 overlaps, 0 crossings |
| Checking the sequence | open FluidSIM and watch | `test` lines checked on every compile |
| Same control on a PLC | rewrite it in Studio 5000 | `--l5x` exports the ladder |
| Existing circuits | stay as drawings | decompiled back to text |

## The language in one example

```text
cil A bi S1 S2 Y1 Y2          # cylinder, bistable 5/2 valve, limit switches, solenoids
cil B bi B1 B2 Y3 Y4
cil C bi B3 B4 Y5 Y6
cil D 53 S3 B5 Y7 Y8          # 5/3 valve, exhaust centre: no pressure in an emergency
diag A B C D 30s

seq B+ A+ B- D+ [2s] A- D- B+ A+ B- (C+ D+) [2s] A- (C- D-)
marcha S4 paro S5             # start, stop
emergencia S0                 # latched emergency switch

test S4, S0=1@5 -> B+ A+ B- D+ A-
```

From the `seq` line the compiler **designs the control itself**: it splits the sequence into groups
without repeated cylinders, creates one memory relay per group (minimum step-by-step method) or one
per step (maximum method), or n−1 relays in the cascade method, adds the start/stop latch, the
emergency relay and a shared timer for the waits, and then lays out the full relay ladder. Every
`test` line runs the compiled circuit in the simulator and compares the resulting sequence with
the expected one.

The same control can be written rung by rung when the design needs something the generator does not
produce:

```text
KM = (S4 | KM) S5' KE           # space = series, | = parallel, ' = normally closed
K1 = (K4 S1 | KM K3' K4' | K1) K2' KE
T1 2s = K2 B5 | K4 B4 B5
Y1 = K1 B2 | K3 B2
```

<table>
  <tr>
    <td width="50%"><img src="docs/media/step_diagram.png" alt="Step diagram"></td>
    <td width="50%"><img src="docs/media/timing_chart.png" alt="Timing chart from the simulator"></td>
  </tr>
  <tr>
    <td><sub><b>Step diagram generated from the sequence.</b> Bands show which memory relay enables
    each step, and the bottom rows list the movement, the signal that enables it and the waits.</sub></td>
    <td><sub><b>Timing chart from the code simulator.</b> Cylinder strokes, memory relays, timer and
    solenoids over two cycles, obtained without opening FluidSIM.</sub></td>
  </tr>
</table>

## How it works

1. **Parser and control design** (`pitxin.py`, `secuencia.py`). The text becomes a model of
   cylinders, valves, signals and rungs. A `seq` line is expanded into rungs by the chosen method;
   `--expandir` prints the expanded program.
2. **Layout and routing** (`ctgen.py`, `escalera.py`). Components are placed on a grid, the ladder
   is built with symmetric rails, and each wire is routed as an orthogonal path that avoids bodies,
   pins and other wires. The compiler reports overlaps and crossings, and a clean compile reads
   `avisos 0, solapes 0, cruces 0`. The sheet is sized to fit the drawing.
3. **FluidSIM file** (`ctgen.py`, `ctlz.py`). The circuit is written in FluidSIM's native `.ct`
   format, including the stored wire geometry, so the file opens directly in FluidSIM.
4. **Simulation** (`ctsim.py`). The simulator reads the netlist of any `.ct` and advances in time:
   NO/NC/changeover contacts, relays, timers, counters, lamps, 5/2, 5/3 and 3/2 valves, flow
   controls and cylinders with their stroke and chamber pressure.
5. **Decompiler** (`decompilar.py`). Any `.ct`, hand-drawn or generated, is read back into PITXIN.
   Compiling the result reproduces the same circuit, redrawn without crossings.
6. **PLC export** (`l5xgen.py`, `plcsim.py`, `opc.py`). The rungs become an `.L5X` project for an
   Allen-Bradley CompactLogix in Studio 5000 / RSLogix 5000: NO contact → XIC, NC → XIO, relay → OTE,
   timer → TON/TOF, counter → CTU/RES, with I/O aliases and a comment on every rung. A built-in PLC
   emulator scans that ladder like a controller, and an OPC package lets FluidSIM run the pneumatics
   while the PLC runs the control.

<p align="center">
  <img src="docs/media/ladder.png" width="760" alt="Exported ladder program">
</p>
<p align="center"><sub><b>The cascade example exported to Allen-Bradley ladder logic</b> (first
rungs), with the I/O address under each contact and the generated comment above each rung.</sub></p>

## PITXIN Studio

`pitxin_studio.py` is a desktop editor that brings everything together: syntax highlighting,
compile on F5, and tabs for the step diagram, the control design tables, the code simulation, the
live circuit (with buttons you can press while it runs), the ladder for the PLC and the I/O table.
It can be packaged as a single Windows executable with PyInstaller.

## Getting started

```bash
cd src
python pitxin.py ../examples/02_secuencia_con_marcha_paro_y_emergencia.pitxin       # -> .ct + tests
python pitxin.py ../examples/01_solo_la_secuencia.pitxin --expandir                  # show the generated rungs
python pitxin.py ../examples/09_cascada_para_el_plc.pitxin --l5x out.L5X             # Studio 5000 project
python decompilar.py circuit.ct -o circuit.pitxin                                     # FluidSIM -> text
python pitxin_studio.py                                                               # the editor
```

The compiler, simulator and decompiler use only the Python standard library. Pillow is needed only
to regenerate the figures with `tools/make_media.py`.

## Examples

| File | What it shows |
|---|---|
| `01_solo_la_secuencia` | one line: two cylinders designed from the sequence alone |
| `02_secuencia_con_marcha_paro_y_emergencia` | four cylinders, waits, start/stop and emergency stop |
| `03_mando_escrito_a_mano` | the same control written rung by rung |
| `04_memoria_auxiliar` | a repeated sub-sequence solved by hand with 4 group memories and one auxiliary relay instead of 8 |
| `05_metodo_maximo_con_monoestables` | maximum method with spring-return valves |
| `06_contador_temporizador_y_lamparas` | a counter, an off-delay timer, a lamp and a horn |
| `07_neumatica_avanzada` | an intermediate stroke mark, flow controls, a pressure-centre 5/3 valve and a normally open 3/2 valve |
| `08_regulador_y_marcas_intermedias` | speed set by flow regulators and intermediate marks detected at speed |
| `09_cascada_para_el_plc` | cascade method, exported to an `.L5X` PLC project |

Each example is compiled in `examples/` next to its source, so the `.ct` files can be opened in
FluidSIM without running anything.

## Repository structure

```text
src/        compiler, router, simulator, decompiler, PLC export and PITXIN Studio
examples/   nine programs with their compiled .ct files and one .L5X export
docs/       language reference (Spanish) and the figures of this page
tools/      script that renders the figures and the animation from the examples
```

The complete language reference, with every statement, component and option, is in
[`docs/guia_del_lenguaje.md`](docs/guia_del_lenguaje.md).

## Author

Manuel Inocencio Pusma Jurado · [github.com/sudomanuel](https://github.com/sudomanuel)

© 2026 Manuel Inocencio Pusma Jurado. All rights reserved. See [LICENSE](LICENSE).
