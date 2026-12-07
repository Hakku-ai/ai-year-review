#!/usr/bin/env python3
"""story.json -> композиция HyperFrames (вертикаль 1080x1920).

  python3 build.py --story story.json --out work/video --mode video
  python3 build.py --story story.json --out work/cards --mode cards

video: сцены со входами и переходами, длительность по объёму текста.
cards: те же сцены статично, по 1 с на карточку; PNG снимаются snapshot'ом
       в моменты, которые скрипт печатает и пишет в cards_at.txt.
Пути картинок в story.json — относительно файла story.json; скрипт копирует их в <out>/assets.
"""
import argparse, html, json, math, shutil, sys
from pathlib import Path

W, H = 1080, 1920
L, CW = 72, 936
TOP, BOTTOM = 400, 1730
BLUE, MAG, ORG = '#2A3EF4', '#D51F75', '#FD7202'
GRAD = f'linear-gradient(90deg,{BLUE},{MAG},{ORG})'
TONE = {'blue': BLUE, 'mag': MAG, 'org': ORG, 'black': '#000'}
MONTHS_RU = ['ЯНВ', 'ФЕВ', 'МАР', 'АПР', 'МАЙ', 'ИЮН', 'ИЮЛ', 'АВГ', 'СЕН', 'ОКТ', 'НОЯ', 'ДЕК']
OV = {'wipe': 0.6, 'slide': 0.5, 'none': 0}
HERE = Path(__file__).resolve().parent
WARN = []

esc = lambda s: html.escape(str(s), quote=False)


def typed(s):
    return ''.join(f'<span class="ch">{esc(c)}</span>' for c in s)


def text_h(text, size, width=CW, lh=1.3, k=0.54):
    """Грубая оценка высоты текста: для предупреждений о переполнении."""
    per_line = max(1, int(width / (size * k)))
    lines = sum(max(1, math.ceil(len(part) / per_line)) for part in str(text).split('\n'))
    return lines * size * lh


class Scene:
    def __init__(self, sid, spec):
        self.sid, self.spec = sid, spec
        self.kicker = spec.get('kicker', '')
        self.src = spec.get('source', '')
        self.month = spec.get('month', -1)
        self.trans = spec.get('transition', 'wipe')
        self.parts, self.tw = [], []
        self.t, self.chars, self.est = 0.45, 0, 0
        self.dur = 0

    def add(self, h):
        self.parts.append(h)

    def at(self, t, js):
        self.tw.append((t, js))

    def q(self, x):
        return f"'#{self.sid} {x}'"


# ---------- входы ----------
def rise(s, q, t, d=0.5, y=36):
    s.at(t, f"T.from({s.q(q)},{{y:{y},opacity:0,duration:{d},ease:'power3.out'}},@)")


def reveal(s, q, t, d=0.6):
    s.at(t, f"T.fromTo({s.q(q)},{{clipPath:'inset(0% 100% 0% 0%)'}},{{clipPath:'inset(0% 0% 0% 0%)',duration:{d},ease:'power2.inOut'}},@)")


# ---------- блоки ----------
def blk(s, i, inner, cls='', style=''):
    return f'<div class="blk {cls}" id="b{i}" style="{style}">{inner}</div>'


def b_h(s, i, b):
    s.add(blk(s, i, esc(b['h']), 'h'))
    rise(s, f'#b{i}', s.t)
    s.chars += len(b['h']); s.est += text_h(b['h'], 64, lh=1.12, k=0.6)
    s.t += 0.5 + len(b['h']) / 70


def b_p(s, i, b):
    style = ''
    if b.get('accent'):
        style = f"border-left:10px solid {TONE.get(b['accent'], '#000')};padding-left:28px"
    s.add(blk(s, i, esc(b['p']), 'p' + (' b' if b.get('strong') else ''), style))
    rise(s, f'#b{i}', s.t)
    s.chars += len(b['p']); s.est += text_h(b['p'], 42, CW - (38 if style else 0))
    s.t += 0.4 + len(b['p']) / 80


