from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.models.common import RequestContext


class ToolInputBase(BaseModel):
    context: RequestContext


class ContextOnlyInput(ToolInputBase):
    pass


class SearchIssuesInput(ToolInputBase):
    jql: str = Field(min_length=1)
    start_at: int = Field(default=0, ge=0, alias="startAt")
    max_results: int = Field(default=50, ge=1, le=100, alias="maxResults")
    fields: list[str] = Field(default_factory=lambda: ["summary", "status", "issuetype", "assignee", "updated"])
    expand: list[str] = Field(default_factory=list)
    validate_query: bool = Field(default=True, alias="validateQuery")


class SearchIssuesWithFieldsInput(SearchIssuesInput):
    pass


class CountIssuesInput(ToolInputBase):
    jql: str = Field(min_length=1)


class GetRecentIssuesInput(ToolInputBase):
    assignee: str | None = None
    days: int = Field(default=7, ge=1, le=90)
    max_results: int = Field(default=20, ge=1, le=100, alias="maxResults")


class GetIssueInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")
    expand: list[str] = Field(default_factory=list)
    fields: list[str] | None = None


class CreateIssueInput(ToolInputBase):
    fields: dict[str, Any]
    update: dict[str, Any] | None = None


class BulkCreateIssuesInput(ToolInputBase):
    issues: list[CreateIssueInput] = Field(min_length=1, max_length=50)


class UpdateIssueInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")
    fields: dict[str, Any] | None = None
    update: dict[str, Any] | None = None
    notify_users: bool = Field(default=False, alias="notifyUsers")

    @model_validator(mode="after")
    def validate_has_mutation(self) -> "UpdateIssueInput":
        if not self.fields and not self.update:
            raise ValueError("At least one of fields or update must be provided.")
        return self


class TransitionIssueInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")
    transition_id: str = Field(min_length=1, alias="transitionId")
    fields: dict[str, Any] | None = None
    update: dict[str, Any] | None = None


class TransitionLookupInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")


class AddCommentInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")
    body: Any
    visibility: dict[str, str] | None = None


class UpdateCommentInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")
    comment_id: str = Field(min_length=1, alias="commentId")
    body: Any


class DeleteCommentInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")
    comment_id: str = Field(min_length=1, alias="commentId")


class AddAttachmentInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")
    filename: str = Field(min_length=1)
    content_type: str = Field(min_length=1, alias="contentType")
    content_base64: str = Field(min_length=1, alias="contentBase64")


class GetAttachmentsInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")


class DeleteAttachmentInput(ToolInputBase):
    attachment_id: str = Field(min_length=1, alias="attachmentId")


class BulkUpdateOperation(BaseModel):
    issue_id_or_key: str = Field(alias="issueIdOrKey")
    fields: dict[str, Any] | None = None
    update: dict[str, Any] | None = None
    transition_id: str | None = Field(default=None, alias="transitionId")
    comment: Any | None = None


class BulkUpdateInput(ToolInputBase):
    operations: list[BulkUpdateOperation] = Field(min_length=1, max_length=100)


class GetProjectMetadataInput(ToolInputBase):
    project_key: str = Field(min_length=1, alias="projectKey")
    expand: list[str] = Field(default_factory=lambda: ["description", "lead", "issueTypes", "projectKeys"])


class ProjectKeyInput(ToolInputBase):
    project_key: str = Field(min_length=1, alias="projectKey")


class UserLookupInput(ToolInputBase):
    account_id: str = Field(min_length=1, alias="accountId")


class SearchUsersInput(ToolInputBase):
    query: str = Field(min_length=1)
    max_results: int = Field(default=20, ge=1, le=100, alias="maxResults")


class IssuePermissionsInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")
    project_key: str | None = Field(default=None, alias="projectKey")


class SummarizeIssueInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")


class BuildContextInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")


class BuildProjectContextInput(ToolInputBase):
    project_key: str = Field(min_length=1, alias="projectKey")


class SmartJqlInput(ToolInputBase):
    request: str = Field(min_length=3)
    project_key: str | None = Field(default=None, alias="projectKey")


class ChangeHistoryAnalysisInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")


class IssueKeyInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")


class GetEpicIssuesInput(ToolInputBase):
    epic_key: str = Field(min_length=1, alias="epicKey")


class LinkIssuesInput(ToolInputBase):
    inward_issue_key: str = Field(min_length=1, alias="inwardIssueKey")
    outward_issue_key: str = Field(min_length=1, alias="outwardIssueKey")
    link_type: str = Field(min_length=1, alias="linkType")
    comment: Any | None = None


class AssignIssueInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")
    account_id: str = Field(min_length=1, alias="accountId")


class SetPriorityInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")
    priority_name: str = Field(min_length=1, alias="priorityName")


class SetDueDateInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")
    due_date: str = Field(min_length=1, alias="dueDate")


class LabelMutationInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")
    label: str = Field(min_length=1)


class IssueStatisticsInput(ToolInputBase):
    jql: str = Field(min_length=1)


class WorklogInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")


class OptimizeJqlInput(ToolInputBase):
    jql: str = Field(min_length=1)


class DetectBlockersInput(ToolInputBase):
    project_key: str = Field(min_length=1, alias="projectKey")


class FindStaleIssuesInput(ToolInputBase):
    days: int = Field(default=14, ge=1, le=365)
    project_key: str | None = Field(default=None, alias="projectKey")


class FindHighRiskIssuesInput(ToolInputBase):
    project_key: str | None = Field(default=None, alias="projectKey")


class AnalyzeIssueDependenciesInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")


class ImpactAnalysisInput(ToolInputBase):
    issue_id_or_key: str = Field(min_length=1, alias="issueIdOrKey")


class AuditLogQueryInput(ToolInputBase):
    action: str | None = None
    actor_id: str | None = Field(default=None, alias="actorId")
    resource_type: str | None = Field(default=None, alias="resourceType")
    limit: int = Field(default=50, ge=1, le=500)


class AgentActivityInput(ToolInputBase):
    agent_id: str = Field(min_length=1, alias="agentId")
    limit: int = Field(default=50, ge=1, le=500)


class ValidateActionComplianceInput(ToolInputBase):
    action: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)


class SimulateActionInput(ToolInputBase):
    action: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)


class RateLimitStatusInput(ToolInputBase):
    agent_id: str = Field(min_length=1, alias="agentId")
