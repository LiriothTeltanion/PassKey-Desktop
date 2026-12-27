"""
PassKey CLI Application
Interactive menu and command-line operations
"""

import sys
import getpass
from typing import Optional
from pathlib import Path

from core.storage import (
    add_credential, list_credentials, get_credential, update_credential,
    delete_credential, toggle_favorite, is_vault_unlocked, lock_vault,
    rotate_master_password_flow,
)
from core.models import Credentials
from core.backup import export_vault, import_vault
from core.audit import generate_audit_report
from core.generator import generate_password, generate_passphrase, passphrase_strength
from core.config import get_config, save_config
from core.database import get_database
from ui_cli.cli_colors import (
    success, failure, info, warning, bold, cyan, green, yellow,
    EMOJI_ADD, EMOJI_LIST, EMOJI_SEARCH, EMOJI_VIEW, EMOJI_EDIT, EMOJI_DELETE,
    EMOJI_FAVORITE, EMOJI_COPY, EMOJI_BACKUP, EMOJI_RESTORE, EMOJI_AUDIT,
    EMOJI_GENERATE, EMOJI_LOCK, EMOJI_EXIT, EMOJI_DIAG,
    confirm, prompt, strength_meter,
)
from ui_cli.cli_output import format_credential_list, format_credential_detail, format_json

import pyperclip
import time


def show_menu():
    """Displays the main CLI menu."""
    print("\n" + bold("=== MAIN MENU ==="))
    print(f"{EMOJI_ADD} 1.  Add credential")
    print(f"{EMOJI_LIST} 2.  List all credentials")
    print(f"{EMOJI_SEARCH} 3.  Search credentials")
    print(f"{EMOJI_VIEW} 4.  View credential")
    print(f"{EMOJI_EDIT} 5.  Edit credential (desktop app only)")
    print(f"{EMOJI_DELETE} 6.  Delete credential")
    print(f"{EMOJI_FAVORITE} 7.  Toggle favorite")
    print(f"{EMOJI_GENERATE} 8.  Generate password/passphrase")
    print(f"{EMOJI_BACKUP} 9.  Backup vault")
    print(f"{EMOJI_RESTORE} 10. Restore vault")
    print(f"{EMOJI_AUDIT} 11. Audit report")
    print(f"{EMOJI_DIAG} 12. Diagnostics")
    print(f"{EMOJI_LOCK} 13. Lock & Exit")
    print()


def cmd_add_credential():
    """Add a new credential interactively."""
    print(bold("\n--- Add Credential ---"))
    
    service_name = prompt("Service name (e.g., Gmail)")
    if not service_name:
        print(failure("Service name required."))
        return
    
    username = prompt("Username/email", default="")
    category = prompt("Category (e.g., Email, Banking)", default="Other")
    tags = prompt("Tags (comma-separated)", default="")
    notes = prompt("Notes (saved as plain text, not encrypted)", default="")
    
    # Password
    password_choice = prompt("Generate password? (yes/no)", default="no").lower()
    
    if password_choice in ['yes', 'y']:
        password = generate_password()
        print(info(f"Generated password: {password}"))
        from core.utils import validate_password_strength
        strength_label, entropy, feedback = validate_password_strength(password)
        print(strength_meter(strength_label, entropy))
        
        if not confirm("Use this password?"):
            password = getpass.getpass("Enter password manually: ")
    else:
        password = getpass.getpass("Password: ")
    
    favorite = confirm("Mark as favorite?", default=False)
    
    success_add, msg, cred_id = add_credential(
        service_name=service_name,
        username=username,
        plaintext_password=password,
        category=category,
        notes=notes,
        tags=tags,
        favorite=favorite,
    )
    
    if success_add:
        print(success(f"{msg} (ID: {cred_id})"))
    else:
        print(failure(msg))


def cmd_list_credentials():
    """List all credentials."""
    print(bold("\n--- All Credentials ---"))
    credentials = list_credentials()
    print(format_credential_list(credentials))


def cmd_search_credentials():
    """Search credentials."""
    print(bold("\n--- Search Credentials ---"))
    query = prompt("Search query (service/username/notes)")
    credentials = list_credentials(search_query=query)
    print(format_credential_list(credentials))


def cmd_view_credential():
    """View credential detail."""
    print(bold("\n--- View Credential ---"))
    cred_id_str = prompt("Credential ID")
    
    try:
        cred_id = int(cred_id_str)
    except ValueError:
        print(failure("Invalid ID."))
        return
    
    success_get, msg, credential = get_credential(cred_id, decrypt=False)
    if not success_get or credential is None:
        print(failure(msg))
        return
    
    print(format_credential_detail(credential, show_password=False))
    
    if confirm("\nReveal password?"):
        success_decrypt, msg_decrypt, cred_decrypted = get_credential(cred_id, decrypt=True)
        if success_decrypt and cred_decrypted:
            password = cred_decrypted.get('password', '')
            print(yellow(f"\nPassword: {password}"))
            
            if confirm("Copy to clipboard?"):
                pyperclip.copy(password)
                print(success("Copied to clipboard."))
                print(info("The CLI does not clear the clipboard. Copy something else when done."))
        else:
            print(failure(msg_decrypt))


