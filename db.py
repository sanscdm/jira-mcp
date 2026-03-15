"""SQLite storage for Jira OAuth tokens and site mappings."""
import sqlite3
from pathlib import Path
from datetime import datetime

DB_PATH = Path.home() / ".jira-mcp-tokens.db"


def get_connection():
    """Get database connection and ensure tables exist."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS auth (
            account_id TEXT PRIMARY KEY,
            email TEXT,
            access_token TEXT NOT NULL,
            refresh_token TEXT NOT NULL,
            token_expiry TEXT,
            scopes TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sites (
            cloud_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            url TEXT,
            account_id TEXT,
            FOREIGN KEY (account_id) REFERENCES auth(account_id)
        )
    """)
    conn.commit()
    return conn


def save_tokens(account_id: str, email: str, access_token: str, refresh_token: str,
                expiry: datetime | None = None, scopes: str | None = None):
    """Save or update OAuth tokens."""
    conn = get_connection()
    expiry_str = expiry.isoformat() if expiry else None

    conn.execute("""
        INSERT OR REPLACE INTO auth (account_id, email, access_token, refresh_token, token_expiry, scopes)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (account_id, email, access_token, refresh_token, expiry_str, scopes))
    conn.commit()
    conn.close()


def get_tokens() -> dict | None:
    """Get the stored OAuth tokens (single-user model)."""
    conn = get_connection()
    cursor = conn.execute(
        "SELECT account_id, email, access_token, refresh_token, token_expiry, scopes FROM auth LIMIT 1"
    )
    row = cursor.fetchone()
    conn.close()

    if not row:
        return None

    return {
        "account_id": row[0],
        "email": row[1],
        "access_token": row[2],
        "refresh_token": row[3],
        "expiry": datetime.fromisoformat(row[4]) if row[4] else None,
        "scopes": row[5],
    }


def save_sites(sites: list[dict], account_id: str):
    """Save accessible Jira sites. Each dict needs: id, name, url."""
    conn = get_connection()
    for site in sites:
        conn.execute("""
            INSERT OR REPLACE INTO sites (cloud_id, name, url, account_id)
            VALUES (?, ?, ?, ?)
        """, (site["id"], site["name"], site["url"], account_id))
    conn.commit()
    conn.close()


def get_site_by_name(name: str) -> dict | None:
    """Look up a site by name (case-insensitive, substring match)."""
    conn = get_connection()
    # Try exact match first (case-insensitive)
    cursor = conn.execute(
        "SELECT cloud_id, name, url FROM sites WHERE LOWER(name) = LOWER(?)", (name,)
    )
    row = cursor.fetchone()

    if not row:
        # Fall back to substring match
        cursor = conn.execute(
            "SELECT cloud_id, name, url FROM sites WHERE LOWER(name) LIKE LOWER(?)",
            (f"%{name}%",)
        )
        row = cursor.fetchone()

    conn.close()

    if not row:
        return None

    return {"cloud_id": row[0], "name": row[1], "url": row[2]}


def list_sites() -> list[dict]:
    """List all accessible Jira sites."""
    conn = get_connection()
    cursor = conn.execute("SELECT cloud_id, name, url FROM sites")
    sites = [{"cloud_id": row[0], "name": row[1], "url": row[2]} for row in cursor.fetchall()]
    conn.close()
    return sites


def remove_auth():
    """Remove all auth data and sites."""
    conn = get_connection()
    conn.execute("DELETE FROM sites")
    conn.execute("DELETE FROM auth")
    conn.commit()
    conn.close()


def is_authenticated() -> bool:
    """Check if we have stored tokens."""
    return get_tokens() is not None
