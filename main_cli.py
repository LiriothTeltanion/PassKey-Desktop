"""
PassKey - Offline Password Manager
CLI Entry Point

Handles master password authentication and launches the CLI app.
"""

import sys
import getpass
import logging
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from core.utils import APP_VERSION, setup_logging
from core.storage import is_vault_initialized, initialize_vault, unlock_vault, lock_vault
from core.database import get_database
from ui_cli.cli_colors import success, failure, info, warning, EMOJI_KEY, enable_colors


def main():
    """Main entry point for CLI."""
    # Parse --no-color flag
    if '--no-color' in sys.argv:
        enable_colors(False)
        sys.argv.remove('--no-color')
    
    # Setup logging
    debug_mode = '--debug' in sys.argv
    setup_logging(debug=debug_mode)
    
    logger = logging.getLogger(__name__)
    logger.info("PassKey CLI starting...")
    
    print(f"{EMOJI_KEY} PassKey v{APP_VERSION} - Offline Password Manager")
    print("=" * 60)
    
    # Initialize database
    try:
        db = get_database()
    except Exception as e:
        print(failure(f"Database initialization failed: {e}"))
        sys.exit(1)
    
    # Check if vault is initialized
    if not is_vault_initialized():
        print(info("First time setup: Create your master password"))
        print(warning("Remember this password! It cannot be recovered if lost."))
        print()
        
        while True:
            password = getpass.getpass("Master password: ")
            confirm = getpass.getpass("Confirm master password: ")
            
            if password != confirm:
                print(failure("Passwords do not match. Try again."))
                continue
            
            success_init, msg = initialize_vault(password)
            if success_init:
                print(success(msg))
                break
            else:
                print(failure(msg))
    
    # Unlock vault
    print()
    attempts = 0
    max_attempts = 3
    
    while attempts < max_attempts:
        password = getpass.getpass("Master password to unlock: ")
        success_unlock, msg = unlock_vault(password)
        
        if success_unlock:
            print(success(msg))
            break
        else:
            attempts += 1
            remaining = max_attempts - attempts
            print(failure(f"{msg} ({remaining} attempts remaining)"))
            
            if attempts >= max_attempts:
                print(failure("Too many failed attempts. Exiting."))
                sys.exit(1)
    
    print()
    
    # Launch CLI app (import here to avoid circular dependencies)
    try:
        from ui_cli.cli_app import run_cli_app
        run_cli_app()
    except KeyboardInterrupt:
        print("\n" + info("Interrupted by user."))
    except Exception as e:
        logger.error(f"CLI app error: {e}", exc_info=True)
        print(failure(f"Error: {e}"))
        sys.exit(1)
    finally:
        lock_vault()
        print(info("Vault locked. Goodbye!"))


if __name__ == "__main__":
    main()
