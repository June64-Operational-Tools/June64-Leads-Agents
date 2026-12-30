# Setup Guide — accounts, keys, aur steps (Phase 1, free stack)

Har section mein: kya karna hai, kahan se key milegi, aur `.env` mein kis naam se daalni hai.
**Keys kabhi chat mein paste mat karo.** Project folder mein `.env` file banao (`.env.example` copy karke) aur wahan bharo.

Order important hai. **Section 1 (domain + Resend) sabse pehle**, kyunki domain reputation banne mein 2-3 hafte lagte hain.

---

## 1. Resend (email bhejne ke liye) + domain

### ⚠️ Pehle yeh padho
Resend ki policy cold/unsolicited bulk email allow nahi karti. Agar bounce rate 2% se upar ya spam complaints 0.08% se upar gaye, account suspend ho sakta hai. Hum isse aise sambhalenge:
- Resend se sirf **verified, qualified, business emails** pe low volume jaayega (shuru mein 20-30/din, phir dheere badhayenge).
- Har email mein unsubscribe + company address.
- Verification strict rakhenge taaki bounce ~0% rahe.
- Backup plan ready: agar Resend rok de, toh Zoho Mail Lite SMTP (£1/mailbox) pe shift, code dono support karega.
- Resend ka best use: replies, follow-ups, booking confirmations, proposals, payment reminders. Yeh sab "warm" emails hain, policy ke andar.

### Steps
1. **Naya domain kharido** (june64.com se cold email kabhi nahi). Namecheap ya Porkbun pe: `june64.co` ya `june64.ai` ya `getjune64.com`. ~£8-12/saal.
2. resend.com pe signup karo (free: 3,000 emails/mahina, 100/din). Login hello@june64.uk se.
3. Left menu → **Domains** → **Add Domain** → naya domain daalo (jaise `june64.co`). Region: **EU (Ireland)** chuno (UK/EU clients ke liye better).
4. Resend 3-4 DNS records dikhayega: **DKIM (TXT)**, **SPF (TXT + MX for send subdomain)**, aur **DMARC (TXT)**. Yeh domain registrar ke DNS panel mein add karo, exactly copy-paste.
5. DMARC record agar Resend na de toh yeh add karo:
   - Type `TXT`, Name `_dmarc`, Value `v=DMARC1; p=none; rua=mailto:hello@june64.uk`
6. Resend mein **Verify** dabao. 5 min se 24 ghante lagte hain. Status "Verified" hona chahiye.
7. **API Keys** → **Create API Key** → Name `june64-leadgen` → Permission **Full access** → Domain: tumhara naya domain → Create. Key sirf ek baar dikhti hai, copy karo.
8. `.env` mein:
   ```
   RESEND_API_KEY=re_xxxxxxxx
   RESEND_FROM_DOMAIN=june64.co
   RESEND_FROM_NAME=Team June64
   RESEND_FROM_EMAIL=hello@june64.uk
   RESEND_REPLY_TO=hello@june64.uk
   ```
9. **Replies padhne ke liye** (2 options, ek chuno):
   - **Option A (best):** Resend dashboard mein **Receiving / Inbound** hai toh enable karo, domain pe MX record add karo jo woh de. Baad mein main webhook URL dunga.
   - **Option B:** hello@june64.uk Google Workspace pe hai toh: Google Account → Security → 2-Step Verification on → **App passwords** → naya app password "june64-agent" → 16-digit password copy. `.env` mein:
     ```
     IMAP_HOST=imap.gmail.com
     IMAP_USER=hello@june64.uk
     IMAP_PASSWORD=xxxx xxxx xxxx xxxx
     ```
     (Agar hello@june64.uk Zoho ya kisi aur pe hai, bata dena, host badal dunga.)

---

## 2. Supabase (database + CRM)

Tumhara Supabase mere saath connected hai, toh schema main khud banaunga. Tumhe sirf project banana hai aur 3 cheezein deni hain.

1. supabase.com → Dashboard → **New project**.
2. Name: `june64-leadgen`. Database password: strong password generate karo aur **password manager mein save karo**. Region: **London (eu-west-2)**. Plan: **Free**.
3. 2 minute wait karo project ready hone tak.
4. Left menu → **Project Settings** (gear icon) → **API**:
   - **Project URL** copy
   - **anon public** key copy
   - **service_role** key copy (yeh secret hai, sirf server pe)
