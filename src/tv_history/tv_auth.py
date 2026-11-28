"""Read the local TradingView credential and its scheduling timestamps."""

import base64
import json
from datetime import datetime, timezone
from pathlib import Path


AUTH_FILE = Path(__file__).resolve().parents[2] / "_secrets" / "tv_auth.json"


def read_auth(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (FileNotFoundError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def read_token(path=AUTH_FILE):
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        try:
            return path.with_name("tv_token.txt").read_text(encoding="utf-8-sig").strip()
        except FileNotFoundError:
            return ""
    except ValueError:
        return ""
    token = value.get("token") if isinstance(value, dict) else None
    return token.strip() if isinstance(token, str) else ""


def token_expiry(token):
    if not isinstance(token, str):
        return None
    try:
        _, claims, _ = token.split(".")
        seconds = json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))["exp"]
        if type(seconds) in (int, float):
            return datetime.fromtimestamp(seconds, timezone.utc)
    except (ValueError, TypeError, KeyError, OverflowError, OSError):
        pass
    return None


def auth_record(token, updated_at, expires_at, updated_by):
    return {
        "token": token,
        "updated_at": format_auth_timestamp(updated_at),
        "expires_at": format_auth_timestamp(expires_at) if expires_at else None,
        "updated_by": updated_by,
    }


def format_auth_timestamp(timestamp):
    return timestamp.astimezone(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")
