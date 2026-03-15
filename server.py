"""Jira MCP Server - Multi-site Jira access for Claude."""
import sys
from pathlib import Path

# Add current directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from mcp.server.fastmcp import FastMCP

import db
import auth
import jira_client

# Create MCP server
mcp = FastMCP("jira-multi")


def _resolve(site: str) -> tuple[str, str] | str:
    """
    Validate auth and resolve site name to (access_token, cloud_id).
    Returns error string on failure.
    """
    result = auth.get_access_token()
    if not result:
        return "Not authenticated. Use authenticate() first."

    access_token, _ = result

    site_info = auth.resolve_site(site)
    if not site_info:
        sites = db.list_sites()
        available = ", ".join(s["name"] for s in sites) if sites else "none"
        return f"Site '{site}' not found. Available sites: {available}"

    return access_token, site_info["cloud_id"]


# --- Auth tools ---

@mcp.tool()
def authenticate() -> str:
    """
    Start Atlassian OAuth flow to authenticate with Jira Cloud.
    Opens a browser window for sign-in.
    """
    try:
        account_id, email, sites = auth.authenticate()
        site_names = ", ".join(s["name"] for s in sites)
        return f"Authenticated as {email} (account: {account_id})\nAccessible sites: {site_names}"
    except Exception as e:
        return f"Authentication failed: {str(e)}"


@mcp.tool()
def list_sites() -> str:
    """
    List all accessible Jira Cloud sites.
    Use this to see which sites are available for other commands.
    """
    sites = db.list_sites()
    if not sites:
        return "No sites found. Use authenticate() first."
    result = "Accessible Jira sites:\n"
    for s in sites:
        result += f"- {s['name']} (URL: {s['url']})\n"
    return result


# --- Issue tools ---

@mcp.tool()
def search_issues(site: str, jql: str, max_results: int = 20) -> str:
    """
    Search Jira issues using JQL.

    Args:
        site: Jira site name (from list_sites)
        jql: JQL query string (e.g., "project = PROJ AND status = 'In Progress'")
        max_results: Maximum number of results (default 20)
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        data = jira_client.search_issues(access_token, cloud_id, jql, max_results)
        issues = data.get("issues", [])
        if not issues:
            return f"No issues found for: {jql}"

        result = f"Found {len(issues)} issues:\n\n"
        for issue in issues:
            fields = issue.get("fields", {})
            key = issue["key"]
            summary = fields.get("summary", "")
            status = fields.get("status", {}).get("name", "")
            assignee = fields.get("assignee", {})
            assignee_name = assignee.get("displayName", "Unassigned") if assignee else "Unassigned"
            priority = fields.get("priority", {})
            priority_name = priority.get("name", "") if priority else ""
            issue_type = fields.get("issuetype", {}).get("name", "")
            labels = ", ".join(fields.get("labels", []))

            result += f"{key}: {summary}\n"
            result += f"  Type: {issue_type} | Status: {status} | Priority: {priority_name}\n"
            result += f"  Assignee: {assignee_name}"
            if labels:
                result += f" | Labels: {labels}"
            result += "\n"
            result += "-" * 40 + "\n"

        return result
    except Exception as e:
        return f"Error searching issues: {str(e)}"


@mcp.tool()
def get_issue(site: str, issue_key: str) -> str:
    """
    Get full details of a Jira issue.

    Args:
        site: Jira site name
        issue_key: Issue key (e.g., "PROJ-123")
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        issue = jira_client.get_issue(access_token, cloud_id, issue_key)
        fields = issue.get("fields", {})

        status = fields.get("status", {}).get("name", "")
        assignee = fields.get("assignee", {})
        assignee_name = assignee.get("displayName", "Unassigned") if assignee else "Unassigned"
        priority = fields.get("priority", {})
        priority_name = priority.get("name", "") if priority else ""
        issue_type = fields.get("issuetype", {}).get("name", "")
        labels = ", ".join(fields.get("labels", []))
        description_raw = fields.get("description")
        description = jira_client._adf_to_text(description_raw) if isinstance(description_raw, dict) else (description_raw or "")
        created = fields.get("created", "")
        updated = fields.get("updated", "")
        reporter = fields.get("reporter", {})
        reporter_name = reporter.get("displayName", "") if reporter else ""

        result = f"{issue['key']}: {fields.get('summary', '')}\n"
        result += f"Type: {issue_type}\n"
        result += f"Status: {status}\n"
        result += f"Priority: {priority_name}\n"
        result += f"Assignee: {assignee_name}\n"
        result += f"Reporter: {reporter_name}\n"
        if labels:
            result += f"Labels: {labels}\n"
        result += f"Created: {created}\n"
        result += f"Updated: {updated}\n"
        if description:
            result += f"\n--- Description ---\n{description}\n"

        return result
    except Exception as e:
        return f"Error getting issue: {str(e)}"


