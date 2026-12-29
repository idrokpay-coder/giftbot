import { html, icon, som, fmt, on } from "../ui.js";
import { api, fail, inTelegram, openLink, state } from "../ctx.js";
import { avatar, empty, giftCard, img, pic, sheet, skeletons, testNote, top } from "../ui.js";
import { buySheet, rentSheet, topup } from "./pay.js";

const SORTS = [["new", "Yangi e'lonlar"], ["popular", "Mashhurlari"], ["price_asc", "Avval arzoni"], ["price_desc", "Avval qimmati"]];
export const header = title => top(title, html`<button class="chipbal num" data-topup aria-label="Balans, to'ldirish">${icon("wallet")}${fmt(state.me.balance)}</button><a class="ib" href="#/my/notifications" aria-label="Xabarlar">${icon("bell")}${state.me.unread ? html`<i class="dot"></i>` : ""}</a>`);
export const bindHeader = root => on(root, "click", "[data-topup]", async () => await topup() && state.reload());

/** Qidiruv, kolleksiya, saralash va cheksiz ro'yxat. Bozor va Ijara sahifalari ishlatadi. */
export async function catalog(root, mode, busy = false) {
  const q = { q: "", sort: "new", collection_id: "", mode, busy, offset: 0 }; let busyNow = false, end = false, run = 0, timer;
  root.innerHTML = html`<div class="search">${icon("search")}<input class="input" type="search" placeholder="Nomi, raqami yoki modeli" aria-label="Qidirish" enterkeyhint="search"></div>
    <div class="scroll cols" data-cols></div><div class="count"><span data-total></span><button data-sort>${icon("filter")}<span>${SORTS[0][1]}</span></button></div><div data-list>${skeletons()}</div><div data-end style="height:1px"></div>`;
  const $ = s => root.querySelector(s), list = $("[data-list]");
  const cols = await api.get(`/collections?mode=${mode}&busy=${busy}`).catch(() => []);
  const drawCols = () => {
    const sel = cols.find(c => c.id == q.collection_id), shown = cols.slice(0, 14); if (sel && !shown.includes(sel)) shown.unshift(sel);
    $("[data-cols]").innerHTML = html`<button class="col ${q.collection_id ? "" : "on"}" data-c=""><i>${icon("gift")}</i><span>Barchasi</span></button>${shown.map(c => html`<button class="col ${c === sel ? "on" : ""}" data-c="${c.id}"><i>${img(`/api/img/collection/${c.slug}`)}<em class="num">${c.count}</em></i><span>${c.name}</span></button>`)}${cols.length > shown.length ? html`<button class="col" data-allcols><i>${icon("list")}</i><span>Yana ${cols.length - shown.length} ta</span></button>` : ""}`;
  };
  async function load(reset) {
    if (reset) { q.offset = 0; end = false; run++ } else if (busyNow || end) return;
    busyNow = true; const my = run;
    if (reset) list.innerHTML = skeletons();
    try {
      const p = new URLSearchParams(Object.entries(q).filter(([, v]) => v !== "")); const r = await api.get("/listings?" + p);
      if (my !== run) return;
      $("[data-total]").textContent = `${fmt(r.total)} ta Gift`;
      if (reset) list.innerHTML = r.items.length ? html`<div class="grid"></div>` : busy && !q.q && !q.collection_id ? empty("clock", "Band Gift yo'q", "Ijaraga olingan Giftlar muddati tugaguncha shu yerda turadi") : empty("find", "Hech narsa topilmadi", "Boshqa nom yozing yoki kolleksiyani almashtiring", html`<button class="btn" data-reset>Filtrni tozalash</button>`);
      list.querySelector(".grid")?.insertAdjacentHTML("beforeend", r.items.map(l => giftCard(l)).join(""));
      q.offset += r.items.length; end = q.offset >= r.total || !r.items.length;
    } catch (e) { if (my === run) { if (reset) list.innerHTML = empty("find", "Ro'yxat ochilmadi", e.message, html`<button class="btn" data-again>Qayta urinish</button>`); else fail(e); end = true } }
    finally { if (my === run) { busyNow = false; if (!end && $("[data-end]").getBoundingClientRect().top < innerHeight + 500) load() } }
  }
  on(root, "input", "[type=search]", i => { clearTimeout(timer); timer = setTimeout(() => { q.q = i.value.trim(); load(true) }, 320) });
  on(root, "click", "[data-c]", b => { q.collection_id = b.dataset.c; drawCols(); load(true) });
  on(root, "click", "[data-again]", () => load(true));
  on(root, "click", "[data-reset]", () => { q.q = q.collection_id = ""; $("[type=search]").value = ""; drawCols(); load(true) });
  on(root, "click", "[data-sort]", async b => {
    const v = await sheet(html`<h3>Saralash</h3><div class="opts">${SORTS.map(([k, t]) => html`<button class="opt ${k === q.sort ? "on" : ""}" data-v="${k}"><b>${t}</b>${k === q.sort ? icon("check") : ""}</button>`)}</div>`, (x, close) => on(x, "click", "[data-v]", o => close(o.dataset.v)));
    if (v) { q.sort = v; b.lastElementChild.textContent = SORTS.find(s => s[0] === v)[1]; load(true) }
  });
  on(root, "click", "[data-allcols]", async () => {
    const v = await sheet(html`<h3>Kolleksiyalar</h3><p>E'loni bor ${cols.length} ta kolleksiya</p><input class="input" type="search" placeholder="Kolleksiya nomi" aria-label="Kolleksiya qidirish" style="margin-bottom:12px"><div class="opts">${cols.map(c => html`<button class="opt" data-v="${c.id}" data-name="${c.name.toLowerCase()}">${img(`/api/img/collection/${c.slug}`, "ava")}<b>${c.name}</b><small class="num">${c.count}</small></button>`)}</div>`, (x, close) => {
      on(x, "click", "[data-v]", o => close(o.dataset.v)); on(x, "input", "input", i => x.querySelectorAll("[data-name]").forEach(o => o.hidden = !o.dataset.name.includes(i.value.toLowerCase())));
    });
    if (v) { q.collection_id = v; drawCols(); load(true) }
  });
  drawCols();
  const io = new IntersectionObserver(e => e[0].isIntersecting && load(), { rootMargin: "600px" }); io.observe($("[data-end]"));
  await load(true);
  return () => io.disconnect();
}

