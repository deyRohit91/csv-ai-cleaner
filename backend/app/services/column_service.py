import json
import uuid
from typing import TYPE_CHECKING

from pydantic import ValidationError

from app.ai.context import column_types, distinct_values, sample_records
from app.ai.llm import LLMClient
from app.ai.prompts import SUGGEST_SYSTEM
from app.cleaners.derived import DERIVED_STEP_TYPES
from app.cleaners.text_analytics import TEXT_STEP_TYPES
from app.core.config import settings
from app.domain.enums import StepType
from app.exceptions.ai_errors import AIInvalidResponse
from app.exceptions.domain_errors import DatasetNotFound, InvalidPlan
from app.schemas.columns import AppendRequest, ColumnSuggestion, ColumnSuggestions
from app.schemas.dataset import DatasetProfile
from app.schemas.plan import CleaningPlan, Step
from app.services.plan_validator import PlanValidator, describe_step, new_columns_of

if TYPE_CHECKING:
    from app.repositories.metadata_repository import MetadataRepository
    from app.services.plan_service import PlanService
    from app.services.row_view_service import RowViewService

COLUMN_STEP_TYPES = TEXT_STEP_TYPES | DERIVED_STEP_TYPES
MAX_SUGGESTIONS = 8
MAX_RAW_SUGGESTIONS = 20
NEEDS_TEXT = {
    StepType.split_column, StepType.extract_part, StepType.map_values,
    StepType.text_stats, StepType.sentiment, StepType.keywords, StepType.count_items,
}


def type_problem(step: Step, types: dict[str, str]) -> str | None:
    """A reason when the column's real type does not fit the step. Columns created earlier in the batch are unknown."""
    column = step.params.get("column")
    kind = types.get(column) if isinstance(column, str) else None
    if kind is None:
        return None
    if step.type == StepType.date_parts and kind != "date":
        return f"column '{column}' is {kind}, not a date. Cast it to date first"
    if step.type in NEEDS_TEXT and kind != "text":
        return f"column '{column}' is {kind}, but this step needs text"
    return None


class ColumnService:
    """Lets the AI propose new columns, and adds the ones the user picks to the plan."""

    def __init__(self, meta: "MetadataRepository", llm: LLMClient, plans: "PlanService",
                 rows: "RowViewService") -> None:
        self.meta = meta
        self.llm = llm
        self.plans = plans
        self.rows = rows

    def _record(self, dataset_id: str) -> dict:
        record = self.meta.get_dataset(dataset_id)
        if record is None:
            raise DatasetNotFound()
        return record

    # ---------- suggest ----------
    def suggest(self, dataset_id: str) -> ColumnSuggestions:
        record = self._record(dataset_id)
        validator = PlanValidator(DatasetProfile.model_validate(record["profile"]))
        frame = self.rows.frame_for(dataset_id, "after")
        df = frame.df

        types = column_types(df)
        prompt: dict = {
            "dataset": {"rows": frame.n, "columns": len(frame.columns)},
            "columns_after_current_plan": frame.columns,
            "column_types": types,
        }
        if settings.ai_send_samples:
            prompt["distinct_values"] = distinct_values(df, max_unique=30, max_columns=10)
            prompt["sample_rows"] = sample_records(df, settings.ai_max_sample_rows)

        data = self.llm.chat_json(SUGGEST_SYSTEM, json.dumps(prompt, ensure_ascii=False, default=str))
        raw = data.get("suggestions")
        if not isinstance(raw, list):
            raise AIInvalidResponse("The AI did not return a list of suggestions")

        suggestions: list[ColumnSuggestion] = []
        warnings: list[str] = []
        names = list(frame.columns)
        for item in raw[:MAX_RAW_SUGGESTIONS]:
            try:
                step = Step(id="tmp", type=item["type"], params=item.get("params") or {})
            except (KeyError, TypeError, AttributeError, ValidationError):
                warnings.append("Ignored a suggestion with an unknown step type or a bad format")
                continue
            label = step.type.value.replace("_", " ")
            if step.type not in COLUMN_STEP_TYPES:
                warnings.append(f"Skipped {label}: it does not add a column")
                continue
            error = validator.check_step(step, names) or type_problem(step, types)
            if error:
                warnings.append(f"Skipped {label}: {error}")
                continue
            new_columns = new_columns_of(step.type, step.params)
            suggestions.append(ColumnSuggestion(
                key=f"g{len(suggestions) + 1}",
                type=step.type,
                params=step.params,
                reason=str(item.get("reason") or "").strip()[:200] or "Suggested by the AI",
                new_columns=new_columns,
            ))
            names.extend(n for n in new_columns if n not in names)
            if len(suggestions) == MAX_SUGGESTIONS:
                break

        summary = str(data.get("summary") or "").strip()
        if not summary:
            summary = ("The AI found no new columns worth adding." if not suggestions
                       else f"The AI suggests {len(suggestions)} new column group(s).")
        return ColumnSuggestions(summary=summary, suggestions=suggestions, warnings=warnings)

    # ---------- add to the plan ----------
    def append(self, dataset_id: str, request: AppendRequest) -> CleaningPlan:
        record = self._record(dataset_id)
        plan = self.plans.get(dataset_id)
        validator = PlanValidator(DatasetProfile.model_validate(record["profile"]))
        frame = self.rows.frame_for(dataset_id, "after")
        names = list(frame.columns)
        types = column_types(frame.df)

        added: list[Step] = []
        problems: list[str] = []
        for number, item in enumerate(request.steps, start=1):
            step = Step(
                id="u" + uuid.uuid4().hex[:6],
                type=item.type,
                params=item.params,
                reason=(item.reason or "Added new column").strip()[:200],
            )
            if step.type not in COLUMN_STEP_TYPES:
                problems.append(f"Step {number} ({describe_step(step)}): this endpoint only adds columns")
                continue
            error = validator.check_step(step, names) or type_problem(step, types)
            if error:
                problems.append(f"Step {number} ({describe_step(step)}): {error}")
                continue
            added.append(step)
            names.extend(n for n in new_columns_of(step.type, step.params) if n not in names)

        if problems:
            raise InvalidPlan("Some steps are not valid: " + "; ".join(problems), {"problems": problems})
        note = (request.note or "").strip() or f"Added {len(added)} step(s) with new columns"
        return self.plans.save(dataset_id, CleaningPlan(version=plan.version, steps=[*plan.steps, *added]),
                               note=note[:120])