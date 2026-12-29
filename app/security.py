import hashlib, hmac, json, time
from urllib.parse import parse_qsl
from fastapi import HTTPException
from app.config import settings

def verify_telegram_init_data(init_data: str) -> dict:
    # Telegram Mini App official HMAC validation. Never trust initDataUnsafe/client-sent IDs.
    if not settings.bot_token or not init_data:
        raise HTTPException(401, "Telegram session required")
    try:
        parsed = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise HTTPException(401, "Invalid Telegram session")
    if len({key for key, _ in parsed}) != len(parsed):
        raise HTTPException(401, "Invalid Telegram session")
    pairs = dict(parsed)
    received = pairs.pop("hash", None)
    if not received:
        raise HTTPException(401, "Invalid Telegram session")
    try:
        auth_date = int(pairs.get("auth_date", "0"))
    except ValueError:
        raise HTTPException(401, "Invalid Telegram session")
    if not auth_date or abs(time.time() - auth_date) > settings.webapp_initdata_max_age:
        raise HTTPException(401, "Telegram session expired")
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", settings.bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received):
        raise HTTPException(401, "Telegram session signature invalid")
    try:
        user = json.loads(pairs["user"])
    except (KeyError, json.JSONDecodeError):
        raise HTTPException(401, "Telegram user missing")
    if not isinstance(user, dict) or not isinstance(user.get("id"), int):
        raise HTTPException(401, "Telegram user missing")
    return user
