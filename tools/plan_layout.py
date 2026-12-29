#!/usr/bin/env python3
"""Plan the permanent studio layout: pack every item onto its furniture, place the monitors, size the patchbay,
the MIDI fan-out and the power strips, estimate every cable run, and compute how much room the layout needs.

    .venv/bin/python tools/plan_layout.py [variant ...]      # default: every variant in layout.yaml

Inputs : layout.yaml (where things go), physical.yaml (sizes, weights), layout_rules.yaml (body + rules),
         inventory.yaml (names), connections.yaml (recorded cables, Eurorack placements).
Output : data/layout.json  (one entry per variant, plus the validator's findings for each; see validate_layout.py)

Nothing here decides WHERE an item goes (layout.yaml does). This only turns those choices into coordinates and
consequences, so a change of gear or furniture is a data edit, and the room size follows.
"""
import hashlib
import json
import math
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate_layout  # noqa: E402  (same folder)

DEPTH_AXIS = {"front": (0, 1), "back": (0, -1), "right": (1, 0), "left": (-1, 0)}


INPUTS = ["layout.yaml", "physical.yaml", "layout_rules.yaml", "inventory.yaml", "connections.yaml"]


def inputs_digest():
    """Digest of every input file, so the site build can refuse a layout.json that is older than its data."""
    h = hashlib.sha256()
    for name in INPUTS:
        h.update(name.encode() + b"\0" + (ROOT / name).read_bytes())
    return h.hexdigest()


def load_yaml(name):
    return yaml.safe_load((ROOT / name).read_text())


def body_and_rules():
    r = load_yaml("layout_rules.yaml")
    body = {k: v["value"] for k, v in r["body"].items()}
    return body, r["rules"], r["body"]


def item_specs():
    """Every placeable thing: inventory items with physical.yaml sizes, plus the planned items in layout.yaml."""
    phys = load_yaml("physical.yaml")
    inv = {i["id"]: i for i in load_yaml("inventory.yaml")["items"]}
    lay = load_yaml("layout.yaml")
    specs = {}
    for iid, p in phys["items"].items():
        specs[iid] = dict(p, id=iid, name=inv.get(iid, {}).get("name", iid), planned=False)
    for iid, p in lay.get("planned", {}).items():
        specs[iid] = dict(p, id=iid, planned=True)
    return specs, inv, lay


def to_world(side, inner, x_or_y_start, length, u, v):
    """(u along the surface, v behind its front edge) -> world (x, y)."""
    if side == "front":
        return x_or_y_start + u, inner + v
    if side == "back":
        return x_or_y_start - u, -(inner + v)
    if side == "right":
        return inner + v, x_or_y_start - u
    return -(inner + v), x_or_y_start - u            # left


def box(side, inner, start, length, u0, u1, v0, v1, z0, z1):
    xa, ya = to_world(side, inner, start, length, u0, v0)
    xb, yb = to_world(side, inner, start, length, u1, v1)
    return {"x0": round(min(xa, xb), 2), "x1": round(max(xa, xb), 2), "y0": round(min(ya, yb), 2), "y1": round(max(ya, yb), 2),
            "z0": round(z0, 2), "z1": round(z1, 2)}


