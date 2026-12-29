#!/usr/bin/env python3
"""Printable setup sheet of the default layout, for use while moving the furniture: one self-contained HTML file.

    .venv/bin/python tools/layout_sheet.py out.html

Everything is drawn from data/layout.json (tools/plan_layout.py), the same coordinates tools/validate_layout.py checks.
Sizes are shown in inches because the desks are; the data stays in centimetres.
"""
import json
import math
import sys
from html import escape
from pathlib import Path

import plan_layout
from viz_layout import numbering, short_name

ROOT = Path(__file__).resolve().parent.parent
SURF = {"keyboard-tray": "Tray under main desk", "main-desk": "Main desk", "side-desk": "Side desk", "wall-keys": "Wall mount",
        "left-shelf": "Left shelf", "foot-zone": "Floor under main desk", "bass-stand": "Floor stand", "guitar-stand": "Floor stand",
        "amps-right": "Amp platform, back wall", "amps-left": "Amp platform, back wall"}
TIER = {("main-desk", 0): "front row", ("main-desk", 1): "low riser", ("main-desk", 2): "rear shelf", ("side-desk", 0): "front row",
        ("side-desk", 1): "back row", ("left-shelf", 0): "front row", ("left-shelf", 1): "upper tier"}
ENDS = {"main-desk": "left end", "keyboard-tray": "left end", "side-desk": "wall end", "wall-keys": "side-desk end",
        "left-shelf": "front-wall end"}
NAMES = {"qwerty": "Computer keyboard", "desk-rack-4u": "4U rack: UMC1820 + patchbay", "line-mixer-4ch": "Mixer", "linux-workstation": "Laptop",
         "midi-thru5": "Thru5", "custom-reel-case": "Reel-to-reel case", "elektron-analog-four": "Analog Four", "elektron-digitakt-mk1": "Digitakt",
         "cre8audio-niftycase": "NiftyCASE", "display": "Display", "headphone-hook": "Headphone hook", "behringer-rd-9": "RD-9", "patchbay-1": "Patchbay",
         "laney-150w-bass-amp": "Laney bass amp", "behringer-umc404hd": "UMC404HD", "behringer-umc1820": "UMC1820", "fender-mustang-bass": "Mustang Bass",
         "tc-electronic-combo-deluxe-65": "Combo Deluxe '65", "sonicake-tonegroup-10-band-eq": "10-band EQ", "sonicake-levitate": "Levitate",
         "deadbeat-echolation-station": "Echolation", "donner-b1": "Donner B1", "behringer-chromatic-tuner": "Tuner", "midi-thru": "Thru5",
         "akai-mpk-mini-mk3": "MPK mini", "schecter-ultra-iii": "Schecter"}


def inch(cm, step=0.5):
    v = round(cm / 2.54 / step) * step
    whole, frac = int(v), v - int(v)
    return f"{whole or (0 if not frac else '')}{'½' if frac == .5 else ''}\""


def name(i, items):
    return NAMES.get(i) or short_name(items.get(i, {"id": i, "name": i}))



def jack(c, side, items):
    """What a patchbay jack is called on paper: its own label if it has one, else the item's short name and channel."""
    if c.get(f"{side}_label"):
        return c[f"{side}_label"]
    j = c["top"] if side == "top" else c.get("bottom_item")
    if j:
        return f"{name(j[0], items)} {'' if j[1] == 'out' else j[1]}".strip()
    return (c["bottom"] or "").replace(" in ", " input ") if side == "bottom" else ""


def cls(p):
    return "foot" if p["operated"] == "feet" and p["priority"] else {1: "near", 2: "roll"}.get(p["priority"], "idle")


def text(x, y, s, c="", anchor="middle", rot=None):
    r = f' transform="rotate({rot} {x:.1f} {y:.1f})"' if rot else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" class="{c}"{r}>{escape(str(s))}</text>'


