from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
import base64
import binascii
import hashlib
import json
import hmac
import logging
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from uuid import UUID
from sqlalchemy import func
from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from app.config import settings, validate_admin_settings
from app.db import (
    init_db,
    SessionLocal,
    AdminLoginSession,
    Order,
    WalletAccount,
    WalletDeposit,
    WalletEntry,
    ensure_wallet_account,
    wallet_balance,
    review_wallet_deposit,
    refund_order as refund_wallet_order,
)
from app.catalog import CATALOG, get_item
from app.security import verify_telegram_init_data
from app.supplier import submit_topup, validate_configuration

logger = logging.getLogger(__name__)
ADMIN_SESSION_COOKIE = "donatpay_admin"
ADMIN_SESSION_SECONDS = 8 * 60 * 60
ADMIN_LOGIN_WINDOW_SECONDS = 15 * 60
ADMIN_LOGIN_MAX_FAILURES = 5
admin_login_attempts: dict[str, tuple[int, float]] = {}

@asynccontextmanager
async def lifespan(app):
    validate_admin_settings()
    init_db()
    yield

app = FastAPI(title="DONATPAY", version="1.0.0", lifespan=lifespan)

static = Path(__file__).parent / "static"
app.mount(
    "/static/images",
    StaticFiles(directory=static / "images"),
    name="static-images",
)
admin_html = Path(__file__).parent / "admin_static" / "index.html"
admin_login_html = Path(__file__).parent / "admin_static" / "login.html"

@dataclass(frozen=True)
class AdminWebSession:
    admin_id: int
    csrf_token: str
    token_hash: str
    expires_at: int

@app.middleware("http")
async def prevent_admin_cache(request: Request, call_next):
    response = await call_next(request)
    if (
        request.url.path.startswith("/admin")
        or request.url.path.startswith("/api/admin/")
    ):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Strict-Transport-Security"] = "max-age=15552000"
    return response

@app.get("/")
def home():
    return FileResponse(static / "index.html")

@app.get("/static/theme.css")
def public_theme():
    return FileResponse(static / "theme.css", media_type="text/css")

@app.get("/static/wallet.js")
def public_wallet_script():
    return FileResponse(static / "wallet.js", media_type="application/javascript")

@app.get("/health")
def health():
    return {"ok": True, "service": "DONATPAY"}

@app.get("/api/catalog")
def catalog():
    return CATALOG

def _encode_admin_session(admin_id: int) -> tuple[str, str]:
    nonce = secrets.token_urlsafe(24)
    expires_at = int(time.time()) + ADMIN_SESSION_SECONDS
    payload = base64.urlsafe_b64encode(
        json.dumps(
            {"admin_id": admin_id, "expires_at": expires_at, "nonce": nonce},
            separators=(",", ":"),
        ).encode("utf-8")
    ).decode("ascii").rstrip("=")
    signature = hmac.new(
        settings.admin_web_password.encode("utf-8"),
        payload.encode("ascii"),
        "sha256",
    ).hexdigest()
    csrf = hmac.new(
        settings.admin_web_password.encode("utf-8"),
        f"csrf:{nonce}".encode("utf-8"),
        "sha256",
    ).hexdigest()
    return f"{payload}.{signature}", csrf

def _decode_admin_session(token: str | None) -> AdminWebSession | None:
    if not token or len(settings.admin_web_password) < 24:
        return None
    try:
        payload, signature = token.split(".", 1)
        expected = hmac.new(
            settings.admin_web_password.encode("utf-8"),
            payload.encode("ascii"),
            "sha256",
        ).hexdigest()
        if not secrets.compare_digest(signature, expected):
            return None
        padded = payload + "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        admin_id = data["admin_id"]
        expires_at = data["expires_at"]
        nonce = data["nonce"]
        if (
            isinstance(admin_id, bool)
            or not isinstance(admin_id, int)
            or admin_id not in settings.admins
            or not isinstance(expires_at, int)
            or expires_at <= int(time.time())
            or not isinstance(nonce, str)
            or len(nonce) < 24
        ):
            return None
    except (ValueError, TypeError, KeyError, UnicodeDecodeError, binascii.Error):
        return None
    csrf = hmac.new(
        settings.admin_web_password.encode("utf-8"),
        f"csrf:{nonce}".encode("utf-8"),
        "sha256",
    ).hexdigest()
    return AdminWebSession(
        admin_id=admin_id,
        csrf_token=csrf,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        expires_at=expires_at,
    )

