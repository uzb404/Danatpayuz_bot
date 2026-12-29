import unittest

from app.catalog import CATALOG, label_text


class CatalogLabelTests(unittest.TestCase):
    def test_mojibake_uzbek_player_label_is_corrected(self):
        self.assertEqual(
            label_text({"label": {"uz": "OÊ»yinchi ID", "en": "Player ID"}}),
            "O‘yinchi ID",
        )

    def test_catalog_fields_use_corrected_uzbek_label(self):
        pubg_item = next(item for item in CATALOG if item["game"] == "PUBG Mobile")
        self.assertEqual(pubg_item["fields"][0]["label"]["uz"], "O‘yinchi ID")


if __name__ == "__main__":
    unittest.main()
