#!/usr/bin/env python3
"""Studio layout drawings for the public site, as dependency-free inline SVG. Input is data/layout.json
(written by tools/plan_layout.py from committed data only).

    floor_plan(L)            the room from above: furniture, every item, the chair, where it can roll, monitors, door
    elevation(L, side, body) one wall seen from the chair: items at their real heights against the body lines

Design notes (dataviz method): reach class is ORDINAL (how far you move to use it: swivel < roll < stand), so it is a
one-hue ramp, validated on both site surfaces (light #ffffff: #174f8c/#3f80c6/#8ab6e6 pass; dark #1e2129:
#3a85d4/#7fb2e5/#c9def3 pass, lightest = most reachable). Gear that is not played is neutral grey. An allowance
(a size that is not measured yet) is a DASHED outline, never a colour. Every mark has a <title>; every drawing has a
table beside it on the page.
"""
from html import escape

from viz import _svg, _t

REACH = {1: ("r1", "Swivel only (at the home position)"), 2: ("r2", "Roll the chair over"), 3: ("r3", "Stand up"), 0: ("r0", "Not played")}
FEET = ("rf", "Foot gear")


def reach_class(p):
    if p["operated"] == "feet":
        return FEET[0] if p["priority"] else "r0"
    return REACH.get(p["priority"], REACH[0])[0]


def short_name(p):
    n = p.get("name") or p["id"]
    for pre in ("Behringer ", "Elektron ", "Roland ", "Akai ", "Korg ", "E-mu ", "Arturia ", "Donner ", "Dreadbox ",
                "Yamaha ", "Electro-Harmonix ", "EarthQuaker ", "Cre8audio "):
        if n.startswith(pre):
            n = n[len(pre):]
    return n.replace(" (pair)", "")


def numbering(L):
    """Stable item numbers for the drawings and the table: front wall, right, back, left; then along each surface."""
    order = {"front": 0, "right": 1, "back": 2, "left": 3}
    items = sorted(L["items"], key=lambda p: (order[L["surfaces"][p["surface"]]["side"]], p["surface"], p["tier"], p["u0"]))
    return {p["id"]: i + 1 for i, p in enumerate(items)}


def _legend(x, y):
    out, cx = [], x
    for cls, label in [REACH[1], REACH[2], REACH[3], FEET, REACH[0]]:
        out.append(f'<rect x="{cx}" y="{y}" width="14" height="11" class="it {cls}"/>' + _t(cx + 19, y + 10, label, "tm"))
        cx += 26 + len(label) * 6.1
    out.append(f'<rect x="{x}" y="{y + 20}" width="14" height="11" class="it r2 allow"/>' + _t(x + 19, y + 30, "dashed = planning size, not measured yet", "tm"))
    out.append(f'<rect x="{x + 290}" y="{y + 20}" width="14" height="11" class="chairfloor"/>' + _t(x + 309, y + 30, "floor the chair can roll to", "tm"))
    return "".join(out)


