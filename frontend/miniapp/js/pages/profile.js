import { html, icon, som, fmt, on, busy } from "../ui.js";
import { date, toast } from "/shared/core.js";
import { api, openLink, refreshMe, state } from "../ctx.js";
import { avatar, confirm, empty, giftCard, img, lines, skeletons, st, sub, success, testNote } from "../ui.js";
import { topup, withdraw } from "./pay.js";
import { rentalRow } from "./rent.js";
import { form } from "./sell.js";

export async function page(root) {
  if (!root.isConnected) return;
  const u = await refreshMe(), link = (h, i, t) => html`<a href="${h}">${icon(i)}${t}${icon("next")}</a>`;
  root.innerHTML = html`<div class="who">${avatar(u, "l")}<div style="min-width:0"><h1>${u.name}</h1><p class="muted">${u.username ? `@${u.username}` : ""} <span class="num">ID ${u.telegram_id}</span></p><p class="muted" style="font-size:13px">${date(u.created_at, false)} dan beri a'zo</p></div></div>
    <div class="wallet"><p>Balans</p><strong class="num">${som(u.balance)}</strong>${u.held ? html`<p style="font-size:13.5px">Ijaralardan kutilmoqda: ${som(u.held)}</p>` : ""}<div class="row"><button class="btn" data-in>${icon("down")}To'ldirish</button><button class="btn" data-out>${icon("up")}Yechish</button></div></div>
    <div class="stats"><a href="#/my/purchases"><b class="num">${u.stats.purchases}</b><span>Xarid</span></a><a href="#/my/sales"><b class="num">${u.stats.sales}</b><span>Sotuv</span></a><a href="#/my/rentals"><b class="num">${u.stats.rentals}</b><span>Ijara</span></a><a href="#/my/favorites"><b class="num">${u.stats.favorites}</b><span>Sevimli</span></a></div>${testNote()}
    <div class="menu">${link("#/sell", "gift", "Giftlarim")}${link("#/my/listings", "tag", "E'lonlarim")}${link("#/my/rentals", "clock", "Ijaralarim")}${link("#/my/income", "wallet", "Ijaraga berganlarim")}</div>
    <div class="menu">${link("#/my/purchases", "cart", "Xaridlarim")}${link("#/my/sales", "chart", "Sotuvlarim")}${link("#/my/favorites", "heart", "Sevimlilarim")}${link("#/my/transactions", "list", "O'tkazmalar tarixi")}${link("#/my/withdrawals", "card", "Pul yechish so'rovlari")}</div>
    <div class="menu">${link("#/my/notifications", "bell", "Xabarlar")}${link("#/my/support", "chat", "Yordam")}${u.role ? html`<a href="#" data-admin>${icon("shield")}Admin panel${icon("next")}</a>` : ""}</div>`;
  on(root, "click", "[data-in]", async () => await topup() && state.reload()); on(root, "click", "[data-out]", withdraw);
  on(root, "click", "[data-admin]", (_, e) => { e.preventDefault(); sessionStorage.setItem("gb-admin", api.token); location.href = "/admin/" });
}

