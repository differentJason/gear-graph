#!/usr/bin/env python3
"""Check a planned layout against layout_rules.yaml. Every rule is a function of the computed coordinates, so a
layout can only pass by actually fitting the body and the gear, not by being drawn nicely.

    .venv/bin/python tools/validate_layout.py              # plan every variant, report, exit 1 on any error
    .venv/bin/python tools/validate_layout.py --selftest   # mutation tests: each planted defect must be caught

Rules (layout_rules.yaml has the numbers and their sources):
  placed       every in-scope item is on exactly one surface; ids exist; nothing placed twice
  depth        an item is no deeper than its tier
  overflow     a row of items is no longer than the desk it sits on (furniture with a fixed `length`)
  rack         a rack holds no more rack units than it has
  collision    no two items, furniture parts or monitors occupy the same space
  reach        priority 1: reachable from the station by swivelling; 2: after rolling the chair as close as it gets;
               3: standing up (set-and-forget gear such as amp knobs)
  hand_band    hand-operated tops between the knees and the eyes; keyboards near the elbow
  heavy        10 kg+ sits between 12 and 100 cm
  feet         foot gear low and within leg reach of the chair
  turn_circle  nothing at knee height or below inside the chair's turning circle
  walkway      a 91.5 cm wide path exists from the chair to some wall (where the door can go)
  cables       every cable run fits a stock length
  allowance    (warning) a size is a planning allowance, not a measured fact
"""
import copy
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

EPS = 0.5          # cm: touching is not overlapping


def _overlap(a, b, eps=EPS):
    return (a["x0"] < b["x1"] - eps and b["x0"] < a["x1"] - eps and a["y0"] < b["y1"] - eps and b["y0"] < a["y1"] - eps
            and a["z0"] < b["z1"] - eps and b["z0"] < a["z1"] - eps)


def _dist2d_point_box(px, py, b):
    dx = max(b["x0"] - px, 0, px - b["x1"])
    dy = max(b["y0"] - py, 0, py - b["y1"])
    return math.hypot(dx, dy)


def _f(msgs, level, rule, item, text):
    msgs.append({"level": level, "rule": rule, "item": item, "message": text})


