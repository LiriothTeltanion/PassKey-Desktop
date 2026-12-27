"""
Color and emoji helpers for CLI using colorama.

Provides:
- Color wrapping functions (red, green, yellow, blue, cyan, magenta)
- Emoji constants for consistent UI
- Progress indicators
- Color-enabled/disabled mode

Dependencies:
- colorama (for cross-platform ANSI color support on Windows)
"""

import sys
from typing import Optional

try:
    from colorama import Fore, Back, Style, init as colorama_init
    COLORAMA_AVAILABLE = True
except ImportError:
    COLORAMA_AVAILABLE = False
    # Fallback: no colors
    class _DummyFore:
        RED = GREEN = YELLOW = BLUE = CYAN = MAGENTA = WHITE = RESET = ''
    class _DummyStyle:
        BRIGHT = DIM = NORMAL = RESET_ALL = ''
    Fore = _DummyFore()
    Style = _DummyStyle()
    def colorama_init(): pass

# Initialize colorama (no-op if not available)
if COLORAMA_AVAILABLE:
    colorama_init()

# ============================================================================
# COLOR CONTROL
# ============================================================================

_colors_enabled = True


def enable_colors(enabled: bool = True) -> None:
    """
    Enables or disables color output.
    
    Args:
        enabled: If True, enable colors. If False, disable.
    
    Useful for:
    - --no-color flag
    - Piping output to files
    - CI/CD environments
    """
    global _colors_enabled
    _colors_enabled = enabled and COLORAMA_AVAILABLE


def colors_enabled() -> bool:
    """Returns True if colors are enabled."""
    return _colors_enabled


# ============================================================================
# COLOR WRAPPERS
# ============================================================================

def red(text: str) -> str:
    """Wraps text in red color (if colors enabled)."""
    return f"{Fore.RED}{text}{Style.RESET_ALL}" if _colors_enabled else text


def green(text: str) -> str:
    """Wraps text in green color (if colors enabled)."""
    return f"{Fore.GREEN}{text}{Style.RESET_ALL}" if _colors_enabled else text


def yellow(text: str) -> str:
    """Wraps text in yellow color (if colors enabled)."""
    return f"{Fore.YELLOW}{text}{Style.RESET_ALL}" if _colors_enabled else text


def blue(text: str) -> str:
    """Wraps text in blue color (if colors enabled)."""
    return f"{Fore.BLUE}{text}{Style.RESET_ALL}" if _colors_enabled else text


def cyan(text: str) -> str:
    """Wraps text in cyan color (if colors enabled)."""
    return f"{Fore.CYAN}{text}{Style.RESET_ALL}" if _colors_enabled else text


def magenta(text: str) -> str:
    """Wraps text in magenta color (if colors enabled)."""
    return f"{Fore.MAGENTA}{text}{Style.RESET_ALL}" if _colors_enabled else text


def bold(text: str) -> str:
    """Wraps text in bold/bright style (if colors enabled)."""
    return f"{Style.BRIGHT}{text}{Style.RESET_ALL}" if _colors_enabled else text


def dim(text: str) -> str:
    """Wraps text in dim style (if colors enabled)."""
    return f"{Style.DIM}{text}{Style.RESET_ALL}" if _colors_enabled else text


# ============================================================================
# EMOJI CONSTANTS
# ============================================================================

# Success/failure
EMOJI_SUCCESS = "✅"
EMOJI_FAILURE = "❌"
EMOJI_WARNING = "⚠️ "
EMOJI_INFO = "ℹ️ "

# Actions
EMOJI_ADD = "➕"
EMOJI_DELETE = "🗑️ "
EMOJI_EDIT = "✏️ "
EMOJI_SEARCH = "🔍"
EMOJI_LIST = "📜"
EMOJI_VIEW = "👁️ "
EMOJI_COPY = "📋"
EMOJI_LOCK = "🔒"
EMOJI_UNLOCK = "🔓"
EMOJI_FAVORITE = "⭐"
EMOJI_TAG = "🏷️ "
EMOJI_CATEGORY = "🗂️ "