5. `.env` mein:
   ```
   SUPABASE_URL=https://xxxxxxxx.supabase.co
   SUPABASE_ANON_KEY=eyJ...
   SUPABASE_SERVICE_ROLE_KEY=eyJ...
   ```
6. **Connection string (sabse zaroori):** Dashboard mein upar **Connect** button dabao → **Session pooler** tab chuno → jo URI dikhe use copy karo. Woh aisa dikhega:
   `postgresql://postgres.xxxx:[YOUR-PASSWORD]@aws-0-eu-west-2.pooler.supabase.com:5432/postgres`
   Isme `[YOUR-PASSWORD]` ki jagah step 2 wala database password daalo (brackets hata ke).
7. `.env` mein: `DATABASE_URL=` (poora URI, password ke saath)
8. Mujhe bas bata dena "Supabase ban gaya, DATABASE_URL daal diya". Main tables bana dunga.

---

## 3. Gemini API (AI brain, free)

1. aistudio.google.com pe Google account se login.
2. Left menu → **Get API key** → **Create API key** → "Create API key in new project".
3. Key copy karo.
4. `.env` mein: `GEMINI_API_KEY=AIza...`
5. Free tier limits: roughly 1,500 requests/din Flash model pe. Phase 1 ke liye kaafi hai.

---

## 4. Groq (backup AI, free)

1. console.groq.com → signup (Google se).
2. **API Keys** → **Create API Key** → name `june64` → copy.
3. `.env` mein: `GROQ_API_KEY=gsk_...`

---

## 5. Alerts

