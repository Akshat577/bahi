"""Checks a "Sign in with Google" ID token: Google's signature, our client ID, expiry, verified email."""

from functools import cache

import jwt
from fastapi import HTTPException

from ..config import GOOGLE_CLIENT_ID

ISSUERS = ["accounts.google.com", "https://accounts.google.com"]


@cache
def _keys() -> jwt.PyJWKClient:
    # Google rotates its signing keys; the client fetches them when an unknown key id appears.
    return jwt.PyJWKClient("https://www.googleapis.com/oauth2/v3/certs", cache_keys=True, lifespan=3600)


def verify(credential: str) -> dict:
    if not GOOGLE_CLIENT_ID:
        raise HTTPException(400, "Google sign-in isn't set up on this server")
    try:
        key = _keys().get_signing_key_from_jwt(credential).key
        claims = jwt.decode(credential, key, algorithms=["RS256"], audience=GOOGLE_CLIENT_ID, issuer=ISSUERS)
    except jwt.PyJWTError:
        raise HTTPException(401, "Google sign-in failed. Please try again.")
    if not claims.get("email_verified") or not claims.get("email") or not claims.get("sub"):
        raise HTTPException(400, "Your Google account has no verified email address")
    return claims
