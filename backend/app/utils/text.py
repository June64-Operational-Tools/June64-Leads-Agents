"""Small pure helpers shared by agents and sources."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlparse

import tldextract

_ext = tldextract.TLDExtract(suffix_list_urls=())  # offline, bundled suffix list

FREE_MAIL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "icloud.com", "aol.com", "gmx.de", "gmx.net",
             "web.de", "yahoo.co.uk", "hotmail.co.uk", "btinternet.com", "orange.fr", "wanadoo.fr", "libero.it", "mail.ru", "proton.me",
             "protonmail.com", "me.com", "msn.com", "ymail.com", "googlemail.com", "t-online.de", "bigpond.com", "optusnet.com.au"}

SOCIAL_HOSTS = {"facebook.com", "instagram.com", "linkedin.com", "twitter.com", "x.com", "tiktok.com", "youtube.com", "yelp.com",
                "google.com", "wix.com", "squarespace.com", "business.site", "godaddysites.com", "wordpress.com", "linktr.ee"}

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

ROLE_PREFIXES = ("info", "hello", "contact", "office", "admin", "enquiries", "enquiry", "inquiries", "mail", "team", "support", "sales",
                 "reception", "bookings", "booking", "hi", "kontakt", "praxis", "bonjour", "post", "kanzlei", "studio", "shop", "welcome")


def normalize_domain(url_or_domain: str | None) -> str | None:
    if not url_or_domain:
        return None
    v = url_or_domain.strip().lower()
    if "@" in v:
        v = v.split("@", 1)[1]
    if "://" not in v:
        v = "http://" + v
    host = urlparse(v).hostname or ""
    e = _ext(host)
    if not e.domain or not e.suffix:
        return None
    dom = f"{e.domain}.{e.suffix}"
    if dom in SOCIAL_HOSTS:
        return None
    return dom


def website_from(url: str | None) -> str | None:
    if not url:
        return None
    u = url.strip()
    if "://" not in u:
        u = "https://" + u
    p = urlparse(u)
    if not p.hostname:
        return None
    return f"{p.scheme}://{p.hostname}{p.path if p.path and p.path != '/' else ''}"


def is_free_mail(email: str) -> bool:
    return email.lower().rsplit("@", 1)[-1] in FREE_MAIL


def is_role_address(email: str) -> bool:
    local = email.lower().split("@", 1)[0]
    return local in ROLE_PREFIXES or local.startswith(("info", "contact", "office", "enquir", "reception", "booking"))


def find_emails(text: str) -> list[str]:
    seen, out = set(), []
    for m in EMAIL_RE.findall(text or ""):
        e = m.lower().strip(".")
        if e.endswith((".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")) or "example." in e or "sentry" in e or "wixpress" in e:
            continue
        if e not in seen:
            seen.add(e)
            out.append(e)
    return out


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def split_name(full: str | None) -> tuple[str | None, str | None]:
    if not full:
        return None, None
    parts = full.strip().split()
    if len(parts) == 1:
        return parts[0], None
    return parts[0], " ".join(parts[1:])


def clip(s: str | None, n: int) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def html_to_text(html: str) -> str:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html or "", "lxml")
    for t in soup(["script", "style", "noscript", "svg", "nav", "footer", "header", "form"]):
        t.decompose()
    text = soup.get_text("\n")
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def guess_segment(category: str | None, industry: str | None, description: str | None, segments_cfg: dict) -> str:
    hay = " ".join(x or "" for x in (category, industry, description)).lower()
    best, best_hits = "local_service", 0
    for seg, cfg in segments_cfg.items():
        hits = sum(1 for kw in cfg.get("segments", []) if kw in hay)
        if hits > best_hits:
            best, best_hits = seg, hits
    return best