def b_label(s, i, b):
    s.add(blk(s, i, esc(b['label']), 'lab'))
    rise(s, f'#b{i}', s.t, 0.4, 20)
    s.est += text_h(b['label'], 32); s.t += 0.3


def b_quote(s, i, b):
    size = b.get('size', 56 if len(b['quote']) < 140 else 46)
    when = f'<div class="lab">{esc(b["when"])}</div>' if b.get('when') else ''
    s.add(blk(s, i, when + f'<div class="q" style="font-size:{size}px">{typed("«" + b["quote"] + "»")}</div>'))
    d = min(3.2, max(0.8, len(b['quote']) / 45))
    s.at(s.t, f"T.to({s.q(f'#b{i} .ch')},{{opacity:1,duration:0.01,stagger:{{amount:{d:.2f}}},ease:'none'}},@)")
    s.chars += len(b['quote']); s.est += text_h(b['quote'], size, lh=1.24, k=0.56) + (50 if when else 0)
    s.t += d + 0.5


def b_chat(s, i, b):
    rows = []
    for r in b['chat']:
        txt = ('«' + r['text'] + '»') if r.get('quote', True) else r['text']
        cls = 'q2' if r.get('quote', True) else 'n2'
        if r.get('mark'):
            cls += ' hl'
        rows.append(f'<div class="row"><div class="tm">{esc(r.get("time", ""))}</div><div class="{cls}">{esc(txt)}</div></div>')
        s.chars += len(r['text']); s.est += text_h(txt, 42, CW - 254) + 30
    s.add(blk(s, i, ''.join(rows), 'col'))
    s.at(s.t, f"T.from({s.q(f'#b{i} .row')},{{x:-60,opacity:0,duration:0.45,stagger:0.55,ease:'power3.out'}},@)")
    s.t += 0.55 * len(rows) + 0.4


def b_steps(s, i, b):
    rows = []
    for r in b['steps']:
        tone = r.get('tone', 0)
        rows.append(f'<div class="row"><div class="tag t{tone}">{esc(r["who"])}</div><div class="evt">{esc(r["text"])}</div></div>')
        s.chars += len(r['text']); s.est += text_h(r['text'], 38, CW - 284) + 34
    s.add(blk(s, i, ''.join(rows), 'col'))
    s.at(s.t, f"T.from({s.q(f'#b{i} .row')},{{y:30,opacity:0,duration:0.4,stagger:0.7,ease:'power3.out'}},@)")
    s.t += 0.7 * len(rows) + 0.3


def b_numbers(s, i, b):
    cells = ''.join(f'<div class="nm"><div class="big" style="color:{TONE.get(n.get("tone", "black"), "#000")}">{esc(n["value"])}</div><div class="small">{esc(n["label"])}</div></div>' for n in b['numbers'])
    s.add(blk(s, i, cells, 'nums'))
    s.at(s.t, f"T.from({s.q(f'#b{i} .nm')},{{scale:1.4,opacity:0,duration:0.4,stagger:0.35,ease:'back.out(2)'}},@)")
    s.chars += sum(len(n['label']) for n in b['numbers']); s.est += 260
    s.t += 0.4 * len(b['numbers']) + 0.3


