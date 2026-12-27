"""
Master password management and security policies.

Responsibilities:
- Master password creation (strength validation, hashing)
- Master password verification (timing-safe comparison)
- Encryption key derivation from master password
- Master password rotation (re-encrypt all credentials safely)
- Session management (unlock state, idle timeout tracking)

Security model:
- Master password NEVER stored in plaintext or reversible form.
- Encryption key: PBKDF2-HMAC-SHA256(master_password, salt, iterations) → 32 bytes.
- The key is never stored. The database holds a verifier computed from it with
  HMAC-SHA256, which can confirm a password but cannot be turned back into the key.
- Versions up to 1.1.0 stored the key itself as the verifier. Those vaults are
  recognised by is_legacy_verifier() and re-encrypted under a new key on unlock.
- Timing-safe comparison prevents timing attacks during verification.

Lockout policy:
- Track failed authentication attempts.
- Escalate delays after repeated failures (exponential backoff).
- Future: persistent lockout state across restarts.

Rotation:
- Re-derive new encryption key from new master password.
- Decrypt all credentials with old key, re-encrypt with new key.
- Atomic transaction (all-or-nothing).
- Update verifier hash in database.
"""

import hashlib
import hmac
import logging
from typing import Optional, Tuple
from datetime import datetime, timedelta

from .crypto import (
    derive_key_from_password,
    generate_salt,
    constant_time_compare,
    decrypt_password,
    encrypt_password,
)
from .utils import MIN_MASTER_PASSWORD_LENGTH, validate_password_strength

logger = logging.getLogger(__name__)

# Marks verifiers that are derived from the key instead of being the key.
VERIFIER_PREFIX = b"PKV2"
_VERIFIER_CONTEXT = b"PassKey master password verifier v2"


# ============================================================================
# MASTER PASSWORD CREATION
# ============================================================================

def validate_master_password(password: str) -> Tuple[bool, str]:
    """
    Validates a new master password for strength.
    
    Args:
        password: The proposed master password.
    
    Returns:
        (is_valid, error_message)
    
    Requirements:
    - Minimum length: MIN_MASTER_PASSWORD_LENGTH (12 chars)
    - Strength: at least "Fair" (entropy >= 36 bits)
    - Recommendation: "Good" or higher (entropy >= 50 bits)
    
    Rationale:
    - 12+ chars with mixed case/digits/symbols provides ~60+ bits entropy.
    - Resists brute-force even with optimized GPU crackers.
    - Encourages passphrases (e.g., "correct-horse-battery-staple-92").
    """
    if len(password) < MIN_MASTER_PASSWORD_LENGTH:
        return False, f"Master password must be at least {MIN_MASTER_PASSWORD_LENGTH} characters."
    
    strength, entropy, feedback = validate_password_strength(password)
    
    if entropy < 36:
        return False, f"Master password too weak ({strength}, {entropy} bits). {feedback}"
    
    if entropy < 50:
        # Warning, but allow
        logger.warning("Master password is only '%s' (%d bits). Consider strengthening.", strength, entropy)
    
    return True, feedback


def verifier_from_key(encryption_key: bytes) -> bytes:
    """
    Computes the value that is safe to store next to the encrypted data.
    
    HMAC-SHA256 is one-way, so reading the verifier does not reveal the key.
    """
    return VERIFIER_PREFIX + hmac.new(encryption_key, _VERIFIER_CONTEXT, hashlib.sha256).digest()


def is_legacy_verifier(stored_verifier: bytes) -> bool:
    """Returns True if a vault from version 1.1.0 or older holds its own key."""
    return not stored_verifier.startswith(VERIFIER_PREFIX)


def create_master_password_verifier(password: str, salt: Optional[bytes] = None, iterations: int = 600_000) -> Tuple[bytes, bytes]:
    """
    Creates a verifier hash for the master password.
    
    Args:
        password: The master password (plaintext).
        salt: Salt to use. If None, generates a new random salt.
        iterations: PBKDF2 iterations (default: 600,000).
    
    Returns:
        (verifier_hash, salt)
    
    The verifier is an HMAC of the derived key, never the key itself.
    
    Stored in database:
    - settings.key = 'master_password_verifier' → verifier_hash (bytes)
    - settings.key = 'master_password_salt' → salt (bytes)
    - settings.key = 'master_password_iterations' → iterations (int)
    
    Security:
    - No plaintext or reversible representation of the master password is stored.
    - Salt prevents rainbow table attacks.
    - High iteration count slows brute-force attacks.
    """
    if salt is None:
        salt = generate_salt()
    
    verifier_hash = verifier_from_key(derive_key_from_password(password, salt, iterations))
    
    logger.info("Created master password verifier (iterations=%d).", iterations)
    return verifier_hash, salt