# Security
EMOJI_KEY = "🔐"
EMOJI_SHIELD = "🛡️ "
EMOJI_AUDIT = "📊"
EMOJI_BACKUP = "💾"
EMOJI_RESTORE = "🔁"
EMOJI_DIAG = "🧪"
EMOJI_GENERATE = "🎲"

# Misc
EMOJI_SETTINGS = "⚙️ "
EMOJI_EXIT = "🚪"
EMOJI_HELP = "❓"


# ============================================================================
# STATUS MESSAGES
# ============================================================================

def success(message: str) -> str:
    """Formats a success message (green + checkmark)."""
    return green(f"{EMOJI_SUCCESS} {message}")


def failure(message: str) -> str:
    """Formats a failure message (red + X)."""
    return red(f"{EMOJI_FAILURE} {message}")


def warning(message: str) -> str:
    """Formats a warning message (yellow + warning sign)."""
    return yellow(f"{EMOJI_WARNING}{message}")


def info(message: str) -> str:
    """Formats an info message (cyan + info sign)."""
    return cyan(f"{EMOJI_INFO}{message}")


# ============================================================================
# PROGRESS INDICATORS
# ============================================================================

def spinner_frames() -> list:
    """
    Returns a list of spinner frames for progress indication.
    
    Returns:
        List of spinner characters.
    
    Usage:
        import time
        for frame in spinner_frames():
            print(f"\\rProcessing {frame}", end='', flush=True)
            time.sleep(0.1)
    """
    return ['⠋', '⠙', '⠹', '⠸', '⠼', '⠴', '⠦', '⠧', '⠇', '⠏']


def progress_bar(current: int, total: int, width: int = 40) -> str:
    """
    Generates a text-based progress bar.
    
    Args:
        current: Current progress (0 to total).
        total: Total units.
        width: Width of progress bar in characters.
    
    Returns:
        Progress bar string (e.g., "[=========>          ] 45%").
    
    Usage:
        print(progress_bar(45, 100))
    """
    if total == 0:
        return f"[{'=' * width}] 100%"
    
    percent = current / total
    filled = int(width * percent)
    bar = '=' * filled + '>' + ' ' * (width - filled - 1)
    percent_str = f"{int(percent * 100)}%"
    
    return f"[{bar}] {percent_str}"


def strength_meter(strength_label: str, entropy: int) -> str:
    """
    Generates a visual strength meter for passwords.
    
    Args:
        strength_label: Strength label (e.g., "Weak", "Strong").
        entropy: Entropy in bits.
    
    Returns:
        Colored strength meter string.
    
    Example:
        strength_meter("Strong", 65) → "🔐 Strong [████████░░] 65 bits"
    """
    # Strength to color mapping
    strength_colors = {
        "Very Weak": red,
        "Weak": red,
        "Fair": yellow,
        "Good": cyan,
        "Strong": green,
        "Excellent": green,
    }
    
    color_fn = strength_colors.get(strength_label, cyan)
    
    # Visual meter (10 blocks)
    blocks_filled = min(int(entropy / 10), 10)
    meter = '█' * blocks_filled + '░' * (10 - blocks_filled)
    
    return color_fn(f"{EMOJI_KEY} {strength_label} [{meter}] {entropy} bits")


# ============================================================================
# INPUT HELPERS
# ============================================================================

def prompt(message: str, default: Optional[str] = None) -> str:
    """
    Prompts the user for input with optional default.
    
    Args:
        message: Prompt message.
        default: Default value (shown in brackets).
    
    Returns:
        User input (or default if empty).
    """
    if default:
        full_message = f"{message} [{default}]: "
    else:
        full_message = f"{message}: "
    
    user_input = input(full_message).strip()
    return user_input if user_input else (default or '')


def confirm(message: str, default: bool = False) -> bool:
    """
    Prompts the user for yes/no confirmation.
    
    Args:
        message: Confirmation message.
        default: Default value if user presses Enter.
    
    Returns:
        True if confirmed, False otherwise.
    """
    choices = "Y/n" if default else "y/N"
    full_message = f"{message} ({choices}): "
    
    user_input = input(full_message).strip().lower()
    
    if not user_input:
        return default
    
    return user_input in ['y', 'yes']
