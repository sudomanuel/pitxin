# renders the live-simulation gif and the step diagram used in the readme
import os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); SRC = os.path.join(HERE, '..', 'src'); sys.path.insert(0, SRC)
import tkinter as tk, tkinter.font as tkfont
from PIL import ImageGrab, Image
import studio_circuito as VC

from PIL import ImageDraw, ImageFont
_FONTS = {}
def _font(px, bold):
    k = (px, bold)
    if k not in _FONTS:
        try: _FONTS[k] = ImageFont.truetype('segoeuib.ttf' if bold else 'segoeui.ttf', px)
        except OSError: _FONTS[k] = ImageFont.load_default()
    return _FONTS[k]

def _col(c):
    if not c: return None
    if c.lower().startswith('system'): return 'black'
    return c

def grab(c, scale=2, full=False):
    """re-draws every canvas item with pil, so no screen capture is needed"""
    c.update_idletasks()
    if full:
        b = c.bbox('all'); x0, y0 = b[0] - 16, b[1] - 16; W, H = b[2] - b[0] + 32, b[3] - b[1] + 32
    else:
        W, H = c.winfo_width(), c.winfo_height(); x0, y0 = c.canvasx(0), c.canvasy(0)
    im = Image.new('RGB', (int(W * scale), int(H * scale)), 'white'); d = ImageDraw.Draw(im)
    for i in c.find_all():
        if 'hidden' in c.itemcget(i, 'state'): continue
        t = c.type(i); xy = [v * scale for v in c.coords(i)]
        xy = [(xy[k] - x0 * scale, xy[k + 1] - y0 * scale) for k in range(0, len(xy) - 1, 2)]
        g = lambda o: c.itemcget(i, o)
        w = max(1, round(float(g('width') or 1) * scale)) if t != 'text' else 1
        if t == 'line':
            if len(xy) >= 2: d.line(xy, fill=_col(g('fill')) or 'black', width=w, joint='curve')
        elif t == 'rectangle':
            d.rectangle([xy[0], xy[1]], fill=_col(g('fill')), outline=_col(g('outline')), width=w)
        elif t == 'oval':
            d.ellipse([xy[0], xy[1]], fill=_col(g('fill')), outline=_col(g('outline')), width=w)
        elif t == 'polygon':
            if len(xy) >= 3: d.polygon(xy, fill=_col(g('fill')), outline=_col(g('outline')))
        elif t == 'arc':
            st, ex = float(g('start')), float(g('extent'))
            a0, a1 = -(st + ex), -st
            d.arc([xy[0], xy[1]], a0, a1, fill=_col(g('outline')) or 'black', width=w)
        elif t == 'text':
            fnt = c.tk.call('font', 'actual', g('font'))
            info = dict(zip(fnt[0::2], fnt[1::2]))
            px = abs(int(info.get('-size', 9))); px = round(px * 1.33 * scale) if int(info.get('-size', 9)) > 0 else px * scale
            anchor = g('anchor'); amap = {'nw': 'la', 'n': 'ma', 'ne': 'ra', 'w': 'lm', 'center': 'mm', 'e': 'rm', 'sw': 'ld', 's': 'md', 'se': 'rd'}
            ang = float(g('angle') or 0)
            txt = g('text'); f = _font(px, info.get('-weight') == 'bold')
            if ang:
                tw = Image.new('RGBA', (len(txt) * px + 10, px * 2), (0, 0, 0, 0)); ImageDraw.Draw(tw).text((0, 0), txt, fill=_col(g('fill')) or 'black', font=f)
                tw = tw.rotate(ang, expand=True); im.paste(tw, (int(xy[0][0]), int(xy[0][1] - tw.height)), tw)
            else:
                d.text(xy[0], txt, fill=_col(g('fill')) or 'black', font=f, anchor=amap.get(anchor, 'mm'))
    return im

