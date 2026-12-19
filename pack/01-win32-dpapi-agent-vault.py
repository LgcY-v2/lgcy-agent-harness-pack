"""Native Windows DPAPI encrypted secret vault for Omny Automation.

Secrets are encrypted to the current Windows user account via CryptProtectData
and stored as opaque base64 blobs in ~/.omny/automation/vault.dpapi.json.
HTTP/UI reads expose only masked metadata (configured, last-4 hint, updated_at);
plaintext is resolved strictly in-process for outbound authenticated API calls
and is never logged, returned over HTTP, or placed in agent prompts.
"""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile

UTC = timezone.utc

# Known secret slots for Omny Automation (extensible to custom keys).
CATALOG = (
    {
        "key_id": "typefully_api_key",
        "label": "Typefully API Key (Recommended)",
        "provider": "Typefully API v2",
        "group": "publishing",
        "required_for": "Primary multi-platform publishing, X threads, X Articles, media uploads, queue & cross-posting (X, LinkedIn, Threads, Bluesky, Mastodon, Substack)",
        "docs_url": "https://typefully.com/?settings=api",
    },
    {
        "key_id": "xai_api_key",
        "label": "xAI Grok API Key (Optional)",
        "provider": "xAI API",
        "group": "research",
        "required_for": "Optional pay-as-you-go Live X Search (~$5 / 1k posts), cheaper than $30/mo Grok Bot",
        "docs_url": "https://console.x.ai/",
    },
    {
        "key_id": "x_api_bearer",
        "label": "X API v2 App Bearer Token (Optional)",
        "provider": "X Official API",
        "group": "research",
        "required_for": "Optional raw X API public lookup & follower count sync (not required when using Typefully)",
        "docs_url": "https://developer.x.com/en/portal/dashboard",
    },
    {
        "key_id": "x_oauth2_token",
        "label": "X API v2 User OAuth 2.0 Token (Optional)",
        "provider": "X Official API",
        "group": "publishing",
        "required_for": "Optional direct X posting without Typefully (must be a User OAuth 2.0 Access Token, not a Client Secret)",
        "docs_url": "https://developer.x.com/en/portal/dashboard",
    },
    {
        "key_id": "x_oauth1_consumer_key",
        "label": "X OAuth 1.0a Consumer Key (Optional)",
        "provider": "X Official API",
        "group": "publishing_oauth1",
        "required_for": "Optional direct HMAC-SHA1 X posting without Typefully",
        "docs_url": "https://developer.x.com/en/portal/dashboard",
    },
    {
        "key_id": "x_oauth1_consumer_secret",
        "label": "X OAuth 1.0a Consumer Secret (Optional)",
        "provider": "X Official API",
        "group": "publishing_oauth1",
        "required_for": "Pairs with Consumer Key for direct X API v2 requests",
        "docs_url": "https://developer.x.com/en/portal/dashboard",
    },
    {
        "key_id": "x_oauth1_access_token",
        "label": "X OAuth 1.0a Access Token (Optional)",
        "provider": "X Official API",
        "group": "publishing_oauth1",
        "required_for": "Account-scoped direct X posting token (not needed when using Typefully)",
        "docs_url": "https://developer.x.com/en/portal/dashboard",
    },
    {
        "key_id": "x_oauth1_access_secret",
        "label": "X OAuth 1.0a Access Token Secret (Optional)",
        "provider": "X Official API",
        "group": "publishing_oauth1",
        "required_for": "Account-scoped signing secret (not needed when using Typefully)",
        "docs_url": "https://developer.x.com/en/portal/dashboard",
    },
)

CATALOG_BY_ID = {entry["key_id"]: entry for entry in CATALOG}
KEY_RE_ALLOWED = frozenset("abcdefghijklmnopqrstuvwxyz0123456789_-.")


