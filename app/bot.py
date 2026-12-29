import asyncio
from urllib.parse import urlparse
from aiogram import Bot, Dispatcher
from aiogram import F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)
from app.config import settings, validate_admin_settings
from app.db import (
    init_db,
    SessionLocal,
    WalletDeposit,
    WalletEntry,
    wallet_balance,
    review_wallet_deposit,
    refund_order as refund_wallet_order,
)
from app.supplier import validate_configuration

dp = Dispatcher()

@dp.message(CommandStart())
async def start(message: Message):
    if not settings.bot_public_url.startswith("https://"):
        await message.answer("Mini App HTTPS manzili .env faylida sozlanmagan.")
        return
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="🛒 Xaridni boshlash",
            web_app=WebAppInfo(url=settings.bot_public_url)
        )
    ]])
    await message.answer(
        "🟡 DONATPAY ga xush kelibsiz!\n\n"
        "🎮 O'yinlar va raqamli xizmatlar bir joyda.\n"
        "⚡ Tezkor va qulay xaridni boshlang!",
        reply_markup=kb
    )

@dp.message(Command("myid"))
async def my_id(message: Message):
    if message.from_user:
        await message.answer(f"Telegram ID: {message.from_user.id}")

@dp.message(Command("admin"))
async def admin_panel(message: Message):
    if (
        not message.from_user
        or message.from_user.id not in settings.admins
        or message.chat.type != "private"
    ):
        await message.answer("Admin panel faqat adminning shaxsiy chatida ochiladi.")
        return
    if not settings.bot_public_url.startswith("https://"):
        await message.answer("Admin panel uchun HTTPS manzili sozlanmagan.")
        return
    panel_url = settings.bot_public_url.rstrip("/") + "/admin"
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="🔐 Admin panelni ochish",
            web_app=WebAppInfo(url=panel_url),
        )
    ]])
    await message.answer(
        "Admin panelga Telegram ID va parolingiz bilan kiring. "
        "Parolni bot chatiga yubormang.",
        reply_markup=keyboard,
    )

@dp.message(Command("balance"))
async def balance(message: Message):
    if not message.from_user:
        return
    with SessionLocal() as db:
        amount = wallet_balance(db, message.from_user.id)
    await message.answer(f"Hisobingizdagi balans: {amount:,} UZS")

@dp.message(Command("payments"))
async def admin_payments(message: Message):
    if not message.from_user or message.from_user.id not in settings.admins:
        await message.answer("Bu buyruq faqat adminlar uchun.")
        return
    with SessionLocal() as db:
        deposits = (
            db.query(WalletDeposit)
            .filter(WalletDeposit.status == "pending_review")
            .order_by(WalletDeposit.submitted_at.asc())
            .limit(30)
            .all()
        )
        rows = [
            (
                deposit.id,
                deposit.telegram_id,
                deposit.amount_uzs,
                deposit.payment_reference,
                deposit.submitted_at.isoformat() if deposit.submitted_at else "vaqt noma'lum",
            )
            for deposit in deposits
        ]
    if not rows:
        await message.answer("Tekshirish uchun kutayotgan to'lov yo'q.")
        return
    for deposit_id, telegram_id, amount, reference, submitted_at in rows:
        details = (
            f"To'lov #{deposit_id}\n"
            f"Foydalanuvchi: {telegram_id}\n"
            f"Summa: {amount:,} UZS\n"
            f"Yuborildi: {submitted_at}\n"
            f"Tranzaksiya ID: {reference or 'kiritilmagan'}\n"
            f"Izoh: DONATPAY #{deposit_id}"
        )
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text="Tasdiqlash va balansga qo'shish",
                callback_data=f"deposit:approve:{deposit_id}",
            ),
            InlineKeyboardButton(
                text="Rad etish",
                callback_data=f"deposit:reject:{deposit_id}",
            ),
        ]])
        await message.answer(details, reply_markup=keyboard)

@dp.callback_query(F.data.startswith("deposit:"))
async def review_deposit(callback: CallbackQuery):
    if not callback.from_user or callback.from_user.id not in settings.admins:
        await callback.answer("Adminlar uchun.", show_alert=True)
        return
    parts = (callback.data or "").split(":")
    if len(parts) != 3 or parts[1] not in {"approve", "reject"}:
        await callback.answer("Noto'g'ri so'rov.", show_alert=True)
        return
    try:
        deposit_id = int(parts[2])
    except ValueError:
        await callback.answer("Noto'g'ri to'lov raqami.", show_alert=True)
        return

    with SessionLocal() as db:
        result = review_wallet_deposit(
            db,
            deposit_id,
            callback.from_user.id,
            approved=parts[1] == "approve",
        )
    if not result:
        await callback.answer("To'lov allaqachon ko'rib chiqilgan.", show_alert=True)
        return
    telegram_id = result["telegram_id"]
    amount = result["amount_uzs"]
    new_status = result["status"]

    if new_status == "approved":
        await callback.answer("To'lov tasdiqlandi.")
        await callback.bot.send_message(
            telegram_id,
            f"To'lov #{deposit_id} tasdiqlandi. Balansingizga {amount:,} UZS qo'shildi.",
        )
        if callback.message:
            await callback.message.edit_reply_markup(reply_markup=None)
    else:
        await callback.answer("To'lov rad etildi.")
        await callback.bot.send_message(
            telegram_id,
            f"To'lov #{deposit_id} rad etildi. Muammo bo'lsa admin bilan bog'laning.",
        )
        if callback.message:
            await callback.message.edit_reply_markup(reply_markup=None)

@dp.message(Command("refund"))
async def refund_order(message: Message):
    if not message.from_user or message.from_user.id not in settings.admins:
        await message.answer("Bu buyruq faqat adminlar uchun.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Foydalanish: /refund <buyurtma_id>")
        return
    order_id = int(parts[1])
    with SessionLocal() as db:
        result = refund_wallet_order(db, order_id, message.from_user.id)
    if not result:
        await message.answer(
            "Buyurtma topilmadi, allaqachon qaytarilgan yoki qaytarish uchun mos holatda emas."
        )
        return
    telegram_id = result["telegram_id"]
    amount = result["amount_uzs"]
    await message.answer(f"Buyurtma #{order_id} uchun {amount:,} UZS balansga qaytarildi.")
    await message.bot.send_message(
        telegram_id,
        f"Buyurtma #{order_id} bajarilmadi. {amount:,} UZS balansingizga qaytarildi.",
    )

def validate_settings(require_public_url=True):
    validate_admin_settings()
    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN .env faylida kiritilmagan")
    if require_public_url:
        public_url = urlparse(settings.bot_public_url)
        if (
            public_url.scheme != "https"
            or not public_url.netloc
            or "your-domain.example" in settings.bot_public_url
        ):
            raise RuntimeError("BOT_PUBLIC_URL uchun ishlaydigan HTTPS manzilni .env faylida sozlang")
    validate_configuration()
    if settings.wallet_min_deposit_uzs <= 0 or settings.wallet_max_deposit_uzs < settings.wallet_min_deposit_uzs:
        raise RuntimeError("WALLET_MIN_DEPOSIT_UZS/WALLET_MAX_DEPOSIT_UZS oralig'i noto'g'ri")

async def main():
    validate_settings()
    init_db()
    async with Bot(settings.bot_token) as bot:
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(
                text="DONATPAY",
                web_app=WebAppInfo(url=settings.bot_public_url),
            )
        )
        await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
