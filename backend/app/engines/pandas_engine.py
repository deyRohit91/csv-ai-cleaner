import pandas as pd
from loguru import logger

from app.cleaners.registry import get_cleaner
from app.engines.base import BaseEngine, EngineResult
from app.schemas.plan import CleaningPlan
from app.schemas.report import ChangeEntry
from app.utils.dataframe import count_changed_cells


class PandasEngine(BaseEngine[pd.DataFrame]):
    def run(self, df: pd.DataFrame, plan: CleaningPlan) -> EngineResult:
        current = df.astype(object)
        log: list[ChangeEntry] = []
        rejected_frames: list[pd.DataFrame] = []

        for step in plan.steps:
            rows_b, cols_b = current.shape
            base = dict(step_id=step.id, type=step.type.value, rows_before=rows_b, cols_before=cols_b)

            if not step.enabled:
                log.append(ChangeEntry(**base, status="disabled", rows_after=rows_b, cols_after=cols_b,
                                       note="Step is turned off"))
                continue

            cleaner = get_cleaner(step.type)
            try:
                outcome = cleaner.apply(current, step.params)
            except Exception as exc:  # one bad step must not kill the whole run
                logger.warning(f"Step {step.id} ({step.type.value}) failed: {exc}")
                log.append(ChangeEntry(**base, status="failed", rows_after=rows_b, cols_after=cols_b,
                                       note=f"Step failed: {exc}"))
                continue

            after = outcome.df
            if outcome.rejected_rows is not None and not outcome.rejected_rows.empty:
                rejected_frames.append(outcome.rejected_rows)
            if outcome.skipped:
                status, cells = "skipped", 0
            else:
                status, cells = "applied", count_changed_cells(current, after)
            log.append(ChangeEntry(
                **base, status=status, rows_after=after.shape[0], cols_after=after.shape[1],
                cells_changed=cells, note=outcome.note,
            ))
            current = after

        rejected_rows = (
            pd.concat(rejected_frames, ignore_index=True, sort=False)
            if rejected_frames
            else pd.DataFrame(columns=[*current.columns, "_rejection_reasons"])
        )
        return EngineResult(current, log, rejected_rows)