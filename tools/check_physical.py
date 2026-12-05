#!/usr/bin/env python3
"""Check physical.yaml: every number must come back out of the line it claims to be quoted from.

    .venv/bin/python tools/check_physical.py            # checks; prints the "measure these" list
    .venv/bin/python tools/check_physical.py --strict   # also fails on allowances (use once everything is measured)

Checks, per item:
  1. schema: known form/operated/status, positive sizes, the fields each status needs (quote for manual/web, url for web).
  2. re-parse: the numbers in `quote` (converted from mm/cm/inches) must equal {w, d, h}, and `quote_kg` must give `kg`.
     This catches transcription slips (a swapped digit, a wrong unit) without trusting the person who typed them.
  3. provenance (status manual): the quote must be found in the text of that device's manual PDF(s). The manuals are
     git-ignored, so on a machine without them this check is reported as skipped, not passed.
  4. the item ids exist in inventory.yaml, and every in-scope hardware item has an entry (or is listed in no_footprint).
Exit status 1 on any error.
"""
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
FORMS = {"desktop", "keyboard", "rack", "pedal", "amp", "instrument", "case", "computer", "speaker"}
OPERATED = {"hands", "feet", "none"}
STATUS = {"manual", "web", "owner-measured", "allowance"}
# Inventory categories that have no physical footprint to plan (software) or live inside a case (modules, the supply).
NOT_PLACED = {"software", "eurorack-module", "eurorack-power", "headphones"}
TOL_CM, TOL_KG = 0.1, 0.06            # 1 mm: inch figures rounded by the maker (2.0 in = 5.08 cm, printed as 5.0 cm)


def norm(s):
    """Whitespace- and quote-insensitive form used to find a quote in PDF text."""
    s = s.replace("”", '"').replace("“", '"').replace("’", "'").replace(" ", " ")
    return re.sub(r"\s+", " ", s).strip().lower()


def numbers(text):
    """Numbers in reading order; mixed fractions ('3 9/10') count as one number."""
    out = []
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s+(\d+)/(\d+)|(\d+(?:\.\d+)?)", text):
        out.append(float(m.group(1)) + float(Fraction(int(m.group(2)), int(m.group(3)))) if m.group(2) else float(m.group(4)))
    return out


def dims_from_quote(q, unit=None):
    """Return the quote's dimensions in cm. Parenthesised alternatives (the other unit system, axis labels) are dropped."""
    q = re.sub(r"\([^)]*\)", " ", q)
    low = q.lower()
    if unit is None:
        unit = "mm" if re.search(r"\d\s*mm", low) else "cm" if re.search(r"\d\s*cm", low) else \
               "in" if re.search(r'\d\s*("|in\b|in\.|inch)', low) else None
    if unit is None:
        raise ValueError("no unit in the quote (add quote_unit)")
    if unit == "cm" and "inches" in low:                 # "5.0 inches (12.7 cm)": the cm figures were in brackets
        raise ValueError("ambiguous quote")
    factor = {"mm": 0.1, "cm": 1.0, "in": 2.54}[unit]
    return [round(n * factor, 3) for n in numbers(q)]


def kg_from_quote(q):
    low = q.lower()
    n = numbers(low)
    if not n:
        raise ValueError("no number in quote_kg")
    if re.search(r"\d\s*kg", low):
        return float(re.search(r"(\d+(?:\.\d+)?)\s*kg", low).group(1))
    if re.search(r"\d\s*g\b", low):
        return n[0] / 1000
    if re.search(r"\d\s*(lb|ib)", low):               # 'Ibs' is how OCR reads 'lbs'
        return n[0] * 0.45359237
    raise ValueError("no unit in quote_kg")


def same(expected, got, tol):
    """Multiset match within a tolerance. A quote may state one figure for two equal sides (a square footprint)."""
    exp, rest = sorted(expected), sorted(got)
    if len(rest) < len(exp) and len(set(round(x, 1) for x in exp)) == len(rest):
        exp = sorted(set(round(x, 1) for x in exp))
    if len(exp) != len(rest):
        return False
    return all(abs(a - b) <= tol for a, b in zip(exp, rest))


_text_cache = {}


def manual_texts(item_id, manifest):
    """Text of every local PDF for this device: the manifest's PDFs plus sibling scans of the same document
    (e.g. roland-tr-505_56p.ocr.pdf next to roland-tr-505.ocr.pdf)."""
    pdfs = set()
    for m in manifest:
        if m.get("device") == item_id and m.get("pdf"):
            p = ROOT / m["pdf"]
            stem = p.name.split(".")[0]
            pdfs |= {x for x in p.parent.glob(stem + "*.pdf")}
            pdfs.add(p)
    out = []
    for p in sorted(pdfs):
        if not p.exists():
            continue
        if p not in _text_cache:
            r = subprocess.run(["pdftotext", "-layout", str(p), "-"], capture_output=True)
            _text_cache[p] = norm(r.stdout.decode("utf-8", errors="replace"))
        out.append((p.name, _text_cache[p]))
    return out


