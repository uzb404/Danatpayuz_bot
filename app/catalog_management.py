from decimal import Decimal, ROUND_CEILING

from app.catalog import CATALOG, GAMES, refresh_catalog_if_changed
from app.config import settings
from app.db import CatalogProductSetting, GameMarkup, StoreConfig


def ensure_store_config(db):
    config = db.get(StoreConfig, 1)
    if config is None:
        config = StoreConfig(
            id=1,
            global_markup_uzs=max(0, int(settings.yupay_markup_uzs)),
        )
        db.add(config)
        db.flush()
    return config


def supplier_cost_uzs(item):
    usd_rate = Decimal(str(settings.yupay_usd_uzs_rate))
    return int(
        (Decimal(str(item["price_usd"])) * usd_rate).to_integral_value(
            rounding=ROUND_CEILING
        )
    )


def managed_catalog(db, include_disabled=False):
    refresh_catalog_if_changed()
    config = ensure_store_config(db)
    game_markups = {
        row.game_slug: row.markup_uzs
        for row in db.query(GameMarkup).all()
    }
    product_settings = {
        row.sku_id: row
        for row in db.query(CatalogProductSetting).all()
    }
    result = []
    for source in CATALOG:
        game_slug = source["brand_slug"]
        game_markup = game_markups.get(game_slug, 0)
        control = product_settings.get(source["id"])
        enabled = control.enabled if control else True
        if not include_disabled and not enabled:
            continue
        cost = supplier_cost_uzs(source)
        override = control.price_override_uzs if control else None
        item = {
            **source,
            "supplier_cost_uzs": cost,
            "global_markup_uzs": config.global_markup_uzs,
            "game_markup_uzs": game_markup,
            "price_override_uzs": override,
            "enabled": enabled,
            "price_uzs": (
                override
                if override is not None
                else cost + config.global_markup_uzs + game_markup
            ),
        }
        result.append(item)
    return result


def managed_item(db, item_id):
    return next(
        (item for item in managed_catalog(db) if item["id"] == str(item_id)),
        None,
    )


def managed_games(db):
    markups = {
        row.game_slug: row.markup_uzs
        for row in db.query(GameMarkup).all()
    }
    return [
        {
            "slug": slug,
            "name": name,
            "markup_uzs": markups.get(slug, 0),
        }
        for slug, name in GAMES.items()
    ]