def pack_surface(sid, s, specs, rules):
    gap, margin = rules["item_gap"]["value"], rules["end_margin"]["value"]
    tiers = []
    v = 0.0
    for t in s["tiers"]:
        off = t.get("offset", v)
        tiers.append({"z": t["z"], "depth": t["depth"], "offset": off, "align": t.get("align", "start")})
        v = max(v, off + t["depth"])
    total_depth = v
    rows = {i: [] for i in range(len(tiers))}
    for iid, ti, prio in s["items"]:
        rows[ti].append((iid, prio))               # ["gap", tier, cm] reserves empty space (e.g. where a monitor stands)
    width = lambda iid, prio: prio if iid == "gap" else specs[iid]["w"]
    lengths = {}
    for ti, row in rows.items():
        w = sum(width(i, p) for i, p in row) + gap * max(len(row) - 1, 0)
        lengths[ti] = w + 2 * margin if row else 0
    length = s.get("length") or max([30.0] + list(lengths.values()))      # a fixed length is real furniture: rule `overflow` checks the fit
    side, inner = s["side"], s["inner"]
    start = s["start"]
    if start == "center":
        start = -length / 2 if side == "front" else length / 2
    placed = []
    for ti, row in rows.items():
        t = tiers[ti]
        cursor = margin + ((length - lengths[ti]) / 2 if t["align"] == "center" else 0)
        for iid, prio in row:
            if iid == "gap":
                cursor += prio + gap
                continue
            sp = specs[iid]
            b = box(side, inner, start, length, cursor, cursor + sp["w"], t["offset"], t["offset"] + sp["d"], t["z"], t["z"] + sp["h"])
            placed.append({"id": iid, "surface": sid, "station": s.get("station", "home"), "tier": ti, "priority": prio, "u0": round(cursor, 2), "u1": round(cursor + sp["w"], 2),
                           "v0": t["offset"], "v1": round(t["offset"] + sp["d"], 2), **b})
            cursor += sp["w"] + gap
    foot = box(side, inner, start, length, 0, length, 0, total_depth, 0, max(t["z"] for t in tiers))
    vols = []                                          # the furniture's own solid parts, for collision checks
    for t in tiers:
        if t["z"] <= 0:
            continue                                   # items straight on the floor: no furniture of its own
        z0 = t["z"] - 3 if s.get("knee_space") or t["z"] - 3 >= 50 else 0      # a desk top or high shelf is a 3 cm slab with legs
        z0 = max(z0, 0)
        vols.append(box(side, inner, start, length, 0, length, t["offset"], t["offset"] + t["depth"], z0, t["z"]))
    return {"id": sid, "side": side, "inner": inner, "start": round(start, 2), "length": round(length, 1), "depth": total_depth,
            "kind": s["kind"], "fixed_length": bool(s.get("length")), "knee_space": bool(s.get("knee_space")), "station": s.get("station", "home"), "tiers": tiers, "footprint": foot, "volumes": vols,
            "tier_lengths": {str(k): round(v, 1) for k, v in lengths.items()}}, placed


def monitors(body, rules):
    m = rules["monitors"]
    head_y = body["shoulder_offset"] * 0                   # listener's head is over the swivel at home
    out = []
    for sign, side in ((-1, "L"), (1, "R")):
        cx = sign * m["distance"] * math.sin(math.radians(m["angle_deg"]))
        cy = head_y + m["distance"] * math.cos(math.radians(m["angle_deg"]))
        out.append({"id": f"yamaha-hs4-{side}", "cx": round(cx, 1), "cy": round(cy, 1)})
    return out


def cable_runs(items_by_id, surfaces, links, rules):
    c = rules["cables"]
    out = []
    for ln in links:
        a, b = items_by_id.get(ln["from"]), items_by_id.get(ln["to"])
        if not a or not b:
            continue
        pa, pb = rear_point(a, surfaces), rear_point(b, surfaces)
        if a["surface"] == b["surface"]:
            raw = abs(pa[0] - pb[0]) + abs(pa[1] - pb[1]) + abs(pa[2] - pb[2])
        else:                                          # down to the cable tray, along it, back up
            raw = abs(pa[2] - c["tray_z"]) + abs(pb[2] - c["tray_z"]) + abs(pa[0] - pb[0]) + abs(pa[1] - pb[1])
        need = raw * c["slack"] + c["service_cm"]
        stock = next((s for s in c["stock_m"] if s * 100 >= need), None)
        out.append({**ln, "estimate_cm": round(need), "stock_m": stock})
    return out


def rear_point(it, surfaces):
    """Middle of the item's back panel, where its cables come out."""
    s = surfaces[it["surface"]]
    dx, dy = DEPTH_AXIS[s["side"]]
    cx, cy = (it["x0"] + it["x1"]) / 2, (it["y0"] + it["y1"]) / 2
    halfd = (it["v1"] - it["v0"]) / 2
    return cx + dx * halfd, cy + dy * halfd, (it["z0"] + it["z1"]) / 2