def b_bars(s, i, b):
    d = b['bars']; vals, labs = d['values'], d['labels']
    hi = d.get('highlight', -1); mx = max(vals) or 1; maxh = 380
    step = CW / len(vals); bw = min(70, step * 0.62)
    inner = []
    for k, (v, lb) in enumerate(zip(vals, labs)):
        x = k * step + (step - bw) / 2; hg = max(4, round(v / mx * maxh))
        col = BLUE if k == hi else '#000'
        inner.append(f'<div class="a rb" style="left:{x:.0f}px;top:{60 + maxh - hg}px;width:{bw:.0f}px;height:{hg}px;background:{col}"></div>')
        inner.append(f'<div class="a num" style="left:{x - 24:.0f}px;top:{60 + maxh - hg - 46}px;width:{bw + 48:.0f}px">{esc(v)}</div>')
        inner.append(f'<div class="a mon" style="left:{x - 24:.0f}px;top:{60 + maxh + 12}px;width:{bw + 48:.0f}px">{esc(lb)}</div>')
    cap = f'<div class="small" style="position:absolute;left:0;top:{60 + maxh + 64}px;width:{CW}px">{esc(d["caption"])}</div>' if d.get('caption') else ''
    s.add(blk(s, i, ''.join(inner) + cap, '', f'position:relative;height:{60 + maxh + (130 if cap else 60)}px'))
    s.at(s.t, f"T.from({s.q(f'#b{i} .rb')},{{scaleY:0,transformOrigin:'50% 100%',duration:0.7,stagger:0.07,ease:'power2.out'}},@)")
    s.at(s.t + 0.3, f"T.from({s.q(f'#b{i} .num')},{{opacity:0,y:20,duration:0.3,stagger:0.07}},@)")
    s.est += 60 + maxh + (130 if cap else 60); s.t += 1.4


def b_table(s, i, b):
    d = b['table']; cols = d['columns']; n = len(cols); bad = d.get('bad_col', -1)
    cw = (CW - 40 * (n - 1)) / n
    head = ''.join(f'<div class="th" style="width:{cw:.0f}px">{esc(c)}</div>' for c in cols)
    rows = []
    for r in d['rows']:
        rows.append('<div class="tr">' + ''.join(f'<div class="td{" bad" if k == bad else ""}" style="width:{cw:.0f}px">{esc(c)}</div>' for k, c in enumerate(r)) + '</div>')
        s.chars += sum(len(c) for c in r); s.est += max(text_h(c, 38, cw) for c in r) + 40
    s.add(blk(s, i, f'<div class="thr">{head}</div>' + ''.join(rows), 'tbl'))
    s.at(s.t, f"T.from({s.q(f'#b{i} .tr')},{{y:20,opacity:0,duration:0.4,stagger:0.45,ease:'power3.out'}},@)")
    s.est += 70; s.t += 0.45 * len(rows) + 0.4


def b_fixes(s, i, b):
    d = b['fixes']; rows = []
    for a, fx in d['rows']:
        rows.append(f'<div class="fx"><div class="cell">{esc(a)}</div><div class="arw">→</div><div class="cell fix">{esc(fx)}</div></div>')
        s.chars += len(a) + len(fx); s.est += 124
    cause = f'<div class="cause">{esc(d["cause"])}</div>' if d.get('cause') else ''
    s.add(blk(s, i, ''.join(rows) + cause, 'col fixes'))
    s.at(s.t, f"T.from({s.q(f'#b{i} .fx')},{{x:-50,opacity:0,duration:0.35,stagger:0.45}},@)")
    s.t += 0.45 * len(rows) + 0.3
    if cause:
        reveal(s, f'#b{i} .cause', s.t, 0.5)
        s.chars += len(d['cause']); s.est += text_h(d['cause'], 44, CW - 64, 1.2, 0.6) + 56; s.t += 0.8


def b_tags(s, i, b):
    tags = ''.join(f'<div class="ver">{esc(t)}</div>' for t in b['tags'])
    s.add(blk(s, i, tags, 'tags'))
    s.at(s.t, f"T.from({s.q(f'#b{i} .ver')},{{scale:1.6,opacity:0,duration:0.35,stagger:0.3,ease:'back.out(2)'}},@)")
    s.est += 110; s.t += 0.3 * len(b['tags']) + 0.3


