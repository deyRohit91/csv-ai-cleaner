from abc import ABC, abstractmethod
from dataclasses import dataclass

import pandas as pd

from app.domain.enums import StepType


@dataclass
class CleanOutcome:
    df: pd.DataFrame
    note: str = ""
    skipped: bool = False
    rejected_rows: pd.DataFrame | None = None


class BaseCleaner(ABC):
    step_type: StepType

    @abstractmethod
    def apply(self, df: pd.DataFrame, params: dict) -> CleanOutcome:
        """Return a new DataFrame. Never modify the input."""

    @staticmethod
    def skip(df: pd.DataFrame, note: str) -> CleanOutcome:
        return CleanOutcome(df, note, skipped=True)