def patchbay_sheet(specs, placed_ids, conns, setup="main-studio", with_404=True, via_mixer=(), extra=None):
    """Columns 1-8 normalled to the UMC1820 inputs as the owner's default (connections.yaml), 9-12 to the UMC404HD
    (a proposal, when it shares the rack), then every other source on its own top-row jack. Gear in `via_mixer` reaches the
    patchbay through the keys mixer, so it has no jack of its own.
    `extra` (a variant's patchbay_columns) replaces everything after column 8 with columns chosen by hand."""
    module_case = {p["module"]: p["case"] for p in conns.get("placements", [])}
    default = {}                                       # input number -> (source id, channel label)
    for ln in conns["links"]:
        if ln.get("setup") == setup and ln["medium"] == "audio" and ln["to"] == "behringer-umc1820":
            nums = [int(n) for n in ln.get("to_port", "").replace("Input", "").split("/") if n.strip().isdigit()]
            labels = ["L", "R"] if len(nums) == 2 else ["out"]
            for n, lab in zip(nums, labels):
                default[n] = (module_case.get(ln["from"], ln["from"]), lab, ln["status"])
    sources = []
    for iid in placed_ids:
        n = 0 if iid in via_mixer else specs[iid].get("audio_outs", 0) or 0
        labels = ["L", "R"] if n == 2 else ["out"] if n == 1 else []
        sources += [(iid, lab) for lab in labels]
    if any(v[0] == "custom-reel-case" for v in default.values()):
        sources = [s for s in sources if s[0] != "custom-reel-case"] + [("custom-reel-case", "L"), ("custom-reel-case", "R")]
    proposal_404 = {1: ("behringer-gdi21", "out"), 2: ("tc-electronic-combo-deluxe-65", "out"), 3: ("emu-proteus-mps", "L"), 4: ("emu-proteus-mps", "R")}
    cols, used = [], set()
    for n in range(1, 9):
        src = default.get(n)
        key = (src[0], src[1]) if src else None
        cols.append({"col": n, "top": key, "bottom": f"UMC1820 in {n}", "normal": ("owner default" if src[2] == "confirmed" else "proposal") if src else "open (owner: input 2 is open)"})
        if key:
            used.add(key)
    if extra is not None:
        return fixed_columns(cols, extra, specs)
    for n in range(1, 5) if with_404 else ():
        key = proposal_404[n] if proposal_404[n] in sources else None
        cols.append({"col": 8 + n, "top": key, "bottom": f"UMC404HD in {n}", "normal": "proposal" if key else "open"})
        if key:
            used.add(key)
    for s in sources:
        if s not in used:
            cols.append({"col": len(cols) + 1, "top": s, "bottom": None, "normal": "none: patch to any bottom jack"})
            used.add(s)
    per_bay = 24
    bays = math.ceil(len(cols) / per_bay)
    return {"columns": cols, "source_channels": len(sources), "bays_needed": bays, "columns_per_bay": per_bay,
            "spare_columns": bays * per_bay - len(cols)}


def fixed_columns(cols, extra, specs, per_bay=24):
    """The interface columns plus a variant's own patchbay_columns, checked: known items, no column used twice."""
    for c in cols:
        c["mode"] = "half-normal"
    for e in extra:
        for side in ("top", "bottom"):
            if e.get(side) and e[side][0] not in specs:
                raise SystemExit(f"patchbay column {e['col']}: {side} {e[side][0]!r} is not a known item")
        if e.get("mode") not in ("normal", "half-normal", "thru"):
            raise SystemExit(f"patchbay column {e['col']}: mode {e.get('mode')!r}")
        b = e.get("bottom")
        cols.append({"col": e["col"], "top": tuple(e["top"]) if e.get("top") else None,
                     "bottom": e.get("bottom_label") or (f"{specs[b[0]]['name']} {b[1]}" if b else None),
                     "normal": "proposal" if e["mode"] != "thru" else "none: patch by hand", "mode": e["mode"],
                     "top_label": e.get("top_label"), "bottom_label": e.get("bottom_label"), "bottom_item": b})
    nums = [c["col"] for c in cols]
    if nums != sorted(set(nums)):
        raise SystemExit(f"patchbay columns are repeated or out of order: {nums}")
    bays = math.ceil(nums[-1] / per_bay)
    sources = [c for c in cols if c["top"] and c["top"][0] != "behringer-umc1820"]
    return {"columns": cols, "source_channels": len(sources), "bays_needed": bays, "columns_per_bay": per_bay,
            "spare_columns": bays * per_bay - len(cols)}


def bay_links(columns, by_id):
    """One entry per item and direction for the cables behind a hand-chosen bay. Units in the same rack are left out."""
    n = {}
    for c in columns:
        for item, key in ((c["top"], lambda i: (i, "patchbay-1")), (c.get("bottom_item"), lambda i: ("patchbay-1", i))):
            if item and item[0] in by_id and by_id[item[0]].get("held_by") is None:
                n[key(item[0])] = n.get(key(item[0]), 0) + 1
    return [{"from": a, "to": b, "medium": "audio", "recorded": False, "channels": k} for (a, b), k in n.items()]


def midi_plan(specs, placed_ids, conns):
    needs = [i for i in placed_ids if specs[i].get("midi_in")]
    fed_elsewhere = {ln["to"] for ln in conns["links"] if ln["medium"] == "midi" and ln.get("setup") == "main-studio"
                     and ln["from"] != "midi-thru5"}
    on_thru = [i for i in needs if i not in fed_elsewhere]
    outs_needed = len(on_thru) + 1                     # + the UMC1820 MIDI IN (Logic hears the gear), per connections.yaml
    have = 5
    return {"midi_in_devices": needs, "fed_by_chain": sorted(set(needs) & fed_elsewhere), "need_thru_outputs": outs_needed,
            "thru5_outputs": have, "shortfall": max(outs_needed - have, 0),
            "extra_1x5_boxes": math.ceil(max(outs_needed - have + 1, 0) / 4) if outs_needed > have else 0,
            "note": "Each extra 1-in/5-out box fed from a Thru5 output adds 4 outputs. A multi-port USB MIDI interface is the other option."}