def validate(L, specs, body, rules, inv):
    msgs = []
    items = L["items"]
    surfaces = L["surfaces"]
    ids = [p["id"] for p in items]
    # --- placed ---
    for iid in set(ids):
        if ids.count(iid) > 1:
            _f(msgs, "error", "placed", iid, f"placed {ids.count(iid)} times")
    # stored gear (inventory in_use: false, e.g. an instrument swapped out "for now") keeps its size but needs no spot
    in_scope = [i for i, s in specs.items() if not s.get("planned") and s["form"] != "speaker"
                and inv.get(i, {}).get("in_use") is not False]
    held = set(L.get("held", {}))
    for iid in in_scope:
        if iid not in ids and iid not in held:
            _f(msgs, "error", "placed", iid, "in physical.yaml but not placed in this layout")
    # --- depth + rack ---
    for p in items:
        t = surfaces[p["surface"]]["tiers"][p["tier"]]
        if p["v1"] - p["v0"] > t["depth"] + EPS:
            _f(msgs, "error", "depth", p["id"], f"{p['v1'] - p['v0']:.1f} cm deep on a {t['depth']} cm tier of {p['surface']}")
    for sid, s in surfaces.items():
        for ti, need in s["tier_lengths"].items():
            if need > s["length"] + EPS:
                _f(msgs, "error", "overflow", sid, f"{sid} tier {ti} needs {need:.1f} cm but is {s['length']:.1f} cm long")
    for iid, s in specs.items():
        if s.get("holds") and iid in ids:
            used = sum(specs[h].get("rack_units", 0) for h in s["holds"]) + sum((s.get("shelf_units") or {}).values())
            if used > s.get("rack_units", 0):
                _f(msgs, "error", "rack", iid, f"holds {used}U in a {s.get('rack_units')}U rack")
    # --- collision ---
    solids = [(f"item {p['id']}", p, p["surface"]) for p in items]
    for sid, s in surfaces.items():
        for k, vbox in enumerate(s["volumes"]):
            solids.append((f"furniture {sid} tier {k}", vbox, sid))
    for m in L["monitors"]:
        solids.append((f"monitor {m['id']}", m, None))      # from the furniture under it (or the floor) to its top: stand + speaker
    for i in range(len(solids)):
        for j in range(i + 1, len(solids)):
            na, a, sa = solids[i]
            nb, b, sb = solids[j]
            if na.startswith("furniture") and nb.startswith("furniture") and sa == sb:
                continue                                  # tiers of one piece of furniture are one build
            if _overlap(a, b):
                _f(msgs, "error", "collision", na.split(" ", 1)[1], f"{na} overlaps {nb}")
    # --- reach ---
    # Priority 1: from the station's swivel, turning only. Priority 2: from the best spot the chair can roll to
    # (chair_floor: cells it can reach from the home position without hitting furniture; see chair_floor()).
    reach, off, sh = body["reach"], body["shoulder_offset"], body["shoulder_z"]
    stations = L.get("stations") or {"home": [0, 0]}
    cells, cell = chair_floor(L, rules)
    standing, _, _ = _flood(L, (0, 0), lambda s_: rules["standing_zone"]["clearance"], cell)
    L["chair_floor"] = {"cell": cell, "cells": sorted(cells)}
    for st, (sx, sy) in stations.items():
        if (int((sx - L["room"]["x0"]) // cell), int((sy - L["room"]["y0"]) // cell)) not in cells and st != "home":
            _f(msgs, "error", "reach", None, f"station {st} at ({sx}, {sy}) cannot be reached by rolling the chair from the home position")
    def from_pivot(p, sx, sy):
        px, py = min(max(sx, p["x0"]), p["x1"]), min(max(sy, p["y0"]), p["y1"])
        return math.hypot(max(math.hypot(px - sx, py - sy) - off, 0), p["z1"] - sh)
    pts = [(L["room"]["x0"] + (i + 0.5) * cell, L["room"]["y0"] + (j + 0.5) * cell) for i, j in cells]
    for p in items:
        if p["priority"] == 0 or p["operated"] == "feet":
            continue
        sx, sy = stations[p.get("station", "home")]
        primary = from_pivot(p, sx, sy)
        near = [q for q in pts if _dist2d_point_box(q[0], q[1], p) <= reach + off + 5]
        secondary = min([from_pivot(p, x, y) for x, y in near] + [primary])
        p["reach_primary_cm"], p["reach_secondary_cm"] = round(primary, 1), round(secondary, 1)
        if p["priority"] == 1 and primary > reach:
            _f(msgs, "error", "reach", p["id"], f"priority 1 but {primary:.0f} cm from the shoulder at station {p.get('station', 'home')} (limit {reach})")
        if p["priority"] == 3:
            sz = rules["standing_zone"]
            spots = [(L["room"]["x0"] + (i + 0.5) * cell, L["room"]["y0"] + (j + 0.5) * cell) for i, j in standing]
            d = min([_dist2d_point_box(x, y, p) for x, y in spots] + [1e9])
            p["reach_standing_cm"] = round(d, 1)
            if d > sz["reach"]:
                _f(msgs, "error", "reach", p["id"], f"stand-up gear but {d:.0f} cm from anywhere a standing person can get to (limit {sz['reach']})")
            if not sz["min_z"] <= p["z1"] <= sz["max_z"]:
                _f(msgs, "error", "hand_band", p["id"], f"stand-up gear with its top at {p['z1']:.0f} cm, outside {sz['min_z']}-{sz['max_z']} cm")
        if p["priority"] == 2 and secondary > reach:
            _f(msgs, "error", "reach", p["id"], f"{secondary:.0f} cm from the shoulder from the nearest spot the chair can roll to (limit {reach})")
    # --- hand band, keyboards, heavy, feet ---
    kb = rules["keyboard_band"]
    for p in items:
        if p["operated"] == "hands" and p["form"] not in ("instrument",) and p["priority"] != 3:
            if p["form"] == "keyboard":
                lo, hi = body["elbow_z"] - kb["min_below_elbow"], body["elbow_z"] + kb["max_above_elbow"]
                if not lo <= p["z1"] <= hi:
                    _f(msgs, "error", "hand_band", p["id"], f"keyboard top at {p['z1']:.0f} cm, outside {lo}-{hi} cm (elbow {body['elbow_z']})")
            elif not body["knee_z"] <= p["z1"] <= body["eye_z"]:
                _f(msgs, "error", "hand_band", p["id"], f"top at {p['z1']:.0f} cm, outside knee {body['knee_z']} - eye {body['eye_z']} cm")
        if (p.get("kg") or 0) >= rules["heavy"]["kg"]:
            if not rules["heavy"]["min_z"] <= p["z0"] <= rules["heavy"]["max_z"]:
                _f(msgs, "error", "heavy", p["id"], f"{p['kg']} kg mounted at {p['z0']:.0f} cm (allowed {rules['heavy']['min_z']}-{rules['heavy']['max_z']})")
        if p["operated"] == "feet":                     # priority 0 = always-on: only needs to be low
            fb = rules["feet_band"]
            sx, sy = stations[p.get("station", "home")]
            if p["z0"] > fb["max_z"]:
                _f(msgs, "error", "feet", p["id"], f"foot-operated but mounted at {p['z0']:.0f} cm")
            far = max(math.hypot(x - sx, y - sy) for x in (p["x0"], p["x1"]) for y in (p["y0"], p["y1"]))
            if p["priority"] >= 1 and (_dist2d_point_box(sx, sy, p) > fb["reach"] or far > fb["reach"] + 40):
                _f(msgs, "error", "feet", p["id"], f"{_dist2d_point_box(sx, sy, p):.0f}-{far:.0f} cm from the chair at station {p.get('station', 'home')} (leg reach {fb['reach']})")
    # --- turn circle ---
    r = rules["turn_circle"]["diameter"] / 2
    board = rules["feet_band"]["max_z"]
    floor_board = lambda b: b["z1"] <= board + 1
    feet_gear = lambda p: p["operated"] == "feet" and p["z0"] <= board
    low = [(f"item {p['id']}", p) for p in items if p["z0"] < body["knee_z"] and not feet_gear(p) and not (p["z1"] - p["z0"] <= 0)]
    for sid, s in surfaces.items():
        for vbox in s["volumes"]:
            if vbox["z0"] < body["knee_z"] and not floor_board(vbox):
                low.append((f"furniture {sid}", vbox))
    for st, (sx, sy) in stations.items():
        for name, b in low:
            d = _dist2d_point_box(sx, sy, b)
            if d < r - EPS:
                _f(msgs, "error", "turn_circle", name.split(" ", 1)[1], f"{name} is {d:.0f} cm from the swivel at station {st}, inside the {2 * r:.0f} cm turning circle")
    # --- walkway ---
    ok, doors = walkway(L, rules)
    L["entry"] = doors
    if not ok:
        _f(msgs, "error", "walkway", None, f"no {rules['walkway']['width']} cm wide path from the chair to any wall")
    # --- cables ---
    for c in L["cables"]:
        if c["stock_m"] is None:
            _f(msgs, "error", "cables", c["from"], f"{c['medium']} {c['from']} -> {c['to']} needs {c['estimate_cm']} cm, longer than any stock length")
    # --- allowances ---
    for p in items:
        if p["status"] == "allowance":
            _f(msgs, "warning", "allowance", p["id"], "planning size, not measured: " + (specs[p["id"]].get("note") or "measure it"))
    return msgs


def _flood(L, start, clear_of, cell):
    """Cells reachable from `start` by a disc whose centre keeps clear_of(box) away from every obstacle box."""
    room = L["room"]
    nx, ny = int(room["width"] // cell) + 1, int(room["depth"] // cell) + 1
    obstacles = [(s["footprint"], clear_of(s)) for s in L["surfaces"].values()] + [(m, clear_of(None)) for m in L["monitors"]]
    memo = {}
    def free(c):
        if c not in memo:
            x, y = room["x0"] + (c[0] + 0.5) * cell, room["y0"] + (c[1] + 0.5) * cell
            memo[c] = all(_dist2d_point_box(x, y, b) >= r for b, r in obstacles)
        return memo[c]
    si, sj = int((start[0] - room["x0"]) // cell), int((start[1] - room["y0"]) // cell)
    seen, stack = set(), [(si, sj)]
    if not free((si, sj)):
        near = sorted(((si + a, sj + b) for a in range(-12, 13) for b in range(-12, 13)
                       if 0 <= si + a < nx and 0 <= sj + b < ny and free((si + a, sj + b))), key=lambda c: (c[0] - si) ** 2 + (c[1] - sj) ** 2)
        stack = near[:1]
    while stack:
        c = stack.pop()
        if c in seen:
            continue
        seen.add(c)
        for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (c[0] + d[0], c[1] + d[1])
            if 0 <= n[0] < nx and 0 <= n[1] < ny and n not in seen and free(n):
                stack.append(n)
    return seen, nx, ny


def chair_floor(L, rules, cell=5.0):
    """Where the chair's swivel can go: rolled from the home position, keeping the approach distance from each surface's front
    (closer to a desk the knees fit under). Monitors on floor stands count as furniture."""
    sec = rules["secondary_zone"]
    clear = lambda s: sec["approach_no_knee_space"] if s is None else (sec["approach_knee_space"] if s["knee_space"] else sec["approach_no_knee_space"])
    seen, _, _ = _flood(L, (0, 0), clear, cell)
    return seen, cell


def walkway(L, rules, cell=5.0):
    """Grid search: can a walker (a disc as wide as the walkway) get from the chair to a wall? Returns (ok, entry spans)."""
    room = L["room"]
    rad = rules["walkway"]["width"] / 2
    seen, nx, ny = _flood(L, (0, 0), lambda s: rad, cell)
    edge = [(i, j) for i, j in seen if i in (0, nx - 1) or j in (0, ny - 1)]
    spans = {}
    for i, j in edge:
        x, y = room["x0"] + (i + 0.5) * cell, room["y0"] + (j + 0.5) * cell
        if j == 0:
            spans.setdefault("back wall", []).append(x)
        if j == ny - 1:
            spans.setdefault("front wall", []).append(x)
        if i == 0:
            spans.setdefault("left wall", []).append(y)
        if i == nx - 1:
            spans.setdefault("right wall", []).append(y)
    doors = [{"wall": w, "from": round(min(v) - cell / 2, 1), "to": round(max(v) + cell / 2, 1)} for w, v in sorted(spans.items())]
    return bool(edge), doors


# ---------------------------------------------------------------- CLI + mutation tests

def run(variants=None, mutate=None):
    import plan_layout as pl
    specs, inv, lay = pl.item_specs()
    conns = pl.load_yaml("connections.yaml")
    body, rules, _ = pl.body_and_rules()
    if mutate:
        specs, lay, rules = mutate(copy.deepcopy(specs), copy.deepcopy(lay), copy.deepcopy(rules))
    out = {}
    for vid, v in lay["variants"].items():
        if variants and vid not in variants:
            continue
        out[vid] = pl.plan_variant(vid, v, specs, inv, conns, body, rules)
    return out


def _move(lay, item, surface):
    for v in lay["variants"].values():
        for s in v["surfaces"].values():
            s["items"] = [x for x in s["items"] if x[0] != item]
        v["surfaces"][surface]["items"].append([item, 0, 2])
    return lay


TARGET = "l-desk"      # the variant the planted defects go into (the default layout)


def _surf(lay, sid):
    return lay["variants"][TARGET]["surfaces"][sid]


MUTATIONS = [
    ("an item placed twice", "placed",
     lambda s, l, r: (s, (_surf(l, "left-shelf")["items"].append(["behringer-rd-9", 0, 2]), l)[1], r)),
    ("an item left out", "placed",
     lambda s, l, r: (s, (_surf(l, "main-desk").__setitem__(
         "items", [x for x in _surf(l, "main-desk")["items"] if x[0] != "donner-b1"]), l)[1], r)),
    ("a 10.3 kg keyboard (Proteus MPS) mounted at 110 cm", "heavy",
     lambda s, l, r: (s, (_surf(l, "wall-keys")["tiers"].__setitem__(0, {"z": 110, "depth": 34}), l)[1], r)),
    ("two surfaces overlapping", "collision",
     lambda s, l, r: (s, (_surf(l, "side-desk").__setitem__("inner", 20), l)[1], r)),
    ("the side desk pushed out of reach", "reach",
     lambda s, l, r: (s, (_surf(l, "side-desk").__setitem__("inner", 110), l)[1], r)),
    ("an item deeper than its tier", "depth",
     lambda s, l, r: ((s["akai-timbre-wolf"].__setitem__("d", 60), s)[1], l, r)),
    ("one synth too many on the main desk", "overflow",
     lambda s, l, r: (s, (_surf(l, "main-desk")["items"].append(["akai-apc20", 0, 2]), l)[1], r)),
    ("a cable longer than any stock length", "cables",
     lambda s, l, r: (s, l, (r["cables"].__setitem__("stock_m", [0.3]), r)[1])),
    ("an amp platform pulled into the turning circle", "turn_circle",
     lambda s, l, r: (s, (_surf(l, "amps-right").__setitem__("inner", 40), l)[1], r)),
    ("a shelf raised above the eyes", "hand_band",
     lambda s, l, r: (s, (_surf(l, "left-shelf")["tiers"].__setitem__(1, {"z": 120, "depth": 24}), l)[1], r)),
    ("the door gap closed by sliding an amp into it", "walkway",
     lambda s, l, r: (s, (_surf(l, "amps-right").__setitem__("start", 60), l)[1], r)),
]


def selftest():
    base = run([TARGET])[TARGET]
    base_rules = {c["rule"] for c in base["checks"] if c["level"] == "error"}
    failed = 0
    for name, rule, fn in MUTATIONS:
        try:
            got = run([TARGET], fn)[TARGET]
            hit = any(c["rule"] == rule and c["level"] == "error" for c in got["checks"])
        except Exception as e:                             # a crash is not a catch
            hit, got = False, {"checks": [{"rule": "crash", "message": repr(e)}]}
        if rule in base_rules:
            print(f"  ?  {name}: rule '{rule}' already fails on the unmutated layout, so this test proves nothing")
            failed += 1
        elif hit:
            print(f"  ok {name}: caught by '{rule}'")
        else:
            print(f"  MISSED {name}: expected '{rule}', got {sorted({c['rule'] for c in got['checks']})}")
            failed += 1
    print(f"selftest: {len(MUTATIONS) - failed}/{len(MUTATIONS)} planted defects caught")
    sys.exit(1 if failed else 0)


def main():
    if "--selftest" in sys.argv:
        selftest()
    res = run([a for a in sys.argv[1:] if not a.startswith("-")] or None)
    bad = 0
    for vid, L in res.items():
        errs = [c for c in L["checks"] if c["level"] == "error"]
        warns = [c for c in L["checks"] if c["level"] == "warning"]
        print(f"== {vid}: {len(errs)} errors, {len(warns)} warnings; room {L['room']['width']:.0f} x {L['room']['depth']:.0f} cm")
        for c in errs:
            print(f"  x [{c['rule']}] {c['message']}" if c["item"] is None or c["item"] in c["message"] else f"  x [{c['rule']}] {c['item']}: {c['message']}")
        for c in warns:
            print(f"  - [{c['rule']}] {c['item']}")
        print("  entry: " + ("; ".join(f"{d['wall']} {d['from']:.0f}..{d['to']:.0f}" for d in L.get("entry", [])) or "none"))
        bad += len(errs)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
