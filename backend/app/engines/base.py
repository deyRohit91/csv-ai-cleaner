from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Generic, TypeVar

from app.schemas.plan import CleaningPlan
from app.schemas.report import ChangeEntry

FrameT = TypeVar("FrameT")


@dataclass
class EngineResult(Generic[FrameT]):
    df: FrameT
    change_log: list[ChangeEntry]
    rejected_rows: FrameT


class BaseEngine(ABC, Generic[FrameT]):
    @abstractmethod
    def run(self, frame: FrameT, plan: CleaningPlan) -> EngineResult[FrameT]:
        """Run the plan and return accepted data, rejected data, and a change log."""