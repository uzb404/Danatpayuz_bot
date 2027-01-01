import tempfile
import unittest
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main
from app.db import (
    Base,
    Order,
    WalletAccount,
    WalletEntry,
    refund_order,
    review_wallet_deposit,
    wallet_balance,
)


class WalletFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        database_path = Path(self.temp_dir.name) / "wallet-test.db"
        self.engine = create_engine(
            f"sqlite:///{database_path}",
            connect_args={"check_same_thread": False},
        )
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.patches = ExitStack()
        self.patches.enter_context(patch.object(main, "SessionLocal", self.sessions))
        self.patches.enter_context(patch.object(main, "current_user", lambda _: {"id": 42}))
        self.patches.enter_context(patch.object(main.settings, "manual_card_number", "0000 1111"))
        self.patches.enter_context(patch.object(main.settings, "manual_card_holder", "Test Account"))
        self.patches.enter_context(patch.object(main.settings, "admin_ids", "900"))
        self.patches.enter_context(patch.object(main.settings, "wallet_min_deposit_uzs", 1000))
        self.patches.enter_context(patch.object(main.settings, "wallet_max_deposit_uzs", 10000000))
        self.patches.enter_context(patch.object(main.settings, "yupay_api_key", "ypk_test"))
        self.patches.enter_context(patch.object(main.settings, "supplier_api_key", ""))
        self.patches.enter_context(
            patch.object(main.settings, "supplier_api_base", "https://api.yupay.uz/merchant/v2")
        )

    def tearDown(self):
        self.patches.close()
        self.engine.dispose()
        self.temp_dir.cleanup()

    def test_deposit_is_not_credited_until_admin_approves_once(self):
        response = main.create_deposit(main.DepositRequest(amount_uzs=25000), "signed")
        deposit_id = response["id"]
        self.assertEqual(response["card_number"], "0000 1111")
        self.assertEqual(
            datetime.fromisoformat(response["expires_at"])
            - datetime.fromisoformat(response["created_at"]),
            main.timedelta(minutes=5),
        )

        queued = main.submit_deposit_for_review(
            deposit_id,
            main.DepositPaidRequest(payment_reference="bank-tx-1"),
            "signed",
        )
        self.assertEqual(queued["status"], "pending_review")

        with self.sessions() as db:
            self.assertEqual(wallet_balance(db, 42), 0)
            result = review_wallet_deposit(db, deposit_id, 900, approved=True)
            self.assertEqual(result["status"], "approved")
            deposit = db.query(main.WalletDeposit).filter_by(id=deposit_id).one()
            self.assertEqual(deposit.reviewed_by, 900)
            self.assertIsNone(deposit.reviewed_by_username)
            self.assertEqual(wallet_balance(db, 42), 25000)
            self.assertIsNone(review_wallet_deposit(db, deposit_id, 900, approved=True))
            self.assertEqual(wallet_balance(db, 42), 25000)

    def test_wallet_order_debits_server_catalog_price(self):
        item = {
            "id": "test-sku",
            "price_uzs": 12000,
            "supplier_cost_uzs": 10000,
            "game": "Test game",
            "title": "Test top-up",
            "fields": [{"key": "player_id", "required": True}],
        }
        with self.sessions() as db:
            db.add(WalletEntry(
                telegram_id=42,
                amount_uzs=20000,
                kind="deposit",
                reference="seed-deposit",
            ))
            db.add(WalletAccount(telegram_id=42, balance_uzs=20000))
            db.commit()

        submitted_order_ids = []

        def submit_successfully(order):
            submitted_order_ids.append(order.id)
            order.status = "delivered"
            return {"success": True, "status": "delivered"}

        with patch.object(main, "managed_item", return_value=item), patch.object(
            main, "submit_topup", side_effect=submit_successfully
        ):
            request = main.OrderRequest(
                item_id="test-sku",
                request_id="9e4c1ea4-29d0-4f36-ae62-234fc5e51234",
                player_id="player-42",
                fields={"player_id": "player-42"},
                payment_method="wallet",
            )
            result = main.create_order(request, "signed")
            duplicate = main.create_order(request, "signed")

        self.assertEqual(result["balance_uzs"], 8000)
        self.assertEqual(result["status"], "delivered")
        self.assertEqual(duplicate["order_id"], result["order_id"])
        self.assertEqual(duplicate["balance_uzs"], 8000)
        self.assertEqual(submitted_order_ids, [result["order_id"]])
        with self.sessions() as db:
            order = db.query(Order).one()
            self.assertEqual(order.amount_minor, 12000)
            self.assertEqual(wallet_balance(db, 42), 8000)

    def test_insufficient_balance_does_not_submit_or_create_order(self):
        with patch.object(main, "managed_item", return_value={
            "id": "test-sku",
            "price_uzs": 12000,
            "supplier_cost_uzs": 10000,
            "fields": [{"key": "player_id", "required": True}],
        }), patch.object(main, "submit_topup") as submit:
            with self.assertRaises(main.HTTPException) as error:
                main.create_order(
                    main.OrderRequest(
                        item_id="test-sku",
                        request_id="48e43188-5717-45c3-bf64-2e4b2bc98ad4",
                        player_id="player-42",
                        fields={"player_id": "player-42"},
                        payment_method="wallet",
                    ),
                    "signed",
                )
        self.assertEqual(error.exception.status_code, 402)
        submit.assert_not_called()
        with self.sessions() as db:
            self.assertEqual(db.query(Order).count(), 0)
            self.assertEqual(db.query(WalletEntry).count(), 0)

    def test_refund_is_audited_and_only_applied_once(self):
        with self.sessions() as db:
            db.add(WalletAccount(telegram_id=42, balance_uzs=8000))
            order = Order(
                telegram_id=42,
                item_id="test-sku",
                player_id="player-42",
                amount_minor=12000,
                payment_method="wallet",
                payment_ref="wallet:42:test-refund",
                status="supplier_connection_error",
            )
            db.add(order)
            db.commit()
            order_id = order.id

            result = refund_order(db, order_id, admin_username="web-admin")
            self.assertEqual(result["amount_uzs"], 12000)
            self.assertEqual(wallet_balance(db, 42), 20000)
            self.assertIsNone(refund_order(db, order_id, admin_username="web-admin"))
            entry = db.query(WalletEntry).filter_by(reference=f"refund-order:{order_id}").one()
            self.assertIn("web-admin", entry.note)
            self.assertEqual(db.query(Order).filter_by(id=order_id).one().status, "refunded")


if __name__ == "__main__":
    unittest.main()
