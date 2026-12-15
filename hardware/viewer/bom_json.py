"""Bill of materials for the viewer's Parts tab: hardware/BOM.md's tables -> viewer/assets/bom.json.

Each table row keeps its cells (Markdown) and is linked to the model parts it mentions, by part
name in backticks (`gear_hand_*`, `case_lid`, `gear_hand_I/II/III_32T`) or by a part number that
also appears in a part's spec (e.g. 971080244, L115, B3F-3152). Run after editing BOM.md; the
viewer export (export_viewer.py) also runs it.

    python hardware/viewer/bom_json.py
"""
from __future__ import annotations

import fnmatch
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOM_MD = HERE.parent / "BOM.md"
ASSETS = HERE / "assets"

PART_NO = re.compile(r"(?<![\w.-])([A-Z0-9][A-Z0-9.\-]*\d[A-Z0-9.\-]*[A-Z0-9])(?![\w-])", re.I)
GENERIC = re.compile(r"^(M\d(\.\d)?(x\d+)?|\d+(\.\d+)?(mm|g|W|V|mAh|AWG)?|DIN\d*|ISO\d*|N\d\d|IP\d+|USB\d?|L\d)$", re.I)


def _name_patterns(token: str) -> list[str]:
    """`gear_hand_I/II/III_32T` -> three names; `gear_*` stays a glob."""
    parts = token.split("_")
    combos = [[]]
    for p in parts:
        combos = [c + [alt] for c in combos for alt in p.split("/")]
    return ["_".join(c) for c in combos]


def _part_numbers(text: str) -> set[str]:
    out = set()
    for m in PART_NO.finditer(text):
        t = m.group(1).strip(".-")
        if GENERIC.match(t) or len(t) < 3:
            continue
        if not (re.search(r"[A-Z]", t, re.I) and re.search(r"\d", t)) and len(t) < 5:
            continue                                         # short pure numbers are prices or sizes
        out.add(t.upper())
    return out


def tables(md: str) -> list[dict]:
    sections = []
    for block in re.split(r"\n(?=## )", md):
        head, _, body = block.partition("\n")
        if not head.startswith("## "):
            continue
        title = head[3:].strip()
        rows_out = []
        for tbl in re.findall(r"(\|[^\n]*\|\n\|[-| :]+\|\n(?:\|[^\n]*\|\n?)+)", body):
            lines = [ln.strip() for ln in tbl.strip().split("\n")]
            header = [c.strip() for c in lines[0].strip("|").split("|")]
            for ln in lines[2:]:
                cells = [c.strip() for c in ln.strip("|").split("|")]
                rows_out.append(dict(zip(header, cells + [""] * (len(header) - len(cells)))))
        intro = re.split(r"\n\|", body, maxsplit=1)[0].strip()
        sections.append(dict(title=title, intro=intro, header=list(rows_out[0]) if rows_out else [], rows=rows_out))
    return sections


# Rows for generic hardware that carries no part name or number: (phrase in the row, part globs).
KEYWORDS = [
    ("female-female 12 mm", ["standoff_bay"]), ("nylon round spacer", ["spacer_carrier"]),
    ("M2 × 4 brass hex standoff", ["standoff_corner"]), ("male-female 8 mm", ["standoff_gear", "standoff_hand"]),
    ("M2 × 8 brass slotted", ["screw_floor"]), ("M2 × 4 brass slotted", ["screw_top", "hinge_body_screw_*"]),
    ("M1.6 × 4 DIN 963", ["hinge_lid_screw_*"]), ("M1.6 hex nut", ["hinge_lid_nut_*", "hinge_lid_washer_*"]),
    ("N52 axial magnet", ["magnet_body", "magnet_lid_closure"]), ("Carrier PCB", ["pcb_carrier"]),
    ("Short female headers", ["module_sockets"]), ("LiPo 1S", ["battery", "battery_plug", "wire_battery"]),
    ("Short USB-C cable", ["wire_usb"]), ("double-ended cables", ["wire_mic", "wire_speaker"]),
    ("Crown retainer", ["crown_nut"]), ("USB Type C breakout", ["usb_c_breakout", "spacer_usb", "screw_usb", "nut_usb"]),
    ("Metric drill blanks", ["align_pin_*"]),
]


def link(sections: list[dict], parts: list[dict]) -> None:
    names = [p["name"] for p in parts]
    specs = {p["name"]: f"{p.get('spec') or ''} {p.get('material') or ''}".upper() for p in parts}
    for sec in sections:
        for row in sec["rows"]:
            text = " ".join(row.values())
            hit = []
            for token in re.findall(r"`([^`]+)`", text):
                for pat in _name_patterns(token.strip()):
                    hit += [n for n in names if fnmatch.fnmatchcase(n, pat)]
            first = next(iter(row.values()), "")                # part numbers in the item/supplier cells only
            idcells = " ".join(v for k, v in row.items() if not k.lower().startswith(("notes", "source", "used for")))
            for pn in _part_numbers(idcells):
                key = pn.replace("-", "")
                hit += [n for n in names
                        if re.search(rf"(?<![\w-]){re.escape(pn)}(?![\w-])", specs[n])
                        or (key != pn and re.search(rf"(?<![\w-]){re.escape(key)}(?![\w-])", specs[n]))]
            for phrase, globs in KEYWORDS:
                if phrase.lower() in first.lower():
                    hit += [n for n in names for g in globs if fnmatch.fnmatchcase(n, g)]
            row["_parts"] = sorted(set(hit), key=names.index)
            row["_first"] = first


def main() -> None:
    md = BOM_MD.read_text(encoding="utf-8")
    manifest = json.loads((ASSETS / "parts.json").read_text(encoding="utf-8"))
    sections = tables(md)
    link(sections, manifest["parts"])
    total = re.search(r"\*\*Estimated total[^\n]*(?:\n(?!\n)[^\n]*)*", md)
    out = dict(source="hardware/BOM.md", total=total.group(0) if total else "", sections=sections)
    (ASSETS / "bom.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    rows = sum(len(s["rows"]) for s in sections)
    linked = sum(1 for s in sections for r in s["rows"] if r["_parts"])
    print(f"bom.json: {rows} rows in {len(sections)} sections, {linked} linked to model parts")


if __name__ == "__main__":
    main()
