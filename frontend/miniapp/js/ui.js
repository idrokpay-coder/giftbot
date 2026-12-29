// Qayta ishlatiladigan ko'rinishlar: kartalar, oynalar, halqa, bo'sh holatlar.
import { html, icon, raw, som, fmt, left, on, busy, uid } from "/shared/core.js";
import { api, fail, haptic, state } from "./ctx.js";

export const img = (src, cls = "") => html`<img class="${cls}" src="${src}" alt="" loading="lazy" decoding="async">`;
export const pic = g => html`<div class="pic"><img src="${g.image}" alt="${g.name} #${g.number}" loading="lazy" decoding="async"></div>`;
// CSP inline onload'ga ruxsat bermaydi, shuning uchun bitta umumiy tinglovchi
document.addEventListener("load", e => e.target.matches?.(".pic img") && e.target.classList.add("ok"), true);
document.addEventListener("error", e => { if (e.target.matches?.(".pic img")) { e.target.parentElement.classList.add("none"); e.target.remove() } }, true);

const badge = l => l.status === "rented" ? html`<span class="badge busy">Ijarada</span>` : l.sale_price && l.rent_price ? html`<span class="badge">Sotuv, ijara</span>` : l.rent_price ? html`<span class="badge rent">Ijara</span>` : html`<span class="badge">Sotuv</span>`;
export const giftCard = (l, cls = "") => html`<article class="gift ${cls}" data-open="${l.id}" tabindex="0" role="link" aria-label="${l.gift.name} #${l.gift.number}">
  ${pic(l.gift)}${badge(l)}
  <button class="fav ${l.favorite ? "on" : ""}" data-fav="${l.gift.id}" aria-pressed="${!!l.favorite}" aria-label="Sevimlilarga">${icon("heart")}</button>
  <div class="info"><b>${l.gift.name}</b><span class="meta num">#${fmt(l.gift.number)}${l.gift.model ? `, ${l.gift.model}` : ""}</span>
  ${l.sale_price ? html`<span class="price num">${som(l.sale_price)}</span>` : ""}
  ${l.rent_price ? html`<span class="${l.sale_price ? "rent" : "price"} num">${som(l.rent_price)}${l.sale_price ? " / kun" : html`<small> / kun</small>`}</span>` : ""}</div></article>`;
export const skeletons = (n = 6, h = 262) => html`<div class="grid">${Array.from({ length: n }, () => html`<div class="sk" style="height:${h}px"></div>`)}</div>`;
export const lines = (n = 4, h = 90) => html`${Array.from({ length: n }, () => html`<div class="sk" style="height:${h}px;margin-bottom:10px"></div>`)}`;

export function bindCards(root) {
  on(root, "click", "[data-fav]", async (b, e) => {
    e.stopPropagation(); e.preventDefault();
    const add = !b.classList.contains("on"), id = b.dataset.fav;
    const paint = v => document.querySelectorAll(`[data-fav="${id}"]`).forEach(x => { x.classList.toggle("on", v); x.setAttribute("aria-pressed", v) });
    paint(add); b.classList.remove("pop"); void b.offsetWidth; b.classList.add("pop"); haptic();
    try { await (add ? api.put(`/favorites/${id}`) : api.del(`/favorites/${id}`)) } catch (err) { paint(!add); fail(err) }
  });
  const open = (c, e) => { if (!e.target.closest("[data-fav]")) location.hash = `#/listing/${c.dataset.open}` };
  on(root, "click", "[data-open]", open);
  on(root, "keydown", "[data-open]", (c, e) => { if (e.key === "Enter" && e.target === c) open(c, e) });
}

export const avatar = (u, big = "") => u.photo ? html`<img class="ava ${big}" src="${u.photo}" alt="" referrerpolicy="no-referrer">` : html`<span class="ava ${big}" style="background:hsl(${(u.id * 67) % 360} 42% 38%)">${(u.name || "?")[0].toUpperCase()}</span>`;
export const top = (title, right = "") => html`<header class="top"><h1>${title}</h1>${right}</header>`;
export const sub = title => html`<header class="top"><button class="ib" data-back aria-label="Orqaga">${icon("back")}</button><h1>${title}</h1></header>`;
export const testNote = () => state.cfg.test_mode ? html`<span class="test">Test rejimi: pul va Giftlar haqiqiy emas</span>` : "";