def gif(ct, out, presses, t_end, step=0.12, size=(1500, 860), width=1100):
    root = tk.Tk(); root.geometry(f'{size[0]}x{size[1]}+0+0'); root.title('PITXIN')
    ui = 'Segoe UI'
    f = dict(n=tkfont.Font(family=ui, size=10), b=tkfont.Font(family=ui, size=10, weight='bold'),
             s=tkfont.Font(family=ui, size=9), g=tkfont.Font(family=ui, size=13, weight='bold'), m=tkfont.Font(family='Consolas', size=10))
    v = VC.Circuito(root, f); v.pack(fill='both', expand=True)
    root.update(); time.sleep(0.5); root.update()
    v.cargar(ct); root.update(); v.ajustar_zoom(True); root.update(); time.sleep(0.3)
    s = v.sim; frames = []; t = s.t
    pend = sorted(presses)
    while t < t_end:
        t += step
        while pend and pend[0][0] <= t:
            _, lab, val = pend.pop(0); s.inp[lab] = val
        s.run(t, dt=VC.DT) if 'dt' in s.run.__code__.co_varnames else s.run(t)
        v.actualizar(); root.update()
        im = grab(v.c); r = width / im.width
        frames.append(im)
    from PIL import ImageChops
    box = None
    for im in frames:
        bb = ImageChops.difference(im, Image.new('RGB', im.size, 'white')).getbbox()
        if bb: box = bb if box is None else (min(box[0], bb[0]), min(box[1], bb[1]), max(box[2], bb[2]), max(box[3], bb[3]))
    box = (max(0, box[0] - 24), max(0, box[1] - 24), box[2] + 24, box[3] + 24)
    frames = [im.crop(box) for im in frames]
    r = width / frames[0].width
    frames = [im.resize((width, int(im.height * r)), Image.LANCZOS).quantize(colors=64) for im in frames]
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=int(step * 1000 / 1.5), loop=0, optimize=True)
    root.destroy(); print(out, len(frames))

def views(ex02, ex09, med):
    import pitxin, studio_vistas as V, studio_plc as VP
    root = tk.Tk(); root.geometry('1500x900+0+0'); ui = 'Segoe UI'
    f = dict(n=tkfont.Font(family=ui, size=10), b=tkfont.Font(family=ui, size=10, weight='bold'),
             s=tkfont.Font(family=ui, size=9), g=tkfont.Font(family=ui, size=13, weight='bold'), m=tkfont.Font(family='Consolas', size=10),
             peld=tkfont.Font(family='Consolas', size=10))
    texto = open(ex02.replace('.ct', '.pitxin'), encoding='utf-8').read()
    r = V.analizar(texto, ex02)
    for name, fn in (('step_diagram.png', lambda L: V.dibujar_pasos(L, r['pasos'], f)), ('timing_chart.png', lambda L: V.dibujar_simulacion(L, r, f))):
        L = V.Lienzo(root); L.pack(fill='both', expand=True); root.update(); fn(L); root.update()
        grab(L.c, full=True).save(os.path.join(med, name)); L.destroy(); print(name)
    d = VP.analizar(open(ex09.replace('.ct', '.pitxin'), encoding='utf-8').read())
    lad = VP.Ladder(root, f); lad.pack(fill='both', expand=True); root.update(); lad.mostrar(d, 'lab'); root.update()
    grab(lad.L.c, full=True).save(os.path.join(med, 'ladder.png')); print('ladder.png')
    root.destroy()

if __name__ == '__main__':
    ex = os.path.join(HERE, '..', 'examples'); med = os.path.join(HERE, '..', 'docs', 'media')
    if '--views' not in sys.argv: gif(os.path.join(ex, '02_secuencia_con_marcha_paro_y_emergencia.ct'), os.path.join(med, 'live_simulation.gif'),
        [(0.5, 'S4', True), (0.9, 'S4', False)], 22)
    views(os.path.join(ex, '02_secuencia_con_marcha_paro_y_emergencia.ct'), os.path.join(ex, '09_cascada_para_el_plc.ct'), med)
