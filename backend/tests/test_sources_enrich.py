"""Tests for lead sources and enrichment modules (HTTP mocked with respx, DNS/SMTP via monkeypatch)."""
from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta

import httpx
import pytest
import respx

from app.config import Settings
from app.enrich import verifier
from app.enrich.email_finder import find_contacts
from app.enrich.website import fetch_site_profile
from app.sources import registry
from app.sources._signals import maps_signal
from app.sources.apify_maps import ApifyMapsSource
from app.sources.apollo import ApolloSource
from app.sources.companies_house import CompaniesHouseSource
from app.sources.google_places import GooglePlacesSource
from app.sources.meta_ads import MetaAdsSource
from app.sources.serper import SerperJobsSource, SerperPlacesSource, extract_company

SOURCE_KEY_FIELDS = (
    "GOOGLE_PLACES_API_KEY", "APIFY_TOKEN", "APOLLO_API_KEY", "HUNTER_API_KEY", "PROSPEO_API_KEY", "SNOV_CLIENT_ID",
    "SNOV_CLIENT_SECRET", "SERPER_API_KEY", "TAVILY_API_KEY", "COMPANIES_HOUSE_API_KEY", "META_ADS_TOKEN",
)


def make_settings(**overrides: str) -> Settings:
    """Settings with every lead-source key blank unless overridden, ignoring .env files and the environment."""
    values = {k: "" for k in SOURCE_KEY_FIELDS}
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


# ---------------------------------------------------------------- google places

GOOGLE_PLACE = {
    "id": "ChIJ123",
    "displayName": {"text": "Smile Dental"},
    "formattedAddress": "1 High St, Manchester M1 1AA, UK",
    "websiteUri": "https://www.smiledental.co.uk/",
    "internationalPhoneNumber": "+44 161 000 0000",
    "rating": 4.6,
    "userRatingCount": 120,
    "primaryType": "dentist",
    "primaryTypeDisplayName": {"text": "Dentist"},
    "businessStatus": "OPERATIONAL",
    "addressComponents": [
        {"longText": "Manchester", "shortText": "Manchester", "types": ["locality", "political"]},
        {"longText": "England", "shortText": "England", "types": ["administrative_area_level_1", "political"]},
        {"longText": "United Kingdom", "shortText": "GB", "types": ["country", "political"]},
    ],
    "reviews": [
        {"rating": 5, "text": {"text": "Lovely staff, great treatment."}},
        {"rating": 2, "text": {"text": "Tried to call three times, nobody answered the phone and voicemail was full."}},
    ],
}


@pytest.mark.asyncio
@respx.mock
async def test_google_places_parsing_and_signal():
    closed = dict(GOOGLE_PLACE, id="closed", businessStatus="CLOSED_PERMANENTLY")
    no_site = {
        "id": "nosite", "displayName": {"text": "Corner Dental"}, "rating": 4.1, "userRatingCount": 30,
        "businessStatus": "OPERATIONAL", "websiteUri": "https://www.facebook.com/cornerdental",
        "addressComponents": [{"longText": "Leeds", "shortText": "Leeds", "types": ["locality"]},
                              {"longText": "United Kingdom", "shortText": "GB", "types": ["country"]}],
    }
    route = respx.post("https://places.googleapis.com/v1/places:searchText").mock(
        side_effect=[
            httpx.Response(200, json={"places": [GOOGLE_PLACE, closed], "nextPageToken": "tok2"}),
            httpx.Response(200, json={"places": [no_site]}),
        ]
    )
    src = GooglePlacesSource(settings=make_settings(GOOGLE_PLACES_API_KEY="k"))
    assert src.available()
    leads = await src.search({"text": "dentist in Manchester", "min_rating": 4.0, "min_reviews": 20}, "GB", "Manchester", 10)

    assert route.call_count == 2
    assert route.calls[0].request.headers["X-Goog-Api-Key"] == "k"
    assert "places.reviews" in route.calls[0].request.headers["X-Goog-FieldMask"]
    assert [l.name for l in leads] == ["Smile Dental", "Corner Dental"]

    smile = leads[0]
    assert smile.domain == "smiledental.co.uk"
    assert smile.city == "Manchester" and smile.region == "England" and smile.country == "GB"
    assert smile.category == "Dentist" and smile.google_place_id == "ChIJ123"
    assert smile.rating == 4.6 and smile.review_count == 120
    # busy (+20) + complaint review (+30) + no hours (+5)
    assert smile.signal_strength == 55
    assert "Busy, well-rated" in smile.signal and "nobody answered the phone" in smile.signal

    corner = leads[1]
    assert corner.domain is None and corner.website is None  # facebook page is not a website
    assert corner.signal.startswith("No website") and corner.signal_strength == 35


