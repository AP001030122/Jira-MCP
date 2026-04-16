from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class AuthMethod(str, Enum):
    OAUTH3LO = "oauth3lo"
    API_TOKEN = "api_token"
    CONNECT_JWT = "connect_jwt"


class TenantAuthConfig(BaseModel):
    method: AuthMethod
    client_id: str | None = None
    client_secret: SecretStr | None = None
    token_url: HttpUrl | None = None
    scopes: list[str] = Field(default_factory=list)
    access_token: SecretStr | None = None
    refresh_token: SecretStr | None = None
    account_email: str | None = None
    api_token: SecretStr | None = None
    jwt_shared_secret: SecretStr | None = None


class TenantConfig(BaseModel):
    tenant_id: str
    base_url: HttpUrl
    auth: TenantAuthConfig
    default_rate_limit_per_minute: int = 300
    burst_rate_limit_per_second: int = 10
    allowed_projects: list[str] = Field(default_factory=list)
    cache_ttl_seconds: int = 120


class RedisConfig(BaseModel):
    url: str = "redis://localhost:6379/0"
    enabled: bool = True
    default_ttl_seconds: int = 120


class ObservabilityConfig(BaseModel):
    service_name: str = "jira-mcp-server"
    otlp_endpoint: str | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


class AppSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JIRA_MCP_", env_nested_delimiter="__", extra="ignore")

    environment: Literal["dev", "test", "staging", "prod"] = "dev"
    redis: RedisConfig = RedisConfig()
    observability: ObservabilityConfig = ObservabilityConfig()
    tenants: list[TenantConfig] = Field(default_factory=list)
