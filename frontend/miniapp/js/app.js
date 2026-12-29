import { html, icon, on, toast } from "/shared/core.js";
import { api, fail, haptic, inTelegram, login, refreshMe, state, tg } from "./ctx.js";
import { bindCards, errorBox } from "./ui.js";
import * as market from "./pages/market.js";
import * as rent from "./pages/rent.js";
import * as sell from "./pages/sell.js";
import * as top from "./pages/top.js";
import * as profile from "./pages/profile.js";
import * as shop from "./pages/shop.js";

const TABS = [["market", "Bozor", "market"], ["rent", "Ijara", "clock"], ["sell", "Sotish", "plus"], ["top", "Reyting", "trophy"], ["profile", "Profil", "user"]];
const ROUTES = [
  [/^market$/, market.page], [/^rent$/, rent.page], [/^sell$/, sell.page], [/^top$/, top.page], [/^profile$/, profile.page],
  [/^listing\/(\d+)$/, market.listing], [/^rental\/(\d+)$/, rent.detail], [/^sale\/(\d+)$/, sell.sale], [/^shop(?:\/(\w+))?$/, shop.page],
  [/^my\/(\w+)$/, profile.section],
];
const view = document.getElementById("view"), nav = document.getElementById("nav");
let current = null;               // {hash, el, stop}
const kept = new Map();           // ochiq bo'lim holati: orqaga qaytganda ro'yxat va scroll saqlanadi

nav.innerHTML = html`<i></i>${TABS.map(([id, label, ic]) => html`<a href="#/${id}" data-tab="${id}">${icon(ic)}<span>${label}</span></a>`)}`;
on(nav, "click", "[data-tab]", (a, e) => {
  haptic();
  if (current?.hash === a.dataset.tab) { e.preventDefault(); scrollTo({ top: 0, behavior: "smooth" }) } else kept.clear();
});
addEventListener("error", e => console.error(e.error));
addEventListener("unhandledrejection", e => { if (e.reason?.message) toast(e.reason.message, false) });

const depth = [];
state.back = () => { if (state.closeSheet) return state.closeSheet(); depth.length > 1 ? history.back() : location.hash = "#/market" };
state.reload = () => { kept.clear(); return render() };

async function render() {
  // Telegram ilovani #tgWebAppData=... bilan ochadi: noma'lum manzil bosh sahifa hisoblanadi
  const path = location.hash.replace(/^#\/?/, ""), hash = ROUTES.some(([r]) => r.test(path)) ? path : "market", tab = TABS.findIndex(t => t[0] === hash), drill = tab < 0;
  if (current) {
    if (TABS.some(t => t[0] === current.hash) && drill) kept.set(current.hash, { ...current, y: scrollY }); else current.stop?.();
    current.el.remove();
  }
  depth.at(-2) === hash ? depth.pop() : depth.at(-1) !== hash && depth.push(hash);
  nav.classList.toggle("hide", drill);
  if (tab >= 0) { nav.querySelector("i").style.transform = `translateX(${tab * 100}%)`; nav.querySelectorAll("a").forEach((a, i) => { a.classList.toggle("on", i === tab); i === tab ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current") }) }
  if (inTelegram) drill ? tg.BackButton.show() : tg.BackButton.hide();
  const saved = kept.get(hash);
  if (saved && !drill) { kept.delete(hash); current = saved; view.replaceChildren(saved.el); scrollTo(0, saved.y); return }
  const el = document.createElement("main"); el.className = "page" + (drill ? " drill" : "");
  const me = current = { hash, el, stop: null };
  view.replaceChildren(el); scrollTo(0, 0); bindCards(el);
  on(el, "click", "[data-back]", state.back); on(el, "click", "[data-retry]", state.reload);
  const [re, page] = ROUTES.find(([r]) => r.test(hash));
  try { const stop = await page(el, ...(hash.match(re) || []).slice(1)); current === me ? me.stop = stop : stop?.() }
  catch (e) { if (current === me) el.innerHTML = html`<header class="top"><button class="ib" data-back aria-label="Orqaga">${icon("back")}</button></header>${errorBox(e)}` }
}

// ---------- pastga tortib yangilash
const ptr = Object.assign(document.createElement("div"), { className: "ptr", innerHTML: icon("refresh") }); document.body.append(ptr);
let y0 = null, pull = 0;
addEventListener("touchstart", e => { y0 = scrollY <= 0 && !document.querySelector(".veil") ? e.touches[0].clientY : null; pull = 0 }, { passive: true });
addEventListener("touchmove", e => { if (y0 === null) return; pull = Math.min(110, (e.touches[0].clientY - y0) * .5); if (pull > 8) { ptr.style.opacity = Math.min(1, pull / 60); ptr.style.transform = `translateY(${pull}px) rotate(${pull * 4}deg)` } }, { passive: true });
addEventListener("touchend", async () => {
  if (y0 === null) return; const go = pull > 68; y0 = null; ptr.style.transition = ".25s";
  if (go) { haptic("medium"); ptr.classList.add("go"); await refreshMe().catch(() => { }); state.reload(); await new Promise(r => setTimeout(r, 500)) }
  ptr.classList.remove("go"); ptr.style.transform = ""; ptr.style.opacity = 0; setTimeout(() => ptr.style.transition = "", 260);
});

async function start() {
  const splash = document.getElementById("splash"), say = t => document.getElementById("splash-text").textContent = t;
  try {
    if (inTelegram) {
      tg.ready(); tg.expand(); tg.setHeaderColor?.("#101014"); tg.setBackgroundColor?.("#101014"); tg.isVersionAtLeast?.("7.7") && tg.disableVerticalSwipes();
      tg.BackButton.onClick(state.back); api.token = null;   // boshqa akkauntning eski sessiyasi qolmasin
    }
    state.cfg = await api.get("/config"); document.title = state.cfg.app_name;
    if (!api.token && !await login()) return say("Bu ilova Telegram ichida ishlaydi. Botni oching va \u201cBozor\u201d tugmasini bosing.");
    await refreshMe();
    document.getElementById("app").hidden = false;
    addEventListener("hashchange", render); await render();
    splash.classList.add("gone"); setTimeout(() => splash.remove(), 400);
  } catch (e) { say(e.message); fail(e); const b = Object.assign(document.createElement("button"), { className: "btn", textContent: "Qayta urinish", onclick: () => location.reload() }); splash.append(b) }
}
start();