def require_admin(request: Request) -> AdminWebSession:
    token = request.cookies.get(ADMIN_SESSION_COOKIE)
    session = _decode_admin_session(token)
    if not session:
        raise HTTPException(401, "Admin sifatida qayta kiring")
    db = SessionLocal()
    try:
        stored_session = db.query(AdminLoginSession.token_hash).filter(
            AdminLoginSession.token_hash == session.token_hash,
            AdminLoginSession.telegram_id == session.admin_id,
            AdminLoginSession.expires_at > current_utc(),
        ).first()
        if not stored_session:
            raise HTTPException(401, "Admin sessiyasi tugagan yoki bekor qilingan")
    finally:
        db.close()
    return session

def require_admin_action(
    request: Request,
    admin_session: AdminWebSession = Depends(require_admin),
) -> int:
    token = request.headers.get("X-Admin-CSRF", "")
    if not secrets.compare_digest(token, admin_session.csrf_token):
        raise HTTPException(403, "Admin amali tasdiqlanmadi. Sahifani yangilang.")
    return admin_session.admin_id

@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request):
    token = request.cookies.get(ADMIN_SESSION_COOKIE)
    admin_session = _decode_admin_session(token)
    if admin_session:
        db = SessionLocal()
        try:
            active = db.query(AdminLoginSession.token_hash).filter(
                AdminLoginSession.token_hash == admin_session.token_hash,
                AdminLoginSession.telegram_id == admin_session.admin_id,
                AdminLoginSession.expires_at > current_utc(),
            ).first()
            if not active:
                admin_session = None
        finally:
            db.close()
    if not admin_session:
        return HTMLResponse(
            content=admin_login_html.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-store"},
        )
    return HTMLResponse(
        content=admin_html.read_text(encoding="utf-8").replace(
            "__ADMIN_CSRF_TOKEN__", admin_session.csrf_token
        ).replace("__ADMIN_ID__", str(admin_session.admin_id)),
        headers={"Cache-Control": "no-store"},
    )

@app.get("/admin-assets/admin.js")
def admin_script(_: AdminWebSession = Depends(require_admin)):
    return FileResponse(
        Path(__file__).parent / "admin_static" / "admin.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-store"},
    )

@app.get("/admin-assets/admin.css")
def admin_stylesheet():
    return FileResponse(
        Path(__file__).parent / "admin_static" / "admin.css",
        media_type="text/css",
        headers={"Cache-Control": "no-store"},
    )

@app.get("/admin-assets/login.js")
def admin_login_script():
    return FileResponse(
        Path(__file__).parent / "admin_static" / "login.js",
        media_type="application/javascript",
        headers={"Cache-Control": "no-store"},
    )

class AdminLoginRequest(BaseModel):
    telegram_id: int = Field(gt=0)
    password: str = Field(min_length=1, max_length=256)

def _login_limit_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"

