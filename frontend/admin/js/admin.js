import { ApiError, busy, date, digits, fmt, html, icon, makeApi, moneyInput, on, raw, short, som, toast } from "/shared/core.js";
import { area } from "./chart.js";

const root = document.getElementById("root"), tg = window.Telegram?.WebApp;
const api = makeApi("gb-admin", () => { api.token = null; login("Sessiya tugadi. Qayta kiring"); return false });
let me, queue = {};
const can = p => me.permissions.includes("*") || me.permissions.includes(p);

const NAV = [["home", "Umumiy", "chart", "stats"], ["listings", "Giftlar va e'lonlar", "gift", "listings", "listings"], ["rentals", "Ijaralar", "clock", "orders.view", "rentals"], ["sales", "Sotuvlar", "cart", "orders.view", "sales"], ["shop", "Do'kon buyurtmalari", "star", "orders.view", "shop"],
  ["users", "Foydalanuvchilar", "users", "users.view"], ["payments", "To'lovlar", "card", "payments.view", "payments"], ["withdrawals", "Pul yechish", "up", "withdrawals", "withdrawals"], ["transactions", "O'tkazmalar", "list", "payments.view"],
  ["settings", "Komissiya va sozlamalar", "gear", "settings.view"], ["collections", "Kolleksiyalar", "tag", "listings"], ["news", "E'lonlar taxtasi", "news", "announcements"], ["support", "Murojaatlar", "chat", "support", "support"], ["admins", "Adminlar", "shield", "admins"], ["audit", "Amallar jurnali", "edit", "audit"]];
const ST = { pending: ["Kutilmoqda", "o"], active: ["Faol", "g1"], reserved: ["Sotilmoqda", "o"], rented: ["Ijarada", "g1"], sold: ["Sotilgan", ""], rejected: ["Rad etilgan", "r1"], removed: ["Olib tashlangan", ""], processing: ["Bajarilmoqda", "o"], needs_review: ["Tekshirish kerak", "r1"], returning: ["Qaytarilmoqda", "o"], completed: ["Yakunlangan", "g1"], refunded: ["Pul qaytarilgan", "r1"], awaiting_transfer: ["Gift kutilmoqda", "o"], disputed: ["Nizo", "r1"], created: ["To'lanmagan", ""], paid: ["To'langan", "g1"], cancelled: ["Bekor qilingan", ""], approved: ["Tasdiqlangan", "o"], open: ["Yangi", "o"], closed: ["Javob berilgan", "g1"], banned: ["Bloklangan", "r1"] };
const st = s => html`<span class="st ${(ST[s] || [])[1]}">${(ST[s] || [s])[0]}</span>`;
const KIND = { topup: "To'ldirish", topup_refund: "To'lov qaytarildi", purchase: "Xarid", purchase_refund: "Xarid qaytarildi", sale_income: "Sotuv daromadi", rental_payment: "Ijara to'lovi", rental_income: "Ijara daromadi", rental_refund: "Ijara qaytarildi", shop_payment: "Do'kon", shop_refund: "Do'kon qaytarildi", withdrawal: "Pul yechish", withdrawal_refund: "Yechish qaytarildi", adjustment: "Tuzatish" };
const ROLE = { owner: "Egasi", manager: "Menejer", moderator: "Moderator", finance: "Moliyachi" };
const usr = u => u ? html`${u.name}<small>${u.username ? "@" + u.username : "ID " + u.id}</small>` : html`<span class="muted">Tashqi bozor</span>`;
const gft = g => html`<div class="g"><img src="${g.image}" alt="" loading="lazy"><div>${g.name}<small class="num">#${fmt(g.number)}${g.model ? `, ${g.model}` : ""}</small></div></div>`;
const btn = (act, id, label, cls = "") => html`<button class="btn xs ${cls}" data-act="${act}" data-id="${id}">${label}</button>`;
const R = v => html`<td class="r num">${v}</td>`;

