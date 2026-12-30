"""PDF generation (reportlab, A4) with June64 branding: proposals, services agreements, generic briefs.

Fonts are the built-in Helvetica family, so text is sanitised to the glyphs it supports (no emoji, no
non-Latin scripts). Use `<b>` / `<i>` Paragraph markup in strings for emphasis.
"""
from __future__ import annotations

import logging
import re
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ..config import company_cfg, services_cfg

log = logging.getLogger("services.pdf")

NAVY = colors.HexColor("#0F2A44")
TEAL = colors.HexColor("#1D7A8C")
LIGHT = colors.HexColor("#EEF4F7")
GREY = colors.HexColor("#5A6B7A")

PAGE_W, PAGE_H = A4
MARGIN = 20 * mm

# Characters outside Latin-1 that Helvetica (WinAnsi) still renders.
_EXTRA_OK = set("€‘’“”–—…•™")
_TAG_RE = re.compile(r"</?(b|i|u|br|super|sub|font[^>]*)\s*/?>", re.I)


# --------------------------------------------------------------------------------------
# Text helpers
# --------------------------------------------------------------------------------------

def sanitize(text: Any) -> str:
    """Escape XML specials (keeping <b>/<i>/<u>/<br/> markup) and drop glyphs Helvetica cannot draw."""
    s = "" if text is None else str(text)
    s = "".join(c for c in s if ord(c) < 256 or c in _EXTRA_OK)
    s = re.sub(r"[ \t]{2,}", " ", s)
    # protect allowed markup, escape the rest
    keep: list[str] = []

    def _stash(m: re.Match) -> str:
        keep.append(m.group(0))
        return f"\x00{len(keep) - 1}\x00"

    s = _TAG_RE.sub(_stash, s)
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    s = re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], s)
    return s.replace("\n", "<br/>")


def fmt_money(value: Any, currency: str = "GBP") -> str:
    """`2500 -> 'GBP 2,500'`, `2500.5 -> 'GBP 2,500.50'`."""
    if value is None or value == "":
        return "-"
    try:
        amt = Decimal(str(value))
    except Exception:
        return f"{currency} {value}"
    if amt == amt.to_integral_value():
        return f"{currency} {int(amt):,}"
    return f"{currency} {amt:,.2f}"


def _styles() -> dict[str, ParagraphStyle]:
    base = ParagraphStyle("base", fontName="Helvetica", fontSize=10, leading=14, textColor=colors.black)
    return {
        "body": base,
        "small": ParagraphStyle("small", parent=base, fontSize=8.5, leading=11, textColor=GREY),
        "tiny": ParagraphStyle("tiny", parent=base, fontSize=7.5, leading=9.5, textColor=GREY),
        "h1": ParagraphStyle("h1", parent=base, fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=NAVY, spaceBefore=6, spaceAfter=8),
        "h2": ParagraphStyle("h2", parent=base, fontName="Helvetica-Bold", fontSize=13, leading=16, textColor=TEAL, spaceBefore=10, spaceAfter=4),
        "h3": ParagraphStyle("h3", parent=base, fontName="Helvetica-Bold", fontSize=10.5, leading=13, textColor=NAVY, spaceBefore=6, spaceAfter=2),
        "cover_title": ParagraphStyle("cover_title", parent=base, fontName="Helvetica-Bold", fontSize=30, leading=36, textColor=colors.white),
        "cover_sub": ParagraphStyle("cover_sub", parent=base, fontSize=14, leading=18, textColor=colors.white),
        "cover_meta": ParagraphStyle("cover_meta", parent=base, fontSize=11, leading=15, textColor=NAVY),
        "center": ParagraphStyle("center", parent=base, alignment=TA_CENTER),
        "cell": ParagraphStyle("cell", parent=base, fontSize=9.5, leading=12),
        "cell_b": ParagraphStyle("cell_b", parent=base, fontName="Helvetica-Bold", fontSize=9.5, leading=12),
        "contract": ParagraphStyle("contract", parent=base, fontSize=9, leading=11.5, spaceAfter=3),
        "contract_h": ParagraphStyle("contract_h", parent=base, fontName="Helvetica-Bold", fontSize=9.5, leading=12, textColor=NAVY, spaceBefore=5, spaceAfter=1),
    }


def _company_footer_text() -> str:
    c = company_cfg()
    return (f"{c.get('legal_name', 'JUNE64 LTD')} · Company No. {c.get('companies_house_number', '')} · "
            f"{c.get('registered_address', '')} · {c.get('website', '')}")