def test_maps_signal_caps_and_snippet_length():
    long_review = "phone " * 60
    text, strength = maps_signal(None, 4.9, 500, [(long_review, 1.0)], has_hours=False)
    assert strength == 85
    quoted = text.split('"')[1]
    assert len(quoted) <= 120
    assert maps_signal("https://x.com", 3.0, 2, [], True) == ("Found on Google Maps", 0)


# ---------------------------------------------------------------- serper jobs

@pytest.mark.parametrize(
    "title,expected",
    [
        ("Receptionist - Acme Dental | LinkedIn", "Acme Dental"),
        ("Acme Dental hiring Receptionist in Manchester, England | LinkedIn", "Acme Dental"),
        ("Receptionist job at Bright Smiles in Manchester - Indeed.com", "Bright Smiles"),
        ("Receptionist - Manchester - Northern Clinic | Indeed.com", "Northern Clinic"),
        ("Receptionist Jobs in Manchester | Indeed.com", None),
    ],
)
def test_extract_company(title, expected):
    assert extract_company(title, "Receptionist", "Manchester") == expected


@pytest.mark.asyncio
@respx.mock
async def test_serper_jobs_search_builds_leads():
    route = respx.post("https://google.serper.dev/search").mock(
        side_effect=[
            httpx.Response(200, json={"organic": [
                {"title": "Receptionist - Acme Dental | LinkedIn", "link": "https://linkedin.com/jobs/1", "snippet": "..."},
                {"title": "Acme Dental hiring Receptionist in Manchester | LinkedIn", "link": "https://linkedin.com/jobs/2"},
            ]}),
            httpx.Response(200, json={"organic": [
                {"title": "Receptionist job at Bright Smiles in Manchester", "link": "https://indeed.com/x"},
            ]}),
        ]
    )
    src = SerperJobsSource(settings=make_settings(SERPER_API_KEY="s"))
    leads = await src.search({"role": "receptionist", "location": "Manchester", "sites": ["linkedin.com/jobs", "indeed.com"]}, "GB", None, 10)

    assert route.calls[0].request.headers["X-API-KEY"] == "s"
    body = json.loads(route.calls[0].request.content)
    assert body["q"] == 'site:linkedin.com/jobs "receptionist" "Manchester"' and body["gl"] == "gb"
    assert [l.name for l in leads] == ["Acme Dental", "Bright Smiles"]  # deduped
    assert leads[0].signal == "Hiring a receptionist (job post seen on linkedin.com)"
    assert leads[0].signal_strength == 70 and leads[0].country == "GB"
    assert leads[1].signal.endswith("(job post seen on indeed.com)")


# ---------------------------------------------------------------- apollo

@pytest.mark.asyncio
@respx.mock
async def test_apollo_groups_people_by_organisation():
    recent = (date.today() - timedelta(days=30)).isoformat()
    org = {"id": "org1", "name": "Acme Dental Ltd", "website_url": "http://www.acmedental.co.uk", "primary_domain": "acmedental.co.uk",
           "industry": "health, wellness & fitness", "estimated_num_employees": 12, "founded_year": 2015,
           "short_description": "A dental practice.", "city": "Manchester", "state": "England", "country": "United Kingdom",
           "latest_funding_stage": "Seed", "latest_funding_round_date": recent}
    people = [
        {"first_name": "Jane", "last_name": "Doe", "name": "Jane Doe", "title": "Owner", "email": "jane@acmedental.co.uk",
         "linkedin_url": "https://linkedin.com/in/jane", "organization": org},
        {"first_name": "Bob", "last_name": "Ray", "name": "Bob Ray", "title": "Practice Manager",
         "email": "email_not_unlocked@domain.com", "organization": org},
        {"first_name": "Zed", "last_name": "Q", "name": "Zed Q", "title": "CEO", "email": "zed@other.com",
         "organization": {"id": "org2", "name": "Other Co", "primary_domain": "other.com", "country": "Germany"}},
    ]
    route = respx.post("https://api.apollo.io/api/v1/mixed_people/api_search").mock(return_value=httpx.Response(200, json={"people": people}))
    src = ApolloSource(settings=make_settings(APOLLO_API_KEY="a"))
    leads = await src.search({"titles": ["owner"], "keywords": ["dental"], "locations": ["United Kingdom"]}, "GB", None, 10)

    assert route.calls[0].request.headers["x-api-key"] == "a"
    assert len(leads) == 2
    acme = leads[0]
    assert acme.domain == "acmedental.co.uk" and acme.country == "GB" and acme.employee_count == 12
    assert len(acme.contacts) == 2
    assert acme.contacts[0].email == "jane@acmedental.co.uk" and acme.contacts[0].email_source == "apollo"
    assert acme.contacts[0].is_decision_maker is True
    assert acme.contacts[1].email is None  # locked placeholder dropped
    assert acme.signal.startswith("Decision-maker found: Owner") and "Raised funding recently" in acme.signal
    assert acme.signal_strength == 70
    assert leads[1].country == "DE" and leads[1].signal_strength == 40


