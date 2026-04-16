from __future__ import annotations

from collections import Counter
from typing import Any

from app.models.jira import JiraIssue


class AIFeatureService:
    def summarize_issue(self, issue: JiraIssue) -> dict[str, Any]:
        fields = issue.fields
        return {
            "issueKey": issue.key,
            "summary": fields.get("summary"),
            "status": (fields.get("status") or {}).get("name"),
            "assignee": ((fields.get("assignee") or {}).get("displayName")),
            "priority": ((fields.get("priority") or {}).get("name")),
            "updated": fields.get("updated"),
            "risks": self._infer_risks(issue),
        }

    def build_context(self, root_issue: JiraIssue, related_issues: list[JiraIssue]) -> dict[str, Any]:
        hierarchy = [self._compact_issue(root_issue)]
        hierarchy.extend(self._compact_issue(item) for item in related_issues)
        return {"root": self._compact_issue(root_issue), "hierarchy": hierarchy}

    def smart_jql(self, request: str, project_key: str | None = None) -> dict[str, str]:
        clauses = []
        lowered = request.lower()
        if project_key:
            clauses.append(f'project = "{project_key}"')
        if "open" in lowered or "active" in lowered:
            clauses.append('statusCategory != Done')
        if "my" in lowered or "assigned to me" in lowered:
            clauses.append("assignee = currentUser()")
        if "recent" in lowered or "updated" in lowered:
            clauses.append("ORDER BY updated DESC")
        query = " AND ".join(clauses[:-1]) if clauses and clauses[-1].startswith("ORDER BY") else " AND ".join(clauses)
        if clauses and clauses[-1].startswith("ORDER BY"):
            query = f"{query} {clauses[-1]}".strip()
        return {"jql": query or "ORDER BY updated DESC"}

    def analyze_change_history(self, issue: JiraIssue) -> dict[str, Any]:
        changelog = issue.changelog or {}
        histories = changelog.get("histories", [])
        authors = Counter(item.get("author", {}).get("displayName", "unknown") for item in histories)
        return {
            "issueKey": issue.key,
            "changeCount": len(histories),
            "topContributors": authors.most_common(3),
        }

    def _infer_risks(self, issue: JiraIssue) -> list[str]:
        risks: list[str] = []
        fields = issue.fields
        if not fields.get("assignee"):
            risks.append("Unassigned issue")
        if (fields.get("priority") or {}).get("name") in {"Highest", "High"}:
            risks.append("High priority work item")
        if not fields.get("description"):
            risks.append("Missing description")
        return risks

    def _compact_issue(self, issue: JiraIssue) -> dict[str, Any]:
        return {
            "key": issue.key,
            "summary": issue.fields.get("summary"),
            "status": (issue.fields.get("status") or {}).get("name"),
            "issueType": (issue.fields.get("issuetype") or {}).get("name"),
        }

