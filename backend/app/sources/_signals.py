"""Signal scoring shared by the map-based sources (Google Places, Apify Maps, Serper Places)."""
from __future__ import annotations

import re

from app.utils.text import clip

PAIN_WORDS = ("phone", "call", "answer", "book", "appointment", "reply", "respond", "wait", "voicemail")
_PAIN_RE = re.compile(r"\b(" + "|".join(PAIN_WORDS) + r")", re.IGNORECASE)

MAX_REVIEWS_SCANNED = 5
MAX_STRENGTH = 100


def maps_signal(
    website: str | None,
    rating: float | None,
    review_count: int | None,
    reviews: list[tuple[str, float | None]],
    has_hours: bool,
    base: str = "Found on Google Maps",
) -> tuple[str, int]:
    """Compute (signal_text, signal_strength) for a local business listing.

    Scoring: no website +30, rating>=4.3 with >=50 reviews +20, a negative review (stars<=3) mentioning
    phone/booking trouble +30 (quoted), no opening hours +5. Strength is capped at 100. When nothing fires the
    text falls back to ``base`` with strength 0.
    """
    parts: list[str] = []
    strength = 0

    if not website:
        parts.append("No website")
        strength += 30

    if rating is not None and review_count is not None and rating >= 4.3 and review_count >= 50:
        parts.append("Busy, well-rated")
        strength += 20

    for text, stars in reviews[:MAX_REVIEWS_SCANNED]:
        if not text or stars is None or stars > 3:
            continue
        if _PAIN_RE.search(text):
            snippet = clip(" ".join(text.split()), 120)
            parts.append(f'Review complains: "{snippet}"')
            strength += 30
            break

    if not has_hours:
        parts.append("No opening hours listed")
        strength += 5

    if not parts:
        return base, 0
    return "; ".join(parts), min(strength, MAX_STRENGTH)
