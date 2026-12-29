import { html, icon, som, fmt, on, busy, uid } from "../ui.js";
import { digits } from "/shared/core.js";
import { api, haptic, state } from "../ctx.js";
import { empty, lines, sheet, st, sub, success, testNote } from "../ui.js";
import { order } from "./pay.js";

export async function page(root, tab = "stars") {
  root.innerHTML = html`${sub("Do'kon")}${lines(3, 100)}`;
  const s = await api.get("/shop"), key = uid(); let qty = 100, months = 3;
  root.innerHTML = html`${sub("Do'kon")}${testNote()}<div class="seg">${[["stars", "Stars"], ["premium", "Premium"], ["gifts", "Giftlar"]].map(([k, t]) => html`<button data-t="${k}">${t}</button>`)}</div><div data-body></div><h2>Buyurtmalarim</h2><div data-orders>${lines(1, 60)}</div>`;
  const body = root.querySelector("[data-body]"), me = state.me.username || "";
  const to = html`<label class="field"><span>Kimga (Telegram username)</span><input class="input" id="to" value="${me ? "@" + me : ""}" placeholder="@username" autocapitalize="none" autocomplete="off" maxlength="33"></label>`;
  const buy = async (b, product, quantity, total, title, extra = {}) => busy(b, async () => { const r = await order("/shop/orders", { product, quantity, recipient: root.querySelector("#to")?.value || "", idempotency_key: `${key}-${Date.now()}`, ...extra }, total); if (r) { await success("Buyurtma qabul qilindi", `${title} tez orada yetkaziladi`); orders() } });
  const draw = () => {
    root.querySelectorAll("[data-t]").forEach(b => b.classList.toggle("on", b.dataset.t === tab));
    if (!s.enabled) return body.innerHTML = empty("box", "Do'kon yopiq", "Birozdan keyin qaytib keling");
    if (tab === "stars") {
      body.innerHTML = html`<div class="quick">${s.stars.map(n => html`<button class="chip num" data-q="${n}">${icon("star")}${fmt(n)}</button>`)}</div><label class="field"><span>Stars soni</span><input class="input num" id="qty" inputmode="numeric" value="${qty}"><small>50 dan 100 000 gacha, 1 Star ${som(s.star_price)}</small></label>${to}<button class="btn primary wide" data-stars></button>`;
      const sync = () => { root.querySelectorAll("[data-q]").forEach(b => b.classList.toggle("on", +b.dataset.q === qty)); const b = root.querySelector("[data-stars]"); b.textContent = `${som(qty * s.star_price)} to'lash`; b.disabled = qty < 50 || qty > 100000 };
      body.oninput = e => { if (e.target.id === "qty") { qty = digits(e.target.value); sync() } }; body.sync = sync; sync();
    } else if (tab === "premium") {
      body.innerHTML = html`<div class="opts" style="margin-bottom:14px">${Object.entries(s.premium).map(([m, p]) => html`<button class="opt ${+m === months ? "on" : ""}" data-m="${m}">${icon("gem")}<span><b>${m} oy</b><small class="num">oyiga ${som(Math.round(p / m))}</small></span><b class="num">${som(p)}</b></button>`)}</div>${to}<button class="btn primary wide" data-prem>${som(s.premium[months])} to'lash</button>`;
    } else body.innerHTML = s.gifts.length ? html`<p class="muted" style="margin-bottom:12px">Oddiy Telegram Giftlari o'zingizga yuboriladi, keyin istagan odamingizga sovg'a qilasiz.</p><div class="emoji">${s.gifts.map(g => html`<button data-g="${g.id}"><span>${g.emoji}</span><b class="num">${som(g.price)}</b><small class="num">${g.stars} Stars</small></button>`)}</div>` : empty("box", "Giftlar yangilanmoqda", "Birozdan keyin qaytib keling");
  };
  on(root, "click", "[data-t]", b => { tab = b.dataset.t; haptic(); draw() });
  on(root, "click", "[data-q]", b => { qty = +b.dataset.q; root.querySelector("#qty").value = qty; haptic(); body.sync() });
  on(root, "click", "[data-m]", b => { months = +b.dataset.m; const v = root.querySelector("#to").value; haptic(); draw(); root.querySelector("#to").value = v });
  on(root, "click", "[data-stars]", b => buy(b, "stars", qty, qty * s.star_price, `${fmt(qty)} Stars`));
  on(root, "click", "[data-prem]", b => buy(b, "premium", months, s.premium[months], `Premium ${months} oy`));
  on(root, "click", "[data-g]", async b => {
    const g = s.gifts.find(x => x.id == b.dataset.g);
    if (await sheet(html`<div class="center"><div style="font-size:84px;line-height:1.2">${g.emoji}</div><h3>${som(g.price)}</h3><p class="muted">Gift Telegram profilingizga keladi</p></div><div class="acts"><button class="btn primary" data-y>Sotib olish</button></div>`, (x, close) => on(x, "click", "[data-y]", () => close(true)))) buy(b, "gift", 1, g.price, "Gift", { star_gift_id: g.id });
  });
  const orders = async () => { const r = await api.get("/shop/orders"), box = root.querySelector("[data-orders]"); box.innerHTML = r.length ? html`${r.map(o => html`<div class="tx"><div>${o.title}<small>${o.product === "gift" ? "O'zimga" : "@" + o.recipient}</small></div><div style="text-align:right"><b class="num">${som(o.price)}</b><br>${st("money", o.status)}</div></div>`)}` : html`<p class="muted">Hali buyurtma yo'q</p>`; if (r.some(o => o.status === "processing") && box.isConnected) setTimeout(() => box.isConnected && orders(), 3000) };
  draw(); await orders();
}
