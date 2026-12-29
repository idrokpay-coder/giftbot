import { html, icon, som, fmt, on, busy } from "../ui.js";
import { date, digits, moneyInput } from "/shared/core.js";
import { api, fail, openLink, refreshMe, state } from "../ctx.js";
import { avatar, confirm, empty, img, lines, sheet, skeletons, st, sub, success, testNote } from "../ui.js";
import { bindHeader, header } from "./market.js";
import { rate, watch } from "./rent.js";

export async function page(root) {
  root.innerHTML = html`${header("Sotish")}${testNote()}<div class="note" style="margin:0 0 4px">${icon("wallet")}<span>Giftingizni butunlay soting yoki ijaraga berib, har kuni daromad oling. Ijarada eng kam narx kuniga ${som(state.cfg.settings.min_rent_price)}.</span></div><h2>Sizning Giftlaringiz</h2><div data-gifts>${skeletons(4, 210)}</div><button class="btn wide" style="margin-top:14px" data-manual>${icon("edit")}Ro'yxatda yo'q, qo'lda kiritaman</button><a class="btn wide" style="margin-top:10px" href="#/my/listings">${icon("tag")}E'lonlarim</a>`;
  bindHeader(root); let gifts = [];
  on(root, "click", "[data-g]", c => { const g = gifts[c.dataset.g]; g.listing ? location.hash = "#/my/listings" : form(g) });
  on(root, "keydown", "[data-g]", (c, e) => e.key === "Enter" && c.click());
  on(root, "click", "[data-manual]", () => form(null));
  const box = root.querySelector("[data-gifts]");
  try {
    gifts = await api.get("/me/gifts");
    box.innerHTML = gifts.length ? html`<div class="grid">${gifts.map((g, i) => html`<article class="gift" data-g="${i}" tabindex="0" role="button"><div class="pic"><img src="${g.image}" alt="" loading="lazy"></div>${g.listing ? html`<span class="badge busy">E'londa</span>` : ""}<div class="info"><b>${g.name}</b><span class="meta num">#${fmt(g.number)}${g.model ? `, ${g.model}` : ""}</span><span class="rent" style="padding-top:8px;${g.listing ? "color:var(--muted)" : ""}">${g.listing ? "Boshqarish" : "E'lon qilish"}</span></div></article>`)}</div>` : empty("box", "NFT Gift topilmadi", "Telegram profilingizdagi noyob Giftlar shu yerda chiqadi. Gift profilda ko'rinadigan bo'lsin");
  } catch (e) { box.innerHTML = empty("find", "Giftlar ochilmadi", e.message, html`<button class="btn" data-retry>Qayta urinish</button>`) }
}

const payout = (sale, rent) => { const s = state.cfg.settings, cut = (n, p) => n - Math.round(n * p / 100); return html`${sale ? html`<div class="kv"><span>Sotilsa sizga</span><span class="num">${som(cut(sale, s.sale_commission_pct + s.seller_commission_pct))}</span></div>` : ""}${rent ? html`<div class="kv"><span>Har ijara kuniga sizga</span><span class="num">${som(cut(rent, s.rental_commission_pct))}</span></div>` : ""}` };

