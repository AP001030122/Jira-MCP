from __future__ import annotations

import logging
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP

from app.auth.providers import AuthProviderFactory
from app.auth.vault import InMemorySecretVault
from app.cache.redis_cache import RedisCache
from app.config import AppSettings
from app.jira_client.base import JiraV2Client
from app.jira_client.errors import JiraAuthenticationError, JiraAuthorizationError, JiraClientError, JiraRateLimitError, JiraServerError, JiraValidationError
from app.observability.logging import configure_logging
from app.observability.metrics import MetricsRegistry
from app.observability.tracing import configure_tracing
from app.rbac.policy import RBACPolicy
from app.schemas.tool_inputs import (
    AddAttachmentInput,
    AddCommentInput,
    AgentActivityInput,
    AnalyzeIssueDependenciesInput,
    AuditLogQueryInput,
    AssignIssueInput,
    BuildContextInput,
    BuildProjectContextInput,
    CountIssuesInput,
    BulkUpdateInput,
    BulkCreateIssuesInput,
    ChangeHistoryAnalysisInput,
    ContextOnlyInput,
    CreateIssueInput,
    DeleteAttachmentInput,
    DeleteCommentInput,
    DetectBlockersInput,
    FindHighRiskIssuesInput,
    FindStaleIssuesInput,
    GetAttachmentsInput,
    GetEpicIssuesInput,
    GetIssueInput,
    GetRecentIssuesInput,
    GetProjectMetadataInput,
    ImpactAnalysisInput,
    IssueKeyInput,
    IssuePermissionsInput,
    IssueStatisticsInput,
    LabelMutationInput,
    LinkIssuesInput,
    OptimizeJqlInput,
    ProjectKeyInput,
    RateLimitStatusInput,
    SearchIssuesWithFieldsInput,
    SearchUsersInput,
    SetDueDateInput,
    SetPriorityInput,
    SearchIssuesInput,
    SmartJqlInput,
    SummarizeIssueInput,
    SimulateActionInput,
    TransitionLookupInput,
    TransitionIssueInput,
    UpdateCommentInput,
    UpdateIssueInput,
    UserLookupInput,
    ValidateActionComplianceInput,
    WorklogInput,
)
from app.schemas.tool_outputs import MCPStructuredError, MCPToolResponse
from app.services.jira_service import JiraService


def build_service(settings: AppSettings) -> JiraService:
    configure_logging(settings.observability.log_level)
    configure_tracing(settings.observability.service_name)
    metrics = MetricsRegistry()
    http_client = httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0))
    auth_factory = AuthProviderFactory(http_client, InMemorySecretVault())
    client = JiraV2Client(http_client, auth_factory, metrics=metrics)
    cache = RedisCache(settings.redis)
    rbac = RBACPolicy()
    return JiraService(
        client=client,
        tenants={tenant.tenant_id: tenant for tenant in settings.tenants},
        rbac=rbac,
        cache=cache,
        logger=logging.getLogger("jira_mcp.audit"),
    )


def _map_error(exc: Exception) -> MCPStructuredError:
    if isinstance(exc, JiraValidationError):
        return MCPStructuredError(code="jira.validation_error", message=str(exc), retryable=False, details=exc.details)
    if isinstance(exc, JiraAuthenticationError):
        return MCPStructuredError(code="jira.authentication_error", message=str(exc), retryable=False, details=exc.details)
    if isinstance(exc, JiraAuthorizationError):
        return MCPStructuredError(code="jira.authorization_error", message=str(exc), retryable=False, details=exc.details)
    if isinstance(exc, JiraRateLimitError):
        return MCPStructuredError(code="jira.rate_limited", message=str(exc), retryable=True, details=exc.details)
    if isinstance(exc, JiraServerError):
        return MCPStructuredError(code="jira.server_error", message=str(exc), retryable=True, details=exc.details)
    if isinstance(exc, JiraClientError):
        return MCPStructuredError(code="jira.client_error", message=str(exc), retryable=False, details=exc.details)
    return MCPStructuredError(code="mcp.internal_error", message=str(exc), retryable=False, details={})


