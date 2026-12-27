"""
Core business logic modules for the password manager.

This package contains:
- crypto: Encryption/decryption using Fernet (AES-128-CBC + HMAC)
- security: Master password creation, verification, KDF, rotation
- database: SQLite schema initialization and migrations
- models: CRUD operations for credentials, settings, tags
- storage: High-level orchestration for save/load flows
- utils: Paths, timestamps, validation, logging setup, constants
- backup: Encrypted export/import with integrity checks
- config: Load/save JSON configuration
- audit: Read-only audit reports and security analysis
"""

__version__ = "2.0.0"
__all__ = [
    "crypto",
    "security",
    "database",
    "models",
    "storage",
    "utils",
    "backup",
    "config",
    "audit",
]
