"""
Data access layer (models) for the password manager.

Provides:
- Settings: key-value store for app config (master password verifier, salt, etc.)
- Credentials: CRUD operations for password entries
- Categories: manage credential categories
- Tags: manage credential tags
- Favorites: toggle favorite status

All operations use the database layer (database.py).
All timestamps in ISO 8601 format (UTC).
All plaintext passwords encrypted before storage.

Design principles:
- Validation before database operations (utils.py validators).
- Timestamps auto-generated (created_at, updated_at).
- No plaintext passwords ever passed through this layer.
- Return types: dict or list of dict (JSON-serializable).
"""

import logging
from typing import Optional, List, Dict, Any, Tuple
from .database import get_database
from .utils import (
    get_iso_timestamp,
    validate_service_name,
    validate_username,
    validate_category,
    validate_tags,
    validate_notes,
    DEFAULT_CATEGORIES,
)

logger = logging.getLogger(__name__)


# ============================================================================
# SETTINGS MODEL
# ============================================================================

class Settings:
    """
    Key-value store for application settings.
    
    Stored in the 'settings' table:
    - key: TEXT UNIQUE
    - value: BLOB (can store bytes or strings)
    
    Common keys:
    - 'master_password_verifier': bytes (PBKDF2 hash)
    - 'master_password_salt': bytes (random salt)
    - 'master_password_iterations': int (PBKDF2 iterations)
    - 'vault_initialized': str ('true' or 'false')
    
    Usage:
        Settings.set('my_key', b'my_value')
        value = Settings.get('my_key')
        exists = Settings.exists('my_key')
        Settings.delete('my_key')
    """
    
    @staticmethod
    def get(key: str, default: Any = None) -> Any:
        """
        Retrieves a setting value by key.
        
        Args:
            key: Setting key.
            default: Default value if key not found.
        
        Returns:
            Setting value (bytes or str), or default if not found.
        """
        db = get_database()
        row = db.fetchone("SELECT value FROM settings WHERE key = ?", (key,))
        
        if row is None:
            return default
        
        return row['value']
    
    @staticmethod
    def set(key: str, value: Any) -> None:
        """
        Sets a setting value.
        
        Args:
            key: Setting key.
            value: Setting value (bytes, str, int, etc.). Stored as BLOB.
        
        If key exists, updates it. Otherwise, inserts new row.
        """
        db = get_database()
        
        # Convert int to string for storage
        if isinstance(value, int):
            value = str(value)
        
        with db.transaction() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO settings (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """, (key, value))
        
        logger.debug(f"Setting '{key}' updated.")
    
    @staticmethod
    def exists(key: str) -> bool:
        """
        Checks if a setting key exists.
        
        Args:
            key: Setting key.
        
        Returns:
            True if key exists, False otherwise.
        """
        db = get_database()
        row = db.fetchone("SELECT 1 FROM settings WHERE key = ?", (key,))
        return row is not None
    
    @staticmethod
    def delete(key: str) -> None:
        """
        Deletes a setting by key.
        
        Args:
            key: Setting key.
        """
        db = get_database()
        db.execute("DELETE FROM settings WHERE key = ?", (key,))
        logger.debug(f"Setting '{key}' deleted.")
    
    @staticmethod
    def get_all() -> Dict[str, Any]:
        """
        Returns all settings as a dictionary.
        
        Returns:
            dict mapping key → value.
        
        Note: values are raw (bytes or str). Caller must interpret.
        """
        db = get_database()
        rows = db.fetchall("SELECT key, value FROM settings")
        return {row['key']: row['value'] for row in rows}


# ============================================================================
# CREDENTIALS MODEL
# ============================================================================

def _tag_tokens(tags: Optional[str]) -> set[str]:
    """Parse stored tags identically for the dropdown and exact filtering."""
    return {part.strip() for part in (tags or "").split(",") if part.strip()}


class Credentials:
    """
    CRUD operations for credential (password) entries.
    
    Each credential has:
    - id: auto-increment primary key
    - service_name: name of the service (e.g., "Gmail", "GitHub")
    - username: username/email for the service
    - password_encrypted: BLOB (encrypted password, never plaintext)
    - category: category name (e.g., "Email", "Banking")
    - notes: free-form text notes
    - tags: comma-separated tags (e.g., "work,important")
    - favorite: 0 or 1 (boolean)
    - created_at: ISO 8601 timestamp (UTC)
    - updated_at: ISO 8601 timestamp (UTC)
    
    All methods return dict or list of dict (JSON-serializable).
    password_encrypted is always bytes (caller handles encryption/decryption).
    """
    
    @staticmethod
    def create(
        service_name: str,
        username: str,
        password_encrypted: bytes,
        category: str = "Other",
        notes: str = "",
        tags: str = "",
        favorite: bool = False,
    ) -> Dict[str, Any]:
        """
        Creates a new credential entry.
        
        Args:
            service_name: Service name (validated).
            username: Username (validated).
            password_encrypted: Encrypted password (bytes).
            category: Category name (default: "Other").
            notes: Notes (optional).
            tags: Comma-separated tags (optional).
            favorite: Favorite status (default: False).
        
        Returns:
            Created credential as dict (includes auto-generated id, timestamps).
        
        Raises:
            ValueError if validation fails.
        """
        # Validation
        valid, msg = validate_service_name(service_name)
        if not valid:
            raise ValueError(msg)
        
        valid, msg = validate_username(username)
        if not valid:
            raise ValueError(msg)
        
        valid, msg = validate_category(category)
        if not valid:
            raise ValueError(msg)
        
        valid, msg = validate_tags(tags)
        if not valid:
            raise ValueError(msg)
        
        valid, msg = validate_notes(notes)
        if not valid:
            raise ValueError(msg)
        
        # Timestamps
        now = get_iso_timestamp()
        
        # Insert
        db = get_database()
        with db.transaction() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO credentials (
                    service_name, username, password_encrypted, category, notes, tags, favorite, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (service_name, username, password_encrypted, category, notes, tags, int(favorite), now, now))
            
            cred_id = cursor.lastrowid
        
        if cred_id is None:
            raise RuntimeError("Failed to get credential ID after insert.")
        
        logger.info(f"Credential created (id={cred_id}, service='{service_name}').")
        
        # Return created credential
        created = Credentials.get_by_id(cred_id)
        if created is None:
            raise RuntimeError(f"Failed to retrieve created credential (id={cred_id}).")
        return created
    
    @staticmethod
    def get_by_id(cred_id: int) -> Optional[Dict[str, Any]]:
        """
        Retrieves a credential by ID.
        
        Args:
            cred_id: Credential ID.
        
        Returns:
            Credential dict, or None if not found.
        """
        db = get_database()
        row = db.fetchone("SELECT * FROM credentials WHERE id = ?", (cred_id,))
        
        if row is None:
            return None
        
        return dict(row)
    
    @staticmethod
    def get_all(
        category: Optional[str] = None,
        tag: Optional[str] = None,
        favorite_only: bool = False,
        search_query: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Retrieves all credentials, optionally filtered.
        
        Args:
            category: Filter by category (exact match).
            tag: Match a whole comma-separated tag, ignoring case and outer spaces.
            favorite_only: If True, return only favorites.
            search_query: Search in service_name, username, notes (case-insensitive).
        
        Returns:
            List of credential dicts (ordered by updated_at DESC).
        """
        db = get_database()
        
        query = "SELECT * FROM credentials WHERE 1=1"
        params = []
        
        if category:
            query += " AND category = ?"
            params.append(category)
        
        if favorite_only:
            query += " AND favorite = 1"
        
        if search_query:
            query += " AND (service_name LIKE ? OR username LIKE ? OR notes LIKE ?)"
            search_pattern = f"%{search_query}%"
            params.extend([search_pattern, search_pattern, search_pattern])
        
        query += " ORDER BY updated_at DESC"
        
        rows = db.fetchall(query, tuple(params))
        if tag:
            # Existing records may use arbitrary spacing around commas. Avoid
            # LIKE, which also treats literal percent signs and underscores as wildcards.
            wanted = tag.strip().casefold()
            return [dict(row) for row in rows
                    if any(token.casefold() == wanted for token in _tag_tokens(row["tags"]))]
        return [dict(row) for row in rows]
    
    @staticmethod
    def update(
        cred_id: int,
        service_name: Optional[str] = None,
        username: Optional[str] = None,
        password_encrypted: Optional[bytes] = None,
        category: Optional[str] = None,
        notes: Optional[str] = None,
        tags: Optional[str] = None,
        favorite: Optional[bool] = None,
    ) -> bool:
        """
        Updates a credential entry.
        
        Args:
            cred_id: Credential ID.
            service_name: New service name (optional).
            username: New username (optional).
            password_encrypted: New encrypted password (optional).
            category: New category (optional).
            notes: New notes (optional).
            tags: New tags (optional).
            favorite: New favorite status (optional).
        
        Returns:
            True if updated, False if credential not found.
        
        Raises:
            ValueError if validation fails.
        
        Only provided fields are updated. updated_at is always refreshed.
        """
        # Fetch existing credential
        existing = Credentials.get_by_id(cred_id)
        if existing is None:
            return False
        
        # Build update fields
        updates = {}
        
        if service_name is not None:
            valid, msg = validate_service_name(service_name)
            if not valid:
                raise ValueError(msg)
            updates['service_name'] = service_name
        
        if username is not None:
            valid, msg = validate_username(username)
            if not valid:
                raise ValueError(msg)
            updates['username'] = username
        
        if password_encrypted is not None:
            updates['password_encrypted'] = password_encrypted
        
        if category is not None:
            valid, msg = validate_category(category)
            if not valid:
                raise ValueError(msg)
            updates['category'] = category
        
        if notes is not None:
            valid, msg = validate_notes(notes)
            if not valid:
                raise ValueError(msg)
            updates['notes'] = notes
        
        if tags is not None:
            valid, msg = validate_tags(tags)
            if not valid:
                raise ValueError(msg)
            updates['tags'] = tags
        
        if favorite is not None:
            updates['favorite'] = int(favorite)
        
        # Always update timestamp
        updates['updated_at'] = get_iso_timestamp()
        
        # Build SQL
        if not updates:
            return True  # Nothing to update
        
        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        values = list(updates.values()) + [cred_id]
        
        db = get_database()
        with db.transaction() as conn:
            cursor = conn.cursor()
            cursor.execute(f"UPDATE credentials SET {set_clause} WHERE id = ?", values)
        
        logger.info(f"Credential updated (id={cred_id}).")
        return True
    
    @staticmethod
    def delete(cred_id: int) -> bool:
        """
        Deletes a credential entry.
        
        Args:
            cred_id: Credential ID.
        
        Returns:
            True if deleted, False if not found.
        """
        db = get_database()
        with db.transaction() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM credentials WHERE id = ?", (cred_id,))
            affected = cursor.rowcount
        
        if affected > 0:
            logger.info(f"Credential deleted (id={cred_id}).")
            return True
        else:
            logger.warning(f"Credential not found for deletion (id={cred_id}).")
            return False
    
    @staticmethod
    def toggle_favorite(cred_id: int) -> bool:
        """
        Toggles the favorite status of a credential.
        
        Args:
            cred_id: Credential ID.
        
        Returns:
            True if toggled, False if not found.
        """
        existing = Credentials.get_by_id(cred_id)
        if existing is None:
            return False
        
        new_favorite = not bool(existing['favorite'])
        return Credentials.update(cred_id, favorite=new_favorite)
    
    @staticmethod
    def get_all_categories() -> List[str]:
        """
        Returns all unique categories used in credentials.
        
        Returns:
            List of category names (sorted, includes defaults + custom).
        """
        db = get_database()
        rows = db.fetchall("SELECT DISTINCT category FROM credentials ORDER BY category")
        used_categories = {row['category'] for row in rows}
        
        # Combine with defaults
        all_categories = set(DEFAULT_CATEGORIES) | used_categories
        return sorted(all_categories)
    
    @staticmethod
    def get_all_tags() -> List[str]:
        """
        Returns all unique tags used in credentials.
        
        Returns:
            List of tag names (sorted).
        
        Parses comma-separated tags from all credentials.
        """
        db = get_database()
        rows = db.fetchall("SELECT tags FROM credentials WHERE tags != ''")
        
        all_tags = set()
        for row in rows:
            all_tags.update(_tag_tokens(row["tags"]))
        
        return sorted(all_tags)
    
    @staticmethod
    def count_total() -> int:
        """
        Returns the total number of credentials.
        
        Returns:
            Count (int).
        """
        db = get_database()
        row = db.fetchone("SELECT COUNT(*) as count FROM credentials")
        return row['count'] if row else 0
    
    @staticmethod
    def count_favorites() -> int:
        """
        Returns the number of favorite credentials.
        
        Returns:
            Count (int).
        """
        db = get_database()
        row = db.fetchone("SELECT COUNT(*) as count FROM credentials WHERE favorite = 1")
        return row['count'] if row else 0
    
    @staticmethod
    def get_most_recent_update() -> Optional[str]:
        """
        Returns the most recent updated_at timestamp.
        
        Returns:
            ISO timestamp (str), or None if no credentials.
        """
        db = get_database()
        row = db.fetchone("SELECT MAX(updated_at) as latest FROM credentials")
        return row['latest'] if row and row['latest'] else None