def load():
    phys = yaml.safe_load((ROOT / "physical.yaml").read_text())
    inv = yaml.safe_load((ROOT / "inventory.yaml").read_text())["items"]
    manifest = yaml.safe_load((ROOT / "tools" / "manifest.yaml").read_text())["manuals"]
    return phys, inv, manifest


def check(phys, inv, manifest, strict=False):
    errors, warnings, notes = [], [], []
    inv_ids = {i["id"]: i for i in inv}
    items = phys["items"]
    found_any_pdf = False
    for iid, it in items.items():
        where = f"{iid}:"
        if iid not in inv_ids:
            errors.append(f"{where} not an inventory id")
        if it.get("form") not in FORMS:
            errors.append(f"{where} form {it.get('form')!r} not one of {sorted(FORMS)}")
        if it.get("operated") not in OPERATED:
            errors.append(f"{where} operated {it.get('operated')!r} not one of {sorted(OPERATED)}")
        st = it.get("status")
        if st not in STATUS:
            errors.append(f"{where} status {st!r} not one of {sorted(STATUS)}")
            continue
        for f in ("w", "d", "h"):
            if not isinstance(it.get(f), (int, float)) or it[f] <= 0:
                errors.append(f"{where} {f} must be a positive number")
        if "kg" in it and (not isinstance(it["kg"], (int, float)) or it["kg"] <= 0):
            errors.append(f"{where} kg must be a positive number")
        if st == "allowance":
            (errors if strict else warnings).append(f"{where} ALLOWANCE (not a fact): {it.get('note', 'measure it')}")
            continue
        if st in ("manual", "web") and not it.get("quote"):
            errors.append(f"{where} status {st} needs a quote")
            continue
        if st == "web" and not it.get("url"):
            errors.append(f"{where} status web needs a url")
        if it.get("quote"):
            try:
                got = dims_from_quote(it["quote"], it.get("quote_unit"))
                if not same([it["w"], it["d"], it["h"]], got, TOL_CM):
                    errors.append(f"{where} w/d/h {it['w']}/{it['d']}/{it['h']} cm do not match the quote {it['quote']!r} -> {got} cm")
            except ValueError as e:
                errors.append(f"{where} quote {it['quote']!r}: {e}")
        if it.get("quote_kg"):
            try:
                kg = kg_from_quote(it["quote_kg"])
                if "kg" not in it or abs(kg - it["kg"]) > TOL_KG:
                    errors.append(f"{where} kg {it.get('kg')} does not match quote_kg {it['quote_kg']!r} -> {kg:.2f} kg")
            except ValueError as e:
                errors.append(f"{where} quote_kg {it['quote_kg']!r}: {e}")
        if st == "manual":
            texts = manual_texts(iid, manifest)
            if not texts:
                notes.append(f"{where} manual not present on this machine: provenance check skipped")
                continue
            found_any_pdf = True
            for key in ("quote", "quote_kg"):
                if it.get(key) and not any(norm(it[key]) in t for _, t in texts):
                    errors.append(f"{where} {key} {it[key]!r} not found in {', '.join(n for n, _ in texts)}")
    # coverage: every hardware item that is in use and has a footprint must be described
    covered = set(items) | set(phys.get("no_footprint", []))
    for i in inv:
        if i.get("in_use") is False or i.get("category") in NOT_PLACED:
            continue
        if i["id"] not in covered:
            errors.append(f"{i['id']}: in-use hardware with no physical.yaml entry")
    return errors, warnings, notes, found_any_pdf


def main():
    strict = "--strict" in sys.argv
    phys, inv, manifest = load()
    errors, warnings, notes, found_pdf = check(phys, inv, manifest, strict)
    items = phys["items"]
    by = {}
    for it in items.values():
        by[it["status"]] = by.get(it["status"], 0) + 1
    print(f"physical.yaml: {len(items)} items  " + "  ".join(f"{k} {v}" for k, v in sorted(by.items())))
    print(f"provenance: {'checked against local manuals' if found_pdf else 'SKIPPED (no manuals on this machine)'}")
    for n in notes:
        print("  note:", n)
    if warnings:
        print(f"\nMEASURE THESE ({len(warnings)} allowances; the layout uses a planning size until you do):")
        for w in warnings:
            print("  -", w)
    if errors:
        print(f"\n{len(errors)} ERROR(S):")
        for e in errors:
            print("  x", e)
        sys.exit(1)
    print("\nOK")


if __name__ == "__main__":
    main()
