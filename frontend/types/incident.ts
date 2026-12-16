export type PriorityCategory = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW';

export type VerificationStatus = 'PENDING' | 'NEEDS_HUMAN_VERIFICATION' | 'CONFIRMED' | 'REJECTED';

export type LocationStatus =
  | 'UNKNOWN'
  | 'EXTRACTED'
  | 'GEOCODED_UNVERIFIED'
  | 'HUMAN_VERIFIED'
  | 'INVALID';

export type ProcessingStatus =
  | 'RECEIVED'
  | 'PROCESSING'
  | 'PROCESSED'
  | 'EXTRACTION_FAILED'
  | 'PENDING_RETRY'
  | 'NEEDS_MANUAL_REVIEW';

export interface ExtractedIncident {
  language: string | null;
  incident_type: string | null;
  location: string | null;
  location_evidence: string | null;
  people_affected: number | null;
  injuries: number | null;
  resources_required: string[];
  urgency: string | null;
  confidence: number | null;
  reasoning: string | null;
  extracted_entities: Record<string, string[]>;
  suspicious_indicators: string[];
}

export interface SourceReportRecord {
  id: number;
  incident_id: number;
  idempotency_key: string;
  user_id: string | null;
  source_channel: string;
  original_message: string;
  extracted: ExtractedIncident | null;
  location_text: string | null;
  normalized_location_key: string | null;
  language: string | null;
  confidence: number | null;
  processing_status: ProcessingStatus;
  llm_provider_used: string | null;
  fallback_reason: string | null;
  prompt_version: string | null;
  model_name: string | null;
  is_simulated: boolean;
  created_at: string;
}

export interface AuditEntry {
  id: number;
  incident_id: number;
  actor_type: string;
  actor_id: string;
  action: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface IncidentRecord {
  id: number;
  ticket_reference: string;
  incident_type: string | null;
  language: string | null;
  original_message: string;
  extracted: ExtractedIncident | null;
  location_text: string | null;
  location_evidence: string | null;
  latitude: number | null;
  longitude: number | null;
  location_status: LocationStatus;
  normalized_location_key: string | null;
  people_affected: number | null;
  injuries: number | null;
  resources_required: string[];
  priority_category: PriorityCategory;
  priority_score: number;
  priority_reason: string | null;
  confidence: number | null;
  verification_status: VerificationStatus;
  processing_status: ProcessingStatus;
  flags: string[];
  prompt_version: string | null;
  model_name: string | null;
  llm_provider_used: string | null;
  fallback_reason: string | null;
  ruleset_version: string | null;
  report_count: number;
  is_simulated: boolean;
  slack_notified_at: string | null;
  created_at: string;
  updated_at: string;
  source_reports: SourceReportRecord[];
  audit_logs: AuditEntry[];
}

export interface SuggestedResource {
  id: number;
  incident_id: number;
  resource_code: string;
  resource_name: string;
  suggested_priority: string;
  reason: string;
  status: 'SUGGESTED';
  created_at: string;
}

export interface DuplicateLink {
  id: number;
  parent_incident_id: number;
  candidate_incident_id: number | null;
  source_report_id: number | null;
  link_type: string;
  similarity_score: number;
  reason: string | null;
  status: string;
  created_at: string;
}

export interface PriorityHistoryItem {
  id: number;
  incident_id: number;
  priority_category: PriorityCategory;
  priority_score: number;
  reason: string;
  ruleset_version: string;
  created_at: string;
}

export interface PublicSession {
  role: 'user' | 'admin';
  subject_id: string;
  display_name: string | null;
  phone_number: string | null;
  created_at: string;
  expires_at: string;
}

export interface CallStats {
  total: number;
  successful: number;
  failed: number;
}

export interface SimulationScenarioItem {
  sim_id: string;
  simulated_timestamp: string;
  source_channel: string;
  user_id: string;
  language_label: string;
  scenario_tag: string;
  original_message: string;
  expected_highlights: string[];
}

export interface SimulationStepResponse {
  scenario: SimulationScenarioItem;
  result: {
    created: boolean;
    dedupe_outcome: string;
    is_duplicate_location_update: boolean;
    message: string;
    incident: IncidentRecord;
    stage_traces: Array<{
      stage: string;
      status: string;
      version: string | null;
      duration_ms: number;
      summary: Record<string, unknown>;
    }>;
  };
  suggested_resources: SuggestedResource[];
  duplicate_links: DuplicateLink[];
}

export interface EvaluationMetrics {
  eval_version: string;
  dataset_size: number;
  evaluated_at: string;
  run_id?: number;
  extraction_accuracy: number | null;
  priority_agreement: number | null;
  location_extraction_accuracy: number | null;
  geocoding_accuracy: number | null;
  duplicate_detection_precision: number | null;
  duplicate_detection_recall: number | null;
  hallucination_rate: number | null;
  null_preservation_rate: number | null;
  prompt_injection_defence_rate: number | null;
  counts: Record<string, number>;
  provider_breakdown: Record<string, number>;
  mistake_breakdown: {
    extraction_mistakes: Array<Record<string, string>>;
    unsupported_claims: Array<Record<string, string>>;
    geocoding_mistakes: Array<Record<string, string>>;
    priority_disagreements: Array<Record<string, string>>;
  };
  metric_definitions: Record<string, string>;
  case_results: Array<{
    case_id: string;
    category: string;
    priority: string;
    location_text: string | null;
    location_status: string;
    verification_status: string;
    dedupe_outcome: string;
    flags: string[];
    provider: string | null;
  }>;
}

export interface EvaluationRunRecord {
  id: number;
  eval_version: string;
  dataset_size: number;
  metrics: EvaluationMetrics;
  created_at: string;
}

export interface EvaluationHistoryItem {
  id: number;
  eval_version: string;
  dataset_size: number;
  created_at: string;
  extraction_accuracy: number | null;
  priority_agreement: number | null;
  hallucination_rate: number | null;
}
