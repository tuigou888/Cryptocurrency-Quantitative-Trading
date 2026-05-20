"""Encryption utilities for sensitive data at rest using Fernet symmetric encryption."""

import os
import base64
import secrets
from pathlib import Path

from cryptography.fernet import Fernet

# ---------------------------------------------------------------------------
# Key Management
# ---------------------------------------------------------------------------

_ENCRYPTION_KEY_FILE = Path(__file__).resolve().parent.parent / ".encryption_key"


def _get_fernet_key() -> bytes:
    """Return Fernet key from env var or persisted file."""
    env_key = os.environ.get("ENCRYPTION_KEY")
    if env_key:
        # If it's a raw 32-byte key, encode it as Fernet expects base64url-encoded 32 bytes
        if len(env_key) == 44 and not env_key.startswith("gAAAA"):
            # Already base64-encoded
            return env_key.encode("utf-8")
        # Treat as raw string, derive a proper Fernet key
        return base64.urlsafe_b64encode(
            env_key.encode("utf-8").ljust(32, b"\0")[:32]
        )

    if _ENCRYPTION_KEY_FILE.exists():
        return _ENCRYPTION_KEY_FILE.read_bytes().strip()

    # Generate a proper Fernet key (32 bytes, base64url-encoded)
    new_key = Fernet.generate_key()
    _ENCRYPTION_KEY_FILE.write_bytes(new_key)
    return new_key


def _get_fernet() -> Fernet:
    """Return a Fernet instance."""
    return Fernet(_get_fernet_key())


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def encrypt_value(plaintext: str) -> str:
    """Encrypt a plaintext string and return base64-encoded ciphertext."""
    if not plaintext:
        return plaintext
    fernet = _get_fernet()
    ciphertext = fernet.encrypt(plaintext.encode("utf-8"))
    return ciphertext.decode("utf-8")


def decrypt_value(ciphertext: str) -> str:
    """Decrypt a base64-encoded ciphertext string."""
    if not ciphertext:
        return ciphertext
    try:
        fernet = _get_fernet()
        plaintext = fernet.decrypt(ciphertext.encode("utf-8"))
        return plaintext.decode("utf-8")
    except Exception:
        # If decryption fails, return as-is (may be unencrypted legacy data)
        return ciphertext


def mask_value(value: str, visible_chars: int = 4) -> str:
    """Mask a sensitive value, showing only first and last few characters."""
    if not value or len(value) <= visible_chars * 2:
        return "****"
    return f"{value[:visible_chars]}****{value[-visible_chars:]}"
