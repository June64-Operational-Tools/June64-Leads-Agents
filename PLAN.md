# June64 — AI Lead-Gen Agent Team (Plan v1)

Goal: 3–4 genuine, paying international clients per month for June64 (UK AI company:
AI automation, AI agents, AI videos, creative content, websites). Advance payment preferred.

## 1. Funnel math (why we need volume)

| Stage | Realistic rate | Monthly number |
|---|---|---|
| Leads scraped | — | 4,000–6,000 |
| Qualified (pass AI filter) | ~50% | 2,000–3,000 |
| Emails sent (sequence of 4) | — | 2,000–3,000 contacts |
| Replies | 3–5% | 80–120 |
| Positive replies | 1–1.5% | 25–40 |
| Discovery calls booked | 0.5–0.8% | 12–20 |
| Closed (paid) | 20–30% of calls | 3–5 |

Sending 100–150 emails/day needs 4–6 sending domains × 2–3 mailboxes each.

## 2. The agent team (9 agents, one pipeline)

1. **ICP Agent** — defines who to target per service (niche, country, company size, buying signals).
2. **Lead Finder Agent** — 3 lead sources, each mapped to a hero offer:
   - **Google Maps** (Apify actor or Google Places API) → local service businesses (clinics, dentists, real estate, restaurants, salons, home services) → AI Voice Agent + Automation offer. Gives name, phone, website, rating, review count, hours, category. Buying signals: no website / no online booking / reviews mention "no one answered" / many reviews but 1-person team. Cost ≈ $4–7 per 1,000 places via Apify.
   - **Apollo API** → startups, SaaS, agencies, e-com (founder emails, headcount, funding) → AI Agents / AI Video / Lead-Gen offer.
   - **Signals**: LinkedIn/Indeed job posts ("video editor", "virtual assistant", "receptionist", "automation"), Crunchbase funding, Product Hunt launches → hot timing.
3. **Enrichment + Verification Agent** — finds email (Apollo/Hunter/Prospeo; for Google Maps leads: scrape their website contact page + Hunter domain search), verifies (MillionVerifier), pulls website, LinkedIn, tech stack, team size. Score 0–100. Phone numbers stored for human follow-up only (UK TPS / US TCPA rules — no AI cold-calling without consent).
4. **Qualifier Agent (LLM)** — reads website + socials + recent posts. Decides: real need? which June64 service fits? budget signals? Writes a 2-line "why them". Rejects junk.
5. **Personalization Agent** — writes 4-step email sequence + LinkedIn note per lead. Creates a free "hook" asset (website audit, 20-sec sample AI video, automation map).
6. **Outreach Agent** — sends via Instantly/Smartlead API (warmup, rotation, unsubscribe). LinkedIn: semi-manual (agent drafts, human clicks) to avoid bans.
7. **Reply Handler (SDR) Agent** — reads inbox, classifies (interested / later / objection / no), answers FAQs, handles objections, books call via Cal.com. Escalates hot leads on WhatsApp/Slack.
8. **Closer Assist Agent** — after human call: generates proposal, pricing, contract (PandaDoc/DocuSign), Stripe payment link for 50% advance. Follows up till signed + paid.
9. **Manager Agent** — CRM (Supabase), daily report, A/B tests subject lines/offers, weekly lead-source analysis.

Optional: **Inbound Agent** — LinkedIn posts, case studies, SEO for June64's own brand.

## 3. Tech stack (build plan)

- Brain: Claude API (claude-sonnet-5 for bulk, claude-fable-5-1 / opus for qualification + copy)
- Orchestration: Python + Claude Agent SDK, scheduled on Render cron/workflows (or n8n self-hosted)
- DB / CRM: Supabase (leads, companies, sequences, replies, deals, payments)
- Lead sources: Apollo API, Apify actors, Hunter/Prospeo
- Email infra: Instantly.ai or Smartlead (API) + 4–6 domains (june64.co, getjune64.com, …)
- Verification: MillionVerifier / ZeroBounce
- Booking: Cal.com (free)
- Contracts + payment: PandaDoc or DocuSign, Stripe (GBP/USD/EUR), Wise as backup
- Alerts: WhatsApp (Twilio) or Slack
- Dashboard: Vercel (Next.js) reading Supabase

### Supabase tables
companies, contacts, lead_scores, sequences, messages (sent/received), replies_classified,
meetings, deals, proposals, payments, daily_metrics.

## 4. Monthly tool cost (approx)

| Tool | USD/month |
|---|---|
| Apollo (Basic/Pro) | 49–99 |
| Instantly / Smartlead | 37–97 |
| Domains + Google Workspace mailboxes (10–15) | 80–120 |
| Email verification | 20–40 |
| Apify | 49 |
| Claude API | 80–200 |
| Render + Supabase | 0–45 |
| Cal.com, PandaDoc free tier | 0–20 |
| **Total** | **≈ 320–670** |

## 5. What humans (June64) must do

- Approve ICP, niches, pricing, offer. Give 3–5 case studies / portfolio links / demo videos.
- Buy domains, set up mailboxes + SPF/DKIM/DMARC, start warmup (2–3 weeks before launch).
- Take discovery calls (agents book, humans close). 15–30 min/day reviewing flagged replies.
- Approve proposals, sign contracts. Deliver the work well → referrals.
- Compliance: UK GDPR/PECR + US CAN-SPAM. Business emails only, clear unsubscribe, honest claims.
  LinkedIn automation can get accounts banned → keep it human-in-the-loop.

## 6. Advance payment playbook

- Default terms: 50% advance to start, 50% on delivery. Retainers: monthly in advance.
- Foot-in-the-door: paid "AI Opportunity Audit" (£300–£500, 100% upfront). Converts into bigger project.
- Incentive: 5–10% off for 100% upfront. Contract + payment link sent together, same day as call.
- Never start work before advance clears. Agent chases politely for 7 days, then marks lost.

## 7. Timeline

- Week 1–2: domains + warmup, ICP, Supabase schema, Lead Finder + Enrichment + Qualifier agents.
- Week 3–4: Personalization + Outreach + Reply Handler live. First emails go out (low volume).
- Month 2: full volume, first 1–2 clients expected. Closer Assist + Manager agents.
- Month 3+: 3–4 clients/month steady. Add Inbound Agent, scale domains.

## 8. Build order (what I will code first)

1. Supabase schema + seed ICP config
2. Lead Finder (Apollo + Apify) → companies/contacts
3. Enrichment + Verification → lead_scores
4. Qualifier Agent (Claude) → qualified flag + why_them
5. Personalization Agent → sequences
6. Outreach via Instantly API + webhook for replies
7. Reply Handler → classification + Cal.com booking + WhatsApp alert
8. Closer Assist → proposal PDF + Stripe link
9. Manager → daily report + dashboard
