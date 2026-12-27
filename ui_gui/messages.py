"""Themed replacement for the parts of ``tkinter.messagebox`` that the app uses.

Function names and return values match the standard module. The difference is
``showinfo``: it reports success inside the window and never blocks the keyboard.
"""

import tkinter as tk
from tkinter import ttk

from .glass import GlassDialog


def _window(parent: tk.Misc | None) -> tk.Misc:
    """Fall back to the main window if the requested one was closed by a lock."""
    if parent is not None and parent.winfo_exists():
        return parent.winfo_toplevel()
    return tk._get_default_root("show a message")


class MessageDialog(GlassDialog):
    """One message with one or two actions. Escape always takes the safe one."""

    def __init__(self, parent: tk.Misc, title: str, message: str, tone: str,
                 accept: str = "OK", reject: str = "") -> None:
        super().__init__(parent, parent.nametowidget(".").passkey_styles, title)
        self.result = False
        px = self.styles.px
        ttk.Label(self.body, text=title, style="Title.TLabel",
                  foreground=self.styles.get_colors()[tone]).pack(anchor=tk.W)
        ttk.Label(self.body, text=message, wraplength=px(400), justify=tk.LEFT).pack(
            anchor=tk.W, pady=(px(8), px(18)))
        self.buttons = ttk.Frame(self.body)
        self.buttons.pack(side=tk.BOTTOM, fill=tk.X)
        dangerous = bool(reject)
        yes = ttk.Button(self.buttons, text=accept, command=self._accept,
                         style="Danger.TButton" if dangerous else "Action.TButton")
        yes.pack(side=tk.RIGHT)
        no = None
        if reject:
            no = ttk.Button(self.buttons, text=reject, command=self.close, style="Quiet.TButton")
            no.pack(side=tk.RIGHT, padx=(0, px(8)))
        for button in filter(None, (yes, no)):
            button.bind("<Return>", lambda event: event.widget.invoke())
        self.present(focus=no or yes, width=px(380))

    def _accept(self) -> None:
        self.result = True
        self.close()


class PasswordPrompt(GlassDialog):
    """Ask for a password without echoing it."""

    def __init__(self, parent: tk.Misc, title: str, message: str) -> None:
        super().__init__(parent, parent.nametowidget(".").passkey_styles, title, title, message)
        px = self.styles.px
        self.result: str | None = None
        self.entry = ttk.Entry(self.body, show="*", width=34)
        self.entry.pack(fill=tk.X, pady=px(14))
        self.entry.bind("<Return>", lambda event: self._accept())
        row = ttk.Frame(self.body)
        row.pack(fill=tk.X)
        ttk.Button(row, text="Continue", style="Action.TButton", command=self._accept).pack(side=tk.RIGHT)
        ttk.Button(row, text="Cancel", command=self.close).pack(side=tk.RIGHT, padx=(0, px(8)))
        self.present(focus=self.entry)

    def _accept(self) -> None:
        self.result = self.entry.get() or None
        self.close()


def _ask(parent: tk.Misc | None, *args: str) -> bool:
    window = _window(parent)
    dialog = MessageDialog(window, *args)
    window.wait_window(dialog)
    return dialog.result


def showinfo(title: str, message: str, parent: tk.Misc | None = None) -> None:
    """Report success in the window that asked for it, without interrupting."""
    _window(parent).notify(message)


def showwarning(title: str, message: str, parent: tk.Misc | None = None) -> None:
    """Explain why an action is not available."""
    _ask(parent, title, message, "warning")


def showerror(title: str, message: str, parent: tk.Misc | None = None) -> None:
    """Report a failure and wait until it has been read."""
    _ask(parent, title, message, "error")


def askyesno(title: str, message: str, parent: tk.Misc | None = None, accept: str = "Yes") -> bool:
    """Confirm an action. The safe answer has the focus."""
    return _ask(parent, title, message, "fg", accept, "Cancel")


def askpassword(title: str, message: str, parent: tk.Misc | None = None) -> str | None:
    """Return the typed password, or None if the prompt was dismissed."""
    window = _window(parent)
    dialog = PasswordPrompt(window, title, message)
    window.wait_window(dialog)
    return dialog.result
