"""
Utility functions and constants for the password manager.

Provides:
- Path management (data, logs, assets)
- Timestamp generation (ISO format)
- Input validation (service names, usernames, categories, tags)
- Logging setup (file + console, no secrets)
- Application constants (defaults, limits)
"""

import os
import re
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional, Tuple

from . import __version__

# ============================================================================
# CONSTANTS & DEFAULTS
# ============================================================================

APP_NAME = "PassKey"
APP_VERSION = __version__
DB_SCHEMA_VERSION = 1

# Security defaults
DEFAULT_PBKDF2_ITERATIONS = 600_000  # OWASP 2023 recommendation for PBKDF2-HMAC-SHA256
MIN_MASTER_PASSWORD_LENGTH = 12
SALT_LENGTH = 32  # bytes

# Session & UX defaults
DEFAULT_IDLE_TIMEOUT_MINUTES = 10
DEFAULT_CLIPBOARD_AUTO_CLEAR_SECONDS = 30
DEFAULT_THEME = "dark"
DEFAULT_LANGUAGE = "en"

# Password generation defaults
DEFAULT_PASSWORD_LENGTH = 20
DEFAULT_PASSPHRASE_WORDS = 6
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

# Categories (user can add custom ones)
DEFAULT_CATEGORIES = [
    "Email",
    "Social Media",
    "Banking",
    "Shopping",
    "Work",
    "Gaming",
    "Streaming",
    "Finance",
    "Healthcare",
    "Education",
    "Other",
]

# Validation limits
MAX_SERVICE_NAME_LENGTH = 200
MAX_USERNAME_LENGTH = 200
MAX_CATEGORY_LENGTH = 50
MAX_TAG_LENGTH = 30
MAX_TAGS_COUNT = 10
MAX_NOTES_LENGTH = 2000

# ============================================================================
# PATH MANAGEMENT
# ============================================================================

def get_project_root() -> Path:
    """
    Returns the absolute path to the project root directory.
    
    Resolves based on the location of this utils.py file (core/utils.py).
    Works correctly when running from USB or any directory.
    """
    return Path(__file__).parent.parent.resolve()


def get_data_dir() -> Path:
    """Returns the data directory path (for vault.db, backups)."""
    data_dir = get_project_root() / "data"
    data_dir.mkdir(exist_ok=True)
    return data_dir


def get_logs_dir() -> Path:
    """Returns the logs directory path."""
    logs_dir = get_project_root() / "logs"
    logs_dir.mkdir(exist_ok=True)
    return logs_dir


def get_assets_dir() -> Path:
    """Returns the assets directory path."""
    return get_project_root() / "assets"


def get_db_path() -> Path:
    """Returns the path to the vault database file."""
    return get_data_dir() / "vault.db"


def get_config_path() -> Path:
    """Returns the path to the user configuration JSON file."""
    return get_data_dir() / "config.json"


def get_log_file_path() -> Path:
    """Returns the path to the application log file."""
    return get_logs_dir() / "app.log"


def get_wordlist_path() -> Path:
    """Returns the path to the diceware wordlist file."""
    return get_assets_dir() / "wordlists" / "diceware.txt"


def get_icon_path(icon_name: str) -> Path:
    """Returns the path to an icon file in assets/icons/."""
    return get_assets_dir() / "icons" / icon_name


# ============================================================================
# TIMESTAMP HELPERS
# ============================================================================

def get_iso_timestamp() -> str:
    """
    Returns current UTC timestamp in ISO 8601 format.
    
    Example: "2025-11-01T14:23:45.123456Z"
    """
    return datetime.utcnow().isoformat() + "Z"


def parse_iso_timestamp(iso_str: str) -> Optional[datetime]:
    """
    Parses an ISO 8601 timestamp string into a datetime object.
    
    Returns None if parsing fails.
    """
    try:
        # Remove trailing 'Z' if present
        if iso_str.endswith("Z"):
            iso_str = iso_str[:-1]
        return datetime.fromisoformat(iso_str)
    except (ValueError, TypeError):
        return None


# ============================================================================
# VALIDATION FUNCTIONS
# ============================================================================

def validate_service_name(service_name: str) -> Tuple[bool, str]:
    """
    Validates a service name.
    
    Returns:
        (is_valid, error_message)
    
    Rules:
    - Non-empty
    - Max length: MAX_SERVICE_NAME_LENGTH
    - Printable characters only
    """
    if not service_name or not service_name.strip():
        return False, "Service name cannot be empty."
    
    if len(service_name) > MAX_SERVICE_NAME_LENGTH:
        return False, f"Service name too long (max {MAX_SERVICE_NAME_LENGTH} chars)."
    
    if not service_name.isprintable():
        return False, "Service name contains non-printable characters."
    
    return True, ""


def validate_username(username: str) -> Tuple[bool, str]:
    """
    Validates a username.
    
    Returns:
        (is_valid, error_message)
    
    Rules:
    - Can be empty (some services don't require usernames)
    - Max length: MAX_USERNAME_LENGTH
    - Printable characters only
    """
    if len(username) > MAX_USERNAME_LENGTH:
        return False, f"Username too long (max {MAX_USERNAME_LENGTH} chars)."
    
    if username and not username.isprintable():
        return False, "Username contains non-printable characters."
    
    return True, ""


def validate_category(category: str) -> Tuple[bool, str]:
    """
    Validates a category name.
    
    Returns:
        (is_valid, error_message)
    
    Rules:
    - Non-empty
    - Max length: MAX_CATEGORY_LENGTH
    - Alphanumeric, spaces, hyphens, underscores only
    """
    if not category or not category.strip():
        return False, "Category cannot be empty."
    
    if len(category) > MAX_CATEGORY_LENGTH:
        return False, f"Category too long (max {MAX_CATEGORY_LENGTH} chars)."
    
    if not re.match(r'^[a-zA-Z0-9 _-]+$', category):
        return False, "Category must contain only letters, numbers, spaces, hyphens, or underscores."
    
    return True, ""