def label(x, y, w, h, words, num, c):
    """The name inside its box: whole, in lines, turned if the box is tall; the item's number if nothing fits."""
    cw, lh = 6.9, 15
    def wrap(maxw):
        lines = []
        for word in words.split():
            if lines and (len(lines[-1]) + 1 + len(word)) * cw <= maxw:
                lines[-1] += " " + word
            else:
                lines.append(word)
        return lines if all(len(t) * cw <= maxw for t in lines) else None
    for a, b, rot in ((w, h, None), (h, w, -90)):
        lines = wrap(a - 6)
        if lines and len(lines) * lh <= b - 2:
            out = ""
            for k, t in enumerate(lines):
                off = (k - (len(lines) - 1) / 2) * lh + 4.5
                out += text(x + w / 2, y + h / 2 + off, t, c) if rot is None else \
                    f'<g transform="translate({x + w / 2:.1f} {y + h / 2:.1f}) rotate(-90)">{text(0, off, t, c)}</g>'
            return out
    return text(x + w / 2, y + h / 2 + 4.5, num, c)


def dim(x0, y0, x1, y1, s, out=17):
    """A dimension line with end ticks and its measure in the middle."""
    vert = x0 == x1
    t = (f'<path d="M{x0 - 5} {y0}h10M{x0 - 5} {y1}h10M{x0} {y0}V{y1}" class="dim"/>' if vert
         else f'<path d="M{x0} {y0 - 5}v10M{x1} {y0 - 5}v10M{x0} {y0}H{x1}" class="dim"/>')
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    return t + (f'<g transform="translate({mx + out:.1f} {my:.1f}) rotate(90)">{text(0, 4, s, "dimt")}</g>' if vert else text(mx, my - 7, s, "dimt"))


def svg(w, h, title, body, minw):
    return f'<div class="scroll"><svg viewBox="0 0 {w:.0f} {h:.0f}" role="img" aria-label="{escape(title)}" style="min-width:{minw}px">{body}</svg></div>'


def plan(L, items, nums, sids, under=False):
    S = 4.6 if not under else 6.5
    fs = [L["surfaces"][s]["footprint"] for s in sids]
    x0, x1 = min(f["x0"] for f in fs), max(f["x1"] for f in fs)
    y0, y1 = min(f["y0"] for f in fs), max(f["y1"] for f in fs)
    pl, pt, pr = (14, 50, 46) if not under else (14, 14, 14)
    X, Y = lambda x: pl + (x - x0) * S, lambda y: pt + (y1 - y) * S
    w, h = pl + (x1 - x0) * S + pr, pt + (y1 - y0) * S + 14
    o = []
    if not under:
        o.append(f'<path d="M0 {pt - 6}H{X(x1) + 6:.1f}V{h}" class="wall"/>')
        o.append(text(8, pt - 16, "Front wall", "note", "start"))
    for s in sids:
        f = L["surfaces"][s]["footprint"]
        kind = "wood" if L["surfaces"][s].get("fixed_length") else "other"
        o.append(f'<rect x="{X(f["x0"]):.1f}" y="{Y(f["y1"]):.1f}" width="{(f["x1"] - f["x0"]) * S:.1f}" height="{(f["y1"] - f["y0"]) * S:.1f}" class="{kind}"/>')
        if L["surfaces"][s].get("fixed_length") or s == "left-shelf":      # where the raised part begins
            for t in L["surfaces"][s]["tiers"][1:]:
                side, inn = L["surfaces"][s]["side"], L["surfaces"][s]["inner"] + t["offset"]
                d = (f'M{X(f["x0"]):.1f} {Y(inn):.1f}H{X(f["x1"]):.1f}' if side == "front"
                     else f'M{X(inn if side == "right" else -inn):.1f} {Y(f["y1"]):.1f}V{Y(f["y0"]):.1f}')
                o.append(f'<path d="{d}" class="edge"/>')
    for p in sorted((p for p in L["items"] if p["surface"] in sids), key=lambda p: p["z0"]):
        bx, by, bw, bh = X(p["x0"]), Y(p["y1"]), (p["x1"] - p["x0"]) * S, (p["y1"] - p["y0"]) * S
        o.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" class="{cls(p)}"/>')
        o.append(label(bx, by, bw, bh, name(p["id"], items), nums[p["id"]], "t" + cls(p)))
    if not under:
        for m in L["monitors"]:
            bx, by, bw, bh = X(m["x0"]), Y(m["y1"]), (m["x1"] - m["x0"]) * S, (m["y1"] - m["y0"]) * S
            o.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" class="spk"/>' + label(bx, by, bw, bh, "HS4", "", "tspk"))
        o.append(f'<circle cx="{X(0):.1f}" cy="{Y(0):.1f}" r="{22 * S:.1f}" class="chair"/>' + text(X(0), Y(0) + 5, "Your chair", "note"))
        m, r = L["surfaces"]["main-desk"]["footprint"], L["surfaces"]["side-desk"]["footprint"]
        o.append(dim(X(m["x0"]), pt - 18, X(m["x1"]), pt - 18, "63\"") + dim(X(r["x0"]), pt - 18, X(r["x1"]), pt - 18, "23½\""))
        o.append(dim(X(x1) + 18, Y(r["y1"]), X(x1) + 18, Y(r["y0"]), "47\""))
        o.append(dim(X(m["x0"]) - 26, Y(m["y1"]), X(m["x0"]) - 26, Y(m["y0"]), "36\"", -17))
    return svg(w, h, "Plan from above" if not under else "Pedals under the main desk", "".join(o), 860 if not under else 640)


