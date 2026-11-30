import threading
from collections import OrderedDict
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.core.config import settings
from app.engines.base import BaseEngine
from app.exceptions.domain_errors import DatasetNotFound, PlanNotFound
from app.repositories.contracts import DatasetFileStorage
from app.repositories.metadata_repository import MetadataRepository
from app.schemas.plan import CleaningPlan
from app.schemas.rows import ColumnIssue, RowOut, RowsPage, RowsSummary
from app.utils.dataframe import df_to_records
from app.utils.dtypes import is_text_series
from app.utils.nulls import null_mask


@dataclass
class ViewFrame:
    df: pd.DataFrame
    columns: list[str]
    missing: np.ndarray  # (rows, columns) True where a cell is empty or a placeholder
    spaced: np.ndarray   # (rows, columns) True where a cell has stray spaces
    dup_of: np.ndarray   # (rows,) position of the first identical row, or -1
    truncated: bool
    source_total: int
    summary: RowsSummary

    @property
    def n(self) -> int:
        return len(self.df)


class _FrameCache:
    """Keeps a few analysed frames in memory so scrolling and filtering stay fast."""

    def __init__(self, max_items: int = 4) -> None:
        self.max_items = max_items
        self._items: OrderedDict[tuple, ViewFrame] = OrderedDict()
        self._lock = threading.Lock()

    def get_or_build(self, key: tuple, build) -> ViewFrame:
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
            frame = build()
            self._items[key] = frame
            while len(self._items) > self.max_items:
                self._items.popitem(last=False)
            return frame


FRAME_CACHE = _FrameCache()


def analyse(df: pd.DataFrame, truncated: bool, source_total: int) -> ViewFrame:
    df = df.reset_index(drop=True)
    n, m = df.shape
    columns = [str(c) for c in df.columns]

    missing = np.zeros((n, m), dtype=bool)
    spaced = np.zeros((n, m), dtype=bool)
    for i in range(m):
        col = df.iloc[:, i]
        missing[:, i] = null_mask(col).to_numpy(dtype=bool)
        if is_text_series(col):
            text = col.astype("string")
            tidy = text.str.strip().str.replace(r"\s+", " ", regex=True)
            changed = (text != tidy).fillna(False).to_numpy(dtype=bool)
            spaced[:, i] = changed & ~missing[:, i]

    dup_of = np.full(n, -1, dtype=int)
    if n > 0 and m > 0:
        ids = df.groupby(list(df.columns), dropna=False, sort=False).ngroup().to_numpy()
        pos = np.arange(n)
        first = pd.Series(pos).groupby(ids).transform("min").to_numpy()
        dup_of = np.where(first < pos, first, -1)

    any_missing = missing.any(axis=1)
    any_spaced = spaced.any(axis=1)
    is_dup = dup_of >= 0
    summary = RowsSummary(
        total_rows=n,
        rows_with_issues=int((any_missing | any_spaced | is_dup).sum()),
        rows_with_missing=int(any_missing.sum()),
        missing_cells=int(missing.sum()),
        duplicate_rows=int(is_dup.sum()),
        rows_with_spaces=int(any_spaced.sum()),
        columns=[
            ColumnIssue(
                column=columns[i],
                missing=int(missing[:, i].sum()),
                missing_pct=round(100 * float(missing[:, i].mean()), 1) if n else 0.0,
                spaced=int(spaced[:, i].sum()),
            )
            for i in range(m)
        ],
    )
    return ViewFrame(df, columns, missing, spaced, dup_of, truncated, source_total, summary)