function dialog(title, text, body, yes, danger) {
  return new Promise(res => {
    const d = document.createElement("dialog"); d.innerHTML = html`<form method="dialog"><h3>${title}</h3>${text ? html`<p>${text}</p>` : ""}${body || ""}<div class="acts"><button class="btn sm" value="" formnovalidate>Bekor qilish</button><button class="btn sm ${danger ? "danger" : "primary"}" value="ok">${yes}</button></div></form>`;
    document.body.append(d); moneyInput(d); d.addEventListener("close", () => { res(d.returnValue === "ok" ? Object.fromEntries(new FormData(d.firstChild)) : null); d.remove() });
    d.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.matches("input")) { e.preventDefault(); d.close("ok") } }); d.showModal();
  });
}
const field = (name, label, attrs = "", value = "") => html`<label class="field"><span>${label}</span><input class="input" name="${name}" value="${value}" autocomplete="off" ${raw(attrs)}></label>`;
const reason = (label = "Sabab") => html`<label class="field"><span>${label}</span><textarea class="input" name="reason" required maxlength="500"></textarea></label>`;

// ---------- jadval bo'limlari: ustunlar, qator va amallar bitta joyda
const orders = kind => ({
  path: `/admin/orders/${kind}`, search: "Foydalanuvchi yoki buyurtma raqami",
  filters: { "": "Hammasi", attention: "E'tibor kerak", processing: "Bajarilmoqda", ...(kind === "rentals" && { active: "Faol", returning: "Qaytarilmoqda" }), ...(kind === "sales" && { awaiting_transfer: "Gift kutilmoqda", disputed: "Nizo" }), completed: "Yakunlangan", refunded: "Qaytarilgan" },
  actions: {
    start: async o => await dialog("Ijara boshlansinmi?", "Gift ijarachiga berilganini tekshirgan bo'lsangiz, tasdiqlang. Muddat shu paytdan hisoblanadi.", "", "Gift berildi") && api.post(`/admin/orders/${kind}/${o.id}`, { action: "start" }),
    complete: async o => await dialog("Yakunlansinmi?", kind === "rentals" ? "Gift qaytgan bo'lsin. Egasiga puli o'tadi." : "Xaridor buyurtmani olgan bo'lsin. Pul sotuvchiga o'tadi, ortga qaytmaydi.", "", "Yakunlash") && api.post(`/admin/orders/${kind}/${o.id}`, { action: "complete" }),
    refund: async o => { const v = await dialog("Pul qaytarilsinmi?", `${som(o.total || o.price)} xaridor balansiga qaytadi.${o.provider_ref ? " Diqqat: TON to'lovi yuborilgan bo'lishi mumkin, avval hamyonni tekshiring." : ""}`, reason(), "Pulni qaytarish", true); return v && api.post(`/admin/orders/${kind}/${o.id}`, { action: "refund", reason: v.reason }) },
  },
});
const orderActs = (o, kind) => !can("orders.edit") ? "" : html`<div class="acts">${kind === "rentals" && ["processing", "needs_review"].includes(o.status) && o.fulfillment !== "simulated" ? btn("start", o.id, "Gift berildi", "primary") : ""}${(kind === "rentals" ? ["active", "returning"].includes(o.status) && o.fulfillment !== "marketapp" : !["completed", "refunded"].includes(o.status) && o.fulfillment !== "simulated") ? btn("complete", o.id, "Yakunlash", "primary") : ""}${["completed", "refunded"].includes(o.status) ? "" : btn("refund", o.id, "Qaytarish", "danger")}</div>`;
const note = o => html`${st(o.status)}${o.note ? html`<small class="wrapt">${o.note}</small>` : ""}`;

