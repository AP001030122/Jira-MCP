from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class MCPAction(str, Enum):
    SEARCH_ISSUES = "search_issues"
    SEARCH_ISSUES_WITH_FIELDS = "search_issues_with_fields"
    COUNT_ISSUES = "count_issues"
    GET_RECENT_ISSUES = "get_recent_issues"
    GET_ISSUE = "get_issue"
    GET_ISSUE_BY_KEY = "get_issue_by_key"
    GET_ISSUE_DETAILS_EXPANDED = "get_issue_details_expanded"
    GET_ISSUE_CHANGELOG = "get_issue_changelog"
    GET_ISSUE_COMMENTS = "get_issue_comments"
    CREATE_ISSUE = "create_issue"
    BULK_CREATE_ISSUES = "bulk_create_issues"
    UPDATE_ISSUE = "update_issue"
    TRANSITION_ISSUE = "transition_issue"
    GET_AVAILABLE_TRANSITIONS = "get_available_transitions"
    VALIDATE_TRANSITION = "validate_transition"
    ADD_COMMENT = "add_comment"
    UPDATE_COMMENT = "update_comment"
    DELETE_COMMENT = "delete_comment"
    ADD_ATTACHMENT = "add_attachment"
    GET_ATTACHMENTS = "get_attachments"
    DELETE_ATTACHMENT = "delete_attachment"
    BULK_UPDATE = "bulk_update"
    GET_PROJECT_METADATA = "get_project_metadata"
    GET_PROJECT = "get_project"
    LIST_PROJECTS = "list_projects"
    GET_PROJECT_COMPONENTS = "get_project_components"
    GET_PROJECT_VERSIONS = "get_project_versions"
    GET_PROJECT_ROLES = "get_project_roles"
    GET_USER = "get_user"
    SEARCH_USERS = "search_users"
    GET_MY_PERMISSIONS = "get_my_permissions"
    GET_ISSUE_PERMISSIONS = "get_issue_permissions"
    GET_ISSUE_HIERARCHY = "get_issue_hierarchy"
    GET_EPIC_ISSUES = "get_epic_issues"
    GET_SUBTASKS = "get_subtasks"
    GET_LINKED_ISSUES = "get_linked_issues"
    LINK_ISSUES = "link_issues"
    ASSIGN_ISSUE = "assign_issue"
    SET_PRIORITY = "set_priority"
    SET_DUE_DATE = "set_due_date"
    ADD_LABEL = "add_label"
    REMOVE_LABEL = "remove_label"
    GET_ISSUE_STATISTICS = "get_issue_statistics"
    GET_WORKLOG = "get_worklog"
    GENERATE_JQL = "generate_jql_from_prompt"
    OPTIMIZE_JQL = "optimize_jql"
    DETECT_BLOCKERS = "detect_blockers"
    FIND_STALE_ISSUES = "find_stale_issues"
    FIND_HIGH_RISK_ISSUES = "find_high_risk_issues"
    BUILD_ISSUE_CONTEXT = "build_issue_context"
    BUILD_PROJECT_CONTEXT = "build_project_context"
    SUMMARIZE_ISSUE = "summarize_issue"
    ANALYZE_ISSUE_DEPENDENCIES = "analyze_issue_dependencies"
    IMPACT_ANALYSIS = "impact_analysis"
    AUDIT_LOG_QUERY = "audit_log_query"
    GET_TOOL_USAGE_METRICS = "get_tool_usage_metrics"
    GET_AGENT_ACTIVITY = "get_agent_activity"
    VALIDATE_ACTION_COMPLIANCE = "validate_action_compliance"
    SIMULATE_ACTION = "simulate_action"
    RATE_LIMIT_STATUS = "rate_limit_status"


class RequestContext(BaseModel):
    tenant_id: str
    actor_id: str
    actor_roles: list[str] = Field(default_factory=list)
    correlation_id: str
    user_agent: str = "mcp-agent"
    trace_id: str | None = None


class AuditEvent(BaseModel):
    action: MCPAction
    tenant_id: str
    actor_id: str
    resource_type: str
    resource_id: str | None = None
    success: bool
    details: dict[str, Any] = Field(default_factory=dict)
    occurred_at: datetime = Field(default_factory=utc_now)


class PaginatedResult(BaseModel):
    items: list[dict[str, Any]]
    start_at: int = 0
    max_results: int = 50
    total: int | None = None
    is_last: bool | None = None
