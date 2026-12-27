# Changelog

## 2.1.0 · 2026-12-27

### Added
- Selection actions for one or more favorites and a direct Diagnostics button. The footer displays read-only mode while keeping the clipboard and auto-lock countdowns available.
- Vault health in the desktop app (`Ctrl+H`): a score, weak and reused counts, and what to change first. Press Enter to edit the selected entry.

### Fixed
- Setup now counts the characters still needed before showing a strength estimate. A short password could receive a positive rating even though vault creation would reject it. Existing users can still try to unlock a vault regardless of the input length.
- The health score could never pass 50 out of 100, so strong and unique passwords were still rated Fair. It now reaches 100, and the number of saved entries no longer counts. The factor names in the CLI report changed.

## 2.0.0 · 2026-12-27

### Security
- **The vault no longer stores its own key.** Up to 1.1, the value saved to check the master password was the encryption key itself, so a copy of `vault.db` was enough to read every password. The vault now stores a one-way HMAC value. Older vaults are upgraded with a fresh salt the first time they are unlocked. Older copies of the file remain exposed.
- `cryptography` moves from `<43` to `>=50,<52`, which covers the advisories published for the previous range.
- Changing the master password is all or nothing. Before, a write error could leave entries encrypted under two different keys.
- Deleted data is overwritten in the database file, which is compacted after a key change.

### Fixed
- Creating a backup failed as soon as the vault had one entry. Backups now export and restore correctly, also into a vault with a different master password, and a failed restore changes nothing.
- The passphrase generator rated length instead of randomness. It now reports the real number of choices.
- The CLI promised to clear the clipboard and did not. It now says so.

### Desktop app
- New layered glass interface with dark, light and high-contrast themes, sharp at 125 % and 150 % scaling.
- Side panel with the selected entry. The password is decrypted only when you show or copy it.
- Visible countdowns for the clipboard and the auto-lock.
- Stand-alone generator, inline form errors, empty states with a next step and a list of keyboard shortcuts.
- A plain-text warning next to every notes field.

## 1.1.0 · 2026-12-21

- Setup dialog sized to its content, combined filters, sort indicators and row states.
- Rows, searches and dialogs are cleared on lock. One timer owns the clipboard expiry.
