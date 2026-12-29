import { html, icon, som, fmt, on, busy } from "../ui.js";
import { date, toast } from "/shared/core.js";
import { api, haptic, openLink, refreshMe, state } from "../ctx.js";
import { empty, lines, ring, sheet, st, sub, success, testNote, tick, timer } from "../ui.js";
import { bindHeader, catalog, header } from "./market.js";

export const rentalRow = r => html`<a class="deal" href="#/rental/${r.id}">${ring(r)}<div><b>${r.gift.name} <span class="muted num">#${fmt(r.gift.number)}</span></b>${r.status === "active" ? timer(r.ends_at) : st("rental", r.status)}<span class="sub num">${r.role === "owner" ? html`Sizga ${som(r.owner_amount)}` : html`${r.days} kun, ${som(r.total)}`}</span></div></a>`;
const OPEN = ["processing", "needs_review", "active", "returning"];

export async function page(root) {
  root.innerHTML = html`${header("Ijara")}${testNote()}<div class="seg" role="tablist"><button class="on" data-t="find">Ochiq<em class="num" data-n="find"></em></button><button data-t="busy">Band<em class="num" data-n="busy"></em></button><button data-t="mine">Mening<em class="num" data-n="mine"></em></button></div><div data-body></div>`;
  bindHeader(root); const body = root.querySelector("[data-body]"); let stop, run = 0;
  const show = async t => {
    const my = ++run; stop?.(); stop = null; root.querySelectorAll("[data-t]").forEach(b => b.classList.toggle("on", b.dataset.t === t));
    const box = document.createElement("div"); body.replaceChildren(box);
    if (t !== "mine") { const s = await catalog(box, "rent", t === "busy"); my === run ? stop = s : s(); return }
    box.innerHTML = lines();
    try {
      const all = await api.get("/rentals"); if (my !== run) return;
      const now = all.filter(r => OPEN.includes(r.status)), old = all.filter(r => !OPEN.includes(r.status));
      box.innerHTML = html`${now.length ? now.map(rentalRow) : empty("clock", "Faol ijara yo'q", "Giftni bir kundan boshlab ijaraga olish mumkin", html`<button class="btn primary" data-t="find">Gift tanlash</button>`)}${old.length ? html`<h2>Tarix</h2>${old.map(rentalRow)}` : ""}`;
      tick();
    } catch (e) { if (my === run) box.innerHTML = empty("find", "Ochilmadi", e.message, html`<button class="btn" data-t="${t}">Qayta urinish</button>`) }
  };
  on(root, "click", "[data-t]", b => { haptic(); show(b.dataset.t) });
  const count = (k, p) => p.then(n => { root.querySelector(`[data-n="${k}"]`).textContent = fmt(n) }).catch(() => { });
  count("find", api.get("/listings?mode=rent&limit=1").then(r => r.total)); count("busy", api.get("/listings?mode=rent&busy=true&limit=1").then(r => r.total));
  count("mine", api.get("/rentals").then(r => r.filter(x => OPEN.includes(x.status)).length));
  await show("find");
  return () => { run++; stop?.() };
}

export const rate = (type, id) => sheet(html`<div class="center"><h3>Bitimni baholang</h3><div class="stars">${[1, 2, 3, 4, 5].map(n => html`<button data-s="${n}" aria-label="${n} baho">${icon("star")}</button>`)}</div></div><label class="field"><span>Izoh (ixtiyoriy)</span><input class="input" id="c" maxlength="300"></label><div class="acts"><button class="btn primary" data-go disabled>Baho berish</button></div>`, (b, close) => {
  let score = 0;
  on(b, "click", "[data-s]", x => { score = +x.dataset.s; haptic(); b.querySelectorAll("[data-s]").forEach(y => y.classList.toggle("on", +y.dataset.s <= score)); b.querySelector("[data-go]").disabled = false });
  on(b, "click", "[data-go]", x => busy(x, async () => { await api.post("/ratings", { ref_type: type, ref_id: +id, score, comment: b.querySelector("#c").value.trim() }); toast("Rahmat, baho saqlandi"); close() }));
});

/** Bitim holatini kuzatadi va o'zgarganda qayta chizadi. */
export function watch(load, draw, waiting) {
  let alive = true, last;
  const loop = async first => {
    if (!alive) return;
    try { const d = await load(); if (!alive) return; const k = JSON.stringify([d.status, d.display_status, d.marked_sent]); if (k !== last) { draw(d, last === undefined ? null : JSON.parse(last)[0]); last = k } setTimeout(loop, waiting(d) ? 2000 : 20000) }
    catch (e) { if (first === true) throw e; setTimeout(loop, 5000) }
  };
  return loop(true).then(() => () => { alive = false });
}