def verify_master_password(password: str, stored_verifier: bytes, salt: bytes, iterations: int = 600_000) -> bool:
    """
    Verifies a master password against the stored verifier.
    
    Args:
        password: The password to verify (plaintext).
        stored_verifier: The verifier hash from the database.
        salt: The salt from the database.
        iterations: The iteration count from the database.
    
    Returns:
        True if password is correct, False otherwise.
    
    Security:
    - Uses constant-time comparison to prevent timing attacks.
    - Even if attacker can measure response time, cannot infer password.
    
    Timing-safe comparison is CRITICAL here. Standard == would leak info via timing.
    """
    derived_verifier = derive_key_from_password(password, salt, iterations)
    if not is_legacy_verifier(stored_verifier):
        derived_verifier = verifier_from_key(derived_verifier)
    
    match = constant_time_compare(derived_verifier, stored_verifier)
    
    if match:
        logger.info("Master password verified successfully.")
    else:
        logger.warning("Master password verification failed.")
    
    return match


# ============================================================================
# SESSION MANAGEMENT
# ============================================================================

class SecuritySession:
    """
    Manages the security session state for the application.
    
    Responsibilities:
    - Track locked/unlocked state.
    - Store derived encryption key in memory (cleared on lock).
    - Track idle time and enforce auto-lock timeout.
    - Failed authentication attempt tracking with exponential backoff.
    
    Usage:
        session = SecuritySession()
        session.unlock(encryption_key)
        if session.is_unlocked():
            key = session.get_encryption_key()
            # ... use key ...
        session.reset_idle_timer()
        if session.is_idle_timeout_exceeded(timeout_minutes=10):
            session.lock()
    
    Security:
    - Encryption key exists ONLY in memory, ONLY while unlocked.
    - Auto-lock on idle protects against unattended access.
    - Exponential backoff on failed attempts slows brute-force.
    """
    
    def __init__(self):
        self._unlocked: bool = False
        self._encryption_key: Optional[bytes] = None
        self._last_activity: datetime = datetime.utcnow()
        self._failed_attempts: int = 0
        self._lockout_until: Optional[datetime] = None
    
    def unlock(self, encryption_key: bytes) -> None:
        """
        Unlocks the session with the derived encryption key.
        
        Args:
            encryption_key: The Fernet key derived from the master password.
        """
        self._unlocked = True
        self._encryption_key = encryption_key
        self._last_activity = datetime.utcnow()
        self._failed_attempts = 0
        self._lockout_until = None
        logger.info("Session unlocked.")
    
    def lock(self) -> None:
        """
        Locks the session and clears the encryption key from memory.
        
        Security:
        - Overwrites key with zeros before deletion (best-effort).
        - Python may not guarantee memory wiping, but we try.
        """
        if self._encryption_key is not None:
            # Best-effort memory wipe (Python limitations apply)
            self._encryption_key = b'\x00' * len(self._encryption_key)
            del self._encryption_key
            self._encryption_key = None
        
        self._unlocked = False
        logger.info("Session locked.")
    
    def is_unlocked(self) -> bool:
        """Returns True if the session is currently unlocked."""
        return self._unlocked
    
    def get_encryption_key(self) -> bytes:
        """
        Returns the encryption key if unlocked.
        
        Raises:
            RuntimeError if called when locked.
        """
        if not self._unlocked or self._encryption_key is None:
            raise RuntimeError("Session is locked. Cannot retrieve encryption key.")
        return self._encryption_key
    
    def reset_idle_timer(self) -> None:
        """Resets the idle timer (call on user activity)."""
        self._last_activity = datetime.utcnow()
    
    def get_idle_seconds(self) -> float:
        """Returns the number of seconds since last activity."""
        return (datetime.utcnow() - self._last_activity).total_seconds()
    
    def is_idle_timeout_exceeded(self, timeout_minutes: int) -> bool:
        """
        Checks if the idle timeout has been exceeded.
        
        Args:
            timeout_minutes: Idle timeout in minutes.
        
        Returns:
            True if idle time exceeds timeout, False otherwise.
        """
        return self.get_idle_seconds() > (timeout_minutes * 60)
    
    def record_failed_attempt(self) -> None:
        """
        Records a failed authentication attempt and applies exponential backoff.
        
        Backoff schedule:
        - 1st failure: no delay
        - 2nd failure: 1 second
        - 3rd failure: 2 seconds
        - 4th failure: 4 seconds
        - 5th+ failure: 8 seconds (capped)
        
        Future: persist lockout state to prevent restart bypass.
        """
        self._failed_attempts += 1
        
        if self._failed_attempts > 1:
            delay_seconds = min(2 ** (self._failed_attempts - 2), 8)
            self._lockout_until = datetime.utcnow() + timedelta(seconds=delay_seconds)
            logger.warning("Failed attempt #%d. Lockout for %d seconds.", self._failed_attempts, delay_seconds)
        else:
            logger.warning("Failed attempt #%d.", self._failed_attempts)
    
    def is_locked_out(self) -> Tuple[bool, float]:
        """
        Checks if the session is currently locked out due to failed attempts.
        
        Returns:
            (is_locked_out, remaining_seconds)
        """
        if self._lockout_until is None:
            return False, 0.0
        
        remaining = (self._lockout_until - datetime.utcnow()).total_seconds()
        if remaining > 0:
            return True, remaining
        else:
            self._lockout_until = None
            return False, 0.0
    
    def reset_failed_attempts(self) -> None:
        """Resets failed attempt counter (call on successful authentication)."""
        self._failed_attempts = 0
        self._lockout_until = None


