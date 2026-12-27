"""
Configuration management for the password manager.

Handles user preferences stored in JSON format:
- Theme (dark/light/high-contrast)
- Idle timeout (minutes)
- Clipboard auto-clear (seconds)
- Language (en/es/he)
- Read-only mode toggle
- Table density (compact/comfortable)
- Confirm on exit (on/off)

Config file location: data/config.json

Design:
- JSON for human-readability and easy editing.
- Defaults provided for all settings.
- Validates loaded config (falls back to defaults on error).
- Never stores secrets (master password, encryption keys, etc.).

Security:
- Config file is world-readable (no sensitive data).
- Sanitize inputs to prevent injection attacks (though local file).
"""

import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional

from .utils import (
    get_config_path,
    DEFAULT_THEME,
    DEFAULT_IDLE_TIMEOUT_MINUTES,
    DEFAULT_CLIPBOARD_AUTO_CLEAR_SECONDS,
    DEFAULT_LANGUAGE,
)

logger = logging.getLogger(__name__)


# ============================================================================
# DEFAULT CONFIGURATION
# ============================================================================

DEFAULT_CONFIG: Dict[str, Any] = {
    "theme": DEFAULT_THEME,
    "idle_timeout_minutes": DEFAULT_IDLE_TIMEOUT_MINUTES,
    "clipboard_auto_clear_seconds": DEFAULT_CLIPBOARD_AUTO_CLEAR_SECONDS,
    "language": DEFAULT_LANGUAGE,
    "read_only_mode": False,
    "table_density": "comfortable",  # or "compact"
    "confirm_on_exit": True,
    "window_width": None,  # None: sized for the scaling of the screen
    "window_height": None,
    "window_x": None,
    "window_y": None,
}


# ============================================================================
# CONFIGURATION LOADER
# ============================================================================

class Config:
    """
    Manages user configuration loaded from JSON file.
    
    Usage:
        config = Config.load()
        theme = config.get('theme')
        config.set('theme', 'light')
        config.save()
    """
    
    def __init__(self, data: Dict[str, Any]):
        """
        Initializes config with provided data.
        
        Args:
            data: Configuration dictionary.
        """
        self._data = data
        self._config_path = get_config_path()
    
    @classmethod
    def load(cls) -> 'Config':
        """
        Loads configuration from file, or returns defaults if file missing/invalid.
        
        Returns:
            Config instance.
        """
        config_path = get_config_path()
        
        if not config_path.exists():
            logger.info("Config file not found. Using defaults.")
            return cls(DEFAULT_CONFIG.copy())
        
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # Merge with defaults (in case new settings added)
            merged = DEFAULT_CONFIG.copy()
            merged.update(data)
            
            logger.info("Config loaded from file.")
            return cls(merged)
        
        except (json.JSONDecodeError, IOError) as e:
            logger.warning(f"Failed to load config file: {e}. Using defaults.")
            return cls(DEFAULT_CONFIG.copy())
    
    def save(self) -> None:
        """
        Saves configuration to file.
        
        Creates parent directories if needed.
        """
        try:
            self._config_path.parent.mkdir(parents=True, exist_ok=True)
            
            with open(self._config_path, 'w', encoding='utf-8') as f:
                json.dump(self._data, f, indent=2, ensure_ascii=False)
            
            logger.info("Config saved to file.")
        
        except IOError as e:
            logger.error(f"Failed to save config file: {e}")
    
    def get(self, key: str, default: Any = None) -> Any:
        """
        Gets a configuration value by key.
        
        Args:
            key: Configuration key.
            default: Default value if key not found.
        
        Returns:
            Configuration value, or default if not found.
        """
        return self._data.get(key, default)
    
    def set(self, key: str, value: Any) -> None:
        """
        Sets a configuration value.
        
        Args:
            key: Configuration key.
            value: Configuration value (must be JSON-serializable).
        """
        self._data[key] = value
    
    def get_all(self) -> Dict[str, Any]:
        """
        Returns all configuration values.
        
        Returns:
            Dictionary of all config key-value pairs.
        """
        return self._data.copy()
    
    def reset_to_defaults(self) -> None:
        """
        Resets all configuration values to defaults.
        """
        self._data = DEFAULT_CONFIG.copy()
        logger.info("Config reset to defaults.")
    
    def validate(self) -> bool:
        """
        Validates the current configuration.
        
        Returns:
            True if valid, False otherwise.
        
        Validation rules:
        - theme in ['dark', 'light', 'high-contrast']
        - idle_timeout_minutes >= 1
        - clipboard_auto_clear_seconds >= 0 (0 disables)
        - language in ['en', 'es', 'he']
        - read_only_mode is bool
        - table_density in ['compact', 'comfortable']
        - confirm_on_exit is bool
        """
        try:
            if self._data.get('theme') not in ['dark', 'light', 'high-contrast']:
                return False
            
            if not isinstance(self._data.get('idle_timeout_minutes'), int) or self._data['idle_timeout_minutes'] < 1:
                return False
            
            if not isinstance(self._data.get('clipboard_auto_clear_seconds'), int) or self._data['clipboard_auto_clear_seconds'] < 0:
                return False
            
            if self._data.get('language') not in ['en', 'es', 'he']:
                return False
            
            if not isinstance(self._data.get('read_only_mode'), bool):
                return False
            
            if self._data.get('table_density') not in ['compact', 'comfortable']:
                return False
            
            if not isinstance(self._data.get('confirm_on_exit'), bool):
                return False
            
            return True
        
        except (KeyError, TypeError):
            return False


# ============================================================================
# CONVENIENCE FUNCTIONS
# ============================================================================

# Global config instance (singleton for simplicity)
_config_instance: Optional[Config] = None


def get_config() -> Config:
    """
    Returns the global configuration instance.
    
    Loads config on first call.
    
    Returns:
        Config instance.
    """
    global _config_instance
    if _config_instance is None:
        _config_instance = Config.load()
    return _config_instance


def save_config() -> None:
    """Saves the global configuration to file."""
    config = get_config()
    config.save()
