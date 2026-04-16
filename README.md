# JIRA MCP Server (REST API v2)

Enterprise-grade MCP server for JIRA built around `/rest/api/2/...` endpoints, strict schemas, tenant isolation, governance, observability, and AI-friendly workflows.

## Architecture

```mermaid
flowchart LR
    Agents["AI Agents / Enterprise Platforms"] --> MCP["MCP Server Layer<br/>tools + resources"]
    MCP --> Services["Service Layer<br/>validation, RBAC, auditing"]
    Services --> Cache["Redis Cache<br/>search + metadata"]
    Services --> Client["JIRA Client Abstraction<br/>REST v2 only"]
    Client --> Auth["Auth Providers<br/>OAuth 2.0 / API Token / JWT"]
    Auth --> Vault["Secret Vault"]
    Client --> Jira["JIRA REST API v2"]
    Services --> Workers["Background Workers<br/>bulk updates / sync"]
    MCP --> Obs["Logs / Metrics / Traces"]
```

## Design Summary

- `app/mcp`: MCP tool and resource registration, tool error mapping, transport bootstrap.
- `app/jira_client`: async JIRA v2 client with typed models, retries, pagination, and expansion support.
- `app/services`: orchestration boundary that enforces RBAC, audit logging, cache strategy, and AI helper features.
- `app/auth`: tenant-scoped auth providers and vault abstraction for secret isolation.
- `app/rbac`: tool-level access control.
- `app/cache`: Redis integration for JQL and metadata caching.
- `app/observability`: structured logging, in-process metrics, OpenTelemetry bootstrap.
- `workers`: async worker entrypoints for bulk and deferred jobs.
- `infra`: container and Kubernetes deployment assets.

## MCP Tools

Roadmap-aligned JIRA tools currently implemented:

- `search_issues`
- `search_issues_with_fields`
- `count_issues`
- `get_recent_issues`
- `get_issue`
- `get_issue_by_key`
- `get_issue_details_expanded`
- `get_issue_changelog`
- `get_issue_comments`
- `create_issue`
- `bulk_create_issues`
- `update_issue`
- `transition_issue`
- `get_available_transitions`
- `validate_transition`
- `add_comment`
- `update_comment`
- `delete_comment`
- `add_attachment`
- `get_attachments`
- `delete_attachment`
- `bulk_update`
- `get_project_metadata`
- `get_project`
- `list_projects`
- `get_project_components`
- `get_project_versions`
- `get_project_roles`
- `get_user`
- `search_users`
- `get_my_permissions`
- `get_issue_permissions`
- `get_issue_hierarchy`
- `get_epic_issues`
- `get_subtasks`
- `get_linked_issues`
- `link_issues`
- `assign_issue`
- `set_priority`
- `set_due_date`
- `add_label`
- `remove_label`
- `get_issue_statistics`
- `get_worklog`
- `summarize_issue`
- `build_context`
- `build_project_context`
- `smart_jql_generator`
- `optimize_jql`
- `detect_blockers`
- `find_stale_issues`
- `find_high_risk_issues`
- `analyze_change_history`
- `analyze_issue_dependencies`
- `impact_analysis`
- `audit_log_query`
- `get_tool_usage_metrics`
- `get_agent_activity`
- `validate_action_compliance`
- `simulate_action`
- `rate_limit_status`

Current implemented coverage: 61 MCP tools across read, write, analytics, AI context, and governance.

## MCP Resources

- `issue://{tenant_id}/{issue_id_or_key}`
- `project://{tenant_id}/{project_key}`
- `user://{tenant_id}/{account_id}`
- `workflow://{tenant_id}/{issue_id_or_key}`
- `comments://{tenant_id}/{issue_id_or_key}`
- `attachments://{tenant_id}/{issue_id_or_key}`

## Schema Strategy

All tool inputs are defined as strict Pydantic models in `app/schemas/tool_inputs.py`.

Examples:

