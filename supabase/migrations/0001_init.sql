-- June64 Lead-Gen Agents — initial schema
-- Postgres 15+ (Supabase). Idempotent.

create extension if not exists pgcrypto;
create extension if not exists pg_trgm;

-- ---------- runtime settings (toggles the dashboard/Telegram can flip) ----------
create table if not exists settings (
  key         text primary key,
  value       jsonb not null,
  updated_at  timestamptz not null default now()
);
insert into settings(key, value) values
  ('review_mode', 'true'),
  ('paused', 'false'),
  ('daily_send_limit', '30'),
  ('max_send_per_domain_per_day', '25'),
  ('bounce_pause_threshold_pct', '2.0'),
  ('proposal_approval_threshold_gbp', '10000'),
  ('recontact_after_days', '60')
on conflict (key) do nothing;

-- ---------- search plans (what the Scout runs) ----------
create table if not exists search_plans (
  id            uuid primary key default gen_random_uuid(),
  name          text not null,
  source        text not null,            -- google_places | overpass | apify_maps | apollo | companies_house | serper_jobs | meta_ads | upwork
  query         jsonb not null,           -- source-specific params
  country       text not null,            -- ISO2
  city          text,
  service       text not null,            -- hero offer key (voice_agent, ai_agents, automation, ai_video, chatbot, leadgen, mvp, audit)
  priority      int not null default 5,   -- 1 = highest
  enabled       boolean not null default true,
  cadence_hours int not null default 24,
  last_run_at   timestamptz,
  results_total int not null default 0,
  qualified_total int not null default 0,
  booked_total  int not null default 0,
  created_at    timestamptz not null default now()
);
create index if not exists idx_search_plans_due on search_plans(enabled, last_run_at);

-- ---------- companies ----------
create table if not exists companies (
  id              uuid primary key default gen_random_uuid(),
  name            text not null,
  domain          text,                   -- normalised registrable domain (example.com)
  website         text,
  country         text not null,          -- ISO2
  region          text,
  city            text,
  industry        text,
  category        text,                   -- raw category from source (e.g. "Dentist")
  source          text not null,
  source_ref      text,                   -- id in source system
  search_plan_id  uuid references search_plans(id) on delete set null,
  signal          text,                   -- why this lead is interesting (plain text)
  signal_strength int not null default 0, -- 0..100
  google_place_id text,
  rating          numeric(3,2),
  review_count    int,
  phone           text,
  address         text,
  employee_count  int,
  founded_year    int,
  tech_stack      jsonb not null default '[]',
  description     text,
  language        text,                   -- detected site language
  raw             jsonb not null default '{}',
  status          text not null default 'new',
    -- new | researched | qualified | rejected | contacted | replied | booked | proposal | customer | lost | unsubscribed | later
  judge_score     int,
  judge_reason    text,
  judge_fit       text,                   -- strong | medium | weak | none
  suggested_offer text,
  pain_points     jsonb not null default '[]',
  recontact_at    timestamptz,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);
create unique index if not exists uq_companies_domain on companies(domain) where domain is not null;
create unique index if not exists uq_companies_place on companies(google_place_id) where google_place_id is not null;
create unique index if not exists uq_companies_source_ref on companies(source, source_ref) where source_ref is not null;
create index if not exists idx_companies_status on companies(status);
create index if not exists idx_companies_country on companies(country);
create index if not exists idx_companies_name_trgm on companies using gin (name gin_trgm_ops);

-- ---------- contacts ----------
create table if not exists contacts (
  id                uuid primary key default gen_random_uuid(),
  company_id        uuid not null references companies(id) on delete cascade,
  first_name        text,
  last_name         text,
  full_name         text,
  title             text,
  email             text,
  email_status      text not null default 'unverified', -- unverified | valid | risky | catch_all | invalid
  email_source      text,                                -- apollo | hunter | prospeo | snov | scraper | pattern
  email_checked_at  timestamptz,
  linkedin_url      text,
  phone             text,
  is_decision_maker boolean not null default false,
  language          text,
  unsubscribed      boolean not null default false,
  created_at        timestamptz not null default now()
);
create unique index if not exists uq_contacts_email on contacts(lower(email)) where email is not null;
create index if not exists idx_contacts_company on contacts(company_id);

-- ---------- suppression (never email again) ----------
create table if not exists suppression (
  email       text primary key,
  domain      text,
  reason      text not null,  -- unsubscribe | bounce | complaint | manual | legal
  created_at  timestamptz not null default now()
);
create index if not exists idx_suppression_domain on suppression(domain);

