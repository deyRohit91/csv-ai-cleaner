import type { StepType } from './plan.model';

export interface ColumnSuggestion {
  key: string;
  type: StepType;
  params: Record<string, unknown>;
  reason: string;
  new_columns: string[];
}

export interface ColumnSuggestions {
  summary: string;
  suggestions: ColumnSuggestion[];
  warnings: string[];
}

export interface AppendStep {
  type: StepType;
  params: Record<string, unknown>;
  reason?: string | null;
}