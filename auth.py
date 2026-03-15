"""Atlassian OAuth 2.0 (3LO) authentication for Jira Cloud."""
import json
import os
import secrets
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qs

import requests

from db import save_tokens, get_tokens, save_sites

OAUTH_CONFIG_PATH = Path.home() / ".jira-mcp-oauth.json"

SCOPES = [
    # Classic Jira Platform
    "read:jira-work",
    "write:jira-work",
    "read:jira-user",
    "offline_access",
    "read:me",
    # Jira Software (Agile) — granular scopes
    "read:board-scope:jira-software",
    "read:project:jira",
    "read:sprint:jira-software",
    "read:issue-details:jira",
    "read:jql:jira",
]

AUTHORIZE_URL = "https://auth.atlassian.com/authorize"
TOKEN_URL = "https://auth.atlassian.com/oauth/token"
ME_URL = "https://api.atlassian.com/me"
RESOURCES_URL = "https://api.atlassian.com/oauth/token/accessible-resources"

CALLBACK_PORT = 8456
REDIRECT_URI = f"http://localhost:{CALLBACK_PORT}/callback"


def get_oauth_config() -> dict:
    """Get OAuth client config from environment or file."""
    client_id = os.environ.get("ATLASSIAN_CLIENT_ID")
    client_secret = os.environ.get("ATLASSIAN_CLIENT_SECRET")

    if client_id and client_secret:
        return {
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": REDIRECT_URI,
        }

    if OAUTH_CONFIG_PATH.exists():
        config = json.loads(OAUTH_CONFIG_PATH.read_text())
        config.setdefault("redirect_uri", REDIRECT_URI)
        return config

    raise ValueError(
        "No OAuth credentials found. Set ATLASSIAN_CLIENT_ID and ATLASSIAN_CLIENT_SECRET "
        f"environment variables, or create {OAUTH_CONFIG_PATH} with "
        '{"client_id": "...", "client_secret": "...", "redirect_uri": "http://localhost:8456/callback"}'
    )


def authenticate():
    """
    Run full Atlassian OAuth 2.0 (3LO) flow.
    Opens browser, captures callback, exchanges code, discovers sites.
    Returns (account_id, email, sites).
    """
    config = get_oauth_config()
    state = secrets.token_urlsafe(32)

    # Build authorization URL
    params = {
        "audience": "api.atlassian.com",
        "client_id": config["client_id"],
        "scope": " ".join(SCOPES),
        "redirect_uri": config["redirect_uri"],
        "state": state,
        "response_type": "code",
        "prompt": "consent",
    }
    auth_url = f"{AUTHORIZE_URL}?{urlencode(params)}"

    # Capture the authorization code via local HTTP server
    captured = {}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            query = parse_qs(urlparse(self.path).query)

            if query.get("error"):
                captured["error"] = query["error"][0]
                self.send_response(400)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(b"<h1>Authentication failed</h1><p>You can close this tab.</p>")
                return

            captured["code"] = query.get("code", [None])[0]
            captured["state"] = query.get("state", [None])[0]

            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h1>Authenticated!</h1><p>You can close this tab and return to the terminal.</p>")

        def log_message(self, format, *args):
            pass  # Suppress request logs

    server = HTTPServer(("localhost", CALLBACK_PORT), CallbackHandler)
    webbrowser.open(auth_url)
    print(f"Opened browser for Atlassian sign-in. Waiting for callback on port {CALLBACK_PORT}...")
    server.handle_request()
    server.server_close()

    if "error" in captured:
        raise ValueError(f"OAuth error: {captured['error']}")

    code = captured.get("code")
    if not code:
        raise ValueError("No authorization code received")

    if captured.get("state") != state:
        raise ValueError("OAuth state mismatch — possible CSRF attack")

    # Exchange code for tokens
    token_resp = requests.post(TOKEN_URL, json={
        "grant_type": "authorization_code",
        "client_id": config["client_id"],
        "client_secret": config["client_secret"],
        "code": code,
        "redirect_uri": config["redirect_uri"],
    })
    token_resp.raise_for_status()
    token_data = token_resp.json()

    access_token = token_data["access_token"]
    refresh_token = token_data["refresh_token"]
    expires_in = token_data.get("expires_in", 3600)
    expiry = datetime.now(timezone.utc) + timedelta(seconds=expires_in)

    # Fetch user identity
    me_resp = requests.get(ME_URL, headers={"Authorization": f"Bearer {access_token}"})
    me_resp.raise_for_status()
    me_data = me_resp.json()
    account_id = me_data["account_id"]
    email = me_data.get("email", "")

    # Discover accessible sites
    sites = discover_sites(access_token)

    # Save everything to DB
    save_tokens(
        account_id=account_id,
        email=email,
        access_token=access_token,
        refresh_token=refresh_token,
        expiry=expiry,
        scopes=" ".join(SCOPES),
    )
    save_sites(sites, account_id)

    return account_id, email, sites


def discover_sites(access_token: str) -> list[dict]:
    """Fetch accessible Jira Cloud sites for the authenticated user."""
    resp = requests.get(
        RESOURCES_URL,
        headers={"Authorization": f"Bearer {access_token}"},
    )
    resp.raise_for_status()
    resources = resp.json()

    sites = []
    for r in resources:
        # Only include sites with Jira access
        scopes = r.get("scopes", [])
        if any("jira" in s for s in scopes) or not scopes:
            sites.append({
                "id": r["id"],
                "name": r["name"],
                "url": r.get("url", ""),
            })
    return sites


def get_access_token() -> tuple[str, str] | None:
    """
    Get a valid access token, auto-refreshing if expired.
    Returns (access_token, account_id) or None if not authenticated.
    Critical: saves new rotating refresh_token on every refresh.
    """
    tokens = get_tokens()
    if not tokens:
        return None

    # Check if token is still valid (with 60s buffer)
    if tokens["expiry"] and tokens["expiry"] > datetime.now(timezone.utc) + timedelta(seconds=60):
        return tokens["access_token"], tokens["account_id"]

    # Token expired — refresh
    config = get_oauth_config()
    resp = requests.post(TOKEN_URL, json={
        "grant_type": "refresh_token",
        "client_id": config["client_id"],
        "client_secret": config["client_secret"],
        "refresh_token": tokens["refresh_token"],
    })

    if resp.status_code != 200:
        return None

    data = resp.json()
    new_expiry = datetime.now(timezone.utc) + timedelta(seconds=data.get("expires_in", 3600))

    # Atlassian uses rotating refresh tokens — save the new one immediately
    save_tokens(
        account_id=tokens["account_id"],
        email=tokens["email"],
        access_token=data["access_token"],
        refresh_token=data.get("refresh_token", tokens["refresh_token"]),
        expiry=new_expiry,
        scopes=tokens["scopes"],
    )

    return data["access_token"], tokens["account_id"]


def resolve_site(name: str) -> dict | None:
    """
    Resolve a site name to its cloud_id.
    Case-insensitive lookup, refreshes from API if not found locally.
    Returns {"cloud_id": ..., "name": ..., "url": ...} or None.
    """
    from db import get_site_by_name

    site = get_site_by_name(name)
    if site:
        return site

    # Not found locally — try refreshing site list
    result = get_access_token()
    if not result:
        return None

    access_token, account_id = result
    sites = discover_sites(access_token)
    save_sites(sites, account_id)

    return get_site_by_name(name)