@pytest.mark.asyncio
@respx.mock
async def test_apollo_enrich_person():
    respx.post("https://api.apollo.io/api/v1/people/match").mock(return_value=httpx.Response(200, json={
        "person": {"first_name": "Jane", "last_name": "Doe", "title": "Owner", "email": "jane@acmedental.co.uk"}}))
    src = ApolloSource(settings=make_settings(APOLLO_API_KEY="a"))
    contact = await src.enrich_person("Jane", "Doe", "acmedental.co.uk")
    assert contact is not None and contact.email == "jane@acmedental.co.uk" and contact.title == "Owner"


# ---------------------------------------------------------------- companies house

@pytest.mark.asyncio
@respx.mock
async def test_companies_house_mapping_and_officers():
    search = respx.get("https://api.company-information.service.gov.uk/advanced-search/companies").mock(
        return_value=httpx.Response(200, json={"items": [
            {"company_name": "NEW SMILE DENTAL LTD", "company_number": "15001234", "date_of_creation": "2025-11-02",
             "company_status": "active", "sic_codes": ["86230"],
             "registered_office_address": {"address_line_1": "10 Oxford Road", "locality": "Manchester", "postal_code": "M1 5QA",
                                           "country": "England"}},
        ]})
    )
    officers = respx.get("https://api.company-information.service.gov.uk/company/15001234/officers").mock(
        return_value=httpx.Response(200, json={"items": [
            {"name": "SMITH, John Paul", "officer_role": "director"},
            {"name": "OLD, Director", "officer_role": "director", "resigned_on": "2025-01-01"},
            {"name": "SEC, Retary", "officer_role": "secretary"},
        ]})
    )
    src = CompaniesHouseSource(settings=make_settings(COMPANIES_HOUSE_API_KEY="ch"))
    leads = await src.search({"sic_codes": ["86230"], "incorporated_within_days": 120}, "GB", None, 10)

    req = search.calls[0].request
    assert req.headers["Authorization"].startswith("Basic ")
    assert req.url.params["sic_codes"] == "86230" and req.url.params["company_status"] == "active"
    assert req.url.params["incorporated_from"] == (date.today() - timedelta(days=120)).isoformat()
    assert len(leads) == 1
    lead = leads[0]
    assert lead.country == "GB" and lead.city == "Manchester" and lead.source_ref == "15001234"
    assert lead.address == "10 Oxford Road, Manchester, M1 5QA, England"
    assert lead.signal == "Newly incorporated UK company (2025-11-02)" and lead.signal_strength == 35
    assert lead.raw["sic_codes"] == ["86230"]

    contacts = await src.officers("15001234")
    assert officers.called
    assert len(contacts) == 1
    assert contacts[0].full_name == "John Paul Smith" and contacts[0].first_name == "John" and contacts[0].last_name == "Smith"
    assert contacts[0].title == "Director" and contacts[0].is_decision_maker


# ---------------------------------------------------------------- meta ads

