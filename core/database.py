"""
Database management for the password manager.

Responsibilities:
- SQLite connection management
- Schema initialization (tables, indexes)
- Schema versioning and migrations
- Transaction support
- Connection pooling (single connection for desktop app)

Schema:
- settings: key-value store for app config (salt, verifier, schema version)
- credentials: encrypted password storage with metadata
- schema_meta: tracks schema version for migrations

Design decisions:
- SQLite chosen for portability, zero-config, single-file storage.
- BLOB for encrypted passwords (binary data).
- ISO 8601 timestamps (UTC, sortable, human-readable).
- Foreign keys disabled (simple schema, no relationships).
- WAL mode for better concurrency (though single-user app).

Security:
- Database file permissions should be restricted (user-only read/write).
- Encrypted passwords stored as BLOBs.
- Passwords are never written in plaintext.
- Only a one-way verifier of the master key is stored.
- Deleted and replaced values are overwritten (secure_delete).
- Service names, usernames, categories, tags and notes are NOT encrypted.

Limitations:
- No built-in backup/restore at DB layer (handled by backup.py).
- No row-level encryption (file-level encryption recommended for USB drive).
- Single connection (acceptable for single-user desktop app).
"""

import sqlite3
import logging
from pathlib import Path
from typing import Optional, Any, List, Tuple
from contextlib import contextmanager

from .utils import get_db_path, DB_SCHEMA_VERSION

logger = logging.getLogger(__name__)


# ============================================================================
# DATABASE CONNECTION
# ============================================================================