export async function page(root) {
  root.innerHTML = html`${header(state.cfg.app_name)}${testNote()}${state.cfg.announcements.map(a => html`<div class="note" style="margin:0 0 14px">${icon("news")}<span><b>${a.title}</b>${a.body ? html`<br>${a.body}` : ""}</span></div>`)}
    ${state.cfg.settings.shop_enabled ? html`<div class="tiles"><a class="tile" href="#/shop/stars">${icon("star")}Stars olish</a><a class="tile" href="#/shop/premium">${icon("gem")}Premium</a><a class="tile" href="#/shop/gifts">${icon("gift")}Oddiy Gift</a></div>` : ""}
    <section data-hot></section><h2>Barcha Giftlar</h2><div data-cat></div>`;
  bindHeader(root);
  api.get("/listings?limit=12").then(r => { const hot = r.items.filter(x => x.featured); if (hot.length) root.querySelector("[data-hot]").innerHTML = html`<h2>Tanlangan Giftlar</h2><div class="scroll">${hot.map(l => giftCard(l, "hot"))}</div>` }).catch(() => { });
  return catalog(root.querySelector("[data-cat]"), "all");
}

export async function listing(root, id) {
  root.innerHTML = html`<div class="hero"><div class="sk" style="aspect-ratio:1/.94;border-radius:0 0 30px 30px"></div></div><div class="sk" style="height:34px;margin:20px 0 14px;width:70%"></div><div class="sk" style="height:170px"></div>`;
  const l = await api.get(`/listings/${id}`), g = l.gift, live = l.status === "active";
  const kv = (k, v) => v ? html`<div class="kv"><span>${k}</span><span>${v}</span></div>` : "";
  root.innerHTML = html`<div class="hero"><div class="bar"><button class="ib" data-back aria-label="Orqaga">${icon("back")}</button><div class="row"><button class="ib" data-share aria-label="Ulashish">${icon("link")}</button><button class="ib fav ${l.favorite ? "on" : ""}" data-fav="${g.id}" aria-pressed="${l.favorite}" aria-label="Sevimlilarga">${icon("heart")}</button></div></div>${pic(g)}</div>
    <h1 class="title">${g.name} <span class="num">#${fmt(g.number)}</span></h1>
    ${live ? "" : html`<span class="st o">${{ rented: "Hozir ijarada", reserved: "Hozir sotilmoqda", sold: "Sotilgan", pending: "Tekshiruvda" }[l.status] || "Mavjud emas"}</span>`}
    ${l.description ? html`<p style="margin-top:10px;color:#D5D5DC;overflow-wrap:anywhere;white-space:pre-line">${l.description}</p>` : ""}
    <div class="panel">${kv("Sotuv narxi", l.sale_price && html`<span class="num">${som(l.sale_price)}</span>`)}${kv("Ijara narxi", l.rent_price && html`<span class="num">${som(l.rent_price)} / kun</span>`)}${kv("Ijara muddati", l.rent_price && `${l.min_days} – ${l.max_days} kun`)}</div>
    <div class="panel">${kv("Kolleksiya", g.collection)}${kv("Model", g.model)}${kv("Fon", g.backdrop)}${kv("Belgi", g.symbol)}</div>
    ${l.seller ? html`<div class="lead" style="border:0;margin-top:10px">${avatar(l.seller)}<div><b>${l.seller.name}</b><small>${l.seller.ratings ? `Bahosi ${l.seller.rating}, ${l.seller.ratings} ta baho` : "Hali baho olmagan"}</small></div></div>` : html`<div class="note">${icon("market")}<span>Tashqi bozor (MarketApp) e'loni. Narxga platforma ustamasi qo'shilgan.</span></div>`}
    <button class="btn wide" style="margin-top:8px" data-tg>${icon("link")}Telegramda ko'rish</button><div style="height:60px"></div>
    ${live && !l.is_mine ? html`<div class="buybar"><div>${l.rent_price ? html`<button class="btn ${l.sale_price ? "" : "primary"}" data-rent>Ijaraga olish<small class="num">${som(l.rent_price)} / kun</small></button>` : ""}${l.sale_price ? html`<button class="btn primary" data-buy>Sotib olish<small class="num">${som(l.sale_price)}</small></button>` : ""}</div></div>` : l.is_mine ? html`<div class="buybar"><div><a class="btn" href="#/my/listings">E'lonni boshqarish</a></div></div>` : ""}`;
  // animatsiyali ota ichida fixed ishlamaydi, shuning uchun body'ga ko'chiramiz
  const bar = root.querySelector(".buybar"); if (bar) document.body.append(bar);
  if (bar) { on(bar, "click", "[data-rent]", () => rentSheet(l)); on(bar, "click", "[data-buy]", () => buySheet(l)) }
  on(root, "click", "[data-tg]", () => openLink(g.link));
  on(root, "click", "[data-share]", async () => {
    const url = g.link, text = `${g.name} #${g.number}`;
    if (inTelegram) return openLink(`https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent(text)}`);
    try { navigator.share ? await navigator.share({ url, text }) : (await navigator.clipboard.writeText(url), (await import("/shared/core.js")).toast("Havola nusxalandi")) } catch { }
  });
  return () => bar?.remove();
}
