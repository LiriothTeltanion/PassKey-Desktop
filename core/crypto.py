"""
Cryptographic primitives for the password manager.

Uses:
- Fernet (symmetric encryption via cryptography library)
  - AES-128-CBC + HMAC-SHA256
  - Authenticated encryption (AEAD-like properties)
  - Includes timestamp, IV, padding automatically
  
- PBKDF2-HMAC-SHA256 for key derivation
  - 600,000 iterations (OWASP 2023 recommendation)
  - 32-byte salt (per vault)
  - Derives 32-byte keys suitable for Fernet

Security guarantees:
- Encryption key NEVER stored on disk (derived from master password on unlock)
- Each credential's password stored as encrypted BLOB
- Timing-safe comparison for master password verification
- Salt stored separately to prevent rainbow table attacks

Limitations:
- Fernet uses AES-128 (not AES-256). Industry-standard, but some prefer 256-bit keys.
- No secure memory wiping (Python limitation). Secrets may linger in RAM/swap.
- Single-factor authentication (master password only). No 2FA/hardware key support.
"""

import os
import logging
from typing import Tuple
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.backends import default_backend
from cryptography.fernet import Fernet, InvalidToken
import base64

from .utils import SALT_LENGTH, DEFAULT_PBKDF2_ITERATIONS

logger = logging.getLogger(__name__)


# ============================================================================
# KEY DERIVATION
# ============================================================================

def derive_key_from_password(password: str, salt: bytes, iterations: int = DEFAULT_PBKDF2_ITERATIONS) -> bytes:
    """
    Derives a 32-byte encryption key from a password using PBKDF2-HMAC-SHA256.
    
    Args:
        password: The master password (plaintext string).
        salt: Random salt (must be SALT_LENGTH bytes).
        iterations: Number of PBKDF2 iterations (default: 600,000).
    
    Returns:
        32-byte key suitable for Fernet encryption.
    
    Security notes:
    - High iteration count slows brute-force attacks.
    - Salt prevents rainbow table attacks.
    - Output is deterministic (same password + salt → same key).
    
    Why PBKDF2 instead of Argon2/scrypt?
    - PBKDF2 is widely supported, battle-tested, and in Python stdlib.
    - 600k iterations provides strong protection on modern hardware.
    - Future: consider Argon2id for memory-hard protection.
    """
    if len(salt) != SALT_LENGTH:
        raise ValueError(f"Salt must be exactly {SALT_LENGTH} bytes.")
    
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,  # Fernet requires 32 bytes (urlsafe_b64encode yields 44 chars)
        salt=salt,
        iterations=iterations,
        backend=default_backend()
    )
    
    raw_key = kdf.derive(password.encode('utf-8'))
    
    # Fernet expects a urlsafe base64-encoded 32-byte key
    fernet_key = base64.urlsafe_b64encode(raw_key)
    
    logger.debug(f"Derived key from password (iterations={iterations}).")
    return fernet_key


def generate_salt() -> bytes:
    """
    Generates a cryptographically secure random salt.
    
    Returns:
        SALT_LENGTH (32) random bytes.
    
    Used once per vault during initialization.
    Stored in the database settings table.
    """
    salt = os.urandom(SALT_LENGTH)
    logger.debug(f"Generated new {SALT_LENGTH}-byte salt.")
    return salt


# ============================================================================
# ENCRYPTION / DECRYPTION
# ============================================================================

def encrypt_password(plaintext: str, key_bytes: bytes) -> bytes:
    """
    Encrypts a plaintext password using Fernet.
    
    Args:
        plaintext: The password to encrypt (string).
        key_bytes: Fernet key (32 bytes, urlsafe base64-encoded).
    
    Returns:
        Encrypted ciphertext (bytes). Includes IV, timestamp, HMAC.
    
    Security notes:
    - Fernet automatically generates a unique IV per encryption.
    - Includes a timestamp (can be used for token expiry, though we don't).
    - Authenticated encryption prevents tampering.
    
    Raises:
        Exception if encryption fails (e.g., invalid key).
    """
    try:
        fernet = Fernet(key_bytes)
        ciphertext = fernet.encrypt(plaintext.encode('utf-8'))
        logger.debug("Encrypted password (length=%d bytes).", len(ciphertext))
        return ciphertext
    except Exception as e:
        logger.error("Encryption failed: %s", e)
        raise


def decrypt_password(ciphertext: bytes, key_bytes: bytes) -> str:
    """
    Decrypts a ciphertext password using Fernet.
    
    Args:
        ciphertext: Encrypted password (bytes).
        key_bytes: Fernet key (32 bytes, urlsafe base64-encoded).
    
    Returns:
        Plaintext password (string).
    
    Security notes:
    - Verifies HMAC before decryption (authenticated encryption).
    - Timing-safe comparison prevents timing attacks on HMAC.
    - Raises InvalidToken if ciphertext tampered or wrong key.
    
    Raises:
        InvalidToken if decryption fails (wrong key, corrupted data, tampered).
    """
    try:
        fernet = Fernet(key_bytes)
        plaintext_bytes = fernet.decrypt(ciphertext)
        plaintext = plaintext_bytes.decode('utf-8')
        logger.debug("Decrypted password (length=%d chars).", len(plaintext))
        return plaintext
    except InvalidToken:
        logger.error("Decryption failed: Invalid token (wrong key or corrupted data).")
        raise
    except Exception as e:
        logger.error("Decryption failed: %s", e)
        raise


# ============================================================================
# UTILITIES
# ============================================================================

def verify_key(key_bytes: bytes) -> bool:
    """
    Verifies that a key is a valid Fernet key.
    
    Args:
        key_bytes: The key to verify.
    
    Returns:
        True if valid, False otherwise.
    
    A valid Fernet key is 32 bytes, urlsafe base64-encoded (44 chars).
    """
    try:
        Fernet(key_bytes)
        return True
    except Exception:
        return False


def constant_time_compare(a: bytes, b: bytes) -> bool:
    """
    Compares two byte strings in constant time.
    
    Prevents timing attacks where an attacker measures response time
    to infer information about the secret.
    
    Args:
        a: First byte string.
        b: Second byte string.
    
    Returns:
        True if equal, False otherwise.
    
    Note:
    - Python 3.9+ has secrets.compare_digest, but we implement explicitly for clarity.
    - Returns False if lengths differ (not constant-time for length, but acceptable).
    """
    if len(a) != len(b):
        return False
    
    result = 0
    for x, y in zip(a, b):
        result |= x ^ y
    
    return result == 0
