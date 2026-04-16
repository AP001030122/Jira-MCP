from __future__ import annotations

from app.config import AppSettings
from app.mcp.server import create_mcp_server


def test_server_builds_with_expected_tool_names() -> None:
    server = create_mcp_server(AppSettings(tenants=[]))
    names = {tool.name for tool in server._tool_manager.list_tools()}  # noqa: SLF001
    assert "search_issues" in names
    assert "get_issue" in names
    assert "create_issue" in names
    assert "update_issue" in names
    assert "transition_issue" in names
    assert "add_comment" in names
    assert "add_attachment" in names
    assert "bulk_update" in names
    assert "get_project_metadata" in names

