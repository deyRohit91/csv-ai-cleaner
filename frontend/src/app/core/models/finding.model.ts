import type { StepType } from './plan.model';

export type FindingSeverity = 'high' | 'medium' | 'low';

export interface FindingAction {
  type: StepType;
  params: Record<string, unknown>;
  reason: string;
}

export interface Finding {
  id: string;
  code: string;
  title: string;
  severity: FindingSeverity;
  description: string;
  column: string | null;
  affected_rows: number;
  affected_columns: string[];
  examples: string[];
  suggested_step: FindingAction | null;
  in_plan: boolean;
}

export interface FindingsResponse {
  total: number;
  findings: Finding[];
}
