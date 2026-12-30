"""Shared lead-source contract. Every source returns RawLead objects; the Scout agent normalises and stores them."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class RawContact:
    full_name: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    title: str | None = None
    email: str | None = None
    linkedin_url: str | None = None
    phone: str | None = None
    is_decision_maker: bool = False
    email_source: str | None = None   # apollo | hunter | prospeo | snov | scraper | pattern


@dataclass
class RawLead:
    name: str
    country: str                      # ISO2, upper-case
    source: str                       # source name (google_places, apollo, ...)
    website: str | None = None
    domain: str | None = None         # normalised via utils.text.normalize_domain
    city: str | None = None
    region: str | None = None
    category: str | None = None       # raw category from the source ("Dentist")
    industry: str | None = None
    phone: str | None = None
    address: str | None = None
    google_place_id: str | None = None
    rating: float | None = None
    review_count: int | None = None
    employee_count: int | None = None
    founded_year: int | None = None
    description: str | None = None
    source_ref: str | None = None     # id in the source system
    signal: str | None = None         # plain-text reason this lead is interesting
    signal_strength: int = 0          # 0..100
    language: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)
    contacts: list[RawContact] = field(default_factory=list)


class Source(Protocol):
    name: str

    def available(self) -> bool: ...

    async def search(self, query: dict[str, Any], country: str, city: str | None, limit: int) -> list[RawLead]: ...
