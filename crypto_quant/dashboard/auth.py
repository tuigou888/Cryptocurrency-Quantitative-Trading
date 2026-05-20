"""JWT-based authentication for dashboard API endpoints."""

import os
import time
import hmac
import hashlib
import base64
import json
import secrets
from functools import wraps
from pathlib import Path

from flask import request, jsonify

# ---------------------------------------------------------------------------
# JWT Secret Management
# ---------------------------------------------------------------------------

_JWT_SECRET_FILE = Path(__file__).resolve().parent.parent / ".jwt_secret"


def _get_jwt_secret() -> str:
    """Return JWT secret from env var or persisted file."""
    env_secret = os.environ.get("JWT_SECRET")
    if env_secret:
        return env_secret

    if _JWT_SECRET_FILE.exists():
        return _JWT_SECRET_FILE.read_text(encoding="utf-8").strip()

    # Generate random 32-byte key and persist
    new_secret = secrets.token_hex(32)
    _JWT_SECRET_FILE.write_text(new_secret, encoding="utf-8")
    return new_secret


# ---------------------------------------------------------------------------
# Minimal JWT implementation (no external dependency)
# ---------------------------------------------------------------------------

def _base64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("utf-8")


def _base64url_decode(s: str) -> bytes:
    padding = 4 - len(s) % 4
    if padding != 4:
        s += "=" * padding
    return base64.urlsafe_b64decode(s)


def _create_token(payload: dict, secret: str, expiry_hours: int = 24) -> str:
    """Create a simple JWT-like token (HMAC-SHA256)."""
    header = {"alg": "HS256", "typ": "JWT"}
    now = int(time.time())
    payload["iat"] = now
    payload["exp"] = now + expiry_hours * 3600

    header_b64 = _base64url_encode(json.dumps(header, separators=(",", ":")).encode())
    payload_b64 = _base64url_encode(json.dumps(payload, separators=(",", ":")).encode())

    signing_input = f"{header_b64}.{payload_b64}"
    signature = hmac.new(
        secret.encode("utf-8"), signing_input.encode("utf-8"), hashlib.sha256
    ).digest()
    signature_b64 = _base64url_encode(signature)

    return f"{signing_input}.{signature_b64}"


def _verify_token(token: str, secret: str) -> dict | None:
    """Verify and decode a JWT-like token. Returns payload or None."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None

        header_b64, payload_b64, signature_b64 = parts

        # Verify signature
        signing_input = f"{header_b64}.{payload_b64}"
        expected_sig = hmac.new(
            secret.encode("utf-8"), signing_input.encode("utf-8"), hashlib.sha256
        ).digest()
        actual_sig = _base64url_decode(signature_b64)

        if not hmac.compare_digest(expected_sig, actual_sig):
            return None

        payload = json.loads(_base64url_decode(payload_b64))

        # Check expiry
        if payload.get("exp", 0) < int(time.time()):
            return None

        return payload
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Authentication Decorator
# ---------------------------------------------------------------------------

def require_auth(f):
    """Decorator that requires a valid Bearer token in Authorization header."""

    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "未授权访问", "code": "UNAUTHORIZED"}), 401

        token = auth_header[7:]  # Strip "Bearer "
        secret = _get_jwt_secret()
        payload = _verify_token(token, secret)

        if payload is None:
            return jsonify({"error": "令牌无效或已过期", "code": "INVALID_TOKEN"}), 401

        request.auth_user = payload.get("username", "unknown")
        return f(*args, **kwargs)

    return decorated


# ---------------------------------------------------------------------------
# Login Blueprint
# ---------------------------------------------------------------------------

from flask import Blueprint

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/api/auth/login", methods=["POST"])
def api_login():
    """Authenticate user and return JWT token."""
    data = request.json or {}
    username = data.get("username", "")
    password = data.get("password", "")

    expected_username = "admin"
    expected_password = os.environ.get("DASHBOARD_PASSWORD", "admin123")

    if username == expected_username and password == expected_password:
        secret = _get_jwt_secret()
        token = _create_token({"username": username, "role": "admin"}, secret)
        return jsonify({"success": True, "token": token, "username": username})

    return jsonify({"success": False, "error": "用户名或密码错误"}), 401
