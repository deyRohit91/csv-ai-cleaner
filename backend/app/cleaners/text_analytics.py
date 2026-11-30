import math
import re
from collections import Counter

import pandas as pd

from app.cleaners.base import BaseCleaner, CleanOutcome
from app.domain.enums import StepType
from app.utils.dtypes import is_text_series
from app.utils.sentiment import analyse_text
from app.utils.text import content_words, count_sentences, texts_of, tokenize

TEXT_METRICS = [
    "word_count", "char_count", "unique_word_count", "sentence_count",
    "avg_word_length", "exclaim_count", "question_count", "caps_ratio",
]
DEFAULT_METRICS = ["word_count", "char_count"]
SENTIMENT_OUTPUTS = ["score", "label", "positive_words", "negative_words"]
SENTIMENT_SUFFIX = {
    "score": "sentiment_score",
    "label": "sentiment_label",
    "positive_words": "positive_words",
    "negative_words": "negative_words",
}
KEYWORD_MAX = 10
KEYWORD_STOP_WORDS_MAX = 100
EMPTY_VALUES_MAX = 30
WORD_COUNT_MODES = {"tokens", "whitespace"}
DEFAULT_SEPARATORS = ",;/|"
TEXT_STEP_TYPES = {StepType.text_stats, StepType.sentiment, StepType.keywords, StepType.count_items}


def _choices(params: dict, key: str, allowed: list[str], default: list[str]) -> list[str]:
    value = params.get(key)
    if value is None:
        return list(default)
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(v for v in value if v in allowed))


def output_columns(kind: StepType, params: dict) -> list[str]:
    """Names of the columns a text step adds. The plan validator uses this to know them in advance."""
    column = params.get("column")
    if not isinstance(column, str):
        return []
    if kind == StepType.text_stats:
        return [f"{column}_{m}" for m in _choices(params, "metrics", TEXT_METRICS, DEFAULT_METRICS)]
    if kind == StepType.sentiment:
        outputs = _choices(params, "outputs", SENTIMENT_OUTPUTS, SENTIMENT_OUTPUTS)
        return [f"{column}_{SENTIMENT_SUFFIX[o]}" for o in outputs]
    if kind == StepType.keywords:
        return [f"{column}_keywords"]
    if kind == StepType.count_items:
        name = params.get("output")
        return [name.strip() if isinstance(name, str) and name.strip() else f"{column}_count"]
    return []


def _text_column(df: pd.DataFrame, params: dict) -> tuple[str | None, str]:
    column = params.get("column")
    if column not in df.columns:
        return None, f"Column '{column}' not found"
    if not is_text_series(df[column]):
        return None, f"Column '{column}' is not text. Run text steps before any cast to numbers or dates."
    return column, ""


def _put(df: pd.DataFrame, source: str, columns: dict[str, pd.Series]) -> pd.DataFrame:
    """Insert new columns right after the source column. An existing column of the same name is replaced."""
    out = df.copy()
    position = int(out.columns.get_loc(source)) + 1
    for name, series in columns.items():
        if name in out.columns:
            out[name] = series
        else:
            out.insert(position, name, series)
            position += 1
    return out


def _ints(values: list, index) -> pd.Series:
    return pd.Series(values, index=index, dtype="Int64")


def _floats(values: list, index) -> pd.Series:
    return pd.Series(values, index=index, dtype="float64")


def _strings(values: list, index) -> pd.Series:
    return pd.Series(values, index=index, dtype=object)


def _empty_value_keys(params: dict) -> set[str]:
    values = params.get("empty_values", [])
    return {" ".join(value.split()).casefold() for value in values}


def parse_keyword_stop_words(value: object) -> set[str] | None:
    if value is None:
        return set()
    if not isinstance(value, list) or len(value) > KEYWORD_STOP_WORDS_MAX:
        return None
    words: set[str] = set()
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item) > 64:
            return None
        tokens = tokenize(item.strip())
        if len(tokens) != 1:
            return None
        words.add(tokens[0])
    return words


