export type RowSource = 'after' | 'raw';
export type RowFilter = 'all' | 'issues' | 'missing' | 'duplicates' | 'spaces';

export interface RowOut {
  n: number;
  cells: Record<string, unknown>;
  missing: string[];
  notes: string[];
}

export interface ColumnIssue {
  column: string;
  missing: number;
  missing_pct: number;
  spaced: number;
}

export interface RowsSummary {
  total_rows: number;
  rows_with_issues: number;
  rows_with_missing: number;
  missing_cells: number;
  duplicate_rows: number;
  rows_with_spaces: number;
  columns: ColumnIssue[];
}

export interface RowsPage {
  source: string;
  columns: string[];
  rows: RowOut[];
  total: number;
  offset: number;
  truncated: boolean;
  source_total_rows: number;
  summary: RowsSummary;
}