- `SearchIssuesInput`: validates JQL, pagination (`startAt`, `maxResults`), field selection, and expansions.
- `UpdateIssueInput`: rejects empty update requests unless `fields` or `update` is present.
- `BulkUpdateInput`: caps operation fan-out to 100 updates per request.

## JIRA v2 Integration Layer

The `JiraV2Client` in `app/jira_client/base.py` enforces:

- `/rest/api/2/search`
- `/rest/api/2/issue/{issueIdOrKey}`
- `/rest/api/2/issue/{issueIdOrKey}/comment`
- `/rest/api/2/issue/{issueIdOrKey}/attachments`
- `/rest/api/2/project/{projectKey}`
- `/rest/api/2/issue/{issueIdOrKey}/transitions`

Enterprise behaviors:

- JSON-first request/response handling
- retry with exponential backoff for `429`, `5xx`, and timeouts
- structured mapping for `400`, `401`, `403`, `429`, and `5xx`
- pagination iterator for large JQL result sets
- explicit `expand=` support

## Security Model

- OAuth 2.0 (3LO) is the primary auth path.
- API token basic auth is available as a fallback.
- Connect JWT is abstracted behind a provider for future rollout.
- Secrets are resolved through a vault interface, not embedded in tool handlers.
- Tenants are isolated by config, auth context, cache keys, and audit events.
- RBAC is enforced before every tool action.
- JIRA remains the final authority for issue/project visibility.

## Governance and Safety

- Every MCP action emits an audit event with actor, tenant, resource, and outcome.
- Write tools are separated from read tools in the RBAC matrix.
- Bulk updates are bounded and routed through an explicit operation list.
- The MCP layer does not bypass JIRA permissions and does not directly expose raw secrets.
- JIRA versioning is abstracted in the client boundary so a future v3 client can be introduced without changing tool contracts.

## Deployment

### Local

```bash
pip install -e .[dev]
python -m app.mcp.server
```

### Docker

```bash
docker build -f infra/Dockerfile -t jira-mcp-v2 .
docker run --rm jira-mcp-v2
```

### Kubernetes

Use `infra/k8s/deployment.yaml` as the baseline. Replace secret references with your tenant config and route secrets through your preferred secret manager.

## CI/CD

GitHub Actions workflow at `.github/workflows/ci.yml` installs dependencies and runs the test suite on push and pull request.

## Testing

- Unit tests validate JIRA v2 endpoint construction and client behavior.
- Integration tests validate service-level orchestration and schema handling.
- Contract tests validate MCP tool registration.

## Sample AI Agent Usage

### Search open work

```json
{
  "tool": "search_issues",
  "payload": {
    "context": {
      "tenant_id": "telefonica-prod",
      "actor_id": "agent-release-bot",
      "actor_roles": ["jira_reader"],
      "correlation_id": "run-123"
    },
    "jql": "project = CORE AND statusCategory != Done ORDER BY updated DESC",
    "maxResults": 25,
    "expand": ["names"]
  }
}
```

### Create an incident ticket safely

```json
{
  "tool": "create_issue",
  "payload": {
    "context": {
      "tenant_id": "telefonica-prod",
      "actor_id": "agent-incident",
      "actor_roles": ["jira_writer"],
      "correlation_id": "incident-456"
    },
    "fields": {
      "project": {"key": "OPS"},
      "summary": "Production degradation detected",
      "issuetype": {"name": "Incident"},
      "description": {
        "type": "doc",
        "version": 1,
        "content": []
      }
    }
  }
}
```

## Future Hardening

- Replace the in-memory token cache with Redis or a dedicated token broker.
- Add webhook ingestion and event-driven invalidation for search cache entries.
- Expand user/permission/role endpoints in the JIRA client.
- Add async job queue infrastructure for high-volume bulk workflows.
- Add remaining roadmap items that require domain-specific inference or external systems, such as velocity metrics, sprint endpoints, duplicate detection, predictive delay scoring, rollback, anomaly detection, and automated triage/execution flows.
