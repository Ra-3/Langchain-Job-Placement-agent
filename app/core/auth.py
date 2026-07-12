from __future__ import annotations

import logging
import ssl
from functools import lru_cache
from typing import Any

import certifi

import jwt
from fastapi import Header, HTTPException, status
from jwt import PyJWKClient
from jwt.exceptions import (
    ExpiredSignatureError,
    InvalidAlgorithmError,
    InvalidAudienceError,
    InvalidIssuerError,
    InvalidSignatureError,
    PyJWTError,
)

from app.core.config import settings
from app.core.observability import set_observability_user

logger = logging.getLogger(__name__)


def _issuer() -> str:
    domain = (settings.auth0_domain or "").removeprefix("https://").rstrip("/")
    return f"https://{domain}/"


@lru_cache(maxsize=1)
def _jwks_client(jwks_url: str) -> PyJWKClient:
    # Python's urllib does not use the macOS system keychain, so pin certifi's
    # CA bundle or the JWKS fetch fails with CERTIFICATE_VERIFY_FAILED.
    ssl_context = ssl.create_default_context(cafile=certifi.where())
    return PyJWKClient(jwks_url, cache_jwk_set=True, ssl_context=ssl_context)


async def require_auth(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    """Validate an Auth0 access token when Auth0 is configured.

    Authentication remains disabled for local development and tests until both
    AUTH0_DOMAIN and AUTH0_AUDIENCE are set.
    """
    if not settings.auth0_enabled:
        set_observability_user("local-development")
        return {"sub": "local-development", "auth_disabled": True}

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = authorization.removeprefix("Bearer ").strip()
    try:
        jwks_client = _jwks_client(f"{_issuer()}.well-known/jwks.json")
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.auth0_audience,
            issuer=_issuer(),
            leeway=30,
        )
        set_observability_user(claims.get("sub"))
        return claims
    except PyJWTError as exc:
        logger.warning("Auth0 token validation failed: %s: %s", type(exc).__name__, exc)
        try:
            unverified_header = jwt.get_unverified_header(token)
            unverified_claims = jwt.decode(token, options={"verify_signature": False})
            logger.warning(
                "Unverified token: header=%s iss=%s aud=%s azp=%s exp=%s (expected iss=%s aud=%s)",
                unverified_header,
                unverified_claims.get("iss"),
                unverified_claims.get("aud"),
                unverified_claims.get("azp"),
                unverified_claims.get("exp"),
                _issuer(),
                settings.auth0_audience,
            )
        except Exception:
            logger.warning(
                "Bearer token is not JWT-shaped (length=%d, prefix=%r) - likely an opaque token minted without an audience.",
                len(token),
                token[:12],
            )
        if isinstance(exc, ExpiredSignatureError):
            detail = "The Auth0 access token has expired. Sign out and sign in again."
        elif isinstance(exc, InvalidAudienceError):
            detail = "The Auth0 access token audience does not match AUTH0_AUDIENCE."
        elif isinstance(exc, InvalidIssuerError):
            detail = "The Auth0 access token issuer does not match AUTH0_DOMAIN."
        elif isinstance(exc, (InvalidAlgorithmError, InvalidSignatureError)):
            detail = "The Auth0 access token signature or signing algorithm is invalid."
        else:
            detail = "The Auth0 access token is malformed or invalid."
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"{detail} ({type(exc).__name__})",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