class Database:
    """
    Manages the SQLite database connection and schema.
    
    Usage:
        db = Database()
        db.initialize()
        with db.transaction() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM credentials")
            ...
    """
    
    def __init__(self, db_path: Optional[Path] = None):
        """
        Initializes the database manager.
        
        Args:
            db_path: Path to the database file. If None, uses default (data/vault.db).
        """
        self.db_path = db_path or get_db_path()
        self._connection: Optional[sqlite3.Connection] = None
        logger.debug(f"Database manager initialized (path={self.db_path}).")
    
    def _get_connection(self) -> sqlite3.Connection:
        """
        Returns the active database connection, creating it if necessary.
        
        Connection settings:
        - Row factory: sqlite3.Row (dict-like access to columns)
        - Isolation level: None (autocommit off, explicit transactions)
        - WAL mode: enabled (better concurrency)
        
        Returns:
            Active SQLite connection.
        """
        if self._connection is None:
            self._connection = sqlite3.connect(str(self.db_path))
            self._connection.row_factory = sqlite3.Row
            self._connection.isolation_level = None  # Explicit transaction control
            
            # Enable WAL mode for better concurrency (safe for single-user app)
            self._connection.execute("PRAGMA journal_mode=WAL")
            
            # Enable foreign keys (not used currently, but good practice)
            self._connection.execute("PRAGMA foreign_keys=ON")
            
            # Overwrite deleted content instead of leaving it in free pages
            self._connection.execute("PRAGMA secure_delete=ON")
            
            logger.debug("Database connection established.")
        
        return self._connection
    
    def close(self) -> None:
        """Closes the database connection."""
        if self._connection is not None:
            self._connection.close()
            self._connection = None
            logger.debug("Database connection closed.")
    
    @contextmanager
    def transaction(self):
        """
        Context manager for database transactions.
        
        Usage:
            with db.transaction() as conn:
                cursor = conn.cursor()
                cursor.execute("INSERT ...")
                # Commits on success, rolls back on exception
        
        A transaction opened inside another one joins it, so several model calls
        can be committed or rolled back together.
        
        Yields:
            sqlite3.Connection
        """
        conn = self._get_connection()
        if conn.in_transaction:
            yield conn
            return
        try:
            conn.execute("BEGIN")
            yield conn
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    
    def execute(self, query: str, parameters: Tuple = ()) -> sqlite3.Cursor:
        """
        Executes a single SQL query (auto-commit).
        
        Args:
            query: SQL query string.
            parameters: Query parameters (tuple).
        
        Returns:
            sqlite3.Cursor with results.
        
        Use for simple SELECT queries. For transactions, use transaction() context manager.
        """
        conn = self._get_connection()
        cursor = conn.cursor()
        # Without an open transaction, SQLite commits the statement by itself.
        cursor.execute(query, parameters)
        return cursor
    
    def fetchone(self, query: str, parameters: Tuple = ()) -> Optional[sqlite3.Row]:
        """
        Executes a query and returns the first row.
        
        Args:
            query: SQL query string.
            parameters: Query parameters (tuple).
        
        Returns:
            First row as sqlite3.Row, or None if no results.
        """
        cursor = self.execute(query, parameters)
        return cursor.fetchone()
    
    def fetchall(self, query: str, parameters: Tuple = ()) -> List[sqlite3.Row]:
        """
        Executes a query and returns all rows.
        
        Args:
            query: SQL query string.
            parameters: Query parameters (tuple).
        
        Returns:
            List of sqlite3.Row objects.
        """
        cursor = self.execute(query, parameters)
        return cursor.fetchall()
    
    # ========================================================================
    # SCHEMA MANAGEMENT
    # ========================================================================
    
    def initialize(self) -> None:
        """
        Initializes the database schema if not already present.
        
        Creates:
        - schema_meta table (schema version tracking)
        - settings table (key-value store for app config)
        - credentials table (encrypted password storage)
        
        Runs migrations if schema version is outdated.
        
        Idempotent: safe to call multiple times.
        """
        logger.info("Initializing database schema...")
        
        with self.transaction() as conn:
            cursor = conn.cursor()
            
            # Create schema_meta table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS schema_meta (
                    version INTEGER PRIMARY KEY
                )
            """)
            
            # Create settings table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    key TEXT UNIQUE NOT NULL,
                    value BLOB
                )
            """)
            
            # Create credentials table
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS credentials (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    service_name TEXT NOT NULL,
                    username TEXT NOT NULL DEFAULT '',
                    password_encrypted BLOB NOT NULL,
                    category TEXT NOT NULL DEFAULT 'Other',
                    notes TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '',
                    favorite INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            
            # Create indexes for fast lookups
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_credentials_service_name
                ON credentials(service_name)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_credentials_category
                ON credentials(category)
            """)
            
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_credentials_favorite
                ON credentials(favorite)
            """)
            
            # Check current schema version
            cursor.execute("SELECT version FROM schema_meta LIMIT 1")
            row = cursor.fetchone()
            
            if row is None:
                # First-time initialization
                cursor.execute("INSERT INTO schema_meta (version) VALUES (?)", (DB_SCHEMA_VERSION,))
                logger.info(f"Schema initialized (version {DB_SCHEMA_VERSION}).")
            else:
                current_version = row[0]
                if current_version < DB_SCHEMA_VERSION:
                    logger.info(f"Migrating schema from version {current_version} to {DB_SCHEMA_VERSION}...")
                    self._run_migrations(cursor, current_version, DB_SCHEMA_VERSION)
                    cursor.execute("UPDATE schema_meta SET version = ?", (DB_SCHEMA_VERSION,))
                    logger.info("Schema migration complete.")
                elif current_version > DB_SCHEMA_VERSION:
                    logger.warning(f"Schema version {current_version} is newer than app version {DB_SCHEMA_VERSION}. Proceed with caution.")
        
        logger.info("Database schema ready.")
    
    def _run_migrations(self, cursor: sqlite3.Cursor, from_version: int, to_version: int) -> None:
        """
        Runs schema migrations from one version to another.
        
        Args:
            cursor: Database cursor (within a transaction).
            from_version: Current schema version.
            to_version: Target schema version.
        
        Migration strategy:
        - Each version increment has a migration function.
        - Migrations are idempotent where possible.
        - Migrations run sequentially (1→2, 2→3, etc.).
        
        Current migrations:
        - None yet (schema version 1 is initial).
        
        Future migrations (examples):
        - Add new columns (ALTER TABLE ... ADD COLUMN ...)
        - Create new tables
        - Populate default data
        - Re-encrypt data (if crypto changes)
        """
        logger.info(f"Running migrations from version {from_version} to {to_version}...")
        
        # Example migration structure (none needed yet):
        # if from_version < 2:
        #     cursor.execute("ALTER TABLE credentials ADD COLUMN new_field TEXT DEFAULT ''")
        #     logger.info("Migration 1→2: Added new_field column.")
        
        # Placeholder for future migrations
        pass
    
    def get_schema_version(self) -> int:
        """
        Returns the current schema version from the database.
        
        Returns:
            Schema version (integer), or 0 if not initialized.
        """
        try:
            row = self.fetchone("SELECT version FROM schema_meta LIMIT 1")
            return row[0] if row else 0
        except sqlite3.OperationalError:
            # Table doesn't exist yet
            return 0
    
    def vacuum(self) -> None:
        """
        Runs VACUUM to reclaim space and optimize the database.
        
        Safe to call periodically (e.g., after bulk deletes).
        """
        logger.info("Running VACUUM on database...")
        conn = self._get_connection()
        conn.execute("VACUUM")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        logger.info("VACUUM complete.")
    
    def get_database_stats(self) -> dict:
        """
        Returns database statistics for diagnostics.
        
        Returns:
            dict with keys: file_size_bytes, schema_version, credentials_count, settings_count
        """
        stats = {
            "file_size_bytes": self.db_path.stat().st_size if self.db_path.exists() else 0,
            "schema_version": self.get_schema_version(),
        }
        
        try:
            row = self.fetchone("SELECT COUNT(*) FROM credentials")
            stats["credentials_count"] = row[0] if row else 0
        except sqlite3.OperationalError:
            stats["credentials_count"] = 0
        
        try:
            row = self.fetchone("SELECT COUNT(*) FROM settings")
            stats["settings_count"] = row[0] if row else 0
        except sqlite3.OperationalError:
            stats["settings_count"] = 0
        
        return stats


# ============================================================================
# CONVENIENCE FUNCTIONS
# ============================================================================

# Global database instance (singleton for simplicity)
_db_instance: Optional[Database] = None


def get_database() -> Database:
    """
    Returns the global database instance.
    
    Creates and initializes the database on first call.
    
    Returns:
        Database instance.
    """
    global _db_instance
    if _db_instance is None:
        _db_instance = Database()
        _db_instance.initialize()
    return _db_instance


def close_database() -> None:
    """Closes the global database instance."""
    global _db_instance
    if _db_instance is not None:
        _db_instance.close()
        _db_instance = None
