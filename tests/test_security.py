import hashlib
import hmac
import json
import time
import unittest
from urllib.parse import urlencode
from unittest.mock import patch

from fastapi import HTTPException

from app.security import verify_telegram_init_data


def signed_init_data(token, auth_date):
    pairs = {
        "auth_date": str(auth_date),
        "user": json.dumps({"id": 42}, separators=(",", ":")),
    }
    data_check = "\n".join(f"{key}={value}" for key, value in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    digest = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urlencode({**pairs, "hash": digest})


class TelegramInitDataTests(unittest.TestCase):
    def test_rejects_duplicate_fields_even_when_one_signature_is_valid(self):
        token = "test-token"
        valid = signed_init_data(token, int(time.time()))
        with patch("app.security.settings.bot_token", token):
            with self.assertRaises(HTTPException) as error:
                verify_telegram_init_data(valid + "&auth_date=1")
        self.assertEqual(error.exception.status_code, 401)

    def test_rejects_non_numeric_auth_date_without_server_error(self):
        token = "test-token"
        invalid = signed_init_data(token, "not-a-date")
        with patch("app.security.settings.bot_token", token):
            with self.assertRaises(HTTPException) as error:
                verify_telegram_init_data(invalid)
        self.assertEqual(error.exception.status_code, 401)


if __name__ == "__main__":
    unittest.main()