def cmd_delete_credential():
    """Delete a credential."""
    print(bold("\n--- Delete Credential ---"))
    cred_id_str = prompt("Credential ID")
    
    try:
        cred_id = int(cred_id_str)
    except ValueError:
        print(failure("Invalid ID."))
        return
    
    if not confirm(f"Delete credential {cred_id}? This cannot be undone!", default=False):
        print(info("Cancelled."))
        return
    
    success_del, msg = delete_credential(cred_id)
    if success_del:
        print(success(msg))
    else:
        print(failure(msg))


def cmd_generate_password():
    """Generate a strong password or passphrase."""
    print(bold("\n--- Generate Password ---"))
    print("1. Random password")
    print("2. Passphrase (diceware)")
    choice = prompt("Choice (1/2)", default="1")
    
    if choice == "1":
        length = int(prompt("Length (12-128)", default="20"))
        password = generate_password(length=length)
        print(green(f"\nGenerated password: {password}"))
        
        from core.utils import validate_password_strength
        strength_label, entropy, feedback = validate_password_strength(password)
        print(strength_meter(strength_label, entropy))
        
        if confirm("Copy to clipboard?"):
            pyperclip.copy(password)
            print(success("Copied!"))
    
    elif choice == "2":
        word_count = int(prompt("Word count (4-10)", default="8"))
        passphrase, error = generate_passphrase(word_count=word_count)
        
        if error:
            print(failure(error))
        else:
            print(green(f"\nGenerated passphrase: {passphrase}"))
            
            strength_label, entropy, feedback = passphrase_strength(word_count)
            print(strength_meter(strength_label, entropy))
            
            if confirm("Copy to clipboard?"):
                pyperclip.copy(passphrase)
                print(success("Copied!"))


def cmd_backup_vault():
    """Backup the vault."""
    print(bold("\n--- Backup Vault ---"))
    output_path = Path(prompt("Backup file path", default="data/vault_backup.bin"))
    master_password = getpass.getpass("Master password to encrypt backup: ")
    
    success_backup, msg = export_vault(output_path, master_password)
    if success_backup:
        print(success(msg))
    else:
        print(failure(msg))


def cmd_restore_vault():
    """Restore the vault from backup."""
    print(bold("\n--- Restore Vault ---"))
    input_path = Path(prompt("Backup file path"))
    
    if not input_path.exists():
        print(failure(f"File not found: {input_path}"))
        return
    
    mode = prompt("Mode (merge/overwrite)", default="merge")
    
    if mode == "overwrite":
        print(warning("OVERWRITE mode will DELETE all current credentials!"))
        if not confirm("Are you absolutely sure?", default=False):
            print(info("Cancelled."))
            return
    
    master_password = getpass.getpass("Master password to decrypt backup: ")
    
    success_restore, msg, summary = import_vault(input_path, master_password, mode=mode)
    if success_restore:
        print(success(msg))
        if summary:
            print(format_json(summary))
    else:
        print(failure(msg))


def cmd_audit_report():
    """Display audit report."""
    print(bold("\n--- Audit Report ---"))
    report = generate_audit_report()
    print(format_json(report))


def cmd_diagnostics():
    """Display system diagnostics."""
    print(bold("\n--- Diagnostics ---"))
    db = get_database()
    stats = db.get_database_stats()
    
    from core.utils import get_db_path, get_log_file_path, get_wordlist_path
    
    diag = {
        "database_path": str(get_db_path()),
        "database_stats": stats,
        "log_path": str(get_log_file_path()),
        "wordlist_exists": get_wordlist_path().exists(),
        "vault_unlocked": is_vault_unlocked(),
    }
    
    print(format_json(diag))


def run_cli_app():
    """Main CLI app loop."""
    while True:
        show_menu()
        choice = input(bold("Select option: ")).strip()
        
        if choice == "1":
            cmd_add_credential()
        elif choice == "2":
            cmd_list_credentials()
        elif choice == "3":
            cmd_search_credentials()
        elif choice == "4":
            cmd_view_credential()
        elif choice == "5":
            print(info("The CLI cannot edit yet. Use the desktop app, or delete and add again."))
        elif choice == "6":
            cmd_delete_credential()
        elif choice == "7":
            cred_id = int(prompt("Credential ID"))
            success_fav, msg = toggle_favorite(cred_id)
            print(success(msg) if success_fav else failure(msg))
        elif choice == "8":
            cmd_generate_password()
        elif choice == "9":
            cmd_backup_vault()
        elif choice == "10":
            cmd_restore_vault()
        elif choice == "11":
            cmd_audit_report()
        elif choice == "12":
            cmd_diagnostics()
        elif choice == "13":
            if confirm("Lock and exit?"):
                break
        else:
            print(failure("Invalid choice."))
