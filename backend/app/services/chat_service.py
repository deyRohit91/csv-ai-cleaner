import json
import uuid
from typing import TYPE_CHECKING

from loguru import logger
from pydantic import ValidationError

from app.ai.context import column_summaries, column_types, distinct_values, pandas_dtypes
from app.ai.llm import LLMClient
from app.ai.prompts import CHAT_SYSTEM
from app.core.config import settings
from app.exceptions.domain_errors import DatasetNotFound
from app.schemas.chat import ChatResponse, TokenUsage
from app.schemas.dataset import DatasetProfile
from app.schemas.plan import CleaningPlan, Step
from app.services.plan_validator import PlanValidator, describe_step

if TYPE_CHECKING:
    from app.repositories.metadata_repository import MetadataRepository
    from app.services.plan_service import PlanService
    from app.services.row_view_service import RowViewService

MAX_OPERATIONS = 16
HISTORY_MESSAGES = 8


class ChatService:
    """Turns a chat message into validated plan edits. The AI proposes, this class decides."""

    def __init__(self, meta: "MetadataRepository", llm: LLMClient, plans: "PlanService",
                 rows: "RowViewService | None" = None) -> None:
        self.meta = meta
        self.llm = llm
        self.plans = plans
        self.rows = rows

    def chat(self, dataset_id: str, message: str) -> ChatResponse:
        record = self.meta.get_dataset(dataset_id)
        if record is None:
            raise DatasetNotFound()
        plan = self.plans.get(dataset_id)
        profile = DatasetProfile.model_validate(record["profile"])
        validator = PlanValidator(profile)
        history = self.meta.list_chat_messages(dataset_id, limit=HISTORY_MESSAGES)

        prompt = {
            "columns_in_file": column_summaries(profile, settings.ai_send_samples),
            "columns_after_current_plan": validator.columns_before(plan.steps, len(plan.steps)),
            **self._frame_context(dataset_id),
            "current_plan": [
                {"id": s.id, "enabled": s.enabled, "type": s.type.value, "params": s.params}
                for s in plan.steps
            ],
            "history": [{"role": m["role"], "content": m["content"]} for m in history],
            "message": message,
        }
        call = self.llm.chat_json_with_usage(
            CHAT_SYSTEM, json.dumps(prompt, ensure_ascii=False, default=str)
        )
        data = call.data

        reply = str(data.get("reply") or "").strip() or "Done."
        operations = data.get("operations")
        if not isinstance(operations, list):
            operations = []

        steps = [s.model_copy(deep=True) for s in plan.steps]
        applied: list[str] = []
        rejected: list[str] = []
        for operation in operations[:MAX_OPERATIONS]:
            done, error = self._apply(operation, steps, validator)
            if done:
                applied.append(done)
            if error:
                rejected.append(error)
        if len(operations) > MAX_OPERATIONS:
            rejected.append(f"Ignored {len(operations) - MAX_OPERATIONS} extra operation(s). "
                            f"The limit is {MAX_OPERATIONS} per message.")
        if rejected:
            if applied:
                reply = "Some plan changes were rejected: " + "; ".join(rejected)
            else:
                reply = "I couldn't update the plan: " + "; ".join(rejected)

        changed = steps != plan.steps
        saved = plan
        if changed:
            saved = self.plans.save(dataset_id, CleaningPlan(version=plan.version, steps=steps),
                                    note=f"Chat: {message[:60]}")

        self.meta.add_chat_message(dataset_id, "user", message, plan.version)
        token_usage = None
        if call.token_usage is not None:
            token_usage = TokenUsage(
                input_tokens=call.token_usage.input_tokens,
                output_tokens=call.token_usage.output_tokens,
                total_tokens=call.token_usage.total_tokens,
                cached=call.token_usage.cached,
                reasoning_tokens=call.token_usage.reasoning_tokens,
            )
        self.meta.add_chat_message(
            dataset_id,
            "assistant",
            reply,
            saved.version,
            token_usage=token_usage.model_dump() if token_usage else None,
        )
        return ChatResponse(
            reply=reply,
            changed=changed,
            applied=applied,
            rejected=rejected,
            plan=saved,
            token_usage=token_usage,
        )

    def _frame_context(self, dataset_id: str) -> dict:
        """Column types and a few distinct values of the data as it looks after the current plan."""
        if self.rows is None:
            return {}
        try:
            frame = self.rows.frame_for(dataset_id, "after")
        except Exception as exc:  # the chat must keep working even when the data cannot be loaded
            logger.warning(f"Chat context unavailable: {exc}")
            return {}
        context: dict = {
            "column_types": column_types(frame.df),
            "pandas_dtypes": pandas_dtypes(frame.df),
        }
        if settings.ai_send_samples:
            context["distinct_values"] = distinct_values(frame.df, max_unique=15, max_columns=8)
        return context

    # ---------- one operation at a time ----------
    def _apply(self, op, steps: list[Step], validator: PlanValidator) -> tuple[str | None, str | None]:
        if not isinstance(op, dict):
            return None, "Ignored a malformed operation"
        kind = op.get("op")
        if kind == "add":
            return self._add(op, steps, validator)

        step_id = op.get("id")
        index = next((i for i, s in enumerate(steps) if s.id == step_id), None)
        if index is None:
            return None, f"Step '{step_id}' does not exist"
        step = steps[index]

        if kind == "remove":
            steps.pop(index)
            return f"Removed step: {describe_step(step)}", None
        if kind in ("enable", "disable"):
            step.enabled = kind == "enable"
            return f"{'Enabled' if step.enabled else 'Disabled'} step: {describe_step(step)}", None
        if kind == "update":
            return self._update(op, steps, index, validator)
        if kind == "move":
            position = op.get("position")
            if not isinstance(position, int) or isinstance(position, bool):
                return None, f"Could not move {describe_step(step)}: 'position' must be a number"
            steps.pop(index)
            steps.insert(max(0, min(position, len(steps))), step)
            return f"Moved step: {describe_step(step)}", None
        return None, f"Unknown operation '{kind}'"

    @staticmethod
    def _add(op: dict, steps: list[Step], validator: PlanValidator) -> tuple[str | None, str | None]:
        raw = op.get("step")
        if not isinstance(raw, dict):
            return None, "Ignored an 'add' operation without a step"
        try:
            step = Step(
                id="u" + uuid.uuid4().hex[:6],
                type=raw.get("type"),
                params=raw.get("params") or {},
                reason=str(raw.get("reason") or "Added from chat")[:200],
            )
        except ValidationError:
            return None, f"Could not add a step of unknown type '{raw.get('type')}'"
        position = op.get("position")
        index = len(steps)
        if isinstance(position, int) and not isinstance(position, bool):
            index = max(0, min(position, len(steps)))
        error = validator.check_step(step, validator.columns_before(steps, index))
        if error:
            return None, f"Could not add {describe_step(step)}: {error}"
        steps.insert(index, step)
        return f"Added step: {describe_step(step)}", None

    @staticmethod
    def _update(op: dict, steps: list[Step], index: int, validator: PlanValidator) -> tuple[str | None, str | None]:
        step = steps[index]
        changes = op.get("params")
        if not isinstance(changes, dict) or not changes:
            return None, f"Could not update {describe_step(step)}: no params given"
        merged = {k: v for k, v in {**step.params, **changes}.items() if v is not None}
        candidate = step.model_copy(update={"params": merged})
        error = validator.check_step(candidate, validator.columns_before(steps, index))
        if error:
            return None, f"Could not update {describe_step(step)}: {error}"
        steps[index] = candidate
        return f"Updated step: {describe_step(candidate)}", None