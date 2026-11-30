import json

import pandas as pd

from app.ai.context import column_summaries, sample_rows
from app.ai.llm import LLMClient
from app.ai.prompts import PLANNER_SYSTEM
from app.core.config import settings
from app.exceptions.ai_errors import AIInvalidResponse
from app.exceptions.domain_errors import DatasetNotFound
from app.repositories.contracts import DatasetFileStorage
from app.repositories.metadata_repository import MetadataRepository
from app.schemas.ai import AIPlanResult
from app.schemas.dataset import DatasetProfile
from app.schemas.plan import CleaningPlan
from app.services.plan_service import PlanService
from app.services.plan_validator import PlanValidator
from app.services.planning_service import PlanningService


class AIPlannerService:
    """The rule-based planner makes a draft, the AI reviews it, and the validator checks the result."""

    def __init__(self, files: DatasetFileStorage[pd.DataFrame], meta: MetadataRepository,
                 rules: PlanningService,
                 llm: LLMClient, plans: PlanService) -> None:
        self.files = files
        self.meta = meta
        self.rules = rules
        self.llm = llm
        self.plans = plans

    def build(self, dataset_id: str) -> AIPlanResult:
        record = self.meta.get_dataset(dataset_id)
        if record is None:
            raise DatasetNotFound()
        profile = DatasetProfile.model_validate(record["profile"])
        df = self.files.read_csv(dataset_id, record["encoding"], record["delimiter"],
                                 nrows=settings.preview_sample_rows)
        draft = self.rules.build_plan(df, profile)

        prompt = {
            "dataset": {
                "rows": profile.rows,
                "columns": profile.columns,
                "duplicate_rows": profile.duplicate_rows,
                "duplicate_columns": profile.duplicate_columns,
            },
            "columns": column_summaries(profile, settings.ai_send_samples),
            "draft_plan": [
                {"type": s.type.value, "params": s.params, "reason": s.reason} for s in draft.steps
            ],
        }
        if settings.ai_send_samples:
            prompt["sample_rows"] = sample_rows(df, settings.ai_max_sample_rows)

        data = self.llm.chat_json(PLANNER_SYSTEM, json.dumps(prompt, ensure_ascii=False, default=str))

        raw_steps = data.get("steps")
        if not isinstance(raw_steps, list) or not raw_steps:
            raise AIInvalidResponse("The AI did not return any steps")
        steps, warnings = PlanValidator(profile).filter_valid(raw_steps)
        if not steps:
            raise AIInvalidResponse("None of the AI's steps were valid")

        summary = str(data.get("summary") or "").strip() or "The AI reviewed the cleaning plan."
        saved = self.plans.save(dataset_id, CleaningPlan(steps=steps), note="AI plan")
        return AIPlanResult(plan=saved, summary=summary, warnings=warnings)