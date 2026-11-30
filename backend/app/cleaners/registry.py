from app.cleaners.base import BaseCleaner
from app.cleaners.derived import (
    BinNumeric, CalcColumn, CombineColumns, DateParts, ExtractPart, MapValues, SplitColumn,
)
from app.cleaners.duplicates import DropDuplicateColumns, DropDuplicateRows
from app.cleaners.nulls import FillNulls, NormalizeNulls
from app.cleaners.rows import DropRowsWhere, ReplaceValues, SortRows
from app.cleaners.structure import (
    DropBlankColumns, DropBlankRows, DropColumn, RenameColumn, SnakeCaseHeaders,
)
from app.cleaners.text import ChangeCase, DecodeEscapedText, TrimWhitespace
from app.cleaners.text_analytics import CountItems, ExtractKeywords, SentimentScores, TextStats
from app.cleaners.types import CastType
from app.cleaners.validation import ValidateRows
from app.domain.enums import StepType
from app.exceptions.domain_errors import UnsupportedStep

_CLEANERS: dict[StepType, BaseCleaner] = {
    cleaner.step_type: cleaner
    for cleaner in (
        SnakeCaseHeaders(), RenameColumn(), DropColumn(), DropBlankRows(), DropBlankColumns(),
        NormalizeNulls(), FillNulls(), TrimWhitespace(), DecodeEscapedText(), ChangeCase(),
        DropDuplicateColumns(), DropDuplicateRows(), CastType(),
        DropRowsWhere(), ReplaceValues(), SortRows(), ValidateRows(),
        TextStats(), SentimentScores(), ExtractKeywords(), CountItems(),
        SplitColumn(), DateParts(), ExtractPart(), BinNumeric(), CombineColumns(), CalcColumn(), MapValues(),
    )
}


def get_cleaner(step_type: StepType) -> BaseCleaner:
    cleaner = _CLEANERS.get(step_type)
    if cleaner is None:
        raise UnsupportedStep(f"No cleaner registered for '{step_type.value}'")
    return cleaner