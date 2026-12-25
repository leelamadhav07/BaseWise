export interface UserResponse {
  id: number;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface RegisterRequest {
  email: string;
  full_name: string;
  password: string;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: UserResponse;
}

export interface RefreshRequest {
  refresh_token: string;
}

export interface LogoutRequest {
  refresh_token: string;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

export interface DatabaseConnectionRequest {
  database_url?: string | null;
}

export interface DatabaseConnectionResponse {
  success: boolean;
  message: string;
}

export interface DatabaseStatusResponse {
  connected: boolean;
  message: string;
  host?: string | null;
  database?: string | null;
  provider?: "supabase" | "postgresql" | string | null;
  mode?: "oauth" | "direct" | string | null;
}

export interface SchemaColumn {
  name: string;
  type: string;
  nullable: boolean;
}

export interface SchemaForeignKey {
  column: string;
  references_table: string;
  references_column: string;
}

export interface SchemaTableInfo {
  columns: SchemaColumn[];
  primary_keys: string[];
  foreign_keys: SchemaForeignKey[];
}

export interface SchemaResponse {
  tables: Record<string, SchemaTableInfo>;
}

export interface QueryRequest {
  question: string;
  use_context?: boolean;
}

export interface ConfirmQueryRequest {
  confirmation_token: string;
}

export type RiskLevel = "low" | "medium" | "high" | "blocked";

export type ConfidenceLabel = "high" | "medium" | "low";

export interface ConfidenceTrace {
  p1: number;
  p2?: number | null;
  e: number;
  score: number;
  label: ConfidenceLabel;
  weights: Record<string, number>;
  route?: string | null;
  review_skipped: boolean;
  selected_tables: string[];
  repairs_used: number;
  veto_reasons: string[];
}

export type ChartType = "bar" | "line" | "scatter";

export interface ChartSpec {
  type: ChartType;
  x_key: string;
  y_keys: string[];
  title: string;
  truncated: boolean;
}

export interface QueryExecutionResult {
  columns: string[];
  rows: unknown[][];
  row_count: number;
  truncated: boolean;
  execution_time_ms?: number | null;
  rows_affected?: number | null;
}

export interface QueryResponse {
  question: string;
  sql?: string | null;
  safe: boolean;
  message: string;
  result?: QueryExecutionResult;
  answer?: string;
  schema?: SchemaResponse;
  risk_score?: number;
  risk_level?: RiskLevel | string;
  risk_reasons?: string[];
  requires_confirmation: boolean;
  confirmation_token?: string;
  estimated_rows_affected?: number;
  retries_used: number;
  llm_provider?: string;
  llm_model?: string;
  route?: string;
  selected_tables?: string[];
  confidence?: number;
  confidence_label?: ConfidenceLabel;
  confidence_trace?: ConfidenceTrace;
  chart_spec?: ChartSpec;
  status?: string;
  rows?: unknown[][];
  columns?: string[];
  identifier_corrections?: Array<{
    original: string;
    corrected: string;
    type: string;
  }>;
}

export type HistoryStatus =
  | "executed"
  | "confirmation_required"
  | "confirmed"
  | "blocked"
  | "error";

export interface HistoryEntrySummary {
  id: number;
  user_id?: number | null;
  question: string;
  sql?: string | null;
  safe: boolean;
  status: HistoryStatus | string;
  risk_score?: number | null;
  risk_level?: RiskLevel | string | null;
  row_count?: number | null;
  rows_affected?: number | null;
  execution_time_ms?: number | null;
  retries_used: number;
  answer?: string | null;
  message?: string | null;
  created_at: string;
}

export interface HistoryEntryDetail extends HistoryEntrySummary {
  result_preview?: QueryExecutionResult | null;
}

export interface HistoryListResponse {
  items: HistoryEntrySummary[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface DeleteHistoryResponse {
  deleted: boolean;
  id: number;
}

export type HistoryExportFormat = "csv" | "json";
