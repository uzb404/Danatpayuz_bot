import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main
from app.db import AdminLoginSession, Base


class AdminAuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        database_path = Path(self.temp_dir.name) / "admin-test.db"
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
        main.admin_login_attempts.clear()
        self.client = TestClient(main.app, base_url="https://testserver")

    def tearDown(self):
        self.client.close()
        main.admin_login_attempts.clear()
        self.patches.close()
        self.engine.dispose()
        self.temp_dir.cleanup()

    def login(self, telegram_id=900, password="a" * 24):
        return self.client.post(
            "/api/admin/login",
            json={"telegram_id": telegram_id, "password": password},
        )

    def test_only_configured_admin_can_login(self):
        response = self.login(telegram_id=901)
        self.assertEqual(response.status_code, 401)
        self.assertNotIn(main.ADMIN_SESSION_COOKIE, response.cookies)
        self.assertEqual(self.client.get("/api/admin/overview").status_code, 401)

    def test_admin_startup_requires_allowlist_and_strong_password(self):
        with patch.object(main.settings, "admin_ids", ""):
            with self.assertRaisesRegex(RuntimeError, "ADMIN_IDS"):
                main.validate_admin_settings()
        with patch.object(main.settings, "admin_web_password", "short"):
            with self.assertRaisesRegex(RuntimeError, "24"):
                main.validate_admin_settings()

    def test_login_issues_secure_cookie_and_logout_revokes_session(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "donatpay_admin",
            response.headers["set-cookie"],
        )
        self.assertIn("httponly", response.headers["set-cookie"].lower())
        self.assertIn("secure", response.headers["set-cookie"].lower())
        self.assertIn("samesite=strict", response.headers["set-cookie"].lower())
        self.assertEqual(self.client.get("/api/admin/overview").status_code, 200)
        self.assertEqual(self.client.get("/admin").status_code, 200)

        with self.sessions() as db:
            self.assertEqual(db.query(AdminLoginSession).count(), 1)

        csrf = main._decode_admin_session(
            self.client.cookies.get(main.ADMIN_SESSION_COOKIE)
        ).csrf_token
        logout = self.client.post(
            "/api/admin/logout",
            headers={"X-Admin-CSRF": csrf},
        )
        self.assertEqual(logout.status_code, 200)
        self.assertEqual(self.client.get("/api/admin/overview").status_code, 401)
        with self.sessions() as db:
            self.assertEqual(db.query(AdminLoginSession).count(), 0)

    def test_admin_write_requires_csrf_token(self):
        self.assertEqual(self.login().status_code, 200)
        response = self.client.post(
            "/api/admin/orders/123/refund",
            json={"confirm_yupay_failure": True},
        )
        self.assertEqual(response.status_code, 403)

    def test_login_attempts_are_rate_limited(self):
        for _ in range(main.ADMIN_LOGIN_MAX_FAILURES):
            self.assertEqual(self.login(password="wrong").status_code, 401)
        response = self.login()
        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response.headers)


if __name__ == "__main__":
    unittest.main()
