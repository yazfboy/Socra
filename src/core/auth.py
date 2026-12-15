"""Authentication, password hashing, session tokens, and RBAC for Socra LMS (Phase 7.1).

Security guarantees:
- Per-account random salt with PBKDF2-HMAC-SHA256 (200,000 iterations)
- Constant-time hash comparison via ``hmac.compare_digest``
- Session tokens generated via ``secrets.token_urlsafe(32)`` and stored ONLY as SHA-256 hashes
- ``password_hash`` is stripped from every public user payload returned by this module
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from src.core.db import Database
from src.schemas import utc_now_iso

PBKDF2_ALGORITHM = "pbkdf2_sha256"
PBKDF2_ITERATIONS = 200_000
SALT_BYTES = 16
DEFAULT_SESSION_TTL_HOURS = 24
DEFAULT_DEMO_PASSWORD = "Socra@2026"

DEMO_ACCOUNTS: tuple[dict[str, str], ...] = (
    {
        "user_id": "GV_001",
        "username": "gv_demo",
        "password": DEFAULT_DEMO_PASSWORD,
        "full_name": "TS. Nguyễn Văn Giảng",
        "role": "teacher",
        "class_name": "",
        "label": "GV Demo",
    },
    {
        "user_id": "SV2024_An",
        "username": "sv_an",
        "password": DEFAULT_DEMO_PASSWORD,
        "full_name": "Nguyễn Minh An",
        "role": "student",
        "class_name": "K69-CNTT01",
        "label": "SV Demo (An)",
    },
    {
        "user_id": "SV2024_Minh",
        "username": "sv_minh",
        "password": DEFAULT_DEMO_PASSWORD,
        "full_name": "Trần Đức Minh",
        "role": "student",
        "class_name": "K69-CNTT01",
        "label": "SV Demo (Minh)",
    },
)


# ---------------------------------------------------------------------------
# Cryptographic helpers (PBKDF2-HMAC-SHA256 + SHA-256 session tokens)
# ---------------------------------------------------------------------------

def hash_password(password: str, *, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Hash a plaintext password with a fresh per-account random salt."""
    if not isinstance(password, str) or not password:
        raise ValueError("Mật khẩu không được để trống.")
    salt = secrets.token_bytes(SALT_BYTES)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{PBKDF2_ALGORITHM}${iterations}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2 hash in constant time."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4:
        return False
    algorithm, iter_str, salt_hex, expected_hex = parts
    if algorithm != PBKDF2_ALGORITHM:
        return False
    try:
        iterations = int(iter_str)
        if iterations <= 0:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
    except ValueError:
        return False

    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(derived, expected)


def generate_session_token() -> str:
    """Generate a high-entropy URL-safe session token."""
    return secrets.token_urlsafe(32)


def hash_token(raw_token: str) -> str:
    """One-way SHA-256 hex digest used to store session tokens in SQLite."""
    return hashlib.sha256((raw_token or "").encode("utf-8")).hexdigest()


