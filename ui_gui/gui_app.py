"""
Main window of the PassKey desktop app.

- Unlock, search, filter, sort and select credentials
- Side panel with the selected credential (a dialog in narrow windows)
- Auto-lock and clipboard countdowns that are always visible
- Every action is available from the keyboard

Credentials are read and written only through core.storage.
"""

import tkinter as tk
from tkinter import ttk
from typing import Optional, List, Dict, Any
import logging
import math

from core.storage import (
    get_session,
    is_vault_initialized,
    is_vault_unlocked,
    lock_vault,
    reset_idle_timer,
    check_idle_timeout,
    list_credentials,
    delete_credential,
    toggle_favorite,
    get_credential,
)
from core.models import Credentials
from core.config import get_config, save_config

from . import messages as messagebox
from .styles import StyleManager, configure_tag_alternating_rows
from core import __version__
from .clipboard import PasswordClipboard
from .desktop import VaultDial
from .details import CredentialView, short_time
from .generator import GeneratorDialog
from .glass import (
    Backdrop,
    GlassCard,
    GlassDialog,
    art,
    backdrop_color,
    dress_window,
    enable_dpi_awareness,
)
from .health import HealthDialog
from .icons import action_icon, service_icon
from .widgets import (
    AuthDialog,
    AddEditDialog,
    DetailDialog,
    SettingsDialog,
    DiagnosticsDialog,
    BackupRestoreDialog,
)

logger = logging.getLogger(__name__)

SHORTCUTS = (
    ("Add credential", "Ctrl+N"), ("Edit the selected one", "Ctrl+E"), ("Delete, in the list", "Del"),
    ("Show details", "Enter"), ("Copy password, in the list", "Ctrl+C"), ("Row actions", "Shift+F10"),
    ("Search", "Ctrl+F"), ("Clear every filter, in search", "Esc"), ("Password generator", "Ctrl+G"),
    ("Vault health", "Ctrl+H"),
    ("Backup and restore", "Ctrl+B"), ("Settings", "Ctrl+,"), ("Lock vault", "Ctrl+L"),
    ("Refresh", "F5"), ("Open this menu", "F10"),
)


# ============================================================================
# MAIN APPLICATION WINDOW
# ============================================================================

