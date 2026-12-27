"""
High-level storage orchestration for the password manager.

Coordinates:
- Master password initialization and verification
- Vault locking/unlocking (session management)
- Credential encryption/decryption workflows
- Safe credential save/load flows

This module bridges the gap between:
- UI layer (CLI/GUI) ← calls storage functions
- Core layer (crypto, security, models) ← called by storage

Design:
- Single source of truth for "is vault unlocked?"
- Encryption key derived and held in memory only while unlocked.
- All credential operations go through this layer (enforces encryption).
- No UI code directly touches crypto or models.

Security:
- Master password NEVER stored in memory longer than KDF invocation.
- Encryption key cleared on lock.
- Session timeout enforced at this layer.
"""

import logging
import sqlite3
from typing import Optional, Dict, List, Tuple, Any

from .security import (
    SecuritySession,
    validate_master_password,
    create_master_password_verifier,
    verify_master_password,
    rotate_master_password,
    is_legacy_verifier,
)
from .crypto import derive_key_from_password, encrypt_password, decrypt_password
from .database import get_database
from .models import Settings, Credentials
from .utils import sanitize_for_logging

logger = logging.getLogger(__name__)

# Returned by unlock_vault() once, when a vault from version 1.1.0 or older is upgraded
UPGRADED_MESSAGE = (
    "Vault unlocked and upgraded. Older copies of this vault file contain its previous "
    "key: delete them, and change any password they held if someone else could read them."
)

# Global session (singleton)
_session: Optional[SecuritySession] = None


def get_session() -> SecuritySession:
    """
    Returns the global security session.
    
    Returns:
        SecuritySession instance.
    """
    global _session
    if _session is None:
        _session = SecuritySession()
    return _session


# ============================================================================
# VAULT INITIALIZATION
# ============================================================================

def is_vault_initialized() -> bool:
    """
    Checks if the vault has been initialized with a master password.
    
    Returns:
        True if initialized, False otherwise.
    
    Checks for existence of master password verifier in settings.
    """
    return Settings.exists('master_password_verifier')


def initialize_vault(master_password: str) -> Tuple[bool, str]:
    """
    Initializes the vault with a new master password.
    
    Args:
        master_password: The master password to set.
    
    Returns:
        (success, message)
    
    Steps:
    1. Validate master password strength.
    2. Generate salt and verifier hash.
    3. Store verifier, salt, iterations in settings.
    4. Mark vault as initialized.
    
    Raises:
        RuntimeError if vault already initialized (must call this only once).
    """
    if is_vault_initialized():
        return False, "Vault already initialized. Cannot reinitialize."
    
    # Validate password strength
    valid, msg = validate_master_password(master_password)
    if not valid:
        return False, msg
    
    # Create verifier
    iterations = 600_000
    verifier, salt = create_master_password_verifier(master_password, iterations=iterations)
    
    # Store in settings
    Settings.set('master_password_verifier', verifier)
    Settings.set('master_password_salt', salt)
    Settings.set('master_password_iterations', iterations)
    Settings.set('vault_initialized', 'true')
    
    logger.info("Vault initialized with master password.")
    return True, "Vault initialized successfully."


# ============================================================================
# VAULT UNLOCK / LOCK
# ============================================================================

