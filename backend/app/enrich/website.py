"""Fetch a prospect's website and extract a compact profile: text, emails, phone, socials, booking/chat/tech signals."""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.sources._http import BROWSER_UA
from app.utils.text import find_emails, html_to_text, normalize_domain, website_from

logger = logging.getLogger("enrich.website")

TOTAL_BUDGET_S = 20.0
PER_REQUEST_TIMEOUT = httpx.Timeout(connect=10.0, read=30.0, write=10.0, pool=10.0)
MAX_TEXT_CHARS = 6000
MAX_HTML_BYTES = 1_500_000

# Secondary pages to look for (path keywords), highest priority first.
CONTACT_PATH_KEYWORDS = (
    "contact", "kontakt", "contacto", "contatti", "impressum", "about", "ueber-uns", "uber-uns", "chi-siamo",
    "quienes-somos", "a-propos", "team", "equipe", "equipo",
)
DEFAULT_PATHS = ("/contact", "/about", "/team", "/impressum", "/kontakt", "/contacto")

BOOKING_RE = re.compile(
    r"\b(?:book(?:ings?)?|appointments?|termin\w*|rendez-vous|prenota\w*|cita|calendly|acuity|zocdoc|doctolib|jameda|"
    r"setmore|fresha|treatwell|dentally|cliniko)\b",
    re.IGNORECASE,
)
CHAT_WIDGET_RE = re.compile(
    r"intercom|drift\.com|tawk\.to|crisp\.chat|zendesk|js\.hs-scripts\.com|hubspot\.com/conversations|tidio|livechat",
    re.IGNORECASE,
)
TECH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("wordpress", re.compile(r"wp-content|wp-includes|wordpress", re.I)),
    ("woocommerce", re.compile(r"woocommerce", re.I)),
    ("shopify", re.compile(r"cdn\.shopify\.com|myshopify\.com|Shopify\.theme", re.I)),
    ("wix", re.compile(r"wix\.com|wixstatic\.com|X-Wix", re.I)),
    ("squarespace", re.compile(r"squarespace\.com|squarespace-cdn", re.I)),
    ("webflow", re.compile(r"webflow\.com|webflow\.io|data-wf-", re.I)),
    ("hubspot", re.compile(r"hs-scripts\.com|hsforms\.net|hubspot", re.I)),
    ("calendly", re.compile(r"calendly\.com", re.I)),
    ("google tag manager", re.compile(r"googletagmanager\.com", re.I)),
    ("meta pixel", re.compile(r"connect\.facebook\.net|fbq\(", re.I)),
    ("next", re.compile(r"/_next/|__NEXT_DATA__", re.I)),
    ("react", re.compile(r"react(?:-dom)?(?:\.production)?(?:\.min)?\.js|data-reactroot|__reactContainer", re.I)),
)
SOCIAL_HOSTS = {
    "facebook.com": "facebook", "instagram.com": "instagram", "linkedin.com": "linkedin", "twitter.com": "twitter",
    "x.com": "twitter", "tiktok.com": "tiktok", "youtube.com": "youtube",
}
PHONE_RE = re.compile(r"(?:\+|00)?\d[\d\s().\-]{7,}\d")

STOPWORDS: dict[str, set[str]] = {
    "en": {"the", "and", "with", "for", "our", "your", "you", "we", "are", "this", "that", "from"},
    "de": {"und", "der", "die", "das", "mit", "für", "wir", "sie", "ist", "nicht", "auf", "ihre"},
    "fr": {"les", "des", "pour", "avec", "nous", "vous", "est", "une", "dans", "sur", "notre", "votre"},
    "es": {"los", "las", "para", "con", "nuestro", "nuestra", "una", "por", "que", "del", "más", "usted"},
    "it": {"per", "con", "della", "nostro", "nostra", "una", "che", "del", "gli", "sono", "più", "anche"},
    "nl": {"het", "een", "van", "voor", "met", "wij", "zijn", "niet", "ook", "onze", "uw", "bij"},
    "pt": {"para", "com", "uma", "não", "nosso", "nossa", "você", "mais", "dos", "das", "seu", "sua"},
    "sv": {"och", "att", "det", "för", "med", "vi", "är", "inte", "som", "på", "din", "vår"},
    "da": {"og", "at", "det", "til", "med", "vi", "er", "ikke", "som", "på", "din", "vores"},
    "no": {"og", "å", "det", "til", "med", "vi", "er", "ikke", "som", "på", "din", "vår"},
    "fi": {"ja", "on", "että", "ei", "me", "sinä", "kanssa", "tai", "myös", "meidän", "sinun", "ovat"},
}
_JAPANESE_RE = re.compile(r"[぀-ヿ一-鿿]")