# ============================================================================
# MASTER PASSWORD ROTATION
# ============================================================================

def rotate_master_password(
    old_password: str,
    new_password: str,
    stored_verifier: bytes,
    salt: bytes,
    iterations: int,
    get_all_credentials_callback,  # Callable that returns list of (id, encrypted_password) tuples
    update_credential_password_callback,  # Callable(id, new_encrypted_password)
    update_verifier_callback,  # Callable(new_verifier, new_salt)
) -> Tuple[bool, str]:
    """
    Rotates the master password by re-encrypting all credentials.
    
    Args:
        old_password: The current master password (for verification).
        new_password: The new master password.
        stored_verifier: Current verifier hash from DB.
        salt: Current salt from DB.
        iterations: Current iteration count from DB.
        get_all_credentials_callback: Function that returns list of (id, encrypted_password).
        update_credential_password_callback: Function(id, new_encrypted_password).
        update_verifier_callback: Function(new_verifier, new_salt).
    
    Returns:
        (success, message)
    
    Process:
    1. Verify old password.
    2. Validate new password.
    3. Derive old key from old password.
    4. Derive new key from new password (with new salt).
    5. Decrypt all credentials with old key, re-encrypt with new key.
    6. Update verifier and salt in DB.
    7. The caller stores every value in one transaction (atomic).
    
    Security:
    - Old key and new key both in memory temporarily.
    - If any step fails, rollback and keep old password.
    - Timing-safe verification of old password.
    
    Limitations:
    - Requires decrypting all credentials at once (high memory for large vaults).
    - No progress feedback for very large vaults.
    """
    # Step 1: Verify old password
    if not verify_master_password(old_password, stored_verifier, salt, iterations):
        return False, "Current master password is incorrect."
    
    # Step 2: Validate new password
    valid, msg = validate_master_password(new_password)
    if not valid:
        return False, f"New master password invalid: {msg}"
    
    logger.info("Rotating master password...")
    
    # Step 3: Derive old and new keys
    old_key = derive_key_from_password(old_password, salt, iterations)
    new_salt = generate_salt()
    new_key = derive_key_from_password(new_password, new_salt, iterations)
    new_verifier = verifier_from_key(new_key)
    
    # Step 4: Re-encrypt all credentials
    try:
        credentials = get_all_credentials_callback()
        logger.info("Re-encrypting %d credentials...", len(credentials))
        
        for cred_id, old_encrypted_password in credentials:
            # Decrypt with old key
            plaintext_password = decrypt_password(old_encrypted_password, old_key)
            
            # Encrypt with new key
            new_encrypted_password = encrypt_password(plaintext_password, new_key)
            
            # Update in DB
            update_credential_password_callback(cred_id, new_encrypted_password)
        
        # Step 5: Update verifier and salt
        update_verifier_callback(new_verifier, new_salt)
        
        logger.info("Master password rotation successful.")
        return True, "Master password updated successfully."
    
    except Exception as e:
        logger.error("Master password rotation failed: %s", e)
        return False, f"Rotation failed: {str(e)}"
    
    finally:
        # Best-effort memory wipe
        if old_key:
            old_key = b'\x00' * len(old_key)
            del old_key
        if new_key:
            new_key = b'\x00' * len(new_key)
            del new_key
