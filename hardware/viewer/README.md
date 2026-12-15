# Design viewer

A small local web viewer for the brass alethiometer CAD in [`../cad/`](../cad). Toggle layers
on and off, explode the stack, open and close the lid, and cut a section to see how it all fits
together. The **Assemble** tab plays the step-by-step build, and the **Parts** tab is the bill of
materials: quantities, sources and prices, with each row highlighting its parts in the model.

![Exploded view in the viewer](screenshot.jpg)

## Run it

From the repository root:

```powershell
python hardware/viewer/export_viewer.py
python -m http.server 8765 --directory hardware/viewer
```

Then open <http://localhost:8765>. Run the first command again whenever `cad/design.py`
changes, then reload the page.

The exporter needs the same Python environment as `cad/build.py` (`pip install -r
hardware/cad/requirements.txt`) and takes about a minute. It writes `assets/`, which is
git-ignored:

| File | What it is |
|---|---|
| `assets/alethiometer.glb` | One mesh per part type in its own frame, tessellated at 0.1 mm (about 2 MB) |
| `assets/bom.json` | The Parts tab: `../BOM.md`'s tables, each row linked to the model parts it buys. `python hardware/viewer/bom_json.py` refreshes it alone after editing BOM.md. |
| `assets/parts.json` | For each part: group, kind, material, spec, quantity, colour, Z range, placement matrices, open-lid transform, explode offset. Also the hinge axis, and `pcb`: where `pcb.glb` goes (glTF-to-CAD matrix) and which CAD parts it replaces. |
| `assets/dial.png` | The dial sticker texture, downscaled to 2048 px. It uses `dial/local/dial_1200dpi.png` (the Myth Made art) if you've generated it, or the committed `dial/dial_1200dpi.png` otherwise. |
| `assets/pcb.glb` | The real carrier board from `../pcb/alethiometer_carrier.kicad_pcb`: copper, pads and plated holes, soldermask, both silkscreens, and the THT parts soldered to it (about 4 MB). It replaces the plain CAD `pcb_carrier` slab. |

The board export needs KiCad's `kicad-cli` (found on `PATH`, in the usual KiCad install folders, or
via `KICAD_CLI`). Without it the exporter prints a warning and the viewer shows the plain CAD slab;
`--no-pcb` skips it on purpose.

three.js is loaded from the jsDelivr CDN, so the page needs internet access. The brass
reflections use an HDR environment from the same CDN. If that fails to load, the viewer falls
back to a built-in studio environment.

Two modes share the same model; switch with the **Explore / Assemble** tabs at the top of the
panel (or <kbd>E</kbd> / <kbd>A</kbd>). Links like `http://localhost:8765/#assemble/hinge-drill` open a
given assembly step.

## Explore

- **Layers:** checkboxes for case, lid, movement plates, gear train, hands, dial, electronics,
  hardware, and the laser-cut jigs (off by default). Expand a group (â–¸) to toggle individual parts. **All** and **None** set everything at once.
- **Explode:** lifts each layer by its place in the stack: tray, electronics, P1, gear train (each
  gear level slightly apart), P2 and dial, hands, crystal, upper shell, lid.
- **Lid:** the slider sets the lid angle about the real hinge axis. The button animates it open
  or closed. It opens to flat (180Â°); the slider goes on to the CAD's `LID_OPEN_ANGLE`
  (about 200Â°), where the hinge's own leaves close on each other.
  The hinge halves are a **purchased-part reference**, not verified vendor CAD. Their part
  descriptions and the fabrication hold in `../ASSEMBLY.md` identify the missing dimensions.
- **Section cut:** a clip plane through the middle (the XZ plane). The slider moves it front to back.
- **Views:** Iso, Top / dial, Side, Under. The camera re-frames when you explode or move the lid.
- **Click a part** to see its name, layer, kind, material, spec, quantity, and Z range. From the
  info card, **Isolate** shows only that part and **Hide** hides it. <kbd>Esc</kbd> clears the
  selection.

## Assemble

The step-by-step build from [`../assembly/steps.yaml`](../assembly/steps.yaml) (the same source as
`../ASSEMBLY.md`). Each step animates every part moving into place, along the path that
`../assembly/check_paths.py` has swept for collisions, with screwdrivers shown at work and markers
for what gets applied where (Loctite 638, epoxy, solder, oil, drilling, countersinking). The card
lists the text, tools, checks and any **design review** findings for that step.

- **⏮ ▶ ⏭**, the scrub bar and the speed menu play one step; **Play all steps in a row** runs the
  whole build. <kbd>←</kbd> <kbd>→</kbd> step, <kbd>Space</kbd> plays or pauses.
- **All steps** jumps anywhere; **Design review** lists every finding with links to its steps.
- Parts that move are tinted while they move; click any part for its details.

`export_viewer.py` writes `assets/assembly.json`; after editing only `steps.yaml`, the faster
`python hardware/assembly/guide.py` rewrites it (and `ASSEMBLY.md`), then reload the page.

The page exposes `window.viewer` (`setExplode`, `setLid`, `setSection`, `setView`, `setGroup`,
`select`, `setMode`, `assembly`) for scripted screenshots.