@dataclass
class SiteProfile:
    url: str
    final_url: str | None = None
    title: str | None = None
    description: str | None = None
    text: str = ""
    language: str | None = None
    emails: list[str] = field(default_factory=list)
    phone: str | None = None
    social: dict[str, str] = field(default_factory=dict)
    has_online_booking: bool = False
    has_chat_widget: bool = False
    tech: list[str] = field(default_factory=list)
    pages_fetched: int = 0
    ok: bool = False
    error: str | None = None


def detect_language(html_lang: str | None, text: str) -> str | None:
    """Language from <html lang>, else a stopword vote over en/de/fr/es/it/nl/pt/sv/da/no/fi (ja via script)."""
    if html_lang:
        code = html_lang.strip().lower()[:2]
        if len(code) == 2 and code.isalpha():
            return code
    if not text:
        return None
    if len(_JAPANESE_RE.findall(text)) > 20:
        return "ja"
    words = re.findall(r"[a-zà-ÿåäöøæ]+", text.lower())
    if not words:
        return None
    scores = {lang: sum(1 for w in words if w in sw) for lang, sw in STOPWORDS.items()}
    best = max(scores, key=scores.get)  # type: ignore[arg-type]
    return best if scores[best] >= 3 else None


def _is_html(resp: httpx.Response) -> bool:
    content_type = resp.headers.get("content-type", "").lower()
    if "html" in content_type:
        return True
    if content_type and not content_type.startswith("text/"):
        return False
    return resp.text.lstrip()[:15].lower().startswith(("<!doctype", "<html"))


def _pick_contact_pages(soup: BeautifulSoup, base_url: str, max_extra: int) -> list[str]:
    """Internal links whose path mentions contact/about/team keywords, then default paths, deduped, capped."""
    base_domain = normalize_domain(base_url)
    ranked: list[tuple[int, str]] = []
    seen: set[str] = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        full = urljoin(base_url, href)
        parsed = urlparse(full)
        if parsed.scheme not in ("http", "https") or normalize_domain(full) != base_domain:
            continue
        path = parsed.path.lower().rstrip("/")
        for rank, kw in enumerate(CONTACT_PATH_KEYWORDS):
            if kw in path:
                clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
                if clean not in seen:
                    seen.add(clean)
                    ranked.append((rank, clean))
                break
    ranked.sort()
    urls = [u for _, u in ranked]
    for p in DEFAULT_PATHS:
        full = urljoin(base_url, p)
        if full not in seen:
            seen.add(full)
            urls.append(full)
    return urls[:max_extra]


def _extract_phone(soup: BeautifulSoup, text: str) -> str | None:
    for a in soup.find_all("a", href=re.compile(r"^tel:", re.I)):
        number = a["href"][4:].strip()
        if number:
            return number
    m = PHONE_RE.search(text)
    return m.group(0).strip() if m and sum(ch.isdigit() for ch in m.group(0)) >= 8 else None


def _extract_social(soup: BeautifulSoup) -> dict[str, str]:
    social: dict[str, str] = {}
    for a in soup.find_all("a", href=True):
        host = (urlparse(a["href"]).hostname or "").lower().removeprefix("www.")
        for suffix, key in SOCIAL_HOSTS.items():
            if host == suffix or host.endswith("." + suffix):
                social.setdefault(key, a["href"])
    return social


def _detect_tech(html: str) -> list[str]:
    return [name for name, pattern in TECH_PATTERNS if pattern.search(html)]


def _has_booking(soup: BeautifulSoup, text: str) -> bool:
    for a in soup.find_all("a", href=True):
        if BOOKING_RE.search(a["href"]) or BOOKING_RE.search(a.get_text(" ", strip=True)):
            return True
    return bool(BOOKING_RE.search(text))


def _mailto_emails(soup: BeautifulSoup) -> list[str]:
    out: list[str] = []
    for a in soup.find_all("a", href=re.compile(r"^mailto:", re.I)):
        out.extend(find_emails(a["href"][7:].split("?")[0]))
    return out