def floor_plan(L, scale=2.0):
    room = L["room"]
    pad, top = 34, 26
    W, H = room["width"] * scale, room["depth"] * scale
    w, h = W + 2 * pad, H + top + pad + 70
    X = lambda x: pad + (x - room["x0"]) * scale
    Y = lambda y: top + (room["y1"] - y) * scale            # front wall at the top
    nums = numbering(L)
    body = [f'<rect x="{X(room["x0"])}" y="{Y(room["y1"])}" width="{W}" height="{H}" class="room"/>']
    # floor the chair can roll to (merged runs per grid row)
    cf = L.get("chair_floor")
    if cf:
        c = cf["cell"]
        rows = {}
        for i, j in cf["cells"]:
            rows.setdefault(j, []).append(i)
        for j, iis in rows.items():
            iis.sort()
            run = [iis[0], iis[0]]
            for i in iis[1:] + [None]:
                if i is not None and i == run[1] + 1:
                    run[1] = i
                    continue
                x0 = room["x0"] + run[0] * c
                y1 = room["y0"] + (j + 1) * c
                body.append(f'<rect x="{X(x0):.1f}" y="{Y(y1):.1f}" width="{(run[1] - run[0] + 1) * c * scale:.1f}" height="{c * scale:.1f}" class="chairfloor"/>')
                if i is not None:
                    run = [i, i]
    # furniture
    outer = []
    for sid, s in L["surfaces"].items():
        f = s["footprint"]
        if s["kind"] in ("floor",):
            cls = "furn floor"
        else:
            cls = "furn"
        body.append(f'<rect x="{X(f["x0"]):.1f}" y="{Y(f["y1"]):.1f}" width="{(f["x1"] - f["x0"]) * scale:.1f}" height="{(f["y1"] - f["y0"]) * scale:.1f}" class="{cls}">'
                    f'<title>{escape(sid)}: {s["kind"]}, {s["length"]:.0f} x {s["depth"]:.0f} cm, tiers at {", ".join(str(t["z"]) for t in s["tiers"])} cm</title></rect>')
        if s.get("fixed_length"):                      # real desks: outlined, with their size in inches along the free edge
            bx, by = X(f["x0"]), Y(f["y1"])
            bw, bh = (f["x1"] - f["x0"]) * scale, (f["y1"] - f["y0"]) * scale
            body.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" class="desk"/>')
            size = f"{s['length'] / 2.54:.0f} x {s['depth'] / 2.54:.3g} in"
            outer.append(_t(bx + bw / 2, by - 5, size, "tm", "middle"))
    # items (higher items drawn last so a riser shows over the floor under the desk)
    for p in sorted(L["items"], key=lambda p: p["z0"]):
        cls = reach_class(p) + (" allow" if p["status"] == "allowance" else "")
        x, y, bw, bh = X(p["x0"]), Y(p["y1"]), (p["x1"] - p["x0"]) * scale, (p["y1"] - p["y0"]) * scale
        tip = f'{nums[p["id"]]}. {short_name(p)}: {p["x1"] - p["x0"]:.0f} x {p["y1"] - p["y0"]:.0f} cm, top at {p["z1"]:.0f} cm' + \
              (f', {p["kg"]} kg' if p.get("kg") else "") + (" (planning size)" if p["status"] == "allowance" else "")
        body.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{bh:.1f}" class="it {cls}"><title>{escape(tip)}</title></rect>')
        label = short_name(p)
        txt_cls = "lbl " + ("lbl-dark" if cls.split()[0] in ("r3", "r0", "rf") else "lbl-light")
        if bw >= len(label) * 5.6 + 4 and bh >= 13:
            body.append(_t(x + bw / 2, y + bh / 2 + 3.5, label, txt_cls, "middle"))
        elif bw >= 14 and bh >= 12:
            body.append(_t(x + bw / 2, y + bh / 2 + 3.5, nums[p["id"]], txt_cls, "middle"))
    body += outer
    # monitors + listening triangle
    head = (X(0), Y(0))
    for m in L["monitors"]:
        body.append(f'<rect x="{X(m["x0"]):.1f}" y="{Y(m["y1"]):.1f}" width="{(m["x1"] - m["x0"]) * scale:.1f}" height="{(m["y1"] - m["y0"]) * scale:.1f}" class="mon">'
                    f'<title>Yamaha HS4 ({m["id"][-1]}): {m["mount"]}, tweeter at ear height</title></rect>')
    a, b = L["monitors"]
    body.append(f'<polygon points="{head[0]},{head[1]} {X(a["cx"]):.1f},{Y(a["cy"]):.1f} {X(b["cx"]):.1f},{Y(b["cy"]):.1f}" class="tri"/>')
    # chair: home swivel and turning circle
    body.append(f'<circle cx="{head[0]}" cy="{head[1]}" r="{60 * scale}" class="turn"><title>Turning circle (120 cm)</title></circle>')
    body.append(f'<circle cx="{head[0]}" cy="{head[1]}" r="{24 * scale / 2:.1f}" class="chair"><title>Chair at home</title></circle>')
    body.append(_t(head[0], head[1] + 4, "chair", "lbl lbl-light", "middle"))
    for st, (sx, sy) in (L.get("stations") or {}).items():
        if st != "home":
            body.append(f'<circle cx="{X(sx)}" cy="{Y(sy)}" r="12" class="chair"><title>Chair at the {escape(st)} station</title></circle>')
    # door: the widest stretch of wall a walker can reach
    for d in L.get("entry", [])[:1]:
        if d["wall"] in ("back wall", "front wall"):
            mid = (d["from"] + d["to"]) / 2
            yy = Y(room["y0"]) if d["wall"] == "back wall" else Y(room["y1"])
            body.append(f'<line x1="{X(mid - 45):.1f}" y1="{yy}" x2="{X(mid + 45):.1f}" y2="{yy}" class="door"><title>Door: centre it about {mid:.0f} cm from the room centre line ({d["wall"]})</title></line>')
            body.append(_t(X(mid), yy + (14 if d["wall"] == "back wall" else -6), "door", "tb", "middle"))
        else:
            mid = (d["from"] + d["to"]) / 2
            xx = X(room["x0"]) if d["wall"] == "left wall" else X(room["x1"])
            body.append(f'<line x1="{xx}" y1="{Y(mid - 45):.1f}" x2="{xx}" y2="{Y(mid + 45):.1f}" class="door"/>')
    # dimensions + wall names
    ft = lambda cm: f"{round(cm / 2.54) // 12}'{round(cm / 2.54) % 12}\""
    body.append(_t(X(room["x0"]) + W / 2, top - 8, f"front wall: {room['width']:.0f} cm ({ft(room['width'])})", "tb", "middle"))
    body.append(f'<text x="{pad - 10}" y="{top + H / 2}" class="tb" text-anchor="middle" transform="rotate(-90 {pad - 10} {top + H / 2})">{room["depth"]:.0f} cm ({ft(room["depth"])})</text>')
    body.append(_legend(pad, top + H + 26))
    desc = (f"Floor plan of the {L['name']} layout: a {room['width']:.0f} by {room['depth']:.0f} cm room holding {len(L['items'])} items. "
            "Each item is coloured by what it takes to use it from the chair. The full list is in the table below.")
    return _svg(w, h, f"Floor plan: {L['name']}", desc, "".join(body))