@mcp.tool()
def create_issue(site: str, project: str, summary: str, issue_type: str = "Task",
                 description: str = "", assignee: str = "", priority: str = "",
                 labels: str = "", parent: str = "") -> str:
    """
    Create a new Jira issue.

    Args:
        site: Jira site name
        project: Project key (e.g., "PROJ")
        summary: Issue title/summary
        issue_type: Issue type (default "Task"). Common: Task, Bug, Story, Epic, Sub-task
        description: Issue description (optional)
        assignee: Assignee account ID (optional)
        priority: Priority name like "High", "Medium", "Low" (optional)
        labels: Comma-separated labels (optional)
        parent: Parent issue key for subtasks (e.g., "PROJ-123"). Sets issue_type to "Sub-task" automatically if not specified.
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        if parent and issue_type == "Task":
            issue_type = "Sub-task"
        label_list = [l.strip() for l in labels.split(",") if l.strip()] if labels else None
        result = jira_client.create_issue(
            access_token, cloud_id, project, summary, issue_type,
            description, assignee, priority, label_list, parent,
        )
        return f"Created issue: {result.get('key', 'unknown')} (ID: {result.get('id', '')})"
    except Exception as e:
        return f"Error creating issue: {str(e)}"


@mcp.tool()
def delete_issue(site: str, issue_key: str, delete_subtasks: bool = True) -> str:
    """
    Delete a Jira issue. Subtasks are deleted by default.

    Args:
        site: Jira site name
        issue_key: Issue key (e.g., "PROJ-123")
        delete_subtasks: Also delete subtasks (default True)
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        jira_client.delete_issue(access_token, cloud_id, issue_key, delete_subtasks)
        return f"Deleted {issue_key}."
    except Exception as e:
        return f"Error deleting issue: {str(e)}"


@mcp.tool()
def update_issue(site: str, issue_key: str, summary: str = "", description: str = "",
                 assignee: str = "", priority: str = "", labels: str = "") -> str:
    """
    Update fields on an existing Jira issue.

    Args:
        site: Jira site name
        issue_key: Issue key (e.g., "PROJ-123")
        summary: New summary (optional)
        description: New description (optional)
        assignee: New assignee account ID (optional)
        priority: New priority name (optional)
        labels: Comma-separated labels to set (optional)
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        fields = {}
        if summary:
            fields["summary"] = summary
        if description:
            fields["description"] = jira_client._text_to_adf(description)
        if assignee:
            fields["assignee"] = {"accountId": assignee}
        if priority:
            fields["priority"] = {"name": priority}
        if labels:
            fields["labels"] = [l.strip() for l in labels.split(",") if l.strip()]

        if not fields:
            return "No fields specified to update."

        jira_client.update_issue(access_token, cloud_id, issue_key, fields)
        return f"Updated {issue_key} successfully."
    except Exception as e:
        return f"Error updating issue: {str(e)}"


@mcp.tool()
def transition_issue(site: str, issue_key: str, transition_name: str) -> str:
    """
    Transition an issue to a new status (e.g., "In Progress", "Done").

    Args:
        site: Jira site name
        issue_key: Issue key (e.g., "PROJ-123")
        transition_name: Name of the transition (e.g., "Start Progress", "Done")
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        transitions = jira_client.get_transitions(access_token, cloud_id, issue_key)

        # Find matching transition (case-insensitive)
        match = None
        for t in transitions:
            if t["name"].lower() == transition_name.lower():
                match = t
                break

        if not match:
            # Substring fallback
            for t in transitions:
                if transition_name.lower() in t["name"].lower():
                    match = t
                    break

        if not match:
            available = ", ".join(f"'{t['name']}'" for t in transitions)
            return f"Transition '{transition_name}' not found for {issue_key}. Available: {available}"

        jira_client.transition_issue(access_token, cloud_id, issue_key, match["id"])
        return f"Transitioned {issue_key} via '{match['name']}'."
    except Exception as e:
        return f"Error transitioning issue: {str(e)}"


@mcp.tool()
def add_comment(site: str, issue_key: str, body: str) -> str:
    """
    Add a comment to a Jira issue.

    Args:
        site: Jira site name
        issue_key: Issue key (e.g., "PROJ-123")
        body: Comment text
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        result = jira_client.add_comment(access_token, cloud_id, issue_key, body)
        return f"Comment added to {issue_key} (ID: {result.get('id', '')})"
    except Exception as e:
        return f"Error adding comment: {str(e)}"


@mcp.tool()
def get_comments(site: str, issue_key: str) -> str:
    """
    Get all comments on a Jira issue.

    Args:
        site: Jira site name
        issue_key: Issue key (e.g., "PROJ-123")
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        comments = jira_client.get_comments(access_token, cloud_id, issue_key)
        if not comments:
            return f"No comments on {issue_key}."

        result = f"Comments on {issue_key} ({len(comments)}):\n\n"
        for c in comments:
            author = c.get("author", {}).get("displayName", "Unknown")
            created = c.get("created", "")
            body_raw = c.get("body")
            body = jira_client._adf_to_text(body_raw) if isinstance(body_raw, dict) else (body_raw or "")
            result += f"[{author}] ({created}):\n{body}\n"
            result += "-" * 40 + "\n"
        return result
    except Exception as e:
        return f"Error getting comments: {str(e)}"