def view3d(L, items, nums, sids):
    """Parallel projection from behind the player's left shoulder. Boxes never overlap, so 'which is in front' is a partial order."""
    yaw, pitch, S = math.radians(24), math.radians(38), 4.0
    def P(x, y, z):
        right = x * math.cos(yaw) - y * math.sin(yaw)
        away = x * math.sin(yaw) + y * math.cos(yaw)
        return right * S, -(away * math.sin(pitch) + z * math.cos(pitch)) * S
    boxes = []
    def add(b, c, n=None):
        boxes.append((b, c, n))
    for s in sids:
        sf = L["surfaces"][s]
        c = "wood" if sf.get("fixed_length") else "other"
        for k, v in enumerate(sf["volumes"]):
            if k and sf.get("fixed_length"):
                f = sf["footprint"]                     # risers stand on the desk: draw them solid down to the top
                v = dict(v, z0=sf["tiers"][0]["z"])
            add(v, c)
        f = sf["footprint"]
        if sf.get("fixed_length"):                     # the desk top runs its full depth under the risers
            z = sf["tiers"][0]["z"]
            boxes[-len(sf["volumes"])] = (dict(f, z0=z - 3, z1=z), c, None)
        if s != "wall-keys" and s != "keyboard-tray":
            low = min(v["z0"] for v in sf["volumes"])
            for lx in (f["x0"] + 2, f["x1"] - 6):
                for ly in (f["y0"] + 2, f["y1"] - 6):
                    up = sf["volumes"][-1]["z0"] if s == "left-shelf" and lx < f["x0"] + 5 else low      # its upper tier is at the back
                    add({"x0": lx, "x1": lx + 4, "y0": ly, "y1": ly + 4, "z0": 0, "z1": up}, "leg")
    for p in L["items"]:
        if p["surface"] in sids:
            b = {k: p[k] for k in ("x0", "x1", "y0", "y1", "z0", "z1")}
            if p["id"] == "display":                   # a panel on a foot, not a block
                b = dict(b, y0=p["y0"] + 9, y1=p["y0"] + 13, z0=p["z0"] + 9)
            add(b, cls(p), nums[p["id"]])
    for m in L["monitors"]:
        base = {k: m[k] for k in ("x0", "x1", "y0", "y1")}
        add(dict(base, z0=m["speaker_z0"], z1=m["z1"]), "spk", "")
        add({"x0": m["cx"] - 5, "x1": m["cx"] + 5, "y0": m["cy"] - 5, "y1": m["cy"] + 5, "z0": m["z0"], "z1": m["speaker_z0"]}, "leg")
    e = .6
    def behind(a, b):                                  # a must be drawn before b
        return a["y0"] >= b["y1"] - e or a["x0"] >= b["x1"] - e or a["z1"] <= b["z0"] + e
    n = len(boxes)
    pre = {i: {j for j in range(n) if j != i and behind(boxes[j][0], boxes[i][0]) and not behind(boxes[i][0], boxes[j][0])} for i in range(n)}
    order, left = [], set(range(n))
    while left:
        ready = [i for i in left if not pre[i] & left] or [min(left, key=lambda i: len(pre[i] & left))]
        ready.sort(key=lambda i: -(boxes[i][0]["y0"] + boxes[i][0]["x0"] * .4))
        order.append(ready[0])
        left.discard(ready[0])
    pts, faces, tags = [], [], []
    def poly(vs, c):
        q = [P(*v) for v in vs]
        pts.extend(q)
        return f'<polygon points="{" ".join(f"{a:.1f},{b:.1f}" for a, b in q)}" class="{c}"/>'
    for i in order:
        b, c, num = boxes[i]
        x0, x1, y0, y1, z0, z1 = (b[k] for k in ("x0", "x1", "y0", "y1", "z0", "z1"))
        faces.append(f'<g>{poly([(x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)], c + " s2")}'
                     f'{poly([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], c + " s1")}'
                     f'{poly([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], c)}</g>')
        if num:
            tall = z1 - z0 > 15
            px, py = P((x0 + x1) / 2, y0 if tall else (y0 + y1) / 2, (z0 + z1) / 2 if tall else z1)
            faces.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="11" class="tag"/>' + text(px, py + 4.5, num, "tagt"))
    fl = [(-160, 131.4), (119.7, 131.4), (119.7, -110), (-160, -110)]
    floor = poly([(x, y, 0) for x, y in fl], "floor")
    wall = poly([(119.7, 131.4, 0), (119.7, -110, 0), (119.7, -110, 150), (119.7, 131.4, 150)], "wallf") + \
        poly([(-160, 131.4, 0), (119.7, 131.4, 0), (119.7, 131.4, 150), (-160, 131.4, 150)], "wallf")
    ax, ay = min(p[0] for p in pts) - 10, min(p[1] for p in pts) - 10
    w, h = max(p[0] for p in pts) - ax + 10, max(p[1] for p in pts) - ay + 10
    return svg(w, h, "Angled view", f'<g transform="translate({-ax:.1f} {-ay:.1f})">{wall}{floor}{"".join(faces)}</g>', 760)


