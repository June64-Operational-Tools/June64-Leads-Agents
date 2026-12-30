from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle

OUT = "/Users/shubhammishra/Desktop/projects/leads agents for june64/docs/June64_AI_Sales_Team_How_It_Works.pdf"

NAVY = colors.HexColor("#0F2A44"); TEAL = colors.HexColor("#1D7A8C"); AMBER = colors.HexColor("#B45309")
LIGHT = colors.HexColor("#EEF4F7"); HUMAN = colors.HexColor("#FFF4E0"); GREY = colors.HexColor("#5B6770"); LINE = colors.HexColor("#CBD5DC")

ss = getSampleStyleSheet()
H0 = ParagraphStyle("H0", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=22, leading=27, textColor=NAVY, alignment=0, spaceAfter=2)
SUB = ParagraphStyle("SUB", parent=ss["Normal"], fontName="Helvetica", fontSize=12, leading=16, textColor=TEAL, spaceAfter=6)
H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontName="Helvetica-Bold", fontSize=13.5, leading=17, textColor=NAVY, spaceBefore=8, spaceAfter=4)
H2 = ParagraphStyle("H2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=TEAL, spaceBefore=6, spaceAfter=3)
P = ParagraphStyle("P", parent=ss["Normal"], fontName="Helvetica", fontSize=9.8, leading=13.5, textColor=colors.HexColor("#1F2933"), spaceAfter=4)
B = ParagraphStyle("B", parent=P, leftIndent=11, bulletIndent=1, spaceAfter=2)
CELL = ParagraphStyle("C", parent=P, fontSize=8.8, leading=11.2, spaceAfter=0)
CELLB = ParagraphStyle("CB", parent=CELL, fontName="Helvetica-Bold", textColor=colors.white)
CELLH = ParagraphStyle("CH", parent=CELL, textColor=AMBER)
QUOTE = ParagraphStyle("Q", parent=P, fontSize=10.5, leading=14, textColor=NAVY, fontName="Helvetica-Bold", spaceBefore=4)
SMALL = ParagraphStyle("S", parent=P, fontSize=8.5, leading=11, textColor=GREY)
MONO = ParagraphStyle("M", parent=P, fontName="Courier", fontSize=8.6, leading=11.5, backColor=LIGHT, borderPadding=6, leftIndent=4, rightIndent=4, spaceBefore=4, spaceAfter=8)


def bullets(items):
    return [Paragraph(f"<bullet>&bull;</bullet>{t}", B) for t in items]


def table(data, widths, human_col=None):
    rows = [[Paragraph(str(c), CELLB) for c in data[0]]]
    for r in data[1:]:
        row = []
        for ci, c in enumerate(r):
            row.append(Paragraph(str(c), CELLH if (human_col is not None and ci == human_col and str(c).strip() not in ("", "-", "Nothing.")) else CELL))
        rows.append(row)
    t = Table(rows, colWidths=widths, repeatRows=1)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
             ("BACKGROUND", (0, 0), (-1, 0), NAVY),
             ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
             ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]
    for i in range(1, len(rows)):
        if i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i), LIGHT))
    if human_col is not None:
        style.append(("BACKGROUND", (human_col, 1), (human_col, -1), HUMAN))
    t.setStyle(TableStyle(style))
    return t


def footer(canvas, doc):
    canvas.saveState(); canvas.setFont("Helvetica", 8); canvas.setFillColor(GREY)
    canvas.drawString(18 * mm, 10 * mm, "June64 Ltd  |  AI Sales Team: How It Works  |  Internal")
    canvas.drawRightString(192 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm, bottomMargin=16 * mm,
                        title="June64 AI Sales Team: How It Works", author="June64")
W = 174 * mm
s = []

# ================= PAGE 1: The cycle at a glance =================
s += [Paragraph("June64 AI Sales Team: How It Works", H0),
      Paragraph("The full cycle from finding a business to receiving the advance payment, and exactly where people come in", SUB),
      Paragraph("Prepared 28 December 2026  |  Companion to \"AI Sales Team Overview\"", SMALL),
      Paragraph("The cycle at a glance", H1),
      Paragraph("Twelve stages. Agents run stages 1 to 7 and 9 to 12 on their own. <b>Stage 8, the discovery call, is ours.</b> The orange column throughout this document shows every point where a person is involved.", P)]
