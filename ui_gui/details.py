"""One credential, shown in the side panel of the vault and in the details dialog."""

import tkinter as tk
from tkinter import ttk
from typing import TYPE_CHECKING, Any, Callable

from .glass import mix

if TYPE_CHECKING:
    from .styles import StyleManager

MASK = "•" * 12
NOTES_WARNING = ("Notes are saved as plain text in the vault file. "
                 "Do not keep passwords, PINs or recovery codes here.")


def short_time(timestamp: str) -> str:
    """2026-12-20T09:30:00Z becomes 2026-12-20 09:30."""
    return timestamp[:16].replace("T", " ")


class CredentialView(ttk.Frame):
    """
    Show metadata at once and decrypt the password only on request.

    Args:
        parent: Parent widget.
        styles: StyleManager instance.
        get_password: Returns the decrypted password, or "" if it is unavailable.
        copy_password: Called by the password Copy button.
        copy_username: Called with the username by its Copy button.
    """

    def __init__(self, parent: tk.Misc, styles: "StyleManager", get_password: Callable[[], str],
                 copy_password: Callable[[], None], copy_username: Callable[[str], None]) -> None:
        super().__init__(parent)
        self.styles, self.get_password = styles, get_password
        self._letter = ""
        px = styles.px

        head = ttk.Frame(self)
        head.pack(fill=tk.X)
        self.tile = tk.Canvas(head, width=px(44), height=px(44), highlightthickness=0, bd=0,
                              takefocus=False)
        self.tile.pack(side=tk.LEFT, padx=(0, px(12)), anchor=tk.N)
        names = ttk.Frame(head)
        names.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.service_label = ttk.Label(names, style="Title.TLabel", justify=tk.LEFT)
        self.service_label.pack(anchor=tk.W)
        self.category_label = ttk.Label(names, style="Hint.TLabel")
        self.category_label.pack(anchor=tk.W)
        names.bind("<Configure>", lambda event: self.service_label.configure(wraplength=event.width))

        self.username_var, self.password_var = tk.StringVar(self), tk.StringVar(self)
        row = self._row("Username")
        self.username_copy = ttk.Button(row, text="Copy", style="Small.TButton",
                                        command=lambda: copy_username(self.username_var.get()))
        self.username_copy.pack(side=tk.RIGHT)
        self._value(self.username_var)
        row = self._row("Password")
        self.password_copy = ttk.Button(row, text="Copy", style="Small.TButton", command=copy_password)
        self.password_copy.pack(side=tk.RIGHT)
        self.reveal_button = ttk.Button(row, text="Show", style="Small.TButton",
                                        command=self.toggle_password)
        self.reveal_button.pack(side=tk.RIGHT, padx=(0, px(6)))
        self.password_entry = self._value(self.password_var, "monospace")

        self.tags_block = ttk.Frame(self)
        ttk.Label(self.tags_block, text="Tags", style="Small.TLabel").pack(anchor=tk.W)
        self.tags_label = ttk.Label(self.tags_block, justify=tk.LEFT)
        self.tags_label.pack(anchor=tk.W)

        self.times_label = ttk.Label(self, style="Small.TLabel")
        self.times_label.pack(side=tk.BOTTOM, anchor=tk.W, pady=(px(10), 0))
        self.notes_block = ttk.Frame(self)
        ttk.Label(self.notes_block, text="Notes", style="Small.TLabel").pack(anchor=tk.W)
        self.notes_hint = ttk.Label(self.notes_block, text="Saved as plain text, not encrypted.",
                                    style="Warning.TLabel")
        self.notes_hint.pack(side=tk.BOTTOM, anchor=tk.W, pady=(px(4), 0))
        self.notes_text = tk.Text(self.notes_block, height=3, width=20, wrap=tk.WORD, relief=tk.FLAT,
                                  bd=0, highlightthickness=1, padx=px(9), pady=px(7),
                                  font=styles.get_font(), takefocus=False, state=tk.DISABLED)
        self.notes_text.pack(fill=tk.BOTH, expand=True, pady=(px(4), 0))
        self.bind("<<ThemeChanged>>", self._recolor)
        self._recolor()

    def _row(self, title: str) -> ttk.Frame:
        row = ttk.Frame(self)
        row.pack(fill=tk.X, pady=(self.styles.px(14), self.styles.px(4)))
        ttk.Label(row, text=title, style="Small.TLabel").pack(side=tk.LEFT, anchor=tk.S)
        return row

    def _value(self, variable: tk.StringVar, font: str = "default") -> ttk.Entry:
        """A read-only field, so long values can be scrolled with the keyboard."""
        entry = ttk.Entry(self, textvariable=variable, state="readonly", style="Value.TEntry",
                          font=self.styles.get_font(font), width=18)
        entry.pack(fill=tk.X)
        return entry

    def _recolor(self, event: tk.Event | None = None) -> None:
        colors, px = self.styles.get_colors(), self.styles.px
        self.notes_text.configure(bg=colors["bg_input"], fg=colors["fg"],
                                  highlightbackground=colors["edge"], highlightcolor=colors["accent"])
        tones = (colors["accent"], colors["warning"], colors["success"], colors["border"])
        tone = tones[sum(map(ord, self._letter)) % len(tones)] if self._letter else colors["edge"]
        self.tile.configure(bg=colors["surface"])
        self.tile.delete("all")
        self.tile.create_oval(1, 1, px(44) - 2, px(44) - 2, outline=tone, width=max(1, px(1.5)),
                              fill=mix(colors["bg_input"], tone, 0 if self.styles.flat else .18))
        self.tile.create_text(px(22), px(22), text=self._letter, fill=colors["fg"],
                              font=self.styles.get_font("title"))

    def show(self, credential: dict[str, Any]) -> None:
        """Fill the view with metadata. The password stays hidden and encrypted."""
        px = self.styles.px
        self.hide_password()
        self._letter = credential["service_name"][:1].upper()
        star = "★  " if credential.get("favorite") else ""
        self.service_label.configure(text=star + credential["service_name"])
        self.category_label.configure(text=credential.get("category") or "Other")
        self.username_var.set(credential.get("username") or "")
        self.username_copy.configure(state="normal" if credential.get("username") else "disabled")
        updated = f"Updated {short_time(credential.get('updated_at') or '')}"
        self.times_label.configure(text=updated)

        tags = [tag.strip() for tag in (credential.get("tags") or "").split(",") if tag.strip()]
        self.tags_block.pack_forget()
        if tags:
            self.tags_label.configure(text="   ".join("#" + tag for tag in tags))
            self.tags_block.pack(fill=tk.X, pady=(px(14), 0))
        notes = credential.get("notes") or ""
        self.notes_block.pack_forget()
        self.notes_text.configure(state=tk.NORMAL)
        self.notes_text.delete("1.0", tk.END)
        self.notes_text.insert("1.0", notes)
        self.notes_text.configure(state=tk.DISABLED)
        if notes:
            self.notes_block.pack(fill=tk.BOTH, expand=True, pady=(px(14), 0))
        self._recolor()

    def clear(self) -> None:
        """Forget every value that was on screen."""
        self.show({"service_name": "", "category": " "})
        self.times_label.configure(text="")

    def hide_password(self) -> None:
        """Replace the plaintext with a mask of fixed length."""
        self.password_var.set(MASK)
        self.reveal_button.configure(text="Show")

    def toggle_password(self) -> None:
        """Decrypt on demand, or hide the password again."""
        if self.password_var.get() != MASK:
            self.hide_password()
            return
        password = self.get_password()
        if password:
            self.password_var.set(password)
            self.reveal_button.configure(text="Hide")
