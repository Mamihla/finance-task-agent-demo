export interface ReferenceItem {
  marker: string;
  markers: string[];
  dom_id: string;
  company_name: string;
  document_title: string;
  announcement_date: string;
  page_text: string;
  preview_text: string;
  unit_id: string;
  anchor_content_preview?: string;
  expanded_preview?: string;
  expanded_unit_ids?: string[];
  snippet_source: string;
  snippet_is_fallback: boolean;
}

export interface FinancialTrendSourceRef {
  source_ref_id: string;
  company_name: string;
  metric_name: string;
  year: string;
  value_display: string;
  announcement_id: string;
  announcement_title: string;
  announcement_date: string;
  page_number: number;
  source_text: string;
  content_preview: string;
  evidence_unit_id: string;
}

export interface FinancialTrendPoint {
  year: string;
  value: number;
  value_display: string;
  unit: string;
  source_ref_id: string;
}

export interface FinancialTrendMetric {
  metric_name: string;
  label: string;
  unit: string;
  default_enabled: boolean;
  points: FinancialTrendPoint[];
  source_refs: FinancialTrendSourceRef[];
}

export interface FinancialTrendChartPayload {
  card_type: "financial_trend";
  title: string;
  subtitle: string;
  company_name: string;
  query: string;
  start_year: number;
  end_year: number;
  default_metric: string;
  metrics: FinancialTrendMetric[];
  source_refs: FinancialTrendSourceRef[];
}

export interface EventSourceRef {
  announcement_title: string;
  announcement_date: string;
  page_number: number;
  unit_id: string;
  content_preview: string;
}

export interface EventDetailItem {
  field_key: string;
  label: string;
  value: string;
  is_missing: boolean;
}

export interface EventCardItem {
  event_id: string;
  event_type: string;
  announcement_title: string;
  announcement_date: string;
  summary: string;
  risk_tips: string[];
  source_ref: EventSourceRef;
  detail_items: EventDetailItem[];
}

export interface EventCardListPayload {
  card_type: "event_card_list";
  title: string;
  subtitle: string;
  company_name: string;
  event_type: string;
  query: string;
  total_hits: number;
  display_count: number;
  cards: EventCardItem[];
}

export interface MarketStateDimension {
  dimension: string;
  status: string;
  summary: string;
  data_gap: string;
}

export interface MarketStateSummaryPayload {
  card_type: "market_state_summary";
  title: string;
  subtitle: string;
  company_name: string;
  analysis_date: string;
  overall_state: string;
  planner_observation: string;
  dimensions: MarketStateDimension[];
  consistency_note: string;
  key_risks: string[];
  missing_data: string[];
  mcp_enhanced?: boolean;
  enhancement_source?: string;
  latest_trading_date?: string;
  analysis_timeframe?: string;
  mcp_analysis_summary?: string;
}

export interface TechnicalChartCandlePoint {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
}

export interface TechnicalChartMovingAveragePoint {
  date: string;
  ma20: number;
  ma60: number;
}

export interface TechnicalChartVolumePoint {
  date: string;
  volume: number;
  turnover: number;
}

export interface TechnicalChartIndicatorPoint {
  date: string;
  macd_dif: number;
  macd_dea: number;
  macd_hist: number;
  rsi14: number;
}

export interface TechnicalChartLatestSnapshot {
  close?: number;
  change_pct?: number;
  ma20?: number;
  ma60?: number;
  volume?: number;
  turnover?: number;
  macd_hist?: number;
  rsi14?: number;
}

export interface TechnicalChartPayload {
  card_type: "technical_market_chart";
  title: string;
  subtitle: string;
  company_name: string;
  window_start: string;
  window_end: string;
  candles: TechnicalChartCandlePoint[];
  moving_averages: TechnicalChartMovingAveragePoint[];
  volume_series: TechnicalChartVolumePoint[];
  indicator_series: TechnicalChartIndicatorPoint[];
  latest_snapshot: TechnicalChartLatestSnapshot;
}

export type ProfessionalResearchSignalDirection = "positive" | "neutral" | "negative" | "mixed";

export type ProfessionalResearchSignalLabel = "偏多" | "中性" | "偏空" | "分化";

export type ProfessionalResearchComparisonBasis = "yoy" | "qoq" | "vs_peer" | "vs_expectation" | "absolute";

export type ProfessionalResearchAnalystKey =
  | "fundamental"
  | "valuation_peer"
  | "expectation_event"
  | "trading";

export type ProfessionalResearchConflictSeverity = "low" | "medium" | "high";

export type ProfessionalResearchAdjudicationStatus = "resolved" | "partially_resolved" | "escalated";

