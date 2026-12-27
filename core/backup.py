"""
Encrypted backup and restore for the password manager.

Provides:
- Export vault to encrypted backup file
- Import vault from encrypted backup file
- Integrity verification (HMAC-based)
- Merge or overwrite modes for restore

Backup file format:
- Custom binary format (not a standard archive)
- Header: magic bytes + version + salt length + salt
- Body: encrypted JSON (vault data + integrity HMAC)
- Encryption: same Fernet (AES-128-CBC + HMAC) as credential encryption
- Key derivation: PBKDF2 from master password + backup salt (separate from vault salt)

Design decisions:
- Single-file backups (easy to copy/move).
- Password-protected (requires master password to restore).
- Integrity check prevents corrupted/tampered backups.
- Merge mode: adds missing credentials, skips duplicates (by service+username).
- Overwrite mode: replaces entire vault (destructive, with confirmation).
- A backup carries the salt of its vault, so it can be restored into another one:
  each password is decrypted with the source key and encrypted with the current key.

Security:
- Backup file is encrypted end-to-end (same strength as vault).
- Different salt than vault salt (defense in depth).
- HMAC integrity tag prevents tampering.
- No plaintext metadata in backup file.

Limitations:
- Backup file not compatible with other password managers.
- No incremental backups (always full vault).
- No compression (vault is typically small).
"""

import json
import logging
import struct
from pathlib import Path
from typing import Tuple, Optional, Dict, List, Any

from .crypto import derive_key_from_password, encrypt_password, decrypt_password, generate_salt
from .database import get_database
from .models import Credentials, Settings
from .security import verify_master_password
from .storage import get_session, is_vault_unlocked
from .utils import get_iso_timestamp, sanitize_for_logging

logger = logging.getLogger(__name__)

# Backup file format constants
BACKUP_MAGIC = b'PKEEP100'  # Magic bytes + version (PassKey 1.0.0)
BACKUP_VERSION = 1


# ============================================================================
# EXPORT (BACKUP)
# ============================================================================

def export_vault(output_path: Path, master_password: str) -> Tuple[bool, str]:
    """
    Exports the vault to an encrypted backup file.
    
    Args:
        output_path: Path to the backup file to create.
        master_password: Master password (for encryption).
    
    Returns:
        (success, message)
    
    Steps:
    1. Retrieve all credentials and settings from DB.
    2. Serialize to JSON.
    3. Generate new backup salt.
    4. Derive backup key from master password + backup salt.
    5. Encrypt JSON with backup key.
    6. Write header + encrypted payload to file.
    
    Backup file structure:
    - Header (variable length):
      - Magic (8 bytes): PKEEP100
      - Version (4 bytes, uint32): 1
      - Salt length (4 bytes, uint32): 32
      - Salt (32 bytes)
    - Body:
      - Encrypted JSON (variable length, Fernet-encrypted)
    
    JSON structure:
    {
        "exported_at": "2025-11-01T14:23:45.123456Z",
        "vault_schema_version": 1,
        "vault_salt": "...",  # Needed to decrypt the passwords in another vault
        "vault_iterations": 600000,
        "credentials": [...],  # All credentials (with encrypted passwords)
        "settings": {...},  # All settings (excluding master password verifier)
    }
    """
    try:
        # A mistyped password would produce a backup that nobody can open
        vault_salt = Settings.get('master_password_salt')
        iterations = int(Settings.get('master_password_iterations', 600_000))
        verifier = Settings.get('master_password_verifier')
        if not verify_master_password(master_password, verifier, vault_salt, iterations):
            return False, "Incorrect master password. No backup was created."
        
        # Retrieve vault data
        all_creds = Credentials.get_all()
        all_settings = Settings.get_all()
        
        # Prepare JSON payload
        payload = {
            "exported_at": get_iso_timestamp(),
            "vault_schema_version": 1,
            "vault_salt": vault_salt.hex(),
            "vault_iterations": iterations,
            # JSON has no bytes type, so tokens travel as lists of integers
            "credentials": [
                {**cred, "password_encrypted": list(cred["password_encrypted"])}
                for cred in all_creds
            ],
            "settings": {
                k: v.hex() if isinstance(v, bytes) else v
                for k, v in all_settings.items()
                # Exclude master password verifier (not needed in backup, will be re-created on import)
                if k not in ['master_password_verifier', 'master_password_salt', 'master_password_iterations']
            },
        }
        
        json_bytes = json.dumps(payload, ensure_ascii=False, indent=None).encode('utf-8')
        
        # Generate backup salt and derive key
        backup_salt = generate_salt()
        backup_key = derive_key_from_password(master_password, backup_salt, iterations=600_000)
        
        # Encrypt payload
        from cryptography.fernet import Fernet
        fernet = Fernet(backup_key)
        encrypted_payload = fernet.encrypt(json_bytes)
        
        # Write backup file
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'wb') as f:
            # Header
            f.write(BACKUP_MAGIC)
            f.write(struct.pack('<I', BACKUP_VERSION))
            f.write(struct.pack('<I', len(backup_salt)))
            f.write(backup_salt)
            
            # Body
            f.write(encrypted_payload)
        
        logger.info(f"Vault exported to {output_path} ({len(all_creds)} credentials).")
        return True, f"Backup created successfully ({len(all_creds)} credentials)."
    
    except Exception as e:
        logger.error(f"Vault export failed: {e}")
        return False, f"Export failed: {str(e)}"