const ART = {
  box: '<path d="M26 52h80v44H26z" fill="#26262f" stroke="#44444f" stroke-width="3"/><path d="M26 52 12 38h42l12 14 12-14h42l-14 14" fill="#202027" stroke="#44444f" stroke-width="3" stroke-linejoin="round"/><path d="M66 34c-7-16-22-12-18-3 2 4 10 4 18 3 8 1 16 1 18-3 4-9-11-13-18 3z" fill="none" stroke="#FF8A3D" stroke-width="4"/>',
  clock: '<circle cx="66" cy="58" r="40" fill="#26262f" stroke="#44444f" stroke-width="3"/><path d="M66 32v26l17 11" fill="none" stroke="#FF8A3D" stroke-width="5" stroke-linecap="round"/><path d="M66 6v8M53 6h26" stroke="#44444f" stroke-width="4" stroke-linecap="round"/>',
  heart: '<path d="M66 98S22 72 22 42a23 23 0 0 1 44-9 23 23 0 0 1 44 9c0 30-44 56-44 56z" fill="#26262f" stroke="#44444f" stroke-width="3"/><path d="M38 44a10 10 0 0 1 10-10" fill="none" stroke="#FF8A3D" stroke-width="5" stroke-linecap="round"/>',
  find: '<circle cx="58" cy="50" r="32" fill="#26262f" stroke="#44444f" stroke-width="3"/><path d="m82 74 24 24" stroke="#44444f" stroke-width="9" stroke-linecap="round"/><path d="M42 48a16 16 0 0 1 16-16" fill="none" stroke="#FF8A3D" stroke-width="5" stroke-linecap="round"/>',
};
export const empty = (art, title, text, btn = "") => html`<div class="empty"><svg class="art" viewBox="0 0 132 112" aria-hidden="true">${raw(ART[art])}</svg><b>${title}</b>${text}<div>${btn}</div></div>`;
export const errorBox = e => empty("find", "Ochilmadi", e.message, html`<button class="btn" data-retry>Qayta urinish</button>`);

// ---------- pastdan chiqadigan oyna
export function sheet(content, setup) {
  const veil = document.createElement("div"), before = document.activeElement;
  veil.className = "veil"; veil.innerHTML = html`<section class="sheet" role="dialog" aria-modal="true" tabindex="-1">${content}</section>`;
  document.body.append(veil); document.body.style.overflow = "hidden";
  const box = veil.firstChild; box.focus({ preventScroll: true });
  let done;
  const result = new Promise(r => done = r);
  const close = v => { if (!done) return; done(v); done = null; veil.classList.add("out"); document.removeEventListener("keydown", key); window.removeEventListener("hashchange", hash); if (state.closeSheet === close) state.closeSheet = null; setTimeout(() => { veil.remove(); if (!document.querySelector(".veil")) document.body.style.overflow = "" }, 220); before?.focus?.({ preventScroll: true }) };
  const key = e => e.key === "Escape" && close(), hash = () => close();
  document.addEventListener("keydown", key); window.addEventListener("hashchange", hash);
  veil.addEventListener("click", e => e.target === veil && close());
  on(box, "click", "[data-close]", () => close());
  let y0 = null;
  box.addEventListener("touchstart", e => { y0 = box.scrollTop <= 0 && !e.target.closest("input") ? e.touches[0].clientY : null }, { passive: true });
  box.addEventListener("touchmove", e => { if (y0 !== null) { const d = e.touches[0].clientY - y0; box.style.transform = d > 0 ? `translateY(${d}px)` : "" } }, { passive: true });
  box.addEventListener("touchend", e => { if (y0 !== null && e.changedTouches[0].clientY - y0 > 110) close(); box.style.transform = "" });
  state.closeSheet = close;
  setup?.(box, close);
  return result;
}
export const confirm = (title, text, yes, danger = false) => sheet(html`<h3>${title}</h3><p>${text}</p><div class="acts two"><button class="btn" data-close>Bekor qilish</button><button class="btn ${danger ? "danger" : "primary"}" data-yes>${yes}</button></div>`, (b, close) => on(b, "click", "[data-yes]", () => close(true)));
export const success = (title, text, btn = "Yopish") => { haptic("success"); return sheet(html`<div class="center"><div class="done"><svg viewBox="0 0 104 104"><circle cx="52" cy="52" r="46"/><path d="m33 53 13 13 26-28"/></svg>${Array.from({ length: 10 }, (_, i) => html`<i style="--a:${i * 36}deg"></i>`)}</div><h3>${title}</h3><p class="muted">${text}</p></div><div class="acts"><button class="btn primary" data-close>${btn}</button></div>`) };

