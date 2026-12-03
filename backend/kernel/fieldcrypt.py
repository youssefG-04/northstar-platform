"""Field-level encryption for the most sensitive personal data (national ID and passport numbers; ADR-0031).

AES-256-GCM with a key ring: `NS_FIELD_KEYS` is a comma-separated list of `key-id:base64-key`; the first key
encrypts, all of them decrypt, so keys rotate without rewriting data at once. Keys come from the environment
(a secrets manager in production), never from the database, so a database copy alone reveals nothing.

Every ciphertext is bound to its context (organization, resource and field) as associated data: a value copied to
another row's field, resource or tenant fails to decrypt. `blind_index` is a keyed HMAC (`NS_FIELD_INDEX_KEY`) used
to find duplicates without decrypting; it is deterministic, so it is only stored for values worth matching.

Stored form: `v1.<key id>.<base64url(nonce || ciphertext)>`.
"""

import base64
import hashlib
import hmac
import os
import unicodedata
from functools import cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings

VERSION = "v1"


class FieldCryptoError(ValueError):
    """Encryption is not configured, or a stored value cannot be decrypted with the configured keys."""


def _decode_key(raw: str, name: str) -> bytes:
    if not raw.strip():
        raise FieldCryptoError(f"field encryption is not configured ({name})")
    try:
        key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except (ValueError, TypeError):
        raise FieldCryptoError(f"{name}: not base64") from None
    if len(key) != 32:
        raise FieldCryptoError(f"{name}: keys must be 32 bytes")
    return key


@cache
def _ring(spec: str) -> tuple[str, dict[str, AESGCM]]:
    if not spec.strip():
        raise FieldCryptoError("field encryption is not configured (NS_FIELD_KEYS)")
    keys: dict[str, AESGCM] = {}
    active = ""
    for item in spec.split(","):
        kid, sep, raw = item.strip().partition(":")
        if not sep or not kid.isalnum():
            raise FieldCryptoError("NS_FIELD_KEYS: expected key-id:base64-key")
        keys[kid] = AESGCM(_decode_key(raw, f"NS_FIELD_KEYS[{kid}]"))
        active = active or kid
    return active, keys


def _keys() -> tuple[str, dict[str, AESGCM]]:
    return _ring(str(getattr(settings, "NS_FIELD_KEYS", "")))


_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def normalize(value: str) -> str:
    """Compatibility-normalized, Arabic-Indic and Persian digits as ASCII, spaces and dashes removed, upper-case."""
    text = unicodedata.normalize("NFKC", value).translate(_DIGITS).strip().upper()
    return "".join(ch for ch in text if ch not in " -_")


def encrypt(plaintext: str, context: str) -> str:
    active, keys = _keys()
    nonce = os.urandom(12)
    sealed = keys[active].encrypt(nonce, plaintext.encode(), context.encode())
    return f"{VERSION}.{active}.{base64.urlsafe_b64encode(nonce + sealed).decode().rstrip('=')}"


def decrypt(token: str, context: str) -> str:
    try:
        version, kid, body = token.split(".", 2)
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
    except ValueError:
        raise FieldCryptoError("malformed ciphertext") from None
    _, keys = _keys()
    if version != VERSION or kid not in keys:
        raise FieldCryptoError("unknown key or version")
    try:
        return keys[kid].decrypt(raw[:12], raw[12:], context.encode()).decode()
    except Exception:
        raise FieldCryptoError("cannot decrypt") from None


def blind_index(value: str, context: str) -> str:
    key = _decode_key(str(getattr(settings, "NS_FIELD_INDEX_KEY", "")), "NS_FIELD_INDEX_KEY")
    return hmac.new(key, f"{context}\x00{normalize(value)}".encode(), hashlib.sha256).hexdigest()
