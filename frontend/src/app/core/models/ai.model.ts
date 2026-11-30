import type { CleaningPlan } from './plan.model';

export interface AiStatus {
  enabled: boolean;
  model: string;
  samples_enabled: boolean;
}

export interface AiPlanResult {
  plan: CleaningPlan;
  summary: string;
  warnings: string[];
}

export interface PlanVersionInfo {
  version: number;
  created_at: string;
  note: string;
  step_count: number;
}

export interface ChatMessageDto {
  id: number;
  role: string;
  content: string;
  plan_version: number | null;
  created_at: string;
  token_usage: ChatTokenUsage | null;
}

export interface ChatTokenUsage {
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cached: boolean;
  reasoning_tokens: number | null;
}

export interface ChatResponse {
  reply: string;
  changed: boolean;
  applied: string[];
  rejected: string[];
  plan: CleaningPlan;
  token_usage: ChatTokenUsage | null;
}