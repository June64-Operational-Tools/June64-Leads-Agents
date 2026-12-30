# June64 Lead-Gen Agents — backend

Python 3.12, FastAPI, APScheduler, asyncpg (Supabase Postgres). All settings come from the repo-root `.env`.

## First run (local Mac)

```bash
cd backend
uv venv --python 3.12 .venv            # once (already created)
uv pip install -e ".[dev]"             # once
.venv/bin/python -m app.cli check      # shows which keys are set and which lead sources are usable
.venv/bin/python -m app.cli migrate    # creates all tables in Supabase (idempotent)
.venv/bin/python -m app.cli telegram-test
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

`DRY_RUN=1` (default in `.env`) means: no real emails, no payment links, alerts still email you. Flip to `0` only after the sending domain is verified in Resend.

## What runs when

| Job | Schedule (Europe/London) |
|---|---|
| strategist (refresh search plans) | Monday 04:30 |
| scout (daily bulk find) | 05:00 daily |
| scout (intent sources: job posts, ads) | every 2 h |
| researcher → judge → writer | every 15 min |
| mailer | every 5 min (respects daily limit, local business hours, review mode) |
| sdr (replies, bookings) | every 3 min |
| closer (proposal follow-ups, referrals) | hourly |
| manager hourly / daily summary | hourly / 09:00 |

Run any agent once by hand: `python -m app.cli run judge`.

## Webhooks (need a public HTTPS `PUBLIC_BASE_URL`)

| Provider | URL | Secret env |
|---|---|---|
| Resend (delivery + inbound) | `/webhooks/resend` | `RESEND_WEBHOOK_SECRET` (Svix signing secret) |
| Cal.com (bookings) | `/webhooks/calcom` | `CALCOM_WEBHOOK_SECRET` |
| Stripe (payments) | `/webhooks/stripe` | `STRIPE_WEBHOOK_SECRET` |

Until there is a public URL, replies are read by polling Resend inbound every 3 minutes. All approvals happen in the dashboard; Telegram is optional and off.

## Dashboard API

All `/api/*` routes need `Authorization: Bearer $DASHBOARD_TOKEN`. `/api/health` is open. The Next.js app in `../frontend` proxies to these.

## Tests

```bash
.venv/bin/python -m pytest -q
```
