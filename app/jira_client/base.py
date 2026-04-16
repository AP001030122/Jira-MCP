from __future__ import annotations

import base64
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.auth.providers import AuthProviderFactory
from app.config import TenantConfig
from app.jira_client.errors import (
    JiraAuthenticationError,
    JiraAuthorizationError,
    JiraClientError,
    JiraRateLimitError,
    JiraServerError,
    JiraValidationError,
)
from app.models.jira import JiraComment, JiraIssue, JiraProject, JiraSearchResponse, JiraTransition
from app.observability.metrics import MetricsRegistry


class JiraV2Client:
    def __init__(
        self,
        http_client: httpx.AsyncClient,
        auth_factory: AuthProviderFactory,
        metrics: MetricsRegistry | None = None,
    ) -> None:
        self._http_client = http_client
        self._auth_factory = auth_factory
        self._metrics = metrics or MetricsRegistry()

    async def _headers(self, tenant: TenantConfig, extra_headers: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        headers.update(await self._auth_factory.for_tenant(tenant).get_access_headers(tenant))
        if extra_headers:
            headers.update(extra_headers)
        return headers

    def _build_url(self, tenant: TenantConfig, path: str) -> str:
        return f"{str(tenant.base_url).rstrip('/')}/rest/api/2/{path.lstrip('/')}"

    def _map_error(self, response: httpx.Response) -> JiraClientError:
        payload: dict[str, Any]
        try:
            payload = response.json()
        except Exception:
            payload = {"message": response.text}
        message = "; ".join(payload.get("errorMessages", [])) or payload.get("message") or response.reason_phrase
        if response.status_code == 400:
            return JiraValidationError(message, status_code=400, details=payload)
        if response.status_code == 401:
            return JiraAuthenticationError(message, status_code=401, details=payload)
        if response.status_code == 403:
            return JiraAuthorizationError(message, status_code=403, details=payload)
        if response.status_code == 429:
            return JiraRateLimitError(message, status_code=429, details=payload)
        if response.status_code >= 500:
            return JiraServerError(message, status_code=response.status_code, details=payload)
        return JiraClientError(message, status_code=response.status_code, details=payload)

    @retry(
        retry=retry_if_exception_type((JiraRateLimitError, JiraServerError, httpx.TimeoutException)),
        wait=wait_exponential(multiplier=1, min=1, max=16),
        stop=stop_after_attempt(4),
        reraise=True,
    )
    async def _request(
        self,
        tenant: TenantConfig,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
        content: bytes | None = None,
    ) -> Any:
        started = time.perf_counter()
        response = await self._http_client.request(
            method,
            self._build_url(tenant, path),
            headers=await self._headers(tenant, extra_headers),
            params=params,
            json=json_body,
            content=content,
        )
        self._metrics.increment("jira_api_calls_total")
        self._metrics.observe("jira_api_call_latency_ms", (time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            raise self._map_error(response)
        if response.content:
            return response.json()
        return {}

    async def search_issues(
        self,
        tenant: TenantConfig,
        *,
        jql: str,
        start_at: int = 0,
        max_results: int = 50,
        fields: list[str] | None = None,
        expand: list[str] | None = None,
        validate_query: bool = True,
    ) -> JiraSearchResponse:
        payload = await self._request(
            tenant,
            "POST",
            "search",
            json_body={
                "jql": jql,
                "startAt": start_at,
                "maxResults": max_results,
                "fields": fields or ["summary", "status", "issuetype", "assignee", "updated"],
                "expand": expand or [],
                "validateQuery": validate_query,
            },
        )
        return JiraSearchResponse.model_validate(payload)

    async def iterate_search(
        self,
        tenant: TenantConfig,
        *,
        jql: str,
        batch_size: int = 50,
        fields: list[str] | None = None,
        expand: list[str] | None = None,
    ) -> AsyncIterator[JiraIssue]:
        start_at = 0
        total = None
        while total is None or start_at < total:
            page = await self.search_issues(
                tenant,
                jql=jql,
                start_at=start_at,
                max_results=batch_size,
                fields=fields,
                expand=expand,
            )
            total = page.total
            for issue in page.issues:
                yield issue
            start_at += page.maxResults

    async def get_issue(
        self,
        tenant: TenantConfig,
        issue_id_or_key: str,
        *,
        fields: list[str] | None = None,
        expand: list[str] | None = None,
    ) -> JiraIssue:
        params: dict[str, Any] = {}
        if fields:
            params["fields"] = ",".join(fields)
        if expand:
            params["expand"] = ",".join(expand)
        payload = await self._request(tenant, "GET", f"issue/{issue_id_or_key}", params=params)
        return JiraIssue.model_validate(payload)

    async def create_issue(self, tenant: TenantConfig, fields: dict[str, Any], update: dict[str, Any] | None = None) -> dict[str, Any]:
        return await self._request(tenant, "POST", "issue", json_body={"fields": fields, "update": update or {}})

    async def update_issue(
        self,
        tenant: TenantConfig,
        issue_id_or_key: str,
        *,
        fields: dict[str, Any] | None = None,
        update: dict[str, Any] | None = None,
        notify_users: bool = False,
    ) -> dict[str, Any]:
        return await self._request(
            tenant,
            "PUT",
            f"issue/{issue_id_or_key}",
            params={"notifyUsers": str(notify_users).lower()},
            json_body={"fields": fields or {}, "update": update or {}},
        )

    async def transition_issue(
        self,
        tenant: TenantConfig,
        issue_id_or_key: str,
        transition_id: str,
        *,
        fields: dict[str, Any] | None = None,
        update: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return await self._request(
            tenant,
            "POST",
            f"issue/{issue_id_or_key}/transitions",
            json_body={
                "transition": {"id": transition_id},
                "fields": fields or {},
                "update": update or {},
            },
        )

    async def get_transitions(self, tenant: TenantConfig, issue_id_or_key: str) -> list[JiraTransition]:
        payload = await self._request(tenant, "GET", f"issue/{issue_id_or_key}/transitions")
        return [JiraTransition.model_validate(item) for item in payload.get("transitions", [])]

    async def add_comment(self, tenant: TenantConfig, issue_id_or_key: str, body: Any, visibility: dict[str, str] | None = None) -> JiraComment:
        payload = await self._request(
            tenant,
            "POST",
            f"issue/{issue_id_or_key}/comment",
            json_body={"body": body, "visibility": visibility},
        )
        return JiraComment.model_validate(payload)

    async def add_attachment(
        self,
        tenant: TenantConfig,
        issue_id_or_key: str,
        *,
        filename: str,
        content_type: str,
        content_base64: str,
    ) -> dict[str, Any]:
        binary = base64.b64decode(content_base64)
        files = {"file": (filename, binary, content_type)}
        headers = await self._headers(tenant, {"X-Atlassian-Token": "no-check"})
        headers.pop("Content-Type", None)
        started = time.perf_counter()
        response = await self._http_client.post(
            self._build_url(tenant, f"issue/{issue_id_or_key}/attachments"),
            headers=headers,
            files=files,
        )
        self._metrics.increment("jira_api_calls_total")
        self._metrics.observe("jira_api_call_latency_ms", (time.perf_counter() - started) * 1000)
        if response.status_code >= 400:
            raise self._map_error(response)
        return response.json()

    async def get_project_metadata(self, tenant: TenantConfig, project_key: str, expand: list[str] | None = None) -> JiraProject:
        params = {"expand": ",".join(expand or [])} if expand else None
        payload = await self._request(tenant, "GET", f"project/{project_key}", params=params)
        return JiraProject.model_validate(payload)

    async def list_projects(self, tenant: TenantConfig) -> list[dict[str, Any]]:
        payload = await self._request(tenant, "GET", "project")
        return payload

    async def get_project_components(self, tenant: TenantConfig, project_key: str) -> list[dict[str, Any]]:
        return await self._request(tenant, "GET", f"project/{project_key}/components")

    async def get_project_versions(self, tenant: TenantConfig, project_key: str) -> list[dict[str, Any]]:
        return await self._request(tenant, "GET", f"project/{project_key}/versions")

    async def get_project_roles(self, tenant: TenantConfig, project_key: str) -> dict[str, Any]:
        return await self._request(tenant, "GET", f"project/{project_key}/role")

    async def get_user(self, tenant: TenantConfig, account_id: str, expand: list[str] | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"accountId": account_id}
        if expand:
            params["expand"] = ",".join(expand)
        return await self._request(tenant, "GET", "user", params=params)

    async def search_users(self, tenant: TenantConfig, query: str, max_results: int = 20) -> list[dict[str, Any]]:
        return await self._request(
            tenant,
            "GET",
            "user/search",
            params={"query": query, "maxResults": max_results},
        )

    async def get_my_permissions(
        self,
        tenant: TenantConfig,
        issue_id_or_key: str | None = None,
        project_key: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if issue_id_or_key:
            params["issueKey"] = issue_id_or_key
        if project_key:
            params["projectKey"] = project_key
        return await self._request(tenant, "GET", "mypermissions", params=params)

    async def get_comments(self, tenant: TenantConfig, issue_id_or_key: str) -> list[JiraComment]:
        payload = await self._request(tenant, "GET", f"issue/{issue_id_or_key}/comment")
        return [JiraComment.model_validate(item) for item in payload.get("comments", [])]

    async def update_comment(self, tenant: TenantConfig, issue_id_or_key: str, comment_id: str, body: Any) -> JiraComment:
        payload = await self._request(
            tenant,
            "PUT",
            f"issue/{issue_id_or_key}/comment/{comment_id}",
            json_body={"body": body},
        )
        return JiraComment.model_validate(payload)

    async def delete_comment(self, tenant: TenantConfig, issue_id_or_key: str, comment_id: str) -> dict[str, Any]:
        return await self._request(tenant, "DELETE", f"issue/{issue_id_or_key}/comment/{comment_id}")

    async def delete_attachment(self, tenant: TenantConfig, attachment_id: str) -> dict[str, Any]:
        return await self._request(tenant, "DELETE", f"attachment/{attachment_id}")

    async def get_worklog(self, tenant: TenantConfig, issue_id_or_key: str) -> dict[str, Any]:
        return await self._request(tenant, "GET", f"issue/{issue_id_or_key}/worklog")

    async def assign_issue(self, tenant: TenantConfig, issue_id_or_key: str, account_id: str) -> dict[str, Any]:
        return await self._request(
            tenant,
            "PUT",
            f"issue/{issue_id_or_key}/assignee",
            json_body={"accountId": account_id},
        )

    async def link_issues(
        self,
        tenant: TenantConfig,
        inward_issue_key: str,
        outward_issue_key: str,
        link_type: str,
        comment: Any | None = None,
    ) -> dict[str, Any]:
        return await self._request(
            tenant,
            "POST",
            "issueLink",
            json_body={
                "type": {"name": link_type},
                "inwardIssue": {"key": inward_issue_key},
                "outwardIssue": {"key": outward_issue_key},
                "comment": {"body": comment} if comment is not None else None,
            },
        )

    async def get_workflow_metadata(self, tenant: TenantConfig, issue_id_or_key: str) -> dict[str, Any]:
        transitions = await self.get_transitions(tenant, issue_id_or_key)
        return {"transitions": [item.model_dump(mode="json") for item in transitions]}
