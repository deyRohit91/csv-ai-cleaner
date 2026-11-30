from app.domain.enums import StepType
from app.exceptions.domain_errors import DatasetNotFound
from app.repositories.metadata_repository import MetadataRepository
from app.schemas.dataset import DatasetProfile
from app.schemas.findings import Finding, FindingAction, FindingsResponse
from app.utils.identifiers import is_identifier_name

CAST_TARGETS = {"integer", "float", "date", "boolean"}


class FindingService:
    def __init__(self, meta: MetadataRepository) -> None:
        self.meta = meta

    def list(self, dataset_id: str) -> FindingsResponse:
        record = self.meta.get_dataset(dataset_id)
        if record is None:
            raise DatasetNotFound()

        profile = DatasetProfile.model_validate(record["profile"])
        findings = self.detect(profile)
        plan = self.meta.get_plan(dataset_id)
        planned = plan.get("steps", []) if plan else []
        for finding in findings:
            action = finding.suggested_step
            finding.in_plan = bool(action) and any(
                step.get("enabled", True)
                and step.get("type") == action.type.value
                and step.get("params", {}) == action.params
                for step in planned
            )
        return FindingsResponse(total=len(findings), findings=findings)

    @staticmethod
    def detect(profile: DatasetProfile) -> list[Finding]:
        findings: list[Finding] = []
        if profile.duplicate_rows:
            findings.append(Finding(
                id="duplicate-rows",
                code="duplicate_rows",
                title="Duplicate rows",
                severity="medium",
                description=(
                    f"{profile.duplicate_rows} of {profile.rows} rows are exact duplicates. They may be valid "
                    "repeat events; confirm a stable key or timestamp before removing them."
                ),
                affected_rows=profile.duplicate_rows,
            ))

        for index, group in enumerate(profile.duplicate_columns):
            findings.append(Finding(
                id=f"duplicate-columns-{index}",
                code="duplicate_columns",
                title="Duplicate columns",
                severity="medium",
                description="These columns have identical values.",
                affected_columns=group,
                suggested_step=FindingAction(
                    type=StepType.drop_duplicate_columns,
                    reason="Remove columns with identical values",
                ),
            ))

        for column in profile.column_profiles:
            if column.null_count:
                findings.append(Finding(
                    id=f"missing-values:{column.name}",
                    code="missing_values",
                    title="Missing values",
                    severity="high" if column.null_pct >= 50 else "medium",
                    description=(
                        f"{column.null_count} of {profile.rows} rows ({column.null_pct:g}%) "
                        f"are missing a value in '{column.name}'. Choose a fill or leave them empty."
                    ),
                    column=column.name,
                    affected_rows=column.null_count,
                ))

            target = column.inferred_type
            if (target in CAST_TARGETS and column.type_confidence >= 0.9
                    and not is_identifier_name(column.name)):
                findings.append(Finding(
                    id=f"cast-type:{column.name}",
                    code="type_cast",
                    title=f"Convert '{column.name}' to {target}",
                    severity="low",
                    description=(
                        f"Values look like {target} data "
                        f"({column.type_confidence:.0%} confidence); review the preview before applying."
                    ),
                    column=column.name,
                    affected_rows=profile.rows - column.null_count,
                    examples=column.sample_values[:3],
                    suggested_step=FindingAction(
                        type=StepType.cast_type,
                        params={"column": column.name, "to": target},
                        reason=f"Convert '{column.name}' to {target}",
                    ),
                ))

        return findings
