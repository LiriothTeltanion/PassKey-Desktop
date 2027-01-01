"""
Dialog windows of the desktop app.

Provides:
- AuthDialog: Create or unlock the vault
- AddEditDialog: Add or edit a credential, with the generator
- DetailDialog: One credential, for narrow windows and the Enter key
- SettingsDialog: Application settings
- DiagnosticsDialog: Paths, database and configuration, without secrets
- BackupRestoreDialog: Encrypted backup and restore

Every dialog is modal, closes with Escape and stays inside the screen.
"""

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Any, Callable, Dict, Optional

from core.audit import get_vault_stats
from core.backup import export_vault, import_vault
from core.config import get_config
from core.database import get_database
from core.models import Credentials
from core.storage import (
    UPGRADED_MESSAGE,
    add_credential,
    get_credential,
    initialize_vault,
    is_vault_unlocked,
    unlock_vault,
    update_credential,
)
from core.utils import (
    MIN_MASTER_PASSWORD_LENGTH,
    get_db_path,
    get_log_file_path,
    get_project_root,
    validate_password_strength,
)

from . import messages as messagebox
from .desktop import VaultDial
from .details import NOTES_WARNING, CredentialView
from .generator import GeneratorPanel, StrengthMeter
from .glass import GlassDialog
from .icons import action_icon
from .styles import StyleManager


# ============================================================================
# AUTHENTICATION DIALOG
# ============================================================================