def unlock_vault(master_password: str) -> Tuple[bool, str]:
    """
    Unlocks the vault by verifying the master password and deriving the encryption key.
    
    Args:
        master_password: The master password to verify.
    
    Returns:
        (success, message)
    
    Steps:
    1. Check if vault is initialized.
    2. Check for lockout (failed attempts).
    3. Retrieve verifier, salt, iterations from settings.
    4. Verify master password.
    5. Replace the stored key if the vault comes from version 1.1.0 or older.
    6. Derive encryption key and store in session.
    7. Mark session as unlocked.
    
    Lockout:
    - Exponential backoff on failed attempts.
    - Session tracks failed attempts.
    """
    if not is_vault_initialized():
        return False, "Vault not initialized. Please set a master password first."
    
    session = get_session()
    
    # Check lockout
    locked_out, remaining = session.is_locked_out()
    if locked_out:
        return False, f"Too many failed attempts. Try again in {int(remaining)} seconds."
    
    # Retrieve verifier and salt
    verifier = Settings.get('master_password_verifier')
    salt = Settings.get('master_password_salt')
    iterations_str = Settings.get('master_password_iterations', '600000')
    iterations = int(iterations_str) if isinstance(iterations_str, str) else iterations_str
    
    if verifier is None or salt is None:
        logger.error("Master password verifier or salt missing from settings.")
        return False, "Vault corrupted (missing verifier/salt). Cannot unlock."
    
    # Verify password
    if not verify_master_password(master_password, verifier, salt, iterations):
        session.record_failed_attempt()
        return False, "Incorrect master password."
    
    message = "Vault unlocked successfully."
    if is_legacy_verifier(verifier) and _upgrade_legacy_vault(master_password):
        salt = Settings.get('master_password_salt')
        message = UPGRADED_MESSAGE
    
    # Derive encryption key
    encryption_key = derive_key_from_password(master_password, salt, iterations)
    
    # Unlock session
    session.unlock(encryption_key)
    session.reset_failed_attempts()
    
    logger.info("Vault unlocked.")
    return True, message


def lock_vault() -> None:
    """
    Locks the vault by clearing the encryption key from memory.
    
    Subsequent operations requiring decryption will fail until unlocked again.
    """
    session = get_session()
    session.lock()
    logger.info("Vault locked.")


def is_vault_unlocked() -> bool:
    """
    Checks if the vault is currently unlocked.
    
    Returns:
        True if unlocked, False otherwise.
    """
    return get_session().is_unlocked()


def check_idle_timeout(timeout_minutes: int) -> bool:
    """
    Checks if the idle timeout has been exceeded.
    
    Args:
        timeout_minutes: Idle timeout in minutes.
    
    Returns:
        True if timeout exceeded (vault should auto-lock), False otherwise.
    """
    session = get_session()
    if not session.is_unlocked():
        return False  # Already locked
    
    if session.is_idle_timeout_exceeded(timeout_minutes):
        logger.warning(f"Idle timeout exceeded ({timeout_minutes} min). Auto-locking vault.")
        lock_vault()
        return True
    
    return False


def reset_idle_timer() -> None:
    """
    Resets the idle timer (call on user activity).
    """
    get_session().reset_idle_timer()


# ============================================================================
# CREDENTIAL OPERATIONS (ENCRYPTED)
# ============================================================================

def add_credential(
    service_name: str,
    username: str,
    plaintext_password: str,
    category: str = "Other",
    notes: str = "",
    tags: str = "",
    favorite: bool = False,
) -> Tuple[bool, str, Optional[int]]:
    """
    Adds a new credential to the vault (encrypted).
    
    Args:
        service_name: Service name.
        username: Username.
        plaintext_password: Password in plaintext (will be encrypted).
        category: Category.
        notes: Notes.
        tags: Comma-separated tags.
        favorite: Favorite status.
    
    Returns:
        (success, message, credential_id)
    
    Requires:
        Vault must be unlocked.
    """
    if not is_vault_unlocked():
        return False, "Vault is locked. Unlock first.", None
    
    session = get_session()
    encryption_key = session.get_encryption_key()
    
    if encryption_key is None:
        return False, "Encryption key not available.", None
    
    try:
        # Encrypt password
        encrypted_password = encrypt_password(plaintext_password, encryption_key)
        
        # Create credential
        credential = Credentials.create(
            service_name=service_name,
            username=username,
            password_encrypted=encrypted_password,
            category=category,
            notes=notes,
            tags=tags,
            favorite=favorite,
        )
        
        reset_idle_timer()
        logger.info(f"Credential added (service='{sanitize_for_logging(service_name)}').")
        return True, "Credential added successfully.", credential['id']
    
    except Exception as e:
        logger.error(f"Failed to add credential: {e}")
        return False, f"Failed to add credential: {str(e)}", None


