// Balansni to'ldirish, pul yechish va xarid/ijara oynalari.
import { html, icon, som, fmt, on, busy, uid } from "../ui.js";
import { digits, moneyInput, toast } from "/shared/core.js";
import { api, haptic, inTelegram, openLink, refreshMe, state, tg } from "../ctx.js";
import { img, sheet, success } from "../ui.js";

const wait = ms => new Promise(r => setTimeout(r, ms));

/** true qaytarsa, balans to'ldirilgan. */
export function topup(need = 0) {
  const s = state.cfg.settings, methods = state.cfg.payment_methods, start = Math.max(need, s.min_topup, need ? 0 : 50000);
  if (!methods.length) { toast("To'lov usullari hali ulanmagan", false); return Promise.resolve(false) }
  return sheet(html`<h3>Balansni to'ldirish</h3><p>${need ? html`Yana ${som(need)} yetishmayapti` : html`Hozir balansda ${som(state.me.balance)}`}</p>
    <label class="field"><span>Summa, so'm</span><input class="input num" style="font-size:22px;font-weight:700" inputmode="numeric" data-money value="${fmt(start)}" id="sum" autocomplete="off"></label>
    <div class="quick">${[50000, 100000, 500000].map(n => html`<button class="chip num" data-q="${n}">${fmt(n)}</button>`)}</div>
    <div class="opts" role="radiogroup" aria-label="To'lov usuli">${methods.map((m, i) => html`<button class="opt ${i ? "" : "on"}" role="radio" aria-checked="${!i}" data-m="${m.id}">${icon({ stars: "star", test: "shield" }[m.id] || "card")}<span><b>${m.name}</b><small>${m.hint}</small></span></button>`)}</div>
    <div class="acts"><button class="btn primary" data-pay>To'lash</button></div>`, (box, close) => {
    const sum = box.querySelector("#sum"); let method = methods[0].id, alive = true;
    moneyInput(box);
    on(box, "click", "[data-q]", b => { sum.value = fmt(b.dataset.q); haptic() });
    on(box, "click", "[data-m]", b => { method = b.dataset.m; box.querySelectorAll("[data-m]").forEach(x => { x.classList.toggle("on", x === b); x.setAttribute("aria-checked", x === b) }) });
    on(box, "click", "[data-pay]", b => busy(b, async () => {
      const p = await api.post("/payments", { provider: method, amount: digits(sum.value) });
      if (method === "test") await api.post(`/payments/${p.id}/test-confirm`);
      else if (method === "stars") {
        if (!inTelegram) throw new Error("Stars bilan to'lash faqat Telegram ichida ishlaydi");
        const r = await new Promise(res => tg.openInvoice(p.url, res));
        if (r !== "paid" && r !== "pending") return;
      } else openLink(p.url);
      // Natijani faqat serverdan bilamiz
      for (let i = 0; i < 150 && box.isConnected; i++) {
        const { status } = await api.get(`/payments/${p.id}`);
        if (status === "paid") { await refreshMe(); haptic("success"); toast(`${som(p.amount)} qo'shildi`); return close(true) }
        if (status === "cancelled") throw new Error("To'lov bekor qilindi");
        await wait(2000);
      }
      if (box.isConnected) toast("To'lov hali tasdiqlanmadi. Tasdiqlansa, xabar beramiz", false);
    }));
  }).then(r => !!r);
}

export const withdraw = () => { const min = state.cfg.settings.min_withdrawal; return sheet(html`<h3>Kartaga pul yechish</h3><p>Balansda ${som(state.me.balance)}, eng kami ${som(min)}</p>
  <label class="field"><span>Summa, so'm</span><input class="input num" inputmode="numeric" data-money id="sum" placeholder="${fmt(min)}" autocomplete="off"></label>
  <label class="field"><span>Karta raqami</span><input class="input num" inputmode="numeric" id="card" placeholder="8600 0000 0000 0000" maxlength="19" autocomplete="cc-number"></label>
  <label class="field"><span>Karta egasi</span><input class="input" id="name" placeholder="ALI VALIYEV" autocomplete="cc-name" style="text-transform:uppercase"></label>
  <div class="acts"><button class="btn primary" data-go>So'rov yuborish</button></div>`, (box, close) => {
  moneyInput(box); const v = id => box.querySelector("#" + id).value;
  on(box, "input", "#card", i => i.value = i.value.replace(/\D/g, "").slice(0, 16).replace(/(\d{4})(?=\d)/g, "$1 "));
  on(box, "click", "[data-go]", b => busy(b, async () => { await api.post("/withdrawals", { amount: digits(v("sum")), card_number: v("card"), card_holder: v("name") }); await refreshMe(); close(true) }));
}).then(async ok => { if (ok) { await success("So'rov yuborildi", "Administrator tasdiqlagach pul kartangizga o'tadi"); state.reload() } }) };

