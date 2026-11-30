from functools import lru_cache

from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

from app.utils.text import tokenize

POSITIVE_AT = 0.05
NEGATIVE_AT = -0.05


@lru_cache(maxsize=1)
def _analyzer() -> SentimentIntensityAnalyzer:
    return SentimentIntensityAnalyzer()


def label_for(score: float) -> str:
    if score >= POSITIVE_AT:
        return "positive"
    if score <= NEGATIVE_AT:
        return "negative"
    return "neutral"


def score_text(text: str) -> tuple[float, str]:
    compound = _analyzer().polarity_scores(text)["compound"]
    return round(compound, 4), label_for(compound)


def count_polar_words(tokens: list[str]) -> tuple[int, int]:
    """Words that are positive or negative in the sentiment word list. Negation is not considered."""
    lexicon = _analyzer().lexicon
    positive = negative = 0
    for token in tokens:
        value = lexicon.get(token)
        if value is None:
            continue
        if value > 0:
            positive += 1
        elif value < 0:
            negative += 1
    return positive, negative


def analyse_text(text: str) -> tuple[float, str, int, int]:
    score, label = score_text(text)
    positive, negative = count_polar_words(tokenize(text))
    return score, label, positive, negative