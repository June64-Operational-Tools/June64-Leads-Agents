"""Stripe payment links + webhook parsing (advance payments before any work starts).

The synchronous `stripe` SDK is wrapped in `asyncio.to_thread`. Dry-run creates nothing and returns a fake link.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import stripe

from ..config import get_settings

log = logging.getLogger("services.stripe")

ZERO_DECIMAL_CURRENCIES = {"BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF"}
STRIPE_TIMEOUT = 30


def to_minor_units(amount: Decimal | float | int, currency: str) -> int:
    """`Decimal('1250.50'), 'GBP'` -> 125050; zero-decimal currencies (JPY, KRW, ...) are not scaled."""
    amt = Decimal(str(amount))
    if currency.upper() in ZERO_DECIMAL_CURRENCIES:
        return int(amt.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return int((amt * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def to_major_units(minor: int | None, currency: str) -> Decimal:
    """Inverse of `to_minor_units`."""
    if minor is None:
        return Decimal("0")
    if currency.upper() in ZERO_DECIMAL_CURRENCIES:
        return Decimal(int(minor))
    return (Decimal(int(minor)) / Decimal(100)).quantize(Decimal("0.01"))


def _client() -> stripe.StripeClient:
    s = get_settings()
    return stripe.StripeClient(s.stripe_secret_key, max_network_retries=2)


def _create_link_blocking(*, unit_amount: int, currency: str, name: str, description: str, metadata: dict[str, str],
                          after_url: str | None) -> tuple[str, str]:
    client = _client()
    product = client.v1.products.create(params={"name": name, "description": description or None, "metadata": metadata},
                                     options={"timeout": STRIPE_TIMEOUT})
    price = client.v1.prices.create(params={"product": product.id, "unit_amount": unit_amount, "currency": currency.lower()},
                                 options={"timeout": STRIPE_TIMEOUT})
    link_params: dict[str, Any] = {
        "line_items": [{"price": price.id, "quantity": 1}],
        "metadata": metadata,
        "payment_intent_data": {"metadata": metadata},
        "invoice_creation": {"enabled": True},
    }
    if after_url:
        link_params["after_completion"] = {"type": "redirect", "redirect": {"url": after_url}}
    link = client.v1.payment_links.create(params=link_params, options={"timeout": STRIPE_TIMEOUT})
    return link.url, link.id


async def create_payment_link(
    *,
    amount: Decimal | float,
    currency: str,
    name: str,
    description: str,
    metadata: dict,
    after_url: str | None = None,
) -> tuple[str, str]:
    """Create Product -> Price -> PaymentLink and return `(url, payment_link_id)`.

    `metadata` is copied onto the link and the resulting PaymentIntent so webhooks can be matched to a deal.
    """
    s = get_settings()
    currency = currency.upper()
    unit_amount = to_minor_units(amount, currency)
    meta = {str(k): str(v)[:500] for k, v in (metadata or {}).items()}
    if s.dry_run:
        fake_id = f"dry_plink_{uuid.uuid4().hex[:12]}"
        url = f"{s.public_base_url.rstrip('/')}/dry/pay/{fake_id}"
        log.info("[dry_run] would create stripe payment link %s %s %s meta=%s id=%s", unit_amount, currency, name, meta, fake_id)
        return url, fake_id
    if not s.stripe_secret_key:
        raise RuntimeError("STRIPE_SECRET_KEY not configured")
    url, link_id = await asyncio.to_thread(_create_link_blocking, unit_amount=unit_amount, currency=currency, name=name,
                                           description=description, metadata=meta, after_url=after_url)
    log.info("stripe payment link created id=%s amount=%s %s", link_id, unit_amount, currency)
    return url, link_id


def verify_webhook(payload: bytes, sig_header: str, secret: str) -> dict:
    """Verify the `Stripe-Signature` header and return the event as a plain dict. Raises on failure."""
    event = stripe.Webhook.construct_event(payload, sig_header, secret)
    return event.to_dict_recursive() if hasattr(event, "to_dict_recursive") else dict(event)


def parse_payment_event(event: dict) -> dict | None:
    """Normalise a successful payment event.

    Returns `{event_id, type, amount (Decimal, major units), currency, metadata, object_id, customer_email}` for
    `checkout.session.completed` (paid) and payment-link-originated `payment_intent.succeeded`; otherwise None.
    A PaymentIntent counts as payment-link-originated when it carries a `payment_link` reference or the
    metadata we attach when creating links.
    """
    etype = str(event.get("type") or "")
    obj = (event.get("data") or {}).get("object") or {}
    if not isinstance(obj, dict):
        return None
    metadata = obj.get("metadata") or {}
    if etype == "checkout.session.completed":
        if obj.get("payment_status") not in (None, "paid", "no_payment_required"):
            return None
        currency = str(obj.get("currency") or "gbp").upper()
        details = obj.get("customer_details") or {}
        email = obj.get("customer_email") or (details.get("email") if isinstance(details, dict) else None)
        return {
            "event_id": event.get("id"),
            "type": etype,
            "amount": to_major_units(obj.get("amount_total"), currency),
            "currency": currency,
            "metadata": dict(metadata),
            "object_id": obj.get("id"),
            "customer_email": (email or "").lower() or None,
            "payment_link": obj.get("payment_link"),
        }
    if etype == "payment_intent.succeeded":
        from_link = bool(obj.get("payment_link") or metadata.get("payment_link") or metadata)
        if not from_link:
            return None
        currency = str(obj.get("currency") or "gbp").upper()
        email = obj.get("receipt_email")
        charges = (obj.get("charges") or {}).get("data") or []
        if not email and charges and isinstance(charges[0], dict):
            email = (charges[0].get("billing_details") or {}).get("email")
        return {
            "event_id": event.get("id"),
            "type": etype,
            "amount": to_major_units(obj.get("amount_received") or obj.get("amount"), currency),
            "currency": currency,
            "metadata": dict(metadata),
            "object_id": obj.get("id"),
            "customer_email": (email or "").lower() or None,
            "payment_link": obj.get("payment_link") or metadata.get("payment_link"),
        }
    return None
