from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak, Table, TableStyle

OUT = "/Users/shubhammishra/Desktop/projects/leads agents for june64/docs/June64_AI_Sales_Team_Overview.pdf"

NAVY = colors.HexColor("#0F2A44"); TEAL = colors.HexColor("#1D7A8C")
LIGHT = colors.HexColor("#EEF4F7"); GREY = colors.HexColor("#5B6770"); LINE = colors.HexColor("#CBD5DC")

ss = getSampleStyleSheet()
H0 = ParagraphStyle("H0", parent=ss["Title"], fontName="Helvetica-Bold", fontSize=22, leading=27, textColor=NAVY, alignment=0, spaceAfter=2)
SUB = ParagraphStyle("SUB", parent=ss["Normal"], fontName="Helvetica", fontSize=12, leading=16, textColor=TEAL, spaceAfter=8)
H1 = ParagraphStyle("H1", parent=ss["Heading1"], fontName="Helvetica-Bold", fontSize=13.5, leading=17, textColor=NAVY, spaceBefore=8, spaceAfter=4)
P = ParagraphStyle("P", parent=ss["Normal"], fontName="Helvetica", fontSize=9.8, leading=13.5, textColor=colors.HexColor("#1F2933"), spaceAfter=4)
B = ParagraphStyle("B", parent=P, leftIndent=11, bulletIndent=1, spaceAfter=2)
CELL = ParagraphStyle("C", parent=P, fontSize=9, leading=11.5, spaceAfter=0)
CELLB = ParagraphStyle("CB", parent=CELL, fontName="Helvetica-Bold", textColor=colors.white)
QUOTE = ParagraphStyle("Q", parent=P, fontSize=10.5, leading=14, textColor=NAVY, fontName="Helvetica-Bold", spaceBefore=4)
SMALL = ParagraphStyle("S", parent=P, fontSize=8.5, leading=11, textColor=GREY)


def bullets(items):
    return [Paragraph(f"<bullet>&bull;</bullet>{t}", B) for t in items]


def table(data, widths):
    rows = [[Paragraph(str(c), CELLB) for c in data[0]]] + [[Paragraph(str(c), CELL) for c in r] for r in data[1:]]
    t = Table(rows, colWidths=widths, repeatRows=1)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
             ("BACKGROUND", (0, 0), (-1, 0), NAVY),
             ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
             ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]
    for i in range(1, len(rows)):
        if i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i), LIGHT))
    t.setStyle(TableStyle(style))
    return t


def footer(canvas, doc):
    canvas.saveState(); canvas.setFont("Helvetica", 8); canvas.setFillColor(GREY)
    canvas.drawString(18 * mm, 10 * mm, "June64 Ltd  |  AI Sales Team Overview  |  Internal")
    canvas.drawRightString(192 * mm, 10 * mm, f"Page {doc.page} of 4")
    canvas.restoreState()


doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm, bottomMargin=16 * mm,
                        title="June64 AI Sales Team Overview", author="June64")
W = 174 * mm
s = []

# ================= PAGE 1: What & why =================
s += [Paragraph("June64 AI Sales Team", H0),
      Paragraph("A team of AI agents that brings us 3 to 4 genuine new clients every month", SUB),
      Paragraph("Prepared 28 December 2026  |  June64 Ltd, 124-128 City Road, London EC1V 2NX  |  Company no. 16436481", SMALL),
      Paragraph("What we are doing", H1),
      Paragraph("Finding international clients today means a person spending all day on LinkedIn and email: searching, writing, chasing, booking. A good Business Development Specialist costs GBP 30,000 to 45,000 a year and reaches 30 to 50 companies a day.", P),
      Paragraph("We are building a <b>team of 9 AI agents</b> that does this job 24 hours a day, across 20+ developed countries, in 10+ languages, on free tools. Each agent has one role, like a person in a sales team. They find businesses that genuinely need what June64 sells, start the conversation, answer questions, and book a call with us. <b>We take the call and close.</b> The agents then send the proposal, the contract and the advance-payment link, and follow up until the money is in.", P),
      Paragraph("The target", H1)]
