from pydantic import BaseModel, Field


class TextColumnInfo(BaseModel):
    column: str
    avg_words: float
    filled_pct: float
    is_free_text: bool


class WordCount(BaseModel):
    word: str
    count: int  # number of rows containing the word
    positive: int
    neutral: int
    negative: int


class PhraseCount(BaseModel):
    phrase: str
    count: int


class SentimentSummary(BaseModel):
    positive: int
    neutral: int
    negative: int
    avg_score: float | None


class LengthBucket(BaseModel):
    label: str
    count: int


class TextExample(BaseModel):
    row: int
    text: str
    score: float


class TextSummary(BaseModel):
    column: str
    source: str
    rows_analyzed: int
    rows_empty: int
    avg_words: float | None
    median_words: float | None
    max_words: int
    sentiment: SentimentSummary
    top_words: list[WordCount] = Field(default_factory=list)
    top_phrases: list[PhraseCount] = Field(default_factory=list)
    length_buckets: list[LengthBucket] = Field(default_factory=list)
    top_positive: list[TextExample] = Field(default_factory=list)
    top_negative: list[TextExample] = Field(default_factory=list)
    truncated: bool