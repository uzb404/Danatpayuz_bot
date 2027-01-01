import json
import os
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from app.catalog import DATA, GAMES, load_catalog_data, reload_catalog
from app.supplier import get_brand, get_brands


def _as_brand_list(payload):
    current = payload
    for _ in range(4):
        if isinstance(current, list):
            return current
        if not isinstance(current, dict):
            break
        nested = next(
            (
                current.get(key)
                for key in ("data", "brands", "topups", "items", "results")
                if isinstance(current.get(key), (dict, list))
            ),
            None,
        )
        if nested is None:
            break
        current = nested
    raise ValueError("YuPay katalogi ro‘yxat formatida kelmadi")


def _as_brand(payload, slug=None):
    if isinstance(payload, list):
        return next(
            (
                row for row in payload
                if isinstance(row, dict)
                and (slug is None or str(row.get("slug")) == slug)
            ),
            {},
        )
    if not isinstance(payload, dict):
        return {}
    for key in ("data", "topup", "brand"):
        nested = payload.get(key)
        if isinstance(nested, (dict, list)):
            return {**payload, **_as_brand(nested, slug)}
    return payload


def _prices_are_valid(brand):
    prices = brand.get("prices")
    return isinstance(prices, dict) and isinstance(prices.get("skus"), list)


def sync_catalog_snapshot():
    summaries = _as_brand_list(get_brands())
    by_slug = {}
    for summary in summaries:
        brand = _as_brand(summary)
        if brand.get("slug"):
            by_slug[str(brand["slug"])] = brand
    if not by_slug:
        raise ValueError("YuPay javobida o‘yin katalogi topilmadi")

    current = json.loads(DATA.read_text(encoding="utf-8-sig"))
    if not isinstance(current, list):
        raise ValueError("Mahalliy katalog snapshot formati noto‘g‘ri")
    current_by_slug = {
        str(brand.get("slug")): brand
        for brand in current
        if isinstance(brand, dict) and brand.get("slug")
    }

    summaries_by_game = {
        slug: _as_brand(by_slug[slug])
        for slug in GAMES
        if slug in by_slug
    }
    detail_slugs = [
        slug for slug, brand in summaries_by_game.items()
        if not _prices_are_valid(brand)
    ]
    with ThreadPoolExecutor(max_workers=4) as executor:
        details = {
            slug: _as_brand(payload, slug)
            for slug, payload in zip(
                detail_slugs,
                executor.map(get_brand, detail_slugs),
            )
        }

    updated = []
    for slug, summary in summaries_by_game.items():
        brand = {**summary, **details.get(slug, {})}
        if not _prices_are_valid(brand):
            raise ValueError(f"YuPay {slug} katalogida paketlar/narxlar yo‘q")
        current_by_slug[slug] = brand
        updated.append(slug)

    if not updated:
        raise ValueError("YuPay katalogida qo‘llab-quvvatlanadigan o‘yinlar topilmadi")

    candidate = list(current_by_slug.values())
    if not load_catalog_data(candidate):
        raise ValueError("YuPay yangilanishida sotuvga yaroqli paketlar topilmadi")

    temporary = DATA.with_name(DATA.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(candidate, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, DATA)
    finally:
        if temporary.exists():
            temporary.unlink()

    product_count = reload_catalog()
    return {
        "updated_games": len(updated),
        "products": product_count,
        "synced_at": datetime.now(timezone.utc).isoformat(),
    }
