"""Checks a "Sign in with Google" ID token: Google's signature, our client ID, expiry, verified email."""

from functools import cache

import jwt

from app.core.config import settings
from app.core.errors import BadRequest, Unauthorized

ISSUERS = ["accounts.google.com", "https://accounts.google.com"]


@cache
def _keys() -> jwt.PyJWKClient:
    # Google rotates its signing keys; the client fetches them when an unknown key id appears.
    return jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", cache_keys=True, lifespan=3600)


def verify(credential: str) -> dict:
    if not settings.GOOGLE_CLIENT_ID:
        raise BadRequest("Google sign-in isn't set up on this server")
    try:
        key = _keys().get_signing_key_from_jwt(credential).key
        claims = jwt.decode(credential, key, algorithms=["RS256"], audience=settings.GOOGLE_CLIENT_ID, issuer=ISSUERS)
    except jwt.PyJWTError:
        raise Unauthorized("Google sign-in failed. Please try again.")
    if not claims.get("email_verified") or not claims.get("email") or not claims.get("sub"):
        raise BadRequest("Your Google account has no verified email address")
    return claims
