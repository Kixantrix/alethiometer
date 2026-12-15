// Parts tab: the bill of materials (hardware/BOM.md, via assets/bom.json from bom_json.py),
// section by section with quantities, sources and prices. A row that names model parts
// highlights them in the 3D view, frames them, and lists the assembly steps that use them.
import * as THREE from 'three';

const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

function inline(s) {
  return esc(s)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/(^|[^*])\*([^*\s][^*]*)\*/g, '$1<i>$2</i>')
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, text, url) => (/^https?:/.test(url)
      ? `<a href="${url}" target="_blank" rel="noopener">${text}</a>`
      : `<span class="ref" title="${url}">${text}</span>`));
}

const HILITE = new THREE.Color(0x6a4300);

export function createParts(ctx) {
  const { root, parts, $, select, frame, setPartVisible, syncGroup, getAssembly, setMode } = ctx;
  const byName = new Map(parts.map((r) => [r.meta.name, r]));
  let data = null, lit = [], built = false, saved = null;

  async function load() {
    try {
      const res = await fetch('assets/bom.json', { cache: 'no-cache' });
      if (!res.ok) throw new Error(res.status);
      data = await res.json();
      return true;
    } catch {
      return false;
    }
  }

  // Assembly steps in which each part moves (from the guide's tracks).
  function stepsByPart() {
    const out = new Map();
    const steps = getAssembly()?.data?.steps ?? [];
    for (const s of steps) {
      for (const key of Object.keys(s.tracks ?? {})) {
        const name = key.split('#')[0];
        if (!out.has(name)) out.set(name, []);
        const list = out.get(name);
        if (!list.includes(s)) list.push(s);
      }
    }
    return out;
  }

  function restore() {
    if (!saved) return;
    for (const [r, on] of saved) setPartVisible(r, on);
    new Set(parts.map((r) => r.meta.group)).forEach(syncGroup);
    saved = null;
    $('bomShowAll').hidden = true;
  }

  function clear() {
    for (const r of lit) for (const m of r.materials) m.emissive?.set(0x000000);
    lit = [];
    document.querySelectorAll('#bom tr.selected').forEach((tr) => tr.classList.remove('selected'));
    restore();
    select(null);
  }

  function show(names, tr) {
    clear();
    const recs = names.map((n) => byName.get(n)).filter(Boolean);
    if (!recs.length) return;
    tr?.classList.add('selected');
    saved = parts.map((r) => [r, r.visible]);              // isolate: show only this row's parts
    const keep = new Set(recs);
    for (const r of parts) setPartVisible(r, keep.has(r));
    new Set(parts.map((r) => r.meta.group)).forEach(syncGroup);
    $('bomShowAll').hidden = false;
    for (const r of recs) for (const m of r.materials) m.emissive?.copy(HILITE);
    lit = recs;
    select(recs[0], true);
    for (const m of recs[0].materials) m.emissive?.copy(HILITE);
    root.updateMatrixWorld(true);
    const inv = root.matrixWorld.clone().invert();
    const box = new THREE.Box3();
    for (const r of recs) for (const mesh of r.meshes) if (mesh.visible) box.union(new THREE.Box3().setFromObject(mesh).applyMatrix4(inv));
    frame(box);
  }

  function render(filter = '') {
    const used = stepsByPart();
    const q = filter.trim().toLowerCase();
    const html = [];
    if (data.total) html.push(`<p class="bom-total">${inline(data.total)}</p>`);
    for (const sec of data.sections) {
      if (!sec.rows.length) continue;
      const cols = sec.header;
      const rows = sec.rows.filter((r) => !q || cols.some((c) => String(r[c]).toLowerCase().includes(q))
        || r._parts.some((n) => n.toLowerCase().includes(q)));
      if (!rows.length) continue;
      const main = cols[0];
      const qty = cols.find((c) => /^(qty|used|pack)$/i.test(c));
      const price = cols.find((c) => /\$/.test(c));
      const rest = cols.filter((c) => c !== main && c !== qty && c !== price);
      html.push(`<details class="bom-sec" ${q ? 'open' : ''}><summary>${esc(sec.title)} <span class="count">${rows.length}</span></summary>`);
      html.push('<table><thead><tr>'
        + `<th>${esc(main)}</th>${qty ? `<th>${esc(qty)}</th>` : ''}${price ? `<th>${esc(price)}</th>` : ''}</tr></thead><tbody>`);
      for (const r of rows) {
        const idx = sec.rows.indexOf(r);
        const steps = [...new Set(r._parts.flatMap((n) => used.get(n) ?? []))];
        const more = rest.filter((c) => r[c]).map((c) => `<div><span class="k">${esc(c)}</span> ${inline(r[c])}</div>`).join('');
        const link = r._parts.length
          ? `<div class="bom-links"><span class="k">In the model</span> ${r._parts.map((n) => `<code>${esc(n)}</code>`).join(' ')}</div>` : '';
        const stepChips = steps.length
          ? `<div class="bom-links"><span class="k">Used in</span> ${steps.map((s) => `<a href="#assemble/${s.id}" class="chip" title="${esc(s.title)}">${esc(s.num)}</a>`).join(' ')}</div>` : '';
        html.push(`<tr class="${r._parts.length ? 'linked' : ''}" data-sec="${data.sections.indexOf(sec)}" data-row="${idx}">`
          + `<td>${inline(r[main])}<details class="bom-more"><summary>details</summary>${more}${link}${stepChips}</details></td>`
          + `${qty ? `<td class="num">${inline(r[qty])}</td>` : ''}${price ? `<td class="num">${inline(r[price])}</td>` : ''}</tr>`);
      }
      html.push('</tbody></table></details>');
    }
    html.push(`<p class="bom-src">From <span class="ref" title="${esc(data.source)}">${esc(data.source)}</span>. `
      + 'Rows with a gold edge are in the 3D model: click one to highlight it.</p>');
    $('bom').innerHTML = html.join('');
  }

  function build() {
    if (built) return;
    built = true;
    render();
    $('bomFilter').addEventListener('input', (e) => render(e.target.value));
    $('bomShowAll').addEventListener('click', () => { clear(); frame(null); ctx.setView?.(); });
    $('bom').addEventListener('click', (e) => {
      if (e.target.closest('a, summary')) {
        const a = e.target.closest('a[href^="#assemble/"]');
        if (a) { e.preventDefault(); clear(); setMode('assemble', a.getAttribute('href').split('/')[1]); }
        return;
      }
      const tr = e.target.closest('tr[data-row]');
      if (!tr) return;
      const row = data.sections[+tr.dataset.sec].rows[+tr.dataset.row];
      if (row._parts.length) show(row._parts, tr);
    });
  }

  return {
    load,
    get loaded() { return !!data; },
    enter() { build(); },
    leave() { clear(); },
  };
}