class PassKeyApp:
    """
    Main GUI application for PassKey.
    
    Handles:
    - Window lifecycle and configuration
    - Authentication flow
    - Credential table and operations
    - Filters, search, and sorting
    - Idle timeout and auto-lock
    - All UI events and user interactions
    """
    
    def __init__(self):
        """Initializes the application."""
        self.root = tk.Tk()
        self.root.title("PassKey")
        
        # Load configuration
        self.config = get_config()
        
        # Window geometry
        scale = max(1.0, self.root.winfo_fpixels("1i") / 96)
        width = min(self.config.get("window_width") or round(1160 * scale), self.root.winfo_screenwidth())
        height = min(self.config.get("window_height") or round(760 * scale), self.root.winfo_screenheight())
        x = self.config.get("window_x", None)
        y = self.config.get("window_y", None)
        
        if x is not None and y is not None:
            self.root.geometry(f"{width}x{height}+{x}+{y}")
        else:
            self.root.geometry(f"{width}x{height}")
            # Center window
            self.root.update_idletasks()
            screen_width = self.root.winfo_screenwidth()
            screen_height = self.root.winfo_screenheight()
            x = (screen_width - width) // 2
            y = (screen_height - height) // 2
            self.root.geometry(f"+{x}+{y}")
        
        # Style manager
        theme = self.config.get("theme", "dark")
        density = self.config.get("table_density", "comfortable")
        self.style_mgr = StyleManager(self.root)
        self.style_mgr.apply_theme(theme, density)
        
        # State
        self.current_sort_column: Optional[str] = None
        self.current_sort_reverse = False
        self.search_debounce_timer: Optional[str] = None
        self.idle_check_timer: Optional[str] = None
        self.clipboard = PasswordClipboard(self.root)
        self.credentials_cache: List[Dict[str, Any]] = []
        self._auth_reason = ""
        
        # Build UI
        self._build_ui()
        
        # Bind events
        self._bind_events()
        
        # Start idle timeout checker
        self._start_idle_checker()
        
        # Check authentication
        self._check_auth()
    
    def _build_ui(self) -> None:
        """Builds the backdrop, the three cards and the menus."""
        px = self.style_mgr.px
        self.root.passkey_styles = self.style_mgr
        self.root.notify, self.root.copy_text = self._notify, self._copy_text
        self._workspace_locked = False
        self.favorites_only = False
        self._rows_by_id: Dict[int, Dict[str, Any]] = {}
        self._shown_id: Optional[int] = None
        self._notice_timer: Optional[str] = None
        self.root.minsize(min(px(780), self.root.winfo_screenwidth() - px(40)),
                          min(px(510), self.root.winfo_screenheight() - px(80)))
        self._icon = art(self.root, "mark", 1)
        if self._icon:
            self.root.iconphoto(True, self._icon)
        self.root.bind("<Map>", lambda event: dress_window(self.root, self.style_mgr), add="+")
        Backdrop(self.root, self.style_mgr)
        self._build_menus()
        self._build_toolbar()
        self._build_statusbar()
        workspace = self.workspace = tk.Canvas(self.root, bd=0, highlightthickness=0, takefocus=False)
        workspace.bind("<Configure>", self._paint_gap)
        workspace.pack(fill=tk.BOTH, expand=True, padx=px(16), pady=px(12))
        self.list_card = GlassCard(workspace, self.style_mgr)
        self._build_details(workspace)
        self.details_card.bind("<Configure>", self._paint_gap, add="+")
        self.list_card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        content = self.list_card.body
        self._build_search_filters(content)
        self._build_row_actions(content)
        self._build_table(content)
        self.root.bind("<Configure>", self._on_resize, add="+")
        self._recolor()
        self._sync_actions()

    def _build_menus(self) -> None:
        """Builds the main menu and the row menu, both with the theme colors."""
        menu = self.menu = tk.Menu(self.root, tearoff=0)
        for entry in (
            ("Add credential", self._on_add, "Ctrl+N"), ("Edit credential", self._on_edit, "Ctrl+E"),
            ("Delete credential", self._on_delete, "Del"), None,
            ("Show all", self._show_all, ""), ("Show favorites", self._show_favorites, ""),
            ("Refresh", self._refresh_table, "F5"), None,
            ("Password generator", self._on_generator, "Ctrl+G"),
            ("Vault health", self._on_health, "Ctrl+H"),
            ("Backup and restore", self._on_backup_restore, "Ctrl+B"),
            ("Settings", self._on_settings, "Ctrl+,"), ("Diagnostics", self._on_diagnostics, ""), None,
            ("Keyboard shortcuts", self._on_shortcuts, "F1"), ("About PassKey", self._on_about, ""), None,
            ("Lock vault", self._on_lock, "Ctrl+L"), ("Exit", self._on_exit, ""),
        ):
            if entry:
                menu.add_command(label=entry[0], command=entry[1], accelerator=entry[2])
            else:
                menu.add_separator()
        self.context_menu = tk.Menu(self.root, tearoff=0)
        for label, command, key in (
            ("View details", self._on_view_details, "Enter"), ("Copy password", self._on_copy_password, "Ctrl+C"),
            ("Edit", self._on_edit, "Ctrl+E"), ("Add or remove favorite", self._on_toggle_favorite, ""),
            ("Delete", self._on_delete, "Del"),
        ):
            self.context_menu.add_command(label=label, command=command, accelerator=key)

    def _build_toolbar(self) -> None:
        """Keep frequent actions in responsive glass groups, with the rest in the menu."""
        px = self.style_mgr.px
        self.header_card = GlassCard(self.root, self.style_mgr, pad=11, accent_top="accent")
        self.header_card.pack(fill=tk.X, padx=px(16), pady=(px(16), 0))
        header = self.header_card.body

        self.vault_dial = VaultDial(header, self.style_mgr, size=54)
        self.vault_dial.pack(side=tk.LEFT)

        brand = ttk.Frame(header)
        brand.pack(side=tk.LEFT, padx=(px(12), px(8)))
        eyebrow_row = ttk.Frame(brand)
        eyebrow_row.pack(anchor=tk.W)
        ttk.Label(eyebrow_row, text="PASSKEY  ·  OFFLINE", style="Eyebrow.TLabel").pack(side=tk.LEFT)
        self.state_pill = ttk.Label(eyebrow_row, text="UNLOCKED", style="PillUnlocked.TLabel",
                                    compound=tk.LEFT)
        self.state_pill.pack(side=tk.LEFT, padx=(px(10), 0))
        self.view_title = ttk.Label(brand, text="My vault", style="Display.TLabel")
        self.view_title.pack(anchor=tk.W)

        # Primary CTA stands clearly apart from secondary action trays
        self.add_button = ttk.Button(header, text=" Add credential", style="Action.TButton",
                                     compound=tk.LEFT, command=self._on_add)
        self.add_button.pack(side=tk.RIGHT, padx=(px(10), 0))

        # Session & menu tray
        self.session_tray = tk.Frame(header, bd=0, highlightthickness=1, padx=px(3), pady=px(3))
        self.session_tray.pack(side=tk.RIGHT, padx=(px(8), 0))
        self.lock_button = ttk.Button(self.session_tray, text=" Lock", style="Tray.TButton",
                                      compound=tk.LEFT, command=self._on_lock)
        self.lock_button.pack(side=tk.LEFT, padx=(0, px(3)))
        self.menu_button = ttk.Button(self.session_tray, text=" Menu", style="Tray.TButton",
                                      compound=tk.LEFT, command=self._open_menu)
        self.menu_button.pack(side=tk.LEFT)

        # Vault tools tray
        self.tools_tray = tk.Frame(header, bd=0, highlightthickness=1, padx=px(3), pady=px(3))
        self.tools_tray.pack(side=tk.RIGHT)
        self.health_button = ttk.Button(self.tools_tray, text=" Health", style="Tray.TButton",
                                        compound=tk.LEFT, command=self._on_health)
        self.health_button.pack(side=tk.LEFT, padx=(0, px(3)))
        self.generator_button = ttk.Button(self.tools_tray, text=" Generator", style="Tray.TButton",
                                           compound=tk.LEFT, command=self._on_generator)
        self.generator_button.pack(side=tk.LEFT)

        self._compact_toolbar = False

    def _build_search_filters(self, parent: ttk.Frame) -> None:
        """Line up labels and fields. The search box absorbs extra width."""
        px = self.style_mgr.px
        filters = ttk.Frame(parent)
        filters.pack(fill=tk.X, pady=(0, px(12)))
        filters.columnconfigure(0, weight=1)
        self.search_heading = ttk.Label(filters, text=" Search  (Ctrl+F)", style="Small.TLabel",
                                        compound=tk.LEFT)
        self.search_heading.grid(row=0, column=0, sticky=tk.W, pady=(0, px(4)))
        for column, title in enumerate(("Category", "Tag"), 1):
            ttk.Label(filters, text=title, style="Small.TLabel").grid(
                row=0, column=column, sticky=tk.W, pady=(0, px(4)))
        self.search_var = tk.StringVar(self.root)
        self.search_entry = ttk.Entry(filters, textvariable=self.search_var, width=8,
                                      style="Vault.TEntry", font=self.style_mgr.get_font())
        self.search_entry.grid(row=1, column=0, sticky="nsew", padx=(0, px(10)))
        # Text fields use Ctrl+H as Backspace, so the search box handles it first.
        self.search_entry.bind("<Control-h>", lambda event: self._on_health())
        self.search_entry.bind("<Escape>", lambda event: self._show_all())
        self.search_entry.bind("<Return>", lambda event: self._focus_results())
        self.search_entry.bind("<Down>", lambda event: self._focus_results())
        self.search_var.trace_add("write", self._on_search_change)
        self.category_var = tk.StringVar(self.root, "All")
        self.tag_var = tk.StringVar(self.root, "All")
        self.category_combo = ttk.Combobox(filters, textvariable=self.category_var,
                                           style="Vault.TCombobox", state="readonly", width=11)
        self.tag_combo = ttk.Combobox(filters, textvariable=self.tag_var,
                                      style="Vault.TCombobox", state="readonly", width=9)
        for column, combo in enumerate((self.category_combo, self.tag_combo), 1):
            combo.grid(row=1, column=column, padx=(0, px(10)), sticky="ns")
            combo.bind("<<ComboboxSelected>>", lambda event: self._refresh_table())
        self.favorite_button = ttk.Button(filters, text=" Favorites", command=self._toggle_favorites,
                                          style="Quiet.TButton", compound=tk.LEFT)
        self.favorite_button.grid(row=1, column=3, sticky="ns", padx=(0, px(8)))
        self.reset_button = ttk.Button(filters, text=" Show all", command=self._show_all,
                                       style="Quiet.TButton", compound=tk.LEFT)
        self.reset_button.grid(row=1, column=4, sticky="ns")

    def _build_table(self, parent: ttk.Frame) -> None:
        """Builds the credential table with drawn vector service glyphs."""
        px = self.style_mgr.px
        # The frame border doubles as the focus ring of the table.
        self.table_frame = table_frame = tk.Frame(parent, bd=0, highlightthickness=max(1, px(1)))
        table_frame.pack(fill=tk.BOTH, expand=True)
        
        # Keep the ID as the first value, which the row actions read.
        self.headings = {
            "id": "ID", "service": "Service", "username": "Username",
            "category": "Category", "tags": "Tags", "updated": "Updated",
            "favorite": "★",
        }
        self._glyph_col_width = px(38)
        self.table = ttk.Treeview(table_frame, columns=tuple(self.headings), show="tree headings",
                                  selectmode="extended", style="Vault.Treeview", height=4)
        self.table.column("#0", width=self._glyph_col_width, minwidth=px(34), anchor=tk.CENTER,
                          stretch=False)
        self.table.heading("#0", text="")
        self._column_widths = dict(zip(self.headings, map(px, (50, 148, 185, 100, 108, 136, 42))))
        for key, width in self._column_widths.items():
            anchor = tk.CENTER if key in ("favorite", "id") else tk.W
            self.table.column(key, width=width, minwidth=width, anchor=anchor,
                              stretch=key not in ("favorite", "id"))
            self.table.heading(key, text=self.headings[key], anchor=anchor,
                               command=lambda column=key: self._sort_column(column))
        self.table.grid(row=0, column=0, sticky="nsew")
        table_frame.grid_rowconfigure(0, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)
        bar = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.table.yview)
        bar.grid(row=0, column=1, sticky="ns")
        self.table.configure(yscrollcommand=lambda first, last: self._scrollbar(bar, first, last))
        
        self.empty_panel = GlassCard(table_frame, self.style_mgr, pad=20, behind="bg_input")
        self.empty_emblem = ttk.Label(self.empty_panel.body)
        self.empty_emblem.pack(pady=(0, px(6)))
        self.empty_title = ttk.Label(self.empty_panel.body, style="Title.TLabel")
        self.empty_title.pack()
        self.empty_hint = ttk.Label(self.empty_panel.body, style="Hint.TLabel", wraplength=px(340),
                                    justify=tk.CENTER)
        self.empty_hint.pack(pady=(px(5), px(12)))
        self.empty_action = ttk.Button(self.empty_panel.body)
        self.empty_action.pack()

        # Calm locked-state veil shown whenever the vault is locked
        self.locked_panel = GlassCard(table_frame, self.style_mgr, pad=22, behind="bg_input",
                                      accent_top="brass")
        self.locked_dial = VaultDial(self.locked_panel.body, self.style_mgr, size=56, locked=True)
        self.locked_dial.pack(pady=(0, px(8)))
        ttk.Label(self.locked_panel.body, text="Vault locked", style="Title.TLabel").pack()
        ttk.Label(self.locked_panel.body,
                  text="Unlock with your master password to view your entries.",
                  style="Hint.TLabel", wraplength=px(320), justify=tk.CENTER).pack(pady=(px(4), 0))
        
        self.table.bind("<<TreeviewSelect>>", self._sync_actions)
        self.table.bind("<Return>", lambda event: self._on_view_details())
        self.table.bind("<Control-c>", lambda event: self._on_copy_password())
        self.table.bind("<Button-3>", self._show_context_menu)
        self.table.bind("<Double-Button-1>", self._open_row)
        self.table.bind("<Shift-F10>", self._open_selection_menu)
        self.table.bind("<Configure>", self._fit_columns)
        self.table.bind("<FocusIn>", self._focus_first_row)

    def _build_details(self, parent: tk.Misc) -> None:
        """Side panel with the selected credential. It decrypts only on request."""
        px = self.style_mgr.px
        self.details_card = GlassCard(parent, self.style_mgr)
        self.details_card.body.configure(width=px(300))
        self.details_card.body.pack_propagate(False)
        self.details_hint = ttk.Frame(self.details_card.body)
        self.details_hint_emblem = ttk.Label(self.details_hint)
        self.details_hint_emblem.pack(pady=(0, px(8)))
        ttk.Label(self.details_hint, text="Nothing selected", style="Heading.TLabel").pack()
        self.details_hint_text = ttk.Label(self.details_hint, style="Hint.TLabel", wraplength=px(230),
                                           justify=tk.CENTER)
        self.details_hint_text.pack(pady=(px(4), 0))
        self.details = CredentialView(
            self.details_card.body, self.style_mgr, get_password=self._decrypt_selected,
            copy_password=self._on_copy_password,
            copy_username=lambda name: self._copy_text(name, "Username", self.root))

    def _build_row_actions(self, parent: ttk.Frame) -> None:
        """Actions on the selected rows, under the table."""
        px = self.style_mgr.px
        footer = ttk.Frame(parent)
        footer.pack(fill=tk.X, side=tk.BOTTOM, pady=(px(10), 0))
        self.selection_buttons = []
        for title, action in ((" Details", self._on_view_details), (" Edit", self._on_edit),
                              (" Delete", self._on_delete)):
            style = "Danger.TButton" if "Delete" in title else "Compact.TButton"
            button = ttk.Button(footer, text=title, command=action, style=style, compound=tk.LEFT)
            button.pack(side=tk.LEFT, padx=(0, px(6)))
            self.selection_buttons.append(button)
        self.favorite_action = ttk.Button(footer, text=" Toggle favorite", style="Compact.TButton",
                                          compound=tk.LEFT, command=self._on_toggle_favorite)
        self.favorite_action.pack(side=tk.LEFT, before=self.selection_buttons[-1], padx=(0, px(6)))
        self.diagnostics_action = ttk.Button(footer, text=" Diagnostics", style="Compact.TButton",
                                             compound=tk.LEFT, command=self._on_diagnostics)
        self.diagnostics_action.pack(side=tk.RIGHT, padx=(px(6), 0))
        self.selection_label = ttk.Label(footer, style="Small.TLabel")
        self.selection_label.pack(side=tk.RIGHT)

    def _on_resize(self, event: tk.Event) -> None:
        """Adapt side panel and toolbar grouping to the available width."""
        if event.widget is not self.root:
            return
        px = self.style_mgr.px
        wide = event.width >= px(1000)
        if wide != bool(self.details_card.winfo_manager()):
            if wide:
                self.details_card.pack(side=tk.RIGHT, fill=tk.Y, padx=(px(12), 0),
                                       before=self.list_card)
            else:
                self.details_card.pack_forget()
        compact = event.width < px(940)
        if compact != self._compact_toolbar:
            self._compact_toolbar = compact
            if compact:
                self.state_pill.pack_forget()
            else:
                self.state_pill.pack(side=tk.LEFT, padx=(px(10), 0))

    def _paint_gap(self, event: tk.Event | None = None) -> None:
        """Continue the backdrop glow in the gap between the list and the side panel."""
        colors, canvas = self.style_mgr.get_colors(), self.workspace
        canvas.configure(bg=colors["bg"])
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        panel = self.details_card.winfo_width() + self.style_mgr.px(12)
        x = canvas.winfo_x() + width - panel
        for y in range(0, height, 4):
            canvas.create_rectangle(width - panel - 2, y, width, y + 4, outline="", fill=backdrop_color(
                colors, x, canvas.winfo_y() + y, self.root.winfo_width(), self.root.winfo_height()))

    def _fit_columns(self, event: tk.Event | None = None) -> None:
        """Show the columns that fit, most useful first, instead of scrolling sideways."""
        left, shown = self.table.winfo_width() - self._glyph_col_width, set()
        for key in ("favorite", "service", "username", "category", "updated", "tags", "id"):
            left -= self._column_widths[key]
            if left < 0 and shown:
                break
            shown.add(key)
        order = ("favorite", "service", "username", "category", "tags", "updated", "id")
        columns = tuple(key for key in order if key in shown)
        if tuple(self.table["displaycolumns"]) != columns:
            self.table.configure(displaycolumns=columns)
        used = self._glyph_col_width + sum(self._column_widths[key] for key in columns)
        flexible = [key for key in columns if key not in ("favorite", "id")]
        extra = max(0, self.table.winfo_width() - used) // max(1, len(flexible))
        for key in columns:
            self.table.column(key, width=self._column_widths[key] + (extra if key in flexible else 0))

    def _focus_first_row(self, event: tk.Event) -> None:
        """Give the arrow keys a starting point when the table receives the focus."""
        rows = self.table.get_children()
        if rows and not self.table.focus():
            self.table.focus(rows[0])

    def _refresh_icons(self) -> None:
        """Refresh drawn vector glyphs across toolbar, filters and row actions."""
        s = self.style_mgr
        self.add_button.configure(image=action_icon(s, "add", "button_fg", 14))
        self.lock_button.configure(image=action_icon(s, "lock", "fg", 14))
        self.menu_button.configure(image=action_icon(s, "menu", "fg", 14))
        self.health_button.configure(image=action_icon(s, "health", "accent", 14))
        self.generator_button.configure(image=action_icon(s, "generator", "accent", 14))
        self.search_heading.configure(image=action_icon(s, "search", "fg_secondary", 12))
        self.reset_button.configure(image=action_icon(s, "reset", "fg_secondary", 13))
        self._sync_favorite_button_icon()

        details_btn, edit_btn, delete_btn = self.selection_buttons
        details_btn.configure(image=action_icon(s, "details", "fg", 13))
        edit_btn.configure(image=action_icon(s, "edit", "fg", 13))
        delete_btn.configure(image=action_icon(s, "delete", "error", 13))
        self.favorite_action.configure(image=action_icon(s, "star_empty", "brass", 13))
        self.diagnostics_action.configure(image=action_icon(s, "diagnostics", "accent", 13))
        self.details_hint_emblem.configure(image=action_icon(s, "key", "muted", 28))

    def _sync_favorite_button_icon(self) -> None:
        """Keep the Favorites filter icon aligned with its active/inactive tone."""
        s = self.style_mgr
        if self.favorites_only:
            self.favorite_button.configure(
                image=action_icon(s, "star_filled", "button_fg", 14),
                style="Action.TButton",
            )
        else:
            self.favorite_button.configure(
                image=action_icon(s, "star_empty", "brass", 14),
                style="Quiet.TButton",
            )

    def _sync_vault_chrome(self) -> None:
        """Keep header dial, glass rim, state pill and status indicator in lockstep."""
        colors = self.style_mgr.get_colors()
        locked = self._workspace_locked or not is_vault_unlocked()
        readonly = bool(self.config.get("read_only_mode", False))
        self.vault_dial.set_state(locked=locked, readonly=readonly and not locked)
        self.locked_dial.set_state(locked=True, readonly=False)

        rim = "brass" if locked else "accent"
        if self.header_card.accent_top != rim:
            self.header_card.accent_top = rim
            self.header_card.redraw()

        if locked:
            self.state_pill.configure(
                text=" LOCKED", style="PillLocked.TLabel",
                image=action_icon(self.style_mgr, "lock", "brass", 12),
            )
            dot_color = colors.get("brass", colors["warning"])
        elif readonly:
            self.state_pill.configure(
                text=" READ-ONLY", style="PillReadOnly.TLabel",
                image=action_icon(self.style_mgr, "shield", "fg_secondary", 12),
            )
            dot_color = colors["warning"]
        else:
            self.state_pill.configure(
                text=" UNLOCKED", style="PillUnlocked.TLabel",
                image=action_icon(self.style_mgr, "unlock", "accent", 12),
            )
            dot_color = colors["accent"]

        self.status_dot.configure(bg=colors["surface"])
        self.status_dot.delete("all")
        d = self.style_mgr.px(8)
        self.status_dot.create_oval(1, 1, d, d, fill=dot_color, outline="")

    def _recolor(self) -> None:
        """Apply the theme to the few widgets that ttk styles do not reach."""
        colors = self.style_mgr.get_colors()
        dress_window(self.root, self.style_mgr)
        self._paint_gap()
        inset = colors.get("inset", colors["bg_input"])
        tray_edge = colors["edge"] if self.style_mgr.flat else colors.get("hairline", colors["edge"])
        for tray in (self.tools_tray, self.session_tray):
            tray.configure(bg=inset, highlightbackground=tray_edge, highlightcolor=colors["accent"])
        self.table_frame.configure(bg=colors["bg_input"], highlightbackground=colors["edge"],
                                   highlightcolor=colors["accent"])
        for menu in (self.menu, self.context_menu):
            menu.configure(bg=colors["quiet"], fg=colors["fg"], activebackground=colors["selection_bg"],
                           activeforeground=colors["selection_fg"], font=self.style_mgr.get_font(),
                           bd=0, relief=tk.FLAT)
        for combo in (self.category_combo, self.tag_combo):
            popdown = combo.tk.call("ttk::combobox::PopdownWindow", combo)
            combo.tk.call(f"{popdown}.f.l", "configure", "-background", colors["bg_input"],
                          "-foreground", colors["fg"], "-selectbackground", colors["selection_bg"],
                          "-selectforeground", colors["selection_fg"])
        configure_tag_alternating_rows(self.table, colors)
        self._refresh_icons()
        self._sync_vault_chrome()
        self.vault_dial.redraw()
        self.locked_dial.redraw()
        self.details._recolor()

    @staticmethod
    def _scrollbar(bar: ttk.Scrollbar, first: str, last: str) -> None:
        """Show a scrollbar only when content extends past the viewport."""
        bar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            bar.grid_remove()
        else:
            bar.grid()

    def _build_statusbar(self) -> None:
        """Vault state, feedback with its countdown, and the auto-lock clock."""
        px = self.style_mgr.px
        card = GlassCard(self.root, self.style_mgr, pad=9)
        card.pack(fill=tk.X, side=tk.BOTTOM, padx=px(16), pady=(0, px(16)))
        bar = card.body
        self.lock_timer_label = ttk.Label(bar, style="Field.TLabel", width=19, anchor=tk.E)
        self.lock_timer_label.pack(side=tk.RIGHT)
        self.status_dot = tk.Canvas(bar, width=px(10), height=px(10), highlightthickness=0, bd=0,
                                    takefocus=False)
        self.status_dot.pack(side=tk.LEFT, padx=(px(4), px(6)))
        self.status_label = ttk.Label(bar, text="Ready", style="Hint.TLabel")
        self.status_label.pack(side=tk.LEFT, padx=(0, px(14)))
        ttk.Separator(bar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=(0, px(14)), pady=px(2))
        self.notice_label = ttk.Label(bar, style="Field.TLabel")
        self.notice_label.pack(side=tk.LEFT)
        self.countdown = tk.Canvas(bar, height=px(6), width=px(120), highlightthickness=0, bd=0,
                                   takefocus=False)

    def _notify(self, message: str, tone: str = "accent") -> None:
        """Show feedback in the status bar. A copy also shows when it expires."""
        if self._notice_timer:
            self.root.after_cancel(self._notice_timer)
            self._notice_timer = None
        self.countdown.pack_forget()
        colors = self.style_mgr.get_colors()
        self.notice_label.configure(text=message, foreground=colors[tone])
        if message:
            self._notice_timer = self.root.after(6000, self._notify, "")

    def _count_down(self, name: str) -> None:
        """Update the clipboard countdown until the copy expires."""
        remaining, total = self.clipboard.remaining(), self.clipboard.seconds
        if remaining <= 0:
            self._notify("Clipboard cleared.")
            return
        px, colors = self.style_mgr.px, self.style_mgr.get_colors()
        self.notice_label.configure(text=f"{name} copied. Clipboard clears in {math.ceil(remaining)} s",
                                    foreground=colors["accent"])
        self.countdown.configure(bg=colors["quiet"])
        self.countdown.delete("all")
        self.countdown.create_rectangle(0, 0, px(120) * remaining / total, px(6), outline="",
                                        fill=colors["accent"])
        self.countdown.pack(side=tk.LEFT, padx=px(12))
        self._notice_timer = self.root.after(200, self._count_down, name)

    def _sync_actions(self, event: tk.Event | None = None) -> None:
        """Avoid invalid actions when there is no selection or multiple rows."""
        selected = self._get_selected_credential_ids()
        count = len(selected)
        writable = self._writable()
        self.add_button.configure(state="normal" if writable else "disabled")
        self.favorite_action.state(["!disabled" if count and writable else "disabled"])
        self.selection_label.configure(text=f"{count} selected" if count else "")
        for button, allowed in zip(self.selection_buttons,
                                   (count == 1, writable and count == 1, writable and count > 0)):
            button.configure(state="normal" if allowed else "disabled")
        self._show_details(self._rows_by_id.get(selected[0]) if count == 1 else None, count)

    def _show_details(self, credential: Optional[Dict[str, Any]], count: int) -> None:
        """Fill the side panel, or explain why it is empty."""
        if credential:
            self._shown_id = credential["id"]
            self.details_hint.place_forget()
            self.details.show(credential)
            self.details.pack(fill=tk.BOTH, expand=True)
            return
        if self._shown_id is not None:
            self._shown_id = None
            self.details.clear()
            self.details.pack_forget()
        self.details_hint_text.configure(text=(
            f"{count} entries are selected. Pick one to see it here." if count
            else "Pick an entry to see its username, password and notes."))
        self.details_hint.place(relx=.5, rely=.45, anchor=tk.CENTER)

    def _decrypt_selected(self) -> str:
        """Password of the entry in the side panel, decrypted at this moment."""
        if self._shown_id is None or not is_vault_unlocked():
            return ""
        success, message, credential = get_credential(self._shown_id, decrypt=True)
        if not success or not credential:
            messagebox.showerror("Password not available", message)
            return ""
        return credential.pop("password", "")

    def _bind_events(self) -> None:
        """Binds keyboard shortcuts and window events."""
        # Shortcuts
        self.root.bind("<Control-n>", lambda e: self._on_add())
        self.root.bind("<Control-N>", lambda e: self._on_add())
        self.root.bind("<Control-f>", lambda e: self._focus_search())
        self.root.bind("<Control-F>", lambda e: self._focus_search())
        self.root.bind("<Control-e>", lambda e: self._on_edit())
        self.root.bind("<Control-E>", lambda e: self._on_edit())
        self.table.bind("<Delete>", lambda e: self._on_delete())
        self.root.bind("<Control-b>", lambda e: self._on_backup_restore())
        self.root.bind("<Control-B>", lambda e: self._on_backup_restore())
        self.root.bind("<Control-comma>", lambda e: self._on_settings())
        self.root.bind("<Control-l>", lambda e: self._on_lock())
        self.root.bind("<Control-L>", lambda e: self._on_lock())
        self.root.bind("<Control-h>", lambda e: self._on_health())
        self.root.bind("<Control-H>", lambda e: self._on_health())
        self.root.bind("<Control-g>", lambda e: self._on_generator())
        self.root.bind("<Control-G>", lambda e: self._on_generator())
        self.root.bind("<F5>", lambda e: self._refresh_table())
        self.root.bind("<F1>", lambda e: self._on_shortcuts())
        self.root.bind("<F10>", lambda e: self._open_menu())
        
        # Window close
        self.root.protocol("WM_DELETE_WINDOW", self._on_exit)
        
        # The default bind tags of a Toplevel do not include the root window.
        # The interpreter's "all" tag also receives events from editor fields,
        # settings and detail windows, without monitoring any other application.
        for sequence in ("<Motion>", "<KeyPress>", "<KeyRelease>", "<ButtonPress>", "<MouseWheel>"):
            self.root.bind_all(sequence, self._record_activity, add="+")

    def _check_auth(self) -> None:
        """Checks authentication state and prompts if needed."""
        auth_dialog = None
        if not is_vault_initialized():
            # First time - initialize vault
            auth_dialog = AuthDialog(self.root, self.style_mgr, mode="init")
            self.root.wait_window(auth_dialog)
            
            if auth_dialog.result != "success":
                # User cancelled - exit app
                self.root.destroy()
                return
        
        if not is_vault_unlocked():
            # Unlock vault
            auth_dialog = AuthDialog(self.root, self.style_mgr, mode="unlock",
                                     reason=self._auth_reason)
            self.root.wait_window(auth_dialog)
            
            if auth_dialog.result != "success":
                # User cancelled - exit app
                self.root.destroy()
                return
        
        # Vault is unlocked - load data
        self._auth_reason = ""
        self._refresh_table()
        self.search_entry.focus_set()
        if auth_dialog is not None and auth_dialog.notice:
            messagebox.showwarning("Vault upgraded", auth_dialog.notice)
    
    def _refresh_table(self) -> None:
        """Refreshes the credential table."""
        self._cancel_search()
        if not is_vault_unlocked():
            self._clear_workspace()
            return
        self._workspace_locked = False
        configure_tag_alternating_rows(self.table, self.style_mgr.get_colors())
        
        credentials = list_credentials(**self._filter_options())

        # Cache for sorting
        self.credentials_cache = credentials
        selected = set(self._get_selected_credential_ids())
        
        # Apply sorting if active
        if self.current_sort_column:
            credentials = self._apply_sorting(credentials)
        
        self._render_rows(credentials)
        self.table.selection_set([item for item in self.table.get_children()
                                  if int(self.table.item(item, "values")[0]) in selected])
        self._update_filter_dropdowns()
        self._update_status()
        self._sync_vault_chrome()

    def _filter_options(self) -> dict[str, str | bool | None]:
        """Translate current UI controls to the existing list filters."""
        category, tag = self.category_var.get(), self.tag_var.get()
        return {
            "category": None if category == "All" else category,
            "tag": None if tag == "All" else tag,
            "favorite_only": self.favorites_only,
            "search_query": self.search_var.get().strip() or None,
        }

    def _render_rows(self, credentials: List[Dict[str, Any]]) -> None:
        """Present the current metadata page, including drawn glyphs and empty states."""
        self.table.delete(*self.table.get_children())
        self._rows_by_id = {cred["id"]: cred for cred in credentials}
        self.empty_panel.place_forget()
        self.locked_panel.place_forget()
        self.view_title.configure(text="Favorites" if self.favorites_only else "My vault")
        self._sync_favorite_button_icon()
        for key, title in self.headings.items():
            if self.current_sort_column == key:
                title += "  ↓" if self.current_sort_reverse else "  ↑"
            self.table.heading(key, text=title)
        for i, cred in enumerate(credentials):
            tags = [tag.strip() for tag in (cred.get("tags") or "").split(",") if tag.strip()]
            glyph = service_icon(self.style_mgr, cred["service_name"], cred.get("category") or "", size=20)
            self.table.insert("", tk.END, image=glyph, values=(
                cred["id"], cred["service_name"], cred["username"], cred["category"],
                ", ".join(tags), short_time(cred["updated_at"]), "★" if cred.get("favorite") else "",
            ), tags=("odd" if i % 2 else "even",))
        if not credentials:
            filtered = (self.search_var.get().strip() or self.category_var.get() != "All"
                        or self.tag_var.get() != "All" or self.favorites_only)
            title = "No matching items" if filtered else "Your vault is empty"
            hint = ("Try a different search or reset your filters." if filtered else
                    "Add your first credential. Its password is encrypted before it is saved.")
            if (self.favorites_only and not self.search_var.get().strip()
                    and self.category_var.get() == "All" and self.tag_var.get() == "All"):
                hint = "No favorites yet. Choose Show all to clear the filters."
            if not filtered and self.config.get("read_only_mode", False):
                hint = "Read-only mode is on."
            emblem = "search" if filtered else "key"
            self.empty_emblem.configure(image=action_icon(self.style_mgr, emblem, "accent", 30))
            self.empty_title.configure(text=title)
            self.empty_hint.configure(text=hint)
            self.empty_action.configure(
                text="Reset filters" if filtered else "Add credential",
                style="Quiet.TButton" if filtered else "Action.TButton",
                command=self._show_all if filtered else self._on_add,
                state="normal" if filtered or self._writable() else "disabled",
            )
            self.empty_panel.place(relx=0.5, rely=0.54, anchor=tk.CENTER)
        self._sync_actions()

    def _update_filter_dropdowns(self) -> None:
        """Updates the category and tag filter dropdowns."""
        # Categories
        categories = ["All"] + Credentials.get_all_categories()
        self.category_combo['values'] = categories
        
        # Tags
        tags = ["All"] + Credentials.get_all_tags()
        self.tag_combo['values'] = tags
    
    def _apply_sorting(self, credentials: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Applies sorting to credentials list."""
        if not self.current_sort_column:
            return credentials
        
        # Map column names to credential keys
        key_map = {
            "id": "id",
            "service": "service_name",
            "username": "username",
            "category": "category",
            "tags": "tags",
            "updated": "updated_at",
            "favorite": "favorite",
        }
        
        sort_key = key_map.get(self.current_sort_column, "id")
        
        def value(credential: Dict[str, Any]) -> Any:
            raw = credential.get(sort_key)
            return raw if raw is not None else ""

        return sorted(credentials, key=value, reverse=self.current_sort_reverse)
    
    def _sort_column(self, column: str) -> None:
        """Sorts the table by column."""
        # Toggle reverse if same column
        if self.current_sort_column == column:
            self.current_sort_reverse = not self.current_sort_reverse
        else:
            self.current_sort_column = column
            self.current_sort_reverse = False
        
        # Refresh table with sorting
        self._refresh_table()
    
    def _record_activity(self, event: tk.Event) -> None:
        """Only genuine input in the unlocked UI renews the idle timer."""
        if is_vault_unlocked():
            reset_idle_timer()

    def _cancel_search(self) -> None:
        """Prevent a stale delayed search from reloading a reset or locked view."""
        if self.search_debounce_timer:
            self.root.after_cancel(self.search_debounce_timer)
            self.search_debounce_timer = None

    def _focus_results(self) -> None:
        """Move directly from the search field to the first matching row."""
        self._refresh_table()
        rows = self.table.get_children()
        if rows:
            self.table.focus_set()
            self.table.focus(rows[0])
            self.table.selection_set(rows[0])
            self.table.see(rows[0])

    def _reset_filters(self) -> None:
        self.favorites_only = False
        self.category_var.set("All")
        self.tag_var.set("All")
        self.search_var.set("")
        self._cancel_search()

    def _open_row(self, event: tk.Event) -> None:
        """A double-click on a heading or blank space must not open details."""
        if self.table.identify_row(event.y):
            self._on_view_details()

    def _open_selection_menu(self, event: tk.Event) -> None:
        """Provide keyboard access to the same actions as a right-click."""
        selected = self.table.selection()
        if selected:
            self.table.see(selected[0])
            bounds = self.table.bbox(selected[0])
            if not bounds:
                return
            x, y, _, height = bounds
            self.context_menu.post(self.table.winfo_rootx() + x,
                                   self.table.winfo_rooty() + y + height)

    def _writable(self) -> bool:
        """State for controls. _can_write() repeats the check and explains it."""
        return not self._workspace_locked and not self.config.get("read_only_mode", False)

    def _can_write(self) -> bool:
        """Recheck permissions after modal prompts and for older detail windows."""
        if not is_vault_unlocked():
            return False
        if self.config.get("read_only_mode", False):
            messagebox.showwarning("Read-Only Mode", "Editing is disabled in read-only mode.")
            return False
        return True

    def _copy_password(self, password: str, parent: tk.Widget) -> None:
        """Schedule expiry on the application before opening a nested message loop."""
        if not is_vault_unlocked() or not password:
            return
        try:
            self.clipboard.copy(password, self.config.get("clipboard_auto_clear_seconds", 30))
        except (OSError, ValueError, tk.TclError):
            messagebox.showerror("Copy failed", "Clipboard unavailable. Please try again.",
                                 parent=parent)
            return
        finally:
            # Never keep the copied password in a callback or notification.
            del password
        self._announce_copy("Password", parent)

    def _announce_copy(self, name: str, parent: tk.Misc) -> None:
        """Confirm a copy, and keep the expiry visible in the main window."""
        seconds = self.config.get("clipboard_auto_clear_seconds", 30)
        until = f" Clipboard clears in {seconds} s." if seconds else " Automatic clearing is off."
        messagebox.showinfo("Copied", f"{name} copied.{until}", parent=parent)
        if seconds:
            if self._notice_timer:
                self.root.after_cancel(self._notice_timer)
            self._count_down(name)

    def _copy_text(self, text: str, name: str, parent: tk.Misc) -> None:
        """Copy a username with the same expiry as a password."""
        if not is_vault_unlocked() or not text:
            return
        try:
            self.clipboard.copy(text, self.config.get("clipboard_auto_clear_seconds", 30))
        except (OSError, ValueError, tk.TclError):
            messagebox.showerror("Copy failed", "Clipboard unavailable. Please try again.", parent=parent)
            return
        self._announce_copy(name, parent)

    def _clear_workspace(self) -> None:
        """Drop the last query, rows and auxiliary metadata before reauthentication."""
        self.clipboard.clear()
        # Any window may still be open when the idle timer fires.
        for child in self.root.winfo_children():
            if isinstance(child, (DetailDialog, AddEditDialog, GlassDialog)):
                child.destroy()
        self._reset_filters()
        self._workspace_locked = True
        self.view_title.configure(text="My vault")
        self._sync_favorite_button_icon()
        self.credentials_cache.clear()
        self._rows_by_id.clear()
        self._notify("")
        self.table.delete(*self.table.get_children())
        self.context_menu.unpost()
        self.menu.unpost()
        self.empty_panel.place_forget()
        self.locked_panel.place(relx=0.5, rely=0.52, anchor=tk.CENTER)
        for combo in (self.category_combo, self.tag_combo):
            # Close a posted dropdown too, since an idle lock can occur while
            # its pop-up still shows the previous tag or category list.
            if combo.instate(["pressed"]):
                combo.tk.call("ttk::combobox::Unpost", combo)
            combo.configure(values=())
        self.lock_timer_label.configure(text="")
        self._sync_actions()
        self._sync_vault_chrome()
        self._update_status("Vault locked")

    def _on_search_change(self, *args: str) -> None:
        """Debounce typing while allowing filters and Enter to apply immediately."""
        self._cancel_search()
        self.search_debounce_timer = self.root.after(300, self._refresh_table)
    
    def _focus_search(self) -> None:
        """Focuses the search box."""
        self.search_entry.focus_set()
        self.search_entry.selection_range(0, tk.END)

    def _show_all(self) -> None:
        """Reset all filters, leaving the user's sort in place."""
        self._reset_filters()
        self._refresh_table()

    def _show_favorites(self) -> None:
        """Show favorites while preserving the current search and filters."""
        self.favorites_only = True
        self._refresh_table()

    def _toggle_favorites(self) -> None:
        """Toggle the favorites filter without clearing the current search."""
        self.favorites_only = not self.favorites_only
        self._refresh_table()

    def _show_context_menu(self, event) -> None:
        """Shows context menu on right-click."""
        # Select row under cursor
        row_id = self.table.identify_row(event.y)
        if row_id:
            if row_id not in self.table.selection():
                self.table.selection_set(row_id)
            self.context_menu.post(event.x_root, event.y_root)
    
    def _get_selected_credential_ids(self) -> List[int]:
        """Returns list of selected credential IDs."""
        selected_items = self.table.selection()
        ids = []
        for item in selected_items:
            values = self.table.item(item, "values")
            if values:
                ids.append(int(values[0]))
        return ids
    
    def _on_add(self) -> None:
        """Handles Add button click."""
        if not is_vault_unlocked():
            messagebox.showerror("Error", "Vault is locked. Unlock to add credentials.")
            return
        
        if self.config.get("read_only_mode", False):
            messagebox.showwarning("Read-Only Mode", "Editing is disabled in read-only mode.")
            return
        
        dialog = AddEditDialog(self.root, self.style_mgr)
        self.root.wait_window(dialog)
        
        if dialog.result == "saved":
            self._refresh_table()
            self._select(dialog.saved_id)
            self._notify("Credential saved.")
    
    def _select(self, cred_id: Optional[int]) -> None:
        """Select one entry by ID if the current filters show it."""
        for item in self.table.get_children():
            if int(self.table.item(item, "values")[0]) == cred_id:
                self.table.selection_set(item)
                self.table.focus(item)
                self.table.see(item)

    def _on_edit(self) -> None:
        """Handles Edit button click."""
        if not is_vault_unlocked():
            messagebox.showerror("Error", "Vault is locked. Unlock to edit credentials.")
            return
        
        if self.config.get("read_only_mode", False):
            messagebox.showwarning("Read-Only Mode", "Editing is disabled in read-only mode.")
            return
        
        ids = self._get_selected_credential_ids()
        if not ids:
            messagebox.showwarning("No Selection", "Please select a credential to edit.")
            return
        
        if len(ids) > 1:
            messagebox.showwarning("Multiple Selection", "Please select only one credential to edit.")
            return
        
        # Get credential data
        success, msg, credential = get_credential(ids[0], decrypt=False)
        if not success or not credential:
            messagebox.showerror("Error", f"Failed to load credential: {msg}")
            return
        
        dialog = AddEditDialog(self.root, self.style_mgr, credential=credential)
        self.root.wait_window(dialog)
        
        if dialog.result == "saved":
            self._refresh_table()
    
    def _on_delete(self) -> None:
        """Handles Delete button click."""
        if not is_vault_unlocked():
            messagebox.showerror("Error", "Vault is locked. Unlock to delete credentials.")
            return
        
        if self.config.get("read_only_mode", False):
            messagebox.showwarning("Read-Only Mode", "Editing is disabled in read-only mode.")
            return
        
        ids = self._get_selected_credential_ids()
        if not ids:
            messagebox.showwarning("No Selection", "Please select credential(s) to delete.")
            return
        
        count = len(ids)
        entry = self._rows_by_id.get(ids[0])
        name = f'"{entry["service_name"]}"' if count == 1 and entry else f"{count} credentials"
        if not messagebox.askyesno("Delete for good?", f"{name} will be removed from the vault. "
                                   "This cannot be undone.", accept="Delete"):
            return
        
        # Delete credentials
        for cred_id in ids:
            if not self._can_write():
                return
            success, msg = delete_credential(cred_id)
            if not success:
                messagebox.showerror("Error", f"Failed to delete credential {cred_id}: {msg}")
        
        self._refresh_table()
        self._notify("Deleted.")
    
    def _on_view_details(self) -> None:
        """Handles View Details action."""
        if not is_vault_unlocked():
            messagebox.showerror("Error", "Vault is locked. Unlock to view details.")
            return
        
        ids = self._get_selected_credential_ids()
        if not ids:
            messagebox.showwarning("No Selection", "Please select a credential to view.")
            return
        
        if len(ids) > 1:
            messagebox.showwarning("Multiple Selection", "Please select only one credential to view.")
            return
        
        editable = not self.config.get("read_only_mode", False)
        dialog = DetailDialog(
            self.root, self.style_mgr, ids[0], on_copy=self._copy_password,
            on_edit=(lambda: self._edit_credential_by_id(ids[0])) if editable else None,
            on_delete=(lambda: self._delete_credential_by_id(ids[0])) if editable else None,
            on_favorite_toggle=(lambda: self._toggle_favorite_by_id(ids[0])) if editable else None,
        )
        self.root.wait_window(dialog)
        if is_vault_unlocked():
            self._refresh_table()
    
    def _on_copy_password(self) -> None:
        """Handles Copy Password action."""
        if not is_vault_unlocked():
            messagebox.showerror("Error", "Vault is locked. Unlock to copy passwords.")
            return
        
        ids = self._get_selected_credential_ids()
        if not ids:
            messagebox.showwarning("No Selection", "Please select a credential to copy password.")
            return
        
        if len(ids) > 1:
            messagebox.showwarning("Multiple Selection", "Please select only one credential to copy password.")
            return
        
        # Get password
        success, msg, credential = get_credential(ids[0], decrypt=True)
        if not success or not credential:
            messagebox.showerror("Error", f"Failed to decrypt password: {msg}")
            return
        
        self._copy_password(credential.pop("password", ""), self.root)
    
    def _on_toggle_favorite(self) -> None:
        """Handles Toggle Favorite action."""
        if not is_vault_unlocked():
            messagebox.showerror("Error", "Vault is locked. Unlock to toggle favorites.")
            return
        
        if self.config.get("read_only_mode", False):
            messagebox.showwarning("Read-Only Mode", "Editing is disabled in read-only mode.")
            return
        
        ids = self._get_selected_credential_ids()
        if not ids:
            messagebox.showwarning("No Selection", "Please select credential(s) to toggle favorite.")
            return
        
        for cred_id in ids:
            if not self._can_write():
                return
            success, msg = toggle_favorite(cred_id)
            if not success:
                messagebox.showerror("Error", f"Failed to toggle favorite: {msg}")
        
        self._refresh_table()
    
    def _edit_credential_by_id(self, cred_id: int) -> None:
        """Helper to edit a credential by ID."""
        if not self._can_write():
            return
        success, msg, credential = get_credential(cred_id, decrypt=False)
        if not success or not credential:
            messagebox.showerror("Error", f"Failed to load credential: {msg}")
            return
        
        dialog = AddEditDialog(self.root, self.style_mgr, credential=credential)
        self.root.wait_window(dialog)
    
    def _delete_credential_by_id(self, cred_id: int) -> None:
        """Helper to delete a credential by ID."""
        if not self._can_write():
            return
        confirm = messagebox.askyesno("Delete for good?", "This credential will be removed from the "
                                      "vault. This cannot be undone.", accept="Delete")
        if confirm and self._can_write():
            delete_credential(cred_id)
    
    def _toggle_favorite_by_id(self, cred_id: int) -> None:
        """Helper to toggle favorite by ID."""
        if self._can_write():
            toggle_favorite(cred_id)
    
    def _on_lock(self) -> None:
        """Handles Lock action."""
        if is_vault_unlocked():
            lock_vault()
            self._clear_workspace()
            self._auth_reason = "Vault locked. Enter your master password to open it again."
            
            # Prompt to unlock
            self._check_auth()
    
    def _on_settings(self) -> None:
        """Handles Settings action."""
        dialog = SettingsDialog(self.root, self.style_mgr, on_apply=self._apply_settings)
        self.root.wait_window(dialog)
    
    def _apply_settings(self) -> None:
        """Applies settings changes."""
        # Reload config
        self.config = get_config()
        
        # Reapply theme
        theme = self.config.get("theme", "dark")
        density = self.config.get("table_density", "comfortable")
        self.style_mgr.apply_theme(theme, density)
        
        self._recolor()
        # Refresh table to apply density
        self._refresh_table()
    
    def _on_backup_restore(self) -> None:
        """Handles Backup/Restore action."""
        if not is_vault_unlocked():
            return
        dialog = BackupRestoreDialog(self.root, self.style_mgr)
        self.root.wait_window(dialog)
        
        # Refresh in case restore was performed
        self._refresh_table()
    
    def _on_diagnostics(self) -> None:
        """Handles Diagnostics action."""
        dialog = DiagnosticsDialog(self.root, self.style_mgr)
        self.root.wait_window(dialog)
    
    def _open_menu(self) -> None:
        """Post the menu under its button, for the mouse and for F10."""
        if is_vault_unlocked():
            button = self.menu_button
            self.menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
    
    def _on_generator(self) -> None:
        """Opens the generator without touching the vault."""
        if is_vault_unlocked():
            dialog = GeneratorDialog(self.root, self.style_mgr, self._copy_password)
            self.root.wait_window(dialog)
    
    def _on_health(self) -> str:
        """Reviews strength and reuse, then opens the item to change."""
        if is_vault_unlocked():
            dialog = HealthDialog(self.root, self.style_mgr,
                                  editable=not self.config.get("read_only_mode", False))
            self.root.wait_window(dialog)
            if dialog.result is not None and is_vault_unlocked():
                self._edit_credential_by_id(dialog.result)
                if is_vault_unlocked():
                    self._refresh_table()
        return "break"

    def _on_shortcuts(self) -> None:
        """Lists every keyboard shortcut."""
        px = self.style_mgr.px
        dialog = GlassDialog(self.root, self.style_mgr, "Keyboard shortcuts", "Keyboard shortcuts")
        grid = ttk.Frame(dialog.body)
        grid.pack(fill=tk.X, pady=px(12))
        grid.columnconfigure(0, weight=1)
        for row, (action, keys) in enumerate(SHORTCUTS):
            ttk.Label(grid, text=action).grid(row=row, column=0, sticky=tk.W, pady=px(2), padx=(0, px(40)))
            ttk.Label(grid, text=keys, style="Field.TLabel").grid(row=row, column=1, sticky=tk.E)
        close = ttk.Button(dialog.body, text="Close", command=dialog.close)
        close.pack(anchor=tk.E)
        dialog.present(focus=close)
        self.root.wait_window(dialog)
    
    def _on_about(self) -> None:
        """Handles About action."""
        dialog = GlassDialog(self.root, self.style_mgr, "About", f"PassKey {__version__}",
                             "Offline password manager. A learning project without an external "
                             "security audit.")
        for text in ("Passwords: Fernet (AES-128-CBC with HMAC-SHA256)",
                     "Key: PBKDF2-HMAC-SHA256, 600,000 iterations",
                     "Not encrypted: service names, usernames, categories, tags and notes"):
            ttk.Label(dialog.body, text=text, wraplength=self.style_mgr.px(420)).pack(
                anchor=tk.W, pady=(self.style_mgr.px(8), 0))
        close = ttk.Button(dialog.body, text="Close", command=dialog.close)
        close.pack(anchor=tk.E, pady=(self.style_mgr.px(16), 0))
        dialog.present(focus=close)
        self.root.wait_window(dialog)
    
    def _on_exit(self) -> None:
        """Handles window close/exit."""
        if self.config.get("confirm_on_exit", True):
            confirm = messagebox.askyesno("Close PassKey?", "The vault is locked and the last copied password is cleared.",
                                          accept="Close")
            if not confirm:
                return
        
        self.clipboard.clear(retries=0)

        # Save window geometry
        geometry = self.root.geometry()
        # Parse geometry string: "widthxheight+x+y"
        parts = geometry.replace("+", " ").replace("x", " ").split()
        if len(parts) == 4:
            self.config.set("window_width", int(parts[0]))
            self.config.set("window_height", int(parts[1]))
            self.config.set("window_x", int(parts[2]))
            self.config.set("window_y", int(parts[3]))
            save_config()
        
        # Lock vault
        if is_vault_unlocked():
            lock_vault()
        
        self.root.destroy()
    
    def _start_idle_checker(self) -> None:
        """Starts the idle timeout checker."""
        self._check_idle()
    
    def _check_idle(self) -> None:
        """Checks idle timeout and auto-locks if needed."""
        if is_vault_unlocked():
            idle_timeout_minutes = self.config.get("idle_timeout_minutes", 10)
            
            if check_idle_timeout(idle_timeout_minutes):
                # Vault was auto-locked
                self._clear_workspace()
                self._auth_reason = (f"Locked after {idle_timeout_minutes} min without activity. "
                                     "Unsaved changes were discarded.")
                
                # Prompt to unlock
                self._check_auth()
                if not is_vault_unlocked():
                    # Canceling the prompt destroyed the root window.
                    return
            else:
                # Update countdown
                idle_seconds = get_session().get_idle_seconds()
                remaining_seconds = (idle_timeout_minutes * 60) - idle_seconds
                
                if remaining_seconds > 0:
                    minutes = int(remaining_seconds // 60)
                    seconds = int(remaining_seconds % 60)
                    urgent = remaining_seconds < 60
                    self.lock_timer_label.config(
                        text=f"Auto-lock in {minutes:02d}:{seconds:02d}",
                        foreground=self.style_mgr.get_colors()["warning" if urgent else "fg"])
                else:
                    self.lock_timer_label.config(text="")
        else:
            self.lock_timer_label.config(text="")
        
        # Schedule next check (every second)
        self.idle_check_timer = self.root.after(1000, self._check_idle)
    
    def _update_status(self, message: str = "") -> None:
        """Updates the status bar."""
        if message:
            status_text = message
        else:
            if is_vault_unlocked():
                count = len(self.credentials_cache)
                mode = "Read-only" if self.config.get("read_only_mode", False) else "Unlocked"
                status_text = f"{mode}   ·   {count} credential{'' if count == 1 else 's'}"
            else:
                status_text = "Locked"
        
        self.status_label.config(text=status_text)
    
    def run(self) -> None:
        """Runs the application main loop."""
        logger.info("Starting PassKey GUI...")
        self.root.mainloop()


# ============================================================================
# ENTRY POINT
# ============================================================================

def main() -> None:
    """Main entry point for the GUI application."""
    enable_dpi_awareness()
    PassKeyApp().run()


if __name__ == "__main__":
    main()