@pytest.mark.asyncio
@respx.mock
async def test_meta_ads_groups_by_page():
    ads = [
        {"page_id": "p1", "page_name": "Glow Clinic", "ad_creative_link_captions": ["GLOWCLINIC.CO.UK"],
         "ad_delivery_start_time": "2025-10-01", "publisher_platforms": ["facebook"], "ad_snapshot_url": "https://fb.com/a1"},
        {"page_id": "p1", "page_name": "Glow Clinic", "ad_creative_link_captions": ["glowclinic.co.uk"],
         "ad_delivery_start_time": "2025-09-15", "publisher_platforms": ["instagram"]},
        {"page_id": "p1", "page_name": "Glow Clinic", "ad_delivery_start_time": "2025-12-01"},
        {"page_id": "p2", "page_name": "Solo Ad Co", "ad_delivery_start_time": "2025-12-01"},
    ]
    route = respx.get("https://graph.facebook.com/v21.0/ads_archive").mock(return_value=httpx.Response(200, json={"data": ads}))
    src = MetaAdsSource(settings=make_settings(META_ADS_TOKEN="t"))
    leads = await src.search({"search_terms": "dentist", "min_ads": 2}, "GB", None, 10)

    params = route.calls[0].request.url.params
    assert params["access_token"] == "t" and params["ad_reached_countries"] == '["GB"]' and params["ad_active_status"] == "ACTIVE"
    assert len(leads) == 1
    lead = leads[0]
    assert lead.name == "Glow Clinic" and lead.source_ref == "p1" and lead.domain == "glowclinic.co.uk"
    assert lead.website == "https://glowclinic.co.uk"
    assert lead.signal == "Running 3 active ads since 2025-09-15" and lead.signal_strength == 75
    assert sorted(lead.raw["platforms"]) == ["facebook", "instagram"]


# ---------------------------------------------------------------- website profile

HOME_HTML = """<!doctype html><html lang="de"><head><title>Zahnarztpraxis Müller</title>
<meta name="description" content="Ihre Zahnarztpraxis in Berlin"></head>
<body><script src="https://cdn.shopify.com/s/x.js"></script>
<p>Willkommen in unserer Praxis. Wir sind für Sie da.</p>
<a href="/kontakt">Kontakt</a>
<a href="https://www.doctolib.de/zahnarzt/berlin/mueller">Termin online buchen</a>
<a href="https://www.instagram.com/praxismueller">Instagram</a>
<a href="tel:+493012345678">Anrufen</a>
</body></html>"""

CONTACT_HTML = """<html><body><h1>Kontakt</h1>
<a href="mailto:Dr.Mueller@praxis-mueller.de?subject=Hi">Mail</a>
<p>info@praxis-mueller.de</p></body></html>"""


@pytest.mark.asyncio
@respx.mock
async def test_fetch_site_profile():
    respx.get("https://praxis-mueller.de/").mock(return_value=httpx.Response(200, html=HOME_HTML))
    respx.get("https://praxis-mueller.de/kontakt").mock(return_value=httpx.Response(200, html=CONTACT_HTML))
    respx.get(url__regex=r"https://praxis-mueller\.de/.*").mock(return_value=httpx.Response(404))

    profile = await fetch_site_profile("praxis-mueller.de", max_pages=3)

    assert profile.ok and profile.error is None
    assert profile.title == "Zahnarztpraxis Müller" and profile.description == "Ihre Zahnarztpraxis in Berlin"
    assert profile.language == "de"
    assert "dr.mueller@praxis-mueller.de" in profile.emails and "info@praxis-mueller.de" in profile.emails
    assert profile.phone == "+493012345678"
    assert profile.social["instagram"] == "https://www.instagram.com/praxismueller"
    assert profile.has_online_booking is True
    assert profile.has_chat_widget is False
    assert "shopify" in profile.tech
    assert profile.pages_fetched == 2  # home + /kontakt; a 404 page is not counted
    assert "Willkommen" in profile.text


@pytest.mark.asyncio
@respx.mock
async def test_fetch_site_profile_handles_connection_error():
    respx.get("https://down.example").mock(side_effect=httpx.ConnectError("boom"))
    profile = await fetch_site_profile("https://down.example")
    assert profile.ok is False and "ConnectError" in (profile.error or "")


# ---------------------------------------------------------------- email finder