def get_credential(cred_id: int, decrypt: bool = False) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Retrieves a credential by ID.
    
    Args:
        cred_id: Credential ID.
        decrypt: If True, decrypts the password (requires unlocked vault).
    
    Returns:
        (success, message, credential_dict)
    
    If decrypt=False, password_encrypted remains as bytes.
    If decrypt=True, password_encrypted is replaced with plaintext password.
    """
    credential = Credentials.get_by_id(cred_id)
    
    if credential is None:
        return False, f"Credential {cred_id} not found.", None
    
    if decrypt:
        if not is_vault_unlocked():
            return False, "Vault is locked. Unlock to decrypt passwords.", None
        
        session = get_session()
        encryption_key = session.get_encryption_key()
        
        if encryption_key is None:
            return False, "Encryption key not available.", None
        
        try:
            plaintext_password = decrypt_password(credential['password_encrypted'], encryption_key)
            credential['password'] = plaintext_password
            del credential['password_encrypted']  # Remove encrypted version
            reset_idle_timer()
        except Exception as e:
            logger.error(f"Failed to decrypt password (id={cred_id}): {e}")
            return False, f"Decryption failed: {str(e)}", None
    
    return True, "Credential retrieved.", credential


def list_credentials(
    category: Optional[str] = None,
    tag: Optional[str] = None,
    favorite_only: bool = False,
    search_query: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Lists all credentials (without decrypting passwords).
    
    Args:
        category: Filter by category.
        tag: Filter by tag.
        favorite_only: Show only favorites.
        search_query: Search in service/username/notes.
    
    Returns:
        List of credential dicts (password_encrypted not decrypted).
    """
    credentials = Credentials.get_all(
        category=category,
        tag=tag,
        favorite_only=favorite_only,
        search_query=search_query,
    )
    
    # Remove password_encrypted from output (UI should not see encrypted bytes)
    for cred in credentials:
        cred.pop('password_encrypted', None)
    
    return credentials


def update_credential(
    cred_id: int,
    service_name: Optional[str] = None,
    username: Optional[str] = None,
    plaintext_password: Optional[str] = None,
    category: Optional[str] = None,
    notes: Optional[str] = None,
    tags: Optional[str] = None,
    favorite: Optional[bool] = None,
) -> Tuple[bool, str]:
    """
    Updates a credential.
    
    Args:
        cred_id: Credential ID.
        service_name: New service name (optional).
        username: New username (optional).
        plaintext_password: New password in plaintext (optional, will be encrypted).
        category: New category (optional).
        notes: New notes (optional).
        tags: New tags (optional).
        favorite: New favorite status (optional).
    
    Returns:
        (success, message)
    
    Requires:
        Vault must be unlocked (if updating password).
    """
    if plaintext_password is not None:
        if not is_vault_unlocked():
            return False, "Vault is locked. Unlock to update password."
        
        session = get_session()
        encryption_key = session.get_encryption_key()
        
        if encryption_key is None:
            return False, "Encryption key not available."
        
        try:
            encrypted_password = encrypt_password(plaintext_password, encryption_key)
        except Exception as e:
            logger.error(f"Failed to encrypt new password: {e}")
            return False, f"Encryption failed: {str(e)}"
    else:
        encrypted_password = None
    
    try:
        success = Credentials.update(
            cred_id=cred_id,
            service_name=service_name,
            username=username,
            password_encrypted=encrypted_password,
            category=category,
            notes=notes,
            tags=tags,
            favorite=favorite,
        )
        
        if success:
            reset_idle_timer()
            return True, "Credential updated successfully."
        else:
            return False, f"Credential {cred_id} not found."
    
    except Exception as e:
        logger.error(f"Failed to update credential: {e}")
        return False, f"Update failed: {str(e)}"


def delete_credential(cred_id: int) -> Tuple[bool, str]:
    """
    Deletes a credential.
    
    Args:
        cred_id: Credential ID.
    
    Returns:
        (success, message)
    """
    try:
        success = Credentials.delete(cred_id)
        
        if success:
            reset_idle_timer()
            return True, "Credential deleted successfully."
        else:
            return False, f"Credential {cred_id} not found."
    
    except Exception as e:
        logger.error(f"Failed to delete credential: {e}")
        return False, f"Deletion failed: {str(e)}"


