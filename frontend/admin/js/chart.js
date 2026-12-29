// Kunlik ustunli grafik: kategoriyalar ustma-ust, sichqoncha yoki barmoq bilan aniq qiymat.
import { html, short, som } from "/shared/core.js";
const nice = m => { const p = 10 ** Math.floor(Math.log10(m || 1)), n = m / p; return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p };
export function area(el, data, keys, format = som) {
  const W = Math.max(320, el.clientWidth), H = 220, L = 58, B = 24, T = 10, total = d => keys.reduce((a, [k]) => a + d[k], 0);
  const top = Math.max(nice(Math.max(...data.map(total))), 4), step = (W - L) / data.length, bw = Math.min(26, step - 2), y = v => T + (H - T - B) * (1 - v / top), day = s => `${+s.slice(8)}.${s.slice(5, 7)}`, every = Math.ceil(data.length / (W / 64));
  el.className = "chart";
  el.innerHTML = html`${keys.length > 1 ? html`<div class="legend">${keys.map(([, n, c]) => html`<span><i style="background:${c}"></i>${n}</span>`)}</div>` : ""}<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${keys.map(k => k[1]).join(", ")} grafigi">
    ${[0, .5, 1].map(f => html`<line x1="${L}" x2="${W}" y1="${y(top * f)}" y2="${y(top * f)}" stroke="#303039"/><text x="${L - 8}" y="${y(top * f) + 4}" text-anchor="end">${short(top * f)}</text>`)}
    ${data.map((d, i) => { let sum = 0; const x = L + i * step + (step - bw) / 2; return html`${keys.map(([k, , c]) => { if (!d[k]) return ""; const y1 = y(sum += d[k]), h = Math.max(1, y(sum - d[k]) - y1 - (keys.length > 1 ? 1.5 : 0)); return html`<rect x="${x}" y="${y1}" width="${bw}" height="${h}" rx="${Math.min(3, h / 2)}" fill="${c}"/>` })}${i % every === 0 ? html`<text x="${x + bw / 2}" y="${H - 6}" text-anchor="middle">${day(d.day)}</text>` : ""}<rect data-i="${i}" x="${L + i * step}" y="0" width="${step}" height="${H - B}" fill="transparent"/>` })}</svg><div class="tip" hidden></div>`;
  const tip = el.querySelector(".tip"), show = e => { const i = e.target.dataset?.i; if (i === undefined) return tip.hidden = true; const d = data[i]; tip.innerHTML = html`<b>${day(d.day)}</b>${keys.map(([k, n, c]) => html`<div><i style="display:inline-block;width:9px;height:9px;border-radius:3px;margin-right:6px;background:${c}"></i>${n}: ${format(d[k])}</div>`)}`; tip.hidden = false; const px = (L + (+i + .5) * step) / W * el.clientWidth; tip.style.left = `${Math.min(Math.max(0, px - tip.offsetWidth / 2), el.clientWidth - tip.offsetWidth)}px` };
  el.addEventListener("pointermove", show); el.addEventListener("pointerdown", show); el.addEventListener("pointerleave", () => tip.hidden = true);
}