def _draw_footer(canvas, doc) -> None:  # noqa: ANN001 - reportlab callback signature
    canvas.saveState()
    canvas.setStrokeColor(TEAL)
    canvas.setLineWidth(0.6)
    canvas.line(MARGIN, 14 * mm, PAGE_W - MARGIN, 14 * mm)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(GREY)
    text = "".join(c for c in _company_footer_text() if ord(c) < 256 or c in _EXTRA_OK)
    canvas.drawString(MARGIN, 9.5 * mm, text[:150])
    canvas.drawRightString(PAGE_W - MARGIN, 9.5 * mm, f"Page {doc.page}")
    canvas.restoreState()


def _draw_cover_band(canvas, doc) -> None:  # noqa: ANN001
    canvas.saveState()
    canvas.setFillColor(NAVY)
    canvas.rect(0, PAGE_H - 110 * mm, PAGE_W, 110 * mm, stroke=0, fill=1)
    canvas.setFillColor(TEAL)
    canvas.rect(0, PAGE_H - 113 * mm, PAGE_W, 3 * mm, stroke=0, fill=1)
    canvas.setFillColor(colors.white)
    canvas.setFont("Helvetica-Bold", 20)
    canvas.drawString(MARGIN, PAGE_H - 25 * mm, company_cfg().get("brand", "June 64"))
    canvas.setFont("Helvetica", 9)
    canvas.drawString(MARGIN, PAGE_H - 31 * mm, company_cfg().get("positioning", "")[:110])
    canvas.restoreState()
    _draw_footer(canvas, doc)


def _doc(buf: BytesIO, title: str) -> SimpleDocTemplate:
    return SimpleDocTemplate(buf, pagesize=A4, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=MARGIN, bottomMargin=22 * mm,
                             title=title, author=company_cfg().get("legal_name", "JUNE64 LTD"), creator="June64 agents")


def _bullets(items: list[Any], style: ParagraphStyle) -> ListFlowable:
    return ListFlowable([ListItem(Paragraph(sanitize(i), style), leftIndent=12) for i in items],
                        bulletType="bullet", start="•", leftIndent=12, bulletFontSize=8, bulletColor=TEAL)


def _table(rows: list[list[Any]], col_widths: list[float], header: bool = True, style: ParagraphStyle | None = None,
           header_style: ParagraphStyle | None = None) -> Table:
    st = _styles()
    style = style or st["cell"]
    header_style = header_style or st["cell_b"]
    hdr_style = ParagraphStyle("hdr", parent=header_style, textColor=colors.white)
    data = []
    for r_i, row in enumerate(rows):
        ps = hdr_style if (header and r_i == 0) else style
        data.append([c if not isinstance(c, str) else Paragraph(sanitize(c), ps) for c in row])
    t = Table(data, colWidths=col_widths, repeatRows=1 if header else 0)
    cmds = [
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D6DE")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("ROWBACKGROUNDS", (0, 1 if header else 0), (-1, -1), [colors.white, LIGHT]),
    ]
    if header:
        cmds.append(("BACKGROUND", (0, 0), (-1, 0), NAVY))
    t.setStyle(TableStyle(cmds))
    return t


def _paragraphs(text: Any, style: ParagraphStyle) -> list[Any]:
    """Split free text into paragraphs; lines starting with '- ' or '* ' become bullets."""
    out: list[Any] = []
    if isinstance(text, (list, tuple)):
        return [_bullets(list(text), style)]
    bullets: list[str] = []
    for block in re.split(r"\n\s*\n", str(text or "").strip()):
        lines = [ln.rstrip() for ln in block.splitlines() if ln.strip()]
        if lines and all(re.match(r"^\s*[-*•]\s+", ln) for ln in lines):
            bullets = [re.sub(r"^\s*[-*•]\s+", "", ln) for ln in lines]
            out.append(_bullets(bullets, style))
        else:
            out.append(Paragraph(sanitize("\n".join(lines)), style))
    return out


