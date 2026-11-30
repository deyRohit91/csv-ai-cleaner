import type { DataPage, QualityScore } from './dataset.model';

export interface ChangeEntry {
  step_id: string;
  type: string;
  status: 'applied' | 'skipped' | 'disabled' | 'failed';
  rows_before: number;
  rows_after: number;
  cols_before: number;
  cols_after: number;
  cells_changed: number;
  note: string;
}

export interface RunResult {
  dataset_id: string;
  applied: boolean;
  sampled: boolean;
  plan_version: number;
  rows_before: number;
  rows_after: number;
  columns_before: number;
  columns_after: number;
  quality_before: QualityScore;
  quality_after: QualityScore;
  change_log: ChangeEntry[];
  rejected_count: number;
  silver_table_version: number | null;
  before: DataPage;
  after: DataPage;
}

export interface RunStatus {
  id: string;
  dataset_id: string;
  plan_version: number;
  status: 'queued' | 'running' | 'succeeded' | 'failed';
  result: RunResult | null;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  completed_at: string | null;
}