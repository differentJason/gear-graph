#!/usr/bin/env python3
"""One printable page for the patchbay: label strips to cut out, patch recipes, first-day steps and the live rig.

    .venv/bin/python tools/patch_guide.py out.html

The strips come from data/layout.json (tools/plan_layout.py). The recipes name columns by looking up their labels, so
moving a loop in layout.yaml moves it here too.
"""
import json
import sys
from html import escape
from pathlib import Path

import plan_layout
from layout_sheet import jack

ROOT = Path(__file__).resolve().parent.parent
CSS = """
@page{size:letter landscape;margin:8mm}
*{box-sizing:border-box}body{margin:0 auto;padding:12px;max-width:263mm;font:14px/1.38 Barlow,Arial,sans-serif;color:#14201f;background:#fff;-webkit-print-color-adjust:exact;print-color-adjust:exact}
h1{font-size:23px;margin:0}h2{font-size:17px;margin:0 0 3px}p{margin:0 0 5px}.lead{margin:1px 0 7px}
.strip{border-collapse:collapse;table-layout:fixed;width:100%;margin-bottom:6px}.strip td{border:1px solid #14201f;text-align:center;height:40px;padding:1px;font-size:11.5px;line-height:1.1;font-weight:600}
.strip th{width:13mm;text-align:left;font-size:10.5px}.strip .n td{height:16px;background:#0c4f4d;color:#fff}.strip .thru{background:#e9eeec}.strip .loop{background:#ffe1d6}
.cols{display:grid;grid-template-columns:1.12fr 1fr 1fr;gap:16px;margin-top:8px}.cols>div>*+h2{margin-top:9px}
ol,ul{margin:0;padding-left:16px}li{margin-bottom:3px}.p{font-weight:700;white-space:nowrap}
.chain{border:1px solid #14201f;padding:5px 7px;margin:3px 0 5px;font-weight:600}
@media print{body{padding:0;max-width:none}}
"""


def main():
    data = json.loads((ROOT / "data" / "layout.json").read_text())
    if data["inputs_sha256"] != plan_layout.inputs_digest():
        raise SystemExit("data/layout.json is STALE. Run: .venv/bin/python tools/plan_layout.py")
    L = data["variants"][data["default_variant"]]
    items = {p["id"]: p for p in L["items"]}
    cols = L["patchbay"]["columns"]
    if len(cols) != 24 or not all(c.get("mode") for c in cols):
        raise SystemExit("this page needs a layout with a full 24-column patchbay_columns list")

    def at(side, words):
        hits = [c["col"] for c in cols if jack(c, side, items) == words]
        if len(hits) != 1:
            raise SystemExit(f"{len(hits)} columns have {words!r} on the {side}")
        return f'<span class="p">{hits[0]} {side}</span>'

    def strip(part):
        def row(side):
            cells = ""
            for c in part:
                t = jack(c, side, items)
                loop = t.split(" ")[0] in ("DIRT", "ECHO", "MOD")
                cells += f'<td class="{"loop" if loop else "thru" if c["mode"] == "thru" else ""}">{escape(t.replace("UMC1820", "UMC").replace("Reel-to-reel case", "Eurorack"))}</td>'
            return cells
        nums = "".join(f"<td>{c['col']}</td>" for c in part)
        return f'<table class="strip"><tr><th>OUT<br>top</th>{row("top")}</tr><tr class="n"><th></th>{nums}</tr><tr><th>IN<br>bottom</th>{row("bottom")}</tr></table>'

    a4, umc_a4 = at("top", "Analog Four L"), at("bottom", "UMC1820 input 3")
    e_in, e_out, b1 = at("bottom", "ECHO in"), at("top", "ECHO out"), at("bottom", "UMC1820 input 2")
    half = [c["col"] for c in cols if c["mode"] == "half-normal"]
    thru = [c["col"] for c in cols if c["mode"] == "thru"]
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Patchbay guide</title><meta name="viewport" content="width=device-width,initial-scale=1">
<style>{CSS}</style></head><body>
<h1>Patchbay guide: PX3000</h1>
<p class="lead">Top row = sound coming out. Bottom row = sound going in. Patch from top to bottom. No cables in front = a normal session. Orange = pedal loops. Grey = never joined on its own.</p>
{strip(cols[:12])}{strip(cols[12:])}
<div class="cols">
<div><h2>Patches</h2><ul>
<li><b>Echo on the Analog Four (left side):</b> {a4} to {e_in}, then {e_out} to {umc_a4}. The second cable replaces the dry sound.</li>
<li><b>Dry plus echo:</b> same first cable, then {e_out} to {b1}. This takes the B1's input. Pedals fully wet.</li>
<li><b>Dirt on the B1:</b> {at("top", "Donner B1")} to {at("bottom", "DIRT in")}, then {at("top", "DIRT out")} to {b1}.</li>
<li><b>Pedal on a Logic track:</b> no cable in; the interface's line outs already feed the loops. Patch the loop's output to a free input and use Logic's I/O plug-in. Never send the return track back to the same loop.</li>
</ul><h2>What's in each loop</h2><ul>
<li><b>DIRT</b> (mono): Rat, then 10-band EQ</li><li><b>ECHO</b> (mono): Echolation, then Levitate</li><li><b>MOD</b> (stereo): Mod Rex. Tap the tempo, or give it MIDI clock.</li></ul></div>
<div><h2>First day</h2><ol>
<li>Before racking it, set the switches: columns {half[0]}-{half[-1]} half-normal, {thru[0]}-{thru[-1]} thru.</li>
<li>Test column 1. Sound passes with nothing in front, carries on with a plug in the top jack, and stops with one in the bottom jack. If not, check the PX3000 manual.</li>
<li>Wire columns 1-8. Check a normal session.</li>
<li>Wire only the ECHO loop. Leave the rest for another day.</li></ol>
<h2>Levels</h2><p>Synths can be much hotter than a guitar. Start with the synth or send low, raise it until the pedal sounds right, then make up gain at the interface. Use TS cables for pedals.</p></div>
<div><h2>Live: two boxes and an echo</h2>
<div class="chain">A4 track 4 out → Echolation → (Levitate) → Digitakt input L<br>Digitakt main L/R → A4 audio in L/R<br>A4 main L/R → PA<br>Digitakt MIDI OUT → A4 MIDI IN</div><ul>
<li>Pedals fully wet.</li><li>Digitakt: sampling MON = NO, INT TO MAIN = ON, raise IN L on the EXTERNAL MIXER page.</li>
<li>After loading a project, play one Digitakt audio track to wake the input effects.</li><li>A4: FX track, EXT IN page, volume up, panned hard left and right.</li></ul>
<h2>First try</h2><p>Only the main 16 bars of one finished song. Play it for 5 minutes with mutes and echo throws.</p></div>
</div></body></html>"""
    Path(sys.argv[1]).write_text(html)
    print(f"wrote {sys.argv[1]}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main()
