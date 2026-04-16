from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class JiraIssueReference(BaseModel):
    id: str | None = None
    key: str | None = None
    self_url: str | None = Field(default=None, alias="self")


class JiraIssue(BaseModel):
    id: str
    key: str
    fields: dict[str, Any] = Field(default_factory=dict)
    rendered_fields: dict[str, Any] | None = None
    changelog: dict[str, Any] | None = None


class JiraComment(BaseModel):
    id: str
    body: Any
    author: dict[str, Any] | None = None
    created: str | None = None
    updated: str | None = None


class JiraProject(BaseModel):
    id: str | None = None
    key: str
    name: str | None = None
    project_type_key: str | None = None
    issue_types: list[dict[str, Any]] = Field(default_factory=list)
    roles: dict[str, str] = Field(default_factory=dict)


class JiraTransition(BaseModel):
    id: str
    name: str
    to: dict[str, Any] | None = None


class JiraSearchResponse(BaseModel):
    startAt: int = 0
    maxResults: int = 50
    total: int = 0
    issues: list[JiraIssue] = Field(default_factory=list)

