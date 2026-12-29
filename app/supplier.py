import json
import httpx
from urllib.parse import urlsplit

from app.config import settings
from app.catalog import get_item

BASE_URL = "https://api.yupay.uz/merchant/v2"
TIMEOUT = 10.0


def validate_configuration():
    key = settings.yupay_api_key or settings.supplier_api_key
    if not key:
        raise RuntimeError("YuPay API kaliti sozlanmagan")
    if not key.startswith("ypk_"):
        raise RuntimeError("YuPay API kaliti yangi ypk_ formatida bo'lishi kerak")
    base_url = settings.supplier_api_base.rstrip("/") or BASE_URL
    try:
        parsed = urlsplit(base_url)
        valid_port = parsed.port in (None, 443)
    except ValueError as exc:
        raise RuntimeError("SUPPLIER_API_BASE noto'g'ri") from exc
    if (
        parsed.scheme != "https"
        or parsed.hostname != "api.yupay.uz"
        or parsed.path != "/merchant/v2"
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not valid_port
    ):
        raise RuntimeError("SUPPLIER_API_BASE faqat rasmiy YuPay HTTPS manzili bo'lishi mumkin")
    return key, base_url


def _client():
    key, base_url = validate_configuration()
    return httpx.Client(
        base_url=base_url,
        headers={
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        timeout=TIMEOUT,
    )


def get_profile():
    with _client() as client:
        response = client.get("/me")
        response.raise_for_status()
        return response.json()


def get_brands():
    with _client() as client:
        response = client.get("/topups")
        response.raise_for_status()
        return response.json()


def get_brand(slug):
    with _client() as client:
        response = client.get(f"/topups/{slug}")
        response.raise_for_status()
        return response.json()


def get_order(order_id):
    with _client() as client:
        response = client.get(f"/orders/{order_id}")
        response.raise_for_status()
        return response.json()


def submit_topup(order):
    # Faqat to'lov tasdiqlangan buyurtma yuborilishi mumkin.
    allowed_statuses = {"paid", "supplier_submission_unknown"}
    if order.status not in allowed_statuses:
        return {
            "success": False,
            "status": "payment_not_confirmed",
            "message": "To'lov tasdiqlanmagan. YuPay buyurtmasi yuborilmadi."
        }

    item = get_item(order.item_id)
    if not item:
        order.status = "supplier_error"
        return {"success": False, "status": "unknown_sku"}

    try:
        note = json.loads(order.note or "{}")
    except (TypeError, ValueError):
        order.status = "supplier_error"
        return {"success": False, "status": "invalid_order_data"}

    fields = note.get("customer_fields")
    if not isinstance(fields, dict) or not fields:
        order.status = "supplier_error"
        return {"success": False, "status": "missing_customer_fields"}

    # Faqat katalogda belgilangan maydonlarni uzatamiz.
    allowed = {
        str(f.get("key"))
        for f in item.get("fields", [])
        if f.get("key")
    }
    clean_fields = {
        str(k): str(v).strip()
        for k, v in fields.items()
        if str(k) in allowed and str(v).strip()
    }

    missing = [
        str(f.get("key"))
        for f in item.get("fields", [])
        if f.get("required", False)
        and f.get("key")
        and not clean_fields.get(str(f["key"]))
    ]
    if missing:
        order.status = "supplier_error"
        return {
            "success": False,
            "status": "missing_customer_fields",
            "fields": missing
        }

    # Mahalliy buyurtma ID doim bir xil yuboriladi:
    # timeout bo'lsa qayta urinish ikkinchi xarid yaratmasligi uchun.
    payload = {
        "order_id": f"DONATPAY-{order.id}",
        "sku_id": str(item["sku_id"]),
        "fields": clean_fields,
        "max_price": str(item["price_usd"]),
    }

    try:
        with _client() as client:
            response = client.post("/topups/orders", json=payload)

        if response.is_success:
            try:
                data = response.json()
            except ValueError:
                order.status = "supplier_submission_unknown"
                return {
                    "success": False,
                    "status": order.status,
                    "message": "YuPay javobi noto'g'ri formatda; buyurtma holatini tekshiring."
                }
            if not isinstance(data, dict):
                order.status = "supplier_submission_unknown"
                return {
                    "success": False,
                    "status": order.status,
                    "message": "YuPay javobi noto'g'ri formatda; buyurtma holatini tekshiring."
                }
            order.supplier_ref = str(
                data.get("yupay_order_id")
                or data.get("order_id")
                or payload["order_id"]
            )
            status = str(data.get("status", "paid")).lower()
            order.status = (
                "delivered" if status == "delivered"
                else "supplier_processing"
            )
            return {
                "success": True,
                "status": order.status,
                "supplier": data
            }

        try:
            error = response.json()
        except ValueError:
            error = {"detail": response.text[:500]}
        if not isinstance(error, dict):
            error = {"detail": response.text[:500]}

        order.status = "supplier_error"
        return {
            "success": False,
            "status": "supplier_error",
            "http_status": response.status_code,
            "code": error.get("code", "supplier_error"),
            "message": error.get("detail", "YuPay buyurtmani qabul qilmadi")
        }

    except httpx.TimeoutException:
        # Natija noma'lum: shu order_id bilan holatni aniqlash kerak.
        order.status = "supplier_submission_unknown"
        return {
            "success": False,
            "status": "supplier_submission_unknown",
            "message": "YuPay javobi vaqtida kelmadi. Takroriy xarid qilmaslik uchun ayni order_id saqlanadi."
        }
    except httpx.HTTPError as exc:
        order.status = "supplier_connection_error"
        return {
            "success": False,
            "status": "supplier_connection_error",
            "message": str(exc)[:300]
        }
