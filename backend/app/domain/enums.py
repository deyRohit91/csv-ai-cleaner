from enum import Enum


class StepType(str, Enum):
    snake_case_headers = "snake_case_headers"
    rename_column = "rename_column"
    drop_column = "drop_column"
    normalize_nulls = "normalize_nulls"
    trim_whitespace = "trim_whitespace"
    drop_blank_rows = "drop_blank_rows"
    drop_blank_columns = "drop_blank_columns"
    drop_duplicate_columns = "drop_duplicate_columns"
    drop_duplicate_rows = "drop_duplicate_rows"
    fill_nulls = "fill_nulls"
    change_case = "change_case"
    cast_type = "cast_type"
    drop_rows_where = "drop_rows_where"
    replace_values = "replace_values"
    decode_escaped_text = "decode_escaped_text"
    sort_rows = "sort_rows"
    validate_rows = "validate_rows"
    text_stats = "text_stats"
    sentiment = "sentiment"
    keywords = "keywords"
    count_items = "count_items"
    split_column = "split_column"
    date_parts = "date_parts"
    extract_part = "extract_part"
    bin_numeric = "bin_numeric"
    combine_columns = "combine_columns"
    calc_column = "calc_column"
    map_values = "map_values"


class DatasetStatus(str, Enum):
    uploaded = "uploaded"
    cleaned = "cleaned"