@app.post("/api/admin/login")
def admin_login(data: AdminLoginRequest, request: Request):
    now = time.monotonic()
    key = _login_limit_key(request)
    for address, (_, started_at) in list(admin_login_attempts.items()):
        if now - started_at >= ADMIN_LOGIN_WINDOW_SECONDS:
            admin_login_attempts.pop(address, None)

    failures, started_at = admin_login_attempts.get(key, (0, now))
    if failures >= ADMIN_LOGIN_MAX_FAILURES:
        retry_after = max(1, int(ADMIN_LOGIN_WINDOW_SECONDS - (now - started_at)))
        raise HTTPException(
            429,
            "Juda ko'p noto'g'ri urinish. Keyinroq qayta urinib ko'ring.",
            headers={"Retry-After": str(retry_after)},
        )

    configured_password = settings.admin_web_password
    password_matches = secrets.compare_digest(
        data.password.encode("utf-8"),
        configured_password.encode("utf-8"),
    )
    admin_matches = data.telegram_id in settings.admins
    if len(configured_password) < 24 or not (password_matches and admin_matches):
        if key not in admin_login_attempts and len(admin_login_attempts) >= 4096:
            oldest = min(admin_login_attempts, key=lambda address: admin_login_attempts[address][1])
            admin_login_attempts.pop(oldest, None)
        admin_login_attempts[key] = (failures + 1, started_at)
        raise HTTPException(401, "Telegram ID yoki parol noto'g'ri")

    admin_login_attempts.pop(key, None)
    token, _ = _encode_admin_session(data.telegram_id)
    session_data = _decode_admin_session(token)
    if not session_data:
        raise RuntimeError("Admin sessiyasi yaratilmadi")
    db = SessionLocal()
    try:
        now = current_utc()
        db.query(AdminLoginSession).filter(
            AdminLoginSession.expires_at <= now
        ).delete(synchronize_session=False)
        db.add(AdminLoginSession(
            token_hash=session_data.token_hash,
            telegram_id=data.telegram_id,
            expires_at=datetime.fromtimestamp(
                session_data.expires_at, timezone.utc
            ).replace(tzinfo=None),
        ))
        db.commit()
    finally:
        db.close()
    response = JSONResponse({"ok": True})
    response.set_cookie(
        ADMIN_SESSION_COOKIE,
        token,
        max_age=ADMIN_SESSION_SECONDS,
        httponly=True,
        secure=True,
        samesite="strict",
        path="/",
    )
    return response

@app.post("/api/admin/logout")
def admin_logout(
    session: AdminWebSession = Depends(require_admin),
    _: int = Depends(require_admin_action),
):
    db = SessionLocal()
    try:
        db.query(AdminLoginSession).filter(
            AdminLoginSession.token_hash == session.token_hash
        ).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()
    response = JSONResponse({"ok": True})
    response.delete_cookie(
        ADMIN_SESSION_COOKIE,
        httponly=True,
        secure=True,
        samesite="strict",
        path="/",
    )
    return response

def admin_deposit_data(deposit: WalletDeposit):
    return {
        **deposit_data(deposit),
        "telegram_id": deposit.telegram_id,
        "reviewed_at": deposit.reviewed_at.replace(tzinfo=timezone.utc).isoformat() if deposit.reviewed_at else None,
        "reviewed_by": deposit.reviewed_by,
        "reviewed_by_username": deposit.reviewed_by_username,
    }

@app.get("/api/admin/overview")
def admin_overview(_: AdminWebSession = Depends(require_admin)):
    db = SessionLocal()
    try:
        order_counts = dict(
            db.query(Order.status, func.count(Order.id)).group_by(Order.status).all()
        )
        deposit_counts = dict(
            db.query(WalletDeposit.status, func.count(WalletDeposit.id))
            .group_by(WalletDeposit.status)
            .all()
        )
        return {
            "users": db.query(func.count(WalletAccount.telegram_id)).scalar() or 0,
            "balance_total_uzs": db.query(
                func.coalesce(func.sum(WalletAccount.balance_uzs), 0)
            ).scalar() or 0,
            "orders_total": db.query(func.count(Order.id)).scalar() or 0,
            "orders_by_status": order_counts,
            "deposits_by_status": deposit_counts,
        }
    finally:
        db.close()

@app.get("/api/admin/deposits")
def admin_deposits(
    status: str = "all",
    _: AdminWebSession = Depends(require_admin),
):
    allowed_statuses = {
        "all",
        "awaiting_payment",
        "pending_review",
        "approved",
        "rejected",
        "expired",
    }
    if status not in allowed_statuses:
        raise HTTPException(400, "To'lov holati noto'g'ri")
    db = SessionLocal()
    try:
        query = db.query(WalletDeposit)
        if status != "all":
            query = query.filter(WalletDeposit.status == status)
        rows = query.order_by(WalletDeposit.id.desc()).limit(300).all()
        return [admin_deposit_data(deposit) for deposit in rows]
    finally:
        db.close()

class AdminDepositReview(BaseModel):
    action: str = Field(pattern="^(approve|reject)$")

