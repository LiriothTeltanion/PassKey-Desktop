# Security

PassKey is a learning project. It has had **no external security audit**. Read the limits below before you trust it with real passwords.

## What is encrypted

| Data | In `data/vault.db` | In a backup file |
| --- | --- | --- |
| Passwords | Encrypted | Encrypted |
| **Notes** | **Plain text** | Encrypted |
| Service names, usernames, categories, tags, dates | Plain text | Encrypted |

**Notes are saved as plain text.** Anyone who can read the vault file can read them without the master password. Do not keep passwords, PINs or recovery codes in notes. The app repeats this next to the notes field.

The log file `logs/app.log` contains service names and never contains passwords.

## How it works

1. **Key.** PBKDF2-HMAC-SHA256 turns the master password and a random 32-byte salt into a 32-byte key with 600,000 iterations.
2. **Encryption.** Each password is encrypted separately with Fernet from the `cryptography` package: AES-128-CBC with a random IV, authenticated with HMAC-SHA256. A changed value fails to decrypt.
3. **Checking the master password.** The vault stores the HMAC-SHA256 of a fixed label under the key. It is compared in constant time and does not reveal the key.
4. **Changing the master password.** The core function creates a new salt and key and re-encrypts every password in one database transaction. No screen offers it yet.
5. **Backups.** The whole export is encrypted with a key derived from the master password and its own salt. A restore re-encrypts the passwords for the current vault in one transaction.

The code is in [`core/crypto.py`](core/crypto.py), [`core/security.py`](core/security.py), [`core/storage.py`](core/storage.py) and [`core/backup.py`](core/backup.py).

## Vaults from version 1.1 or older

Up to 1.1, the stored check value was the encryption key itself. Whoever had a copy of the vault file could decrypt its passwords **without the master password**.

Version 2.0 replaces that key the first time the vault is unlocked. It cannot repair copies made earlier. If you used an older version:

- delete old copies of `vault.db`, including those in synchronized folders and their version history;
- change the passwords that were in a copy someone else could read.

The upgrade is one way: version 1.1 cannot open an upgraded vault.

## Clipboard expiry

The desktop app clears a copied value after 30 seconds by default, and when it closes. On Windows it first checks that the clipboard still holds its own copy, so it does not erase something you copied later. This is best effort: Windows clipboard history, cloud clipboard and other programs can keep a copy. The CLI does not clear the clipboard.

## What it does not protect against

- Malware, keyloggers or someone using your unlocked session.
- Guessing a weak master password offline. PBKDF2 slows this down, but it is not memory-hard like Argon2.
- Secrets left in memory. Python cannot reliably wipe them.
- Changes to the unencrypted fields, or replacing the vault with an older copy.
- Repeated guesses in the app after a restart. The growing delay between attempts is kept in memory only.

Full-disk encryption such as BitLocker is a good complement, because it also covers the plain-text fields.

## Generated passwords

Random values come from Python's `secrets` module. Passphrases use a sample list of 138 words, about 7.1 bits per word, compared with 12.9 bits for a standard 7,776-word list. Eight words give about 56 bits. Prefer a random password for anything important.

## Reporting a problem

Please use **Security > Report a vulnerability** in the GitHub repository, if it is available, or open an issue without sensitive details.
