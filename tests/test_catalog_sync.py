import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.catalog_sync import sync_catalog_snapshot


class CatalogSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.snapshot = Path(self.temp_dir.name) / "prices.json"
        self.snapshot.write_text("[]", encoding="utf-8")
        self.patches = (
            patch("app.catalog_sync.DATA", self.snapshot),
            patch("app.catalog_sync.reload_catalog", return_value=1),
        )
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp_dir.cleanup()

    def test_sync_saves_valid_yupay_prices_and_reloads_catalog(self):
        brand = {
            "slug": "pubg-mobile",
            "name": "PUBG Mobile",
            "prices": {
                "brand": {
                    "fields": [{
                        "key": "player_id",
                        "required": True,
                        "label": {"uz": "O‘yinchi ID"},
                    }],
                },
                "skus": [{
                    "sku_id": "test-yupay-sku",
                    "name": "60 UC",
                    "price_usd": "0.91",
                    "in_stock": True,
                    "stock": None,
                }],
            },
        }
        with patch("app.catalog_sync.get_brands", return_value=[{"slug": "pubg-mobile"}]), patch(
            "app.catalog_sync.get_brand", return_value=brand
        ) as get_brand:
            result = sync_catalog_snapshot()

        self.assertEqual(result["products"], 1)
        self.assertEqual(result["updated_games"], 1)
        get_brand.assert_called_once_with("pubg-mobile")
        stored = json.loads(self.snapshot.read_text(encoding="utf-8"))
        self.assertEqual(stored[0]["prices"]["skus"][0]["sku_id"], "test-yupay-sku")
        self.assertFalse(self.snapshot.with_name(self.snapshot.name + ".tmp").exists())

    def test_invalid_yupay_response_preserves_existing_snapshot(self):
        original = [{"slug": "old", "prices": {"skus": []}}]
        self.snapshot.write_text(json.dumps(original), encoding="utf-8")
        with patch("app.catalog_sync.get_brands", return_value=[]):
            with self.assertRaisesRegex(ValueError, "katalog"):
                sync_catalog_snapshot()
        self.assertEqual(json.loads(self.snapshot.read_text(encoding="utf-8")), original)


if __name__ == "__main__":
    unittest.main()
