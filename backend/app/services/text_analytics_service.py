import statistics
from collections import Counter

from app.exceptions.domain_errors import ColumnNotFound, TextColumnRequired
from app.schemas.text import (
    LengthBucket, PhraseCount, SentimentSummary, TextColumnInfo, TextExample, TextSummary, WordCount,
)
from app.services.row_view_service import RowViewService
from app.utils.dtypes import is_text_series
from app.utils.sentiment import score_text
from app.utils.text import content_words, texts_of, tokenize

LABELS = ("positive", "neutral", "negative")
TOP_WORDS = 30
TOP_PHRASES = 15
EXAMPLES = 3
EXAMPLE_CHARS = 200
FREE_TEXT_MIN_WORDS = 4
BUCKETS = [("0", 0, 0), ("1-5", 1, 5), ("6-10", 6, 10), ("11-20", 11, 20), ("21-50", 21, 50), ("51+", 51, 10**9)]


class TextAnalyticsService:
    """Read-only analysis of any text column. Nothing here changes the plan."""

    def __init__(self, rows: RowViewService) -> None:
        self.rows = rows

    def columns(self, dataset_id: str, source: str) -> list[TextColumnInfo]:
        frame = self.rows.frame_for(dataset_id, source)
        found: list[TextColumnInfo] = []
        for name in frame.columns:
            series = frame.df[name]
            if not is_text_series(series):
                continue
            texts = [t for t in texts_of(series) if t is not None]
            if not texts:
                continue
            average = sum(len(tokenize(t)) for t in texts) / len(texts)
            if average == 0:
                continue  # IDs, codes and numbers stored as text
            found.append(TextColumnInfo(
                column=name,
                avg_words=round(average, 1),
                filled_pct=round(100 * len(texts) / frame.n, 1) if frame.n else 0.0,
                is_free_text=average >= FREE_TEXT_MIN_WORDS,
            ))
        found.sort(key=lambda c: -c.avg_words)
        return found

    def summary(self, dataset_id: str, column: str, source: str) -> TextSummary:
        frame = self.rows.frame_for(dataset_id, source)
        if column not in frame.columns:
            raise ColumnNotFound(f"Column '{column}' not found in the {source} data")
        series = frame.df[column]
        if not is_text_series(series):
            raise TextColumnRequired(f"Column '{column}' is not text in the {source} data")

        texts = texts_of(series)
        cache: dict[str, tuple[float, str, int, set[str], set[str]]] = {}
        word_docs: Counter = Counter()
        by_label = {label: Counter() for label in LABELS}
        phrase_docs: Counter = Counter()
        labels: Counter = Counter()
        scores: list[float] = []
        lengths: list[int] = []
        examples: list[tuple[float, int, str, str]] = []
        empty = 0

        for position, text in enumerate(texts):
            if text is None:
                empty += 1
                continue
            if text not in cache:
                score, label = score_text(text)
                tokens = tokenize(text)
                words = content_words(tokens)
                pairs = {f"{a} {b}" for a, b in zip(words, words[1:])}
                cache[text] = (score, label, len(tokens), set(words), pairs)
            score, label, token_count, words, pairs = cache[text]
            lengths.append(token_count)
            scores.append(score)
            labels[label] += 1
            word_docs.update(words)
            by_label[label].update(words)
            phrase_docs.update(pairs)
            examples.append((score, position + 1, text, label))

        return TextSummary(
            column=column,
            source=source,
            rows_analyzed=len(lengths),
            rows_empty=empty,
            avg_words=round(statistics.fmean(lengths), 1) if lengths else None,
            median_words=float(statistics.median(lengths)) if lengths else None,
            max_words=max(lengths) if lengths else 0,
            sentiment=SentimentSummary(
                positive=labels["positive"], neutral=labels["neutral"], negative=labels["negative"],
                avg_score=round(statistics.fmean(scores), 3) if scores else None,
            ),
            top_words=[
                WordCount(word=w, count=c, positive=by_label["positive"][w],
                          neutral=by_label["neutral"][w], negative=by_label["negative"][w])
                for w, c in word_docs.most_common(TOP_WORDS)
            ],
            top_phrases=[PhraseCount(phrase=p, count=c)
                         for p, c in phrase_docs.most_common(TOP_PHRASES) if c >= 2],
            length_buckets=[
                LengthBucket(label=label, count=sum(1 for n in lengths if low <= n <= high))
                for label, low, high in BUCKETS
            ],
            top_positive=self._pick(examples, "positive", best_first=True),
            top_negative=self._pick(examples, "negative", best_first=False),
            truncated=frame.truncated,
        )

    @staticmethod
    def _pick(examples: list[tuple[float, int, str, str]], label: str, best_first: bool) -> list[TextExample]:
        pool = sorted((e for e in examples if e[3] == label), key=lambda e: e[0], reverse=best_first)
        picked: list[TextExample] = []
        seen: set[str] = set()
        for score, row, text, _ in pool:
            if text in seen:
                continue
            seen.add(text)
            picked.append(TextExample(row=row, text=text[:EXAMPLE_CHARS], score=score))
            if len(picked) == EXAMPLES:
                break
        return picked