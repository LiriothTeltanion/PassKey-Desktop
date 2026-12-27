"""
Password generator utilities (shared by CLI and GUI).

Provides:
- Strong password generation (customizable length, character sets)
- Passphrase generation (Diceware-style, using a short sample wordlist)
- Strength evaluation
"""

import secrets
import string
import math
from pathlib import Path
from typing import Tuple, List

from core.utils import get_wordlist_path, strength_label, MIN_PASSWORD_LENGTH, MAX_PASSWORD_LENGTH


def generate_password(
    length: int = 20,
    use_uppercase: bool = True,
    use_lowercase: bool = True,
    use_digits: bool = True,
    use_symbols: bool = True,
    exclude_ambiguous: bool = True,
) -> str:
    """
    Generates a strong random password.
    
    Args:
        length: Password length (8-128).
        use_uppercase: Include uppercase letters A-Z.
        use_lowercase: Include lowercase letters a-z.
        use_digits: Include digits 0-9.
        use_symbols: Include symbols !@#$%^&*...
        exclude_ambiguous: Exclude ambiguous chars (0OIl1).
    
    Returns:
        Generated password string.
    
    Uses secrets module (cryptographically secure RNG).
    """
    if length < MIN_PASSWORD_LENGTH:
        length = MIN_PASSWORD_LENGTH
    if length > MAX_PASSWORD_LENGTH:
        length = MAX_PASSWORD_LENGTH
    
    # Build character set
    charset = ''
    
    if use_lowercase:
        charset += string.ascii_lowercase
    if use_uppercase:
        charset += string.ascii_uppercase
    if use_digits:
        charset += string.digits
    if use_symbols:
        charset += '!@#$%^&*()-_=+[]{}|;:,.<>?/~'
    
    if exclude_ambiguous:
        ambiguous_chars = '0OIl1'
        charset = ''.join(c for c in charset if c not in ambiguous_chars)
    
    if not charset:
        charset = string.ascii_letters + string.digits  # Fallback
    
    # Generate password
    password = ''.join(secrets.choice(charset) for _ in range(length))
    
    return password


def _load_words(path: Path) -> List[str]:
    """Reads one word per line, ignoring blank lines and # comments."""
    with open(path, 'r', encoding='utf-8') as f:
        return [line.strip() for line in f if line.strip() and not line.startswith('#')]


def passphrase_strength(word_count: int) -> Tuple[str, int, str]:
    """
    Rates a generated passphrase by the choices made, not by its length.
    
    Args:
        word_count: Number of randomly chosen words.
    
    Returns:
        (strength_label, entropy_bits, feedback)
    
    Formula: entropy = words * log2(size of the wordlist)
    """
    size = len(set(_load_words(get_wordlist_path())))
    bits = int(word_count * math.log2(size))
    label = strength_label(bits)
    return label, bits, f"{word_count} random words from a list of {size}."


def generate_passphrase(
    word_count: int = 6,
    delimiter: str = '-',
    capitalize: bool = False,
) -> Tuple[str, str]:
    """
    Generates a Diceware-style passphrase using a wordlist.
    
    Args:
        word_count: Number of words (4-10).
        delimiter: Delimiter between words (e.g., '-', ' ', '').
        capitalize: Capitalize each word.
    
    Returns:
        (passphrase, error_message)
        If successful, passphrase is the generated string, error_message is empty.
        If failed, passphrase is empty, error_message explains why.
    
    Uses assets/wordlists/diceware.txt, a short sample of common words. Each word
    adds far less than the 12.9 bits of a full 7,776-word list, so show the user
    passphrase_strength() instead of a score based on length.
    """
    word_count = max(4, min(word_count, 10))  # Clamp to 4-10
    
    wordlist_path = get_wordlist_path()
    
    if not wordlist_path.exists():
        return '', f"Wordlist not found: {wordlist_path}"
    
    # Load wordlist
    try:
        words = _load_words(wordlist_path)
    except Exception as e:
        return '', f"Failed to load wordlist: {e}"
    
    if len(words) < 100:
        return '', "Wordlist too small (< 100 words)."
    
    # Select random words
    selected_words = [secrets.choice(words) for _ in range(word_count)]
    
    if capitalize:
        selected_words = [w.capitalize() for w in selected_words]
    
    passphrase = delimiter.join(selected_words)
    
    return passphrase, ''


def estimate_entropy(password: str, charset_size: int = 94) -> int:
    """
    Estimates password entropy in bits.
    
    Args:
        password: The password to evaluate.
        charset_size: Estimated character set size (default: 94 for full ASCII).
    
    Returns:
        Entropy in bits (int).
    
    Formula: entropy = length * log2(charset_size)
    """
    if not password:
        return 0
    
    entropy = len(password) * math.log2(charset_size)
    return int(entropy)
