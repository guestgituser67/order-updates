from __future__ import annotations

import os
import re
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DATABASE_URL = "sqlite:///./data/orders.db"
MIN_ADMIN_LENGTH = 10
TRACKING_TEMPLATES = frozenset(
    {
        "order_confirmed_tracking",
        "order_shipped_tracking",
        "order_out_for_delivery_tracking",
        "order_ready_for_pickup_tracking",
        "order_delivered_tracking",
    }
)
NO_LINK_HINT = "Tracking link is off. Set PUBLIC_BASE_URL so each text carries the order's tracking link."


def split_names(value: str) -> list[str]:
    return [name.strip() for name in value.split(",") if name.strip()]


def normalize_database_url(url: str) -> str:
    url = url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url.removeprefix("postgres://")
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url


def build_startup_warnings(
    *, has_api_key: bool, has_webhook_secret: bool, admin_length: int, sandbox: bool
) -> list[str]:
    warnings: list[str] = []
    if not has_api_key:
        warnings.append("SENT_DM_API_KEY is not set. Orders are saved but no text can be sent.")
    if not has_webhook_secret:
        warnings.append(
            "SENT_DM_WEBHOOK_SECRET is not set. Delivery updates are read by asking Sent for the status instead."
        )
    if admin_length == 0:
        warnings.append("ADMIN_PASSWORD is not set. Anyone who can open this page can create orders and send texts.")
    elif admin_length < MIN_ADMIN_LENGTH:
        warnings.append(f"ADMIN_PASSWORD is shorter than {MIN_ADMIN_LENGTH} characters. Use a longer one.")
    if sandbox:
        warnings.append("SENT_SANDBOX is true. Requests are validated but nothing is delivered.")
    return warnings


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
    )

    sent_dm_api_key: str = ""
    sent_dm_webhook_secret: str = ""
    sent_sandbox: bool = False

    business_name: str = "Maple Street Goods"
    business_timezone: str = "America/New_York"
    default_country_code: str = "+1"
    carriers: str = "UPS,FedEx,USPS"
    pickup_location: str = ""

    admin_password: str = ""
    trust_proxy: str = ""
    orders_per_hour_per_ip: int = 30

    database_url: str = ""
    postgres_url: str = ""

    public_base_url: str = ""
    privacy_url: str = ""
    terms_url: str = ""

    template_confirmed: str = "order_confirmed_tracking,sent_Order_Confirmed"
    template_shipped: str = "order_shipped_tracking,sent_Order_Shipped"
    template_out_for_delivery: str = "order_out_for_delivery_tracking,sent_Delivery_Update_3,sent_Delivery_Update_4"
    template_delivered: str = "order_delivered_tracking,sent_Delivery_Confirmation_5"
    template_ready_for_pickup: str = "order_ready_for_pickup_tracking,sent_Order_Pick_Up_No_Cta_4"

    @property
    def tracking_base(self) -> str:
        explicit = self.public_base_url.strip().rstrip("/")
        if explicit:
            return explicit
        render = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
        if render:
            return render
        vercel = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL", "").strip()
        return f"https://{vercel}" if vercel else ""

    @property
    def carrier_list(self) -> list[str]:
        return split_names(self.carriers)

    @property
    def resolved_database_url(self) -> str:
        return normalize_database_url(self.database_url or self.postgres_url or DEFAULT_DATABASE_URL)

    @property
    def proxy_hops(self) -> int:
        value = self.trust_proxy.strip().lower()
        if value in {"", "false", "0", "no", "off"}:
            return 0
        if value in {"true", "yes", "on"}:
            return 1
        return int(value) if value.isdigit() else 1

    @property
    def order_prefix(self) -> str:
        words: list[str] = re.findall(r"[A-Za-z0-9]+", re.sub("['\u2019]", "", self.business_name))
        if len(words) >= 2:
            return "".join(word[0] for word in words[:3]).upper()
        if words:
            return words[0][:3].upper()
        return "ORD"

    def template_candidates(self, kind: str) -> list[str]:
        names = split_names(str(getattr(self, f"template_{kind}")))
        if self.tracking_base:
            return names
        return [name for name in names if name not in TRACKING_TEMPLATES] or names

    def startup_warnings(self) -> list[str]:
        return build_startup_warnings(
            has_api_key=bool(self.sent_dm_api_key),
            has_webhook_secret=bool(self.sent_dm_webhook_secret),
            admin_length=len(self.admin_password),
            sandbox=self.sent_sandbox,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
