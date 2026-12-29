import { html, som, fmt, on } from "../ui.js";
import { api, haptic } from "../ctx.js";
import { avatar, empty, lines, top } from "../ui.js";

const BOARDS = [["buyers", "Xaridorlar"], ["sellers", "Sotuvchilar"], ["renters", "Ijarachilar"], ["active", "Eng faollar"]];
export async function page(root) {
  const q = { board: "buyers", period: "all" }; let run = 0;
  root.innerHTML = html`${top("Reyting")}<div class="scroll" style="margin-top:0">${BOARDS.map(([k, t]) => html`<button class="chip" data-b="${k}">${t}</button>`)}</div><div class="seg">${[["week", "Hafta"], ["month", "Oy"], ["all", "Hammasi"]].map(([k, t]) => html`<button data-p="${k}">${t}</button>`)}</div><div data-body></div>`;
  const body = root.querySelector("[data-body]");
  const load = async () => {
    const my = ++run; root.querySelectorAll("[data-b]").forEach(b => b.classList.toggle("on", b.dataset.b === q.board)); root.querySelectorAll("[data-p]").forEach(b => b.classList.toggle("on", b.dataset.p === q.period));
    body.innerHTML = lines(5, 62);
    try {
      const r = await api.get(`/leaderboard?board=${q.board}&period=${q.period}`); if (my !== run) return;
      const val = i => r.unit === "som" ? som(i.value) : `${fmt(i.value)} ta ${q.board === "renters" ? "ijara" : "bitim"}`;
      if (!r.items.length) return body.innerHTML = empty("box", "Hali hech kim yo'q", "Birinchi bitimni qiling va reytingda birinchi bo'ling", html`<a class="btn primary" href="#/market">Bozorga o'tish</a>`);
      const p = r.items.slice(0, 3), rest = r.items.slice(3), order = [p[1], p[0], p[2]];
      const row = i => html`<div class="lead ${i.me ? "me" : ""}"><span class="n num">${i.place}</span>${avatar(i)}<div><b>${i.name}</b>${i.username ? html`<small>@${i.username}</small>` : ""}</div><span class="num" style="font-weight:700">${val(i)}</span></div>`;
      body.innerHTML = html`<div class="podium">${order.map((i, n) => i ? html`<div class="p${[2, 1, 3][n]}">${avatar(i, "l")}<b>${i.name}</b><small class="num">${val(i)}</small><div class="base">${i.place}</div></div>` : html`<div></div>`)}</div>${rest.map(row)}${r.me && r.me.place > 3 && !rest.some(i => i.me) ? row(r.me) : ""}`;
    } catch (e) { if (my === run) body.innerHTML = empty("find", "Reyting ochilmadi", e.message, html`<button class="btn" data-retry>Qayta urinish</button>`) }
  };
  on(root, "click", "[data-b]", b => { q.board = b.dataset.b; haptic(); load() }); on(root, "click", "[data-p]", b => { q.period = b.dataset.p; haptic(); load() });
  await load();
}
