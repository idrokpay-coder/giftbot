# GiftBozor

Telegram NFT Giftlarini sotib olish, sotish va ijaraga berish uchun Mini App, bot va admin panel.
FastAPI, Aiogram, PostgreSQL, HTML/CSS/JavaScript.

## Kompyuterda ishga tushirish

Python 3.12 kerak. PostgreSQL o'rnatish shart emas.

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python scripts/dev.py
```

- Ilova: http://localhost:8000
- Admin: http://localhost:8000/admin/ ("Demo admin bo'lib kirish")
- Bazani tozalab boshlash: `scripts/dev.py --reset`
- Testlar: `.venv\Scripts\python -m pytest`

## Render'ga joylash

1. **New → Postgres**, region Frankfurt.
2. **New → Web Service**, shu repo. Language: Python 3, Root Directory: bo'sh.
   - Build: `pip install -r requirements.txt`
   - Start: `python scripts/start.py`
3. Environment: `DATABASE_URL` (Internal URL), `SECRET_KEY` (Generate), `APP_MODE=test`, `BOT_TOKEN`, `OWNER_TELEGRAM_IDS`, `TRUST_PROXY=true`.
4. Deploy tugagach botga `/start` yozing. Admin panel uchun `/admin`.

`start.py` migratsiya, API, fon ishlari va botni birga ishga tushiradi. **Bir vaqtda faqat bitta nusxa** ishlasin.
Free tarif uxlab qoladi, shunda bot va ijara muddatlari to'xtaydi. Yuklangan rasmlar qayta joylashda saqlanib
qolishi uchun disk ulang va `UPLOAD_DIR` ni o'sha papkaga qarating.

## Test va production

| | test | production |
|---|---|---|
| To'lov | soxta tugma | Click, Payme, Stars (yoqilganlari) |
| Yetkazish | darhol "bajarildi" deb belgilanadi | haqiqiy |
| Egalik | bazadan | Telegram `getUserGifts` |
| Demo kirish | faqat localhost'da | yo'q |

Production uchun **yangi, bo'sh baza** oching: test bazasidagi demo pullar haqiqiy balansga aylanib qolmasin.

**Test rejimida haqiqiy Giftlar:** faqat `MARKETAPP_TOKEN` ni kiriting. MarketApp'dagi haqiqiy ijara va sotuv e'lonlari
har 5 daqiqada yangilanadi, demo e'lonlar yashiriladi, bitim va pul esa soxta qoladi. TON hamyon kerak emas.

## Ijara qanday ishlaydi

- **Tashqi bozor (MarketApp):** server Giftni TON orqali ijaraga oladi, mijoz profilida ko'rsatadi. Muddat tugagach
  Giftni ijara kontrakti qaytaradi, biz qaytganini API orqali tekshiramiz. To'liq avtomatik.
- **Foydalanuvchining o'z Gifti:** Telegram Bot API'da ijara va majburan qaytarib olish yo'q. Shuning uchun Giftni operator
  topshiradi va qaytarib oladi, holatini admin panelda belgilaydi.
- TON to'lovi natijasi noaniq bo'lsa, tizim uni **qayta yubormaydi**, admin tekshiruviga beradi.

## Sotuv

Xaridor puli platformada ushlanadi. Sotuvchi Giftni Telegramda o'tkazadi, tizim uni xaridor profilida ko'rgach pulni beradi.
Muddatida o'tkazilmasa, pul qaytadi. TON'dan profilga ulangan (ijaradagi) Giftlar egalik hisoblanmaydi.

## Tashqi xizmatlar

| Xizmat | Nima uchun | Kerak | Hujjat |
|---|---|---|---|
| Telegram Bot API | kirish, egalik, xabarlar, Stars, oddiy Giftlar | BotFather tokeni; oddiy Gift yuborish uchun bot balansida Stars | core.telegram.org/bots/api |
| MarketApp (norasmiy, uchinchi tomon) | NFT ijara va xarid, Stars, Premium | API token (ayrim qismi pullik), TON hamyon | api.marketapp.org/docs |
| Payme Business | to'ldirish | merchant shartnomasi | developer.help.paycom.uz |
| Click SHOP API | to'ldirish | merchant shartnomasi | docs.click.uz |

**Telegram qoidasi:** bot ichida raqamli tovarlar faqat Telegram Stars bilan sotilishi kerak (core.telegram.org/bots/payments-stars).
NFT Gift, Stars va Premium'ni Click/Payme orqali sotish shu qoidaga zid deb topilishi mumkin.

## Haqiqiy pul bilan sinalmagan qismlar

Kod yozilgan va avtomatik testlarda soxta javoblar bilan tekshirilgan. Yoqishdan oldin kichik summada sinang:

- MarketApp ijarasi, xaridi va TON hamyondan pul yuborish
- Telegram Stars to'lovi va qaytarish, `getUserGifts`, `sendGift`
- Payme (avval Payme "Песочница" da sinang)
- Click: imzo formulasi rasmiy hujjatdan tasdiqlanmagan, chunki hujjat sahifalari ochilmadi. Click texnik bo'limi bilan solishtiring

## Tuzilishi

```
backend/app/api        REST API (admin.py: admin panel)
backend/app/auth       Telegram initData, sessiya, rollar, so'rov limiti
backend/app/models     jadvallar
backend/app/services   bitimlar, balans daftari, to'lovlar, MarketApp, TON
backend/app/worker.py  muddatlar, yetkazish, xabarnomalar
backend/alembic        migratsiyalar      backend/seed   boshlang'ich ma'lumot
bot                    Telegram bot       frontend       miniapp, admin, shared
```

Rollar: `owner` hammasi, `manager` adminlar va balans tuzatishdan tashqari hammasi, `moderator` e'lonlar va foydalanuvchilar, `finance` pul.