def front(L, items, nums, side):
    """One wall as you face it, with heights above the floor in inches."""
    keep = {"front": ["keyboard-tray", "main-desk"], "right": ["side-desk", "wall-keys"]}[side]
    S = 4.6 if side == "front" else 3.9
    hx = (lambda b: (b["x0"], b["x1"])) if side == "front" else (lambda b: (-b["y1"], -b["y0"]))
    its = [p for p in L["items"] if p["surface"] in keep]
    fs = [hx(L["surfaces"][s]["footprint"]) for s in keep]
    lo, hi, top, low = min(a for a, _ in fs), max(b for _, b in fs), 138 if side == "front" else 120, 54
    X, Z = lambda v: 62 + (v - lo) * S, lambda z: 16 + (top - z) * S
    w, h = 62 + (hi - lo) * S + 12, 16 + (top - low) * S + 4
    o = []
    zs = sorted({t["z"] for s in keep for t in L["surfaces"][s]["tiers"]})
    last = None
    for z in zs:
        o.append(f'<path d="M52 {Z(z):.1f}H{w - 12:.1f}" class="edge"/>')
        ty = Z(z) + 4.5
        if last is not None and last - ty < 15:
            ty = last - 15
        o.append(text(46, ty, inch(z), "dimt", "end"))
        last = ty
    # back to front
    def draw_item(p):
        a, b = hx(p)
        z0, z1 = p["z0"], p["z1"]
        bx, by, bw, bh = X(a), Z(z1), (b - a) * S, (z1 - z0) * S
        cover = max([q["z1"] for q in its if q["v0"] < p["v0"] and hx(q)[0] < b and hx(q)[1] > a and q["z1"] < z1] + [z0])
        seen = (z1 - cover) * S                        # keep the name in the part the front row does not hide
        o.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" class="{cls(p)}"/>' + (label(bx, by, bw, seen, name(p["id"], items), nums[p["id"]], "t" + cls(p)) if seen >= 13 else ""))
    for v, kind, q in sorted([(p["v0"], 1, p) for p in its] + ([(76 - 40, 0, m) for m in L["monitors"]] if side == "front" else []), key=lambda t: -t[0]):
        if kind:
            draw_item(q)
        else:
            a, b = hx(q)
            o.append(f'<rect x="{X((a + b) / 2) - 8:.1f}" y="{Z(q["speaker_z0"]):.1f}" width="16" height="{(q["speaker_z0"] - q["z0"]) * S:.1f}" class="leg"/>'
                     f'<rect x="{X(a):.1f}" y="{Z(q["z1"]):.1f}" width="{(b - a) * S:.1f}" height="{(q["z1"] - q["speaker_z0"]) * S:.1f}" rx="3" class="spk"/>' + text(X((a + b) / 2), Z(q["z1"]) + 50, "HS4", "tspk"))
    for s in keep:
        sf = L["surfaces"][s]
        a, b = hx(sf["footprint"])
        z = sf["tiers"][0]["z"]
        o.append(f'<rect x="{X(a):.1f}" y="{Z(z):.1f}" width="{(b - a) * S:.1f}" height="{3 * S:.1f}" class="{"wood" if sf.get("fixed_length") else "other"}"/>')
        if sf.get("fixed_length"):
            for q in (a + 1, b - 5):
                o.append(f'<rect x="{X(q):.1f}" y="{Z(z - 3):.1f}" width="{4 * S:.1f}" height="{(z - 3 - low) * S:.1f}" class="wood"/>')
    return svg(w, h, f"{side} wall", "".join(o), 700)


