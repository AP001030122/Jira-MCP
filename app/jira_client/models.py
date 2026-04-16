from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class JiraRequestOptions(BaseModel):
    expand: list[str] = Field(default_factory=list)
    headers: dict[str, str] = Field(default_factory=dict)
    params: dict[str, Any] = Field(default_factory=dict)


class JiraErrorPayload(BaseModel):
    errorMessages: list[str] = Field(default_factory=list)
    errors: dict[str, str] = Field(default_factory=dict)


class JiraPagination(BaseModel):
    startAt: int = 0
    maxResults: int = 50
    total: int | None = None
    isLast: bool | None = None