class TextStats(BaseCleaner):
    step_type = StepType.text_stats

    def apply(self, df, params):
        column, reason = _text_column(df, params)
        if column is None:
            return self.skip(df, reason)
        metrics = _choices(params, "metrics", TEXT_METRICS, DEFAULT_METRICS)
        if not metrics:
            return self.skip(df, "No valid metrics. Allowed: " + ", ".join(TEXT_METRICS))
        texts = texts_of(df[column])
        empty_values = _empty_value_keys(params)
        null_as_empty = params.get("null_as_empty", False)
        if not isinstance(null_as_empty, bool):
            return self.skip(df, "'null_as_empty' must be true or false")
        texts = [
            "" if text is None and null_as_empty
            else "" if text is not None and " ".join(text.split()).casefold() in empty_values
            else text
            for text in texts
        ]
        word_count_mode = params.get("word_count_mode", "tokens")
        if not isinstance(word_count_mode, str) or word_count_mode not in WORD_COUNT_MODES:
            return self.skip(df, "'word_count_mode' must be 'tokens' or 'whitespace'")
        needs_tokens = (
            "unique_word_count" in metrics
            or "avg_word_length" in metrics
            or ("word_count" in metrics and word_count_mode == "tokens")
        )
        tokens = [
            tokenize(text) if text is not None and needs_tokens else ([] if text is not None else None)
            for text in texts
        ]
        new = {
            f"{column}_{metric}": self._metric(
                metric, texts, tokens, df.index, word_count_mode
            )
            for metric in metrics
        }
        existing = [name for name in new if name in df.columns]
        added = [name for name in new if name not in df.columns]
        changes = []
        if existing:
            changes.append(f"refreshed {', '.join(existing)}")
        if added:
            changes.append(f"added {', '.join(added)}")
        return CleanOutcome(_put(df, column, new), f"Text stats for '{column}': {'; '.join(changes)}")

    @staticmethod
    def _metric(metric: str, texts: list, tokens: list, index, word_count_mode: str) -> pd.Series:
        def each(fn):
            return [None if text is None else fn(text) for text in texts]

        def each_tokens(fn):
            return [
                None if text is None else fn(token)
                for text, token in zip(texts, tokens)
            ]

        def caps(text):
            letters = [c for c in text if c.isalpha()]
            return round(sum(c.isupper() for c in letters) / len(letters), 3) if letters else None

        if metric == "word_count":
            if word_count_mode == "whitespace":
                return _ints(each(lambda text: len(text.split())), index)
            return _ints(each_tokens(len), index)
        if metric == "char_count":
            return _ints(each(len), index)
        if metric == "unique_word_count":
            return _ints(each_tokens(lambda token: len(set(token))), index)
        if metric == "sentence_count":
            return _ints(each(count_sentences), index)
        if metric == "exclaim_count":
            return _ints(each(lambda text: text.count("!")), index)
        if metric == "question_count":
            return _ints(each(lambda text: text.count("?")), index)
        if metric == "avg_word_length":
            return _floats(
                each_tokens(lambda token: round(sum(len(word) for word in token) / len(token), 2)
                            if token else None),
                index,
            )
        return _floats(each(caps), index)