export async function detail(root, id) {
  root.innerHTML = html`${sub("Ijara")}${lines(1, 260)}${lines(1, 160)}`;
  const TEXT = { processing: "Gift tayyorlanmoqda. Bu odatda bir necha soniyadan bir necha daqiqagacha davom etadi.", needs_review: "Operator bitimni tekshirmoqda. Pulingiz xavfsiz: Gift berilmasa, qaytariladi.", returning: "Muddat tugadi, Gift egasiga qaytmoqda.", completed: "Ijara tugadi, Gift egasiga qaytdi.", refunded: "Ijara bekor qilindi va pul balansingizga qaytdi." };
  let r;
  on(root, "click", "[data-show]", b => busy(b, async () => {
    const x = await api.post(`/rentals/${id}/display`);
    if (x.status === "connect") return connect(x.link, id);
    await success("Gift profilingizda", x.simulated ? "Test rejimi: haqiqiy profilda ko'rinmaydi" : "Telegram profilingizni ochib ko'ring"); state.reload();
  }));
  on(root, "click", "[data-rate]", () => rate("rental", id)); on(root, "click", "[data-tg]", () => openLink(r.gift.link));
  return watch(() => api.get(`/rentals/${id}`), (d, before) => {
    r = d; const mine = r.role === "renter";
    root.innerHTML = html`${sub("Ijara")}${ring(r, "big")}<h1 class="title center">${r.gift.name} <span class="num">#${fmt(r.gift.number)}</span></h1>
      ${r.status === "active" ? html`<div class="center muted" style="margin-top:8px">Qolgan vaqt</div>${timer(r.ends_at, "big")}` : html`<div class="center">${st("rental", r.status)}<p class="muted" style="max-width:320px;margin:6px auto 0">${r.note || TEXT[r.status]}</p></div>`}
      ${r.status === "active" && mine ? r.fulfillment === "manual" ? html`<div class="note">${icon("shield")}<span>Muddat tugagach operator Giftni qaytarib oladi. Uni sotmang va boshqaga o'tkazmang.</span></div>` : r.display_status === "shown" ? html`<div class="note">${icon("check")}<span>${r.fulfillment === "simulated" ? "Test rejimi: Gift profilda ko'rsatilgan deb belgilandi, haqiqatda ko'rinmaydi." : "Gift Telegram profilingizda. Muddat tugagach o'zi yechiladi."}</span></div>` : html`<button class="btn primary wide" style="margin-top:18px" data-show>${icon("user")}Profilimda ko'rsatish</button>` : ""}
      <div class="panel"><div class="kv"><span>Muddat</span><span>${r.days} kun</span></div>${r.starts_at ? html`<div class="kv"><span>Boshlandi</span><span>${date(r.starts_at)}</span></div><div class="kv"><span>${r.status === "completed" ? "Tugadi" : "Tugaydi"}</span><span>${date(r.ends_at)}</span></div>` : ""}<div class="kv"><span>Kunlik narx</span><span class="num">${som(r.daily_price)}</span></div><div class="kv sum"><span>Jami</span><span class="num">${som(r.total)}</span></div>${mine ? "" : html`<div class="kv"><span>Komissiya</span><span class="num">${som(r.commission)}</span></div><div class="kv"><span>Sizga</span><span class="num">${som(r.owner_amount)}</span></div>`}</div>
      <div class="acts">${r.status === "completed" ? html`<button class="btn" data-rate>${icon("star")}Baho berish</button>` : ""}<button class="btn" data-tg>${icon("link")}Telegramda ko'rish</button></div>`;
    tick();
    if (before === "processing" && r.status === "active") { refreshMe().catch(() => { }); success("Ijara boshlandi", `${r.gift.name} ${r.days} kun sizniki`, "Zo'r") }
  }, d => d.status === "processing" || d.status === "returning");
}

const connect = (link, id) => sheet(html`<h3>Telegram'ni ulang</h3><p>Gift profilingizda ko'rinishi uchun Fragment'ga kirishni tasdiqlang. Bir marta qilinadi.</p><div class="acts"><button class="btn primary" data-go>Tasdiqlashni ochish</button><button class="btn" data-copy>Havolani nusxalash</button></div><p class="muted center" style="margin-top:14px" data-s></p>`, (b, close) => {
  on(b, "click", "[data-copy]", async () => { await navigator.clipboard.writeText(link); toast("Havola nusxalandi") });
  on(b, "click", "[data-go]", () => { openLink(link); b.querySelector("[data-s]").textContent = "Tasdiqlashingiz kutilmoqda…" });
  const t = setInterval(async () => {
    if (!b.isConnected) return clearInterval(t);
    const s = await api.get("/telegram-connection").catch(() => ({}));
    if (["confirmed", "ready"].includes(s.status)) { clearInterval(t); try { await api.post(`/rentals/${id}/display`); close(); await success("Gift profilingizda", "Telegram profilingizni ochib ko'ring"); state.reload() } catch (e) { toast(e.message, false); close() } }
  }, 2500);
});
