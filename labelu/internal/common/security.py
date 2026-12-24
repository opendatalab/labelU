import hashlib
import hmac
import time
from pathlib import PurePosixPath
from typing import Optional, Union
from datetime import datetime, timedelta, timezone

import jwt
from pydantic import BaseModel
import bcrypt
from fastapi.security import HTTPBearer

from labelu.internal.common.config import settings

security = HTTPBearer()


class AccessToken(BaseModel):
    id: int
    username: str
    exp: Union[datetime, None] = None


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(
        plain_password.encode("utf-8"), hashed_password.encode("utf-8")
    )


def get_password_hash(password: str) -> str:
    return bcrypt.hashpw(
        password.encode("utf-8"), bcrypt.gensalt()
    ).decode("utf-8")


# create access token for user login
def create_access_token(
    token: AccessToken, expires_delta: Union[timedelta, None] = None
):
    # update token expire
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=15)
    token.exp = expire

    # generate jwt token
    encoded_jwt = jwt.encode(
        token.model_dump(exclude_none=True),
        settings.PASSWORD_SECRET_KEY,
        algorithm=settings.TOKEN_GENERATE_ALGORITHM,
    )

    return encoded_jwt


def should_refresh_token(exp_timestamp: Union[int, float, None]) -> bool:
    """Decide whether a still-valid token is close enough to expiry that it
    should be transparently re-issued (sliding refresh).

    ``exp_timestamp`` is the raw ``exp`` claim (seconds since epoch) taken
    straight from the decoded JWT payload, which avoids any timezone ambiguity
    from re-parsing into datetime objects.
    """
    if not exp_timestamp:
        return False
    now = datetime.now(timezone.utc).timestamp()
    remaining_seconds = exp_timestamp - now
    threshold_seconds = settings.TOKEN_REFRESH_THRESHOLD_MINUTES * 60
    return 0 < remaining_seconds <= threshold_seconds


def _normalize_media_path(file_path: str) -> Optional[str]:
    normalized = file_path.replace("\\", "/").lstrip("/")
    if not normalized:
        return None
    parts = PurePosixPath(normalized).parts
    if any(part in ("..", ".") for part in parts):
        return None
    return normalized


def generate_media_signature(file_path: str, expires_at: int) -> str:
    """Create an HMAC-SHA256 signature binding a media key and expiry timestamp.

    Signing the canonical storage key (not the `/attachment/` vs `/partial/`
    route prefix) ensures signed URLs remain compatible with clients that swap
    `/attachment/` for `/partial/` for range streaming.
    """
    normalized = _normalize_media_path(file_path)
    if not normalized or not settings.PASSWORD_SECRET_KEY:
        raise ValueError("Cannot sign media URL without a valid path and secret key")
    payload = f"labelu-media-v1:{normalized}:{int(expires_at)}".encode("utf-8")
    return hmac.new(
        settings.PASSWORD_SECRET_KEY.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()


def verify_media_signature(file_path: str, expires_at: int, signature: str) -> bool:
    if not signature or not settings.PASSWORD_SECRET_KEY:
        return False
    if int(expires_at) < int(time.time()):
        return False
    normalized = _normalize_media_path(file_path)
    if not normalized:
        return False
    expected = generate_media_signature(normalized, int(expires_at))
    return hmac.compare_digest(expected, signature)


def sign_media_url(url_path: str, file_path: str, expires_in: Optional[int] = None) -> str:
    ttl = expires_in if expires_in is not None else settings.MEDIA_URL_EXPIRE_SECONDS
    expires_at = int(time.time()) + int(ttl)
    sig = generate_media_signature(file_path, expires_at)
    separator = "&" if "?" in url_path else "?"
    return f"{url_path}{separator}exp={expires_at}&sig={sig}"