s += bullets(["<b>3 to 4 new paying clients a month</b> from the UK, US, Europe, Australia and other developed markets. India and neighbouring countries excluded.",
              "<b>Genuine clients only</b>: real businesses with real needs and long-term potential.",
              "<b>Advance payment every time</b>: 50% up front on projects, monthly in advance on retainers.",
              "<b>Near-zero effort from us</b>: we never read lead lists. We only take booked calls."])
s += [Paragraph("What the agents sell (AI first, common services as add-ons)", H1)]
svc = [["Lead offers", "Who buys", "Price (GBP, about 20% under UK/US agencies)"],
       ["AI Voice Agent: an AI receptionist that answers, books and reminds 24/7", "Clinics, dentists, letting agents, law firms, restaurants", "1,500 - 3,500 setup + 250 - 750 a month"],
       ["Custom AI Agents and agent teams with a control panel", "Startups, SaaS, agencies", "2,500 - 25,000 + 300 - 1,200 a month"],
       ["AI Business Automation (remove 20 hours a week of admin)", "Any business with 5 - 200 staff", "1,200 - 15,000 + care plan"],
       ["AI Video and UGC ads; AI chatbots on the client's own data", "E-commerce brands, coaches, service firms", "250 - 500 per video; chatbots 1,500 - 18,000"],
       ["AI Opportunity Audit (door-opener, paid 100% up front, credited against a project)", "Any SMB", "750 or 1,500"],
       ["Add-ons only: AI-powered website, branding, social media", "Existing clients", "2,000 - 6,000; 400 - 2,000; 600 - 1,500 a month"]]
s += [table(svc, [70 * mm, 46 * mm, W - 116 * mm])]
s += [Spacer(1, 4), Paragraph("Our own agents become our best case study. The same system is also a product we can sell: \"AI Lead-Gen System\", GBP 2,500 - 5,000 setup + 1,200 - 3,000 a month.", QUOTE)]

# ================= PAGE 2: The team & the journey =================
s += [PageBreak(), Paragraph("How it works: the 9 agents", H1),
      Paragraph("Think of it as hiring a full sales department. Each agent passes its work to the next, like a relay.", P)]
team = [["Agent", "Job in plain words"],
        ["1. Strategist", "Decides who to target: industries, countries, company sizes, and the signals that show a business is ready to buy."],
        ["2. Scout", "Searches the internet daily: Google Maps, directories, job boards, funding news, ad libraries, company registries. Finds 150 - 200 businesses a day."],
        ["3. Researcher", "Finds the decision-maker and a working business email, plus website, team size and tools they use."],
        ["4. Judge", "Reads their website and reviews. Do they really need us? Which service fits? Can they pay? Rejects anything not genuine. About half stop here."],
        ["5. Writer", "Writes a personal 4-email series in the lead's own language, plus a small free gift: a quick audit of their website or a 20-second sample AI video."],
        ["6. Mailer", "Sends at safe volumes, spaces follow-ups, honours every unsubscribe, protects our sending reputation."],
        ["7. SDR", "Reads every reply, answers questions, handles objections, asks about need and budget, books a 30-minute call in our calendar. Alerts us in the dashboard and by email."],
        ["8. Closer's Assistant", "After our call: proposal, contract and advance-payment link the same day. Follows up until signed and paid."],
        ["9. Manager", "Keeps the CRM current, sends a daily summary, tests what works, moves effort to the countries and sources that bring real clients."]]
