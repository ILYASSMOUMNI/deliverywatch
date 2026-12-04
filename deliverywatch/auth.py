"""Local account authentication with salted hashes and expiring bearer tokens."""
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt


def hash_password(password):
    salt = secrets.token_hex(16)
    value = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return f"{salt}:{value.hex()}"


def check_password(password, stored):
    salt, expected = stored.split(":")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return hmac.compare_digest(actual.hex(), expected)


def token_for(account_id, secret):
    return jwt.encode({
        "sub": account_id, "iss": "deliverywatch",
        "exp": datetime.now(UTC) + timedelta(hours=8),
    }, secret, algorithm="HS256")


def token_subject(token, secret):
    return jwt.decode(token, secret, algorithms=["HS256"], issuer="deliverywatch",
                      options={"require": ["exp", "sub"]})["sub"]
