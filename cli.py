#!/usr/bin/env python3
"""CLI for managing Jira MCP authentication."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import db
import auth


def main():
    if len(sys.argv) < 2:
        print("Jira MCP CLI")
        print("")
        print("Usage:")
        print("  python cli.py auth      - Authenticate with Atlassian (opens browser)")
        print("  python cli.py sites     - List accessible Jira sites")
        print("  python cli.py status    - Show authentication status")
        print("  python cli.py logout    - Remove all auth data")
        return

    command = sys.argv[1]

    if command == "auth":
        print("Starting Atlassian OAuth flow...")
        print("A browser window will open. Please sign in with your Atlassian account.")
        try:
            account_id, email, sites = auth.authenticate()
            print(f"\nAuthenticated as {email} (account: {account_id})")
            print(f"\nAccessible sites ({len(sites)}):")
            for s in sites:
                print(f"  - {s['name']} ({s['url']})")
        except Exception as e:
            print(f"Authentication failed: {e}")

    elif command == "sites":
        sites = db.list_sites()
        if sites:
            print(f"Accessible Jira sites ({len(sites)}):")
            for s in sites:
                print(f"  - {s['name']} (cloud_id: {s['cloud_id']}, url: {s['url']})")
        else:
            print("No sites found. Run 'python cli.py auth' first.")

    elif command == "status":
        tokens = db.get_tokens()
        if tokens:
            print(f"Authenticated: Yes")
            print(f"Email: {tokens['email']}")
            print(f"Account ID: {tokens['account_id']}")
            expiry = tokens['expiry']
            if expiry:
                print(f"Token expires: {expiry.isoformat()}")
            sites = db.list_sites()
            print(f"Sites: {len(sites)}")
            for s in sites:
                print(f"  - {s['name']}")
        else:
            print("Not authenticated. Run 'python cli.py auth' first.")

    elif command == "logout":
        db.remove_auth()
        print("Logged out. All auth data and site mappings removed.")

    else:
        print(f"Unknown command: {command}")
        print("Available commands: auth, sites, status, logout")


if __name__ == "__main__":
    main()
