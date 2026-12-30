// ---- Core domain types mirrored from the FastAPI backend ----

export type CompanyStatus =
  | "new"
  | "researched"
  | "qualified"
  | "contacted"
  | "replied"
  | "booked"
  | "proposal"
  | "customer"
  | "rejected"
  | "later";

export type DealStage =
  | "proposal_draft"
  | "awaiting_approval"
  | "proposal_sent"
  | "contract_sent"
  | "signed"
  | "advance_paid"
  | "handed_over"
  | "lost";

export type JudgeFit = "strong" | "medium" | "weak" | "none";

export interface Pipeline {
  new: number;
  researched: number;
  qualified: number;
  contacted: number;
  replied: number;
  booked: number;
  proposal: number;
  customer: number;
  rejected: number;
  later: number;
  open_tasks: number;
}

export interface MetricsDay {
  day: string;
  found: number;
  researched: number;
  qualified: number;
  rejected: number;
  sent: number;
  delivered: number;
  bounced: number;
  replies: number;
  positive: number;
  unsubscribes: number;
  meetings: number;
  proposals: number;
  deals_won: number;
  revenue: number;
  by_country: Record<string, number>;
  by_source: Record<string, number>;
  by_service: Record<string, number>;
}

export interface TaskOption {
  key: string;
  label: string;
}

export interface Task {
  id: string;
  type: string;
  title: string;
  payload: unknown;
  options: TaskOption[];
  status: "open" | "done" | "dismissed" | "expired" | string;
  created_at: string;
  resolved_at?: string;
  resolution?: unknown;
}

export interface Event {
  id: string;
  type: string;
  company_id?: string;
  company_name?: string;
  actor?: string;
  summary: string;
  payload?: unknown;
  created_at: string;
}

export interface AgentRun {
  id: string;
  agent: string;
  started_at: string;
  finished_at?: string | null;
  status: "running" | "ok" | "error" | string;
  stats: unknown;
  error?: string | null;
}

export interface Settings {
  review_mode: boolean;
  paused: boolean;
  daily_send_limit: number;
  max_send_per_domain_per_day?: number;
  bounce_pause_threshold_pct?: number;
  proposal_approval_threshold_gbp?: number;
  recontact_after_days?: number;
  [key: string]: unknown;
}

export interface Overview {
  pipeline: Pipeline;
  today: MetricsDay;
  week: MetricsDay[];
  open_tasks: Task[];
  recent_events: Event[];
  runs: AgentRun[];
  settings: { review_mode: boolean; paused: boolean; daily_send_limit: number };
  sent_today: number;
}

export interface Company {
  id: string;
  name: string;
  domain: string;
  website: string;
  country: string;
  city: string;
  category: string;
  industry: string;
  source: string;
  signal: string;
  signal_strength: number;
  rating: number | null;
  review_count: number | null;
  employee_count: number | null;
  status: CompanyStatus | string;
  judge_score: number | null;
  judge_reason: string;
  judge_fit: JudgeFit | string | null;
  suggested_offer: string;
  pain_points: string[];
  language: string;
  created_at: string;
  updated_at: string;
  contact_count: number;
  last_message_at?: string;
}

export interface Contact {
  id: string;
  full_name: string;
  title: string;
  email: string;
  email_status: string;
  email_source: string;
  linkedin_url: string;
  phone: string;
  is_decision_maker: boolean;
  language: string;
  unsubscribed: boolean;
}

export interface SequenceStep {
  step: number;
  subject: string;
  body_text: string;
  send_after_days: number;
}

export interface Sequence {
  id: string;
  offer: string;
  language: string;
  language_mode: string;
  status: string;
  current_step: number;
  next_send_at: string | null;
  steps: SequenceStep[];
  hook_asset?: { type: string; summary: string; url?: string };
}

export interface Message {
  id: string;
  direction: "out" | "in";
  step?: number;
  from_email: string;
  to_email: string;
  subject: string;
  body_text: string;
  status: string;
  classification?: string;
  classification_conf?: number;
  language?: string;
  needs_human: boolean;
  ai_draft?: string;
  sent_at?: string;
  received_at?: string;
  created_at: string;
}

export interface InboxMessage extends Message {
  company_name: string;
  contact_name: string;
  company_id: string;
}

export interface Meeting {
  id: string;
  company_id: string;
  contact_id: string;
  start_at: string;
  end_at: string;
  timezone: string;
  join_url: string;
  attendee_name: string;
  attendee_email: string;
  status: string;
  brief?: string;
  outcome_note?: string;
  company_name?: string;
}

export interface Deal {
  id: string;
  company_id: string;
  company_name?: string;
  contact_name?: string;
  service: string;
  title: string;
  value: number;
  monthly: number;
  currency: string;
  advance_pct: number;
  advance_amount: number;
  discount_pct: number;
  stage: DealStage | string;
  proposal_pdf_path?: string;
  contract_pdf_path?: string;
  stripe_payment_link?: string;
  human_note?: string;
  sent_at?: string;
  signed_at?: string;
  paid_at?: string;
  loss_reason?: string | null;
  created_at: string;
  updated_at: string;
}

export interface LeadDetail {
  company: Company;
  contacts: Contact[];
  sequences: Sequence[];
  messages: Message[];
  meetings: Meeting[];
  deals: Deal[];
  events: Event[];
}

export interface SearchPlan {
  id: string;
  name: string;
  source: string;
  query: unknown;
  country: string;
  city: string;
  service: string;
  priority: number;
  enabled: boolean;
  cadence_hours: number;
  last_run_at: string | null;
  results_total: number;
  qualified_total: number;
  booked_total: number;
}

export type SearchPlanInput = Omit<SearchPlan, "id">;

export interface Paginated<T> {
  items: T[];
  total: number;
}

export interface LeadsQuery {
  status?: string;
  country?: string;
  source?: string;
  service?: string;
  q?: string;
  page?: number;
  page_size?: number;
}

export type LeadAction =
  | "approve"
  | "reject"
  | "later"
  | "requalify"
  | "stop_sequence"
  | "start_sequence";

export type DealAction = "approve" | "resend" | "mark_signed" | "mark_lost" | "mark_paid";

export type AgentName =
  | "strategist"
  | "scout"
  | "researcher"
  | "judge"
  | "writer"
  | "mailer"
  | "sdr"
  | "closer"
  | "manager";

export interface Health {
  ok: boolean;
  db: string;
  version: string;
}