# ============================================================================
# IMPORT (RESTORE)
# ============================================================================

def import_vault(
    input_path: Path,
    master_password: str,
    mode: str = "merge",  # "merge" or "overwrite"
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Imports vault data from an encrypted backup file.
    
    Args:
        input_path: Path to the backup file.
        master_password: Master password (for decryption).
        mode: "merge" or "overwrite".
            - merge: Add credentials not already in vault (by service+username).
            - overwrite: Replace entire vault (destructive).
    
    Returns:
        (success, message, summary_dict)
    
    Summary dict (on success):
    {
        "imported_at": "...",
        "backup_exported_at": "...",
        "mode": "merge" or "overwrite",
        "credentials_before": int,
        "credentials_after": int,
        "credentials_added": int,
        "credentials_skipped": int,
    }
    
    Steps:
    1. Read and parse backup file header.
    2. Verify magic bytes and version.
    3. Derive backup key from master password + backup salt.
    4. Decrypt payload.
    5. Verify integrity (Fernet includes HMAC, so decryption failure = tampered).
    6. Parse JSON.
    7. Import credentials (merge or overwrite).
    
    Integrity:
    - Fernet decryption automatically verifies HMAC.
    - If decryption succeeds, payload is authentic and untampered.
    """
    try:
        if not is_vault_unlocked():
            return False, "Vault is locked. Unlock it before restoring a backup.", None
        
        if not input_path.exists():
            return False, f"Backup file not found: {input_path}", None
        
        # Read backup file
        with open(input_path, 'rb') as f:
            # Parse header
            magic = f.read(8)
            if magic != BACKUP_MAGIC:
                return False, "Invalid backup file (bad magic bytes).", None
            
            version_bytes = f.read(4)
            if len(version_bytes) < 4:
                return False, "Invalid backup file (truncated header).", None
            version = struct.unpack('<I', version_bytes)[0]
            
            if version != BACKUP_VERSION:
                return False, f"Unsupported backup version: {version}.", None
            
            salt_len_bytes = f.read(4)
            if len(salt_len_bytes) < 4:
                return False, "Invalid backup file (truncated header).", None
            salt_len = struct.unpack('<I', salt_len_bytes)[0]
            
            backup_salt = f.read(salt_len)
            if len(backup_salt) < salt_len:
                return False, "Invalid backup file (truncated salt).", None
            
            # Read encrypted payload
            encrypted_payload = f.read()
            if not encrypted_payload:
                return False, "Invalid backup file (empty payload).", None
        
        # Derive backup key
        backup_key = derive_key_from_password(master_password, backup_salt, iterations=600_000)
        
        # Decrypt payload
        from cryptography.fernet import Fernet, InvalidToken
        fernet = Fernet(backup_key)
        
        try:
            decrypted_bytes = fernet.decrypt(encrypted_payload)
        except InvalidToken:
            return False, "Decryption failed (wrong password or corrupted backup).", None
        
        # Parse JSON
        payload = json.loads(decrypted_bytes.decode('utf-8'))
        
        backup_exported_at = payload.get('exported_at', 'unknown')
        backup_credentials = payload.get('credentials', [])
        backup_settings = payload.get('settings', {})
        
        logger.info(f"Backup decrypted: {len(backup_credentials)} credentials, exported at {backup_exported_at}.")
        
        importers = {"merge": _import_merge, "overwrite": _import_overwrite}
        if mode not in importers:
            return False, f"Invalid import mode: {mode}. Use 'merge' or 'overwrite'.", None
        
        # Every password must be readable before the vault is touched
        _reencrypt_for_this_vault(payload, master_password)
        
        with get_database().transaction():
            summary = importers[mode](backup_credentials, backup_settings, backup_exported_at)
        
        logger.info(f"Vault import complete ({mode} mode).")
        return True, f"Restore successful ({summary['credentials_added']} credentials added).", summary
    
    except Exception as e:
        logger.error(f"Vault import failed: {e}")
        return False, f"Import failed: {str(e)}", None


def _reencrypt_for_this_vault(payload: Dict[str, Any], master_password: str) -> None:
    """
    Replaces each password token with one that the current vault can read.
    
    Args:
        payload: Decrypted backup contents. Its credentials are updated in place.
        master_password: Master password of the backup.
    
    Raises:
        Exception if any password cannot be decrypted.
    """
    current_key = get_session().get_encryption_key()
    source_key = current_key
    if payload.get('vault_salt'):
        source_key = derive_key_from_password(
            master_password, bytes.fromhex(payload['vault_salt']), payload['vault_iterations'])
    
    for cred in payload.get('credentials', []):
        plaintext = decrypt_password(bytes(cred['password_encrypted']), source_key)
        cred['password_encrypted'] = encrypt_password(plaintext, current_key)


def _import_merge(
    backup_credentials: List[Dict[str, Any]],
    backup_settings: Dict[str, Any],
    backup_exported_at: str,
) -> Dict[str, Any]:
    """
    Merges backup credentials into the vault.
    
    Strategy:
    - Check for existing credential by (service_name, username).
    - If exists, skip (preserve existing).
    - If not exists, add from backup.
    
    Settings are NOT imported in merge mode (preserve current settings).
    
    Args:
        backup_credentials: List of credential dicts from backup.
        backup_settings: Settings dict from backup (ignored in merge mode).
        backup_exported_at: Timestamp of backup export.
    
    Returns:
        Summary dict.
    """
    creds_before = Credentials.count_total()
    added = 0
    skipped = 0
    
    # Build index of existing credentials (service_name, username)
    existing = Credentials.get_all()
    existing_index = {(c['service_name'], c['username']) for c in existing}
    
    for backup_cred in backup_credentials:
        service_name = backup_cred.get('service_name', '')
        username = backup_cred.get('username', '')
        
        if (service_name, username) in existing_index:
            skipped += 1
            logger.debug(f"Skipped duplicate: {sanitize_for_logging(service_name)} / {sanitize_for_logging(username)}")
            continue
        
        # Add from backup
        Credentials.create(
            service_name=service_name,
            username=username,
            password_encrypted=backup_cred['password_encrypted'],
            category=backup_cred.get('category', 'Other'),
            notes=backup_cred.get('notes', ''),
            tags=backup_cred.get('tags', ''),
            favorite=bool(backup_cred.get('favorite', 0)),
        )
        added += 1
    
    creds_after = Credentials.count_total()
    
    summary = {
        "imported_at": get_iso_timestamp(),
        "backup_exported_at": backup_exported_at,
        "mode": "merge",
        "credentials_before": creds_before,
        "credentials_after": creds_after,
        "credentials_added": added,
        "credentials_skipped": skipped,
    }
    
    return summary


def _import_overwrite(
    backup_credentials: List[Dict[str, Any]],
    backup_settings: Dict[str, Any],
    backup_exported_at: str,
) -> Dict[str, Any]:
    """
    Overwrites the vault with backup data.
    
    Strategy:
    - Delete all existing credentials.
    - Import all credentials from backup.
    - Overwrite settings (excluding master password verifier).
    
    DESTRUCTIVE OPERATION. Caller must confirm before invoking.
    
    Args:
        backup_credentials: List of credential dicts from backup.
        backup_settings: Settings dict from backup.
        backup_exported_at: Timestamp of backup export.
    
    Returns:
        Summary dict.
    """
    creds_before = Credentials.count_total()
    
    # Delete all existing credentials
    existing = Credentials.get_all()
    for cred in existing:
        Credentials.delete(cred['id'])
    
    # Import credentials from backup
    added = 0
    for backup_cred in backup_credentials:
        Credentials.create(
            service_name=backup_cred.get('service_name', ''),
            username=backup_cred.get('username', ''),
            password_encrypted=backup_cred['password_encrypted'],
            category=backup_cred.get('category', 'Other'),
            notes=backup_cred.get('notes', ''),
            tags=backup_cred.get('tags', ''),
            favorite=bool(backup_cred.get('favorite', 0)),
        )
        added += 1
    
    # Import settings (excluding master password verifier, which stays unchanged)
    for key, value in backup_settings.items():
        if key not in ['master_password_verifier', 'master_password_salt', 'master_password_iterations']:
            # Convert hex strings back to bytes if applicable
            if isinstance(value, str) and key.endswith('_salt'):
                value = bytes.fromhex(value)
            Settings.set(key, value)
    
    creds_after = Credentials.count_total()
    
    summary = {
        "imported_at": get_iso_timestamp(),
        "backup_exported_at": backup_exported_at,
        "mode": "overwrite",
        "credentials_before": creds_before,
        "credentials_after": creds_after,
        "credentials_added": added,
        "credentials_skipped": 0,
    }
    
    logger.warning("Vault overwritten with backup data (destructive operation).")
    return summary