class SentimentScores(BaseCleaner):
    step_type = StepType.sentiment

    def apply(self, df, params):
        column, reason = _text_column(df, params)
        if column is None:
            return self.skip(df, reason)
        outputs = _choices(params, "outputs", SENTIMENT_OUTPUTS, SENTIMENT_OUTPUTS)
        if not outputs:
            return self.skip(df, "No valid outputs. Allowed: " + ", ".join(SENTIMENT_OUTPUTS))

        cache: dict[str, tuple[float, str, int, int]] = {}
        rows: list[tuple[float, str, int, int] | None] = []
        for text in texts_of(df[column]):
            if text is None:
                rows.append(None)
                continue
            if text not in cache:
                cache[text] = analyse_text(text)
            rows.append(cache[text])

        index = df.index
        builders = {
            "score": lambda: _floats([None if r is None else r[0] for r in rows], index),
            "label": lambda: _strings([None if r is None else r[1] for r in rows], index),
            "positive_words": lambda: _ints([None if r is None else r[2] for r in rows], index),
            "negative_words": lambda: _ints([None if r is None else r[3] for r in rows], index),
        }
        new = {f"{column}_{SENTIMENT_SUFFIX[o]}": builders[o]() for o in outputs}
        labels = Counter(r[1] for r in rows if r is not None)
        note = (f"Added {len(new)} column(s) from '{column}' (English sentiment): "
                f"{labels['positive']} positive, {labels['neutral']} neutral, {labels['negative']} negative")
        return CleanOutcome(_put(df, column, new), note)


def top_keywords(
    texts: list[str | None], top_n: int, stop_words: set[str] | None = None,
) -> list[str | None]:
    """Each row's most distinctive words: term frequency times inverse document frequency."""
    docs = [None if t is None else content_words(tokenize(t), stop_words) for t in texts]
    total = sum(1 for d in docs if d is not None)
    frequency: Counter = Counter()
    for doc in docs:
        if doc:
            frequency.update(set(doc))
    idf = {word: math.log((1 + total) / (1 + count)) + 1 for word, count in frequency.items()}
    result: list[str | None] = []
    for doc in docs:
        if not doc:
            result.append(None)
            continue
        tf = Counter(doc)
        ranked = sorted(tf, key=lambda w: (-tf[w] * idf[w], w))[:top_n]
        result.append(", ".join(ranked))
    return result


class ExtractKeywords(BaseCleaner):
    step_type = StepType.keywords

    def apply(self, df, params):
        column, reason = _text_column(df, params)
        if column is None:
            return self.skip(df, reason)
        top_n = params.get("top_n", 3)
        if isinstance(top_n, bool) or not isinstance(top_n, int) or not 1 <= top_n <= KEYWORD_MAX:
            return self.skip(df, f"top_n must be a whole number from 1 to {KEYWORD_MAX}")
        stop_words = parse_keyword_stop_words(params.get("stop_words"))
        if stop_words is None:
            return self.skip(df, "'stop_words' must contain up to 100 single words")
        name = f"{column}_keywords"
        values = top_keywords(texts_of(df[column]), top_n, stop_words)
        return CleanOutcome(_put(df, column, {name: _strings(values, df.index)}),
                            f"Added '{name}' with each row's top {top_n} keyword(s)")


class CountItems(BaseCleaner):
    step_type = StepType.count_items

    def apply(self, df, params):
        column, reason = _text_column(df, params)
        if column is None:
            return self.skip(df, reason)
        chars = params.get("separator") or DEFAULT_SEPARATORS
        if not isinstance(chars, str):
            return self.skip(df, "'separator' must be text such as ',;/|'")
        empty_values = _empty_value_keys(params)
        null_as_empty = params.get("null_as_empty", False)
        if not isinstance(null_as_empty, bool):
            return self.skip(df, "'null_as_empty' must be true or false")
        pattern = re.compile("[" + "".join(re.escape(c) for c in chars) + "]+")
        given = params.get("output")
        name = given.strip() if isinstance(given, str) and given.strip() else f"{column}_count"
        was_existing = name in df.columns
        def count_items(text: str | None) -> int | None:
            if text is None:
                return 0 if null_as_empty else None
            if " ".join(text.split()).casefold() in empty_values:
                return 0
            return sum(1 for part in pattern.split(text) if part.strip())

        counts = [count_items(text) for text in texts_of(df[column])]
        return CleanOutcome(_put(df, column, {name: _ints(counts, df.index)}),
                            f"{'Updated' if was_existing else 'Added'} '{name}': "
                            f"number of items separated by {chars}")