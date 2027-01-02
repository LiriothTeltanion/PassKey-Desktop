<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="./assets/readme/passkey-identity.svg">
    <img src="./assets/readme/passkey-identity-animated.svg" width="100%" alt="PassKey: a glass vault dial around a padlock, with Fernet, PBKDF2, encrypted backups, auto-lock and no network calls">
  </picture>
</p>

# PassKey

An offline password manager for the desktop, written in Python with Tkinter, SQLite and the `cryptography` package. It has a graphical app and a command line, and it makes no network calls.

[![License](https://img.shields.io/github/license/LiriothTeltanion/PassKey-Desktop?color=0b6b58)](LICENSE.txt)
[![Repository size](https://img.shields.io/github/repo-size/LiriothTeltanion/PassKey-Desktop?color=0b6b58)](https://github.com/LiriothTeltanion/PassKey-Desktop)
[![Last commit](https://img.shields.io/github/last-commit/LiriothTeltanion/PassKey-Desktop?color=0b6b58)](https://github.com/LiriothTeltanion/PassKey-Desktop/commits/main)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-0b6b58)](https://www.python.org/downloads/)

[![Ten fictional services in the desktop list, one selected, with a matching icon and a masked value in the inspector](docs/screenshots/jade/workspace.png)](docs/screenshots/jade/workspace.png)

Service icons are drawn locally from the category or service name. The same mark follows the selection into the inspector. Search, keyboard actions and the text labels remain available with every theme.

[<img src="docs/screenshots/jade/unlock.png" width="45%" alt="The dial and locked state on the unlock screen">](docs/screenshots/jade/unlock.png) [<img src="docs/screenshots/jade/locked.png" width="53%" alt="The locked workspace hides the list and details">](docs/screenshots/jade/locked.png)

[Light theme](docs/screenshots/jade/light.png) · [High contrast](docs/screenshots/jade/high-contrast.png)

*Windows source preview using an in-memory demonstration with fictional accounts. The downloadable release may look different.*

**Earlier walkthrough of search, copy and lock**

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="./docs/demo-poster.png">
    <img src="./docs/demo.gif" width="100%" alt="PassKey in use: unlock the vault, search for an entry, copy its password while a countdown runs, then generate a password and a passphrase">
  </picture>
</p>

> [!IMPORTANT]
> This is a learning project without an external security audit. Notes, service names and usernames are **not encrypted** in the vault file. Read [SECURITY.md](SECURITY.md) before using it with real passwords.

## At a glance

| | |
| --- | --- |
| **What it is** | A local password vault with a desktop app and a CLI |
| **Built with** | Python 3.11+, Tkinter/ttk, SQLite, `cryptography` |
| **Encryption** | Fernet (AES-128-CBC with HMAC-SHA256), key from PBKDF2-HMAC-SHA256 with 600,000 iterations |
| **Tests** | 90, with the standard `unittest` runner |
| **Tested on** | Windows with Python 3.12.15 for this update, Windows 11 with Python 3.14 for the preceding build |
| **Version** | 2.1.0, see the [changelog](CHANGELOG.md) |
| **License** | MIT |

## The desktop app

<picture><source media="(prefers-reduced-motion: reduce)" srcset="./assets/readme/sections/vault-still.svg" /><img src="./assets/readme/sections/vault.svg" width="100%" alt="A locked archive with a search field and separate fictional entries; a selected entry remains masked." /></picture>

The earlier release screenshots below document the same workflows before the visual update.

![PassKey desktop with eight fictional entries, a masked detail panel, selection actions and the auto-lock clock](docs/screenshots/workspace-actions.png)

Select one or more entries and choose **Toggle favorite**. Each selected entry switches its own star on or off. **Show all** clears the filters and keeps the sort order. **Diagnostics** opens from the same action row.

| Create a vault | Browse in read-only mode |
| --- | --- |
| ![A nine-character sample needs three more characters before the setup button becomes available](docs/screenshots/setup-length.png) | ![In a narrow window the status reads Read-only and the edit, favorite and delete buttons are disabled](docs/screenshots/browse-only.png) |

Setup shows the length requirement before estimating strength. Deleting characters clears the previous rating. Unlocking still checks the supplied value against the existing vault. The release keeps [the high-contrast layout at 150% scaling](docs/screenshots/actions-contrast.png).

The views above were captured from native Windows widgets with fictional metadata and a fixed countdown for illustration.

### Unlock, edit and review

| Unlock | Add an entry |
| --- | --- |
| ![Unlock window with a glass vault dial and a rejected master password explained next to the field](docs/screenshots/unlock.png) | ![Form with a password generator, strength meter and a warning that notes are saved as plain text](docs/screenshots/add.png) |

![Vault health window: a score of 84, one weak and two reused passwords, and the list of what to change first](docs/screenshots/health.png)

- **Find it fast.** Search by text, category, tag or favorites, and sort by any column.
- **Passwords stay hidden.** The app decrypts one when you show it, copy it or open its edit form. The health check reads them all, only when you open it.
- **You can see what is about to happen.** Countdowns show when the clipboard will be cleared and when the vault will lock.
- **Generator with an honest meter.** A passphrase is rated by its number of random choices, not by its length.
- **Vault health.** `Ctrl+H` scores strength and reuse on your computer and lists what to change first.
- **Encrypted backups.** Export the vault to one file, then merge or replace it later.
- **Made for the keyboard.** Every action has a key or a focusable control. Press `F1` for the list.
- **Readable.** Dark, light and high-contrast themes, checked for text contrast, with layouts for 125-150 % scaling and small windows.

The glass look is plain Tkinter. The cards, glows and rounded controls are drawn with layered colors in [`ui_gui/glass.py`](ui_gui/glass.py), and text always sits on an opaque color.

<details>
<summary>Before and after the redesign, and the light theme</summary>

**Version 1.1**

![Earlier interface: a toolbar, a table and a native menu bar](docs/screenshots/vault-1.1.png)

**Version 2.0**

![Earlier interface with glass cards with the list, the selected entry and a status bar](docs/screenshots/vault.png)

**Light theme**

![The same vault in the light theme](docs/screenshots/vault-light.png)

All screenshots show made-up entries.

</details>

## How the encryption works

<picture><source media="(prefers-reduced-motion: reduce)" srcset="./assets/readme/sections/encryption-still.svg" /><img src="./assets/readme/sections/encryption.svg" width="100%" alt="A password token and a random salt feed a key; the key connects to an encrypted vault." /></picture>

```mermaid
flowchart LR
    M[Master password] --> K[PBKDF2-HMAC-SHA256<br/>600,000 iterations]
    S[Random salt, 32 bytes] --> K
    K --> E[Key, in memory only]
    E --> F[Fernet: each password<br/>encrypted separately]
    E --> V[One-way HMAC value]
    F --> D[(vault.db)]
    V --> D
    S --> D
    N[Names, usernames, tags, notes] -- plain text --> D
```

- The key exists only in memory while the vault is unlocked. The file holds a one-way value that confirms the master password without revealing the key.
- Fernet authenticates what it encrypts, so a changed password entry fails to decrypt instead of returning wrong data.
- Changing the key or restoring a backup is one database transaction: it completes or nothing changes.
- Vaults from version 1.1 or older are upgraded when first unlocked. They stored their own key, so [read this note](SECURITY.md#vaults-from-version-11-or-older) if you used one.

## Run it

You need Python 3.11 or newer with Tkinter, which the python.org installer includes.

**On Windows:** download `PassKey-2.1.0-windows.zip` from the [latest release](https://github.com/LiriothTeltanion/PassKey-Desktop/releases/latest), extract it and open `run_gui.bat`. The first start needs an internet connection once, to install three Python packages.

**From source:**

```powershell
git clone https://github.com/LiriothTeltanion/PassKey-Desktop.git
cd PassKey-Desktop
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python main_gui.py
```

Use `main_cli.py` for the command line. On Windows, `run_gui.bat` and `run_cli.bat` do the same steps for you.

The first start asks you to create a master password of at least 12 characters. **It cannot be recovered.** The vault is saved in `data/`, which Git ignores.

## Run the tests

<picture><source media="(prefers-reduced-motion: reduce)" srcset="./assets/readme/sections/verification-still.svg" /><img src="./assets/readme/sections/verification.svg" width="100%" alt="A fictional vault surrounded by automated checks of locking, interrupted writes and backup recovery." /></picture>

```powershell
.venv\Scripts\python -m unittest discover -s tests
```

The tests use temporary vaults and a simulated clipboard. They cover encryption, wrong passwords, interrupted key changes, backups, the upgrade of older vaults, locking, keyboard access, scaling and contrast.

## Project structure

```text
core/      encryption, session, database, backups and generator
ui_gui/    desktop app: glass.py draws surfaces, desktop.py styles controls
ui_cli/    command line
tests/     unittest suite
```

## Known limits

- Notes, service names, usernames, categories and tags are plain text in `vault.db`. Backup files encrypt everything.
- Python cannot reliably erase secrets from memory.
- Clipboard clearing is best effort. Windows clipboard history can keep a copy, and the CLI does not clear the clipboard.
- The passphrase list is a sample of 138 words, so passphrases need more words than usual.
- The CLI cannot edit entries, and neither interface can change the master password yet.
- Tested on Windows only. There is no installer, browser extension or synchronization.

## What I learned

- Good primitives are not enough. This app used PBKDF2 and Fernet correctly and still saved its own key in the file until I tested what a stolen vault reveals.
- A write that touches many rows needs one transaction, and a test that makes it fail halfway.
- An interface builds trust by saying what it does: what is encrypted, when the clipboard clears and when the vault locks.

## License

[MIT](LICENSE.txt)

Built with AI-assisted tooling; I reviewed, tested and can explain every change.

---

<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/LiriothTeltanion/LiriothTeltanion/bf431e9359c02235126bd863726f793f1b528e57/assets/brand/kc-lt-signature-v3b-on-dark.svg">
    <img src="https://raw.githubusercontent.com/LiriothTeltanion/LiriothTeltanion/bf431e9359c02235126bd863726f793f1b528e57/assets/brand/kc-lt-signature-v3b-on-light.svg" width="160" alt="Kevin Cusnir / Lirioth Teltanion signature">
  </picture>
</div>