def toggle_favorite(cred_id: int) -> Tuple[bool, str]:
    """
    Toggles the favorite status of a credential.
    
    Args:
        cred_id: Credential ID.
    
    Returns:
        (success, message)
    """
    try:
        success = Credentials.toggle_favorite(cred_id)
        
        if success:
            reset_idle_timer()
            return True, "Favorite status toggled."
        else:
            return False, f"Credential {cred_id} not found."
    
    except Exception as e:
        logger.error(f"Failed to toggle favorite: {e}")
        return False, f"Toggle failed: {str(e)}"


# ============================================================================
# MASTER PASSWORD ROTATION
# ============================================================================

def _store_new_key(rows: List[Tuple[bytes, int]], verifier: bytes, salt: bytes) -> None:
    """
    Writes re-encrypted passwords together with their new verifier and salt.
    
    Args:
        rows: (new_encrypted_password, credential_id) pairs.
        verifier: Verifier of the new key.
        salt: Salt of the new key.
    
    One transaction covers every row, so a failure leaves the vault as it was.
    """
    with get_database().transaction() as conn:
        conn.executemany("UPDATE credentials SET password_encrypted = ? WHERE id = ?", rows)
        Settings.set('master_password_verifier', verifier)
        Settings.set('master_password_salt', salt)


def _upgrade_legacy_vault(master_password: str) -> bool:
    """
    Replaces the key that versions up to 1.1.0 stored inside the vault.
    
    The passwords are re-encrypted under a new salt, because an older copy of the
    file still reveals the previous key. VACUUM then rewrites the file so the old
    key is not left in unused pages.
    
    Returns:
        True if the vault was upgraded. On failure it stays readable as it was.
    """
    try:
        success, message = _rekey(master_password, master_password)
        if not success:
            logger.error("Vault upgrade failed: %s", message)
            return False
        get_database().vacuum()
    except sqlite3.Error as error:
        logger.error("Vault upgrade failed: %s", error)
        return not is_legacy_verifier(Settings.get('master_password_verifier'))
    logger.warning("Vault re-encrypted: the stored key was replaced by a one-way verifier.")
    return True


def _rekey(old_password: str, new_password: str) -> Tuple[bool, str]:
    """Re-encrypts every password under a key derived with a fresh salt."""
    # Retrieve current verifier and salt
    verifier = Settings.get('master_password_verifier')
    salt = Settings.get('master_password_salt')
    iterations_str = Settings.get('master_password_iterations', '600000')
    iterations = int(iterations_str) if isinstance(iterations_str, str) else iterations_str
    
    if verifier is None or salt is None:
        return False, "Vault corrupted (missing verifier/salt)."
    
    # Nothing is written until every password has been re-encrypted.
    staged: List[Tuple[bytes, int]] = []
    
    def get_all_credentials_callback():
        return [(c['id'], c['password_encrypted']) for c in Credentials.get_all()]
    
    def update_credential_password_callback(cred_id, new_encrypted_password):
        staged.append((new_encrypted_password, cred_id))
    
    def update_verifier_callback(new_verifier, new_salt):
        _store_new_key(staged, new_verifier, new_salt)
    
    # Rotate
    success, msg = rotate_master_password(
        old_password=old_password,
        new_password=new_password,
        stored_verifier=verifier,
        salt=salt,
        iterations=iterations,
        get_all_credentials_callback=get_all_credentials_callback,
        update_credential_password_callback=update_credential_password_callback,
        update_verifier_callback=update_verifier_callback,
    )
    
    return success, msg


def rotate_master_password_flow(old_password: str, new_password: str) -> Tuple[bool, str]:
    """
    Rotates the master password by re-encrypting all credentials.
    
    Args:
        old_password: Current master password (for verification).
        new_password: New master password.
    
    Returns:
        (success, message)
    
    Steps:
    1. Verify old password.
    2. Validate new password.
    3. Derive old and new encryption keys.
    4. Decrypt all credentials with old key, re-encrypt with new key.
    5. Update verifier and salt in settings.
    6. Unlock session with new key.
    
    Atomic:
    - All operations in a single transaction.
    - Rollback on failure.
    """
    if not is_vault_initialized():
        return False, "Vault not initialized."
    
    success, msg = _rekey(old_password, new_password)
    
    if success:
        # Unlock session with new password
        lock_vault()  # Clear old session
        unlock_vault(new_password)
        logger.info("Master password rotated successfully.")
    
    return success, msg
