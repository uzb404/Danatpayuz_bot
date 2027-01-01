from sqlalchemy import create_engine, String, Integer, BigInteger, DateTime, Text, UniqueConstraint, inspect, text, Boolean
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from datetime import datetime, timezone
from app.config import settings
args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=args)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
class Base(DeclarativeBase): pass

def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)

class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, index=True)
    item_id: Mapped[str] = mapped_column(String(60))
    player_id: Mapped[str] = mapped_column(String(160))
    amount_minor: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(8), default="UZS")
    payment_method: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(32), default="created", index=True)
    payment_ref: Mapped[str | None] = mapped_column(String(160), nullable=True)
    supplier_ref: Mapped[str | None] = mapped_column(String(160), nullable=True)
    supplier_cost_uzs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (UniqueConstraint("payment_method", "payment_ref", name="uq_payment_ref"),)

class WalletEntry(Base):
    __tablename__ = "wallet_entries"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, index=True)
    amount_uzs: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(24))
    reference: Mapped[str] = mapped_column(String(80), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)

class WalletAccount(Base):
    __tablename__ = "wallet_accounts"
    telegram_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    balance_uzs: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

class WalletDeposit(Base):
    __tablename__ = "wallet_deposits"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, index=True)
    amount_uzs: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), default="awaiting_payment", index=True)
    payment_reference: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reviewed_by_username: Mapped[str | None] = mapped_column(String(80), nullable=True)

class AdminLoginSession(Base):
    __tablename__ = "admin_login_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class StoreConfig(Base):
    __tablename__ = "store_config"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    global_markup_uzs: Mapped[int] = mapped_column(Integer, default=812)
    catalog_last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

class GameMarkup(Base):
    __tablename__ = "game_markups"
    game_slug: Mapped[str] = mapped_column(String(80), primary_key=True)
    markup_uzs: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

class CatalogProductSetting(Base):
    __tablename__ = "catalog_product_settings"
    sku_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    price_override_uzs: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

class PromoCode(Base):
    __tablename__ = "promo_codes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    discount_type: Mapped[str] = mapped_column(String(16))
    discount_value: Mapped[int] = mapped_column(Integer)
    max_uses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    used_count: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

def wallet_balance(db, telegram_id: int) -> int:
    balance = db.query(WalletAccount.balance_uzs).filter(
        WalletAccount.telegram_id == telegram_id
    ).scalar()
    return int(balance or 0)

def ensure_wallet_account(db, telegram_id: int):
    account = db.get(WalletAccount, telegram_id)
    if account is None:
        account = WalletAccount(telegram_id=telegram_id, balance_uzs=0)
        db.add(account)
        db.flush()
    return account

def review_wallet_deposit(
    db,
    deposit_id: int,
    admin_id: int | None,
    approved: bool,
    admin_username: str | None = None,
):
    deposit = db.query(WalletDeposit).filter(
        WalletDeposit.id == deposit_id,
        WalletDeposit.status == "pending_review",
    ).first()
    if not deposit:
        return None

    telegram_id = deposit.telegram_id
    amount = deposit.amount_uzs
    new_status = "approved" if approved else "rejected"
    updated = db.query(WalletDeposit).filter(
        WalletDeposit.id == deposit_id,
        WalletDeposit.status == "pending_review",
    ).update({
        "status": new_status,
        "reviewed_at": utcnow(),
        "reviewed_by": admin_id,
        "reviewed_by_username": admin_username,
    }, synchronize_session=False)
    if updated != 1:
        return None
    if approved:
        account_updated = db.query(WalletAccount).filter(
            WalletAccount.telegram_id == telegram_id
        ).update({
            "balance_uzs": WalletAccount.balance_uzs + amount,
            "updated_at": utcnow(),
        }, synchronize_session=False)
        if account_updated != 1:
            raise RuntimeError(f"Wallet account missing for Telegram user {telegram_id}")
        db.add(WalletEntry(
            telegram_id=telegram_id,
            amount_uzs=amount,
            kind="deposit",
            reference=f"deposit:{deposit_id}",
            note=f"Admin tasdiqlagan to'lov #{deposit_id}",
        ))
    db.commit()
    return {
        "telegram_id": telegram_id,
        "amount_uzs": amount,
        "status": new_status,
    }

def refund_order(
    db,
    order_id: int,
    admin_id: int | None = None,
    admin_username: str | None = None,
):
    order = db.query(Order).filter(
        Order.id == order_id,
        Order.status.in_(("supplier_error", "supplier_connection_error")),
    ).first()
    if not order:
        return None

    telegram_id = order.telegram_id
    amount = order.amount_minor
    updated = db.query(Order).filter(
        Order.id == order_id,
        Order.status.in_(("supplier_error", "supplier_connection_error")),
    ).update({"status": "refunded"}, synchronize_session="fetch")
    if updated != 1:
        return None

    account_updated = db.query(WalletAccount).filter(
        WalletAccount.telegram_id == telegram_id
    ).update({
        "balance_uzs": WalletAccount.balance_uzs + amount,
        "updated_at": utcnow(),
    }, synchronize_session=False)
    if account_updated != 1:
        raise RuntimeError(f"Wallet account missing for Telegram user {telegram_id}")
    db.add(WalletEntry(
        telegram_id=telegram_id,
        amount_uzs=amount,
        kind="refund",
        reference=f"refund-order:{order_id}",
        note=f"Admin {admin_username or admin_id} qaytargan buyurtma #{order_id}",
    ))
    db.commit()
    return {"telegram_id": telegram_id, "amount_uzs": amount}

def init_db():
    Base.metadata.create_all(engine)
    order_columns = {column["name"] for column in inspect(engine).get_columns("orders")}
    if "supplier_cost_uzs" not in order_columns:
        with engine.begin() as connection:
            connection.execute(text(
                "ALTER TABLE orders ADD COLUMN supplier_cost_uzs INTEGER"
            ))
    columns = {column["name"] for column in inspect(engine).get_columns("wallet_deposits")}
    if "reviewed_by_username" not in columns:
        with engine.begin() as connection:
            connection.execute(text(
                "ALTER TABLE wallet_deposits ADD COLUMN reviewed_by_username VARCHAR(80)"
            ))
    with SessionLocal() as db:
        if db.get(StoreConfig, 1) is None:
            db.add(StoreConfig(
                id=1,
                global_markup_uzs=max(0, int(settings.yupay_markup_uzs)),
            ))
            db.commit()
