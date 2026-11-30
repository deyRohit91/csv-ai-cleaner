export type StepType =
  | 'snake_case_headers'
  | 'rename_column'
  | 'drop_column'
  | 'normalize_nulls'
  | 'trim_whitespace'
  | 'drop_blank_rows'
  | 'drop_blank_columns'
  | 'drop_duplicate_columns'
  | 'drop_duplicate_rows'
  | 'fill_nulls'
  | 'change_case'
  | 'cast_type'
  | 'drop_rows_where'
  | 'replace_values'
  | 'decode_escaped_text'
  | 'sort_rows'
  | 'validate_rows'
  | 'text_stats'
  | 'sentiment'
  | 'keywords'
  | 'count_items'
  | 'split_column'
  | 'date_parts'
  | 'extract_part'
  | 'bin_numeric'
  | 'combine_columns'
  | 'calc_column'
  | 'map_values';

export const STEP_TYPES: StepType[] = [
  'snake_case_headers',
  'rename_column',
  'drop_column',
  'normalize_nulls',
  'trim_whitespace',
  'drop_blank_rows',
  'drop_blank_columns',
  'drop_duplicate_columns',
  'drop_duplicate_rows',
  'fill_nulls',
  'change_case',
  'cast_type',
  'drop_rows_where',
  'replace_values',
  'decode_escaped_text',
  'sort_rows',
  'validate_rows',
  'text_stats',
  'sentiment',
  'keywords',
  'count_items',
  'split_column',
  'date_parts',
  'extract_part',
  'bin_numeric',
  'combine_columns',
  'calc_column',
  'map_values',
];

export const PARAM_HINTS: Record<StepType, string> = {
  snake_case_headers: '{}',
  rename_column: '{"from": "old_name", "to": "new_name"}',
  drop_column: '{"column": "column_name"}',
  normalize_nulls: '{}',
  trim_whitespace: '{}',
  drop_blank_rows: '{}',
  drop_blank_columns: '{}',
  drop_duplicate_columns: '{}',
  drop_duplicate_rows: '{}',
  fill_nulls: '{"column": "amount_rs", "strategy": "median"}',
  change_case: '{"column": "city", "mode": "title"}',
  cast_type: '{"column": "amount_rs", "to": "float", "decimal_separator": ",", "thousands_separator": "."}',
  drop_rows_where: '{"column": "city", "op": "is_missing"}',
  replace_values: '{"column": "city", "find": "Bombay", "replace_with": "Mumbai", "match": "exact"}',
  decode_escaped_text: '{"column": "citation"}',
  sort_rows: '{"columns": ["receivers_user_id", "nominator_user_id"], "numeric": true}',
  validate_rows: '{"rules": [{"column": "email", "kind": "email"}]}',
  text_stats: '{"column": "Citation", "metrics": ["word_count", "char_count"]}',
  sentiment: '{"column": "Citation"}',
  keywords: '{"column": "Citation", "top_n": 3}',
  count_items: '{"column": "HashTags"}',
  split_column: '{"column": "cust_nm", "into": ["first_name", "last_name"], "strip_chars": ", ", "ignore_empty": true, "replace_existing": true}',
  date_parts: '{"column": "order_date", "parts": ["year", "month_name", "weekday"]}',
  extract_part: '{"column": "email_id", "kind": "email_domain"}',
  bin_numeric: '{"column": "amount_rs", "edges": [0, 1000, 3000, 10000], "labels": ["low", "mid", "high"]}',
  combine_columns: '{"columns": ["first_name", "last_name"], "separator": " ", "output": "full_name"}',
  calc_column: '{"left": "amount_rs", "op": "multiply", "right_value": 1.18, "output": "amount_with_tax"}',
  map_values: '{"column": "city", "mapping": {"Mumbai": "West", "Delhi": "North"}, "default": "Other", "output": "region"}',
};

export interface Step {
  id: string;
  type: StepType;
  params: Record<string, unknown>;
  enabled: boolean;
  reason?: string | null;
}

export interface CleaningPlan {
  version: number;
  steps: Step[];
}