Telegram use nahi ho raha. Saare approvals web dashboard (http://localhost:3000, password `.env` mein `DASHBOARD_PASSWORD`) se honge. Zaroori alerts (call booked, reply needs you, advance paid, sending paused, daily summary) hello@june64.uk pe email aayenge.

---

## 6. Lead sources (sab free plans)

### 6a. Apollo.io (contacts database)
1. apollo.io → **Sign up free** (hello@june64.uk se, work email chahiye).
2. Onboarding skip karo.
3. Top-right profile → **Settings** → **Integrations** → **API** → **Create new key** → name `june64` → copy.
4. `.env`: `APOLLO_API_KEY=...`
5. Free plan: limited email credits/mahina. Kaafi hai shuru ke liye.

### 6b. Hunter.io (email finder)
1. hunter.io → Sign up free.
2. Top-right → **API** → copy **API key**.
3. `.env`: `HUNTER_API_KEY=...` (free: 25 searches + 50 verifications/mahina)

### 6c. Prospeo (email finder)
1. prospeo.io → Sign up free.
2. Dashboard → **API** → copy key.
3. `.env`: `PROSPEO_API_KEY=...` (free: 75 credits/mahina)

### 6d. Snov.io (email finder)
1. snov.io → Sign up free.
2. Settings → **API** → **Client ID** aur **Client Secret** copy.
3. `.env`: `SNOV_CLIENT_ID=...` aur `SNOV_CLIENT_SECRET=...`

### 6e. Apify (Google Maps scraper)
1. apify.com → Sign up free ($5 credit/mahina free).
2. Console → **Settings** → **API & Integrations** → **Personal API tokens** → copy default token.
3. `.env`: `APIFY_TOKEN=apify_api_...`

### 6f. Google Places API (Maps data, free monthly usage)
1. console.cloud.google.com → top-left project dropdown → **New Project** → name `june64-leadgen` → Create.
2. Left menu → **Billing** → billing account link karo (card chahiye, free usage ke andar charge nahi hota). **Budget alert** set karo: Billing → Budgets → $5 pe alert.
3. **APIs & Services** → **Library** → search **"Places API (New)"** → Enable.
4. **APIs & Services** → **Credentials** → **Create credentials** → **API key** → copy.
5. Key pe click → **API restrictions** → Restrict to **Places API (New)** → Save.
6. `.env`: `GOOGLE_PLACES_API_KEY=AIza...`

### 6g. Serper.dev (Google search + jobs, free 2,500)
1. serper.dev → Sign up → Dashboard → **API Key** copy.
2. `.env`: `SERPER_API_KEY=...`

### 6h. Tavily (web research, free 1,000/mahina)
1. app.tavily.com → Sign up → **API Keys** → copy.
2. `.env`: `TAVILY_API_KEY=tvly-...`

### 6i. Companies House API (UK companies, free unlimited)
1. developer.company-information.service.gov.uk → **Register** (hello@june64.uk).
2. Email verify → login → **Your applications** → **Register an application**.
3. Name `june64-leadgen`, Environment **Live**, Description "Lead research".
4. Application kholo → **Create new key** → Type **REST API key** → name `server` → **Restricted IPs khali chhodo** → Create → key copy.
5. `.env`: `COMPANIES_HOUSE_API_KEY=...`

### 6j. Reddit API (community signals, free) — optional, phase 1 mein skip kar sakte ho
1. reddit.com/prefs/apps → **create another app** → type **script** → name `june64-monitor` → redirect uri `http://localhost:8080` → Create.
2. App ke neeche **client id** (chhota string) aur **secret** copy.
3. `.env`: `REDDIT_CLIENT_ID=...`, `REDDIT_CLIENT_SECRET=...`, `REDDIT_USERNAME=...`, `REDDIT_PASSWORD=...`

---

## 7. Cal.com (call booking, free)

1. cal.com → Sign up (Google se, hello@june64.uk).
2. Username set karo: `june64`.
3. **Availability** → apne working hours set karo (UK time). Suggestion: Mon-Fri 08:00-20:00 taaki US aur Australia dono cover ho.
4. **Event Types** → **New** → Title `Discovery Call`, duration **30 min**, location **Google Meet** (ya Cal Video).
5. Event ke **Advanced** tab mein: **Requires confirmation: OFF**, **Booking questions** mein add karo: "Company website" (required), "What would you like to automate / build?" (required).
6. Event link copy karo, jaise `https://cal.com/june64/discovery-call`.
7. **Settings** → **Developer** → **API keys** → **Add** → name `june64-agent` → Never expires → copy.
8. `.env`:
   ```
   CALCOM_API_KEY=cal_live_...
   CALCOM_BOOKING_URL=https://cal.com/june64/discovery-call
   ```

---

## 8. Stripe (advance payment links)

1. stripe.com → Sign up → business details bharo (JUNE64 LTD, Companies House 16436481, City Road address).
2. **Activate account** karo (bank details lagenge, payout ke liye).
3. **Developers** → **API keys** → **Create restricted key** → name `june64-agent` → permissions: **Payment Links: Write**, **Products: Write**, **Prices: Write**, **Checkout Sessions: Write**, **Customers: Write**, baaki None → Create → copy.
4. `.env`: `STRIPE_SECRET_KEY=rk_live_...`
5. **Developers** → **Webhooks** → baad mein main URL dunga, abhi skip.
6. Settings → **Payment methods**: cards + Apple/Google Pay + bank transfer (UK/EU/US) on karo.

---

## 9. PandaDoc (contract e-sign, free)

1. pandadoc.com → **Free eSign plan** → signup.
2. Abhi bas account banao. Contract template main banaunga, tum upload karoge.
3. Baad mein: Settings → **API & Integrations** → API key (free plan pe limited; agar na mile toh hum PDF + manual send karenge).

---

## 10. Server (agents 24/7 chalane ke liye) — 2 options

**Option A: Tumhara Mac (phase 1 ke liye theek hai)**
Kuch nahi karna. Main launchd schedule bana dunga. Mac on rehna chahiye kaam ke time.

**Option B: Oracle Cloud Always-Free VM (hamesha on, free)**
1. oracle.com/cloud/free → **Start for free**.
2. Card identity ke liye lagega, Always-Free pe charge nahi hota.
3. Region: **UK South (London)**.
4. Account banne ke baad mujhe bolo, baaki setup main karunga (SSH key tumse lunga).

Suggestion: abhi Option A, pehla client aane pe Option B.

---

## 11. Ollama (local AI tumhare Mac pe, free, unlimited)

Main install karunga tumhari permission se. Tumhe kuch nahi karna. ~5 GB download.

---

## Checklist: mujhe kya bhejna hai (chat mein)

Sirf yeh words, koi key nahi:
- [ ] "Domain kharid liya: ____" (kaunsa)
- [ ] "Resend verified"
- [ ] "Replies ke liye Option A / Option B"
- [ ] "Supabase project ban gaya"
- [ ] "Cal.com link: https://cal.com/____"
- [ ] ".env bhar diya" + kaunse sections done hain
- [ ] "Ollama install kar do: haan/nahi"
- [ ] "Server: Mac / Oracle"

`.env` file main `.env.example` se bana dunga, tum values bharna.
