"""Encrypts and decrypts users' API keys with AES-256-GCM.

The user id and provider are bound to each ciphertext as 'associated data', so a
ciphertext copied to another user's row (or another provider) will not decrypt.
"""
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import config

KEY_VERSION = 1


def _aad(user_id: int, provider: str) -> bytes:
    return f"{user_id}:{provider}".encode()


def encrypt(plaintext: str, user_id: int, provider: str) -> tuple[bytes, bytes]:
    nonce = os.urandom(12)  # fresh random nonce for every key
    ct = AESGCM(config.master_key()).encrypt(nonce, plaintext.encode(), _aad(user_id, provider))
    return ct, nonce


def decrypt(ciphertext: bytes, nonce: bytes, user_id: int, provider: str) -> str:
    pt = AESGCM(config.master_key()).decrypt(nonce, ciphertext, _aad(user_id, provider))
    return pt.decode()
