export type TextSource = 'after' | 'raw';

export interface TextColumnInfo {
  column: string;
  avg_words: number;
  filled_pct: number;
  is_free_text: boolean;
}

export interface WordCount {
  word: string;
  count: number;
  positive: number;
  neutral: number;
  negative: number;
}

export interface PhraseCount {
  phrase: string;
  count: number;
}

export interface SentimentSummary {
  positive: number;
  neutral: number;
  negative: number;
  avg_score: number | null;
}

export interface LengthBucket {
  label: string;
  count: number;
}

export interface TextExample {
  row: number;
  text: string;
  score: number;
}

export interface TextSummary {
  column: string;
  source: string;
  rows_analyzed: number;
  rows_empty: number;
  avg_words: number | null;
  median_words: number | null;
  max_words: number;
  sentiment: SentimentSummary;
  top_words: WordCount[];
  top_phrases: PhraseCount[];
  length_buckets: LengthBucket[];
  top_positive: TextExample[];
  top_negative: TextExample[];
  truncated: boolean;
}