def power_plan(specs, placed, held):
    by_surface = {}
    for p in placed:
        sp = specs[p["id"]]
        if sp["form"] in ("instrument",) or p["id"] in ("patchbay-1", "patchbay-2", "qwerty", "headphone-hook", "desktop-rack", "desk-rack-4u"):
            continue
        by_surface.setdefault(p["surface"], []).append(p["id"])
    for h, parent in held.items():                     # rack-mounted gear needs power too; patchbays do not
        if not h.startswith("patchbay"):
            by_surface.setdefault(next(p["surface"] for p in placed if p["id"] == parent), []).append(h)
    out = []
    for sid, ids in by_surface.items():
        pedals = [i for i in ids if specs[i]["form"] == "pedal" and specs[i]["operated"] == "feet" and i != "behringer-fcb1010"]
        mains = [i for i in ids if i not in pedals]
        outlets = len(mains) + (1 if pedals else 0)
        out.append({"surface": sid, "devices": mains, "pedals_on_one_supply": pedals, "outlets": outlets, "strip_outlets": outlets + 2})
    # the HS4 pair: the left speaker carries the amplifier and the mains inlet (one outlet for the pair)
    out.append({"surface": "monitors (HS4 pair)", "devices": ["yamaha-hs4"], "pedals_on_one_supply": [], "outlets": 1, "strip_outlets": 1})
    return out