export interface ProfessionalResearchKeyNumberComparison {
  basis: ProfessionalResearchComparisonBasis;
  value: number;
  value_display: string;
  direction: ProfessionalResearchSignalDirection;
}

export interface ProfessionalResearchKeyNumberItem {
  metric_key: string;
  label: string;
  value: number;
  unit: string;
  value_display: string;
  period: string;
  comparison: ProfessionalResearchKeyNumberComparison;
  description?: string;
  takeaway: string;
  source_analyst_roles: string[];
}

export interface ProfessionalResearchChiefCardPayload {
  card_type: "professional_research_chief_card";
  title: string;
  company_name: string;
  stock_code?: string;
  signal_direction: ProfessionalResearchSignalDirection;
  signal_label: ProfessionalResearchSignalLabel;
  report_title?: string;
  executive_bullets?: string[];
  core_debate?: string;
  summary: string;
  key_numbers_strip: ProfessionalResearchKeyNumberItem[];
}

export interface ProfessionalResearchChiefSection {
  section_key: string;
  display_order: number;
  title: string;
  body: string;
  source_analyst_roles: string[];
  related_conflict_ids: string[];
  evidence_items?: ProfessionalResearchSectionEvidenceItem[];
}

export interface ProfessionalResearchSectionEvidenceItem {
  evidence_id: string;
  text: string;
  source: string;
  analyst_role?: string;
  conflict_id?: string;
}

export interface ProfessionalResearchChiefReportPayload {
  card_type: "professional_research_chief_report";
  title: string;
  report_title?: string;
  executive_bullets?: string[];
  core_debate?: string;
  sections: ProfessionalResearchChiefSection[];
  report_text?: string;
  report_markdown?: string;
  source_report_markdown?: string;
}

export interface ProfessionalResearchAnalystCardPayload {
  card_type: "professional_research_analyst_card";
  analyst_key: ProfessionalResearchAnalystKey;
  display_order: number;
  analyst_role: string;
  headline: string;
  title: string;
  core_profile_sentence?: string;
  thesis: string;
  body_paragraphs: string[];
  evidence_items: string[];
  risk_notes: string[];
  chief_analyst_memo: string;
}

export interface ProfessionalResearchConflictAdjudicationSummaryItem {
  conflict_id: string;
  severity: ProfessionalResearchConflictSeverity;
  adjudication_status: ProfessionalResearchAdjudicationStatus;
  decision: string;
  impacted_analyst_roles: string[];
  impacted_section_keys: string[];
  parties?: ProfessionalResearchConflictParty[];
  resolution?: ProfessionalResearchConflictResolution;
  impacted_sections?: ProfessionalResearchImpactedSection[];
}

export interface ProfessionalResearchConflictParty {
  role: string;
  dimension: string;
  signal: string;
  evidence_items: string[];
}

export interface ProfessionalResearchConflictResolution {
  decision_type: string;
  decision: string;
  evidence_basis: string[];
  judgment: string;
  conclusion: string;
  confidence_boundary: string;
  report_structure?: {
    winner_content?: string;
    loser_content?: string;
    level?: string;
  };
}

export interface ProfessionalResearchImpactedSection {
  section_key: string;
  title: string;
}

export interface ProfessionalResearchConflictSummaryPayload {
  card_type: "professional_research_conflict_summary";
  title: string;
  items: ProfessionalResearchConflictAdjudicationSummaryItem[];
}

export interface ProfessionalResearchRenderPayload {
  analyst_cards: ProfessionalResearchAnalystCardPayload[];
  chief_report_card: ProfessionalResearchChiefCardPayload;
  chief_report_block: ProfessionalResearchChiefReportPayload;
  conflict_adjudication_summary: ProfessionalResearchConflictAdjudicationSummaryItem[];
  cards: Array<Record<string, unknown>>;
  display_blocks: Array<Record<string, unknown>>;
}

export type AnswerBlockType =
  | "heading"
  | "paragraph"
  | "list_item"
  | "table"
  | "thematic_break"
  | "chart"
  | "event_cards"
  | "market_state"
  | "technical_chart"
  | "professional_research_chief_card"
  | "professional_research_chief_report"
  | "professional_research_analyst_card"
  | "professional_research_conflict_summary";

export interface AnswerBlock {
  block_index: number;
  text: string;
  markdown: string;
  block_type: AnswerBlockType;
  group_index: number | null;
  markers: string[];
  button_label: string;
  reference_count: number;
  reference_items: ReferenceItem[];
  tool_names: string[];
  key_facts: string[];
  is_heading: boolean;
  chart_payload?: FinancialTrendChartPayload | null;
  event_cards_payload?: EventCardListPayload | null;
  market_state_payload?: MarketStateSummaryPayload | null;
  technical_chart_payload?: TechnicalChartPayload | null;
  professional_research_chief_card_payload?: ProfessionalResearchChiefCardPayload | null;
  professional_research_chief_report_payload?: ProfessionalResearchChiefReportPayload | null;
  professional_research_analyst_card_payload?: ProfessionalResearchAnalystCardPayload | null;
  professional_research_conflict_summary_payload?: ProfessionalResearchConflictSummaryPayload | null;
}