glance = [["#", "Stage", "Who", "Result"],
          ["1", "Target", "Strategist agent", "A clear picture of who to look for, per country and per service"],
          ["2", "Find", "Scout agent", "150 - 200 new businesses a day, each tagged with why it was found"],
          ["3", "Research", "Researcher agent", "Decision-maker, verified business email, website, size, tools"],
          ["4", "Judge", "Judge agent", "Only genuine fits move on, each with a two-line reason and a suggested offer"],
          ["5", "Write", "Writer agent", "A personal 4-email series in the right language, plus a free gift"],
          ["6", "Send", "Mailer agent", "Emails and follow-ups go out safely, on schedule"],
          ["7", "Converse and book", "SDR agent", "Replies answered, needs and budget understood, call booked, dashboard + email alert"],
          ["8", "Discovery call", "A PERSON (us)", "30 minutes. We understand, advise, agree scope and price"],
          ["9", "Propose and sign", "Closer's Assistant agent", "Proposal and contract sent the same day, chased until signed"],
          ["10", "Collect advance", "Closer's Assistant agent", "Payment link sent, chased until paid, dashboard + email confirmation"],
          ["11", "Hand over", "Closer's Assistant agent", "Project brief handed to delivery; client welcome email"],
          ["12", "Learn and grow", "Manager agent", "Daily summary, weekly tests, effort moved to what works; referrals requested after delivery"]]
s += [table(glance, [8 * mm, 32 * mm, 40 * mm, W - 80 * mm], human_col=2)]
s += [Paragraph("Three rhythms", H1)]
s += bullets(["<b>Every hour:</b> the SDR checks for replies and answers them; the Scout watches live signals (job posts, marketplace requests).",
              "<b>Every day:</b> the Scout finds new businesses (early morning), the Researcher and Judge process them, the Writer prepares emails, the Mailer sends in the lead's local business hours, the Manager emails the 09:00 UK summary and shows it in the dashboard.",
              "<b>Every week:</b> the Manager compares countries, sources and messages, retires what does not work, and the Strategist refreshes targets."])
s += [Paragraph("Everything is written down. Every business found, every decision the Judge makes, every email sent and every reply is stored in our database and can be read at any time.", QUOTE)]

# ================= PAGE 2-3: Stage by stage =================
s += [PageBreak(), Paragraph("Stage by stage: what the agent does, the rules it follows, and the human role", H1)]
stages = [["Stage", "What the agent does", "Rules and limits", "Human role"],
          ["1. Target", "Reads our service list, prices, target countries and language policy. Builds search plans: e.g. \"dental clinics, Manchester, 4+ stars, no online booking\" or \"UK startups funded in last 90 days\".", "Only developed markets. India and neighbours blocked. AI services first.", "Approve the target list once. Change it any time by telling the agent."],
          ["2. Find", "Runs the search plans across Google Maps, business directories, company registries, job boards, funding news, ad libraries, marketplaces and communities. Saves each business with its source and the signal that made it interesting.", "Public business information only. No personal data about private individuals.", "Nothing."],
          ["3. Research", "Finds the owner or decision-maker, their business email, LinkedIn, website pages, team size, tools in use. Verifies the email actually exists. Scores each lead 0 - 100.", "Bounce protection: unverified emails are never sent to. Personal addresses (gmail etc.) are skipped in the EU.", "Nothing."],
          ["4. Judge", "Reads the website, reviews and recent posts. Answers: Is this a real, active business? Do they have the problem we solve? Which service fits? Any sign they can pay? Writes a two-line \"why them\" and picks the offer.", "Rejects: inactive sites, hobby businesses, competitors, anything outside target markets. Roughly half of all leads stop here.", "First two weeks: skim a sample of approvals and rejections to tune the Judge. After that: nothing."],
          ["5. Write", "Chooses the language (from the lead's website and posts), the formality, and writes 4 emails: the opener, two follow-ups with value, a polite close. Makes the free gift: a 5-minute website/booking audit, or a 20-second sample AI video for their brand, in the same language.", "Only approved facts, case studies and prices. No invented clients or numbers. Footer with unsubscribe and registered address, in the local language.", "First two weeks: approve each daily batch before it is sent (review mode). After that: spot-check the daily summary."],
          ["6. Send", "Sends the opener in the lead's local morning. Follow-ups on day 4, day 8 and day 14 unless the lead replies. Tracks bounces, opens, replies, unsubscribes.", "Hard daily limit (starts at 20 - 30, grows to 80 - 100). If bounces exceed 2% or a provider warning appears, sending pauses and we are alerted. Unsubscribe is instant and permanent.", "Nothing, unless alerted to a pause."],
          ["7. Converse and book", "Reads every reply. Interested: answers questions, gives the price range, asks what they want to achieve, by when, and roughly what budget. Offers call slots in their time zone. Books the call in our calendar. Not now: files for a 60-day re-contact. No / unsubscribe: closes permanently. Unclear or sensitive: escalates to us.", "Always replies in the language the lead used. Never promises delivery dates or discounts beyond the approved table. Escalates: legal questions, angry replies, requests for references, anything it is unsure about.", "Open the alert in the dashboard. Optionally reply to an escalation (usually one line)."],
          ["8. Discovery call", "Before the call: sends us a one-page brief (who they are, what they said, suggested offer and price, what the free audit found). After the call: waits for our two-line note.", "-", "TAKE THE CALL (30 min). Understand, advise, agree scope and price. Send the agent a two-line note."],
          ["9. Propose and sign", "Turns our note into a proposal (scope, timeline, price, terms) and a contract. Sends both the same day, in English with a local-language cover note. Reminds on day 2, 4 and 7.", "Standard terms: 50% advance, 50% on delivery; retainers monthly in advance. May offer only: 10% for 100% up front, 5% for 12-month commitment. Anything else: asks us.", "Approve the proposal if the value is above GBP 10,000 (one tap). Otherwise nothing."],
          ["10. Collect advance", "Sends a payment link in the client's currency. Confirms receipt automatically. Reminds politely until paid; after 7 days asks us whether to keep chasing.", "No work starts before the advance clears.", "Nothing. Receive the \"Deal closed, paid\" email."],
          ["11. Hand over", "Writes the project brief for delivery, sends the client a welcome email with next steps and a kick-off slot.", "-", "Delivery team picks up the brief."],
          ["12. Learn and grow", "Daily summary at 09:00 UK. Weekly: reply rate and cost per booked call by country, source, service and language; retires the weakest, doubles the strongest. After delivery: asks the client for a review and two introductions.", "Changes to prices or markets are proposed to us, never made alone.", "Read the weekly report (5 minutes). Approve or reject proposed changes."]]
