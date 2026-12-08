"""Encrypts and decrypts users' API keys with AES-256-GCM.

The user id and provider are bound to each ciphertext as 'associated data', so a
ciphertext copied to another user's row (or another provider) will not decrypt.
"""

import os

from . import config

KEY_VERSION = 1

_CRYPTOGUIDANCE = (
    "cryptography>=42 is required for encrypted API-key storage. "
    "Install a prebuilt wheel with: "
    "python -m pip install --only-binary=:all: 'cryptography>=42' "
    "(or install Rust to build it from source)."
)


def _aesgcm():
    """Import AESGCM at use time; cryptography is not needed just to start."""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as exc:
        raise RuntimeError(_CRYPTOGUIDANCE) from exc
    return AESGCM(config.master_key())


def _aad(user_id: int, provider: str) -> bytes:
    return f"{user_id}:{provider}".encode()


def encrypt(plaintext: str, user_id: int, provider: str) -> tuple[bytes, bytes]:
    nonce = os.urandom(12)  # fresh random nonce for every key
    ct = _aesgcm().encrypt(nonce, plaintext.encode(), _aad(user_id, provider))
    return ct, nonce


def decrypt(ciphertext: bytes, nonce: bytes, user_id: int, provider: str) -> str:
    pt = _aesgcm().decrypt(nonce, ciphertext, _aad(user_id, provider))
    return pt.decode()
