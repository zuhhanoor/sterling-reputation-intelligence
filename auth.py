"""
Sterling - login, sessions and roles.

- Passwords are never stored. Only a salted PBKDF2-SHA256 hash is kept (200,000 rounds).
- After a correct login the browser gets a random session token in a cookie (HttpOnly, SameSite=Strict).
  The token lasts 8 hours or until the person signs out.
- Two roles:
    approver - can see everything AND approve drafts
    viewer   - can see everything, create drafts, but cannot approve
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from database import log_audit, now_iso

SESSION_COOKIE = "sterling_session"
SESSION_HOURS = 8
PBKDF2_ROUNDS = 200_000

# Demo accounts created on the very first start. Change them before showing this to anyone outside class.
DEFAULT_USERS = [
    # username, display name, role, password
    ("admin", "Administrator", "approver", "sterling123"),
    ("analyst", "Analyst", "viewer", "analyst123"),
]


def hash_password(password, salt_hex):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), PBKDF2_ROUNDS).hex()


def seed_users(conn):
    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        return
    for username, display, role, password in DEFAULT_USERS:
        salt = secrets.token_hex(16)
        conn.execute(
            "INSERT INTO users (username, display_name, role, password_hash, salt, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (username, display, role, hash_password(password, salt), salt, now_iso()),
        )
    log_audit(conn, "USERS_CREATED", "system", "Created demo accounts: admin (approver) and analyst (viewer).")


def check_login(conn, username, password):
    row = conn.execute("SELECT * FROM users WHERE username = ?", ((username or "").strip().lower(),)).fetchone()
    if not row:
        hash_password(password or "", "00" * 16)   # same work either way, so timing gives nothing away
        return None
    if hmac.compare_digest(hash_password(password or "", row["salt"]), row["password_hash"]):
        return row
    return None


def create_session(conn, username):
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    conn.execute(
        "INSERT INTO sessions (token, username, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, username, now.isoformat(timespec="seconds"), (now + timedelta(hours=SESSION_HOURS)).isoformat(timespec="seconds")),
    )
    return token


def user_for_token(conn, token):
    if not token:
        return None
    row = conn.execute(
        """SELECT u.username, u.display_name, u.role, s.expires_at
           FROM sessions s JOIN users u ON u.username = s.username WHERE s.token = ?""",
        (token,),
    ).fetchone()
    if not row:
        return None
    if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
        return None
    return {"username": row["username"], "display_name": row["display_name"], "role": row["role"]}


def end_session(conn, token):
    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def session_cookie(token, max_age=SESSION_HOURS * 3600):
    return f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}"