class AuthDialog(GlassDialog):
    """
    Master password dialog.
    
    Modes:
    - init: Create the vault with a new master password
    - unlock: Open the existing vault
    
    Returns:
    - result: "success" or "cancel"
    - notice: Text the main window should show after a successful unlock
    """
    
    def __init__(self, parent: tk.Misc, style_mgr: StyleManager, mode: str = "unlock",
                 reason: str = ""):
        """
        Args:
            parent: Parent window.
            style_mgr: StyleManager instance.
            mode: "init" or "unlock".
            reason: Why the vault is locked, for example after inactivity.
        """
        creating = mode == "init"
        dial = style_mgr.px(290)
        fits = dial + style_mgr.px(420) <= parent.winfo_screenwidth()
        super().__init__(parent, style_mgr, "Create vault" if creating else "Unlock",
                         dial_width=dial if fits else 0,
                         dial_mode="init" if creating else "unlock",
                         accent_top="accent" if creating else "brass")
        self.mode = mode
        self.result = "cancel"
        self.notice = ""
        self.resizable(False, False)
        px, form = style_mgr.px, self.body

        top_row = ttk.Frame(form)
        top_row.pack(fill=tk.X)
        ttk.Label(top_row, text="PASSKEY  ·  OFFLINE VAULT", style="Eyebrow.TLabel").pack(side=tk.LEFT)
        pill_style = "PillUnlocked.TLabel" if creating else "PillLocked.TLabel"
        pill_icon = action_icon(style_mgr, "key" if creating else "lock",
                                "accent" if creating else "brass", 12)
        ttk.Label(top_row, text=" NEW VAULT" if creating else " LOCKED",
                  style=pill_style, image=pill_icon, compound=tk.LEFT).pack(side=tk.RIGHT)

        heading_row = ttk.Frame(form)
        heading_row.pack(fill=tk.X, pady=(px(5), 0))
        if not fits:
            VaultDial(heading_row, style_mgr, size=40, locked=not creating).pack(
                side=tk.LEFT, padx=(0, px(10)))
        ttk.Label(heading_row, text="Create your vault" if creating else "Unlock your vault",
                  style="Display.TLabel").pack(side=tk.LEFT, anchor=tk.W)

        hint = (f"Use at least {MIN_MASTER_PASSWORD_LENGTH} characters. "
                "Keep your master password safe. It cannot be recovered."
                if creating else reason or "Enter your master password to open this local vault.")
        ttk.Label(form, text=hint, style="Hint.TLabel", wraplength=px(330), justify=tk.LEFT).pack(
            anchor=tk.W, pady=(px(3), px(10)))
        ttk.Separator(form, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, px(12)))

        self.password_var = tk.StringVar(self)
        self.password_entry = self._field("Master password", self.password_var)
        self.confirm_entry = None
        if creating:
            self.confirm_var = tk.StringVar(self)
            self.confirm_entry = self._field("Confirm password", self.confirm_var)

        self.show_password_var = tk.BooleanVar(self, False)
        ttk.Checkbutton(form, text="Show passwords" if creating else "Show password",
                        variable=self.show_password_var,
                        command=self._toggle_password_visibility).pack(anchor=tk.W)
        self.strength_meter = None
        if creating:
            self.strength_meter = StrengthMeter(form, style_mgr)
            self.strength_meter.pack(fill=tk.X, pady=(px(6), 0))

        # Reserve the line, so the window does not jump when a message appears.
        self.status_label = ttk.Label(form, style="Error.TLabel", wraplength=px(330), justify=tk.LEFT)
        self.status_label.pack(anchor=tk.W, pady=(px(8), 0))

        actions = ttk.Frame(form)
        actions.pack(fill=tk.X, pady=(px(8), 0))
        cta_icon = action_icon(style_mgr, "key" if creating else "unlock", "button_fg", 14)
        self.submit_button = ttk.Button(
            actions, text=" Create vault" if creating else " Unlock vault",
            style="Action.TButton", image=cta_icon, compound=tk.LEFT, command=self._on_ok,
        )
        self.submit_button.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.cancel_button = ttk.Button(actions, text="Quit", command=self._on_cancel)
        self.cancel_button.pack(side=tk.RIGHT, padx=(px(10), 0))
        if creating:
            self.password_var.trace_add("write", self._setup_progress)
            self._setup_progress()
        self.present(focus=self.password_entry)

    def _setup_progress(self, *args: str) -> None:
        """Explain the setup requirement without changing the generator's ratings."""
        value = self.password_var.get()
        remaining = MIN_MASTER_PASSWORD_LENGTH - len(value)
        meter = self.strength_meter
        self.submit_button.state(["disabled" if remaining > 0 else "!disabled"])
        if remaining > 0:
            # Clear the segments as well as the old advice if the user backspaces.
            meter.update_strength("")
            noun = "character" if remaining == 1 else "characters"
            meter.strength_label.configure(
                text=f"Add {remaining} more {noun}" if value else "Password length")
            meter.entropy_label.configure(text=f"{len(value)} / {MIN_MASTER_PASSWORD_LENGTH}")
        else:
            meter.update_strength(value)
        meter.strength_label.configure(foreground=self.style_mgr.get_colors()["fg"])
    
    def _field(self, label: str, variable: tk.StringVar) -> ttk.Entry:
        """Adds a masked field with its label."""
        px = self.style_mgr.px
        ttk.Label(self.body, text=label, style="Field.TLabel").pack(anchor=tk.W)
        entry = ttk.Entry(self.body, textvariable=variable, show="*", width=36, exportselection=False,
                          font=self.style_mgr.get_font("monospace"))
        entry.pack(fill=tk.X, pady=(px(4), px(7)))
        entry.bind("<Return>", lambda event: self._on_ok())
        entry.bind("<KeyRelease>", self._check_caps_lock)
        return entry
    
    def _check_caps_lock(self, event: tk.Event) -> None:
        """Warns about Caps Lock, a common cause of a rejected password."""
        warning = "Caps Lock is on."
        if event.state & 0x2:
            self._say(warning, "warning")
        elif self.status_label.cget("text") == warning:
            self._say("")
    
    def _say(self, message: str, tone: str = "error") -> None:
        """Shows feedback next to the fields instead of opening another window."""
        self.status_label.configure(text=message, foreground=self.style_mgr.get_colors()[tone])
    
    def destroy(self) -> None:
        """Release the form values when the dialog is dismissed."""
        self.password_var.set("")
        if self.confirm_entry is not None:
            self.confirm_var.set("")
        super().destroy()
    
    def _toggle_password_visibility(self) -> None:
        """Toggles password visibility."""
        show = "" if self.show_password_var.get() else "*"
        for entry in filter(None, (self.password_entry, self.confirm_entry)):
            entry.configure(show=show)
    
    def _on_ok(self) -> None:
        """Creates or unlocks the vault. Problems are explained inside the dialog."""
        password = self.password_var.get()
        if not password:
            self._say("Enter your master password.")
            return
        if self.mode == "init":
            # Enter can submit a field directly, independently of button state.
            if len(password) < MIN_MASTER_PASSWORD_LENGTH:
                self.password_entry.focus_set()
                return
            if password != self.confirm_var.get():
                self._say("The passwords do not match.")
                self.confirm_entry.focus_set()
                return
            strength, entropy, _ = validate_password_strength(password)
            if 36 <= entropy < 50 and not messagebox.askyesno(
                    "Use this password?", f"It rates {strength} ({entropy} bits). A longer one is safer.",
                    parent=self, accept="Use it"):
                return
        
        # Key derivation takes a moment by design, so say what is happening.
        self._say("Deriving the key from your password...", "fg_secondary")
        self.submit_button.state(["disabled"])
        self.update_idletasks()
        success, message = (initialize_vault if self.mode == "init" else unlock_vault)(password)
        if success and self.mode == "init":
            success, message = unlock_vault(password)
        if success:
            self.notice = message if message == UPGRADED_MESSAGE else ""
            self.result = "success"
            self.destroy()
            return
        self.submit_button.state(["!disabled"])
        self._say(message)
        if self.mode == "unlock":
            self.password_var.set("")
        self.password_entry.focus_set()
    
    def _on_cancel(self) -> None:
        """Handles the Quit button, Escape and the window close button."""
        self.result = "cancel"
        self.destroy()
    
    close = _on_cancel