-- ---------- sequences (one per contact per campaign) ----------
create table if not exists sequences (
  id              uuid primary key default gen_random_uuid(),
  contact_id      uuid not null references contacts(id) on delete cascade,
  company_id      uuid not null references companies(id) on delete cascade,
  offer           text not null,
  language        text not null default 'en',
  language_mode   text not null default 'en_only',
  status          text not null default 'draft',
    -- draft | pending_review | approved | active | paused | completed | stopped | replied
  current_step    int not null default 0,
  next_send_at    timestamptz,
  steps           jsonb not null default '[]',  -- [{step, subject, body_text, body_html, send_after_days}]
  hook_asset      jsonb,                        -- {type, summary, url}
  sending_domain  text,
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now()
);
create index if not exists idx_sequences_due on sequences(status, next_send_at);
create index if not exists idx_sequences_contact on sequences(contact_id);

-- ---------- messages (every email in or out) ----------
create table if not exists messages (
  id                    uuid primary key default gen_random_uuid(),
  sequence_id           uuid references sequences(id) on delete set null,
  contact_id            uuid references contacts(id) on delete set null,
  company_id            uuid references companies(id) on delete set null,
  direction             text not null,           -- out | in
  channel               text not null default 'email',
  step                  int,
  from_email            text,
  to_email              text,
  subject               text,
  body_text             text,
  body_html             text,
  provider              text,                    -- resend | smtp
  provider_message_id   text,
  in_reply_to           text,
  thread_key            text,                    -- stable per contact thread
  status                text not null default 'queued',
    -- queued | sent | delivered | bounced | complained | failed | received | opened | clicked
  classification        text,                    -- interested | question | objection | not_now | not_interested | unsubscribe | ooo | bounce | referral | other
  classification_conf   numeric(4,3),
  language              text,
  ai_draft              text,                    -- SDR draft when escalated
  needs_human           boolean not null default false,
  meta                  jsonb not null default '{}',
  sent_at               timestamptz,
  received_at           timestamptz,
  created_at            timestamptz not null default now()
);
create index if not exists idx_messages_contact on messages(contact_id, created_at);
create index if not exists idx_messages_provider_id on messages(provider_message_id);
create index if not exists idx_messages_status on messages(status);
create index if not exists idx_messages_inbound_unprocessed on messages(direction, classification) where direction = 'in' and classification is null;

-- ---------- meetings ----------
create table if not exists meetings (
  id                uuid primary key default gen_random_uuid(),
  contact_id        uuid references contacts(id) on delete set null,
  company_id        uuid references companies(id) on delete set null,
  calcom_booking_id text,
  calcom_uid        text,
  start_at          timestamptz,
  end_at            timestamptz,
  timezone          text,
  join_url          text,
  attendee_email    text,
  attendee_name     text,
  status            text not null default 'scheduled', -- scheduled | completed | no_show | cancelled | rescheduled
  brief             text,                              -- pre-call brief sent to human
  brief_json        jsonb,
  outcome_note      text,                              -- the human's 2-line note
  telegram_message_id bigint,                          -- alert message; replying to it = post-call note
  outcome_asked_at  timestamptz,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);
create unique index if not exists uq_meetings_calcom on meetings(calcom_uid) where calcom_uid is not null;

-- ---------- deals ----------
create table if not exists deals (
  id                      uuid primary key default gen_random_uuid(),
  company_id              uuid references companies(id) on delete set null,
  contact_id              uuid references contacts(id) on delete set null,
  meeting_id              uuid references meetings(id) on delete set null,
  service                 text not null,
  title                   text not null,
  scope                   text,
  value                   numeric(12,2) not null default 0,   -- one-off project value
  monthly                 numeric(12,2) not null default 0,   -- recurring
  currency                text not null default 'GBP',
  advance_pct             int not null default 50,
  advance_amount          numeric(12,2),
  discount_pct            int not null default 0,
  stage                   text not null default 'proposal_draft',
    -- proposal_draft | awaiting_approval | proposal_sent | contract_sent | signed | advance_paid | handed_over | lost
  proposal_pdf_path       text,
  contract_pdf_path       text,
  esign_url               text,
  stripe_payment_link     text,
  stripe_payment_link_id  text,
  go_live_target          date,
  human_note              text,
  loss_reason             text,
  sent_at                 timestamptz,
  signed_at               timestamptz,
  paid_at                 timestamptz,
  last_followup_at        timestamptz,
  followup_count          int not null default 0,
  created_at              timestamptz not null default now(),
  updated_at              timestamptz not null default now()
);
create index if not exists idx_deals_stage on deals(stage);

