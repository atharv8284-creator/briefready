export type ReqStatus =
  | 'confirmed'
  | 'unclear'
  | 'missing'
  | 'excluded'
  | 'conflict'
  | 'assumption'
  | 'resolved'
  | 'not_applicable';

export interface SourceSpan {
  label: string;
  quote: string;
  start: number;
  end: number;
  req_id?: string;
}

export interface RequirementItem {
  id: string;
  concept: string;
  category: string;
  requirement: string;
  status: ReqStatus;
  source_quote: string | null;
  source_type?: string;
  verification_status?: string;
  start: number | null;
  end: number | null;
  source_spans?: SourceSpan[];
  explanation: string;
  priority: 'critical' | 'high' | 'medium' | 'low';
  question?: string | null;
  why_it_matters?: string | null;
  options?: string[];
  confirmed_by_user?: boolean;
  conflict_id?: string | null;
  resolved?: boolean;
  not_applicable?: boolean;
}

export interface ClarificationQuestion {
  id: string;
  target_id: string;
  target_type: 'conflict' | 'requirement' | 'missing' | 'assumption' | 'custom';
  concept: string;
  category: string;
  requirement: string;
  status: ReqStatus;
  priority: string;
  question: string;
  why_it_matters: string;
  options: string[];
}

export interface ConversationEntry {
  id: string;
  target_id: string;
  target_type: string;
  question: string;
  answer: string;
  answer_source: 'confirmed_by_client' | 'developer_suggestion' | 'still_undecided';
  timestamp: string;
}

export interface ReadinessBreakdownRow {
  key: string;
  label: string;
  weight: number;
  earned: number;
  percentage: number | null;
  resolved_count: number;
  total_count: number;
  applicable: boolean;
  unresolved_items: string[];
}

export interface ReadinessScore {
  score: number;
  band: string;
  band_key: string;
  has_critical_conflict: boolean;
  critical_conflict_count: number;
  conflict_warning: string | null;
  breakdown: ReadinessBreakdownRow[];
}

export interface ChecklistItem {
  id: string;
  req_id: string;
  task: string;
  category: string;
  checked: boolean;
  source_quote: string | null;
}

export interface BriefSection {
  key: string;
  number: number;
  title: string;
  content: string;
  is_tbc: boolean;
  edited: boolean;
}

export interface ProjectBrief {
  title: string;
  version: number;
  generated_at: string;
  document_status: string;
  document_status_key: 'approved' | 'conflict' | 'draft';
  client_approved: boolean;
  readiness_score: number;
  sections: BriefSection[];
}

export interface ScopeChangeItem {
  id: string;
  concept: string;
  category: string;
  title: string;
  classification:
    | 'new_requirement'
    | 'modified_requirement'
    | 'removed_requirement'
    | 'previously_excluded'
    | 'existing_requirement'
    | 'manual_review';
  classification_label: string;
  original_scope: string;
  proposed_change: string;
  source_quote: string;
  impacts: string[];
  action_status: string;
}

export interface ScopeCheck {
  id: string;
  new_message: string;
  headline: string;
  timestamp: string;
  engine_mode?: string;
  summary: Record<string, number>;
  changes: ScopeChangeItem[];
}

export interface AnalysisMeta {
  engine_mode: 'gemini_hybrid' | 'rule_based_fallback';
  model: string | null;
  fallback_active: boolean;
  fallback_reason: string | null;
  gemini_configured: boolean;
  validation_stats: {
    verified_quotes: number;
    flagged_unverified: number;
    python_overrides: number;
  };
}

export interface ClientReviewEntry {
  id: string;
  reviewer_name: string;
  decision: 'approve' | 'request_changes';
  comment: string;
  timestamp: string;
}

export interface ProjectState {
  original_message: string;
  project_type: { type: string; label: string };
  requirements: RequirementItem[];
  missing: RequirementItem[];
  conflicts: RequirementItem[];
  assumptions: RequirementItem[];
  unmatched_segments: { start: number; end: number; quote: string }[];
  questions: ClarificationQuestion[];
  client_questions_message: string;
  conversation: ConversationEntry[];
  readiness: ReadinessScore;
  checklist: ChecklistItem[];
  brief: ProjectBrief;
  scope_checks: ScopeCheck[];
  client_reviews: ClientReviewEntry[];
  analysis_meta: AnalysisMeta;
  version: number;
  client_approved: boolean;
  summary: {
    confirmed: number;
    missing: number;
    unclear: number;
    conflicts: number;
    excluded: number;
    assumptions: number;
    readiness_score: number;
  };
}

export interface SampleProject {
  id: string;
  title: string;
  badge: string;
  summary: string;
  message: string;
}