ORDER = [
    ("Check before you move anything", "Measure the room, the door and the clear wall past the side desk. The whole plan needs about {room}. Check the desk height too: the drawings assume 29\"."),
    ("Place the main desk", "Long edge against the front wall. Leave a few inches behind it for plugs."),
    ("Place the side desk", "At the main desk's right end, turned 90°. Together they measure 86½\" along the front wall and 47\" along the right wall."),
    ("Mark the wall mount, then test it", "Hold the Proteus with its underside {kz} from the floor, starting about {kgap} past the side desk. Sit, mime playing and check your knees clear it. Then fix a horizontal mount into studs, rated well above 23 lb."),
    ("Run power and the cable tray", "One switched strip per desk, plus one for the shelf. Fix the cable tray under the back edges while the desks are still empty."),
    ("Fit the tray, risers and rack", "Mount the UMC1820 and patchbay in the rack before it goes on the desk. Leave enough slack to slide the rack forward."),
    ("Set the speakers and display", "Tweeters at your ear height, both speakers 39\" from your head and 39\" apart. The display goes centred between them."),
    ("Place the gear, back to front", "Corner items first (Thru5, Mac Mini, reel-to-reel case), front rows last. Label both ends of each cable as you go."),
    ("Test one input at a time", "RD-9, Donner B1, Analog Four, keys mixer, Eurorack. Then start the RD-9 and check that everything follows its clock."),
    ("Shelf, pedals and amps last", "None of these are needed for a first session."),
]