/** Yangi e'lon (g — Gift yoki null) yoki mavjud e'lonni tahrirlash (l). */
export async function form(g, l = null) {
  const s = state.cfg.settings; let cols = [], image = null;
  if (!g) try { cols = await api.get("/collections?all=true"); cols.sort((a, b) => a.name.localeCompare(b.name)) } catch (e) { return fail(e) }
  const ok = await sheet(html`<h3>${l ? "E'lonni tahrirlash" : "Yangi e'lon"}</h3>${g ? html`<div class="brief">${img(g.image)}<div><b>${g.name}</b><span class="muted num">#${fmt(g.number)}</span></div></div>` : html`<p>Gift sizga tegishli ekani tekshiriladi</p><label class="field"><span>Kolleksiya</span><select class="input" id="col">${cols.map(c => html`<option value="${c.id}">${c.name}</option>`)}</select></label><div class="two"><label class="field"><span>NFT raqami</span><input class="input num" id="number" inputmode="numeric" placeholder="1234"></label><label class="field"><span>Model</span><input class="input" id="model" maxlength="128"></label></div>`}
    <label class="switch">Butunlay sotish<input type="checkbox" id="t-sale" ${!l || l.sale_price ? "checked" : ""}></label>
    <label class="field" data-sale><span>Sotuv narxi, so'm</span><input class="input num" data-money inputmode="numeric" id="sale" value="${l?.sale_price ? fmt(l.sale_price) : ""}" placeholder="${fmt(s.min_sale_price)} dan"></label>
    <label class="switch">Ijaraga berish<input type="checkbox" id="t-rent" ${!l || l.rent_price ? "checked" : ""}></label>
    <div data-rent><label class="field"><span>1 kunlik ijara narxi, so'm</span><input class="input num" data-money inputmode="numeric" id="rent" value="${l?.rent_price ? fmt(l.rent_price) : ""}" placeholder="${fmt(s.min_rent_price)} dan"></label><div class="two"><label class="field"><span>Eng kami, kun</span><input class="input num" id="min" type="number" min="1" max="${s.max_rent_days}" value="${l?.min_days || 1}"></label><label class="field"><span>Eng ko'pi, kun</span><input class="input num" id="max" type="number" min="1" max="${s.max_rent_days}" value="${l?.max_days || s.max_rent_days}"></label></div></div>
    <label class="field"><span>Tavsif (ixtiyoriy)</span><textarea class="input" id="desc" maxlength="500">${l?.description || ""}</textarea></label>
    ${g || l ? "" : html`<label class="btn wide" style="margin-bottom:14px;cursor:pointer">${icon("camera")}<span data-file>Rasm yuklash (ixtiyoriy)</span><input type="file" accept="image/jpeg,image/png,image/webp" id="file" hidden></label>`}
    <div class="panel" data-pay hidden></div><div class="acts"><button class="btn primary" data-go>${l ? "Saqlash" : "E'lonni joylash"}</button></div>`, (b, close) => {
    const $ = x => b.querySelector(x), val = id => $("#" + id)?.value.trim();
    const read = () => ({ sale_price: $("#t-sale").checked ? digits(val("sale")) || null : null, rent_price: $("#t-rent").checked ? digits(val("rent")) || null : null });
    const draw = () => { $("[data-sale]").hidden = !$("#t-sale").checked; $("[data-rent]").hidden = !$("#t-rent").checked; const p = read(); $("[data-pay]").hidden = !p.sale_price && !p.rent_price; $("[data-pay]").innerHTML = payout(p.sale_price, p.rent_price) };
    moneyInput(b); b.addEventListener("input", draw); draw();
    $("#file")?.addEventListener("change", async e => { const f = e.target.files[0]; if (!f) return; const d = new FormData(); d.append("file", f); const label = $("[data-file]"); label.textContent = "Yuklanmoqda…"; try { image = (await api.post("/me/uploads", d)).url; label.textContent = "Rasm yuklandi" } catch (x) { label.textContent = "Rasm yuklash (ixtiyoriy)"; fail(x) } });
    on(b, "click", "[data-go]", x => busy(x, async () => {
      const p = read();
      if (!p.sale_price && !p.rent_price) throw new Error("Sotuv yoki ijara narxini kiriting");
      if ($("#t-sale").checked && !p.sale_price) throw new Error("Sotuv narxini kiriting yoki o'chirib qo'ying");
      if ($("#t-rent").checked && !p.rent_price) throw new Error("Ijara narxini kiriting yoki o'chirib qo'ying");
      const body = { ...p, min_days: +val("min") || 1, max_days: +val("max") || 1, description: val("desc") };
      if (l) return close(await api.put(`/me/listings/${l.id}`, body));
      const number = g ? g.number : digits(val("number")); if (!number) throw new Error("NFT raqamini kiriting");
      close(await api.post("/me/listings", { ...body, collection_id: g ? g.collection_id : +val("col"), number, model: g ? g.model || "" : val("model"), image_url: image }));
    }));
  });
  if (!ok) return;
  await success(l ? "O'zgarishlar saqlandi" : ok.status === "pending" ? "E'lon tekshiruvga yuborildi" : "E'lon bozorda", ok.status === "pending" ? "Tasdiqlangach bozorda chiqadi, xabar beramiz" : "Uni endi hamma ko'radi");
  state.reload();
}

export async function sale(root, id) {
  root.innerHTML = html`${sub("Bitim")}${lines(1, 260)}${lines(1, 160)}`; let s;
  const act = (sel, ask, path) => on(root, "click", sel, async b => { if (await confirm(...ask)) busy(b, async () => { await api.post(`/sales/${id}/${path}`); refreshMe().catch(() => { }); state.reload() }) });
  act("[data-sent]", ["Giftni o'tkazdingizmi?", "Telegram orqali tekshiramiz. Gift xaridorda ko'rinsa, pul darhol sizga o'tadi.", "Ha, o'tkazdim"], "sent");
  act("[data-got]", ["Gift sizga keldimi?", "Tasdiqlasangiz, pul sotuvchiga o'tadi va qaytarib bo'lmaydi.", "Ha, oldim"], "received");
  act("[data-fight]", ["Nizo ochilsinmi?", "Pul operator qaror qilguncha ushlab turiladi.", "Nizo ochish", true], "dispute");
  on(root, "click", "[data-rate]", () => rate("sale", id)); on(root, "click", "[data-user]", () => openLink(`https://t.me/${s.counterparty.username}`));
  return watch(() => api.get(`/sales/${id}`), (d, before) => {
    s = d; const sell = s.role === "seller", wait = s.status === "awaiting_transfer", c = s.counterparty;
    const TEXT = { awaiting_transfer: sell ? `Giftni ${c?.username ? "@" + c.username : c?.name} ga ${date(s.deadline_at)} gacha o'tkazing.` : `Sotuvchi Giftni ${date(s.deadline_at)} gacha o'tkazishi kerak. O'tmasa, pul to'liq qaytadi.`, processing: "Buyurtma bajarilmoqda.", needs_review: "Gift olindi, operator uni sizga o'tkazmoqda.", disputed: "Operator bitimni ko'rib chiqmoqda.", completed: sell ? "Pul balansingizga o'tdi." : "Gift butunlay sizniki.", refunded: s.note || "Pul xaridorga qaytdi." };
    root.innerHTML = html`${sub(sell ? "Sotuv" : "Xarid")}<div style="width:min(62vw,240px);margin:0 auto;border-radius:28px;overflow:hidden"><div class="pic"><img src="${s.gift.image}" alt=""></div></div><h1 class="title center">${s.gift.name} <span class="num">#${fmt(s.gift.number)}</span></h1><div class="center">${st("sale", s.status)}<p class="muted" style="max-width:340px;margin:6px auto 0">${TEXT[s.status]}</p></div>
      ${c ? html`<div class="lead" style="border:0;margin-top:12px">${avatar(c)}<div><b>${c.name}</b><small>${sell ? "Xaridor" : "Sotuvchi"}</small></div>${c.username ? html`<button class="btn sm" data-user>Yozish</button>` : ""}</div>` : ""}
      <div class="panel"><div class="kv sum"><span>Narxi</span><span class="num">${som(s.price)}</span></div>${sell ? html`<div class="kv"><span>Komissiya</span><span class="num">${som(s.commission)}</span></div><div class="kv"><span>Sizga</span><span class="num">${som(s.seller_amount)}</span></div>` : ""}<div class="kv"><span>Sana</span><span>${date(s.created_at)}</span></div></div>
      <div class="acts">${wait && sell ? html`<button class="btn primary" data-sent>${s.marked_sent ? "Qayta tekshirish" : "Giftni o'tkazdim"}</button>` : ""}${(wait || s.status === "disputed") && !sell ? html`<button class="btn primary" data-got>Giftni oldim</button>` : ""}${wait ? html`<button class="btn danger" data-fight>Muammo bor</button>` : ""}${s.status === "completed" && c ? html`<button class="btn" data-rate>${icon("star")}Baho berish</button>` : ""}<a class="btn" href="#/market">Bozorga qaytish</a></div>`;
    if (before && s.status === "completed" && !sell) { refreshMe().catch(() => { }); success("Tabriklaymiz!", `${s.gift.name} #${fmt(s.gift.number)} endi sizniki`, "Zo'r") }
  }, d => d.status === "processing");
}