@app.post("/api/admin/deposits/{deposit_id}/review")
async def admin_review_deposit(
    deposit_id: int,
    data: AdminDepositReview,
    admin_id: int = Depends(require_admin_action),
):
    db = SessionLocal()
    try:
        result = review_wallet_deposit(
            db,
            deposit_id,
            admin_id=admin_id,
            approved=data.action == "approve",
            admin_username=str(admin_id),
        )
    finally:
        db.close()
    if not result:
        raise HTTPException(409, "To'lov allaqachon ko'rib chiqilgan yoki topilmadi")
    notification_sent = await notify_user(
        result["telegram_id"],
        (
            f"To'lov #{deposit_id} tasdiqlandi. "
            f"Balansingizga {result['amount_uzs']:,} UZS qo'shildi."
            if result["status"] == "approved"
            else f"To'lov #{deposit_id} rad etildi. Muammo bo'lsa admin bilan bog'laning."
        ),
    )
    return {
        "ok": True,
        "status": result["status"],
        "telegram_id": result["telegram_id"],
        "amount_uzs": result["amount_uzs"],
        "notification_sent": notification_sent,
    }

@app.get("/api/admin/orders")
def admin_orders(
    status: str = "all",
    _: AdminWebSession = Depends(require_admin),
):
    db = SessionLocal()
    try:
        query = db.query(Order)
        if status != "all":
            query = query.filter(Order.status == status)
        orders = query.order_by(Order.id.desc()).limit(300).all()
        rows = []
        for order in orders:
            item = get_item(order.item_id)
            rows.append({
                "id": order.id,
                "telegram_id": order.telegram_id,
                "item_id": order.item_id,
                "game": item["game"] if item else order.item_id,
                "title": item["title"] if item else "",
                "player_id": order.player_id,
                "amount_uzs": order.amount_minor,
                "currency": order.currency,
                "payment_method": order.payment_method,
                "status": order.status,
                "supplier_ref": order.supplier_ref,
                "created_at": order.created_at.replace(tzinfo=timezone.utc).isoformat() if order.created_at else None,
            })
        return rows
    finally:
        db.close()

@app.get("/api/admin/users")
def admin_users(_: AdminWebSession = Depends(require_admin)):
    db = SessionLocal()
    try:
        accounts = {
            account.telegram_id: account
            for account in db.query(WalletAccount).order_by(
                WalletAccount.updated_at.desc()
            ).limit(300).all()
        }
        recent_order_users = db.query(
            Order.telegram_id,
            func.max(Order.id).label("last_order_id"),
        ).group_by(Order.telegram_id).order_by(
            func.max(Order.id).desc()
        ).limit(300).all()
        user_ids = set(accounts) | {row.telegram_id for row in recent_order_users}
        order_counts = dict(
            db.query(Order.telegram_id, func.count(Order.id))
            .filter(Order.telegram_id.in_(user_ids))
            .group_by(Order.telegram_id)
            .all()
        ) if user_ids else {}
        rows = []
        for telegram_id in user_ids:
            account = accounts.get(telegram_id)
            rows.append({
                "telegram_id": telegram_id,
                "balance_uzs": account.balance_uzs if account else 0,
                "order_count": order_counts.get(telegram_id, 0),
                "updated_at": (
                    account.updated_at.replace(tzinfo=timezone.utc).isoformat()
                    if account and account.updated_at else None
                ),
            })
        return sorted(
            rows,
            key=lambda row: row["updated_at"] or "",
            reverse=True,
        )[:300]
    finally:
        db.close()

@app.get("/api/admin/ledger")
def admin_wallet_ledger(_: AdminWebSession = Depends(require_admin)):
    db = SessionLocal()
    try:
        entries = db.query(WalletEntry).order_by(WalletEntry.id.desc()).limit(500).all()
        return [
            {
                "id": entry.id,
                "telegram_id": entry.telegram_id,
                "amount_uzs": entry.amount_uzs,
                "kind": entry.kind,
                "reference": entry.reference,
                "note": entry.note,
                "created_at": entry.created_at.replace(tzinfo=timezone.utc).isoformat() if entry.created_at else None,
            }
            for entry in entries
        ]
    finally:
        db.close()