CSS = """
:root{color-scheme:light dark;--bg:light-dark(#fff,#12201f);--ink:light-dark(#14201f,#eef4f1);--mut:light-dark(#4d5f5c,#a9bcb7);--band:#0c4f4d;--line:light-dark(#c9d3d0,#36504c);
--wood:light-dark(#ecd3a8,#7d6338);--woodln:light-dark(#9a7440,#c9a56a);--oth:light-dark(#e3e8e6,#2c423f);--near:light-dark(#0c4f4d,#8fdccf);--roll:light-dark(#4f9c94,#3f8f86);--idle:light-dark(#bcc7c4,#5a6d69);
--spk:light-dark(#22282a,#050a0a);--acc:light-dark(#c93a17,#ff8a63);--foot:light-dark(#8a5a9c,#b48ac4)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 Barlow,Arial,sans-serif;overflow-x:clip}
header{background:var(--band);color:#fff}header p{margin:8px 0 0;max-width:66ch}h1{font-size:clamp(32px,5vw,46px);line-height:1.05;margin:0}h1,h2{font-family:"Barlow Semi Condensed",Barlow,Arial,sans-serif;font-weight:600}
h2{font-size:27px;line-height:1.15;margin:0 0 6px}section,header{padding:clamp(20px,3vw,40px) max(4vw,16px)}section>*,header>*{max-width:1240px;margin-inline:auto}section+section{border-top:1px solid var(--line)}
section>p{color:var(--mut);margin-top:0;margin-bottom:14px}.scroll{overflow-x:auto}svg{display:block;width:100%;height:auto}
svg text{font:600 14px Barlow,Arial,sans-serif;fill:var(--ink)}
.wood{fill:var(--wood);stroke:var(--woodln)}.other{fill:var(--oth);stroke:var(--mut)}.leg{fill:var(--mut)}.edge{fill:none;stroke:var(--woodln);stroke-dasharray:5 4}
.near{fill:var(--near)}.roll{fill:var(--roll)}.idle{fill:var(--idle)}.spk{fill:var(--spk)}.foot{fill:var(--foot)}.near,.roll,.idle,.spk,.foot{stroke:var(--bg)}
svg .tnear{fill:light-dark(#fff,#0b1f1d)}svg .troll{fill:light-dark(#06201e,#fff)}svg .tidle{fill:light-dark(#14201f,#fff)}svg .tspk,svg .tfoot{fill:#fff}
.wall{fill:none;stroke:var(--ink);stroke-width:5}.wallf{fill:var(--oth);opacity:.55}.floor{fill:var(--line);opacity:.45}.chair{fill:none;stroke:var(--mut);stroke-width:2;stroke-dasharray:7 5}
.dim{fill:none;stroke:var(--acc);stroke-width:1.6}svg .dimt{fill:var(--acc);font-size:15px}svg .note{fill:var(--mut)}polygon{stroke-width:.8}.s1{filter:brightness(.86)}.s2{filter:brightness(.7)}.leg{stroke:none}
.tag{fill:var(--bg);stroke:var(--ink)}svg .tagt{font-size:13px}
.key{display:flex;flex-wrap:wrap;gap:6px 20px;margin-bottom:12px}.key span::before{content:"";display:inline-block;width:14px;height:14px;border-radius:3px;margin-right:7px;vertical-align:-2px;background:var(--c)}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,420px),1fr));gap:28px}
table{width:100%;border-collapse:collapse;font-size:15px}th,td{text-align:left;padding:6px 10px 6px 0;border-bottom:1px solid var(--line);vertical-align:top}th{font-weight:600;color:var(--mut)}td:first-child{font-weight:600}
ol{padding-left:1.5em;columns:2 380px;column-gap:44px}li{break-inside:avoid;margin-bottom:13px}li b{display:block}.new{color:var(--acc);font-weight:600}
@media(max-width:600px){table{font-size:13px}th,td{padding-right:7px}}
@page{size:letter landscape;margin:9mm}
@media print{:root{color-scheme:light!important}body{font-size:12px}section,header{padding:10px 0}header{padding:12px 16px}h1{font-size:28px}h2{font-size:20px}section{break-before:page;border:0!important}section.first{break-before:auto}
.scroll{overflow:visible}svg{min-width:0!important;max-height:168mm}.first svg{max-height:142mm}table{font-size:10.5px;line-height:1.3}td,th{padding-block:2px!important}section.same{break-before:auto}.wallv svg{max-height:78mm}tr{break-inside:avoid}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
"""


