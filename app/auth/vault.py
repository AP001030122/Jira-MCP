from __future__ import annotations

from typing import Protocol

from pydantic import SecretStr

from app.config import TenantConfig


class SecretVault(Protocol):
    async def get_access_token(self, tenant: TenantConfig) -> SecretStr | None: ...

    async def get_refresh_token(self, tenant: TenantConfig) -> SecretStr | None: ...

    async def get_client_secret(self, tenant: TenantConfig) -> SecretStr | None: ...

    async def get_api_token(self, tenant: TenantConfig) -> SecretStr | None: ...

    async def get_jwt_shared_secret(self, tenant: TenantConfig) -> SecretStr | None: ...


class InMemorySecretVault:
    async def get_access_token(self, tenant: TenantConfig) -> SecretStr | None:
        return tenant.auth.access_token

    async def get_refresh_token(self, tenant: TenantConfig) -> SecretStr | None:
        return tenant.auth.refresh_token

    async def get_client_secret(self, tenant: TenantConfig) -> SecretStr | None:
        return tenant.auth.client_secret

    async def get_api_token(self, tenant: TenantConfig) -> SecretStr | None:
        return tenant.auth.api_token

    async def get_jwt_shared_secret(self, tenant: TenantConfig) -> SecretStr | None:
        return tenant.auth.jwt_shared_secret
