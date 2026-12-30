import type { AgentName, CompanyStatus, DealStage } from "./types";

export const COMPANY_STATUSES: CompanyStatus[] = [
  "new",
  "researched",
  "qualified",
  "contacted",
  "replied",
  "booked",
  "proposal",
  "customer",
  "rejected",
  "later",
];

export const FUNNEL_STATUSES: CompanyStatus[] = [
  "new",
  "researched",
  "qualified",
  "contacted",
  "replied",
  "booked",
  "proposal",
  "customer",
];

export const DEAL_STAGES: DealStage[] = [
  "proposal_draft",
  "awaiting_approval",
  "proposal_sent",
  "contract_sent",
  "signed",
  "advance_paid",
  "handed_over",
  "lost",
];

export const DEAL_STAGE_LABELS: Record<DealStage, string> = {
  proposal_draft: "Proposal draft",
  awaiting_approval: "Awaiting approval",
  proposal_sent: "Proposal sent",
  contract_sent: "Contract sent",
  signed: "Signed",
  advance_paid: "Advance paid",
  handed_over: "Handed over",
  lost: "Lost",
};

export const SOURCES = [
  "google_places",
  "serper_places",
  "apify_maps",
  "overpass",
  "apollo",
  "serper_jobs",
  "meta_ads",
  "companies_house",
] as const;

export const SOURCE_LABELS: Record<string, string> = {
  google_places: "Google Places",
  serper_places: "Serper Places",
  apify_maps: "Apify Maps",
  overpass: "Overpass",
  apollo: "Apollo",
  serper_jobs: "Job posts",
  meta_ads: "Meta Ads",
  companies_house: "Companies House",
};

export const SERVICES = [
  "voice_agent",
  "ai_agents",
  "automation",
  "ai_video",
  "chatbot",
  "leadgen",
  "content",
  "mvp",
  "audit",
  "website",
  "branding",
  "social",
] as const;

export const SERVICE_LABELS: Record<string, string> = {
  voice_agent: "AI Voice Agent",
  ai_agents: "Custom AI Agents",
  automation: "AI Automation",
  ai_video: "AI Video & UGC",
  chatbot: "AI Chatbot / RAG",
  leadgen: "AI Lead-Gen System",
  content: "AI Content Engine",
  mvp: "AI MVP Development",
  audit: "AI Opportunity Audit",
  website: "Website",
  branding: "Branding",
  social: "Social Media",
};

export const COUNTRIES = [
  "US", "GB", "CA", "AU", "NZ", "IE",
  "DE", "NL", "SE", "DK", "NO", "FI", "CH", "AT", "BE", "LU",
  "FR", "ES", "IT", "PT",
  "AE", "SG", "IL", "JP", "KR", "HK", "QA", "SA",
] as const;

export const COUNTRY_NAMES: Record<string, string> = {
  US: "United States", GB: "United Kingdom", CA: "Canada", AU: "Australia", NZ: "New Zealand", IE: "Ireland",
  DE: "Germany", NL: "Netherlands", SE: "Sweden", DK: "Denmark", NO: "Norway", FI: "Finland", CH: "Switzerland",
  AT: "Austria", BE: "Belgium", LU: "Luxembourg", FR: "France", ES: "Spain", IT: "Italy", PT: "Portugal",
  AE: "UAE", SG: "Singapore", IL: "Israel", JP: "Japan", KR: "South Korea", HK: "Hong Kong", QA: "Qatar", SA: "Saudi Arabia",
};

export const AGENTS: { name: AgentName; label: string; description: string }[] = [
  { name: "strategist", label: "Strategist", description: "Plans ICP + search plans" },
  { name: "scout", label: "Scout", description: "Finds companies from sources" },
  { name: "researcher", label: "Researcher", description: "Enriches + verifies contacts" },
  { name: "judge", label: "Judge", description: "Qualifies leads with LLM" },
  { name: "writer", label: "Writer", description: "Writes sequences + hooks" },
  { name: "mailer", label: "Mailer", description: "Sends due emails" },
  { name: "sdr", label: "SDR", description: "Classifies replies, books calls" },
  { name: "closer", label: "Closer", description: "Proposals, contracts, payments" },
  { name: "manager", label: "Manager", description: "Reports + optimisation" },
];

export const CLASSIFICATIONS = [
  "interested",
  "question",
  "objection",
  "not_now",
  "not_interested",
  "unsubscribe",
  "ooo",
  "bounce",
  "referral",
  "other",
] as const;

export const NAV = [
  { href: "/", label: "Overview", icon: "grid" },
  { href: "/leads", label: "Leads", icon: "users" },
  { href: "/inbox", label: "Inbox", icon: "inbox" },
  { href: "/meetings", label: "Meetings", icon: "calendar" },
  { href: "/deals", label: "Deals", icon: "deals" },
  { href: "/tasks", label: "Tasks", icon: "check" },
  { href: "/search-plans", label: "Search Plans", icon: "search" },
  { href: "/runs", label: "Agent Runs", icon: "activity" },
  { href: "/settings", label: "Settings", icon: "settings" },
] as const;

export const SESSION_COOKIE = "j64_session";
