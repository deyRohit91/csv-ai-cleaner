from fastapi import APIRouter, Depends, Response

from app.core.dependencies import get_chat_service, get_meta_repo
from app.exceptions.domain_errors import DatasetNotFound
from app.repositories.metadata_repository import MetadataRepository
from app.schemas.chat import ChatMessage, ChatRequest, ChatResponse
from app.services.chat_service import ChatService

router = APIRouter(prefix="/datasets/{dataset_id}/chat", tags=["chat"])


@router.post("", response_model=ChatResponse)
def send_message(dataset_id: str, body: ChatRequest, service: ChatService = Depends(get_chat_service)):
    return service.chat(dataset_id, body.message)


@router.get("", response_model=list[ChatMessage])
def chat_history(dataset_id: str, meta: MetadataRepository = Depends(get_meta_repo)):
    if meta.get_dataset(dataset_id) is None:
        raise DatasetNotFound()
    return meta.list_chat_messages(dataset_id)


@router.delete("", status_code=204)
def clear_chat(dataset_id: str, meta: MetadataRepository = Depends(get_meta_repo)):
    if meta.get_dataset(dataset_id) is None:
        raise DatasetNotFound()
    meta.clear_chat(dataset_id)
    return Response(status_code=204)