-- ---------- payments ----------
create table if not exists payments (
  id               uuid primary key default gen_random_uuid(),
  deal_id          uuid references deals(id) on delete set null,
  stripe_event_id  text unique,
  stripe_object_id text,
  amount           numeric(12,2),
  currency         text,
  status           text,
  raw              jsonb not null default '{}',
  created_at       timestamptz not null default now()
);

-- ---------- tasks / escalations for humans ----------
create table if not exists tasks (
  id                   uuid primary key default gen_random_uuid(),
  type                 text not null,
    -- approve_batch | escalation | discount | unpaid | legal | angry | reference | proposal_approval | sending_paused | info
  title                text not null,
  payload              jsonb not null default '{}',
  options              jsonb not null default '[]',   -- [{key,label}] rendered as Telegram buttons
  status               text not null default 'open', -- open | done | dismissed | expired
  telegram_message_id  bigint,
  resolution           jsonb,
  resolved_by          text,
  created_at           timestamptz not null default now(),
  resolved_at          timestamptz
);
create index if not exists idx_tasks_open on tasks(status, created_at);

-- ---------- agent runs (observability) ----------
create table if not exists agent_runs (
  id          uuid primary key default gen_random_uuid(),
  agent       text not null,
  started_at  timestamptz not null default now(),
  finished_at timestamptz,
  status      text not null default 'running', -- running | ok | error
  stats       jsonb not null default '{}',
  error       text
);
create index if not exists idx_agent_runs_agent on agent_runs(agent, started_at desc);

-- ---------- daily metrics ----------
create table if not exists metrics_daily (
  day            date primary key,
  found          int not null default 0,
  researched     int not null default 0,
  qualified      int not null default 0,
  rejected       int not null default 0,
  sent           int not null default 0,
  delivered      int not null default 0,
  bounced        int not null default 0,
  replies        int not null default 0,
  positive       int not null default 0,
  unsubscribes   int not null default 0,
  meetings       int not null default 0,
  proposals      int not null default 0,
  deals_won      int not null default 0,
  revenue        numeric(12,2) not null default 0,
  llm_calls      int not null default 0,
  llm_cost_usd   numeric(10,4) not null default 0,
  by_country     jsonb not null default '{}',
  by_source      jsonb not null default '{}',
  by_service     jsonb not null default '{}',
  updated_at     timestamptz not null default now()
);

-- ---------- audit events ----------
create table if not exists events (
  id          bigserial primary key,
  entity_type text not null,
  entity_id   uuid,
  event       text not null,
  payload     jsonb not null default '{}',
  created_at  timestamptz not null default now()
);
create index if not exists idx_events_entity on events(entity_type, entity_id, created_at desc);

-- ---------- llm cache (dedupe identical prompts, saves free-tier quota) ----------
create table if not exists llm_cache (
  prompt_hash text primary key,
  provider    text,
  model       text,
  response    jsonb not null,
  created_at  timestamptz not null default now()
);

-- ---------- updated_at trigger ----------
create or replace function set_updated_at() returns trigger language plpgsql as $$
begin new.updated_at = now(); return new; end $$;

do $$
declare t text;
begin
  foreach t in array array['companies','sequences','meetings','deals','settings','metrics_daily']
  loop
    execute format('drop trigger if exists trg_%s_updated on %I', t, t);
    execute format('create trigger trg_%s_updated before update on %I for each row execute function set_updated_at()', t, t);
  end loop;
end $$;

-- ---------- helper: bump a daily metric ----------
create or replace function bump_metric(p_day date, p_col text, p_by int default 1) returns void language plpgsql as $$
begin
  insert into metrics_daily(day) values (p_day) on conflict (day) do nothing;
  execute format('update metrics_daily set %I = %I + $1 where day = $2', p_col, p_col) using p_by, p_day;
end $$;

-- ---------- pipeline view for the dashboard ----------
create or replace view v_pipeline as
select
  (select count(*) from companies where status = 'new')        as new,
  (select count(*) from companies where status = 'researched') as researched,
  (select count(*) from companies where status = 'qualified')  as qualified,
  (select count(*) from companies where status = 'contacted')  as contacted,
  (select count(*) from companies where status = 'replied')    as replied,
  (select count(*) from companies where status = 'booked')     as booked,
  (select count(*) from companies where status = 'proposal')   as proposal,
  (select count(*) from companies where status = 'customer')   as customer,
  (select count(*) from companies where status = 'rejected')   as rejected,
  (select count(*) from companies where status = 'later')      as later,
  (select count(*) from tasks where status = 'open')           as open_tasks;

-- Lock the schema down for Supabase client roles; the backend connects as postgres/service.
revoke all on all tables in schema public from anon, authenticated;
