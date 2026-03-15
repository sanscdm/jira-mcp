# Jira MCP

A FastMCP server for Jira Cloud API with OAuth 2.0 authentication.

## Features

- Search issues (JQL)
- Get/create/update issues
- List projects
- Manage sprints (for Jira Software)
- And more...

## Setup

### 1. Create Jira OAuth App

1. Go to [https://developer.atlassian.com/console/myapps/](https://developer.atlassian.com/console/myapps/)
2. Click "Create" → "OAuth 2.0 integration"
3. Name it (e.g., "MCP Tool")
4. Under "Permissions", add:
   - `read:jira-work`
   - `write:jira-work`
   - `read:jira-user`
5. Under "Callback URL", add: `http://localhost:8456/callback`
6. Copy `Client ID` and `Client Secret`

### 2. Set Environment Variables

```bash
export ATLASSIAN_CLIENT_ID="your-client-id"
export ATLASSIAN_CLIENT_SECRET="your-client-secret"
```

### 3. Run the Server

```bash
# Using uv (recommended)
uv run --directory /path/to/jira-mcp python server.py

# Or with pip
pip install -r requirements.txt
python server.py
```

On first run, it will open a browser window for OAuth authorization. After completing, tokens are stored in `~/.jira-mcp-oauth.json`.

### 4. Connect via mcporter

Add to your `mcporter.json`:

```json
{
  "mcpServers": {
    "jira": {
      "command": "/path/to/uv",
      "args": [
        "run",
        "--directory",
        "/path/to/jira-mcp",
        "python",
        "server.py"
      ],
      "env": {
        "ATLASSIAN_CLIENT_ID": "your-client-id",
        "ATLASSIAN_CLIENT_SECRET": "your-client-secret"
      }
    }
  }
}
```

## Requirements

- Python 3.10+
- `uv` (optional, but recommended)

## License

MIT