SIDE_TITLE = {"front": "Front wall (home, facing forward)", "right": "Right wall (a quarter turn right)",
              "left": "Left wall (a quarter turn left)", "back": "Back wall (turn around)"}


def elevation(L, side, body, scale=2.0):
    """One wall unfolded: horizontal = position along the wall as seen from the chair, vertical = height."""
    surfs = [s for s in L["surfaces"].values() if s["side"] == side]
    items = [p for p in L["items"] if L["surfaces"][p["surface"]]["side"] == side]
    if not items:
        return ""
    # horizontal coordinate as seen from the chair facing that wall (left to right)
    def hx(p_or_box):
        b = p_or_box
        if side == "front":
            return b["x0"], b["x1"]
        if side == "back":
            return -b["x1"], -b["x0"]
        if side == "right":
            return -b["y1"], -b["y0"]
        return b["y0"], b["y1"]
    xs = [v for p in items for v in hx(p)] + [v for s in surfs for v in hx(s["footprint"])]
    lo, hi = min(xs) - 10, max(xs) + 10
    zmax = max([p["z1"] for p in items] + [body["eye_z"] + 15])
    pad, left, top = 20, 64, 22
    W = (hi - lo) * scale
    Hh = zmax * scale
    w, h = left + W + pad, top + Hh + 40
    X = lambda v: left + (v - lo) * scale
    Z = lambda z: top + (zmax - z) * scale
    nums = numbering(L)
    out = [f'<line x1="{left}" y1="{Z(0)}" x2="{left + W}" y2="{Z(0)}" class="grid"/>']
    for key, label in (("knee_z", "knee"), ("elbow_z", "elbow"), ("eye_z", "eye")):
        z = body[key]
        out.append(f'<line x1="{left}" y1="{Z(z)}" x2="{left + W}" y2="{Z(z)}" class="bodyline"/>' + _t(left - 6, Z(z) + 4, f"{label} {z}", "tiny", "end"))
    for s in surfs:
        a, b = hx(s["footprint"])
        for t in s["tiers"]:
            if t["z"] > 0:
                out.append(f'<rect x="{X(a):.1f}" y="{Z(t["z"]):.1f}" width="{(b - a) * scale:.1f}" height="3" class="shelf"><title>{escape(s["id"])} tier at {t["z"]} cm</title></rect>')
    for p in sorted(items, key=lambda p: -(p["v0"])):          # back tiers first, front tiers drawn over them
        a, b = hx(p)
        cls = reach_class(p) + (" allow" if p["status"] == "allowance" else "")
        x, y, bw, bh = X(a), Z(p["z1"]), (b - a) * scale, (p["z1"] - p["z0"]) * scale
        out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{max(bh, 2):.1f}" class="it {cls}">'
                   f'<title>{escape(str(nums[p["id"]]) + ". " + short_name(p))}: {p["z0"]:.0f}-{p["z1"]:.0f} cm high</title></rect>')
        if bw >= 14 and bh >= 11:
            txt_cls = "lbl " + ("lbl-dark" if cls.split()[0] in ("r3", "r0", "rf") else "lbl-light")
            out.append(_t(x + bw / 2, y + min(bh, 24) / 2 + 4, nums[p["id"]], txt_cls, "middle"))
    out.append(_t(left, h - 12, "Numbers match the table. Back tiers are drawn behind front tiers. Dashed lines are the seated body heights.", "tm"))
    desc = f"Elevation of the {side} wall: {len(items)} items at their heights against the knee, elbow and eye lines of the seated player."
    return _svg(w, h, SIDE_TITLE[side], desc, "".join(out))