@app.get("/api/admin/catalog")
def admin_catalog(_: AdminWebSession = Depends(require_admin)):
    return [
        {
            "id": item["id"],
            "game": item["game"],
            "title": item["title"],
            "price_uzs": item["price_uzs"],
            "in_stock": item.get("in_stock", True),
            "stock": item.get("stock"),
        }
        for item in CATALOG
    ]

class AdminRefundRequest(BaseModel):
    confirm_yupay_failure: bool = False

@app.post("/api/admin/orders/{order_id}/refund")
async def admin_refund_order(
    order_id: int,
    data: AdminRefundRequest,
    admin_id: int = Depends(require_admin_action),
):
    if not data.confirm_yupay_failure:
        raise HTTPException(
            400,
            "Avval YuPay panelida buyurtma bajarilmaganini tekshirib tasdiqlang",
        )
    db = SessionLocal()
    try:
        result = refund_wallet_order(
            db,
            order_id,
            admin_id=admin_id,
            admin_username=str(admin_id),
        )
    finally:
        db.close()
    if not result:
        raise HTTPException(
            409,
            "Buyurtma topilmadi, allaqachon qaytarilgan yoki qaytarishga yaroqli holatda emas",
        )
    notification_sent = await notify_user(
        result["telegram_id"],
        f"Buyurtma #{order_id} bajarilmadi. "
        f"{result['amount_uzs']:,} UZS balansingizga qaytarildi.",
    )
    return {"ok": True, **result, "notification_sent": notification_sent}

async def notify_user(telegram_id: int, message: str) -> bool:
    if not settings.bot_token:
        return False
    try:
        async with Bot(token=settings.bot_token) as bot:
            await bot.send_message(telegram_id, message)
    except TelegramAPIError as exc:
        logger.warning(
            "Admin action notification failed for Telegram user %s (%s)",
            telegram_id,
            type(exc).__name__,
        )
        return False
    return True

def current_user(init_data):
    return verify_telegram_init_data(init_data)

@app.get("/api/me")
def profile(x_telegram_init_data: str = Header(default="")):
    user = current_user(x_telegram_init_data)
    return {
        "id": user.get("id"),
        "first_name": user.get("first_name", ""),
        "last_name": user.get("last_name", ""),
        "username": user.get("username", ""),
        "language_code": user.get("language_code", "")
    }

@app.get("/api/orders")
def order_history(x_telegram_init_data: str = Header(default="")):
    user = current_user(x_telegram_init_data)
    db = SessionLocal()
    try:
        orders = (
            db.query(Order)
            .filter(Order.telegram_id == int(user["id"]))
            .order_by(Order.id.desc())
            .limit(100)
            .all()
        )
        result = []
        for order in orders:
            item = get_item(order.item_id)
            result.append({
                "id": order.id,
                "item_id": order.item_id,
                "game": item["game"] if item else order.item_id,
                "title": item["title"] if item else "",
                "player_id": order.player_id,
                "amount": order.amount_minor,
                "currency": order.currency,
                "payment_method": order.payment_method,
                "status": order.status,
                "created_at": order.created_at.isoformat() if order.created_at else None
            })
        return result
    finally:
        db.close()

class OrderRequest(BaseModel):
    item_id: str = Field(min_length=2, max_length=60)
    request_id: UUID
    player_id: str = ""
    fields: dict[str, str] = Field(default_factory=dict)
    payment_method: str = "wallet"

class DepositRequest(BaseModel):
    amount_uzs: int = Field(ge=1)

class DepositPaidRequest(BaseModel):
    payment_reference: str = Field(default="", max_length=100)

def current_utc():
    return datetime.now(timezone.utc).replace(tzinfo=None)

def deposit_data(deposit: WalletDeposit):
    return {
        "id": deposit.id,
        "amount_uzs": deposit.amount_uzs,
        "status": deposit.status,
        "payment_reference": deposit.payment_reference,
        "created_at": deposit.created_at.replace(tzinfo=timezone.utc).isoformat() if deposit.created_at else None,
        "expires_at": deposit.expires_at.replace(tzinfo=timezone.utc).isoformat(),
        "submitted_at": deposit.submitted_at.replace(tzinfo=timezone.utc).isoformat() if deposit.submitted_at else None,
    }

