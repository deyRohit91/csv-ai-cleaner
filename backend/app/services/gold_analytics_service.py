from app.exceptions.domain_errors import DatasetNotCleaned, DatasetNotFound
from app.repositories.contracts import GoldAnalyticsStorage
from app.repositories.file_repository import FileRepository
from app.repositories.metadata_repository import MetadataRepository
from app.schemas.analytics import GoldAggregateRequest


class GoldAnalyticsService:
    def __init__(
        self, files: FileRepository, meta: MetadataRepository, gold: GoldAnalyticsStorage
    ) -> None:
        self.files = files
        self.meta = meta
        self.gold = gold

    def _record(self, dataset_id: str) -> dict:
        record = self.meta.get_dataset(dataset_id)
        if record is None:
            raise DatasetNotFound()
        if record["status"] != "cleaned" or record.get("silver_table_version") is None:
            raise DatasetNotCleaned()
        return record

    def build(self, dataset_id: str) -> dict:
        record = self._record(dataset_id)
        return self.gold.build(
            dataset_id, self.files.clean_path(dataset_id), int(record["silver_table_version"])
        )

    def status(self, dataset_id: str) -> dict | None:
        record = self.meta.get_dataset(dataset_id)
        if record is None:
            raise DatasetNotFound()
        version = record.get("silver_table_version")
        if record["status"] != "cleaned" or version is None:
            return None
        return self.gold.status(dataset_id, int(version))

    def aggregate(self, dataset_id: str, request: GoldAggregateRequest) -> dict:
        record = self._record(dataset_id)
        return self.gold.aggregate(
            dataset_id,
            int(record["silver_table_version"]),
            group_by=request.group_by,
            column=request.column,
            aggregation=request.aggregation,
            limit=request.limit,
        )