# ============================================================================
# ADD/EDIT DIALOG
# ============================================================================

def _can_write(parent: tk.Widget) -> bool:
    """Check live session and configuration at the point of mutation."""
    if not is_vault_unlocked():
        messagebox.showerror("Locked", "Unlock the vault before making changes.", parent=parent)
        return False
    if get_config().get("read_only_mode", False):
        messagebox.showwarning("Read-Only Mode", "Editing is disabled in read-only mode.",
                               parent=parent)
        return False
    return True


class AddEditDialog(GlassDialog):
    """
    Add or edit a credential.
    
    The form and the generator sit side by side, or stacked on a narrow screen.
    The buttons stay visible while the content scrolls.
    
    Returns:
    - result: "saved" or "cancel"
    - saved_id: ID of the saved credential
    """
    
    def __init__(self, parent: tk.Misc, style_mgr: StyleManager,
                 credential: Optional[Dict[str, Any]] = None):
        """
        Args:
            parent: Parent window.
            style_mgr: StyleManager instance.
            credential: Existing credential dict (edit mode), or None (add mode).
        """
        title = "Edit credential" if credential else "Add credential"
        super().__init__(parent, style_mgr, title, title, accent_top="accent")
        self.credential = credential
        self.is_edit_mode = credential is not None
        self.result = "cancel"
        self.saved_id: Optional[int] = None
        px, current = style_mgr.px, credential or {}
        self.minsize(px(420), px(360))
        
        footer = ttk.Frame(self.body)
        footer.pack(side=tk.BOTTOM, fill=tk.X, pady=(px(14), 0))
        self.save_button = ttk.Button(
            footer, text=" Save", style="Action.TButton",
            image=action_icon(style_mgr, "check", "button_fg", 14),
            compound=tk.LEFT, command=self._on_save,
        )
        self.save_button.pack(side=tk.RIGHT)
        self.cancel_button = ttk.Button(footer, text="Cancel", command=self._on_cancel)
        self.cancel_button.pack(side=tk.RIGHT, padx=(0, px(8)))
        self.error_label = ttk.Label(footer, style="Error.TLabel", wraplength=px(420), justify=tk.LEFT)
        self.error_label.pack(side=tk.LEFT)
        
        content = self._scroll_area()
        columns = self.columns = ttk.Frame(content)
        columns.pack(fill=tk.BOTH, expand=True)
        form = self.form = ttk.Frame(columns)
        side = self.side = ttk.Frame(columns)
        
        self.service_var = tk.StringVar(self, current.get("service_name", ""))
        self.service_entry = self._field(form, "Service name", self.service_var)
        self.username_var = tk.StringVar(self, current.get("username", ""))
        self._field(form, "Username or email", self.username_var)
        
        self.password_var = tk.StringVar(self)
        row = ttk.Frame(form)
        row.pack(fill=tk.X, pady=(px(10), px(4)))
        ttk.Label(row, text="Password", style="Field.TLabel").pack(side=tk.LEFT)
        self.show_button = ttk.Button(
            row, text=" Show", style="Small.TButton",
            image=action_icon(style_mgr, "eye", "fg", 13), compound=tk.LEFT,
            command=self._toggle_password,
        )
        self.show_button.pack(side=tk.RIGHT)
        self.password_entry = ttk.Entry(form, textvariable=self.password_var, show="*",
                                        font=style_mgr.get_font("monospace"))
        self.password_entry.pack(fill=tk.X)
        self.strength_meter = StrengthMeter(form, style_mgr)
        self.strength_meter.pack(fill=tk.X, pady=(px(8), 0))
        self.password_var.trace_add(
            "write", lambda *args: self.strength_meter.update_strength(self.password_var.get()))
        if self.is_edit_mode:
            success, _, decrypted = get_credential(credential["id"], decrypt=True)
            if success and decrypted:
                self.password_var.set(decrypted.pop("password", ""))
        
        pair = ttk.Frame(form)
        pair.pack(fill=tk.X)
        pair.columnconfigure((0, 1), weight=1, uniform="half")
        self.category_var = tk.StringVar(self, current.get("category", "Other"))
        self.tags_var = tk.StringVar(self, current.get("tags", ""))
        for column, text in enumerate(("Category", "Tags, separated by commas")):
            ttk.Label(pair, text=text, style="Field.TLabel").grid(
                row=0, column=column, sticky=tk.W, pady=(px(10), px(4)), padx=(px(6) * column, 0))
        ttk.Combobox(pair, textvariable=self.category_var, width=12,
                     values=Credentials.get_all_categories()).grid(row=1, column=0, sticky="ew", padx=(0, px(6)))
        ttk.Entry(pair, textvariable=self.tags_var, width=12).grid(row=1, column=1, sticky="ew", padx=(px(6), 0))
        self.favorite_var = tk.BooleanVar(self, bool(current.get("favorite", 0)))
        ttk.Checkbutton(form, text="Keep in favorites", variable=self.favorite_var).pack(
            anchor=tk.W, pady=(px(10), 0))
        
        ttk.Label(side, text="Generate a password", style="Heading.TLabel").pack(anchor=tk.W, pady=(0, px(8)))
        self.generator = GeneratorPanel(side, style_mgr, on_generated=self._on_generated)
        self.generator.pack(fill=tk.X)
        
        colors = style_mgr.get_colors()
        ttk.Label(form, text="Notes", style="Field.TLabel").pack(anchor=tk.W, pady=(px(10), 0))
        self.notes_warning = ttk.Label(form, text=NOTES_WARNING, style="Warning.TLabel",
                                       wraplength=px(380), justify=tk.LEFT)
        self.notes_warning.pack(anchor=tk.W, pady=(0, px(5)))
        self.notes_text = tk.Text(form, height=3, width=30, wrap=tk.WORD, font=style_mgr.get_font(),
                                  bg=colors["bg_input"], fg=colors["fg"], relief=tk.FLAT, bd=0,
                                  insertbackground=colors["fg"], padx=px(9), pady=px(7), undo=True,
                                  highlightthickness=max(1, px(1)), highlightbackground=colors["border"],
                                  highlightcolor=colors["accent"], selectbackground=colors["selection_bg"],
                                  selectforeground=colors["selection_fg"])
        self.notes_text.pack(fill=tk.X)
        self.notes_text.insert("1.0", current.get("notes", ""))
        # Tab should move between fields. Ctrl+Tab still types a tab.
        self.notes_text.bind("<Tab>", self._leave_notes)
        self.notes_text.bind("<Shift-Tab>", self._leave_notes)
        
        self._stacked: Optional[bool] = None
        self._arrange(style_mgr.px(900))
        self.bind("<Control-Return>", lambda event: self._on_save())
        self.present(focus=self.service_entry, width=px(900), height=px(730))
    
    def _scroll_area(self) -> ttk.Frame:
        """Creates a frame that scrolls only when the window is too short."""
        px = self.style_mgr.px
        holder = ttk.Frame(self.body)
        holder.pack(fill=tk.BOTH, expand=True, pady=(px(12), 0))
        view = self.view = tk.Canvas(holder, bg=self.style_mgr.get_colors()["surface"], bd=0,
                                     highlightthickness=0, takefocus=False)
        bar = ttk.Scrollbar(holder, orient=tk.VERTICAL, command=view.yview)
        view.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        content = ttk.Frame(view)
        window = view.create_window(0, 0, window=content, anchor=tk.NW)
        
        def moved(first: str, last: str) -> None:
            bar.set(first, last)
            needed = float(first) > 0 or float(last) < 1
            if needed != bool(bar.winfo_manager()):
                bar.pack(side=tk.RIGHT, fill=tk.Y, padx=(px(8), 0)) if needed else bar.pack_forget()
        
        def resized(event: tk.Event) -> None:
            view.itemconfigure(window, width=event.width)
            self._arrange(event.width)
        
        view.configure(yscrollcommand=moved)
        view.bind("<Configure>", resized)
        content.bind("<Configure>", lambda event: view.configure(scrollregion=(0, 0, event.width, event.height)))
        self.bind("<MouseWheel>", self._on_wheel)
        self.bind("<FocusIn>", self._reveal_focus)
        return content
    
    def _on_wheel(self, event: tk.Event) -> None:
        if self.view.yview() != (0.0, 1.0):
            self.view.yview_scroll(-1 if event.delta > 0 else 1, "units")
    
    def _reveal_focus(self, event: tk.Event) -> None:
        """Scrolls to a field that received the focus from the keyboard."""
        widget, content = event.widget, self.columns
        if not str(widget).startswith(str(content) + "."):
            return
        top, total = widget.winfo_rooty() - content.winfo_rooty(), max(1, content.winfo_height())
        first, last = (edge * total for edge in self.view.yview())
        if top < first or top + widget.winfo_height() > last:
            self.view.yview_moveto(max(0, top - self.style_mgr.px(30)) / total)
    
    def _arrange(self, width: int) -> None:
        """Places the generator beside the form, or under it in a narrow window."""
        px = self.style_mgr.px
        stacked = width < px(700)
        if stacked == self._stacked:
            return
        self._stacked = stacked
        self.form.grid(row=0, column=0, sticky="nsew")
        self.side.grid(row=int(stacked), column=int(not stacked), sticky="nsew",
                       padx=(0 if stacked else px(28), 0), pady=(px(20) if stacked else 0, 0))
        self.columns.columnconfigure(0, weight=6, uniform="" if stacked else "columns")
        self.columns.columnconfigure(1, weight=0 if stacked else 5, uniform="" if stacked else "columns")
    
    def _field(self, parent: ttk.Frame, label: str, variable: tk.StringVar) -> ttk.Entry:
        """Adds a labelled text field."""
        px = self.style_mgr.px
        ttk.Label(parent, text=label, style="Field.TLabel").pack(
            anchor=tk.W, pady=(px(10) if parent.winfo_children() else 0, px(4)))
        entry = ttk.Entry(parent, textvariable=variable, font=self.style_mgr.get_font())
        entry.pack(fill=tk.X)
        return entry
    
    def _leave_notes(self, event: tk.Event) -> str:
        target = event.widget.tk_focusPrev() if event.state & 0x1 else event.widget.tk_focusNext()
        target.focus_set()
        return "break"
    
    def _toggle_password(self) -> None:
        """Toggles password visibility."""
        hidden = self.password_entry.cget("show") == "*"
        self.password_entry.configure(show="" if hidden else "*")
        self.show_button.configure(
            text=" Hide" if hidden else " Show",
            image=action_icon(self.style_mgr, "eye_off" if hidden else "eye", "fg", 13),
        )
    
    def _on_generated(self, secret: str, rating: tuple) -> None:
        """Fills the form with a generated secret and its real strength."""
        self.password_var.set(secret)
        self.strength_meter.update_strength(secret, rating)
    
    def _on_save(self) -> None:
        """Validates the form and writes the credential."""
        if not _can_write(self):
            return
        values = dict(
            service_name=self.service_var.get().strip(),
            username=self.username_var.get().strip(),
            plaintext_password=self.password_var.get(),
            category=self.category_var.get().strip(),
            tags=self.tags_var.get().strip(),
            notes=self.notes_text.get("1.0", tk.END).strip(),
            favorite=self.favorite_var.get(),
        )
        for key, name, entry in (("service_name", "a service name", self.service_entry),
                                 ("plaintext_password", "a password", self.password_entry)):
            if not values[key]:
                self.error_label.configure(text=f"Enter {name} before saving.")
                entry.focus_set()
                return
        if self.is_edit_mode:
            self.saved_id = self.credential["id"]
            success, message = update_credential(cred_id=self.saved_id, **values)
        else:
            success, message, self.saved_id = add_credential(**values)
        if not success:
            self.error_label.configure(text=message)
            return
        self.result = "saved"
        self.destroy()
    
    def _on_cancel(self) -> None:
        """Handles the Cancel button and Escape."""
        self.result = "cancel"
        self.destroy()
    
    close = _on_cancel


