import re

import pandas as pd

from app.utils.nulls import null_mask

STOPWORDS = frozenset(
    """
    a about above after again all also am an and any are as at be because been before being below between both
    but by can could did do does doing down during each few for from further had has have having he her here
    hers him his how i if in into is it its just me more most my no nor not now of off on once only or other
    our out over own same she should so some such than that the their them then there these they this those
    through to too under until up us very was we were what when where which while who whom why will with would
    you your yours get got
    """.split()
)

_WORD = re.compile(r"[a-z][a-z']*")
_SENTENCE_END = re.compile(r"[.!?]+")


def tokenize(text: str) -> list[str]:
    """Lower-case English words. Numbers, symbols and non-English letters are ignored."""
    return [word.strip("'") for word in _WORD.findall(text.lower())]


def content_words(tokens: list[str], stop_words: set[str] | None = None) -> list[str]:
    """Words worth counting: longer than 2 letters and not a common filler word."""
    excluded = STOPWORDS | (stop_words or set())
    return [t for t in tokens if len(t) > 2 and t not in excluded]


def count_sentences(text: str) -> int:
    return sum(1 for part in _SENTENCE_END.split(text) if part.strip())


def texts_of(series: pd.Series) -> list[str | None]:
    """Cell texts as a list. Empty cells and placeholders such as N/A become None."""
    mask = null_mask(series).tolist()
    return [None if missing else str(value) for value, missing in zip(series.tolist(), mask)]