@app.get("/api/wallet")
def get_wallet(x_telegram_init_data: str = Header(default="")):
    user = current_user(x_telegram_init_data)
    db = SessionLocal()
    try:
        return {"balance_uzs": wallet_balance(db, int(user["id"])), "currency": "UZS"}
    finally:
        db.close()

@app.get("/api/wallet/config")
def wallet_config(x_telegram_init_data: str = Header(default="")):
    current_user(x_telegram_init_data)
    return {
        "card_number": settings.manual_card_number,
        "card_holder": settings.manual_card_holder,
        "min_deposit_uzs": settings.wallet_min_deposit_uzs,
        "max_deposit_uzs": settings.wallet_max_deposit_uzs,
        "payment_window_seconds": 300,
    }

@app.get("/api/wallet/deposits")
def wallet_deposits(x_telegram_init_data: str = Header(default="")):
    user = current_user(x_telegram_init_data)
    db = SessionLocal()
    try:
        deposits = (
            db.query(WalletDeposit)
            .filter(WalletDeposit.telegram_id == int(user["id"]))
            .order_by(WalletDeposit.id.desc())
            .limit(10)
            .all()
        )
        return [deposit_data(deposit) for deposit in deposits]
    finally:
        db.close()

@app.post("/api/wallet/deposits")
def create_deposit(
    data: DepositRequest,
    x_telegram_init_data: str = Header(default="")
):
    user = current_user(x_telegram_init_data)
    if not settings.manual_card_number.strip() or not settings.manual_card_holder.strip():
        raise HTTPException(503, "Karta rekvizitlari .env faylida sozlanmagan")
    if not settings.admins:
        raise HTTPException(503, "Admin ID .env faylida sozlanmagan")
    if not settings.wallet_min_deposit_uzs <= data.amount_uzs <= settings.wallet_max_deposit_uzs:
        raise HTTPException(
            400,
            f"To'ldirish summasi {settings.wallet_min_deposit_uzs}–{settings.wallet_max_deposit_uzs} UZS oralig'ida bo'lishi kerak"
        )

    telegram_id = int(user["id"])
    db = SessionLocal()
    try:
        now = current_utc()
        db.query(WalletDeposit).filter(
            WalletDeposit.telegram_id == telegram_id,
            WalletDeposit.status == "awaiting_payment",
            WalletDeposit.expires_at <= now,
        ).update({"status": "expired"}, synchronize_session=False)
        db.commit()

        active = db.query(WalletDeposit).filter(
            WalletDeposit.telegram_id == telegram_id,
            WalletDeposit.status.in_(("awaiting_payment", "pending_review")),
        ).order_by(WalletDeposit.id.desc()).first()
        if active:
            raise HTTPException(409, "Avvalgi to'lov so'rovingiz yakunlanishini kuting")

        ensure_wallet_account(db, telegram_id)
        deposit = WalletDeposit(
            telegram_id=telegram_id,
            amount_uzs=data.amount_uzs,
            status="awaiting_payment",
            created_at=now,
            expires_at=now + timedelta(minutes=5),
        )
        db.add(deposit)
        db.commit()
        db.refresh(deposit)
        return {
            **deposit_data(deposit),
            "card_number": settings.manual_card_number,
            "card_holder": settings.manual_card_holder,
            "payment_note": f"DONATPAY #{deposit.id}",
        }
    finally:
        db.close()

@app.post("/api/wallet/deposits/{deposit_id}/paid")
def submit_deposit_for_review(
    deposit_id: int,
    data: DepositPaidRequest,
    x_telegram_init_data: str = Header(default="")
):
    user = current_user(x_telegram_init_data)
    db = SessionLocal()
    try:
        deposit = db.query(WalletDeposit).filter(
            WalletDeposit.id == deposit_id,
            WalletDeposit.telegram_id == int(user["id"]),
        ).first()
        if not deposit:
            raise HTTPException(404, "To'lov so'rovi topilmadi")
        if deposit.status != "awaiting_payment":
            raise HTTPException(409, "Bu to'lov so'rovi qayta yuborilmaydi")
        if current_utc() > deposit.expires_at:
            deposit.status = "expired"
            db.commit()
            raise HTTPException(410, "To'lov vaqti tugadi. Yangi so'rov yarating")

        deposit.payment_reference = data.payment_reference.strip() or None
        deposit.submitted_at = current_utc()
        deposit.status = "pending_review"
        db.commit()
        return deposit_data(deposit)
    finally:
        db.close()

