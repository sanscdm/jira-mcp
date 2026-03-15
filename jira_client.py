"""Jira REST API v3 + Agile API v1 wrapper with rate-limit retry."""
import time

import requests

BASE_URL = "https://api.atlassian.com/ex/jira/{cloud_id}"


# --- ADF (Atlassian Document Format) helpers ---

def _text_to_adf(text: str) -> dict:
    """Convert plain text string to minimal ADF document."""
    return {
        "type": "doc",
        "version": 1,
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {"type": "text", "text": text}
                ]
            }
        ]
    }


def _adf_to_text(adf) -> str:
    """Recursively extract plain text from ADF document."""
    if not adf or not isinstance(adf, dict):
        return str(adf) if adf else ""
    if adf.get("type") == "text":
        return adf.get("text", "")
    parts = []
    for node in adf.get("content", []):
        parts.append(_adf_to_text(node))
    return "\n".join(filter(None, parts))


def _request(method: str, access_token: str, cloud_id: str, path: str,
             json_body: dict | None = None, params: dict | None = None) -> dict | list:
    """
    Make an authenticated request to the Jira API.
    Retries on 429 with exponential backoff (max 3 retries).
    """
    url = f"{BASE_URL.format(cloud_id=cloud_id)}{path}"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }

    for attempt in range(4):
        resp = requests.request(
            method, url, headers=headers, json=json_body, params=params,
        )

        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", 2 ** attempt))
            if attempt < 3:
                time.sleep(retry_after)
                continue

        if resp.status_code == 401 and "/agile/" in path:
            raise PermissionError(
                "401 Unauthorized on Jira Agile API. "
                "Your OAuth token may be missing agile scopes. "
                "Run authenticate() to re-authorize with updated permissions."
            )
        resp.raise_for_status()
        if resp.status_code == 204:
            return {}
        return resp.json()

    raise requests.HTTPError("Rate limited after 4 attempts")


# --- Issues ---

def search_issues(access_token: str, cloud_id: str, jql: str, max_results: int = 20) -> dict:
    """Search issues with JQL (v3 cursor-based). Returns response with issues array."""
    return _request("POST", access_token, cloud_id, "/rest/api/3/search/jql", json_body={
        "jql": jql,
        "maxResults": max_results,
        "fields": ["summary", "status", "assignee", "priority", "issuetype", "created", "updated", "labels"],
    })


def get_issue(access_token: str, cloud_id: str, issue_key: str) -> dict:
    """Get full issue details by key (e.g. PROJ-123)."""
    return _request("GET", access_token, cloud_id, f"/rest/api/3/issue/{issue_key}")


def create_issue(access_token: str, cloud_id: str, project: str, summary: str,
                 issue_type: str = "Task", description: str = "",
                 assignee: str = "", priority: str = "", labels: list[str] | None = None,
                 parent: str = "") -> dict:
    """Create a new issue. Set parent to a key like 'PROJ-123' to create a subtask."""
    fields = {
        "project": {"key": project},
        "summary": summary,
        "issuetype": {"name": issue_type},
    }
    if parent:
        fields["parent"] = {"key": parent}
    if description:
        fields["description"] = _text_to_adf(description)
    if assignee:
        fields["assignee"] = {"accountId": assignee}
    if priority:
        fields["priority"] = {"name": priority}
    if labels:
        fields["labels"] = labels

    return _request("POST", access_token, cloud_id, "/rest/api/3/issue", json_body={"fields": fields})


def delete_issue(access_token: str, cloud_id: str, issue_key: str, delete_subtasks: bool = True) -> dict:
    """Delete an issue. Optionally deletes subtasks too."""
    params = {"deleteSubtasks": "true" if delete_subtasks else "false"}
    return _request("DELETE", access_token, cloud_id, f"/rest/api/3/issue/{issue_key}", params=params)


def update_issue(access_token: str, cloud_id: str, issue_key: str, fields: dict) -> dict:
    """Update issue fields. fields dict is passed directly to the API."""
    return _request("PUT", access_token, cloud_id, f"/rest/api/3/issue/{issue_key}",
                    json_body={"fields": fields})


def get_transitions(access_token: str, cloud_id: str, issue_key: str) -> list[dict]:
    """Get available transitions for an issue."""
    result = _request("GET", access_token, cloud_id, f"/rest/api/3/issue/{issue_key}/transitions")
    return result.get("transitions", [])


def transition_issue(access_token: str, cloud_id: str, issue_key: str, transition_id: str) -> dict:
    """Transition an issue to a new status."""
    return _request("POST", access_token, cloud_id, f"/rest/api/3/issue/{issue_key}/transitions",
                    json_body={"transition": {"id": transition_id}})


def add_comment(access_token: str, cloud_id: str, issue_key: str, body: str) -> dict:
    """Add a comment to an issue."""
    return _request("POST", access_token, cloud_id, f"/rest/api/3/issue/{issue_key}/comment",
                    json_body={"body": _text_to_adf(body)})


def get_comments(access_token: str, cloud_id: str, issue_key: str) -> list[dict]:
    """Get all comments on an issue."""
    result = _request("GET", access_token, cloud_id, f"/rest/api/3/issue/{issue_key}/comment")
    return result.get("comments", [])


# --- Users ---

def search_users(access_token: str, cloud_id: str, query: str) -> list[dict]:
    """Search for users by display name or email. Returns list of user objects."""
    return _request("GET", access_token, cloud_id, "/rest/api/3/user/search",
                    params={"query": query, "maxResults": 10})


def get_users_assignable(access_token: str, cloud_id: str, project: str, query: str = "") -> list[dict]:
    """Get users assignable to issues in a project, optionally filtered by query."""
    params = {"project": project, "maxResults": 20}
    if query:
        params["query"] = query
    return _request("GET", access_token, cloud_id, "/rest/api/3/user/assignable/search", params=params)


# --- Projects ---

def list_projects(access_token: str, cloud_id: str) -> list[dict]:
    """List all accessible projects."""
    return _request("GET", access_token, cloud_id, "/rest/api/3/project")


# --- Agile / Boards / Sprints ---

def list_boards(access_token: str, cloud_id: str, project_key: str = "") -> dict:
    """List boards, optionally filtered by project key."""
    params = {}
    if project_key:
        params["projectKeyOrId"] = project_key
    return _request("GET", access_token, cloud_id, "/rest/agile/1.0/board", params=params)


def list_sprints(access_token: str, cloud_id: str, board_id: int) -> dict:
    """List sprints for a board."""
    return _request("GET", access_token, cloud_id, f"/rest/agile/1.0/board/{board_id}/sprint")


def get_sprint_issues(access_token: str, cloud_id: str, sprint_id: int) -> dict:
    """Get issues in a sprint."""
    return _request("GET", access_token, cloud_id, f"/rest/agile/1.0/sprint/{sprint_id}/issue")