class VaultError(ValueError):
    """Raised when a vault key or DPAPI operation fails."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _vault_path(home: Path) -> Path:
    folder = Path(home) / "automation"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "vault.dpapi.json"


def _validate_key_id(key_id: str) -> str:
    clean = str(key_id or "").strip().lower()
    if not clean or len(clean) > 64 or any(ch not in KEY_RE_ALLOWED for ch in clean):
        raise VaultError("Key ID must use 1-64 lowercase letters, digits, '_', '-', or '.'.")
    return clean


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _dpapi_available() -> bool:
    return os.name == "nt"


def dpapi_protect(plaintext: bytes, entropy: bytes = b"omny-automation-vault-v1") -> bytes:
    """Encrypt bytes using Windows DPAPI bound to the current Windows user."""
    if not _dpapi_available():
        raise VaultError("Windows DPAPI is only available on Windows hosts.")
    if not plaintext:
        raise VaultError("Secret value cannot be empty.")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    in_buf = (ctypes.c_byte * len(plaintext)).from_buffer_copy(plaintext)
    in_blob = _DATA_BLOB(len(plaintext), in_buf)
    ent_buf = (ctypes.c_byte * len(entropy)).from_buffer_copy(entropy)
    ent_blob = _DATA_BLOB(len(entropy), ent_buf)
    out_blob = _DATA_BLOB()

    CRYPTPROTECT_UI_FORBIDDEN = 0x1
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "Omny Automation Vault",
        ctypes.byref(ent_blob),
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise VaultError(f"DPAPI CryptProtectData failed (win32 error {ctypes.GetLastError()}).")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def dpapi_unprotect(ciphertext: bytes, entropy: bytes = b"omny-automation-vault-v1") -> bytes:
    """Decrypt DPAPI bytes bound to the current Windows user."""
    if not _dpapi_available():
        raise VaultError("Windows DPAPI is only available on Windows hosts.")
    if not ciphertext:
        raise VaultError("Ciphertext is empty.")
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DATA_BLOB),
        ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    in_buf = (ctypes.c_byte * len(ciphertext)).from_buffer_copy(ciphertext)
    in_blob = _DATA_BLOB(len(ciphertext), in_buf)
    ent_buf = (ctypes.c_byte * len(entropy)).from_buffer_copy(entropy)
    ent_blob = _DATA_BLOB(len(entropy), ent_buf)
    out_blob = _DATA_BLOB()
    desc = wintypes.LPWSTR()

    CRYPTPROTECT_UI_FORBIDDEN = 0x1
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        ctypes.byref(desc),
        ctypes.byref(ent_blob),
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        raise VaultError(f"DPAPI CryptUnprotectData failed (win32 error {ctypes.GetLastError()}).")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        if desc:
            kernel32.LocalFree(desc)
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def _read_store(home: Path) -> dict:
    path = _vault_path(home)
    if not path.is_file():
        return {"schema": 1, "backend": "windows-dpapi", "secrets": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("secrets"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"schema": 1, "backend": "windows-dpapi", "secrets": {}}


def _write_store(home: Path, store: dict) -> None:
    path = _vault_path(home)
    fd, tmp = tempfile.mkstemp(prefix=".vault-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(store, handle, indent=2, sort_keys=True)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _hint_for(value: str) -> str:
    clean = value.strip()
    if len(clean) >= 10:
        return "••••" + clean[-4:]
    return "••••"


def set_secret(home: Path, key_id: str, value: str, *, label: str = "", provider: str = "") -> dict:
    """Seal a secret via Windows DPAPI and return masked metadata only."""
    clean_id = _validate_key_id(key_id)
    secret = str(value or "").strip()
    if not secret:
        raise VaultError("Enter a non-empty secret value.")
    if len(secret) > 4096:
        raise VaultError("Secret exceeds 4096 characters.")
    sealed = dpapi_protect(secret.encode("utf-8"))
    store = _read_store(home)
    meta = CATALOG_BY_ID.get(clean_id, {})
    now = _now()
    entry = {
        "blob_b64": base64.b64encode(sealed).decode("ascii"),
        "hint": _hint_for(secret),
        "label": (label or meta.get("label") or clean_id).strip()[:80],
        "provider": (provider or meta.get("provider") or "Custom").strip()[:40],
        "updated_at": now,
    }
    store["secrets"][clean_id] = entry
    _write_store(home, store)
    return {
        "key_id": clean_id,
        "label": entry["label"],
        "provider": entry["provider"],
        "configured": True,
        "hint": entry["hint"],
        "updated_at": now,
        "backend": "windows-dpapi",
    }


def delete_secret(home: Path, key_id: str) -> dict:
    clean_id = _validate_key_id(key_id)
    store = _read_store(home)
    existed = clean_id in store["secrets"]
    store["secrets"].pop(clean_id, None)
    _write_store(home, store)
    return {"key_id": clean_id, "deleted": existed, "configured": False}


def has_secret(home: Path, key_id: str) -> bool:
    clean_id = _validate_key_id(key_id)
    store = _read_store(home)
    return clean_id in store["secrets"]


def resolve_secret(home: Path, key_id: str) -> str | None:
    """Internal backend-only decryption. NEVER return this value to UI/logs."""
    clean_id = _validate_key_id(key_id)
    store = _read_store(home)
    rec = store["secrets"].get(clean_id)
    if not rec or not rec.get("blob_b64"):
        return None
    raw = base64.b64decode(rec["blob_b64"].encode("ascii"))
    return dpapi_unprotect(raw).decode("utf-8")


def list_secrets(home: Path) -> dict:
    """Return catalog + custom secret slots with masked status only (zero plaintext)."""
    store = _read_store(home)
    saved = store.get("secrets", {})
    items = []
    seen = set()
    for spec in CATALOG:
        kid = spec["key_id"]
        seen.add(kid)
        rec = saved.get(kid)
        items.append({
            "key_id": kid,
            "label": spec["label"],
            "provider": spec["provider"],
            "group": spec["group"],
            "required_for": spec["required_for"],
            "docs_url": spec["docs_url"],
            "configured": bool(rec),
            "hint": rec.get("hint", "") if rec else "",
            "updated_at": rec.get("updated_at") if rec else None,
            "custom": False,
        })
    for kid, rec in sorted(saved.items()):
        if kid in seen:
            continue
        items.append({
            "key_id": kid,
            "label": rec.get("label", kid),
            "provider": rec.get("provider", "Custom"),
            "group": "custom",
            "required_for": "Custom automation credential",
            "docs_url": "",
            "configured": True,
            "hint": rec.get("hint", "••••"),
            "updated_at": rec.get("updated_at"),
            "custom": True,
        })
    configured_ids = {i["key_id"] for i in items if i["configured"]}
    has_x_oauth1 = all(k in configured_ids for k in (
        "x_oauth1_consumer_key", "x_oauth1_consumer_secret",
        "x_oauth1_access_token", "x_oauth1_access_secret",
    ))
    return {
        "backend": "windows-dpapi" if _dpapi_available() else "unavailable",
        "dpapi_available": _dpapi_available(),
        "configured_count": len(configured_ids),
        "capabilities": {
            "x_publish_oauth2": "x_oauth2_token" in configured_ids,
            "x_publish_oauth1": has_x_oauth1,
            "x_read_bearer": "x_api_bearer" in configured_ids,
            "xai_live_search": "xai_api_key" in configured_ids,
            "typefully_publish": "typefully_api_key" in configured_ids,
        },
        "items": items,
    }
