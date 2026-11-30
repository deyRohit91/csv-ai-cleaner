from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse

from app.core.dependencies import get_dataset_service
from app.schemas.dataset import (
    DataInspectionRequest,
    DataInspectionResult,
    DataPage,
    DatasetDetail,
    DatasetOut,
    ManualEditRequest,
    ManualEditResponse,
)
from app.services.dataset_service import DatasetService

router = APIRouter(prefix="/datasets", tags=["datasets"])


@router.post("", response_model=DatasetDetail, status_code=201)
def upload_dataset(file: UploadFile = File(...), service: DatasetService = Depends(get_dataset_service)):
    return service.upload(file.filename or "upload.csv", file.file)


@router.get("", response_model=list[DatasetOut])
def list_datasets(service: DatasetService = Depends(get_dataset_service)):
    return service.list()


@router.get("/{dataset_id}", response_model=DatasetDetail)
def get_dataset(dataset_id: str, service: DatasetService = Depends(get_dataset_service)):
    return service.get_detail(dataset_id)


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: str, service: DatasetService = Depends(get_dataset_service)):
    service.delete(dataset_id)
    return Response(status_code=204)


@router.get("/{dataset_id}/data", response_model=DataPage)
def get_data(dataset_id: str, source: Literal["raw", "clean"] = "raw", offset: int = 0, limit: int = 100,
             service: DatasetService = Depends(get_dataset_service)):
    return service.get_data(dataset_id, source, offset, limit)


@router.post("/{dataset_id}/inspect", response_model=DataInspectionResult)
def inspect_dataset(
    dataset_id: str,
    request: DataInspectionRequest,
    service: DatasetService = Depends(get_dataset_service),
):
    return service.inspect(dataset_id, request.expression, request.source)


@router.post("/{dataset_id}/manual-edit", response_model=ManualEditResponse)
def compile_manual_edit(
    dataset_id: str,
    request: ManualEditRequest,
    service: DatasetService = Depends(get_dataset_service),
):
    return service.manual_edit(dataset_id, request.expression)


@router.get("/{dataset_id}/download")
def download_clean(
    dataset_id: str,
    filename: str | None = Query(default=None, max_length=180),
    service: DatasetService = Depends(get_dataset_service),
):
    path, default_filename = service.download_info(dataset_id)
    if filename is not None:
        filename = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
        filename = "".join(
            "_" if ord(char) < 32 or char in '<>:"|?*' else char
            for char in filename
        ).rstrip(". ")
        if not filename:
            raise HTTPException(status_code=422, detail="A valid CSV filename is required.")
        if not filename.lower().endswith(".csv"):
            filename += ".csv"
    else:
        filename = default_filename
    return FileResponse(path, media_type="text/csv", filename=filename)


@router.get("/{dataset_id}/rejected-rows/download")
def download_rejected(dataset_id: str, service: DatasetService = Depends(get_dataset_service)):
    path, filename = service.rejected_download_info(dataset_id)
    return FileResponse(path, media_type="text/csv", filename=filename)