s += [table(team, [36 * mm, W - 36 * mm])]
s += [Paragraph("One client's journey (example: a Manchester dental clinic with great reviews but no online booking)", H1)]
j = [["Day", "What happens", "Who"],
     ["1", "Scout finds the clinic on Google Maps. Researcher finds the owner's email. Judge confirms a genuine fit for an AI Voice Agent. Writer sends email 1, quoting a review about missed calls and offering a free 5-minute audit.", "Agents"],
     ["4", "No reply, so email 2 goes out with a short sample of how the AI receptionist would answer their calls.", "Agents"],
     ["5", "Owner replies \"Interesting, how much?\". SDR gives the price range, asks two questions, offers call times. Call booked. <b>Dashboard alert + email to us</b>: name, clinic, phone, need, budget signal, 5-line summary.", "Agents"],
     ["7", "<b>We take the 30-minute call.</b> Agreed: Voice Agent Pro, GBP 2,500 + 450 a month. We send the agent a 2-line note.", "Us"],
     ["7", "Closer's Assistant sends proposal + contract + Stripe link for the 50% advance (GBP 1,250).", "Agents"],
     ["9", "Signed and paid. <b>Dashboard + email: \"Deal closed, GBP 1,250 received.\"</b> Handed to delivery.", "Agents"]]
s += [table(j, [12 * mm, W - 32 * mm, 20 * mm])]
s += [Spacer(1, 3), Paragraph("What we see: two alerts and one 30-minute call. Everything else is automatic.", QUOTE)]

# ================= PAGE 3: Numbers, efficiency, cost =================
s += [PageBreak(), Paragraph("The numbers: how 4,000 leads become 3 to 4 clients", H1),
      Paragraph("Conservative, industry-standard rates for well-targeted B2B email. Not best-case.", P)]
funnel = [["Stage", "Rate", "Per month"],
          ["Businesses found", "", "4,000 - 6,000"],
          ["Approved as genuine fit by the Judge", "about 50%", "2,000 - 3,000"],
          ["Replies", "3 - 5%", "80 - 120"],
          ["Interested replies", "1 - 1.5%", "25 - 40"],
          ["Calls booked", "0.5 - 0.8%", "12 - 20"],
          ["Clients closed and paid", "20 - 30% of calls", "3 - 5"]]
ramp = [["Period", "What to expect"],
        ["Weeks 1 - 3", "Setup and email warm-up (new domains must warm for 2 - 3 weeks or mail lands in spam). Low-volume test sends."],
        ["Month 2", "Full volume. First 1 - 2 clients. Manager starts learning what works."],
        ["Month 3 on", "3 - 4 clients a month, steady. Referrals begin."]]
left = table(funnel, [46 * mm, 22 * mm, 20 * mm]); right = table(ramp, [22 * mm, 58 * mm])
s += [Table([[left, right]], colWidths=[90 * mm, 84 * mm], style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)])]
s += [Paragraph("Revenue picture: at an average first project of GBP 3,000 plus a GBP 400 monthly retainer, 3 - 4 clients a month adds about GBP 10,000 - 14,000 of project revenue and GBP 1,200 - 1,600 of new recurring revenue every month. By month 6 the recurring line alone is GBP 5,000 - 8,000 a month.", P)]
s += [Paragraph("Efficiency: what it replaces", H1)]
eff = [["", "Human BD specialist", "AI agent team"],
       ["Hours", "8 a day, 5 days", "24 hours, 7 days"],
       ["Companies researched / day", "30 - 50", "150 - 200"],
       ["Personal emails / day", "20 - 40", "80 - 100 now, 150+ later"],
       ["Languages / countries", "1 - 2 / 1 - 2 time zones", "10+ / 20+ countries, all time zones"],
       ["Reply speed, follow-ups", "Hours, office time; follow-ups get missed", "Minutes, any time; never missed"],
       ["Yearly cost", "GBP 30,000 - 45,000 + commission", "GBP 50 - 7,000 in tools, depending on phase"]]
s += [table(eff, [44 * mm, 62 * mm, W - 106 * mm])]
s += [Paragraph("Cost: we start free and upgrade only from client money", H1)]
cost = [["Phase", "Monthly cost", "What it gives"],
        ["1. Now", "about GBP 4 (+ GBP 20 one-off for domains)", "Free tiers of every tool. 80 - 100 emails a day. 1 - 3 clients a month by month 3."],
        ["2. After first client pays", "about GBP 100 - 150", "Best AI model and a professional email tool. Biggest quality jump."],
        ["3. After second client", "about GBP 300 - 600", "Paid lead databases, more domains. 150+ a day. 3 - 5 clients a month."]]
