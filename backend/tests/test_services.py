"""Tests for app.services.* integration clients (no real network; respx + monkeypatch)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO

import httpx
import pytest
import respx

from app.config import Settings
from app.services import calcom, pdf, resend_client, storage, stripe_client, telegram, unsubscribe


def _svc_settings(**overrides) -> Settings:
    """Settings object with defaults + overrides, bypassing env/.env loading."""
    base = dict(dry_run=False, public_base_url="https://app.june64.test", resend_api_key="re_test_key",
                resend_from_email="hello@june64.test", resend_from_name="Team June64", resend_reply_to="hello@june64.test",
                telegram_bot_token="123:ABC", telegram_chat_id="42", calcom_booking_url="https://cal.com/june64/intro-call",
                calcom_api_key="cal_test", stripe_secret_key="sk_test_x")
    base.update(overrides)
    return Settings.model_construct(**base)


def _patch_settings(monkeypatch, module, **overrides) -> Settings:
    s = _svc_settings(**overrides)
    monkeypatch.setattr(module, "get_settings", lambda: s)
    return s


# --------------------------------------------------------------------------------------
# Resend
# --------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_resend_send_dry_run(monkeypatch):
    _patch_settings(monkeypatch, resend_client, dry_run=True)
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post("https://api.resend.com/emails").mock(return_value=httpx.Response(200, json={"id": "real"}))
        res = await resend_client.send_email(to="x@y.com", subject="Hi", html="<p>hi</p>", text="hi")
    assert res.id.startswith("dry_")
    assert res.provider == "resend" and res.status == "dry_run"
    assert not route.called


@pytest.mark.asyncio
async def test_resend_send_live(monkeypatch):
    _patch_settings(monkeypatch, resend_client, dry_run=False)
    with respx.mock() as mock:
        route = mock.post("https://api.resend.com/emails").mock(return_value=httpx.Response(200, json={"id": "em_123"}))
        res = await resend_client.send_email(
            to="x@y.com", subject="Hi", html="<p>hi</p>", text="hi",
            headers={"X-Unsubscribe-Token": "tok123"}, tags={"campaign": "dental uk", "step": "1"},
            in_reply_to="<abc@x>", references=["<abc@x>"],
        )
    assert res.id == "em_123" and res.status == "queued"
    body = json.loads(route.calls[0].request.content)
    assert body["from"] == "Team June64 <hello@june64.test>"
    assert body["to"] == ["x@y.com"]
    assert body["headers"]["List-Unsubscribe"] == "<mailto:hello@june64.test?subject=unsubscribe>, <https://app.june64.test/u/tok123>"
    assert "X-Unsubscribe-Token" not in body["headers"]
    assert body["headers"]["In-Reply-To"] == "<abc@x>"
    assert {"name": "campaign", "value": "dental_uk"} in body["tags"]
    assert route.calls[0].request.headers["authorization"] == "Bearer re_test_key"


@pytest.mark.asyncio
async def test_resend_send_4xx_raises(monkeypatch):
    _patch_settings(monkeypatch, resend_client, dry_run=False)
    with respx.mock() as mock:
        mock.post("https://api.resend.com/emails").mock(return_value=httpx.Response(422, json={"message": "bad"}))
        with pytest.raises(resend_client.EmailSendError):
            await resend_client.send_email(to="x@y.com", subject="Hi", html="", text="hi")


@pytest.mark.asyncio
async def test_resend_retries_on_5xx(monkeypatch):
    _patch_settings(monkeypatch, resend_client, dry_run=False)
    monkeypatch.setattr("app.services._http.wait_exponential", lambda **kw: __import__("tenacity").wait_none())
    with respx.mock() as mock:
        route = mock.post("https://api.resend.com/emails").mock(side_effect=[httpx.Response(503), httpx.Response(200, json={"id": "em_ok"})])
        res = await resend_client.send_email(to="x@y.com", subject="Hi", html="", text="hi")
    assert res.id == "em_ok"
    assert route.call_count == 2


def _svix_headers(body: bytes, secret_b64: str, ts: int, msg_id: str = "msg_1") -> dict:
    key = base64.b64decode(secret_b64)
    sig = base64.b64encode(hmac.new(key, f"{msg_id}.{ts}.{body.decode()}".encode(), hashlib.sha256).digest()).decode()
    return {"svix-id": msg_id, "svix-timestamp": str(ts), "svix-signature": f"v1,{sig}"}


def test_svix_verify_valid_and_expired():
    secret_b64 = base64.b64encode(b"0123456789abcdef0123456789abcdef").decode()
    secret = f"whsec_{secret_b64}"
    body = json.dumps({"type": "email.delivered", "data": {"email_id": "e1"}}).encode()
    now = int(time.time())
    assert resend_client.verify_webhook(body, _svix_headers(body, secret_b64, now), secret) is True
    # multiple signatures, one valid
    h = _svix_headers(body, secret_b64, now)
    h["svix-signature"] = "v1,AAAA " + h["svix-signature"]
    assert resend_client.verify_webhook(body, h, secret) is True
    # expired
    assert resend_client.verify_webhook(body, _svix_headers(body, secret_b64, now - 600), secret) is False
    # tampered body
    assert resend_client.verify_webhook(body + b" ", _svix_headers(body, secret_b64, now), secret) is False
    # wrong secret
    assert resend_client.verify_webhook(body, _svix_headers(body, secret_b64, now), "whsec_" + base64.b64encode(b"x" * 32).decode()) is False


def test_parse_resend_event_and_inbound():
    payload = {"type": "email.received", "created_at": "2026-01-02T10:00:00.000Z",
               "data": {"email_id": "in_1", "from": "Jane Doe <jane@acme.de>", "to": ["hello@june64.test"], "subject": "Re: AI receptionist",
                        "text": "Yes, let's talk.\n\nOn Mon, Jan 1, 2026 Team June64 wrote:\n> hello", "html": "<p>Yes</p>",
                        "headers": [{"name": "Message-ID", "value": "<m1@acme.de>"}, {"name": "In-Reply-To", "value": "<o1@june64>"}]}}
    etype, data = resend_client.parse_resend_event(payload)
    assert etype == "email.received"
    mail = resend_client.inbound_from_payload(data)
    assert mail.from_email == "jane@acme.de" and mail.from_name == "Jane Doe"
    assert mail.message_id == "<m1@acme.de>" and mail.in_reply_to == "<o1@june64>"
    assert mail.to == ["hello@june64.test"]
    assert resend_client.strip_quoted_reply(mail.text) == "Yes, let's talk."


@pytest.mark.asyncio
async def test_fetch_inbound_falls_back(monkeypatch):
    _patch_settings(monkeypatch, resend_client, dry_run=False)
    with respx.mock() as mock:
        mock.get("https://api.resend.com/emails/receiving/in_1").mock(return_value=httpx.Response(404))
        mock.get("https://api.resend.com/emails/in_1").mock(return_value=httpx.Response(200, json={"id": "in_1", "from": "a@b.com", "subject": "s", "html": "<p>Hello <b>there</b></p>"}))
        mail = await resend_client.fetch_inbound("in_1")
    assert mail.from_email == "a@b.com" and "Hello" in mail.text


@pytest.mark.parametrize("text, expected", [
    ("Thanks, sounds good.\n\nOn Tue, 3 Feb 2026 at 09:12, Team June64 <hello@june64.com>\nwrote:\n> Hi Jane", "Thanks, sounds good."),
    ("Danke, gerne.\n\nAm 03.02.2026 um 09:12 schrieb Team June64:\n> Hallo", "Danke, gerne."),
    ("Merci, avec plaisir.\n\nLe 3 févr. 2026 à 09:12, Team June64 <hello@june64.com> a écrit :\n> Bonjour", "Merci, avec plaisir."),
    ("Perfecto.\n\nEl 3 feb 2026, a las 9:12, Team June64 escribió:\n> Hola", "Perfecto."),
    ("Va bene.\n\nIl giorno 3 feb 2026 Team June64 ha scritto:\n> Ciao", "Va bene."),
    ("Prima.\n\nOp 3 feb. 2026 om 09:12 schreef Team June64:\n> Hoi", "Prima."),
    ("Sure.\n\n-----Original Message-----\nFrom: Team June64\nSent: Monday\n", "Sure."),
    ("Sure.\n\nFrom: Team June64 <hello@june64.com>\nSent: Monday, 2 February 2026 09:00\nTo: Jane\nSubject: Re: x\n\nold", "Sure."),
    ("Let's do Thursday.\n-- \nJane Doe\nCEO", "Let's do Thursday."),
    ("No quotes here at all.", "No quotes here at all."),
])
def test_strip_quoted_reply(text, expected):
    assert resend_client.strip_quoted_reply(text) == expected


# --------------------------------------------------------------------------------------
# Telegram
# --------------------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_telegram_send_splits_and_keyboard(monkeypatch):
    _patch_settings(monkeypatch, telegram, dry_run=False)
    counter = {"n": 0}

    def _reply(request):
        counter["n"] += 1
        return httpx.Response(200, json={"ok": True, "result": {"message_id": counter["n"]}})

    long_text = "\n".join(f"line {i} " + "x" * 80 for i in range(120))  # ~10k chars
    with respx.mock() as mock:
        route = mock.post("https://api.telegram.org/bot123:ABC/sendMessage").mock(side_effect=_reply)
        mid = await telegram.send_message(long_text, buttons=[[("Approve", "approve:deal:1"), ("Reject", "reject:deal:1")], [("Snooze", "s" * 100)]])
    assert route.call_count == 3
    assert mid == 3
    payloads = [json.loads(c.request.content) for c in route.calls]
    assert all(len(p["text"]) <= telegram.MAX_MESSAGE_CHARS for p in payloads)
    assert "".join(p["text"] for p in payloads).replace("\n", "").replace(" ", "") == long_text.replace("\n", "").replace(" ", "")
    assert "reply_markup" not in payloads[0] and "reply_markup" not in payloads[1]
    kb = payloads[2]["reply_markup"]["inline_keyboard"]
    assert kb[0][0] == {"text": "Approve", "callback_data": "approve:deal:1"}
    assert len(kb[1][0]["callback_data"].encode()) <= 64
    assert payloads[0]["chat_id"] == "42" and payloads[0]["parse_mode"] == "HTML"


@pytest.mark.asyncio
async def test_telegram_missing_token_returns_none(monkeypatch):
    _patch_settings(monkeypatch, telegram, telegram_bot_token="", dry_run=False)
    assert await telegram.send_message("hi") is None
    assert await telegram.edit_message(1, "x") is False


@pytest.mark.asyncio
async def test_telegram_dry_run_and_helpers(monkeypatch):
    _patch_settings(monkeypatch, telegram, dry_run=True)
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(url__regex=r"https://api\.telegram\.org/.*")
        mid = await telegram.send_message("hello <b>x</b>")
    assert isinstance(mid, int) and not route.called
    assert telegram.html_escape("a<b>&c") == "a&lt;b&gt;&amp;c"
    assert telegram.verify_secret("s3cret", "s3cret") and not telegram.verify_secret("nope", "s3cret") and not telegram.verify_secret(None, "s3cret")


# --------------------------------------------------------------------------------------
# Cal.com
# --------------------------------------------------------------------------------------

CAL_PAYLOAD = {
    "triggerEvent": "BOOKING_CREATED",
    "createdAt": "2026-02-03T09:00:00Z",
    "payload": {
        "uid": "abc123", "bookingId": 991, "title": "Intro call between Team June64 and Jane", "status": "ACCEPTED",
        "startTime": "2026-02-05T10:00:00Z", "endTime": "2026-02-05T10:30:00Z",
        "attendees": [{"name": "Jane Doe", "email": "Jane@Acme.de", "timeZone": "Europe/Berlin"}],
        "organizer": {"name": "Team June64", "timeZone": "Europe/London"},
        "metadata": {"videoCallUrl": "https://meet.google.com/xyz"},
        "responses": {"notes": "Interested in voice agent"},
    },
}


def test_calcom_parse_and_verify(monkeypatch):
    _patch_settings(monkeypatch, calcom)
    trigger, booking = calcom.parse_webhook(CAL_PAYLOAD)
    assert trigger == "BOOKING_CREATED" and booking is not None
    assert booking.uid == "abc123" and booking.booking_id == 991
    assert booking.attendee_email == "jane@acme.de" and booking.attendee_name == "Jane Doe"
    assert booking.timezone == "Europe/Berlin"
    assert booking.start == datetime(2026, 2, 5, 10, 0, tzinfo=timezone.utc)
    assert booking.join_url == "https://meet.google.com/xyz" and booking.status == "accepted"
    assert booking.responses["notes"] == "Interested in voice agent"
    assert calcom.parse_webhook({"triggerEvent": "FORM_SUBMITTED", "payload": {}}) == ("FORM_SUBMITTED", None)

    body = json.dumps(CAL_PAYLOAD).encode()
    sig = hmac.new(b"calsecret", body, hashlib.sha256).hexdigest()
    assert calcom.verify_webhook(body, sig, "calsecret") is True
    assert calcom.verify_webhook(body, sig, "other") is False
    assert calcom.verify_webhook(body, None, "calsecret") is False

    link = calcom.booking_link({"name": "Jane Doe", "email": "jane@acme.de", "notes": "AI receptionist", "ignored": "x"})
    assert link.startswith("https://cal.com/june64/intro-call?") and "name=Jane+Doe" in link and "ignored" not in link
    assert calcom.booking_url_parts() == ("june64", "intro-call")


@pytest.mark.asyncio
async def test_calcom_slots_and_failure(monkeypatch):
    _patch_settings(monkeypatch, calcom)
    start, end = datetime(2026, 2, 5, tzinfo=timezone.utc), datetime(2026, 2, 6, tzinfo=timezone.utc)
    with respx.mock() as mock:
        route = mock.get("https://api.cal.com/v2/slots/available").mock(return_value=httpx.Response(200, json={
            "status": "success", "data": {"slots": {"2026-02-05": [{"time": "2026-02-05T10:00:00.000Z"}, {"time": "2026-02-05T09:00:00.000Z"}]}}}))
        slots = await calcom.available_slots(start, end, "Europe/London", event_type_id=77)
    assert [s.hour for s in slots] == [9, 10]
    assert route.calls[0].request.headers["cal-api-version"] == "2024-08-13"
    assert "eventTypeId=77" in str(route.calls[0].request.url)
    with respx.mock() as mock:
        mock.get("https://api.cal.com/v2/slots/available").mock(return_value=httpx.Response(401, json={"error": "nope"}))
        assert await calcom.available_slots(start, end, "Europe/London", event_type_id=77) == []


# --------------------------------------------------------------------------------------
# Stripe
# --------------------------------------------------------------------------------------

CHECKOUT_EVENT = {
    "id": "evt_1", "type": "checkout.session.completed",
    "data": {"object": {"id": "cs_test_1", "object": "checkout.session", "amount_total": 125050, "currency": "gbp", "payment_status": "paid",
                        "customer_details": {"email": "Jane@Acme.de"}, "payment_link": "plink_1",
                        "metadata": {"deal_id": "d1", "kind": "advance"}}},
}


def test_stripe_parse_payment_event():
    out = stripe_client.parse_payment_event(CHECKOUT_EVENT)
    assert out == {"event_id": "evt_1", "type": "checkout.session.completed", "amount": Decimal("1250.50"), "currency": "GBP",
                   "metadata": {"deal_id": "d1", "kind": "advance"}, "object_id": "cs_test_1", "customer_email": "jane@acme.de", "payment_link": "plink_1"}
    pi = {"id": "evt_2", "type": "payment_intent.succeeded",
          "data": {"object": {"id": "pi_1", "amount_received": 150000, "currency": "jpy", "receipt_email": "x@y.jp", "metadata": {"deal_id": "d2"}}}}
    out2 = stripe_client.parse_payment_event(pi)
    assert out2["amount"] == Decimal(150000) and out2["currency"] == "JPY" and out2["customer_email"] == "x@y.jp"
    assert stripe_client.parse_payment_event({"id": "evt_3", "type": "payment_intent.succeeded", "data": {"object": {"id": "pi_2", "amount": 100, "currency": "gbp", "metadata": {}}}}) is None
    assert stripe_client.parse_payment_event({"id": "evt_4", "type": "charge.refunded", "data": {"object": {}}}) is None
    assert stripe_client.to_minor_units(Decimal("1250.50"), "GBP") == 125050
    assert stripe_client.to_minor_units(1500, "JPY") == 1500


@pytest.mark.asyncio
async def test_stripe_create_payment_link_dry_run(monkeypatch):
    _patch_settings(monkeypatch, stripe_client, dry_run=True)
    monkeypatch.setattr(stripe_client, "_create_link_blocking", lambda **kw: (_ for _ in ()).throw(AssertionError("must not call stripe")))
    url, link_id = await stripe_client.create_payment_link(amount=Decimal("1250"), currency="gbp", name="Advance", description="50% advance",
                                                           metadata={"deal_id": "d1"}, after_url="https://app.june64.test/thanks")
    assert link_id.startswith("dry_") and url.startswith("https://app.june64.test/")


# --------------------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------------------

def _page_count(data: bytes) -> int:
    try:
        from pypdf import PdfReader
    except ImportError:  # pragma: no cover
        return data.count(b"/Type /Page") - data.count(b"/Type /Pages")
    return len(PdfReader(BytesIO(data)).pages)


DEAL = {
    "title": "AI Voice Agent for Acme Dental",
    "summary": "Acme Dental misses around 30 calls a week. We propose an AI receptionist that answers every call 24/7.",
    "scope": "Two-location practice, 6 staff, Dentally PMS, calls in German and English.",
    "deliverables": ["Inbound call flow in German & English", "Calendar + Dentally integration", "SMS reminders", "Weekly analytics report"],
    "timeline": [{"phase": "Discovery & call-flow design", "weeks": 1, "outcome": "Signed-off scripts"},
                 {"phase": "Build & integrate", "weeks": 2, "outcome": "Working agent on test number"},
                 {"phase": "Pilot & go-live", "weeks": 1, "outcome": "Live on main line"}],
    "one_off": 2500, "monthly": 450, "currency": "EUR", "advance_pct": 50, "discount_pct": 10, "discount_reason": "100% paid upfront",
    "next_steps": ["Confirm scope", "Sign agreement", "Pay advance", "Kick-off"],
}
COMPANY = {"name": "Acme Dental GmbH", "legal_name": "Acme Dental GmbH", "city": "Munich", "country": "Germany", "website": "https://acme-dental.de"}
CONTACT = {"name": "Dr. Jane Doe", "title": "Practice Owner", "email": "jane@acme-dental.de"}


def test_pdf_proposal():
    from app.config import services_cfg
    service = services_cfg()["services"]["voice_agent"]
    data = pdf.build_proposal_pdf(deal=DEAL, company=COMPANY, contact=CONTACT, service=service, language="de",
                                  cover_note="Sehr geehrte Frau Dr. Doe,\n\nvielen Dank für das Gespräch. Anbei unser Vorschlag.\n\nMit freundlichen Grüßen\nAman")
    assert data.startswith(b"%PDF")
    assert _page_count(data) >= 3  # cover + German note + body
    data_en = pdf.build_proposal_pdf(deal=DEAL, company=COMPANY, contact=CONTACT, service=service)
    assert data_en.startswith(b"%PDF") and _page_count(data_en) >= 2


def test_pdf_contract_and_brief():
    data = pdf.build_contract_pdf(deal=DEAL, company=COMPANY, contact=CONTACT)
    assert data.startswith(b"%PDF")
    assert 1 <= _page_count(data) <= 3
    brief = pdf.build_brief_pdf(title="Pre-call brief: Acme Dental", sections=[("Company", "Two-location dental practice in Munich. ₹ emoji 🚀 removed."),
                                                                             ("Talking points", "- Missed calls\n- German-first\n- Dentally PMS")])
    assert brief.startswith(b"%PDF") and _page_count(brief) >= 1


def test_pdf_helpers():
    assert pdf.fmt_money(2500, "GBP") == "GBP 2,500"
    assert pdf.fmt_money(Decimal("1250.5"), "EUR") == "EUR 1,250.50"
    assert pdf.sanitize("A & B <b>bold</b> ₹ 🚀 café") == "A &amp; B <b>bold</b> café"


# --------------------------------------------------------------------------------------
# Unsubscribe + storage
# --------------------------------------------------------------------------------------

def test_unsubscribe_round_trip():
    tok = unsubscribe.make_token("Jane@Acme.de", "secret1")
    assert "/" not in tok and "+" not in tok
    assert unsubscribe.parse_token(tok, "secret1") == "jane@acme.de"
    assert unsubscribe.parse_token(tok, "secret2") is None
    assert unsubscribe.parse_token(tok[:-1] + ("A" if tok[-1] != "A" else "B"), "secret1") is None
    assert unsubscribe.parse_token("garbage", "secret1") is None
    assert unsubscribe.parse_token("", "secret1") is None


@pytest.mark.asyncio
async def test_storage_save_and_traversal(monkeypatch, tmp_path):
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path))
    _patch_settings(monkeypatch, storage)
    url = await storage.save_bytes(b"%PDF-1.4 test", "Proposal Acme Dental.PDF", "docs")
    assert url.startswith("https://app.june64.test/files/docs/proposal-acme-dental-")
    assert url.endswith(".pdf")
    name = url.rsplit("/", 1)[-1]
    assert storage.resolve_path("docs", name).read_bytes() == b"%PDF-1.4 test"
    for bad_sub, bad_name in [("../etc", "passwd"), ("docs", "../x.pdf"), ("docs", "a/b.pdf"), ("docs", ".hidden"), ("docs/../..", "x.pdf")]:
        with pytest.raises(ValueError):
            storage.resolve_path(bad_sub, bad_name)
    assert storage.resolve_path("docs", "ok.pdf").is_relative_to(tmp_path.resolve())


# --------------------------------------------------------------------------------------
# Resend inbound polling
# --------------------------------------------------------------------------------------
@respx.mock
async def test_resend_inbound_poll_fetches_only_new(monkeypatch):
    from app.services import resend_inbound
    _patch_settings(monkeypatch, resend_inbound, dry_run=False)
    _patch_settings(monkeypatch, resend_client, dry_run=False)
    resend_inbound._seen.clear()
    respx.get("https://api.resend.com/emails/receiving").mock(return_value=httpx.Response(200, json={"object": "list", "data": [
        {"id": "r1", "from": "a@x.com", "subject": "s1"}, {"id": "r2", "from": "b@y.com", "subject": "s2"}]}))
    respx.get("https://api.resend.com/emails/receiving/r2").mock(return_value=httpx.Response(200, json={
        "id": "r2", "from": "Bob <b@y.com>", "to": ["hello@june64.uk"], "subject": "Re: hi", "text": "Interested, how much?",
        "headers": [{"name": "Message-ID", "value": "<m2@y.com>"}], "created_at": "2026-12-29T10:00:00Z"}))
    mails = await resend_inbound.fetch_new(already_known={"r1"})
    assert [m.message_id for m in mails] == ["<m2@y.com>"]
    assert mails[0].from_email == "b@y.com" and mails[0].raw["resend_receiving_id"] == "r2"
    # second poll: r2 now remembered in-process, nothing new
    assert await resend_inbound.fetch_new(already_known={"r1"}) == []


# --------------------------------------------------------------------------------------
# LLM response shape
# --------------------------------------------------------------------------------------
def test_coerce_shape_unwraps_single_object_list():
    from app.llm.router import coerce_shape
    obj_hint, arr_hint = '{"score": 0-100}', '[{"a": 1}]'
    # a model that wrapped the object in a list
    assert coerce_shape([{"score": 78}], obj_hint) == {"score": 78}
    # already correct shapes pass through
    assert coerce_shape({"score": 78}, obj_hint) == {"score": 78}
    assert coerce_shape([{"a": 1}], arr_hint) == [{"a": 1}]
    # a lone object where a list was asked for
    assert coerce_shape({"a": 1}, arr_hint) == [{"a": 1}]
    # nothing usable, and no hint at all
    assert coerce_shape(["x"], obj_hint) == {}
    assert coerce_shape([1, 2], None) == [1, 2]
