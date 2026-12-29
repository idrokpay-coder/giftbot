"""Kolleksiyalar va namunaviy Giftlarni ochiq sahifalardan yig'adi (faqat test rejimi seed'i uchun).

fragment.com/gifts  -> kolleksiyalar, eng arzon Giftlar va ularning TON narxi
t.me/nft/...        -> model, fon va belgi (saytni band qilmaslik uchun sekin so'raladi)

Ishlatish:  python scripts/fetch_catalog.py     Natija: backend/seed/catalog.json
"""
import asyncio, html, json, re
from pathlib import Path
import httpx

OUT = Path(__file__).resolve().parent.parent / "backend" / "seed" / "catalog.json"
ROW = re.compile(r"<tr><th>(\w+)</th><td>(.*?)</td></tr>", re.S)
UA = {"User-Agent": "Mozilla/5.0"}
clean = lambda s: html.unescape(re.sub(r"<mark>.*?</mark>|<[^>]+>", "", s)).replace("\xa0", " ").strip()

async def collection(cl, sem, slug):
    async with sem:
        t = (await cl.get(f"https://fragment.com/gifts/{slug}?sort=price_asc&filter=sale", headers=UA)).text
    items = []
    for part in t.split(f'href="/gift/{slug}-')[1:]:
        num = int(re.match(r"\d+", part)[0])
        name = re.search(r'item-name">([^<]+)', part)
        price = re.search(r'icon-ton">([\d,.]+)', part)
        if name and price and num not in [i["number"] for i in items]:
            items.append({"number": num, "ton": float(price[1].replace(",", "")), "name": html.unescape(name[1])})
        if len(items) == 3:
            break
    return {"slug": slug, "name": items[0]["name"] if items else None, "gifts": items}

async def main():
    sem = asyncio.Semaphore(4)
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as cl:
        page = (await cl.get("https://fragment.com/gifts", headers=UA)).text
        plural = {a: html.unescape(b) for a, b in re.findall(r'href="/gifts/([a-z0-9]+)"[^>]*data-keywords="([^"]+)"', page)}
        cols = await asyncio.gather(*(collection(cl, sem, s) for s in sorted(plural)))
        for c in cols:
            c["name"] = c["name"] or plural[c["slug"]]
        save = lambda: OUT.write_text(json.dumps(cols, ensure_ascii=False, indent=1), encoding="utf8")
        save(); print(len(cols), "kolleksiya, giftlari borlari:", sum(bool(c["gifts"]) for c in cols), flush=True)
        for rank in (0, 1):
            for c in cols:
                if len(c["gifts"]) <= rank:
                    continue
                g = c["gifts"][rank]
                try:
                    rows = dict(ROW.findall((await cl.get(f"https://t.me/nft/{c['slug']}-{g['number']}")).text))
                except httpx.HTTPError:
                    rows = {}
                for k in ("Model", "Backdrop", "Symbol"):
                    if k in rows: g[k.lower()] = clean(rows[k])
                await asyncio.sleep(0.8)
            save(); print("bosqich", rank, sum("model" in g for c in cols for g in c["gifts"]), flush=True)
        for c in cols:
            for g in c["gifts"]: g.pop("name", None)
        save()

asyncio.run(main())