def b_image(s, i, b, assets):
    src = assets(b['image'])
    hgt = b.get('height', 700); top = b.get('crop_top', 0)
    marks = ''.join(f'<div class="fr" style="left:{m["x"]}px;top:{m["y"] - top}px;width:{m["w"]}px;height:{m["h"]}px"><b>{esc(m.get("n", k + 1))}</b></div>' for k, m in enumerate(b.get('marks', [])))
    legend = ''.join(f'<div class="leg"><b>{k + 1}</b>{esc(t)}</div>' for k, t in enumerate(b.get('legend', [])))
    s.add(blk(s, i, f'<div class="shot" style="height:{hgt}px"><img src="{src}" style="width:{CW}px;margin-top:-{top}px">{marks}</div>' + (f'<div class="legs">{legend}</div>' if legend else ''), 'col'))
    s.at(s.t, f"T.fromTo({s.q(f'#b{i} .shot')},{{clipPath:'inset(0% 0% 100% 0%)'}},{{clipPath:'inset(0% 0% 0% 0%)',duration:0.7,ease:'power2.inOut'}},@)")
    if b.get('pan'):
        s.at(s.t + 0.9, f"T.to({s.q(f'#b{i} .shot img')},{{y:-{b['pan']},duration:2.4,ease:'power1.inOut'}},@)")
        s.at(s.t + 0.9, f"T.to({s.q(f'#b{i} .fr')},{{y:-{b['pan']},duration:2.4,ease:'power1.inOut'}},@)")
    s.t += 1.0
    if b.get('marks'):
        s.at(s.t, f"T.from({s.q(f'#b{i} .fr')},{{opacity:0,scale:1.3,duration:0.35,stagger:0.9}},@)")
    if legend:
        s.at(s.t + 0.1, f"T.from({s.q(f'#b{i} .leg')},{{y:20,opacity:0,duration:0.4,stagger:0.9}},@)")
    n = max(len(b.get('marks', [])), len(b.get('legend', [])))
    s.chars += sum(len(t) for t in b.get('legend', []))
    s.est += hgt + sum(text_h(t, 36, CW - 64) + 10 for t in b.get('legend', [])) + 20
    s.t += 0.9 * n + 0.3


def b_summary(s, i, b):
    secs = []
    for k, sec in enumerate(b['summary']):
        col = TONE.get(sec.get('tone', 'black'), '#000')
        items = ''.join(f'<div class="it">{esc(x)}</div>' for x in sec['items'])
        title = sec['title'] + (' · ИНТЕРПРЕТАЦИЯ' if sec.get('interpretation') else '')
        secs.append(f'<div class="sec"><div class="sbar" style="background:{col}"></div><div class="th">{esc(title)}</div><div class="lst">{items}</div></div>')
        s.chars += sum(len(x) for x in sec['items']); s.est += 90 + sum(text_h(x, 36, CW - 34) + 14 for x in sec['items']) + 40
    s.add(blk(s, i, ''.join(secs), 'col sum'))
    s.at(s.t, f"T.from({s.q(f'#b{i} .sec')},{{y:40,opacity:0,duration:0.5,stagger:1.1,ease:'power3.out'}},@)")
    s.t += 1.1 * len(secs) + 0.4


def b_cause(s, i, b):
    s.add(blk(s, i, esc(b['cause']), 'cause'))
    reveal(s, f'#b{i}', s.t, 0.5)
    s.chars += len(b['cause']); s.est += text_h(b['cause'], 44, CW - 64, 1.2, 0.6) + 56; s.t += 0.7


BLOCKS = {'h': b_h, 'p': b_p, 'label': b_label, 'quote': b_quote, 'chat': b_chat, 'steps': b_steps,
          'numbers': b_numbers, 'bars': b_bars, 'table': b_table, 'fixes': b_fixes, 'tags': b_tags,
          'image': b_image, 'summary': b_summary, 'cause': b_cause}