# ============================================================================
# DETAIL DIALOG
# ============================================================================

class DetailDialog(GlassDialog):
    """
    One credential in its own window.
    
    The password is decrypted when it is shown or copied, not when the dialog opens.
    Clipboard expiry belongs to the main application.
    """
    
    def __init__(self, parent: tk.Misc, style_mgr: StyleManager, credential_id: int,
                 on_edit: Optional[Callable] = None, on_delete: Optional[Callable] = None,
                 on_favorite_toggle: Optional[Callable] = None,
                 on_copy: Optional[Callable[[str, tk.Misc], None]] = None):
        """
        Args:
            parent: Parent window.
            style_mgr: StyleManager instance.
            credential_id: ID of the credential to display.
            on_edit: Callback of the Edit button, or None to hide it.
            on_delete: Callback of the Delete button, or None to hide it.
            on_favorite_toggle: Callback of the Favorite button, or None to hide it.
            on_copy: Application-owned copy and expiry handler.
        """
        super().__init__(parent, style_mgr, "Details", accent_top="accent")
        self.credential_id = credential_id
        self.on_copy = on_copy
        px = style_mgr.px
        success, message, credential = get_credential(credential_id)
        
        buttons = ttk.Frame(self.body)
        buttons.pack(side=tk.BOTTOM, fill=tk.X, pady=(px(16), 0))
        close = ttk.Button(buttons, text="Close", command=self.close)
        close.pack(side=tk.RIGHT)
        if not success or not credential:
            ttk.Label(self.body, text=message, style="Error.TLabel").pack(anchor=tk.W)
            self.present(focus=close, width=px(420))
            return
        
        favorite = "Remove favorite" if credential["favorite"] else "Add to favorites"
        for text, action in (("Edit", on_edit), (favorite, on_favorite_toggle), ("Delete", on_delete)):
            if action:
                ttk.Button(buttons, text=text, command=lambda action=action: self._leave_for(action),
                           style="Danger.TButton" if action is on_delete else "Quiet.TButton").pack(
                    side=tk.LEFT, padx=(0, px(8)))
        self.details = CredentialView(
            self.body, style_mgr, get_password=lambda: self.actual_password,
            copy_password=self._copy_password, copy_username=self._copy_username)
        self.details.pack(fill=tk.BOTH, expand=True)
        self.details.show(credential)
        self.present(focus=self.details.password_copy, width=px(460), height=px(500))
    
    @property
    def actual_password(self) -> str:
        """Decrypts on every use, so no plaintext stays attached to the window."""
        success, _, credential = get_credential(self.credential_id, decrypt=True)
        return credential.pop("password", "") if success and credential else ""
    
    def _copy_password(self) -> None:
        """Delegate to the root so closing this window cannot cancel expiry."""
        if self.on_copy:
            self.on_copy(self.actual_password, self)
    
    def _copy_username(self, username: str) -> None:
        self.nametowidget(".").copy_text(username, "Username", self)
    
    def _leave_for(self, action: Callable) -> None:
        """Closes before the next step, so two dialogs never compete for the keyboard."""
        self.destroy()
        action()


