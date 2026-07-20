"""
Standard-library cryptography helpers for password hashing and JWT encoding/decoding.
Ensures 100% offline functionality without external passlib or pyjwt packages.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time

# Standard library fallback secret key
SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "super-secret-development-key-change-in-production")
ACCESS_TOKEN_EXPIRE_MINUTES = 60


# --- PASSWORD HASHING (PBKDF2-SHA256) ---

def hash_password(password: str) -> str:
    """Generates a secure PBKDF2 hash of a password with a unique salt."""
    salt = os.urandom(16)
    iterations = 100_000
    db_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    
    # Store parameters alongside the hash so we can verify it later
    salt_hex = salt.hex()
    hash_hex = db_hash.hex()
    return f"pbkdf2_sha256${iterations}${salt_hex}${hash_hex}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a password against a stored PBKDF2 hash."""
    try:
        parts = hashed_password.split("$")
        if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
            return False
        
        iterations = int(parts[1])
        salt = bytes.fromhex(parts[2])
        stored_hash = bytes.fromhex(parts[3])
        
        # Calculate new hash with the same parameters
        new_hash = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, iterations)
        
        # Prevent timing attacks using constant-time comparison
        return hmac.compare_digest(new_hash, stored_hash)
    except Exception:
        return False


# --- PURE PYTHON JWT (HMAC-SHA256) ---

def _base64url_encode(data: bytes) -> str:
    """Helper to encode bytes to standard base64url string without padding."""
    return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")


def _base64url_decode(token_part: str) -> bytes:
    """Helper to decode base64url string with padding restoration."""
    padding = "=" * (4 - (len(token_part) % 4))
    return base64.urlsafe_b64decode(token_part + padding)


def create_access_token(data: dict, expires_delta: int | None = None) -> str:
    """Creates a signed JWT-compatible token containing custom payload data."""
    to_encode = data.copy()
    if expires_delta:
        expire = int(time.time()) + (expires_delta * 60)
    else:
        expire = int(time.time()) + (ACCESS_TOKEN_EXPIRE_MINUTES * 60)
    to_encode.update({"exp": expire})

    # Standard JWT components
    header = {"alg": "HS256", "typ": "JWT"}
    
    # Base64url encode Header and Payload JSON
    encoded_header = _base64url_encode(json.dumps(header).encode("utf-8"))
    encoded_payload = _base64url_encode(json.dumps(to_encode).encode("utf-8"))
    
    # Sign combined segments
    signing_input = f"{encoded_header}.{encoded_payload}".encode("utf-8")
    signature = hmac.new(SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256).digest()
    encoded_signature = _base64url_encode(signature)
    
    return f"{encoded_header}.{encoded_payload}.{encoded_signature}"


def decode_access_token(token: str) -> dict | None:
    """Decodes, verifies signature, and checks expiration of a custom JWT token."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        
        encoded_header, encoded_payload, encoded_signature = parts
        
        # Verify the signature
        signing_input = f"{encoded_header}.{encoded_payload}".encode("utf-8")
        expected_sig = hmac.new(SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256).digest()
        actual_sig = _base64url_decode(encoded_signature)
        
        # Compare signature in constant time
        if not hmac.compare_digest(actual_sig, expected_sig):
            return None
        
        # Decode and load payload
        payload_data = json.loads(_base64url_decode(encoded_payload).decode("utf-8"))
        
        # Verify token expiration
        exp = payload_data.get("exp")
        if exp is None or int(time.time()) > int(exp):
            return None
            
        return payload_data
    except Exception:
        return None