/** Buyurtma yuboradi. Balans yetmasa, to'ldirishni taklif qilib, o'sha kalit bilan davom etadi. */
async function order(path, body, total) {
  if (state.me.balance < total && !await topup(total - state.me.balance)) return null;
  try { const r = await api.post(path, { ...body, expected_total: total }); refreshMe().catch(() => { }); return r }
  catch (e) { if (e.code === "price_changed" || e.code === "unavailable") setTimeout(state.reload, 300); throw e }
}
const brief = l => html`<div class="brief">${img(l.gift.image)}<div><b>${l.gift.name}</b><span class="muted num">#${fmt(l.gift.number)}</span></div></div>`;
const HOW = { simulated: "Test rejimi: Gift va pul haqiqiy emas.", auto: "Gift avtomatik beriladi va muddat tugagach o'zi qaytadi. Uni sotib yoki boshqaga o'tkazib bo'lmaydi.", manual: "Giftni operator topshiradi va muddat tugagach qaytarib oladi. Berilmasa, pul qaytadi." };

export function rentSheet(l) {
  const lo = l.min_days, hi = l.max_days, key = uid(); let days = Math.min(hi, Math.max(lo, 3));
  return sheet(html`<h3>Necha kunga olasiz?</h3>${brief(l)}
    <div class="stepper"><button class="ib" data-d="-1" aria-label="Kamaytirish">${icon("minus")}</button><output aria-live="polite"><span id="n"></span><small>kun</small></output><button class="ib" data-d="1" aria-label="Ko'paytirish">${icon("plus")}</button></div>
    <div class="scroll" style="justify-content:safe center">${[1, 3, 7, 14, 30].filter(n => n >= lo && n <= hi).map(n => html`<button class="chip" data-n="${n}">${n} kun</button>`)}</div>
    <div class="panel"><div class="kv"><span>Kunlik narx</span><span class="num">${som(l.rent_price)}</span></div><div class="kv"><span>Tugash vaqti</span><span id="end"></span></div><div class="kv sum"><span>Jami</span><span class="num" id="sum"></span></div></div>
    <div class="note">${icon("shield")}<span>${HOW[l.delivery]}</span></div>
    <div class="acts"><button class="btn primary" data-go></button></div>`, (box, close) => {
    const $ = s => box.querySelector(s);
    const draw = () => { const t = days * l.rent_price; $("#n").textContent = days; $("#sum").textContent = som(t); const e = new Date(Date.now() + days * 864e5); $("#end").textContent = e.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit", year: "numeric" }); $("[data-go]").textContent = state.me.balance >= t ? `${som(t)} to'lash` : "Balansni to'ldirib to'lash"; box.querySelectorAll("[data-n]").forEach(c => c.classList.toggle("on", +c.dataset.n === days)); $('[data-d="-1"]').disabled = days <= lo; $('[data-d="1"]').disabled = days >= hi };
    on(box, "click", "[data-d]", b => { days = Math.min(hi, Math.max(lo, days + +b.dataset.d)); haptic(); draw() });
    on(box, "click", "[data-n]", b => { days = +b.dataset.n; haptic(); draw() });
    on(box, "click", "[data-go]", b => busy(b, async () => { const r = await order("/rentals", { listing_id: l.id, days, idempotency_key: `${key}-${days}` }, days * l.rent_price); if (r) close(r) }));
    draw();
  }).then(r => { if (r) { haptic("success"); location.hash = `#/rental/${r.id}` } });
}

export function buySheet(l) {
  const key = uid();
  return sheet(html`<h3>Butunlay sotib olish</h3>${brief(l)}<div class="panel"><div class="kv sum"><span>Narxi</span><span class="num">${som(l.sale_price)}</span></div><div class="kv"><span>Balansingiz</span><span class="num">${som(state.me.balance)}</span></div></div>
    <div class="note">${icon("shield")}<span>${l.delivery === "simulated" ? HOW.simulated : "Pul Gift sizga o'tguncha platformada saqlanadi. O'tmasa, to'liq qaytariladi."}</span></div>
    <div class="acts"><button class="btn primary" data-go>${state.me.balance >= l.sale_price ? html`${som(l.sale_price)} to'lash` : "Balansni to'ldirib to'lash"}</button></div>`,
    (box, close) => on(box, "click", "[data-go]", b => busy(b, async () => { const r = await order("/sales", { listing_id: l.id, idempotency_key: key }, l.sale_price); if (r) close(r) }))
  ).then(r => { if (r) { haptic("success"); location.hash = `#/sale/${r.id}` } });
}
export { order };