const LISTS = {
  listings: {
    path: "/admin/listings", search: "Kolleksiya yoki raqam", filters: { "": "Hammasi", pending: "Tasdiq kutmoqda", active: "Faol", featured: "Tanlangan", rented: "Ijarada", sold: "Sotilgan", rejected: "Rad etilgan", removed: "Olib tashlangan" },
    head: ["Gift", "Sotuvchi", "-Sotuv", "-Ijara / kun", "Holat", ""],
    row: l => html`<td>${gft(l.gift)}</td><td>${usr(l.seller)}</td>${R(l.sale_price ? fmt(l.sale_price) : "–")}${R(l.rent_price ? fmt(l.rent_price) : "–")}<td>${st(l.status)}${l.featured ? html`<small>Tanlangan</small>` : ""}${l.description ? html`<small class="wrapt">${l.description}</small>` : ""}</td><td><div class="acts">${l.status === "pending" ? html`${btn("approve", l.id, "Tasdiqlash", "primary")}${btn("reject", l.id, "Rad etish", "danger")}` : l.status === "active" ? html`${btn("feature", l.id, l.featured ? "Tanlangandan olish" : "Tanlanganga")}${l.source === "user" ? btn("price", l.id, "Narx") : ""}${btn("remove", l.id, "Olib tashlash", "danger")}` : ""}</div></td>`,
    actions: {
      approve: l => api.post(`/admin/listings/${l.id}/review`, { action: "approve" }),
      reject: async l => { const v = await dialog("E'lon rad etilsinmi?", "Sabab sotuvchiga yuboriladi.", reason(), "Rad etish", true); return v && api.post(`/admin/listings/${l.id}/review`, { action: "reject", reason: v.reason }) },
      remove: async l => { const v = await dialog("E'lon olib tashlansinmi?", "Sabab sotuvchiga yuboriladi.", reason(), "Olib tashlash", true); return v && api.post(`/admin/listings/${l.id}/review`, { action: "remove", reason: v.reason }) },
      feature: l => api.patch(`/admin/listings/${l.id}`, { featured: !l.featured }),
      price: async l => { const v = await dialog("Narxni o'zgartirish", "Bo'sh qoldirilgan narx e'londan olinadi.", html`<label class="field"><span>Sotuv narxi, so'm</span><input class="input" name="s" data-money inputmode="numeric" value="${l.sale_price ? fmt(l.sale_price) : ""}"></label><label class="field"><span>1 kunlik ijara, so'm</span><input class="input" name="r" data-money inputmode="numeric" value="${l.rent_price ? fmt(l.rent_price) : ""}"></label>`, "Saqlash"); return v && api.patch(`/admin/listings/${l.id}`, { sale_price: digits(v.s) || null, rent_price: digits(v.r) || null }) },
    },
  },
  rentals: { ...orders("rentals"), report: "rentals", head: ["№", "Gift", "Ijarachi", "Egasi", "Muddat", "-Jami", "-Komissiya", "Holat", ""], row: r => html`<td class="num">${r.id}</td><td>${gft(r.gift)}</td><td>${usr(r.renter)}</td><td>${usr(r.owner)}</td><td>${r.days} kun<small>${r.ends_at ? date(r.ends_at) + " gacha" : date(r.created_at)}</small></td>${R(fmt(r.total))}${R(html`${fmt(r.commission)}<small>${r.commission_pct}%</small>`)}<td>${note(r)}</td><td>${orderActs(r, "rentals")}</td>` },
  sales: { ...orders("sales"), report: "sales", head: ["№", "Gift", "Xaridor", "Sotuvchi", "Sana", "-Narx", "-Komissiya", "Holat", ""], row: s => html`<td class="num">${s.id}</td><td>${gft(s.gift)}</td><td>${usr(s.buyer)}</td><td>${usr(s.seller)}</td><td>${date(s.created_at)}</td>${R(fmt(s.price))}${R(html`${fmt(s.commission)}<small>${s.commission_pct}%</small>`)}<td>${note(s)}</td><td>${orderActs(s, "sales")}</td>` },
  shop: { ...orders("shop"), head: ["№", "Mahsulot", "Xaridor", "Kimga", "Sana", "-Narx", "Holat", ""], row: o => html`<td class="num">${o.id}</td><td>${o.title}</td><td>${usr(o.user)}</td><td>${o.product === "gift" ? "O'ziga" : "@" + o.recipient}</td><td>${date(o.created_at)}</td>${R(fmt(o.price))}<td>${note(o)}</td><td>${orderActs(o, "shop")}</td>` },
  users: {
    path: "/admin/users", search: "Ism, username yoki Telegram ID", filters: { "": "Hammasi", banned: "Bloklangan" }, head: ["Foydalanuvchi", "Telegram ID", "-Balans", "Qo'shilgan", "Oxirgi faollik", "Holat", ""],
    row: u => html`<td>${usr(u)}</td><td class="num">${u.telegram_id}</td>${R(fmt(u.balance))}<td>${date(u.created_at, false)}</td><td>${date(u.last_seen_at)}</td><td>${st(u.banned ? "banned" : "active")}${u.ban_reason ? html`<small class="wrapt">${u.ban_reason}</small>` : ""}</td><td><div class="acts">${can("balance.adjust") ? btn("balance", u.id, "Balans") : ""}${can("users.edit") ? u.banned ? btn("unban", u.id, "Blokdan chiqarish") : btn("ban", u.id, "Bloklash", "danger") : ""}</div></td>`,
    actions: {
      ban: async u => { const v = await dialog(`${u.name} bloklansinmi?`, "Ilovaga kira olmaydi, e'lonlari bozordan olinadi.", reason(), "Bloklash", true); return v && api.post(`/admin/users/${u.id}/ban`, v) }, unban: u => api.post(`/admin/users/${u.id}/unban`),
      balance: async u => { const v = await dialog("Balansni tuzatish", `Hozir ${som(u.balance)}. Ayirish uchun oldiga minus qo'ying.`, html`${field("amount", "Summa, so'm", "required")}${reason("Sabab (jurnalga yoziladi)")}`, "Saqlash"); return v && api.post(`/admin/users/${u.id}/balance`, { amount: (/^\s*[-−]/.test(v.amount) ? -1 : 1) * digits(v.amount), reason: v.reason }) },
    },
  },
  payments: {
    path: "/admin/payments", search: "Foydalanuvchi yoki tranzaksiya", report: "payments", filters: { "": "Hammasi", paid: "To'langan", flagged: "Shubhali", created: "To'lanmagan", pending: "Kutilmoqda", refunded: "Qaytarilgan", cancelled: "Bekor qilingan" }, head: ["№", "Foydalanuvchi", "Usul", "Tranzaksiya", "Sana", "-Summa", "Holat", ""],
    row: p => html`<td class="num">${p.id}</td><td>${usr(p.user)}</td><td>${{ test: "Test", click: "Click", payme: "Payme", stars: "Stars" }[p.provider]}${p.stars ? html`<small>${p.stars} Stars</small>` : ""}</td><td class="wrapt">${p.external_id || "–"}</td><td>${date(p.paid_at || p.created_at)}</td>${R(fmt(p.amount))}<td>${st(p.status)}${p.flagged ? html`<small class="st r1">${p.flagged}</small>` : ""}</td><td>${can("payments.edit") ? html`<div class="acts">${p.flagged ? btn("unflag", p.id, "Tekshirildi") : ""}${p.status === "paid" && p.provider !== "payme" ? btn("refund", p.id, "Qaytarish", "danger") : ""}</div>` : ""}</td>`,
    actions: { unflag: p => api.post(`/admin/payments/${p.id}/unflag`), refund: async p => { const v = await dialog("To'lov qaytarilsinmi?", `${som(p.amount)} foydalanuvchi balansidan yechiladi.`, reason(), "Qaytarish", true); if (!v) return; const r = await api.post(`/admin/payments/${p.id}/refund`, v); if (r.hint) toast(r.hint); return r } },
  },
  withdrawals: {
    path: "/admin/withdrawals", search: "Foydalanuvchi", filters: { "": "Hammasi", pending: "Yangi", approved: "Tasdiqlangan", paid: "O'tkazilgan", rejected: "Rad etilgan" }, head: ["№", "Foydalanuvchi", "Karta", "Sana", "-Summa", "Holat", ""],
    row: w => html`<td class="num">${w.id}</td><td>${usr(w.user)}</td><td class="num">${w.card.replace(/(\d{4})(?=\d)/g, "$1 ")}<small>${w.holder}</small></td><td>${date(w.created_at)}</td>${R(fmt(w.amount))}<td>${note(w)}</td><td><div class="acts">${w.status === "pending" ? btn("approve", w.id, "Tasdiqlash", "primary") : w.status === "approved" ? btn("paid", w.id, "Pul o'tkazildi", "primary") : ""}${["pending", "approved"].includes(w.status) ? btn("reject", w.id, "Rad etish", "danger") : ""}</div></td>`,
    actions: { approve: w => api.post(`/admin/withdrawals/${w.id}`, { action: "approve" }), paid: async w => await dialog("Pul kartaga o'tkazildimi?", `${som(w.amount)} haqiqatan o'tkazilgan bo'lsa, tasdiqlang.`, "", "Ha, o'tkazildi") && api.post(`/admin/withdrawals/${w.id}`, { action: "paid" }), reject: async w => { const v = await dialog("So'rov rad etilsinmi?", "Pul foydalanuvchi balansiga qaytadi.", reason(), "Rad etish", true); return v && api.post(`/admin/withdrawals/${w.id}`, { action: "reject", ...v }) } },
  },
  transactions: { path: "/admin/transactions", search: "Foydalanuvchi", filters: { "": "Hammasi", ...KIND }, head: ["№", "Foydalanuvchi", "Turi", "Izoh", "Sana", "-Summa", "-Balans"], row: t => html`<td class="num">${t.id}</td><td>${usr(t.user)}</td><td>${KIND[t.kind] || t.kind}</td><td class="wrapt">${t.note}</td><td>${date(t.created_at)}</td>${R(html`<span class="st ${t.amount > 0 ? "g1" : ""}">${t.amount > 0 ? "+" : ""}${fmt(t.amount)}</span>`)}${R(fmt(t.balance_after))}` },
  collections: { path: "/admin/collections", search: "Kolleksiya nomi", head: ["Kolleksiya", "Telegram manzili", "Holat", ""], row: c => html`<td><div class="g"><img src="/api/img/collection/${c.slug}" alt="" loading="lazy">${c.name}</div></td><td class="muted">t.me/nft/${c.slug}</td><td>${c.active ? st("active") : html`<span class="st">Yashirilgan</span>`}</td><td><div class="acts">${btn("toggle", c.id, c.active ? "Yashirish" : "Ko'rsatish")}</div></td>`, actions: { toggle: c => api.post(`/admin/collections/${c.id}/toggle`) } },
  news: {
    path: "/admin/announcements", head: ["Sarlavha", "Matn", "Sana", "Holat", ""], row: a => html`<td><b>${a.title}</b></td><td class="wrapt">${a.body}</td><td>${date(a.created_at)}</td><td>${a.active ? st("active") : html`<span class="st">Yashirilgan</span>`}</td><td><div class="acts">${btn("toggle", a.id, a.active ? "Yashirish" : "Ko'rsatish")}</div></td>`, actions: { toggle: a => api.post(`/admin/announcements/${a.id}/toggle`) },
    add: ["Yangi e'lon", async () => { const v = await dialog("Yangi e'lon", "Bozor sahifasining tepasida chiqadi.", html`${field("title", "Sarlavha", "required maxlength=160")}<label class="field"><span>Matn</span><textarea class="input" name="body" maxlength="2000"></textarea></label><label class="check"><input type="checkbox" name="push">Botda hammaga yuborish</label>`, "Joylash"); return v && api.post("/admin/announcements", { title: v.title, body: v.body, push: !!v.push }) }],
  },
  support: { path: "/admin/support", filters: { "": "Hammasi", open: "Yangi", closed: "Javob berilgan" }, head: ["Foydalanuvchi", "Murojaat", "Sana", "Holat", ""], row: t => html`<td>${usr(t.user)}</td><td class="wrapt">${t.message}${t.reply ? html`<small>Javob: ${t.reply}</small>` : ""}</td><td>${date(t.created_at)}</td><td>${st(t.status)}</td><td><div class="acts">${t.status === "open" ? btn("reply", t.id, "Javob berish", "primary") : ""}</div></td>`, actions: { reply: async t => { const v = await dialog("Javob yozish", t.message, reason("Javob"), "Yuborish"); return v && api.post(`/admin/support/${t.id}/reply`, v) } } },
  admins: {
    path: "/admin/admins", head: ["Admin", "Telegram ID", "Rol", "Qo'shilgan", ""], row: a => html`<td>${usr(a.user)}</td><td class="num">${a.telegram_id}</td><td>${ROLE[a.role]}</td><td>${date(a.created_at, false)}</td><td><div class="acts">${a.user.id === me.id ? "" : btn("drop", a.id, "O'chirish", "danger")}</div></td>`, actions: { drop: async a => await dialog(`${a.user.name} adminlikdan olinsinmi?`, "Panelga kira olmay qoladi.", "", "O'chirish", true) && api.del(`/admin/admins/${a.id}`) },
    add: ["Admin qo'shish", async () => { const v = await dialog("Admin qo'shish", "Bu odam avval botni ochgan bo'lishi kerak.", html`${field("id", "Telegram ID", "required inputmode=numeric")}<label class="field"><span>Rol</span><select class="input" name="role"><option value="moderator">Moderator: e'lonlar, foydalanuvchilar, yordam</option><option value="finance">Moliyachi: to'lovlar va pul yechish</option><option value="manager">Menejer: adminlardan tashqari hammasi</option><option value="owner">Egasi: to'liq huquq</option></select></label>`, "Qo'shish"); return v && api.post("/admin/admins", { telegram_id: digits(v.id), role: v.role }) }],
  },
  audit: { path: "/admin/audit", search: "Amal nomi", head: ["Kim", "Amal", "Obyekt", "Tafsilot", "IP", "Sana"], row: a => html`<td>${a.actor ? usr(a.actor) : html`<span class="muted">Tizim</span>`}</td><td>${a.action}</td><td>${a.entity} ${a.entity_id}</td><td class="wrapt"><small>${Object.keys(a.data).length ? JSON.stringify(a.data) : ""}</small></td><td>${a.ip || "–"}</td><td>${date(a.created_at)}</td>` },
};
const head = (title, right = "") => html`<div class="head"><button id="burger" aria-label="Menyu">${icon("menu")}</button><h1>${title}</h1>${right}</div>`;