async def fetch_site_profile(website: str, max_pages: int = 4) -> SiteProfile:
    """Fetch the home page plus up to ``max_pages - 1`` contact/about pages and build a SiteProfile.

    Never raises: network, SSL and parse errors are recorded in ``profile.error`` with ``ok=False`` (if the home
    page failed) while partial data from pages that did load is kept. Total time is bounded by 20 seconds.
    """
    url = website_from(website)
    profile = SiteProfile(url=url or website)
    if not url:
        profile.error = "invalid url"
        return profile

    loop = asyncio.get_running_loop()
    deadline = loop.time() + TOTAL_BUDGET_S
    headers = {"User-Agent": BROWSER_UA, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
               "Accept-Language": "en,*;q=0.5"}
    emails: list[str] = []
    texts: list[str] = []
    html_blobs: list[str] = []

    async def fetch(page_url: str) -> httpx.Response | None:
        """GET within the remaining time budget; None for errors-by-status, non-HTML or oversized bodies.

        Transport/SSL/timeout errors propagate (httpx.HTTPError, OSError incl. ssl.SSLError, asyncio.TimeoutError).
        """
        remaining = deadline - loop.time()
        if remaining <= 0.5:
            return None
        async with asyncio.timeout(remaining):
            resp = await client.get(page_url)
        if resp.status_code >= 400 or not _is_html(resp) or len(resp.content) > MAX_HTML_BYTES:
            return None
        return resp

    async with httpx.AsyncClient(timeout=PER_REQUEST_TIMEOUT, follow_redirects=True, headers=headers, verify=True) as client:
        try:
            home = await fetch(url)
        except Exception as exc:  # noqa: BLE001
            profile.error = f"{type(exc).__name__}: {exc}"[:200]
            return profile
        if home is None:
            profile.error = "home page not html or not reachable"
            return profile

        profile.ok = True
        profile.final_url = str(home.url)
        profile.pages_fetched = 1
        home_html = home.text
        soup = BeautifulSoup(home_html, "lxml")
        title_tag = soup.find("title")
        profile.title = title_tag.get_text(" ", strip=True)[:300] if title_tag else None
        meta = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)}) or soup.find("meta", attrs={"property": "og:description"})
        description = (meta.get("content") or "").strip() if meta else ""
        profile.description = description[:500] or None
        html_lang = soup.html.get("lang") if soup.html else None
        home_text = html_to_text(home_html)
        texts.append(home_text)
        html_blobs.append(home_html)
        emails.extend(_mailto_emails(soup))
        emails.extend(find_emails(home_html))
        profile.phone = _extract_phone(soup, home_text)
        profile.social = _extract_social(soup)
        profile.has_online_booking = _has_booking(soup, home_text)

        for page_url in _pick_contact_pages(soup, profile.final_url, max(max_pages - 1, 0)):
            if page_url.rstrip("/") == profile.final_url.rstrip("/"):
                continue
            try:
                resp = await fetch(page_url)
            except Exception as exc:  # noqa: BLE001
                logger.debug("secondary page failed %s: %s", page_url, exc)
                continue
            if resp is None:
                continue
            profile.pages_fetched += 1
            page_html = resp.text
            page_soup = BeautifulSoup(page_html, "lxml")
            page_text = html_to_text(page_html)
            texts.append(page_text)
            html_blobs.append(page_html)
            emails.extend(_mailto_emails(page_soup))
            emails.extend(find_emails(page_html))
            profile.phone = profile.phone or _extract_phone(page_soup, page_text)
            for k, v in _extract_social(page_soup).items():
                profile.social.setdefault(k, v)
            profile.has_online_booking = profile.has_online_booking or _has_booking(page_soup, page_text)

    all_html = "\n".join(html_blobs)
    profile.text = "\n".join(texts)[:MAX_TEXT_CHARS]
    profile.language = detect_language(html_lang, profile.text)
    profile.emails = list(dict.fromkeys(emails))
    profile.has_chat_widget = bool(CHAT_WIDGET_RE.search(all_html))
    profile.tech = _detect_tech(all_html)
    logger.info("site profile %s: pages=%d emails=%d lang=%s booking=%s chat=%s tech=%s", profile.final_url,
                profile.pages_fetched, len(profile.emails), profile.language, profile.has_online_booking,
                profile.has_chat_widget, profile.tech)
    return profile
