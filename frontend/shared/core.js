// Ikkala ilova (Mini App va admin) uchun umumiy yordamchilar.
class Raw { constructor(s) { this.s = s } toString() { return this.s } }
const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const esc = v => String(v).replace(/[&<>"']/g, c => ESC[c]);
const part = v => v instanceof Raw ? v.s : Array.isArray(v) ? v.map(part).join("") : v == null || v === false ? "" : esc(v);
/** Xavfsiz shablon: ichiga qo'yilgan har bir qiymat ekranlanadi, faqat boshqa html`` natijasi o'z holicha qoladi. */
export const html = (s, ...v) => new Raw(s.reduce((a, x, i) => a + x + (i < v.length ? part(v[i]) : ""), ""));
export const raw = s => new Raw(s);

const P = {
  market: '<path d="M4 9.5 5.5 4h13L20 9.5M4 9.5a2.7 2.7 0 0 0 5.3 0 2.7 2.7 0 0 0 5.4 0 2.7 2.7 0 0 0 5.3 0M5.5 12.5V20h13v-7.500M10 20v-4.500h4V20"/>',
  clock: '<circle cx="12" cy="12" r="8.500"/><path d="M12 7.500V12l3 2"/>', plus: '<path d="M12 5v14M5 12h14"/>', minus: '<path d="M5 12h14"/>',
  trophy: '<path d="M8 4h8v6a4 4 0 0 1-8 0zM8 6H4.500a3.500 3.500 0 0 0 3.700 4M16 6h3.500a3.500 3.500 0 0 1-3.700 4M12 14v3M8.500 20h7M10 20l.5-3h3l.5 3"/>',
  user: '<circle cx="12" cy="8.500" r="4"/><path d="M4.500 20c.8-3.600 3.700-5.500 7.500-5.500s6.700 1.900 7.500 5.500"/>', users: '<circle cx="9" cy="8.500" r="3.500"/><path d="M2.500 19.500c.6-3.200 3.200-5 6.500-5s5.900 1.800 6.500 5M15.500 5.300a3.500 3.500 0 0 1 0 6.400M18 14.900c1.900.7 3.100 2.300 3.500 4.600"/>',
  search: '<circle cx="11" cy="11" r="6.500"/><path d="m20 20-4.300-4.300"/>', heart: '<path d="M12 20s-7.500-4.600-7.500-10A4.300 4.300 0 0 1 12 7.300 4.300 4.300 0 0 1 19.500 10c0 5.400-7.500 10-7.500 10z"/>',
  bell: '<path d="M6 10a6 6 0 1 1 12 0c0 5 2 6.500 2 6.500H4S6 15 6 10zM10 20h4"/>', back: '<path d="m14.500 5-7 7 7 7"/>', next: '<path d="m9.500 5 7 7-7 7"/>', x: '<path d="m6 6 12 12M18 6 6 18"/>',
  check: '<path d="m5 12.500 4.500 4.500L19 7.500"/>', warn: '<path d="M12 4 2.800 19.500h18.400zM12 10v4.500M12 17v.1"/>', filter: '<path d="M4 7h16M7 12h10M10 17h4"/>',
  star: '<path d="m12 3.500 2.600 5.400 5.900.8-4.300 4.100 1 5.900-5.200-2.800-5.200 2.800 1-5.900L3.500 9.700l5.900-.8z"/>', gem: '<path d="M7 4.500h10l4 5.500-9 10-9-10zM3 10h18M9 10l3 10 3-10-3-5.500z"/>',
  gift: '<path d="M4 11h16v9H4zM3 7.500h18V11H3zM12 7.500V20M12 7.500S11 3.500 8.300 3.500a2 2 0 0 0 0 4zM12 7.500s1-4 3.700-4a2 2 0 0 1 0 4z"/>',
  wallet: '<path d="M4 7.500V18a2 2 0 0 0 2 2h14V8.500H5.500a1.750 1.750 0 0 1 0-3.500H18v3.500M16.500 14.200v.1"/>', up: '<path d="M12 19V5M6 11l6-6 6 6"/>', down: '<path d="M12 5v14M6 13l6 6 6-6"/>',
  list: '<path d="M8.500 6.500H20M8.500 12H20M8.500 17.500H20M4.500 6.500v.1M4.500 12v.1M4.500 17.500v.1"/>', chat: '<path d="M4 5h16v11H11l-4.500 4v-4H4z"/>', cart: '<path d="M3 4h2.500l2 11h10.300l2.200-8H6.200M9 19.500v.1M16.500 19.500v.1"/>',
  tag: '<path d="M4 4h8l8.500 8.500-8 8L4 12zM8.500 8.500v.1"/>', link: '<path d="M10 14a4 4 0 0 0 5.700 0l3-3A4 4 0 0 0 13 5.300l-1 1M14 10a4 4 0 0 0-5.700 0l-3 3a4 4 0 0 0 5.700 5.700l1-1"/>',
  edit: '<path d="M4 20h4L19.500 8.500l-4-4L4 16zM13 7l4 4"/>', trash: '<path d="M4.500 7h15M9.500 7V4h5v3M6.500 7l.8 13h9.400l.8-13"/>', camera: '<path d="M4 7.500h4L9.500 5h5L16 7.500h4V19H4z"/><circle cx="12" cy="13" r="3.500"/>',
  chart: '<path d="M4 20h16M7 16v-5M12 16V6M17 16v-8"/>', gear: '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.600 5.600l2.100 2.100M16.300 16.300l2.100 2.100M18.400 5.600l-2.100 2.100M7.700 16.300l-2.100 2.100"/>',
  shield: '<path d="M12 3.500 5 6v5.500c0 4.300 2.900 7.300 7 9 4.100-1.700 7-4.700 7-9V6z"/>', news: '<path d="M4 10v4h3l8 4.500v-13L7 10zM18.500 9.500a4 4 0 0 1 0 5"/>', card: '<path d="M3 6h18v12.500H3zM3 10.500h18M6.500 15h4"/>', out: '<path d="M10 4H4.500v16H10M14 8l4 4-4 4M18 12H9"/>', menu: '<path d="M4 7h16M4 12h16M4 17h16"/>', refresh: '<path d="M19.500 12a7.500 7.500 0 1 1-2.200-5.300L20 9.500M20 4.500v5h-5"/>',
};
export const icon = n => raw(`<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${P[n] || ""}</svg>`);

const group = n => String(Math.abs(Math.trunc(n))).replace(/\B(?=(\d{3})+$)/g, "\u00a0");
export const fmt = n => (n < 0 ? "−" : "") + group(n);
export const som = n => `${fmt(n)}\u00a0so'm`;
export const short = n => n >= 1e9 ? `${+(n / 1e9).toFixed(1)} mlrd` : n >= 1e6 ? `${+(n / 1e6).toFixed(1)} mln` : n >= 1e4 ? `${Math.round(n / 1e3)} ming` : fmt(n);
const MON = ["yan", "fev", "mar", "apr", "may", "iyn", "iyl", "avg", "sen", "okt", "noy", "dek"], z = n => String(n).padStart(2, "0");
export const date = (d, time = true) => { d = new Date(d); return `${d.getDate()}-${MON[d.getMonth()]}${d.getFullYear() === new Date().getFullYear() ? "" : " " + d.getFullYear()}${time ? `, ${z(d.getHours())}:${z(d.getMinutes())}` : ""}` };
export const left = ms => { if (ms <= 0) return "tugadi"; const s = Math.floor(ms / 1000), d = Math.floor(s / 86400); return (d ? d + " kun " : "") + `${z(Math.floor(s / 3600) % 24)}:${z(Math.floor(s / 60) % 60)}:${z(s % 60)}` };
export const uid = () => crypto.randomUUID ? crypto.randomUUID() : [...crypto.getRandomValues(new Uint8Array(16))].map(b => b.toString(16).padStart(2, "0")).join("");

export class ApiError extends Error { constructor(m, code, status) { super(m); this.code = code; this.status = status } }
export function makeApi(key, onExpired) {
  let token = sessionStorage.getItem(key);
  const call = async (method, path, body, retry = true) => {
    const form = body instanceof FormData;
    let r;
    try {
      r = await fetch("/api" + path, { method, headers: { ...(token && { Authorization: `Bearer ${token}` }), ...(body && !form && { "Content-Type": "application/json" }) }, body: form ? body : body && JSON.stringify(body) });
    } catch { throw new ApiError("Internet aloqasi yo'q. Qayta urinib ko'ring", "network", 0) }
    const data = await r.json().catch(() => ({}));
    if (r.status === 401 && retry && !path.startsWith("/auth") && await onExpired?.()) return call(method, path, body, false);
    if (!r.ok) throw new ApiError(data.error || "Serverda xato", data.code, r.status);
    return data;
  };
  return {
    get: p => call("GET", p), post: (p, b = {}) => call("POST", p, b), put: (p, b = {}) => call("PUT", p, b), patch: (p, b) => call("PATCH", p, b), del: p => call("DELETE", p),
    set token(t) { token = t; t ? sessionStorage.setItem(key, t) : sessionStorage.removeItem(key) }, get token() { return token },
  };
}

export function toast(text, ok = true) {
  let box = document.getElementById("toasts");
  if (!box) { box = document.createElement("div"); box.id = "toasts"; box.setAttribute("role", "status"); document.body.append(box) }
  const el = document.createElement("div");
  el.className = "toast" + (ok ? "" : " err"); el.innerHTML = html`${icon(ok ? "check" : "warn")}<span>${text}</span>`;
  box.append(el); while (box.children.length > 3) box.firstChild.remove();
  setTimeout(() => { el.classList.add("out"); setTimeout(() => el.remove(), 260) }, ok ? 2600 : 4200);
}
export const on = (root, type, sel, fn) => root.addEventListener(type, e => { const t = e.target.closest(sel); if (t && root.contains(t)) fn(t, e) });
/** Tugma bosilganda yuklanish holatini ko'rsatadi, ikki marta bosishni to'xtatadi va xatoni chiqaradi. */
export async function busy(btn, fn) {
  if (btn.classList.contains("busy")) return;
  btn.classList.add("busy"); btn.setAttribute("aria-busy", "true");
  try { return await fn() } catch (e) { if (!(e instanceof ApiError)) console.error(e); toast(e.message, false); return undefined } finally { btn.classList.remove("busy"); btn.removeAttribute("aria-busy") }
}
export const digits = s => +String(s).replace(/\D/g, "") || 0;
/** Pul maydoni: yozish paytida "1 200 000" ko'rinishiga keltiradi. */
export const moneyInput = root => on(root, "input", "[data-money]", t => { const n = digits(t.value); t.value = n ? fmt(n) : "" });
