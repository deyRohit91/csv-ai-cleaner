from functools import lru_cache

from fastapi import Depends

from app.ai.groq_client import GroqClient
from app.ai.llm import CachingLLM, DisabledLLM, LLMClient
from app.core.config import settings
from app.engines.pandas_engine import PandasEngine
from app.repositories.delta_repository import SparkDeltaRepository
from app.repositories.duckdb_repository import DuckDBGoldRepository
from app.repositories.file_repository import FileRepository
from app.repositories.metadata_repository import MetadataRepository
from app.services.ai_planner_service import AIPlannerService
from app.services.assessment_service import AssessmentService
from app.services.chat_service import ChatService
from app.services.cleaning_service import CleaningService
from app.services.column_service import ColumnService
from app.services.dataset_service import DatasetService
from app.services.finding_service import FindingService
from app.services.gold_analytics_service import GoldAnalyticsService
from app.services.plan_service import PlanService
from app.services.planning_service import PlanningService
from app.services.profiling_service import ProfilingService
from app.services.quality_service import QualityService
from app.services.row_view_service import RowViewService
from app.services.run_service import RunService
from app.services.text_analytics_service import TextAnalyticsService


@lru_cache
def get_file_repo() -> FileRepository:
    return FileRepository(settings.data_dir)


@lru_cache
def get_meta_repo() -> MetadataRepository:
    return MetadataRepository(settings.db_path)

def get_delta_repo(files: FileRepository = Depends(get_file_repo)) -> SparkDeltaRepository:
    return SparkDeltaRepository(files.base_dir)


def get_duckdb_gold_repo(files: FileRepository = Depends(get_file_repo)) -> DuckDBGoldRepository:
    return DuckDBGoldRepository(files.base_dir)


@lru_cache
def get_llm() -> LLMClient:
    if not settings.ai_enabled:
        return DisabledLLM()
    client = GroqClient(
        settings.groq_api_key,
        settings.groq_model,
        settings.groq_base_url,
        settings.ai_timeout_seconds,
        reasoning_effort=settings.groq_reasoning_effort,
    )
    return CachingLLM(client, settings.ai_cache_items)


def get_dataset_service(
    files: FileRepository = Depends(get_file_repo),
    meta: MetadataRepository = Depends(get_meta_repo),
    tables: SparkDeltaRepository = Depends(get_delta_repo),
) -> DatasetService:
    return DatasetService(
        files, meta, ProfilingService(), QualityService(), AssessmentService(), PlanningService(), tables,
        PandasEngine(),
    )


def get_finding_service(
    meta: MetadataRepository = Depends(get_meta_repo),
) -> FindingService:
    return FindingService(meta)


def get_plan_service(
    files: FileRepository = Depends(get_file_repo),
    meta: MetadataRepository = Depends(get_meta_repo),
) -> PlanService:
    return PlanService(files, meta, PlanningService())


def get_cleaning_service(
    files: FileRepository = Depends(get_file_repo),
    meta: MetadataRepository = Depends(get_meta_repo),
    tables: SparkDeltaRepository = Depends(get_delta_repo),
) -> CleaningService:
    return CleaningService(files, meta, PandasEngine(), QualityService(), tables)


def get_run_service(
    meta: MetadataRepository = Depends(get_meta_repo),
    cleaning: CleaningService = Depends(get_cleaning_service),
) -> RunService:
    return RunService(meta, cleaning)


def get_gold_analytics_service(
    files: FileRepository = Depends(get_file_repo),
    meta: MetadataRepository = Depends(get_meta_repo),
    gold: DuckDBGoldRepository = Depends(get_duckdb_gold_repo),
) -> GoldAnalyticsService:
    return GoldAnalyticsService(files, meta, gold)


def get_row_view_service(
    files: FileRepository = Depends(get_file_repo),
    meta: MetadataRepository = Depends(get_meta_repo),
) -> RowViewService:
    return RowViewService(files, meta, PandasEngine())


def get_ai_planner_service(
    files: FileRepository = Depends(get_file_repo),
    meta: MetadataRepository = Depends(get_meta_repo),
    llm: LLMClient = Depends(get_llm),
    plans: PlanService = Depends(get_plan_service),
) -> AIPlannerService:
    return AIPlannerService(files, meta, PlanningService(), llm, plans)


def get_chat_service(
    meta: MetadataRepository = Depends(get_meta_repo),
    llm: LLMClient = Depends(get_llm),
    plans: PlanService = Depends(get_plan_service),
    row_view: RowViewService = Depends(get_row_view_service),
) -> ChatService:
    return ChatService(meta, llm, plans, row_view)


def get_text_service(row_view: RowViewService = Depends(get_row_view_service)) -> TextAnalyticsService:
    return TextAnalyticsService(row_view)


def get_column_service(
    meta: MetadataRepository = Depends(get_meta_repo),
    llm: LLMClient = Depends(get_llm),
    plans: PlanService = Depends(get_plan_service),
    row_view: RowViewService = Depends(get_row_view_service),
) -> ColumnService:
    return ColumnService(meta, llm, plans, row_view)