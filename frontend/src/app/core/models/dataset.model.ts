import type { StepType } from './plan.model';

export interface ColumnProfile {
  name: string;
  inferred_type: string;
  type_confidence: number;
  null_count: number;
  null_pct: number;
  unique_count: number;
  sample_values: string[];
}

export interface DatasetProfile {
  rows: number;
  columns: number;
  duplicate_rows: number;
  duplicate_columns: string[][];
  column_profiles: ColumnProfile[];
}

export interface QualityScore {
  score: number;
  completeness: number;
  uniqueness: number;
  validity: number;
  consistency: number;
  usability: number;
}

export interface AssessmentIssue {
  code: string;
  severity: 'minor' | 'major';
  title: string;
  description: string;
  affected_rows: number;
  affected_columns: string[];
  convertible_rows: number | null;
  unconvertible_rows: number | null;
  unconvertible_examples: string[];
}

export interface DatasetAssessment {
  verdict: 'clean' | 'minor' | 'needs_cleaning';
  summary: string;
  issues: AssessmentIssue[];
}

export interface DatasetOut {
  id: string;
  filename: string;
  encoding: string;
  delimiter: string;
  row_count: number;
  col_count: number;
  status: string;
  quality_before: QualityScore | null;
  quality_after: QualityScore | null;
  assessment: DatasetAssessment | null;
  row_count_clean: number | null;
  col_count_clean: number | null;
  bronze_table_version: number | null;
  silver_table_version: number | null;
  created_at: string;
  updated_at: string;
}

export interface DatasetDetail extends DatasetOut {
  profile: DatasetProfile;
}

export interface DataPage {
  columns: string[];
  rows: Record<string, unknown>[];
  total_rows: number;
  source: string;
}

export interface DataInspectionResult {
  output: string;
  truncated: boolean;
}

export interface ManualEditStep {
  type: StepType;
  params: Record<string, unknown>;
  reason: string;
}

export interface ManualEditResponse {
  steps: ManualEditStep[];
}