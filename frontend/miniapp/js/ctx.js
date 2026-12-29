// Umumiy holat: Telegram SDK, API, sozlamalar, foydalanuvchi.
import { makeApi, toast } from "/shared/core.js";
export const tg = window.Telegram?.WebApp;
export const inTelegram = !!tg?.initData;
export const state = { cfg: null, me: null, nav: null, back: null };
export const api = makeApi("gb-token", login);

export async function login() {
  api.token = null;
  if (inTelegram) { api.token = (await api.post("/auth/telegram", { init_data: tg.initData })).token; return true }
  const demo = await api.get("/auth/demo").catch(() => null);
  if (!demo?.length) return false;
  api.token = (await api.post("/auth/demo", { telegram_id: demo[0].telegram_id })).token;
  return true;
}
export const refreshMe = async () => (state.me = await api.get("/me"));
export const haptic = (kind = "light") => { try { if (!inTelegram) return; ["success", "error", "warning"].includes(kind) ? tg.HapticFeedback.notificationOccurred(kind) : tg.HapticFeedback.impactOccurred(kind) } catch { } };
export const openLink = url => !inTelegram ? window.open(url, "_blank", "noopener") : url.startsWith("https://t.me/") ? tg.openTelegramLink(url) : tg.openLink(url);
export const fail = e => { haptic("error"); toast(e.message, false) };