s += [table(stages, [22 * mm, 66 * mm, 46 * mm, W - 134 * mm], human_col=3)]

# ================= PAGE 4: The human touchpoints in detail =================
s += [Spacer(1, 6), Paragraph("The human role, in full", H1),
      Paragraph("There are exactly four kinds of moments where a person is needed. Everything else is the agents' job.", P),
      Paragraph("1. One-time setup (about 2 hours, once)", H2)]
s += bullets(["Confirm the decisions: markets, service priority, price table, payment terms, sender identity.",
              "Buy the sending domain(s) and create the free tool accounts from the step-by-step guide. Put the keys in the configuration file.",
              "Provide approved content: case studies, 1 - 2 permissioned client names or anonymised testimonials, a short team bio for the signature, the booking calendar link."])
s += [Paragraph("2. Review mode (first two weeks, about 20 minutes a day)", H2)]
s += bullets(["Each morning the agents prepare the day's batch. We skim it in the dashboard (Tasks) and click approve, or reject individual leads with a one-word reason (\"too small\", \"wrong fit\"). The Judge and Writer learn from every rejection.",
              "After two weeks of clean batches, review mode switches off and the agents send on their own."])
s += [Paragraph("3. The discovery call (30 minutes per booked call)", H2),
      Paragraph("This is the only step a human must always do. Before the call, the SDR sends a brief like this:", P),
      Paragraph("CALL BOOKED - Tue 14 Jan, 10:30 UK (11:30 Berlin)<br/>"
                "Who: Dr. Lena Hoffmann, owner, Zahnarztpraxis Hoffmann, Munich (dental, 6 staff, 4.7 stars / 412 reviews)<br/>"
                "Found via: Google Maps + reviews mentioning unanswered phone<br/>"
                "Said: \"We miss calls during treatments; interested if it works in German.\"<br/>"
                "Offer suggested: AI Voice Agent Pro, EUR 2,900 setup + EUR 520/month. Budget signal: medium-high.<br/>"
                "Free audit found: no online booking, phone only, opening hours wrong on Google.<br/>"
                "Language: German preferred; happy with English on the call.<br/>"
                "Phone: +49 89 ... | Email: praxis@... | Join: cal.com/june64/...", MONO),
      Paragraph("After the call, we send the agent a two-line note. That is all it needs:", P),
      Paragraph("Hoffmann: agreed Voice Agent Pro, EUR 2,900 + EUR 520/mo, German + English, go-live by 10 Feb. 50% advance. Send proposal.", MONO)]
s += [Paragraph("4. Exceptions (a few minutes, a few times a week)", H2),
      Paragraph("The agents stop and ask when something is outside their rules. Each appears in the dashboard Tasks page (and by email) with suggested answers to click:", P)]
