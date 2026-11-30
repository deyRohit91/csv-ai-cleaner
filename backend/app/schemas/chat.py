from pydantic import BaseModel, Field, field_validator

from app.schemas.plan import CleaningPlan


class ChatRequest(BaseModel):
    message: str = Field(max_length=1000)

    @field_validator("message")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("message cannot be empty")
        return value


class TokenUsage(BaseModel):
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cached: bool = False
    reasoning_tokens: int | None = None


class ChatMessage(BaseModel):
    id: int
    role: str
    content: str
    plan_version: int | None = None
    created_at: str
    token_usage: TokenUsage | None = None


class ChatResponse(BaseModel):
    reply: str
    changed: bool
    applied: list[str]
    rejected: list[str]
    plan: CleaningPlan
    token_usage: TokenUsage | None = None