# ============================================================================
# SETTINGS DIALOG
# ============================================================================

class SettingsDialog(GlassDialog):
    """
    Application settings.
    
    - Theme (dark/light/high-contrast)
    - Idle timeout (minutes)
    - Clipboard auto-clear (seconds, 0 disables)
    - Table density (compact/comfortable)
    - Read-only mode and exit confirmation
    """
    
    def __init__(self, parent: tk.Misc, style_mgr: StyleManager, on_apply: Optional[Callable] = None):
        """
        Args:
            parent: Parent window.
            style_mgr: StyleManager instance.
            on_apply: Callback when settings are applied.
        """
        super().__init__(parent, style_mgr, "Settings", "Settings", accent_top="accent")
        self.on_apply = on_apply
        self.config_store = get_config()
        px, read = style_mgr.px, self.config_store.get
        
        grid = ttk.Frame(self.body)
        grid.pack(fill=tk.X, pady=(px(14), 0))
        grid.columnconfigure(0, weight=1)
        self.theme_var = tk.StringVar(self, read("theme", "dark"))
        self.density_var = tk.StringVar(self, read("table_density", "comfortable"))
        self.idle_var = tk.StringVar(self, read("idle_timeout_minutes", 10))
        self.clipboard_var = tk.StringVar(self, read("clipboard_auto_clear_seconds", 30))
        theme = ttk.Combobox(grid, textvariable=self.theme_var, state="readonly", width=14,
                             values=["dark", "light", "high-contrast"])
        for row, (title, hint, control) in enumerate((
            ("Theme", "Colors of every window.", theme),
            ("Table density", "Height of each row.",
             ttk.Combobox(grid, textvariable=self.density_var, state="readonly", width=14,
                          values=["compact", "comfortable"])),
            ("Auto-lock", "Minutes without activity, 1 to 60.",
             ttk.Spinbox(grid, from_=1, to=60, textvariable=self.idle_var, width=14)),
            ("Clear clipboard", "Seconds after copying, 0 to 300. 0 turns it off.",
             ttk.Spinbox(grid, from_=0, to=300, textvariable=self.clipboard_var, width=14)),
        )):
            text = ttk.Frame(grid)
            text.grid(row=row, column=0, sticky=tk.W, pady=px(7), padx=(0, px(24)))
            ttk.Label(text, text=title, style="Field.TLabel").pack(anchor=tk.W)
            ttk.Label(text, text=hint, style="Small.TLabel").pack(anchor=tk.W)
            control.grid(row=row, column=1, sticky="ew")
        self.readonly_var = tk.BooleanVar(self, read("read_only_mode", False))
        self.confirm_var = tk.BooleanVar(self, read("confirm_on_exit", True))
        ttk.Checkbutton(self.body, text="Read-only mode: block every change to the vault",
                        variable=self.readonly_var).pack(anchor=tk.W, pady=(px(10), 0))
        ttk.Checkbutton(self.body, text="Ask before closing the app",
                        variable=self.confirm_var).pack(anchor=tk.W)
        
        buttons = ttk.Frame(self.body)
        buttons.pack(fill=tk.X, pady=(px(18), 0))
        ttk.Button(
            buttons, text=" Apply", style="Action.TButton",
            image=action_icon(style_mgr, "check", "button_fg", 14),
            compound=tk.LEFT, command=self._on_apply_click,
        ).pack(side=tk.RIGHT)
        ttk.Button(buttons, text="Cancel", command=self.close).pack(side=tk.RIGHT, padx=(0, px(8)))
        self.present(focus=theme, width=px(500))
    
    def _on_apply_click(self) -> None:
        """Checks the numbers, saves the settings and applies them."""
        numbers = {}
        for key, name, variable, low, high in (
            ("idle_timeout_minutes", "Auto-lock", self.idle_var, 1, 60),
            ("clipboard_auto_clear_seconds", "Clear clipboard", self.clipboard_var, 0, 300),
        ):
            text = variable.get().strip()
            if not (text.isascii() and text.isdigit() and low <= int(text) <= high):
                self.notify(f"{name} must be a whole number from {low} to {high}.", "error")
                return
            numbers[key] = int(text)
        for key, value in {
            **numbers, "theme": self.theme_var.get(), "table_density": self.density_var.get(),
            "read_only_mode": self.readonly_var.get(), "confirm_on_exit": self.confirm_var.get(),
        }.items():
            self.config_store.set(key, value)
        self.config_store.save()
        parent = self.master
        self.destroy()
        if self.on_apply:
            self.on_apply()
        messagebox.showinfo("Settings", "Settings applied.", parent=parent)


