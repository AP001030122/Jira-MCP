from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Protocol

import httpx

from app.config import AuthMethod, TenantConfig
from app.auth.vault import SecretVault


@dataclass
class AccessToken:
    value: str
    expires_at: datetime | None = None

    @property
    def is_expired(self) -> bool:
        return self.expires_at is not None and datetime.now(timezone.utc) >= self.expires_at


class AuthProvider(Protocol):
    async def get_access_headers(self, tenant: TenantConfig) -> dict[str, str]: ...


class OAuth3LOProvider:
    def __init__(self, http_client: httpx.AsyncClient, vault: SecretVault) -> None:
        self._http_client = http_client
        self._vault = vault
        self._token_cache: dict[str, AccessToken] = {}

    async def get_access_headers(self, tenant: TenantConfig) -> dict[str, str]:
        cached = self._token_cache.get(tenant.tenant_id)
        if cached and not cached.is_expired:
            return {"Authorization": f"Bearer {cached.value}"}

        access_token = await self._vault.get_access_token(tenant)
        if access_token and not cached:
            token = AccessToken(value=access_token.get_secret_value())
            self._token_cache[tenant.tenant_id] = token
            return {"Authorization": f"Bearer {token.value}"}

        client_secret = await self._vault.get_client_secret(tenant)
        refresh_token = await self._vault.get_refresh_token(tenant)
        response = await self._http_client.post(
            str(tenant.auth.token_url),
            data={
                "grant_type": "refresh_token",
                "client_id": tenant.auth.client_id,
                "client_secret": client_secret.get_secret_value() if client_secret else "",
                "refresh_token": refresh_token.get_secret_value() if refresh_token else "",
                "scope": " ".join(tenant.auth.scopes),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        response.raise_for_status()
        payload = response.json()
        token = AccessToken(
            value=payload["access_token"],
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=int(payload.get("expires_in", 300))),
        )
        self._token_cache[tenant.tenant_id] = token
        return {"Authorization": f"Bearer {token.value}"}


class ApiTokenProvider:
    def __init__(self, vault: SecretVault) -> None:
        self._vault = vault

    async def get_access_headers(self, tenant: TenantConfig) -> dict[str, str]:
        api_token = await self._vault.get_api_token(tenant)
        raw = f"{tenant.auth.account_email}:{api_token.get_secret_value() if api_token else ''}"
        encoded = base64.b64encode(raw.encode("utf-8")).decode("ascii")
        return {"Authorization": f"Basic {encoded}"}


class ConnectJwtProvider:
    def __init__(self, vault: SecretVault) -> None:
        self._vault = vault

    async def get_access_headers(self, tenant: TenantConfig) -> dict[str, str]:
        shared_secret = await self._vault.get_jwt_shared_secret(tenant)
        return {
            "Authorization": f"JWT {shared_secret.get_secret_value() if shared_secret else ''}",
        }


class AuthProviderFactory:
    def __init__(self, http_client: httpx.AsyncClient, vault: SecretVault) -> None:
        self._oauth = OAuth3LOProvider(http_client, vault)
        self._api_token = ApiTokenProvider(vault)
        self._jwt = ConnectJwtProvider(vault)

    def for_tenant(self, tenant: TenantConfig) -> AuthProvider:
        if tenant.auth.method == AuthMethod.OAUTH3LO:
            return self._oauth
        if tenant.auth.method == AuthMethod.CONNECT_JWT:
            return self._jwt
        return self._api_token