async function list(el, name, title, query) {
  const L = LISTS[name], q = { page: 1, status: query || "", q: "" }; let rows = [], run = 0, t;
  el.innerHTML = html`${head(title, html`${L.report && can("payments.view") ? html`<button class="btn sm" data-csv>Hisobot (CSV)</button>` : ""}${L.add ? html`<button class="btn sm primary" data-add>${icon("plus")}${L.add[0]}</button>` : ""}`)}
    ${L.search || L.filters ? html`<div class="tools">${L.search ? html`<input class="input" type="search" placeholder="${L.search}" aria-label="Qidirish">` : ""}${L.filters ? html`<select class="input" aria-label="Holat">${Object.entries(L.filters).map(([k, v]) => html`<option value="${k}" ${k === q.status ? "selected" : ""}>${v}</option>`)}</select>` : ""}</div>` : ""}<div data-t></div>`;
  const load = async () => {
    const my = ++run, r = await api.get(`${L.path}?${new URLSearchParams(q)}`); if (my !== run) return; rows = r.items;
    el.querySelector("[data-t]").innerHTML = html`<div class="tablebox">${rows.length ? html`<table><thead><tr>${L.head.map(h => html`<th class="${h[0] === "-" ? "r" : ""}">${h.replace(/^-/, "")}</th>`)}</tr></thead><tbody>${rows.map(x => html`<tr>${L.row(x)}</tr>`)}</tbody></table>` : html`<div class="none">Bu yerda hozircha yozuv yo'q</div>`}</div><div class="pager"><span class="num">Jami ${fmt(r.total)}</span>${r.pages > 1 ? html`<button class="btn xs" data-p="${r.page - 1}" ${r.page < 2 ? "disabled" : ""}>Oldingi</button><b class="num">${r.page} / ${r.pages}</b><button class="btn xs" data-p="${r.page + 1}" ${r.page >= r.pages ? "disabled" : ""}>Keyingi</button>` : ""}</div>`;
  };
  const safe = () => load().catch(e => toast(e.message, false));
  on(el, "input", "[type=search]", i => { clearTimeout(t); t = setTimeout(() => { q.q = i.value; q.page = 1; safe() }, 300) }); on(el, "change", ".tools select", s => { q.status = s.value; q.page = 1; safe() });
  on(el, "click", "[data-p]", b => { q.page = +b.dataset.p; safe() });
  on(el, "click", "[data-act]", b => busy(b, async () => { const r = await L.actions[b.dataset.act](rows.find(x => x.id == b.dataset.id)); if (r) { toast("Saqlandi"); await load(); counts() } }));
  on(el, "click", "[data-add]", b => busy(b, async () => { if (await L.add[1]()) { toast("Saqlandi"); await load() } }));
  on(el, "click", "[data-csv]", b => busy(b, async () => { const r = await fetch(`/api/admin/reports/${L.report}.csv?days=30`, { headers: { Authorization: `Bearer ${api.token}` } }); if (!r.ok) throw new ApiError("Hisobot tayyorlanmadi"); const a = document.createElement("a"); a.href = URL.createObjectURL(await r.blob()); a.download = `${L.report}-30kun.csv`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000) }));
  await load();
}

