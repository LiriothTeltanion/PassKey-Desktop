# Troubleshooting

**`python` is not recognized.** Install Python 3.11 or newer from [python.org](https://www.python.org/downloads/) with "Add Python to PATH" selected, then open a new terminal.

**The launcher cannot create `.venv`.** Check that you can write to the folder. Without a virtual environment, this also works:

```powershell
python -m pip install --user -r requirements.txt
python main_gui.py
```

**`cryptography` tries to compile from source.** There is no prebuilt package for your Python version or architecture. Use a current 64-bit Python from python.org and run `python -m pip install --upgrade pip` first.

**`No module named 'core'`.** Run the commands from the project folder, the one that contains `main_gui.py`.

**`database is locked`.** Another PassKey window, or a sync client, is using `data/vault.db`. Close it. Keep the live vault out of synchronized folders and synchronize an encrypted backup instead.

**The master password is rejected.** Check Caps Lock and the keyboard layout. After repeated failures the app waits up to 8 seconds. There is no recovery: without the password, the only way back is a backup whose password you know.

**An older PassKey rejects the password after the vault was opened with 2.0.** That is expected. Version 2.0 upgrades the vault once, and version 1.1 cannot read the new format. See [SECURITY.md](SECURITY.md#vaults-from-version-11-or-older).

**The CLI shows strange symbols.** Use Windows Terminal, run `chcp 65001`, or start it with `python main_cli.py --no-color`.

**The CLI cannot copy on Linux.** `pyperclip` needs `xclip` or `wl-clipboard`.