export interface PreviewBlock {
  block_index: number;
  text: string;
  markdown: string;
  block_type: AnswerBlockType;
  is_heading: boolean;
}

export interface TraceSummary {
  summary_text: string;
  rows: string[];
  tool_count: number;
  failure_details?: FailureDetails | null;
}

export interface FailureDetails {
  provider: string;
  stage: string;
  model: string;
  timeout_seconds: number;
  error_kind: string;
  error_text: string;
  retry_count: number;
  latency_seconds: number;
}

export interface TraceStep extends Partial<FailureDetails> {
  step?: number;
  type?: string;
  tool_name?: string;
  observation?: string;
  final_answer?: string;
  degraded_answer?: boolean;
  partial_success?: boolean;
  failed_tool_count?: number;
  evidence?: Record<string, unknown>;
  latency_breakdown?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface MessageMetadata {
  answer_body?: string;
  citations: Array<Record<string, unknown>>;
  evidence_groups: Array<Record<string, unknown>>;
  trace: TraceStep[];
  tool_count: number;
  parse_error_count: number;
  memory_message_count: number;
  final_answer?: string | null;
  degraded_answer?: boolean;
  partial_success?: boolean;
  failed_tool_count?: number;
  error_kind?: string;
  retry_count?: number;
  failure_details?: FailureDetails | null;
}

export interface ChatMessage {
  message_id: number;
  role: "user" | "assistant";
  content: string;
  metadata?: MessageMetadata;
  answer_blocks?: AnswerBlock[];
  reference_items?: ReferenceItem[];
  trace_summary?: TraceSummary;
  error_text?: string | null;
}

export interface MetaResponse {
  page_title: string;
  demo_notice: string;
  chat_input_placeholder?: string;
  supported_companies: string[];
  supported_types: string[];
  known_limits: string[];
  demo_questions: string[];
}

export interface SessionResponse {
  session_id: string;
  messages: ChatMessage[];
  active_job_id: string | null;
}

export interface SubmitMessageResponse {
  session_id: string;
  job_id: string;
  user_message_id: number;
  assistant_message_id: number;
  user_message: ChatMessage;
}

export type StreamPhase = "queued" | "thinking" | "tool_call" | "answering" | "succeeded" | "failed";

export interface JobStatusResponse {
  job_id: string;
  session_id: string;
  assistant_message_id: number;
  status: "queued" | "running" | "succeeded" | "failed";
  error_text: string | null;
  elapsed_seconds: number;
  current_phase: string;
  trace_summary_rows: string[];
  trace_summary: TraceSummary;
  assistant_message: ChatMessage | null;
  stream_phase: StreamPhase;
  partial_answer_text: string;
  preview_blocks: PreviewBlock[];
  streaming: boolean;
}

export interface SelectedReference {
  messageId: number;
  block: AnswerBlock;
}

export interface StreamingAssistantDraft {
  messageId: number;
  content: string;
  previewBlocks: PreviewBlock[];
  streamPhase: StreamPhase;
  started: boolean;
  currentPhase: string;
  elapsedSeconds: number;
  traceSummary: TraceSummary;
  errorText: string | null;
}

export interface JobStatusEventPayload extends JobStatusResponse {}

export interface AnswerStartEventPayload {
  job_id: string;
  session_id: string;
  assistant_message_id: number;
}

export interface AnswerDeltaEventPayload {
  job_id: string;
  session_id: string;
  assistant_message_id: number;
  delta: string;
  full_text: string;
}

export interface AnswerCompleteEventPayload {
  job_id: string;
  session_id: string;
  assistant_message: ChatMessage | null;
}

export interface JobErrorEventPayload {
  job_id: string;
  session_id: string;
  error_text: string;
  assistant_message?: ChatMessage | null;
}

export interface TimelineEvidence {
  unit_id: string;
  page_number: number;
  quote_text: string;
}

export interface TimelineItem {
  announcement_id: string;
  announcement_title: string;
  announcement_date: string;
  announcement_type: string;
  event_type: string | null;
  type_label: string;
  summary: string;
  detail_text: string;
  evidence: TimelineEvidence | null;
}

export interface CompanyTimelineResponse {
  company_name: string;
  data_available: boolean;
  empty_reason: "no_runtime_data" | "no_company_announcements" | null;
  items: TimelineItem[];
}