async function home(el) {
  let days = 30;
  const draw = async () => {
    const s = await api.get(`/admin/stats?days=${days}`), T = s.totals; queue = s.queue; badges();
    const K = [["Foydalanuvchilar", fmt(T.users)], ["Faol (7 kun)", fmt(T.active_users)], ["Giftlar", fmt(T.gifts)], ["Faol e'lonlar", fmt(T.active_listings)], ["Aylanma", som(T.turnover)], ["Komissiya daromadi", som(T.commission)], ["Yakunlangan sotuvlar", fmt(T.sales)], ["Faol ijaralar", fmt(T.active_rentals)]];
    const Q = { listings: ["ta e'lon tasdiq kutmoqda", "listings/pending"], withdrawals: ["ta pul yechish so'rovi", "withdrawals"], rentals: ["ta ijara e'tibor talab qiladi", "rentals/attention"], sales: ["ta sotuvda muammo", "sales/attention"], shop: ["ta do'kon buyurtmasi", "shop/attention"], payments: ["ta shubhali to'lov", "payments/flagged"], support: ["ta yangi murojaat", "support/open"] };
    const todo = Object.entries(Q).filter(([k]) => queue[k]), max = Math.max(1, ...s.top_collections.map(c => c.volume));
    el.innerHTML = html`${head("Umumiy", html`<select class="input" style="width:auto;min-height:42px;padding-block:8px" aria-label="Davr">${[7, 30, 90].map(d => html`<option value="${d}" ${d === days ? "selected" : ""}>${d} kun</option>`)}</select>`)}
      ${todo.length ? html`<div class="todo">${todo.map(([k, [t, h]]) => html`<a href="#/${h}"><b class="num">${queue[k]}</b>${t}</a>`)}</div>` : ""}<div class="kpis">${K.map(([k, v]) => html`<div><span>${k}</span><b class="num">${v}</b></div>`)}</div>
      <div class="box"><h2>Aylanma</h2><p class="muted">Yakunlangan bitimlar, kuniga so'mda</p><div data-c1></div></div>
      <div class="cols"><div class="box"><h2>Komissiya daromadi</h2><p class="muted">Platforma ishlab topgani, kuniga so'mda</p><div data-c2></div></div><div class="box"><h2>Eng ko'p aylanma</h2><p class="muted">Kolleksiyalar, ${days} kun</p>${s.top_collections.length ? s.top_collections.map(c => html`<div class="bar"><span>${c.name}</span><b class="num">${short(c.volume)}</b><u style="width:${Math.max(2, c.volume / max * 100)}%"></u></div>`) : html`<div class="none">Hali bitim yo'q</div>`}</div></div>
      <div class="box"><h2>Yangi foydalanuvchilar</h2><p class="muted">Kuniga qo'shilganlar</p><div data-c3></div></div>`;
    area(el.querySelector("[data-c1]"), s.series, [["sales", "Sotuv", "#E8590F"], ["rentals", "Ijara", "#1FA34F"], ["shop", "Do'kon", "#5B8DEF"]]);
    area(el.querySelector("[data-c2]"), s.series, [["commission", "Komissiya", "#E8590F"]]); area(el.querySelector("[data-c3]"), s.series, [["users", "Yangi", "#5B8DEF"]], fmt);
  };
  on(el, "change", "select", s => { days = +s.value; draw().catch(e => toast(e.message, false)) });
  await draw();
}

