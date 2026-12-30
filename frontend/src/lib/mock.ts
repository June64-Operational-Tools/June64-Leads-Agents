// In-memory mock backend. Active when API_BASE_URL is unset or MOCK_API=1.
// Deterministic (seeded) so the demo looks the same on every restart.
import { COUNTRIES, SERVICES, SOURCES } from "./constants";
import type {
  AgentRun,
  Company,
  Contact,
  Deal,
  Event,
  InboxMessage,
  LeadDetail,
  Meeting,
  Message,
  MetricsDay,
  Overview,
  Pipeline,
  SearchPlan,
  Sequence,
  Settings,
  Task,
} from "./types";

// ---------- seeded PRNG ----------
function mulberry32(seed: number) {
  return function () {
    let t = (seed += 0x6d2b79f5);
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const rand = mulberry32(64_2026);
const pick = <T,>(arr: readonly T[]): T => arr[Math.floor(rand() * arr.length)];
const int = (min: number, max: number) => Math.floor(rand() * (max - min + 1)) + min;
const chance = (p: number) => rand() < p;
let idCounter = 1000;
const uid = (prefix: string) => `${prefix}_${(idCounter++).toString(36)}`;
const NOW = Date.now();
const hoursAgo = (h: number) => new Date(NOW - h * 3600_000).toISOString();
const daysAgo = (d: number) => new Date(NOW - d * 86400_000).toISOString();
const dayKey = (d: number) => new Date(NOW - d * 86400_000).toISOString().slice(0, 10);

// ---------- vocab ----------
const CITY: Record<string, string[]> = {
  US: ["Austin", "Denver", "Miami", "Seattle", "Boston"],
  GB: ["London", "Manchester", "Bristol", "Leeds"],
  CA: ["Toronto", "Vancouver", "Calgary"],
  AU: ["Sydney", "Melbourne", "Brisbane"],
  NZ: ["Auckland", "Wellington"],
  IE: ["Dublin", "Cork"],
  DE: ["Berlin", "Munich", "Hamburg"],
  NL: ["Amsterdam", "Rotterdam"],
  SE: ["Stockholm", "Gothenburg"],
  DK: ["Copenhagen"],
  NO: ["Oslo"],
  FI: ["Helsinki"],
  CH: ["Zurich", "Geneva"],
  AT: ["Vienna"],
  BE: ["Brussels", "Antwerp"],
  LU: ["Luxembourg"],
  FR: ["Paris", "Lyon"],
  ES: ["Madrid", "Barcelona"],
  IT: ["Milan", "Rome"],
  PT: ["Lisbon", "Porto"],
  AE: ["Dubai", "Abu Dhabi"],
  SG: ["Singapore"],
  IL: ["Tel Aviv"],
  JP: ["Tokyo", "Osaka"],
  KR: ["Seoul"],
  HK: ["Hong Kong"],
  QA: ["Doha"],
  SA: ["Riyadh", "Jeddah"],
};
const NAMES_A = ["Bright", "North", "Summit", "Harbor", "Blue", "Oak", "Clear", "Prime", "Urban", "Nova", "Apex", "Lumen", "Vector", "Pioneer", "Atlas", "Cedar", "Pulse", "Beacon", "Meridian", "Orbit"];
const NAMES_B: Record<string, string[]> = {
  voice_agent: ["Dental", "Clinic", "Physio", "Lettings", "Law", "Smiles", "Veterinary"],
  ai_agents: ["Labs", "Systems", "AI", "Cloud", "Software", "Stack"],
  automation: ["Logistics", "Partners", "Services", "Group", "Advisory"],
  ai_video: ["Skincare", "Apparel", "Supplements", "Home", "Goods"],
  chatbot: ["Academy", "Learning", "Support", "Insurance"],
  leadgen: ["Agency", "Consulting", "Growth", "Media"],
  content: ["Studio", "Brands", "Ventures"],
  mvp: ["Labs", "Ventures", "Technologies"],
  audit: ["Manufacturing", "Retail", "Trading"],
  website: ["Cafe", "Bakery", "Fitness"],
  branding: ["Studio", "Collective"],
  social: ["Coaching", "Fitness"],
};
const CATEGORY: Record<string, string> = {
  voice_agent: "Dental clinic",
  ai_agents: "B2B SaaS",
  automation: "Logistics company",
  ai_video: "DTC e-commerce brand",
  chatbot: "Online education",
  leadgen: "Marketing agency",
  content: "B2B consultancy",
  mvp: "Pre-seed startup",
  audit: "Manufacturer",
  website: "Local restaurant",
  branding: "Design studio",
  social: "Fitness coach",
};
const SIGNALS: Record<string, string[]> = {
  voice_agent: [
    "3 recent reviews mention 'nobody answered the phone'",
    "No online booking on website; 240+ Google reviews",
    "Hiring a receptionist on Indeed (posted 4 days ago)",
  ],
  ai_agents: [
    "Raised a $4M seed round 3 weeks ago",
    "Hiring 2 SDRs and a 'sales ops' lead",
    "CTO posted about 'agentic workflows' on LinkedIn",
  ],
  automation: [
    "Job post: 'Operations admin — heavy spreadsheet work'",
    "Running 4 disconnected SaaS tools (per BuiltWith)",
    "Founder complained about manual invoicing on LinkedIn",
  ],
  ai_video: [
    "Running 14 Meta ads, all static images",
    "Hiring a 'video editor / UGC creator'",
    "Launched 3 new SKUs this month",
  ],
  chatbot: ["Support email response time 2 days (Trustpilot)", "FAQ page has 80+ questions"],
  leadgen: ["Hiring 'outbound SDR' remote role", "Agency with 12 staff and no outbound motion"],
  content: ["Blog last updated 7 months ago", "Founder wants to 'post more on LinkedIn'"],
  mvp: ["Product Hunt launch scheduled", "Looking for 'technical co-founder'"],
  audit: ["200 employees, no AI roles posted", "Posted about 'efficiency drive' in annual report"],
  website: ["Website not mobile-friendly", "No website, 150 Google reviews"],
  branding: ["Rebrand mentioned on Instagram"],
  social: ["Inconsistent posting, 8k followers"],
};
const PAIN: string[] = [
  "Missed inbound calls after hours",
  "Manual data entry between tools",
  "Slow lead follow-up (48h+)",
  "High cost of creative production",
  "Support team overloaded with repeat questions",
  "No outbound pipeline, relies on referrals",
  "Founder is the bottleneck for sales",
  "No visibility into pipeline metrics",
];
const FIRST = ["Emma", "Liam", "Olivia", "Noah", "Sophie", "Lucas", "Mia", "Oliver", "Ava", "Ethan", "Hannah", "Felix", "Lea", "Jonas", "Chloe", "Marco", "Sara", "Daniel", "Yuki", "Min-jun"];
const LAST = ["Johnson", "Smith", "Brown", "Müller", "Schmidt", "de Vries", "Andersson", "Rossi", "García", "Dubois", "Tanaka", "Kim", "O'Connor", "Walsh", "Nguyen", "Patel"];
const TITLES = ["Founder & CEO", "Co-founder", "Managing Director", "Practice Manager", "Head of Operations", "Marketing Director", "COO", "Owner"];

const STATUS_WEIGHTS: Array<[Company["status"], number]> = [
  ["new", 10], ["researched", 8], ["qualified", 10], ["contacted", 14], ["replied", 6],
  ["booked", 4], ["proposal", 3], ["customer", 2], ["rejected", 6], ["later", 3],
];
function weightedStatus(): Company["status"] {
  const total = STATUS_WEIGHTS.reduce((a, [, w]) => a + w, 0);
  let r = rand() * total;
  for (const [s, w] of STATUS_WEIGHTS) {
    if ((r -= w) <= 0) return s;
  }
  return "new";
}

// ---------- state ----------
interface MockState {
  companies: Company[];
  contacts: Record<string, Contact[]>;
  sequences: Record<string, Sequence[]>;
  messages: Message[]; // includes company_id via index
  messageCompany: Record<string, string>;
  meetings: Meeting[];
  deals: Deal[];
  events: Event[];
  tasks: Task[];
  runs: AgentRun[];
  settings: Settings;
  searchPlans: SearchPlan[];
  metrics: MetricsDay[];
}

function buildSequence(company: Company, contact: Contact): Sequence {
  const statusMap: Record<string, string> = {
    qualified: "pending_review",
    contacted: "active",
    replied: "replied",
    booked: "completed",
    proposal: "completed",
    customer: "completed",
    later: "paused",
    rejected: "stopped",
  };
  const status = statusMap[company.status] ?? "draft";
  const currentStep = status === "active" ? int(1, 3) : status === "pending_review" || status === "draft" ? 0 : 4;
  const first = contact.full_name.split(" ")[0];
  const steps = [
    {
      step: 1,
      subject: `${first}, quick idea for ${company.name}`,
      body_text: `Hi ${first},\n\n${company.signal}. That usually means a few enquiries slip through every week.\n\nWe built an AI ${company.suggested_offer.replace(/_/g, " ")} for a ${company.category.toLowerCase()} in ${company.city} that handles this end-to-end. Happy to send a 60-second walkthrough built on your site, no strings.\n\nWorth a look?\n\nBest,\nAman\nJune64, London`,
      send_after_days: 0,
    },
    {
      step: 2,
      subject: `Re: ${first}, quick idea for ${company.name}`,
      body_text: `Hi ${first}, made that walkthrough for you anyway: it shows how ${company.name} could handle enquiries 24/7 without adding staff.\n\nIf useful, 15 minutes this week? Otherwise I'll leave it here.`,
      send_after_days: 3,
    },
    {
      step: 3,
      subject: `One number for ${company.name}`,
      body_text: `Hi ${first}, one number: a similar ${company.category.toLowerCase()} recovered 23 missed enquiries/month in the first 6 weeks. Setup pays for itself with 2 of them.\n\nHappy to show the maths on a call.`,
      send_after_days: 7,
    },
    {
      step: 4,
      subject: `Closing the loop`,
      body_text: `Hi ${first}, I'll stop here. If this becomes relevant later, just reply "later" and I'll check back in a few months.\n\nThanks for reading,\nAman`,
      send_after_days: 12,
    },
  ];
  return {
    id: uid("seq"),
    offer: company.suggested_offer,
    language: company.language,
    language_mode: company.language === "en" ? "en_only" : "local_then_en",
    status,
    current_step: currentStep,
    next_send_at: status === "active" ? new Date(NOW + int(2, 48) * 3600_000).toISOString() : null,
    steps,
    hook_asset: chance(0.7)
      ? {
          type: pick(["website_audit", "sample_video", "automation_map", "voice_demo"]),
          summary: `Personalised ${pick(["60-second", "90-second"])} demo built on ${company.domain}`,
          url: `https://assets.june64.co/hooks/${company.domain.replace(/\./g, "-")}.mp4`,
        }
      : undefined,
  };
}

const INBOUND_TEMPLATES: Array<{ cls: string; text: string; needs: boolean; draft?: string }> = [
  {
    cls: "interested",
    text: "Hi there, this is actually relevant. We miss a lot of calls on Mondays. Can you do a call Thursday afternoon?",
    needs: false,
    draft: "Thursday works. I've sent a Cal.com link with 14:00–17:00 UK slots. Looking forward to it.",
  },
  {
    cls: "question",
    text: "Interesting. How does this work with our existing booking system (Dentally)? And what about GDPR for call recordings?",
    needs: true,
    draft:
      "Great questions. We integrate with Dentally via its API so bookings land directly in your diary. On GDPR: recordings are optional, stored in the UK/EU, and callers hear a short notice. Happy to walk through both on a 15-minute call, would Thursday or Friday suit?",
  },
  {
    cls: "objection",
    text: "We tried an AI phone thing last year and patients hated it. Why would this be different?",
    needs: true,
    draft:
      "Completely fair, most of the 2024 tools sounded robotic and could not actually book. Ours uses natural voice, confirms in your diary, and hands off to a human the moment someone asks. I'd rather show than tell: can I call your practice line with a 2-minute live demo?",
  },
  {
    cls: "not_now",
    text: "Not right now, we're mid-rebrand. Try again in Q2.",
    needs: false,
    draft: "Understood, I'll check back in April. Good luck with the rebrand.",
  },
  {
    cls: "interested",
    text: "Send over pricing and a case study please. Who else in e-com have you done this for?",
    needs: true,
    draft:
      "Attached a 1-page overview with the 10-creative pack (GBP 2,500) and two DTC examples. If helpful, I can produce 1 sample ad for your best-selling SKU before any commitment.",
  },
  {
    cls: "referral",
    text: "I'm not the right person, please speak to our ops director Sarah (sarah@...).",
    needs: true,
    draft: "Thanks for pointing me to Sarah, I'll reach out to her directly and keep it brief.",
  },
  {
    cls: "unsubscribe",
    text: "Please remove me from your list.",
    needs: false,
  },
  {
    cls: "objection",
    text: "What's the price? If it's more than £500/month it's a no.",
    needs: true,
    draft:
      "Starter is GBP 250/month plus a one-off setup, so within range. Setup includes your call flows and calendar integration. Want me to send the exact quote for one location?",
  },
];

function build(): MockState {
  const companies: Company[] = [];
  const contacts: Record<string, Contact[]> = {};
  const sequences: Record<string, Sequence[]> = {};
  const messages: Message[] = [];
  const messageCompany: Record<string, string> = {};
  const meetings: Meeting[] = [];
  const deals: Deal[] = [];
  const events: Event[] = [];
  const tasks: Task[] = [];

  const tierWeights: Array<[readonly string[], number]> = [
    [["US", "GB", "CA", "AU", "NZ", "IE"], 0.6],
    [["DE", "NL", "SE", "DK", "NO", "FI", "CH", "AT", "BE", "LU"], 0.25],
    [["FR", "ES", "IT", "PT"], 0.1],
    [["AE", "SG", "IL", "JP", "KR", "HK", "QA", "SA"], 0.05],
  ];
  const pickCountry = () => {
    const r = rand();
    let acc = 0;
    for (const [list, w] of tierWeights) {
      acc += w;
      if (r <= acc) return pick(list);
    }
    return pick(COUNTRIES);
  };

  for (let i = 0; i < 62; i++) {
    const service = pick(SERVICES.slice(0, 8));
    const country = pickCountry();
    const city = pick(CITY[country] ?? ["—"]);
    const name = `${pick(NAMES_A)} ${pick(NAMES_B[service] ?? ["Co"])}${chance(0.3) ? " " + pick(["Group", "Ltd", "Inc", "Partners"]) : ""}`;
    const domain = name.toLowerCase().replace(/[^a-z0-9]+/g, "").slice(0, 18) + pick([".com", ".co", ".io", ".co.uk"]);
    const status = weightedStatus();
    const judged = !["new", "researched"].includes(status);
    const score = judged ? (status === "rejected" ? int(10, 45) : int(55, 96)) : null;
    const fit = !judged ? null : score! >= 80 ? "strong" : score! >= 65 ? "medium" : score! >= 50 ? "weak" : "none";
    const created = daysAgo(int(0, 28) + rand());
    const localLang = ["FR", "ES", "IT", "PT"].includes(country);
    const source = pick(
      ["voice_agent", "website", "audit"].includes(service)
        ? (["google_places", "serper_places", "apify_maps", "overpass"] as const)
        : (["apollo", "serper_jobs", "meta_ads", "companies_house"] as const),
    );
    const c: Company = {
      id: uid("co"),
      name,
      domain,
      website: `https://${domain}`,
      country,
      city,
      category: CATEGORY[service],
      industry: CATEGORY[service],
      source,
      signal: pick(SIGNALS[service] ?? ["Growing fast"]),
      signal_strength: int(20, 98),
      rating: source.includes("places") || source === "apify_maps" || source === "overpass" ? Math.round((3.6 + rand() * 1.4) * 10) / 10 : null,
      review_count: source.includes("places") || source === "apify_maps" ? int(12, 640) : null,
      employee_count: int(3, 220),
      status,
      judge_score: score,
      judge_reason: judged
        ? status === "rejected"
          ? pick([
              "Franchise location, decisions made at HQ; no local budget authority.",
              "Already using a competitor's AI receptionist (visible on site).",
              "Company appears dormant: no posts or reviews in 14 months.",
            ])
          : pick([
              `Clear fit for ${service.replace(/_/g, " ")}: ${pick(SIGNALS[service] ?? [""]).toLowerCase()}. Decision maker reachable, budget signals positive.`,
              `Strong timing signal and a visible operational gap. ${int(2, 6)} staff handle enquiries manually; quick ROI story.`,
              `Mid-size, growing, English-speaking leadership. Pain is explicit in public reviews and job posts.`,
            ])
        : "",
      judge_fit: fit,
      suggested_offer: service,
      pain_points: judged ? Array.from({ length: int(1, 3) }, () => pick(PAIN)).filter((v, i, a) => a.indexOf(v) === i) : [],
      language: localLang ? country.toLowerCase() : "en",
      created_at: created,
      updated_at: hoursAgo(int(0, 72)),
      contact_count: 0,
    };

    // contacts
    const nContacts = ["new"].includes(status) ? 0 : int(1, 3);
    const cs: Contact[] = [];
    for (let k = 0; k < nContacts; k++) {
      const fn = `${pick(FIRST)} ${pick(LAST)}`;
      cs.push({
        id: uid("ct"),
        full_name: fn,
        title: pick(TITLES),
        email: `${fn.split(" ")[0].toLowerCase().normalize("NFD").replace(/[^a-z]/g, "")}@${domain}`,
        email_status: pick(["valid", "valid", "valid", "risky", "catch_all", "unverified"]),
        email_source: pick(["apollo", "hunter", "website", "pattern"]),
        linkedin_url: `https://linkedin.com/in/${fn.toLowerCase().replace(/[^a-z]+/g, "-")}`,
        phone: chance(0.5) ? `+${int(1, 49)} ${int(100, 999)} ${int(100000, 999999)}` : "",
        is_decision_maker: k === 0,
        language: c.language,
        unsubscribed: false,
      });
    }
    c.contact_count = cs.length;
    contacts[c.id] = cs;

    // sequences + messages
    const seqs: Sequence[] = [];
    if (cs.length && !["new", "researched"].includes(status)) {
      const seq = buildSequence(c, cs[0]);
      seqs.push(seq);
      const sentSteps = seq.status === "active" ? seq.current_step : ["draft", "pending_review"].includes(seq.status) ? 0 : int(1, 4);
      let lastAt = new Date(c.created_at).getTime() + 86400_000;
      for (let s = 0; s < sentSteps; s++) {
        const st = seq.steps[s];
        lastAt += st.send_after_days * 86400_000 * 0.4;
        const m: Message = {
          id: uid("msg"),
          direction: "out",
          step: st.step,
          from_email: `hello@june64.uk`,
          to_email: cs[0].email,
          subject: st.subject,
          body_text: st.body_text,
          status: pick(["delivered", "delivered", "delivered", "opened", "bounced"]),
          language: c.language,
          needs_human: false,
          sent_at: new Date(lastAt).toISOString(),
          created_at: new Date(lastAt).toISOString(),
        };
        messages.push(m);
        messageCompany[m.id] = c.id;
        c.last_message_at = m.sent_at;
      }
      if (["replied", "booked", "proposal", "customer", "later"].includes(status) || (status === "contacted" && chance(0.2))) {
        const tpl = pick(INBOUND_TEMPLATES);
        lastAt += int(2, 30) * 3600_000;
        const inb: Message = {
          id: uid("msg"),
          direction: "in",
          from_email: cs[0].email,
          to_email: `hello@june64.uk`,
          subject: `Re: ${seq.steps[0].subject}`,
          body_text: tpl.text,
          status: "received",
          classification: tpl.cls,
          classification_conf: Math.round((0.62 + rand() * 0.36) * 100) / 100,
          language: c.language,
          needs_human: tpl.needs && status !== "customer",
          ai_draft: tpl.draft,
          received_at: new Date(lastAt).toISOString(),
          created_at: new Date(lastAt).toISOString(),
        };
        messages.push(inb);
        messageCompany[inb.id] = c.id;
        c.last_message_at = inb.received_at;
        if (!tpl.needs && tpl.draft) {
          lastAt += int(1, 4) * 3600_000;
          const reply: Message = {
            id: uid("msg"),
            direction: "out",
            from_email: "hello@june64.uk",
            to_email: cs[0].email,
            subject: inb.subject,
            body_text: tpl.draft,
            status: "delivered",
            needs_human: false,
            sent_at: new Date(lastAt).toISOString(),
            created_at: new Date(lastAt).toISOString(),
          };
          messages.push(reply);
          messageCompany[reply.id] = c.id;
          c.last_message_at = reply.sent_at;
        }
      }
    }
    sequences[c.id] = seqs;

    // meetings
    if (["booked", "proposal", "customer"].includes(status) && cs.length) {
      const future = status === "booked" && chance(0.7);
      const start = future ? new Date(NOW + int(4, 120) * 3600_000) : new Date(NOW - int(6, 200) * 3600_000);
      start.setMinutes(0, 0, 0);
      meetings.push({
        id: uid("mt"),
        company_id: c.id,
        contact_id: cs[0].id,
        start_at: start.toISOString(),
        end_at: new Date(start.getTime() + 30 * 60_000).toISOString(),
        timezone: "Europe/London",
        join_url: `https://meet.google.com/${uid("abc")}`,
        attendee_name: cs[0].full_name,
        attendee_email: cs[0].email,
        status: future ? "scheduled" : status === "booked" ? pick(["completed", "no_show"]) : "completed",
        company_name: c.name,
        brief: `**${c.name}** (${c.category}, ${c.city}, ${c.country})\n\nWhy they replied: ${c.signal}.\n\nTalking to: ${cs[0].full_name}, ${cs[0].title}.\n\nSuggested offer: ${c.suggested_offer.replace(/_/g, " ")}. Pain points: ${c.pain_points.join("; ") || "n/a"}.\n\nPricing anchor: Pro package. Ask about current tooling and who else needs to sign off. Target: 50% advance, start within 2 weeks.`,
        outcome_note: !future && status !== "booked" ? "Good call. Wants Pro package, 2 locations, start in Jan. Budget OK. Send proposal with 10% upfront discount option." : undefined,
      });
    }

    // deals
    if (["proposal", "customer"].includes(status) && cs.length) {
      const value = pick([1500, 2500, 3500, 4000, 6000, 8000, 12000]);
      const stage: Deal["stage"] =
        status === "customer"
          ? pick(["advance_paid", "handed_over", "signed"])
          : pick(["proposal_draft", "awaiting_approval", "proposal_sent", "contract_sent", "proposal_sent"]);
      const currency = ["US", "AE", "SG", "HK", "QA", "SA", "JP", "KR", "IL"].includes(country) ? "USD" : ["GB"].includes(country) ? "GBP" : ["CA"].includes(country) ? "CAD" : ["AU"].includes(country) ? "AUD" : "EUR";
      const discount = chance(0.3) ? 10 : 0;
      const d: Deal = {
        id: uid("dl"),
        company_id: c.id,
        company_name: c.name,
        contact_name: cs[0].full_name,
        service: c.suggested_offer,
        title: `${c.suggested_offer.replace(/_/g, " ").replace(/\b\w/g, (x) => x.toUpperCase())} — ${pick(["Starter", "Pro", "Bundle", "Pack of 10"])}`,
        value,
        monthly: pick([0, 250, 450, 600, 1200]),
        currency,
        advance_pct: 50,
        advance_amount: Math.round((value * (1 - discount / 100)) / 2),
        discount_pct: discount,
        stage,
        proposal_pdf_path: stage !== "proposal_draft" ? `/files/proposals/${c.domain}.pdf` : undefined,
        contract_pdf_path: ["contract_sent", "signed", "advance_paid", "handed_over"].includes(stage) ? `/files/contracts/${c.domain}.pdf` : undefined,
        stripe_payment_link: ["contract_sent", "signed", "advance_paid", "handed_over"].includes(stage) ? `https://buy.stripe.com/test_${uid("pl")}` : undefined,
        human_note: "Wants Pro, 2 locations, start Jan.",
        sent_at: ["proposal_sent", "contract_sent", "signed", "advance_paid", "handed_over"].includes(stage) ? daysAgo(int(1, 9)) : undefined,
        signed_at: ["signed", "advance_paid", "handed_over"].includes(stage) ? daysAgo(int(0, 5)) : undefined,
        paid_at: ["advance_paid", "handed_over"].includes(stage) ? daysAgo(int(0, 3)) : undefined,
        created_at: daysAgo(int(1, 12)),
        updated_at: hoursAgo(int(1, 48)),
      };
      deals.push(d);
    }

    // events
    const evTypes = ["company.found", "company.researched", "company.judged", "sequence.sent", "message.received", "meeting.booked", "deal.created"];
    const nEv = int(1, 4);
    for (let e = 0; e < nEv; e++) {
      const t = evTypes[Math.min(e + int(0, 2), evTypes.length - 1)];
      events.push({
        id: uid("ev"),
        type: t,
        company_id: c.id,
        company_name: c.name,
        actor: pick(["scout", "researcher", "judge", "writer", "mailer", "sdr", "closer"]),
        summary: {
          "company.found": `Found via ${source.replace(/_/g, " ")} in ${city}`,
          "company.researched": `Enriched ${cs.length} contact(s), ${cs.filter((x) => x.email_status === "valid").length} verified`,
          "company.judged": `Judge scored ${score ?? "—"} (${fit ?? "n/a"})`,
          "sequence.sent": `Step ${int(1, 3)} sent to ${cs[0]?.email ?? "contact"}`,
          "message.received": `Reply classified as ${pick(["interested", "question", "objection"])}`,
          "meeting.booked": `Discovery call booked with ${cs[0]?.full_name ?? "contact"}`,
          "deal.created": `Proposal drafted (${pick(["GBP", "USD", "EUR"])} ${pick([2500, 4000, 6000])})`,
        }[t] as string,
        created_at: hoursAgo(int(0, 96) + rand()),
      });
    }
    companies.push(c);
  }

  // tasks
  const proposalDeal = deals.find((d) => d.stage === "awaiting_approval") ?? deals[0];
  const angryCo = companies.find((c) => c.status === "replied") ?? companies[0];
  tasks.push(
    {
      id: uid("task"),
      type: "approve_batch",
      title: "Approve today's outreach batch (18 sequences, review mode)",
      payload: { sequences: 18, countries: { GB: 7, US: 6, DE: 3, AU: 2 }, offers: { voice_agent: 9, automation: 5, ai_video: 4 }, sample_subject: "Emma, quick idea for Bright Dental" },
      options: [
        { key: "approve_all", label: "Approve all" },
        { key: "approve_strong", label: "Only strong fit" },
        { key: "hold", label: "Hold" },
      ],
      status: "open",
      created_at: hoursAgo(1.2),
    },
    {
      id: uid("task"),
      type: "proposal_approval",
      title: `Proposal above threshold: ${proposalDeal?.company_name ?? "Deal"} (${proposalDeal?.currency ?? "GBP"} ${proposalDeal?.value ?? 12000})`,
      payload: { deal_id: proposalDeal?.id, company: proposalDeal?.company_name, value: proposalDeal?.value, currency: proposalDeal?.currency, discount_pct: proposalDeal?.discount_pct, advance_amount: proposalDeal?.advance_amount },
      options: [
        { key: "approve", label: "Approve & send" },
        { key: "edit", label: "I'll edit first" },
        { key: "reject", label: "Reject" },
      ],
      status: "open",
      created_at: hoursAgo(3.5),
    },
    {
      id: uid("task"),
      type: "discount",
      title: "SDR wants to offer 15% discount (above 10% policy)",
      payload: { company: companies[5]?.name, requested_pct: 15, reason: "Prospect asked for upfront discount; 100% upfront payment offered" },
      options: [
        { key: "allow_15", label: "Allow 15%" },
        { key: "cap_10", label: "Cap at 10%" },
        { key: "no_discount", label: "No discount" },
      ],
      status: "open",
      created_at: hoursAgo(6),
    },
    {
      id: uid("task"),
      type: "angry",
      title: `Hostile reply from ${angryCo?.name ?? "a lead"}, review before any response`,
      payload: { company_id: angryCo?.id, excerpt: "Stop emailing me, this is spam and I will report you." },
      options: [
        { key: "unsubscribe_apologise", label: "Unsubscribe + apologise" },
        { key: "unsubscribe_silent", label: "Unsubscribe silently" },
      ],
      status: "open",
      created_at: hoursAgo(9),
    },
    {
      id: uid("task"),
      type: "sending_paused",
      title: "Bounce rate 6.1% on getjune64.com, sending paused on that domain",
      payload: { domain: "getjune64.com", bounce_pct: 6.1, threshold_pct: 5, sent_24h: 82, bounced_24h: 5 },
      options: [
        { key: "resume", label: "Resume" },
        { key: "keep_paused", label: "Keep paused 48h" },
        { key: "reverify", label: "Re-verify list & resume" },
      ],
      status: "open",
      created_at: hoursAgo(14),
    },
    {
      id: uid("task"),
      type: "unpaid",
      title: "Advance unpaid for 7 days — mark lost?",
      payload: { company: deals.find((d) => d.stage === "contract_sent")?.company_name ?? "Harbor Lettings", days_unpaid: 7, chased: 3 },
      options: [
        { key: "mark_lost", label: "Mark lost" },
        { key: "chase_more", label: "Chase 3 more days" },
      ],
      status: "done",
      created_at: daysAgo(2),
      resolved_at: daysAgo(1.6),
      resolution: { option_key: "chase_more", note: "They said finance approves Friday." },
    },
    {
      id: uid("task"),
      type: "info",
      title: "Weekly report ready",
      payload: { sent: 612, replies: 24, positive: 9, meetings: 4 },
      options: [{ key: "ack", label: "Acknowledge" }],
      status: "done",
      created_at: daysAgo(3),
      resolved_at: daysAgo(2.9),
      resolution: { option_key: "ack" },
    },
  );

  // runs
  const runs: AgentRun[] = [];
  const agents = ["strategist", "scout", "researcher", "judge", "writer", "mailer", "sdr", "closer", "manager"];
  for (let i = 0; i < 28; i++) {
    const agent = agents[i % agents.length];
    const started = NOW - i * 47 * 60_000 - int(0, 20) * 60_000;
    const dur = int(8, 400) * 1000;
    const status = i === 0 ? "running" : chance(0.12) ? "error" : "ok";
    const stats: Record<string, unknown> = {
      scout: { plans_run: int(2, 6), found: int(40, 240), deduped: int(5, 60) },
      researcher: { companies: int(20, 60), emails_found: int(15, 55), verified: int(10, 45), cost_usd: Math.round(rand() * 400) / 100 },
      judge: { judged: int(20, 60), qualified: int(10, 35), rejected: int(5, 25), avg_score: int(55, 78), tokens: int(80_000, 400_000) },
      writer: { sequences: int(10, 30), hooks: int(5, 20), languages: { en: int(8, 25), de: int(0, 4) } },
      mailer: { due: int(20, 80), sent: int(18, 78), skipped_limit: int(0, 6), bounced: int(0, 3) },
      sdr: { inbound: int(3, 14), classified: int(3, 14), booked: int(0, 2), escalated: int(0, 3) },
      closer: { proposals: int(0, 3), chased: int(0, 4), paid: int(0, 1) },
      manager: { report_sent: true, ab_tests: 2, best_subject: "quick idea for {company}" },
      strategist: { plans_created: int(0, 3), plans_disabled: int(0, 1) },
    }[agent] ?? {};
    runs.push({
      id: uid("run"),
      agent,
      started_at: new Date(started).toISOString(),
      finished_at: status === "running" ? null : new Date(started + dur).toISOString(),
      status,
      stats: status === "running" ? { progress: "42/120" } : stats,
      error: status === "error" ? pick(["Apollo API 429: rate limited, retry in 180s", "Anthropic API timeout after 60s on judge batch 3", "Instantly webhook signature mismatch"]) : null,
    });
  }

  // metrics (30 days)
  const metrics: MetricsDay[] = [];
  for (let d = 29; d >= 0; d--) {
    const weekend = [0, 6].includes(new Date(NOW - d * 86400_000).getDay());
    const ramp = 0.6 + ((29 - d) / 29) * 0.6;
    const sent = weekend ? int(0, 8) : Math.round(int(60, 110) * ramp);
    const found = weekend ? int(20, 80) : Math.round(int(120, 260) * ramp);
    const researched = Math.round(found * (0.6 + rand() * 0.2));
    const qualified = Math.round(researched * (0.45 + rand() * 0.15));
    const bounced = Math.round(sent * (0.01 + rand() * 0.03));
    const replies = Math.round(sent * (0.03 + rand() * 0.03));
    const positive = Math.round(replies * (0.3 + rand() * 0.2));
    const meetings = chance(0.55) ? int(0, 2) : 0;
    const proposals = chance(0.4) ? int(0, 2) : 0;
    const won = chance(0.14) ? 1 : 0;
    metrics.push({
      day: dayKey(d),
      found,
      researched,
      qualified,
      rejected: researched - qualified,
      sent,
      delivered: sent - bounced,
      bounced,
      replies,
      positive,
      unsubscribes: int(0, 2),
      meetings,
      proposals,
      deals_won: won,
      revenue: won ? pick([1500, 2500, 4000, 6000]) : 0,
      by_country: { GB: Math.round(found * 0.3), US: Math.round(found * 0.3), DE: Math.round(found * 0.12), AU: Math.round(found * 0.1), NL: Math.round(found * 0.08), other: Math.round(found * 0.1) },
      by_source: { google_places: Math.round(found * 0.45), apollo: Math.round(found * 0.3), serper_jobs: Math.round(found * 0.15), meta_ads: Math.round(found * 0.1) },
      by_service: { voice_agent: Math.round(qualified * 0.4), automation: Math.round(qualified * 0.25), ai_video: Math.round(qualified * 0.2), ai_agents: Math.round(qualified * 0.15) },
    });
  }

  const settings: Settings = {
    review_mode: true,
    paused: false,
    daily_send_limit: 120,
    max_send_per_domain_per_day: 30,
    bounce_pause_threshold_pct: 5,
    proposal_approval_threshold_gbp: 10000,
    recontact_after_days: 90,
    sending_domains: ["june64.co", "getjune64.com", "june64.agency"],
    timezone: "Europe/London",
  };

  const searchPlans: SearchPlan[] = [
    { id: uid("sp"), name: "UK dentists — no online booking", source: "google_places", query: { keyword: "dentist", radius_km: 25, min_reviews: 50, filter: "no_booking_widget" }, country: "GB", city: "London", service: "voice_agent", priority: 1, enabled: true, cadence_hours: 24, last_run_at: hoursAgo(5), results_total: 1240, qualified_total: 410, booked_total: 6 },
    { id: uid("sp"), name: "US estate agents — Texas", source: "serper_places", query: { keyword: "real estate agency", state: "TX" }, country: "US", city: "Austin", service: "voice_agent", priority: 2, enabled: true, cadence_hours: 48, last_run_at: hoursAgo(20), results_total: 830, qualified_total: 260, booked_total: 3 },
    { id: uid("sp"), name: "Seed-stage SaaS hiring SDRs", source: "apollo", query: { employee_range: "11-50", funding_stage: ["seed", "series_a"], titles: ["CEO", "Founder", "Head of Sales"], keywords: ["SDR", "outbound"] }, country: "US", city: "", service: "ai_agents", priority: 1, enabled: true, cadence_hours: 72, last_run_at: hoursAgo(30), results_total: 420, qualified_total: 190, booked_total: 4 },
    { id: uid("sp"), name: "DTC brands running static Meta ads", source: "meta_ads", query: { ad_count_min: 5, creative_type: "image", vertical: ["skincare", "apparel", "supplements"] }, country: "GB", city: "", service: "ai_video", priority: 2, enabled: true, cadence_hours: 72, last_run_at: hoursAgo(50), results_total: 310, qualified_total: 140, booked_total: 2 },
    { id: uid("sp"), name: "Job posts: receptionist / VA (DE)", source: "serper_jobs", query: { titles: ["Empfangsmitarbeiter", "Rezeptionist", "Virtuelle Assistenz"], posted_within_days: 14 }, country: "DE", city: "Berlin", service: "automation", priority: 3, enabled: false, cadence_hours: 96, last_run_at: daysAgo(6), results_total: 96, qualified_total: 31, booked_total: 0 },
    { id: uid("sp"), name: "Newly incorporated agencies (Companies House)", source: "companies_house", query: { sic_codes: ["73110", "62012"], incorporated_within_days: 90 }, country: "GB", city: "", service: "leadgen", priority: 3, enabled: true, cadence_hours: 168, last_run_at: daysAgo(3), results_total: 212, qualified_total: 48, booked_total: 1 },
  ];

  events.sort((a, b) => b.created_at.localeCompare(a.created_at));
  return { companies, contacts, sequences, messages, messageCompany, meetings, deals, events, tasks, runs, settings, searchPlans, metrics };
}

// Persist across HMR reloads in dev.
const g = globalThis as unknown as { __j64mock?: MockState };
function state(): MockState {
  if (!g.__j64mock) g.__j64mock = build();
  return g.__j64mock;
}

// ---------- helpers ----------
function pipeline(s: MockState): Pipeline {
  const p: Pipeline = { new: 0, researched: 0, qualified: 0, contacted: 0, replied: 0, booked: 0, proposal: 0, customer: 0, rejected: 0, later: 0, open_tasks: 0 };
  for (const c of s.companies) {
    const k = c.status as keyof Pipeline;
    if (k in p) p[k]++;
  }
  p.open_tasks = s.tasks.filter((t) => t.status === "open").length;
  return p;
}

function addEvent(s: MockState, type: string, summary: string, company?: Company) {
  s.events.unshift({ id: uid("ev"), type, summary, company_id: company?.id, company_name: company?.name, actor: "human", created_at: new Date().toISOString() });
}

function leadDetail(s: MockState, id: string): LeadDetail | null {
  const company = s.companies.find((c) => c.id === id);
  if (!company) return null;
  return {
    company,
    contacts: s.contacts[id] ?? [],
    sequences: s.sequences[id] ?? [],
    messages: s.messages.filter((m) => s.messageCompany[m.id] === id).sort((a, b) => a.created_at.localeCompare(b.created_at)),
    meetings: s.meetings.filter((m) => m.company_id === id),
    deals: s.deals.filter((d) => d.company_id === id),
    events: s.events.filter((e) => e.company_id === id),
  };
}

export class MockHttpError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

type Query = Record<string, string | undefined>;

/** Routes a request to the in-memory mock. Throws MockHttpError for 4xx. */
export async function mockRequest(method: string, path: string, query: Query = {}, body: unknown = undefined): Promise<unknown> {
  const s = state();
  const p = path.replace(/^\/+|\/+$/g, "");
  const seg = p.split("/");
  const b = (body ?? {}) as Record<string, unknown>;
  // small artificial latency so loading states are visible in dev
  await new Promise((r) => setTimeout(r, 120));

  if (method === "GET" && p === "api/health") return { ok: true, db: "mock", version: "mock-0.1" };

  if (method === "GET" && p === "api/overview") {
    const today = s.metrics[s.metrics.length - 1];
    const ov: Overview = {
      pipeline: pipeline(s),
      today,
      week: s.metrics.slice(-7),
      open_tasks: s.tasks.filter((t) => t.status === "open"),
      recent_events: s.events.slice(0, 30),
      runs: s.runs.slice(0, 20),
      settings: { review_mode: s.settings.review_mode, paused: s.settings.paused, daily_send_limit: s.settings.daily_send_limit },
      sent_today: today.sent,
    };
    return ov;
  }

  if (method === "GET" && p === "api/metrics/daily") {
    const days = Math.min(30, Math.max(1, Number(query.days ?? 30)));
    return s.metrics.slice(-days);
  }

  if (method === "GET" && p === "api/leads") {
    let items = [...s.companies];
    if (query.status) items = items.filter((c) => c.status === query.status);
    if (query.country) items = items.filter((c) => c.country === query.country);
    if (query.source) items = items.filter((c) => c.source === query.source);
    if (query.service) items = items.filter((c) => c.suggested_offer === query.service);
    if (query.q) {
      const q = query.q.toLowerCase();
      items = items.filter((c) => c.name.toLowerCase().includes(q) || c.domain.toLowerCase().includes(q) || c.city.toLowerCase().includes(q));
    }
    items.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
    const page = Math.max(1, Number(query.page ?? 1));
    const size = Math.min(200, Math.max(1, Number(query.page_size ?? 50)));
    return { items: items.slice((page - 1) * size, page * size), total: items.length };
  }

  if (seg[0] === "api" && seg[1] === "leads" && seg[2]) {
    const id = seg[2];
    const company = s.companies.find((c) => c.id === id);
    if (!company) throw new MockHttpError(404, "Lead not found");
    if (method === "GET" && !seg[3]) return leadDetail(s, id);
    if (method === "POST" && seg[3] === "action") {
      const action = String(b.action);
      const reason = b.reason ? String(b.reason) : undefined;
      const seq = s.sequences[id]?.[0];
      switch (action) {
        case "approve":
          company.status = company.status === "qualified" ? "contacted" : company.status;
          if (seq) { seq.status = "active"; seq.next_send_at = new Date(Date.now() + 3600_000).toISOString(); }
          break;
        case "reject":
          company.status = "rejected";
          if (seq) seq.status = "stopped";
          break;
        case "later":
          company.status = "later";
          if (seq) seq.status = "paused";
          break;
        case "requalify":
          company.status = "researched";
          company.judge_score = null;
          company.judge_fit = null;
          break;
        case "stop_sequence":
          if (seq) { seq.status = "stopped"; seq.next_send_at = null; }
          break;
        case "start_sequence":
          if (seq) { seq.status = "active"; seq.next_send_at = new Date(Date.now() + 3600_000).toISOString(); }
          if (company.status === "qualified") company.status = "contacted";
          break;
        default:
          throw new MockHttpError(400, `Unknown action ${action}`);
      }
      company.updated_at = new Date().toISOString();
      addEvent(s, `lead.${action}`, `Human action: ${action}${reason ? ` (${reason})` : ""}`, company);
      return { ok: true };
    }
  }

  if (method === "GET" && p === "api/messages") {
    let items = s.messages.map((m) => {
      const cid = s.messageCompany[m.id];
      const c = s.companies.find((x) => x.id === cid);
      const ct = s.contacts[cid]?.[0];
      const im: InboxMessage = { ...m, company_id: cid, company_name: c?.name ?? "—", contact_name: ct?.full_name ?? m.from_email };
      return im;
    });
    if (query.needs_human === "true") items = items.filter((m) => m.needs_human);
    if (query.needs_human === "false") items = items.filter((m) => !m.needs_human);
    if (query.direction) items = items.filter((m) => m.direction === query.direction);
    items.sort((a, b) => b.created_at.localeCompare(a.created_at));
    const page = Math.max(1, Number(query.page ?? 1));
    const size = Math.min(200, Math.max(1, Number(query.page_size ?? 50)));
    return { items: items.slice((page - 1) * size, page * size), total: items.length };
  }

  if (seg[0] === "api" && seg[1] === "messages" && seg[2] && method === "POST") {
    const msg = s.messages.find((m) => m.id === seg[2]);
    if (!msg) throw new MockHttpError(404, "Message not found");
    const cid = s.messageCompany[msg.id];
    const company = s.companies.find((c) => c.id === cid);
    if (seg[3] === "reply") {
      const text = String(b.text ?? "").trim();
      if (!text) throw new MockHttpError(400, "text is required");
      const send = Boolean(b.send);
      if (!send) {
        msg.ai_draft = text;
        return { ok: true, message_id: msg.id };
      }
      const out: Message = {
        id: uid("msg"),
        direction: "out",
        from_email: msg.to_email,
        to_email: msg.from_email,
        subject: msg.subject.startsWith("Re:") ? msg.subject : `Re: ${msg.subject}`,
        body_text: text,
        status: "queued",
        needs_human: false,
        sent_at: new Date().toISOString(),
        created_at: new Date().toISOString(),
      };
      s.messages.push(out);
      s.messageCompany[out.id] = cid;
      msg.needs_human = false;
      if (company) { company.last_message_at = out.sent_at; company.updated_at = out.sent_at!; }
      addEvent(s, "message.sent", `Human reply sent to ${out.to_email}`, company);
      return { ok: true, message_id: out.id };
    }
    if (seg[3] === "classify") {
      msg.classification = String(b.classification);
      msg.classification_conf = 1;
      addEvent(s, "message.reclassified", `Classification overridden to ${msg.classification}`, company);
      return { ok: true };
    }
  }

  if (method === "GET" && p === "api/meetings") {
    let items = [...s.meetings];
    if (query.status) items = items.filter((m) => m.status === query.status);
    return items.sort((a, b) => a.start_at.localeCompare(b.start_at));
  }
  if (seg[0] === "api" && seg[1] === "meetings" && seg[2] && seg[3] === "note" && method === "POST") {
    const mt = s.meetings.find((m) => m.id === seg[2]);
    if (!mt) throw new MockHttpError(404, "Meeting not found");
    const note = String(b.note ?? "").trim();
    if (!note) throw new MockHttpError(400, "note is required");
    mt.outcome_note = note;
    mt.status = "completed";
    const company = s.companies.find((c) => c.id === mt.company_id);
    let deal = s.deals.find((d) => d.company_id === mt.company_id);
    if (!deal && company) {
      deal = {
        id: uid("dl"),
        company_id: company.id,
        company_name: company.name,
        contact_name: mt.attendee_name,
        service: company.suggested_offer,
        title: `${company.suggested_offer.replace(/_/g, " ").replace(/\b\w/g, (x) => x.toUpperCase())} — Pro`,
        value: 4000,
        monthly: 450,
        currency: company.country === "GB" ? "GBP" : company.country === "US" ? "USD" : "EUR",
        advance_pct: 50,
        advance_amount: 2000,
        discount_pct: 0,
        stage: "proposal_draft",
        human_note: note,
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      };
      s.deals.unshift(deal);
      company.status = "proposal";
      company.updated_at = deal.created_at;
      addEvent(s, "deal.created", "Closer drafted proposal from post-call note", company);
    }
    return { ok: true, deal_id: deal?.id };
  }

  if (method === "GET" && p === "api/deals") {
    let items = [...s.deals];
    if (query.stage) items = items.filter((d) => d.stage === query.stage);
    return items.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  }
  if (seg[0] === "api" && seg[1] === "deals" && seg[2] && seg[3] === "action" && method === "POST") {
    const d = s.deals.find((x) => x.id === seg[2]);
    if (!d) throw new MockHttpError(404, "Deal not found");
    const action = String(b.action);
    const now = new Date().toISOString();
    const company = s.companies.find((c) => c.id === d.company_id);
    switch (action) {
      case "approve":
        d.stage = "proposal_sent";
        d.sent_at = now;
        d.proposal_pdf_path = d.proposal_pdf_path ?? `/files/proposals/${d.id}.pdf`;
        break;
      case "resend":
        d.sent_at = now;
        break;
      case "mark_signed":
        d.stage = "signed";
        d.signed_at = now;
        d.contract_pdf_path = d.contract_pdf_path ?? `/files/contracts/${d.id}.pdf`;
        d.stripe_payment_link = d.stripe_payment_link ?? `https://buy.stripe.com/test_${uid("pl")}`;
        break;
      case "mark_paid":
        d.stage = "advance_paid";
        d.paid_at = now;
        if (company) company.status = "customer";
        break;
      case "mark_lost":
        d.stage = "lost";
        break;
      default:
        throw new MockHttpError(400, `Unknown action ${action}`);
    }
    d.updated_at = now;
    addEvent(s, `deal.${action}`, `Deal ${action.replace(/_/g, " ")}: ${d.title}`, company);
    return { ok: true };
  }

  if (method === "GET" && p === "api/tasks") {
    const st = query.status ?? "open";
    const items = st === "all" ? s.tasks : s.tasks.filter((t) => (st === "done" ? t.status !== "open" : t.status === "open"));
    return [...items].sort((a, b) => b.created_at.localeCompare(a.created_at));
  }
  if (seg[0] === "api" && seg[1] === "tasks" && seg[2] && seg[3] === "resolve" && method === "POST") {
    const t = s.tasks.find((x) => x.id === seg[2]);
    if (!t) throw new MockHttpError(404, "Task not found");
    t.status = "done";
    t.resolved_at = new Date().toISOString();
    t.resolution = { option_key: b.option_key, note: b.note || undefined };
    addEvent(s, "task.resolved", `Task resolved: ${t.title} → ${String(b.option_key)}`);
    return { ok: true };
  }

  if (p === "api/settings") {
    if (method === "GET") return s.settings;
    if (method === "PATCH") {
      Object.assign(s.settings, b);
      addEvent(s, "settings.updated", `Settings changed: ${Object.keys(b).join(", ")}`);
      return { ok: true };
    }
  }

  if (p === "api/search-plans") {
    if (method === "GET") return [...s.searchPlans].sort((a, b) => a.priority - b.priority);
    if (method === "POST") {
      const sp: SearchPlan = {
        id: uid("sp"),
        name: String(b.name ?? "Untitled plan"),
        source: String(b.source ?? "google_places"),
        query: b.query ?? {},
        country: String(b.country ?? "GB"),
        city: String(b.city ?? ""),
        service: String(b.service ?? "voice_agent"),
        priority: Number(b.priority ?? 3),
        enabled: b.enabled !== false,
        cadence_hours: Number(b.cadence_hours ?? 24),
        last_run_at: null,
        results_total: 0,
        qualified_total: 0,
        booked_total: 0,
      };
      s.searchPlans.push(sp);
      return sp;
    }
  }
  if (seg[0] === "api" && seg[1] === "search-plans" && seg[2] && method === "PATCH") {
    const sp = s.searchPlans.find((x) => x.id === seg[2]);
    if (!sp) throw new MockHttpError(404, "Search plan not found");
    Object.assign(sp, b);
    return sp;
  }

  if (method === "GET" && p === "api/runs") {
    const limit = Math.min(200, Math.max(1, Number(query.limit ?? 50)));
    return s.runs.slice(0, limit);
  }

  if (seg[0] === "api" && seg[1] === "agents" && seg[2] && seg[3] === "run" && method === "POST") {
    const run: AgentRun = { id: uid("run"), agent: seg[2], started_at: new Date().toISOString(), finished_at: null, status: "running", stats: { triggered_by: "dashboard" } };
    s.runs.unshift(run);
    // finish it a bit later so the Runs page shows a transition
    setTimeout(() => {
      run.status = "ok";
      run.finished_at = new Date().toISOString();
      run.stats = { triggered_by: "dashboard", processed: int(5, 40) };
    }, 8000);
    addEvent(s, "agent.triggered", `Manual run of ${seg[2]} agent`);
    return { ok: true, run_id: run.id };
  }

  throw new MockHttpError(404, `Mock: no route for ${method} /${p}`);
}
