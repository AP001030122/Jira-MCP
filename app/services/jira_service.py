from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from app.cache.redis_cache import RedisCache
from app.config import TenantConfig
from app.jira_client.base import JiraV2Client
from app.models.common import AuditEvent, MCPAction, RequestContext
from app.rbac.policy import RBACPolicy
from app.schemas.tool_inputs import (
    AddAttachmentInput,
    AddCommentInput,
    BuildContextInput,
    BulkUpdateInput,
    ChangeHistoryAnalysisInput,
    CreateIssueInput,
    GetIssueInput,
    GetProjectMetadataInput,
    SearchIssuesInput,
    SmartJqlInput,
    SummarizeIssueInput,
    TransitionIssueInput,
    UpdateIssueInput,
)
from app.services.ai_features import AIFeatureService


class JiraService:
    def __init__(
        self,
        client: JiraV2Client,
        tenants: dict[str, TenantConfig],
        rbac: RBACPolicy,
        cache: RedisCache,
        logger: logging.Logger | None = None,
        ai_features: AIFeatureService | None = None,
    ) -> None:
        self._client = client
        self._tenants = tenants
        self._rbac = rbac
        self._cache = cache
        self._logger = logger or logging.getLogger("jira_mcp.audit")
        self._ai = ai_features or AIFeatureService()
        self._audit_events: list[AuditEvent] = []
        self._tool_usage: Counter[str] = Counter()
        self._rate_limits: dict[str, dict[str, Any]] = {}

    def _tenant(self, tenant_id: str) -> TenantConfig:
        tenant = self._tenants.get(tenant_id)
        if not tenant:
            raise ValueError(f"Unknown tenant: {tenant_id}")
        return tenant

    async def _audit(self, event: AuditEvent) -> None:
        self._audit_events.append(event)
        self._tool_usage[event.action.value] += 1
        bucket = self._rate_limits.setdefault(event.actor_id, {"count": 0, "lastActionAt": None})
        bucket["count"] += 1
        bucket["lastActionAt"] = event.occurred_at.isoformat()
        self._logger.info("mcp_audit", extra={"event": event.model_dump(mode="json")})

    def _cache_key(self, tenant_id: str, scope: str, payload: dict[str, Any]) -> str:
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
        return f"tenant:{tenant_id}:{scope}:{digest}"

    def _authorize(self, context: RequestContext, action: MCPAction) -> None:
        self._rbac.authorize(context, action)

    def _assert_project_allowed(self, tenant: TenantConfig, project_key: str | None) -> None:
        if tenant.allowed_projects and project_key and project_key not in tenant.allowed_projects:
            raise ValueError(f"Project {project_key} is not enabled for tenant {tenant.tenant_id}")

    async def search_issues(self, payload: SearchIssuesInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.SEARCH_ISSUES)
        tenant = self._tenant(payload.context.tenant_id)
        cache_key = self._cache_key(tenant.tenant_id, "search", payload.model_dump(mode="json", by_alias=True))
        cached = await self._cache.get_json(cache_key)
        if cached:
            return cached
        result = await self._client.search_issues(
            tenant,
            jql=payload.jql,
            start_at=payload.start_at,
            max_results=payload.max_results,
            fields=payload.fields,
            expand=payload.expand,
            validate_query=payload.validate_query,
        )
        structured = result.model_dump(mode="json")
        await self._cache.set_json(cache_key, structured, tenant.cache_ttl_seconds)
        await self._audit(
            AuditEvent(
                action=MCPAction.SEARCH_ISSUES,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="issue_search",
                success=True,
                details={"jql": payload.jql, "count": structured["total"]},
            )
        )
        return structured

    async def search_issues_with_fields(self, payload: SearchIssuesInput) -> dict[str, Any]:
        await self._audit(
            AuditEvent(
                action=MCPAction.SEARCH_ISSUES_WITH_FIELDS,
                tenant_id=payload.context.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="issue_search_fields",
                success=True,
                details={"fields": payload.fields},
            )
        )
        return await self.search_issues(payload)

    async def count_issues(self, payload: SearchIssuesInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.COUNT_ISSUES)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.search_issues(tenant, jql=payload.jql, start_at=0, max_results=0, fields=["key"])
        structured = {"jql": payload.jql, "count": result.total}
        await self._audit(
            AuditEvent(
                action=MCPAction.COUNT_ISSUES,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="issue_count",
                success=True,
                details=structured,
            )
        )
        return structured

    async def get_recent_issues(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_RECENT_ISSUES)
        tenant = self._tenant(payload.context.tenant_id)
        clauses = [f"updated >= -{payload.days}d"]
        if payload.assignee:
            clauses.append(f'assignee = "{payload.assignee}"')
        jql = " AND ".join(clauses) + " ORDER BY updated DESC"
        result = await self._client.search_issues(tenant, jql=jql, max_results=payload.max_results)
        structured = result.model_dump(mode="json")
        await self._audit(
            AuditEvent(
                action=MCPAction.GET_RECENT_ISSUES,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="recent_issues",
                success=True,
                details={"days": payload.days},
            )
        )
        return structured

    async def get_issue(self, payload: GetIssueInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_ISSUE)
        tenant = self._tenant(payload.context.tenant_id)
        issue = await self._client.get_issue(tenant, payload.issue_id_or_key, fields=payload.fields, expand=payload.expand)
        structured = issue.model_dump(mode="json")
        await self._audit(
            AuditEvent(
                action=MCPAction.GET_ISSUE,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="issue",
                resource_id=payload.issue_id_or_key,
                success=True,
            )
        )
        return structured

    async def get_issue_by_key(self, payload: GetIssueInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_ISSUE_BY_KEY)
        issue = await self.get_issue(payload)
        await self._audit(
            AuditEvent(
                action=MCPAction.GET_ISSUE_BY_KEY,
                tenant_id=payload.context.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="issue",
                resource_id=payload.issue_id_or_key,
                success=True,
            )
        )
        return issue

    async def get_issue_details_expanded(self, payload: GetIssueInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_ISSUE_DETAILS_EXPANDED)
        if not payload.expand:
            payload.expand = ["renderedFields", "changelog", "names"]
        result = await self.get_issue(payload)
        await self._audit(
            AuditEvent(
                action=MCPAction.GET_ISSUE_DETAILS_EXPANDED,
                tenant_id=payload.context.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="issue",
                resource_id=payload.issue_id_or_key,
                success=True,
            )
        )
        return result

    async def get_issue_changelog(self, payload: GetIssueInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_ISSUE_CHANGELOG)
        tenant = self._tenant(payload.context.tenant_id)
        issue = await self._client.get_issue(tenant, payload.issue_id_or_key, expand=["changelog"])
        structured = {"issueIdOrKey": payload.issue_id_or_key, "changelog": issue.changelog or {}}
        await self._audit(
            AuditEvent(
                action=MCPAction.GET_ISSUE_CHANGELOG,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="issue_changelog",
                resource_id=payload.issue_id_or_key,
                success=True,
            )
        )
        return structured

    async def get_issue_comments(self, payload: GetIssueInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_ISSUE_COMMENTS)
        tenant = self._tenant(payload.context.tenant_id)
        comments = await self._client.get_comments(tenant, payload.issue_id_or_key)
        structured = {"issueIdOrKey": payload.issue_id_or_key, "comments": [item.model_dump(mode="json") for item in comments]}
        await self._audit(
            AuditEvent(
                action=MCPAction.GET_ISSUE_COMMENTS,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="comments",
                resource_id=payload.issue_id_or_key,
                success=True,
            )
        )
        return structured

    async def create_issue(self, payload: CreateIssueInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.CREATE_ISSUE)
        tenant = self._tenant(payload.context.tenant_id)
        self._assert_project_allowed(tenant, (payload.fields.get("project") or {}).get("key"))
        result = await self._client.create_issue(tenant, payload.fields, payload.update)
        await self._audit(
            AuditEvent(
                action=MCPAction.CREATE_ISSUE,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="issue",
                resource_id=result.get("key"),
                success=True,
            )
        )
        return result

    async def bulk_create_issues(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.BULK_CREATE_ISSUES)
        results = []
        for issue_payload in payload.issues:
            created = await self.create_issue(issue_payload)
            results.append(created)
        await self._audit(
            AuditEvent(
                action=MCPAction.BULK_CREATE_ISSUES,
                tenant_id=payload.context.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="bulk_create",
                success=True,
                details={"count": len(results)},
            )
        )
        return {"issues": results}

    async def update_issue(self, payload: UpdateIssueInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.UPDATE_ISSUE)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.update_issue(
            tenant,
            payload.issue_id_or_key,
            fields=payload.fields,
            update=payload.update,
            notify_users=payload.notify_users,
        )
        await self._audit(
            AuditEvent(
                action=MCPAction.UPDATE_ISSUE,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="issue",
                resource_id=payload.issue_id_or_key,
                success=True,
            )
        )
        return result

    async def transition_issue(self, payload: TransitionIssueInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.TRANSITION_ISSUE)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.transition_issue(
            tenant,
            payload.issue_id_or_key,
            payload.transition_id,
            fields=payload.fields,
            update=payload.update,
        )
        await self._audit(
            AuditEvent(
                action=MCPAction.TRANSITION_ISSUE,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="issue",
                resource_id=payload.issue_id_or_key,
                success=True,
                details={"transitionId": payload.transition_id},
            )
        )
        return result

    async def get_available_transitions(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_AVAILABLE_TRANSITIONS)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.get_transitions(tenant, payload.issue_id_or_key)
        structured = {"issueIdOrKey": payload.issue_id_or_key, "transitions": [item.model_dump(mode="json") for item in result]}
        await self._audit(
            AuditEvent(
                action=MCPAction.GET_AVAILABLE_TRANSITIONS,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="transitions",
                resource_id=payload.issue_id_or_key,
                success=True,
            )
        )
        return structured

    async def validate_transition(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.VALIDATE_TRANSITION)
        transitions = await self.get_available_transitions(payload)
        valid = any(item["id"] == payload.transition_id for item in transitions["transitions"])
        return {"issueIdOrKey": payload.issue_id_or_key, "transitionId": payload.transition_id, "valid": valid}

    async def add_comment(self, payload: AddCommentInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.ADD_COMMENT)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.add_comment(tenant, payload.issue_id_or_key, payload.body, payload.visibility)
        structured = result.model_dump(mode="json")
        await self._audit(
            AuditEvent(
                action=MCPAction.ADD_COMMENT,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="comment",
                resource_id=structured["id"],
                success=True,
            )
        )
        return structured

    async def update_comment(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.UPDATE_COMMENT)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.update_comment(tenant, payload.issue_id_or_key, payload.comment_id, payload.body)
        structured = result.model_dump(mode="json")
        await self._audit(
            AuditEvent(
                action=MCPAction.UPDATE_COMMENT,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="comment",
                resource_id=payload.comment_id,
                success=True,
            )
        )
        return structured

    async def delete_comment(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.DELETE_COMMENT)
        tenant = self._tenant(payload.context.tenant_id)
        await self._client.delete_comment(tenant, payload.issue_id_or_key, payload.comment_id)
        await self._audit(
            AuditEvent(
                action=MCPAction.DELETE_COMMENT,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="comment",
                resource_id=payload.comment_id,
                success=True,
            )
        )
        return {"deleted": True, "commentId": payload.comment_id}

    async def add_attachment(self, payload: AddAttachmentInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.ADD_ATTACHMENT)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.add_attachment(
            tenant,
            payload.issue_id_or_key,
            filename=payload.filename,
            content_type=payload.content_type,
            content_base64=payload.content_base64,
        )
        await self._audit(
            AuditEvent(
                action=MCPAction.ADD_ATTACHMENT,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="attachment",
                resource_id=payload.filename,
                success=True,
            )
        )
        return {"attachments": result}

    async def get_attachments(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_ATTACHMENTS)
        issue = await self.get_issue(
            GetIssueInput(
                context=payload.context,
                issueIdOrKey=payload.issue_id_or_key,
                fields=["attachment"],
            )
        )
        return {"issueIdOrKey": payload.issue_id_or_key, "attachments": issue.get("fields", {}).get("attachment", [])}

    async def delete_attachment(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.DELETE_ATTACHMENT)
        tenant = self._tenant(payload.context.tenant_id)
        await self._client.delete_attachment(tenant, payload.attachment_id)
        await self._audit(
            AuditEvent(
                action=MCPAction.DELETE_ATTACHMENT,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="attachment",
                resource_id=payload.attachment_id,
                success=True,
            )
        )
        return {"deleted": True, "attachmentId": payload.attachment_id}

    async def bulk_update(self, payload: BulkUpdateInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.BULK_UPDATE)
        tenant = self._tenant(payload.context.tenant_id)
        results = []
        for operation in payload.operations:
            if operation.fields or operation.update:
                await self._client.update_issue(
                    tenant,
                    operation.issue_id_or_key,
                    fields=operation.fields,
                    update=operation.update,
                )
            if operation.transition_id:
                await self._client.transition_issue(tenant, operation.issue_id_or_key, operation.transition_id)
            if operation.comment is not None:
                await self._client.add_comment(tenant, operation.issue_id_or_key, operation.comment)
            results.append({"issueIdOrKey": operation.issue_id_or_key, "status": "queued_or_completed"})
        await self._audit(
            AuditEvent(
                action=MCPAction.BULK_UPDATE,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="bulk_update",
                success=True,
                details={"count": len(results)},
            )
        )
        return {"results": results}

    async def get_project_metadata(self, payload: GetProjectMetadataInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_PROJECT_METADATA)
        tenant = self._tenant(payload.context.tenant_id)
        self._assert_project_allowed(tenant, payload.project_key)
        cache_key = self._cache_key(tenant.tenant_id, "project_metadata", payload.model_dump(mode="json", by_alias=True))
        cached = await self._cache.get_json(cache_key)
        if cached:
            return cached
        project = await self._client.get_project_metadata(tenant, payload.project_key, payload.expand)
        structured = project.model_dump(mode="json")
        await self._cache.set_json(cache_key, structured, tenant.cache_ttl_seconds)
        await self._audit(
            AuditEvent(
                action=MCPAction.GET_PROJECT_METADATA,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="project",
                resource_id=payload.project_key,
                success=True,
            )
        )
        return structured

    async def get_project(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_PROJECT)
        return await self.get_project_metadata(payload)

    async def list_projects(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.LIST_PROJECTS)
        tenant = self._tenant(payload.context.tenant_id)
        projects = await self._client.list_projects(tenant)
        if tenant.allowed_projects:
            projects = [item for item in projects if item.get("key") in tenant.allowed_projects]
        await self._audit(
            AuditEvent(
                action=MCPAction.LIST_PROJECTS,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="project_list",
                success=True,
            )
        )
        return {"projects": projects}

    async def get_project_components(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_PROJECT_COMPONENTS)
        tenant = self._tenant(payload.context.tenant_id)
        self._assert_project_allowed(tenant, payload.project_key)
        result = await self._client.get_project_components(tenant, payload.project_key)
        return {"projectKey": payload.project_key, "components": result}

    async def get_project_versions(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_PROJECT_VERSIONS)
        tenant = self._tenant(payload.context.tenant_id)
        self._assert_project_allowed(tenant, payload.project_key)
        result = await self._client.get_project_versions(tenant, payload.project_key)
        return {"projectKey": payload.project_key, "versions": result}

    async def get_project_roles(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_PROJECT_ROLES)
        tenant = self._tenant(payload.context.tenant_id)
        self._assert_project_allowed(tenant, payload.project_key)
        result = await self._client.get_project_roles(tenant, payload.project_key)
        return {"projectKey": payload.project_key, "roles": result}

    async def get_user(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_USER)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.get_user(tenant, payload.account_id)
        await self._audit(
            AuditEvent(
                action=MCPAction.GET_USER,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="user",
                resource_id=payload.account_id,
                success=True,
            )
        )
        return result

    async def search_users(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.SEARCH_USERS)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.search_users(tenant, payload.query, payload.max_results)
        return {"users": result}

    async def get_my_permissions(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_MY_PERMISSIONS)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.get_my_permissions(tenant)
        return result

    async def get_issue_permissions(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_ISSUE_PERMISSIONS)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.get_my_permissions(tenant, issue_id_or_key=payload.issue_id_or_key, project_key=payload.project_key)
        return result

    async def summarize_issue(self, payload: SummarizeIssueInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_ISSUE)
        tenant = self._tenant(payload.context.tenant_id)
        issue = await self._client.get_issue(tenant, payload.issue_id_or_key, expand=["renderedFields"])
        result = self._ai.summarize_issue(issue)
        await self._audit(
            AuditEvent(
                action=MCPAction.GET_ISSUE,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="issue_summary",
                resource_id=payload.issue_id_or_key,
                success=True,
            )
        )
        return result

    async def build_context(self, payload: BuildContextInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_ISSUE)
        tenant = self._tenant(payload.context.tenant_id)
        root = await self._client.get_issue(tenant, payload.issue_id_or_key, expand=["names"])
        parent_key = (root.fields.get("parent") or {}).get("key")
        related: list[Any] = []
        if parent_key:
            search = await self._client.search_issues(tenant, jql=f'parent = "{parent_key}" ORDER BY Rank ASC')
            related = search.issues
        result = self._ai.build_context(root, related)
        await self._audit(
            AuditEvent(
                action=MCPAction.GET_ISSUE,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="issue_context",
                resource_id=payload.issue_id_or_key,
                success=True,
            )
        )
        return result

    async def get_issue_hierarchy(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_ISSUE_HIERARCHY)
        tenant = self._tenant(payload.context.tenant_id)
        root = await self._client.get_issue(tenant, payload.issue_id_or_key, fields=["summary", "status", "issuetype", "subtasks", "parent", "issuelinks"])
        parent = root.fields.get("parent")
        subtasks = root.fields.get("subtasks", [])
        return {
            "issue": root.model_dump(mode="json"),
            "parent": parent,
            "subtasks": subtasks,
        }

    async def get_epic_issues(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_EPIC_ISSUES)
        tenant = self._tenant(payload.context.tenant_id)
        jql = f'"Epic Link" = "{payload.epic_key}" ORDER BY Rank ASC'
        result = await self._client.search_issues(tenant, jql=jql)
        return result.model_dump(mode="json")

    async def get_subtasks(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_SUBTASKS)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.search_issues(tenant, jql=f'parent = "{payload.issue_id_or_key}" ORDER BY created ASC')
        return result.model_dump(mode="json")

    async def get_linked_issues(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_LINKED_ISSUES)
        tenant = self._tenant(payload.context.tenant_id)
        issue = await self._client.get_issue(tenant, payload.issue_id_or_key, fields=["issuelinks"])
        return {"issueIdOrKey": payload.issue_id_or_key, "links": issue.fields.get("issuelinks", [])}

    async def link_issues(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.LINK_ISSUES)
        tenant = self._tenant(payload.context.tenant_id)
        await self._client.link_issues(tenant, payload.inward_issue_key, payload.outward_issue_key, payload.link_type, payload.comment)
        return {
            "linked": True,
            "inwardIssueKey": payload.inward_issue_key,
            "outwardIssueKey": payload.outward_issue_key,
            "linkType": payload.link_type,
        }

    async def assign_issue(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.ASSIGN_ISSUE)
        tenant = self._tenant(payload.context.tenant_id)
        await self._client.assign_issue(tenant, payload.issue_id_or_key, payload.account_id)
        return {"assigned": True, "issueIdOrKey": payload.issue_id_or_key, "accountId": payload.account_id}

    async def set_priority(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.SET_PRIORITY)
        return await self.update_issue(
            UpdateIssueInput(
                context=payload.context,
                issueIdOrKey=payload.issue_id_or_key,
                fields={"priority": {"name": payload.priority_name}},
            )
        )

    async def set_due_date(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.SET_DUE_DATE)
        return await self.update_issue(
            UpdateIssueInput(
                context=payload.context,
                issueIdOrKey=payload.issue_id_or_key,
                fields={"duedate": payload.due_date},
            )
        )

    async def add_label(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.ADD_LABEL)
        return await self.update_issue(
            UpdateIssueInput(
                context=payload.context,
                issueIdOrKey=payload.issue_id_or_key,
                update={"labels": [{"add": payload.label}]},
            )
        )

    async def remove_label(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.REMOVE_LABEL)
        return await self.update_issue(
            UpdateIssueInput(
                context=payload.context,
                issueIdOrKey=payload.issue_id_or_key,
                update={"labels": [{"remove": payload.label}]},
            )
        )

    async def get_issue_statistics(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_ISSUE_STATISTICS)
        tenant = self._tenant(payload.context.tenant_id)
        result = await self._client.search_issues(tenant, jql=payload.jql, max_results=100, fields=["status", "priority", "issuetype"])
        statuses = Counter((item.fields.get("status") or {}).get("name", "Unknown") for item in result.issues)
        priorities = Counter((item.fields.get("priority") or {}).get("name", "Unknown") for item in result.issues)
        issue_types = Counter((item.fields.get("issuetype") or {}).get("name", "Unknown") for item in result.issues)
        return {
            "total": result.total,
            "statusBreakdown": dict(statuses),
            "priorityBreakdown": dict(priorities),
            "issueTypeBreakdown": dict(issue_types),
        }

    async def get_worklog(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_WORKLOG)
        tenant = self._tenant(payload.context.tenant_id)
        return await self._client.get_worklog(tenant, payload.issue_id_or_key)

    async def smart_jql(self, payload: SmartJqlInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.SEARCH_ISSUES)
        tenant = self._tenant(payload.context.tenant_id)
        self._assert_project_allowed(tenant, payload.project_key)
        result = self._ai.smart_jql(payload.request, payload.project_key)
        await self._audit(
            AuditEvent(
                action=MCPAction.SEARCH_ISSUES,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="smart_jql",
                success=True,
                details={"projectKey": payload.project_key},
            )
        )
        return result

    async def optimize_jql(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.OPTIMIZE_JQL)
        normalized = " ".join(payload.jql.split())
        if "order by" not in normalized.lower():
            normalized = f"{normalized} ORDER BY updated DESC"
        return {"original": payload.jql, "optimized": normalized}

    async def detect_blockers(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.DETECT_BLOCKERS)
        tenant = self._tenant(payload.context.tenant_id)
        jql = f'project = "{payload.project_key}" AND statusCategory != Done AND issueLinkType = blocks ORDER BY priority DESC'
        result = await self._client.search_issues(tenant, jql=jql, max_results=50)
        return result.model_dump(mode="json")

    async def find_stale_issues(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.FIND_STALE_ISSUES)
        tenant = self._tenant(payload.context.tenant_id)
        clauses = [f"updated <= -{payload.days}d", "statusCategory != Done"]
        if payload.project_key:
            clauses.insert(0, f'project = "{payload.project_key}"')
        result = await self._client.search_issues(tenant, jql=" AND ".join(clauses) + " ORDER BY updated ASC", max_results=100)
        return result.model_dump(mode="json")

    async def find_high_risk_issues(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.FIND_HIGH_RISK_ISSUES)
        tenant = self._tenant(payload.context.tenant_id)
        clauses = ['priority in (High, Highest)', 'statusCategory != Done']
        if payload.project_key:
            clauses.insert(0, f'project = "{payload.project_key}"')
        result = await self._client.search_issues(tenant, jql=" AND ".join(clauses) + " ORDER BY updated DESC", max_results=100)
        return {
            "issues": [self._ai.summarize_issue(item) for item in result.issues],
            "total": result.total,
        }

    async def analyze_change_history(self, payload: ChangeHistoryAnalysisInput) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_ISSUE)
        tenant = self._tenant(payload.context.tenant_id)
        issue = await self._client.get_issue(tenant, payload.issue_id_or_key, expand=["changelog"])
        result = self._ai.analyze_change_history(issue)
        await self._audit(
            AuditEvent(
                action=MCPAction.GET_ISSUE,
                tenant_id=tenant.tenant_id,
                actor_id=payload.context.actor_id,
                resource_type="change_history_analysis",
                resource_id=payload.issue_id_or_key,
                success=True,
            )
        )
        return result

    async def build_project_context(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.BUILD_PROJECT_CONTEXT)
        tenant = self._tenant(payload.context.tenant_id)
        self._assert_project_allowed(tenant, payload.project_key)
        project = await self._client.get_project_metadata(tenant, payload.project_key, ["description", "lead", "issueTypes"])
        recent = await self._client.search_issues(tenant, jql=f'project = "{payload.project_key}" ORDER BY updated DESC', max_results=10)
        return {
            "project": project.model_dump(mode="json"),
            "recentIssues": [self._ai.summarize_issue(issue) for issue in recent.issues],
        }

    async def analyze_issue_dependencies(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.ANALYZE_ISSUE_DEPENDENCIES)
        linked = await self.get_linked_issues(payload)
        dependency_links = [
            link for link in linked["links"]
            if (link.get("type") or {}).get("name") in {"Blocks", "Relates"}
        ]
        return {"issueIdOrKey": payload.issue_id_or_key, "dependencies": dependency_links}

    async def impact_analysis(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.IMPACT_ANALYSIS)
        tenant = self._tenant(payload.context.tenant_id)
        issue = await self._client.get_issue(tenant, payload.issue_id_or_key, fields=["summary", "priority", "issuelinks", "subtasks"])
        risks = self._ai.summarize_issue(issue)["risks"]
        return {
            "issueIdOrKey": payload.issue_id_or_key,
            "linkedIssueCount": len(issue.fields.get("issuelinks", [])),
            "subtaskCount": len(issue.fields.get("subtasks", [])),
            "risks": risks,
        }

    async def audit_log_query(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.AUDIT_LOG_QUERY)
        entries = self._audit_events
        if payload.action:
            entries = [item for item in entries if item.action.value == payload.action]
        if payload.actor_id:
            entries = [item for item in entries if item.actor_id == payload.actor_id]
        if payload.resource_type:
            entries = [item for item in entries if item.resource_type == payload.resource_type]
        entries = sorted(entries, key=lambda item: item.occurred_at, reverse=True)[: payload.limit]
        return {"events": [item.model_dump(mode="json") for item in entries]}

    async def get_tool_usage_metrics(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_TOOL_USAGE_METRICS)
        return {"toolUsage": dict(self._tool_usage)}

    async def get_agent_activity(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.GET_AGENT_ACTIVITY)
        events = [item for item in self._audit_events if item.actor_id == payload.agent_id]
        events = sorted(events, key=lambda item: item.occurred_at, reverse=True)[: payload.limit]
        return {"agentId": payload.agent_id, "events": [item.model_dump(mode="json") for item in events]}

    async def validate_action_compliance(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.VALIDATE_ACTION_COMPLIANCE)
        tenant = self._tenant(payload.context.tenant_id)
        violations: list[str] = []
        project_key = ((payload.payload.get("fields") or {}).get("project") or {}).get("key") or payload.payload.get("projectKey")
        if tenant.allowed_projects and project_key and project_key not in tenant.allowed_projects:
            violations.append(f"Project {project_key} is not enabled for tenant {tenant.tenant_id}")
        if payload.action in {"create_issue", "update_issue"} and not payload.payload:
            violations.append("Missing action payload")
        return {"compliant": not violations, "violations": violations}

    async def simulate_action(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.SIMULATE_ACTION)
        compliance = await self.validate_action_compliance(
            type("CompliancePayload", (), {
                "context": payload.context,
                "action": payload.action,
                "payload": payload.payload,
            })()
        )
        return {"action": payload.action, "payload": payload.payload, "dryRun": True, "compliance": compliance}

    async def rate_limit_status(self, payload) -> dict[str, Any]:
        self._authorize(payload.context, MCPAction.RATE_LIMIT_STATUS)
        bucket = self._rate_limits.get(payload.agent_id, {"count": 0, "lastActionAt": None})
        now = datetime.now(timezone.utc)
        window_start = now - timedelta(minutes=1)
        recent_count = sum(
            1
            for item in self._audit_events
            if item.actor_id == payload.agent_id and item.occurred_at >= window_start
        )
        return {"agentId": payload.agent_id, "totalActions": bucket["count"], "actionsLastMinute": recent_count, "lastActionAt": bucket["lastActionAt"]}