def plan_variant(vid, v, specs, inv, conns, body, rules):
    surfaces, placed = {}, []
    for sid, s in v["surfaces"].items():
        surf, items = pack_surface(sid, s, specs, rules)
        surfaces[sid] = surf
        placed += items
    # gear held inside another item (patchbays in the rack, the UMC1820 in the rack) share its position
    held = {}
    by_id = {p["id"]: p for p in placed}
    for iid, sp in specs.items():
        if iid in by_id:                               # two racks can hold the same unit in different variants
            for h in sp.get("holds", []):
                held[h] = iid
    for h, parent in held.items():
        if parent in by_id and h not in by_id:
            by_id[h] = dict(by_id[parent], id=h, held_by=parent)
    mons = monitors(body, rules)
    hs = specs["yamaha-hs4"]
    m = rules["monitors"]
    for mo in mons:
        z0 = body["ear_z"] - m["tweeter_frac"] * hs["h"]
        mo.update({"x0": mo["cx"] - hs["w"] / 2, "x1": mo["cx"] + hs["w"] / 2, "y0": mo["cy"] - hs["d"] / 2, "y1": mo["cy"] + hs["d"] / 2,
                   "z1": round(z0 + hs["h"], 1), "speaker_z0": round(z0, 1)})
        base = 0.0                                     # the top of whatever furniture is under the speaker: pads or a stand fill the gap
        for s in surfaces.values():
            for vb in s["volumes"]:
                if vb["x0"] <= mo["cx"] <= vb["x1"] and vb["y0"] <= mo["cy"] <= vb["y1"] and vb["z1"] <= z0:
                    base = max(base, vb["z1"])
        mo.update({"z0": round(base, 1), "stand_cm": round(z0 - base, 1),
                   "mount": "floor stand" if base == 0 else f"riser/pads {z0 - base:.0f} cm on the desk"})
    # every recorded cable whose two ends are both in the room, plus one audio cable per source into the patchbay
    module_case = {p["module"]: p["case"] for p in conns.get("placements", [])}
    setup = v.get("setup", "main-studio")
    via_mixer = {ln["from"] for ln in conns["links"] if ln.get("setup") == setup and ln["medium"] == "audio"
                 and ln["to"] == "line-mixer-4ch" and ln["from"] in by_id} if "setup" in v else set()
    links = []
    for ln in conns["links"]:
        # MIDI and clock are recorded once, in main-studio. A variant that names its setup takes USB from that setup, and only
        # the interface's own USB cable from the UMC404HD rig (its MIDI cables replace the Thru5 ones, they are not extra).
        if "setup" in v:
            keep = (ln.get("setup") == "main-studio" and ln["medium"] != "usb") or ln.get("setup") == setup \
                or (ln.get("setup") == "umc404hd-rig" and ln["medium"] == "usb")
        else:
            keep = ln.get("setup") in ("main-studio", "umc404hd-rig")
        if not keep or ln["medium"] == "audio":
            continue
        a, b = module_case.get(ln["from"], ln["from"]), module_case.get(ln["to"], ln["to"])
        if a in by_id and b in by_id and a != b:
            links.append({"from": a, "to": b, "medium": ln["medium"], "recorded": ln["status"] == "confirmed"})
    placed_ids = [p["id"] for p in placed]
    bay = patchbay_sheet(specs, placed_ids, conns, setup, held.get("behringer-umc404hd") is not None, via_mixer, v.get("patchbay_columns"))
    own_columns = "patchbay_columns" in v
    for iid in list(by_id):
        if own_columns and iid not in via_mixer:       # bay_links covers these
            continue
        if (specs.get(iid, {}).get("audio_outs") or 0) > 0 and iid in by_id:
            links.append({"from": iid, "to": "line-mixer-4ch" if iid in via_mixer else "patchbay-1", "medium": "audio", "recorded": iid in via_mixer,
                          "channels": specs[iid]["audio_outs"]})
    if own_columns:
        links += bay_links(bay["columns"], by_id)
    else:
        links.append({"from": "custom-reel-case", "to": "patchbay-1", "medium": "audio", "recorded": False, "channels": 2})
    runs = cable_runs(by_id, surfaces, links, rules)
    xs = [s["footprint"]["x0"] for s in surfaces.values()] + [mo["x0"] for mo in mons]
    xe = [s["footprint"]["x1"] for s in surfaces.values()] + [mo["x1"] for mo in mons]
    ys = [s["footprint"]["y0"] for s in surfaces.values()] + [mo["y0"] for mo in mons]
    ye = [s["footprint"]["y1"] for s in surfaces.values()] + [mo["y1"] for mo in mons]
    wg = rules["wall_gap"]["value"]
    room = {"x0": round(min(xs) - wg, 1), "x1": round(max(xe) + wg, 1), "y0": round(min(ys) - wg, 1), "y1": round(max(ye) + wg, 1)}
    room["width"], room["depth"] = round(room["x1"] - room["x0"], 1), round(room["y1"] - room["y0"], 1)
    room["area_m2"] = round(room["width"] * room["depth"] / 10000, 2)
    items_out = []
    for p in placed:
        sp = specs[p["id"]]
        items_out.append({**p, "name": sp.get("name", p["id"]), "form": sp["form"], "operated": sp["operated"], "kg": sp.get("kg"),
                          "status": sp["status"], "planned": sp["planned"]})
    layout = {"id": vid, "name": v["name"], "stations": v.get("stations", {"home": [0, 0]}), "description": v.get("description", ""), "surfaces": surfaces, "items": items_out,
              "held": held, "monitors": mons, "room": room, "cables": runs,
              "patchbay": bay, "midi": midi_plan(specs, placed_ids, conns),
              "power": power_plan(specs, placed, held)}
    layout["checks"] = validate_layout.validate(layout, specs, body, rules, inv)
    return layout


def fit(room, w_cm, d_cm):
    """Does the layout fit a w x d room in either orientation?"""
    a = room["width"] <= w_cm and room["depth"] <= d_cm
    b = room["width"] <= d_cm and room["depth"] <= w_cm
    return a or b


def main():
    specs, inv, lay = item_specs()
    conns = load_yaml("connections.yaml")
    body, rules, body_meta = body_and_rules()
    wanted = set(sys.argv[1:])
    out = {"inputs_sha256": inputs_digest(), "default_variant": lay["default_variant"], "body": body_meta,
           "rules": rules, "variants": {}}
    for vid, v in lay["variants"].items():
        if wanted and vid not in wanted:
            continue
        L = plan_variant(vid, v, specs, inv, conns, body, rules)
        L["room"]["fits_10x11ft"] = fit(L["room"], 304.8, 335.3)
        out["variants"][vid] = L
        r = L["room"]
        errs = [c for c in L["checks"] if c["level"] == "error"]
        warns = [c for c in L["checks"] if c["level"] == "warning"]
        print(f"{vid}: room {r['width']:.0f} x {r['depth']:.0f} cm ({r['width'] / 30.48:.1f} x {r['depth'] / 30.48:.1f} ft, {r['area_m2']} m2), "
              f"fits 10x11 ft: {r['fits_10x11ft']}; {len(L['items'])} items; {len(errs)} errors, {len(warns)} warnings")
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data" / "layout.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print("wrote data/layout.json")


if __name__ == "__main__":
    main()