@app.post("/api/orders")
def create_order(
    data: OrderRequest,
    x_telegram_init_data: str = Header(default="")
):
    user = current_user(x_telegram_init_data)
    item = get_item(data.item_id)

    if not item:
        raise HTTPException(404, "Mahsulot topilmadi")

    if data.payment_method != "wallet":
        raise HTTPException(400, "Buyurtmalar DONATPAY balansidan to'lanadi")
    try:
        validate_configuration()
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc

    allowed = {str(f.get("key")): f for f in item.get("fields", []) if f.get("key")}
    values = {str(k): str(v).strip() for k, v in data.fields.items()}

    # Eski frontend bilan vaqtinchalik moslik
    if not values and data.player_id.strip():
        values["player_id"] = data.player_id.strip()

    unknown = set(values) - set(allowed)
    if unknown:
        raise HTTPException(400, "Noma'lum kiritish maydoni")

    for key, spec in allowed.items():
        value = values.get(key, "")
        if spec.get("required", False) and not value:
            label = spec.get("label", {})
            raise HTTPException(400, f"{label.get('uz') or label.get('en') or key} maydonini to'ldiring")
        if value and spec.get("pattern"):
            try:
                if not re.fullmatch(spec["pattern"], value):
                    raise HTTPException(400, f"{key}: kiritilgan ma'lumot formati noto'g'ri")
            except re.error:
                raise HTTPException(500, "Katalogdagi maydon tekshiruvi noto'g'ri")

    player = values.get("player_id") or data.player_id.strip()
    if len(player) < 2 or len(player) > 160:
        raise HTTPException(400, "Player ID noto'g'ri")

    db = SessionLocal()
    try:
        telegram_id = int(user["id"])
        request_ref = f"wallet:{telegram_id}:{data.request_id}"
        existing = db.query(Order).filter(
            Order.telegram_id == telegram_id,
            Order.payment_method == "wallet",
            Order.payment_ref == request_ref,
        ).first()
        if existing:
            return {
                "order_id": existing.id,
                "status": existing.status,
                "balance_uzs": wallet_balance(db, telegram_id),
                "message": f"Buyurtma #{existing.id} avval qabul qilingan; takroran to'lov olinmadi.",
            }

        amount = int(item["price_uzs"])
        debited = db.query(WalletAccount).filter(
            WalletAccount.telegram_id == telegram_id,
            WalletAccount.balance_uzs >= amount,
        ).update({
            "balance_uzs": WalletAccount.balance_uzs - amount,
            "updated_at": current_utc(),
        }, synchronize_session=False)
        if debited != 1:
            raise HTTPException(402, "Balans yetarli emas. Avval balansni to'ldiring")

        order = Order(
            telegram_id=telegram_id,
            item_id=item["id"],
            player_id=player,
            amount_minor=amount,
            currency="UZS",
            payment_method="wallet",
            payment_ref=request_ref,
            status="paid",
            note=json.dumps({
                "customer_fields": values,
                "info": "Balansdan to'landi; YuPay buyurtmasi yuboriladi."
            }, ensure_ascii=False)
        )
        db.add(order)
        db.flush()
        db.add(WalletEntry(
            telegram_id=telegram_id,
            amount_uzs=-amount,
            kind="purchase",
            reference=f"order:{order.id}",
            note=f"Buyurtma #{order.id}",
        ))
        db.commit()
        db.refresh(order)

        supplier_result = submit_topup(order)
        db.commit()
        new_balance = wallet_balance(db, telegram_id)
        return {
            "order_id": order.id,
            "status": order.status,
            "balance_uzs": new_balance,
            "message": (
                f"Buyurtma #{order.id} balansdan to'landi. "
                + (
                    "YuPay buyurtmani qabul qildi."
                    if supplier_result.get("success")
                    else "Buyurtma holatini Buyurtmalar bo'limidan tekshiring."
                )
            )
        }
    finally:
        db.close()
