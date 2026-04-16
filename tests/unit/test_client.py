from __future__ import annotations

import asyncio
import httpx

from app.auth.providers import AuthProviderFactory
from app.auth.vault import InMemorySecretVault
from app.config import AuthMethod, TenantAuthConfig, TenantConfig
from app.jira_client.base import JiraV2Client


def test_search_issues_uses_v2_endpoint() -> None:
    async def run() -> None:
        tenant = TenantConfig(
            tenant_id="tenant-a",
            base_url="https://example.atlassian.net",
            auth=TenantAuthConfig(method=AuthMethod.API_TOKEN, account_email="bot@example.com", api_token="secret"),
        )

        async def handler(request: httpx.Request) -> httpx.Response:
            assert str(request.url) == "https://example.atlassian.net/rest/api/2/search"
            return httpx.Response(
                200,
                json={"startAt": 0, "maxResults": 50, "total": 1, "issues": [{"id": "1", "key": "ENG-1", "fields": {"summary": "Hello"}}]},
            )

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = JiraV2Client(http_client, AuthProviderFactory(http_client, InMemorySecretVault()))
            result = await client.search_issues(tenant, jql="project = ENG")
            assert result.issues[0].key == "ENG-1"

    asyncio.run(run())