const saleRow = s => html`<a class="deal" href="#/sale/${s.id}">${img(s.gift.image, "thumb")}<div><b>${s.gift.name} <span class="muted num">#${fmt(s.gift.number)}</span></b>${st("sale", s.status)}<span class="sub num" style="display:block">${som(s.role === "seller" ? s.seller_amount : s.price)}</span></div></a>`;
const rows = (path, row, none) => async box => { const r = await api.get(path); box.innerHTML = r.length ? html`${r.map(row)}` : none };
const go = (h, t) => html`<a class="btn primary" href="#/${h}">${t}</a>`;
const SECTIONS = {
  rentals: ["Ijaralarim", rows("/rentals", rentalRow, empty("clock", "Hali ijara yo'q", "Yoqqan Giftni bir kunga olib ko'ring", go("rent", "Gift tanlash")))],
  income: ["Ijaraga berganlarim", rows("/rentals?role=owner", rentalRow, empty("clock", "Giftlaringiz hali ijaraga olinmagan", "Giftni ijaraga qo'yib daromad oling", go("sell", "E'lon berish")))],
  purchases: ["Xaridlarim", rows("/sales", saleRow, empty("box", "Hali xarid yo'q", "Bozordan o'zingizga Gift tanlang", go("market", "Bozorga o'tish")))],
  sales: ["Sotuvlarim", rows("/sales?role=seller", saleRow, empty("box", "Hali sotuv yo'q", "Birinchi Giftingizni soting", go("sell", "E'lon berish")))],
  favorites: ["Sevimlilarim", async box => { box.innerHTML = skeletons(4); const r = await api.get("/listings?favorites=true&limit=50"); box.innerHTML = r.items.length ? html`<div class="grid">${r.items.map(l => giftCard(l))}</div>` : empty("heart", "Sevimlilar bo'sh", "Giftdagi yurakchani bossangiz, shu yerda saqlanadi", go("market", "Bozorga o'tish")) }],
  withdrawals: ["Pul yechish", rows("/withdrawals", w => html`<div class="tx"><div>Karta ${w.card}<small>${w.note || date(w.created_at)}</small></div><div style="text-align:right"><b class="num">${som(w.amount)}</b><br>${st("money", w.status)}</div></div>`, empty("box", "So'rovlar yo'q", "Balansdagi pulni kartangizga yechib olishingiz mumkin"))],
  notifications: ["Xabarlar", async box => { await rows("/me/notifications", n => html`<div class="tx"><div><b style="white-space:normal">${n.title}</b><small>${n.body}</small></div><small class="muted" style="white-space:nowrap">${date(n.created_at)}</small></div>`, empty("box", "Xabarlar yo'q", "Bitimlar bo'yicha yangiliklar shu yerda chiqadi"))(box); state.me.unread = 0 }],
  transactions: ["O'tkazmalar", async box => {
    let last = null; const row = t => html`<div class="tx"><div>${t.note || t.kind}<small>${date(t.created_at)}</small></div><b class="num ${t.amount > 0 ? "in" : ""}">${t.amount > 0 ? "+" : ""}${som(t.amount)}</b></div>`;
    const load = async () => { const r = await api.get("/me/transactions" + (last ? `?before=${last}` : "")); if (!last) box.innerHTML = r.length ? "" : empty("box", "Tarix bo'sh", "Kirim va chiqimlar shu yerda ko'rinadi"); box.querySelector("[data-more]")?.remove(); box.insertAdjacentHTML("beforeend", html`${r.map(row)}${r.length === 40 ? html`<button class="btn wide" style="margin-top:14px" data-more>Yana ko'rsatish</button>` : ""}`); last = r.at(-1)?.id };
    on(box, "click", "[data-more]", b => busy(b, load)); await load();
  }],
  listings: ["E'lonlarim", async box => {
    const all = await api.get("/me/listings");
    box.innerHTML = all.length ? html`${all.map((l, i) => html`<div class="deal" style="flex-wrap:wrap">${img(l.gift.image, "thumb")}<div><b>${l.gift.name} <span class="muted num">#${fmt(l.gift.number)}</span></b>${st("listing", l.status)}<span class="sub num" style="display:block">${l.sale_price ? som(l.sale_price) : ""}${l.sale_price && l.rent_price ? ", " : ""}${l.rent_price ? html`${som(l.rent_price)} / kun` : ""}</span>${l.reject_reason && l.status === "rejected" ? html`<span class="sub">Sabab: ${l.reject_reason}</span>` : ""}</div>${["pending", "active"].includes(l.status) ? html`<div class="row" style="flex-basis:100%"><button class="btn sm grow" data-edit="${i}">${icon("edit")}Tahrirlash</button><button class="btn sm danger" data-del="${l.id}" aria-label="O'chirish">${icon("trash")}</button></div>` : ""}</div>`)}` : empty("box", "E'lonlar yo'q", "Giftingizni soting yoki ijaraga bering", go("sell", "E'lon berish"));
    on(box, "click", "[data-edit]", b => form(all[b.dataset.edit].gift, all[b.dataset.edit]));
    on(box, "click", "[data-del]", async b => { if (await confirm("E'lon o'chirilsinmi?", "Gift o'zingizda qoladi, faqat bozordan olinadi.", "O'chirish", true)) busy(b, async () => { await api.del(`/me/listings/${b.dataset.del}`); toast("E'lon o'chirildi"); state.reload() }) });
  }],
  support: ["Yordam", async box => {
    const s = state.cfg.settings.support_username, r = await api.get("/support");
    box.innerHTML = html`${s ? html`<button class="btn wide" data-chat style="margin-bottom:16px">${icon("chat")}@${s} ga yozish</button>` : ""}<label class="field"><span>Savolingiz yoki muammo</span><textarea class="input" id="msg" maxlength="2000" placeholder="Bitim raqami bo'lsa, uni ham yozing"></textarea></label><button class="btn primary wide" data-send>Yuborish</button>${r.length ? html`<h2>Murojaatlarim</h2>${r.map(t => html`<div class="panel" style="padding:14px 16px">${st("money", t.status)}<p style="overflow-wrap:anywhere">${t.message}</p>${t.reply ? html`<p style="margin-top:8px;color:#7CF0A6;overflow-wrap:anywhere">${t.reply}</p>` : ""}</div>`)}` : ""}`;
    on(box, "click", "[data-chat]", () => openLink(`https://t.me/${s}`));
    on(box, "click", "[data-send]", b => busy(b, async () => { await api.post("/support", { message: box.querySelector("#msg").value.trim() }); await success("Murojaat yuborildi", "Javob bot orqali va shu yerda keladi"); state.reload() }));
  }],
};
export async function section(root, name) {
  const [title, load] = SECTIONS[name] || SECTIONS.transactions;
  root.innerHTML = html`${sub(title)}<div data-body>${lines()}</div>`;
  await load(root.querySelector("[data-body]"));
}
