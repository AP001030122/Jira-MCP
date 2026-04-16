from __future__ import annotations

import asyncio

from app.cache.redis_cache import RedisCache
from app.config import AuthMethod, RedisConfig, TenantAuthConfig, TenantConfig
from app.models.common import RequestContext
from app.rbac.policy import RBACPolicy
from app.schemas.tool_inputs import SearchIssuesInput
from app.services.jira_service import JiraService


class FakeClient:
    async def search_issues(self, tenant, **kwargs):
        from app.models.jira import JiraSearchResponse

        return JiraSearchResponse(
            startAt=0,
            maxResults=50,
            total=1,
            issues=[{"id": "1", "key": "ENG-1", "fields": {"summary": "A"}}],
        )


def test_service_search_returns_structured_payload() -> None:
    async def run() -> None:
        service = JiraService(
            client=FakeClient(),
            tenants={
                "tenant-a": TenantConfig(
                    tenant_id="tenant-a",
                    base_url="https://example.atlassian.net",
                    auth=TenantAuthConfig(method=AuthMethod.API_TOKEN),
                )
            },
            rbac=RBACPolicy(),
            cache=RedisCache(RedisConfig(enabled=False)),
        )
        payload = SearchIssuesInput(
            context=RequestContext(tenant_id="tenant-a", actor_id="u1", actor_roles=["jira_reader"], correlation_id="c1"),
            jql="project = ENG",
        )
        result = await service.search_issues(payload)
        assert result["issues"][0]["key"] == "ENG-1"

    asyncio.run(run())