def _advance(deal: dict, service: dict | None = None) -> dict[str, Any]:
    """Compute investment figures from the deal (one_off, monthly, currency, advance_pct, discount_pct)."""
    currency = str(deal.get("currency") or services_cfg().get("base_currency", "GBP")).upper()
    one_off = Decimal(str(deal.get("one_off") or deal.get("setup") or deal.get("one_off_value") or 0))
    monthly = Decimal(str(deal.get("monthly") or 0))
    discount_pct = Decimal(str(deal.get("discount_pct") or 0))
    discount_amt = (one_off * discount_pct / 100).quantize(Decimal("0.01")) if discount_pct else Decimal(0)
    net_one_off = one_off - discount_amt
    default_pct = (service or {}).get("upfront_pct") or 50
    advance_pct = Decimal(str(deal.get("advance_pct") or default_pct))
    advance_amt = Decimal(str(deal["advance_amount"])) if deal.get("advance_amount") is not None else (net_one_off * advance_pct / 100).quantize(Decimal("0.01"))
    balance = net_one_off - advance_amt
    return {"currency": currency, "one_off": one_off, "monthly": monthly, "discount_pct": discount_pct, "discount_amt": discount_amt,
            "net_one_off": net_one_off, "advance_pct": advance_pct, "advance_amt": advance_amt, "balance": balance,
            "discount_reason": deal.get("discount_reason") or ""}


# --------------------------------------------------------------------------------------
# Proposal
# --------------------------------------------------------------------------------------