exc = [["Situation", "What we see", "Typical action"],
       ["Discount request beyond the table", "\"Client asks 20% off. Approve / Counter 10% / Decline?\"", "One tap"],
       ["Legal or data-protection question", "\"Client asks where data is stored and for a DPA.\"", "We reply or forward to our standard answer"],
       ["Angry or sensitive reply", "Full text of the reply, no automatic answer sent", "We decide whether to reply personally"],
       ["Reference request", "\"Client asks to speak to an existing customer.\"", "We choose whom to introduce"],
       ["Proposal above GBP 10,000", "Proposal draft for approval", "Approve or edit"],
       ["Unpaid after 7 days", "\"Advance not received. Keep chasing / Call them / Close?\"", "One tap"],
       ["Sending paused", "\"Bounce rate 2.4% on domain X. Paused.\"", "Usually nothing; the agent fixes verification and resumes next day"]]
s += [table(exc, [48 * mm, 72 * mm, W - 120 * mm])]

# ================= PAGE 5: When things go wrong + what to provide =================
s += [Spacer(1, 6), Paragraph("What happens when a lead does not go to plan", H1)]
flow = [["Case", "What the agents do"],
        ["No reply after 4 emails", "Lead moves to a \"later\" list. Re-contacted once after 60 days with a fresh angle. If still silent, closed."],
        ["\"Not now\" / \"Maybe next quarter\"", "Polite thank-you; reminder set for the date they mentioned (or 60 days). Keeps them on the monthly value email if they agreed."],
        ["Reply in a different language", "SDR switches to that language immediately and keeps it for the rest of the conversation."],
        ["Lead asks for something we do not sell", "SDR says so honestly and offers the nearest fit, or closes politely. Never over-promises."],
        ["Booked call, lead does not show", "Automatic reschedule email within 10 minutes, two more attempts over a week, then closed as no-show."],
        ["Call done, lead goes quiet on proposal", "Reminders on day 2, 4 and 7 with a small value add each time. Then asks us: chase, call, or close."],
        ["Advance paid, then client wants changes", "Escalated to us; the agent never changes scope or price alone."],
        ["Unsubscribe or complaint", "Permanent block across all our domains within seconds. Logged with timestamp."]]
s += [table(flow, [52 * mm, W - 52 * mm])]

s += [Paragraph("What has to be provided", H1),
      Paragraph("Everything the agents need from us, in one list. Items marked \"ready\" are already prepared in the project.", P)]
prov = [["Item", "Why the agents need it", "Who", "Status"],
        ["Decisions: markets, service priority, prices, payment terms, sender", "Boundaries the agents never cross", "Leadership", "Drafted, needs confirmation"],
        ["Case studies and results (approved wording)", "The only proof agents may quote", "Leadership", "3 on website, in use"],
        ["1 - 2 client names or anonymised testimonials", "Lifts reply rates noticeably", "Leadership", "Needed"],
        ["Short team bio for the signature", "Signature and \"about us\" line", "Leadership", "Needed (3 lines)"],
        ["Sending domain(s), e.g. june64.co", "Protects june64.com's reputation", "Leadership buys (about GBP 20/yr)", "Needed"],
        ["Email provider account (Resend) with domain connected", "Sends and tracks every email", "Leadership", "Needed"],
        ["Reply inbox access (inbound mail or app password)", "So the SDR can read replies", "Leadership", "Needed"],
        ["Database account (Supabase, free)", "Stores every lead, message and deal", "Leadership creates, we build", "Needed"],
        ["AI model keys (Gemini free, Groq free)", "The agents' brains", "Leadership", "Needed"],
        ["Lead-source keys (Apollo, Hunter, Prospeo, Snov, Apify, Google Places, Serper, Tavily, Companies House; all free)", "Where the Scout and Researcher look", "Leadership", "Needed"],
        ["Dashboard login", "All approvals; alerts also by email", "Ready", "Needed"],
        ["Booking calendar (Cal.com free) link and key", "Where calls get booked", "Leadership", "Needed"],
        ["Payment account (Stripe) restricted key", "Advance-payment links", "Leadership", "Needed"],
        ["E-sign account (PandaDoc free)", "Contracts", "Leadership", "Needed"],
        ["A computer or free cloud server that stays on", "Where the agents run", "Mac now; Oracle free VM later", "Decision needed"],
        ["30 minutes a day for calls; 20 minutes a day in the first two weeks for review", "The human step", "Sales lead", "Ongoing"]]
s += [table(prov, [62 * mm, 48 * mm, 36 * mm, W - 146 * mm])]
s += [Spacer(1, 4), Paragraph("A step-by-step guide with exact clicks for every account is ready. Keys go into a protected configuration file, never into chat or email.", QUOTE)]

doc.build(s, onFirstPage=footer, onLaterPages=footer)
print("written", OUT)
