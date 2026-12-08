export interface ApiErrorEnvelope {
  success: false;
  error: {
    code: string;
    message: string;
    details?: unknown;
  };
  request_id: string;
  timestamp: string;
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: 'bearer';
  expires_in: number;
}

export interface OrganizationSummary {
  id: number;
  name: string;
  slug: string;
  is_active: boolean;
}

export interface OrganizationResponse {
  id: number;
  name: string;
  slug: string;
  gstin: string | null;
  email: string | null;
  phone: string | null;
  address: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface UserResponse {
  id: number;
  email: string;
  full_name: string;
  role_name: string;
  role_display_name: string;
  permissions: string[];
  organization_id: number | null;
  organization: OrganizationSummary | null;
  is_active: boolean;
  is_verified: boolean;
  last_login_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AuthResponse {
  user: UserResponse;
  tokens: TokenPair;
}

export interface ComponentCheck {
  status: 'ok' | 'not_configured' | 'error';
  detail: string;
}

export interface DetailedHealthResponse {
  status: 'ok' | 'degraded';
  app_name: string;
  version: string;
  environment: string;
  timestamp: string;
  checks: Record<string, ComponentCheck>;
}

export interface VendorResponse {
  id: number;
  organization_id: number;
  name: string;
  normalized_name: string;
  gstin: string | null;
  pan: string | null;
  email: string | null;
  phone: string | null;
  address: string | null;
  erp_vendor_code: string | null;
  is_verified: boolean;
  risk_tier: 'low' | 'medium' | 'high';
  created_at: string;
  updated_at: string;
}

export interface InvoiceDocumentResponse {
  id: number;
  invoice_id: number;
  original_filename: string;
  stored_filename: string;
  mime_type: string;
  file_extension: string;
  file_size_bytes: number;
  file_sha256: string;
  document_type: string;
  page_count: number | null;
  upload_status: string;
  failure_reason: string | null;
  email_message_id: string | null;
  email_sender: string | null;
  created_at: string;
}

export interface InvoiceItemResponse {
  id: number;
  line_number: number;
  description: string;
  hsn_sac_code: string | null;
  quantity: string;
  unit_price: string;
  tax_percentage: string;
  cgst_amount: string;
  sgst_amount: string;
  igst_amount: string;
  line_total: string;
}

export interface InvoiceListItem {
  id: number;
  organization_id: number;
  vendor_id: number | null;
  invoice_number: string | null;
  purchase_order_number: string | null;
  invoice_date: string | null;
  due_date: string | null;
  currency: string;
  subtotal_amount: string;
  total_tax_amount: string;
  total_amount: string;
  source_channel: string;
  status: string;
  current_stage: string;
  overall_confidence: number | null;
  requires_manual_review: boolean;
  created_at: string;
  updated_at: string;
}

export interface InvoiceDetailResponse extends InvoiceListItem {
  uploaded_by_user_id: number | null;
  cgst_amount: string;
  sgst_amount: string;
  igst_amount: string;
  payment_terms: string | null;
  processing_error: string | null;
  processed_at: string | null;
  approved_at: string | null;
  documents: InvoiceDocumentResponse[];
  items: InvoiceItemResponse[];
}

export interface InvoiceUploadResponse {
  invoice: InvoiceListItem;
  document: InvoiceDocumentResponse;
  message: string;
}

export interface BulkUploadResponse {
  total_files: number;
  uploaded_count: number;
  failed_count: number;
  uploaded: InvoiceUploadResponse[];
  failed: { filename: string; error_code: string; reason: string }[];
}

export interface UploadHistoryItem {
  event_type: 'stored' | 'failed';
  filename: string;
  invoice_id: number | null;
  document_id: number | null;
  file_sha256: string | null;
  file_size_bytes: number | null;
  source_channel: string | null;
  failure_reason: string | null;
  uploaded_by_user_id: number | null;
  timestamp: string;
}

export interface ExtractionResponse {
  id: number;
  invoice_id: number;
  document_id: number | null;
  extraction_method: string;
  confidence_score: number;
  field_confidences: Record<string, number> | null;
  missing_fields: string[];
  structured_payload: Record<string, unknown>;
  vendor_name: string | null;
  vendor_address: string | null;
  vendor_gstin: string | null;
  buyer_name: string | null;
  buyer_address: string | null;
  buyer_gstin: string | null;
  raw_text_preview: string | null;
  created_at: string;
}

export interface ProcessingStatusResponse {
  invoice_id: number;
  status: string;
  current_stage: string;
  overall_confidence: number | null;
  requires_manual_review: boolean;
  processing_error: string | null;
  processed_at: string | null;
  extraction_available: boolean;
  validation_available: boolean;
  duplicate_check_available: boolean;
  anomaly_check_available: boolean;
}

export interface ValidationIssue {
  code: string;
  field: string;
  message: string;
}

export interface ValidationResponse {
  id: number | null;
  invoice_id: number;
  validation_status: 'passed' | 'passed_with_warnings' | 'failed';
  errors: ValidationIssue[];
  warnings: ValidationIssue[];
  checks_executed: string[];
  confidence_score: number;
  requires_manual_review: boolean;
  created_at: string | null;
}

export interface DuplicateCheckResponse {
  id: number | null;
  invoice_id: number;
  matched_invoice_id: number | null;
  status: 'no_duplicate' | 'possible_duplicate' | 'confirmed_duplicate' | 'manual_investigation';
  summary_label: string;
  duplicate_probability: number;
  hash_matched: boolean;
  match_reasons: string[];
  resolved_by_user_id: number | null;
  resolution_notes: string | null;
  created_at: string | null;
}

export interface AnomalyFlag {
  code: string;
  severity: 'low' | 'medium' | 'high';
  description: string;
}

export interface AnomalyResultResponse {
  id: number | null;
  invoice_id: number;
  risk_score: number;
  risk_level: 'low' | 'medium' | 'high' | 'critical';
  requires_manual_review: boolean;
  flags: AnomalyFlag[];
  explanation: string | null;
  created_at: string | null;
}

export interface AgentExecutionResponse {
  id: number;
  invoice_id: number | null;
  agent_name: string;
  execution_status: string;
  model_used: string | null;
  used_fallback: boolean;
  attempt_count: number;
  duration_ms: number | null;
  error_message: string | null;
  output_payload: Record<string, unknown> | null;
  created_at: string;
}

export interface PipelineRunResponse {
  invoice_id: number;
  final_invoice_status: string;
  requires_manual_review: boolean;
  classification: {
    invoice_type: string;
    document_format: string;
    expense_category: string;
    identified_vendor_name: string | null;
    identified_vendor_gstin: string | null;
    confidence: number;
  };
  validation: ValidationResponse;
  duplicate: DuplicateCheckResponse;
  anomaly: AnomalyResultResponse;
  approval_routing: {
    recommended_action: string;
    required_role: string;
    priority: string;
    assigned_reviewer_id: number | null;
    routing_reason: string;
    auto_approval_permitted: boolean;
  };
  agent_executions: AgentExecutionResponse[];
}

export interface ApprovalHistoryItem {
  id: number;
  workflow_id: number;
  invoice_id: number;
  actor_user_id: number | null;
  action: string;
  previous_status: string | null;
  new_status: string;
  comment: string | null;
  created_at: string;
}

export interface ApprovalWorkflowResponse {
  id: number;
  invoice_id: number;
  organization_id: number;
  assigned_reviewer_id: number | null;
  status: string;
  required_role: string | null;
  priority: string;
  auto_routed_reason: string | null;
  due_at: string | null;
  decided_at: string | null;
  created_at: string;
  updated_at: string;
  history_entries: ApprovalHistoryItem[];
}

export interface PendingApprovalItem {
  workflow_id: number;
  invoice_id: number;
  invoice_number: string | null;
  total_amount: string;
  currency: string;
  invoice_status: string;
  workflow_status: string;
  priority: string;
  assigned_reviewer_id: number | null;
  required_role: string | null;
  auto_routed_reason: string | null;
  created_at: string;
}

export interface NotificationResponse {
  id: number;
  invoice_id: number | null;
  notification_type: string;
  title: string;
  message: string;
  channel: string;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
}

export interface ERPIntegrationResponse {
  id: number;
  organization_id: number;
  name: string;
  adapter_type: string;
  base_url: string | null;
  auth_type: string;
  is_active: boolean;
  last_tested_at: string | null;
  created_at: string;
}

export interface ERPSyncLogResponse {
  id: number;
  invoice_id: number;
  integration_id: number | null;
  sync_status: string;
  external_reference_id: string | null;
  mapped_payload: Record<string, unknown> | null;
  response_payload: Record<string, unknown> | null;
  error_message: string | null;
  retry_count: number;
  synced_at: string | null;
  created_at: string;
}

export interface ERPSyncStatusSummaryResponse {
  invoice_id: number;
  invoice_status: string;
  latest_sync: ERPSyncLogResponse | null;
  attempts: ERPSyncLogResponse[];
}

export interface AnalyticsOverviewResponse {
  organization_id: number;
  total_invoices: number;
  total_amount: string;
  approved_amount: string;
  status_breakdown: Record<string, number>;
  pending_review_count: number;
  approved_count: number;
  rejected_count: number;
  erp_synced_count: number;
  duplicate_flagged_count: number;
  high_risk_anomaly_count: number;
  average_extraction_confidence: number | null;
}

export interface InvoiceBreakdownResponse {
  organization_id: number;
  by_source_channel: Record<string, number>;
  by_currency: Record<string, number>;
  top_vendors: {
    vendor_id: number | null;
    vendor_name: string;
    invoice_count: number;
    total_spend: string;
  }[];
  daily_upload_counts: Record<string, number>;
}

export interface ProcessingPerformanceResponse {
  organization_id: number;
  total_validation_runs: number;
  validation_passed_count: number;
  validation_warning_count: number;
  validation_failed_count: number;
  top_validation_errors: { code: string; count: number }[];
  top_missing_fields: { code: string; count: number }[];
  agent_performance: {
    agent_name: string;
    runs: number;
    fallback_runs: number;
    avg_duration_ms: number | null;
  }[];
  erp_sync_succeeded: number;
  erp_sync_failed: number;
  avg_seconds_to_processed: number | null;
  avg_seconds_to_approved: number | null;
  avg_seconds_to_erp_sync: number | null;
  exception_breakdown: Record<string, number>;
  bottlenecks: string[];
}

export interface AuditLogResponse {
  id: number;
  organization_id: number | null;
  user_id: number | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  ip_address: string | null;
  request_id: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface AdminRoleSummary {
  id: number;
  name: string;
  display_name: string;
  description: string | null;
  permissions: string[];
}

export interface AdminPlatformOverviewResponse {
  total_organizations: number;
  active_organizations: number;
  total_users: number;
  active_users: number;
  total_invoices: number;
  total_erp_synced_invoices: number;
}

export interface EnqueueJobResponse {
  task_id: string;
  invoice_id: number;
  status: string;
  backend_mode: string;
  message: string;
}

export interface BulkEnqueueResponse {
  total_requested: number;
  queued_count: number;
  jobs: EnqueueJobResponse[];
}

export interface JobStatusResponse {
  task_id: string;
  invoice_id: number | null;
  task_name: string;
  backend_mode: string;
  status: string;
  result: Record<string, unknown> | null;
  error: string | null;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