def sanitize_user(user_row: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Return a public copy of a user dict with ``password_hash`` removed."""
    if not user_row:
        return None
    clean = dict(user_row)
    clean.pop("password_hash", None)
    clean["role"] = clean.get("role") or "student"
    clean["is_active"] = bool(clean.get("is_active", 1))
    return clean


# ---------------------------------------------------------------------------
# Authorization (RBAC & Student Data Isolation)
# ---------------------------------------------------------------------------

def require_role(
    actor: Optional[dict[str, Any]],
    allowed_roles: str | Iterable[str],
) -> dict[str, Any]:
    """Raise PermissionError unless ``actor`` has one of ``allowed_roles``."""
    roles = {allowed_roles} if isinstance(allowed_roles, str) else set(allowed_roles)
    if not actor or not isinstance(actor, dict):
        raise PermissionError("Cần đăng nhập để thực hiện thao tác này.")
    if not bool(actor.get("is_active", True)):
        raise PermissionError("Tài khoản đã bị vô hiệu hóa.")
    actor_role = str(actor.get("role") or "")
    if actor_role not in roles:
        raise PermissionError(
            f"Tài khoản vai trò '{actor_role or 'guest'}' không có quyền thực hiện thao tác này."
        )
    return actor


def can_access_student_data(actor: Optional[dict[str, Any]], target_user_id: str) -> bool:
    """Teachers may access any student's data; students may only access their own."""
    if not actor or not isinstance(actor, dict):
        return False
    if not bool(actor.get("is_active", True)):
        return False
    role = str(actor.get("role") or "")
    if role == "teacher":
        return True
    if role == "student":
        return bool(target_user_id) and str(actor.get("user_id") or "") == str(target_user_id)
    return False


def require_student_data_access(actor: Optional[dict[str, Any]], target_user_id: str) -> None:
    """Enforce student-data isolation with ``PermissionError``."""
    if not can_access_student_data(actor, target_user_id):
        raise PermissionError("Bạn không có quyền truy cập dữ liệu của sinh viên khác.")


# ---------------------------------------------------------------------------
# AuthService
# ---------------------------------------------------------------------------

class AuthService:
    """SQLite-backed authentication & session-token service for Socra LMS."""

    def __init__(
        self,
        db: Database,
        *,
        auto_seed: bool = True,
        session_ttl_hours: int = DEFAULT_SESSION_TTL_HOURS,
    ) -> None:
        self.db = db
        self.session_ttl_hours = max(1, int(session_ttl_hours))
        if auto_seed:
            self.seed_demo_accounts()

    def seed_demo_accounts(self) -> list[dict[str, Any]]:
        """Idempotently seed demo teacher & student accounts (safe on repeated startup)."""
        seeded: list[dict[str, Any]] = []
        for acct in DEMO_ACCOUNTS:
            existing = self.db.get_user(acct["user_id"])
            if existing is None:
                rec = self.db.upsert_user(
                    user_id=acct["user_id"],
                    student_code=acct["user_id"],
                    display_name_redacted="[TEACHER]" if acct["role"] == "teacher" else "[STUDENT]",
                    full_name=acct["full_name"],
                    class_name=acct["class_name"],
                    username=acct["username"],
                    role=acct["role"],
                    password_hash=hash_password(acct["password"]),
                    is_active=1,
                )
            else:
                updates: dict[str, Any] = {}
                if not existing.get("username"):
                    updates["username"] = acct["username"]
                if not existing.get("role") or existing.get("role") != acct["role"]:
                    updates["role"] = acct["role"]
                if not existing.get("password_hash"):
                    updates["password_hash"] = hash_password(acct["password"])
                if not existing.get("full_name") and acct["full_name"]:
                    updates["full_name"] = acct["full_name"]
                if not existing.get("class_name") and acct["class_name"]:
                    updates["class_name"] = acct["class_name"]
                if updates:
                    rec = self.db.upsert_user(user_id=acct["user_id"], **updates)
                else:
                    rec = existing
            clean = sanitize_user(rec)
            if clean is not None:
                seeded.append(clean)
        return seeded

    def register_account(
        self,
        user_id: str,
        password: str,
        *,
        role: str = "student",
        username: Optional[str] = None,
        full_name: str = "",
        class_name: str = "",
    ) -> dict[str, Any]:
        """Create or update an account with a PBKDF2-hashed password."""
        clean_uid = (user_id or "").strip()
        if not clean_uid:
            raise ValueError("Mã tài khoản không được để trống.")
        if role not in ("student", "teacher"):
            raise ValueError(f"Vai trò không hợp lệ: {role!r}")
        rec = self.db.upsert_user(
            user_id=clean_uid,
            student_code=clean_uid,
            display_name_redacted="[TEACHER]" if role == "teacher" else "[STUDENT]",
            full_name=full_name,
            class_name=class_name,
            username=(username or clean_uid.lower()).strip(),
            role=role,
            password_hash=hash_password(password),
            is_active=1,
        )
        return sanitize_user(rec) or {}

    def authenticate(self, identifier: str, password: str) -> Optional[dict[str, Any]]:
        """Verify username/user_id + password. Returns sanitized user dict or None."""
        clean_ident = (identifier or "").strip()
        if not clean_ident or not password:
            return None
        user_row = self.db.get_user_by_identifier(clean_ident)
        if not user_row:
            return None
        if not bool(user_row.get("is_active", 1)):
            return None
        if not verify_password(password, str(user_row.get("password_hash") or "")):
            return None
        return sanitize_user(user_row)

    def login(
        self,
        identifier: str,
        password: str,
        *,
        ttl_hours: Optional[int] = None,
    ) -> Optional[dict[str, Any]]:
        """Authenticate and persist a hashed session token in SQLite."""
        user = self.authenticate(identifier, password)
        if user is None:
            return None

        raw_token = generate_session_token()
        token_digest = hash_token(raw_token)
        now = datetime.now(timezone.utc)
        hours = self.session_ttl_hours if ttl_hours is None else max(1, int(ttl_hours))
        expires_at = (now + timedelta(hours=hours)).isoformat()

        self.db.create_auth_session(
            token_hash=token_digest,
            user_id=user["user_id"],
            role=user["role"],
            created_at=now.isoformat(),
            expires_at=expires_at,
        )
        return {
            "token": raw_token,
            "user": user,
            "expires_at": expires_at,
        }

    def validate_session_token(self, raw_token: str) -> Optional[dict[str, Any]]:
        """Validate a raw session token against SQLite (non-revoked, non-expired, active user)."""
        token = (raw_token or "").strip()
        if not token:
            return None
        session_row = self.db.get_auth_session(hash_token(token))
        if not session_row:
            return None
        if int(session_row.get("revoked") or 0) != 0:
            return None
        try:
            expires_dt = datetime.fromisoformat(str(session_row["expires_at"]))
            if expires_dt.tzinfo is None:
                expires_dt = expires_dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
        if expires_dt <= datetime.now(timezone.utc):
            return None

        user_row = self.db.get_user(str(session_row["user_id"]))
        if not user_row or not bool(user_row.get("is_active", 1)):
            return None
        return sanitize_user(user_row)

    def logout(self, raw_token: str) -> None:
        """Revoke a session token so it can no longer be reused on reload."""
        token = (raw_token or "").strip()
        if not token:
            return
        self.db.revoke_auth_session(hash_token(token))

    @staticmethod
    def get_demo_presets() -> list[dict[str, str]]:
        """Return safe UI presets for demo quick-fill buttons (never includes hashes)."""
        return [
            {
                "user_id": acct["user_id"],
                "username": acct["username"],
                "password": acct["password"],
                "full_name": acct["full_name"],
                "role": acct["role"],
                "label": acct["label"],
            }
            for acct in DEMO_ACCOUNTS
        ]