def create_mcp_server(settings: AppSettings | None = None) -> FastMCP:
    resolved_settings = settings or AppSettings()
    service = build_service(resolved_settings)
    server = FastMCP("jira-mcp-v2")

    async def execute(handler: Any, payload: Any) -> dict[str, Any]:
        try:
            result = await handler(payload)
            return MCPToolResponse(content=result).model_dump(mode="json")
        except Exception as exc:  # noqa: BLE001
            return {"error": _map_error(exc).model_dump(mode="json")}

    @server.tool()
    async def search_issues(payload: SearchIssuesInput) -> dict[str, Any]:
        return await execute(service.search_issues, payload)

    @server.tool()
    async def search_issues_with_fields(payload: SearchIssuesWithFieldsInput) -> dict[str, Any]:
        return await execute(service.search_issues_with_fields, payload)

    @server.tool()
    async def count_issues(payload: CountIssuesInput) -> dict[str, Any]:
        return await execute(service.count_issues, payload)

    @server.tool()
    async def get_recent_issues(payload: GetRecentIssuesInput) -> dict[str, Any]:
        return await execute(service.get_recent_issues, payload)

    @server.tool()
    async def get_issue(payload: GetIssueInput) -> dict[str, Any]:
        return await execute(service.get_issue, payload)

    @server.tool()
    async def get_issue_by_key(payload: GetIssueInput) -> dict[str, Any]:
        return await execute(service.get_issue_by_key, payload)

    @server.tool()
    async def get_issue_details_expanded(payload: GetIssueInput) -> dict[str, Any]:
        return await execute(service.get_issue_details_expanded, payload)

    @server.tool()
    async def get_issue_changelog(payload: GetIssueInput) -> dict[str, Any]:
        return await execute(service.get_issue_changelog, payload)

    @server.tool()
    async def get_issue_comments(payload: GetIssueInput) -> dict[str, Any]:
        return await execute(service.get_issue_comments, payload)

    @server.tool()
    async def create_issue(payload: CreateIssueInput) -> dict[str, Any]:
        return await execute(service.create_issue, payload)

    @server.tool()
    async def bulk_create_issues(payload: BulkCreateIssuesInput) -> dict[str, Any]:
        return await execute(service.bulk_create_issues, payload)

    @server.tool()
    async def update_issue(payload: UpdateIssueInput) -> dict[str, Any]:
        return await execute(service.update_issue, payload)

    @server.tool()
    async def transition_issue(payload: TransitionIssueInput) -> dict[str, Any]:
        return await execute(service.transition_issue, payload)

    @server.tool()
    async def get_available_transitions(payload: TransitionLookupInput) -> dict[str, Any]:
        return await execute(service.get_available_transitions, payload)

    @server.tool()
    async def validate_transition(payload: TransitionIssueInput) -> dict[str, Any]:
        return await execute(service.validate_transition, payload)

    @server.tool()
    async def add_comment(payload: AddCommentInput) -> dict[str, Any]:
        return await execute(service.add_comment, payload)

    @server.tool()
    async def update_comment(payload: UpdateCommentInput) -> dict[str, Any]:
        return await execute(service.update_comment, payload)

    @server.tool()
    async def delete_comment(payload: DeleteCommentInput) -> dict[str, Any]:
        return await execute(service.delete_comment, payload)

    @server.tool()
    async def add_attachment(payload: AddAttachmentInput) -> dict[str, Any]:
        return await execute(service.add_attachment, payload)

    @server.tool()
    async def get_attachments(payload: GetAttachmentsInput) -> dict[str, Any]:
        return await execute(service.get_attachments, payload)

    @server.tool()
    async def delete_attachment(payload: DeleteAttachmentInput) -> dict[str, Any]:
        return await execute(service.delete_attachment, payload)

    @server.tool()
    async def bulk_update(payload: BulkUpdateInput) -> dict[str, Any]:
        return await execute(service.bulk_update, payload)

    @server.tool()
    async def get_project_metadata(payload: GetProjectMetadataInput) -> dict[str, Any]:
        return await execute(service.get_project_metadata, payload)

    @server.tool()
    async def get_project(payload: ProjectKeyInput) -> dict[str, Any]:
        return await execute(service.get_project, payload)

    @server.tool()
    async def list_projects(payload: ContextOnlyInput) -> dict[str, Any]:
        return await execute(service.list_projects, payload)

    @server.tool()
    async def get_project_components(payload: ProjectKeyInput) -> dict[str, Any]:
        return await execute(service.get_project_components, payload)

    @server.tool()
    async def get_project_versions(payload: ProjectKeyInput) -> dict[str, Any]:
        return await execute(service.get_project_versions, payload)

    @server.tool()
    async def get_project_roles(payload: ProjectKeyInput) -> dict[str, Any]:
        return await execute(service.get_project_roles, payload)

    @server.tool()
    async def get_user(payload: UserLookupInput) -> dict[str, Any]:
        return await execute(service.get_user, payload)

    @server.tool()
    async def search_users(payload: SearchUsersInput) -> dict[str, Any]:
        return await execute(service.search_users, payload)

    @server.tool()
    async def get_my_permissions(payload: ContextOnlyInput) -> dict[str, Any]:
        return await execute(service.get_my_permissions, payload)

    @server.tool()
    async def get_issue_permissions(payload: IssuePermissionsInput) -> dict[str, Any]:
        return await execute(service.get_issue_permissions, payload)

    @server.tool()
    async def summarize_issue(payload: SummarizeIssueInput) -> dict[str, Any]:
        return await execute(service.summarize_issue, payload)

    @server.tool()
    async def build_context(payload: BuildContextInput) -> dict[str, Any]:
        return await execute(service.build_context, payload)

    @server.tool()
    async def build_project_context(payload: BuildProjectContextInput) -> dict[str, Any]:
        return await execute(service.build_project_context, payload)

    @server.tool()
    async def smart_jql_generator(payload: SmartJqlInput) -> dict[str, Any]:
        return await execute(service.smart_jql, payload)

    @server.tool()
    async def optimize_jql(payload: OptimizeJqlInput) -> dict[str, Any]:
        return await execute(service.optimize_jql, payload)

    @server.tool()
    async def get_issue_hierarchy(payload: IssueKeyInput) -> dict[str, Any]:
        return await execute(service.get_issue_hierarchy, payload)

    @server.tool()
    async def get_epic_issues(payload: GetEpicIssuesInput) -> dict[str, Any]:
        return await execute(service.get_epic_issues, payload)

    @server.tool()
    async def get_subtasks(payload: IssueKeyInput) -> dict[str, Any]:
        return await execute(service.get_subtasks, payload)

    @server.tool()
    async def get_linked_issues(payload: IssueKeyInput) -> dict[str, Any]:
        return await execute(service.get_linked_issues, payload)

    @server.tool()
    async def link_issues(payload: LinkIssuesInput) -> dict[str, Any]:
        return await execute(service.link_issues, payload)

    @server.tool()
    async def assign_issue(payload: AssignIssueInput) -> dict[str, Any]:
        return await execute(service.assign_issue, payload)

    @server.tool()
    async def set_priority(payload: SetPriorityInput) -> dict[str, Any]:
        return await execute(service.set_priority, payload)

    @server.tool()
    async def set_due_date(payload: SetDueDateInput) -> dict[str, Any]:
        return await execute(service.set_due_date, payload)

    @server.tool()
    async def add_label(payload: LabelMutationInput) -> dict[str, Any]:
        return await execute(service.add_label, payload)

    @server.tool()
    async def remove_label(payload: LabelMutationInput) -> dict[str, Any]:
        return await execute(service.remove_label, payload)

    @server.tool()
    async def get_issue_statistics(payload: IssueStatisticsInput) -> dict[str, Any]:
        return await execute(service.get_issue_statistics, payload)

    @server.tool()
    async def get_worklog(payload: WorklogInput) -> dict[str, Any]:
        return await execute(service.get_worklog, payload)

    @server.tool()
    async def detect_blockers(payload: DetectBlockersInput) -> dict[str, Any]:
        return await execute(service.detect_blockers, payload)

    @server.tool()
    async def find_stale_issues(payload: FindStaleIssuesInput) -> dict[str, Any]:
        return await execute(service.find_stale_issues, payload)

    @server.tool()
    async def find_high_risk_issues(payload: FindHighRiskIssuesInput) -> dict[str, Any]:
        return await execute(service.find_high_risk_issues, payload)

    @server.tool()
    async def analyze_change_history(payload: ChangeHistoryAnalysisInput) -> dict[str, Any]:
        return await execute(service.analyze_change_history, payload)

    @server.tool()
    async def analyze_issue_dependencies(payload: AnalyzeIssueDependenciesInput) -> dict[str, Any]:
        return await execute(service.analyze_issue_dependencies, payload)

    @server.tool()
    async def impact_analysis(payload: ImpactAnalysisInput) -> dict[str, Any]:
        return await execute(service.impact_analysis, payload)

    @server.tool()
    async def audit_log_query(payload: AuditLogQueryInput) -> dict[str, Any]:
        return await execute(service.audit_log_query, payload)

    @server.tool()
    async def get_tool_usage_metrics(payload: ContextOnlyInput) -> dict[str, Any]:
        return await execute(service.get_tool_usage_metrics, payload)

    @server.tool()
    async def get_agent_activity(payload: AgentActivityInput) -> dict[str, Any]:
        return await execute(service.get_agent_activity, payload)

    @server.tool()
    async def validate_action_compliance(payload: ValidateActionComplianceInput) -> dict[str, Any]:
        return await execute(service.validate_action_compliance, payload)

    @server.tool()
    async def simulate_action(payload: SimulateActionInput) -> dict[str, Any]:
        return await execute(service.simulate_action, payload)

    @server.tool()
    async def rate_limit_status(payload: RateLimitStatusInput) -> dict[str, Any]:
        return await execute(service.rate_limit_status, payload)

    @server.resource("issue://{tenant_id}/{issue_id_or_key}")
    async def issue_resource(tenant_id: str, issue_id_or_key: str) -> dict[str, Any]:
        payload = GetIssueInput(
            context={
                "tenant_id": tenant_id,
                "actor_id": "resource-reader",
                "actor_roles": ["jira_reader"],
                "correlation_id": f"resource-{issue_id_or_key}",
            },
            issueIdOrKey=issue_id_or_key,
            expand=["renderedFields", "changelog"],
        )
        return await service.get_issue(payload)

    @server.resource("project://{tenant_id}/{project_key}")
    async def project_resource(tenant_id: str, project_key: str) -> dict[str, Any]:
        payload = GetProjectMetadataInput(
            context={
                "tenant_id": tenant_id,
                "actor_id": "resource-reader",
                "actor_roles": ["jira_reader"],
                "correlation_id": f"project-{project_key}",
            },
            projectKey=project_key,
        )
        return await service.get_project_metadata(payload)

    @server.resource("user://{tenant_id}/{account_id}")
    async def user_resource(tenant_id: str, account_id: str) -> dict[str, Any]:
        tenant = service._tenant(tenant_id)  # Intentional internal reuse for resource assembly.
        return await service._client.get_user(tenant, account_id)

    @server.resource("workflow://{tenant_id}/{issue_id_or_key}")
    async def workflow_resource(tenant_id: str, issue_id_or_key: str) -> dict[str, Any]:
        tenant = service._tenant(tenant_id)  # Intentional internal reuse for resource assembly.
        return await service._client.get_workflow_metadata(tenant, issue_id_or_key)

    @server.resource("comments://{tenant_id}/{issue_id_or_key}")
    async def comments_resource(tenant_id: str, issue_id_or_key: str) -> dict[str, Any]:
        tenant = service._tenant(tenant_id)
        comments = await service._client.get_comments(tenant, issue_id_or_key)
        return {"comments": [item.model_dump(mode="json") for item in comments]}

    @server.resource("attachments://{tenant_id}/{issue_id_or_key}")
    async def attachments_resource(tenant_id: str, issue_id_or_key: str) -> dict[str, Any]:
        issue = await service.get_issue(
            GetIssueInput(
                context={
                    "tenant_id": tenant_id,
                    "actor_id": "resource-reader",
                    "actor_roles": ["jira_reader"],
                    "correlation_id": f"attachments-{issue_id_or_key}",
                },
                issueIdOrKey=issue_id_or_key,
                fields=["attachment"],
            )
        )
        return {"attachments": issue.get("fields", {}).get("attachment", [])}

    return server


def main() -> None:
    server = create_mcp_server()
    server.run()


if __name__ == "__main__":
    main()
