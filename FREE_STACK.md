# Free Stack (Phase 1) — zero/near-zero cost version

Goal: run the whole agent pipeline for ~£0–15/month until first clients pay, then upgrade.

| Need | Paid pick (later) | **Free alternative now** | Limit / catch |
|---|---|---|---|
| Database / CRM | Supabase Pro $25 | **Supabase Free** | 500 MB DB, 2 projects, pauses after 7 days idle (cron ping keeps it awake). Enough for 100k+ leads. |
| AI brain (agents) | Claude API ~$80–200 | **Google Gemini API free tier** (Gemini Flash) + **Groq free** (Llama/Qwen) as fallback + **Ollama on your Mac** (unlimited, local) | Free tiers have daily request caps (roughly a few hundred to ~1,500 req/day). Plan: Ollama for bulk filtering, Gemini Flash for qualification + email copy. Quality a bit lower than Claude for native-language copy. |
| Company/contact database | Apollo $49 | **Apollo Free plan** (limited credits/mo) + **Hunter free** (25 searches) + **Prospeo free** (75 credits) + **Snov.io free** (50) + **Skrapp free** (50) + **own website scraper** (contact/about/team pages, free, unlimited) | ~300–400 verified emails/month from free credits + unlimited from own scraper. Enough for 60–100 emails/day. |
| Google Maps leads | Apify $49 | **Apify Free** ($5 credit/mo ≈ 1,000 places) + **Google Places API** (monthly free usage per SKU, roughly thousands of calls) + **OpenStreetMap Overpass API** (free, unlimited, less detail) + **own Playwright scraper** | Combined ≈ 3,000–5,000 businesses/month free. |
| Job-board signals | SerpAPI $50 | **Serper.dev free** (2,500 searches) + **Google Jobs via Serper** + public LinkedIn/Indeed job pages via Playwright | Free credits are one-time/monthly; rotate. |
| Funding / new companies | Crunchbase $49 | **Companies House API** (UK, free, unlimited) + **Crunchbase free search** + TechCrunch/Sifted RSS | UK coverage perfect; US funding via RSS only. |
| Ad-library signals | — | **Meta Ad Library API** (free) + TikTok Creative Center (free) | Free, official. |
| Reddit / communities | — | **Reddit API free tier** | ~100 req/min; fine. X/Twitter API free tier is useless → skip X. |
| Email verification | MillionVerifier $20 | **Own MX + SMTP check script** (free) + **Emailable free 250** / **Reoon free** for catch-alls | Own check catches ~85% of bad emails; good enough for phase 1. |
| Sending domains | — | **No free option.** 2 domains ≈ £8–12/year each (Namecheap/Porkbun .co/.ai/.io) | Never send cold email from june64.com main domain. **Must pay: ~£20/yr.** |
| Mailboxes | Google Workspace $7/user | **Zoho Mail Lite £0.80–1/user/mo** (SMTP/IMAP included) — 4 mailboxes ≈ £4/mo. (Zoho *Free* plan has no SMTP/IMAP → not usable.) | **Must pay: ~£4/mo.** Cheapest safe route. |
| Cold-email sending tool | Instantly $37 / Smartlead $39 | **Own Python sender** (SMTP via Zoho) + **self-hosted n8n** for scheduling + **self-built warmup** (mailboxes email each other + reply) | No fancy inbox-rotation UI; we code it. Warmup takes 3 weeks. Max safe volume ≈ 20–25/mailbox/day → 80–100/day with 4 boxes. |
| Reply inbox reading | Instantly unibox | **IMAP polling** (Python, free) | Fine. |
| Orchestration / cron | Render $7+ | **GitHub Actions scheduled workflows** (2,000 min/mo free) **or** **Oracle Cloud Always-Free VM** (4 ARM cores, 24 GB RAM, free forever) running n8n + agents | Oracle VM = best: always on, runs Ollama too. Signup needs a card for identity, never charged on Always-Free. |
| Workflow builder | Make $12 | **n8n self-hosted** (free, open source) | On Oracle VM or your Mac. |
| Call booking | Cal.com Teams | **Cal.com Free** | Unlimited bookings, 1 user. |
| Alerts | Twilio WhatsApp | **Telegram Bot API** (free) + **Gmail SMTP** (free) | Perfect. |
| Contracts / e-sign | PandaDoc $19 | **PandaDoc Free eSign** (unlimited legally-binding signatures) or **Documenso** (open source, self-host) | Free. |
| Proposals (PDF) | — | **Own HTML→PDF** (WeasyPrint, free) | Free. |
| Payments | — | **Stripe** (no monthly fee, 1.5%+20p UK cards / 2.5%+20p international) + **Wise Business** (one-time £45 setup) for bank transfer | Only pay when you get paid. |
| Dashboard | Vercel Pro | **Vercel Hobby** (free) + Supabase | Free. |
| Web search for lead research | Tavily $30 | **Tavily free** (1,000/mo) + **Serper free** + **DuckDuckGo HTML** (free, unlimited, no key) | Enough. |
| LinkedIn | Sales Navigator $99 | **Skip in phase 1** (your decision) | — |

## Unavoidable money in Phase 1

| Item | Cost |
|---|---|
| 2 sending domains | ~£20 / year (one-time) |
| 4 Zoho Mail Lite mailboxes | ~£4 / month |
| Stripe / Wise fees | only when paid |
| **Total** | **≈ £4/month + £20 once** |

Everything else: £0.

## What changes vs the paid plan (honest)

| | Paid stack | Free stack |
|---|---|---|
| Emails/day | 100–150 | 80–100 |
| Lead sources | all 30+ | ~15 (the free ones) |
| AI quality | Claude (best native-language copy) | Gemini Flash + Ollama (good, not best; English strong, FR/DE/JP decent) |
| Warmup | automatic | we build it, 3 weeks |
| Expected clients/month | 3–5 by month 3 | 1–3 by month 3, then upgrade |

## Upgrade path (pay only from client money)
1. First client pays → Claude API (~£50) + Instantly/Smartlead (~£30). Biggest quality jump.
2. Second client → Apollo Basic (~£40) + Apify (~£40). Biggest volume jump.
3. Month 4 → Google Workspace mailboxes + 2 more domains → 150+/day.

## Accounts you need to create (all free except domains + Zoho)
1. Supabase (already connected) — I create the project.
2. Google AI Studio → Gemini API key.
3. Groq → API key.
4. Apollo.io free plan → API key. Hunter, Prospeo, Snov.io free → API keys.
5. Apify free → token. Google Cloud → Places API key (enable billing with card; stays in free usage).
6. Serper.dev free → key. Tavily free → key.
7. Companies House → free API key.
8. Meta developer app → Ad Library access. Reddit app → client id/secret.
9. **Buy 2 domains** (Namecheap/Porkbun) + **Zoho Mail Lite** 4 boxes. Set SPF/DKIM/DMARC (I give exact records).
10. Oracle Cloud Always-Free account (or we use GitHub Actions + your Mac).
11. Cal.com free → event link. Telegram @BotFather → bot token + your chat id.
12. Stripe account. PandaDoc free eSign.

All keys go into `.env` in the project folder (template provided). Never paste keys in chat.