@pytest.mark.asyncio
@respx.mock
async def test_find_contacts_waterfall_prefers_hunter_personal_over_scraped_role():
    hunter = respx.get("https://api.hunter.io/v2/domain-search").mock(return_value=httpx.Response(200, json={"data": {"emails": [
        {"value": "jane.doe@acme.co.uk", "type": "personal", "confidence": 85, "first_name": "Jane", "last_name": "Doe",
         "position": "Practice Owner", "linkedin": "https://linkedin.com/in/jane"},
    ]}}))
    prospeo = respx.post("https://api.prospeo.io/search-person").mock(return_value=httpx.Response(200, json={"error": False, "results": []}))

    settings = make_settings(HUNTER_API_KEY="h", PROSPEO_API_KEY="p")
    contacts = await find_contacts("acme.co.uk", "Acme", ["info@acme.co.uk"], "GB", max_results=3, settings=settings)

    assert hunter.called and not prospeo.called  # high-confidence decision-maker → stop early
    assert [c.email for c in contacts] == ["jane.doe@acme.co.uk", "info@acme.co.uk"]
    assert contacts[0].confidence == 100 and contacts[0].source == "hunter" and not contacts[0].is_role
    assert contacts[1].is_role and contacts[1].confidence == 40 and contacts[1].source == "scraper"


@pytest.mark.asyncio
@respx.mock
async def test_find_contacts_continues_when_provider_fails():
    respx.get("https://api.hunter.io/v2/domain-search").mock(return_value=httpx.Response(401, json={"errors": []}))
    # Prospeo is two calls: search returns a masked person with an email status, enrich unmasks it
    respx.post("https://api.prospeo.io/search-person").mock(return_value=httpx.Response(200, json={"error": False, "results": [
        {"person": {"person_id": "p1", "first_name": "Tom", "last_name": "Lee", "current_job_title": "Dentist", "email": {"status": "VERIFIED", "revealed": False, "email": None}}},
        {"person": {"person_id": "p2", "first_name": "No", "last_name": "Email", "email": {"status": "UNAVAILABLE", "revealed": None, "email": None}}},
    ]}))
    enrich = respx.post("https://api.prospeo.io/enrich-person").mock(return_value=httpx.Response(200, json={"error": False, "person": {
        "person_id": "p1", "first_name": "Tom", "last_name": "Lee", "current_job_title": "Dentist",
        "email": {"status": "VERIFIED", "revealed": True, "email": "tom@acme.co.uk"}}}))
    settings = make_settings(HUNTER_API_KEY="h", PROSPEO_API_KEY="p")
    contacts = await find_contacts("acme.co.uk", "Acme", [], "GB", settings=settings)
    assert [c.email for c in contacts] == ["tom@acme.co.uk"]
    assert contacts[0].confidence == 90 and contacts[0].source == "prospeo"
    assert enrich.call_count == 1  # the UNAVAILABLE person is never enriched (it would waste a credit)


# ---------------------------------------------------------------- verifier

@pytest.mark.asyncio
async def test_verify_email_bad_syntax():
    result = await verifier.verify_email("not-an-email")
    assert result.status == "invalid" and result.reason == "bad syntax"


@pytest.mark.asyncio
async def test_verify_email_no_mx(monkeypatch):
    async def fake_mx(domain: str, timeout: float) -> list[str]:
        return []

    monkeypatch.setattr(verifier, "_resolve_mx", fake_mx)
    result = await verifier.verify_email("someone@nonexistent-domain.test")
    assert result.status == "invalid" and result.reason == "no mx"