// ---------- ijara halqasi va taymer
const C = 2 * Math.PI * 47;
export const ring = (r, big = "") => { const waiting = r.status === "processing", t = r.starts_at ? `data-from="${+new Date(r.starts_at)}" data-to="${+new Date(r.ends_at)}"` : ""; return html`<div class="ring ${big} ${waiting ? "wait" : ""}" ${raw(r.status === "active" ? t : "")}><svg viewBox="0 0 100 100"><circle cx="50" cy="50" r="47"/><circle cx="50" cy="50" r="47" stroke-dasharray="${C}" stroke-dashoffset="${waiting ? C * .7 : r.status === "active" ? 0 : C}"/></svg>${img(r.gift.image)}</div>` };
export const timer = (to, cls = "") => html`<span class="timer num ${cls}" data-until="${+new Date(to)}">${left(new Date(to) - Date.now())}</span>`;
export function tick() {
  const now = Date.now();
  document.querySelectorAll("[data-until]").forEach(e => e.textContent = left(e.dataset.until - now));
  document.querySelectorAll(".ring[data-to]").forEach(e => { const a = +e.dataset.from, b = +e.dataset.to; e.querySelector("circle+circle").style.strokeDashoffset = C * (1 - Math.max(0, Math.min(1, (b - now) / (b - a)))) });
}
setInterval(tick, 1000);

export const STATUS = {
  rental: { processing: ["Tayyorlanmoqda", "o"], needs_review: ["Operator tekshirmoqda", "o"], active: ["Faol", "g"], returning: ["Qaytarilmoqda", "o"], completed: ["Tugagan", ""], refunded: ["Pul qaytarilgan", "r"] },
  sale: { awaiting_transfer: ["Gift o'tkazilishi kutilmoqda", "o"], processing: ["Bajarilmoqda", "o"], needs_review: ["Operator tekshirmoqda", "o"], disputed: ["Nizo ko'rib chiqilmoqda", "o"], completed: ["Yakunlangan", "g"], refunded: ["Pul qaytarilgan", "r"] },
  listing: { pending: ["Tekshiruvda", "o"], active: ["Bozorda", "g"], reserved: ["Sotilmoqda", "o"], rented: ["Ijarada", "g"], sold: ["Sotilgan", ""], rejected: ["Rad etilgan", "r"] },
  money: { pending: ["Ko'rib chiqilmoqda", "o"], approved: ["Tasdiqlangan", "o"], paid: ["O'tkazildi", "g"], rejected: ["Rad etilgan", "r"], created: ["To'lanmagan", ""], cancelled: ["Bekor qilingan", ""], refunded: ["Qaytarilgan", "r"], processing: ["Yetkazilmoqda", "o"], needs_review: ["Tekshirilmoqda", "o"], completed: ["Yetkazildi", "g"], open: ["Javob kutilmoqda", "o"], closed: ["Javob berildi", "g"] },
};
export const st = (kind, s) => { const [t, c] = STATUS[kind][s] || [s, ""]; return html`<span class="st ${c}">${t}</span>` };
export { html, icon, som, fmt, on, busy, uid };