async function settings(el) {
  const s = await api.get("/admin/settings"), edit = can("settings.edit"), groups = [...new Set(s.map(x => x.group))], unit = { pct: ", %", som: ", so'm" };
  el.innerHTML = html`${head("Komissiya va sozlamalar", edit ? html`<button class="btn sm" data-sync>${icon("refresh")}Tashqi bozorni yangilash</button>` : "")}<p class="muted">Yangi komissiya faqat keyingi bitimlarga qo'llanadi, ochiq bitimlar eski foizda qoladi.</p><form>${groups.map(g => html`<div class="box"><h2>${g}</h2><div class="setg">${s.filter(x => x.group === g).map(x => x.type === "bool" ? html`<label class="check"><input type="checkbox" name="${x.key}" ${x.value ? "checked" : ""} ${edit ? "" : "disabled"}>${x.label}</label>` : html`<label class="field"><span>${x.label}${unit[x.type] || ""}</span><input class="input num" name="${x.key}" value="${x.type === "som" ? fmt(x.value) : x.value}" ${x.type === "som" ? "data-money" : ""} inputmode="${{ pct: "decimal", text: "text" }[x.type] || "numeric"}" ${edit ? "" : "disabled"}></label>`)}</div></div>`)}${edit ? html`<div class="save"><button class="btn primary">O'zgarishlarni saqlash</button></div>` : ""}</form>`;
  const f = el.querySelector("form"); moneyInput(f);
  f.addEventListener("submit", e => { e.preventDefault(); busy(f.querySelector(".save button"), async () => {
    const ch = {}; for (const x of s) { const i = f.elements[x.key], v = x.type === "bool" ? i.checked : x.type === "text" ? i.value.trim() : x.type === "som" ? digits(i.value) : i.value.trim().replace(",", "."); if (String(v) !== String(x.value)) ch[x.key] = v }
    if (!Object.keys(ch).length) return toast("O'zgarish yo'q"); await api.put("/admin/settings", ch); toast("Sozlamalar saqlandi"); route();
  }) });
  on(el, "click", "[data-sync]", b => busy(b, async () => { const r = await api.post("/admin/sync"); toast(`Yangilandi: ${r.marketapp ?? 0} ta e'lon, ${r.star_gifts ?? 0} ta oddiy Gift`) }));
}