@pytest.mark.asyncio
async def test_verify_email_unknown_when_smtp_blocked(monkeypatch):
    async def fake_mx(domain: str, timeout: float) -> list[str]:
        return ["mx.example.com"]

    async def refuse(*args, **kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr(verifier, "_resolve_mx", fake_mx)
    monkeypatch.setattr(asyncio, "open_connection", refuse)
    result = await verifier.verify_email("someone@example.com", timeout=2.0)
    assert result.status == "unknown" and result.reason == "smtp blocked"


@pytest.mark.asyncio
@respx.mock
async def test_verify_falls_back_to_hunter(monkeypatch):
    async def fake_mx(domain: str, timeout: float) -> list[str]:
        return ["mx.example.com"]

    async def refuse(*args, **kwargs):
        raise OSError("blocked")

    monkeypatch.setattr(verifier, "_resolve_mx", fake_mx)
    monkeypatch.setattr(asyncio, "open_connection", refuse)
    respx.get("https://api.hunter.io/v2/email-verifier").mock(return_value=httpx.Response(200, json={"data": {"status": "deliverable"}}))
    result = await verifier.verify("someone@example.com", settings=make_settings(HUNTER_API_KEY="h"))
    assert result.status == "valid" and result.reason == "hunter: deliverable"


# ---------------------------------------------------------------- availability with no keys

@pytest.mark.asyncio
@respx.mock
async def test_sources_unavailable_without_keys():
    empty = make_settings()
    keyed_sources = [
        GooglePlacesSource(settings=empty), SerperJobsSource(settings=empty), ApolloSource(settings=empty),
        CompaniesHouseSource(settings=empty), MetaAdsSource(settings=empty), ApifyMapsSource(settings=empty),
        SerperPlacesSource(settings=empty),
    ]

    for src in keyed_sources:
        assert src.available() is False, src.name
        assert await src.search({"text": "dentist", "role": "receptionist", "sic_codes": ["86230"], "search_terms": "x",
                                 "titles": ["owner"]}, "GB", "Manchester", 5) == []
    assert not respx.calls  # nothing hit the network


def test_registry_lists_sources():
    assert set(registry.SOURCES) == {"google_places", "serper_places", "serper_jobs", "overpass", "apify_maps", "apollo",
                                     "companies_house", "meta_ads"}
    assert registry.get_source("overpass") is registry.get_source("overpass")
    assert "overpass" in registry.available_sources()  # needs no key
    with pytest.raises(KeyError):
        registry.get_source("nope")


# ---------------------------------------------------------------- researcher reachability

@pytest.mark.asyncio
async def test_researcher_keeps_company_without_website_when_a_contact_has_an_email(monkeypatch):
    """Apollo delivers contacts but no website field; those leads are reachable and must not be dropped."""
    from app.agents import researcher
    calls = {"status": None, "verified": []}

    async def fetchval(sql, *a):
        return 1 if "from contacts" in sql else None

    async def fetch(sql, *a):
        return [{"id": "k1", "email": "owner@acme.com", "email_status": "unverified"}] if "from contacts" in sql else []

    async def set_status(cid, status, **f):
        calls["status"] = (status, f.get("judge_reason"))

    async def execute(sql, *a):
        if "email_status" in sql:
            calls["verified"].append(a)
        return "OK"

    async def verify(email):
        return {"status": "valid"}

    monkeypatch.setattr(researcher.db, "fetchval", fetchval)
    monkeypatch.setattr(researcher.db, "fetch", fetch)
    monkeypatch.setattr(researcher.db, "set_company_status", set_status)
    monkeypatch.setattr(researcher.db, "execute", execute)
    monkeypatch.setattr(researcher.db, "bump", lambda *a, **k: asyncio.sleep(0))
    monkeypatch.setattr("app.enrich.verifier.verify", verify)

    result = await researcher.research_one({"id": "c1", "name": "Acme", "country": "US", "website": None, "domain": None, "raw": {}})
    assert result == "researched"
    assert calls["status"] == ("researched", None)


@pytest.mark.asyncio
@respx.mock
async def test_apollo_drops_organisations_with_no_domain_and_no_email():
    """On Apollo's free tier every field is obfuscated; those leads are uncontactable and must not reach the pipeline."""
    people = [
        {"id": "p1", "first_name": "Ann", "title": "Founder", "email": None,
         "organization": {"id": "o1", "name": "Obfuscated Ltd"}},                      # no domain, no email -> drop
        {"id": "p2", "first_name": "Bo", "last_name": "Li", "title": "CEO", "email": "bo@real.com",
         "organization": {"id": "o2", "name": "Real Ltd"}},                            # email only -> keep
        {"id": "p3", "first_name": "Cy", "title": "Owner", "email": None,
         "organization": {"id": "o3", "name": "Domain Ltd", "primary_domain": "domain.com"}},  # domain only -> keep
    ]
    respx.post("https://api.apollo.io/api/v1/mixed_people/api_search").mock(return_value=httpx.Response(200, json={"people": people}))
    source = ApolloSource(settings=make_settings(APOLLO_API_KEY="k"))
    leads = await source.search({"person_titles": ["founder"]}, "GB", None, limit=10)
    assert sorted(l.name for l in leads) == ["Domain Ltd", "Real Ltd"]