def validate_tags(tags_str: str) -> Tuple[bool, str]:
    """
    Validates a comma-separated tags string.
    
    Returns:
        (is_valid, error_message)
    
    Rules:
    - Can be empty
    - Max tags count: MAX_TAGS_COUNT
    - Each tag max length: MAX_TAG_LENGTH
    - Alphanumeric, hyphens, underscores only (no spaces within tags)
    """
    if not tags_str or not tags_str.strip():
        return True, ""  # Empty tags are valid
    
    tags = [t.strip() for t in tags_str.split(",") if t.strip()]
    
    if len(tags) > MAX_TAGS_COUNT:
        return False, f"Too many tags (max {MAX_TAGS_COUNT})."
    
    for tag in tags:
        if len(tag) > MAX_TAG_LENGTH:
            return False, f"Tag '{tag}' too long (max {MAX_TAG_LENGTH} chars)."
        
        if not re.match(r'^[a-zA-Z0-9_-]+$', tag):
            return False, f"Tag '{tag}' contains invalid characters (use letters, numbers, hyphens, underscores)."
    
    return True, ""


def validate_notes(notes: str) -> Tuple[bool, str]:
    """
    Validates notes text.
    
    Returns:
        (is_valid, error_message)
    
    Rules:
    - Can be empty
    - Max length: MAX_NOTES_LENGTH
    - Printable characters only (including newlines)
    """
    if len(notes) > MAX_NOTES_LENGTH:
        return False, f"Notes too long (max {MAX_NOTES_LENGTH} chars)."
    
    # Allow printable chars + newlines/tabs
    for char in notes:
        if not (char.isprintable() or char in '\n\r\t'):
            return False, "Notes contain non-printable characters."
    
    return True, ""


def strength_label(entropy: float) -> str:
    """Name of the strength band for a number of bits."""
    for limit, label in ((28, "Very Weak"), (36, "Weak"), (50, "Fair"), (60, "Good"), (80, "Strong")):
        if entropy < limit:
            return label
    return "Excellent"


def validate_password_strength(password: str) -> Tuple[str, int, str]:
    """
    Evaluates password strength heuristically.
    
    Returns:
        (strength_label, entropy_bits, feedback)
    
    Strength labels:
    - Very Weak
    - Weak
    - Fair
    - Good
    - Strong
    - Excellent
    
    This is a heuristic, not a perfect measure. Encourages:
    - Length
    - Character diversity
    - Unpredictability
    """
    length = len(password)
    
    # Character set size estimation
    has_lower = any(c.islower() for c in password)
    has_upper = any(c.isupper() for c in password)
    has_digit = any(c.isdigit() for c in password)
    has_symbol = any(not c.isalnum() for c in password)
    
    charset_size = 0
    if has_lower:
        charset_size += 26
    if has_upper:
        charset_size += 26
    if has_digit:
        charset_size += 10
    if has_symbol:
        charset_size += 32  # rough estimate
    
    # Entropy = length * log2(charset_size)
    import math
    entropy = length * math.log2(charset_size) if charset_size > 0 else 0
    
    # Strength bands
    if entropy < 28:
        strength = "Very Weak"
        feedback = "Too short or too simple. Use at least 12 characters with mixed case, digits, and symbols."
    elif entropy < 36:
        strength = "Weak"
        feedback = "Consider adding more length or character variety."
    elif entropy < 50:
        strength = "Fair"
        feedback = "Decent, but could be stronger with more length or complexity."
    elif entropy < 60:
        strength = "Good"
        feedback = "Good password. Consider adding a few more characters for extra security."
    elif entropy < 80:
        strength = "Strong"
        feedback = "Strong password. Well done!"
    else:
        strength = "Excellent"
        feedback = "Excellent password strength!"
    
    return strength, int(entropy), feedback


# ============================================================================
# LOGGING SETUP
# ============================================================================

def setup_logging(debug: bool = False) -> None:
    """
    Configures application-wide logging.
    
    Logs to both:
    - File: logs/app.log (persistent, INFO+)
    - Console: stderr (WARNING+ by default, DEBUG if debug=True)
    
    CRITICAL SECURITY RULE:
    - NEVER log plaintext passwords, decrypted secrets, or master passwords.
    - Only log metadata (service names, usernames, timestamps, actions).
    
    Args:
        debug: If True, sets console log level to DEBUG.
    """
    log_file = get_log_file_path()
    
    # Create logger
    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)  # Capture all levels, filter per handler
    
    # Clear existing handlers (avoid duplicates if called multiple times)
    logger.handlers.clear()
    
    # File handler (INFO+)
    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setLevel(logging.INFO)
    file_formatter = logging.Formatter(
        fmt='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    file_handler.setFormatter(file_formatter)
    logger.addHandler(file_handler)
    
    # Console handler (WARNING+ or DEBUG if debug=True)
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.DEBUG if debug else logging.WARNING)
    console_formatter = logging.Formatter(
        fmt='[%(levelname)s] %(message)s'
    )
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)
    
    logger.info(f"{APP_NAME} v{APP_VERSION} logging initialized.")


def sanitize_for_logging(value: str, max_length: int = 50) -> str:
    """
    Sanitizes a string for safe logging.
    
    - Truncates to max_length
    - Replaces non-printable characters with '?'
    
    Use for service names, usernames, etc. NEVER for passwords.
    """
    sanitized = ''.join(c if c.isprintable() else '?' for c in value)
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length] + "..."
    return sanitized