const badges = () => root.querySelectorAll("aside a[data-q]").forEach(a => { a.querySelector("em")?.remove(); const n = queue[a.dataset.q]; if (n) a.insertAdjacentHTML("beforeend", html`<em class="num">${n}</em>`) });
const counts = async () => { if (can("stats")) { queue = (await api.get("/admin/stats?days=7").catch(() => ({ queue: {} }))).queue; badges() } };

async function route() {
  const [name = "home", sub] = location.hash.replace(/^#\/?/, "").split("/"), item = NAV.find(n => n[0] === name && can(n[3])) || NAV.find(n => can(n[3]));
  root.querySelectorAll("aside a").forEach(a => a.classList.toggle("on", a.dataset.n === item[0])); root.querySelector("aside").classList.remove("open");
  const el = document.createElement("main"); root.querySelector("main").replaceWith(el); scrollTo(0, 0); el.innerHTML = html`${head(item[1])}<div class="none">Yuklanmoqda…</div>`;
  try { await (item[0] === "home" ? home(el) : item[0] === "settings" ? settings(el) : list(el, item[0], item[1], sub)) } catch (e) { if (el.isConnected) el.innerHTML = html`${head(item[1])}<div class="box none">${e.message}<br><br><button class="btn" data-again>Qayta urinish</button></div>`; on(el, "click", "[data-again]", route) }
}
function shell() {
  root.className = ""; root.innerHTML = html`<aside><div class="brand">${me.app_name}</div>${NAV.filter(n => can(n[3])).map(([id, t, i, , q]) => html`<a href="#/${id}" data-n="${id}" ${q ? "data-q=" + q : ""}>${icon(i)}${t}</a>`)}<div class="foot">${me.name}, ${ROLE[me.role]}${me.test_mode ? html`<br><span style="color:#FFB27E">Test rejimi</span>` : ""}<br><a href="#" data-exit style="padding:0">Chiqish</a></div></aside><main></main>`;
  on(root, "click", "#burger", () => root.querySelector("aside").classList.add("open"));
  root.addEventListener("click", e => { if (!e.target.closest("aside,#burger")) root.querySelector("aside")?.classList.remove("open") });
  on(root, "click", "[data-exit]", (_, e) => { e.preventDefault(); api.token = null; login() });
  window.onhashchange = route; route(); if (!/^#?\/?(home)?$/.test(location.hash)) counts();
}
async function login(msg) {
  window.onhashchange = null; root.className = "solo"; const demo = await api.get("/auth/demo").catch(() => null);
  root.innerHTML = html`<div class="box" style="max-width:400px;text-align:center;padding:30px"><h2 style="font-size:20px">Admin panel</h2><p class="muted" style="margin:8px 0 18px">${msg || "Kirish uchun botga /admin buyrug'ini yuboring va kelgan havolani oching."}</p>${demo ? html`<button class="btn primary wide" data-demo>Demo admin bo'lib kirish</button>` : ""}</div>`;
  root.querySelector("[data-demo]")?.addEventListener("click", e => busy(e.currentTarget, async () => { api.token = (await api.post("/auth/demo", { telegram_id: 1002 })).token; await enter() }));
}
async function enter() { try { me = await api.get("/admin/me"); shell() } catch (e) { api.token = null; await login(e.message) } }
(async () => {
  const code = location.hash.match(/^#code=(.+)$/)?.[1];
  try {
    if (code) { history.replaceState(null, "", location.pathname); api.token = (await api.post("/auth/code", { code })).token }
    else if (!api.token && tg?.initData) api.token = (await api.post("/auth/telegram", { init_data: tg.initData })).token;
  } catch (e) { return login(e.message === "Qayta kiring" ? "Havola eskirgan. Botga /admin yuborib, yangisini oling." : e.message) }
  api.token ? await enter() : await login();
})();