def main():
    data = json.loads((ROOT / "data" / "layout.json").read_text())
    if data["inputs_sha256"] != plan_layout.inputs_digest():
        raise SystemExit("data/layout.json is STALE. Run: .venv/bin/python tools/plan_layout.py")
    L = data["variants"][data["default_variant"]]
    if L["id"] != "l-desk":
        raise SystemExit("this sheet is written for the l-desk layout")
    errs = [c for c in L["checks"] if c["level"] == "error"]
    if errs:
        raise SystemExit(f"the layout has {len(errs)} rule violation(s); fix them before printing it")
    items = {p["id"]: p for p in L["items"]}
    nums = numbering(L)
    ftin = lambda cm: f"{round(cm / 2.54) // 12}'{round(cm / 2.54) % 12}\""
    room = f"{ftin(L['room']['width'])} x {ftin(L['room']['depth'])}"
    core = ["keyboard-tray", "main-desk", "side-desk", "wall-keys", "left-shelf"]
    gap = L["surfaces"]["side-desk"]["footprint"]["y0"] - items["emu-proteus-mps"]["y1"]
    rows = []
    for p in sorted(L["items"], key=lambda p: nums[p["id"]]):
        if p["surface"] == "foot-zone":
            continue
        s = p["surface"]
        where = SURF[s] + (f", {TIER[s, p['tier']]}" if (s, p["tier"]) in TIER else "")
        rows.append(f"<tr><td>{nums[p['id']]}</td><td>{escape(name(p['id'], items))}</td><td>{where}</td>"
                    f"<td>{inch(p['u0']) + ' from ' + ENDS[s] if s in ENDS and s != 'wall-keys' else inch(gap) + ' past the side desk' if s == 'wall-keys' else '-'}</td><td>{inch(p['z0']) if p['z0'] else 'Floor'}</td></tr>")
    kind = {"audio": "Audio", "midi": "MIDI", "usb": "USB", "clock": "Clock (sync)"}
    cables = []
    for m in ("audio", "midi", "clock", "usb"):
        for c in (c for c in L["cables"] if c["medium"] == m):
            pair = " (L+R pair)" if c.get("channels") == 2 else f" ({c['channels']} cables)" if (c.get("channels") or 1) > 2 else ""
            new = ' <span class="new">new</span>' if (c["from"], c["to"]) in {("donner-b1", "patchbay-1"), ("midi-thru5", "korg-microkorg")} else ""
            cables.append(f"<tr><td>{kind[m]}</td><td>{escape(name(c['from'], items))}</td><td>{escape(name(c['to'], items))}{new}</td><td>{c['stock_m'] * 3.281:.0f} ft{pair}</td></tr>")
    pb = []
    for c in L["patchbay"]["columns"]:
        if c["top"] or c.get("top_label"):
            tag = ' <span class="new">new</span>' if c["normal"] == "proposal" else ""
            pb.append(f"<tr><td>{c['col']}</td><td>{escape(jack(c, "top", items))}{tag}</td><td>{escape(jack(c, "bottom", items)) or 'Empty'}</td><td>{c.get('mode', 'half-normal').capitalize()}</td></tr>")
    steps = "".join(f"<li><b>{a}</b>{b.format(room=room, kz=inch(items['emu-proteus-mps']['z0']), kgap=inch(gap))}</li>" for a, b in ORDER)
    key = '<div class="key"><span style="--c:var(--near)">Reach without rolling</span><span style="--c:var(--roll)">Short roll</span><span style="--c:var(--idle)">Not played</span><span style="--c:var(--spk)">Speakers</span></div>'
    th = lambda *h: "<thead><tr>" + "".join(f"<th>{x}</th>" for x in h) + "</tr></thead>"
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Studio setup sheet</title>
<meta name="claude:search" content="Setup sheet for an L-shaped music studio desk: a scaled plan from above, an angled 3D view, wall views with heights, item positions in inches, a patchbay chart, a cable list and the order to set things up. Used as a floor plan and moving checklist.">
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Barlow:wght@400;600&family=Barlow+Semi+Condensed:wght@600&display=swap">
<style>{CSS}</style></head><body>
<header><h1>Studio setup sheet</h1><p>63 x 36 and 47 x 23½ inch desks in an 86½ x 47 inch L, with the Proteus MPS on the wall. All sizes are in inches.</p></header>
<section class="first"><h2>From above</h2>{key}{plan(L, items, nums, core)}</section>
<section><h2>Angled view</h2><p>Numbers match the positions table. Guitars and amps are left out.</p>{view3d(L, items, nums, core)}</section>
<section class="wallv"><h2>Front wall, as you sit</h2><p>Red numbers are heights above the floor. The items nearest you are drawn in front. The view is cut off below knee height.</p>{front(L, items, nums, "front")}</section>
<section class="wallv same"><h2>Right wall</h2><p>The side desk, with the Proteus on its wall mount just past it.</p>{front(L, items, nums, "right")}</section>
<section><h2>Pedals under the main desk</h2><p>The front edge of the desk is at the bottom. Always-on pedals are in the grey back row.</p>{plan(L, items, nums, ["foot-zone"], True)}</section>
<section><h2>Set-up order</h2><ol>{steps}</ol></section>
<section><h2>Where each item goes</h2><p>Measure to the item's nearest edge from the end named. "Sits at" is the height of whatever is under it.</p><table>{th("No.", "Item", "Place", "Position", "Sits at")}<tbody>{"".join(rows)}</tbody></table></section>
<section><h2>Patchbay</h2><p>Columns 1 to 8 connect by themselves, so a normal session needs no patch cables. DIRT, ECHO and MOD are the pedal loops. The Digitakt records over USB. "New" marks a proposed routing that isn't in your current setup.</p><table>{th("Column", "Top row (out)", "Bottom row (in)", "Switch")}<tbody>{"".join(pb)}</tbody></table></section>
<section><h2>Cables</h2><p>Lengths are estimates that follow the cable tray and include slack. Measure before you buy.</p><table>{th("Type", "From", "To", "Length")}<tbody>{"".join(cables)}</tbody></table></section>
</body></html>"""
    Path(sys.argv[1]).write_text(html)
    print(f"wrote {sys.argv[1]} ({len(html) // 1024} KB)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main()
