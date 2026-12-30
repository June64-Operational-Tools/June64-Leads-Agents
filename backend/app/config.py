"""Central configuration: environment variables + the JSON policy files in /config."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent
CONFIG_DIR = Path(__import__("os").environ.get("CONFIG_DIR", REPO_DIR / "config"))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(REPO_DIR / ".env", BACKEND_DIR / ".env"), env_file_encoding="utf-8", extra="ignore")

    env: str = Field("dev", alias="ENV")
    timezone: str = Field("Europe/London", alias="TIMEZONE")
    log_level: str = Field("INFO", alias="LOG_LEVEL")
    public_base_url: str = Field("http://localhost:8000", alias="PUBLIC_BASE_URL")
    dashboard_token: str = Field("change-me", alias="DASHBOARD_TOKEN")

    # database
    database_url: str = Field("", alias="DATABASE_URL")
    db_pool_min: int = Field(1, alias="DB_POOL_MIN")
    db_pool_max: int = Field(8, alias="DB_POOL_MAX")

    # email
    resend_api_key: str = Field("", alias="RESEND_API_KEY")
    resend_from_domain: str = Field("", alias="RESEND_FROM_DOMAIN")
    resend_from_name: str = Field("Team June64", alias="RESEND_FROM_NAME")
    resend_from_email: str = Field("", alias="RESEND_FROM_EMAIL")
    resend_reply_to: str = Field("hello@june64.uk", alias="RESEND_REPLY_TO")
    resend_webhook_secret: str = Field("", alias="RESEND_WEBHOOK_SECRET")
    imap_host: str = Field("", alias="IMAP_HOST")
    imap_port: int = Field(993, alias="IMAP_PORT")
    imap_user: str = Field("", alias="IMAP_USER")
    imap_password: str = Field("", alias="IMAP_PASSWORD")
    smtp_host: str = Field("", alias="SMTP_HOST")
    smtp_port: int = Field(465, alias="SMTP_PORT")
    smtp_user: str = Field("", alias="SMTP_USER")
    smtp_password: str = Field("", alias="SMTP_PASSWORD")

    # llm
    llm_providers: str = Field("anthropic,gemini", alias="LLM_PROVIDERS")  # fallback order
    llm_smart_provider: str = Field("", alias="LLM_SMART_PROVIDER")  # optional override for high-stakes steps
    gemini_api_key: str = Field("", alias="GEMINI_API_KEY")
    gemini_model: str = Field("gemini-2.5-flash", alias="GEMINI_MODEL")
    gemini_smart_model: str = Field("gemini-2.5-pro", alias="GEMINI_SMART_MODEL")
    groq_api_key: str = Field("", alias="GROQ_API_KEY")
    groq_model: str = Field("llama-3.3-70b-versatile", alias="GROQ_MODEL")
    anthropic_api_key: str = Field("", alias="ANTHROPIC_API_KEY")
    anthropic_model: str = Field("claude-sonnet-5", alias="ANTHROPIC_MODEL")
    anthropic_smart_model: str = Field("claude-opus-5", alias="ANTHROPIC_SMART_MODEL")
    anthropic_cheap_model: str = Field("claude-haiku-4-5", alias="ANTHROPIC_CHEAP_MODEL")
    anthropic_effort: str = Field("high", alias="ANTHROPIC_EFFORT")  # low|medium|high|xhigh|max (Opus 5 / Sonnet 5)
    ollama_base_url: str = Field("http://localhost:11434", alias="OLLAMA_BASE_URL")
    ollama_model: str = Field("qwen3:8b", alias="OLLAMA_MODEL")
    llm_concurrency: int = Field(6, alias="LLM_CONCURRENCY")
    llm_cache: bool = Field(True, alias="LLM_CACHE")

    # alerts
    telegram_bot_token: str = Field("", alias="TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str = Field("", alias="TELEGRAM_CHAT_ID")
    telegram_webhook_secret: str = Field("", alias="TELEGRAM_WEBHOOK_SECRET")
    alert_email_to: str = Field("hello@june64.uk", alias="ALERT_EMAIL_TO")

    # lead sources
    apollo_api_key: str = Field("", alias="APOLLO_API_KEY")
    hunter_api_key: str = Field("", alias="HUNTER_API_KEY")
    prospeo_api_key: str = Field("", alias="PROSPEO_API_KEY")
    snov_client_id: str = Field("", alias="SNOV_CLIENT_ID")
    snov_client_secret: str = Field("", alias="SNOV_CLIENT_SECRET")
    apify_token: str = Field("", alias="APIFY_TOKEN")
    google_places_api_key: str = Field("", alias="GOOGLE_PLACES_API_KEY")
    serper_api_key: str = Field("", alias="SERPER_API_KEY")
    tavily_api_key: str = Field("", alias="TAVILY_API_KEY")
    companies_house_api_key: str = Field("", alias="COMPANIES_HOUSE_API_KEY")
    meta_ads_token: str = Field("", alias="META_ADS_TOKEN")

    # booking / payments / contracts
    calcom_api_key: str = Field("", alias="CALCOM_API_KEY")
    calcom_booking_url: str = Field("", alias="CALCOM_BOOKING_URL")
    calcom_webhook_secret: str = Field("", alias="CALCOM_WEBHOOK_SECRET")
    stripe_secret_key: str = Field("", alias="STRIPE_SECRET_KEY")
    stripe_webhook_secret: str = Field("", alias="STRIPE_WEBHOOK_SECRET")
    pandadoc_api_key: str = Field("", alias="PANDADOC_API_KEY")

    # runtime guards
    daily_send_limit: int = Field(30, alias="DAILY_SEND_LIMIT")
    scout_daily_target: int = Field(200, alias="SCOUT_DAILY_TARGET")
    dry_run: bool = Field(False, alias="DRY_RUN")  # never send email / money when true

    @property
    def provider_order(self) -> list[str]:
        return [p.strip() for p in self.llm_providers.split(",") if p.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


def _load_json(name: str) -> dict[str, Any]:
    path = CONFIG_DIR / name
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache
def countries_cfg() -> dict[str, Any]:
    return _load_json("target_countries.json")


@lru_cache
def language_cfg() -> dict[str, Any]:
    return _load_json("language_policy.json")


@lru_cache
def company_cfg() -> dict[str, Any]:
    return _load_json("company.json")


@lru_cache
def services_cfg() -> dict[str, Any]:
    return _load_json("services.json")


# ---------- policy helpers ----------

def allowed_countries() -> set[str]:
    out: set[str] = set()
    for tier in countries_cfg().get("tiers", {}).values():
        out.update(tier.get("countries", []))
    return out


def excluded_countries() -> set[str]:
    return set(countries_cfg().get("excluded_countries", {}).get("countries", []))


def is_country_allowed(iso2: str | None) -> bool:
    if not iso2:
        return False
    iso2 = iso2.upper()
    return iso2 in allowed_countries() and iso2 not in excluded_countries()


def country_tier(iso2: str) -> str | None:
    for name, tier in countries_cfg().get("tiers", {}).items():
        if iso2.upper() in tier.get("countries", []):
            return name
    return None


def currency_for(iso2: str) -> str:
    cur = countries_cfg().get("currencies", {})
    iso2 = iso2.upper()
    if iso2 in cur:
        return cur[iso2]
    if country_tier(iso2) in ("tier2_europe_english_friendly", "tier3_europe_localised") and iso2 != "CH":
        return cur.get("EU_default", "EUR")
    return cur.get("default", "USD")


def language_policy_for(iso2: str, region: str | None = None) -> dict[str, Any]:
    cfg = language_cfg().get("country_language", {})
    pol = dict(cfg.get(iso2.upper(), {"native": "en", "mode": "en_only"}))
    if region and "regions" in pol and region in pol["regions"]:
        pol.update(pol["regions"][region])
    pol.pop("regions", None)
    return pol


def language_decision_rules() -> list[str]:
    return language_cfg().get("decision_rules_for_agent", [])


def compliance_footer(lang: str = "en") -> str:
    footer = company_cfg().get("compliance_footer", {})
    return footer.get(lang) or footer.get("en", "")