s += [table(cost, [40 * mm, 52 * mm, W - 92 * mm])]
s += [Paragraph("Our time: about 2 hours once for account setup, then about 30 minutes a day for calls.", P)]

# ================= PAGE 4: Promises, risks, needs, 30 days =================
s += [PageBreak(), Paragraph("What we promise", H1)]
s += bullets(["Every lead that reaches you has passed two quality checks: research before the first email, conversation before a call is booked.",
              "Every email goes out as Team June64 from hello@june64.uk, a June64-owned domain, with unsubscribe and our registered address. No fake personas, no invented clients or results. Prices stay within the approved table.",
              "Full transparency: every message sent and received is stored and visible. Daily summary by email and in the dashboard.",
              "<b>Not promised:</b> 3 - 4 clients in month 1 (warm-up takes time; month 2 - 3 is realistic), or that AI closes alone. Humans close; agents fill the calendar and handle everything around the call."])
s += [Paragraph("Risks and how we handle them", H1)]
risks = [["Risk", "How we handle it"],
         ["Emails land in spam", "Separate sending domains (never june64.com), 2 - 3 week warm-up, start at 20 - 30 a day, strict email verification so bounces stay near zero."],
         ["Email provider rules (Resend does not allow unsolicited bulk mail)", "Low, personal, high-quality volume only; instant unsubscribe. A backup sending route is built in and switches on in minutes."],
         ["AI makes something up", "Agents may only use approved facts, case studies and the price table. Anything else is escalated. Every message is logged and auditable."],
         ["Privacy law (UK/EU GDPR, US CAN-SPAM, Canada CASL, Australia Spam Act)", "Business contacts only, source of every contact recorded, unsubscribe in every email, registered address in footer, Canada kept low-volume. No AI cold calls anywhere."],
         ["Data leaks", "Keys live only in a protected config file, never in chat or code. Database hosted in London. Only the named tools ever see data."],
         ["Bugs in early weeks", "First two weeks run in review mode: a human approves batches before sending. Hard daily send limits, daily error report."],
         ["LinkedIn bans / tool outages", "LinkedIn not used in phase 1 (later: agent drafts, human sends). Every lead source has a backup; the pipeline keeps running."]]
s += [table(risks, [52 * mm, W - 52 * mm])]
s += [Paragraph("What we need from leadership", H1)]
s += bullets(["<b>Confirm decisions:</b> developed markets only; AI products first; price table; 50/50 payment terms; Team June64 as sender.",
              "<b>One-time (about 2 hours):</b> buy one or two sending domains, create the free tool accounts from the step-by-step guide, set up the booking calendar and payment account.",
              "<b>1 - 2 permissioned client names or anonymised testimonials</b> (\"Director, London letting agency\"). This single item lifts reply rates noticeably.",
              "<b>Ongoing:</b> take the booked calls, send the agent a 2-line note after each, deliver well."])
s += [Paragraph("Next 30 days", H1)]
plan = [["Week", "Milestone"],
        ["1", "Domains warming. Accounts created. Database and Scout, Researcher, Judge running. First list of 500 qualified businesses reviewed internally."],
        ["2", "Writer, Mailer, SDR live in review mode. Dashboard approvals and booking calendar working."],
        ["3", "Low-volume sending starts (20 - 30 a day). Proposal, contract and payment flow tested end to end with a GBP 1 payment."],
        ["4", "Volume to 80 - 100 a day. Daily summaries. First discovery calls expected."]]
s += [table(plan, [16 * mm, W - 16 * mm])]
s += [Spacer(1, 4), Paragraph("In one line: a 24/7 AI sales team on free tools that finds genuine international businesses, speaks their language, books calls with us and collects advance payments. We take the calls. The agents do the rest.", QUOTE),
      ]

doc.build(s, onFirstPage=footer, onLaterPages=footer)
print("written", OUT)