def build_proposal_pdf(*, deal: dict, company: dict, contact: dict, service: dict, language: str = "en",
                       cover_note: str | None = None) -> bytes:
    """Render a client proposal.

    `deal` keys used: title, summary, scope|situation, deliverables (list[str]), timeline (list[{phase, weeks, outcome}]),
    one_off, monthly, currency, advance_pct, advance_amount, discount_pct, discount_reason, next_steps (list[str]), start_date.
    `company` is the prospect (name, website, city, country); `contact` has name/title/email; `service` is a services.json entry.
    """
    st = _styles()
    c64 = company_cfg()
    svc_cfg = services_cfg()
    buf = BytesIO()
    doc = _doc(buf, f"Proposal - {company.get('name', '')}")
    story: list[Any] = []

    # ---- cover
    title = deal.get("title") or f"{service.get('name', 'AI Automation')} Proposal"
    sender = c64.get("sender", {})
    story += [Spacer(1, 38 * mm),
              Paragraph(sanitize(title), st["cover_title"]),
              Spacer(1, 4 * mm),
              Paragraph(sanitize(f"Prepared for {company.get('name', '')}"), st["cover_sub"]),
              Spacer(1, 52 * mm),
              Paragraph(sanitize(f"<b>Date:</b> {date.today().strftime('%d %B %Y')}"), st["cover_meta"]),
              Paragraph(sanitize(f"<b>Prepared for:</b> {contact.get('name', '')}{', ' + contact['title'] if contact.get('title') else ''} - {company.get('name', '')}"), st["cover_meta"]),
              Paragraph(sanitize(f"<b>Prepared by:</b> {sender.get('name', '')}, {sender.get('title', '')}"), st["cover_meta"]),
              Paragraph(sanitize(f"<b>Valid for:</b> {deal.get('valid_days', 14)} days"), st["cover_meta"]),
              Spacer(1, 10 * mm),
              Paragraph(sanitize(c64.get("tagline", "")), ParagraphStyle("tag", parent=st["body"], textColor=TEAL, fontName="Helvetica-Oblique")),
              PageBreak()]

    # ---- optional native-language cover note
    if cover_note and language != "en":
        story += [Paragraph(sanitize(deal.get("cover_note_title") or "A note in your language"), st["h1"])]
        story += _paragraphs(cover_note, st["body"])
        story += [Spacer(1, 6 * mm), Paragraph(sanitize(f"{sender.get('name', '')}<br/>{sender.get('title', '')}"), st["body"]), PageBreak()]

    # ---- summary
    story += [Paragraph("Summary", st["h1"])]
    summary = deal.get("summary") or (f"{company.get('name', 'Your business')} wants to {deal.get('goal', 'remove repetitive work and respond to every enquiry faster')}. "
                                      f"We propose {service.get('name', 'an AI system')}: {service.get('pitch', '')}")
    story += _paragraphs(summary, st["body"])

    story += [Paragraph("Your situation", st["h2"])]
    story += _paragraphs(deal.get("scope") or deal.get("situation") or "To be confirmed on our call.", st["body"])

    story += [Paragraph("What we will deliver", st["h2"])]
    deliverables = deal.get("deliverables") or []
    story += [_bullets(deliverables, st["body"])] if deliverables else _paragraphs("Scope to be agreed.", st["body"])

    timeline = deal.get("timeline") or []
    if timeline:
        story += [Paragraph("Timeline", st["h2"])]
        rows = [["Phase", "Duration", "Outcome"]]
        for ph in timeline:
            weeks = ph.get("weeks")
            dur = f"{weeks} week{'s' if str(weeks) != '1' else ''}" if weeks not in (None, "") else str(ph.get("duration") or "")
            rows.append([str(ph.get("phase", "")), dur, str(ph.get("outcome", ""))])
        story += [_table(rows, [50 * mm, 30 * mm, PAGE_W - 2 * MARGIN - 80 * mm])]

    # ---- investment
    inv = _advance(deal, service)
    cur = inv["currency"]
    story += [Paragraph("Investment", st["h2"])]
    rows = [["Item", "Amount"]]
    rows.append(["One-off (setup / project)", fmt_money(inv["one_off"], cur)])
    if inv["discount_pct"]:
        rows.append([f"Discount ({inv['discount_pct']:g}%){' - ' + inv['discount_reason'] if inv['discount_reason'] else ''}", f"- {fmt_money(inv['discount_amt'], cur)}"])
        rows.append(["One-off after discount", fmt_money(inv["net_one_off"], cur)])
    if inv["monthly"]:
        rows.append(["Monthly (hosting, usage, support)", f"{fmt_money(inv['monthly'], cur)} / month"])
    rows.append([f"<b>Advance to start ({inv['advance_pct']:g}%)</b>", f"<b>{fmt_money(inv['advance_amt'], cur)}</b>"])
    if inv["balance"] > 0:
        rows.append(["Balance on delivery", fmt_money(inv["balance"], cur)])
    story += [_table(rows, [PAGE_W - 2 * MARGIN - 55 * mm, 55 * mm])]
    story += [Spacer(1, 2 * mm), Paragraph(sanitize(f"All amounts in {cur}, exclusive of VAT where applicable."), st["small"])]

    # ---- terms
    terms = svc_cfg.get("terms", {})
    story += [Paragraph("Terms", st["h2"])]
    term_items = [f"Project work: {terms.get('project', '50% advance to start, 50% on delivery')}.",
                  f"Retainers and monthly fees: {terms.get('retainer', 'billed monthly in advance')}.",
                  "<b>No work starts before the advance clears.</b>",
                  f"This proposal is valid for {deal.get('valid_days', 14)} days from the date above.",
                  "Full terms are set out in the services agreement that accompanies this proposal."]
    story += [_bullets(term_items, st["body"])]

    # ---- next steps
    story += [Paragraph("Next steps", st["h2"])]
    next_steps = deal.get("next_steps") or ["Reply to confirm you are happy with the scope.",
                                            "We send the services agreement for e-signature and the advance payment link.",
                                            "Kick-off call within 3 working days of the advance clearing.",
                                            "Weekly progress updates until go-live."]
    story += [_bullets(next_steps, st["body"])]

    # ---- about
    story += [Paragraph("About June64", st["h2"])]
    story += _paragraphs(c64.get("positioning", ""), st["body"])
    cases = (c64.get("case_studies") or [])[:3]
    if cases:
        story += [Spacer(1, 2 * mm), Paragraph("Selected results", st["h3"])]
        rows = [["Project", "Industry", "Result"]]
        for cs in cases:
            rows.append([str(cs.get("title", "")), str(cs.get("industry", "")), str(cs.get("result", ""))])
        story += [_table(rows, [50 * mm, 40 * mm, PAGE_W - 2 * MARGIN - 90 * mm])]
    story += [Spacer(1, 4 * mm),
              Paragraph(sanitize(f"{sender.get('name', '')} - {sender.get('title', '')} - {c64.get('email_public', '')} - {c64.get('website', '')}"), st["small"])]

    doc.build(story, onFirstPage=_draw_cover_band, onLaterPages=_draw_footer)
    pdf = buf.getvalue()
    log.info("proposal pdf built for %s (%d bytes)", company.get("name"), len(pdf))
    return pdf


# --------------------------------------------------------------------------------------
# Contract
# --------------------------------------------------------------------------------------

