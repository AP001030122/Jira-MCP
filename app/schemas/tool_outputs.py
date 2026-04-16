from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class MCPToolResponse(BaseModel):
    content: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)


class MCPStructuredError(BaseModel):
    code: str
    message: str
    retryable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)

