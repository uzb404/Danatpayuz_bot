import json
from pathlib import Path
from threading import Lock
from decimal import Decimal, ROUND_CEILING
from app.config import settings

DATA = Path(__file__).resolve().parent.parent / "data" / "yupay_prices.json"

GAMES = {
    "pubg-mobile": "PUBG Mobile",
    "free-fire": "Free Fire",
    "delta-force": "Delta Force",
    "genshin-impact": "Genshin Impact",
    "arena-breakout": "Arena Breakout",
    "arena-breakout-infinite": "Arena Breakout: Infinite",
    "mobile-legends": "Mobile Legends",
    "honkai-star-rail": "Honkai: Star Rail",
    "magic-chess-gogo": "Magic Chess: Go Go",
    "whiteout-survival": "Whiteout Survival",
    "blood-strike": "Blood Strike",
    "honor-of-kings": "Honor of Kings",
    "oxide-survival-island": "Oxide: Survival Island",
    "bigo-live": "Bigo Live",
    "likee": "Likee",
    "stumble-guys": "Stumble Guys",
    "marvel-rivals": "Marvel Rivals",
    "afk-journey": "AFK Journey",
    "8-ball-pool": "8 Ball Pool",
    "ace-racer": "Ace Racer",
}

RATE = Decimal(str(settings.yupay_usd_uzs_rate))
MARKUP = settings.yupay_markup_uzs
BLOCKED_SKU_IDS = {'01a1080a-d324-7062-a5ee-2be4f28598b6', '01a1080a-d2f0-7e81-955a-4b9cc4724968', '01a0d37b-29f9-7731-a96a-112cf90e1a32', '01a1080a-d370-7821-98b6-60ae9e179968', '01a0d37b-2a11-74b0-ab0a-49dec2b06eee', '01a1080a-d344-7990-8bc3-b8b104b3e3af', '01a1080a-d38f-72f2-892f-eefb46833e6a', '01a1080a-d302-7ba1-a2f0-c2dd2d311838'}

def label_text(field):
    label = field.get("label") or {}
    uz = str(label.get("uz") or "")
    if not uz:
        return str(label.get("en") or field.get("key") or "Ma'lumot")
    return uz.replace("OÊ»", "O‘")

def load_catalog():
    if not DATA.exists():
        raise FileNotFoundError(f"YuPay katalogi topilmadi: {DATA}")
    brands = json.loads(DATA.read_text(encoding="utf-8-sig"))
    return load_catalog_data(brands)

def load_catalog_data(brands):
    items = []
    for brand in brands:
        slug = brand.get("slug")
        if slug not in GAMES:
            continue
        prices = brand.get("prices") or {}
        info = prices.get("brand") or {}
        fields_brand = info.get("fields") or brand.get("fields") or []
        for sku in prices.get("skus") or []:
            if str(sku.get("sku_id")) in BLOCKED_SKU_IDS:
                continue
            if not sku.get("in_stock"):
                continue
            usd = Decimal(str(sku.get("price_usd") or "0"))
            if usd <= 0:
                continue
            price = int((usd * RATE).to_integral_value(rounding=ROUND_CEILING)) + MARKUP
            fields = [dict(field) for field in (sku.get("fields") or fields_brand)]
            for field in fields:
                label = dict(field.get("label") or {})
                if label.get("uz"):
                    label["uz"] = str(label["uz"]).replace("OÊ»", "O‘")
                field["label"] = label
            items.append({
                "id": str(sku["sku_id"]),
                "sku_id": str(sku["sku_id"]),
                "brand_slug": slug,
                "game": GAMES[slug],
                "title": sku.get("name") or "Mahsulot",
                "price_usd": str(usd),
                "price_uzs": price,
                "in_stock": True,
                "stock": sku.get("stock"),
                "fields": fields,
                "input": " / ".join(label_text(f) for f in fields) or "O'yin ID",
                "logo_url": info.get("logo_url") or brand.get("logo_url"),
            })
    return items

CATALOG = load_catalog()
CATALOG_BY_ID = {x["id"]: x for x in CATALOG}
_catalog_lock = Lock()
_snapshot_mtime = DATA.stat().st_mtime_ns


def _replace_catalog(items):
    global _snapshot_mtime
    CATALOG[:] = items
    CATALOG_BY_ID.clear()
    CATALOG_BY_ID.update({item["id"]: item for item in items})
    _snapshot_mtime = DATA.stat().st_mtime_ns
    return len(items)


def reload_catalog():
    with _catalog_lock:
        return _replace_catalog(load_catalog())


def refresh_catalog_if_changed():
    with _catalog_lock:
        if DATA.stat().st_mtime_ns == _snapshot_mtime:
            return len(CATALOG)
        return _replace_catalog(load_catalog())


def get_item(item_id):
    refresh_catalog_if_changed()
    return CATALOG_BY_ID.get(str(item_id))
