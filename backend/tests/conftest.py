import pytest
from fastapi.testclient import TestClient

from app.ai.llm import LLMCall, LLMClient, LLMTokenUsage
from app.core.dependencies import get_file_repo, get_llm, get_meta_repo
from app.main import app
from app.repositories.file_repository import FileRepository
from app.repositories.metadata_repository import MetadataRepository


class FakeLLM(LLMClient):
    """Returns queued answers, so tests never call a real AI."""

    model = "fake-model"

    def __init__(self) -> None:
        self.responses: list[dict] = []
        self.calls: list[tuple[str, str]] = []

    def chat_json(self, system: str, user: str) -> dict:
        self.calls.append((system, user))
        if not self.responses:
            raise AssertionError("FakeLLM has no queued response")
        return self.responses.pop(0)

    def chat_json_with_usage(self, system: str, user: str) -> LLMCall:
        return LLMCall(
            self.chat_json(system, user),
            LLMTokenUsage(
                input_tokens=17,
                output_tokens=5,
                total_tokens=22,
                reasoning_tokens=2,
            ),
        )


@pytest.fixture()
def llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture()
def client(tmp_path, llm):
    files = FileRepository(tmp_path / "data")
    meta = MetadataRepository(tmp_path / "data" / "metadata.db")
    app.dependency_overrides[get_file_repo] = lambda: files
    app.dependency_overrides[get_meta_repo] = lambda: meta
    app.dependency_overrides[get_llm] = lambda: llm
    yield TestClient(app)
    app.dependency_overrides.clear()