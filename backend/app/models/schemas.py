from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    conversation_id: str | None = None
    retrieval_strategy: Literal["hybrid", "dense", "lexical"] = "hybrid"

    @field_validator("query", mode="before")
    @classmethod
    def strip_query(cls, value):
        return value.strip() if isinstance(value, str) else value


class Source(BaseModel):
    title: str
    url: str
    snippet: str
    score: float | None = None
    source_score: float | None = None
    quality_score: float | None = None
    quality_label: str | None = None
    source_type: str | None = None
    source_type_label: str | None = None
    citation_index: int | None = None
    retrieval_method: Literal["hybrid", "dense", "lexical"] | None = None
    lexical_score: float | None = None
    dense_score: float | None = None
    fusion_score: float | None = None


class HistoryMessage(BaseModel):
    role: str
    content: str
    sources: list[Source] | None = None
    diagnostics: dict[str, Any] | None = None


class ConversationResponse(BaseModel):
    id: str
    share_id: str
    title: str
    created_at: str
    is_favorite: bool
    messages: list[HistoryMessage]


class ConversationListItem(BaseModel):
    id: str
    share_id: str
    title: str
    created_at: str
    is_favorite: bool


class FavoriteRequest(BaseModel):
    is_favorite: bool