# ============================================================================
# DIAGNOSTICS DIALOG
# ============================================================================

class DiagnosticsDialog(GlassDialog):
    """
    Paths, database facts, asset checks and configuration. Never any secret.
    """
    
    def __init__(self, parent: tk.Misc, style_mgr: StyleManager):
        """
        Args:
            parent: Parent window.
            style_mgr: StyleManager instance.
        """
        super().__init__(parent, style_mgr, "Diagnostics", "Diagnostics",
                         "Contains file paths and counts, no passwords.", accent_top="accent")
        px, colors = style_mgr.px, style_mgr.get_colors()
        close = ttk.Button(self.body, text="Close", command=self.close)
        close.pack(side=tk.BOTTOM, anchor=tk.E, pady=(px(14), 0))
        frame = ttk.Frame(self.body)
        frame.pack(fill=tk.BOTH, expand=True, pady=(px(12), 0))
        text = tk.Text(frame, wrap=tk.WORD, font=("Consolas", 10), width=70, height=20, relief=tk.FLAT,
                       bg=colors["bg_input"], fg=colors["fg"], padx=px(12), pady=px(10), bd=0,
                       highlightthickness=1, highlightbackground=colors["edge"], highlightcolor=colors["accent"])
        bar = ttk.Scrollbar(frame, command=text.yview)
        text.configure(yscrollcommand=bar.set)
        bar.pack(side=tk.RIGHT, fill=tk.Y, padx=(px(6), 0))
        text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        text.insert("1.0", self._gather_diagnostics())
        text.configure(state=tk.DISABLED)
        self.present(focus=close)
    
    def _gather_diagnostics(self) -> str:
        """Gathers system diagnostics information."""
        lines = []
        lines.append("PassKey Diagnostics Report")
        lines.append("=" * 60)
        lines.append("")
        
        # Paths
        lines.append("PATHS:")
        lines.append(f"  Project Root: {get_project_root()}")
        lines.append(f"  Database: {get_db_path()}")
        lines.append(f"  Log File: {get_log_file_path()}")
        lines.append(f"  Config File: {get_config()._config_path}")
        lines.append("")
        
        # Database
        lines.append("DATABASE:")
        db = get_database()
        stats = db.get_database_stats()
        lines.append(f"  File Size: {stats['file_size_bytes']} bytes")
        lines.append(f"  Schema Version: {stats['schema_version']}")
        lines.append(f"  Credentials Count: {stats['credentials_count']}")
        lines.append(f"  Settings Count: {stats['settings_count']}")
        lines.append("")
        
        # Assets
        lines.append("ASSETS:")
        from core.utils import get_wordlist_path
        wordlist_path = get_wordlist_path()
        if wordlist_path.exists():
            line_count = sum(1 for _ in open(wordlist_path, 'r', encoding='utf-8'))
            lines.append(f"  Wordlist: {wordlist_path} ({line_count} lines)")
        else:
            lines.append(f"  Wordlist: MISSING ({wordlist_path})")
        lines.append("")
        
        # Vault stats
        if is_vault_unlocked():
            lines.append("VAULT STATISTICS:")
            stats = get_vault_stats()
            lines.append(f"  Total Credentials: {stats['total_credentials']}")
            lines.append(f"  Favorites: {stats['favorites_count']}")
            lines.append(f"  Categories: {len(stats['categories'])}")
            lines.append(f"  Tags: {len(stats['tags'])}")
            lines.append(f"  Last Updated: {stats['most_recent_update']}")
        else:
            lines.append("VAULT STATISTICS:")
            lines.append("  (Vault locked - unlock to see statistics)")
        lines.append("")
        
        # Config
        lines.append("CONFIGURATION:")
        config = get_config()
        config_data = config.get_all()
        for key, value in sorted(config_data.items()):
            if key not in ['window_x', 'window_y']:  # Skip window position
                lines.append(f"  {key}: {value}")
        lines.append("")
        
        lines.append("=" * 60)
        lines.append("End of Report")
        
        return "\n".join(lines)


