from pydantic_settings import BaseSettings, SettingsConfigDict
class Settings(BaseSettings):
    bot_token: str = ""
    bot_username: str = ""
    bot_public_url: str = ""
    database_url: str = "sqlite:///./donatpay.db"
    admin_ids: str = ""
    admin_web_password: str = ""
    click_merchant_id: str = ""
    click_service_id: str = ""
    click_secret_key: str = ""
    payme_merchant_id: str = ""
    payme_secret_key: str = ""
    supplier_api_base: str = ""
    supplier_api_key: str = ""
    yupay_api_key: str = ""
    yupay_usd_uzs_rate: float = 12186.46
    yupay_markup_uzs: int = 812
    manual_card_number: str = ""
    manual_card_holder: str = ""
    wallet_min_deposit_uzs: int = 1000
    wallet_max_deposit_uzs: int = 10000000
    webapp_initdata_max_age: int = 86400
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    @property
    def admins(self):
        return {int(x.strip()) for x in self.admin_ids.split(",") if x.strip().isdigit()}
settings = Settings()

def validate_admin_settings():
    if not settings.admins:
        raise RuntimeError("ADMIN_IDS ga kamida bitta admin Telegram ID kiriting")
    if len(settings.admin_web_password) < 24:
        raise RuntimeError("ADMIN_WEB_PASSWORD kamida 24 belgidan iborat bo'lishi kerak")