def build_contract_pdf(*, deal: dict, company: dict, contact: dict, language: str = "en") -> bytes:
    """Render a short services agreement (target <= 3 pages) between JUNE64 LTD and the client."""
    st = _styles()
    c64 = company_cfg()
    svc_cfg = services_cfg()
    inv = _advance(deal)
    cur = inv["currency"]
    buf = BytesIO()
    doc = _doc(buf, f"Services Agreement - {company.get('name', '')}")
    P = lambda t: Paragraph(sanitize(t), st["contract"])  # noqa: E731
    H = lambda t: Paragraph(sanitize(t), st["contract_h"])  # noqa: E731
    story: list[Any] = []

    story += [Paragraph("Services Agreement", st["h1"]),
              Paragraph(sanitize(f"Reference: {deal.get('reference') or deal.get('id') or 'J64-' + date.today().strftime('%Y%m%d')} · Date: {date.today().strftime('%d %B %Y')}"), st["small"]),
              Spacer(1, 3 * mm)]

    story += [H("1. Parties")]
    client_addr = company.get("address") or ", ".join(x for x in (company.get("city"), company.get("country")) if x)
    rows = [["Provider", "Client"],
            [f"<b>{c64.get('legal_name', 'JUNE64 LTD')}</b><br/>Company No. {c64.get('companies_house_number', '')}<br/>{c64.get('registered_address', '')}<br/>"
             f"Represented by {c64.get('sender', {}).get('name', '')}, {c64.get('sender', {}).get('title', '')}<br/>{c64.get('email_public', '')}",
             f"<b>{company.get('legal_name') or company.get('name', '')}</b><br/>{('Company No. ' + str(company['company_number']) + '<br/>') if company.get('company_number') else ''}"
             f"{client_addr}<br/>Represented by {contact.get('name', '')}{', ' + contact['title'] if contact.get('title') else ''}<br/>{contact.get('email', '')}"]]
    story += [_table(rows, [(PAGE_W - 2 * MARGIN) / 2] * 2, style=st["contract"], header_style=st["cell_b"])]

    story += [H("2. Services and scope")]
    story += [P(f"The Provider will deliver <b>{deal.get('title') or deal.get('service_name') or 'the AI automation services'}</b> as described below "
                f"(the \"Services\"). Any change to scope must be agreed in writing (email is sufficient).")]
    scope = deal.get("scope") or deal.get("situation")
    if scope:
        story += _paragraphs(scope, st["contract"])
    deliverables = deal.get("deliverables") or []
    if deliverables:
        story += [_bullets(deliverables, st["contract"])]

    story += [H("3. Fees and payment")]
    fee_lines = [f"One-off fee: <b>{fmt_money(inv['net_one_off'], cur)}</b>" + (f" (after {inv['discount_pct']:g}% discount)" if inv["discount_pct"] else "") + "."]
    fee_lines.append(f"Advance: <b>{fmt_money(inv['advance_amt'], cur)}</b> ({inv['advance_pct']:g}%), payable on signature. "
                     "No work starts before the advance clears.")
    if inv["balance"] > 0:
        fee_lines.append(f"Balance: <b>{fmt_money(inv['balance'], cur)}</b>, payable within 7 days of delivery.")
    if inv["monthly"]:
        fee_lines.append(f"Monthly fee: <b>{fmt_money(inv['monthly'], cur)}</b> per month from go-live, {svc_cfg.get('terms', {}).get('retainer', 'billed monthly in advance').lower()}.")
    fee_lines.append(f"All fees are in {cur}, exclusive of VAT and any bank or card charges. Late payments accrue interest at 8% above the Bank of England base rate.")
    story += [_bullets(fee_lines, st["contract"])]

    story += [H("4. Timeline")]
    timeline = deal.get("timeline") or []
    if timeline:
        rows = [["Phase", "Duration", "Outcome"]]
        for ph in timeline:
            weeks = ph.get("weeks")
            dur = f"{weeks} wk" if weeks not in (None, "") else str(ph.get("duration") or "")
            rows.append([str(ph.get("phase", "")), dur, str(ph.get("outcome", ""))])
        story += [_table(rows, [50 * mm, 22 * mm, PAGE_W - 2 * MARGIN - 72 * mm], style=st["contract"])]
    story += [P(f"Work starts within 3 working days of the advance clearing. Estimated completion: {deal.get('estimated_completion') or 'as per the phases above'}. "
                "Dates depend on the Client providing access, information and feedback within 3 working days of each request.")]

    story += [H("5. Intellectual property")]
    story += [P("On receipt of full payment, the Client owns the deliverables created specifically for it under this Agreement. The Provider retains ownership of "
                "its pre-existing tools, frameworks, prompts, templates and know-how, and grants the Client a perpetual, non-exclusive licence to use them as "
                "embedded in the deliverables. Third-party services (e.g. telephony, LLM APIs, hosting) remain subject to their own terms.")]

    story += [H("6. Confidentiality")]
    story += [P("Each party will keep the other's non-public business, technical and customer information confidential, use it only for this Agreement, and "
                "protect it with reasonable care, for the term and 3 years after. This does not apply to information that is public, independently developed "
                "or required to be disclosed by law. The Provider may name the Client as a customer only with written consent.")]

    story += [H("7. Data protection")]
    story += [P("Both parties will comply with the UK GDPR and the Data Protection Act 2018 (and the EU GDPR where applicable). Where the Provider processes "
                "personal data on the Client's behalf it acts as processor, processes only on documented instructions, applies appropriate security measures, "
                "assists with data-subject requests, and deletes or returns personal data at the end of the Services. Sub-processors are listed on request.")]

    story += [H("8. Warranties and liability")]
    story += [P("The Provider will perform the Services with reasonable skill and care and will fix defects reported within 30 days of delivery at no charge. "
                "AI systems are probabilistic; the Provider does not guarantee specific business outcomes. Neither party is liable for indirect or consequential "
                "loss. Each party's total liability under this Agreement is capped at <b>the fees paid by the Client in the 3 months before the claim</b>, except "
                "for liability that cannot be limited by law.")]

    story += [H("9. Term and termination")]
    story += [P("This Agreement starts on signature and continues until the Services are delivered and paid for. Monthly retainers continue month to month and "
                "either party may end them with <b>30 days' written notice</b>. Either party may terminate immediately on material breach not remedied within 14 days. "
                "On termination the Client pays for work completed to date; advances are non-refundable once work has started.")]

    story += [H("10. General")]
    story += [P("This Agreement is governed by the laws of <b>England and Wales</b> and the courts of England and Wales have exclusive jurisdiction. It is the entire "
                "agreement between the parties on its subject, may be varied only in writing, and may be signed in counterparts. "
                "<b>Signed electronically via e-sign link</b>; electronic signatures are binding under the Electronic Communications Act 2000.")]

    story += [Spacer(1, 4 * mm), H("Signatures")]
    sig_rows = [[f"<b>For {c64.get('legal_name', 'JUNE64 LTD')}</b>", f"<b>For {company.get('legal_name') or company.get('name', '')}</b>"],
                ["<br/><br/>Signature: ______________________________", "<br/><br/>Signature: ______________________________"],
                [f"Name: {c64.get('sender', {}).get('name', '')}", f"Name: {contact.get('name', '')}"],
                [f"Title: {c64.get('sender', {}).get('title', '')}", f"Title: {contact.get('title', '') or '______________________'}"],
                ["Date: ______________________", "Date: ______________________"]]
    sig = Table([[Paragraph(sanitize(c), st["contract"]) for c in r] for r in sig_rows], colWidths=[(PAGE_W - 2 * MARGIN) / 2] * 2)
    sig.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEABOVE", (0, 0), (-1, 0), 0.8, TEAL), ("TOPPADDING", (0, 0), (-1, -1), 2),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    story += [KeepTogether([sig])]

    doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    pdf = buf.getvalue()
    log.info("contract pdf built for %s (%d bytes)", company.get("name"), len(pdf))
    return pdf


# --------------------------------------------------------------------------------------
# Generic brief
# --------------------------------------------------------------------------------------

def build_brief_pdf(*, title: str, sections: list[tuple[str, str]]) -> bytes:
    """Render a simple branded document: a title followed by (heading, body) sections.

    Body text may contain blank-line-separated paragraphs and '- ' bullet lines.
    """
    st = _styles()
    buf = BytesIO()
    doc = _doc(buf, title)
    story: list[Any] = [Paragraph(sanitize(title), st["h1"]),
                        Paragraph(sanitize(f"{company_cfg().get('brand', 'June 64')} · {date.today().strftime('%d %B %Y')}"), st["small"]),
                        Spacer(1, 3 * mm)]
    for heading, body in sections:
        story += [Paragraph(sanitize(heading), st["h2"])]
        story += _paragraphs(body, st["body"])
    doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    pdf = buf.getvalue()
    log.info("brief pdf built %r (%d bytes)", title, len(pdf))
    return pdf