# --- User tools ---

@mcp.tool()
def search_users(site: str, query: str, project: str = "") -> str:
    """
    Search for Jira users by name or email. Use this to find a user's account ID
    for assigning issues.

    Args:
        site: Jira site name
        query: Search query (name or email)
        project: If provided, only returns users assignable to this project key
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        if project:
            users = jira_client.get_users_assignable(access_token, cloud_id, project, query)
        else:
            users = jira_client.search_users(access_token, cloud_id, query)

        if not users:
            return f"No users found for '{query}'."

        result = f"Users matching '{query}':\n"
        for u in users:
            name = u.get("displayName", "")
            account_id = u.get("accountId", "")
            email = u.get("emailAddress", "")
            result += f"- {name} | accountId: {account_id}"
            if email:
                result += f" | email: {email}"
            result += "\n"
        return result
    except Exception as e:
        return f"Error searching users: {str(e)}"


# --- Project / Board tools ---

@mcp.tool()
def list_projects(site: str) -> str:
    """
    List all projects on a Jira site.

    Args:
        site: Jira site name
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        projects = jira_client.list_projects(access_token, cloud_id)
        if not projects:
            return "No projects found."

        result = f"Projects ({len(projects)}):\n"
        for p in projects:
            result += f"- {p['key']}: {p['name']}"
            if p.get("projectTypeKey"):
                result += f" ({p['projectTypeKey']})"
            result += "\n"
        return result
    except Exception as e:
        return f"Error listing projects: {str(e)}"


@mcp.tool()
def list_boards(site: str, project: str = "") -> str:
    """
    List Jira boards, optionally filtered by project.

    Args:
        site: Jira site name
        project: Project key to filter by (optional)
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        data = jira_client.list_boards(access_token, cloud_id, project)
        boards = data.get("values", [])
        if not boards:
            return "No boards found."

        result = f"Boards ({len(boards)}):\n"
        for b in boards:
            result += f"- ID: {b['id']} | {b['name']} ({b.get('type', '')})\n"
        return result
    except PermissionError as e:
        return str(e)
    except Exception as e:
        return f"Error listing boards: {str(e)}"


@mcp.tool()
def list_sprints(site: str, board_id: int) -> str:
    """
    List sprints for a board.

    Args:
        site: Jira site name
        board_id: Board ID (from list_boards)
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        data = jira_client.list_sprints(access_token, cloud_id, board_id)
        sprints = data.get("values", [])
        if not sprints:
            return "No sprints found."

        result = f"Sprints ({len(sprints)}):\n"
        for s in sprints:
            result += f"- ID: {s['id']} | {s['name']} | State: {s.get('state', '')}"
            if s.get("startDate"):
                result += f" | Start: {s['startDate']}"
            if s.get("endDate"):
                result += f" | End: {s['endDate']}"
            result += "\n"
        return result
    except PermissionError as e:
        return str(e)
    except Exception as e:
        return f"Error listing sprints: {str(e)}"


@mcp.tool()
def get_sprint_issues(site: str, sprint_id: int) -> str:
    """
    Get issues in a sprint.

    Args:
        site: Jira site name
        sprint_id: Sprint ID (from list_sprints)
    """
    resolved = _resolve(site)
    if isinstance(resolved, str):
        return resolved
    access_token, cloud_id = resolved

    try:
        data = jira_client.get_sprint_issues(access_token, cloud_id, sprint_id)
        issues = data.get("issues", [])
        if not issues:
            return "No issues in this sprint."

        result = f"Sprint issues ({len(issues)}):\n\n"
        for issue in issues:
            fields = issue.get("fields", {})
            key = issue["key"]
            summary = fields.get("summary", "")
            status = fields.get("status", {}).get("name", "")
            assignee = fields.get("assignee", {})
            assignee_name = assignee.get("displayName", "Unassigned") if assignee else "Unassigned"

            result += f"{key}: {summary}\n"
            result += f"  Status: {status} | Assignee: {assignee_name}\n"
            result += "-" * 40 + "\n"

        return result
    except PermissionError as e:
        return str(e)
    except Exception as e:
        return f"Error getting sprint issues: {str(e)}"


if __name__ == "__main__":
    mcp.run()