def build(story_path, out, mode):
    story_path = Path(story_path).resolve(); base = story_path.parent
    st = json.loads(story_path.read_text())
    meta = st['meta']; out = Path(out); (out / 'assets').mkdir(parents=True, exist_ok=True)
    for f in ['Manrope-Variable.ttf', 'Tektur-Regular.ttf', 'Tektur-Medium.ttf']:
        shutil.copy(HERE.parent / 'assets' / 'fonts' / f, out / 'assets' / f)

    def assets(rel):
        p = (base / rel).resolve()
        if not p.exists():
            sys.exit(f'нет файла: {p}')
        shutil.copy(p, out / 'assets' / p.name)
        return f'assets/{p.name}'

    hdr_cfg = meta.get('header', {})
    labels = hdr_cfg.get('labels', MONTHS_RU)
    values = hdr_cfg.get('values')
    NL = len(labels); COL = CW / NL
    cards = mode == 'cards'

    scenes = []
    for n, spec in enumerate(st['scenes']):
        s = Scene(f's{n + 1}', spec)
        kind = spec.get('type', 'scene')
        if kind == 'title':
            s.month = -1; s.trans = 'none' if n == 0 else s.trans
            s.src = s.src or meta.get('source', '')
            if values:
                s.add(f'<div class="a lab" id="arr" style="left:{L}px;top:312px;width:{CW}px">↑ {esc(hdr_cfg.get("caption", ""))}</div>')
                rise(s, '#arr', 0.4, 0.5, -20)
            s.add(f'<div class="a title" id="tt" style="left:{L}px;top:560px;width:{CW}px">{"<br>".join(esc(x) for x in meta["title"].split(chr(10)))}</div>')
            s.add(f'<div class="a" id="tx" style="left:{L}px;top:960px;width:{CW}px;display:flex;flex-direction:column;gap:18px">'
                  f'<div class="name" id="nm">{esc(meta.get("name", ""))}</div><div class="kick" id="yr">{esc(meta.get("period", ""))}</div>'
                  f'<div class="gbar" id="gb" style="width:160px;margin:40px 0 10px"></div><div class="p" id="ds">{esc(meta.get("lead", ""))}</div></div>')
            reveal(s, '#tt', 0.1, 0.6); rise(s, '#nm', 0.5); rise(s, '#yr', 0.7)
            s.at(0.7, f"T.from({s.q('#gb')},{{width:0,duration:0.6,ease:'power2.out'}},@)"); rise(s, '#ds', 1.0)
            s.chars = len(meta.get('lead', '')); s.t = 1.6
        elif kind == 'final':
            s.month = -1
            y = 420 if meta.get('photo') else 640
            if meta.get('photo'):
                s.add(f'<img class="a" id="ph" src="{assets(meta["photo"])}" style="left:{W / 2 - 190:.0f}px;top:{y}px;width:380px;height:380px;border-radius:50%;object-fit:cover">')
                rise(s, '#ph', 0.3); y += 440
            s.add(f'<div class="a c" id="fx" style="left:{L}px;top:{y}px;width:{CW}px;display:flex;flex-direction:column;gap:26px">'
                  f'<div class="kick">{esc(meta.get("cutoff_label", ""))}</div><div class="h">{esc(spec.get("line", ""))}</div></div>')
            rise(s, '#fx', 0.8)
            s.add(f'<div class="a" style="left:{L}px;top:{y + 300}px;width:{CW}px;height:2px;background:#818181"></div>')
            s.add(f'<div class="a small" id="m" style="left:{L}px;top:{y + 330}px;width:{CW}px">{esc(meta.get("method", ""))}</div>')
            rise(s, '#m', 1.6)
            if meta.get('logo'):
                s.add(f'<img class="a" id="lg" src="{assets(meta["logo"])}" style="left:{W / 2 - 110:.0f}px;top:1560px;width:220px">')
                rise(s, '#lg', 2.4, 0.4, 20)
            s.chars = len(meta.get('method', '')) + len(spec.get('line', '')); s.t = 2.6
        else:
            if s.kicker:
                s.add(f'<div class="a kick" style="left:{L}px;top:318px;width:{CW}px">{esc(s.kicker)}</div>')
                reveal(s, '.kick', 0.2, 0.5)
            kids_start = len(s.parts)
            for k, b in enumerate(spec.get('blocks', [])):
                key = next((x for x in BLOCKS if x in b), None)
                if not key:
                    sys.exit(f'{s.sid}: неизвестный блок {list(b)}')
                if key == 'image':
                    b_image(s, k, b, assets)
                else:
                    BLOCKS[key](s, k, b)
            kids = s.parts[kids_start:]; del s.parts[kids_start:]
            # карточки статичны: блок по центру свободного поля, в ролике — от верха, как читается
            fl = f'height:{BOTTOM - TOP}px;justify-content:center' if cards else ''
            s.add(f'<div class="a flow" style="left:{L}px;top:{TOP}px;width:{CW}px;{fl}">{"".join(kids)}</div>')
            s.est += 44 * max(0, len(kids) - 1)
            if TOP + s.est > BOTTOM:
                WARN.append(f'{s.sid} «{s.kicker}»: оценка высоты {TOP + s.est:.0f}px > {BOTTOM}px — сократите текст или уменьшите картинку')
        read = 2.0 + s.chars / 17
        cap = 8.0 if kind in ('title', 'final') else 12.0
        s.dur = spec.get('duration') or round(min(cap, max(5.0, s.t + 1.8, read)), 1)
        if cards:
            s.dur, s.trans, s.tw = 1.0, 'none', []
        scenes.append(s)

    t = 0.0
    for i, s in enumerate(scenes):
        if i:
            t -= OV[s.trans]
        s.start = round(t, 2); t += s.dur
    DUR = round(t, 2)

    hdr = [f'<div class="a kick" style="left:{L}px;top:52px;width:700px">{esc(meta.get("header_title", ""))}</div>']
    for k, lb in enumerate(labels):
        x = L + k * COL
        if values:
            hg = max(3, round(values[k] / (max(values) or 1) * 64))
            hdr.append(f'<div class="a hb" id="hb{k}" style="left:{x + COL / 2 - 17:.0f}px;top:{200 - hg}px;width:34px;height:{hg}px"></div>')
        hdr.append(f'<div class="a hm" style="left:{x:.0f}px;top:212px;width:{COL:.0f}px">{esc(lb)}</div>')
    hdr.append(f'<div class="a" id="mk" style="left:{L}px;top:252px;width:{COL:.0f}px;height:8px;background:{GRAD}"></div>')
    hdr.append(f'<div class="a" style="left:{L}px;top:282px;width:{CW}px;height:2px;background:#818181"></div>')

    js = ["const T=gsap.timeline({paused:true});"]
    if not cards:
        js.append("gsap.set('.ch',{opacity:0});")
    js.append(f"gsap.set('#mk',{{x:0,width:{CW}}});")
    if values:
        js.append("gsap.set('.hb',{background:'#000'});")
        if not cards and scenes and scenes[0].spec.get('type') == 'title':
            js.append(f"T.from('.hb',{{scaleY:0,transformOrigin:'50% 100%',duration:0.8,stagger:0.06,ease:'power2.out'}},0.2);")
    body = []; prev = -1
    for i, s in enumerate(scenes):
        body.append(f'<div class="clip sc" id="{s.sid}" data-start="{s.start}" data-duration="{s.dur}" style="z-index:{10 + i}">')
        body.extend(s.parts)
        if s.src:
            body.append(f'<div class="a" style="left:{L}px;top:1748px;width:{CW}px;height:2px;background:#818181"></div>')
            body.append(f'<div class="a src" style="left:{L}px;top:1766px;width:{CW}px">Источник: {esc(s.src)}</div>')
        body.append('</div>')
        S = s.start
        if s.trans == 'wipe' and i:
            js.append(f"T.fromTo('#{s.sid}',{{clipPath:'inset(290px 0px 1630px 0px)'}},{{clipPath:'inset(290px 0px 0px 0px)',duration:0.6,ease:'power2.inOut'}},{S});")
            js.append(f"T.fromTo('#wbar',{{y:290,opacity:1}},{{y:1912,opacity:1,duration:0.6,ease:'power2.inOut',immediateRender:false}},{S});")
            js.append(f"T.set('#wbar',{{opacity:0}},{S + 0.6});")
        elif s.trans == 'slide' and i:
            js.append(f"T.fromTo('#{s.sid}',{{x:{W}}},{{x:0,duration:0.5,ease:'power3.inOut'}},{S});")
            js.append(f"T.to('#{scenes[i - 1].sid}',{{x:-{W},duration:0.5,ease:'power3.inOut'}},{S});")
        m = s.month if s.month is not None else -1
        if m != prev:
            d = 0 if cards else 0.6
            if m >= 0:
                js.append(f"T.to('#mk',{{x:{m * COL:.1f},width:{COL:.0f},duration:{d},ease:'power2.inOut'}},{S});")
                if values:
                    js.append(f"T.to('.hb',{{background:'#818181',duration:{d / 3:.2f}}},{S});")
                    js.append(f"T.to('#hb{m}',{{background:'#000',duration:{d / 3:.2f}}},{S + d / 6:.2f});")
            else:
                js.append(f"T.to('#mk',{{x:0,width:{CW},duration:{d},ease:'power2.inOut'}},{S});")
                if values:
                    js.append(f"T.to('.hb',{{background:'#000',duration:{d / 2:.2f}}},{S});")
            prev = m
        for rt, code in s.tw:
            js.append(code.replace('@', f'{S + rt:.2f}') + ';')
    js.append(f"T.set({{}},{{}},{DUR});")
    js.append("window.__timelines={root:T};")

    css = (HERE.parent / 'assets' / 'style.css').read_text().replace('$GRAD', GRAD).replace('$BLUE', BLUE).replace('$MAG', MAG)
    gsap = out / 'gsap.min.js'
    if not gsap.exists():
        cand = [Path.cwd() / 'node_modules/gsap/dist/gsap.min.js', base / 'node_modules/gsap/dist/gsap.min.js']
        src = next((c for c in cand if c.exists()), None)
        if not src:
            sys.exit('нет gsap.min.js: выполните `npm i gsap` рядом со story.json или положите gsap.min.js в ' + str(out))
        shutil.copy(src, gsap)
    doc = f"""<!doctype html><html><head><meta charset="utf-8"><script src="gsap.min.js"></script>
<style>{css}</style></head><body>
<div id="root" data-composition-id="root" data-width="{W}" data-height="{H}" data-start="0" data-duration="{DUR}" data-fps="30">
<div class="clip" id="hdr" data-start="0" data-duration="{DUR}">{''.join(hdr)}</div>
<div class="clip" id="wb" data-start="0" data-duration="{DUR}" style="position:absolute;left:0;top:0;width:{W}px;height:{H}px;z-index:8000;pointer-events:none"><div id="wbar"></div></div>
{chr(10).join(body)}
</div>
<script>
{chr(10).join(js)}
</script></body></html>"""
    (out / 'index.html').write_text(doc)
    print(f'{mode}: {len(scenes)} сцен, {DUR} с -> {out / "index.html"}')
    for s in scenes:
        print(f'  {s.sid} {s.start:>6} +{s.dur:<4} {s.kicker or s.spec.get("type", "")}')
    if cards:
        at = ','.join(f'{s.start + 0.5:.1f}' for s in scenes)
        (out / 'cards_at.txt').write_text(at)
        print('snapshot --at', at)
    for w in WARN:
        print('ВНИМАНИЕ:', w)
    return 1 if WARN else 0


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--story', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--mode', choices=['video', 'cards'], default='video')
    a = ap.parse_args()
    sys.exit(build(a.story, a.out, a.mode))
