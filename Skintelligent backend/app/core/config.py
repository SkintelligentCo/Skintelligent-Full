from functools import lru_cache
from pathlib import Path
from typing import ClassVar

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DEFAULT_DISPOSABLE_EMAIL_DOMAINS: ClassVar[tuple[str, ...]] = (
        "10minutemail.com",
        "guerrillamail.com",
        "mailinator.com",
        "tempmail.com",
        "temp-mail.org",
        "yopmail.com",
    )

    app_name: str = "Skintelligent Backend"
    database_url: str
    data_dir: Path = Path(__file__).resolve().parents[1] / "data"
    session_cookie_name: str = "skintelligent_session"
    session_cookie_secure: bool = True
    session_cookie_samesite: str = "lax"
    session_ttl_hours: int = 24 * 7
    session_touch_interval_minutes: int = 15
    session_cleanup_interval_minutes: int = 60
    auth_max_failures: int = 5
    auth_failure_window_minutes: int = 15
    auth_lockout_minutes: int = 30
    forwarded_for_header: str = "x-forwarded-for"
    trusted_proxy_cidrs: str = ""
    login_ip_max_attempts: int = 15
    login_ip_window_minutes: int = 15
    login_ip_block_minutes: int = 15
    register_ip_max_attempts: int = 5
    register_ip_window_minutes: int = 60
    register_ip_block_minutes: int = 120
    signup_min_submit_seconds: int = 3
    signup_turnstile_secret_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "SKINTELLIGENT_SIGNUP_TURNSTILE_SECRET_KEY",
            "cloudflare_sk",
            "CLOUDFLARE_SK",
        ),
    )
    signup_turnstile_site_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "SKINTELLIGENT_SIGNUP_TURNSTILE_SITE_KEY",
            "cloudflare_pk",
            "CLOUDFLARE_PK",
            "VITE_TURNSTILE_SITE_KEY",
        ),
    )
    signup_turnstile_verify_url: str = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
    signup_disposable_email_domains: str = ",".join(DEFAULT_DISPOSABLE_EMAIL_DOMAINS)

    model_config = SettingsConfigDict(env_prefix="SKINTELLIGENT_", extra="ignore")

    @property
    def trusted_proxy_cidrs_list(self) -> tuple[str, ...]:
        return tuple(value.strip() for value in self.trusted_proxy_cidrs.split(",") if value.strip())

    @property
    def signup_disposable_email_domain_list(self) -> tuple[str, ...]:
        return tuple(
            value.strip().lower()
            for value in self.signup_disposable_email_domains.split(",")
            if value.strip()
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