CSS = """
.viz-svg { --r1: #174f8c; --r2: #3f80c6; --r3: #8ab6e6; --r0: #d0d0d0; --rf: #e7b6d2; --lbl-light: #ffffff; --lbl-dark: #111111; }
[data-md-color-scheme="slate"] .viz-svg { --r1: #c9def3; --r2: #7fb2e5; --r3: #3a85d4; --r0: #5a5f68; --rf: #b07c9c; --lbl-light: #111111; --lbl-dark: #ffffff; }
.viz-svg .room { fill: none; stroke: var(--md-default-fg-color); stroke-width: 3; }
.viz-svg .furn { fill: var(--md-default-fg-color--lightest); stroke: var(--md-default-fg-color--light); stroke-width: 1; }
.viz-svg .desk { fill: none; stroke: var(--md-default-fg-color); stroke-width: 2; }
.viz-svg .furn.floor { fill: none; stroke-dasharray: 2 3; }
.viz-svg .chairfloor { fill: #56B4E9; opacity: .13; }
.viz-svg .it { stroke: var(--md-default-bg-color); stroke-width: 1; }
.viz-svg .it.allow { stroke: var(--md-default-fg-color); stroke-dasharray: 4 3; stroke-width: 1.4; }
.viz-svg .r1 { fill: var(--r1); } .viz-svg .r2 { fill: var(--r2); } .viz-svg .r3 { fill: var(--r3); }
.viz-svg .r0 { fill: var(--r0); } .viz-svg .rf { fill: var(--rf); }
.viz-svg .lbl { font-size: 10px; font-weight: 600; }
.viz-svg .lbl-light { fill: var(--lbl-light); } .viz-svg .lbl-dark { fill: var(--lbl-dark); }
.viz-svg .mon { fill: var(--md-default-fg-color); }
.viz-svg .tri { fill: none; stroke: var(--md-default-fg-color--light); stroke-dasharray: 3 3; }
.viz-svg .turn { fill: none; stroke: var(--md-default-fg-color--light); stroke-dasharray: 6 4; }
.viz-svg .chair { fill: var(--md-default-fg-color--light); }
.viz-svg .door { stroke: #D55E00; stroke-width: 6; }
.viz-svg .bodyline { stroke: var(--md-default-fg-color--light); stroke-dasharray: 5 4; }
.viz-svg .shelf { fill: var(--md-default-fg-color--light); }
"""
