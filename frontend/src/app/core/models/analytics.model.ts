export type GoldAggregation = 'count' | 'count_distinct' | 'sum' | 'avg';

export interface GoldBuildResult {
  dataset_id: string;
  generation: number;
  source_silver_version: number;
  row_count: number;
  column_count: number;
  columns: string[];
  built_at: string;
  stale: boolean;
}

export interface GoldAggregateRequest {
  group_by: string | null;
  column: string | null;
  aggregation: GoldAggregation;
  limit: number;
}

export interface GoldAggregateResult {
  dataset_id: string;
  generation: number;
  source_silver_version: number;
  group_by: string | null;
  column: string | null;
  aggregation: GoldAggregation;
  rows: Array<Record<string, string | number | null>>;
}