# ============================================================================
# BACKUP/RESTORE DIALOG
# ============================================================================

class BackupRestoreDialog(GlassDialog):
    """
    Encrypted backup and restore.
    
    Restore can merge missing entries or replace the whole vault.
    """
    
    FILE_TYPES = [("PassKey Backup", "*.pkbak"), ("All Files", "*.*")]
    
    def __init__(self, parent: tk.Misc, style_mgr: StyleManager):
        """
        Args:
            parent: Parent window.
            style_mgr: StyleManager instance.
        """
        super().__init__(parent, style_mgr, "Backup and restore", "Backup and restore", accent_top="accent")
        px = style_mgr.px
        
        def section(title: str, text: str) -> None:
            ttk.Label(self.body, text=title, style="Heading.TLabel").pack(anchor=tk.W, pady=(px(18), 0))
            ttk.Label(self.body, text=text, style="Hint.TLabel", wraplength=px(440),
                      justify=tk.LEFT).pack(anchor=tk.W, pady=(px(2), px(8)))
        
        section("Create a backup", "Saves every entry, notes included, in one file encrypted "
                                   "with your master password.")
        export = ttk.Button(
            self.body, text=" Create backup", style="Action.TButton",
            image=action_icon(style_mgr, "backup", "button_fg", 14),
            compound=tk.LEFT, command=self._on_export,
        )
        export.pack(anchor=tk.W)
        section("Restore a backup", "Use the master password the vault had when the file was created.")
        self.restore_mode_var = tk.StringVar(self, "merge")
        modes = ttk.Frame(self.body)
        modes.pack(anchor=tk.W, pady=(0, px(10)))
        for text, value in (("Add missing entries", "merge"), ("Replace the vault", "overwrite")):
            ttk.Radiobutton(modes, text=text, variable=self.restore_mode_var, value=value,
                            style="Segment.TRadiobutton").pack(side=tk.LEFT, padx=(0, px(6)))
        row = ttk.Frame(self.body)
        row.pack(fill=tk.X)
        ttk.Button(row, text="Choose a file and restore", command=self._on_import).pack(side=tk.LEFT)
        ttk.Button(row, text="Close", command=self.close).pack(side=tk.RIGHT)
        self.present(focus=export, width=px(500))
    
    def _on_export(self) -> None:
        """Asks for the password and a file, then writes the backup."""
        if not is_vault_unlocked():
            messagebox.showerror("Vault locked", "Unlock the vault before creating a backup.", parent=self)
            return
        password = messagebox.askpassword("Master password", "Type it to encrypt the backup.", parent=self)
        if not password:
            return
        path = filedialog.asksaveasfilename(parent=self, title="Create backup", defaultextension=".pkbak",
                                            filetypes=self.FILE_TYPES)
        if not path:
            return
        success, message = export_vault(Path(path), password)
        if success:
            messagebox.showinfo("Backup created", message, parent=self)
        else:
            messagebox.showerror("Backup not created", message, parent=self)
    
    def _on_import(self) -> None:
        """Asks for a file, the password and, if needed, a confirmation."""
        if not _can_write(self):
            return
        mode = self.restore_mode_var.get()
        if mode == "overwrite" and not messagebox.askyesno(
                "Replace the vault?", "Every current entry is deleted and replaced by the backup. "
                "This cannot be undone.", parent=self, accept="Replace"):
            return
        path = filedialog.askopenfilename(parent=self, title="Restore backup", filetypes=self.FILE_TYPES)
        if not path:
            return
        password = messagebox.askpassword("Master password", "Type the password of this backup.", parent=self)
        # File and password prompts run nested Tk event loops.
        if not password or not _can_write(self):
            return
        success, message, summary = import_vault(Path(path), password, mode=mode)
        if success and summary:
            messagebox.showinfo("Backup restored", f"Added {summary['credentials_added']}, skipped "
                                f"{summary['credentials_skipped']}. The vault now has "
                                f"{summary['credentials_after']} entries.", parent=self)
        else:
            messagebox.showerror("Backup not restored", message, parent=self)
