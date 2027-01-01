import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main
from app.catalog import CATALOG
from app.db import (
    Base,
    CatalogProductSetting,
    GameMarkup,
    Order,
    PromoCode,
    WalletAccount,
    WalletEntry,
    wallet_balance,
)


class AdminManagementTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        database_path = Path(self.temp_dir.name) / "management-test.db"
        self.engine = create_engine(
            f"sqlite:///{database_path}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.patches = ExitStack()
        self.patches.enter_context(patch.object(main, "SessionLocal", self.sessions))
        self.patches.enter_context(patch.object(main.settings, "admin_ids", "900"))
        self.patches.enter_context(
            patch.object(main.settings, "admin_web_password", "a" * 24)
        )
        self.patches.enter_context(patch.object(main, "current_user", lambda _: {"id": 42}))
        self.client = TestClient(main.app, base_url="https://testserver")
        response = self.client.post(
            "/api/admin/login",
            json={"telegram_id": 900, "password": "a" * 24},
        )
        self.assertEqual(response.status_code, 200)
        session = main._decode_admin_session(
            self.client.cookies.get(main.ADMIN_SESSION_COOKIE)
        )
        self.csrf = session.csrf_token

    def tearDown(self):
        self.client.close()
        self.patches.close()
        self.engine.dispose()
        self.temp_dir.cleanup()

    def admin_headers(self):
        return {"X-Admin-CSRF": self.csrf}

    def test_catalog_markup_override_and_visibility_are_persistent(self):
        product = CATALOG[0]
        cost = main.supplier_cost_uzs(product)
        response = self.client.get("/api/admin/catalog/settings")
        self.assertEqual(response.status_code, 200)

        response = self.client.put(
            "/api/admin/catalog/settings",
            headers=self.admin_headers(),
            json={"global_markup_uzs": 2500},
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.put(
            f"/api/admin/catalog/games/{product['brand_slug']}",
            headers=self.admin_headers(),
            json={"markup_uzs": 500},
        )
        self.assertEqual(response.status_code, 200)

        public_products = self.client.get("/api/catalog").json()
        public_product = next(row for row in public_products if row["id"] == product["id"])
        self.assertEqual(public_product["price_uzs"], cost + 3000)
        self.assertNotIn("supplier_cost_uzs", public_product)
        self.assertNotIn("global_markup_uzs", public_product)

        response = self.client.put(
            f"/api/admin/catalog/{product['id']}",
            headers=self.admin_headers(),
            json={"enabled": True, "price_override_uzs": cost - 1},
        )
        self.assertEqual(response.status_code, 400)

        override = cost + 4500
        response = self.client.put(
            f"/api/admin/catalog/{product['id']}",
            headers=self.admin_headers(),
            json={"enabled": True, "price_override_uzs": override},
        )
        self.assertEqual(response.status_code, 200)
        public_product = next(
            row for row in self.client.get("/api/catalog").json()
            if row["id"] == product["id"]
        )
        self.assertEqual(public_product["price_uzs"], override)

        response = self.client.put(
            f"/api/admin/catalog/{product['id']}",
            headers=self.admin_headers(),
            json={"enabled": False, "price_override_uzs": override},
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(
            product["id"],
            {row["id"] for row in self.client.get("/api/catalog").json()},
        )
        with self.assertRaises(main.HTTPException) as error:
            main.create_order(
                main.OrderRequest(
                    item_id=product["id"],
                    request_id="9e4c1ea4-29d0-4f36-ae62-234fc5e51234",
                    player_id="player-42",
                    payment_method="wallet",
                ),
                "signed",
            )
        self.assertEqual(error.exception.status_code, 404)
        with self.sessions() as db:
            self.assertEqual(db.get(CatalogProductSetting, product["id"]).enabled, False)
            self.assertEqual(db.get(GameMarkup, product["brand_slug"]).markup_uzs, 500)

    def test_balance_adjustment_is_audited_and_cannot_go_negative(self):
        with self.sessions() as db:
            db.add(WalletAccount(telegram_id=42, balance_uzs=1000))
            db.commit()

        with patch.object(main, "notify_user", new_callable=AsyncMock, return_value=True):
            response = self.client.post(
                "/api/admin/users/42/balance",
                headers=self.admin_headers(),
                json={"amount_uzs": 1500, "note": "Support correction"},
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["balance_uzs"], 2500)

            response = self.client.post(
                "/api/admin/users/42/balance",
                headers=self.admin_headers(),
                json={"amount_uzs": -3000, "note": "Invalid decrease"},
            )
            self.assertEqual(response.status_code, 409)

        with self.sessions() as db:
            self.assertEqual(wallet_balance(db, 42), 2500)
            entry = db.query(WalletEntry).filter_by(kind="admin_adjustment").one()
            self.assertEqual(entry.amount_uzs, 1500)
            self.assertIn("900", entry.note)

    def test_promo_discount_is_charged_once_and_cost_is_snapshotted(self):
        item = {
            **CATALOG[0],
            "id": "test-sku",
            "price_uzs": 12000,
            "supplier_cost_uzs": 10000,
            "fields": [{"key": "player_id", "required": True}],
        }
        with self.sessions() as db:
            db.add(WalletAccount(telegram_id=42, balance_uzs=20000))
            db.add(PromoCode(
                code="SAVE10",
                discount_type="percent",
                discount_value=10,
                max_uses=1,
                created_by=900,
            ))
            db.commit()

        with patch.object(main, "managed_item", return_value=item), patch.object(
            main, "validate_configuration", return_value=None
        ), patch.object(main, "submit_topup", side_effect=lambda order: {
            "success": True,
            "status": "delivered",
        }):
            request = main.OrderRequest(
                item_id="test-sku",
                request_id="9e4c1ea4-29d0-4f36-ae62-234fc5e51234",
                player_id="player-42",
                fields={"player_id": "player-42"},
                promo_code="save10",
            )
            result = main.create_order(request, "signed")

        self.assertEqual(result["discount_uzs"], 1200)
        self.assertEqual(result["amount_uzs"], 10800)
        with self.sessions() as db:
            order = db.query(Order).one()
            self.assertEqual(order.amount_minor, 10800)
            self.assertEqual(order.supplier_cost_uzs, 10000)
            self.assertIn('"promo_code": "SAVE10"', order.note)
            self.assertEqual(db.query(PromoCode).one().used_count, 1)
            self.assertEqual(wallet_balance(db, 42), 9200)

    def test_sales_report_uses_saved_cost_and_excludes_refunds(self):
        with self.sessions() as db:
            db.add_all([
                Order(
                    telegram_id=42,
                    item_id="sold",
                    player_id="player",
                    amount_minor=12000,
                    supplier_cost_uzs=10000,
                    payment_method="wallet",
                    payment_ref="wallet:42:sold",
                    status="delivered",
                ),
                Order(
                    telegram_id=42,
                    item_id="refund",
                    player_id="player",
                    amount_minor=9000,
                    supplier_cost_uzs=7000,
                    payment_method="wallet",
                    payment_ref="wallet:42:refund",
                    status="refunded",
                ),
            ])
            db.commit()

        response = self.client.get("/api/admin/reports/sales?days=30")
        self.assertEqual(response.status_code, 200)
        report = response.json()
        self.assertEqual(report["orders"], 1)
        self.assertEqual(report["revenue_uzs"], 12000)
        self.assertEqual(report["supplier_cost_uzs"], 10000)
        self.assertEqual(report["estimated_profit_uzs"], 2000)
        self.assertEqual(report["refunded_orders"], 1)

    def test_admin_can_create_and_disable_a_promo_code(self):
        response = self.client.post(
            "/api/admin/promos",
            headers=self.admin_headers(),
            json={
                "code": "save_15",
                "discount_type": "percent",
                "discount_value": 15,
                "max_uses": 20,
            },
        )
        self.assertEqual(response.status_code, 200)
        promo_id = response.json()["id"]
        self.assertEqual(response.json()["code"], "SAVE_15")

        response = self.client.put(
            f"/api/admin/promos/{promo_id}",
            headers=self.admin_headers(),
            json={"active": False},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["active"])
        self.assertFalse(self.client.get("/api/admin/promos").json()[0]["active"])

    def test_admin_sync_records_timestamp_only_after_success(self):
        result = {
            "updated_games": 1,
            "products": 5,
            "synced_at": "2026-12-30T10:00:00+00:00",
        }
        with patch.object(main, "sync_catalog_snapshot", return_value=result):
            response = self.client.post(
                "/api/admin/catalog/sync",
                headers=self.admin_headers(),
            )
        self.assertEqual(response.status_code, 200)
        config = self.client.get("/api/admin/catalog/settings").json()
        self.assertEqual(config["catalog_last_synced_at"], "2026-12-30T10:00:00")


if __name__ == "__main__":
    unittest.main()