class RowViewService:
    """Serves any window of rows, with per-row problem notes, from the raw file or the planned result."""

    def __init__(self, files: DatasetFileStorage[pd.DataFrame], meta: MetadataRepository,
                 engine: BaseEngine[pd.DataFrame],
                 cache: _FrameCache = FRAME_CACHE) -> None:
        self.files = files
        self.meta = meta
        self.engine = engine
        self.cache = cache

    def page(self, dataset_id: str, source: str, offset: int, limit: int,
             row_filter: str, column: str | None, search: str | None) -> RowsPage:
        record = self.meta.get_dataset(dataset_id)
        if record is None:
            raise DatasetNotFound()
        frame = self._frame(record, source)
        positions = self._select(frame, row_filter, column, search)
        chunk = positions[offset: offset + limit]

        records = df_to_records(frame.df.iloc[chunk], len(chunk))
        rows = [
            RowOut(
                n=int(pos) + 1,
                cells=cells,
                missing=[frame.columns[j] for j in np.flatnonzero(frame.missing[pos])],
                notes=self._notes(frame, int(pos)),
            )
            for pos, cells in zip(chunk, records)
        ]
        return RowsPage(
            source=source, columns=frame.columns, rows=rows, total=int(len(positions)), offset=offset,
            truncated=frame.truncated, source_total_rows=frame.source_total, summary=frame.summary,
        )

    # ---------- building ----------
    def _frame(self, record: dict, source: str) -> ViewFrame:
        dataset_id = record["id"]
        if source == "raw":
            return self.cache.get_or_build((dataset_id, "raw", 0), lambda: self._build(record, None))
        stored = self.meta.get_plan(dataset_id)
        if stored is None:
            raise PlanNotFound()
        plan = CleaningPlan.model_validate(stored)
        return self.cache.get_or_build((dataset_id, "after", plan.version), lambda: self._build(record, plan))

    def frame_for(self, dataset_id: str, source: str) -> ViewFrame:
        """The analysed frame for a dataset, shared with other services that need every row."""
        record = self.meta.get_dataset(dataset_id)
        if record is None:
            raise DatasetNotFound()
        return self._frame(record, source)


    def _build(self, record: dict, plan: CleaningPlan | None) -> ViewFrame:
        df = self.files.read_csv(record["id"], record["encoding"], record["delimiter"],
                                 nrows=settings.view_max_rows)
        truncated = record["row_count"] > len(df)
        if plan is not None:
            df = self.engine.run(df, plan).df
        return analyse(df, truncated, record["row_count"])

    # ---------- filtering ----------
    def _select(self, frame: ViewFrame, row_filter: str, column: str | None, search: str | None) -> np.ndarray:
        n = frame.n
        index = frame.columns.index(column) if column in frame.columns else None
        is_dup = frame.dup_of >= 0
        if row_filter == "missing":
            mask = frame.missing[:, index] if index is not None else frame.missing.any(axis=1)
        elif row_filter == "spaces":
            mask = frame.spaced[:, index] if index is not None else frame.spaced.any(axis=1)
        elif row_filter == "duplicates":
            mask = is_dup
        elif row_filter == "issues":
            mask = frame.missing.any(axis=1) | frame.spaced.any(axis=1) | is_dup
        else:
            mask = np.ones(n, dtype=bool)
        if search:
            mask = mask & self._search_mask(frame.df, search)
        return np.flatnonzero(mask)

    @staticmethod
    def _search_mask(df: pd.DataFrame, text: str) -> np.ndarray:
        mask = np.zeros(len(df), dtype=bool)
        for i in range(df.shape[1]):
            col = df.iloc[:, i].astype("string")
            mask |= col.str.contains(text, case=False, regex=False, na=False).to_numpy(dtype=bool)
        return mask

    # ---------- row messages ----------
    @staticmethod
    def _notes(frame: ViewFrame, pos: int) -> list[str]:
        notes: list[str] = []
        total_cols = len(frame.columns)
        missing = [frame.columns[j] for j in np.flatnonzero(frame.missing[pos])]
        if total_cols > 1 and len(missing) == total_cols:
            notes.append(f"Blank row (all {total_cols} columns empty)")
        elif missing:
            notes.append("Missing: " + ", ".join(missing))
        if frame.dup_of[pos] >= 0:
            notes.append(f"Duplicate of row {int(frame.dup_of[pos]) + 1}")
        spaced = [frame.columns[j] for j in np.flatnonzero(frame.spaced[pos])]
        if spaced:
            notes.append("Extra spaces: " + ", ".join(spaced))
        return notes